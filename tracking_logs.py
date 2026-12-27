"""Strict, read-only interchange for ClearSweep observation logs.

An observation is evidence for a human reader, never an instruction to execute.
Imported paths stay as strings. Only a file selected by the user is opened.
"""
from collections import Counter
from datetime import datetime
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import re
import stat
from uuid import uuid4

import desktop_account
from operations import write_atomic
from space_analysis import linked, snapshot_identity
import tracking_engine as engine


BUNDLE = "ClearSweep.InstallBundle/1"
MAX_SESSIONS = 8
MAX_BUNDLE = 24 * 1024 * 1024
MAX_LOCAL = 512
MAX_SCAN = 96 * 1024 * 1024
INVALID = "所选文件不是受支持的跟踪日志，或内容不完整。"
LIMIT = "每次最多合并 8 份日志，总大小上限 24 MB。"
UNSAFE = "请选择普通的本机 JSON 文件，避开链接及共用文件。"
STALE = "跟踪日志已变化，请刷新后重新选择。"
ID = re.compile(r"[0-9a-f]{32}")
GAPS = frozenset(("limit","timeout","links","excluded","unreadable","depth","unstable","registryErrors","registryExcluded"))
CHANGE = frozenset(("added","changed","missing","unknown"))


def _require(condition):
    if not condition:
        raise ValueError(INVALID)


def _keys(data,keys):
    _require(isinstance(data,dict) and set(data)==set(keys.split()))


def _number(value,low=0,high=(1<<63)-1):
    _require(type(value) is int and low<=value<=high)


def _text(value,limit=32767):
    _require(isinstance(value,str) and len(value)<=limit and "\x00" not in value)
    value.encode("utf-8")
    return value


def _relative(value):
    _text(value)
    path = PureWindowsPath(value)
    _require(path.name and not path.anchor and ".." not in path.parts and str(path)==value
             and not any(os.path.isreserved(part) for part in path.parts))


def _time(value):
    _text(value,32)
    when = datetime.fromisoformat(value)
    _require(when.tzinfo is not None and when.isoformat(timespec="seconds")==value)


def _summary(summary):
    _keys(summary,"start end files registrations rootState rootId gaps")
    _time(summary["start"])
    _time(summary["end"])
    _number(summary["files"],0,engine.MAX_ENTRIES)
    _number(summary["registrations"],0,50000)
    state = summary["rootState"]
    _require(state in ("present","off","absent"))
    identity = _text(summary["rootId"],64)
    if state=="present":
        _require(re.fullmatch("[0-9a-f]{64}",identity))
    else:
        _require(not identity and not summary["files"])
    gaps = summary["gaps"]
    _require(isinstance(gaps,dict) and set(gaps)<=GAPS)
    for count in gaps.values():
        _number(count,1)


def _file(entry):
    _keys(entry,"kind size modified identity shared")
    _require(entry["kind"] in ("file","folder") and type(entry["shared"]) is bool)
    _number(entry["size"])
    _number(entry["modified"],-(1<<65),(1<<68))
    identity = _text(entry["identity"],64)
    _require(not identity or re.fullmatch("[0-9a-f]{64}",identity))
    if entry["kind"]=="folder":
        _require(not entry["size"] and not entry["modified"] and not entry["shared"])


def _row(item):
    _keys(item,"kind path change before after shared")
    path = _text(item["path"])
    _require(path and type(item["shared"]) is bool)
    label = item["change"]
    _require(label in CHANGE)
    old,new = item["before"],item["after"]
    _require(old is not None or new is not None)
    for row in (old,new):
        if row is None:
            continue
        if item["kind"]=="registration":
            engine._registrations(dict(registrations=[row],skipped=0,errors=0))
            for value in row.values():
                if isinstance(value,str):
                    _text(value)
            _require(row["source"].casefold()==path.casefold())
        else:
            _relative(path)
            _file(row)
    source = new or old
    if item["kind"]=="registration":
        _require(not (old and new) or old["view"]==new["view"])
    else:
        _require(item["kind"]==source["kind"])
    if old and new:
        _require(label=="changed" and old!=new)
    else:
        _require(label=="unknown" or label==("added" if new else "missing"))


