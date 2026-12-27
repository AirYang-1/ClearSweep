[CmdletBinding()]param([switch]$EngineOnly,[switch]$Portable,[switch]$ReleaseBuild)
$ErrorActionPreference='Stop'
$f=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$w=Join-Path $f 'WPF'
$refs=@('System.dll','Microsoft.CSharp.dll','System.Management.dll','System.Core.dll','System.Security.dll','System.Xaml.dll','System.Xml.dll','System.Xml.Linq.dll','System.Web.Extensions.dll','System.Drawing.dll','System.IO.Compression.dll','Microsoft.VisualBasic.dll')|ForEach-Object{'/reference:'+(Join-Path $f $_)}
$refs+=@('WindowsBase.dll','PresentationCore.dll','PresentationFramework.dll')|ForEach-Object{'/reference:'+(Join-Path $w $_)}
$engine=Join-Path $PSScriptRoot 'ClearSweep.Engine.exe'
$shellReview=Join-Path $PSScriptRoot 'ShellReview.cs'
$scanExclusions=Join-Path $PSScriptRoot 'ScanExclusions.cs'
$msiDiagnostics=Join-Path $PSScriptRoot 'MsiDiagnostics.cs'
$extraSources=@('DesktopAccount.cs','MachineActions.cs','SystemProtection.cs','SearchIndex.cs','ProvisionedApps.cs','WindowsUpdates.cs','SystemOptions.cs','NetworkReview.cs','HostsReview.cs','StorageMetadata.cs','WindowsStorage.cs','PrivacyReview.cs','SystemSnapshot.cs','StartupOrigins.cs','ServiceTasks.cs','AdvancedEvidence.cs','BrokenReferences.cs','QueueAssessment.cs','ReleaseProof.cs','ExplorerMenu.cs','RegistryTransaction.cs','ShellCatalog.cs','ReviewSnapshot.cs','ModelReview.cs','WindowsFileLocks.cs','UninstallRetry.cs','DesktopCleanup.cs','FolderReview.cs','InstallerReview.cs','FileOrganizer.cs','DuplicateReview.cs','DownloadReview.cs','TrackedReview.cs') | ForEach-Object {Join-Path $PSScriptRoot $_}
$sources=@((Join-Path $PSScriptRoot 'Services.cs'), (Join-Path $PSScriptRoot 'ShellRecycle.cs'), (Join-Path $PSScriptRoot 'FileBackups.cs'), (Join-Path $PSScriptRoot 'CacheReview.cs'), (Join-Path $PSScriptRoot 'Maintenance.cs'), (Join-Path $PSScriptRoot 'KeywordSearch.cs'), $shellReview,$scanExclusions,$msiDiagnostics,(Join-Path $PSScriptRoot 'Rescue.cs'), (Join-Path $PSScriptRoot 'Bridge.cs'), (Join-Path $PSScriptRoot 'UninstallWatch.cs'))+$extraSources
& (Join-Path $f 'csc.exe') /nologo /target:exe /platform:x64 /optimize+ /codepage:65001 "/out:$engine" @refs @sources
if($LASTEXITCODE -ne 0){throw 'Engine build failed'}
if($EngineOnly){return}
$python=Join-Path $PSScriptRoot '.venv-qt\Scripts\python.exe'
& $python (Join-Path $PSScriptRoot 'make_icon.py')
if($LASTEXITCODE -ne 0){throw 'Icon generation failed'}
$versionArgs = @()
if ($ReleaseBuild) { $versionArgs += '--release' }
& $python (Join-Path $PSScriptRoot 'make_version.py') @versionArgs
if($LASTEXITCODE -ne 0){throw 'Version resource generation failed'}
& $python (Join-Path $PSScriptRoot 'make_splash.py')
if($LASTEXITCODE -ne 0){throw 'Startup image generation failed'}
& $python (Join-Path $PSScriptRoot 'make_resources.py')
if($LASTEXITCODE -ne 0){throw 'Qt resource generation failed'}
$previousLayout=$env:CLEARSWEEP_LAYOUT
$previousBenchmark=$env:CLEARSWEEP_DEV_BENCHMARK
try {
    $env:CLEARSWEEP_LAYOUT=if($Portable){'onedir'}else{'onefile'}
    $env:CLEARSWEEP_DEV_BENCHMARK='0'
    $output=Join-Path $PSScriptRoot 'qt-dist'
    $dist=if($Portable){$output}else{Join-Path $PSScriptRoot '.qt-build\ui'}
    & $python -m PyInstaller --noconfirm --distpath $dist --workpath (Join-Path $PSScriptRoot '.qt-build') (Join-Path $PSScriptRoot 'ClearSweepQt.spec')
} finally {$env:CLEARSWEEP_LAYOUT=$previousLayout;$env:CLEARSWEEP_DEV_BENCHMARK=$previousBenchmark}
if($LASTEXITCODE -ne 0){throw 'Qt packaging failed'}
if($Portable){Get-Item (Join-Path $PSScriptRoot 'qt-dist\ClearSweep-Portable\ClearSweep.exe');return}
New-Item -ItemType Directory -Path $output -Force | Out-Null
$payload=Join-Path $dist 'ClearSweep.exe'
$outer=Join-Path $output 'ClearSweep.exe'
$icon=Join-Path $PSScriptRoot 'ClearSweep.ico'
$manifest=Join-Path $PSScriptRoot 'DesktopHost.manifest'
$launcher=Join-Path $PSScriptRoot 'DesktopHost.cs'
$stamp=Join-Path $dist 'host-inputs.txt'
$usage=Join-Path $dist 'inventory-usage.txt'
& $python -I -c 'import sys,pathlib;sys.path.insert(0,sys.argv[1]);from inventory_cli import USAGE;pathlib.Path(sys.argv[2]).write_bytes(USAGE.encode("ascii"))' $PSScriptRoot $usage
if($LASTEXITCODE -ne 0){throw 'Inventory usage generation failed'}
$inputs=($sources+@($launcher,$manifest,$PSCommandPath)) | Sort-Object | ForEach-Object {
    [IO.Path]::GetFileName($_)+'='+(Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash
}
[IO.File]::WriteAllText($stamp,('ClearSweepHost-v1|'+($inputs -join '|')),[Text.Encoding]::ASCII)
& (Join-Path $f 'csc.exe') /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 "/out:$outer" "/resource:$payload,ClearSweep.UI" "/resource:$stamp,ClearSweep.HostInputs" "/resource:$usage,ClearSweep.Usage" "/win32icon:$icon" "/win32manifest:$manifest" /main:ClearSweep.DesktopHost @refs @sources $launcher
if($LASTEXITCODE -ne 0){throw 'Desktop host compilation failed'}
& $python -c 'import sys; from PyInstaller.utils.win32 import versioninfo as v; v.write_version_info_to_executable(sys.argv[1], v.load_version_info_from_text_file(sys.argv[2]))' $outer (Join-Path $PSScriptRoot 'version_info.txt')
if($LASTEXITCODE -ne 0){throw 'Host resource stamping failed'}
Copy-Item -LiteralPath $outer -Destination (Join-Path $PSScriptRoot 'ClearSweep.exe') -Force
Get-Item (Join-Path $PSScriptRoot 'ClearSweep.exe') | Select-Object FullName,Length,LastWriteTime

