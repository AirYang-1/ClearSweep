[CmdletBinding()]param([switch]$ConsentOnly,[switch]$QueueAssessmentOnly,[switch]$BrokenReferencesOnly,[switch]$InventoryOnly,[switch]$HostsReviewOnly,[switch]$NetworkReviewOnly,[switch]$SystemOptionsOnly,[switch]$UpdateReviewOnly,[switch]$ProvisionedAppsOnly,[switch]$PrivacyReviewOnly,[switch]$WindowsStorageOnly,[switch]$SearchIndexOnly,[switch]$ModelsOnly,[switch]$SystemProtectionOnly,[switch]$PrivilegesOnly,[switch]$ExplorerOnly,[switch]$SignatureOnly,[switch]$EvidenceOnly,[switch]$TrackingOnly,[switch]$TrackingRecycleOnly,[switch]$ShellOnly,[switch]$OriginsOnly,[switch]$ScanRulesOnly,[switch]$DesktopCleanupOnly,[switch]$ResidualProtectionOnly,[switch]$ReviewSnapshotOnly,[switch]$AccountOnly,[switch]$MsiResidualOnly,[switch]$RecoveryOnly,[switch]$CacheCoverageOnly)
$ErrorActionPreference='Stop'
$framework=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$wpf=Join-Path $framework 'WPF'
$refs=@('System.dll','Microsoft.CSharp.dll','System.Management.dll','System.IO.Compression.dll','System.Core.dll','System.Security.dll','System.Xaml.dll','System.Xml.dll','System.Xml.Linq.dll','System.Web.Extensions.dll','System.Drawing.dll','Microsoft.VisualBasic.dll') | ForEach-Object {'/reference:'+(Join-Path $framework $_)}
$refs+=@('WindowsBase.dll','PresentationCore.dll','PresentationFramework.dll') | ForEach-Object {'/reference:'+(Join-Path $wpf $_)}
$target=Join-Path $PSScriptRoot 'fixtures\InventoryVerification.exe'
$sources=@('DesktopAccount.cs','DesktopHost.cs','MachineActions.cs','SystemProtection.cs','SearchIndex.cs','ProvisionedApps.cs','WindowsUpdates.cs','SystemOptions.cs','NetworkReview.cs','HostsReview.cs','StorageMetadata.cs','WindowsStorage.cs','PrivacyReview.cs','UninstallWatch.cs','Services.cs','StartupOrigins.cs','ServiceTasks.cs','AdvancedEvidence.cs','BrokenReferences.cs','QueueAssessment.cs','ReleaseProof.cs','ExplorerMenu.cs','RegistryTransaction.cs','ShellCatalog.cs','MsiDiagnostics.cs','ReviewSnapshot.cs','ModelReview.cs','ShellRecycle.cs','ScanExclusions.cs','DesktopCleanup.cs','Maintenance.cs','Rescue.cs','FileBackups.cs','CacheReview.cs','FolderReview.cs','DuplicateReview.cs','TrackedReview.cs','fixtures\TrackingVerification.cs','fixtures\InventoryVerification.cs') | ForEach-Object {Join-Path $PSScriptRoot $_}
& (Join-Path $framework 'csc.exe') /nologo /define:INVENTORY_FIXTURE /target:exe /main:InventoryVerification /platform:x64 /codepage:65001 "/out:$target" @refs @sources
if($LASTEXITCODE -ne 0){throw 'Inventory fixture compilation failed'}
if($TrackingOnly){& $target '--tracked'}
elseif($TrackingRecycleOnly){& $target '--tracked-recycle'}
elseif($AccountOnly){& $target '--account'}
elseif($EvidenceOnly){& $target '--evidence'}
elseif($SignatureOnly){& $target '--signature'}
elseif($ExplorerOnly){& $target '--explorer'}
elseif($ConsentOnly){& $target '--consent'}
elseif($PrivilegesOnly){& $target '--privileges'}
elseif($SystemProtectionOnly){& $target '--system-protection'}
elseif($QueueAssessmentOnly){& $target '--queue-assessment'}
elseif($BrokenReferencesOnly){& $target '--broken-references'}
elseif($HostsReviewOnly){& $target '--hosts-review'}
elseif($InventoryOnly){& $target '--inventory'}
elseif($NetworkReviewOnly){& $target '--network-review'}
elseif($SystemOptionsOnly){& $target '--system-options'}
elseif($UpdateReviewOnly){& $target '--update-review'}
elseif($ProvisionedAppsOnly){& $target '--provisioned-apps'}
elseif($PrivacyReviewOnly){& $target '--privacy-review'}
elseif($WindowsStorageOnly){& $target '--windows-storage'}
elseif($SearchIndexOnly){& $target '--search-index'}
elseif($ModelsOnly){& $target '--models'}
elseif($ShellOnly){& $target '--shell'}
elseif($OriginsOnly){& $target '--origins'}
elseif($CacheCoverageOnly){& $target '--cache-coverage'}
elseif($RecoveryOnly){& $target '--recovery'}
elseif($MsiResidualOnly){& $target '--msi-residual'}
elseif($ReviewSnapshotOnly){& $target '--review-snapshot'}
elseif($ResidualProtectionOnly){& $target '--residual-protection'}
elseif($ScanRulesOnly){& $target '--scan-rules'}
elseif($DesktopCleanupOnly){& $target '--desktop-cleanup'}
else{& $target}
if($LASTEXITCODE -ne 0){throw 'Inventory fixture verification failed'}
