"""Read known policy registrations, without inferring effective preferences or access."""
from dataclasses import dataclass
import os

import desktop_account
import user_registry as registry

UNAVAILABLE="无法核对本机策略。请检查当前账户和读取权限。"
MISSING="未发现登记"
UNCLEAR="需核对"
IDLE="仅核对指定的本机登记。实际生效情况请在 Windows 或对应软件中确认。"
PARTIAL="部分来源无法完整核对。请选择相应条目查看原因。"
FAILED="无法打开核对入口，请在对应软件中手动查看。"
COPIED="已复制核对地址。请粘贴到对应浏览器的地址栏。"
MACHINE=(registry.MACHINE,)
USER=(registry.USER,)
BOTH=MACHINE+USER
WIN=r"Software\Policies\Microsoft\Windows"
OFFICE=r"Software\Policies\Microsoft\Office"
EDGE=r"Software\Policies\Microsoft\Edge"
CHROME=r"Software\Policies\Google\Chrome"
FIREFOX=r"Software\Policies\Mozilla\Firefox"
PORTALS={"Edge":"edge://policy","Chrome":"chrome://policy","Firefox":"about:policies"}
ADMX=("UserInControlOfTheseApps","ForceAllowTheseApps","ForceDenyTheseApps")
PROMPT="Windows 应用默认策略。单独指定的应用可以有例外，桌面软件还需核对自身权限。"
OFFICE_NOTE="适用于支持相应策略的 Office 版本。总开关、工作账户和云策略可能影响此项。"
SUGGEST="影响地址栏的在线搜索建议。本地历史与收藏夹建议另行管理。"
SWITCH={0:"策略禁用",1:"策略启用"}
ALLOW={1:"策略允许",2:"策略不允许"}
DISABLE={0:"未强制禁用",1:"策略禁用"}
PRIVACY={0:"由用户决定",1:"强制允许",2:"强制拒绝"}


@dataclass(frozen=True)
class Policy:
    product: str
    name: str
    title: str
    key: str
    scope: tuple
    meanings: dict
    note: str
    setting: str=""
    recommended: bool=False
    exceptions: bool=False

    @property
    def code(self):
        return self.product+"."+self.name

    @property
    def group(self):
        return "browser" if self.product in PORTALS else self.product.lower()

    @property
    def link(self):
        if self.product=="Office":
            return "https://support.microsoft.com/en-us/privacy/access-your-account-privacy-settings"
        if self.product=="Edge":
            return "https://learn.microsoft.com/en-us/deployedge/microsoft-edge-policies/"+self.name.lower()
        if self.product=="Chrome":
            return "https://chromeenterprise.google/policies/#"+self.name
        if self.product=="Firefox":
            return "https://mozilla.github.io/policy-templates/#"+self.name.lower()
        return ""


def _access(name,title,setting):
    return Policy("Windows","LetAppsAccess"+name,title,WIN+r"\AppPrivacy",MACHINE,PRIVACY,PROMPT,
                  setting=setting,exceptions=True)


def _office(name,title,note=OFFICE_NOTE):
    return Policy("Office",name,title,OFFICE+r"\16.0\Common\Privacy",USER,ALLOW,note)


