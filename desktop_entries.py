"""Manage only ClearSweep's own visible, argument-free, per-user Shell entries."""
import base64
from contextlib import contextmanager
import ctypes as ct
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import winreg as reg

from config_history import _local_data
import entry_targets as targets
from entry_targets import PROGRAMS, Issue, CHANGED
import path_check
import user_registry as store

MENU="menu"
ALIAS="alias"
MODES=(MENU,ALIAS)
PURPOSE=b"ClearSweep.DesktopEntry.1"
MARK="ClearSweepEntry"
CONFLICT="入口已占用或无法核实归属。已保留已有登记。"
DAMAGED="登记与创建记录不符，无法从这里撤回。"
BUSY="运行别名与已有文件、程序或登记重名，请换个名称。"
UNSURE="无法完整核对本机搜索路径，暂时不能创建运行别名。"
INCOMPLETE="无法完整核对桌面入口，请重新读取。"
INVALID="别名后缀限 1 至 16 位小写字母、数字或连字符，以字母开头。"
ADDED="已创建桌面菜单。可在桌面空白处右键查看，部分系统需展开「显示更多选项」。"
REGISTERED="已创建运行别名。按 Win+R 输入上方别名即可使用。"
REMOVED="已撤回本账户创建的入口，程序文件未变动。"
UNKNOWN="提交后未能核对登记，请重新读取入口状态。"
TERMINAL=r"shell:AppsFolder\Microsoft.WindowsTerminal_8wekyb3d8bbwe!App"
NO_TERMINAL="无法打开 Windows 终端稳定版，请在开始菜单中核对安装情况。"


def terminal(sid):
    """Launch the installed, packaged Terminal. Supply no command or profile."""
    targets.guard(sid)
    try:
        os.startfile(TERMINAL)
    except OSError:
        raise Issue(NO_TERMINAL) from None


def _base(mode):
    if mode not in MODES:
        raise Issue(CHANGED)
    return store.MENU if mode==MENU else store.APPS


def _parents(mode):
    return store.BASES[:2] if mode==MENU else (store.APPS,)


def name(mode,key,note):
    if key not in PROGRAMS or mode not in MODES:
        raise Issue(CHANGED)
    if mode==MENU:
        return "ClearSweep · "+PROGRAMS[key].title+(" ["+note+"]" if targets.label(note) else "")
    if type(note) is not str or not re.fullmatch(r"[a-z][a-z0-9-]{0,15}",note):
        raise Issue(INVALID)
    return "cs-"+note


def _key(mode,key,note):
    label=name(mode,key,note)
    return _base(mode)+"\\"+("ClearSweep.App."+key if mode==MENU else label+".exe")


def _shape(mode,key,note,target,marker):
    if mode==MENU:
        quoted='"'+str(target)+'"'
        return ({"MUIVerb":name(mode,key,note),"NeverDefault":"","Icon":quoted+",0",MARK:marker},
                {"":quoted})
    return {"":str(target),MARK:marker},None


def _seal(mode,identity,note,sid,mask):
    fields=[mode,sid,identity.key,note,str(identity.path),identity.digest,identity.publisher,identity.fingerprint,mask]
    data=json.dumps(fields,ensure_ascii=False,separators=(",",":")).encode()
    return base64.b64encode(_local_data(data,purpose=PURPOSE)).decode("ascii")


@dataclass(frozen=True)
class Receipt:
    app: targets.Identity
    note: str
    mask: int
    marker: str
    times: tuple


def _matches(handle,values,children):
    count,total,timestamp=reg.QueryInfoKey(handle)
    if count!=children or total!=len(values) or not all(store.read_string(handle,k)==v for k,v in values.items()):
        raise Issue(DAMAGED)
    return timestamp


def _owned(tx,path,mode,sid):
    with tx.open(path) as root:
        if root is None:
            raise Issue(CHANGED)
        marker=store.read_string(root,MARK)
        if not marker:
            raise Issue(CONFLICT)
        decoded=_local_data(base64.b64decode(marker,validate=True),True,purpose=PURPOSE)
        kind,account,key,note,location,digest,publisher,cert,mask=json.loads(decoded)
        if (kind!=mode or account!=sid or key not in PROGRAMS or path!=_key(mode,key,note)
                or type(mask)!=int or not 0<=mask<(1<<len(_parents(mode)))
                or location not in [str(p/PROGRAMS[key].relative) for p in targets._roots()]
                or publisher not in PROGRAMS[key].publishers
                or not all(re.fullmatch("[a-f0-9]{64}",s) for s in (digest,cert))):
            raise Issue(DAMAGED)
        app=targets.Identity(key,Path(location),digest,publisher,cert,())
        values,command=_shape(mode,key,note,app.path,marker)
        times=[_matches(root,values,int(bool(command)))]
        if command:
            with tx.open(path+r"\command") as child:
                if child is None:
                    raise Issue(DAMAGED)
                times.append(_matches(child,command,0))
        return Receipt(app,note,mask,marker,tuple(times))


@dataclass(frozen=True)
class Item:
    app: targets.Candidate
    reason: str
    before: str=""
    note: str=""
    ownership: Receipt|None=None


def _names(tx,mode):
    result=[]
    base=_base(mode)
    with tx.open(base) as root:
        if root is None:
            return []
        total=reg.QueryInfoKey(root)[0]
        if total>4096:
            raise Issue(INCOMPLETE)
        for i in range(total):
            leaf=reg.EnumKey(root,i)
            if leaf.casefold().startswith("clearsweep.app." if mode==MENU else "cs-"):
                result.append(base+"\\"+leaf)
                if len(result)>128:
                    raise Issue(INCOMPLETE)
    return result


