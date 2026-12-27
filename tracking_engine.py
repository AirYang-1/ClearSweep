"""Local, opt-in installation snapshots. No file contents or command lines are collected."""
from collections import Counter
from datetime import datetime
import json
import ntpath
import os
from pathlib import Path
import stat
from time import monotonic
from uuid import uuid4

import desktop_account
from bridge_client import invoke
from space_analysis import linked, snapshot_identity


MAX_ENTRIES = 15000
MAX_SECONDS = 15
MAX_DEPTH = 12
MAX_CHANGES = 4000
MAX_LOG_BYTES = 12 * 1024 * 1024
SCOPE_ERROR = "扫描范围或排除规则已变化，请重新建立基线。"
INVALID = "安装跟踪数据无法核对。"
CANCELLED = "已停止本次读取。"
FORMAT = "ClearSweep.InstallSession/1"


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _checked(stop):
    if stop.is_set():
        raise InterruptedError(CANCELLED)


def local_path(value):
    if not value:
        return ""
    path = Path(value)
    if (not path.is_absolute() or len(path.drive)!=2 or value.startswith(("\\","/"))
            or any(part in (".","..") or os.path.isreserved(part) for part in path.parts[1:])
            or not path.name):
        raise ValueError("请使用本机目录的完整路径。")
    return str(path)


def _under(path, root):
    return path==root or path.startswith(root.rstrip("\\")+"\\")


def _normal(path):
    return ntpath.normcase(ntpath.normpath(path))


def _rules(config):
    from hashlib import sha256
    if (not isinstance(config,dict) or config.get("version")!=1 or
            any(not isinstance(config.get(key),list) or not all(isinstance(value,str) and value for value in config[key])
                for key in ("paths","keys"))):
        raise ValueError(INVALID)
    return sha256(json.dumps(config,ensure_ascii=False,sort_keys=True).encode("utf8")).hexdigest()


def _scope(directory, rules):
    if not directory:
        return "",set()
    root = local_path(rules.get("scope",""))
    if not root:
        raise ValueError(INVALID)
    if _normal(root)!=_normal(directory):
        try:
            same = os.path.samefile(root,directory)
        except FileNotFoundError:
            same = (Path(root).name.casefold()==Path(directory).name.casefold()
                    and os.path.samefile(Path(root).parent,Path(directory).parent))
        if not same:
            raise ValueError(SCOPE_ERROR)
    base = _normal(root)
    excluded = {_normal(path) for path in rules["paths"]}
    if any(_under(base,path) for path in excluded):
        raise ValueError("所选目录命中路径排除规则。")
    return root, {path for path in excluded if _under(path,base)}


def _root(path):
    directory = Path(path)
    for node in (*reversed(directory.parents),directory):
        try:
            info = node.lstat()
        except FileNotFoundError:
            if node==directory:
                return None
            raise ValueError("目标的上级目录不存在，请检查路径。") from None
        if not stat.S_ISDIR(info.st_mode) or linked(info):
            raise ValueError("请选择未经过链接的普通目录。")
    return info


