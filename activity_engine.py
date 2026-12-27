"""Bounded, local folder sampling. No file data, process traces or persistent logs."""
from collections import Counter
import csv
import ctypes as ct
from ctypes import wintypes as w
from dataclasses import dataclass
from io import StringIO
import math
import ntpath
import os
from pathlib import Path
import stat
import struct
import time

import desktop_account
import model_families
import windows_storage

OBSERVE="folder-activity"
INSPECT="folder-occupants"
ACTIONS={OBSERVE,INSPECT}
DURATIONS=(15,30,60)
INTERVAL=1.0
MAX_ITEMS=3000
MAX_EVENTS=300
MAX_SAMPLES=60
KINDS=("全部变化","创建","修改","删除","重命名")
INVALID="请选择本机磁盘上的普通子目录，避开系统目录、用户配置、云盘和链接。"
BLOCKED="所选目录命中路径排除规则。"
CHANGED="目录身份、账户或排除项发生变化，已丢弃观察结果。"
TOO_MANY="当前目录超过 3,000 个条目，请改选更小的目录。"
UNAVAILABLE="无法完整读取当前目录的文件标识，已停止观察。"
STALE="该文件已经变化，无法核实当前占用。"
NO_LOCKS="Windows 未报告当前占用。"
LOCK_ERROR="无法查询此文件的当前占用。"
STOPPED="已停止观察，保留完整采样。"
DONE="本次观察结束，离开页面将清除结果。"
LIMITED="已到 300 条上限，观察已停止。"
IDLE="磁盘活动 · 只观察明确选择的目录"
RUNNING="正在观察文件变化…"
QUERYING="正在查询当前占用…"
READ_LIMIT="仅观察第一层普通文件，每秒一次。极短变化可能漏采，采样也会产生少量读取。"
INDEPENDENT="读写速率来自整个逻辑卷，包含其他程序。当前占用不能确定谁引发了变化。"
CONFIRM="仅核对当前层文件名、标识、大小和修改时间。跳过子目录、隐藏文件、敏感类别、链接和排除项。不会读取文件内容或写入历史。"
OWNERS="用 Windows 重启管理器查询此刻占用该文件的进程。不会关闭进程，无法据此认定写入者。"
ERRORS=(INVALID,BLOCKED,CHANGED,TOO_MANY,UNAVAILABLE,STALE,LOCK_ERROR)
# FILE_ID_BOTH_DIR_INFO. The variable UTF-16 name starts at byte 104.
_RECORD=struct.Struct("<I4xq8xq8xq8xII32xQ")
_SKIP=0x2|0x4|0x10|0x400|0x1000|0x40000|0x400000
_FOLDERS={"windows","windows.old","program files","program files (x86)","programdata","system volume information",
          "appdata","$recycle.bin","recovery","$windows.~bt","$windows.~ws","windowsapps","perflogs",
          "wechat files","xwechat_files","tencent files","dropbox","icloud drive","iclouddrive","google drive",
          ".ssh",".gnupg",".aws",".git",".azure",".kube",".config",".codex","credentials","user data",
          "firefox","thunderbird","tor browser","passwords"}
_SECRET={".pem",".key",".pfx",".p12",".kdbx",".rdp",".dmp",".wer",".evtx",".vhd",".vhdx",".ost",".pst"}
_IGNORE={"ntuser.dat","desktop.ini","thumbs.db","cookies","login data","local state","history","web data",
         "wallet.dat","places.sqlite","logins.json","key4.db"}


@dataclass(frozen=True,slots=True)
class Entry:
    name:str
    identity:tuple
    size:int
    modified:int


@dataclass(frozen=True,slots=True)
class Change:
    ms:int
    kind:int
    before:Entry|None
    after:Entry|None


@dataclass(frozen=True,slots=True)
class Sample:
    ms:int
    count:int
    skipped:int
    rates:tuple
    changes:tuple


@dataclass(frozen=True,slots=True)
class Scope:
    root:str
    folder_id:tuple
    revision:tuple
    excluded:frozenset


def _bind(lib,name,ret,*args):
    method=getattr(lib,name)
    method.restype=ret
    method.argtypes=args
    return method


_k=ct.WinDLL("kernel32",use_last_error=True)
_drive=_bind(_k,"GetDriveTypeW",w.UINT,w.LPCWSTR)
_open=_bind(_k,"CreateFileW",w.HANDLE,w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE)
_close=_bind(_k,"CloseHandle",w.BOOL,w.HANDLE)
_query=_bind(_k,"GetFileInformationByHandleEx",w.BOOL,w.HANDLE,ct.c_int,w.LPVOID,w.DWORD)
_final=_bind(_k,"GetFinalPathNameByHandleW",w.DWORD,w.HANDLE,w.LPWSTR,w.DWORD,w.DWORD)


