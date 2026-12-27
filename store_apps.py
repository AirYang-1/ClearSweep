"""Inventory and remove ordinary Store packages for the verified desktop user."""

import base64
import json
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from bridge_client import invoke


PACKAGE_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,299}\Z")
ACCOUNT_ID = re.compile(r"S-1-\d+(?:-\d+){1,15}\Z", re.ASCII)
ACCOUNT_REQUIRED = "无法确认 ClearSweep 与当前桌面的登录账户相同。请在目标账户的 Windows 设置中管理。"
SHELL = r"""
$ErrorActionPreference = 'Stop'
$WarningPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Import-Module (Join-Path $PSHOME 'Modules\Appx\Appx.psd1')
"""
PACKAGE_FUNCTIONS = r"""
function Test-OrdinaryPackage($package) {
    return ($package.SignatureKind -eq 'Store' -and $package.Status -eq 'Ok' -and
        $package.NonRemovable -eq $false -and $package.IsFramework -eq $false -and
        $package.IsResourcePackage -eq $false -and $package.IsBundle -eq $false -and
        $package.IsDevelopmentMode -eq $false -and $package.IsPartiallyStaged -eq $false)
}
function Test-VisibleManifest($manifest) {
    $apps = @($manifest.SelectNodes("/*[local-name()='Package']/*[local-name()='Applications']/*[local-name()='Application']") |
        Where-Object {
            $elements = $_.SelectNodes("./*[local-name()='VisualElements']")
            $_.GetAttribute('Id') -and !($elements | Where-Object { $_.GetAttribute('AppListEntry') -ieq 'none' })
        })
    return ($apps.Count -gt 0)
}
function Test-VisibleApplication([string]$id) {
    return Test-VisibleManifest (Get-AppxPackageManifest -Package $id)
}
function Get-StoreRows($packages) {
    foreach ($package in $packages) {
        $eligible = $false
        if ($env:CLEARSWEEP_STORE_ACCOUNT -and (Test-OrdinaryPackage $package)) {
            try { $eligible = Test-VisibleApplication $package.PackageFullName } catch {}
        }
        [pscustomobject]@{
            id = $package.PackageFullName; name = $package.Name; location = $package.InstallLocation
            publisher = $package.Publisher; version = [string]$package.Version
            eligible = $eligible
        }
    }
}
"""
INVENTORY = r"""
$packages = @(Get-AppxPackage -PackageTypeFilter Main)
ConvertTo-Json -InputObject @(Get-StoreRows $packages) -Compress
"""
REMOVE = r"""
$id = $env:CLEARSWEEP_STORE_PACKAGE
$account = $env:CLEARSWEEP_STORE_ACCOUNT
if (!$account -or [Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne $account) {
    throw '当前进程的账户已改变，请从目标账户的 Windows 设置中管理。'
}
if ($id -cnotmatch '\A[a-zA-Z0-9][a-zA-Z0-9._-]{0,299}\z') { throw '软件包标识无效。' }
$before = @(Get-AppxPackage -PackageTypeFilter Main | Where-Object { $_.PackageFullName -ieq $id })
if ($before.Count -ne 1) { throw '当前账户已找不到此次确认的软件包，请刷新清单后再核对。' }
if (!(Test-OrdinaryPackage $before[0])) { throw 'Windows 软件包状态已变更，请在 Windows 设置中管理。' }
if (!(Test-VisibleApplication $before[0].PackageFullName)) { throw '无法核对软件包中的普通应用入口，请在 Windows 设置中管理。' }
$family = $before[0].PackageFamilyName
if (!$family) { throw 'Windows 未返回软件包的系列标识，请刷新后核对。' }
Remove-AppxPackage -Package $before[0].PackageFullName -Confirm:$false
try {
    $after = @(Get-AppxPackage -PackageTypeFilter Main)
    $present = @($after | Where-Object { $_.PackageFamilyName -ieq $family }).Count -gt 0
    @{ verified = !$present; packages = @(Get-StoreRows $after) } | ConvertTo-Json -Depth 4 -Compress
} catch {
    @{ verified = $false; packages = $null } | ConvertTo-Json -Compress
}
"""


