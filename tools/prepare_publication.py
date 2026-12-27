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
    "scan_explanation.py", "ui/ScanExplanation.qml",
    "cache_rules.py",
    "backup_catalog.py", "ui/BackupFilesPane.qml",
    "tracking_engine.py", "install_tracking.py", "test_install_tracking.py", "ui/InstallTrackingPage.qml",
    "install_observation.py", "test_install_observation.py",
    "TrackedReview.cs", "tracking_recovery.py", "test_tracking_recovery.py",
    "usage_observation.py", "test_usage_observation.py", "ui/UsageDialog.qml",
    "ServiceTasks.cs", "ui/ServiceTaskDetails.qml",
    "AdvancedEvidence.cs", "ui/AdvancedEvidencePage.qml",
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
            or report.get("payloadMatchesSource") is not True or report.get("layout") != "singlefile"):
        raise RuntimeError("Build the release with BuildQt.ps1 -ReleaseBuild and verify_package.py --release first")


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

    plan = dict(version=VERSION, repository=REPOSITORY, sha256=digest, publicFiles=sorted(PUBLIC_FILES))
    (ROOT / "publication-plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return plan


if __name__ == "__main__":
    print(json.dumps(prepare(), ensure_ascii=False, indent=2))
