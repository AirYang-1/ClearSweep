"""Visible, reversible shortcuts in the current user's Windows Startup folder.

Only create for the fixed catalog in entry_targets. Editing changes the optional
label only. Disabling and restoring go through the existing StartupStore.
"""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
from dataclasses import dataclass
from uuid import uuid4
import winreg

from PySide6.QtCore import QFile, QFileInfo
from config_history import _local_data
from pinned_paths import directory, discard_staged, pin, rename_new
import entry_targets as targets
from entry_targets import PROGRAMS, Issue, CHANGED, SCOPE, NO_ACCESS


CREATE="create-startup-link"
EDIT="edit-startup-link"
CONFLICT="同名入口或其他启动方式已存在，保留原有项目。"
DISABLED="此软件有已禁用的启动项。请先到已禁用备份核对。"
WINDOWS="系统已有这条启动记录的状态标记。请在 Windows 启动应用中核对。"
FOREIGN="该快捷方式不属于本账户创建的入口，或内容已变化。"
INCOMPLETE="启动项尚未完整读取，请先刷新启动管理。"
NO_CHANGE="备注没有变化。"
UNKNOWN="无法核实写入结果，请刷新启动项后再操作。"
ADDED="已创建登录启动快捷方式。可在启动管理中禁用和恢复。"
EDITED="已更改快捷方式备注，启动目标保持不变。"
PURPOSE=b"ClearSweep.UserStartupLink.1"
STREAM=":ClearSweep.Entry"
MAX_LINK=131072


def folders():
    return targets._special(0x07),targets._special(0x18)


def _prefix(key):
    return "ClearSweep - "+PROGRAMS[key].title


def filename(key,note):
    note=targets.label(note)
    return _prefix(key)+(" ["+note+"]" if note else "")+".lnk"


def note_for(key,name):
    if name==filename(key,""):
        return ""
    note=name[len(_prefix(key))+2:-5]
    if not note or name!=filename(key,note):
        raise Issue(FOREIGN)
    return note


def _matching(key,name):
    return name.casefold().startswith(_prefix(key).casefold()) and name.lower().endswith(".lnk")


def _other_name(key,name):
    program=PROGRAMS[key]
    return Path(name).stem.casefold() in {program.title.casefold(),Path(program.relative).stem.casefold()}


def _windows_mark(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder",
                0,winreg.KEY_QUERY_VALUE|winreg.KEY_WOW64_64KEY) as key:
            winreg.QueryValueEx(key,name)
            return True
    except FileNotFoundError:
        return False


def _listing(folder):
    names=[]
    with os.scandir(folder) as listing:
        for index,item in enumerate(listing):
            if index>=1024:
                raise Issue(INCOMPLETE)
            if item.name.lower().endswith(".lnk"):
                names.append(item.name)
    return names


def inventory(rows,complete):
    """Freeze the current-account view, including deliberately disabled backups."""
    if not complete:
        raise Issue(INCOMPLETE)
    return tuple((str(row.get("name","")),str(row.get("command","")),bool(row.get("disabled")))
                 for row in rows)


def _busy(key,app,previous,inventory):
    for name,command,disabled in inventory:
        if _matching(key,name) and disabled:
            return DISABLED
        if previous and previous.name.casefold()==name.casefold() and str(previous).casefold()==command.casefold():
            continue
        if _other_name(key,name) or (app.path and str(app.path).casefold() in command.casefold()):
            return DISABLED if disabled else CONFLICT
    return ""


def _digest(stream):
    st=os.fstat(stream.fileno())
    if st.st_nlink!=1 or not st.st_ino or not 76<=st.st_size<=MAX_LINK:
        raise Issue(FOREIGN)
    data=stream.read(MAX_LINK+1)
    if len(data)!=st.st_size or data[:4]!=b"L\x00\x00\x00":
        raise Issue(FOREIGN)
    return hashlib.sha256(data).hexdigest(),(st.st_dev,st.st_ino,st.st_birthtime_ns)


def _claim(sid,key,link_hash,app):
    return "\n".join(("1",sid,key,link_hash,str(app))).encode("utf-8")


def _owner(path,sid,key,app):
    if not app:
        raise Issue(FOREIGN)
    try:
        with pin(path,False) as stream,open(str(path)+STREAM,"rb") as marker:
            digest,identity=_digest(stream)
            data=marker.read(4097)
            if len(data)>4096 or _local_data(data,True,purpose=PURPOSE)!=_claim(sid,key,digest,app):
                raise Issue(FOREIGN)
    except (OSError,ValueError):
        raise Issue(FOREIGN) from None
    return digest,identity


@dataclass(frozen=True)
class Item:
    app: targets.Candidate
    reason: str
    before: Path|None=None
    note: str=""
    ownership: tuple=()


