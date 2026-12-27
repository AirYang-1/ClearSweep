"""Inspect saved PATH entries; remove or reinstate one verified literal duplicate at a time."""
import ctypes as ct
from ctypes import wintypes as w
from dataclasses import dataclass
import json
import os
from pathlib import Path
import winreg as reg

import config_history
import desktop_account
import path_check
from pinned_paths import directory, pin
import user_registry as registry
import windows_tools

CLEAN="deduplicate-user-path"
RESTORE="restore-user-path"
PURPOSE=b"ClearSweep.PathBackup.1"
SCOPE="只核对当前桌面账户和本机 PATH。"
FAILED="无法完整读取 PATH，请重新核对或打开系统属性。"
PARTIAL="部分 PATH 未能读取，当前结果仅供查看。"
CHANGED="用户 PATH 或目录在预览后已变化，未覆盖当前值。"
NOT_READY="该条目不满足移除条件。只允许处理当前用户中原文相同的重复目录。"
NO_BACKUP="没有与当前用户 PATH 完全匹配的可恢复备份。"
DAMAGED="无法核对已有备份，请检查账户、文件和当前 PATH。"
NO_LOG="未能保存操作记录或原值备份，未修改 PATH。"
UNCONFIRMED="提交后无法核实结果。请重新读取 PATH 和备份，暂勿重复操作。"
COMPLETED="已保留第一处目录，原值已备份。请重新打开使用 PATH 的程序。"
RECOVERED="已恢复原来的用户 PATH。请重新打开使用 PATH 的程序。"
NOTIFY="用户 PATH 已保存，未能确认环境变更通知。请重新登录后核对。"
OPEN_ERROR="无法打开系统属性，请在 Windows 中搜索「环境变量」。"
AVAILABLE="目录存在"
ABSENT="目录缺失"
MIXED="无法核对目录"
VARIABLE="变量未展开"
BLANK="空白条目"
DUPLICATE="重复目录"
ONLY="仅当前用户范围内、原文相同且可确认存在的重复目录可移除。"
MATCH="与其他条目指向同一位置。保留不同写法和系统范围的条目。"
UNKNOWN="不访问网络路径、不可用的驱动器或未知变量，保留原值。"
GONE="设备、软件或配置变化后该目录可能恢复，请先核对来源。"
SYSTEM="系统 PATH 影响所有账户，ClearSweep 仅提供查看。"


class Issue(ValueError):
    pass


def guard(sid):
    desktop_account.require_account(sid)
    if ct.windll.shell32.IsUserAnAdmin():
        raise Issue(SCOPE)


def properties(sid):
    guard(sid)
    try:
        os.startfile(str(windows_tools._system_directory()/"SystemPropertiesAdvanced.exe"))
    except OSError:
        raise Issue(OPEN_ERROR) from None


@dataclass(frozen=True)
class Value:
    raw: str
    kind: int
    revision: int

    @property
    def parts(self):
        return self.raw.split(";") if self.raw else []


def _value(tx,system):
    value=path_check.stored_path(tx,system,snapshot=True)
    if value is None:
        return Value("",0,0)
    result=Value(*value)
    if len(result.parts)>1024:
        raise Issue(FAILED)
    return result


@dataclass(frozen=True)
class Row:
    system: bool
    index: int
    raw: str
    expanded: str
    state: str
    repeat: str
    writable: bool
    reason: str

    @property
    def key(self):
        return ("s" if self.system else "u")+str(self.index)

    def view(self):
        local=self.expanded if self.state in (AVAILABLE,ABSENT) else ""
        short=Path(local.strip('"')).parts[1:] if local else ()
        return dict(key=self.key,system=self.system,number=self.index+1,raw=self.raw,
                    expanded=self.expanded,state=self.state,reason=self.reason,canRemove=self.writable,
                    repeatScope=("系统 PATH" if self.repeat.startswith("s") else "用户 PATH") if self.repeat else "",
                    repeat=int(self.repeat[1:])+1 if self.repeat else 0,
                    name="\\".join(short[-2:]) or self.raw)


def _parse(value):
    # A quote spanning a delimiter makes that string ambiguous: inspect only.
    return all((not part.count('"') or (part.count('"')==2 and part[0]==part[-1]=='"'))
               and not any(ord(c)<32 for c in part) for part in value.parts)


def _probe(raw,kind):
    if not raw.strip():
        return "",BLANK,""
    expanded=path_check.expand(raw) if kind==reg.REG_EXPAND_SZ else raw
    if "%" in expanded:
        return expanded,VARIABLE,""
    if raw!=raw.strip():
        return expanded,MIXED,""
    try:
        path=path_check.local_directory(expanded)
    except (ValueError,OSError):
        return expanded,MIXED,""
    if path is None:
        return expanded,ABSENT,str(path_check.location(expanded)).casefold()
    return expanded,AVAILABLE,str(path).casefold()


