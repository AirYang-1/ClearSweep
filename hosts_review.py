"""Bounded, local Hosts review. The only change is a redundant mapping's comment prefix."""
import base64
import ctypes
from dataclasses import dataclass
from hashlib import sha256
import ipaddress
import json
import os
import re
import unicodedata

import desktop_account
from pinned_paths import directory, pin

BACKUP, PAUSE, RESUME = "hosts-backup", "hosts-pause", "hosts-resume"
ACTIONS = (PAUSE, RESUME)
KINDS = {BACKUP:"手动备份",PAUSE:"暂停前",RESUME:"恢复前"}
LIMIT = 1024*1024
ROWS = 20000
MARKER = "# ClearSweep duplicate | "
PURPOSE = b"ClearSweep.HostsBackup.v1"
INVALID = "无法核对 Hosts 操作，请刷新后重试。"
UNAVAILABLE = "无法安全读取系统 Hosts。请检查权限、占用和文件类型。"
FORMAT = "仅支持 1 MiB、2 万行以内的 UTF-8 或 ASCII 文本。"
NO_LOG = "未能登记操作或核对备份，未请求修改 Hosts。"
CHANGED = "Hosts 已变化，请重新核对后再操作。"
DAMAGED = "无法核对这份备份，请确认账户和备份完整性。"
PARTIAL = "未能列出全部备份。请检查备份目录和权限。"
PENDING = "无法确认操作结果，请重新核对 Hosts 和账户备份。"
CANCEL = "已取消授权，备份已保留。"
SUCCESS = {BACKUP:"已保存并核对当前账户的 Hosts 备份。", PAUSE:"已暂停一条重复记录，原有映射仍保留。",
           RESUME:"已逐字节核对恢复后的 Hosts。"}
_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_BOM = b"\xef\xbb\xbf"


class Issue(ValueError):
    pass


def valid_request(payload):
    request = payload.get("request")
    return (set(payload)=={"desktopSid","request"} and type(request)==str
            and bool(re.fullmatch("[0-9a-f]{32}",request)) and 1<int(request[:8],16)<=ROWS)


def valid_report(value,action,payload):
    return (isinstance(value,dict) and action in ACTIONS and valid_request(payload)
            and set(value)=={"account","request","action","digest","cancelled"}
            and value["account"]==payload["desktopSid"] and value["request"]==payload["request"]
            and value["action"]==action and type(value["cancelled"])==bool
            and type(value["digest"])==str and (value["digest"]=="" if value["cancelled"]
                                               else bool(re.fullmatch("[0-9a-f]{64}",value["digest"]))))


def guard(sid):
    desktop_account.require_account(sid)
    if ctypes.windll.shell32.IsUserAnAdmin():
        raise Issue(INVALID)


def _system_file():
    import windows_tools
    return windows_tools._system_directory()/"drivers"/"etc"/"hosts"


def _read(sid):
    guard(sid)
    try:
        file = _system_file()
        with directory(file.parent), pin(file,False) as stream:
            info = os.fstat(stream.fileno())
            if info.st_nlink!=1:
                raise Issue(UNAVAILABLE)
            data = stream.read(LIMIT+1)
        if len(data)>LIMIT:
            raise Issue(FORMAT)
        if len(data)!=info.st_size:
            raise Issue(CHANGED)
        return data,(info.st_dev,info.st_ino,info.st_mtime_ns)
    except Issue:
        raise
    except (OSError,ValueError):
        raise Issue(UNAVAILABLE) from None


def _lines(raw):
    if type(raw)!=bytes or len(raw)>LIMIT or b"\r" in raw.replace(b"\r\n",b""):
        raise Issue(FORMAT)
    try:
        text = raw.removeprefix(_BOM).decode("utf-8")
    except UnicodeDecodeError:
        raise Issue(FORMAT) from None
    if any(c not in "\t\n\r" and unicodedata.category(c) in ("Cc","Cf","Zl","Zp") for c in text):
        raise Issue(FORMAT)
    lines = text.split("\n")
    if lines[-1]=="":
        lines.pop()
    if len(lines)>ROWS:
        raise Issue(FORMAT)
    return [line.removesuffix("\r") for line in lines]


def _name(value):
    return len(value)<=253 and all(_LABEL.fullmatch(label) for label in value.split("."))