def _normal(path):
    return ntpath.normcase(ntpath.normpath(path))


def _under(item,path):
    return item==path or item.startswith(path.rstrip("\\")+"\\")


def _plain(path):
    info=path.lstat()
    if (not stat.S_ISDIR(info.st_mode)
            or info.st_file_attributes & (0x400|0x1000|0x40000|0x400000)):
        raise ValueError(INVALID)
    return info


def root_id(directory):
    """Validate the complete path before accessing entries. Never accept a share or drive root."""
    if (not isinstance(directory,str) or not 3<len(directory)<=240 or not directory[:1].isascii()
            or not directory[0].isalpha() or directory[1:3]!=":\\" or "/" in directory
            or any(not part or part in (".","..") or os.path.isreserved(part)
                   for part in directory[3:].split("\\")) or _drive(directory[:3]) not in (2,3)):
        raise ValueError(INVALID)
    root=Path(directory)
    components=[p.casefold() for p in root.parts[1:]]
    if (any(p in _FOLDERS or p.startswith(("onedrive","$recycle.")) for p in components)
            or components[0]=="users" and not root.is_relative_to(Path.home()) or root==Path.home()
            or model_families.protected(root/"_") or windows_storage.protected(root)):
        raise ValueError(INVALID)
    for key in ("SystemRoot","ProgramData","ProgramFiles","ProgramFiles(x86)","OneDrive","OneDriveCommercial"):
        base=os.environ.get(key)
        if base and _under(_normal(root),_normal(base)):
            raise ValueError(INVALID)
    for path in (*reversed(root.parents),root):
        info=_plain(path)
    if not info.st_ino or not info.st_dev:
        raise ValueError(UNAVAILABLE)
    return (info.st_dev,info.st_ino,info.st_birthtime_ns)


def revision():
    # Use the same Windows known folder as the native exclusion loader.
    buf=ct.create_unicode_buffer(260)
    if ct.WinDLL("shell32").SHGetFolderPathW(None,28,None,0,buf)!=0 or not buf.value:
        raise ValueError(CHANGED)
    settings=Path(buf.value)/"ClearSweep"/"ScanExclusions.json"
    try:
        info=settings.lstat()
    except FileNotFoundError:
        return ()
    if not stat.S_ISREG(info.st_mode) or info.st_file_attributes&0x400:
        raise ValueError(CHANGED)
    return (info.st_dev,info.st_ino,info.st_birthtime_ns,info.st_mtime_ns,info.st_size)


def scope_of(directory,sid,invoke):
    desktop_account.require_account(sid)
    identity=root_id(directory)
    rev=revision()
    rules=invoke("exclusions",directory=directory,expectedAccount=sid)
    if (rules.get("version")!=1 or not isinstance(rules.get("paths"),list)
            or not isinstance(rules.get("scope"),str) or _normal(directory)!=_normal(rules["scope"])
            or revision()!=rev or identity!=root_id(directory)):
        raise ValueError(CHANGED)
    roots=frozenset(_normal(p) for p in rules["paths"])
    if any(_under(_normal(directory),p) for p in roots):
        raise ValueError(BLOCKED)
    return Scope(directory,identity,rev,roots)


def verify(scope,sid):
    desktop_account.require_account(sid)
    if revision()!=scope.revision or root_id(scope.root)!=scope.folder_id:
        raise ValueError(CHANGED)


def _permitted(name,attrs,folder,excluded,short):
    if (attrs&_SKIP or not name or name.startswith(".") or name.casefold() in _IGNORE
            or os.path.isreserved(name) or ntpath.splitext(name)[1].casefold() in _SECRET):
        return False
    path=folder+"\\"+name
    if excluded and (_normal(path) in excluded or short and _normal(folder+"\\"+short) in excluded):
        return False
    return not (model_families.protected(path) or windows_storage.protected(path))


def _entries(buf):
    offset=0
    while True:
        if offset+_RECORD.size>len(buf):
            raise ValueError(UNAVAILABLE)
        step,born,modified,size,attrs,length,fid=_RECORD.unpack_from(buf,offset)
        short_len=buf[offset+68]
        if (not 0<length<=510 or length%2 or offset+104+length>len(buf) or short_len>24 or short_len%2
                or step and (step%8 or step<104+length)):
            raise ValueError(UNAVAILABLE)
        try:
            short=buf[offset+70:offset+70+short_len].decode("utf-16le")
            name=buf[offset+104:offset+104+length].decode("utf-16le")
        except UnicodeError:
            raise ValueError(UNAVAILABLE) from None
        yield name,attrs,short,(fid,born),size,modified
        if not step:
            return
        offset+=step


