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
$extraSources=@('DesktopAccount.cs','SystemSnapshot.cs','StartupOrigins.cs','ServiceTasks.cs','AdvancedEvidence.cs','ReleaseProof.cs','ExplorerMenu.cs','ShellCatalog.cs','ReviewSnapshot.cs','WindowsFileLocks.cs','UninstallRetry.cs','DesktopCleanup.cs','FolderReview.cs','InstallerReview.cs','FileOrganizer.cs','DuplicateReview.cs','DownloadReview.cs','TrackedReview.cs') | ForEach-Object {Join-Path $PSScriptRoot $_}
& (Join-Path $f 'csc.exe') /nologo /target:exe /platform:x64 /optimize+ /codepage:65001 "/out:$engine" @refs (Join-Path $PSScriptRoot 'Services.cs') (Join-Path $PSScriptRoot 'ShellRecycle.cs') (Join-Path $PSScriptRoot 'FileBackups.cs') (Join-Path $PSScriptRoot 'CacheReview.cs') (Join-Path $PSScriptRoot 'Maintenance.cs') (Join-Path $PSScriptRoot 'KeywordSearch.cs') $shellReview $scanExclusions $msiDiagnostics @extraSources (Join-Path $PSScriptRoot 'Rescue.cs') (Join-Path $PSScriptRoot 'Bridge.cs') (Join-Path $PSScriptRoot 'UninstallWatch.cs')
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
    & $python -m PyInstaller --noconfirm --distpath (Join-Path $PSScriptRoot 'qt-dist') --workpath (Join-Path $PSScriptRoot '.qt-build') (Join-Path $PSScriptRoot 'ClearSweepQt.spec')
} finally {$env:CLEARSWEEP_LAYOUT=$previousLayout;$env:CLEARSWEEP_DEV_BENCHMARK=$previousBenchmark}
if($LASTEXITCODE -ne 0){throw 'Qt packaging failed'}
if($Portable){Get-Item (Join-Path $PSScriptRoot 'qt-dist\ClearSweep-Portable\ClearSweep.exe');return}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'qt-dist\ClearSweep.exe') -Destination (Join-Path $PSScriptRoot 'ClearSweep.exe') -Force
Get-Item (Join-Path $PSScriptRoot 'ClearSweep.exe') | Select-Object FullName,Length,LastWriteTime