def _run(command, *, timeout=90, **variables):
    executable = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    source = "try {\n" + SHELL + PACKAGE_FUNCTIONS + command + "\n} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }"
    script = base64.b64encode(source.encode("utf-16-le")).decode("ascii")
    completed = subprocess.run([str(executable), "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
                               env={**os.environ, **variables}, timeout=timeout, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    if completed.returncode:
        raise RuntimeError(completed.stderr.strip()[-1800:] or "Windows Appx 操作未完成。")
    return json.loads(completed.stdout.lstrip("\ufeff"))


def _account():
    try:
        account = invoke("store-account").get("account", "")
    except (OSError, RuntimeError):
        return ""
    return account if isinstance(account, str) and ACCOUNT_ID.fullmatch(account) else ""


def _display_data(location, name, *, icons=True):
    if not location or not Path(location).is_absolute():
        return name, ""
    folder = Path(location)
    try:
        root = ET.parse(folder / "AppxManifest.xml").getroot()
        title = root.findtext("./{*}Properties/{*}DisplayName", default="").strip()
        if title and not title.casefold().startswith("ms-resource:"):
            name = title
        if not icons:
            return name, ""
        logo = root.findtext("./{*}Properties/{*}Logo", default="").strip()
        candidate = folder / logo
        if logo and candidate.resolve().is_relative_to(folder.resolve()):
            choices = [candidate, *sorted(candidate.parent.glob(candidate.stem + '.scale-*.png'))]
            icon = next((str(item) for item in choices if item.is_file() and
                         item.resolve().is_relative_to(folder.resolve())), "")
        else:
            icon = ""
        return name, icon
    except (OSError, ValueError, ET.ParseError):
        return name, ""


def _inventory(records, account, *, icons=True):
    if not isinstance(records, list):
        raise RuntimeError("Windows 返回的商店应用清单不完整。请刷新后重试。")
    apps = []
    for package in records:
        identity = package["id"]
        if not isinstance(identity, str) or not PACKAGE_ID.fullmatch(identity):
            continue
        location = package.get("location") or ""
        name, icon = _display_data(location, package.get("name") or identity,icons=icons)
        if icon:
            from PySide6.QtCore import QUrl
        removable = bool(account and package.get("eligible") is True)
        reason = ("仅卸载此登录账户的应用。" if removable else ACCOUNT_REQUIRED if not account else
                  "此包未通过普通商店应用核验。可在 Windows 设置中查看。")
        apps.append(dict(id=identity, name=name, publisher=package.get("publisher") or "Windows 应用",
                         version=package.get("version") or "—", location=location, command="",
                         source="当前登录用户 Appx" if account else "进程账户 Appx（只读）",
                         size="未提供", sizeMB=0, date="未提供", category="store", readOnly=not removable,
                         view="Appx", storeAccount=account if removable else "", storeReason=reason,
                         icon=icon, iconUrl=QUrl.fromLocalFile(icon).toString() if icon else "", ownIcon=bool(icon)))
    return dict(apps=apps, accountVerified=bool(account))


def store_inventory(*,icons=True):
    account = _account()
    try:
        records = _run(INVENTORY, CLEARSWEEP_STORE_ACCOUNT=account)
    except (subprocess.TimeoutExpired, ValueError) as error:
        raise RuntimeError("未能读取完整的商店应用清单。请刷新后重试。") from error
    return _inventory(records, account,icons=icons)


def uninstall_store(app):
    identity, expected = app.get("id", ""), app.get("storeAccount", "")
    if (not isinstance(identity, str) or not PACKAGE_ID.fullmatch(identity) or
            app.get("category") != "store" or app.get("readOnly") is not False):
        raise RuntimeError("所选项目的卸载条件已变更。请刷新商店清单后核对。")
    if not expected or _account() != expected:
        raise RuntimeError(ACCOUNT_REQUIRED)
    try:
        response = _run(REMOVE, timeout=180, CLEARSWEEP_STORE_PACKAGE=identity, CLEARSWEEP_STORE_ACCOUNT=expected)
    except (subprocess.TimeoutExpired, ValueError):
        response = {}
    records = response.get("packages") if isinstance(response, dict) else None
    valid = isinstance(records, list) and all(isinstance(row, dict) and isinstance(row.get("id"), str)
                                              and PACKAGE_ID.fullmatch(row["id"]) for row in records)
    refreshed = _inventory(records, expected) if valid else None
    verified = (valid and response.get("verified") is True and
                not any(row["id"].casefold() == identity.casefold() for row in records))
    return dict(inventory=refreshed, verified=verified,
                message="已核对该应用从当前用户清单移除。" if verified else
                        "Windows 尚未核实此应用的卸载结果。请刷新清单或到 Windows 设置核对。")
