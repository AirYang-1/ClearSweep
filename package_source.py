"""On-demand Windows x64 packages from reviewed public repositories only.

No installed-version queries. Setup lists contain catalog IDs, never URLs, hashes,
file names, commands, paths or approval state. No automatic download or launch.
"""
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as w
from dataclasses import dataclass
from http.client import HTTPException
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from desktop_account import require_account
from pinned_paths import directory, pin
from updates import local_evidence

DOWNLOAD="package-download"
OPEN="package-open"
OFFICIAL="此项提供官网入口。请在官网自行核对安装要求。"
UNSUPPORTED="当前仅支持 Windows 10 版本 2004 及以上的 x64 系统。请在官网核对。"
UNAVAILABLE="无法读取官方发布信息，请检查网络或稍后再试。"
LIMITED="GitHub 查询次数已达上限，请稍后重试。"
BAD_RELEASE="未找到唯一且带有 SHA-256 的正式安装包。请核对官网。"
EXPIRED="发布信息已过期，请重新核对。"
REDIRECT="下载地址与核准的官方来源不符，已停止。"
FAILED="下载中断，请检查网络后重试。"
FULL="本机可用空间不足，未开始下载。"
CHANGED="安装包或所在目录已变化，已停止。请检查目录后重试。"
MISMATCH="安装包大小或 SHA-256 不符，已停止。"
TRUST="未通过本机签名或发布者核验，已停止。"
ZONE="无法保留 Windows 下载来源标记，已停止。"
LOCATION="无法使用本机安装包目录。请检查权限、路径或文件占用。"
CANCELLED="已停止。继续时会从头下载当前项。"
READY="文件大小、SHA-256 和本机签名均已核对。尚未启动安装程序。"
HANDOFF="已交给 Windows 打开安装程序。请在安装窗口核对结果。"
NOT_STARTED="Windows 未确认启动安装程序，请核对当前状态。"
UNKNOWN="写入结果记录失败，请先核对实际文件和安装窗口。"
UNSAVED="无法写入操作记录，本次操作未开始。"
STALE_PART="临时文件无法安全移除，请手动检查本次下载目录。"
STOPPED="已停止本次查询。"
CHECK="正在读取官方发布信息…"
VERIFY="正在核对 SHA-256、来源标记和 Windows 签名…"
TRANSFER="正在下载安装包…"
AGAIN="正在重新核对安装包…"
MAX_MANIFEST=1024*1024
MAX_INSTALLER=512*1024*1024
PREVIEW_TTL=900
_ZONE=b"[ZoneTransfer]\r\nZoneId=3\r\n"


class Problem(ValueError):
    """Only fixed UI strings cross the worker boundary."""


@dataclass(frozen=True)
class Project:
    repo: str
    repository_id: int
    publisher: str

    @property
    def api(self):
        return "https://api.github.com/repos/"+self.repo+"/releases/latest"

    @property
    def releases(self):
        return "https://github.com/"+self.repo+"/releases"


# Only support known packaging conventions. No arbitrary repository or installer arguments.
PROJECTS={
    "notepad":Project("notepad-plus-plus/notepad-plus-plus",33014811,"NOTEPAD++"),
    "git":Project("git-for-windows/git",23216272,"Johannes Schindelin"),
    "powertoys":Project("microsoft/PowerToys",184456251,"Microsoft Corporation"),
}


def compatible():
    # Native system, independent of process architecture and inherited environment variables.
    info=(w.WORD*32)()
    ct.windll.kernel32.GetNativeSystemInfo(ct.byref(info))
    return info[0]==9 and sys.getwindowsversion().build>=19041


def _expected(key,tag):
    if type(tag) is not str or len(tag)>50:
        raise Problem(BAD_RELEASE)
    number=r"(?:0|[1-9][0-9]{0,5})"
    version=number+r"(?:\."+number+r"){1,3}"
    if key=="git":
        m=re.fullmatch(r"v("+number+r"\."+number+r"\."+number+r")\.windows\.([1-9][0-9]{0,3})",tag)
        if m:
            v=m[1]+("."+m[2] if m[2]!="1" else "")
            return v,(f"Git-{v}-64-bit.exe",)
    if re.fullmatch("v"+version,tag):
        v=tag[1:]
        if key=="notepad":
            return v,(f"npp.{v}.Installer.x64.exe",)
        if key=="powertoys":
            return v,(f"PowerToysUserSetup-{v}.0-x64.exe",f"PowerToysUserSetup-{v}-x64.exe")
    raise Problem(BAD_RELEASE)


