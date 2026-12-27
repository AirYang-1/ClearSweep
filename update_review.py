"""Local Windows update evidence. History events alone never authorize removal."""
from dataclasses import dataclass
from datetime import datetime
import re
from uuid import uuid4

import desktop_account

TITLE = "更新与防护"
ABOUT = "读取本机系统补丁、Microsoft Defender 摘要及指定策略记录。更新历史与离线目录可稍后单独核对。"
CURRENT = "正在读取系统补丁和防护摘要…"
MORE = "正在读取本机更新历史与离线目录…"
INVALID = "补丁或防护数据无法核实。请重新核对或打开 Windows 设置。"
PARTIAL = "部分来源未返回完整信息。未知状态不代表已关闭或已卸载。"
INCOMPLETE = "部分更新历史或离线目录不可用。保留已核实的来源。"
HISTORY_NOTICE = "更新代理会读取最近 200 条历史和最多 512 项本机目录记录。Windows 可能按需启动更新服务。不会联网搜索、下载安装或卸载更新。"
BASE, HISTORY, CATALOG = "windows-update-summary", "windows-update-events", "windows-update-catalog"
ACTIONS = {BASE,HISTORY,CATALOG}
FILTERS = (("all","全部"),("health","防护与策略"),("installed","本机已安装"),("events","有更新历史"),
           ("failed","失败或中断"),("removable","标记可卸载"))
MARKS={"present":"发现策略记录","absent":"未发现指定记录","unknown":"未知"}
MODES={"active":"正常运行","passive":"被动模式","edr":"EDR 阻止模式","unknown":"未知"}
OUTCOMES=("未开始","进行中","成功","完成但有错误","失败","已中止")
KB=re.compile(r"KB[0-9]{4,10}\Z")
GUID=re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
QUICK_DATE=re.compile(r"[0-9]{1,4}[-./][0-9]{1,2}[-./][0-9]{1,4}\Z")
UPDATE_URI={"update-history":"ms-settings:windowsupdate-history","security":"ms-settings:windowsdefender"}


def _clock(value,fmt):
    if not isinstance(value,str):
        return False
    if not value:
        return True
    try:
        return datetime.strptime(value,fmt).strftime(fmt)==value
    except ValueError:
        return False


def _flag(v):
    return type(v) is bool or v is None


def _summary(data):
    if (set(data)!={"hotfixes","updatePolicy","protectionPolicy","defender","items"}
            or data["hotfixes"] not in ("ready","partial","unavailable")
            or any(data[k] not in tuple(MARKS) for k in ("updatePolicy","protectionPolicy"))
            or type(data["items"]) is not list or len(data["items"])>512
            or data["hotfixes"]=="unavailable" and data["items"]):
        return False
    status=data["defender"]
    if status is not None and (type(status) is not dict or set(status)!={"mode","antivirus","realTime","updated"}
            or status["mode"] not in tuple(MODES) or not _flag(status["antivirus"]) or not _flag(status["realTime"])
            or not _clock(status["updated"],"%Y-%m-%d %H:%M")):
        return False
    return all(type(r) is dict and set(r)=={"kb","installed"} and isinstance(r["kb"],str) and KB.fullmatch(r["kb"])
               and isinstance(r["installed"],str) and (not r["installed"] or QUICK_DATE.fullmatch(r["installed"]))
               for r in data["items"])


