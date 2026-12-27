"""Read-only PnP inventory and deliberately conservative same-model version evidence."""
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import ctypes
from ctypes import wintypes as w
import json
import re
import subprocess
from time import monotonic
from uuid import UUID

INF=re.compile(r"oem[0-9]{1,10}\.inf\Z",re.I|re.ASCII)
INVALID="未能核对第三方驱动包和设备关联。"
MISSING="无法核对系统驱动仓库中的原包。请重新扫描。"
WAITING="等待 Windows 返回驱动包和设备关联"
READING="核对驱动仓库和版本依据"
INVENTORY=r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
$linked=@{}
$known=$true
try {
    Get-CimInstance Win32_PnPSignedDriver -Property InfName,DriverProviderName,DeviceClass,DriverVersion,DeviceID |
    ForEach-Object {
        $inf=[string]$_.InfName
        if ($inf -match '^oem[0-9]+\.inf$') {
            if (!$linked.ContainsKey($inf)) {
                $linked[$inf]=@{provider=[string]$_.DriverProviderName;type=[string]$_.DeviceClass;
                    version=[string]$_.DriverVersion;ids=@{}}
            }
            if ($_.DeviceID) { $linked[$inf].ids[[string]$_.DeviceID]=$true }
        }
    }
} catch { $known=$false; $linked=@{} }
$listed=& (Join-Path ([Environment]::SystemDirectory) 'pnputil.exe') /enum-drivers
if($LASTEXITCODE -ne 0){throw 'Cannot enumerate driver packages'}
$names=@([regex]::Matches(($listed -join [Environment]::NewLine), '(?i)\boem[0-9]+\.inf\b') |
         ForEach-Object {$_.Value.ToLowerInvariant()} | Sort-Object -Unique)