@dataclass(frozen=True)
class Package:
    key: str
    tag: str
    version: str
    name: str
    size: int
    digest: str
    checked: float

    @property
    def url(self):
        return PROJECTS[self.key].releases+"/download/"+self.tag+"/"+self.name

    def validate(self):
        v,names=_expected(self.key,self.tag)
        if (self.version!=v or self.name not in names or type(self.size) is not int
                or not 65536<=self.size<=MAX_INSTALLER or type(self.digest) is not str
                or not re.fullmatch("[a-f0-9]{64}",self.digest)):
            raise Problem(BAD_RELEASE)
        if not compatible():
            raise Problem(UNSUPPORTED)
        if not 0<=time.monotonic()-self.checked<=PREVIEW_TTL:
            raise Problem(EXPIRED)

    def destination(self,root):
        return root/"Packages"/(self.key+"-"+self.digest[:16])/self.name


def _unique(pairs):
    data=dict(pairs)
    if len(data)!=len(pairs):
        raise Problem(BAD_RELEASE)
    return data


def parse(key,raw):
    if key not in PROJECTS or not 0<len(raw)<=MAX_MANIFEST:
        raise Problem(BAD_RELEASE)
    try:
        data=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)
    except (ValueError,RecursionError):
        raise Problem(BAD_RELEASE) from None
    if (type(data) is not dict or data.get("draft") is not False or data.get("prerelease") is not False
            or type(data.get("assets")) is not list or len(data["assets"])>500):
        raise Problem(BAD_RELEASE)
    tag=data.get("tag_name")
    version,names=_expected(key,tag)
    if data.get("html_url")!=PROJECTS[key].releases+"/tag/"+tag:
        raise Problem(BAD_RELEASE)
    hits=[a for a in data["assets"] if type(a) is dict and a.get("name") in names]
    if len(hits)!=1:
        raise Problem(BAD_RELEASE)
    a=hits[0]
    if (a.get("state")!="uploaded" or type(a.get("digest")) is not str
            or not re.fullmatch(r"sha256:[0-9a-f]{64}",a["digest"])):
        raise Problem(BAD_RELEASE)
    result=Package(key,tag,version,a["name"],a.get("size"),a["digest"][7:],time.monotonic())
    result.validate()
    if a.get("browser_download_url")!=result.url:
        raise Problem(REDIRECT)
    return result


def _allowed_redirect(pkg,target):
    if not pkg or not isinstance(target,str) or len(target)>8192 or not target.isascii() or "\\" in target:
        return False
    try:
        url=urlsplit(target)
    except ValueError:
        return False
    rid=PROJECTS[pkg.key].repository_id
    return (url.scheme=="https" and url.netloc=="release-assets.githubusercontent.com" and not url.fragment
            and bool(re.fullmatch(r"/github-production-release-asset/"+str(rid)+r"/[a-fA-F0-9-]{32,40}",url.path))
            and all(32<ord(c)<127 for c in target))


class _Redirects(HTTPRedirectHandler):
    def __init__(self,pkg):
        self.pkg=pkg

    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if (not self.pkg or req.full_url!=self.pkg.url or not _allowed_redirect(self.pkg,newurl)
                or len(headers.get_all("Location",[]))!=1):
            fp.close()
            raise Problem(REDIRECT)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


@contextmanager
def _response(key,pkg=None):
    url=pkg.url if pkg else PROJECTS[key].api
    request=Request(url,headers={"User-Agent":"ClearSweep","Accept-Encoding":"identity",
                                 "Accept":"application/octet-stream" if pkg else "application/vnd.github+json"})
    try:
        with build_opener(_Redirects(pkg)).open(request,timeout=12) as response:
            if response.geturl()!=url and not _allowed_redirect(pkg,response.geturl()):
                raise Problem(REDIRECT)
            if response.status!=200 or response.headers.get("Content-Encoding","identity").lower()!="identity":
                raise Problem(FAILED if pkg else UNAVAILABLE)
            sizes=response.headers.get_all("Content-Length",[])
            if sizes and (len(sizes)!=1 or not re.fullmatch("[0-9]{1,10}",sizes[0])
                          or (int(sizes[0])!=pkg.size if pkg else int(sizes[0])>MAX_MANIFEST)):
                raise Problem(MISMATCH if pkg else BAD_RELEASE)
            yield response
    except HTTPError as exc:
        exc.close()
        if exc.code==429 or (exc.code==403 and exc.headers and exc.headers.get("X-RateLimit-Remaining")=="0"):
            raise Problem(LIMITED) from None
        raise Problem(FAILED if pkg else UNAVAILABLE) from None
    except (URLError,HTTPException,TimeoutError,ConnectionError):
        raise Problem(FAILED if pkg else UNAVAILABLE) from None


