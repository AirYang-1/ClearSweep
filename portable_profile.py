"""An explicitly linked profile carries only UI preferences and built-in tool IDs."""
import base64
from contextlib import contextmanager
import ctypes as ct
from copy import deepcopy
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import sys
from uuid import uuid4

from PySide6.QtCore import QObject, Property, Signal, Slot

from appearance import Appearance
from config_history import _local_data
from desktop_account import require_account
from operations import settings_lock, write_atomic
from pinned_paths import directory, pin, RECALL
from windows_tools import KEYS

FOLDER="ClearSweep.Profile"
FILE="Preferences.json"
BINDING="PortableProfile.json"
PURPOSE=b"ClearSweep.PortableBinding.v1"
LIMIT=64*1024
FIELDS=("themeId","customBaseTheme","primaryColors","manualGlowColors","windowOpacity","glassOpacity",
        "glowStrength","glowEnabled","animationsEnabled","motionStrength","backdropEnabled","compactRows",
        "pressLightSpeed","dotGridStrength","fontScale","buttonShape","buttonCornerStrength","language")
SPLASH=("themeId","customBaseTheme","primaryColors","manualGlowColors","language","glowEnabled","glowStrength",
        "motionStrength","animationsEnabled","dotGridStrength")
BLOCKED="请选择本机或移动盘上的普通目录。请避开链接、云占位文件和 ClearSweep 本机数据目录。"
INVALID="便携配置无法核对。已有文件不会被覆盖，请选择其他位置。"
CHANGED="目录或配置已变化。请重新载入，或重新核对保存位置。"
FAILED="无法保存便携配置。请检查设备、写入权限和剩余空间。"
OFFLINE="便携位置不可用，正在使用本机设置。重新接入设备后请再选择该目录。"
BAD_LOCAL="本机配置无法核对，请先检查数据目录中的设置文件。"
BAD_POINTER="本机连接记录无法核对。已保留原文件，请检查本机数据目录。"
CACHE_WARNING="偏好已保存，但本机启动配色未同步。请重新连接。"
UNSAVED="当前窗口有未保存的偏好。请先重试保存，或明确放弃后切回本机。"
SAVED="便携配置已启用。此目录中的偏好会随修改保存。"
RESET="已切回本机设置。便携目录及备份均已保留。"
RESTORED="已恢复上次保存的偏好。恢复前的内容已保留为上一份。"
LOCAL="本机设置"
ACTIVE="使用便携配置"
INTRO="只携带主题、语言、动效、界面偏好和 Windows 工具收藏。壁纸、账户数据与恢复记录保留在本机。"
NOTICES={
    "reload":"重新载入当前已保存的偏好和工具收藏，放弃此窗口未保存的外观更改。不会改写配置文件。",
    "create":"将在选定位置新建独立目录并复制当前偏好。可以访问该目录的人也能查看或更改这些偏好。",
    "use":"使用已有的便携偏好并记住此位置。本机原设置保留。请只连接你信任的目录。",
    "reset":"重新使用本机原有的偏好与工具收藏。便携目录保持原样。",
    "previous":"用上一份偏好替换当前便携配置。当前内容会保留为新的上一份。",
    "discard":"放弃此窗口未保存的外观更改并切回本机。便携目录保持原样。",
}
ACTIONS={"create":"创建并启用","use":"连接配置","reset":"切回本机","previous":"恢复上一份","discard":"放弃并切回",
         "reload":"重新载入"}
ERRORS=(OSError,TypeError,ValueError,OverflowError,RecursionError)


def _message(error,default=FAILED):
    if isinstance(error,PermissionError):
        import desktop_account
        if str(error)==desktop_account.BLOCKED:
            return desktop_account.BLOCKED
    return str(error) if str(error) in (INVALID,CHANGED,BLOCKED,BAD_LOCAL,BAD_POINTER,UNSAVED) else default


def _encode(data):
    return json.dumps(data,ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2).encode("utf-8")