def files(directory, rules, stop, progress):
    """Bound the scan. A missing leaf is allowed when selecting a future install path."""
    started = monotonic()
    folder, exclusions = _scope(directory,rules)
    items, gaps, omitted = {},Counter(),set()
    if not folder:
        return items,gaps,omitted,"off",""
    root = Path(folder)
    root_info = _root(folder)
    if root_info is None:
        return items,gaps,omitted,"absent",""
    base = snapshot_identity(root_info)
    if not base:
        raise ValueError("无法核验目标目录身份。")
    todo, visited = [(root,base,0)],0
    while todo:
        _checked(stop)
        if monotonic()-started>=MAX_SECONDS:
            gaps["timeout"] += 1
            break
        current, identity, depth = todo.pop()
        try:
            if snapshot_identity(current.lstat())!=identity:
                gaps["unstable"] += 1
                omitted.add(str(current.relative_to(root)))
                continue
            with os.scandir(current) as entries:
                for entry in entries:
                    _checked(stop)
                    if visited>=MAX_ENTRIES or monotonic()-started>=MAX_SECONDS:
                        gaps["limit" if visited>=MAX_ENTRIES else "timeout"] += 1
                        todo.clear()
                        break
                    visited += 1
                    if visited%128==0:
                        progress("正在记录文件信息",visited)
                    path = Path(entry.path)
                    relative = str(path.relative_to(root))
                    if _normal(entry.path) in exclusions:
                        gaps["excluded"] += 1
                        omitted.add(relative)
                        continue
                    try:
                        info = path.lstat()
                    except OSError:
                        gaps["unreadable"] += 1
                        omitted.add(relative)
                        continue
                    if linked(info) or not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                        gaps["links"] += 1
                        omitted.add(relative)
                        continue
                    is_dir = stat.S_ISDIR(info.st_mode)
                    token = snapshot_identity(info)
                    items[relative] = dict(kind="folder" if is_dir else "file",identity=token or "",
                        size=0 if is_dir else info.st_size,modified=0 if is_dir else info.st_mtime_ns,
                        shared=not is_dir and info.st_nlink>1)
                    if is_dir:
                        if not token or depth+1>=MAX_DEPTH:
                            gaps["depth" if token else "unstable"] += 1
                            omitted.add(relative)
                        else:
                            todo.append((path,token,depth+1))
        except OSError:
            gaps["unreadable"] += 1
            omitted.add(str(current.relative_to(root)))
    if snapshot_identity(root.lstat())!=base:
        raise ValueError("目标目录在扫描期间已变化，请重试。")
    progress("正在记录文件信息",visited)
    return items,gaps,omitted,"present",base


def _registration_key(row):
    return row["view"]+"\0"+row["source"].casefold()


def _registrations(data):
    rows = data.get("registrations")
    if (not isinstance(rows,list) or len(rows)>50000 or
            any(type(data.get(k)) is not int or data[k]<0 for k in ("skipped","errors"))):
        raise ValueError(INVALID)
    result = {}
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={"source","view","name","version","publisher",
                "location","revision","shared","restricted"} or row.get("view") not in ("Registry32","Registry64")
                or not all(isinstance(row[k],str) and len(row[k])<32768 for k in
                           ("source","name","version","publisher","location","revision"))
                or not row["source"] or not row["name"] or type(row["shared"]) is not bool
                or type(row["restricted"]) is not bool or _registration_key(row) in result):
            raise ValueError(INVALID)
        result[_registration_key(row)] = row
    return result


def capture(directory, package, sid, stop, progress,*,since=""):
    directory, package = local_path(directory),local_path(package)
    began = now()
    _checked(stop)
    progress("正在核对卸载登记",0)
    data = invoke("tracking-snapshot",directory=directory,package=package,expectedAccount=sid,scan_stop=stop,since=since)
    _checked(stop)
    if not isinstance(data,dict):
        raise ValueError(INVALID)
    rules = data.get("rules")
    revision = _rules(rules)
    apps = _registrations(data)
    proof = data.get("installer")
    if package and (not isinstance(proof,dict) or type(proof.get("bytes")) is not int or proof["bytes"]<=0
            or not isinstance(proof.get("stamp"),str) or len(proof["stamp"])!=64
            or any(c not in "0123456789ABCDEF" for c in proof["stamp"])):
        raise ValueError(INVALID)
    _checked(stop)
    count = len(apps)
    progress("正在核对卸载登记",count)
    entries,gaps,omitted,root_state,root_id = files(directory,rules,stop,progress)
    _checked(stop)
    # A rule edit during enumeration must not publish an outdated observation.
    if _rules(invoke("exclusions",directory=directory,expectedAccount=sid))!=revision:
        raise ValueError(SCOPE_ERROR)
    _checked(stop)
    if data["skipped"]:
        gaps["registryExcluded"] = data["skipped"]
    if data["errors"]:
        gaps["registryErrors"] = data["errors"]
    summary = dict(start=began,end=now(),files=len(entries),registrations=count,
                   rootState=root_state,rootId=root_id,gaps=dict(gaps))
    return dict(directory=directory,rules=revision,apps=apps,files=entries,summary=summary,omitted=omitted,
                events=data.get("events"),excluded=rules["paths"],
                processes=process_ids(),package=package,proof=proof if package else None,account=sid)


def _not_seen(snapshot, group, key):
    gaps = snapshot["summary"]["gaps"]
    if group=="apps":
        return bool(gaps.get("registryErrors") or gaps.get("registryExcluded"))
    if gaps.get("limit") or gaps.get("timeout") or "." in snapshot["omitted"]:
        return True
    if not snapshot["omitted"]:
        return False
    path = Path(key)
    return any(str(item) in snapshot["omitted"] for item in (path,*path.parents))


