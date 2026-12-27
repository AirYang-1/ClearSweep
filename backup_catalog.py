"""Read-only discovery of local ClearSweep backup files, separately from operation history."""
from datetime import datetime
import ntpath
import os
from pathlib import Path
import re
import stat
from uuid import uuid4

from space_analysis import linked


_ID = r"[a-f0-9]{32}"
_STAMP = r"\d{8}-\d{6}-" + _ID
_PATTERNS = {
    "registry": re.compile(_STAMP+r"\.reg", re.I | re.ASCII),
    "startup": re.compile(_ID+r"\.xml", re.I | re.ASCII),
    "shell": re.compile("Shell-"+_STAMP+r"\.zip", re.I | re.ASCII),
    "files": re.compile(_ID, re.I | re.ASCII),
}
_HISTORY_KINDS = {"注册表备份":"registry", "启动项备份":"startup", "独立文件备份":"files"}
PAGE_SIZE = 60
MAX_VISITS = 12000


def _checked(path, directory):
    info = path.lstat()
    if (linked(info) or not (stat.S_ISDIR(info.st_mode) if directory
                             else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("Not an ordinary local backup")
    return info


def _inspect(root, path, kind):
    """Verify every component and retain an identity for rechecking before selection."""
    chain = []
    parent = root
    for part in ("", *path.relative_to(root).parts[:-1]):
        parent = parent / part
        info = _checked(parent, True)
        chain.append((info.st_dev,info.st_ino))
    leaf = _checked(path, kind=="files")
    chain.append((leaf.st_dev,leaf.st_ino,leaf.st_size,leaf.st_mtime_ns,leaf.st_ctime_ns))
    if kind=="files":
        try:
            manifest = _checked(path/"snapshot.json",False)
            chain.append((manifest.st_dev,manifest.st_ino,manifest.st_size,manifest.st_mtime_ns))
        except FileNotFoundError:
            chain.append(None)
    return chain, leaf.st_mtime_ns


class BackupCatalog:
    """The UI receives opaque handles, never paths or restore requests from disk."""
    def __init__(self, root, sid):
        self.root = Path(root)
        self.sid = sid
        self._targets = {}
        self._rows = []
        self.skipped = 0
        self.limited = False
        self.visits = 0

    @classmethod
    def scan(cls, root, sid, records, stop):
        result = cls(root, sid)
        linked_files = {}
        for record in records:
            if stop.is_set():
                return None
            for item in record.get("items", ()):
                kind = _HISTORY_KINDS.get(item.get("kind"))
                if kind and item.get("backup"):
                    linked_files.setdefault((kind,ntpath.normcase(item["backup"])),set()).add(record["id"])

        def entries(folder, kind):
            if result.limited or stop.is_set():
                return
            try:
                current = result.root
                for part in ("",*folder.relative_to(result.root).parts):
                    current = current / part
                    _checked(current,True)
                with os.scandir(folder) as iterator:
                    for entry in iterator:
                        if stop.is_set() or result.limited:
                            break
                        if result.visits >= MAX_VISITS:
                            result.limited = True
                            break
                        result.visits += 1
                        if _PATTERNS[kind].fullmatch(entry.name):
                            yield folder/entry.name
            except FileNotFoundError:
                return
            except (OSError,ValueError):
                result.skipped += 1

        def add(path, kind):
            try:
                proof, mtime = _inspect(result.root,path,kind)
                modified = datetime.fromtimestamp(mtime / 1_000_000_000).strftime("%Y-%m-%d %H:%M")
            except (OSError,ValueError,OverflowError):
                result.skipped += 1
                return
            ids = linked_files.get((kind,ntpath.normcase(str(path))),set())
            token = uuid4().hex
            result._targets[token] = (path,kind,proof)
            result._rows.append(dict(token=token,kind=kind,name=path.name,modified=modified,mtime=mtime,
                                     batch=path.parent.name if kind=="files" else "",
                                     missing=kind=="files" and proof[-1] is None, matches=len(ids)))

        for subdir,kind in (("Backups","registry"),("DisabledStartupV2","startup"),
                            ("Backups/DesktopIntegration","shell")):
            for entry in entries(result.root/subdir,kind):
                add(entry,kind)
        for batch in entries(result.root/"FileBackups","files"):
            for entry in entries(batch,"files"):
                add(entry,"files")
        if stop.is_set():
            return None
        result._rows.sort(key=lambda row:(row["mtime"],row["name"],row["batch"]),reverse=True)
        for row in result._rows:
            del row["mtime"]
        return result

    def view(self, query="", unmatched=False, page=1):
        needle = query.strip().casefold()
        rows = [row for row in self._rows if (not unmatched or not row["matches"])
                and (needle in row["name"].casefold() or needle in row["batch"].casefold()
                     or needle in row["modified"])]
        pages = max(1,(len(rows)+PAGE_SIZE-1)//PAGE_SIZE)
        page = max(1,min(page,pages))
        start = (page-1)*PAGE_SIZE
        return dict(rows=rows[start:start+PAGE_SIZE],total=len(rows),page=page,pages=pages,
                    skipped=self.skipped,limited=self.limited)

    def locate(self, token):
        path,kind,proof = self._targets[token]
        if _inspect(self.root,path,kind)[0] != proof:
            raise ValueError("The backup changed")
        return path
