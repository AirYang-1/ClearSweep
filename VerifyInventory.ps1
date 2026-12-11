[CmdletBinding()]param([switch]$ScanRulesOnly,[switch]$DesktopCleanupOnly)
$ErrorActionPreference='Stop'
$framework=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$wpf=Join-Path $framework 'WPF'
$refs=@('System.dll','System.Core.dll','System.Xaml.dll','System.Xml.dll','System.Xml.Linq.dll','System.Web.Extensions.dll','System.Drawing.dll','Microsoft.VisualBasic.dll') | ForEach-Object {'/reference:'+(Join-Path $framework $_)}
$refs+=@('WindowsBase.dll','PresentationCore.dll','PresentationFramework.dll') | ForEach-Object {'/reference:'+(Join-Path $wpf $_)}
$target=Join-Path $PSScriptRoot 'fixtures\InventoryVerification.exe'
& (Join-Path $framework 'csc.exe') /nologo /target:exe /platform:x64 /codepage:65001 "/out:$target" @refs (Join-Path $PSScriptRoot 'Services.cs') (Join-Path $PSScriptRoot 'ShellRecycle.cs') (Join-Path $PSScriptRoot 'ScanExclusions.cs') (Join-Path $PSScriptRoot 'DesktopCleanup.cs') (Join-Path $PSScriptRoot 'fixtures\InventoryVerification.cs')
if($LASTEXITCODE -ne 0){throw 'Inventory fixture compilation failed'}
if($ScanRulesOnly){& $target '--scan-rules'}
elseif($DesktopCleanupOnly){& $target '--desktop-cleanup'}
else{& $target}
if($LASTEXITCODE -ne 0){throw 'Inventory fixture verification failed'}
