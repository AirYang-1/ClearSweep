"""The restore-point list stays in memory. Only creation has a journal entry."""
from datetime import datetime
import re
from uuid import uuid4

READ = "restore-points"
INSPECT = "inspect-points"
CREATE = "create-point"
APPROVAL = frozenset((INSPECT, CREATE))
ACTIONS = APPROVAL | {READ}
LABELS = {READ:"读取还原点", INSPECT:"授权查看还原点", CREATE:"创建还原点"}
PROGRESS = {READ:"正在读取 Windows 还原点…", INSPECT:"等待确认读取本机还原点…",
            CREATE:"等待授权并核对新还原点…"}
INVALID = "未能核对本次系统恢复结果，请先刷新。"
NOT_HOSTED = "请使用本机固定磁盘上的 ClearSweep 单文件程序完成此操作。"
STATUS = {
    "denied":"当前权限无法读取还原点。可单独授权查看。",
    "policy":"系统策略已禁用系统还原。",
    "partial":"还原点清单不完整，暂不能创建。",
    "unavailable":"还原点服务暂不可用，请在 Windows 中检查系统保护。",
    "cancelled":"已取消本次授权。",
    "duplicate":"已有同名还原点，未再次提交。",
    "failed":"Windows 未接受创建请求，请检查系统保护。",
    "unknown":"无法核实新还原点。请先核对 Windows 中的记录，避免重复提交。",
    "unchanged":"未查到本次新增记录。Windows 可能因近期已有还原点而跳过创建。",
    "created":"已确认新还原点。",
    "ready":"已读取 Windows 还原点。",
    "empty":"未列出还原点。请在 Windows 中核对各磁盘的保护状态。",
}
PROMPTS = {
    INSPECT:("授权查看本机还原点？", "仅查询 Windows 还原点的名称、时间、类型和序号。离开此页后清空结果，不会更改系统保护。"),
    CREATE:("创建一个 Windows 还原点？",
            "Windows 将为已启用保护的磁盘创建还原点，占用系统保护空间。不会启用保护、修改创建间隔或执行还原。"),
}
GUIDANCE = "请使用当前桌面账户，在 Windows 授权后再次核对操作。"
FIELDS = {"account","action","request","state","sequence","total","rows"}
READ_STATES = {"ready","denied","policy","partial","unavailable"}
CREATE_STATES = (READ_STATES - {"ready"}) | {"created","unknown","unchanged","failed","duplicate"}
TYPES = {0:"安装应用",1:"卸载应用",10:"安装驱动",12:"更改设置"}


def label(request):
    return "ClearSweep " + request[:12]


def preview(action, tr):
    request = uuid4().hex
    title, body = PROMPTS[action]
    lines = [tr(body),tr(GUIDANCE)]
    if action == CREATE:
        lines.insert(0, label(request))
    return request, tr(title), "\n\n".join(lines)


def valid_request(action, request):
    if action == READ:
        return request == ""
    return (action in APPROVAL and isinstance(request,str) and request != "0"*32
            and re.fullmatch("[a-f0-9]{32}",request) is not None)


def valid_report(data, action, payload):
    if not isinstance(data,dict) or set(data) != FIELDS:
        return False
    state, sequence, rows, total = (data[k] for k in ("state","sequence","rows","total"))
    if (data["action"]!=action or not data["account"] or data["account"]!=payload.get("desktopSid")
            or data["request"]!=payload.get("request") or not valid_request(action,data["request"])
            or not isinstance(state,str) or type(total) is not int or not 0<=total<=1024
            or type(sequence) is not int or not 0<=sequence<=0xffffffff
            or not isinstance(rows,list) or len(rows)!=min(total,24)):
        return False
    if state=="cancelled":
        return action in APPROVAL and total==sequence==0
    if (state not in (CREATE_STATES if action==CREATE else READ_STATES)
            or (state=="created") != bool(sequence) or (state=="duplicate" and not total)
            or (state in ("denied","policy","unavailable","failed") and total)):
        return False
    ids=set()
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={"title","time","sequence","kind"}
                or type(row["kind"]) is not int or not 0<=row["kind"]<=0xffffffff
                or type(row["sequence"]) is not int or not 0<row["sequence"]<=0xffffffff
                or row["sequence"] in ids or not isinstance(row["title"],str)
                or len(row["title"])>200 or any(not c.isprintable() for c in row["title"])
                or not isinstance(row["time"],str) or len(row["time"])!=19):
            return False
        try:
            stamp=datetime.fromisoformat(row["time"])
        except ValueError:
            return False
        if stamp.isoformat(" ")!=row["time"]:
            return False
        ids.add(row["sequence"])
    if sequence:
        matches=[row["sequence"] for row in rows if row["title"]==label(data["request"])]
        if matches!=[sequence] or rows[0]["sequence"]!=sequence:
            return False
    return True


def status(data):
    state=data["state"]
    if state=="denied" and data["action"]!=READ:
        return "Windows 仍未允许读取。请打开系统保护核对。"
    return STATUS["empty" if state=="ready" and not data["total"] else state]


def history_state(result, error):
    if result.get("unverified") or result.get("state") in ("unknown","unchanged"):
        return "待核对"
    if error:
        return "失败"
    return {"created":"完成", "cancelled":"已取消", "duplicate":"已取消"}.get(result.get("state"),"失败")


def view(data, hosted):
    state=data.get("state","")
    last=data.get("action","")
    rows=[dict(row,category=TYPES.get(row["kind"],"其他类型")) for row in data.get("rows",())]
    return dict(state=state,action=last,rows=rows,total=data.get("total",0),active=bool(data),
                newSequence=data.get("sequence",0),message=data.get("message",""),
                canInspect=hosted and (state in ("cancelled","unknown","unchanged","failed","error","duplicate")
                                      or (state=="denied" and last==READ)),
                canCreate=hosted and (state=="ready" or (state=="denied" and last==READ)))
