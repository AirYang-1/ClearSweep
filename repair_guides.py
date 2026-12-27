"""Symptom-based Windows checks. Only aggregate session data is retained."""
import ctypes as ct
from ctypes import wintypes as w
from dataclasses import dataclass
from datetime import datetime
import os
import sys

import desktop_account
import hosts_review
import network_review
import path_review
import windows_tools

IDLE="选择症状后核对现状。只保留本次运行的首次和最近读数，不会自动修复。"
PROGRESS="正在核对当前项目…"
PARTIAL="本次读取不完整，暂不比较。如有先前的完整基准，将继续保留。"
FAILED="当前项目读取失败。检查权限和系统版本后重试。"
NO_LAUNCH="无法打开对应的系统工具。请按说明在 Windows 中核对。"
OPENED="已请求打开系统工具。处理后请回到这里重新核对，并复现原来的操作。"
ONCE="已记下首次读数。处理后点「重新核对」查看变化。"
AGAIN="已完成复核。读数变化不代表问题已解决，请按提示验证原来的症状。"
UNSUPPORTED="此检查适用于 Windows 10 或 11 桌面版。"
SERVICE_NOTE="按需启动的服务可能处于停止状态。请结合原来的报错核对，勿仅凭状态调整启动方式。"


@dataclass(frozen=True)
class Guide:
    key: str
    group: str
    title: str
    summary: str
    step: str
    verify: str
    tool: str
    detail: str=""
    services: tuple=()
    aliases: str=""
    minimum: int=10240


GUIDES=(
    Guide("setup","apps","安装或卸载失败","核对 Windows Installer 服务和系统盘可用空间。",
          "先关闭目标软件并记下错误码。在「程序和功能」确认产品和版本，优先使用厂商提供的修复入口。",
          "回到软件清单刷新，核对产品版本与卸载历史。不要反复启动同一安装器。",
          "programs","services",("msiserver",),"msi setup 1603 1618 installer uninstall"),
    Guide("path","apps","终端找不到命令","核对已保存的用户和系统 PATH，仅统计缺失、重复与无法确认的条目。",
          "先核对软件是否安装及其目录。更改 PATH 前保留原值，旧终端可能仍使用原来的环境。",
          "打开一个新终端，重新核对原命令能否找到正确的程序。",
          "environment","path",aliases="PATH cmd powershell command terminal environment"),
    Guide("search","system","搜索缺少结果","核对 Windows Search 的运行状态和启动方式。",
          "打开索引选项核对包含位置和进度。先确认文件位于索引范围内，重建会暂时影响搜索结果。",
          "等待索引完成，再按原来的文件名和范围搜索。","index","index",("WSearch",),"search indexing"),
    Guide("space","system","系统盘空间不足","核对 Windows 所在卷的容量和当前账户可用空间。",
          "在存储设置中确认占用分类。清理前检查下载、回收站和旧系统文件是否还需要。",
          "重新核对可用空间，并确认原操作所需的容量。","storage","options",aliases="disk space storage drive"),
    Guide("update","system","Windows 更新失败","核对更新相关服务和系统盘空间。不会发起更新检查。",
          "在 Windows 更新中查看失败的更新编号和错误码。涉及重启时先保存工作，按系统提示使用疑难解答。",
          "核对相同更新编号的结果和重启提示。仅服务在运行不能证明更新已安装。",
          "update","updates",("wuauserv","BITS"),"windows update KB"),
    Guide("clock","system","日期或时间不对","核对 Windows 时间服务，不连接外部时间服务器。",
          "在日期和时间设置中核对时区与自动设置。组织管理的设备请先确认策略。",
          "与可信时钟对照本地日期、时间和时区，再试受影响的软件。",
          "clock","services",("W32Time",),"clock timezone date time"),
    Guide("network","network","网络无法连接","仅统计非回环接口、已连接接口和具备网关的接口。",
          "在网络设置核对实际使用的连接。注意 VPN 和虚拟网卡也可能显示已连接。",
          "重新打开原来的服务或网页。网卡已连接并不证明可以访问互联网。","network","network",
          aliases="Wi-Fi wifi ethernet VPN connection adapter"),
    Guide("names","network","域名解析异常","统计本机 Hosts 的重复行、多地址行和格式异常，不发起网络请求。",
          "核对 Hosts 中相关名称的用途。同名多地址可能合理。需要联网核对时再到「名称解析」确认查询。",
          "在同一网络中重新访问原名称。核对是否仍受 DNS、缓存或应用自身设置影响。","network","hosts",
          aliases="DNS hosts lookup resolve domain"),
    Guide("print","device","打印任务卡住","核对打印后台处理服务，不读取打印文件或任务内容。",
          "打开打印机和扫描仪，核对默认打印机、连接与队列。处理队列前请确认任务归属。",
          "用同一台打印机再次核对队列和输出，避免重复提交原任务。","print","services",("Spooler",),
          "print queue printer scanner",14393),
    Guide("sound","device","电脑没有声音","核对 Windows 音频及音频终结点服务。",
          "确认实际输出设备、静音状态与应用音量。蓝牙或外接显示器可能改变默认输出。",
          "在原来的应用和输出设备中复测。ClearSweep 不会播放测试音或改变音量。",
          "sound","services",("Audiosrv","AudioEndpointBuilder"),"volume speaker audio sound",17134),
)
BY_ID={g.key:g for g in GUIDES}
SERVICE_NAMES=frozenset(name for g in GUIDES for name in g.services)
TOOLS={"programs":"程序和功能","environment":"系统属性","index":"索引选项","storage":"存储设置",
       "update":"Windows 更新","network":"网络设置","print":"打印机设置","sound":"声音设置","clock":"日期和时间"}