$rows=@(foreach ($name in $names) {
    $d=$linked[$name]
    $count=if (!$known) {-1} elseif ($null -eq $d) {0} else {[Math]::Max(1,$d.ids.Count)}
    [pscustomobject]@{inf=$name;provider=[string]$d.provider;type=[string]$d.type;version=[string]$d.version;
                    deviceCount=$count;referenced=($count -gt 0)}
})
ConvertTo-Json -InputObject $rows -Depth 3 -Compress
"""


def _system():
    from windows_tools import _system_directory
    return _system_directory()


def resolve(inf):
    if not isinstance(inf,str) or not INF.fullmatch(inf):
        raise ValueError(MISSING)
    system=_system()
    setup=ctypes.WinDLL("setupapi.dll",use_last_error=True).SetupGetInfDriverStoreLocationW
    setup.argtypes=[w.LPCWSTR,w.LPVOID,w.LPCWSTR,w.LPWSTR,w.DWORD,w.LPDWORD]
    setup.restype=w.BOOL
    result=ctypes.create_unicode_buffer(32768)
    size=w.DWORD()
    if not setup(str(system.parent/"INF"/inf),None,None,result,len(result),ctypes.byref(size)):
        raise OSError(MISSING)
    path=Path(result.value)
    if (path.parent.parent!=system/"DriverStore"/"FileRepository" or path.suffix.casefold()!=".inf"
            or any(x in (".","..") for x in path.parts) or ":" in path.name):
        raise OSError(MISSING)
    return path


def _label(s):
    return re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]","",str(s or "")).strip()[:160]


def _family(sections,source,provider,values):
    """Only simple, complete model lists with the same OS decorations can be compared."""
    try:
        class_id=UUID(values.get("classguid",""))
    except ValueError:
        return
    if not class_id.int or not provider or not sections.get("manufacturer"):
        return
    models=set()
    for line in sections["manufacturer"]:
        _,sep,value=line.partition("=")
        if not sep or "%" in value:
            return
        section,*decorations=(x.strip().casefold() for x in value.split(","))
        if not section:
            return
        for suffix in decorations or [""]:
            if suffix and not re.fullmatch(r"nt(?:amd64|arm64|x86)?[.0-9]*",suffix):
                return
            group=sections.get(section+("."+suffix if suffix else ""))
            if not group:
                return
            for entry in group:
                _,sep,contents=entry.partition("=")
                fields=[x.strip().strip('"').casefold() for x in contents.split(",")]
                if not sep or len(fields)<2 or any(not x or "%" in x or x.endswith("\\") for x in fields[1:]):
                    return
                models.add((suffix,*fields[1:]))
    if models:
        return (source.casefold(),provider.casefold(),class_id,tuple(sorted(models)))


def metadata(raw,source):
    if not raw or len(raw)>4*1024*1024:
        return {}
    try:
        text=raw.decode("utf-16") if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else raw.decode("utf-8-sig")
    except UnicodeError:
        return {}
    sections=defaultdict(list)
    name=""
    for line in text.splitlines():
        part=line.partition(";")[0].strip()
        if not part:
            continue
        if part.startswith("[") and part.endswith("]"):
            name=part[1:-1].strip().casefold()
        elif name:
            sections[name].append(part)
    def values(group):
        out={}
        for line in sections[group]:
            key,sep,value=line.partition("=")
            key=key.strip().casefold()
            if sep and key in out:
                return {}
            if sep:
                out[key]=value.strip().strip('"').strip()
        return out
    version=values("version")
    provider=version.get("provider","")
    if provider.startswith("%") and provider.endswith("%"):
        provider=values("strings").get(provider[1:-1].casefold(),"")
    if "%" in provider:
        provider=""
    record=dict(provider=_label(provider),kind=_label(version.get("class")))
    fields=re.fullmatch(r"([0-9]{1,2}[-/][0-9]{1,2}[-/][0-9]{4})\s*,\s*([0-9]{1,5}(?:\.[0-9]{1,5}){3})",
                        version.get("driverver",""))
    if not fields:
        return record
    try:
        date=datetime.strptime(fields[1].replace("-","/"),"%m/%d/%Y").date().isoformat()
    except ValueError:
        return record
    numbers=tuple(map(int,fields[2].split(".")))
    if max(numbers)>=65535:
        return record
    family=_family(sections,source,provider,version)
    return dict(record,version=fields[2],date=date,order=numbers,family=family)


def describe(inf):
    from driver_backups import read_inf
    path=resolve(inf)
    raw,digest=read_inf(path)
    return dict(metadata(raw,path.name),original=path.name,stamp=digest,path=str(path))


def classify(drivers,stop=None,progress=None):
    if not isinstance(drivers,list) or len(drivers)>8192:
        raise ValueError(INVALID)
    groups=defaultdict(list)
    rows={}
    for item in drivers:
        if stop and stop.is_set():
            return dict(items=list(rows.values()),scan=dict(cancelled=True,stage=READING,count=len(rows),reason="已取消"))
        if type(item) is not dict or type(item.get("inf")) is not str or not INF.fullmatch(item["inf"]):
            continue
        inf=item["inf"].lower()
        if inf in rows:
            raise ValueError(INVALID)
        devices=item.get("deviceCount")
        if devices is None and type(item.get("referenced")) is bool:
            devices=int(item["referenced"])
        if type(devices) is not int or not -1<=devices<1000000:
            devices=-1
        try:
            info=describe(inf)
        except (ValueError,OSError,RuntimeError):
            info={}
        if progress and (len(rows)%10==0 or len(rows)+1==len(drivers)):
            progress(READING,len(rows)+1)
        provider=info.get("provider") or _label(item.get("provider"))
        kind=info.get("kind") or _label(item.get("type"))
        version=info.get("version") or _label(item.get("version"))
        original=info.get("original","")
        scope=("设备关联未知" if devices<0 else "未在当前设备清单中关联" if devices==0 else
               "多个设备关联" if devices>1 else "已关联设备")
        stamp=info.get("stamp","")
        row=dict(kind="第三方驱动包",id=inf,name=" · ".join(x for x in (inf,provider) if x),
                 path=info.get("path",""),target=" · ".join(x for x in (original,kind,version,info.get("date")) if x),
                 scope=scope,deviceCount=devices,original=original,stamp=stamp,version=version,olderThan="",
                 canReview=False,canRemove=False,revision="",canExport=bool(stamp),
                 reason="无法核对原包" if not stamp else "")
        rows[inf]=row
        if info.get("family") and stamp:
            groups[info["family"]].append((info["date"],info["order"],row))
    for records in groups.values():
        current=[r for r in records if r[2]["deviceCount"]>0]
        for date,version,row in records:
            if row["deviceCount"]!=0:
                continue
            newer=[r for r in current if r[0]>=date and r[1]>version]
            if newer:
                chosen=max(newer,key=lambda r:(r[0],r[1]))[2]
                row.update(olderThan=chosen["id"],reason="同一型号集合已有较新版本关联设备。旧版仍可能用于断开设备或回退。")
    return dict(items=sorted(rows.values(),key=lambda r:int(r["id"][3:-4])))



def inventory(stop=None,progress=None):
    powershell=_system()/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    args=[str(powershell),"-NoProfile","-NonInteractive","-Command",INVENTORY]
    options=dict(encoding="utf-8",errors="replace",creationflags=subprocess.CREATE_NO_WINDOW)
    if stop is None:
        process=subprocess.run(args,capture_output=True,timeout=100,**options)
    else:
        if stop.is_set():
            return dict(items=[],scan=dict(cancelled=True,stage="",count=0,reason="已取消"))
        if progress:
            progress(WAITING,0)
        deadline=monotonic()+100
        with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,**options) as worker:
            while not stop.is_set() and monotonic()<deadline:
                try:
                    stdout,stderr=worker.communicate(timeout=.15)
                except subprocess.TimeoutExpired:
                    continue
                process=subprocess.CompletedProcess(args,worker.returncode,stdout,stderr)
                break
            else:
                if worker.poll() is None:
                    worker.kill()
                reason="已取消" if stop.is_set() else "已达扫描时间上限"
                return dict(items=[],scan=dict(cancelled=True,stage=WAITING,count=0,reason=reason))
    if process.returncode:
        raise RuntimeError(INVALID)
    try:
        drivers=json.loads(process.stdout.lstrip("\ufeff"))
    except (ValueError,AttributeError) as error:
        raise RuntimeError(INVALID) from error
    if type(drivers) is dict:
        drivers=[drivers]
    return classify(drivers,stop,progress)