def _decode(raw):
    def strict(items):
        result=dict(items)
        if len(items)!=len(result):
            raise ValueError(INVALID)
        return result
    try:
        value=json.loads(raw.decode("utf-8"),object_pairs_hook=strict)
        if type(value) is not dict or type(value.get("version")) is not int or value["version"]!=1:
            raise ValueError(INVALID)
        return value
    except ERRORS:
        raise ValueError(INVALID) from None


def _subset(values):
    return {k:deepcopy(values[k]) for k in FIELDS}


def _profile(raw,expected=None):
    doc=_decode(raw)
    if (set(doc)!={"version","format","identity","appearance","pins"} or doc["format"]!="ClearSweep.Profile"
            or type(doc["identity"]) is not str or not re.fullmatch("[0-9a-f]{32}",doc["identity"])
            or (expected and doc["identity"]!=expected)):
        raise ValueError(INVALID)
    settings,pins=doc["appearance"],doc["pins"]
    if (type(pins) is not list or len(pins)>len(KEYS) or any(type(k) is not str or k not in KEYS for k in pins)
            or len(set(pins))!=len(pins) or type(settings) is not dict or set(settings)!=set(FIELDS)):
        raise ValueError(INVALID)
    for key,value in settings.items():
        valid=Appearance._validate(key,value)
        if valid is None or valid!=value:
            raise ValueError(INVALID)
    return doc


def _unpack(raw):
    # One atomic file holds both revisions. A failed save cannot rotate away the previous settings.
    data=_decode(raw)
    prior=data.pop("previous",None)
    doc=_profile(_encode(data))
    if prior is not None:
        _profile(_encode(prior),doc["identity"])
    return doc,prior


def _bytes(path,optional=False):
    try:
        info=path.lstat()
    except FileNotFoundError:
        if optional:
            return b""
        raise ValueError(INVALID) from None
    if info.st_file_attributes&RECALL or not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
        raise ValueError(BLOCKED)
    with pin(path,False,invalid=BLOCKED) as stream:
        checked=os.fstat(stream.fileno())
        if checked.st_nlink!=1 or (checked.st_dev,checked.st_ino)!=(info.st_dev,info.st_ino):
            raise ValueError(CHANGED)
        raw=stream.read(LIMIT+1)
    if not 0<len(raw)<=LIMIT:
        raise ValueError(INVALID)
    return raw


def _location(path,local):
    if (not path.is_absolute() or len(path.drive)!=2 or len(str(path))>210
            or any(p in ("..",".") or os.path.isreserved(p) or p!=p.rstrip(" .") for p in path.parts[1:])
            or ct.windll.kernel32.GetDriveTypeW(ct.c_wchar_p(path.anchor)) not in (2,3)
            or path.is_relative_to(local) or local.is_relative_to(path)):
        raise ValueError(BLOCKED)


def _stamp(path):
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_file_attributes&RECALL or not info.st_ino:
        raise ValueError(BLOCKED)
    return info.st_dev,info.st_ino,info.st_birthtime_ns


@dataclass(frozen=True)
class Snapshot:
    folder: Path
    parent: tuple
    stamp: tuple=()
    raw: bytes=b""

    @property
    def document(self):
        return _unpack(self.raw)[0]

    @property
    def previous(self):
        value=_unpack(self.raw)[1]
        return _encode(value) if value is not None else b""


def _inspect(folder,local):
    if folder.name!=FOLDER:
        raise ValueError(BLOCKED)
    _location(folder,local)
    with directory(folder.parent,invalid=BLOCKED):
        parent=_stamp(folder.parent)
        try:
            stamp=_stamp(folder)
        except FileNotFoundError:
            return Snapshot(folder,parent)
        with pin(folder,True,invalid=BLOCKED):
            if _stamp(folder)!=stamp:
                raise ValueError(CHANGED)
            raw=_bytes(folder/FILE,True)
            if raw:
                _unpack(raw)
            elif any(p.name!=".writing" for p in folder.iterdir()):
                raise ValueError(INVALID)
            return Snapshot(folder,parent,stamp,raw)