def _in_use(tx,path):
    for root,view in ((store.USER,store.NATIVE),(store.USER,store.WOW),
                      (store.MACHINE,store.NATIVE),(store.MACHINE,store.WOW)):
        with tx.open(path,root,view) as handle:
            if handle is not None:
                return True
    return False


def _inventory(tx,mode,sid):
    # A damaged fixed menu entry blocks that program. Unrelated cs-* aliases
    # are never considered ours and remain protected by the exact-name check.
    found={}
    for path in _names(tx,mode):
        try:
            proof=_owned(tx,path,mode,sid)
        except (ValueError,OSError,TypeError):
            if mode==MENU:
                found[path.rsplit(".",1)[-1].casefold()]=None
            continue
        key=proof.app.key
        found[key]=(path,proof) if key not in found else None
    return found


def _inspect(tx,mode,key,found):
    note=key if mode==ALIAS else ""
    if key in found:
        if found[key] is None:
            return Item(targets.Candidate(key),DAMAGED)
        path,record=found[key]
        return Item(targets.Candidate(key,record.app.path),"","HKCU\\"+path,record.note,record)
    app=targets.candidate(key)
    if mode==MENU and app.path and _in_use(tx,_key(mode,key,note)):
        return Item(app,CONFLICT)
    return Item(app,app.reason,note=note)


def collect(mode,sid):
    targets.guard(sid)
    with store.Transaction(sid) as tx:
        found=_inventory(tx,mode,sid)
        items=[_inspect(tx,mode,key,found) for key in PROGRAMS]
    targets.guard(sid)
    return [item for item in items if item.app.path or item.reason!=targets.MISSING]


@dataclass(frozen=True)
class Plan:
    mode: str
    item: Item
    app: targets.Identity
    label: str
    path: str
    mask: int

    @property
    def destination(self):
        return "HKCU\\"+self.path

    @property
    def action(self):
        return ("remove-" if self.item.ownership else "add-")+"desktop-"+self.mode


def _check_alias(tx,mode,path,key,note):
    if _in_use(tx,path):
        raise Issue(BUSY if mode==ALIAS else CONFLICT)
    if mode==ALIAS:
        try:
            busy=path_check.occupied(tx,name(mode,key,note))
        except (OSError,ValueError,KeyError):
            raise Issue(UNSURE) from None
        if busy:
            raise Issue(BUSY)


@contextmanager
def _review(mode,key,note,sid,old):
    path=_key(mode,key,note)
    if old.ownership:
        if old.before!="HKCU\\"+path or note!=old.ownership.note or key!=old.ownership.app.key:
            raise Issue(CHANGED)
        yield old.ownership.app,path
    else:
        with targets.verified(key,sid) as identity:
            yield identity,path


def _current(tx,mode,key,note,sid,old,identity,path):
    now=_inspect(tx,mode,key,_inventory(tx,mode,sid))
    if now.reason or old!=now or now.app.path!=identity.path:
        raise Issue(CHANGED)
    if now.ownership:
        mask=now.ownership.mask
    else:
        _check_alias(tx,mode,path,key,note)
        mask=0
        for i,parent in enumerate(_parents(mode)):
            with tx.open(parent) as handle:
                if handle is None:
                    mask|=1<<i
    return Plan(mode,now,identity,note,path,mask)


def preview(mode,key,note,sid,item):
    targets.guard(sid)
    if not item or item.app.key!=key or item.reason:
        raise Issue(CHANGED)
    with _review(mode,key,note,sid,item) as (identity,path),store.Transaction(sid) as tx:
        plan=_current(tx,mode,key,note,sid,item,identity,path)
        targets.guard(sid)
        return plan


def _write(tx,plan,sid):
    record=plan.item.ownership
    key=plan.app.key
    parents=_parents(plan.mode)
    marker=record.marker if record else _seal(plan.mode,plan.app,plan.label,sid,plan.mask)
    values,command=_shape(plan.mode,key,plan.label,plan.app.path,marker)
    child=plan.path+r"\command"
    if record:
        if command:
            tx.remove(child,command)
        tx.remove(plan.path,values)
        for i in reversed(range(len(parents))):
            if plan.mask&(1<<i):
                with tx.open(parents[i]) as handle:
                    empty=handle is not None and reg.QueryInfoKey(handle)[:2]==(0,0)
                if empty:
                    tx.remove(parents[i],{})
    else:
        for i,parent in enumerate(parents):
            if plan.mask&(1<<i):
                tx.create(parent,{})
        tx.create(plan.path,values)
        if command:
            tx.create(child,command)
        if _owned(tx,plan.path,plan.mode,sid).marker!=marker:
            raise Issue(CHANGED)
    return marker


def commit(plan,sid):
    targets.guard(sid)
    mode,key=plan.mode,plan.app.key
    with _review(mode,key,plan.label,sid,plan.item) as (identity,path):
        with store.Transaction(sid) as tx:
            if plan!=_current(tx,mode,key,plan.label,sid,plan.item,identity,path):
                raise Issue(CHANGED)
            marker=_write(tx,plan,sid)
            targets.guard(sid)
            tx.commit()
    # A successful commit is never treated as retryable on failed readback.
    try:
        ct.windll.shell32.SHChangeNotify(0x08000000,0x2000,None,None)
        targets.guard(sid)
        with store.Transaction(sid) as tx:
            if plan.item.ownership:
                with tx.open(path) as handle:
                    if handle is not None:
                        raise Issue(UNKNOWN)
                return REMOVED
            if _owned(tx,path,mode,sid).marker!=marker:
                raise Issue(UNKNOWN)
    except (OSError,ValueError,TypeError):
        raise Issue(UNKNOWN) from None
    return ADDED if mode==MENU else REGISTERED
