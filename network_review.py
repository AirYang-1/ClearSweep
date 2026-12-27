"""Local adapter summary and explicit, single-name Windows resolver checks."""
import ipaddress
import os
import re
import subprocess
import unicodedata
from uuid import uuid4

import desktop_account
import search_index

READ="network-adapters"
CHECK="network-check"
ACTIONS=(READ,CHECK)
CLEAR="flush-dns"
INVALID="未能核对网卡或解析结果，请重新检查。"
NAME="请只输入一个完整的公网域名，不含协议、端口、IP 地址或路径。"
BLOCKED="请使用当前桌面账户核对网络。"
CLEAR_ERROR="Windows 未确认缓存刷新，请检查权限和 DNS 客户端状态。"
PENDING="无法确认缓存刷新结果，请核对 Windows 状态后再操作。"
CLEARED="Windows 已报告 DNS 缓存刷新成功。后续解析会重新建立缓存。"
LOG_ERROR="操作历史无法写入，未刷新 DNS 缓存。"
SETTINGS_ERROR="无法打开网络设置，请从 Windows 设置进入「网络和 Internet」。"
TYPES={"wifi":"Wi-Fi","ethernet":"以太网","ppp":"PPP","tunnel":"隧道","loopback":"回环","other":"其他"}
STATES={"up":"已连接","down":"已断开","dormant":"等待连接","lower":"下层连接断开","missing":"不存在","unknown":"未知"}
RESOLVE={"ok":"已解析","none":"未找到地址","timeout":"解析超时","failed":"解析失败"}
ECHO={"off":"未请求延迟测试","skipped":"已跳过延迟测试","timeout":"未收到回包","unavailable":"无法测量延迟","ok":"收到回包"}
SPECIAL={"local","localhost","lan","internal","home","arpa","onion","test","invalid"}


class Issue(ValueError):
    pass


def guard(sid):
    desktop_account.require_account(sid)
    if not sid:
        raise Issue(BLOCKED)


