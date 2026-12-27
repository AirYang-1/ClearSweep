"""Known interactive applications. A command line or custom path is never an input."""
from contextlib import contextmanager
import ctypes as ct
from dataclasses import dataclass
import os
from pathlib import Path
import re
from typing import NamedTuple

import desktop_account
from pinned_paths import directory, pin
from updates import local_evidence

MISSING="在标准安装目录中未找到受支持的程序。"
AMBIGUOUS="同一软件有多个安装位置，请先核对程序来源。"
UNTRUSTED="无法核对发布者和本机签名，未开放创建。"
UNREADABLE="安装位置或文件属性无法核实。"
CHANGED="应用或入口在预览后已变化，请重新核对。"
SCOPE="此功能仅适用于当前桌面账户和本机固定磁盘。"
NO_ACCESS="无法读写入口，请检查目录、权限和文件占用。"


class Issue(ValueError):
    pass


class Program(NamedTuple):
    title: str
    relative: str
    publishers: tuple


# No arbitrary executables, interpreters, shell parameters, downloads or network paths.
MICROSOFT=("Microsoft Corporation",)
PROGRAMS={
    "edge":Program("Microsoft Edge",r"Microsoft\Edge\Application\msedge.exe",MICROSOFT),
    "chrome":Program("Google Chrome",r"Google\Chrome\Application\chrome.exe",("Google LLC",)),
    "firefox":Program("Mozilla Firefox",r"Mozilla Firefox\firefox.exe",("Mozilla Corporation",)),
    "vscode":Program("Visual Studio Code",r"Microsoft VS Code\Code.exe",MICROSOFT),
    "notepad":Program("Notepad++",r"Notepad++\notepad++.exe",("NOTEPAD++",)),
    "powertoys":Program("PowerToys",r"PowerToys\PowerToys.exe",MICROSOFT),
    "vlc":Program("VLC media player",r"VideoLAN\VLC\vlc.exe",("VideoLAN","VideoLAN Association")),
    "reader":Program("Adobe Acrobat",r"Adobe\Acrobat DC\Acrobat\Acrobat.exe",("Adobe Inc.","Adobe Systems Incorporated")),
    "paint":Program("paint.net",r"paint.net\paintdotnet.exe",("dotPDN LLC",)),
    "obs":Program("OBS Studio",r"obs-studio\bin\64bit\obs64.exe",("OBS Project","OBS Project, LLC")),
}


def _special(code):
    # SHGFP_TYPE_CURRENT, no CREATE flag. Only existing locations from the current shell.
    buf=ct.create_unicode_buffer(260)
    if ct.windll.shell32.SHGetFolderPathW(None,code,None,0,buf) or not buf.value:
        raise Issue(SCOPE)
    value=Path(buf.value)
    if (not value.is_absolute() or len(value.drive)!=2
            or ct.windll.kernel32.GetDriveTypeW(ct.c_wchar_p(value.anchor))!=3):
        raise Issue(SCOPE)
    return value


def _roots():
    return tuple(dict.fromkeys((_special(0x26),_special(0x2a))))


def guard(sid):
    desktop_account.require_account(sid)
    if ct.windll.shell32.IsUserAnAdmin():
        raise Issue(SCOPE)


def _exists(path):
    # Reject redirected ancestors before querying descendants.
    for part in (*reversed(path.parents),path):
        try:
            info=part.lstat()
        except FileNotFoundError:
            return False
        if info.st_file_attributes & (0x400|0x1000|0x40000|0x400000):
            raise Issue(UNREADABLE)
    return True


@dataclass(frozen=True)
class Candidate:
    key: str
    path: Path|None=None
    reason: str=""

    @property
    def title(self):
        return PROGRAMS[self.key].title


def candidate(key):
    if key not in PROGRAMS:
        raise Issue(MISSING)
    app=PROGRAMS[key]
    try:
        options=[root/app.relative for root in _roots()]
        files=[path for path in options if _exists(path)]
        if len(files)!=1:
            return Candidate(key,reason=AMBIGUOUS if files else MISSING)
        path=files[0]
        if not path.is_file() or len(str(path))>230 or any(c in str(path) for c in ('"','%','\n','\r')):
            return Candidate(key,reason=UNREADABLE)
        return Candidate(key,path)
    except (OSError,ValueError):
        return Candidate(key,reason=UNREADABLE)


@dataclass(frozen=True)
class Identity:
    key: str
    path: Path
    digest: str
    publisher: str
    fingerprint: str
    file: tuple


@contextmanager
def verified(key,sid):
    guard(sid)
    entry=candidate(key)
    if not entry.path:
        raise Issue(entry.reason)
    path=entry.path
    with directory(path.parent,invalid=UNREADABLE,missing=UNREADABLE),pin(
            path,False,invalid=UNREADABLE,missing=UNREADABLE) as stream:
        info=os.fstat(stream.fileno())
        if (not 0<info.st_size<=700*1024*1024 or not info.st_ino or info.st_nlink!=1):
            raise Issue(UNREADABLE)
        try:
            proof=local_evidence(path)
        except (OSError,ValueError,RuntimeError):
            raise Issue(UNTRUSTED) from None
        if (proof.get("windows")!="trusted" or proof.get("publisher") not in PROGRAMS[key].publishers
                or not all(re.fullmatch("[0-9a-f]{64}",proof.get(k,"")) for k in ("digest","publisherId"))):
            raise Issue(UNTRUSTED)
        guard(sid)
        yield Identity(key,path,proof["digest"],proof["publisher"],proof["publisherId"],
                       (info.st_dev,info.st_ino,info.st_birthtime_ns))


def label(value):
    # Keep the application's real name visible even when the user adds a label.
    if type(value) is not str or (value and (len(value)>24 or not re.fullmatch(
            r"[a-zA-Z0-9\u4e00-\u9fff\u3041-\u30ff _-]+",value) or value!=value.strip())):
        raise Issue("备注最多 24 个字，可用中文、日文、英文、数字、空格、连字符和下划线。")
    return value