RULES=(
    Policy("Windows","AllowTelemetry","Windows 诊断数据",WIN+r"\DataCollection",BOTH,
           {0:"请求关闭诊断数据",1:"必需诊断数据",2:"旧版增强级别",3:"可选诊断数据"},
           "级别 0 仅部分版本支持。级别 2 为旧设置，请在当前 Windows 的诊断和反馈中核对。",
           setting="privacy-feedback"),
    _access("Camera","摄像头访问","privacy-webcam"),
    _access("Microphone","麦克风访问","privacy-microphone"),
    _access("Location","位置访问","privacy-location"),
    Policy("Office","SendTelemetry","Office 诊断数据",OFFICE+r"\Common\ClientTelemetry",USER,
           {1:"必需诊断数据",2:"可选诊断数据",3:"不发送诊断数据"},
           "该级别仅涉及客户端诊断数据，必要的服务数据另行管理。"),
    _office("DisconnectedState","联网体验总开关","禁用时可能同时限制内容分析、在线下载和可选联网体验。"),
    _office("UserContentDisabled","分析内容的联网体验"),
    _office("DownloadContentDisabled","下载在线内容的联网体验"),
    _office("ControllerConnectedServicesEnabled","可选联网体验"),
    Policy("Edge","SearchSuggestEnabled","地址栏搜索建议",EDGE,BOTH,SWITCH,SUGGEST,recommended=True),
    Policy("Edge","PersonalizationReportingEnabled","个性化所用的浏览数据",EDGE,BOTH,
           {0:"策略不允许",1:"沿用个人偏好"},"适用的个人账户中，允许时仍由用户决定。儿童或企业账户可能不适用。"),
    Policy("Chrome","SearchSuggestEnabled","地址栏搜索建议",CHROME,BOTH,SWITCH,SUGGEST,recommended=True),
    Policy("Chrome","MetricsReportingEnabled","使用情况与崩溃报告",CHROME,BOTH,
           {0:"策略禁用",1:"默认建议启用"},"启用值建议默认开启，实际选择请在 Chrome 核对。",recommended=True),
    Policy("Firefox","DisableTelemetry","遥测报告",FIREFOX,BOTH,DISABLE,
           "核对禁止上传遥测数据的策略。部分版本还会禁止在本机保存相应的遥测数据。"),
    Policy("Firefox","DisableFirefoxStudies","Firefox 研究",FIREFOX,BOTH,DISABLE,
           "核对是否强制停用 Firefox 研究。未强制停用时仍需查看软件中的个人选择。"),
)
BY_ID={rule.code:rule for rule in RULES}


def _source(rule,tx,hive,recommended):
    path=rule.key+(r"\Recommended" if recommended else "")
    title=("计算机建议" if recommended else "计算机策略") if hive==registry.MACHINE else (
        "用户建议" if recommended else "用户策略")
    prefix="HKLM" if hive==registry.MACHINE else "HKCU"
    state=MISSING
    number=None
    lists=False
    present=False
    problem=False
    try:
        with tx.open(path,hive) as handle:
            if handle is not None:
                number=registry.read_dword(handle,rule.name)
                if number is not None:
                    present=True
                    state=rule.meanings.get(number,"未知策略值")
                    problem=number not in rule.meanings
                    if recommended and not problem:
                        state="建议开启" if number else "建议关闭"
                if rule.exceptions:
                    # Probe the type and length, never the actual app identifiers.
                    for suffix in ADMX:
                        if registry.has_strings(handle,rule.name+"_"+suffix):
                            lists=True
                            present=True
    except ValueError:
        state="格式或路径异常"
        problem=True
    except PermissionError:
        state="无读取权限"
        problem=True
    except OSError:
        state="无法读取"
        problem=True
    return dict(title=title,path=prefix+"\\"+path,meaning=state,raw=str(number) if type(number)==int else "",
                lists=lists,problem=problem,present=present,recommended=recommended)


def _row(tx,rule):
    sources=[_source(rule,tx,root,advice) for advice in ((False,True) if rule.recommended else (False,))
             for root in rule.scope]
    present=any(s["present"] for s in sources)
    problem=any(s["problem"] for s in sources)
    stated={s["raw"] for s in sources if s["raw"] and not s["recommended"]}
    suggested={s["raw"] for s in sources if s["raw"] and s["recommended"]}
    mixed=len(stated|suggested)>1
    if mixed:
        tag="来源取值不同"
    elif problem:
        tag=UNCLEAR
    elif stated:
        tag=next(s["meaning"] for s in sources if s["raw"] and not s["recommended"])
    elif suggested:
        tag="仅有建议值"
    else:
        tag="有应用例外" if present else MISSING
    return dict(code=rule.code,product=rule.product,group=rule.group,title=rule.title,name=rule.name,note=rule.note,
                portal=PORTALS.get(rule.product,""),tag=tag,present=present,problem=problem,mixed=mixed,
                sources=sources)


def collect(sid):
    desktop_account.require_account(sid)
    with registry.Transaction(sid) as tx:
        rows=[_row(tx,rule) for rule in RULES]
    desktop_account.require_account(sid)
    return rows


def open_reference(sid,code):
    desktop_account.require_account(sid)
    rule=BY_ID[code]
    if rule.setting:
        os.startfile("ms-settings:"+rule.setting)
    else:
        os.startfile(rule.link)


def copy_portal(sid,code):
    from PySide6.QtGui import QGuiApplication
    desktop_account.require_account(sid)
    QGuiApplication.clipboard().setText(PORTALS[BY_ID[code].product])