def analyze(user,system,partial=False):
    rows=[]
    seen={}
    for machine,value in ((True,system),(False,user)):
        exact={}
        valid=_parse(value)
        for i,raw in enumerate(value.parts):
            key=("s" if machine else "u")+str(i)
            expanded,state,normal=_probe(raw,value.kind) if valid else ("",MIXED,"")
            same=exact.get(raw,"") if raw.strip() else ""
            repeat=same or (seen.get(normal,"") if normal else "")
            writable=bool(not machine and not partial and same and state==AVAILABLE and valid)
            reason=(PARTIAL if partial else SYSTEM if machine else
                    ONLY if writable else UNKNOWN if state in (BLANK,MIXED,VARIABLE) else
                    GONE if state==ABSENT else MATCH if repeat else ONLY)
            rows.append(Row(machine,i,raw,expanded,state,repeat,writable,reason))
            if normal:
                seen.setdefault(normal,key)
            exact.setdefault(raw,key)
    return tuple(rows)


@dataclass(frozen=True)
class Snapshot:
    user: Value
    system: Value
    rows: tuple
    partial: bool=False


def collect(sid):
    guard(sid)
    values=[]
    for machine in (False,True):
        try:
            with registry.Transaction(sid) as tx:
                values.append(_value(tx,machine))
        except (OSError,ValueError):
            values.append(None)
    if all(v is None for v in values):
        raise Issue(FAILED)
    partial=None in values
    user,system=(v or Value("",0,0) for v in values)
    rows=analyze(user,system,partial)
    guard(sid)
    return Snapshot(user,system,rows,partial)


@dataclass(frozen=True)
class Plan:
    current: Value
    desired: str
    index: int
    first: int
    backup: str=""

    @property
    def restore(self):
        return bool(self.backup)

    @property
    def before(self):
        return self.desired if self.restore else self.current.raw

    @property
    def after(self):
        return self.current.raw if self.restore else self.desired

    @property
    def action(self):
        return RESTORE if self.restore else CLEAN


def _removal(value,index):
    parts=value.parts
    if type(index)!=int or not 0<index<len(parts) or not _parse(value):
        raise Issue(NOT_READY)
    raw=parts[index]
    first=parts.index(raw)
    if first==index or _probe(raw,value.kind)[1]!=AVAILABLE:
        raise Issue(NOT_READY)
    return Plan(value,";".join(parts[:index]+parts[index+1:]),index,first)


def preview(sid,snapshot,key):
    guard(sid)
    if not snapshot or snapshot.partial:
        raise Issue(PARTIAL)
    row=next((r for r in snapshot.rows if r.key==key),None)
    if not row or not row.writable or row.system:
        raise Issue(NOT_READY)
    with registry.Transaction(sid) as tx:
        if _value(tx,False)!=snapshot.user:
            raise Issue(CHANGED)
    return _removal(snapshot.user,row.index)


def _folder(journal):
    root=journal.root.parent/"Backups"/"Path"
    config_history.require_local(root)
    return root


def _record(folder,identity):
    if type(identity)!=str or not config_history.ID.fullmatch(identity):
        raise Issue(DAMAGED)
    return folder/(identity+".cspath")


def _read(folder,identity,sid,current):
    with pin(_record(folder,identity),False) as stream:
        if os.fstat(stream.fileno()).st_nlink!=1:
            raise Issue(DAMAGED)
        data=stream.read(512*1024+1)
    if len(data)>512*1024:
        raise Issue(DAMAGED)
    scope=json.loads(config_history._local_data(data,True,purpose=PURPOSE))
    if (not isinstance(scope,dict) or scope.get("account")!=sid or scope.get("id")!=identity
            or scope.get("version")!=1 or scope.get("kind") not in (reg.REG_SZ,reg.REG_EXPAND_SZ)
            or type(scope.get("before"))!=str or type(scope.get("after"))!=str):
        raise Issue(DAMAGED)
    if scope["after"]!=current.raw or scope["kind"]!=current.kind:
        return None
    value=Value(scope["before"],current.kind,0)
    plan=_removal(value,scope.get("index"))
    if plan.after!=current.raw:
        raise Issue(DAMAGED)
    return Plan(current,value.raw,plan.index,plan.first,identity)


