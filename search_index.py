"""Fixed-scope, read-only Windows Search disk usage. Reports stay in memory."""
from pathlib import PureWindowsPath
import re

READ = "search-index"
INSPECT = "inspect-index"
ACTIONS = {READ, INSPECT}
LABELS = {READ:"读取搜索索引占用", INSPECT:"授权查看索引占用"}
PROGRESS = {READ:"正在读取搜索索引大小…", INSPECT:"等待授权读取索引大小…"}
INVALID = "无法核实索引占用。请按 F5 重新读取。"
PROMPT = "仅查询 Windows.db 和 Windows.edb 的大小、位置及 Windows 搜索服务状态。不会读取搜索内容、启动服务或重建索引。"
FILES = ("Windows.db", "Windows.edb")
SERVICES = {"running":"运行中","stopped":"已停止","paused":"已暂停","changing":"状态切换中","unknown":"未知"}
STATES = {
    "ready":"已读取文件信息", "missing":"未找到", "logical":"仅取得文件长度", "blocked":"位置或文件不符合核验条件",
    "denied":"当前权限无法读取", "busy":"文件被占用", "unavailable":"暂时无法读取",
    "cancelled":"已取消本次授权。", "excluded":"命中路径排除规则",
}
FIELDS = {"action","account","request","service","state","source","directory","rows"}
ROWS = {"name","length","allocated","state"}


def valid_request(value):
    return isinstance(value,str) and value!="0"*32 and re.fullmatch("[a-f0-9]{32}",value) is not None


def valid_row(row,name):
    if (not isinstance(row,dict) or set(row)!=ROWS or row["name"]!=name or not isinstance(row["state"],str)
            or row["state"] not in ("ready","logical","denied","unavailable","busy","missing","blocked")):
        return False
    for field,known in (("length",row["state"] in ("ready","logical")),("allocated",row["state"]=="ready")):
        value=row[field]
        if known:
            if type(value) is not int or not 0<=value<2**63:
                return False
        elif value is not None:
            return False
    return True


def valid_report(data,action,payload):
    if (not isinstance(data,dict) or set(data)!=FIELDS or action not in ACTIONS
            or any(not isinstance(data[key],str) for key in FIELDS-{"rows"})
            or data["action"]!=action or data["request"]!=payload.get("request")
            or not valid_request(data["request"]) or not data["account"]
            or data["account"]!=payload.get("desktopSid") or data["service"] not in SERVICES
            or data["state"] not in STATES or data["state"]=="logical" or not isinstance(data["rows"],list)):
        return False
    state=data["state"]
    directory=data["directory"]
    if state=="cancelled":
        return action==INSPECT and not directory and not data["source"] and not data["rows"]
    if not directory:
        return not data["rows"] and not data["source"] and state in ("unavailable","blocked")
    path=PureWindowsPath(directory)
    if (data["source"] not in ("default","configured") or not re.match(r"^[A-Za-z]:\\",directory)
            or len(directory)>1080 or str(path)!=directory or ".." in path.parts
            or any(c in directory[2:] for c in ':*?<>|"%') or any(ord(c)<32 for c in directory)
            or len(path.parts)<4 or path.parts[-2:]!=("Applications","Windows")):
        return False
    if state!="ready":
        return not data["rows"]
    return len(data["rows"])==2 and all(valid_row(row,name) for row,name in zip(data["rows"],FILES))


def denied(data):
    return (data.get("state")=="denied" or any(r["state"]=="denied" for r in data.get("rows",())))


def view(data,hosted,format_size):
    if not data:
        return {"active":False}
    state=data["state"]
    rows=[]
    for row in data.get("rows",()):
        rows.append(dict(row, status=STATES[row["state"]],
                         size=format_size(row["allocated"]) if row["allocated"] is not None else "—",
                         logical=format_size(row["length"]) if row["length"] is not None else "—"))
    inspect=denied(data) and data.get("action")==READ
    if state=="ready":
        if all(row["state"]=="missing" for row in rows):
            message="在这个位置没有找到两种数据库文件。请在索引选项中核对当前目录。"
        elif denied(data):
            message=STATES["denied"]
        elif any(row["state"] not in ("ready","missing") for row in rows):
            message="仅显示已核实的大小。缺少的数据以横线表示。"
        else:
            message="各文件单独列出。仅凭文件存在无法判断当前使用的是哪一个。"
    else:
        message=data.get("message",STATES.get(state,INVALID))
    if inspect and not hosted:
        message="当前权限无法读取。可从单文件程序单独授权查看。"
    return dict(active=True,state=state,service=SERVICES.get(data.get("service"),"未知"),rows=rows,
                directory=data.get("directory",""),source=data.get("source",""),message=message,
                canInspect=hosted and inspect,restricted=denied(data),busy=state=="loading")