DETAILS={"path":"环境变量","network":"网络接口","hosts":"Hosts","services":"服务控制台",
         "options":"系统空间与行为","updates":"更新与防护","index":"搜索索引"}
SETTINGS={"network":"ms-settings:network-status","print":"ms-settings:printers",
          "sound":"ms-settings:sound","clock":"ms-settings:dateandtime"}


def supported(guide):
    version=sys.getwindowsversion()
    return version.product_type==1 and version.major==10 and version.build>=guide.minimum


def open_tool(sid,key):
    desktop_account.require_account(sid)
    guide=BY_ID[key]
    if not supported(guide):
        raise ValueError(UNSUPPORTED)
    if guide.tool=="environment":
        path_review.properties(sid)
    elif guide.tool in SETTINGS:
        os.startfile(SETTINGS[guide.tool])
    else:
        windows_tools.launch(windows_tools.KEYS.index(guide.tool))

# A service query uses only the two independent read rights. Never request
# control of the service, and never call a command supplied by the catalog UI.
_ADV=ct.WinDLL("advapi32",use_last_error=True)
def _bind(name,result,*params):
    fn=getattr(_ADV,name)
    fn.restype=result
    fn.argtypes=params
    return fn


_manager=_bind("OpenSCManagerW",w.HANDLE,w.LPCWSTR,w.LPCWSTR,w.DWORD)
_service=_bind("OpenServiceW",w.HANDLE,w.HANDLE,w.LPCWSTR,w.DWORD)
_status=_bind("QueryServiceStatus",w.BOOL,w.HANDLE,ct.c_void_p)
_config=_bind("QueryServiceConfigW",w.BOOL,w.HANDLE,ct.c_void_p,w.DWORD,ct.POINTER(w.DWORD))
_close=_bind("CloseServiceHandle",w.BOOL,w.HANDLE)
STATES={1:"已停止",2:"正在启动",3:"正在停止",4:"正在运行",5:"正在继续",6:"正在暂停",7:"已暂停"}
STARTS={0:"引导启动",1:"系统启动",2:"自动启动",3:"按需启动",4:"已禁用"}


def _query(manager,name,mode):
    handle=_service(manager,name,mode)
    if not handle:
        return "找不到服务" if ct.get_last_error()==1060 else None
    try:
        if mode==4:
            values=(w.DWORD*7)()  # SERVICE_STATUS.dwCurrentState is the second DWORD.
            if _status(handle,ct.byref(values)):
                return STATES.get(values[1])
        else:
            # QUERY_SERVICE_CONFIGW starts with two DWORDs. Discard everything
            # except dwStartType, including all string pointers.
            values=(w.DWORD*2048)()
            size=ct.sizeof(values)
            try:
                if _config(handle,ct.byref(values),size,ct.byref(w.DWORD())):
                    return STARTS.get(values[1])
            finally:
                ct.memset(values,0,size)
    finally:
        _close(handle)
    return None


