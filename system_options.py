"""System-disk and Windows preferences. Observe a fixed scope and hand changes to Windows."""
import os
import re
import subprocess
import sys
from uuid import uuid4

import search_index
from system_cards import Cards, card, detail, present

TITLE="系统空间与行为"
GLYPH="disk"
ABOUT="核对休眠与快速启动、系统盘文件、桌面效果及指定的集成设置。只读元数据，不改电源方案或系统配置。"
CURRENT="正在核对系统盘和 Windows 选项…"
INVALID="无法核实系统盘和 Windows 选项。请重新核对。"
PARTIAL="部分选项或文件无法完整核对。未知值和文件长度均不计为可清理空间。"
PLACEHOLDER="搜索休眠、文件、应用或设置"
ACTION="windows-system-options"
SNAPSHOT=Cards
FILTERS=(("all","全部"),("power","休眠与启动"),("disk","系统盘文件"),("effects","桌面效果"),
         ("integrations","系统集成"),("limited","需核对"))
FILES=("hiberfil.sys","pagefile.sys","swapfile.sys")
FILE_TYPES={"full":"完整休眠文件","reduced":"精简休眠文件","none":"未配置休眠文件","unknown":"未知"}
BITS={"on":"已启用","off":"已关闭","unknown":"未知","missing":"未找到指定值"}
POLICIES=("fast","fastPolicy","cloudPolicy","recordingPolicy","longPaths")
ACTIONS={"visual-fx":"ms-settings:easeofaccess-visualeffects","visual-win10":"ms-settings:easeofaccess-display",
         "game-capture":"ms-settings:gaming-gamedvr","game-panel":"ms-settings:gaming-gamebar"}
TOOL_LABELS={"power-panel":("电源选项","power"),"visual-fx":("视觉效果","sparkles"),
             "visual-win10":("显示设置","eye"),"game-capture":("游戏捕获","settings"),
             "game-panel":("游戏栏","apps")}


def valid_report(data,payload):
    if (type(data) is not dict or set(data)!={"action","request","account","value"} or data["action"]!=ACTION
            or not data["account"] or data["account"]!=payload.get("desktopSid")
            or not search_index.valid_request(data["request"]) or data["request"]!=payload.get("request")):
        return False
    v=data["value"]
    if (type(v) is not dict or set(v)!={"drive","free","total","files","s4","fileType","animation","drag","search",*POLICIES}
            or type(v["drive"]) is not str or not re.fullmatch("[A-Z]:",v["drive"])
            or v["s4"] is not None and type(v["s4"]) is not bool
            or v["fileType"] not in tuple(FILE_TYPES) or v["search"] not in tuple(search_index.SERVICES)
            or any(v[k] not in tuple(BITS) for k in POLICIES)
            or any(v[k] not in ("on","off","unknown") for k in ("animation","drag"))
            or type(v["files"]) is not list or len(v["files"])!=len(FILES)
            or not all(search_index.valid_row(r,name) for r,name in zip(v["files"],FILES))):
        return False
    free,total=v["free"],v["total"]
    return ((free is None and total is None) or
            (type(free) is int and type(total) is int and 0<=free<=total and 0<total<2**63))


def _display(value):
    if value is None:
        return "—"
    from space_analysis import size_text
    return size_text(value)


def _capacity(file):
    return [("文件长度",_display(file["length"]),False),("磁盘分配",_display(file["allocated"]),False),
            ("读取范围",search_index.STATES[file["state"]],True)]


def _related(file,limited=False):
    return ("limited",) if limited or file["state"] not in ("ready","missing") else ()