def process_ids():
    """Point samples are concurrency hints. No names, commands or module paths."""
    import ctypes as c
    from ctypes import wintypes as w
    try:
        ids = (w.DWORD*16384)()
        size = w.DWORD()
        if (c.windll.kernel32.K32EnumProcesses(ids,c.sizeof(ids),c.byref(size)) and size.value<c.sizeof(ids)):
            return set(ids[:size.value//c.sizeof(w.DWORD)])
    except (OSError,AttributeError):
        pass
    return None


def _owner_roots(apps):
    counts = Counter(_normal(app["location"]) for app in apps.values() if app["location"])
    return {path for path,count in counts.items() if count>1}


def compare(first, last, launch, stop, progress):
    """Only compare matching scopes. One-sided observations across gaps are inconclusive."""
    _checked(stop)
    if any(first[k]!=last[k] for k in ("directory","rules","account")):
        raise ValueError(SCOPE_ERROR)
    shared = _owner_roots(first["apps"]) | _owner_roots(last["apps"])
    seen_processes = first.get("processes")
    later_processes = last.get("processes")
    concurrent = -1 if seen_processes is None or later_processes is None else len(
        later_processes-seen_processes-{launch.get("pid",0)})
    report = dict(format=FORMAT,id=uuid4().hex,directory=first["directory"],
                  package=Path(first["package"]).name,started=first["summary"],finished=last["summary"],
                  launch=launch["state"],concurrent=concurrent,changes=[],counts={},omitted=0)
    # Reserve space for bounded child and MSI observations plus the session headers.
    remaining = MAX_LOG_BYTES - 512*1024
    for group in ("apps","files"):
        a,b = first[group],last[group]
        for key in sorted(a.keys()|b.keys()):
            _checked(stop)
            old,new = a.get(key),b.get(key)
            if old==new:
                continue
            source = new or old
            app = group=="apps"
            change = "added" if not old else "missing" if not new else "changed"
            if (not old and _not_seen(first,group,key)) or (not new and _not_seen(last,group,key)):
                change = "unknown"
            path = source["source"] if app else key
            paths = ([r["location"] for r in (old,new) if r and r["location"]] if app
                     else [ntpath.join(first["directory"],key)])
            shared_path = any(_normal(str(p)) in shared for current in paths
                              for p in (Path(current),*Path(current).parents))
            item = dict(kind="registration" if app else source["kind"],path=path,change=change,
                        before=old,after=new,shared=shared_path or (not app and any(row and row["shared"] for row in (old,new))))
            report["counts"][change] = report["counts"].get(change,0)+1
            if len(report["changes"])>=MAX_CHANGES:
                report["omitted"] += 1
                continue
            size = len(json.dumps(item,ensure_ascii=False).encode("utf8"))+2
            if size>remaining:
                report["omitted"] += 1
                continue
            remaining -= size
            report["changes"].append(item)
            if len(report["changes"])%128==0:
                progress("正在比较前后变化",len(report["changes"]))
    _checked(stop)
    return report


def save_report(home, sid, report):
    from operations import write_atomic
    import re
    desktop_account.require_account(sid)
    if not re.fullmatch("[a-f0-9]{32}",report["id"]):
        raise ValueError(INVALID)
    payload = json.dumps(report,ensure_ascii=False,separators=(",",":")).encode("utf8")
    if len(payload)>MAX_LOG_BYTES:
        raise ValueError("跟踪记录超过大小限制。")
    for folder in (home,home/"InstallTracking"):
        folder.mkdir(exist_ok=True)
        info = folder.lstat()
        if linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("跟踪日志目录不可用。")
    target = home/"InstallTracking"/(report["id"]+".json")
    if os.path.lexists(target):
        raise FileExistsError("该编号已有跟踪记录。")
    # Windows rename refuses an existing destination even when a second writer wins the race.
    staging = target.with_name("."+uuid4().hex+".tmp")
    try:
        write_atomic(staging,payload)
        desktop_account.require_account(sid)
        os.rename(staging,target)
    finally:
        staging.unlink(missing_ok=True)
    return target