@contextmanager
def _lease(folder):
    # A zero-length exclusive handle disappears on close, including a crashed process.
    fd=os.open(folder/".writing",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_TEMPORARY|os.O_BINARY)
    try:
        yield
    finally:
        os.close(fd)


def _commit(source,local,sid,doc=None):
    """Update only the reviewed JSON profile under its pinned parent."""
    folder=source.folder
    _location(folder,local)
    with directory(folder.parent,invalid=BLOCKED):
        require_account(sid)
        if _stamp(folder.parent)!=source.parent:
            raise ValueError(CHANGED)
        if not source.stamp:
            if doc is None:
                raise ValueError(CHANGED)
            folder.mkdir()
        with pin(folder,True,invalid=BLOCKED):
            if source.stamp and _stamp(folder)!=source.stamp:
                raise ValueError(CHANGED)
            with _lease(folder):
                if source.stamp:
                    if _inspect(folder,local)!=source:
                        raise ValueError(CHANGED)
                elif any(p.name!=".writing" for p in folder.iterdir()):
                    raise ValueError(CHANGED)
                if doc is None:
                    return source
                before=source.document if source.raw else None
                _profile(_encode(doc),before["identity"] if before else None)
                if before==doc:
                    return source
                data=_encode(dict(doc,previous=before))
                if len(data)>LIMIT or _bytes(folder/FILE,True)!=source.raw:
                    raise ValueError(CHANGED)
                require_account(sid)
                write_atomic(folder/FILE,data)
                result=_inspect(folder,local)
                if result.raw!=data or source.stamp and result.stamp!=source.stamp:
                    raise ValueError(CHANGED)
                return result


def _binding(snapshot,sid):
    if not snapshot:
        return _encode(dict(version=1,portable=False))
    doc=snapshot.document
    address=dict(version=1,path=str(snapshot.folder),stamp=list(snapshot.stamp),identity=doc["identity"],sid=sid)
    protected=_local_data(_encode(address),purpose=PURPOSE)
    return _encode(dict(version=1,portable=True,target=base64.b64encode(protected).decode("ascii"),
                        **{k:doc["appearance"][k] for k in SPLASH}))


def _address(raw,sid):
    if not raw:
        return None
    try:
        doc=_decode(raw)
        if doc.get("portable") is False and set(doc)=={"version","portable"}:
            return None
        if (doc.get("portable") is not True or set(doc)!={"version","portable","target",*SPLASH}
                or not isinstance(doc["target"],str)):
            raise ValueError()
        inner=_local_data(base64.b64decode(doc["target"],validate=True),True,purpose=PURPOSE)
        data=_decode(inner)
        if (set(data)!={"version","path","stamp","identity","sid"} or data["sid"]!=sid
                or not isinstance(data["path"],str) or not isinstance(data["identity"],str)
                or not re.fullmatch("[0-9a-f]{32}",data["identity"])
                or not isinstance(data["stamp"],list) or len(data["stamp"])!=3
                or not all(type(i) is int for i in data["stamp"])):
            raise ValueError()
        return data
    except ERRORS:
        raise ValueError(BAD_POINTER) from None


def _backups(local):
    # Presence only. Never read a backup or traverse its contents.
    count=0
    try:
        if not local.exists():
            return 0
        with directory(local):
            for kind in ("Backups","FileBackups","DisabledStartupV2"):
                try:
                    _stamp(local/kind)
                    count+=1
                except FileNotFoundError:
                    pass
    except ERRORS:
        return -1
    return count


def _program():
    if getattr(sys,"frozen",False):
        host=os.environ.get("CLEARSWEEP_HOST")
        if host and Path(host).is_absolute() and Path(host).suffix.lower()==".exe":
            return Path(host).parent
    return None


@dataclass(frozen=True)
class Plan:
    action: str
    target: Snapshot | None
    preferences: bytes
    summary: int
    marker: bytes=b""