def _canonical(data):
    return json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")


def _affinity(info,changes):
    _keys(info,"state samples skipped observed events rows omitted")
    _require(info["state"] in ("off","manual","starting","watching","ended","stopped","limit","unavailable"))
    _require(info["events"] in ("off","checked","partial","unavailable"))
    _number(info["samples"],0,10000)
    _number(info["skipped"],0,1<<32)
    _number(info["observed"],0,128)
    _number(info["omitted"],0,engine.MAX_CHANGES)
    _require(isinstance(info["rows"],list) and len(info["rows"])<=256)
    indices = [i for i,row in enumerate(changes) if row["kind"]=="registration" and row["after"]
               and row["change"] in ("added","changed")]
    _require(len(indices)==len(info["rows"])+info["omitted"])
    for expected,link in zip(indices,info["rows"]):
        _keys(link,"index kind image created depth event")
        _number(link["index"],expected,expected)
        _number(link["depth"],0,12)
        _text(link["image"],255)
        _text(link["created"],19)
        _text(link["event"],32)
        if link["image"]:
            _relative(link["image"])
            _require(link["kind"]=="child" and link["depth"] and ntpath.basename(link["image"])==link["image"])
            _require(re.fullmatch("[0-9]{17,18}",link["created"]))
            _number(int(link["created"]),116444736000000000,999999999999999999)
            _require(info["observed"] and info["state"] not in ("manual","off"))
        else:
            _require(not link["depth"] and not link["created"])
            _require(link["kind"]==("msi" if link["event"] else "time"))
        if link["event"]:
            _time(link["event"])
            _require(1971<=datetime.fromisoformat(link["event"]).year<9999)
            _require(info["events"] in ("partial","checked"))


ROLE_TYPES = ("main","extra","independent")
STAGES = ("firstRun","update")


def _roles(values,report):
    allowed = {row["index"] for row in report.get("affinity",{}).get("rows",[])}
    _require(isinstance(values,list) and len(values)<=len(allowed))
    main = 0
    for entry in values:
        _keys(entry,"index role")
        _number(entry["index"],0,engine.MAX_CHANGES-1)
        _require(entry["index"] in allowed and entry["role"] in ROLE_TYPES)
        allowed.remove(entry["index"])
        main += int(entry["role"]=="main")
    _require(main<=1)


def _continuation(value,session):
    _keys(value,"batch parent stage")
    for name in ("batch","parent"):
        _require(ID.fullmatch(_text(value[name],32)) and value[name]!=session)
    _require(value["stage"] in STAGES)


def batch(report):
    return report.get("continuation",{}).get("batch",report["id"])


def next_session(report,stage):
    if stage not in STAGES:
        raise ValueError(INVALID)
    return dict(batch=batch(report),parent=report["id"],stage=stage)


def _annotation(home,report):
    from hashlib import sha256
    target = home/"InstallTracking"/"Notes"/(report["id"]+".json")
    if not os.path.lexists(target):
        return []
    _folder(target.parent)
    token = _check_file(target)
    if token[1]>65536:
        raise ValueError(INVALID)
    with target.open("rb") as stream:
        data = stream.read(65537)
    if _check_file(target)!=token or len(data)!=token[1]:
        raise ValueError(STALE)
    try:
        record = json.loads(data.decode("utf8"),object_pairs_hook=_unique)
        _keys(record,"format id digest roles")
        _require(record["format"]=="ClearSweep.SessionNotes/1" and record["id"]==report["id"])
        _require(record["digest"]==sha256(_canonical(report)).hexdigest())
        _roles(record["roles"],report)
        return record["roles"]
    except (KeyError,ValueError,TypeError,RecursionError):
        raise ValueError(STALE) from None


def _attach(home,report):
    if "roles" in report:
        raise ValueError(INVALID)
    roles = _annotation(home,report)
    return dict(report,roles=roles) if roles else report


