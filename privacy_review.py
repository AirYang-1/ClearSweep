"""Explicit one-category review of local metadata. No profile paths or site names."""
import re
from typing import NamedTuple

from windows_storage import STATES

ACTION = "privacy-review"
INVALID = "本次隐私审阅范围无效，请重新确认。"
INVALID_RESULT = "无法核实本次隐私统计，已丢弃结果。"
CANCELLED = "已停止核对。未保留本次隐私统计。"
CONTEXT = "隐私审阅 · 仅在确认后统计所选类别"
BUSY = "正在核对已确认的隐私类别…"
NOTICE = "统计只在当前页面显示，切换来源、类别或离开页面即清除。不会读取记录内容、写入历史或删除文件。"
SOURCES = {"edge":"Microsoft Edge", "chrome":"Google Chrome", "brave":"Brave",
           "firefox":"Firefox", "office":"Microsoft Office", "windows":"Windows"}
CATEGORIES = {"cache":"浏览器缓存", "history":"浏览历史", "session":"会话恢复",
              "signin":"登录与站点", "recent":"最近使用"}
FIXED = {"office":("Word","Excel","PowerPoint"), "windows":("recent","automatic","custom")}
WINDOWS = {"recent":"最近使用的快捷方式","automatic":"自动跳转列表","custom":"自定义跳转列表"}
BROWSERS = tuple(key for key in SOURCES if key not in FIXED)
GUIDES = {
    "edge":"https://support.microsoft.com/en-us/edge/view-and-delete-browser-history-in-microsoft-edge",
    "chrome":"https://support.google.com/chrome/answer/2392709?co=GENIE.Platform%3DDesktop&hl=en",
    "brave":"https://support.brave.app/hc/en-us/articles/360048833872-How-Do-I-Clear-Cookies-And-Site-Data-In-Brave",
    "firefox":"https://support.mozilla.org/en-US/kb/profiles-where-firefox-stores-user-data",
    "office":"https://support.microsoft.com/en-us/office/collab-files/customize-the-list-of-recently-used-files-in-office-apps",
    "windows":"https://support.microsoft.com/en-us/windows/experience/fileexplorer/file-explorer-in-windows",
}
DATA_FIELDS = {"source","category","request","state","items","limited"}
ROW_FIELDS = {"slot","state","count","bytes","skipped","limited"}
READ_STATES = {"ready","missing","denied","unavailable","blocked","excluded"}
LIMIT = "已达到范围或时间上限，可能有未列出的配置档或类别。"
PARTIAL = "部分结果。请查看每行状态，未读取的项目不计为零。"
NONE = "在默认位置未找到可核对的配置档。"
FIREFOX_NOTE = "Firefox 仅按本次扫描编号。缓存和历史来自不同目录，编号不能跨次对应。"
CHROMIUM_NOTE = "仅查默认位置的 Default 和 Profile 数字目录，不含自定义位置。"
BROWSER_GUIDE = "在对应浏览器中核对当前配置档，按 Ctrl+Shift+Delete 选择时间范围与数据类型。提交前先检查同步范围。"
SYNC = "清除已同步的历史可能影响其他设备。请先在浏览器中核对同步设置。"


class Explanation(NamedTuple):
    scope: str
    impact: str
    guide: str


def categories(source):
    return ("recent",) if source in FIXED else ("cache","history","session","signin")


def explain(source,category):
    if source=="office":
        return Explanation(
            "只统计当前用户 Office 16.0 中 Word、Excel、PowerPoint 本机 File MRU 的条目数。按应用合并，可能包含重复项。",
            "计数不代表不同文档数，也不覆盖云端记录。移除最近记录不会删除原文档。",
            "在 Office 应用中打开「文件 → 打开 → 最近」，先检查固定项目，再右键移除指定记录。")
    if source=="windows":
        return Explanation(
            "只统计当前用户最近使用目录的快捷方式和两类跳转列表文件，不解析链接目标。",
            "跳转列表按容器文件计数。一个文件可能含多条记录，固定项目也可能包含在内。",
            "在资源管理器的「选项 → 常规 → 隐私」中查看历史。开始菜单与任务栏的最近项目显示可在 Windows 设置中调整。")
    if category=="signin":
        return Explanation(
            "密码、Cookie、令牌和站点存储只在浏览器内核对。此页不访问这些数据。",
            "移除 Cookie 或站点数据可能退出账号或丢失离线状态。已保存的密码是单独的类别。",
            "在原配置档的隐私设置中按站点审阅。已保存的账号请在浏览器的密码管理器中单独检查。")
    if category=="history":
        return Explanation(
            "仅统计 places.sqlite 的文件长度。它也存放书签，无法据此估算清除历史可释放的空间。" if source=="firefox" else
            "仅统计 History 主文件长度，不读取网址、搜索词或下载记录。文件大小不等于可释放空间。",
            SYNC,BROWSER_GUIDE)
    if category=="session":
        return Explanation(
            "仅核对 sessionstore.jsonlz4 和 sessionstore-backups 的大小与文件数。" if source=="firefox" else
            "仅核对各配置档 Sessions 目录的大小与文件数，不读取标签页和网址。",
            "会话用于恢复窗口和标签页。浏览器运行时文件可能变化，条目数量不代表标签页数。",
            "在原浏览器检查最近关闭的窗口及启动恢复选项。先保存需要的标签页，避免直接移除会话文件。")
    return Explanation(
        "仅统计本机默认配置档下的 cache2 目录。" if source=="firefox" else
        "仅统计各配置档的 Cache、Code Cache 和 GPUCache 目录，与应用缓存页使用同一范围。",
        "缓存可重新生成。移除后再次访问可能增加下载量，首次加载也可能变慢。",
        BROWSER_GUIDE)