def classify(raw):
    """Keep the actual row and distinguish multi-address names from identical rows."""
    rows,by_name,first = [],{},{}
    lines = _lines(raw)
    for number,text in enumerate(lines,1):
        body,comment,_ = text.partition("#")
        words = re.split("[ \t]+",body.strip(" \t")) if body.strip(" \t") else []
        state = "格式待核对" if words else "注释" if comment else "空行"
        row = dict(number=number,text=text,state=state,first=0,editable=False)
        rows.append(row)
        if not words:
            if text.startswith(MARKER):
                row["state"]="带暂停标记"
            continue
        if len(words)<2:
            continue
        address = words[0]
        names = [value.rstrip(".").lower() for value in words[1:]]
        for key in names:
            if key:
                by_name.setdefault(key,set()).add((address,len(names)))
        if "%" in address or not all(_name(word.removesuffix(".")) for word in words[1:]):
            continue
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        row["names"]=names
        row["state"]="多名称映射" if len(names)>1 else "地址映射"
        if text in first:
            row["first"]=first[text]
            row["state"]="完全重复"
            row["editable"]=(len(names)==1 and not comment and len(text)<=320 and str(ip)==address
                             and "." in names[0] and not words[1].endswith(".")
                             and bool(re.search("[a-z]",names[0].rsplit(".",1)[-1]))
                             and not (ip.version==6 and ip.ipv4_mapped is not None)
                             and len(raw)+len(MARKER)<=LIMIT)
        else:
            first[text]=number
    ambiguous={key:("同名多地址" if len({address for address,_ in values})>1 else "多名称映射")
               for key,values in by_name.items() if len(values)>1}
    for row in rows:
        names=row.pop("names",[])
        for name in names:
            if name in ambiguous:
                row["editable"]=False
                row["state"]=ambiguous[name]
                break
    return rows


@dataclass(frozen=True)
class Snapshot:
    raw: bytes
    identity: tuple


@dataclass(frozen=True)
class Plan:
    snapshot: Snapshot
    action: str
    desired: bytes
    number: int=0
    first: int=0
    backup: str=""

    @property
    def request(self):
        return f"{self.number:08x}"+sha256(self.snapshot.raw).hexdigest()[:24]


def pause(snapshot,number):
    rows=classify(snapshot.raw)
    if type(number)!=int or not 1<number<=len(rows) or not rows[number-1]["editable"]:
        raise Issue(INVALID)
    lines=snapshot.raw.split(b"\n")
    lines[number-1]=MARKER.encode("ascii")+lines[number-1]
    return Plan(snapshot,PAUSE,b"\n".join(lines),number,rows[number-1]["first"])


def _folder(journal):
    return journal.root.parent/"Backups"/"Hosts"


def _file(root,identity):
    import config_history
    if type(identity)!=str or not config_history.ID.fullmatch(identity):
        raise Issue(DAMAGED)
    return root/(identity+".cshosts")


def _catalog(journal):
    import config_history
    root=_folder(journal)
    try:
        config_history.require_local(root)
        if not root.exists():
            return [],False
        with directory(root), os.scandir(root) as files:
            names=[]
            partial=False
            for count,item in enumerate(files,1):
                if count>4096:
                    partial=True
                    break
                if item.name.endswith(".cshosts"):
                    identity=item.name[:-8]
                    if config_history.ID.fullmatch(identity):
                        names.append(identity)
                    else:
                        partial=True
            labels=[]
            for identity in sorted(names,reverse=True)[:128]:
                # Reading the label never decrypts the file. Only a verified
                # protected payload can unlock a comparison or restoration.
                try:
                    with pin(_file(root,identity),False) as stream:
                        header=stream.readline(32).decode("ascii")
                    label=KINDS[header.removesuffix("\n")]
                except (OSError,ValueError,KeyError):
                    label="格式待核对"
                    partial=True
                labels.append((identity,label))
            return labels,partial or len(names)>128
    except (OSError,ValueError):
        return [],True


def read_snapshot(sid):
    return Snapshot(*_read(sid))


def collect(sid,journal):
    snapshot=read_snapshot(sid)
    rows=classify(snapshot.raw)
    names,partial=_catalog(journal)
    guard(sid)
    return snapshot,rows,names,partial


def _load(root,identity,sid):
    import config_history
    with pin(_file(root,identity),False) as stream:
        if os.fstat(stream.fileno()).st_nlink!=1:
            raise Issue(DAMAGED)
        data=stream.read(2*LIMIT+1)
    if not 0<len(data)<=2*LIMIT:
        raise Issue(DAMAGED)
    header,separator,blob=data.partition(b"\n")
    if not separator or len(header)>16:
        raise Issue(DAMAGED)
    value=json.loads(config_history._local_data(blob,True,purpose=PURPOSE))
    if (not isinstance(value,dict) or set(value)!={"account","id","v","action","number","before","after"}
            or value["account"]!=sid or value["id"]!=identity or value["v"]!=1
            or header.decode("ascii")!=value["action"] or type(value["number"])!=int or type(value["before"])!=str):
        raise Issue(DAMAGED)
    raw=base64.b64decode(value["before"],validate=True)
    action,number=value["action"],value["number"]
    _lines(raw)
    if action==PAUSE:
        desired=pause(Snapshot(raw,()),number).desired
    elif action==BACKUP and not number:
        desired=raw
    elif action==RESUME and 1<number<=ROWS:
        lines=raw.split(b"\n")
        if number>len(lines) or not lines[number-1].startswith(MARKER.encode()):
            raise Issue(DAMAGED)
        lines[number-1]=lines[number-1][len(MARKER):]
        desired=b"\n".join(lines)
        if pause(Snapshot(desired,()),number).desired!=raw:
            raise Issue(DAMAGED)
    else:
        raise Issue(DAMAGED)
    if sha256(desired).hexdigest()!=value["after"]:
        raise Issue(DAMAGED)
    return raw,desired,action,number