def _options(v,build):
    drive=v["drive"]
    hiber,page,swap=v["files"]
    kind=v["fileType"]
    absent=hiber["state"]=="missing"
    # System capabilities and the directory entry are independent observations.
    conflict=(kind in ("full","reduced") and absent or kind=="none" and hiber["length"] is not None)
    tag="来源不一致" if conflict else FILE_TYPES[kind]
    limit=(conflict or kind=="unknown" or v["s4"] is None)
    support="未知" if v["s4"] is None else ("支持" if v["s4"] else "未报告支持")
    reason={"full":"完整文件可用于休眠、混合睡眠和快速启动。实际可用状态还取决于设备与电源方案。",
            "reduced":"精简文件仅用于快速启动，不能保存完整的休眠会话。",
            "none":"系统未报告休眠文件。休眠与快速启动依赖此文件，不能仅依据开关判断。",
            "unknown":"无法确定休眠文件类型。请在电源选项中核对。"}[kind]
    if conflict:
        reason="电源能力和文件记录不一致。请刷新后在 Windows 中核对。"
    rows=[card("volume","系统盘空间","可用空间",drive+"  ·  "+_display(v["free"]),"disk","disk",
               "可用空间按当前账户统计。系统管理的文件不列入清理候选。",
               [("系统盘",drive,False),("可用空间",_display(v["free"]),False),("磁盘容量",_display(v["total"]),False),
                ("数据来源","Windows · DriveInfo",False)],categories=("limited",) if v["free"] is None else (),
               localize=True,extra="磁盘 硬盘 空间 disk drive storage ディスク",links=(("休眠文件","hibernate"),("分页文件","page"),("交换文件","swap"))),
          card("hibernate","休眠文件",tag,hiber["name"],"power","power",reason,
               [("电源接口报告",FILE_TYPES[kind],True),("系统休眠能力",support,True),*_capacity(hiber),
                ("数据来源","GetPwrCapabilities · S4",False)],
               categories=("disk",*_related(hiber,limit)),extra="休眠 睡眠 hibernate hibernation sleep 休止状態",
               localize=True,links=(("快速启动","fast"),("系统盘空间","volume")))]
    policy=v["fastPolicy"]
    requirement={"on":"策略要求快速启动","off":"由本机选项决定","missing":"未找到指定值","unknown":"未知"}[policy]
    unclear=limit or "unknown" in (policy,v["fast"])
    configured=policy=="on" or v["fast"]=="on"
    if configured and kind=="none":
        unclear=True
    fast_tag=("需核对" if unclear else "策略要求快速启动" if policy=="on"
              else {"on":"配置为开启","off":"配置为关闭","missing":"未找到指定值"}[v["fast"]])
    rows.append(card("fast","快速启动",fast_tag,"HiberbootEnabled","power","refresh",
                     "快速启动依赖休眠文件，影响关机后的启动。重启仍完整启动。请在电源选项核对电源按钮的设置。",
                     [("本机配置",BITS[v["fast"]],True),("计算机策略",requirement,True),
                      ("休眠文件",tag,True),("适用系统","Windows 10 / 11",False)],
                     categories=("limited",) if unclear else (),localize=True,extra="fast startup boot 快速启动 高速スタートアップ",
                     links=(("休眠文件","hibernate"),)))
    for key,title,file,note in (
            ("page","分页文件",page,"Windows 使用分页文件支持虚拟内存和故障转储。这里只看系统盘，不推算全部分页文件容量。"),
            ("swap","交换文件",swap,"Windows 按需管理交换文件。这里只读取大小，不读取内存内容。")):
        rows.append(card(key,title,search_index.STATES[file["state"]],file["name"],"disk","disk",note,
                         [("系统盘",drive,False),*_capacity(file)],categories=_related(file),localize=True,
                         links=(("系统盘空间","volume"),)))
    for key,title,source,note in (
            ("animation","系统界面动画","SPI_GETCLIENTAREAANIMATION","窗口内容动画跟随 Windows 视觉效果。可在同一系统页面恢复原选择。"),
            ("drag","拖动时显示窗口内容","SPI_GETDRAGFULLWINDOWS","关闭时拖动窗口可能只显示边框。可在 Windows 性能选项的视觉效果中恢复。")):
        rows.append(card(key,title,BITS[v[key]],"Windows","effects","sparkles",note,
                         [("当前用户",BITS[v[key]],True),("适用系统","Windows 10 / 11",False),
                          ("数据来源",source,False)],categories=("limited",) if v[key]=="unknown" else (),
                         localize=True,extra="动画 窗口 拖动 animation desktop drag ドラッグ"))
    cloud=v["cloudPolicy"]
    games=v["recordingPolicy"]
    long_paths=v["longPaths"]
    service=v["search"]
    recording={"on":"策略允许","off":"策略限制","missing":"未找到指定值","unknown":"未知"}[games]
    cloud_tag={"on":"策略限制","off":"未设此限制","missing":"未找到指定值","unknown":"未知"}[cloud]
    paths={"on":"配置为开启","off":"配置为关闭","missing":"未找到指定值","unknown":"未知"}[long_paths]
    def integration(key,title,tag,subtitle,glyph,note,fields,unknown=False,extra=""):
        rows.append(card(key,title,tag,subtitle,"integrations",glyph,note,fields,localize=True,extra=extra,
                         categories=("limited",) if unknown else ()))
    integration("cloud","OneDrive 文件同步",cloud_tag,"OneDrive","refresh",
                "只核对指定的计算机限制。登录账户、同步目录和文件内容均未读取，实际同步请在 OneDrive 中查看。",
                [("计算机策略",cloud_tag,True),("适用系统","Windows 10 1703+ / 11",False),
                 ("数据来源","DisableFileSyncNGSC",False)],cloud=="unknown","云 同步 sync クラウド")
    integration("search","Windows 搜索服务",search_index.SERVICES[service],"WSearch","search",
                "服务状态不能说明索引是否完整。可从索引选项核对范围，此处不会启动服务。",
                [("服务状态",search_index.SERVICES[service],True),("适用系统","Windows 10 / 11",False),
                 ("数据来源","WSearch · QueryServiceStatus",False)],service=="unknown","search index 索引 検索")
    integration("games","游戏录制策略","仅核对记录" if build>=22000 else recording,"Game DVR","apps",
                "此项策略仅在 Windows 10 桌面版强制执行。当前捕获和游戏栏设置请分别在系统中查看。",
                [("计算机策略",recording,True),("策略适用范围","Windows 10",False),
                 ("数据来源","AllowGameDVR",False)],games=="unknown","游戏 game capture recording ゲーム")
    integration("path","长路径支持",paths,"Win32","folder",
                "开关与应用自身声明都满足时，部分程序才能使用长路径。现有进程可能仍沿用原配置。",
                [("本机配置",paths,True),("适用系统","Windows 10 1607+ / 11",False),
                 ("数据来源","LongPathsEnabled",False)],long_paths=="unknown","长路径 文件名 path MAX_PATH longPathAware パス")
    return Cards(tuple(rows),any("limited" in r["categories"] for r in rows))