def save_role(home,sid,report,index,role):
    """Keep the observation immutable. A manual label never confers write authority."""
    from hashlib import sha256
    from operations import settings_lock
    desktop_account.require_account(sid)
    _require(ID.fullmatch(_text(report["id"],32)))
    _require(role in (*ROLE_TYPES,"unset"))
    _require(type(index) is int and index in {link["index"] for link in report.get("affinity",{}).get("rows",[])})
    root = home/"InstallTracking"
    _folder(root)
    notes = root/"Notes"
    notes.mkdir(exist_ok=True)
    _folder(notes)
    filename = report["id"]+".json"
    with settings_lock(notes/(report["id"]+".lock"),STALE):
        reports,_,_ = read(root/filename,engine.MAX_LOG_BYTES,local=True)
        base = reports[0]
        if _attach(home,base)!=report:
            raise ValueError(STALE)
        roles = {row["index"]:row["role"] for row in report.get("roles",())}
        if role=="main":
            roles = {k:v for k,v in roles.items() if v!="main"}
        if role=="unset":
            roles.pop(index,None)
        else:
            roles[index] = role
        values = [dict(index=i,role=roles[i]) for i in sorted(roles)]
        _roles(values,base)
        record = dict(format="ClearSweep.SessionNotes/1",id=base["id"],
                      digest=sha256(_canonical(base)).hexdigest(),roles=values)
        desktop_account.require_account(sid)
        _folder(notes)
        write_atomic(notes/filename,_canonical(record))
    return dict(base,roles=values) if values else base


def _validate(report):
    _require(isinstance(report,dict))
    expected = "format id directory package started finished launch concurrent changes counts omitted"
    _keys(report,expected+"".join(" "+k for k in ("affinity","roles","continuation","recovery") if k in report))
    _require(report["format"]==engine.FORMAT and ID.fullmatch(_text(report["id"],32)))
    _require(report["launch"] in ("manual","requested","uncertain"))
    _number(report["concurrent"],-1,1<<32)
    _number(report["omitted"],0,130000)
    directory = _text(report["directory"])
    if directory:
        _require(engine.local_path(directory)==directory)
    package = _text(report["package"],255)
    if package:
        _relative(package)
        _require(ntpath.basename(package)==package and ntpath.splitext(package)[1].lower() in (".exe",".msi"))
    for summary in (report["started"],report["finished"]):
        _summary(summary)
        _require((summary["rootState"]=="off")==bool(not directory))
    counts = report["counts"]
    _require(isinstance(counts,dict) and set(counts)<=CHANGE)
    for count in counts.values():
        _number(count,1,130000)
    changes = report["changes"]
    _require(isinstance(changes,list) and len(changes)<=engine.MAX_CHANGES)
    _require(len(changes)+report["omitted"]==sum(counts.values()))
    actual,seen = Counter(),set()
    for item in changes:
        _row(item)
        _require(item["kind"]=="registration" or directory)
        actual[item["change"]] += 1
        identity = object_key(report,item,exact=True)
        _require(identity not in seen)
        seen.add(identity)
    _require(not actual-Counter(counts))
    if "affinity" in report:
        _affinity(report["affinity"],changes)
    if "roles" in report:
        _roles(report["roles"],report)
    if "continuation" in report:
        _continuation(report["continuation"],report["id"])
    if "recovery" in report:
        from tracking_recovery import validate
        validate(report)
    _require(len(_canonical(report))<=engine.MAX_LOG_BYTES)
    return report


def _unique(pairs):
    result = dict(pairs)
    _require(len(result)==len(pairs))
    return result


def _source(name):
    _relative(_text(name,255))
    _require(ntpath.basename(name)==name and ntpath.splitext(name)[1].casefold()==".json")
    return name


