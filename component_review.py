"""Current-user Appx evidence. Provisioning is a different, explicitly authorized scope."""
from dataclasses import dataclass
from pathlib import Path
import re

import desktop_account

INSPECT = "inspect-provisioned"
TITLE = "Windows 组件"
AUTH = "核对新用户预装"
PROMPT = "Windows 将请求管理员权限。仅读取本机为新用户预装的软件包系列名称，不读取其他账户的应用清单，不更改或移除软件。"
INVALID = "无法核实预装清单。当前账户的结果仍可查看。"
PENDING = "等待授权读取新用户预装清单…"
CURRENT = "正在核对当前账户的软件包和依赖关系…"
ABOUT = "核对当前账户的系统包、应用和配套组件。预装范围另行授权，所有移除与修复交给 Windows 确认。"
LIMIT = 4096
FAMILY = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,49}_[a-z0-9]{13}\Z")
FULL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,299}\Z")
SIGNATURES = {"System":"系统签名","Store":"商店签名","Developer":"开发者签名","Enterprise":"企业签名",
              "None":"无签名","Unknown":"未知"}
STATES = {"cancelled":"已取消预装查询。当前账户的结果未改变。","unavailable":INVALID,
          "unsupported":"此系统不支持预装清单查询。","limit":"预装系列超过上限，未使用部分结果。"}
FILTERS = (("all","全部"),("system","系统与受限"),("shared","配套与共享"),("ordinary","普通应用"),("other","待核对"))
QUERY = r"""
if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne $env:CLEARSWEEP_COMPONENT_SID) {
    throw 'Account changed'
}
$kinds='Main','Framework','Resource','Bundle'
if ([Enum]::GetNames((Get-Command Get-AppxPackage).Parameters['PackageTypeFilter'].ParameterType) -contains 'Optional') {
    $kinds+='Optional'
}
$packages=@(Get-AppxPackage -PackageTypeFilter ($kinds -join ','))
if ($packages.Count -gt 4096) {throw 'Over limit'}
$rows=foreach ($p in $packages) {
    $ordinary=$false
    if (Test-OrdinaryPackage $p) {
        try {$ordinary=Test-VisibleApplication $p.PackageFullName} catch {}
    }
    $deps=$null
    try {$deps=@($p.Dependencies | Where-Object {$_} | ForEach-Object { $_.PackageFullName })} catch {}
    [pscustomobject]@{
        id=$p.PackageFullName; family=$p.PackageFamilyName; name=$p.Name; version=[string]$p.Version
        signature=[string]$p.SignatureKind; status=[string]$p.Status; protected=$p.NonRemovable
        framework=$p.IsFramework; resource=$p.IsResourcePackage; bundle=$p.IsBundle
        ordinary=$ordinary; dependencies=$deps; location=$p.InstallLocation
    }
}
ConvertTo-Json -InputObject @($rows) -Compress -Depth 4
"""


@dataclass(frozen=True)
class Packages:
    rows: tuple
    partial: bool


PLACEHOLDER = "搜索名称、版本或软件包系列"
GLYPH = "layers"
PARTIAL = "部分记录或依赖无法核对。未将未知项目归为普通应用。"
SNAPSHOT = Packages


def valid_report(data, payload):
    if (type(data) is not dict or set(data)!={"action","request","account","state","families"}
            or data["action"]!=INSPECT or not data["account"] or data["account"]!=payload.get("desktopSid")
            or not isinstance(data["request"],str) or not re.fullmatch("[0-9a-f]{32}",data["request"])
            or data["request"]=="0"*32 or data["request"]!=payload.get("request")
            or not isinstance(data["state"],str) or type(data["families"]) is not list):
        return False
    values=data["families"]
    if data["state"]!="ready":
        return data["state"] in STATES and not values
    return (len(values)<=512 and all(isinstance(x,str) and FAMILY.fullmatch(x) for x in values)
            and len({x.casefold() for x in values})==len(values))


def _valid(row):
    if (type(row) is not dict or not all(isinstance(row.get(k),str) for k in
            ("id","family","name","version","signature","status"))):
        return False
    return (FULL.fullmatch(row["id"]) and FAMILY.fullmatch(row["family"])
            and row["name"]==row["family"].split("_")[0]
            and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){3}",row["version"])
            and row["id"].startswith(row["name"]+"_"+row["version"]+"_")
            and row["id"].endswith("_"+row["family"].split("_")[-1]))


def _label(row):
    from store_apps import _display_data
    location = row.get("location")
    if (any(row.get(key) for key in ("bundle","resource","framework"))
            or not isinstance(location,str) or not re.match(r"^[a-zA-Z]:\\",location)
            or not {"windowsapps","systemapps"}.intersection(x.casefold() for x in Path(location).parts)):
        return row["name"], ""
    name, icon = _display_data(location,row["name"])
    if not name or len(name)>160 or any(ord(c)<32 for c in name):
        name=row["name"]
    if icon:
        from PySide6.QtCore import QUrl
        icon=QUrl.fromLocalFile(icon).toString()
    return name, icon