class Directory:
    """Enumerate one pinned folder. Never open the individual files to collect events."""
    def __init__(self,scope):
        self.scope=scope
        self.handle=None
        self._eligibility={}
        self.omitted=set()

    def __enter__(self):
        handle=_open(self.scope.root,0x81,7,None,3,0x02000000|0x00200000,None)
        if handle==w.HANDLE(-1).value:
            raise ValueError(UNAVAILABLE)
        self.handle=handle
        try:
            self.check()
        except Exception:
            _close(handle)
            self.handle=None
            raise
        return self

    def check(self):
        buf=ct.create_unicode_buffer(512)
        n=_final(self.handle,buf,len(buf),0)
        identity=ct.create_string_buffer(24)  # FileIdInfo, volume serial + 128-bit ID.
        tag=(w.DWORD*2)()
        if (not 0<n<len(buf) or not buf.value.startswith("\\\\?\\")
                or _normal(buf.value[4:])!=_normal(self.scope.root)
                or not _query(self.handle,9,tag,ct.sizeof(tag)) or tag[0]&0x400
                or not _query(self.handle,18,identity,24)
                or (int.from_bytes(identity.raw[:8],"little"),int.from_bytes(identity.raw[8:],"little"))!=self.scope.folder_id[:2]
                or root_id(self.scope.root)!=self.scope.folder_id):
            raise ValueError(CHANGED)

    def __exit__(self,*args):
        _close(self.handle)
        self.handle=None

    def snapshot(self,stop):
        self.check()
        data={}
        eligibility={}
        omitted=set()
        skipped=0
        count=0
        buf=bytearray(65536)
        addr=(ct.c_char*len(buf)).from_buffer(buf)
        info_class=11  # FileIdBothDirectoryRestartInfo, then FileIdBothDirectoryInfo.
        while True:
            if stop.is_set():
                raise InterruptedError()
            if not _query(self.handle,info_class,addr,len(buf)):
                if ct.get_last_error()==18:  # ERROR_NO_MORE_FILES
                    break
                raise ValueError(UNAVAILABLE)
            info_class=10
            for name,attrs,short,identity,size,modified in _entries(buf):
                if name in (".",".."):
                    continue
                count+=1
                if count>MAX_ITEMS:
                    raise ValueError(TOO_MANY)
                key=(name,attrs,short)
                allowed=self._eligibility.get(key)
                if allowed is None:
                    allowed=_permitted(name,attrs,self.scope.root,self.scope.excluded,short)
                eligibility[key]=allowed
                if not allowed:
                    skipped+=1
                    omitted.add(identity)
                    continue
                if not identity[0] or not identity[1] or name in data or size<0:
                    raise ValueError(UNAVAILABLE)
                data[name]=Entry(name,identity,size,modified)
        self.check()
        self._eligibility=eligibility
        self.omitted=omitted
        return data,skipped


class _Rate(ct.Structure):
    _fields_=[("status",w.DWORD),("value",ct.c_double)]


class VolumeRates:
    """PDH may be unavailable or disabled. Never infer I/O from directory size deltas."""
    def __init__(self,drive):
        self.drive=drive
        self.query=w.HANDLE()
        self.counters=[]
        self.primed=False

    def __enter__(self):
        if len(self.drive)!=2 or self.drive[0] not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" or self.drive[1]!=":":
            return self
        try:
            pdh=ct.WinDLL("pdh")
            start=_bind(pdh,"PdhOpenQueryW",w.LONG,w.LPCWSTR,ct.c_size_t,ct.POINTER(w.HANDLE))
            add=_bind(pdh,"PdhAddEnglishCounterW",w.LONG,w.HANDLE,w.LPCWSTR,ct.c_size_t,ct.POINTER(w.HANDLE))
            self.collect=_bind(pdh,"PdhCollectQueryData",w.LONG,w.HANDLE)
            self.get=_bind(pdh,"PdhGetFormattedCounterValue",w.LONG,w.HANDLE,w.DWORD,w.LPVOID,ct.POINTER(_Rate))
            self.close=_bind(pdh,"PdhCloseQuery",w.LONG,w.HANDLE)
            if start(None,0,ct.byref(self.query)):
                return self
            for direction in ("Read","Write"):
                key=f"\\LogicalDisk({self.drive})\\Disk {direction} Bytes/sec"
                counter=w.HANDLE()
                if add(self.query,key,0,ct.byref(counter)):
                    break
                self.counters.append(counter)
        except (OSError,AttributeError):
            self.counters=[]
        return self

    def __exit__(self,*args):
        if self.query:
            self.close(self.query)
            self.query=w.HANDLE()

    def sample(self):
        if len(self.counters)!=2 or self.collect(self.query):
            self.primed=False
            return None,None
        if not self.primed:
            self.primed=True
            return None,None
        result=[]
        for counter in self.counters:
            number=_Rate()
            ok=not self.get(counter,0x200,None,ct.byref(number))  # PDH_FMT_DOUBLE
            result.append(round(number.value) if ok and number.status in (0,1)
                          and math.isfinite(number.value) and number.value>=0 else None)
        return tuple(result)


