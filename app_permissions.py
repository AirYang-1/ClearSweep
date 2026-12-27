"""Package declarations and Windows privacy settings. Never read private content or infer grants."""
import os
import sys

import component_review as packages
import store_apps
from system_cards import Cards, card, detail, present

SNAPSHOT = Cards
TITLE = "应用权限与通知"
ABOUT = "只核对当前账户普通商店应用的软件包声明。访问授权、通知开关和后台运行限制请在 Windows 设置中确认。"
CURRENT = "正在核对当前账户的应用声明…"
PARTIAL = "部分软件包无法核对。数量仅含已读取的声明。"
MISSING = "未找到原来版本的应用。请返回商店应用刷新清单后再试。"
PLACEHOLDER = "搜索应用、权限或包系列"
GLYPH = "eye"
FILTERS = (("all","全部"),("category","权限类别"),("ordinary","普通应用"),("device","设备与位置"),
           ("listener","读取通知"),("background","后台任务声明"),("unknown","待核对"))

# The first key is the exact capability name. Settings destinations never come from package metadata.
CAPABILITIES = {
    "webcam":("摄像头","privacy-webcam","eye"),
    "microphone":("麦克风","privacy-microphone","pulse"),
    "location":("位置访问","privacy-location","target"),
    "contacts":("联系人","privacy-contacts","apps"),
    "appointments":("日历","privacy-calendar","clock"),
    "userNotificationListener":("读取通知","privacy-notifications","info"),
    "broadFileSystemAccess":("文件系统访问","privacy-broadfilesystemaccess","disk"),
    "documentsLibrary":("文档库","privacy-documents","file"),
    "picturesLibrary":("图片库","privacy-pictures","folder"),
    "videosLibrary":("视频库","privacy-videos","folder"),
    "musicLibrary":("音乐库","privacy-musiclibrary","folder"),
}
TASKS = "windows.backgroundTasks"
LISTENER = "userNotificationListener"
LABELS = {k:v[0] for k,v in CAPABILITIES.items()} | {TASKS:"后台任务声明"}
RULE = "声明仅说明软件包提出了这类需求。实际授权、使用记录与系统限制请在 Windows 中核对。"
TASK_NOTE = "后台任务声明不能说明应用正在运行。请在应用选项中查看后台权限。传统桌面软件还需核对自身设置和启动项。"
LISTENER_NOTE = "此处核对读取已有通知的声明。要调整哪些应用可以发送通知，请打开通知设置。"
SEND_NOTE = "在通知设置中按应用调整横幅、声音和勿扰模式。软件包声明无法确定当前发送开关。"
UNKNOWN = "未能读取此软件包的完整声明。请重新核对，或从已安装的应用中查找。"
APP_NOTE = "以下是软件包声明。实际授权和后台限制由 Windows 管理。发送通知请单独查看通知设置。"
QUERY = r"""
if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne $env:CLEARSWEEP_PERMISSION_SID) {
    throw 'Account changed'
}
$packages=@(Get-AppxPackage -PackageTypeFilter Main)
if ($packages.Count -gt 4096) {throw 'Over limit'}
$allowed=@(__CAPABILITIES__)
$rows=foreach ($p in $packages) {
    if (!(Test-OrdinaryPackage $p)) {continue}
    $state='unknown'
    $declared=@()
    try {
        $m=Get-AppxPackageManifest -Package $p.PackageFullName
        if (!$m -or !$m.DocumentElement) {throw 'Missing package manifest'}
        if (!(Test-VisibleManifest $m)) {continue}
        $declared=@($m.SelectNodes("/*[local-name()='Package']/*[local-name()='Capabilities']/*") |
            ForEach-Object { $_.GetAttribute('Name') } | Where-Object { $allowed -ccontains $_ } | Sort-Object -Unique)
        if ($m.SelectSingleNode("/*[local-name()='Package']/*[local-name()='Applications']/*[local-name()='Application']/*[local-name()='Extensions']/*[local-name()='Extension' and @Category='windows.backgroundTasks']")) {
            $declared+='windows.backgroundTasks'
        }
        $state='ready'
    } catch { $declared=@() }
    [pscustomobject]@{
        id=$p.PackageFullName; family=$p.PackageFamilyName; name=$p.Name; version=[string]$p.Version
        signature=[string]$p.SignatureKind; status=[string]$p.Status; location=$p.InstallLocation
        state=$state; declared=$declared
    }
}
ConvertTo-Json -InputObject @($rows) -Compress -Depth 4
""".replace("__CAPABILITIES__",",".join("'"+key+"'" for key in CAPABILITIES))