def normalize(text):
    if not isinstance(text,str) or not 1<=len(text)<=254:
        raise Issue(NAME)
    raw=text.strip()
    if any(c.isspace() or unicodedata.category(c).startswith("C") for c in raw):
        raise Issue(NAME)
    try:
        host=raw.removesuffix(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise Issue(NAME) from None
    labels=host.split(".")
    if (len(host)>253 or len(labels)<2 or labels[-1] in SPECIAL
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",s) for s in labels)
            or not re.fullmatch(r"[a-z]{2,63}|xn--[a-z0-9-]{2,59}",labels[-1])):
        raise Issue(NAME)
    return host


def valid_request(action,payload):
    try:
        if (not search_index.valid_request(payload["request"]) or
                not isinstance(payload["desktopSid"],str) or not payload["desktopSid"]):
            return False
        if action==READ:
            return set(payload)=={"request","desktopSid"}
        return (action==CHECK and set(payload)=={"request","desktopSid","host","echo"}
                and type(payload["echo"]) is bool and payload["host"]==normalize(payload["host"]))
    except (TypeError,KeyError,ValueError):
        return False


def _ips(values,maximum):
    if type(values) is not list or len(values)>maximum:
        return False
    try:
        for value in values:
            if type(value) is not str or len(value)>72 or not re.fullmatch("[0-9a-fA-F.:]+(?:%[0-9]{1,10})?",value):
                return False
            ipaddress.ip_address(value)
    except (ValueError,TypeError):
        return False
    return len(values)==len(set(values))


def _adapter(row):
    return (isinstance(row,dict) and set(row)=={"label","type","state","speed","dhcp","partial","addresses","gateways","dns"}
            and type(row["label"]) is str and len(row["label"])<=256
            and not any(unicodedata.category(c) in ("Cc","Cf","Cs") for c in row["label"])
            and row["type"] in tuple(TYPES) and row["state"] in tuple(STATES)
            and type(row["partial"]) is bool and (row["dhcp"] is None or type(row["dhcp"]) is bool)
            and (row["speed"] is None or type(row["speed"]) is int and 0<row["speed"]<=10**15)
            and all(_ips(row[name],32) for name in ("addresses","gateways","dns")))


def _check(v,payload):
    if (set(v)!={"host","lookup","echo","address","requested","limited","lookupMs","echoMs","answers"}
            or v["host"]!=payload["host"] or v["requested"] is not payload["echo"]
            or v["lookup"] not in tuple(RESOLVE) or v["echo"] not in tuple(ECHO)
            or type(v["lookupMs"]) is not int or not 0<=v["lookupMs"]<=20000
            or type(v["limited"]) is not bool or not _ips(v["answers"],16)
            or v["limited"] and len(v["answers"])!=16
            or bool(v["answers"])!=(v["lookup"]=="ok")):
        return False
    if (v["echo"]=="off")!= (not v["requested"]):
        return False
    if v["echo"] in ("off","skipped"):
        return v["address"]=="" and v["echoMs"] is None
    if not v["answers"] or v["limited"] or v["address"]!=v["answers"][0]:
        return False
    if any(not ipaddress.ip_address(s).is_global or ipaddress.ip_address(s).is_multicast for s in v["answers"]):
        return False
    return (type(v["echoMs"]) is int and 0<=v["echoMs"]<=20000) if v["echo"]=="ok" else v["echoMs"] is None


def valid_report(data,action,payload):
    if (not valid_request(action,payload) or not isinstance(data,dict)
            or set(data)!={"request","action","account","value"} or data["request"]!=payload["request"]
            or data["action"]!=action or data["account"]!=payload["desktopSid"] or type(data["value"]) is not dict):
        return False
    v=data["value"]
    if action==CHECK:
        return _check(v,payload)
    return (set(v)=={"items","partial"} and type(v["items"]) is list and len(v["items"])<=256
            and type(v["partial"]) is bool and all(_adapter(row) for row in v["items"])
            and (v["partial"] or not any(row["partial"] for row in v["items"])))


def _invoke(sid,action,**args):
    from bridge_client import invoke
    guard(sid)
    request=uuid4().hex
    try:
        report=invoke(action,expectedAccount=sid,request=request,**args)
    except (OSError,ValueError,RuntimeError):
        raise Issue(INVALID) from None
    if not valid_report(report,action,dict(desktopSid=sid,request=request,**args)):
        raise Issue(INVALID)
    guard(sid)
    return report["value"]


def adapters(sid):
    overview=_invoke(sid,READ)
    ordered=sorted(overview["items"],key=lambda item:(item["type"]=="loopback",item["state"]!="up",
                                                       item["label"].casefold()))
    return dict(items=[dict(row,kind=TYPES[row["type"]],status=STATES[row["state"]],index=i)
                       for i,row in enumerate(ordered)],partial=overview["partial"])


def lookup(sid,host,echo):
    if type(echo) is not bool or normalize(host)!=host:
        raise Issue(NAME)
    result=_invoke(sid,CHECK,host=host,echo=echo)
    return dict(result,lookupText=RESOLVE[result["lookup"]],echoText=ECHO[result["echo"]])


def settings(sid):
    guard(sid)
    try:
        os.startfile("ms-settings:network-status")
    except OSError:
        raise Issue(SETTINGS_ERROR) from None


def clear(sid,journal):
    from windows_tools import _system_directory
    guard(sid)
    try:
        record=journal.start(CLEAR,{},dict(name="DNS"),"")
        record["account"]=sid
    except (ValueError,OSError):
        raise Issue(LOG_ERROR) from None
    message=""
    try:
        folder=_system_directory()
        guard(sid)
        result=subprocess.run([str(folder/"ipconfig.exe"),"/flushdns"],cwd=folder,timeout=12,
                              stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode!=0:
            message=CLEAR_ERROR
    except subprocess.TimeoutExpired:
        message=PENDING
    except OSError:
        message=CLEAR_ERROR
    try:
        guard(sid)
        journal.complete(record,dict(message=message or CLEARED,unverified=message==PENDING),message)
    except (OSError,ValueError):
        raise Issue(PENDING) from None
    if message:
        raise Issue(message)
    return CLEARED
