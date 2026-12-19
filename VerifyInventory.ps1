[CmdletBinding()]param([switch]$ScanRulesOnly,[switch]$DesktopCleanupOnly,[switch]$ResidualProtectionOnly,[switch]$ReviewSnapshotOnly)
$ErrorActionPreference='Stop'
$framework=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$wpf=Join-Path $framework 'WPF'
$refs=@('System.dll','System.Core.dll','System.Xaml.dll','System.Xml.dll','System.Xml.Linq.dll','System.Web.Extensions.dll','System.Drawing.dll','Microsoft.VisualBasic.dll') | ForEach-Object {'/reference:'+(Join-Path $framework $_)}
$refs+=@('WindowsBase.dll','PresentationCore.dll','PresentationFramework.dll') | ForEach-Object {'/reference:'+(Join-Path $wpf $_)}
$target=Join-Path $PSScriptRoot 'fixtures\InventoryVerification.exe'
$sources=@('Services.cs','ReviewSnapshot.cs','ShellRecycle.cs','ScanExclusions.cs','DesktopCleanup.cs','Maintenance.cs','Rescue.cs','FileBackups.cs','fixtures\InventoryVerification.cs') | ForEach-Object {Join-Path $PSScriptRoot $_}
& (Join-Path $framework 'csc.exe') /nologo /target:exe /platform:x64 /codepage:65001 "/out:$target" @refs @sources
if($LASTEXITCODE -ne 0){throw 'Inventory fixture compilation failed'}
if($ReviewSnapshotOnly){& $target '--review-snapshot'}
elseif($ResidualProtectionOnly){& $target '--residual-protection'}
elseif($ScanRulesOnly){& $target '--scan-rules'}
elseif($DesktopCleanupOnly){& $target '--desktop-cleanup'}
else{& $target}
if($LASTEXITCODE -ne 0){throw 'Inventory fixture verification failed'}