def _declarations(row):
    values=row.get("declared")
    if (row.get("state")!="ready" or type(values) is not list or len(values)>len(LABELS)
            or not all(type(key) is str and key in LABELS for key in values)):
        return None
    return [key for key in LABELS if key in values]


def _app(row,items):
    name,icon=packages._label(row)
    known=items is not None
    fields=[]
    groups=[]
    links=[]
    labels=[]
    if known:
        if any(x in items for x in ("webcam","microphone","location")):
            groups.append("device")
        for key,group in ((LISTENER,"listener"),(TASKS,"background")):
            fields.append((LABELS[key],"已声明" if key in items else "未见声明",True))
            if key in items:
                groups.append(group)
        for key in items:
            labels.append(LABELS[key])
            links.append((LABELS[key],key))
            if key not in (LISTENER,TASKS):
                fields.append((LABELS[key],key,False))
        if not items:
            fields.append(("本次核对范围","未见所列声明",True))
    fields.extend((("版本",row["version"],False),("软件包系列",row["family"],False),
                   ("软件包全名",row["id"],False)))
    entry=card(row["id"],name,"应用包" if known else "待核对",row["family"],
               "ordinary" if known else "unknown","store",APP_NOTE if known else UNKNOWN,fields,row["family"],
               tuple(groups)," ".join((*(items or ()),*labels)),links=links)
    entry.update(family=row["family"],icon=icon,searchLabels=tuple(labels))
    return entry


def classify(records):
    if type(records) is not list or len(records)>packages.LIMIT:
        raise ValueError(CURRENT)
    unique={}
    ambiguous=set()
    partial=False
    for row in records:
        if (not packages._valid(row) or row["signature"]!="Store" or row["status"]!="Ok"):
            partial=True
            continue
        family=row["family"].casefold()
        if family in unique and unique[family]!=row:
            ambiguous.add(family)
            partial=True
        unique[family]=row
    apps=[]
    for family,row in unique.items():
        if family in ambiguous:
            continue
        values=_declarations(row)
        partial |= values is None
        apps.append(_app(row,values))
    apps.sort(key=lambda r:(r["title"].casefold(),r["id"]))
    back={k:[] for k in LABELS}
    for app in apps:
        for link in app["links"]:
            back[link["target"]].append(("声明此项的应用",app["id"]))
    rows=[]
    for key,label in LABELS.items():
        glyph=CAPABILITIES[key][2] if key!=TASKS else "clock"
        reason={LISTENER:LISTENER_NOTE,TASKS:TASK_NOTE}.get(key,RULE)
        fields=[("声明此项的应用",str(len(back[key])),False),("清单标识",key,False),
                ("实际授权","请在系统中核对",True)]
        rows.append(card(key,label,"权限类别",key,"category",glyph,reason,fields,key,
                         localize=True,links=back[key]))
    names={app["id"]:app["title"] for app in apps}
    for row in rows:
        row["appCount"]=len(row["links"])
        for link in row["links"]:
            link["display"]=names[link["target"]]
    rows.insert(0,card("send","发送通知","系统设置","Windows · Notifications","category","info",SEND_NOTE,
                       [("通知开关","请在系统中核对",True),("已读取的软件包",str(sum(a["group"]=="ordinary" for a in apps)),False)],
                       localize=True,links=(("读取通知",LISTENER),)))
    return Cards(tuple(rows+apps),partial)


def collect(account):
    return classify(store_apps._run(QUERY,timeout=40,CLEARSWEEP_PERMISSION_SID=account))


def _legacy():
    return sys.getwindowsversion().build < 22000


def tools(row):
    apps=("apps","已安装的应用","apps")
    send=("notifications","通知设置","info")
    if not row or row["group"]=="unknown":
        return [apps,send]
    if row["group"]=="ordinary":
        return [("app-options","应用选项","settings"),send]
    key=row["id"]
    if key in CAPABILITIES:
        return [("privacy","权限设置","settings"),send if key==LISTENER else apps]
    if key==TASKS:
        return [("background","后台应用","clock"),apps] if _legacy() else [apps,("startup","启动应用","power")]
    return [send,apps]


def open_settings(row,key):
    if not row or key not in {k for k,_,_ in tools(row)}:
        return
    if key=="privacy":
        os.startfile("ms-settings:"+CAPABILITIES[row["id"]][1])
    elif key=="background":
        os.startfile("ms-settings:privacy-backgroundapps")
