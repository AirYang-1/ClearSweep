"""Directory totals and snapshot comparison, computed from local scan results."""
from datetime import datetime
import heapq
import json
import os
from pathlib import Path
import stat
from threading import Event
from time import monotonic

from PySide6.QtCore import QIODevice, QObject, Property, QRunnable, QSaveFile, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from bridge_client import invoke



def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def scan_space(path, stop, progress, *, max_entries=500_000, max_seconds=30, excluded_paths=(), resolved_scope=""):
    root = Path(os.path.abspath(path))
    if not root.is_absolute() or (os.name == "nt" and len(root.drive) != 2):
        raise ValueError("请选择本机磁盘上的目录。")
    for item in (*reversed(root.parents), root):
        info = item.lstat()
        if not stat.S_ISDIR(info.st_mode) or linked(info):
            raise ValueError("请选择普通目录。空间分析会跳过符号链接和重解析点。")

    scope = set()
    raw_prefix = os.path.normcase(str(root)).rstrip(os.sep) + os.sep
    prefix = os.path.normcase(resolved_scope or str(root)).rstrip(os.sep) + os.sep
    if excluded_paths:
        for rule in excluded_paths:
            rule = os.path.normcase(os.path.normpath(rule))
            boundary = rule.rstrip(os.sep) + os.sep
            if prefix.startswith(boundary):
                raise ValueError("所选目录命中路径排除规则。")
            if rule.startswith(prefix):
                scope.add(rule)

    entries = skipped = unreadable = 0
    excluded = 0
    reason = ""
    next_progress = monotonic()
    deadline = next_progress + max_seconds
    directories, files = [], []
    snapshot = {}
    omitted = set()
    snapshot_limited = False

    def record(name, size):
        nonlocal snapshot_limited
        if len(snapshot) < 10000:
            snapshot[name] = size
        else:
            snapshot_limited = True

    def remember(results, item, limit=100):
        if len(results) < limit:
            heapq.heappush(results, item)
        else:
            heapq.heappushpop(results, item)

    def walk(directory, depth):
        nonlocal entries, skipped, unreadable, excluded, next_progress, reason
        total = 0
        try:
            with os.scandir(directory) as children:
                for child in children:
                    now = monotonic()
                    if stop.is_set() or entries >= max_entries or now >= deadline:
                        reason = "已取消" if stop.is_set() else "已达扫描上限"
                        break
                    entries += 1
                    if now >= next_progress:
                        progress(entries)
                        next_progress = now + 0.2
                    if scope and prefix + os.path.normcase(child.path)[len(raw_prefix):] in scope:
                        excluded += 1
                        if depth == 0:
                            omitted.add(child.name)
                        continue
                    try:
                        info = child.stat(follow_symlinks=False)
                    except OSError:
                        skipped += 1
                        unreadable += 1
                        if depth == 0:
                            omitted.add(child.name)
                        continue
                    if linked(info):
                        skipped += 1
                        if depth == 0:
                            omitted.add(child.name)
                    elif stat.S_ISDIR(info.st_mode):
                        if depth >= 95:
                            skipped += 1
                            unreadable += 1
                            continue
                        previous_unreadable = unreadable
                        size = walk(child.path, depth + 1)
                        total += size
                        if depth == 0:
                            remember(directories, (size, child.path, child.name, ""))
                            if reason or previous_unreadable != unreadable:
                                omitted.add(child.name)
                            else:
                                record(child.name, size)
                        if reason:
                            break
                    elif stat.S_ISREG(info.st_mode):
                        total += info.st_size
                        modified = str(info.st_mtime_ns // 100 + 116444736000000000)
                        remember(files, (info.st_size, child.path, child.name, modified))
                        if depth == 0:
                            record(child.name, info.st_size)
        except OSError:
            if depth == 0:
                raise
            skipped += 1
            unreadable += 1
        return total

    total = walk(root, 0)

    def rows(items):
        return [dict(bytes=size, path=path, name=name, size=size_text(size), modified=modified)
                for size, path, name, modified in sorted(items, reverse=True)]

    limited = bool(reason or snapshot_limited)
    coverage = None if stop.is_set() or (limited and not snapshot) else dict(
        entries=snapshot, omitted=sorted(omitted), complete=not limited, exclusions=sorted(scope))
    return dict(directories=rows(directories), files=rows(files), entries=entries,
                skipped=skipped, excluded=excluded, total=total, reason=reason or ("已取消" if stop.is_set() else ""),
                snapshot=coverage)


def compare_snapshot(root, before, after):
    if before.get("exclusions", []) != after.get("exclusions", []):
        raise ValueError("两次扫描的路径排除规则不同，请按当前规则重新保存基线。")
    previous, current = before["entries"], after["entries"]
    complete = before.get("complete", True) and after.get("complete", True)
    covered = previous.keys() | current.keys() if complete else previous.keys() & current.keys()
    covered -= set(before["omitted"]) | set(after["omitted"])
    changes = [(current.get(name, 0) - previous.get(name, 0), name) for name in covered]
    ranked = sorted((row for row in changes if row[0]), key=lambda row: (-abs(row[0]), row[1].casefold()))
    return [dict(name=name, path=str(Path(root) / name), size=("+" if change > 0 else "−") + size_text(abs(change)))
            for change, name in ranked[:100]]


def size_text(size):
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


class ScanSignals(QObject):
    progress = Signal(int)
    done = Signal(object, str)


class SpaceScan(QRunnable):
    def __init__(self, path, stop):
        super().__init__()
        self.path, self.stop = path, stop
        self.signals = ScanSignals()

    def run(self):
        try:
            rules = invoke("exclusions", directory=os.path.abspath(self.path))
            result = scan_space(self.path, self.stop, self.signals.progress.emit,
                                excluded_paths=rules["paths"], resolved_scope=rules["scope"])
        except (OSError, ValueError, RuntimeError) as error:
            self.signals.done.emit(None, str(error))
        else:
            self.signals.done.emit(result, "")


class SpaceAnalysis(QObject):
    changed = Signal()

    def __init__(self, parent=None, *, picker):
        super().__init__(parent)
        self._path = ""
        self._status = "选择磁盘或目录，查看文件占用"
        self._directories, self._files = [], []
        self._stop = Event()
        self._cancelled = False
        self._rules_changed = False
        self._job = None
        self._picker = picker
        self._snapshot = None
        self._changes = []

    @Property(str, notify=changed)
    def path(self):
        return self._path

    @Property(str, notify=changed)
    def status(self):
        return self._status

    @Property(bool, notify=changed)
    def busy(self):
        return self._job is not None

    @Property(bool, notify=changed)
    def stopping(self):
        return self.busy and self._stop.is_set()

    @Property(bool, notify=changed)
    def cancelled(self):
        return self._cancelled

    @Property(bool, notify=changed)
    def canGoUp(self):
        return bool(self._path and Path(self._path).parent != Path(self._path))

    @Property("QVariantList", notify=changed)
    def directories(self):
        return self._directories

    @Property("QVariantList", notify=changed)
    def files(self):
        return self._files

    @Property(bool, notify=changed)
    def canSnapshot(self):
        return not self.busy and self._snapshot is not None

    def has_saved_snapshot(self):
        return bool(self._path and self._snapshot_file().is_file())

    @Property("QVariantList", notify=changed)
    def changes(self):
        return self._changes

    def _snapshot_file(self):
        from hashlib import sha256

        root = Path(os.environ["LOCALAPPDATA"]) / "ClearSweep" / "DiskSnapshots"
        identity = os.path.normcase(os.path.abspath(self._path))
        return root / (sha256(identity.encode("utf-8")).hexdigest() + ".json")

    @Slot()
    def saveSnapshot(self):
        if not self.canSnapshot:
            return
        try:
            path = self._snapshot_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps(dict(created=datetime.now().isoformat(timespec="seconds"), data=self._snapshot),
                              ensure_ascii=False).encode("utf-8")
            output = QSaveFile(str(path))
            if not output.open(QIODevice.WriteOnly) or output.write(data) != len(data) or not output.commit():
                raise OSError(output.errorString())
            self._status = "已保存本目录的基线快照"
            if not self._snapshot["complete"] or self._snapshot["omitted"]:
                self._status += " · 部分范围"
        except OSError as error:
            self._status = f"保存快照失败：{error}"
        self.changed.emit()

    @Slot()
    def compareSnapshot(self):
        if not self.canSnapshot:
            return
        self._changes = []
        try:
            snapshot = json.loads(self._snapshot_file().read_text(encoding="utf-8"))
            previous = snapshot["data"]
            self._changes = compare_snapshot(self._path, previous, self._snapshot)
            self._status = f"基线 {snapshot['created'].replace('T', ' ')} · 显示 {len(self._changes)} 项变化"
            if (not previous.get("complete",True) or not self._snapshot["complete"] or
                previous["omitted"] or self._snapshot["omitted"]):
                self._status += " · 部分对比"
        except FileNotFoundError:
            self._status = "请先保存基线快照，重新扫描同一目录后再对比"
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as error:
            self._status = f"读取快照失败：{error}"
        self.changed.emit()

    @Slot()
    def choose(self):
        if not self.busy:
            self._picker.request("folder", "选择要分析的磁盘或目录", self.scan, folder=self._path)

    @Slot(str)
    def scan(self, path):
        if self.busy or not path:
            return
        self._path = path
        self._directories, self._files = [], []
        self._snapshot = None
        self._changes = []
        self._status = "正在读取目录…"
        self._cancelled = False
        self._rules_changed = False
        self._stop.clear()
        self._job = job = SpaceScan(path, self._stop)
        job.signals.progress.connect(self._progress)
        job.signals.done.connect(self._finished)
        self.changed.emit()
        QThreadPool.globalInstance().start(job)

    @Slot()
    def up(self):
        if self.canGoUp:
            self.scan(str(Path(self._path).parent))

    @Slot()
    def cancel(self):
        if self.busy and not self.stopping:
            self._stop.set()
            self._status = "正在停止扫描…"
            self.changed.emit()

    def invalidate_exclusions(self):
        if not self._path:
            return
        if self.busy:
            self._rules_changed = True
            self._stop.set()
        self._directories, self._files = [], []
        self._snapshot = None
        self._changes = []
        self._status = "排除规则已更新，请重新扫描。"
        self.changed.emit()

    @Slot(str)
    def reveal(self, path):
        if path:
            folder = Path(path)
            if not folder.is_dir():
                folder = folder.parent
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                self._status = "无法在资源管理器打开位置"
                self.changed.emit()

    @Slot(int)
    def _progress(self, entries):
        if self.busy and not self.stopping:
            self._status = f"统计目录内容 · 已检查 {entries:,} 项"
            self.changed.emit()

    @Slot(object, str)
    def _finished(self, result, error):
        job, self._job = self._job, None
        job.signals.deleteLater()
        if self._rules_changed:
            self._status = "排除规则已更新，请重新扫描。"
        elif error:
            self._status = f"扫描失败：{error}"
        else:
            self._directories, self._files = result["directories"], result["files"]
            self._snapshot = result.get("snapshot")
            self._cancelled = result["reason"] == "已取消"
            parts = [f"已检查 {result['entries']:,} 项", f"文件大小合计 {size_text(result['total'])}"]
            if result["skipped"]:
                parts.append(f"跳过 {result['skipped']:,} 项")
            if result["excluded"]:
                parts.append(f"按规则排除 {result['excluded']:,} 项")
            if result["reason"] or result["skipped"]:
                parts.append((result["reason"] + " · " if result["reason"] else "") + "部分结果")
            self._status = " · ".join(parts)
        self.changed.emit()