def recovery(sid,journal,snapshot):
    guard(sid)
    if not snapshot or snapshot.partial:
        raise Issue(PARTIAL)
    with registry.Transaction(sid) as tx:
        if _value(tx,False)!=snapshot.user:
            raise Issue(CHANGED)
    root=_folder(journal)
    if not root.exists():
        raise Issue(NO_BACKUP)
    with directory(root):
        names=[]
        with os.scandir(root) as files:
            for entry in files:
                if entry.name.endswith(".cspath"):
                    names.append(entry.name[:-7])
                if len(names)>4096:
                    raise Issue(DAMAGED)
        invalid=False
        for identity in sorted(names,reverse=True)[:128]:
            try:
                result=_read(root,identity,sid,snapshot.user)
            except (OSError,ValueError,TypeError,RecursionError):
                invalid=True
                continue
            if result:
                return result
    raise Issue(DAMAGED if invalid else NO_BACKUP)


def _backup(sid,journal,record,plan):
    root=_folder(journal)
    identity=record["id"]
    value=dict(version=1,account=sid,id=identity,kind=plan.current.kind,index=plan.index,
               before=plan.before,after=plan.after)
    raw=json.dumps(value,ensure_ascii=False,separators=(",",":")).encode("utf-8")
    data=config_history._local_data(raw,purpose=PURPOSE)
    if len(data)>512*1024:
        raise Issue(NO_LOG)
    with directory(root.parent.parent):
        root.parent.mkdir(exist_ok=True)
        with pin(root.parent,True):
            root.mkdir(exist_ok=True)
            with pin(root,True):
                with _record(root,identity).open("xb") as stream:
                    if stream.write(data)!=len(data):
                        raise Issue(NO_LOG)
                    stream.flush()
                    os.fsync(stream.fileno())
                check=Value(plan.after,plan.current.kind,0)
                if _read(root,identity,sid,check)!=Plan(check,plan.before,plan.index,plan.first,identity):
                    raise Issue(NO_LOG)


def _notify():
    send=ct.WinDLL("user32",use_last_error=True).SendMessageTimeoutW
    send.restype=ct.c_ssize_t
    send.argtypes=(w.HWND,w.UINT,w.WPARAM,w.LPCWSTR,w.UINT,w.UINT,ct.POINTER(ct.c_size_t))
    result=ct.c_size_t()
    return bool(send(0xffff,0x001a,0,"Environment",0x0002,100,ct.byref(result)))


def _apply(sid,journal,plan,record):
    guard(sid)
    with registry.Transaction(sid) as tx:
        if _value(tx,False)!=plan.current:
            raise Issue(CHANGED)
    try:
        if plan.restore:
            root=_folder(journal)
            with directory(root):
                if plan!=_read(root,plan.backup,sid,plan.current):
                    raise Issue(DAMAGED)
        else:
            try:
                current=_removal(plan.current,plan.index)
            except Issue:
                raise Issue(CHANGED) from None
            if plan!=current:
                raise Issue(CHANGED)
            _backup(sid,journal,record,plan)
    except Issue as error:
        if str(error)==CHANGED:
            raise
        raise Issue(DAMAGED if plan.restore else NO_LOG) from None
    except (OSError,ValueError,TypeError,RecursionError):
        raise Issue(DAMAGED if plan.restore else NO_LOG) from None
    try:
        with registry.Transaction(sid) as tx:
            if _value(tx,False)!=plan.current:
                raise Issue(CHANGED)
            before=Value(plan.before,plan.current.kind,0)
            verify=_removal(before,plan.index)
            if verify.after!=plan.after or verify.first!=plan.first:
                raise Issue(CHANGED)
            tx.replace_path(plan.current.raw,plan.desired,plan.current.kind,plan.current.revision)
            guard(sid)
            tx.commit()
    except (OSError,ValueError):
        raise Issue(CHANGED) from None
    try:
        guard(sid)
        with registry.Transaction(sid) as tx:
            saved=_value(tx,False)
            if saved.kind!=plan.current.kind or saved.raw!=plan.desired:
                raise Issue(UNCONFIRMED)
    except (OSError,ValueError):
        raise Issue(UNCONFIRMED) from None
    try:
        if not _notify():
            return NOTIFY
    except OSError:
        return NOTIFY
    return RECOVERED if plan.restore else COMPLETED


def commit(sid,journal,plan):
    guard(sid)
    if not isinstance(plan,Plan):
        raise Issue(NOT_READY)
    try:
        config_history.require_local(journal.root)
        record=journal.start(plan.action,{},dict(name="PATH"),plan.backup)
        record["account"]=sid
    except (OSError,ValueError):
        raise Issue(NO_LOG) from None
    try:
        message=_apply(sid,journal,plan,record)
    except (OSError,ValueError) as error:
        message=str(error) if isinstance(error,Issue) else FAILED
        try:
            journal.complete(record,dict(unverified=message==UNCONFIRMED),message)
        except (OSError,ValueError):
            pass
        raise Issue(message) from None
    try:
        journal.complete(record,dict(message=message),"")
    except (OSError,ValueError):
        raise Issue(UNCONFIRMED) from None
    return message
