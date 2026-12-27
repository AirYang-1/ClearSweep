"""Revalidate one logged change against fresh Windows state before offering an action."""
import ntpath
from pathlib import Path
import re
import stat

import desktop_account
from bridge_client import invoke
from space_analysis import linked, snapshot_identity
from uninstall_queue import desktop_ready
import tracking_engine as engine
import tracking_logs as logs

LIMIT = 1024
CHANGED = "文件或目录身份已变化，已保留原文件。"
UNKNOWN = "缺少唯一的本机安装归属，不能按此记录处理。"
INCOMPLETE = "跟踪范围不完整，不能按记录回退。"
NO_PROOF = "未记录此文件的原生标识，不能回退。"
INDEPENDENT = "此项已标为同期独立安装，请在软件管理中单独核对。"
ADDED_ONLY = "只处理新出现的登记或独立文件，不撤销已有项目的变化。"
SHARED = "共用项、受保护项和硬链接不能按记录处理。"
COMMAND = "当前卸载登记不完整或已变化。"
NEEDS_LINK = "仅有时间关联或缺少安装证据，不能按记录处理。"
ROOT_ID = re.compile(r"[0-9A-F]{16}(?::[0-9A-F]{16}){3}")
STAMP = re.compile(r"[0-9A-F]{64}")


def _complete(report):
    return not (report["omitted"] or report["started"]["gaps"] or report["finished"]["gaps"])


def _target(report,index,*,honor_labels=True):
    if not _complete(report):
        raise ValueError(INCOMPLETE)
    if type(index) is not int or not 0<=index<len(report["changes"]):
        raise ValueError(UNKNOWN)
    row = report["changes"][index]
    if row["kind"]!="registration" or row["change"]!="added" or row["before"] or not row["after"]:
        raise ValueError(ADDED_ONLY)
    app = row["after"]
    if row["shared"] or app["restricted"]:
        raise ValueError(SHARED)
    if honor_labels and any(mark["index"]==index and mark["role"]=="independent" for mark in report.get("roles",())):
        raise ValueError(INDEPENDENT)
    if not any(link["index"]==index and link["kind"] in ("child","msi")
               for link in report.get("affinity",{}).get("rows",())):
        raise ValueError(NEEDS_LINK)
    if (not app["location"] or not app["version"] or not app["publisher"] or
            not re.fullmatch("[1-9][0-9]{0,18}",app["revision"])):
        raise ValueError(COMMAND)
    return dict(session=report["id"],**{key:app[key] for key in
            ("name","publisher","version","location","source","view","revision")})


def _single_owner(report):
    if (not _complete(report) or report["started"]["rootState"]!="absent"
            or report["finished"]["rootState"]!="present" or not report["directory"]):
        raise ValueError(UNKNOWN)
    root = engine._normal(report["directory"])
    candidates = []
    for index,row in enumerate(report["changes"]):
        if row["kind"]!="registration" or not row["after"] or not row["after"]["location"]:
            continue
        folder = engine._normal(row["after"]["location"])
        if engine._under(folder,root) or engine._under(root,folder):
            candidates.append((index,folder))
    if len(candidates)!=1 or candidates[0][1]!=root:
        raise ValueError(UNKNOWN)
    return candidates[0][0]


def _file(report,index):
    row = report["changes"][index]
    if row["kind"]!="file" or row["change"]!="added" or not row["after"] or row["before"]:
        raise ValueError(ADDED_ONLY)
    if row["shared"] or row["after"]["shared"] or not row["after"]["identity"]:
        raise ValueError(SHARED)
    return ntpath.join(report["directory"],row["path"])


def _unchanged(report,index):
    path = Path(_file(report,index))
    info = path.lstat()
    old = report["changes"][index]["after"]
    if (not stat.S_ISREG(info.st_mode) or linked(info) or info.st_nlink!=1
            or snapshot_identity(info)!=old["identity"] or info.st_size!=old["size"]
            or info.st_mtime_ns!=old["modified"]):
        raise ValueError(CHANGED)
    return str(path)


def _directory(report):
    info = engine._root(report["directory"])
    if info is None or snapshot_identity(info)!=report["finished"]["rootId"]:
        raise ValueError(CHANGED)


