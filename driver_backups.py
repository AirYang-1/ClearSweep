"""Compare a selected driver backup to the live Driver Store. No driver is installed or removed."""
from contextlib import ExitStack, contextmanager
import ctypes as ct
from ctypes import wintypes as w
from dataclasses import dataclass
import msvcrt
import os
from pathlib import Path
import re
import stat
import subprocess
from time import monotonic

import activity_engine
import desktop_account
import driver_packages as packages

VERIFY="compare-driver-backup"
EXPORT="export-driver"
ACTIONS={VERIFY,EXPORT}
VERIFYING="逐项核对驱动备份"
EXPORTING="正在备份并核对驱动包…"
BLOCKED="目录中有链接、占位文件或无法核对的路径。请另选独立的本机备份目录。"
CHANGED="驱动包、备份文件或排除规则已经变化。请重新扫描。"
NOT_FOUND="所选目录没有对应的原始 INF。请选择包含此 INF 的备份目录。"
NO_CATALOG="系统原包缺少可核对的安装信息或编录文件。"
LIMIT="超过核对上限。每份最多 4 GiB、4096 个条目、16 层，两份合计最多 120 秒。"
STOPPED="已停止核对，没有将部分结果判为一致。"
UNAVAILABLE="无法完整读取驱动包。请检查目录与权限后重试。"
FAILED="Windows 未能导出驱动包。请核对权限与空间，目标目录可能有部分文件。"
TIMEOUT="导出超时。请先检查目标目录，可能已留下部分文件。"
DIFFERENT="驱动备份存在差异"
EQUAL="驱动备份与当前原包一致"
MAX_SIZE=4*1024**3
MAX_ENTRIES=4096
MAX_DEPTH=16
RECALL=0x400|0x1000|0x40000|0x400000
_KERNEL=ct.WinDLL("kernel32",use_last_error=True)


def _bind(name,ret,*args):
    fn=getattr(_KERNEL,name)
    fn.restype=ret
    fn.argtypes=args
    return fn


_open=_bind("CreateFileW",w.HANDLE,w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE)
_query=_bind("GetFileInformationByHandleEx",w.BOOL,w.HANDLE,ct.c_int,w.LPVOID,w.DWORD)
_final=_bind("GetFinalPathNameByHandleW",w.DWORD,w.HANDLE,w.LPWSTR,w.DWORD,w.DWORD)
_close=_bind("CloseHandle",w.BOOL,w.HANDLE)


@contextmanager
def _pin(path,folder):
    # Do not follow the final component. Directory handles deny rename and deletion.
    flags=0x00200000|(0x02000000 if folder else 0)
    handle=_open(str(path),0x80 if folder else 0x80000000,3 if folder else 1,None,3,flags,None)
    if handle==w.HANDLE(-1).value:
        raise OSError(UNAVAILABLE)
    try:
        tag=(w.DWORD*2)()
        buf=ct.create_unicode_buffer(32768)
        count=_final(handle,buf,len(buf),0)
        if (not _query(handle,9,tag,ct.sizeof(tag)) or tag[0]&RECALL or bool(tag[0]&16)!=folder
                or not 0<count<len(buf) or not buf.value.startswith("\\\\?\\")
                or os.path.normcase(buf.value[4:])!=os.path.normcase(str(path))):
            raise ValueError(BLOCKED)
        if folder:
            yield None
        else:
            fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
            handle=None
            with os.fdopen(fd,"rb") as stream:
                yield stream
    finally:
        if handle is not None:
            _close(handle)


@contextmanager
def _directory(root):
    with ExitStack() as stack:
        for path in (*reversed(root.parents),root):
            if path!=Path(root.anchor):
                stack.enter_context(_pin(path,True))
        yield