def _save(sid,journal,identity,plan):
    import config_history
    root=_folder(journal)
    body=dict(account=sid,id=identity,v=1,action=plan.action,number=plan.number,
              before=base64.b64encode(plan.snapshot.raw).decode(),after=sha256(plan.desired).hexdigest())
    data=plan.action.encode("ascii")+b"\n"+config_history._local_data(
        json.dumps(body,separators=(",",":")).encode(),purpose=PURPOSE)
    with directory(root.parent.parent):
        root.parent.mkdir(exist_ok=True)
        with pin(root.parent,True):
            root.mkdir(exist_ok=True)
            with pin(root,True):
                with _file(root,identity).open("xb") as stream:
                    if stream.write(data)!=len(data):
                        raise Issue(NO_LOG)
                    stream.flush()
                    os.fsync(stream.fileno())
                if _load(root,identity,sid)!=(plan.snapshot.raw,plan.desired,plan.action,plan.number):
                    raise Issue(NO_LOG)


def _current(sid,snapshot):
    if not isinstance(snapshot,Snapshot) or Snapshot(*_read(sid))!=snapshot:
        raise Issue(CHANGED)


def preview(sid,snapshot,number):
    _current(sid,snapshot)
    return pause(snapshot,number) if number else Plan(snapshot,BACKUP,snapshot.raw)


def compare(sid,journal,snapshot,identity):
    _current(sid,snapshot)
    try:
        root=_folder(journal)
        with directory(root):
            raw,desired,action,number=_load(root,identity,sid)
    except (TypeError,ValueError,OSError,RecursionError):
        raise Issue(DAMAGED) from None
    before,now=_lines(raw),_lines(snapshot.raw)
    changes=[]
    count=0
    for n in range(max(len(before),len(now))):
        left=before[n] if n<len(before) else None
        right=now[n] if n<len(now) else None
        if left!=right:
            count+=1
            if count<=100:
                changes.append(dict(number=n+1,original=left,current=right))
    recovery=None
    if action==PAUSE and snapshot.raw==desired:
        matched=pause(Snapshot(raw,()),number)
        recovery=Plan(snapshot,RESUME,raw,number,matched.first,identity)
    guard(sid)
    return dict(before=len(before),now=len(now),count=count,rows=changes,identical=snapshot.raw==raw,
                action=action),recovery


def _validate(sid,journal,plan):
    if not isinstance(plan,Plan):
        raise Issue(INVALID)
    _current(sid,plan.snapshot)
    if plan.action==RESUME:
        expected=compare(sid,journal,plan.snapshot,plan.backup)[1]
    elif plan.action==PAUSE:
        expected=pause(plan.snapshot,plan.number)
    else:
        _lines(plan.snapshot.raw)
        expected=Plan(plan.snapshot,BACKUP,plan.snapshot.raw)
    if plan!=expected:
        raise Issue(INVALID)


def _change(sid,journal,plan,identity):
    import bridge_client
    try:
        _save(sid,journal,identity,plan)
    except (TypeError,OSError,ValueError,RecursionError):
        raise Issue(NO_LOG) from None
    _validate(sid,journal,plan)
    if plan.action==BACKUP:
        return SUCCESS[BACKUP]
    try:
        result=bridge_client.invoke(plan.action,expectedAccount=sid,request=plan.request)
        guard(sid)
        if not valid_report(result,plan.action,dict(desktopSid=sid,request=plan.request)):
            raise Issue(PENDING)
        if result["cancelled"]:
            return CANCEL
        if result["digest"]==sha256(plan.desired).hexdigest() and _read(sid)[0]==plan.desired:
            return SUCCESS[plan.action]
    except (OSError,ValueError,RuntimeError):
        pass
    raise Issue(PENDING)


def commit(sid,journal,plan):
    import config_history
    _validate(sid,journal,plan)
    try:
        config_history.require_local(journal.root)
        record=journal.start(plan.action,{},dict(name="Hosts"),plan.backup)
        record["account"]=sid
    except (OSError,ValueError):
        raise Issue(NO_LOG) from None
    try:
        message=_change(sid,journal,plan,record["id"])
    except (ValueError,OSError) as exc:
        message=str(exc) if isinstance(exc,Issue) else PENDING
        try:
            journal.complete(record,dict(unverified=message==PENDING),message)
        except (OSError,ValueError):
            pass
        raise Issue(message) from None
    try:
        journal.complete(record,dict(message=message,cancelled=message==CANCEL),"")
    except (OSError,ValueError):
        raise Issue(PENDING) from None
    return message