def collect(account):
    from bridge_client import invoke
    request=uuid4().hex
    packet=invoke(ACTION,request=request,expectedAccount=account)
    if not valid_report(packet,{"desktopSid":account,"request":request}):
        raise ValueError(INVALID)
    return _options(packet["value"],sys.getwindowsversion().build)


def tools(row):
    import windows_tools
    key=row["id"] if row else ""
    visual="visual-fx" if sys.getwindowsversion().build>=22000 else "visual-win10"
    choices={"volume":("storage","sense"),"hibernate":("power-panel","power"),"fast":("power-panel","power"),
             "page":("storage","about"),"swap":("storage","about"),"animation":(visual,),"drag":("performance",),
             "cloud":("startup","apps"),"search":("index",),"games":("game-capture","game-panel"),"path":("about",)}
    result=[]
    for option in choices.get(key,("storage","power-panel")):
        if option in windows_tools.KEYS:
            tool=windows_tools.TOOLS[windows_tools.KEYS.index(option)]
            result.append((option,tool.name,tool.icon))
        elif option=="performance":
            result.append((option,"性能选项","settings"))
        else:
            result.append((option,*TOOL_LABELS[option]))
    return result


def open_settings(key):
    import windows_tools
    if key=="power-panel":
        subprocess.Popen([str(windows_tools._system_directory()/"control.exe"),"/name","Microsoft.PowerOptions"],
                         creationflags=subprocess.CREATE_NO_WINDOW)
    elif key=="performance":
        os.startfile(str(windows_tools._system_directory()/"SystemPropertiesPerformance.exe"))
    else:
        os.startfile(ACTIONS[key])