def _stop(event,message=CANCELLED):
    if event.is_set():
        raise Problem(message)


def _blocks(reply,expected,stop,deadline,query=False):
    done=0
    while True:
        _stop(stop,STOPPED if query else CANCELLED)
        if time.monotonic()>deadline:
            raise Problem(UNAVAILABLE if query else FAILED)
        try:
            block=reply.read1(min(256*1024,expected-done+1))
        except (OSError,HTTPException):
            raise Problem(UNAVAILABLE if query else FAILED) from None
        if not block:
            break
        done+=len(block)
        if done>expected:
            raise Problem(BAD_RELEASE if query else MISMATCH)
        yield block,done
    if not query and done!=expected:
        raise Problem(MISMATCH)


def lookup(key,sid,stop):
    require_account(sid)
    if key not in PROJECTS:
        raise Problem(OFFICIAL)
    if not compatible():
        raise Problem(UNSUPPORTED)
    _stop(stop,STOPPED)
    deadline=time.monotonic()+30
    with _response(key) as reply:
        raw=b"".join(block for block,_ in _blocks(reply,MAX_MANIFEST,stop,deadline,True))
    _stop(stop,STOPPED)
    require_account(sid)
    return parse(key,raw)


# Reopen with DELETE access only for the final same-directory commit or for
# discarding our own unfinished file. Both operations bind to the verified handle.
_kernel=ct.WinDLL("kernel32",use_last_error=True)
_open=_kernel.CreateFileW
_open.restype=w.HANDLE
_open.argtypes=(w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE)
_set=_kernel.SetFileInformationByHandle
_set.restype=w.BOOL
_set.argtypes=(w.HANDLE,ct.c_int,w.LPVOID,w.DWORD)


class _Rename(ct.Structure):
    _fields_=[("flags",w.DWORD),("dir",w.HANDLE),("length",w.DWORD),("first",w.WCHAR)]


def _identity(stream):
    st=os.fstat(stream.fileno())
    if st.st_nlink!=1 or not st.st_ino or st.st_file_attributes&0x400:
        raise Problem(CHANGED)
    return st.st_dev,st.st_ino,st.st_birthtime_ns


def _move(part,identity,final=None,digest=None,stop=None,sid=None):
    if (not part.name.endswith(".exe.clearsweep-part") or (final is not None and
            (final.parent!=part.parent or part.name!=final.name+".clearsweep-part" or not digest))):
        raise Problem(CHANGED)
    handle=_open(str(part),0x80010000,0,None,3,0x00200000,None)
    if handle==w.HANDLE(-1).value:
        raise Problem(LOCATION)
    try:
        fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
    except OSError:
        ct.windll.kernel32.CloseHandle(w.HANDLE(handle))
        raise
    with os.fdopen(fd,"rb") as stream:
        if _identity(stream)!=identity:
            raise Problem(CHANGED)
        if final is None:
            data=w.BYTE(1)
            kind=4  # FileDispositionInfo, used only for our own partial download.
        else:
            import hashlib
            if hashlib.file_digest(stream,"sha256").hexdigest()!=digest:
                raise Problem(MISMATCH)
            name=str(final).encode("utf-16-le")
            data=ct.create_string_buffer(ct.sizeof(_Rename)+len(name))
            info=_Rename.from_buffer(data)
            info.length=len(name)  # zero flags: fail if the target already exists
            ct.memmove(ct.addressof(data)+_Rename.first.offset,name,len(name))
            kind=3  # FileRenameInfo
            require_account(sid)
            _stop(stop)
        if not _set(handle,kind,ct.byref(data),ct.sizeof(data)):
            raise Problem(LOCATION)


def _zone(file):
    try:
        with open(str(file)+":Zone.Identifier","rb") as src:
            if src.read(256)!=_ZONE:
                raise Problem(ZONE)
    except OSError:
        raise Problem(ZONE) from None


@contextmanager
def _area(root,pkg,create):
    final=pkg.destination(root)
    if (not root.is_absolute() or len(root.drive)!=2 or len(str(final))>218 or ".." in root.parts
            or root.name.casefold()!="clearsweep"
            or ct.windll.kernel32.GetDriveTypeW(ct.c_wchar_p(root.anchor))!=3):
        raise Problem(LOCATION)
    with directory(root,invalid=LOCATION,missing=LOCATION):
        base=final.parent.parent
        if create:
            base.mkdir(exist_ok=True)
        with pin(base,True,invalid=LOCATION,missing=LOCATION):
            if create:
                final.parent.mkdir(exist_ok=True)
            with pin(final.parent,True,invalid=LOCATION,missing=LOCATION):
                yield final