def read_inf(path):
    import hashlib
    with _directory(path.parent),_pin(path,False) as stream:
        data=stream.read(4*1024**2+1)
    if not data or len(data)>4*1024**2:
        raise ValueError(NO_CATALOG)
    return data,hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Ticket:
    action:str
    inf:str
    original:str
    digest:str
    root:str
    sid:str
    generation:int
    folder_id:tuple
    destination:str=""


def _bound(ticket):
    if (ticket.action not in ACTIONS or not packages.INF.fullmatch(ticket.inf)
            or not re.fullmatch("[0-9a-f]{64}",ticket.digest) or not ticket.sid
            or not ticket.original or Path(ticket.original).name!=ticket.original
            or Path(ticket.original).suffix.casefold()!=".inf" or os.path.isreserved(ticket.original)):
        raise ValueError(CHANGED)
    desktop_account.require_account(ticket.sid)
    path=packages.resolve(ticket.inf)
    if path.name!=ticket.original or read_inf(path)[1]!=ticket.digest:
        raise ValueError(CHANGED)
    return path



def _check(stop,deadline):
    if stop is not None and stop.is_set():
        raise ValueError(STOPPED)
    if monotonic()>deadline:
        raise ValueError(LIMIT)


def _allowed(path,excluded):
    key=os.path.normcase(str(path))
    if any(key==item or key.startswith(item.rstrip("\\")+"\\") for item in excluded):
        raise ValueError(activity_engine.BLOCKED)


def _fingerprint(info):
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_birthtime_ns,info.st_nlink


def _tree(root,excluded,stop,deadline,expected=None):
    """Skip unrelated backup subtrees. Never hash unrecognized backup files."""
    files={}
    names=set()
    size=0
    extras=0
    def visit(parent,depth):
        nonlocal size,extras
        if depth>MAX_DEPTH:
            raise ValueError(LIMIT)
        with _pin(parent,True),os.scandir(parent) as listing:
            for entry in listing:
                _check(stop,deadline)
                if len(names)>=MAX_ENTRIES:
                    raise ValueError(LIMIT)
                path=Path(entry.path)
                _allowed(path,excluded)
                key=str(path.relative_to(root)).casefold()
                if key in names or os.path.isreserved(entry.name):
                    raise ValueError(BLOCKED)
                names.add(key)
                info=path.lstat()
                if not info.st_ino or info.st_file_attributes&RECALL:
                    raise ValueError(BLOCKED)
                if stat.S_ISDIR(info.st_mode):
                    if expected is not None and not any(p.startswith(key+"\\") for p in expected):
                        extras+=1
                    else:
                        visit(path,depth+1)
                elif not stat.S_ISREG(info.st_mode) or (expected is not None and info.st_nlink!=1):
                    raise ValueError(BLOCKED)
                elif expected is not None and key not in expected:
                    extras+=1
                else:
                    size+=info.st_size
                    if size>MAX_SIZE:
                        raise ValueError(LIMIT)
                    files[key]=(path,_fingerprint(info))
    visit(root,1)
    return files,extras


def _digest(entry,stop,deadline):
    import hashlib
    path,identity=entry
    digest=hashlib.sha256()
    with _directory(path.parent),_pin(path,False) as stream:
        if _fingerprint(os.fstat(stream.fileno()))!=identity:
            raise ValueError(CHANGED)
        remaining=identity[2]
        while remaining>0:
            _check(stop,deadline)
            block=stream.read(min(1024**2,remaining))
            if not block:
                raise ValueError(CHANGED)
            digest.update(block)
            remaining-=len(block)
        if stream.read(1) or _fingerprint(path.lstat())!=identity:
            raise ValueError(CHANGED)
    return digest.hexdigest()