def _inspect(key,sid,user,common,rows):
    app=targets.candidate(key)
    try:
        owned=[name for name in user[1] if _matching(key,name)]
        if (len(owned)>1 or any(_matching(key,n) for n in common)
                or any(_other_name(key,n) for n in common+user[1])):
            return Item(app,CONFLICT)
        path=user[0]/owned[0] if owned else None
        issue=_busy(key,app,path,rows)
        if issue:
            return Item(app,issue,path)
        if not path:
            return Item(app,app.reason)
        note=note_for(key,path.name)
        ownership=_owner(path,sid,key,app.path)
        if _windows_mark(path.name):
            return Item(app,WINDOWS,path,note,ownership)
        return Item(app,app.reason,path,note,ownership)
    except (ValueError,OSError):
        return Item(app,FOREIGN)


def collect(sid,rows):
    targets.guard(sid)
    user,shared=folders()
    with directory(user),directory(shared):
        current,common=(user,_listing(user)),_listing(shared)
        data=[_inspect(key,sid,current,common,rows) for key in PROGRAMS]
    targets.guard(sid)
    return [item for item in data if item.app.path or item.reason!=targets.MISSING]


@dataclass(frozen=True)
class Plan:
    app: targets.Identity
    item: Item
    destination: Path
    label: str
    folder_id: tuple

    @property
    def action(self):
        return EDIT if self.item.before else CREATE


def _preview(user,common,identity,sid,note,rows):
    key=identity.key
    current=_inspect(key,sid,(user,_listing(user)),_listing(common),rows)
    if current.reason:
        raise Issue(current.reason)
    if current.app.path!=identity.path:
        raise Issue(CHANGED)
    name=filename(key,note)
    path=user/name
    if len(str(path))>245:
        raise Issue(NO_ACCESS)
    if current.before==path:
        raise Issue(NO_CHANGE)
    if _windows_mark(name):
        raise Issue(WINDOWS)
    if targets._exists(path):
        raise Issue(CONFLICT)
    info=user.stat()
    return Plan(identity,current,path,note,(info.st_dev,info.st_ino,info.st_birthtime_ns))


def preview(key,note,sid,rows):
    targets.label(note)
    with targets.verified(key,sid) as identity:
        user,common=folders()
        with directory(user),directory(common):
            return _preview(user,common,identity,sid,note,rows)


@contextmanager
def _prepare(root,sid,plan):
    if plan.item.before:
        yield plan.item.before,plan.item.ownership
        return
    # Keep incomplete links outside Startup. The verified link is renamed without replacement.
    if (root.drive.casefold()!=plan.destination.drive.casefold() or root.name.casefold()!="clearsweep"
            or not root.is_absolute() or ".." in root.parts):
        raise Issue(SCOPE)
    work=root/("Entry-"+uuid4().hex)
    out=work/"app.lnk"
    with directory(root):
        work.mkdir()
        identity=None
        try:
            with pin(work,True):
                if not QFile.link(str(plan.app.path),str(out)):
                    raise Issue(NO_ACCESS)
                with pin(out,False) as stream:
                    digest,identity=_digest(stream)
                    if Path(QFileInfo(str(out)).symLinkTarget())!=plan.app.path:
                        raise Issue(CHANGED)
                data=_local_data(_claim(sid,plan.app.key,digest,plan.app.path),purpose=PURPOSE)
                with open(str(out)+STREAM,"xb") as marker:
                    marker.write(data)
                receipt=_owner(out,sid,plan.app.key,plan.app.path)
                if receipt!=(digest,identity):
                    raise Issue(CHANGED)
                yield out,receipt
        finally:
            # Only remove our own inert staging file, never a replacement or a Startup file.
            try:
                if identity:
                    with pin(work,True),pin(out,False,for_move=True) as stream:
                        if _digest(stream)==(digest,identity):
                            discard_staged(stream,error=NO_ACCESS)
            except (OSError,ValueError):
                pass
            try:
                work.rmdir()
            except OSError:
                pass


def commit(plan,root,sid,rows):
    with targets.verified(plan.app.key,sid) as app:
        user,common=folders()
        with directory(user),directory(common):
            if app!=plan.app or plan!=_preview(user,common,app,sid,plan.label,rows):
                raise Issue(CHANGED)
            with _prepare(root,sid,plan) as (before,receipt):
                if plan!=_preview(user,common,app,sid,plan.label,rows):
                    raise Issue(CHANGED)
                with pin(before,False,for_move=True,invalid=CHANGED,missing=CHANGED) as stream:
                    if _digest(stream)!=receipt:
                        raise Issue(CHANGED)
                    targets.guard(sid)
                    rename_new(stream,plan.destination,error=CONFLICT)
            try:
                if _owner(plan.destination,sid,app.key,app.path)!=receipt:
                    raise Issue(UNKNOWN)
                targets.guard(sid)
            except (OSError,ValueError):
                raise Issue(UNKNOWN) from None
            return EDITED if plan.item.before else ADDED