def _only(path,allow_empty=False):
    with os.scandir(path.parent) as entries:
        first=next(entries,None)
        if first is None and allow_empty:
            return False
        if first is None or first.name!=path.name or next(entries,None) is not None:
            raise Problem(CHANGED)
    return True


@dataclass(frozen=True)
class Receipt:
    pkg: Package
    identity: tuple
    fingerprint: str


def _check(path,pkg,stream):
    if os.fstat(stream.fileno()).st_size!=pkg.size:
        raise Problem(MISMATCH)
    identity=_identity(stream)
    _zone(path)
    try:
        proof=local_evidence(path)
    except (OSError,RuntimeError,ValueError):
        raise Problem(TRUST) from None
    if proof["digest"]!=pkg.digest:
        raise Problem(MISMATCH)
    if (proof["windows"]!="trusted" or proof["publisher"]!=PROJECTS[pkg.key].publisher
            or not re.fullmatch("[a-f0-9]{64}",proof["publisherId"])):
        raise Problem(TRUST)
    return Receipt(pkg,identity,proof["publisherId"])


def _copy(final,pkg,sid,stop,progress):
    if shutil.disk_usage(final.parent).free<pkg.size+10*1024*1024:
        raise Problem(FULL)
    part=final.with_name(final.name+".clearsweep-part")
    identity=None
    done=0
    try:
        require_account(sid)
        _stop(stop)
        deadline=time.monotonic()+1800
        with _response(pkg.key,pkg) as response,part.open("xb") as stream:
            identity=_identity(stream)
            try:
                with open(str(part)+":Zone.Identifier","xb") as mark:
                    mark.write(_ZONE)
            except OSError:
                raise Problem(ZONE) from None
            previous=time.monotonic()
            for data,done in _blocks(response,pkg.size,stop,deadline):
                if stream.write(data)!=len(data):
                    raise Problem(LOCATION)
                if time.monotonic()-previous>=.1 or done==pkg.size:
                    previous=time.monotonic()
                    progress(TRANSFER,done)
            stream.flush()
            os.fsync(stream.fileno())
        _stop(stop)
        progress(VERIFY,done)
        with pin(part,False,invalid=CHANGED,missing=LOCATION) as src:
            if _identity(src)!=identity:
                raise Problem(CHANGED)
            receipt=_check(part,pkg,src)
        require_account(sid)
        _only(part)
        _stop(stop)
        _move(part,identity,final,pkg.digest,stop,sid)
        identity=None
        return receipt
    finally:
        if identity:
            try:
                _move(part,identity)
            except (OSError,ValueError):
                raise Problem(STALE_PART) from None


def download(pkg,root,sid,stop,progress):
    pkg.validate()
    require_account(sid)
    _stop(stop)
    with _area(root,pkg,True) as final:
        if _only(final,allow_empty=True):
            progress(VERIFY,pkg.size)
            with pin(final,False,invalid=CHANGED,missing=LOCATION) as stream:
                result=_check(final,pkg,stream)
            require_account(sid)
            _stop(stop)
            return result
        progress(TRANSFER,0)
        result=_copy(final,pkg,sid,stop,progress)
        with pin(final,False,invalid=CHANGED,missing=LOCATION) as stream:
            if _identity(stream)!=result.identity:
                raise Problem(CHANGED)
            _zone(final)
        return result


def open_folder(pkg,root,sid):
    require_account(sid)
    with _area(root,pkg,False) as file:
        os.startfile(str(file.parent),"explore")


def _open_installer(filename):
    # Shell "open" uses normal Windows security prompts. No arguments or forced elevation.
    ole=ct.OleDLL("ole32")
    ole.CoInitializeEx(None,2)
    try:
        os.startfile(str(filename),"open",cwd=str(filename.parent))
    finally:
        ct.windll.ole32.CoUninitialize()


def launch(receipt,root,sid,stop):
    pkg=receipt.pkg
    pkg.validate()
    require_account(sid)
    _stop(stop,STOPPED)
    with _area(root,pkg,False) as final, pin(final,False,invalid=CHANGED,missing=LOCATION) as stream:
        _only(final)
        if _identity(stream)!=receipt.identity or _check(final,pkg,stream)!=receipt:
            raise Problem(CHANGED)
        # Hold directory and file handles denying rename, deletion and file writes until hand-off.
        _only(final)
        pkg.validate()
        require_account(sid)
        _stop(stop,STOPPED)
        if ct.windll.shell32.IsUserAnAdmin():
            raise Problem(NOT_STARTED)
        try:
            _open_installer(final)
        except OSError:
            raise Problem(NOT_STARTED) from None