def classify(records):
    if not isinstance(records,list) or not 0<len(records)<=LIMIT:
        raise ValueError(CURRENT)
    unique={}
    partial=False
    for row in records:
        if not _valid(row):
            partial=True
            continue
        key=row["id"].casefold()
        if key in unique:
            if unique[key]!=row:
                partial=True
            continue
        unique[key]=row
    if not unique:
        raise ValueError(CURRENT)
    back={key:set() for key in unique}
    forward={}
    for key,row in unique.items():
        refs=row.get("dependencies")
        if (not isinstance(refs,list) or len(refs)>512
                or not all(isinstance(value,str) and FULL.fullmatch(value) for value in refs)):
            partial=True
            refs=[]
        forward[key]=sorted(set(refs),key=str.casefold)
        for target in refs:
            if target.casefold() in back:
                back[target.casefold()].add(row["id"])
            else:
                partial=True
    rows=[]
    for key, row in unique.items():
        lock=row.get("protected")
        signature=row["signature"]
        kind=next((k for k in ("framework","resource","bundle") if row.get(k) is True),"main")
        known=all(type(row.get(k)) is bool for k in ("framework","resource","bundle","protected"))
        if lock is True or signature=="System":
            group="system"
            reason="Windows 已标记为不可移除。" if lock is True else "系统签名软件包，建议保留。"
        elif kind!="main" or back[key]:
            group="shared"
            reason="有其他包引用，建议保留。" if back[key] else "配套组件可能由多个应用共同使用，建议保留。"
        elif (not partial and known and signature=="Store" and row.get("ordinary") is True
              and row["status"].lower()=="ok"):
            group="ordinary"
            reason="已核对普通应用入口。修复或卸载选项由 Windows 决定。"
        else:
            group="other"
            reason="现有证据不足以判断移除影响，建议先核对来源。"
        title, icon=_label(row)
        rows.append(dict(id=row["id"],family=row["family"],title=title,icon=icon,subtitle=row["name"],
                         group=group,kind=kind,lock=lock if type(lock) is bool else None,
                         signature=SIGNATURES.get(signature,"未知"),version=row["version"],reason=reason,
                         status="正常" if row["status"].lower()=="ok" else "需核对",
                         requires=forward[key],users=sorted(back[key],key=str.casefold)))
    return Packages(tuple(sorted(rows,key=lambda x:(x["title"].casefold(),x["id"]))),partial)


def collect(account):
    from store_apps import _run
    desktop_account.require_account(account)
    rows=_run(QUERY,timeout=40,CLEARSWEEP_COMPONENT_SID=account)
    desktop_account.require_account(account)
    return classify(rows)


def present(snapshot, provisioned):
    """Package identities stay distinct, even when several versions share a family."""
    families=None if provisioned is None else {f.casefold() for f in provisioned}
    seen=set()
    rows=[]
    groups=dict(FILTERS)
    for source in snapshot.rows:
        family=source["family"]
        seen.add(family.casefold())
        planned=families is not None and family.casefold() in families
        row=dict(source,tag=groups[source["group"]],planned=planned)
        row["keywords"]=" ".join((row["title"],row["id"],family))
        architecture=row["id"].split("_")[2]
        row["subtitle"]="  ·  ".join(x for x in (row["version"],architecture,
            row["subtitle"] if row["subtitle"]!=row["title"] else "") if x)
        rows.append(row)
    if provisioned is not None:
        for family in provisioned:
            if family.casefold() not in seen:
                rows.append(dict(id=family,title=family.split("_")[0],subtitle=family,family=family,group="provisioned",
                                 tag="仅预装清单",planned=True,icon="",keywords=family,
                                 reason="预装清单中存在此系列。当前账户结果中未匹配，无法判断原始出厂状态。"))
    return rows


def detail(row,provisioned):
    family=row["family"]
    fields=[("软件包系列",family,False)]
    if row["group"]!="provisioned":
        kind={"main":"应用包","framework":"框架","resource":"资源包","bundle":"应用包捆绑"}
        block="不可移除" if row["lock"] else "未标记限制" if row["lock"] is False else "未知"
        fields.extend((("软件包全名",row["id"],False),("包类型",kind[row["kind"]],True),
                       ("签名类别",row["signature"],True),("Windows 移除限制",block,True),
                       ("包状态",row["status"],True)))
    fields.append(("新用户预装","未核对" if provisioned is None else "系列已匹配" if row["planned"] else "系列未匹配",True))
    links=[]
    for key,title in (("users","引用此包"),("requires","此包依赖")):
        for target in row.get(key,()):
            links.append(dict(title=title,target=target))
    return fields,links


def tools(row):
    fixed=[("apps","已安装的应用","apps"),("features","可选功能","layers")]
    if row and row["group"]=="ordinary" and FAMILY.fullmatch(row["family"]):
        return [("app-options","应用选项","settings"),fixed[0]]
    return fixed


def open_options(row):
    import os
    if row and row["group"]=="ordinary" and FAMILY.fullmatch(row["family"]):
        os.startfile("ms-settings:appsfeatures-app?"+row["family"])
