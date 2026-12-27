"""Prepare Release assets and list the files approved for publication."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app_meta import VERSION

REPOSITORY = "AirYang-1/ClearSweep"
ASSETS = ("ClearSweep.exe", "SHA256SUMS.txt", "ThirdPartyNotices.txt", "LICENSE")
DETACHED = "SHA256SUMS.txt.p7s"
LICENSE_FILES = (
    "licenses/GPL-3.0.txt", "licenses/LGPL-3.0.txt", "licenses/OpenSSL-Apache-2.0.txt",
    "licenses/PyInstaller-COPYING.txt", "licenses/Python-LICENSE.txt",
    "licenses/Tcl-license.terms", "licenses/Tk-license.terms",
)
PUBLIC_FILES = (
    ".gitattributes", ".gitignore", "README.md", "LICENSE", "CHANGELOG.md",
    "THIRD_PARTY_NOTICES.md", "SHA256SUMS.txt", "ThirdPartyNotices.txt",
    "docs/DEVELOPMENT.md", "docs/ROADMAP.md", "docs/FEATURE_MATRIX.md",
    "docs/QUALITY.md", "docs/USER_GUIDE.md",
    "ui_strings.py", "verify_languages.py",
    "DesktopAccount.cs", "desktop_account.py", "ui/AccountCheck.qml",
    "requirements-qt.txt", "BuildQt.ps1", "BuildFixtures.ps1", "VerifyInventory.ps1",
    "config_history.py", "ui/ConfigurationReview.qml",
    "qt_app.py", "inventory_timeline.py", "operations.py", "configuration.py", "uninstall_queue.py", "batch_residual.py", "store_apps.py", "appearance.py", "app_meta.py", "bridge_client.py", "shell_catalog.py", "file_dialogs.py",
    "updates.py", "space_analysis.py", "Bridge.cs", "Services.cs", "StartupOrigins.cs", "ReviewSnapshot.cs", "ShellRecycle.cs", "DesktopCleanup.cs", "FileBackups.cs", "Rescue.cs", "MsiDiagnostics.cs",
    "ModelReview.cs", "model_families.py", "test_model_families.py", "ui/ModelFamilyDialog.qml",
    "WindowsFileLocks.cs", "UninstallRetry.cs", "lock_review.py",
    "UninstallWatch.cs", "CacheReview.cs", "FolderReview.cs", "InstallerReview.cs", "FileOrganizer.cs", "DuplicateReview.cs", "DownloadReview.cs", "Maintenance.cs", "KeywordSearch.cs", "ShellReview.cs", "ShellCatalog.cs", "ScanExclusions.cs",
    "Main.qml", "ClearSweepQt.spec", "make_icon.py", "make_splash.py", "make_version.py",
    "make_resources.py", "startup_feedback.py", "startup_splash.py", "startup_activity.tcl",
    "startup_theme.tcl", "test_qt.py", "test_configuration.py", "verify_configuration_ui.py", "test_appearance.py", "test_compatibility.py",
    "test_startup_feedback.py", "test_update_and_space.py", "verify_core_workflow.py", "verify_uninstall_queue.py", "verify_store_ui.py", "verify_msi_ui.py",
    "verify_file_locks.py", "verify_lock_ui.py",
    "verify_layout.py", "verify_glass_ui.py", "verify_chrome.py", "verify_antialias.py",
    "verify_corner_symmetry.py", "verify_settings_rows.py", "verify_startup_animation.py",
    "verify_package.py", "benchmark_startup.py", "tools/prepare_publication.py",
    "tools/publish_github.py", "fixtures/FakeUninstaller.cs", "fixtures/InstalledFixture.cs",
    "fixtures/TrackingVerification.cs",
    "fixtures/InventoryVerification.cs", "fixtures/RecycleVerification.cs",
    "ui/AppearancePage.qml", "ui/BatchResidualPage.qml", "ui/CacheReviewPage.qml", "ui/ColorWheel.qml", "ui/ControlContour.qml",
    "ui/DarkTip.qml", "ui/DesktopCleanupPage.qml", "ui/FeatureSearch.qml", "ui/FeedbackPulse.qml", "ui/FilePickerDialog.qml",
    "ui/GlassButton.qml", "ui/GlassCheckBox.qml", "ui/GlassDialog.qml", "ui/GlassMenuItem.qml",
    "ui/GlassOverlay.qml", "ui/GlassPanel.qml", "ui/GlassPopup.qml", "ui/GlassSlider.qml",
    "ui/GlassSwitch.qml", "ui/GlassTabBar.qml", "ui/Glow.qml", "ui/HistoryPage.qml", "ui/InventoryViewMenu.qml",
    "ui/LineIcon.qml", "ui/LockReviewPage.qml", "ui/MaintenancePage.qml", "ui/MotionOffset.qml", "ui/MsiPage.qml",
    "ui/RescuePage.qml", "ui/ResidualPage.qml", "ui/RimLight.qml", "ui/ScanExclusionsPage.qml",
    "ui/SelectionFace.qml", "ui/SelectionMarker.qml", "ui/SelectionRail.qml", "ui/SelectionRow.qml",
    "ui/SettingsPage.qml", "ui/SettingsToggleRow.qml", "ui/SpaceAnalysisPage.qml", "ui/StartupPage.qml",
    "ui/StartupFilter.qml", "ui/StartupOrigins.qml", "ui/ShellCatalogPage.qml", "ui/UninstallQueuePage.qml",
    "windows_tools.py", "ui/WindowsToolsPage.qml",
    "diagnostic_report.py", "SystemSnapshot.cs", "ui/DiagnosticsDialog.qml",
    "inventory_cli.py", "inventory_listing.py", "test_inventory_cli.py", "ui/InventoryCliDialog.qml",
    "rescue_inputs.py", "ui/RescueDrop.qml",
    "vendor_guides.py", "ui/VendorGuides.qml",
    "source_catalog.py", "source_review.py", "test_source_review.py", "ui/SoftwareSources.qml",
    "package_source.py", "package_review.py", "test_package_review.py", "ui/PackageReview.qml",
    "entry_targets.py", "startup_entries.py", "entry_review.py", "test_entry_review.py", "ui/EntryReview.qml",
    "user_registry.py", "path_check.py", "desktop_entries.py", "test_desktop_entries.py",
    "path_review.py", "diagnostic_tools.py", "test_path_review.py", "ui/ConfigurationTools.qml", "ui/PathReviewPage.qml",
    "scan_explanation.py", "ui/ScanExplanation.qml",
    "cache_rules.py",
    "backup_catalog.py", "ui/BackupFilesPane.qml",
    "tracking_engine.py", "install_tracking.py", "test_install_tracking.py", "ui/InstallTrackingPage.qml",
    "install_observation.py", "test_install_observation.py",
    "TrackedReview.cs", "tracking_recovery.py", "test_tracking_recovery.py",
    "usage_observation.py", "test_usage_observation.py", "ui/UsageDialog.qml",
    "ServiceTasks.cs", "ui/ServiceTaskDetails.qml",
    "AdvancedEvidence.cs", "ui/AdvancedEvidencePage.qml",
    "BrokenReferences.cs", "test_broken_references.py",
    "QueueAssessment.cs",
    "ReleaseProof.cs", "ui/VerificationDialog.qml",
    "ExplorerMenu.cs", "explorer_integration.py", "test_explorer.py",
    "RegistryTransaction.cs",
    "DesktopHost.cs", "MachineActions.cs", "DesktopHost.manifest", "test_privileges.py",
    "SystemProtection.cs", "system_protection.py", "test_system_protection.py", "ui/SystemProtectionPane.qml",
    "SearchIndex.cs", "search_index.py", "test_search_index.py", "ui/SearchIndexPane.qml",
    "ProvisionedApps.cs", "system_review.py", "component_review.py", "test_component_review.py", "ui/SystemReviewPage.qml",
    "WindowsUpdates.cs", "update_review.py", "test_update_review.py",
    "SystemOptions.cs", "system_options.py", "system_cards.py", "test_system_options.py",
    "NetworkReview.cs", "network_review.py", "test_network_review.py", "ui/NetworkReviewPage.qml",
    "HostsReview.cs", "hosts_review.py", "test_hosts_review.py", "ui/HostsReviewPage.qml",
    "app_permissions.py", "test_app_permissions.py",
    "privacy_policy.py", "test_privacy_policy.py", "ui/PrivacyPolicyPage.qml",
    "repair_guides.py", "test_repair_guides.py", "ui/RepairGuidePage.qml",
    "pinned_paths.py", "portable_profile.py", "test_portable_profile.py", "ui/PortablePane.qml",
    "driver_packages.py", "driver_backups.py", "driver_review.py", "test_driver_review.py", "ui/DriverReviewBar.qml",
    "StorageMetadata.cs",
    "WindowsStorage.cs", "windows_storage.py", "test_windows_storage.py", "ui/WindowsStoragePane.qml",
    "PrivacyReview.cs", "privacy_review.py", "test_privacy_review.py", "ui/PrivacyReviewPane.qml",
    "scan_reminders.py", "test_scan_reminders.py", "ui/ReminderSettings.qml", "ui/ScanPlanPane.qml",
    "activity_engine.py", "folder_activity.py", "test_folder_activity.py", "ui/FolderActivityPage.qml",
    "model_service.py", "test_model_service.py",
    "tracking_logs.py", "tracking_browser.py", "test_tracking_logs.py", "ui/TrackingLogsPage.qml",
    *LICENSE_FILES,
)


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def require_release_verification(root, digest):
    report = json.loads((root / "package-verification.json").read_text(encoding="utf-8"))
    if (not isinstance(report, dict) or report.get("version") != VERSION or report.get("sha256") != digest
            or report.get("channel") != "release" or report.get("dirty") is not False
            or report.get("adminManifest")!="asInvoker" or report.get("uiManifest")!="asInvoker"
            or report.get("hostInputsMatch") is not True
            or report.get("payloadMatchesSource") is not True or report.get("layout") != "singlefile"):
        raise RuntimeError("Build the release with BuildQt.ps1 -ReleaseBuild and verify_package.py --release first")


def optional_signature(root, digest):
    """Never upload an unverified sidecar or allow it to supply its own trust anchor."""
    path = root / DETACHED
    if path.is_symlink() or path.is_junction():
        raise RuntimeError("Release signature must be a regular file")
    if not path.exists():
        return ""
    from updates import MAX_SIGNATURE, local_evidence
    manifest = (root / ASSETS[1]).read_bytes()
    if not path.is_file() or manifest!=f"{digest}  {ASSETS[0]}\n".encode("ascii"):
        raise RuntimeError("Unexpected release manifest or signature")
    with path.open("rb") as stream:
        signature = stream.read(MAX_SIGNATURE+1)
    if not 0<len(signature)<=MAX_SIGNATURE:
        raise RuntimeError("Unexpected release signature size")
    result = local_evidence(root/ASSETS[0],manifest,signature)
    if result["digest"]!=digest or result["signature"]!="verified":
        raise RuntimeError("Release signature is not verified with an approved project certificate")
    return hashlib.sha256(signature).hexdigest()


def prepare():
    for name in sorted(set(PUBLIC_FILES) - {"SHA256SUMS.txt", "ThirdPartyNotices.txt"}):
        if not (ROOT / name).is_file():
            raise FileNotFoundError(ROOT / name)

    digest = sha256(ROOT / ASSETS[0])
    require_release_verification(ROOT, digest)
    (ROOT / ASSETS[1]).write_bytes(f"{digest}  {ASSETS[0]}\n".encode("ascii"))

    notices = [(ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8").rstrip()]
    for name in LICENSE_FILES:
        path = ROOT / name
        separator = "=" * 72
        notices.append(f"{separator}\n{path.name}\n{separator}\n{path.read_text(encoding='utf-8-sig').rstrip()}")
    (ROOT / ASSETS[2]).write_bytes(("\n\n".join(notices) + "\n").encode("utf-8"))

    plan = dict(version=VERSION, repository=REPOSITORY, sha256=digest, publicFiles=sorted(PUBLIC_FILES),
                detachedSignature=optional_signature(ROOT,digest))
    (ROOT / "publication-plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return plan


if __name__ == "__main__":
    print(json.dumps(prepare(), ensure_ascii=False, indent=2))