def decode(data,*,with_sources=False,local=False):
    if not data or len(data)>MAX_BUNDLE:
        raise ValueError(LIMIT if data else INVALID)
    try:
        obj = json.loads(data.decode("utf-8-sig"),object_pairs_hook=_unique)
        _require(isinstance(obj,dict))
        names = None
        if obj.get("format")==BUNDLE:
            _require(not local)
            _keys(obj,"format sessions sources" if "sources" in obj else "format sessions")
            reports = obj["sessions"]
            _require(isinstance(reports,list) and 1<=len(reports)<=MAX_SESSIONS)
            if "sources" in obj:
                names = obj["sources"]
                _require(isinstance(names,list) and len(names)==len(reports))
                for name in names:
                    _source(name)
        else:
            reports = [obj]
        validated = [_validate(report) for report in reports]
        if local:
            _require("roles" not in validated[0])
        return (validated,names) if with_sources else validated
    except (ValueError,TypeError,KeyError,RecursionError,OverflowError,UnicodeError):
        raise ValueError(INVALID) from None


def object_key(report,item,*,exact=False):
    if item["kind"]=="registration":
        app = item["after"] or item["before"]
        return ("reg",app["view"],item["path"].casefold())
    path = ntpath.join(report["directory"],item["path"])
    return ("fs",path if exact else ntpath.normcase(path))


def combine(reports,stop):
    """Keep every observation; only group the presentation, never overwrite evidence."""
    if not 1<=len(reports)<=MAX_SESSIONS:
        raise ValueError(LIMIT)
    by_key = {}
    duplicates = Counter(report["id"] for report in reports)
    for number,report in enumerate(reports):
        for row in report["changes"]:
            engine._checked(stop)
            key = object_key(report,row)
            by_key.setdefault(key,[]).append((number,row))
    groups = []
    for values in by_key.values():
        engine._checked(stop)
        index,row = values[0]
        conflict = any(other!=row for _,other in values[1:])
        target = row["path"] if row["kind"]=="registration" else ntpath.join(reports[index]["directory"],row["path"])
        title = (row["after"] or row["before"]).get("name") or ntpath.basename(target)
        groups.append(dict(conflict=conflict,path=target,title=title,entries=values))
    groups.sort(key=lambda row:not row["conflict"])
    return dict(groups=groups,collisions=sum(n>1 for n in duplicates.values()),
                conflicts=sum(group["conflict"] for group in groups))


def _folder(path):
    try:
        engine.local_path(str(path/"check.json"))
        if os.name=="nt":
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(path.anchor)) not in (2,3):
                raise ValueError(UNSAFE)
        for item in (*reversed(path.parents),path):
            info = item.lstat()
            if linked(info) or not stat.S_ISDIR(info.st_mode):
                raise ValueError(UNSAFE)
    except (ValueError,OSError):
        raise ValueError(UNSAFE) from None


def _check_file(path):
    info = path.lstat()
    identity = snapshot_identity(info)
    if not identity or not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
        raise ValueError(UNSAFE)
    return identity,info.st_size,info.st_mtime_ns


def read(path,limit=MAX_BUNDLE,*,with_sources=False,local=False):
    from hashlib import sha256
    path = Path(engine.local_path(str(path)))
    if path.suffix.casefold()!=".json":
        raise ValueError(UNSAFE)
    _folder(path.parent)
    stamp = _check_file(path)
    if stamp[1]>limit:
        raise ValueError(LIMIT)
    with path.open("rb") as stream:
        data = stream.read(stamp[1]+1)
    if len(data)!=stamp[1] or _check_file(path)!=stamp:
        raise ValueError(STALE)
    return decode(data,with_sources=with_sources,local=local),stamp,sha256(data).digest()


def describe(report,origin,*,remote=False,proof=None):
    directory,package = report["directory"],report["package"]
    names = list(dict.fromkeys((item["after"] or item["before"])["name"]
        for item in report["changes"] if item["kind"]=="registration"))
    return dict(key=uuid4().hex,id=report["id"],name=package or (names[0] if names else ntpath.basename(directory)),
                source=origin.name,imported=remote,proof=proof,session=report if remote else None,
                bytes=len(_canonical(report)) if remote else 0,
                directory=directory,when=report["started"]["start"],end=report["finished"]["end"],
                stage=report.get("continuation",{}).get("stage","install"),batch=batch(report),
                size=sum(report["counts"].values()),incomplete=bool(report["omitted"] or report["started"]["gaps"]
                            or report["finished"]["gaps"]),
                search=" ".join((report["id"],batch(report),origin.name,directory,package,report["started"]["start"],
                                 report["finished"]["end"],*names)).casefold())


