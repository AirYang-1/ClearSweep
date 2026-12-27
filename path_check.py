"""Bounded local PATH inspection for advertised application names and PATH review."""
import ctypes as ct
import os
from pathlib import Path
import re
import stat
import winreg as reg

import user_registry as registry
from pinned_paths import RECALL

ENVIRONMENT=r"SYSTEM\ControlSet{:03d}\Control\Session Manager\Environment"
ALLOWED=frozenset(("systemdrive","systemroot","windir","programfiles","programfiles(x86)","programw6432",
                   "commonprogramfiles","commonprogramfiles(x86)","commonprogramw6432","programdata",
                   "allusersprofile","userprofile","localappdata","appdata","public","homedrive","homepath"))
VARIABLE=re.compile(r"%([^%]+)%")


def stored_path(tx,system,*,snapshot=False):
    path=registry.ENVIRONMENT
    if system:
        # Read the selected physical control set without following a registry link.
        with tx.open(r"SYSTEM\Select",registry.MACHINE) as current:
            if current is None:
                raise ValueError("No current control set")
            number,kind=reg.QueryValueEx(current,"Current")
            if kind!=reg.REG_DWORD or not 1<=number<=999:
                raise ValueError("Unknown control set")
            path=ENVIRONMENT.format(number)
    with tx.open(path,registry.MACHINE if system else registry.USER) as key:
        if key is not None:
            value=registry.read_string(key,"Path",maximum=32767,kinds=(reg.REG_SZ,reg.REG_EXPAND_SZ),typed=True)
            if value is not None:
                return (*value,reg.QueryInfoKey(key)[2]) if snapshot else value[0]


def expand(value):
    """Never touch arbitrary environment variables or infer values for unknown expressions."""
    def replace(m):
        name=m.group(1)
        return os.environ.get(name,m.group(0)) if name.casefold() in ALLOWED else m.group(0)
    return VARIABLE.sub(replace,value)


def location(value):
    value=value.strip()
    if len(value)>1 and value[0]==value[-1]=='"':
        value=value[1:-1]
    if (not re.match(r"^[a-zA-Z]:[\\/]",value) or len(value)>4096 or any(c in value[2:] for c in '<>:*?"|%\0')
            or any(ord(c)<32 for c in value)):
        raise ValueError("Not a fully resolved local directory")
    path=Path(value)
    if any(p.endswith((".", " ")) or p==".." or os.path.isreserved(p) for p in path.parts[1:]):
        raise ValueError("Ambiguous directory")
    if ct.windll.kernel32.GetDriveTypeW(ct.c_wchar_p(path.anchor))!=3:
        raise ValueError("Not a fixed disk")
    return path


def local_directory(value,depth=0):
    """Resolve existing local junctions explicitly. No implicit remote or cloud probes."""
    if depth>4:
        raise ValueError("Too many junctions")
    path=location(value)
    parts=(*reversed(path.parents),path)
    for index,part in enumerate(parts):
        try:
            info=part.lstat()
        except FileNotFoundError:
            return None
        if info.st_file_attributes&RECALL:
            if (info.st_file_attributes&(RECALL^0x400) or
                    info.st_reparse_tag!=stat.IO_REPARSE_TAG_MOUNT_POINT):
                raise ValueError("Unsupported path")
            target=os.readlink(part)
            local=location(target.removeprefix("\\\\?\\"))
            return local_directory(str(local.joinpath(*path.parts[index+1:])),depth+1)
        if not stat.S_ISDIR(info.st_mode):
            raise NotADirectoryError()
    return path


def _shell_folders():
    for fn in ("GetWindowsDirectoryW","GetSystemDirectoryW"):
        output=ct.create_unicode_buffer(32768)
        if not 0<getattr(ct.windll.kernel32,fn)(output,len(output))<len(output):
            raise OSError("Missing shell folder")
        yield output.value
    yield str(Path(os.environ["LOCALAPPDATA"])/"Microsoft"/"WindowsApps")
    yield os.environ["USERPROFILE"]
    yield os.getcwd()
    yield str(Path(os.environ["SystemRoot"])/"SysWOW64")


def search_folders(tx):
    values=list(_shell_folders())
    for raw in (os.environ.get("PATH",""),stored_path(tx,True),stored_path(tx,False)):
        if raw:
            values.extend(value for value in raw.split(";") if value.strip())
    if len(values)>1024:
        raise ValueError("Too many search paths")
    seen=set()
    for value in values:
        expanded=expand(value)
        if expanded.casefold() in seen:
            continue
        seen.add(expanded.casefold())
        local=local_directory(expanded)
        if local:
            yield local


def occupied(tx,name):
    if not re.fullmatch(r"cs-[a-z][a-z0-9-]{0,15}",name):
        raise ValueError("Invalid alias")
    for root in search_folders(tx):
        for extension in (".exe",".com",".cmd",".bat",".lnk",".pif",""):
            try:
                (root/(name+extension)).lstat()
            except FileNotFoundError:
                continue
            return True
    return False