class PortableProfile(QObject):
    changed=Signal()

    def __init__(self,backend):
        super().__init__(backend)
        self.backend=backend
        self.local=backend._journal.root.parent
        self.sid=backend._session.process
        self.marker=self.local/BINDING
        self.appearance=None
        self.current=None
        self.plan=None
        self._marker=b""
        self._offline=""
        self._message=""
        self._warning=False

    def _report(self,text,warning=False):
        self._message=text
        self._warning=warning
        self.changed.emit()

    @property
    def connected(self):
        return self.current is not None

    @Property("QVariantMap",notify=changed)
    def info(self):
        action=self.plan.action if self.plan else ""
        return dict(active=self.connected,linked=self.connected or bool(self._offline),
                    name=ACTIVE if self.connected else LOCAL,available=self.appearance is not None,intro=INTRO,
                    adjacent=_program() is not None,path=str(self.current.folder) if self.current else self._offline,
                    message=self._message,warning=self._warning,previous=bool(self.current and self.current.previous),
                    pending=action,target=str(self.plan.target.folder) if self.plan and self.plan.target else str(self.local),
                    notice=NOTICES.get(action,""),button=ACTIONS.get(action,""),
                    count=self.plan.summary if self.plan else 0)

    def _ready(self):
        b=self.backend
        return (self.appearance is not None and b.page==3 and not b.busy and not b._pending
                and not b._picker.active and not b._uninstall_queue.running)

    def _read_marker(self):
        try:
            self.local.lstat()
        except FileNotFoundError:
            return b""
        with directory(self.local):
            return _bytes(self.marker,True)

    @contextmanager
    def _locked(self):
        require_account(self.sid)
        with directory(self.local.parent,invalid=BLOCKED):
            self.local.mkdir(exist_ok=True)
            with directory(self.local,invalid=BLOCKED),settings_lock(self.marker,CHANGED,timeout=0):
                if self._read_marker()!=self._marker:
                    raise ValueError(CHANGED)
                yield

    def _remember(self,snapshot):
        require_account(self.sid)
        data=_binding(snapshot,self.sid)
        write_atomic(self.marker,data)
        self._marker=data

    def _resolve(self,address):
        if not address:
            return None
        snapshot=_inspect(Path(address["path"]),self.local)
        if (not snapshot.raw or snapshot.stamp!=tuple(address["stamp"])
                or snapshot.document["identity"]!=address["identity"]):
            raise ValueError(CHANGED)
        return snapshot

    def attach(self,appearance):
        """Only main() connects a verified live session. Test previews and the account gate stay local."""
        self.appearance=appearance
        appearance.portable=self
        self.backend._windows_tools.portable=self
        try:
            require_account(self.sid)
            raw=self._read_marker()
            address=_address(raw,self.sid)
            self._marker=raw
        except ERRORS:
            self._report(BAD_POINTER,True)
            return
        if not address:
            return
        self._offline=address["path"]
        try:
            snapshot=self._resolve(address)
            require_account(self.sid)
            self._activate(snapshot,appearance._read_preferences())
        except ERRORS:
            self._report(OFFLINE,True)

    def _activate(self,snapshot,local):
        self.current=snapshot
        self._offline=""
        if snapshot:
            local.update(snapshot.document["appearance"])
        self.appearance.use_preferences(local)
        self.backend._windows_tools.reload()

    def preferences(self,values):
        return _subset(values)

    def pins(self):
        return tuple(self.current.document["pins"])

    def _edit(self,key,value):
        try:
            with self._locked():
                doc=self.current.document
                if doc[key]==value:
                    return
                doc[key]=value
                self.current=_commit(self.current,self.local,self.sid,doc)
                if key=="appearance":
                    try:
                        self._remember(self.current)
                    except ERRORS:
                        self._report(CACHE_WARNING,True)
                        return
        except ERRORS as error:
            self._report(_message(error),True)
            raise OSError(FAILED) from error
        self._report("")

    def save_pins(self,pins):
        self._edit("pins",list(pins))

    def save_appearance(self,values):
        self._edit("appearance",_subset(values))

    def _copy(self):
        local=self.appearance._read_preferences()
        tools=self.backend._windows_tools
        if self.connected:
            return self.current.document
        if _subset(local)!=_subset(self.appearance._values):
            raise ValueError(CHANGED)
        try:
            pins=tools._read()
        except ERRORS:
            raise ValueError(BAD_LOCAL) from None
        return dict(format="ClearSweep.Profile",version=1,identity=uuid4().hex,
                    appearance=_subset(local),pins=list(pins))

    def _prepare(self,action,folder=None):
        if not self._ready():
            return
        self.plan=None
        prefs=b""
        target=None
        try:
            require_account(self.sid)
            if self._read_marker()!=self._marker:
                raise ValueError(CHANGED)
            if self.appearance._dirty:
                if action!="reset":
                    raise ValueError(UNSAVED)
                action="discard"
            if folder:
                target=_inspect(folder,self.local)
                action="use" if target.raw else "create"
                if action=="create":
                    prefs=_encode(self._copy())
                    _profile(prefs)
            elif action=="previous":
                target=self.current
                if not target or not target.previous:
                    return
                prefs=target.previous
            elif not self.current and not self._offline:
                return
            self.plan=Plan(action,target,prefs,_backups(self.local))
            self._report("")
        except ERRORS as error:
            self._report(_message(error,BLOCKED),True)

    def _choose(self,folder):
        path=Path(folder)
        self._prepare("use",path if path.name==FOLDER else path/FOLDER)

    @Slot()
    def choose(self):
        if self._ready() and not self.plan:
            self.backend._picker.request("folder","选择便携目录或其上级目录",self._choose)

    @Slot()
    def adjacent(self):
        folder=_program()
        if folder and not self.plan:
            self._choose(folder)

    @Slot()
    def reset(self):
        if not self.plan:
            self._prepare("reset")

    @Slot()
    def reload(self):
        if not self._ready() or self.plan:
            return
        try:
            require_account(self.sid)
            marker=self._read_marker()
            target=self._resolve(_address(marker,self.sid))
            self.plan=Plan("reload",target,b"",_backups(self.local),marker)
            self._report("")
        except ERRORS as error:
            self._report(_message(error,OFFLINE),True)

    @Slot()
    def previous(self):
        if not self.plan:
            self._prepare("previous")

    @Slot()
    def cancel(self):
        if self.plan:
            self.plan=None
            self._report(OFFLINE if self._offline else "",bool(self._offline))

    @Slot()
    def confirm(self):
        plan,self.plan=self.plan,None
        if not plan or not self._ready():
            self.changed.emit()
            return
        try:
            require_account(self.sid)
            if self.appearance._dirty and plan.action not in ("discard","reload"):
                raise ValueError(UNSAVED)
            local=self.appearance._read_preferences()
            if plan.action=="reload":
                marker=self._read_marker()
                if marker!=plan.marker or plan.target!=self._resolve(_address(marker,self.sid)):
                    raise ValueError(CHANGED)
                require_account(self.sid)
                self._marker=marker
                self._activate(plan.target,local)
                self._report("已重新载入保存的偏好。")
                return
            with self._locked():
                if _backups(self.local)!=plan.summary:
                    raise ValueError(CHANGED)
                snapshot=None
                if plan.target:
                    doc=_profile(plan.preferences) if plan.preferences else None
                    if plan.action=="create":
                        latest=self._copy()
                        if dict(latest,identity=doc["identity"])!=doc:
                            raise ValueError(CHANGED)
                    snapshot=_commit(plan.target,self.local,self.sid,doc)
                if plan.action!="previous":
                    self._remember(snapshot)
                else:
                    try:
                        self._remember(snapshot)
                    except ERRORS:
                        self._activate(snapshot,local)
                        self._report(CACHE_WARNING,True)
                        return
            self._activate(snapshot,local)
            self._report(RESTORED if plan.action=="previous" else SAVED if snapshot else RESET)
        except ERRORS as error:
            self._report(_message(error),True)