def _locate(selected,original,excluded):
    # A user may choose either the exported package folder or its parent.
    direct=selected/original.name
    nested=selected/original.parent.name
    _allowed(direct,excluded)
    try:
        attrs=direct.lstat().st_file_attributes
        if attrs&(RECALL|16):
            raise ValueError(BLOCKED)
        return selected
    except FileNotFoundError:
        _allowed(nested,excluded)
        try:
            attrs=nested.lstat().st_file_attributes
            if attrs&RECALL or not attrs&16:
                raise ValueError(BLOCKED)
            with _pin(nested,True):
                _allowed(nested/original.name,excluded)
                if (nested/original.name).lstat().st_file_attributes&(RECALL|16):
                    raise ValueError(BLOCKED)
        except FileNotFoundError:
            raise ValueError(NOT_FOUND) from None
        return nested


def compare(original,digest,selected,excluded=(),stop=None,progress=None):
    deadline=monotonic()+120
    _check(stop,deadline)
    with _directory(selected),_directory(original.parent):
        _allowed(selected,excluded)
        backup=_locate(selected,original,excluded)
        if backup==original.parent or backup.is_relative_to(original.parent) or original.parent.is_relative_to(backup):
            raise ValueError(BLOCKED)
        if read_inf(original)[1]!=digest:
            raise ValueError(CHANGED)
        source,_=_tree(original.parent,(),stop,deadline)
        if (original.name.casefold() not in source or not any(k.endswith(".cat") and v[1][2]>0 for k,v in source.items())):
            raise ValueError(NO_CATALOG)
        checked,extra=_tree(backup,excluded,stop,deadline,source)
        missing=sorted(source.keys()-checked.keys())
        changed=[]
        matched=0
        for i,key in enumerate(sorted(checked),1):
            _check(stop,deadline)
            if (source[key][1][2]!=checked[key][1][2] or
                    _digest(source[key],stop,deadline)!=_digest(checked[key],stop,deadline)):
                changed.append(key)
            else:
                matched+=1
            if progress and (i==1 or not i%8 or i==len(checked)):
                progress(VERIFYING,i)
        if (_tree(original.parent,(),stop,deadline)[0]!=source or
                _tree(backup,excluded,stop,deadline,source)!=(checked,extra)):
            raise ValueError(CHANGED)
        _check(stop,deadline)
        return dict(path=str(backup),matched=matched,total=len(source),extra=extra,
                    missing=len(missing),different=len(changed),examples=(missing+changed)[:6],
                    equal=not (missing or changed or extra) and matched==len(source))


def _export(ticket,root,inf):
    expected=r"ClearSweep-"+re.escape(inf[:-4])+r"-[0-9a-f]{12}"
    if not re.fullmatch(expected,ticket.destination):
        raise ValueError(CHANGED)
    child=root/ticket.destination
    child.mkdir(exist_ok=False)
    with _pin(child,True):
        if any(child.iterdir()):
            raise ValueError(CHANGED)
        try:
            process=subprocess.run([str(packages._system()/"pnputil.exe"),"/export-driver",inf,str(child)],
                                   capture_output=True,timeout=90,creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise ValueError(TIMEOUT) from None
        if process.returncode:
            raise ValueError(FAILED)
    return child


def run(action,ticket,sid,stop=None,progress=None):
    from bridge_client import invoke
    if (not isinstance(ticket,Ticket) or action!=ticket.action or sid!=ticket.sid or not ticket.folder_id
            or action==VERIFY and ticket.destination):
        raise ValueError(CHANGED)
    root=Path(ticket.root)
    scope=activity_engine.scope_of(ticket.root,sid,invoke)
    if scope.folder_id!=ticket.folder_id:
        raise ValueError(CHANGED)
    with _directory(root):
        original=_bound(ticket)
        activity_engine.verify(scope,sid)
        target=root
        if action==EXPORT:
            _allowed(root/ticket.destination,scope.excluded)
            target=_export(ticket,root,ticket.inf)
        result=compare(original,ticket.digest,target,scope.excluded,stop,progress)
        if _bound(ticket)!=original:
            raise ValueError(CHANGED)
        activity_engine.verify(scope,sid)
        return result