def catalog(home,stop):
    source = home/"InstallTracking"
    if not os.path.lexists(source):
        return dict(rows=[],skipped=0,limited=False)
    _folder(source)
    rows,files,skipped,scanned,limited = [],[],0,0,False
    with os.scandir(source) as entries:
        for n,entry in enumerate(entries):
            engine._checked(stop)
            if n>=10000:
                limited = True
                break
            path = Path(entry.path)
            if not ID.fullmatch(path.stem) or path.suffix!=".json":
                continue
            try:
                _,length,modified = _check_file(path)
                files.append((modified,path,length))
            except (OSError,ValueError):
                skipped += 1
    for _,path,length in sorted(files,reverse=True):
        engine._checked(stop)
        if length>engine.MAX_LOG_BYTES:
            skipped += 1
            continue
        if scanned+length>MAX_SCAN or len(rows)>=MAX_LOCAL:
            limited = True
            break
        scanned += length
        try:
            reports,stamp,digest = read(path,engine.MAX_LOG_BYTES,local=True)
            _require(len(reports)==1 and reports[0]["id"]==path.stem)
            rows.append(describe(reports[0],path,proof=(stamp,digest)))
        except (ValueError,OSError):
            skipped += 1
    return dict(rows=rows,skipped=skipped,limited=limited)


def preview(path):
    (reports,names),_,_ = read(path,with_sources=True)
    return [dict(describe(report,path,remote=True),original=names[n] if names else path.name)
            for n,report in enumerate(reports)]


def resolve(home,rows,stop):
    if not 1<=len(rows)<=MAX_SESSIONS:
        raise ValueError(LIMIT)
    reports = []
    size = 0
    for row in rows:
        engine._checked(stop)
        if row["imported"]:
            report = row["session"]
        else:
            try:
                _require(ID.fullmatch(row["id"]))
                path = home/"InstallTracking"/(row["id"]+".json")
                data,stamp,digest = read(path,engine.MAX_LOG_BYTES,local=True)
                if len(data)!=1 or (stamp,digest)!=row["proof"] or data[0]["id"]!=row["id"]:
                    raise ValueError(STALE)
                report = _attach(home,data[0])
            except (ValueError,OSError):
                raise ValueError(STALE) from None
        size += len(_canonical(report))
        if size + 256>MAX_BUNDLE:
            raise ValueError(LIMIT)
        reports.append(report)
    return reports


def export(folder,home,sid,filename,reports,sources=None):
    desktop_account.require_account(sid)
    _folder(folder)
    if (not 1<=len(reports)<=MAX_SESSIONS or
            not re.fullmatch(r"ClearSweep-Tracking-\d{8}-\d{6}-[0-9a-f]{8}\.json",filename)):
        raise ValueError(INVALID)
    if folder.resolve().is_relative_to(home.resolve()):
        raise ValueError("请选择 ClearSweep 数据目录外的文件夹。")
    names = sources if sources is not None else [r["id"]+".json" for r in reports]
    _require(len(names)==len(reports))
    data = _canonical(dict(format=BUNDLE,sessions=reports,sources=[_source(name) for name in names]))
    if len(data)>MAX_BUNDLE:
        raise ValueError(LIMIT)
    target = folder/filename
    if os.path.lexists(target):
        raise FileExistsError(STALE)
    staging = target.with_name("."+uuid4().hex+".tmp")
    try:
        write_atomic(staging,data)
        desktop_account.require_account(sid)
        _folder(folder)
        os.rename(staging,target)
    finally:
        staging.unlink(missing_ok=True)
    return target