def valid_request(source, category, request):
    return (isinstance(source,str) and source in SOURCES and category in categories(source)
            and category!="signin" and isinstance(request,str) and re.fullmatch("[0-9a-f]{32}",request) is not None)


def valid(data,source,category,request,cancelled=False):
    if (not valid_request(source,category,request) or not isinstance(data,dict) or set(data)!=DATA_FIELDS
            or (data["source"],data["category"],data["request"])!=(source,category,request)
            or not isinstance(data["state"],str) or data["state"] not in READ_STATES|{"cancelled"}
            or (data["state"]=="cancelled" and not cancelled)
            or type(data["limited"]) is not bool or not isinstance(data["items"],list)
            or len(data["items"])>32):
        return False
    slots=set()
    for index,row in enumerate(data["items"]):
        if (not isinstance(row,dict) or set(row)!=ROW_FIELDS or not isinstance(row["slot"],str)
                or row["slot"] in slots or type(row["limited"]) is not bool
                or not isinstance(row["state"],str) or row["state"] not in READ_STATES|{"busy","partial"}
                or any(type(row[k]) is not int or not 0<=row[k]<=32000 for k in ("count","skipped"))
                or (row["limited"] or row["skipped"]) and row["state"]!="partial"):
            return False
        slot=row["slot"]
        if source in FIXED:
            if index>=len(FIXED[source]) or slot!=FIXED[source][index]:
                return False
        elif source=="firefox":
            if slot!="#"+str(index+1):
                return False
        elif not re.fullmatch(r"Default|Profile [0-9]{1,9}",slot):
            return False
        slots.add(slot)
        size=row["bytes"]
        if row["state"] not in ("ready","partial") and (size is not None or row["count"]):
            return False
        if source=="office":
            if size is not None or row["skipped"] or row["count"]>33*512:
                return False
        elif size is not None:
            if type(size) is not int or not 0<=size<2**63 or (size and not row["count"]):
                return False
        elif row["count"] or row["state"]=="ready":
            return False
    if data["state"]=="ready" and not (data["limited"] or cancelled):
        return bool(slots) and (source not in FIXED or len(slots)==len(FIXED[source]))
    return True


def describe(source,category,report,message,size_text):
    text=explain(source,category)
    rows=[]
    for row in report.get("items",[]):
        count=row["count"]
        certain=row["state"]=="ready"
        measured=source=="office" and (certain or count>0) or row["bytes"] is not None
        rows.append(dict(name=WINDOWS.get(row["slot"],row["slot"]),state=STATES[row["state"]],
                         size=size_text(row["bytes"]) if row["bytes"] is not None else "—",
                         count=str(count) if measured else "—",skipped=row["skipped"],
                         limited=row["limited"],complete=certain))
    warnings=[]
    if message:
        warnings.append(message)
    if report.get("limited"):
        warnings.append(LIMIT)
    if report and report["state"]!="ready":
        warnings.append(NONE if source in BROWSERS and report["state"]=="missing" else STATES[report["state"]])
    if any(not row["complete"] for row in rows):
        warnings.append(PARTIAL)
    return dict(source=source,category=category,sourceName=SOURCES[source],title=CATEGORIES[category],
                sources=list(SOURCES.values()),sourceIndex=list(SOURCES).index(source),
                categories=[dict(key=key,title=CATEGORIES[key]) for key in categories(source)],
                scope=text.scope,impact=text.impact,guide=text.guide,notice=NOTICE,warnings=warnings,
                profileHint=FIREFOX_NOTE if source=="firefox" else CHROMIUM_NOTE if source in BROWSERS else "",
                rows=rows,reviewed=bool(report),canReview=category!="signin")
