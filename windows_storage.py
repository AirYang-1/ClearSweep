"""Fixed, read-only Windows storage categories and their system handoffs."""
from pathlib import PureWindowsPath
from typing import NamedTuple


class Scope(NamedTuple):
    group: int
    name: str
    impact: str
    tool: str
    scope: str = "文件夹及子目录"


GROUPS = ("全部类别", "缓存与临时文件", "更新与回退", "报告与日志", "崩溃转储")
TOOLS = {"cleanup":"磁盘清理", "delivery":"传递优化活动", "recovery":"系统恢复",
         "troubleshoot":"疑难解答", "fonts":"字体设置", "update":"Windows 更新", "storage":"存储设置"}
WER = "错误报告可帮助定位故障。排查问题时保留，是否可清理由 Windows 判断。"
LOG = "仅统计当前目录的 .log 文件。排查更新、组件安装或系统修复问题时请保留日志。"
DUMP = "转储可能含有内存中的私人信息。先确认故障已解决并保留所需样本，避免直接分享。"
FONT = "Windows 使用字体缓存加快文字显示。重建期间程序可能变慢，不建议手动移除。"
SCOPES = {
    "download":Scope(2,"Windows 更新缓存","这是更新下载目录，不能据此判断已安装的补丁。安装或等待重启期间应保留。","update"),
    "temporary":Scope(1,"Windows 临时目录","这里可能含有正在使用的安装和系统文件。请交给 Windows 核对。","cleanup"),
    "delivery":Scope(1,"传递优化缓存","由 Windows 管理。移除后可能需要重新下载。需要时在「磁盘清理」中查看传递优化文件。","delivery","Windows 服务报告的缓存总量"),
    "previous":Scope(2,"以前的 Windows 安装","删除 Windows.old 会失去依赖该目录的版本回退能力。先核对旧个人文件与系统恢复选项。","recovery"),
    "wer-queue":Scope(3,"待处理错误报告 · 系统",WER,"troubleshoot"),
    "wer-archive":Scope(3,"错误报告存档 · 系统",WER,"troubleshoot"),
    "wer-user-queue":Scope(3,"待处理错误报告 · 当前用户",WER,"troubleshoot"),
    "wer-user-archive":Scope(3,"错误报告存档 · 当前用户",WER,"troubleshoot"),
    "crashes":Scope(4,"应用崩溃转储",DUMP,"troubleshoot","默认目录第一层的 .dmp 文件"),
    "mini":Scope(4,"小型内存转储",DUMP,"troubleshoot","默认目录第一层的 .dmp 文件"),
    "memory":Scope(4,"系统内存转储",DUMP,"troubleshoot","默认位置的单个文件"),
    "cbs":Scope(3,"Windows 组件日志",LOG,"troubleshoot","默认目录第一层的 .log 文件"),
    "dism":Scope(3,"DISM 维护日志",LOG,"troubleshoot","默认目录第一层的 .log 文件"),
    "font":Scope(1,"字体服务缓存",FONT,"fonts","默认目录第一层的 .dat 文件"),
    "font-file":Scope(1,"系统字体缓存",FONT,"fonts","默认位置的单个文件"),
}
STATES = {"ready":"已核对", "partial":"部分结果", "missing":"未找到", "denied":"当前权限无法读取",
          "blocked":"位置或文件不符合核验条件", "busy":"文件被占用", "excluded":"命中路径排除规则",
          "unavailable":"暂时无法读取", "cancelled":"已取消", "idle":"待扫描", "unread":"未读取"}
INVALID = "系统存储结果不完整，请重新扫描。"
TEMP_SCOPES = ("download","temporary")
KEYS = {"kind","state","files","allocated","skipped","limited"}
LEVELS = {1:"系统托管", 2:"更新状态", 3:"保留诊断", 4:"含敏感数据"}