def differences(previous,current,ms):
    """Pair only uniquely observed file IDs with the same creation time."""
    old=Counter(e.identity for e in previous.values())
    new=Counter(e.identity for e in current.values())
    unique={e.identity:e for e in current.values() if old[e.identity]==new[e.identity]==1}
    matched=set()
    for name,entry in previous.items():
        found=current.get(name)
        if found and found.identity==entry.identity:
            matched.add(name)
            if found!=entry:
                yield Change(ms,2,entry,found)
        elif entry.identity in unique:
            found=unique[entry.identity]
            matched.add(found.name)
            yield Change(ms,4,entry,found)
        else:
            yield Change(ms,3,entry,None)
    for name,entry in current.items():
        if name not in matched:
            yield Change(ms,1,None,entry)


def observe(directory,seconds,sid,stop,invoke,emit,*,expected=None,clock=time.monotonic):
    if type(seconds) is not int or seconds not in DURATIONS:
        raise ValueError(INVALID)
    if stop.is_set():
        return dict(scope=None,cancelled=True,limited=False)
    scope=scope_of(directory,sid,invoke)
    if expected is not None and scope.folder_id!=expected:
        raise ValueError(CHANGED)
    total=0
    limited=False
    try:
        with Directory(scope) as source, VolumeRates(directory[:2].upper()) as volume:
            previous,skipped=source.snapshot(stop)
            omitted=source.omitted
            verify(scope,sid)
            initial=volume.sample()
            start=clock()
            emit(Sample(0,len(previous),skipped,initial,()))
            last=start
            for _ in range(MAX_SAMPLES):
                delay=min(last+INTERVAL,start+seconds)-clock()
                if stop.wait(max(0,delay)):
                    break
                verify(scope,sid)
                current,skipped=source.snapshot(stop)
                rates=volume.sample()
                last=clock()
                ms=round(1000*(last-start))
                updates=[]
                hidden=omitted|source.omitted
                for event in differences(previous,current,ms):
                    # Entering or leaving a protected category is not proof
                    # of a new or deleted file. Never expose an excluded alias.
                    if (event.before or event.after).identity in hidden:
                        continue
                    updates.append(event)
                    total+=1
                    if total>=MAX_EVENTS:
                        limited=True
                        break
                verify(scope,sid)
                if stop.is_set():
                    break
                emit(Sample(ms,len(current),skipped,rates,tuple(updates)))
                previous=current
                omitted=source.omitted
                if limited or last-start>=seconds:
                    break
    except InterruptedError:
        if not stop.is_set():
            raise
    verify(scope,sid)
    return dict(scope=scope,cancelled=stop.is_set(),limited=limited)


def occupants(scope,entry,sid,stop,invoke):
    """A separate, requested snapshot of current occupants, never a writer attribution."""
    if not isinstance(scope,Scope) or not isinstance(entry,Entry):
        raise ValueError(STALE)
    if stop.is_set():
        return dict(cancelled=True,owners=[])
    verify(scope,sid)
    if scope_of(scope.root,sid,invoke)!=scope:
        raise ValueError(CHANGED)
    path=scope.root+"\\"+entry.name
    with Directory(scope) as source:
        if source.snapshot(stop)[0].get(entry.name)!=entry:
            raise ValueError(STALE)
        if stop.is_set():
            return dict(cancelled=True,owners=[])
        verify(scope,sid)
        try:
            result=invoke("file-locks",path=path,expectedAccount=sid,caller=str(os.getpid()))
        except (OSError,RuntimeError):
            raise ValueError(LOCK_ERROR) from None
        if _normal(result.get("path",""))!=_normal(path) or source.snapshot(stop)[0].get(entry.name)!=entry:
            raise ValueError(STALE)
        verify(scope,sid)
        owners=[dict(pid=str(row["pid"]),image=ntpath.basename(row["image"]))
                for row in result["rows"] if type(row.get("pid")) is int and row["pid"]>0]
        return dict(cancelled=stop.is_set(),owners=owners)


def export_csv(changes,stopped,limited,tr):
    """Export only an operation, an opaque session number, elapsed time and lengths."""
    out=StringIO(newline="")
    writer=csv.writer(out)
    writer.writerow([tr(k) for k in ("观察状态","已过毫秒","变化类型","文件编号","原字节数","现字节数")])
    ids={}
    for change in changes:
        index=ids.setdefault((change.after or change.before).identity,len(ids)+1)
        writer.writerow([tr("已停止" if stopped else "达到上限" if limited else "已结束"),
                         change.ms,tr(KINDS[change.kind]),"F%03d"%index,
                         change.before.size if change.before else "",change.after.size if change.after else ""])
    return out.getvalue().encode("utf-8-sig")