def seal(report,sid,stop,progress):
    """Failure to collect additional evidence must never discard a valid observation."""
    try:
        owner = _single_owner(report)
        target = _target(report,owner)
        _directory(report)
        candidates = []
        for index,row in enumerate(report["changes"]):
            engine._checked(stop)
            if len(candidates)>=LIMIT:
                break
            if row["kind"]!="file":
                continue
            try:
                candidates.append((index,_unchanged(report,index)))
            except (OSError,ValueError):
                continue
        if not candidates:
            return
        progress("正在核对新增文件身份",len(candidates))
        data = invoke("tracking-proof",tracking=target,paths=[path for _,path in candidates],
                      scan_stop=stop,expectedAccount=sid)
        engine._checked(stop)
        if (not isinstance(data,dict) or not isinstance(data.get("rootId"),str)
                or not ROOT_ID.fullmatch(data["rootId"]) or not isinstance(data.get("stamps"),list)
                or len(data["stamps"])>len(candidates)):
            return
        _directory(report)
        stamps = []
        for (index,path),token in zip(candidates,data["stamps"]):
            engine._checked(stop)
            if not isinstance(token,str) or not STAMP.fullmatch(token):
                continue
            try:
                if _unchanged(report,index)==path:
                    stamps.append(dict(index=index,stamp=token))
            except (OSError,ValueError):
                continue
        if stamps:
            report["recovery"] = dict(owner=owner,rootId=data["rootId"],files=stamps)
    except InterruptedError:
        raise
    except (OSError,RuntimeError,ValueError):
        engine._checked(stop)


def validate(report):
    info = report["recovery"]
    logs._keys(info,"owner rootId files")
    logs._require(type(info["owner"]) is int and _single_owner(report)==info["owner"])
    _target(report,info["owner"],honor_labels=False)
    logs._require(ROOT_ID.fullmatch(logs._text(info["rootId"],67)))
    logs._require(isinstance(info["files"],list) and 1<=len(info["files"])<=LIMIT)
    seen = set()
    for item in info["files"]:
        logs._keys(item,"index stamp")
        logs._number(item["index"],0,len(report["changes"])-1)
        logs._require(STAMP.fullmatch(logs._text(item["stamp"],64)) and item["index"] not in seen)
        _file(report,item["index"])
        seen.add(item["index"])


def request(report,index):
    if type(index) is not int or not 0<=index<len(report["changes"]):
        raise ValueError(UNKNOWN)
    row = report["changes"][index]
    if row["kind"]=="registration":
        return dict(tracking=_target(report,index))
    if not _complete(report):
        raise ValueError(INCOMPLETE)
    path = _file(report,index)
    info = report.get("recovery")
    if not info:
        raise ValueError(NO_PROOF)
    owner = _single_owner(report)
    target = _target(report,owner)
    token = next((f["stamp"] for f in info["files"] if f["index"]==index),"")
    if not token or info["owner"]!=owner:
        raise ValueError(NO_PROOF)
    return dict(tracking=target,path=path,rootId=info["rootId"],stamp=token)


def inspect(home,report,index,sid,stop):
    desktop_account.require_account(sid)
    engine._checked(stop)
    if not logs.ID.fullmatch(report["id"]):
        raise ValueError(logs.INVALID)
    path = home/"InstallTracking"/(report["id"]+".json")
    stored,_,_ = logs.read(path,engine.MAX_LOG_BYTES,local=True)
    if logs._attach(home,stored[0])!=report:
        raise ValueError(logs.STALE)
    payload = request(report,index)
    engine._checked(stop)
    data = invoke("tracking-inspect",expectedAccount=sid,scan_stop=stop,**payload)
    engine._checked(stop)
    if not isinstance(data,dict):
        raise ValueError(UNKNOWN)
    if "path" in payload:
        if data.get("kind")!="file" or (data.get("path"),data.get("stamp"))!=(payload["path"],payload["stamp"]):
            raise ValueError(CHANGED)
        _directory(report)
        _unchanged(report,index)
        return "tracking-recycle",payload
    current = data.get("app")
    kind = data.get("kind")
    expected = payload["tracking"]
    if (kind not in ("uninstall","orphan") or not desktop_ready(current) or current["category"]!="apps"
            or current["registryRevision"]!=expected["revision"] or
            any(current[k]!=expected[k] for k in ("view","publisher","version","name","location","source"))):
        raise ValueError(COMMAND)
    return ("uninstall" if kind=="uninstall" else "remove-registry"),dict(payload,app=current)