def _entry(row,history):
    if (type(row) is not dict or set(row)!={"key","revision","title","operation","outcome","stamp","code","removable","articles"}
            or not isinstance(row["key"],str) or not GUID.fullmatch(row["key"]) or not row["key"].strip("-0")
            or type(row["revision"]) is not int or not 0<=row["revision"]<2**31
            or not isinstance(row["title"],str) or not row["title"].strip() or len(row["title"])>420
            or any(ord(c)<32 or c in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069" for c in row["title"])
            or type(row["operation"]) is not int or type(row["outcome"]) is not int
            or type(row["articles"]) is not list or not isinstance(row["code"],str)):
        return False
    if history:
        return (row["operation"] in (1,2) and 0<=row["outcome"]<=5 and not row["articles"] and row["removable"] is None
                and bool(re.fullmatch("[0-9A-F]{8}",row["code"])) and _clock(row["stamp"],"%Y-%m-%d %H:%M:%S"))
    return (row["operation"]==row["outcome"]==0 and row["code"]==row["stamp"]=="" and _flag(row["removable"])
            and len(row["articles"])<=16 and all(isinstance(x,str) and KB.fullmatch(x) for x in row["articles"]))


def valid_report(data,action,payload):
    if (type(data) is not dict or set(data)!={"action","request","account","value"} or action not in ACTIONS
            or data["action"]!=action or not data["account"] or data["account"]!=payload.get("desktopSid")
            or not isinstance(data["request"],str) or not re.fullmatch(r"[0-9a-f]{32}",data["request"])
            or data["request"]=="0"*32 or data["request"]!=payload.get("request") or type(data["value"]) is not dict):
        return False
    content=data["value"]
    if action==BASE:
        return _summary(content)
    if (set(content)!={"total","partial","items"} or type(content["items"]) is not list
            or type(content["partial"]) is not bool or type(content["total"]) is not int
            or not len(content["items"])<=content["total"]<2**31 or len(content["items"])>(200 if action==HISTORY else 512)
            or not content["partial"] and len(content["items"])!=content["total"]):
        return False
    return all(_entry(r,action==HISTORY) for r in content["items"])


@dataclass(frozen=True)
class Summary:
    rows: tuple
    partial: bool


@dataclass(frozen=True)
class Catalog:
    history: dict | None
    installed: dict | None
    partial: bool


SNAPSHOT=Summary


def _get(account,action):
    from bridge_client import invoke
    request=uuid4().hex
    packet=invoke(action,request=request,expectedAccount=account)
    if not valid_report(packet,action,{"desktopSid":account,"request":request}):
        raise ValueError(INVALID)
    return packet["value"]


def expand(account):
    results=[]
    for action in (HISTORY,CATALOG):
        desktop_account.require_account(account)
        try:
            result=_get(account,action)
        except (RuntimeError,ValueError,OSError):
            result=None
        results.append(result)
    desktop_account.require_account(account)
    bad=any(r is None or r["partial"] for r in results)
    if results[1]:
        entries=results[1]["items"]
        if len(entries)!=len({(item["key"],item["revision"]) for item in entries}):
            # Conflicting installation flags must never be resolved by row order.
            results[1]=None
            bad=True
    return Catalog(*results,partial=bad)



def _switch(value):
    return "已启用" if value is True else "已关闭" if value is False else "未知"


def _card(identity,title,tag,subtitle,group,glyph,reason,fields,copy="",categories=(),extra=""):
    keywords=" ".join((identity,title,subtitle,tag,extra,*(str(v) for _,v,_ in fields)))
    return dict(id=identity,title=title,tag=tag,subtitle=subtitle,group=group,glyph=glyph,icon="",reason=reason,
                fields=tuple(fields),copy=copy,categories=categories,keywords=keywords)


def collect(account):
    base=_get(account,BASE)
    status=base["defender"] or {}
    mode=MODES[status.get("mode","unknown")]
    partial=(base["hotfixes"]!="ready" or mode=="未知" or not status.get("updated")
             or any(status.get(k) is None for k in ("antivirus","realTime"))
             or "unknown" in (base["updatePolicy"],base["protectionPolicy"]))
    rows=[_card("health:defender","Microsoft Defender",mode,status.get("updated",""),"health","pulse",
                "仅反映 Defender。被动或未知状态不能说明其他安全软件是否生效。策略记录只表示存在。",
                [("运行模式",mode,True),("防病毒",_switch(status.get("antivirus")),True),
                 ("实时保护",_switch(status.get("realTime")),True),
                 ("安全情报更新时间",status.get("updated") or "未知",not status.get("updated")),
                 ("计算机实时保护策略",MARKS[base["protectionPolicy"]],True),
                 ("数据来源","MSFT_MpComputerStatus",False)],extra="防护 安全 security antivirus")]
    fixes={}
    for item in base["items"]:
        dates=fixes.setdefault(item["kb"],[])
        if item["installed"] and item["installed"] not in dates:
            dates.append(item["installed"])
    source={"unavailable":"无法读取","partial":"部分结果","ready":"已核对"}[base["hotfixes"]]
    rows.append(_card("health:updates","Windows Update",source,"CBS","health","refresh",
                      "只含系统组件维护记录，不能代表全部更新。指定策略是否实际生效，请在 Windows 中核对。",
                      [("系统补丁记录",source,True),("补丁编号数",str(len(fixes)) if base["hotfixes"]!="unavailable" else "—",False),
                       ("计算机自动更新策略",MARKS[base["updatePolicy"]],True),
                       ("数据来源","Win32_QuickFixEngineering",False)],extra="更新 补丁 政策 策略 policy"))
    for kb,dates in sorted(fixes.items(),key=lambda item:int(item[0][2:]),reverse=True):
        rows.append(_card("qfe:"+kb,kb,"系统补丁"," · ".join(dates),"installed","layers",
                          "系统记录了此补丁。安装日期按来源显示，能否卸载请到 Windows 更新历史核对。",
                          [("补丁编号",kb,False),("安装日期（来源记录）"," · ".join(dates) or "未知",not dates),
                           ("数据来源","Win32_QuickFixEngineering",False)],copy=kb))
    return Summary(tuple(rows),partial)


def _update(identity,events,current,matched):
    name,revision=identity
    source=current or events[0]
    categories=[]
    if events:
        categories.append("events")
    if any(e["outcome"] in (3,4,5) for e in events):
        categories.append("failed")
    reason="历史操作不能证明当前仍已安装或可以卸载。请在 Windows 更新历史中核对。"
    removable="未知"
    ids=()
    if current:
        categories.append("installed")
        ids=tuple(dict.fromkeys(current["articles"]))
        if current["removable"] is True:
            categories.append("removable")
            removable="标记可卸载"
            reason="本机目录标记可卸载。打开更新历史，在 Windows 的卸载更新页面核对条件和影响。"
        else:
            if current["removable"] is False:
                removable="未标记可卸载"
            reason="本机目录记录为已安装。卸载条件以 Windows 设置为准。"
    tag=("标记可卸载" if "removable" in categories else "本机已安装" if current
         else OUTCOMES[events[0]["outcome"]])
    fields=[("当前安装状态","本机已安装" if current else "未知",True),("卸载标记",removable,True)]
    errors=[e for e in events if e["outcome"] in (3,4,5)]
    if errors:
        latest=errors[0]
        fields.append(("最近异常记录",(latest["stamp"] or "—")+"  ·  0x"+latest["code"],False))
    if ids:
        fields.append(("补丁编号"," · ".join(ids),False))
    for kb in ids:
        if kb in matched:
            fields.append(("系统补丁",kb+"  ·  "+(matched[kb]["subtitle"] or "—"),False))
    fields.extend([("更新标识",name,False),("修订号",str(revision),False),
                   ("数据来源","Windows Update Agent"+(" + Win32_QuickFixEngineering" if any(k in matched for k in ids) else ""),False)])
    if events:
        fields.append(("历史操作数",str(len(events)),False))
    for event in events:
        verb="安装" if event["operation"]==1 else "卸载"
        fields.append((verb,OUTCOMES[event["outcome"]],True))
        fields.append(("时间与结果码",(event["stamp"] or "—")+"  ·  0x"+event["code"],False))
    subtitle=" · ".join([*ids,events[0]["stamp"] if events else "WUA"]).strip(" ·")
    return _card(f"wua:{name}:{revision}",source["title"],tag,subtitle,"wua",
                 "clock" if events else "refresh",reason,fields,copy=ids[0] if len(ids)==1 else name,
                 categories=tuple(categories),extra=" ".join(r["title"] for r in events))


def present(snapshot, catalog):
    if catalog is None:
        return list(snapshot.rows)
    # Windows Update history is newest first. A KB number is not a package identity.
    history={}
    for row in (catalog.history or {}).get("items",[]):
        history.setdefault((row["key"],row["revision"]),[]).append(row)
    installed={}
    references={}
    for row in (catalog.installed or {}).get("items",[]):
        installed[(row["key"],row["revision"])]=row
        for kb in set(row["articles"]):
            references[kb]=references.get(kb,0)+1
    # An incomplete catalog cannot establish that exactly one package mentions a KB.
    matched={r["title"]:r for r in snapshot.rows if r["group"]=="installed" and references.get(r["title"])==1
             and catalog.installed and not catalog.installed["partial"]}
    result=[]
    for row in snapshot.rows:
        if row["id"]=="health:updates":
            fields=list(row["fields"])
            for label,value in (("历史条数（已读／总数）",catalog.history),("离线目录（已读／总数）",catalog.installed)):
                fields.append((label,f'{len(value["items"])} / {value["total"]}' if value is not None else "无法读取",value is None))
            result.append(dict(row,fields=tuple(fields)))
        elif row["group"]=="health":
            result.append(row)
    result.extend(_update(key,history.get(key,[]),installed.get(key),matched)
                  for key in dict.fromkeys((*history,*installed)))
    result.extend(r for r in snapshot.rows if r["group"]=="installed" and r["title"] not in matched)
    return result


def detail(row,catalog):
    return row["fields"],[]


def tools(row):
    return [("update-history","更新历史","clock"),("security","Windows 安全中心","pulse")]


def open_settings(key):
    import os
    os.startfile(UPDATE_URI[key])
