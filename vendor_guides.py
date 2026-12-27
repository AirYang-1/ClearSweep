"""Reviewed documentation links. No URL, command or installer comes from an app."""
from dataclasses import dataclass
import re
from urllib.parse import urlsplit


REVIEWED = "2026-12-27"


@dataclass(frozen=True)
class Guide:
    key: str
    product: str
    tool: str
    source: str
    updated: str
    scope: str
    note: str
    publishers: tuple[str, ...]
    names: str
    release: str = ""
    published: str = ""
    release_source: str = ""


MS = ("microsoft corporation",)
GUIDES = (
    Guide("office", "Microsoft 365 / Office", "Office 卸载疑难解答",
          "https://support.microsoft.com/en-us/office/lifecycle/officeinstall/uninstall-microsoft-365-or-office-from-a-pc",
          "", "Windows 10 及以上的 Microsoft 365、Office 2016、2019 和 2021。",
          "疑难解答不支持 Office 2024。请先按官网区分即点即用、MSI 和商店安装。",
          MS, r"microsoft (?:365(?: apps)?(?: for (?:enterprise|business)| 企业应用版| 商业应用版)?|"
          r"office (?:365|(?:ltsc )?(?:(?:professional(?: plus)?|home (?:and|&) (?:business|student)|"
          r"standard|proplus|专业增强版|专业版|家庭和学生版|标准版) )?20(?:16|19|21|24)))(?: - [a-z]{2,3}-[a-z]{2,4})?"),
    Guide("vs2022", "Visual Studio 2022", "InstallCleanup.exe",
          "https://learn.microsoft.com/en-us/visualstudio/install/uninstall-visual-studio?view=vs-2022",
          "2025-12-12", "Visual Studio 2022（17.x）的社区版、专业版和企业版。",
          "先尝试修复或普通卸载。清除工具可能影响其他实例和产品共用的组件。",
          MS, r"(?:microsoft )?visual studio (?:community|professional|enterprise) 2022"),
    Guide("dotnet", ".NET SDK / Runtime", ".NET Uninstall Tool",
          "https://learn.microsoft.com/en-us/dotnet/core/additional-tools/uninstall-tool-overview",
          "2026-03-30", "独立安装的 .NET SDK 和运行时，或 Visual Studio 2019 16.3 及更早版本安装的副本。",
          "安装来源决定能否使用此工具。其他软件可能仍需这些运行时，不适用于 .NET Framework。",
          MS, r"microsoft (?:\.net(?: core)? (?:sdk|runtime)|windows desktop runtime)"
          r"(?: -)? \d+\.\d+(?:\.\d+){0,2}(?: \((?:x64|x86|arm64)\))?",
          "1.7.756201", "2026-11-16", "https://github.com/dotnet/cli-lab/releases/tag/1.7.756201"),
    Guide("adobe", "Adobe Creative Cloud", "Creative Cloud Cleaner Tool",
          "https://helpx.adobe.com/download-install/apps/troubleshoot/download-failure/cc-cleaner-tool-installation-problems.html",
          "2026-02-04", "Windows 上的 Adobe Creative Cloud 桌面应用及旧版安装故障。",
          "先备份本地素材和自定义配置，确认同步结束。工具可能涉及多个 Adobe 产品。",
          ("adobe inc.", "adobe systems incorporated"), r"adobe creative cloud(?: desktop)?"),
    Guide("amd", "AMD Software", "AMD Cleanup Utility",
          "https://www.amd.com/en/resources/support-articles/faqs/gpu-601.html",
          "2025-09-29", "Windows 7 及以上的 AMD 显示和音频驱动软件。",
          "会影响本机 AMD 显示和音频驱动。不处理芯片组驱动，操作前请核对恢复方案。",
          ("advanced micro devices, inc.", "advanced micro devices, inc"),
          r"amd (?:radeon )?software(?:: (?:adrenalin|pro) edition)?"),
    Guide("zoom", "Zoom Workplace", "CleanZoom",
          "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0065146",
          "", "Windows 版 Zoom 或 Zoom Workplace 桌面客户端。",
          "深度清除会移除配置和本地密钥，可能无法再读取加密邮件和语音留言。先确认恢复方式。",
          ("zoom communications, inc.", "zoom video communications, inc.", "zoom video communications, inc"),
          r"zoom(?: workplace)?(?: \((?:32|64)-bit\))?"),
    Guide("java", "Oracle Java", "Java Uninstall Tool",
          "https://www.java.com/en/download/help/uninstaller_toolfaq.html",
          "", "Oracle 网站列出的 Windows 版本和工具能识别的独立 Java 安装。",
          "官网系统清单未列出 Windows 11。应用自带的 Java 可能无法识别，先核对其他软件的依赖。",
          ("oracle corporation",), r"java [678] update \d+(?: \(64-bit\))?"),
    Guide("docker", "Docker Desktop", "Docker Desktop 卸载指南",
          "https://docs.docker.com/desktop/uninstall",
          "", "Windows 版 Docker Desktop 的官方卸载流程。",
          "卸载可能删除本机容器、镜像和数据卷。先按官网指引备份所需数据。",
          ("docker inc.", "docker inc"), r"docker desktop"),
)


def _text(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def _match(guide, name, publisher, version):
    # Names alone (including strings such as "Office 16.0") never imply a release.
    if publisher.casefold() not in guide.publishers or not re.fullmatch(guide.names, name.casefold()):
        return ""
    if guide.key == "office":
        if re.search(r"\b2024\b", name):
            return "疑难解答不适用"
        if re.fullmatch(r"16\.0(?:\.[0-9]+){0,2}", version):
            return "产品与版本系列匹配"
    if guide.key == "vs2022" and re.fullmatch(r"17\.[0-9]+(?:\.[0-9]+){0,2}", version):
        return "产品与版本系列匹配"
    return "产品相关，需核对版本与安装来源"


def catalog(app=None):
    app = app or {}
    name, publisher, version = (_text(app.get(key)) for key in ("name", "publisher", "version"))
    rows = []
    for guide in GUIDES:
        status = _match(guide, name, publisher, version) if name and app.get("category") != "store" else ""
        rows.append(dict(id=guide.key, product=guide.product, tool=guide.tool, source=guide.source,
                         host=urlsplit(guide.source).hostname, updated=guide.updated, scope=guide.scope,
                         note=guide.note, status=status, release=guide.release, published=guide.published,
                         releaseSource=guide.release_source))
    rows.sort(key=lambda row: not row["status"])
    return dict(target="  ·  ".join(part for part in (name, version, publisher) if part),
                matched=bool(rows[0]["status"]), reviewed=REVIEWED, guides=rows)


def official_page(key):
    # Resolve the short ID again on click. Never open a URL supplied by the view.
    return next((guide.source for guide in GUIDES if guide.key == key), "")