def protected(path):
    path=PureWindowsPath(path)
    value=str(path).casefold()+"\\"
    return (path.suffix.lower() in {".dmp",".mdmp",".hdmp",".wer"}
            or path.name.lower()=="fntcache.dat"
            or (path.is_absolute() and len(path.parts)>1 and path.parts[1].lower()=="windows.old")
            or any(middle in value for middle in ("\\microsoft\\windows\\wer\\","\\deliveryoptimization\\cache\\",
                                                   "\\windows\\logs\\cbs\\","\\windows\\logs\\dism\\",
                                                   "\\softwaredistribution\\download\\","\\local\\fontcache\\")))


def valid_item(row):
    data=row.get("managed")
    if (not isinstance(data,dict) or set(data)!=KEYS or not isinstance(data["kind"],str) or data["kind"] not in SCOPES
            or not isinstance(data["state"],str) or data["state"] not in STATES.keys()-{"idle","unread"}
            or any(type(data[k]) is not int or not 0<=data[k]<=12000 for k in ("files","skipped"))
            or type(data["limited"]) is not bool or row.get("rule")!="windows"
            or any(row.get(k) is not False for k in ("canClean","canBrowse","selected"))
            or row.get("stamp")!="" or row.get("browsePath")!="" or row.get("modelInfo") is not None
            or type(row.get("bytes")) is not int or not 0<=row["bytes"]<2**63):
        return False
    state, source, allocation = data["state"], data["kind"], data["allocated"]
    measured=state=="ready" or data["files"]>0
    if (row.get("measured") is not measured or not measured and row["bytes"]!=0
            or allocation is not None and (not measured or type(allocation) is not int or not 0<=allocation<2**63)
            or (data["skipped"] or data["limited"] or data["files"] and state!="ready") and state not in ("partial","cancelled")):
        return False
    if source=="delivery":
        return (not data["files"] and not data["skipped"] and not data["limited"] and allocation is None
                and row.get("path")=="" and state in ("ready","unavailable"))
    path=row.get("path")
    if not isinstance(path,str) or not PureWindowsPath(path).is_absolute() or len(PureWindowsPath(path).drive)!=2:
        return False
    return bool(data["files"] or (not row["bytes"] and not allocation))


def validate(rows, section, cancelled):
    kinds=[]
    for row in rows:
        if row.get("managed") is None and section!="managed" and row.get("rule")!="windows":
            continue
        if section not in ("system","managed") or not valid_item(row):
            return False
        if row["managed"]["state"]=="cancelled" and not cancelled:
            return False
        kinds.append(row["managed"]["kind"])
    if section=="managed":
        return kinds==list(SCOPES)[:len(kinds)] and (cancelled or len(kinds)==len(SCOPES))
    return len(kinds)==len(set(kinds)) and set(kinds).issubset(TEMP_SCOPES)


def describe(source,row,format_size,scanned):
    scope=SCOPES[source]
    detail=row["managed"] if row else {}
    state=detail.get("state","unread" if scanned else "idle")
    size=detail.get("allocated")
    measured=bool(row and row["measured"])
    level="回退风险" if source=="previous" else "可重建缓存" if source in ("delivery","font","font-file") else LEVELS[scope.group]
    return dict(key=source,title=scope.name,group=scope.group,category=GROUPS[scope.group],level=level,
                scope=scope.scope,explanation=scope.impact,tool=TOOLS[scope.tool],state=state,status=STATES[state],
                path=row["path"] if row else "", measured=measured,
                size=format_size(row["bytes"]) if measured else "—",
                disk=format_size(size) if size is not None else "—",files=detail.get("files",0),
                skipped=detail.get("skipped",0),limited=detail.get("limited",False))


def catalog(items,scanned,focus,format_size):
    indexed={r["managed"]["kind"]:r for r in items if r.get("managed")}
    return dict(groups=list(GROUPS),scanned=scanned,focus=focus,
                ready=sum(r["managed"]["state"]=="ready" for r in indexed.values()),
                rows=[describe(key,indexed.get(key),format_size,scanned) for key in SCOPES])