def service_info(name):
    if name not in SERVICE_NAMES:
        raise ValueError(UNSUPPORTED)
    handle=_manager(None,None,1)
    if not handle:
        return None,None
    try:
        status=_query(handle,name,4)
        start=_query(handle,name,1)
        if (status=="找不到服务")!=(start=="找不到服务"):
            return None,None
        return status,start
    finally:
        _close(handle)


@dataclass(frozen=True)
class Reading:
    case: str
    time: str
    rows: tuple
    complete: bool


def _space():
    root=windows_tools._system_directory().anchor
    if len(root)!=3 or not root[0].isalpha() or root[1:]!=":\\":
        raise ValueError(FAILED)
    # Free space available to this account can be smaller than total free space.
    fn=ct.WinDLL("kernel32",use_last_error=True).GetDiskFreeSpaceExW
    size=ct.c_ulonglong
    out=ct.POINTER(size)
    fn.argtypes,fn.restype=(w.LPCWSTR,out,out,out),w.BOOL
    free,total=size(),size()
    if not fn(root,ct.byref(free),ct.byref(total),None) or total.value<free.value or not total.value:
        raise OSError(FAILED)
    return free.value//1048576,total.value//1048576


def check(sid,key):
    desktop_account.require_account(sid)
    item=BY_ID[key]
    if not supported(item):
        raise ValueError(UNSUPPORTED)
    rows=[]
    complete=True
    for name in item.services:
        try:
            status,start=service_info(name)
        except OSError:
            status,start=None,None
        rows.append((name,"运行状态",status))
        rows.append((name,"启动方式",start))
    if key in ("space","setup","update"):
        try:
            available,total=_space()
        except (ValueError,OSError):
            available,total=None,None
        rows.extend((("","账户可用空间 (MiB)",available),("","可用总容量 (MiB)",total)))
    if key=="path":
        info=path_review.collect(sid)
        rows.extend((("","已保存条目",len(info.rows)),("","缺失目录",sum(r.state==path_review.ABSENT for r in info.rows)),
                     ("","重复目录",sum(bool(r.repeat) for r in info.rows)),
                     ("","无法核对的条目",sum(r.state not in (path_review.AVAILABLE,path_review.ABSENT) for r in info.rows))))
        complete=not info.partial
    if key=="names":
        data=hosts_review.classify(hosts_review.read_snapshot(sid).raw)
        rows.extend((("",state,sum(r["state"]==state for r in data))
                     for state in ("完全重复","同名多地址","格式待核对","带暂停标记")))
    if key=="network":
        view=network_review.adapters(sid)
        adapters=[r for r in view["items"] if r["type"]!="loopback"]
        connected=[r for r in adapters if r["state"]=="up"]
        rows.extend((("","非回环接口",len(adapters)),("","已连接",len(connected)),
                     ("","已连接且有网关",sum(bool(r["gateways"]) for r in connected))))
        complete=not view["partial"] and all(r["state"]!="unknown" for r in adapters)
    if not rows:
        raise ValueError(FAILED)
    desktop_account.require_account(sid)
    complete=complete and all(v is not None for _,_,v in rows)
    return Reading(key,datetime.now().strftime("%H:%M:%S"),tuple(rows),complete)


def comparison(first,last):
    if not last:
        return [],False
    paired=bool(first and first is not last and first.case==last.case and first.complete and last.complete and
                [row[:2] for row in first.rows]==[row[:2] for row in last.rows])
    rows=[]
    for index,(source,label,value) in enumerate(last.rows):
        previous=first.rows[index][-1] if paired else None
        rows.append(dict(source=source,label=label,value=value if value is not None else "无法读取",
                         previous=previous if paired else "",changed=paired and previous!=value,
                         unavailable=value is None))
    return rows,paired
