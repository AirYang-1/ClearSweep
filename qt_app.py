"""Qt Quick desktop shell; all Windows mutations use the native checked engine."""
from __future__ import annotations

from time import perf_counter
PYTHON_STARTED = perf_counter()

from startup_feedback import report_stage, close_splash
import explorer_integration as explorer
LAUNCH_LOCATION = None
if __name__ == "__main__":
    import sys
    LAUNCH_LOCATION = explorer.take_launch(sys.argv)
    if sys.argv[1:] and sys.argv[1] in ("--list","--help","-h","--output","--category","--search","--sort"):
        close_splash()
        from inventory_cli import main as inventory_main
        sys.exit(inventory_main(sys.argv[1:]))

report_stage('components')
IMPORT_CHECKPOINTS={'feedbackReady':perf_counter()}

import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import traceback
import winreg
from collections import Counter
from datetime import date, timedelta
from threading import Event
from uuid import uuid4
from time import monotonic
IMPORT_CHECKPOINTS['stdlibReady']=perf_counter()

from PySide6.QtCore import QEventLoop, QLocale, QObject, Property, QRunnable, QStandardPaths, QThreadPool, QTimer, QUrl, QUrlQuery, Signal, Slot, Qt
IMPORT_CHECKPOINTS['qtCoreReady']=perf_counter()
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QGuiApplication
IMPORT_CHECKPOINTS['qtGuiReady']=perf_counter()
from PySide6.QtQml import QQmlApplicationEngine
IMPORT_CHECKPOINTS['qtQmlReady']=perf_counter()
import system_protection as protection
import search_index
import system_review
import diagnostic_tools
import component_review
import windows_storage
import privacy_review as privacy
import scan_reminders as reminders
import activity_engine as disk_events
import driver_backups
from driver_packages import inventory as driver_inventory
from driver_review import DriverReview
import folder_activity
from file_dialogs import FilePicker
import desktop_account
from lock_review import LOCK_JOBS, LockReview
from shell_catalog import ShellCatalog
from diagnostic_report import DiagnosticReport
from install_tracking import InstallTracking
from tracking_browser import LogLibrary
from usage_observation import UsageObservation
import windows_tools
from portable_profile import PortableProfile
import rescue_inputs
import vendor_guides
import source_review
from entry_review import EntryReview
import scan_explanation
import model_service
import cache_rules
import model_families
from backup_catalog import BackupCatalog
from cache_rules import CACHE_RULES
from scan_explanation import ask_local_model
from bridge_client import (invoke, lock_scan_rows, stop_scan_result, NATIVE_SCANS, ACTIVITY_ACTIONS,
                           SPACE_RECYCLES, REGISTRY_CHANGES, PERMANENT_ACTIONS, UnverifiedResult, removable_reference)
from configuration import PROGRESS as CONFIG_PROGRESS, transfer as transfer_config
from appearance import Appearance, history_keywords
from ui_strings import LABELS as UI_LABELS, maintenance_text, review_text, storage_text, verification_text
from app_meta import VERSION, running_build
from inventory_timeline import activity_date, display_date, observe_inventory
from inventory_listing import (APP_CATEGORY_NAMES, APP_CATEGORY_KEYS, ALL_APPS_CATEGORY, FAVORITES_CATEGORY,
                               VERSION_ASC, VERSION_DESC, STORE_SORTS, version_label, sorted_by_version,
                               listing_category, category_records, filter_records)
from operations import (BACKUP_ID, FILE_BACKUP_KIND, MSI_OPERATIONS, HiddenListings, InventoryView,
                        HISTORY_PAGE_SIZE, HistoryIndex, OperationJournal, StartupBackupIndex, TRACKED, has_recovery,
                        INVENTORY_CSV_COLUMNS, INVENTORY_HTML_COLUMNS, inventory_csv, inventory_csv_row, inventory_html_row,
                        html_table, msi_outcome, write_atomic)
from uninstall_queue import UninstallQueue, desktop_ready, matches_confirmation, registration_index, review_metadata
from batch_residual import (ACTION as BATCH_RESIDUAL_ACTION, BatchResidualReview, marked_rows,
                            remaining_rows, scan_batch, selected_roots)
from updates import Updates, verification_report
from space_analysis import SpaceAnalysis, linked, scan_space, size_text
from store_apps import store_inventory, uninstall_store
IMPORTS_READY = perf_counter()

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
ENGINE = BASE / "ClearSweep.Engine.exe"
# Personal observations never become a CLI category or part of a configuration export.
USAGE_CATEGORY = len(APP_CATEGORY_KEYS)
GUI_CATEGORIES = (*APP_CATEGORY_KEYS, "low")
GUI_LABELS = {**APP_CATEGORY_NAMES, "low":"低频使用"}


def product_url(value):
    url = QUrl((value or "").strip(), QUrl.StrictMode)
    return url if url.isValid() and url.scheme() in ("https", "http") and url.host() and not url.userInfo() else QUrl()


def registry_location(app):
    roots = {"LocalMachine": "HKEY_LOCAL_MACHINE", "CurrentUser": "HKEY_CURRENT_USER"}
    root = roots.get(app.get("hive"))
    key = app.get("key", "")
    if not root or not key.casefold().startswith("software\\microsoft\\windows\\currentversion\\uninstall\\"):
        return ""
    if root == "HKEY_LOCAL_MACHINE" and app.get("view") == "Registry32":
        key = "SOFTWARE\\WOW6432Node" + key[len("SOFTWARE"):]
    return root + "\\" + key


def native(action: str, **payload):
    if action==system_review.READ:
        return system_review.collect(**payload)
    if action==system_review.EXTRA:
        return system_review.extra(**payload)
    if action in CONFIG_PROGRESS:
        return transfer_config(action, **payload)
    if action == 'store': return store_inventory()
    if action == 'uninstall-store': return uninstall_store(**payload)
    if action == "inventory":
        if {"--probe-privileges","--exit-after-startup","--startup-report"} <= set(sys.argv[1:]):
            # Keep packaged permission probes out of the native user's icon cache and install history.
            return invoke("inventory-readonly")
        result = invoke(action, **payload)
        # Only an explicitly complete native inventory can establish an absence.
        return observe_inventory(result) if result.get("warnings") == [] else result
    if action == "app-size":
        scope = invoke("app-size-scope", **payload)
        rules = invoke("exclusions", directory=scope["path"])
        result = scan_space(scope["path"], Event(), lambda _: None, excluded_paths=rules["paths"],
                            resolved_scope=rules["scope"])
        return {**scope, "total": result["total"], "skipped": result["skipped"],
                "excluded": result["excluded"], "reason": result["reason"]}
    if action == "drivers": return driver_inventory()
    if action == "verify-download": return verification_report(**payload)
    if action == "ask-local-model": return ask_local_model(**payload)
    return invoke(action,**payload)


def size_label(mb: float) -> str:
    return f"{mb / 1024:.2f} GB" if mb >= 1024 else f"{mb:.1f} MB"


def review_size(size):
    if size < 1024:
        return f"{size} B"
    return f"{size / 1024:.1f} KB" if size < 1048576 else size_label(size / 1048576)


def linked_folder_lines(root, show_paths, tr):
    linked = {os.path.normcase(os.path.normpath(link["path"])) for link in root["links"]}
    if show_paths:
        for path in root["included"]:
            if os.path.normcase(os.path.normpath(path)) not in linked:
                yield "  " + tr("随父目录处理") + " · " + path
    if root["links"]:
        yield tr("共享路径")
        for link in root["links"]:
            yield "  " + link["app"] + " · " + tr(link["relation"]) + (" · " + link["path"] if show_paths else "")


def review_details(record, show_paths, tr):
    action = record.get("action")
    if action in ACTIVITY_ACTIONS:
        lines = []
        if action in SPACE_RECYCLES:
            done = {os.path.normcase(item["path"]) for item in record["items"] if item["kind"] == "回收站"}
            lines.append(tr("已确认回收 {done} / {total} 项").format(done=len(done), total=len(record["requested"])))
            if action == "cache-recycle":
                lines.append(cache_rules.summary(record.get("cacheRuleSet"),tr))
            if show_paths:
                lines.extend(tr("无回收回执") + " · " + path for path in record["requested"]
                             if os.path.normcase(path) not in done)
                lines.extend(tr("保留副本") + " · " + path for path in record.get("retained", []))
        elif action in REGISTRY_CHANGES and record["state"] == "部分完成":
            lines.append(tr("备份已保留，请核对原登记。"))
        elif action in PERMANENT_ACTIONS:
            lines.append(tr("此操作无法从恢复中心撤销。"))
            if action == "recycle-bin-empty":
                lines.append(tr("清空前确认 {count} 项").format(count=record.get("confirmedCount", 0)))
        if show_paths and record.get("account"):
            lines.append(tr("操作账户") + " · " + record["account"])
        return "\n".join(lines)
    scope = record.get("reviewScope", [])
    if not scope:
        return ""
    size = review_size(sum(root["bytes"] for root in scope))
    lines = [tr("{count} 个目录 · 约 {size}").format(count=len(scope), size=size)]
    if record.get("initiator"):
        lines.append(tr("发起软件") + " · " + record["initiator"])
    for index, root in enumerate(scope, 1):
        done = any(item["kind"] == "回收站" and os.path.normcase(item["path"]) == os.path.normcase(root["path"])
                   for item in record["items"])
        state = "已回收" if done else "待核对" if record["state"] == "待核对" else "无回收回执"
        name = root["path"] if show_paths else tr("目录") + " " + str(index)
        lines.append(" · ".join((tr(state), review_size(root["bytes"]), name)))
        lines.extend(linked_folder_lines(root, show_paths, tr))
    return "\n".join(lines)


class Signals(QObject):
    done = Signal(str, object, str)
    progress = Signal(str, int)
    snapshot = Signal(object)


REVIEW_SCANS = NATIVE_SCANS | {"drivers",driver_backups.VERIFY,BATCH_RESIDUAL_ACTION,reminders.ACTION} | disk_events.ACTIONS
UNINSTALL_JOBS = MSI_OPERATIONS | {"uninstall", "uninstall-store"}
# Configuration transfers create their own receipts under the settings lock.
CONFIG_WRITES = ("import-config","undo-config")
EXTRA_WRITES = {"import-config": "应用所列变更", "undo-config":"撤回所选配置", "export-config": "导出配置…",
                "change-exclusion": "排除规则", "export-driver": "备份驱动…"}


class Job(QRunnable):
    def __init__(self, action, payload, account=None):
        super().__init__()
        self.action, self.payload = action, payload
        self.account = account
        self.signals = Signals()
        self.stop = Event() if action in REVIEW_SCANS or action in ("backup-registry-group", "history-index", "recovery-status", "backup-catalog") else None
        self.scope = None

    @Slot()
    def run(self):
        token = desktop_account.job_account.set(self.account)
        try:
            self._execute()
        finally:
            desktop_account.job_account.reset(token)

    def _execute(self):
        try:
            sid = desktop_account.require_account()
            if self.action == "history-index":
                records, skipped = self.journal.list_entries(self.stop)
                result = HistoryIndex(records), skipped
            elif self.action == "backup-catalog":
                result = BackupCatalog.scan(self.catalog_root, sid, self.catalog_records, self.stop)
            elif self.action in NATIVE_SCANS or self.action == "recovery-status":
                result = invoke(self.action, scan_stop=self.stop, scan_progress=self.signals.progress.emit, **self.payload)
            elif self.action == BATCH_RESIDUAL_ACTION:
                result = scan_batch(self.payload["targets"], self.stop, invoke, self.signals.progress.emit)
            elif self.action==reminders.ACTION:
                result=reminders.collect(self.payload["scopes"],self.payload["sid"],self.stop,invoke,self.signals.progress.emit)
            elif self.action in disk_events.ACTIONS:
                result=folder_activity.run(self.action,self.payload["request"],sid,self.stop,invoke,self.signals.snapshot.emit)
            elif self.action==model_service.ACTION:
                result=model_service.ask(self.payload["ticket"])
            elif self.action == "drivers":
                result = driver_inventory(self.stop, self.signals.progress.emit)
            elif self.action in driver_backups.ACTIONS:
                result=driver_backups.run(self.action,self.payload["ticket"],sid,self.stop,
                                          self.signals.progress.emit if self.stop else None)
            elif self.action == "backup-registry-group":
                result = self.journal.backup_registrations(
                    self.record, self.payload["anchor"], self.payload["registrations"],
                    native, self.stop, self.signals.progress.emit)
            else:
                result = native(self.action, **self.payload)
            self.signals.done.emit(self.action, result, "")
        except Exception as error:
            if self.action==model_service.ACTION:
                reason=str(error)
                self.signals.done.emit(self.action,None,reason if reason in model_service.ERRORS else model_service.INVALID)
                return
            uncertain = self.action in ACTIVITY_ACTIONS | UNINSTALL_JOBS | explorer.WRITES | {"remove-registry"} and isinstance(error, UnverifiedResult)
            if self.action==protection.CREATE:
                uncertain=True
            self.signals.done.emit(self.action, {"unverified": True} if uncertain else None, str(error))


class Backend(QObject):
    changed = Signal()
    recoveryStatusesChanged = Signal()
    backupFilesChanged = Signal()
    confirmation = Signal(str, str)
    operationFailed = Signal(str, str)
    loaded = Signal()
    appsChanged = Signal()
    startupsChanged = Signal()
    startupBackupViewChanged = Signal()
    originsChanged = Signal()
    advancedChanged = Signal()
    configReviewChanged = Signal()
    verificationReady = Signal()
    rescueInputChanged = Signal(str)
    residualsChanged = Signal()
    historyRowsChanged = Signal()
    information = Signal(str, str)
    registryBackupSucceeded = Signal()
    maintenanceDetailRequested = Signal(str, str, bool, bool)
    maintenanceOwnerSearch = Signal(str)
    keywordDirectoryChosen = Signal(str)
    keywordRefreshRequested = Signal()
    pathRefreshRequested = Signal()
    explanation = Signal("QVariantMap")
    assistantReply = Signal(str, bool)
    cachesChanged = Signal()
    storageFocusRequested = Signal(str)
    privacyChanged = Signal()
    cacheSectionChanged = Signal()
    exclusionAdded = Signal()

    @Property(str, constant=True)
    def appVersion(self): return VERSION

    @Property(str, constant=True)
    def buildChannel(self):
        return {"source": "源码运行", "development": "开发版", "release": "正式构建"}.get(
            self._build["channel"], "渠道未知")

    @Property(str, constant=True)
    def buildRevision(self):
        return self._build["revision"][:10] + ("+" if self._build["dirty"] else "")

    @Property(str, constant=True)
    def settingsDataDirectory(self):
        return str(self._journal.root.parent)

    @Property(str, constant=True)
    def accountLabel(self):
        return self._session.process_name or self._session.process

    @Property(bool, notify=changed)
    def accountVerified(self):
        return self._account_verified

    @Property("QVariantMap", notify=changed)
    def accountCheck(self):
        state = self._check_state
        return dict(state=state, message=desktop_account.CHECK_MESSAGES.get(state, ""),
                    canTest=(state == "hosted" and self._account_verified and self.machineActionsAvailable))

    @Slot()
    def resetAccountCheck(self):
        self._check_request = self._check_state = ""
        if self._pending and self._pending[0] == desktop_account.CONSENT:
            self._pending = None
        self.changed.emit()

    @Slot()
    def checkAccount(self):
        if self._page == 3 and not self._pending:
            self._submit(desktop_account.CHECK, request=uuid4().hex)

    @Slot()
    def testAccountConsent(self):
        if self._page != 3 or self._pending or self._busy or not self.accountCheck["canTest"]:
            return
        self._confirm(desktop_account.CONSENT, self.ui_text("测试管理员授权"),
                      self.ui_text("仅请求一次 Windows 授权，核对管理员进程是否仍属于当前桌面账户。不会修改系统设置，也不会保留权限。若要求输入其他账户，请取消。"),
                      request=uuid4().hex)

    @Property(bool, constant=True)
    def elevatedSession(self):
        from ctypes import windll
        return bool(windll.shell32.IsUserAnAdmin())

    @Property(bool, constant=True)
    def machineActionsAvailable(self):
        return self.menuSupported and not self.elevatedSession

    @Property(bool, notify=startupsChanged)
    def startupIncomplete(self):
        return self._startup_incomplete

    def __init__(self, session=None):
        super().__init__()
        self._session = session or desktop_account.probe(labels=True)
        if not self._session.verified:
            raise PermissionError(desktop_account.BLOCKED)
        self._account_verified = True
        self._check_request = self._check_state = ""
        self._inventory_complete = False
        self._build = running_build()
        self._updates = Updates(self, channel=self._build["channel"])
        # Translate the prompt template before inserting external names, paths or commands.
        self.ui_text = str
        self._picker = FilePicker(self)
        self._space = SpaceAnalysis(self, picker=self._picker)
        self._all, self._filtered, self._startup, self._residuals, self._store = [], [], [], [], []
        self._inventory_incomplete = False
        self._usage_hidden_ready = True
        self._registry_anchor = None
        self._category = 0
        self._store_loaded = False
        self._store_account_verified = False
        self._startup_loaded = False
        self._startup_incomplete = False
        self._selected = {}
        self._rescue = {}
        self._rescue_path = ""
        self._rescue_feedback = ""
        self._rescue_selected = ""
        self._launch_path = ""
        self._explorer = {}
        self._explorer_status = ""
        self._msi_open = False
        self._msi_back_page = 6
        self._msi_target = {}
        self._msi_result = {}
        self._app_measurements = {}
        self._journal = OperationJournal()
        self._plan=reminders.ScanPlan(self,self._journal.root.parent/"ScanReminder.json")
        self._plan_return=0
        self._folder_activity=folder_activity.FolderActivity(self)
        self._lock_review = LockReview(self)
        self._lock_open = False
        self._lock_back_page = 5
        self._lock_error = {}
        self._hidden_listings = HiddenListings(self._journal.root.parent / "HiddenListings.json")
        self._inventory_view = InventoryView(self._journal.root.parent / "InventoryView.json")
        try:
            self._inventory_view.load()
        except (OSError, ValueError):
            pass
        self._uninstall_queue = UninstallQueue(self)
        self._batch_residuals = BatchResidualReview(self)
        self._queue_view = ""
        self._history, self._selected_history = [], ""
        self._history_index = HistoryIndex(self._history)
        self._history_filtered = None
        self._history_page = 1
        self._history_job = None
        self._history_query = ""
        self._catalog_open = False
        self._protection = {}
        self._protection_approval = None
        self._index_report = {}
        self._index_approval = None
        self._catalog_job = self._catalog = None
        self._catalog_error = False
        self._catalog_view = ("", False, 1)
        self._recovery_only = False
        self._history_warning = ""
        self._history_write_warning = ""
        self._history_app = {}
        self._config_history = False
        self._recovery_group = ""
        self._recovery_request = None
        self._recovery_job = None
        self._recovery_statuses = {}
        self._cleanup_group = ""
        self._batch_identity = ""
        self._target = {}
        self._advanced = None
        self._cleanup_from_rescue = False
        self._scan_revision = 0
        self._startup_index = -1
        self._startup_backups = False
        self._startup_batch = uuid4().hex
        self._backup_index = StartupBackupIndex()
        self._backup_view = self._backup_index.view()
        self._origins_view = False
        self._services_view = False
        self._origins = None
        self._startup_recovery_record = None
        self._query = ""
        self._sort = 0
        self._page = 0
        self._busy = False
        self._verification_status = ""
        self._verification_report = {}
        self._status = "准备读取应用…"
        self._startup_timings = {}
        self._diagnostics = DiagnosticReport(self)
        self._tracking = InstallTracking(self)
        self._tracking_logs = LogLibrary(self)
        self._startup_inventory_result = None
        self._pending = None
        self._exclusion_rules = None
        self._exclusion_status = ""
        self._exclusion_transfer_status = ""
        self._config_status = ""
        self._config_review = {}
        self._jobs = []
        self._scan_job = None
        self._registry_backup_count = 0
        self._residual_interruption = ""
        self._uninstall_target = {}
        self._post_uninstall_stage = None
        self._residuals_scanned = False
        self._residual_preview_partial = False
        self._maintenance_view = False
        self._maintenance_rows = []
        self._maintenance_message = ""
        self._maintenance_mode = 0
        self._driver_review=DriverReview(self)
        self._shell_catalog = ShellCatalog(self)
        self._windows_tools = windows_tools.WindowsTools(self, self._journal.root.parent / "WindowsTools.json")
        self._last_maintenance_mode = {1: 0, 7: 4}
        self._keyword_request = {}
        self._maintenance_notice = ""
        self._maintenance_diagnostics = False
        self._maintenance_detail = {}
        self._maintenance_detail_text = ""
        self._explanation_context = None
        self._assistant_request = None
        self._service=model_service.Profile(self._journal.root.parent/"AssistantService.dat")
        self._service_approval=None
        self._maintenance_detail_row = None
        self._space_section = 0
        self._privacy_source="edge"
        self._privacy_category="cache"
        self._privacy_report={}
        self._privacy_message=""
        self._privacy_request=None
        self._storage_focus = ""
        self._clear_cache_results()
        self._cache_roots = {}
        self._cache_rules = {section: {key for key, _, _ in rules} for section, rules in CACHE_RULES.items()}
        self._downloads_age = 30
        self._recycle_bins = []
        self._recycle_account = ""
        self._bin_status = ""
        self._clipboard_status = ""
        self._usage = UsageObservation(self,self._journal.root.parent/"Usage.json",self._session.process)
        self._usage.filterChanged.connect(self._usage_changed)
        self._system_review=system_review.SystemReview(self)
        self._portable=PortableProfile(self)
        self._sources=source_review.SourceReview(self)
        self._entry_review=EntryReview(self)
        self._configuration=diagnostic_tools.ConfigurationTools(self)

    @Property(QObject,constant=True)
    def configuration(self):
        return self._configuration

    @Property(QObject,constant=True)
    def entryReview(self):
        return self._entry_review

    @Property(QObject,constant=True)
    def sources(self):
        return self._sources

    @Slot(str)
    def openSources(self,mode):
        if (mode in ("library","setup","opener") and not self._busy and not self._pending
                and not self._picker.active and not self._uninstall_queue.running):
            self.navigate(source_review.PAGE)
            self._sources.show(mode)

    @Property(QObject,constant=True)
    def portableProfile(self):
        return self._portable

    @Property(QObject,constant=True)
    def systemReview(self):
        return self._system_review

    @Property(QObject,constant=True)
    def usage(self):
        return self._usage

    @Property(int,constant=True)
    def usageCategory(self):
        return USAGE_CATEGORY

    def _usage_changed(self):
        if self._category==USAGE_CATEGORY:
            self._filter()
        else:
            self.changed.emit()

    def _usage_inventory(self):
        self._usage.inventory(self._all,self._hidden_listings,self._usage_hidden_ready and not self._inventory_incomplete)

    @Property(int, notify=cachesChanged)
    def spaceSection(self):
        return self._space_section

    @Property(QObject, constant=True)
    def shellCatalog(self):
        return self._shell_catalog

    @Property(QObject, constant=True)
    def windowsTools(self):
        return self._windows_tools

    @Property(QObject, constant=True)
    def diagnostics(self):
        return self._diagnostics

    @Property(QObject, constant=True)
    def tracking(self):
        return self._tracking

    @Property(QObject, constant=True)
    def trackingLogs(self):
        return self._tracking_logs

    @Property(QObject, constant=True)
    def uninstallQueue(self):
        return self._uninstall_queue

    @Property(QObject, constant=True)
    def batchResiduals(self):
        return self._batch_residuals

    @Property(bool, notify=changed)
    def queuePage(self):
        return self._page == 0 and bool(self._queue_view)

    @Property(bool, notify=changed)
    def batchResidualPage(self):
        return self._page == 0 and self._queue_view == "residuals"

    @Property(bool, notify=changed)
    def fromBatchReview(self):
        return self._page == 1 and not self._maintenance_view and bool(self._batch_identity) and self._uninstall_queue.reviewableCount > 0

    @Slot()
    def openUninstallQueue(self):
        self._uninstall_queue.open()
        self._navigate(0, queue_view="queue")

    @Slot()
    def openBatchResiduals(self):
        if not self._busy and not self._uninstall_queue.running and self._uninstall_queue.reviewableCount:
            self._navigate(0, queue_view="residuals")

    @Slot(int)
    def setSpaceSection(self, section):
        if self._busy or self._pending or section == self._space_section or not 0 <= section <= 12:
            return
        if self._space_section==10:
            self._forget_privacy()
        if self._space_section==12:
            self._folder_activity.forget()
        if section==11:
            self._plan.ensure()
            self._plan.tick()
        if section in (11,12) and self._space_section not in (11,12):
            self._plan_return=self._space_section
        self._space_section = section
        self._storage_focus = ""
        self._clear_cache_results()
        self.cacheSectionChanged.emit()
        self.cachesChanged.emit()
        if self._page == 4:
            self._status = self._context_status()
            self.changed.emit()

    def _cache_section(self):
        return {2:"system",3:"models",5:"installers",6:"organize",7:"duplicates",8:"downloads",9:"managed",
                10:"privacy",11:"report",12:"activity"}.get(self._space_section,"apps")

    @Property(QObject,constant=True)
    def folderActivity(self):
        return self._folder_activity

    @Property(QObject,constant=True)
    def scanPlan(self):
        return self._plan

    @Slot(bool)
    def showScanPlan(self,opened):
        if self._busy or self._pending or self._picker.active or self._uninstall_queue.running:
            return
        if self._page!=4 and opened:
            self.navigate(4)
        if self._page==4:
            self.setSpaceSection(11 if opened else self._plan_return)

    def _forget_privacy(self):
        if self._pending and self._pending[0]==privacy.ACTION:
            self._pending=None
        if self._scan_job and self._scan_job.action==privacy.ACTION:
            self._scan_job.stop.set()
        self._privacy_request=None
        self._privacy_report={}
        self._privacy_message=""
        self.privacyChanged.emit()

    @Property("QVariantMap",notify=privacyChanged)
    def privacyReview(self):
        return privacy.describe(self._privacy_source,self._privacy_category,self._privacy_report,
                                self._privacy_message,size_text)

    @Slot(str,str)
    def showPrivacy(self,source,category):
        if self._busy or self._pending or source not in privacy.SOURCES or category not in privacy.categories(source):
            return
        if self._page!=4:
            self.navigate(4)
        if self._page!=4:
            return
        self.setSpaceSection(10)
        if (source,category)!=(self._privacy_source,self._privacy_category):
            self._privacy_source,self._privacy_category=source,category
            self._forget_privacy()
            self._status=self._context_status()
            self.changed.emit()

    @Slot(int)
    def selectPrivacySource(self,index):
        if self._page==4 and self._space_section==10 and 0<=index<len(privacy.SOURCES):
            source=list(privacy.SOURCES)[index]
            choices=privacy.categories(source)
            self.showPrivacy(source,self._privacy_category if self._privacy_category in choices else choices[0])

    @Slot()
    def openPrivacyGuide(self):
        if (self._page==4 and self._space_section==10 and not self._busy and not self._pending
                and self._privacy_source in privacy.GUIDES):
            self._open_product_website(privacy.GUIDES[self._privacy_source])

    @Slot(int)
    def reviewBrowserCache(self,index):
        if (self._page==4 and self._space_section==1 and 0<=index<len(self._caches)
                and self._caches[index].get("rule")=="browser"):
            source=self._caches[index].get("app","").partition(" · ")[0].lower()
            if source in privacy.BROWSERS:
                self.showPrivacy(source,"cache")

    @Slot()
    def reviewPrivacy(self):
        if (self._busy or self._pending or self._page!=4 or self._space_section!=10
                or self._privacy_category=="signin" or self._uninstall_queue.running):
            return
        overview=self.privacyReview
        tr=self.ui_text
        details=[overview["sourceName"]+" · "+tr(overview["title"]),tr(overview["scope"])]
        if overview["profileHint"]:
            details.append(tr(overview["profileHint"]))
        details.append(tr(privacy.NOTICE))
        self._confirm(privacy.ACTION,tr("只统计这个类别？"),"\n\n".join(details),
                      source=self._privacy_source,category=self._privacy_category,request=uuid4().hex)

    @Slot()
    def openRecentSettings(self):
        if (self._page!=4 or self._space_section!=10 or self._privacy_source!="windows"
                or self._busy or self._pending or not self._account_ok("recent-settings",{})):
            return
        try:
            os.startfile("ms-settings:personalization-start")
        except OSError as error:
            self.operationFailed.emit(self.ui_text("无法打开 Windows 维护入口"),str(error))

    @Property("QVariantMap",notify=cachesChanged)
    def windowsStorage(self):
        if self._space_section!=9:
            return {}
        return windows_storage.catalog(self._caches,self._caches_scanned,self._storage_focus,size_text)

    @Slot(str)
    def showWindowsStorage(self,kind):
        if self._busy or self._pending or (kind and kind not in windows_storage.SCOPES):
            return
        # A row opened from Temporary files carries only its read-only numbers.
        rows=[r for r in self._caches if r.get("managed")] if self._space_section==2 else []
        if self._page!=4:
            self.navigate(4)
        self.setSpaceSection(9)
        self._storage_focus=kind
        if rows and kind and any(r["managed"]["kind"]==kind for r in rows):
            self._caches=rows
            self._caches_scanned=True
            self._cache_interruption="已带入临时文件页的只读结果。扫描可核对全部类别。"
        self.cachesChanged.emit()
        self.storageFocusRequested.emit(kind)

    @Slot(str,bool)
    def openStorageTool(self,kind,cleanup):
        if (self._page!=4 or self._space_section!=9 or self._busy or self._pending
                or kind not in windows_storage.SCOPES or not self._account_ok("storage-tools",{})):
            return
        try:
            windows_tools.open_storage_tool("cleanup" if cleanup else windows_storage.SCOPES[kind].tool)
        except OSError as error:
            self.operationFailed.emit(self.ui_text("无法打开 Windows 维护入口"),str(error))

    @Property(str, notify=cachesChanged)
    def installerDirectory(self):
        return self._cache_roots.get("installers") or QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)

    @Property(str, notify=cachesChanged)
    def organizerDirectory(self):
        return self._cache_roots.get("organize", "")

    @Property(str, notify=cachesChanged)
    def duplicateDirectory(self):
        return self._cache_roots.get("duplicates") or self.organizerDirectory

    @Property(str, notify=cachesChanged)
    def downloadDirectory(self):
        return self._cache_roots.get("downloads") or QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)

    @Property(int, notify=cachesChanged)
    def downloadAge(self):
        return self._downloads_age

    @Slot(int)
    def setDownloadAge(self, days):
        if not self._busy and self._cache_section() == "downloads" and days in (7, 30, 90) and days != self._downloads_age:
            self._downloads_age = days
            if self._caches_scanned:
                self.scanCaches()
            else:
                self.cachesChanged.emit()

    @Property("QVariantList", notify=changed)
    def recycleBinRows(self):
        return [dict(root=row["root"][:2], count=row["count"],
                     size=size_text(row["bytes"]) if row["readable"] else "",
                     detail=row["detail"], canEmpty=row["readable"] and bool(row["volume"]) and row["count"] > 0)
                for row in self._recycle_bins]

    @Property(str, notify=changed)
    def recycleBinStatus(self):
        return self._bin_status

    @Property(str, notify=changed)
    def clipboardCleanupStatus(self):
        return self._clipboard_status

    @Slot()
    def refreshRecycleBins(self):
        self._submit("recycle-bin-summary")

    @Slot(str)
    def confirmEmptyRecycleBin(self, drive):
        row = next((item for item in self._recycle_bins if item["root"][:2] == drive), None)
        if not row or not row["readable"] or not row["volume"] or row["count"] <= 0:
            return
        summary = self.ui_text("当前 Windows 账户在 {drive} 的回收站中有 {count} 项，占用 {size}。").format(
            drive=drive, count=f"{row['count']:,}", size=size_text(row["bytes"]))
        warning = self.ui_text("清空后，这些文件无法从回收站还原。需要保留的文件，请先打开回收站还原。")
        self._confirm("recycle-bin-empty", self.ui_text("永久清空 {drive} 的回收站？").format(drive=drive),
                      summary + "\n\n" + warning,
                      account=self._recycle_account, root=row["root"], volume=row["volume"],
                      count=row["count"], bytes=row["bytes"])

    @Slot()
    def inspectClipboardForClear(self):
        self._submit("clipboard-inspect")

    @Property("QVariantList", notify=cachesChanged)
    def caches(self):
        return self._caches

    @Property("QVariantList", notify=cacheSectionChanged)
    def cacheRuleCatalog(self):
        return [dict(key=key, label=label, description=description)
                for key, label, description in CACHE_RULES.get(self._cache_section(), ())]

    @Property("QStringList", notify=cachesChanged)
    def cacheRuleSelection(self):
        return sorted(self._cache_rules.get(self._cache_section(), ()))

    @Property(str, notify=cachesChanged)
    def cacheRuleVersion(self):
        return self._cache_applied.get("version","")

    def _current_cache_rules(self):
        section = self._cache_section()
        return (self._caches_scanned and not self._cache_locked
                and self._cache_path == self._cache_roots.get(section,"")
                and cache_rules.matches(self._cache_applied,section,self.cacheRuleSelection))

    def _reject_cache_scope(self):
        self._clear_cache_results()
        self._status = cache_rules.MISMATCH
        self.cachesChanged.emit()
        self.changed.emit()
        self.information.emit(self.ui_text("清理规则"), self.ui_text(cache_rules.MISMATCH))

    @Property(str, notify=cachesChanged)
    def socialDirectory(self):
        return self._cache_roots.get("apps", "")

    @Slot()
    def clearSocialDirectory(self):
        if not self._busy and not self._pending and self._cache_section() == "apps" and self.socialDirectory:
            self._cache_roots.pop("apps")
            self.scanCaches()

    def _clear_cache_results(self):
        self._cache_applied = {}
        self._cache_path = ""
        self._cache_locked = False
        self._caches = []
        self._caches_scanned = False
        self._cache_interruption = ""
        self._cache_coverage = []
        self._cache_stats = {}

    def _summarize_cache(self, gaps, cancelled):
        self._cache_coverage = list(gaps)
        groups = {key: [] for key in self.cacheRuleSelection}
        partial = {gap["rule"] for gap in gaps}
        for row in self._caches:
            key = row.get("rule", "")
            if key in groups:
                groups[key].append(row)
            row["measured"] = row.get("measured", row.get("size") not in (None, "", "—"))
            if row["measured"]:
                row["size"] = size_text(row["bytes"])
                if (row.get("managed") or {}).get("state") in ("partial","cancelled"):
                    partial.add(key)
                    self._cache_coverage.append(dict(rule=key,app=row["app"],path=row["path"],
                        reason=row["reason"],limit=0,canBrowse=False))
            else:
                row.update(selected=False, canClean=False, size="—")
                self._cache_coverage.append(dict(rule=key, app=row.get("app", ""), path=row.get("path", ""),
                    reason=row.get("reason", "未统计"), limit=0, canBrowse=False))
        groups["total"] = self._caches
        self._cache_stats = {}
        models = self._cache_section() == "models"

        def contribution(row):
            if models and row.get("modelInfo"):
                return row["modelInfo"]["counted"]
            return row["bytes"]

        for key, items in groups.items():
            measured = [row for row in items if row["measured"]]
            self._cache_stats[key] = dict(
                count=len(items), unmeasured=len(items)-len(measured),
                measured=size_text(sum(contribution(row) for row in measured)) if measured else "—",
                eligible=size_text(sum(row["bytes"] for row in measured if row["canClean"]))
                    if measured and not cancelled else "—",
                partial=cancelled or len(items)!=len(measured) or (bool(partial) if key=="total" else key in partial) or
                    any((row.get("modelInfo") or {}).get("incomplete",False) for row in measured))

    @Slot(int,str,result="QVariantMap")
    def modelFamily(self,index,path):
        if not self._busy and self._cache_section()=="models" and 0<=index<len(self._caches):
            row=self._caches[index]
            if row.get("modelInfo") and row.get("path")==path:
                return model_families.detail(row,size_text)
        return {}

    @Property("QVariantMap", notify=cachesChanged)
    def cacheRuleStats(self):
        return self._cache_stats

    @Property("QVariantList", notify=cachesChanged)
    def cacheCoverage(self):
        return self._cache_coverage

    @Slot(int)
    def inspectCacheCoverage(self, index):
        if (self._busy or self._pending or self._space.busy or not self._caches_scanned
                or not 0 <= index < len(self._cache_coverage)):
            return
        gap = self._cache_coverage[index]
        if gap.get("canBrowse") and gap.get("limit") and gap.get("path"):
            self.setSpaceSection(0)
            self._space.scan(gap["path"])

    @Slot(str, bool)
    def setCacheRule(self, key, enabled):
        section = self._cache_section()
        if self._busy or self._pending or key not in {key for key, _, _ in CACHE_RULES.get(section, ())}:
            return
        chosen = self._cache_rules[section]
        if enabled == (key in chosen):
            return
        if enabled:
            chosen.add(key)
        else:
            chosen.remove(key)
        self._clear_cache_results()
        self._status = "清理规则已更新，点击扫描查看结果。" if chosen else "请至少启用一项清理规则。"
        self.cachesChanged.emit()
        self.changed.emit()

    @Property(bool, notify=cachesChanged)
    def cachesScanned(self):
        return self._caches_scanned

    @Property(int, notify=cachesChanged)
    def cacheCount(self):
        return sum(row["selected"] for row in self._caches)

    @Property(str, notify=cachesChanged)
    def cacheSize(self):
        total = sum(row["bytes"] for row in self._caches if row["selected"])
        return size_text(total)

    @Slot()
    def scanCaches(self):
        if not self._busy and not self._pending:
            section = self._cache_section()
            if section=="privacy":
                self.reviewPrivacy()
                return
            if section=="report":
                self._plan.preview()
                return
            if section=="activity":
                self._folder_activity.preview()
                return
            if section in self._cache_rules and not self._cache_rules[section]:
                return
            custom = {"installers": self.installerDirectory, "duplicates": self.duplicateDirectory,
                      "downloads": self.downloadDirectory}.get(section, self._cache_roots.get(section, ""))
            if section in ("installers", "organize", "duplicates", "downloads") and (not custom or not Path(custom).is_dir()):
                self.chooseCacheRoot()
                return
            self._clear_cache_results()
            self.cachesChanged.emit()
            parameters = {"age": self._downloads_age} if section == "downloads" else {}
            if section in self._cache_rules:
                parameters["rules"] = self.cacheRuleSelection
            self._submit("cache-scan", section=section, custom=custom, **parameters)

    @Slot()
    def chooseCacheRoot(self):
        section=self._cache_section()
        if self._busy or section not in ("apps", "models", "installers", "organize", "duplicates", "downloads"):
            return
        if section == "apps" and "social" not in self._cache_rules[section]:
            return
        if section in ("installers", "organize", "duplicates", "downloads"):
            def selected(folder):
                self._cache_roots[section] = folder
                self.scanCaches()
            title, directory = {"installers": ("选择保存安装包的目录", self.installerDirectory),
                                "organize": ("选择要整理的目录", self.organizerDirectory),
                                "duplicates": ("选择要查重的目录", self.duplicateDirectory),
                                "downloads": ("选择要审阅的下载目录", self.downloadDirectory)}[section]
            self._picker.request("folder", title, selected, folder=directory)
            return
        valid=("models",) if section=="models" else ("xwechat_files","wechat files","tencent files")
        def selected(folder):
            if Path(folder).name.casefold() not in valid:
                self.information.emit(self.ui_text("目录名称不匹配"),
                                      self.ui_text("请选择以下目录之一：{folders}").format(folders="、".join(valid)))
                return
            self._cache_roots[section]=folder
            self.scanCaches()
        self._picker.request("folder","选择 ComfyUI 的 models 目录" if section=="models" else "选择微信或 QQ 的数据根目录",
                             selected,folder=self._cache_roots.get(section,""))

    @Slot(int, bool)
    def toggleCache(self, index, checked):
        if (not self._busy and not self._pending and self._space_section!=9 and 0 <= index < len(self._caches)
                and self._caches[index]["canClean"] and not self._caches[index].get("managed")):
            row = self._caches[index]
            if checked and self._cache_section() == "duplicates" and not any(
                    item["group"] == row["group"] and item["stamp"] != row["stamp"] and not item["selected"]
                    for item in self._caches):
                self._status = "每组至少保留一份独立文件。"
                self.changed.emit()
            else:
                row["selected"] = checked
            self.cachesChanged.emit()

    def _confirm_duplicate_recycle(self, selected):
        keep = {}
        for row in self._caches:
            if not row["selected"]:
                keep.setdefault(row["group"], row)
        targets = []
        for row in selected:
            retained = keep.get(row["group"])
            if not retained or retained["stamp"] == row["stamp"]:
                self.information.emit(self.ui_text("无法回收重复文件"),
                                      self.ui_text("每个重复组至少保留一份独立文件，请重新选择。"))
                return
            targets.append(dict(path=row["path"], bytes=row["bytes"], stamp=row["stamp"], group=row["group"],
                                keepPath=retained["path"], keepStamp=retained["stamp"]))
        removed_paths = "\n".join(item["path"] for item in targets)
        kept_paths = "\n".join(dict.fromkeys(item["keepPath"] for item in targets))
        self._confirm("duplicate-recycle", self.ui_text("将选中的重复文件移入回收站？"),
                      "\n\n".join((self._cache_selection_summary(len(targets)),
                                  self.ui_text("移入回收站") + "\n" + removed_paths,
                                  self.ui_text("用于复核的保留副本") + "\n" + kept_paths)),
                      items=targets, custom=self.duplicateDirectory)

    def _cache_selection_summary(self, count, *, files=False):
        return self.ui_text("{count} 个文件 · 约 {size}" if files else "{count} 个项目 · 约 {size}").format(
            count=count, size=self.cacheSize)

    @Slot()
    def recycleCaches(self):
        if self._busy or self._pending or self._space_section==9:
            return
        selected = [row for row in self._caches if row["selected"] and row["canClean"] and not row.get("managed")]
        if selected:
            paths = [row["path"] for row in selected]
            section = self._cache_section()
            if section == "duplicates":
                self._confirm_duplicate_recycle(selected)
                return
            if section == "downloads":
                targets = [{key: row[key] for key in ("path", "bytes", "stamp")} for row in selected]
                self._confirm("download-recycle", self.ui_text("将选中的下载文件移入回收站？"),
                              "\n\n".join((self._cache_selection_summary(len(paths), files=True),
                                          self.ui_text("请核对是否还需要这些下载文件。"), "\n".join(paths))),
                              items=targets, custom=self.downloadDirectory, age=self._downloads_age)
                return
            if section in ("installers", "organize"):
                targets = [{key: row[key] for key in ("path", "bytes", "stamp")} for row in selected]
                installer = section == "installers"
                action = "installer-recycle" if installer else "organize-recycle"
                title = "将选中的安装包移入回收站？" if installer else "将选中的快捷方式和空文件夹移入回收站？"
                description = ("安装包可能用于重新安装、修复或回退。请先核对你是否还需要这些文件。"
                               if installer else "确认前请核对每个项目的完整路径。回收时会重新检查快捷方式目标和目录内容。")
                self._confirm(action, self.ui_text(title),
                              "\n\n".join((self._cache_selection_summary(len(paths)),
                                          self.ui_text(description), "\n".join(paths))), items=targets,
                              custom=self.installerDirectory if installer else self.organizerDirectory)
                return
            if not self._current_cache_rules():
                self._reject_cache_scope()
                return
            self._confirm("cache-recycle", self.ui_text("将选中项目移入回收站？"),
                          "\n\n".join((self._cache_selection_summary(len(paths)),
                                       cache_rules.summary(self._cache_applied,self.ui_text), "\n".join(paths))),
                          paths=paths, stamps={row["path"]: row.get("stamp", "") for row in selected},
                          section=section, custom=self._cache_path, rules=self.cacheRuleSelection,
                          ruleVersion=self.cacheRuleVersion)

    @Slot(int)
    def inspectCacheSpace(self, index):
        if 0 <= index < len(self._caches) and self._caches[index]["canBrowse"] and not self._space.busy:
            row = self._caches[index]
            if self._cache_section() in ("installers", "organize", "duplicates", "downloads"):
                self._open_recovery_location(row["browsePath"])
                return
            self.setSpaceSection(0)
            self._space.scan(row.get("browsePath") or row["path"])

    @Slot(str)
    def recycleSpaceFile(self, path):
        row = next((item for item in self._space.files if item["path"] == path), None)
        if row and row.get("modified") and not row.get("protectedData") and self._space.canRecycle:
            self._confirm("space-recycle", self.ui_text("将此文件移入回收站？"),
                          f"{row['size']}\n\n{path}",path=path,bytes=row["bytes"],modified=row["modified"])

    @Property(QObject, constant=True)
    def updates(self):
        return self._updates

    @Property(QObject, constant=True)
    def space(self):
        return self._space

    @Property(QObject, constant=True)
    def picker(self):
        return self._picker

    @Property(str, notify=changed)
    def cleanupSummary(self):
        if not self._target:
            return "在软件详情中选择「审阅残留」"
        if self._residual_interruption:
            return self._residual_interruption
        if not self._residuals_scanned:
            return "正在核验关联路径…" if self._busy else "可刷新以重新审阅关联路径"
        eligible = sum(row["canClean"] and row["kind"] == "文件夹" for row in self._residuals)
        readonly = sum(not row["canClean"] and not row.get("parent") and not row.get("registryBackup")
                       for row in self._residuals)
        registry = sum(row["canClean"] and row["kind"] == "注册表" for row in self._residuals)
        if self.manualCleanup:
            parts = ["目录归属已核验，可审阅回收" if eligible else "目录诊断 · 可核对路径和证据"]
        else:
            parts = [f"{eligible} 个可审阅目录", f"{readonly} 项诊断"]
            if self.registryBackupCount:
                parts.append(f"{self.registryBackupCount} 条登记可分组备份")
            if registry:
                parts.append(f"{registry} 条孤立登记")
        if self._residual_preview_partial:
            parts.append("部分目录内容预览")
        return " · ".join(parts)

    @Property(bool, notify=changed)
    def cleanupNeedsRescan(self):
        return bool(self._target and self._residual_interruption)

    @Property(bool, notify=changed)
    def manualCleanup(self):
        return bool(self._target.get("manualPath"))

    @Property(bool,notify=changed)
    def canInspectEvidence(self):
        return bool(self._target and self._residuals_scanned and not self._residual_interruption and
                    (self._target.get("historyId") or (self._target.get("source") and self._target.get("key"))))

    @Property(bool,notify=changed)
    def advancedPage(self):
        return self._advanced is not None and not self._maintenance_view

    @Property("QVariantMap",notify=advancedChanged)
    def advancedReport(self):
        return self._advanced or {}

    @Slot()
    def inspectEvidence(self):
        if (self._busy or self._pending or self._page!=1 or self._maintenance_view or self.batchResidualPage
                or not self.canInspectEvidence or self._uninstall_queue.running):
            return
        self._advanced = {}
        self.advancedChanged.emit()
        if not self._submit("advanced-evidence",**self._cleanup_payload()):
            self._advanced = None
            self.changed.emit()

    @Slot()
    def closeEvidence(self):
        if self.advancedPage and not self._busy:
            self._advanced = None
            self._status = self._context_status()
            self.changed.emit()

    @Slot(int,str)
    def copyEvidence(self,index,field):
        rows = self.advancedReport.get("items",[])
        if (self.advancedPage and self._page==1 and not self._busy and 0<=index<len(rows)
                and field in ("source","target") and rows[index].get(field)):
            QGuiApplication.clipboard().setText(rows[index][field])
            self._status = "已复制来源" if field=="source" else "已复制目标路径"
            self.changed.emit()

    @Property("QVariantList", notify=appsChanged)
    def apps(self): return self._filtered

    @Property("QStringList", notify=appsChanged)
    def appColumns(self): return self._inventory_view.state["columns"]

    @Property(bool, notify=appsChanged)
    def appGroupsVisible(self): return self._inventory_view.state["grouped"]

    @Property("QStringList", notify=appsChanged)
    def appGroupNames(self):
        names = {name for app in self._all if (name := self._inventory_view.group_for(app))}
        return sorted(names, key=str.casefold)

    @Property(str, notify=changed)
    def selectedAppGroup(self): return self._inventory_view.group_for(self._selected)

    @Property(bool, notify=changed)
    def canHideSelectedApp(self):
        app = self._selected
        return app.get("category") == "apps" and not app.get("readOnly") and not self._hidden_listings.contains(app)

    def _change_inventory_view(self, change, *arguments):
        if self._busy or self._pending or self._category == 4 or self._uninstall_queue.selecting:
            return False
        try:
            change(*arguments)
        except (OSError, ValueError) as error:
            self.operationFailed.emit("未能保存软件视图设置", str(error))
            return False
        self._filter()
        return True

    @Slot(str, bool)
    def setAppColumn(self, key, shown): self._change_inventory_view(self._inventory_view.show_column, key, shown)

    @Slot()
    def resetAppColumns(self): self._change_inventory_view(self._inventory_view.reset_columns)

    @Slot(bool)
    def setAppGroupsVisible(self, visible): self._change_inventory_view(self._inventory_view.show_groups, visible)

    @Slot(str, str, result=bool)
    def setAppGroup(self, identity, name):
        if self._selected.get("id") != identity or self._selected.get("category") != "apps":
            return False
        return self._change_inventory_view(self._inventory_view.assign_group, self._selected, name)

    @Slot(str, bool)
    def setAppFavorite(self, identity, starred):
        app = next((record for record in self._filtered if record["id"] == identity and record.get("listCanFavorite")), None)
        if app:
            self._change_inventory_view(self._inventory_view.set_favorite, app, starred)

    @Property("QVariantList", notify=startupsChanged)
    def startups(self): return self._startup
    @Property("QVariantList", notify=residualsChanged)
    def residuals(self): return marked_rows(self._residuals)

    @Property(bool, notify=changed)
    def maintenanceView(self): return self._maintenance_view

    @Property("QVariantList", notify=changed)
    def maintenanceRows(self):
        if self._maintenance_mode==3:
            return self._driver_review.subset(self._maintenance_rows)
        if self._maintenance_mode == 5:
            return self._maintenance_rows
        return [row for row in self._maintenance_rows
                if self._has_maintenance_action(row) != self._maintenance_diagnostics]

    @staticmethod
    def _has_maintenance_action(row):
        return bool(row.get("canReview") or row.get("canRemove") or row.get("canExport"))

    @Property(bool, notify=changed)
    def maintenanceDiagnostics(self): return self._maintenance_diagnostics

    @Property(int, notify=changed)
    def maintenanceActionCount(self):
        return sum(self._has_maintenance_action(row) for row in self._maintenance_rows)

    @Property(int, notify=changed)
    def maintenanceDiagnosticCount(self):
        return len(self._maintenance_rows)-self.maintenanceActionCount

    @Property("QVariantList", notify=changed)
    def referenceCounts(self):
        if self._maintenance_mode != 6 or not self._maintenance_rows:
            return []
        return [sum(row.get("kind") == kind for row in self._maintenance_rows)
                for kind in ("App Paths", "应用图标登记", "打开方式登记")]

    @Slot(bool)
    def showMaintenanceDiagnostics(self, show):
        if not self._busy:
            self._maintenance_diagnostics = show
            self.changed.emit()

    @Property(str, notify=changed)
    def maintenanceMessage(self): return self._maintenance_message

    @Property(str, notify=changed)
    def maintenanceNotice(self): return self._maintenance_notice

    @Property(int, notify=changed)
    def maintenanceMode(self): return self._maintenance_mode

    @Property(QObject,constant=True)
    def driverReview(self): return self._driver_review

    @Property("QVariantMap", notify=changed)
    def keywordRequest(self): return self._keyword_request

    @Property("QVariantMap", notify=changed)
    def selected(self):
        if not self._selected:
            return {}
        app = self._selected
        key = tuple(app.get(name, "") for name in ("id", "location", "version"))
        return {**app, "measurement": self._app_measurements.get(key, ""),
                "productWebsite": product_url(app.get("website", "")).toString(),
                "registryLocation": registry_location(app), "listingHidden": self._hidden_listings.contains(app)}
    @Property("QVariantMap", notify=changed)
    def startupSelected(self):
        return self._startup[self._startup_index] if 0 <= self._startup_index < len(self._startup) else {}

    @Property(bool, notify=changed)
    def startupCanChange(self):
        item = self.startupSelected
        if self._origins_view or bool(item.get("disabled")) != self._startup_backups or not item.get("manage"):
            return False
        if not item.get("disabled"):
            return item.get("approval") in (None, "", "registered", "enabled")
        return bool(self._selected_backup() and
                    item.get("backupStatus") in ("present", "startup-legacy")
                    and re.fullmatch(r"[0-9A-F]{64}", item.get("revision") or ""))
    @Property(int, notify=changed)
    def startupIndex(self):
        return self._startup_index

    @Property(bool, notify=changed)
    def startupBackups(self):
        return self._startup_backups

    @Property("QVariantMap", notify=startupBackupViewChanged)
    def startupBackupView(self):
        return self._backup_view

    def _selected_backup(self):
        return next((row for row in self._backup_view["rows"] if row["sourceIndex"] == self._startup_index), None)

    def _index_startup_backups(self):
        self._backup_index = StartupBackupIndex(self._startup)
        v = self._backup_view
        self._backup_view = self._backup_index.view(v["batch"], v["state"], v["query"])
        self.startupBackupViewChanged.emit()

    @Slot(str, str, str)
    def filterStartupBackups(self, batch, state, query):
        if self._busy or self._pending or not self._startup_backups:
            return
        self._backup_view = self._backup_index.view(batch, state, query)
        if not self._selected_backup():
            self._startup_index = -1
        self.startupBackupViewChanged.emit()
        self.changed.emit()

    @Property(bool, notify=changed)
    def startupOriginsPage(self):
        return self._origins_view

    @Property(bool, notify=changed)
    def servicesPage(self):
        return self._services_view

    @Property("QVariantMap", notify=originsChanged)
    def startupOrigins(self):
        return self._origins or {}

    def _set_origins(self, report=None):
        self._origins = report
        self.originsChanged.emit()

    @Slot()
    def showStartupOrigins(self):
        self._show_origins(False)

    @Slot()
    def showServices(self):
        self._show_origins(True)

    def _show_origins(self,services):
        if self._busy or self._pending or (self._origins_view and self._page == 2 and self._services_view==services):
            return
        self._startup_index = -1
        self._startup_backups = False
        self._origins_view = True
        self._services_view = services
        self._set_origins()
        self._navigate(2)

    @Slot(int)
    def openServiceConsole(self,index):
        rows = self.startupOrigins.get("items",[])
        if (self._busy or self._pending or self._page!=2 or not self._services_view
                or not 0<=index<len(rows) or not self._account_ok("startup-origins",{})):
            return
        try:
            windows_tools.launch_console(rows[index]["kind"])
        except OSError as error:
            self.operationFailed.emit(self.ui_text("无法打开 Windows 维护入口"), str(error))

    @Slot(int, str)
    def copyStartupOrigin(self, index, field):
        rows = self.startupOrigins.get("items", [])
        if (self._origins_view and self._page == 2 and not self._busy and field in ("source", "target")
                and 0 <= index < len(rows) and rows[index].get(field)):
            QGuiApplication.clipboard().setText(rows[index][field])
            self._status = "已复制来源" if field == "source" else "已复制目标路径"
            self.changed.emit()

    @Slot(bool)
    def setStartupBackups(self, enabled):
        if self._busy or self._pending or (self._startup_backups == enabled and not self._origins_view):
            return
        leaving_origins = self._origins_view
        self._origins_view = False
        self._services_view = False
        self._startup_backups = enabled
        if enabled:
            self._backup_view = self._backup_index.view()
            self.startupBackupViewChanged.emit()
        if self.startupSelected and bool(self.startupSelected.get("disabled")) != enabled:
            self._startup_index = -1
        if self._page == 2:
            self._status = self._context_status()
        self.changed.emit()
        if leaving_origins:
            self._load_startup_if_needed()
    @Property(str, notify=changed)
    def cleanupName(self): return self._target.get("name", "")
    @Property(int, notify=changed)
    def count(self): return len(self._all)
    @Property(int, notify=changed)
    def categoryCount(self): return len(self._category_records())
    @Property(str, notify=changed)
    def categoryLabel(self): return GUI_LABELS[GUI_CATEGORIES[self._category]]
    @Property(int, notify=changed)
    def visibleCount(self): return len(self._filtered)
    @Property(str, notify=changed)
    def dateHint(self):
        return '近 30 天安装、维护或新发现 · * 为登记更新参考' if self._category == 3 else '* 为登记更新参考日期' if any(a.get('dateEstimated') for a in self._filtered) else ''
    @Property(str, notify=changed)
    def totalSize(self): return size_label(sum(a.get("sizeMB", 0) for a in self._category_records()))
    @Property(int, notify=changed)
    def category(self): return self._category

    @Property(bool, notify=changed)
    def crossCategoryApps(self): return self._category == ALL_APPS_CATEGORY
    @Property(int, notify=changed)
    def sortMode(self): return self._sort

    @Property("QVariantList", notify=appsChanged)
    def sortOptions(self):
        return self.inventorySortOptions(self._category)

    @Slot(int, result="QVariantList")
    def inventorySortOptions(self, category):
        labels = ("名称 A—Z", "体积由大到小", "按发布者", "日期由新到旧", "版本从高到低", "版本从低到高")
        modes = STORE_SORTS if category == 4 else range(len(labels))
        return [dict(mode=mode, label=labels[mode]) for mode in modes]

    @Property('QVariantList', notify=changed)
    def categoryItems(self):
        recent=(date.today()-timedelta(days=30)).isoformat()
        counts={key:sum(self._listing_category(a)==key for a in self._all) for key in ('apps','components','hidden','system')}
        today = date.today().isoformat()
        counts['recent']=sum(self._listing_category(a)=='apps' and recent<=activity_date(a,today) for a in self._all)
        counts['store']=len(self._store) if self._store_loaded else -1
        counts['favorites']=sum(self._listing_category(a)=='apps' and self._inventory_view.is_favorite(a) for a in self._all)
        counts['across']=len(self._all)-counts['hidden']+len(self._store)
        counts['low']=len(self._usage.low)
        return [dict(label=GUI_LABELS[key],category=GUI_CATEGORIES.index(key),icon=icon,count=counts[key]) for key,icon in [
            ('apps','apps'),('across','search'),('favorites','star'),('recent','clock'),('low','clock'),('store','store'),
            ('components','chip'),('system','layers'),('hidden','eye')]]
    @Property(int, notify=changed)
    def page(self): return self._page

    @Property("QVariantList", notify=changed)
    def history(self):
        start = (self._history_page - 1) * HISTORY_PAGE_SIZE
        rows = self._history if self._history_filtered is None else self._history_filtered
        return rows[start:start + HISTORY_PAGE_SIZE]

    @Property("QVariantList", notify=historyRowsChanged)
    def historyRows(self):
        # Don't send every receipt, path and retry command to the list delegates.
        return [dict({key: row[key] for key in ("id", "app", "label", "state", "time")},
                     activity=row["action"] in ACTIVITY_ACTIONS or row["action"] in CONFIG_WRITES) for row in self.history]

    @Property(int, notify=historyRowsChanged)
    def historyTotal(self):
        return len(self._history if self._history_filtered is None else self._history_filtered)

    @Property(int, notify=historyRowsChanged)
    def historyPage(self):
        return self._history_page

    @Property(int, notify=historyRowsChanged)
    def historyPages(self):
        return max(1, (self.historyTotal + HISTORY_PAGE_SIZE - 1) // HISTORY_PAGE_SIZE)

    @Property(bool, notify=historyRowsChanged)
    def historyLoading(self):
        return self._history_job is not None

    @Slot(int)
    def goToHistoryPage(self, page):
        if 1 <= page <= self.historyPages and page != self._history_page:
            self._history_page = page
            self._show_history_page()

    @Slot(str, bool, str)
    def setHistoryView(self, query, recovery, group):
        query = query.strip().casefold()
        if not recovery:
            self.showSystemProtection(False)
        group = group if recovery else ""
        if recovery:
            self._config_history = False
        if (query, recovery, group) != (self._history_query, self._recovery_only, self._recovery_group):
            self._history_query, self._recovery_only, self._recovery_group = query, recovery, group
            self._filter_history()

    @Property(bool, notify=changed)
    def hasRelatedRecovery(self):
        group = self.selectedHistory.get("group")
        return bool(group and any(has_recovery(row) for row in self._history_index.group(group)))

    @Slot(str)
    def setRecoveryGroup(self, group):
        self.setHistoryView("", bool(group), group)

    @Property(str, notify=changed)
    def historyAppName(self):
        return self._history_app.get("name", "")

    @Slot()
    def showSelectedAppHistory(self):
        if self._selected:
            self._history_app = dict(self._selected)
            self._navigate(5)

    @Slot()
    def clearHistoryApp(self):
        if self._history_app:
            self._history_app = {}
            self._filter_history()

    @Property("QVariantMap", notify=changed)
    def selectedHistory(self):
        row = next((row for row in self.history if row["id"] == self._selected_history), {})
        if row.get("action") in ACTIVITY_ACTIONS:
            return dict(row, activity=True, spaceReceipt=row["action"] in SPACE_RECYCLES,
                        irreversible=row["action"] in PERMANENT_ACTIONS)
        return row

    @Slot(bool, str, result=str)
    def historyReviewDetails(self, show_paths, language):
        return review_details(self.selectedHistory, show_paths, self.ui_text)

    @Property(QObject, constant=True)
    def lockReview(self):
        return self._lock_review

    @Property(bool, notify=changed)
    def lockPage(self):
        return self._page == 5 and self._lock_open

    @Property(bool, notify=changed)
    def lockErrorAvailable(self):
        return bool(self._lock_error)

    @Slot(str)
    def openLocks(self, origin):
        if self._busy or self._uninstall_queue.running:
            return
        record = self.selectedHistory if origin == "history" else self._lock_error if origin == "failure" else {}
        app = self._selected if origin == "app" else self._target if origin == "residual" else {}
        folder = next(iter(record.get("requested", [])), "") if record.get("action") == "recycle" else ""
        self._lock_back_page = self._page if origin in ("app", "residual", "failure") else 5
        self._lock_review.open(app, record, folder=folder)
        self._navigate(5, locks=True)

    @Slot()
    def closeLocks(self):
        if self.lockPage and not self._busy:
            self._navigate(self._lock_back_page)

    @Slot()
    def clearLockError(self):
        self._lock_error = {}
        self.changed.emit()

    @Property("QVariantMap", notify=changed)
    def rescueResult(self):
        return self._rescue

    @Property(str, notify=changed)
    def rescuePath(self):
        return self._rescue_path

    @Property(str, notify=changed)
    def rescueFeedback(self):
        return self._rescue_feedback

    @Property("QVariantMap", notify=changed)
    def rescueSelected(self):
        return next((row for row in self._rescue.get("items", []) if row["app"]["id"] == self._rescue_selected), {})

    @Property(bool, notify=changed)
    def msiPage(self):
        return self._page == 6 and self._msi_open

    @Property("QVariantList", notify=changed)
    def msiApps(self):
        return sorted((dict(id=app['id'], name=app['name'], version=app['version'], publisher=app['publisher'],
                            product=app['msiProduct'], iconUrl=app.get('iconUrl', ''))
                       for app in self._all if app.get('msiProduct')), key=lambda row: row['name'].casefold())

    @Property("QVariantMap", notify=changed)
    def msiTarget(self):
        return self._msi_target

    @Property("QVariantMap", notify=changed)
    def msiResult(self):
        return self._msi_result

    @Property("QVariantMap", notify=recoveryStatusesChanged)
    def recoveryStatuses(self):
        return self._recovery_statuses

    @Slot(str, result=str)
    def backupCheckText(self, state):
        return {"checking": "正在核验…", "present": "校验通过 · 可恢复", "missing": "备份已不存在",
                "conflict": "原位置已有同名项目", "blocked": "原位置暂不可用于恢复",
                "other-account": "备份来自其他 Windows 账户", "modified": "备份内容已变化，已停止恢复。",
                "backup-incomplete": "备份清单或内容不完整", "shortcut-missing": "缺少备份的快捷方式",
                "startup-unlinked": "旧记录缺少唯一备份编号", "restricted": "访问受限或路径包含链接",
                "startup-legacy": "旧备份缺少创建时的校验值，请确认来源。"}.get(state, "无法核验")

    @Property(str, notify=changed)
    def historyWarning(self):
        return self._history_write_warning or self._history_warning
    @Property(bool, notify=changed)
    def busy(self): return self._busy

    @Property(str, notify=changed)
    def closingAction(self):
        if self._configuration.writing:
            return self.ui_text(self._configuration.writing)
        if self._entry_review.writing:
            return self.ui_text(self._entry_review.writing)
        if self._sources.packages.running:
            return self.ui_text(self._sources.packages.running)
        for job in self._jobs:
            label = TRACKED.get(job.action) or EXTRA_WRITES.get(job.action)
            if label:
                target = (job.payload.get("app") or {}).get("name", "")
                return self.ui_text(label) + (" · " + target if target else "")
        if self._tracking_logs.exporting:
            return self.ui_text("导出跟踪日志")
        if self._tracking.active:
            return self.ui_text("安装跟踪")
        return ""

    @Slot()
    def sessionEnding(self):
        # Windows may terminate the process without another event-loop iteration.
        # The initial journal entry and queue marker were saved before dispatch.
        self._sources.packages.shutdown()
        self._tracking.stop()
        self._tracking.endWatch()
        self._uninstall_queue.pause()

    @Slot(result=bool)
    def requestClose(self):
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication) and app.isSavingSession():
            self._diagnostics.close()
            self.sessionEnding()
            return True
        if self._uninstall_queue.running:
            self._uninstall_queue.pause()
            if not self.queuePage:
                self.openUninstallQueue()
            return False
        if self.closingAction:
            return False
        self._tracking_logs.dismiss()
        if self._pending:
            self.cancel()
        if self._recovery_job:
            self._recovery_job[1].stop.set()
        self._stop_history_load()
        self._diagnostics.close()
        self.cancelScan()
        return True

    @Property("QVariantList", notify=changed)
    def exclusionRows(self):
        rules = self._exclusion_rules or {"paths": [], "keys": []}
        return ([dict(kind="path", value=value) for value in rules["paths"]]
                + [dict(kind="registry", value=value) for value in rules["keys"]])

    @Property(str, notify=changed)
    def exclusionStatus(self):
        return self._exclusion_status

    @Property(str, notify=changed)
    def exclusionTransferStatus(self):
        return self._exclusion_transfer_status

    @Property(str, notify=changed)
    def configStatus(self):
        return self._config_status

    @Property("QVariantMap",notify=configReviewChanged)
    def configReview(self):
        return self._config_review

    @Property(bool,notify=changed)
    def configHistoryOnly(self):
        return self._config_history and self._page==5

    @Slot()
    def showConfigHistory(self):
        if self._busy or self._pending:
            return
        self._history_app = {}
        self._config_history = True
        self._history_query = self._recovery_group = self._selected_history = ""
        self._recovery_only = False
        self._navigate(5)

    @Slot()
    def clearConfigScope(self):
        if self._config_history:
            self._config_history = False
            self._filter_history()

    @Slot()
    def previewConfigHistory(self):
        record = self.selectedHistory
        if (self._page==5 and not self._busy and not self._pending and not self.historyLoading
                and record.get("action") in CONFIG_WRITES and not self._uninstall_queue.running):
            self._submit("preview-undo-config",filename=record["id"],scopes=["layout","assignments","scanExclusions"])

    @Slot("QVariantList")
    def acceptConfig(self, picks):
        if self._pending and self._pending[0] in CONFIG_WRITES and self._config_review:
            # JS numbers in QVariantList arrive as doubles in PySide6.
            self._pending[1]["picks"] = [int(n) if type(n) is float and n.is_integer() else n for n in picks]
            self.accept()

    def _close_config_review(self):
        if self._config_review:
            self._config_review = {}
            self.configReviewChanged.emit()

    @Slot(bool, bool, bool, bool)
    def chooseConfiguration(self, exporting, layout, assignments, rules):
        scopes = [key for key, enabled in (("layout", layout), ("assignments", assignments),
                                           ("scanExclusions", rules)) if enabled]
        if not scopes or self._busy or self._pending or self._uninstall_queue.running or self._picker.active:
            return
        rules_only = scopes == ["scanExclusions"]
        title = ("导出扫描规则" if exporting else "选择扫描规则配置") if rules_only else (
            "导出所选配置" if exporting else "选择要导入的配置")
        default_name = "ClearSweep-ScanRules.json" if rules_only else "ClearSweep-Config.json"
        self._picker.request("save" if exporting else "open", title,
                             lambda filename: self._submit("export-config" if exporting else "preview-config",
                                                           filename=filename, scopes=scopes),
                             extension=".json", filename=default_name if exporting else "")

    def _set_config_status(self, text, scopes):
        self._config_status = self._status = text
        if scopes == ["scanExclusions"]:
            self._exclusion_transfer_status = text

    @Slot()
    def reloadExclusions(self):
        self._submit("exclusions")

    @Slot(bool)
    def chooseExclusionPath(self, directory):
        if not self._busy:
            self._picker.request("folder" if directory else "open",
                                 "选择要排除的目录" if directory else "选择要排除的文件",
                                 lambda path: self.addExclusion("path", path))

    @Slot(str, str)
    def addExclusion(self, kind, value):
        if value.strip() and kind in ("path", "registry"):
            self._submit("change-exclusion", operation="add", kind=kind, value=value.strip())

    @Slot(str, str)
    def removeExclusion(self, kind, value):
        if not self._busy and any(row == {"kind": kind, "value": value} for row in self.exclusionRows):
            self._confirm("change-exclusion", self.ui_text("移除这条排除规则？"),
                          value + "\n\n" + self.ui_text("重新扫描时将按剩余规则核对此项。"), operation="remove",
                          kind=kind, value=value)

    @Slot()
    def chooseExclusionImport(self):
        self.chooseConfiguration(False, False, False, True)

    @Slot()
    def chooseExclusionExport(self):
        self.chooseConfiguration(True, False, False, True)

    def _refresh_exclusion_results(self):
        self._invalidate_review()
        self._shell_catalog.reset()
        self._residuals = []
        self._registry_anchor = None
        self._residuals_scanned = False
        self._residual_interruption = "排除规则已更新，请重新扫描。" if self._target else ""
        self._maintenance_rows = []
        self._maintenance_diagnostics = False
        self._maintenance_message = "排除规则已更新，请重新扫描。"
        self._maintenance_notice = ""
        self._clear_cache_results()
        self._forget_privacy()
        self._plan.invalidate()
        self._folder_activity.forget()
        self._app_measurements.clear()
        self._space.invalidate_exclusions()
        self._batch_residuals.rules_changed()
        self.residualsChanged.emit()
        self.cachesChanged.emit()

    @Property(bool, notify=changed)
    def scanActive(self):
        return self._scan_job is not None

    @Property(bool, notify=changed)
    def registryBackupActive(self):
        return self.scanActive and self._scan_job.action == "backup-registry-group"

    @Property(int, notify=changed)
    def registryBackupProcessed(self):
        return self._registry_backup_count if self.registryBackupActive else 0

    @Property(int, notify=changed)
    def registryBackupTotal(self):
        return len(self._scan_job.payload["registrations"]) if self.registryBackupActive else 0

    @Property(bool, notify=changed)
    def scanStopping(self):
        return self.scanActive and self._scan_job.stop.is_set()

    @Property(str, notify=cachesChanged)
    def cacheInterruption(self):
        return self._cache_interruption

    @Slot()
    def cancelScan(self):
        if self.scanActive and not self.scanStopping:
            self._scan_job.stop.set()
            self._status = "当前登记处理完后停止备份…" if self.registryBackupActive else "正在停止扫描…"
            self.changed.emit()

    @Slot(str, int)
    def _scan_progress(self, stage, count):
        if (self.scanActive and not self.scanStopping and self.sender() is self._scan_job.signals
                and (not self._scan_job.scope or self._scan_job.scope[0] == self._scan_revision)):
            if self._scan_job.action==reminders.ACTION:
                self._plan.progress(stage)
            if self.registryBackupActive:
                self._registry_backup_count = count
                self._status = f"{stage} · {count}/{self.registryBackupTotal}"
            else:
                self._status = f"{stage} · 本阶段已检查 {count:,} 次" if count else stage
            self.changed.emit()

    @Slot()
    def showStartupDiagnostics(self):
        system, timing = self.startup_sections()
        self.information.emit(self.ui_text("关于与诊断"), "\n".join(system + [""] + timing))

    def startup_sections(self):
        tr = self.ui_text
        timings = self._startup_timings
        mode = "源码"
        if getattr(sys, "frozen", False):
            mode = "文件夹构建" if BASE == Path(sys.executable).parent / "_internal" else "单文件 EXE"
        build = sys.getwindowsversion().build
        architecture = {"AMD64":"x64","ARM64":"ARM64","X86":"x86"}.get(
            os.environ.get("PROCESSOR_ARCHITECTURE","").upper(), tr("未知架构"))
        channel = tr(self.buildChannel)
        if re.fullmatch(r"[a-fA-F0-9]{7,10}\+?", self.buildRevision):
            channel += " · " + self.buildRevision
        lines = [f"ClearSweep v{VERSION} · {channel}",
                 f"{tr(mode)} · {tr('Windows 内部版本')} {build} · {architecture}"]
        if self._build["dirty"]:
            lines.append(tr("构建时包含未提交的修改。"))
        origin = timings.get("pythonStarted", PYTHON_STARTED)
        stages = [("firstFrame", "主窗口已显示"), ("inventoryReady", "应用清单可用")]
        if "hostStarted" in timings:
            origin = timings["hostStarted"]
            timing = [tr("本次启动耗时（含单文件解包）")]
            stages.insert(0, ("pythonStarted", "运行环境就绪"))
        else:
            timing = [tr("本次启动耗时（从 Python 开始，解包与 UAC 确认另计）")]
        for key, label in stages:
            value = timings.get(key)
            elapsed = f"{value - origin:.2f} {tr('秒')}" if value is not None else tr("尚未完成")
            timing.append(f"{tr(label)}　{elapsed}")
        return lines, timing

    @Property(str, notify=changed)
    def status(self): return self._status

    @Property(str, notify=changed)
    def verificationStatus(self): return self._verification_status

    @Property("QVariantMap",notify=changed)
    def verificationReport(self): return self._verification_report

    @Slot()
    def reviewDownload(self):
        if self._verification_report and not self._busy:
            self.verificationReady.emit()

    @Slot(result=bool)
    def copyDownloadDigest(self):
        digest = self._verification_report.get("digest")
        if not self._busy and digest:
            QGuiApplication.clipboard().setText(digest)
            return True
        return False

    @Property(int, notify=changed)
    def cleanCount(self): return len(selected_roots(self._residuals))
    @Property(str, notify=changed)
    def cleanSize(self): return review_size(sum(x.get("bytes", 0) for x in selected_roots(self._residuals)))
    @Property(bool, notify=changed)
    def canRegistry(self): return any(x["kind"] == "注册表" and x["canClean"] for x in self._residuals)

    @Property(int, notify=residualsChanged)
    def registryBackupCount(self):
        return sum(bool(row.get("registryBackup")) for row in self._residuals) if self._registry_anchor else 0
    @Property(bool, notify=changed)
    def canHideListing(self):
        if self.cleanupNeedsRescan or self._busy:
            return False
        app = self._cleanup_listing()
        return bool(app and not self._hidden_listings.contains(app) and any(row["kind"]=="注册表" and not row.get("relatedRegistry") for row in self._residuals))
    @Property(str, notify=changed)
    def confirmAcceptText(self):
        action = self._pending[0] if self._pending else ''
        if action == desktop_account.CONSENT:
            return "测试授权"
        if action=="start-uninstall-queue" and self._pending[1].get("options",(False,False))[0]:
            return "运行下一项"
        if action==privacy.ACTION:
            return "确认统计"
        if action==reminders.ACTION:
            return "生成报告"
        if action in disk_events.ACTIONS:
            return "开始观察" if action==disk_events.OBSERVE else "查询占用"
        if action==component_review.INSPECT:
            return "授权读取"
        if action==system_review.EXTRA:
            return "读取历史"
        if action in driver_backups.ACTIONS:
            return "备份并核对" if action==driver_backups.EXPORT else "核对备份"
        if action == search_index.INSPECT:
            return search_index.LABELS[action]
        if action in protection.APPROVAL:
            return protection.LABELS[action]
        if action in explorer.WRITES:
            return "启用右键定位" if action==explorer.ENABLE else "撤回右键定位"
        if action in ("tracking-launch","tracking-discard"):
            return "打开安装包" if action=="tracking-launch" else "放弃跟踪"
        if action=="tracking-export":
            return "导出跟踪日志"
        if action=="tracking-action":
            return self._pending[1]["accept"]
        if action == "import-config":
            return "合并规则" if self._pending[1]["scopes"] == ["scanExclusions"] else "应用所列变更"
        if action == "undo-config":
            return "撤回所选配置"
        if action in ("lock-close", "lock-end"):
            return "请求关闭" if action == "lock-close" else "结束进程"
        if action in MSI_OPERATIONS:
            return {"msi-repair": "开始修复", "msi-modify": "打开修改向导", "msi-uninstall": "启动 MSI 卸载"}[action]
        if action in ("recycle-bin-empty", "clipboard-clear"):
            return "永久清空" if action == "recycle-bin-empty" else "清除当前内容"
        if action in ("installer-recycle", "organize-recycle", "duplicate-recycle", "download-recycle", "space-recycle"):
            return "移入回收站"
        if action in ("shell-change", "remove-reference"):
            return "备份并移除"
        return {'uninstall':'启动卸载', 'uninstall-store':'卸载此应用', 'start-uninstall-queue':'运行队列', 'show-cleanup':'查看残留', 'recycle':'移入回收站', 'cache-recycle':'移入回收站', 'remove-registry':'备份并移除', 'backup-registry-group':'导出备份', 'hide-listing':'隐藏清单条目', 'disable':'备份并禁用', 'restore':'恢复入口', 'restore-files':'恢复到原位置', 'change-exclusion':'移除排除规则'}.get(action, '确认执行')
    @Property(bool, notify=changed)
    def confirmCanBackup(self):
        return bool(self._pending and self._pending[0] == 'recycle')
    @Property(bool, notify=changed)
    def confirmStoreUninstall(self):
        return bool(self._pending and self._pending[0] == 'uninstall-store')
    @Property(bool, notify=changed)
    def confirmMsiOperation(self):
        return bool(self._pending and self._pending[0] in MSI_OPERATIONS)
    @Property(bool, notify=changed)
    def confirmExplorerMenu(self):
        return bool(self._pending and self._pending[0] in explorer.WRITES | protection.APPROVAL |
                    {search_index.INSPECT,component_review.INSPECT,desktop_account.CONSENT})
    @Property(str, notify=changed)
    def confirmCancelText(self):
        return '暂不清理' if self._pending and self._pending[0] == 'show-cleanup' else '取消'

    def _category_records(self):
        if self._category == USAGE_CATEGORY:
            return [app for app in self._all if app["id"] in self._usage.low and self._listing_category(app)=="apps"]
        return category_records(self._all, self._store, APP_CATEGORY_KEYS[self._category],
                                self._hidden_listings, self._inventory_view, date.today())

    def _listing_category(self, app):
        return listing_category(app, self._hidden_listings)

    def _context_status(self):
        if self.lockPage:
            return self._lock_review.feedback or "占用与重试 · 选择要核对的文件"
        if self.msiPage:
            return ("MSI 诊断 · " + self._msi_result["state"] if self._msi_result else
                    "MSI 诊断 · 选择已登记的软件，或重新核对所选产品")
        if self.batchResidualPage:
            return self._batch_residuals.message or "批量残留审阅 · 按软件核对关联证据"
        if self.queuePage:
            return "卸载队列 · 按加入顺序运行"
        if self._page == 8:
            return "安装跟踪 · 仅比较选定范围，不自动撤销"
        if self._page == source_review.PAGE:
            return source_review.IDLE
        if self._page == 6:
            return f"卸载救援 · 找到 {len(self._rescue['items'])} 条关联登记" if self._rescue else "卸载救援 · 选择本机文件或安装目录"
        if self._page == 5:
            if self._protection:
                return "系统恢复 · 按 F5 重新读取"
            return "正在读取操作历史…" if self.historyLoading else f"操作与恢复 · 显示 {self.historyTotal} 条操作"
        if self._page == 4:
            if self._space_section == 4:
                return "回收站与剪贴板"
            if self._space_section == 9:
                return "系统存储 · 仅统计，交由 Windows 处理"
            if self._space_section == 10:
                return privacy.CONTEXT
            if self._space_section == 11:
                return reminders.IDLE
            if self._space_section == 12:
                return disk_events.IDLE
            if self._space_section and self._cache_interruption:
                return self._cache_interruption
            return "空间管理 · 按文件大小统计"
        if self._page == 3:
            return '设置 · 即时生效，自动保存'
        if self._page == 7:
            if self._maintenance_mode==diagnostic_tools.MODE:
                return diagnostic_tools.IDLE
            if self._maintenance_mode==8:
                return system_review.IDLE
            if self._index_report:
                return "搜索索引 · 按 F5 重新读取"
            return self._maintenance_message or "系统工具 · 选择要检查的项目"
        if self._page == 1:
            if self.advancedPage:
                return "高级证据 · 仅供核对"
            if self._maintenance_view:
                return self._maintenance_message or "残留审阅 · 选择扫描范围"
            return f'残留审阅 · {self.cleanupName} · {len(self._residuals)} 个关联项' if self._target else '残留审阅 · 先选择软件，再审阅关联目录'
        if self._page == 2:
            if self._origins_view:
                return "服务与计划任务 · 只读快照" if self._services_view else "启动来源与归属 · 仅供查看"
            if self._startup_backups:
                return "启动管理 · 恢复时将再次核对备份与原位置"
            count = sum(not item.get("disabled") for item in self._startup)
            return f'启动管理 · {count} 个入口 · 系统范围只读'
        scope = '当前用户 Appx 清单' if self._category == 4 else f'桌面记录共 {self.count} 条'
        if self._category == 4 and self._store_loaded and not self._store_account_verified:
            scope = '进程账户 Appx 清单 · 仅供查看'
        if self.crossCategoryApps:
            scope = '含商店应用' if self._store_loaded else '商店应用尚未载入 · 可刷新重试'
        return f'{self.categoryLabel} · 显示 {self.visibleCount} / {self.categoryCount} 项 · {scope}'

    def _filter(self):
        records = self._category_records()
        today = date.today().isoformat()
        groups = {}
        for a in records:
            groups.setdefault(a['name'].casefold(), []).append(a)
        for group in groups.values():
            versions = Counter(version_label(a) for a in group) if len(group) > 1 else {}
            for index, a in enumerate(sorted(group, key=lambda x: x['id']), 1):
                disambiguation = []
                version = version_label(a)
                a['listVersion'] = version or '—'
                a['listRegistration'] = ''
                if len(group) > 1:
                    if version:
                        disambiguation.append(version)
                    if versions[version] > 1:
                        a['listRegistration'] = f'{index}/{len(group)}'
                        disambiguation.append('同名登记 ' + a['listRegistration'])
                a['listDisambiguation'] = ' · '.join(disambiguation)
                a['listSubtitle'] = ' · '.join([a['publisher'], *disambiguation])
                listing = self._listing_category(a)
                a['listCategory'] = APP_CATEGORY_NAMES.get(listing, '')
                a['listCanFavorite'] = listing == 'apps'
                a['listFavorite'] = a['listCanFavorite'] and self._inventory_view.is_favorite(a)
                a['listCanUninstall'] = self._can_uninstall_from_list(a)
                a['dateDisplay'], a['dateDisplaySource'] = display_date(a, today, self._category == 3)
                date_info = f"日期：{a['dateDisplay']}" + (f" · {a['dateDisplaySource']}" if a['dateDisplaySource'] else '')
                a['listTooltip'] = '\n'.join(filter(None, [a['name'], a['listCategory'], a['publisher'], f'版本：{version or "—"}', date_info,
                                                            a.get('location'), a.get('source'), a.get('view')]))
        self._filtered, visible_groups = filter_records(
            records, GUI_CATEGORIES[self._category], self._query, self._sort, self._inventory_view, today)
        grouped = any(visible_groups.values())
        previous_group = None
        for a in self._filtered:
            label = visible_groups.get(a["id"], "")
            a["viewGroupTitle"] = (label or "未分组") if grouped and label != previous_group else ""
            previous_group = label
        if self._selected.get('id') not in {a['id'] for a in self._filtered}:
            self._selected = self._filtered[0] if self._filtered else {}
        else:
            self._selected = next(a for a in self._filtered if a['id'] == self._selected['id'])
        if not self._busy:
            self._status = self._context_status()
        self.appsChanged.emit()
        self.changed.emit()

    @Slot(str)
    def search(self, text):
        self._query = text.strip()
        self._filter()

    @Slot(int)
    def sort(self, mode):
        self._sort = mode if 0 <= mode <= VERSION_ASC and (self._category != 4 or mode in STORE_SORTS) else 0
        self._filter()

    @Slot(int)
    def setCategory(self, category):
        if self._busy: return
        next_category = max(0, min(len(GUI_CATEGORIES) - 1, category))
        if next_category == 3 and self._category != 3:
            self._sort = 3
        elif next_category == 4 and self._sort not in STORE_SORTS:
            self._sort = 0
        self._category = next_category
        self._filter()
        if self._category in (4, ALL_APPS_CATEGORY) and not self._store_loaded:
            self._submit('store')

    @Slot(str)
    def select(self, identity):
        self._selected = next((a for a in self._all + self._store if a["id"] == identity), {})
        self.changed.emit()

    @Slot(int)
    def selectStartup(self, index):
        self._startup_index = index
        self.changed.emit()

    @Slot(int)
    def navigate(self, page):
        if page == 5:
            self._history_app = {}
            self._config_history = False
        self._navigate(page)

    def _navigate(self, page, *, queue_view="", msi=False, locks=False):
        if self._sources.packages.active or self._entry_review.active or self._configuration.writing:
            return
        self.dismissExplanation()
        if page!=3:
            self._portable.cancel()
            if self._page == 3:
                self.resetAccountCheck()
        if page!=6 or msi:
            self._launch_path = ""
        page = max(0, min(source_review.PAGE, page))
        if self._page==source_review.PAGE and page!=source_review.PAGE:
            self._sources.clear_session()
        if page!=8 and self._tracking_logs.visible:
            self._tracking_logs.dismiss()
        mode = self._last_maintenance_mode.get(page)
        if mode is not None and mode != self._maintenance_mode:
            if self._busy:
                return
            self.setMaintenanceMode(mode)
        was_history = self._page == 5
        if page!=7 and self._maintenance_mode==diagnostic_tools.MODE:
            self._configuration.forget()
        if page!=7 and self._maintenance_mode==3:
            self._driver_review.reset()
            self._maintenance_rows=[]
            self._maintenance_message=self._maintenance_notice=""
            if self._pending and self._pending[0] in driver_backups.ACTIONS:
                self._pending=None
        if page!=7 and self._maintenance_mode==8:
            self._system_review.forget()
            if self._pending and self._pending[0] in system_review.ACTIONS:
                self._pending=None
        if page!=4 and self._space_section==10:
            self._forget_privacy()
        if page!=4 and self._space_section==12:
            self._folder_activity.forget()
        if page!=4 and self._space_section==11:
            if self._pending and self._pending[0]==reminders.ACTION:
                self._pending=None
            if self._scan_job and self._scan_job.action==reminders.ACTION:
                self._scan_job.stop.set()
                self._plan.invalidate()
        self._clear_index()
        self.showSystemProtection(False)
        if page != 5 or locks:
            self._config_history = False
            self.showBackupFiles(False)
            self._stop_history_load()
            self._recovery_group = ""
            self._history_query = ""
            self._recovery_only = False
            self._history_page = 1
        if self.queuePage and (page!=0 or queue_view!="queue"):
            self._uninstall_queue.invalidate_checks()
        self._page = page
        self._queue_view = queue_view
        self._msi_open = msi
        self._lock_open = locks
        if self._page != 2:
            self._startup_recovery_record = None
        if self._page == 5 and not locks:
            self._load_history()
        elif was_history:
            self.refreshRecoveryStatuses()
        if not self._busy:
            self._status = self._context_status()
        self.changed.emit()
        self._load_startup_if_needed()

    def _load_startup_if_needed(self):
        if self._busy or self._page != 2:
            return
        if self._origins_view:
            if self._origins is None:
                self._submit("startup-origins")
        elif not self._startup_loaded:
            self._submit("startup")

    @Slot()
    def refresh(self):
        if self._busy or self._pending:
            return
        if self._page==source_review.PAGE:
            self._sources.refresh()
            return
        if self._page == 8:
            if self._tracking_logs.visible:
                self._tracking_logs.refresh()
            return
        if self.lockPage or (self._page == 6 and not self.msiPage):
            self.pathRefreshRequested.emit()
            return
        if self.msiPage:
            self.refreshMsi()
            return
        if self.batchResidualPage:
            self._batch_residuals.scan()
            return
        if self.queuePage:
            if not self._uninstall_queue.running:
                self._uninstall_queue.invalidate_checks()
                self._uninstall_queue.open()
                self._submit("inventory")
            return
        if self._page == 5:
            if self._protection:
                self.showSystemProtection(True)
                return
            self._navigate(5)
            return
        if self._page == 2 and self._origins_view:
            self._submit("startup-origins")
            return
        if self._page == 2 and self.startupSelected.get("disabled") and self.startupSelected.get("record"):
            self._startup_recovery_record = Path(self.startupSelected["record"])
        if self._page == 7 or (self._page == 1 and self._maintenance_view):
            self.scanMaintenance()
            return
        if self._page == 4:
            if self._space_section == 4:
                self.refreshRecycleBins()
            elif self._space_section:
                self.scanCaches()
            else:
                self._space.scan(self._space.path)
            return
        if self._page == 3:
            self._status=self._context_status();self.changed.emit();return
        if self._page==1 and self.advancedPage:
            if self.canInspectEvidence:
                self.inspectEvidence()
            else:
                self.closeEvidence()
                self.refresh()
            return
        if self._page == 1 and not self._target:
            self._status = self._context_status()
            self.changed.emit()
            return
        if self._page == 1 and self.manualCleanup:
            self._submit("cleanup", manualPath=self._target["manualPath"])
            return
        if self._page == 0 and self.crossCategoryApps:
            self._submit("inventory", refreshStore=True)
            return
        self._submit("store" if self._page == 0 and self._category == 4 else "startup" if self._page == 2 else "cleanup" if self._page == 1 and self._target else "inventory",
                     **(self._cleanup_payload() if self._page == 1 and self._target else {}))

    def _account_ok(self, action, payload):
        try:
            sid = desktop_account.require_account(self._session.process)
            self._account_verified = True
            if action in ("disable", "restore") and payload.get("item", {}).get("account") != sid:
                self.operationFailed.emit(self.ui_text("无法核对操作账户"),
                                          self.ui_text("此启动项的账户信息已失效。请刷新启动管理后再试。"))
                self.changed.emit()
                return False
        except PermissionError:
            self._account_verified = False
            self._check_request, self._check_state = "", "failed"
            self._status = "无法核对操作账户"
            self.operationFailed.emit(self.ui_text(self._status), self.ui_text(desktop_account.BLOCKED))
            self.changed.emit()
            return False
        return True

    def _invalidate_review(self):
        self._scan_revision += 1
        self._advanced = None
        if self._pending and self._pending[0] in (
                "recycle", "remove-registry", "backup-registry-group", "hide-listing", "show-cleanup",
                "cache-recycle", "installer-recycle", "organize-recycle", "duplicate-recycle", "download-recycle",
                "space-recycle", "remove-reference", "shell-change", "shell-backup"):
            self._pending = None

    def _scan_scope(self, action):
        if action=="queue-assess":
            return self._page,self._queue_view,self._uninstall_queue.check_scope()
        if action in ("drivers",driver_backups.VERIFY):
            return self._scan_revision,self._page,self._maintenance_mode,self._driver_review.generation
        if action in disk_events.ACTIONS:
            return self._scan_revision,self._page,self._space_section,self._folder_activity._serial
        if action==reminders.ACTION:
            return self._scan_revision,self._page,self._space_section,self._plan._approved
        if action==privacy.ACTION:
            return (self._scan_revision,self._page,self._space_section,self._privacy_source,
                    self._privacy_category,self._privacy_request)
        if action == "startup-origins":
            return self._scan_revision, self._origins_view, self._services_view
        if action in ("cleanup","advanced-evidence"):
            target = dict(self._target), self._cleanup_group, self._batch_identity
        elif action == BATCH_RESIDUAL_ACTION:
            target = self._uninstall_queue.residual_targets()
        elif action == "cache-scan":
            target = self._space_section, dict(self._cache_roots), self._downloads_age, self.cacheRuleSelection
        else:
            target = self._maintenance_mode, dict(self._keyword_request)
        return self._scan_revision, target

    def _scope_matches(self, job):
        return job.scope is None or job.scope == self._scan_scope(job.action)

    def _freeze_cleanup(self, reason=""):
        self._registry_anchor = None
        self._residuals_scanned = False
        self._residual_interruption = reason
        lock_scan_rows(self._residuals)
        if self._batch_identity and (reason or self._residuals) and not self.batchResidualPage:
            self._batch_residuals.invalidate(self._batch_identity)
        self.residualsChanged.emit()

    def _submit(self, action, *, queued=False, **payload):
        if self._busy or (self._uninstall_queue.running and not queued):
            return False
        if action in desktop_account.CHECKS:
            if (self._page != 3 or self._pending or queued or set(payload) != {"request"}
                    or not search_index.valid_request(payload["request"])):
                return False
            if action == desktop_account.CONSENT:
                if not self.accountCheck["canTest"] or payload["request"] != self._check_request:
                    return False
            payload["expectedAccount"] = self._session.process
        if action=="queue-assess":
            if (not self._uninstall_queue._can_configure() or not self._uninstall_queue.pendingCount
                    or payload!={"targets":self._uninstall_queue._waiting_apps()}):
                return False
            payload["expectedAccount"]=self._session.process
        if action in driver_backups.ACTIONS and not self._driver_review.permit(action,payload):
            return False
        if action in system_review.ACTIONS:
            if not self._system_review.permit(action,payload):
                return False
            payload["expectedAccount"]=self._session.process
        if action==reminders.ACTION and not self._plan.valid_job(payload):
            return False
        if action in disk_events.ACTIONS and not self._folder_activity.valid_job(action,payload):
            return False
        if action==model_service.ACTION:
            approved,self._service_approval=self._service_approval,None
            if (self._pending or not approved or set(payload)!={"ticket"} or payload["ticket"] is not approved
                    or approved.summary!=self._current_explanation() or approved.service is not self._service.active):
                return False
        if action==privacy.ACTION:
            if (self._pending or self._page!=4 or self._space_section!=10
                    or payload!=dict(source=self._privacy_source,category=self._privacy_category,request=self._privacy_request)
                    or not privacy.valid_request(**payload)):
                return False
            payload["expectedAccount"]=self._session.process
        if action in search_index.ACTIONS:
            if (self._pending or not self._index_report or self._page!=7 or self._maintenance_mode!=4
                    or set(payload)!={"request"} or not search_index.valid_request(payload["request"])):
                return False
            if action==search_index.INSPECT:
                permit,self._index_approval=self._index_approval,None
                if permit!=payload["request"] or not self.indexReview["canInspect"]:
                    return False
            payload["expectedAccount"]=self._session.process
        if action in protection.ACTIONS:
            if (self._pending or not self._protection or self._page!=5 or self.lockPage or not self._recovery_only
                    or not protection.valid_request(action,payload.get("request"))):
                return False
            if action in protection.APPROVAL:
                permit,self._protection_approval = self._protection_approval,None
                if (permit!=(action,payload["request"]) or not self.machineActionsAvailable
                        or not self.systemProtection["canCreate" if action==protection.CREATE else "canInspect"]):
                    return False
            payload["expectedAccount"]=self._session.process
        if action in REVIEW_SCANS and self._pending:
            return False
        if action == "startup-origins":
            self._set_origins()
            if self._services_view:
                payload["scope"] = "services"
        if action == "shell-catalog":
            self._shell_catalog.reset()
        if action == "cleanup":
            self._advanced = None
            self._freeze_cleanup()
            if self._cleanup_from_rescue:
                payload["fromRescue"] = True
        elif action == BATCH_RESIDUAL_ACTION:
            if self._batch_identity:
                self._freeze_cleanup("需重新扫描")
            self._batch_residuals.invalidate()
        if not self._account_ok(action, payload):
            if action == "cleanup":
                self._freeze_cleanup("无法核对操作账户")
                self._post_uninstall_stage = None
                self.changed.emit()
            return False
        if action=="remove-registry":
            payload["expectedAccount"]=self._session.process
            if payload.get("app",{}).get("hive")=="LocalMachine" and not self.machineActionsAvailable:
                self.information.emit(self.ui_text("按操作申请管理员权限"),
                                      self.ui_text("请使用本机固定磁盘上的 ClearSweep 单文件程序完成此操作。"))
                return False
        record = None
        if action in TRACKED:
            target = payload.get("app") or payload.get("item") or self._target
            related = payload.pop("related", self._cleanup_group if not payload.get("tracking")
                                  and action in ("recycle", "remove-registry", "backup-registry-group") else "")
            try:
                record = self._journal.start(action, payload, target, related)
            except OSError as error:
                self._last_error = str(error)
                self._status = "无法保存操作记录，未开始执行。"
                self.operationFailed.emit(self.ui_text(self._status), self._last_error)
                self.changed.emit()
                return False
            if action in ACTIVITY_ACTIONS:
                payload["expectedAccount"] = record["account"]
            if action == "recycle":
                payload.pop("reviewScope", None)
                payload["receipts"] = True
                if "fileBatch" in record:
                    payload["fileBatch"] = record["fileBatch"]
            elif action in SPACE_RECYCLES:
                payload["receipts"] = True
            elif action in ("disable", "remove-registry") or action in REGISTRY_CHANGES:
                payload["receipt"] = True
                if action == "disable":
                    payload["startupBatch"] = self._startup_batch
        self._busy = True
        if action in ('uninstall', 'msi-uninstall') and not queued:
            self._uninstall_target = dict(payload['app'])
            self._post_uninstall_stage = None
        self._status = {"inventory": "正在扫描应用与软件图标…", "store": "正在读取商店应用清单…", "startup": "正在读取启动入口…", "cleanup": "正在审阅关联目录…", "uninstall":"正在等待卸载程序及其安装助手结束…",
                        "startup-origins": "正在核对启动来源…",
                        "queue-assess": "正在核对队列和厂商声明…",
                        "advanced-evidence": "正在核对高级证据…",
                        "shell-catalog": "正在核对桌面集成…", "shell-backup": "正在备份桌面集成…",
                        "uninstall-store": "正在核对包身份和账户，等待 Windows 卸载结果…",
                        BATCH_RESIDUAL_ACTION: "正在扫描队列中的关联残留…"}.get(action, "正在执行已确认的操作…")
        if action in desktop_account.CHECKS:
            self._check_request = payload["request"]
            self._check_state = "checking" if action == desktop_account.CHECK else "waiting"
            self._status = desktop_account.CHECK_MESSAGES[self._check_state]
        if action==privacy.ACTION:
            self._status=privacy.BUSY
        if action==reminders.ACTION:
            self._status=reminders.BUSY
        if action in disk_events.ACTIONS:
            self._status=disk_events.RUNNING if action==disk_events.OBSERVE else disk_events.QUERYING
        if action == "cache-scan":
            self._status = {"installers": "正在核对安装包…", "organize": "正在检查快捷方式和空文件夹…",
                            "duplicates": "正在按大小和内容检查重复文件…", "downloads": "正在按修改日期审阅下载文件…",
                            "system": "正在扫描临时文件…", "models": "正在核对模型位置…",
                            "managed": "正在读取 Windows 存储类别…"
                            }.get(payload.get("section"), "正在扫描应用缓存…")
        if action == "installer-recycle":
            self._status = "正在复核安装包并移入回收站…"
        if action == "organize-recycle":
            self._status = "正在复核整理项目并移入回收站…"
        if action == "duplicate-recycle":
            self._status = "正在核对所选文件和保留副本…"
        if action == "download-recycle":
            self._status = "正在复核下载文件并移入回收站…"
        if action == "verify-download":
            self._verification_report = {}
            self._verification_status = self._status = "正在核对所选 EXE 的构建渠道和官方校验值…"
        if action in ("ask-local-model",model_service.ACTION):
            self._status = "等待回复…"
        if action in ("recycle-bin-summary", "recycle-bin-empty"):
            self._bin_status = self._status = ("正在读取逐盘占用…" if action == "recycle-bin-summary"
                                               else "正在复核并清空所选磁盘的回收站…")
        if action in ("clipboard-inspect", "clipboard-clear"):
            self._clipboard_status = self._status = ("正在核对剪贴板状态…" if action == "clipboard-inspect"
                                                     else "正在清除当前剪贴板…")
        if action == "maintenance":
            self._status = "正在核对历史安装记录和程序引用…"
        if action == "keyword-search":
            self._status = "正在核对关键词查找范围…"
        if action == "cleanup" and "manualPath" in payload:
            self._status = "正在核对指定目录和历史安装记录…"
        if action == "drivers":
            self._status = "正在读取第三方驱动和设备关联…"
        if action in driver_backups.ACTIONS:
            self._driver_review.report=None
            self._driver_review.changed.emit()
            self._status=driver_backups.VERIFYING if action==driver_backups.VERIFY else driver_backups.EXPORTING
        if action == "app-size":
            self._status = "正在核对安装目录并统计文件大小…"
        if action == "rescue":
            self._status = "正在核对路径、签名与卸载登记…"
        if action in explorer.ACTIONS:
            self._explorer = {}
            self._explorer_status = self._status = "正在核对资源管理器菜单…"
        if action in system_review.ACTIONS:
            self._system_review.started(action,payload["request"])
            self._status=self._system_review.progress
        if action in search_index.ACTIONS:
            self._status=search_index.PROGRESS[action]
            self._index_report=dict(state="loading",message=self._status,action=action,request=payload["request"])
        if action in protection.ACTIONS:
            self._status=protection.PROGRESS[action]
            self._protection=dict(state="loading",message=self._status,action=action)
        if action=="remove-registry" and payload["app"].get("hive")=="LocalMachine":
            self._status="请核对 Windows 授权窗口和本次系统登记。"
        if action == "msi-inspect":
            self._status = "正在读取 Windows Installer 的登记和组件…"
        if action in MSI_OPERATIONS:
            self._status = "正在重新核对产品，等待 Windows Installer 返回…"
        if action in LOCK_JOBS:
            self._status = {"file-locks": "正在查询 Windows 报告的文件占用…", "retry-review": "正在重新核对卸载登记与文件…",
                            "lock-close": "正在重新核对占用并请求关闭…", "lock-end": "正在重新核对占用并结束进程…"}[action]
        if action == "maintenance" and payload.get("section") == "references":
            self._status = "正在核对程序路径、图标和打开方式…"
        if action == "maintenance" and payload.get("section") == "history":
            self._status = "正在核对历史安装目录…"
        if "fileBatch" in payload:
            self._status = "正在复制和校验独立备份，校验成功后才会回收…"
        if action == "restore-files":
            self._status = "正在检查备份和原路径，随后恢复所选目录…"
        if action in ("exclusions", "change-exclusion"):
            self._status = "正在读取排除规则…" if action == "exclusions" else "正在保存排除规则…"
            self._exclusion_status = self._status
            if action == "change-exclusion":
                self._exclusion_transfer_status = ""
        if action in CONFIG_PROGRESS:
            self._set_config_status(CONFIG_PROGRESS[action], payload["scopes"])
            payload["view_path"] = self._inventory_view.path
            payload["apps"] = []
            if "assignments" in payload["scopes"]:
                fields = ("id", "name", "publisher", "view", "version")
                payload["apps"] = [{key: app.get(key, "") for key in fields}
                                   for app in self._all if self._listing_category(app) == "apps"]
        if action == "backup-registry-group":
            self._registry_backup_count = 0
            self._status = f"正在备份关联登记 · 0/{len(payload['registrations'])}"
        job = Job(action, payload, self._session.process)
        job.queued = queued
        job.record = record
        job.journal = self._journal
        if action in ("ask-local-model",model_service.ACTION):
            job.explanation=self._explanation_context
        self._jobs.append(job)
        if job.stop is not None:
            self._scan_job = job
            if action in REVIEW_SCANS:
                job.scope = self._scan_scope(action)
            if action==disk_events.OBSERVE:
                job.signals.snapshot.connect(self._activity_sample)
            job.signals.progress.connect(self._scan_progress)
            job.signals.done.connect(self._scan_done)
        else:
            job.signals.done.connect(self._job_done)
        self.changed.emit()
        QThreadPool.globalInstance().start(job)
        return True

    @Slot(str, object, str)
    def _job_done(self, action, data, error):
        # A late or duplicate reply must not finish a subsequent queue item.
        source = self.sender()
        if any(job.signals is source and job.action == action for job in self._jobs):
            self._completed(action, data, error)

    @Slot(str, object, str)
    def _scan_done(self, action, data, error):
        # A queued reply from an older scan must never finish a newer job of the same kind.
        job = self._scan_job
        if job is not None and self.sender() is job.signals and action == job.action:
            self._completed(action, data, error)

    @Slot(object)
    def _activity_sample(self,sample):
        job=self._scan_job
        if (job and job.action==disk_events.OBSERVE and self.sender() is job.signals
                and self._scope_matches(job) and not job.stop.is_set()):
            self._folder_activity.sample(sample)

    @Slot(str, object, str)
    def _completed(self, action, data, error):
        # Read in parallel, but let the first frame render before replacing the list model.
        if action == "inventory" and "inventoryStarted" in self._startup_timings and "firstFrame" not in self._startup_timings:
            self._startup_inventory_result = (action, data, error)
            return
        finished = self._scan_job if self.scanActive and self._scan_job.action == action else next(
            (job for job in self._jobs if job.action == action), None)
        if finished is not None:
            self._jobs.remove(finished)
            finished.signals.deleteLater()
            if finished is self._scan_job:
                self._scan_job = None
        self._busy = False
        if action in desktop_account.CHECKS:
            # Recheck after the queued signal too. A stale reply cannot open a second prompt.
            request = finished.payload["request"] if finished else None
            if request and request == self._check_request and self._page == 3:
                self._check_request = ""
                state = "failed"
                try:
                    desktop_account.require_account(self._session.process)
                    if not error and desktop_account.valid_result(data, action, request):
                        state = data["state"]
                        if ((state == "elevated") != self.elevatedSession
                                or (state in ("hosted", "approved", "cancelled") and not self.machineActionsAvailable)):
                            state = "failed"
                except PermissionError:
                    pass
                self._account_verified = state != "failed"
                self._check_state = state
                self._status = desktop_account.CHECK_MESSAGES[state]
            else:
                self._status = self._context_status()
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if finished and action in REVIEW_SCANS:
            if not self._scope_matches(finished):
                if action == "cleanup":
                    self._post_uninstall_stage = None
                if action==reminders.ACTION:
                    self._plan.invalidate()
                if action in disk_events.ACTIONS:
                    self._folder_activity.forget()
                self._status = self._context_status()
                self.changed.emit()
                self._load_startup_if_needed()
                return
            if not error and finished.stop.is_set():
                if action==reminders.ACTION or action in disk_events.ACTIONS or action==driver_backups.VERIFY:
                    data["cancelled"]=True
                elif action == BATCH_RESIDUAL_ACTION:
                    # A stop between groups has no partial group. A late stop after
                    # the worker queued success invalidates just the last group.
                    if not data["cancelled"] and data["reports"]:
                        last = data["reports"][-1]
                        if not last["error"]:
                            stop_scan_result(last["data"])
                    data["cancelled"] = True
                else:
                    stop_scan_result(data)
        if action=="queue-assess":
            if finished:
                self._status=self._uninstall_queue.checked(data,error)
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action in driver_backups.ACTIONS:
            if finished:
                cancelled=bool(finished.stop and finished.stop.is_set())
                self._status=self._driver_review.finish(finished.payload["ticket"],data,error,cancelled)
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action in system_review.ACTIONS:
            if self._page==7 and self._maintenance_mode==8:
                self._system_review.finish(action,data,error)
            self._status=self._context_status()
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action in disk_events.ACTIONS:
            if not finished:
                return
            self._status=self._folder_activity.finish(action,data,error,finished.stop.is_set())
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action==reminders.ACTION:
            self._status=self._plan.finish(data,error)
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action==privacy.ACTION:
            request,self._privacy_request=self._privacy_request,None
            self._privacy_report={}
            self._privacy_message=privacy.INVALID_RESULT
            if finished and not error and isinstance(data,dict):
                reply=dict(data)
                scan=reply.pop("scan",{})
                if finished.stop.is_set() or scan.get("cancelled"):
                    self._privacy_message=privacy.CANCELLED
                elif privacy.valid(reply,self._privacy_source,self._privacy_category,request) and self._account_ok(action,{}):
                    self._privacy_report=reply
                    self._privacy_message=""
            self._status=self._privacy_message or privacy.CONTEXT
            self.privacyChanged.emit()
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action in ("ask-local-model",model_service.ACTION):
            # Do not log prompts, replies or details from an untrusted HTTP response.
            remote=action==model_service.ACTION
            self._status=self._context_status()
            if self._explanation_context and (not finished or finished.explanation is self._explanation_context):
                if not self._current_explanation():
                    self.assistantReply.emit(self.ui_text(scan_explanation.STALE),True)
                else:
                    self._status="未取得模型答复" if error else model_service.SENT if remote else "本机模型已回复"
                    allowed=model_service.ERRORS if remote else scan_explanation.MODEL_ERRORS
                    reason=error if error in allowed else model_service.INVALID if remote else scan_explanation.INVALID_REPLY
                    self.assistantReply.emit(self.ui_text(reason) if error else str(data), bool(error))
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action == "inventory":
            self._inventory_incomplete = bool(error) or data.get("warnings") != []
            if error:
                self._usage_inventory()
                if self._category==USAGE_CATEGORY:
                    self._filter()
        if action == "recycle-bin-empty":
            self._recovery_statuses = {}
            self.recoveryStatusesChanged.emit()
        if (action in ACTIVITY_ACTIONS or action=="remove-registry") and isinstance(data, dict):
            error = error or data.get("error", "")
        if action == "recycle" and isinstance(data, dict):
            error = error or data["error"]
            paths = [item["path"] for item in data["items"]]
            self._batch_residuals.recycled(paths)
            if paths and error:
                self._residuals = remaining_rows(self._residuals, paths)
        if action == "recycle" and error:
            submitted = getattr(finished, "payload", {}).get("stamps", {})
            submitted = {**submitted, **getattr(finished, "payload", {}).get("nestedStamps", {})}
            for row in self._residuals:
                if (row.get("selected") and row.get("kind") == "文件夹"
                        and row["path"] in submitted and submitted[row["path"]] == row.get("stamp")):
                    row["selected"] = False
                    if self._batch_identity:
                        self._batch_residuals.remember_selection(self._batch_identity, row, False)
            self.residualsChanged.emit()
        record = getattr(finished, "record", None)
        queued = getattr(finished, "queued", False)
        history_error = ""
        if record:
            try:
                if action != "backup-registry-group":
                    record = self._journal.complete(record, data, error)
            except OSError as failure:
                history_error = "本次结果未写入历史，请核对实际状态：" + str(failure)
            self._history_write_warning = history_error
            if self._page == 5:
                self._load_history()
            if history_error and not queued and not error and action not in ("uninstall-store", "restore-files"):
                self.information.emit(self.ui_text("操作历史"), review_text(history_error, self.ui_text))
                if action in UNINSTALL_JOBS:
                    self._post_uninstall_stage = None
                    self._msi_result = {}
                    self._status = "结果尚未确认。请先检查实际状态，避免重复执行。"
                    self.changed.emit()
                    if data.get("exitCode") == 0:
                        self._submit("inventory")
                    return
        if action in search_index.ACTIONS:
            if (self._index_report and self._page==7 and self._maintenance_mode==4
                    and self._index_report.get("action")==action):
                scope=dict(desktopSid=self._session.process,request=self._index_report.get("request"))
                if error or not search_index.valid_report(data,action,scope):
                    text=error if error in (desktop_account.BLOCKED,protection.NOT_HOSTED) else search_index.INVALID
                    self._index_report=dict(state="error",message=text)
                else:
                    self._index_report=data
            self._status=self._context_status()
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action in protection.ACTIONS:
            if self._protection and self._page==5 and self._recovery_only:
                if error:
                    text=protection.STATUS["unknown"] if action==protection.CREATE else protection.INVALID
                    if error in (desktop_account.BLOCKED,protection.NOT_HOSTED):
                        text=error
                    self._protection=dict(state="error",message=text,action=action)
                else:
                    self._protection=data
            self._status=self._context_status()
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action=="remove-registry" and not error and isinstance(data,dict) and data.get("cancelled"):
            self._status=data["message"]
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action in SPACE_RECYCLES | REGISTRY_CHANGES and not error and isinstance(data, dict):
            data = data["message"]
        if action in LOCK_JOBS:
            self._lock_review.completed(action, data, error or history_error, getattr(finished, "payload", {}))
            if not self._busy:
                self._status = self._context_status()
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if finished and finished.payload.get("fromRetry"):
            self._lock_review.invalidate_retry()
        if queued and action == "uninstall":
            self._uninstall_queue.uninstall_finished(data, history_error or error, record)
            if not self._busy:
                self._status = self._uninstall_queue.feedback.split("\n", 1)[0]
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if queued and action == "inventory" and error:
            self._uninstall_queue.inventory_finished(None, error)
            self._status = self._uninstall_queue.feedback
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if action == BATCH_RESIDUAL_ACTION:
            self._batch_residuals.finished(data, error)
            self._status = self._context_status()
            self.changed.emit()
            self._load_startup_if_needed()
            return
        if error:
            self._post_uninstall_stage = None
            if action=="inventory":
                self._launch_path = ""
            if action in explorer.ACTIONS:
                self._explorer = {}
                self._explorer_status = explorer.INVALID
            if action == "restore" and finished:
                for entry in self._startup:
                    if entry.get("disabled") and entry.get("record") == finished.payload["item"].get("record"):
                        entry.update(manage=False, backupStatus="unknown", state="无法核验")
                self.startupsChanged.emit()
            if action == "cleanup":
                self._freeze_cleanup("扫描失败 · 上次结果仅供查看" if self._residuals else "扫描失败")
            if action=="remove-registry" and not (finished and finished.payload.get("tracking")):
                self._freeze_cleanup("需重新扫描")
            if error == desktop_account.BLOCKED:
                self._account_verified = False
                self._check_request, self._check_state = "", "failed"
            if action in MSI_OPERATIONS or action == 'msi-inspect':
                self._msi_result = {}
            if action == "startup":
                self._startup_recovery_record = None
                self._startup = []
                self._startup_index = -1
                self._index_startup_backups()
                self._startup_incomplete = True
                self.startupsChanged.emit()
            if action == "startup-origins":
                self._set_origins({"items": [], "gaps": ["failed"]})
            if action=="advanced-evidence":
                self._advanced = {"items":[],"gaps":["failed"]}
                self.advancedChanged.emit()
            if action in ("shell-catalog","shell-backup"):
                self._shell_catalog.reset(["failed"])
            self._last_error=error
            self._lock_error = record if record and action in ("uninstall", "msi-uninstall", "recycle") else {}
            self._status='卸载未完成，未启动残留清理。' if action=='uninstall' else '操作未完成，详情见提示；可刷新后重试。'
            title={'recycle':'移入回收站未完成','restore-files':'恢复目录未完成','uninstall':'卸载未完成','uninstall-store':'商店应用卸载未完成','inventory':'应用清单读取失败','startup':'启动项读取失败','store':'商店应用读取失败','rescue':'无法定位软件'}.get(action,'操作未完成')
            if action == "verify-download":
                self._verification_report = {}
                self._verification_status = error
                title = "官方 EXE 校验未通过"
            if action in ("recycle-bin-summary", "recycle-bin-empty"):
                self._recycle_bins = []
                self._recycle_account = ""
                self._bin_status = "请重新读取回收站占用。"
                title = "回收站操作未完成"
            if action in ("clipboard-inspect", "clipboard-clear"):
                self._clipboard_status = error
                title = "剪贴板操作未完成"
            if action in ("cache-recycle", "installer-recycle", "organize-recycle", "duplicate-recycle", "download-recycle"):
                self._clear_cache_results()
                self.cachesChanged.emit()
                if action == "installer-recycle":
                    title = "安装包回收未完成"
                if action == "organize-recycle":
                    title = "文件整理未完成"
                if action == "duplicate-recycle":
                    title = "重复文件回收未完成"
                if action == "download-recycle":
                    title = "下载文件回收未完成"
            if action in ("exclusions", "change-exclusion"):
                self._exclusion_status = "排除规则操作未完成，请查看错误详情。"
            if action in CONFIG_PROGRESS:
                title = {"export-config":"配置导出未完成","preview-undo-config":"无法核对配置差异",
                         "undo-config":"配置撤回未完成"}.get(action,"配置导入未完成")
                self._set_config_status(title, finished.payload["scopes"])
                if action in CONFIG_WRITES:
                    if "scanExclusions" in finished.payload["scopes"]:
                        self._exclusion_rules = None
                        self._refresh_exclusion_results()
                    if self._page==5:
                        self._load_history()
            if action in ("maintenance", "remove-reference", "shell-review", "shell-change", "drivers", "keyword-search"):
                self._maintenance_rows = []
                self._maintenance_notice = ""
                self._maintenance_message = "操作未完成，可重新扫描"
            if action == "space-recycle":
                title = "移入回收站未完成"
            known_error = error == desktop_account.BLOCKED or (error in UI_LABELS and (
                action in explorer.ACTIONS or action in ("disable","restore","shell-catalog","shell-backup","remove-registry","drivers","remove-reference") or
                action in MSI_OPERATIONS or action in ("msi-inspect", "rescue", "space-recycle", "uninstall")))
            display_error = self.ui_text(error) if known_error else error
            if action == "verify-download":
                display_error = verification_text(error, self.ui_text)
            if action in ("restore-files", "recycle", "cleanup"):
                display_error = review_text(error, self.ui_text)
            if action in SPACE_RECYCLES or action in PERMANENT_ACTIONS or action in (
                    "cache-scan", "recycle-bin-summary", "clipboard-inspect"):
                display_error = storage_text(error, self.ui_text) or review_text(error, self.ui_text)
            if isinstance(data, dict) and data.get("unverified"):
                self._status = "结果尚未确认。请先检查实际状态，避免重复执行。"
                display_error = self.ui_text(self._status) + "\n\n" + display_error
            if history_error:
                display_error += "\n\n" + review_text(history_error, self.ui_text)
            self.operationFailed.emit(self.ui_text(title), display_error)
            self.changed.emit()
            return
        interruption = ""
        scan = data.get("scan", {}) if isinstance(data, dict) else {}
        reason = ""
        if scan.get("cancelled"):
            reason = scan.get("reason") or "已取消"
        elif action == "cleanup" and not data.get("inventoryComplete", True):
            reason = "清单读取不完整"
        elif action == "shell-catalog" and data.get("gaps"):
            reason = "部分记录未能读取"
        elif action in ("maintenance", "shell-review", "drivers") and data.get("warnings"):
            reason = "部分记录未能读取"
        elif action == "keyword-search" and data.get("limit"):
            lock_scan_rows(data["items"])
        if reason:
            rows = data["items"]
            lock_scan_rows(rows)
            interruption = f"{reason} · 停在「{scan['stage']}」" if scan.get("stage") and scan.get("cancelled") else reason
            interruption += f" · 保留 {len(rows)} 项部分结果，仅供查看" if rows else " · 暂无已核验结果"
        if action in CONFIG_PROGRESS:
            if "rules" in data:
                self._exclusion_rules = data["rules"]
                self._exclusion_status = ""
                self._exclusion_transfer_status = ""
                self._refresh_exclusion_results()
            if "view" in data:
                self._inventory_view.state = data["view"]
                self._filter()
            self._set_config_status(data["status"], finished.payload["scopes"])
            if data.get("warning"):
                self._last_error = data["warning"]
                self.operationFailed.emit(self._status, self._last_error)
            if action in ("preview-config","preview-undo-config") and data.get("revision"):
                undo = action=="preview-undo-config"
                name = finished.payload["filename"]
                if not undo or (self._page==5 and self.selectedHistory.get("id")==name):
                    self._config_review = dict(undo=undo,receipt=data.get("receipt",False),caption=data["caption"],
                                               skipped=data.get("skipped",0),changes=data["changes"])
                    self.configReviewChanged.emit()
                    self._confirm("undo-config" if undo else "import-config",
                                  self.ui_text("核对配置差异" if undo else "核对配置变更"),"",filename=name,
                                  scopes=finished.payload["scopes"],revision=data["revision"])
                    if not self._pending:
                        self._close_config_review()
            if action in CONFIG_WRITES and self._page==5:
                self._selected_history = data.get("operation","")
                self._load_history()
        elif action in ("exclusions", "change-exclusion"):
            rules = data if action == "exclusions" else data["rules"]
            if (rules != self._exclusion_rules and (self._exclusion_rules is not None or rules["paths"] or rules["keys"])
                    or data.get("changed")):
                self._refresh_exclusion_results()
            self._exclusion_rules = rules
            if action == "change-exclusion" and finished:
                adding = finished.payload["operation"] == "add"
                if data["changed"]:
                    self._exclusion_status = "已添加排除规则" if adding else "已移除排除规则"
                    if adding:
                        self.exclusionAdded.emit()
                else:
                    self._exclusion_status = "此规则已存在" if adding else "此规则已移除"
            else:
                self._exclusion_status = ""
            self._status = self._context_status()
        elif action == "inventory":
            self._all = data["apps"]
            self._inventory_complete = data.get("warnings") == []
            for a in self._all:
                a["iconUrl"] = QUrl.fromLocalFile(a["icon"]).toString()
            listing_warning = ""
            try:
                self._hidden_listings.load()
                self._usage_hidden_ready = True
            except (OSError, ValueError):
                listing_warning = " · 无法读取隐藏条目记录"
                self._usage_hidden_ready = False
            self._usage_inventory()
            self._filter()
            warn = len(data.get("warnings", []))
            self._status = self._context_status() + (f" · {warn} 项读取受限" if warn else "") + listing_warning
            if data.get("timelineWarning"):
                self._status += " · " + data["timelineWarning"]
            self.loaded.emit()
            if self.msiPage and self._msi_target:
                current = next((app for app in self._all if app['id'] == self._msi_target['id'] and app.get('msiProduct')), {})
                if current.get('registryRevision') != self._msi_target.get('registryRevision') or not current:
                    self._msi_result = {}
                self._msi_target = current
                if finished and finished.payload.get('msi_recheck') and current:
                    self._inspect_msi(current)
                    return
                self._status = self._context_status()
            if queued:
                self._uninstall_queue.inventory_finished(data, "")
                if not self._busy:
                    self._status = self._uninstall_queue.feedback
                self.changed.emit()
                self._load_startup_if_needed()
                return
            if finished and finished.payload.get("refreshStore") and self._page == 0 and self.crossCategoryApps:
                self._submit("store")
        elif action == "app-size":
            if finished:
                key = tuple(finished.payload[name] for name in ("id", "location", "version"))
                detail = "共享目录" if data["shared"] else "登记安装目录"
                if data["reason"] or data["skipped"]:
                    detail += " · 部分统计"
                if data.get("excluded"):
                    detail += f" · 排除 {data['excluded']} 项"
                label = size_text(data["total"]) + " · " + detail
                self._app_measurements[key] = label
                self._status = "目录逻辑大小：" + label
        elif action in explorer.ACTIONS:
            self._explorer = data
            self._explorer_status = self._status = explorer.DONE.get(action,"已核对资源管理器菜单")
            if action in explorer.WRITES:
                self._shell_catalog.reset()
        elif action == "rescue":
            icons = {app["id"]: app.get("iconUrl", "") for app in self._all}
            self._rescue = data
            self._rescue_path = data["input"]
            self.rescueInputChanged.emit(self._rescue_path)
            for row in data["items"]:
                row["iconUrl"] = icons.get(row["app"]["id"], "")
                row["website"] = product_url(row["app"].get("website", "")).toString()
            self._status = self._context_status()
        elif action == "msi-inspect":
            self._msi_result = data
            self._status = self._context_status()
        elif action in ('store', 'uninstall-store'):
            inventory = data if action == 'store' else data['inventory']
            self._store = inventory['apps'] if inventory is not None else []
            self._store_loaded = inventory is not None
            self._store_account_verified = bool(inventory and inventory.get('accountVerified'))
            self._filter()
            if action == 'uninstall-store':
                self._status = data['message']
                title = '商店应用已卸载' if data['verified'] else '商店应用结果待核对'
                note = review_text(history_error, self.ui_text) if history_error else "可在「操作与恢复」查看本次记录。"
                self.information.emit(title, self._status + "\n\n" + note)
        elif action == "startup-origins":
            self._set_origins({"items": data["items"], "gaps": data.get("gaps", []),
                               "stopped": reason})
            self._status = self._context_status()
        elif action == "startup":
            previous = self.startupSelected
            self._startup = data["items"]
            self._startup_incomplete = bool(data.get("warnings"))
            self._startup_loaded = True
            self._startup_index = -1
            wanted = self._startup_recovery_record
            self._startup_recovery_record = None
            self._index_startup_backups()
            if wanted and self._page == 2:
                matches = [index for index, item in enumerate(self._startup) if item.get("disabled")
                           and item.get("record") and Path(item["record"]) == wanted]
                if len(matches) == 1:
                    self._startup_index = matches[0]
                    if not self._selected_backup():
                        self._startup_index = -1
                else:
                    self.information.emit(self.ui_text("找不到这份启动项备份"),
                                          self.ui_text("备份可能已恢复、移除或无法读取。请核对启动管理中的当前状态。"))
            elif (self._page == 2 and not self._startup_backups and previous.get("name")
                  and not previous.get("disabled")):
                fields = ("kind", "path", "source", "scope", "name", "command")
                matches = [index for index, item in enumerate(self._startup) if not item.get("disabled")
                           and all(item.get(key) == previous.get(key) for key in fields)]
                if len(matches) == 1:
                    self._startup_index = matches[0]
            focus=self._entry_review.focus(self._startup)
            if focus is not None:
                self._startup_index=focus
            self.startupsChanged.emit()
            self._status = self._context_status()
        elif action=="advanced-evidence":
            self._advanced=dict(items=data["items"],origin=data.get("origin","unknown"),
                                installer=data.get("installer","none"),gaps=data.get("gaps",[]),stopped=reason)
            self.advancedChanged.emit()
            if any(gap in ("changed","inventory") for gap in self._advanced["gaps"]):
                self._freeze_cleanup("需重新扫描")
            self._status=self._context_status()
        elif action == "cleanup":
            for row in data["items"]:
                row["selected"] = False
            if data.get("manualPath"):
                path = data["manualPath"]
                self._target = {"manualPath": path, "location": path, "historyId": data["historyId"],
                                "name": data["historyName"] or Path(path).name or path}
            if self._batch_identity:
                self._batch_residuals.use_live_results(self._batch_identity, data)
            self._residuals = data["items"]
            self._registry_anchor = None if interruption else data.get("registryAnchor")
            self._residuals_scanned = True
            self._residual_preview_partial = data.get("filePreviewPartial", False)
            self._residual_interruption = interruption
            self.residualsChanged.emit()
            self._status = self._context_status()
        elif action == "keyword-search":
            self._maintenance_rows = data["items"]
            if not interruption and not data.get("limit"):
                registration_ids = {app["id"].casefold() for app in self._all if not app.get("readOnly")}
                registration_ids.update(
                    f"CurrentUser/Registry32/{app['key']}".casefold() for app in self._all
                    if app.get("sharedUserRecord") and not app.get("readOnly"))
                for row in self._maintenance_rows:
                    if row.get("directory"):
                        row["searchReview"] = "审阅目录"
                    elif f"{row.get('hive')}/{row.get('view')}/{row.get('key')}".casefold() in registration_ids:
                        row["searchReview"] = "审阅软件"
            details = [f"上次查找「{self._keyword_request.get('query', '')}」· {len(self._maintenance_rows)} 条命中"]
            if data.get("count") is not None:
                details.append(f"检查 {data['count']:,} 项")
            if data.get("excluded"):
                details.append(f"排除 {data['excluded']:,} 项")
            if data.get("skipped"):
                details.append(f"跳过 {data['skipped']:,} 项（链接或无法遍历）")
            self._maintenance_notice = interruption or data.get("limit") or (
                "" if self._maintenance_rows else "当前没有命中结果")
            self._maintenance_message = " · ".join(details)
            self._status = self._maintenance_message
        elif action == "shell-catalog":
            self._shell_catalog.receive(data, reason)
            self._maintenance_message = self._status = interruption or "已核对桌面集成"
        elif action == "shell-backup":
            self._maintenance_message = self._status = "已保存桌面集成备份"
            self.information.emit(self.ui_text("已保存桌面集成备份"), data["archive"])
        elif action in ("maintenance", "shell-review", "drivers"):
            self._maintenance_rows = data["items"]
            if action=="maintenance" and self._maintenance_mode==6:
                for row in self._maintenance_rows:
                    row["canReview"] = False
                    row["canRemove"] = removable_reference(row)
            self._maintenance_notice = interruption
            self._maintenance_message = (f"可处理 {self.maintenanceActionCount} 项"
                                         if self.maintenanceActionCount else "没有可处理的项目")
            if self.maintenanceDiagnosticCount:
                self._maintenance_message += f" · {self.maintenanceDiagnosticCount} 项可查看诊断"
            if data.get("ignored", 0):
                self._maintenance_message += f" · 已略过 {data['ignored']} 条正常图标登记"
            self._maintenance_diagnostics = bool(self._maintenance_rows) and not self.maintenanceActionCount
            if interruption:
                self._maintenance_message = interruption
            elif action=="drivers":
                self._maintenance_message="驱动包核对已完成"
            self._status = self._maintenance_message
        elif action in ("remove-reference", "shell-change"):
            if finished and action == "shell-change":
                self._maintenance_rows = [r for r in self._maintenance_rows
                                          if r["path"] != finished.payload["path"]]
            elif finished:
                self._maintenance_rows = [r for r in self._maintenance_rows
                    if not (r["kind"] == finished.payload.get("referenceKind","App Paths") and r["canRemove"]
                            and r["name"] == finished.payload["name"] and r["revision"] == finished.payload["revision"])]
            self._maintenance_diagnostics = bool(self._maintenance_rows) and not self.maintenanceActionCount
            self._maintenance_message = "已备份并移除 1 条登记"
            self._status = str(data)
        elif action == "tracking-recycle":
            self._status = str(data)
            self.information.emit(self.ui_text("安装跟踪"),self.ui_text(self._status))
        elif action == "space-recycle":
            self._status = str(data)
            self._space.scan(self._space.path)
        elif action == "verify-download":
            self._verification_report = data
            self._verification_status = self._status = data["status"]
            self.changed.emit()
            self.verificationReady.emit()
        elif action == "recycle-bin-summary":
            self._recycle_account = data["account"]
            self._recycle_bins = data["items"]
            readable = [row for row in self._recycle_bins if row["readable"]]
            total = size_text(sum(row["bytes"] for row in readable))
            count = sum(row["count"] for row in readable)
            self._bin_status = f"已读取 {len(readable)} 个磁盘 · {count:,} 项 · {total}" if readable else "暂无可读取的回收站占用。"
            unavailable = len(self._recycle_bins) - len(readable)
            if unavailable:
                self._bin_status += f" · {unavailable} 个磁盘无法读取"
            self._status = self._bin_status
        elif action == "recycle-bin-empty":
            row = data["item"]
            self._recycle_bins = [row if item["root"] == row["root"] else item for item in self._recycle_bins]
            self._bin_status = self._status = data["message"]
        elif action == "clipboard-inspect":
            self._clipboard_status = self._status = "等待确认" if data["hasContent"] else "当前剪贴板没有内容。"
            if data["hasContent"]:
                self._confirm("clipboard-clear", self.ui_text("清除当前剪贴板？"),
                              self.ui_text("确认后，当前复制的文本、图片或文件等内容将无法继续粘贴。")
                              + "\n\n" + self.ui_text("Windows 剪贴板历史可用 Win+V 管理。"),
                              account=data["account"], sequence=data["sequence"])
        elif action == "clipboard-clear":
            self._clipboard_status = self._status = ("已清除当前剪贴板。" if data["cleared"]
                                                     else "当前剪贴板没有内容。")
        elif action == "cache-scan":
            self._caches = data["items"]
            self._cache_locked = bool(interruption)
            section = self._cache_section()
            if section in ("system","managed"):
                for row in self._caches:
                    if row.get("managed"):
                        state=row["managed"]["state"]
                        row.update(canClean=False,selected=False,canBrowse=False)
                        if state!="ready":
                            row["reason"]=windows_storage.STATES[state]
            if section == "models":
                for row in self._caches:
                    if row.get("modelInfo"):
                        row["modelRole"] = model_families.KINDS[row["modelInfo"]["kind"]]
            if section in cache_rules.SECTIONS:
                applied = data.get("ruleSet")
                self._cache_applied = {}
                self._cache_path = self._cache_roots.get(section,"")
                if cache_rules.matches(applied,section,self.cacheRuleSelection):
                    self._cache_applied = dict(applied,rules=list(applied["rules"]))
                elif not interruption:
                    self._cache_locked = True
                    for row in self._caches:
                        row.update(canClean=False,selected=False)
                    interruption = cache_rules.MISMATCH
            rules = CACHE_RULES.get(self._cache_section(), ())
            if rules:
                labels = {key: label for key, label, _ in rules}
                order = {key: index for index, key in enumerate(labels)}
                self._caches.sort(key=lambda row: order.get(row.get("rule"), len(order)))
                for row in self._caches:
                    row["group"] = row.get("rule", "")
                    row["groupTitle"] = labels.get(row["group"], "")
            self._caches_scanned = True
            self._cache_interruption = interruption or data.get("note", "").strip()
            if rules or self._cache_section() == "models":
                self._summarize_cache(data.get("coverage", []), bool(interruption))
                if self._cache_coverage and not self._cache_interruption:
                    self._cache_interruption = "部分范围未统计"
            self.cachesChanged.emit()
            label = {"models": "模型族或数据组", "installers": "安装包", "organize": "快捷方式或空文件夹",
                     "duplicates": "重复文件路径", "downloads": "下载文件"}.get(self._cache_section(), "缓存或数据目录")
            self._status = self._cache_interruption or (self._context_status() if section=="managed"
                                                        else f"共发现 {len(self._caches)} 个{label}")
        elif action == "cache-recycle":
            self._clear_cache_results()
            self.cachesChanged.emit()
            self._status = str(data)
        elif action in ("installer-recycle", "organize-recycle") and finished:
            recycled = {item["path"] for item in finished.payload["items"]}
            self._caches = [row for row in self._caches if row["path"] not in recycled]
            self._cache_interruption = ""
            self.cachesChanged.emit()
            self._status = str(data)
        elif action in ("duplicate-recycle", "download-recycle"):
            self._clear_cache_results()
            self.cachesChanged.emit()
            self._status = str(data) + "请重新扫描查看剩余文件。"
        elif action in MSI_OPERATIONS or action == 'uninstall':
            code = data.get('exitCode')
            if action in MSI_OPERATIONS:
                self._msi_result = {}
            if action in ('uninstall', 'msi-uninstall') and code == 0 and data.get('canReview'):
                self._uninstall_target.update(review_metadata(data))
                self._set_cleanup_target(self._uninstall_target)
                self._cleanup_group = record.get("group", record["id"]) if record else ""
                self._post_uninstall_stage = 'scanning'
                self._submit('cleanup', app=self._target)
                return
            if action in MSI_OPERATIONS:
                state, self._status = msi_outcome(action, data)
                message = review_text(self._status, self.ui_text)
                if state == '失败':
                    self._last_error = self._status
                    self._lock_error = record if record and action == 'msi-uninstall' else {}
                    self.operationFailed.emit(self.ui_text(TRACKED[action] + '未完成'), message)
                else:
                    self.information.emit(self.ui_text(TRACKED[action]) + ' · ' + self.ui_text(state), message)
                self.changed.emit()
                if code == 0:
                    self._submit('inventory')
                self._load_startup_if_needed()
                return
            if code not in (0,1602,1641,3010):
                self._lock_error = record or {}
                self._last_error = "\n\n".join((
                    self._uninstall_target.get("name") or self.ui_text("此软件"),
                    self.ui_text("卸载程序返回错误代码：{code}").format(code=code),
                    self.ui_text("未启动残留清理。请查看原卸载器的提示。")))
                self.operationFailed.emit(self.ui_text("卸载未完成"), self._last_error)
            if code in (1641, 3010):
                self._status = '卸载程序提示需要重启。请重启后再核对清单和审阅残留。'
            elif code == 1602:
                self._status = '卸载已取消，未启动清理。'
            elif code == 0:
                self._status = '卸载程序已结束，但尚未确认软件移除。可稍后刷新清单。'
            else:
                self._status = f'卸载程序返回错误代码 {code}，未启动清理。'
        elif action == "backup-registry-group":
            self._status = data["message"]
            self.information.emit(self.ui_text("关联登记备份结果"), review_text(self._status, self.ui_text)
                                  + "\n\n" + self.ui_text("逐项结果见「卸载历史」。"))
            if data.get("state") == "完成":
                self.registryBackupSucceeded.emit()
        else:
            self._status = data["message"] if action in ("recycle", "remove-registry", "disable") and isinstance(data, dict) else str(data)
        if action == "restore-files":
            message = review_text(self._status, self.ui_text)
            if history_error:
                message += "\n\n" + review_text(history_error, self.ui_text)
            self.information.emit(self.ui_text("目录恢复完成"), message)
        self.changed.emit()
        if action=="inventory" and self._launch_path:
            path,self._launch_path=self._launch_path,""
            if self._rescue_path==path:
                self._locate_input(lambda:path)
            return
        if action == 'cleanup' and self._post_uninstall_stage == 'scanning':
            self._post_uninstall_stage = 'refreshing'
            self._submit('inventory')
            return
        if action == 'inventory' and self._post_uninstall_stage == 'refreshing':
            self._post_uninstall_stage = None
            name = self._uninstall_target.get('name', '此软件')
            folders = sum(x['kind'] == '文件夹' for x in self._residuals)
            keys = sum(x['kind'] == '注册表' and x['canClean'] for x in self._residuals)
            result = review_text(self._residual_interruption, self.ui_text) or self.ui_text(
                "发现 {folders} 个关联目录、{keys} 条孤立卸载记录。").format(folders=folders, keys=keys)
            self._confirm('show-cleanup', self.ui_text("查看“{name}”的关联残留？").format(name=name),
                          "\n\n".join((self.ui_text("卸载程序已结束，清单已刷新。"), result,
                                       self.ui_text("打开残留审阅后可核对结果。"))), app=dict(self._uninstall_target))
        if action in ("disable", "restore"): self._submit("startup")
        elif action == "recycle":
            if self._target.get("historyId"):
                self._set_cleanup_target({})
                self._maintenance_view = True
                self._maintenance_rows = []
                self._maintenance_message = "清理完成，可重新扫描"
                self.changed.emit()
            else:
                self._submit("cleanup", app=self._target)
        elif action == "remove-registry":
            if finished:
                identity = finished.payload["app"]["id"].casefold()
                self._all = [app for app in self._all if app["id"].casefold() != identity]
                self._usage_inventory()
                self._filter()
                self._status = data["message"] if isinstance(data, dict) else str(data)
                if self._target.get("id", "").casefold() == identity:
                    self._residuals = [item for item in self._residuals if item["kind"] != "注册表"]
                    self._registry_anchor = None
                    self.residualsChanged.emit()
            self.changed.emit()
        self._load_startup_if_needed()

    def _confirm(self, action, title, message, **payload):
        if self._busy or self._uninstall_queue.running: return
        if not self._account_ok(action, payload):
            return
        self._pending = (action, payload)
        self.changed.emit()
        self.confirmation.emit(title, message)

    @Slot()
    def accept(self):
        pending, self._pending = self._pending, None
        self._close_config_review()
        if pending and pending[0]=="undo-config" and (
                self._page!=5 or self.selectedHistory.get("id")!=pending[1]["filename"] or not pending[1].get("picks")):
            self.changed.emit()
            return
        if pending and not self._account_ok(*pending):
            if pending[0] in driver_backups.ACTIONS:
                self._driver_review.approval=None
            if pending[0] in system_review.ACTIONS:
                self._system_review.forget()
            self._protection_approval=None
            self._index_approval=None
            return
        if pending and pending[0] == desktop_account.CONSENT:
            self._check_request = pending[1]["request"]
            if not self._submit(pending[0], **pending[1]):
                self._check_request = ""
                self.changed.emit()
            return
        if pending and pending[0] in explorer.WRITES and (
                self._page!=3 or pending[0]!=explorer.available(self._explorer) or
                self._explorer.get("revision")!=pending[1]["revision"]):
            self.changed.emit()
            return
        if pending and pending[0] in disk_events.ACTIONS:
            self._folder_activity.confirm(pending[0],pending[1].get("request"))
            self.changed.emit()
            return
        if pending and pending[0]==reminders.ACTION:
            self._plan.confirm(pending[1])
            self.changed.emit()
            return
        if pending and pending[0]==privacy.ACTION:
            self._forget_privacy()
            self._privacy_request=pending[1]["request"]
            if not self._submit(privacy.ACTION,**pending[1]):
                self._privacy_request=None
                self.changed.emit()
            return
        if pending and pending[0] in ("tracking-launch","tracking-discard"):
            self._tracking.confirmed(pending[0],pending[1]["session"])
            return
        if pending and pending[0]=="tracking-export":
            self._tracking_logs.confirmed(pending[1]["token"])
            return
        if pending and pending[0]=="tracking-action":
            self._tracking.acceptAction(pending[1]["token"])
            return
        if pending and pending[0] == "cache-recycle":
            request = pending[1]
            if (not self._current_cache_rules() or self.cacheRuleVersion != request.get("ruleVersion")
                    or request.get("section") != self._cache_section() or request.get("rules") != self.cacheRuleSelection
                    or request.get("custom") != self._cache_path
                    or request.get("paths") != [r["path"] for r in self._caches if r["selected"] and r["canClean"]]):
                self._reject_cache_scope()
                return
        if pending and pending[0] == "shell-backup" and not self._shell_catalog.reviewed(pending[1]):
            self.information.emit(self.ui_text("桌面集成"), self.ui_text("核验结果已变化，请重新核对。"))
            return
        if pending and pending[0] == "restore-files":
            checked = pending[1].pop("_checked", None)
            if checked is not self._recovery_statuses or checked.get("record") != self.selectedHistory.get("id"):
                self.information.emit(self.ui_text("恢复中心"), self.ui_text("核验结果已变化，请重新核对。"))
                return
        if pending and pending[0] == "restore" and (
                not self.startupCanChange or self.startupSelected != pending[1]["item"]):
            self.information.emit(self.ui_text("启动管理"), self.ui_text("核验结果已变化，请重新核对。"))
            return
        if pending and pending[0] == "uninstall" and not pending[1].get("fromRetry"):
            if not self._check_uninstall_target(**pending[1]):
                return
        if pending and pending[0] == "start-uninstall-queue":
            self._uninstall_queue.start_confirmed(pending[1]["items"],pending[1].get("options",(False,False)))
            return
        if pending and pending[0] == "hide-listing":
            app = self._hideable_listing(pending[1]["app"])
            if app:
                self._change_listing_visibility(app, True)
            else:
                self.information.emit("清单条目已变化", "请刷新清单后再试。")
            return
        if pending and pending[0] == 'show-cleanup':
            self._target = pending[1]['app']
            self._maintenance_view = False
            self.navigate(1)
            return
        if pending: self._submit(pending[0], **pending[1])

    @Slot()
    def acceptWithBackup(self):
        if self.confirmCanBackup:
            self._pending[1]["backupFiles"] = True
            self.accept()

    @Slot()
    def cancel(self):
        self._close_config_review()
        if self._pending and self._pending[0] == desktop_account.CONSENT:
            self._check_request, self._check_state = "", "cancelled"
        self._driver_review.approval=None
        self._system_review.approval=None
        self._protection_approval = None
        self._index_approval = None
        if self._pending and self._pending[0]=="undo-config":
            self._set_config_status("未撤回任何配置。",self._pending[1]["scopes"])
        if self._pending and self._pending[0]=="tracking-action":
            self._tracking._review = None
        if self._pending and self._pending[0] == "import-config":
            self._set_config_status("已取消导入，未更改配置。", self._pending[1]["scopes"])
        if self._pending and self._pending[0] == "clipboard-clear":
            self._clipboard_status = self._status = "已取消清除剪贴板。"
        self._pending = None
        self.changed.emit()

    @Slot()
    def saveSpaceSnapshot(self):
        if not self._busy:
            self._space.saveSnapshot()

    @Slot()
    def copyErrorDetails(self):
        QGuiApplication.clipboard().setText(getattr(self,'_last_error',''))

    @Slot()
    def uninstall(self):
        if self._busy or self._pending or self._uninstall_queue.running:
            return
        self._choose_uninstall(self._selected)

    def _can_uninstall_from_list(self, app):
        if app.get("readOnly") is not False:
            return False
        if app.get("category") == "store":
            return self._store_account_verified and bool(app.get("storeAccount"))
        return self._listing_category(app) == "apps" and desktop_ready(app)

    @Slot(str)
    def uninstallFromList(self, identity):
        if self._busy or self._pending or self._page != 0 or self.queuePage or self._uninstall_queue.running or self._uninstall_queue.selecting:
            return
        app = next((row for row in self._filtered if row["id"] == identity), None)
        if app and self._can_uninstall_from_list(app):
            self._choose_uninstall(app)

    def _choose_uninstall(self, a):
        if a.get('category') == 'store':
            if a.get('storeAccount') and a.get('readOnly') is False:
                notice = self.ui_text("Windows 将为当前登录账户移除此应用，该账户的应用数据可能一并删除。")
                details = self.ui_text("软件包：{package}\n版本：{version}").format(package=a["id"], version=a["version"])
                self._confirm('uninstall-store', self.ui_text("卸载 {name}？").format(name=a["name"]),
                              notice + "\n\n" + details, app=dict(a))
            else:
                self.openStoreSettings()
            return
        self._confirm_uninstall(a)

    @Slot()
    def openStoreSettings(self):
        if not self._busy:
            try:
                os.startfile('ms-settings:appsfeatures')
            except OSError as error:
                self.operationFailed.emit('无法打开 Windows 设置', str(error))

    def _check_uninstall_target(self, app, fromRescue=False):
        # Rescue has its own fresh inventory. History retries use a separate
        # account, reboot and file-lock check in the engine.
        if fromRescue:
            incomplete = self._rescue.get("complete") is not True
            rows = [item["app"] for item in self._rescue.get("items", []) if item["canUninstall"]]
        else:
            incomplete, rows = self._inventory_incomplete, self._all
        if not incomplete and desktop_ready(app):
            current = registration_index(rows).get(app["id"].casefold())
            if matches_confirmation(current, app):
                return True
        reason = ("软件清单读取不完整，请刷新后再试。" if incomplete else
                  "卸载登记已变化或无法核对，请刷新后重新选择软件。")
        self.information.emit(self.ui_text("未启动卸载"), self.ui_text(reason))
        self.changed.emit()
        return False

    def _confirm_uninstall(self, a, **context):
        if self._pending or not a or a.get("readOnly") or not a.get("command"):
            return
        if not self._check_uninstall_target(a, **context):
            return
        details = self.ui_text("发布者　{publisher}\n版本　{version}\n登记来源　{view}\n{source}").format(**a)
        self._confirm("uninstall", self.ui_text("卸载 {name}？").format(name=a["name"]),
                      self.ui_text("将启动此软件自带的卸载程序。后续选项由你确认。")
                      + "\n\n" + details + "\n\n" + a["command"], app=dict(a), **context)

    @Slot()
    def copyCommand(self):
        if self._selected:
            QGuiApplication.clipboard().setText(self._selected["command"])
            self._status = "已复制卸载命令"
            self.changed.emit()

    @Slot()
    def openFolder(self):
        location = self._selected.get("location", "")
        try:
            if location and Path(location).is_dir():
                os.startfile(location)
                return
            self._status = "此应用没有提供可用的安装位置"
        except OSError as error:
            self._status = "无法打开安装目录：" + str(error)
        self.changed.emit()

    @Slot()
    def measureApp(self):
        app = self._selected
        if not self._busy and app.get("id") and app.get("location") and app.get("category") != "store":
            self._submit("app-size", id=app["id"], location=app["location"], version=app["version"])

    @Slot()
    def openProductWebsite(self):
        self._open_product_website(self._selected.get("website", ""))

    @Slot(str, result="QVariantMap")
    def vendorGuides(self, origin):
        app = None
        if origin == "details" and self._page == 0:
            app = self._selected
        elif origin == "rescue" and self._can_locate():
            app = self.rescueSelected.get("app")
        return vendor_guides.catalog(app)

    @Slot(str, result=bool)
    def openVendorGuide(self, key):
        website = vendor_guides.official_page(key)
        if not website or self._busy or self._pending or self._picker.active or self._uninstall_queue.running:
            return False
        return QDesktopServices.openUrl(QUrl(website, QUrl.StrictMode))

    def _open_product_website(self, website):
        url = product_url(website)
        if not url.isEmpty() and not QDesktopServices.openUrl(url):
            self._status = "无法打开产品网站"
            self.changed.emit()

    @Slot()
    def searchProduct(self):
        if not self._selected:
            return
        name = self._selected["name"]
        publisher = self._selected.get("publisher", "")
        url = QUrl("https://www.bing.com/search")
        query = QUrlQuery()
        query.addQueryItem("q", (name + " " + publisher).strip())
        url.setQuery(query)
        if not QDesktopServices.openUrl(url):
            self._status = "无法打开网页搜索"
            self.changed.emit()

    @Slot()
    def openRegistry(self):
        location = registry_location(self._selected)
        if not location:
            return
        QGuiApplication.clipboard().setText(location)
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Applets\Regedit",
                                    0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
                try:
                    previous = str(winreg.QueryValueEx(key, "LastKey")[0])
                except FileNotFoundError:
                    previous = ""
                prefix = previous.split("\\", 1)[0] if "\\" in previous else "Computer"
                if prefix.startswith("HKEY_"):
                    prefix = "Computer"
                winreg.SetValueEx(key, "LastKey", 0, winreg.REG_SZ, prefix + "\\" + location)
            subprocess.Popen([str(Path(os.environ["WINDIR"]) / "regedit.exe"), "/m"])
            self._status = "已打开注册表编辑器，并复制登记路径"
        except OSError:
            self._status = "已复制登记路径，可粘贴到注册表编辑器地址栏"
        self.changed.emit()

    @Slot()
    def scan(self):
        if not self._busy and self._selected and self._selected.get('category') != 'store':
            self._begin_residual_review(self._selected)

    def _begin_residual_review(self, app, *, group="", batch_identity="", **context):
        if self._busy or self._pending or self._uninstall_queue.running:
            return
        self._set_cleanup_target(app)
        self._cleanup_from_rescue = bool(context.get("fromRescue"))
        self._cleanup_group = group
        self._batch_identity = batch_identity
        self.navigate(1)
        self._submit("cleanup", app=self._target, **context)

    @Slot(bool)
    def chooseRescuePath(self, folder):
        if self._can_locate():
            self._picker.request("folder" if folder else "open", "选择安装目录" if folder else "选择 EXE 或快捷方式",
                                 self.locateRescuePath, extensions=(".exe", ".lnk"))

    @Property(bool, constant=True)
    def menuSupported(self):
        return (self._build["channel"] in ("release","development") and bool(getattr(sys,"frozen",False))
                and bool(os.environ.get("CLEARSWEEP_HOST")))

    @Property("QVariantMap", notify=changed)
    def explorerMenu(self):
        report=self._explorer
        if not report:
            return dict(message=self._explorer_status,rows=[],action="")
        return dict(message=self._explorer_status,command=report["command"],caption=report["caption"],
                    action=explorer.available(report),rows=[
                        dict(row,scope=explorer.SCOPES[row["kind"]],status=explorer.MARKS[row["state"]])
                        for row in report["rows"]])

    @Slot(str)
    def readExplorerMenu(self, language):
        if (self.menuSupported and self._page==3 and language in explorer.LANGUAGES
                and not self._busy and not self._pending and not self._uninstall_queue.running):
            self._submit(explorer.READ,language=language,expectedAccount=self._session.process)

    @Slot(str)
    def changeExplorerMenu(self, language):
        report=self._explorer
        action=explorer.available(report)
        if (not self.menuSupported or self._page!=3 or not action or self._busy or self._pending
                or self._uninstall_queue.running or report["account"]!=self._session.process):
            return
        if explorer.LANGUAGES.get(language)!=report["caption"]:
            self.readExplorerMenu(language)
            return
        title,message=explorer.preview(report,self.ui_text)
        self._confirm(action,title,message,language=language,expectedAccount=self._session.process,
                      revision=report["revision"])

    def prime_location(self, path):
        self.navigate(6)
        try:
            self._launch_path=rescue_inputs.local_path(path)
        except ValueError:
            self._launch_path=""
        self._new_rescue_input(self._launch_path,"" if self._launch_path else rescue_inputs.ONE_LOCAL)

    def _can_locate(self):
        return (self._page == 6 and not self.msiPage and not self._busy and not self._pending
                and not self._picker.active and not self._uninstall_queue.running)

    def _new_rescue_input(self, path, feedback=""):
        self._rescue_path = path
        self._rescue = {}
        self._rescue_selected = ""
        self._rescue_feedback = feedback
        self.rescueInputChanged.emit(path)
        self._status = self._context_status()
        self.changed.emit()

    def _can_read_rescue(self):
        if not self._can_locate():
            return False
        if not self._account_ok("rescue", {}):
            self._new_rescue_input("", "无法核对操作账户")
            return False
        return True

    def _locate_input(self, read):
        if not self._can_read_rescue():
            return False
        try:
            path = read()
        except (ValueError,OSError) as problem:
            self._new_rescue_input("",str(problem) if isinstance(problem,ValueError) else rescue_inputs.UNREADABLE)
            return False
        self.locateRescuePath(path)
        return True

    @Slot("QVariantList", result=bool)
    def dropRescuePaths(self, urls):
        return self._locate_input(lambda:rescue_inputs.dropped_path(urls))

    @Slot()
    def locateRescueWindow(self):
        self._locate_input(rescue_inputs.pointed_executable)

    @Slot(bool, result=bool)
    def pasteRescuePath(self, files_only):
        # Consume Ctrl+V on refusal so the text field cannot paste in our place.
        if not self._can_read_rescue():
            return True
        mime = QGuiApplication.clipboard().mimeData()
        if mime and mime.hasUrls():
            self.dropRescuePaths(mime.urls())
            return True
        if files_only:
            return False
        self._locate_input(lambda:rescue_inputs.local_path(mime.text() if mime and mime.hasText() else ""))
        return True

    @Slot(str)
    def locateRescuePath(self, path):
        path = path.strip().strip('"')
        if self._can_locate() and path:
            self._new_rescue_input(path)
            self._submit("rescue", path=path)

    @Slot(str)
    def selectRescueMatch(self, identity):
        if any(row["app"]["id"] == identity for row in self._rescue.get("items", [])):
            self._rescue_selected = identity
            self.changed.emit()

    @Slot(str)
    def useRescueMatch(self, action):
        item = self.rescueSelected
        if not self._can_locate() or not item or (action != "website" and not self._rescue.get("complete")):
            return
        if action == "uninstall" and item["canUninstall"]:
            self._confirm_uninstall(item["app"], fromRescue=True)
        elif action == "review" and item["canReview"]:
            self._begin_residual_review(item["app"], fromRescue=True)
        elif action == "website":
            self._open_product_website(item["website"])

    @Slot(str)
    def openMsi(self, origin):
        if self._busy or self._uninstall_queue.running:
            return
        target = (self._selected if origin == 'details' else
                  self.rescueSelected.get('app', {}) if origin == 'rescue' else {})
        self._msi_back_page = 0 if origin == 'details' else 6
        self._msi_target = {}
        self._msi_result = {}
        self._navigate(6, msi=True)
        if target.get('msiProduct'):
            self._inspect_msi(target)

    @Slot()
    def closeMsi(self):
        if self.msiPage and not self._busy:
            self._navigate(self._msi_back_page)

    def _inspect_msi(self, target):
        self._msi_target = dict(target)
        self._msi_result = {}
        self._submit('msi-inspect', app=self._msi_target)

    @Slot(str)
    def selectMsiTarget(self, identity):
        if self.msiPage and not self._busy and not self._uninstall_queue.running:
            target = next((app for app in self._all if app['id'] == identity and app.get('msiProduct')), None)
            if target is not None:
                self._inspect_msi(target)

    @Slot()
    def refreshMsi(self):
        if self.msiPage and not self._busy and not self._uninstall_queue.running:
            self._msi_result = {}
            self._submit('inventory', msi_recheck=True)

    @Slot(str)
    def runMsi(self, action):
        labels = {
            'msi-repair': ('canRepair', '修复 {name}？', 'Windows Installer 将修复缺失或较旧的文件，并重新应用安装信息。'),
            'msi-modify': ('canModify', '修改 {name}？', 'Windows Installer 将打开维护向导。可用选项由该软件的安装包决定。'),
            'msi-uninstall': ('canUninstall', '卸载 {name}？', 'Windows Installer 将按此产品代码运行卸载。'),
        }
        if not self.msiPage or action not in labels or not self._msi_target:
            return
        permission, title, description = labels[action]
        result = self._msi_result
        if not result.get(permission) or not result.get('token'):
            return
        tr = self.ui_text
        details = [tr(description), "",
                   tr("MSI 产品：{name}").format(name=result.get("installedName") or self._msi_target["name"]),
                   tr("产品代码：{code}").format(code=result["product"]),
                   tr("安装范围：{scope}").format(scope=tr(result["scope"])),
                   tr("缓存状态：{cache}").format(cache=tr(result["cache"]))]
        self._confirm(action, tr(title).format(name=self._msi_target["name"]), "\n".join(details),
                      app=dict(self._msi_target), token=result['token'])

    def _set_cleanup_target(self, target):
        self._invalidate_review()
        self._cleanup_from_rescue = False
        self._target = dict(target)
        self._cleanup_group = ""
        self._batch_identity = ""
        self._maintenance_view = False
        self._residuals = []
        self._registry_anchor = None
        self._residuals_scanned = False
        self._residual_preview_partial = False
        self._residual_interruption = ""
        self.residualsChanged.emit()

    def _cleanup_payload(self):
        if self.manualCleanup:
            return {"manualPath": self._target["manualPath"], "historyId": self._target.get("historyId", "")}
        history_id = self._target.get("historyId")
        return {"historyId": history_id} if history_id else {"app": self._target}

    @Slot()
    def chooseResidualDirectory(self):
        if self._page == 1 and (not self._maintenance_view or self._maintenance_mode == 0) and not self._busy:
            self._picker.request("folder", "选择要审阅的目录", self._review_directory)

    def _review_directory(self, path):
        if self._busy:
            return
        self._set_cleanup_target({"manualPath": path, "name": Path(path).name or path})
        self._submit("cleanup", manualPath=path)

    @Slot(bool)
    def showMaintenance(self, enabled):
        if not self._busy:
            self._advanced = None
            self._maintenance_view = enabled
            self._status = self._maintenance_message if enabled else self._context_status()
            self.changed.emit()

    @Slot()
    def scanMaintenance(self):
        if self._maintenance_mode==3 and (self._pending or self._picker.active):
            return
        if self._maintenance_mode == 5:
            # The user may have edited the scope, registry view or query since the last scan.
            if not self._busy and self._page == 1 and self._maintenance_view:
                self.keywordRefreshRequested.emit()
            return
        if not self._busy:
            self._maintenance_rows = []
            self._maintenance_diagnostics = False
            self._maintenance_message = ""
            if self._maintenance_mode == diagnostic_tools.MODE:
                self._configuration.refresh()
            elif self._maintenance_mode == 8:
                self._system_review.refresh()
            elif self._maintenance_mode == 7:
                self._submit("shell-catalog")
            elif self._maintenance_mode in (1, 2):
                self._submit("shell-review", mode="icons" if self._maintenance_mode==2 else "verbs")
            elif self._maintenance_mode == 3:
                self._driver_review.reset()
                self._maintenance_notice=""
                self._submit("drivers")
            elif self._maintenance_mode == 4:
                if self._index_report:
                    self.showIndexReview(True)
                else:
                    self._windows_tools.reload()
            elif self._maintenance_mode in (0, 6):
                self._submit("maintenance", section="history" if self._maintenance_mode == 0 else "references")

    @Slot()
    def chooseKeywordDirectory(self):
        if self._maintenance_view and self._maintenance_mode == 5 and not self._busy:
            self._picker.request("folder", "选择要查找的目录", self.keywordDirectoryChosen.emit)

    @Slot(str, str, str, str)
    def startKeywordSearch(self, kind, scope, query, view):
        if self._busy or not self._maintenance_view or self._maintenance_mode != 5:
            return
        scope, query = scope.strip(), query.strip()
        if not scope or not 1 <= len(query) <= 160 or kind not in ("file", "registry"):
            return
        self._keyword_request = dict(kind=kind, scope=scope, query=query, view=view)
        self._maintenance_notice = ""
        self._maintenance_rows = []
        self._maintenance_message = ""
        self._submit("keyword-search", **self._keyword_request)

    @Slot(int)
    def openMaintenance(self, mode):
        if self._busy or self._pending or not 0 <= mode <= diagnostic_tools.MODE:
            return
        page = 7 if mode in (1,2,3,4,7,8,diagnostic_tools.MODE) else 1
        if page == 1:
            self._maintenance_view = True
        self.setMaintenanceMode(mode)
        self.navigate(page)

    @Slot(str)
    def openSystemReview(self,key):
        if key in system_review.TOPICS and not self._busy and not self._pending:
            self.openMaintenance(8)
            self._system_review.choose(key)

    @Slot()
    def reviewAppPermissions(self):
        app=self._selected
        if (self._page!=0 or self._busy or self._pending or self._picker.active or self._uninstall_queue.running
                or self.queuePage or app.get("category")!="store" or app.get("readOnly") is not False
                or not app.get("id") or not self._store_account_verified or not app.get("storeAccount")
                or app["storeAccount"]!=self._session.process or app not in self._store
                or not self._account_ok(system_review.READ,{})):
            return
        self.openSystemReview("permissions")
        if self._system_review.key=="permissions":
            self._system_review.refresh_for(app["id"])

    @Slot(int)
    def setMaintenanceMode(self, mode):
        if not self._busy and not self._pending and 0 <= mode <= diagnostic_tools.MODE and mode != self._maintenance_mode:
            self._clear_index()
            if self._maintenance_mode==diagnostic_tools.MODE:
                self._configuration.forget()
            if self._maintenance_mode==8:
                self._system_review.forget()
            if self._maintenance_mode==3:
                self._driver_review.reset()
            self._last_maintenance_mode[7 if mode in (1,2,3,4,7,8,diagnostic_tools.MODE) else 1] = mode
            if mode == 7 or self._maintenance_mode == 7:
                self._shell_catalog.reset()
            self._maintenance_mode = mode
            self._maintenance_notice = ""
            self._maintenance_rows = []
            self._maintenance_diagnostics = False
            self._maintenance_message = ""
            self.changed.emit()

    @Slot(int)
    def locateSystemTool(self, index):
        if not self._busy and not self._pending and 0 <= index < len(windows_tools.TOOLS):
            self.openMaintenance(4)
            if windows_tools.TOOLS[index].key=="index":
                self.showIndexReview(True)
            else:
                self._windows_tools.locate.emit(index)

    @Property("QVariantMap",notify=changed)
    def indexReview(self):
        return search_index.view(self._index_report,self.machineActionsAvailable,size_text)

    def _clear_index(self):
        self._index_report={}
        self._index_approval=None

    def _index_ready(self):
        return (self._page==7 and self._maintenance_mode==4 and not self._busy
                and not self._pending and not self._uninstall_queue.running)

    @Slot(bool)
    def showIndexReview(self,visible):
        if not self._index_ready():
            return
        self._clear_index()
        if visible:
            request=uuid4().hex
            self._index_report=dict(state="loading",action=search_index.READ,request=request,
                                    message=search_index.PROGRESS[search_index.READ])
            if self._submit(search_index.READ,request=request):
                return
            self._index_report=dict(state="error",message=search_index.INVALID)
        self._status=self._context_status()
        self.changed.emit()

    @Slot()
    def requestIndexReview(self):
        if not self._index_ready() or not self.indexReview.get("canInspect"):
            return
        self._index_approval=uuid4().hex
        self._confirm(search_index.INSPECT,self.ui_text("授权查看 Windows 搜索索引占用？"),
                      self.ui_text(search_index.PROMPT)+"\n\n"+self.ui_text(protection.GUIDANCE),
                      request=self._index_approval)
        if not self._pending:
            self._index_approval=None

    @Slot(int)
    def openSystemTool(self, index):
        try:
            windows_tools.launch(index)
        except OSError as error:
            self._last_error=str(error)
            self.operationFailed.emit(self.ui_text("无法打开 Windows 维护入口"), self._last_error)

    @Slot()
    def openReferenceDefaults(self):
        if (self._page==1 and self._maintenance_view and self._maintenance_mode==6
                and not self._busy and not self._pending and not self._picker.active):
            self.openSystemTool(windows_tools.KEYS.index("defaults"))

    @Slot(int)
    def verifyDriverBackup(self,index):
        rows=self.maintenanceRows
        if self._maintenance_mode==3 and 0<=index<len(rows):
            self._driver_review.choose(rows[index],driver_backups.VERIFY)

    @Slot(int)
    def reviewMaintenanceRow(self, index):
        rows = self.maintenanceRows
        if self._busy or self._pending or not 0 <= index < len(rows): return
        row = rows[index]
        if self._maintenance_mode == 5:
            if row.get("searchReview") == "审阅目录":
                self._review_directory(row["directory"])
            elif row.get("searchReview") == "审阅软件":
                owner = next((app for app in self._all if not app.get("readOnly")
                    and app["hive"] == row["hive"] and app["key"].casefold() == row["key"].casefold()
                    and (app["view"] == row["view"] or
                         (app["hive"] == "CurrentUser" and app.get("sharedUserRecord")))), None)
                if owner:
                    self._begin_residual_review(owner, fromRescue=True)
            return
        if self._maintenance_mode==3:
            self._driver_review.choose(row,driver_backups.EXPORT)
        elif row["canReview"]:
            self._set_cleanup_target({"name": row["name"], "historyId": row["id"], "location": row["path"]})
            self._submit("cleanup", **self._cleanup_payload())
        elif row["canRemove"] and self._maintenance_mode in (1,2):
            self._confirm("shell-change", self.ui_text("备份并移除这条失效登记？"),
                          self.ui_text("程序会先导出 .reg 备份。移除后，可用该文件恢复登记。")
                          + "\n\n" + row["path"] + "\n\n" + row["target"],
                          mode="icons" if self._maintenance_mode==2 else "verbs",
                          path=row["path"],revision=row["revision"])
        elif (self._maintenance_mode==6 and self._page==1 and self._maintenance_view
              and removable_reference(row)):
            icon=row["kind"]=="应用图标登记"
            self._confirm("remove-reference", self.ui_text("备份并移除这条图标登记？" if icon else "备份并移除这条 App Paths 登记？"),
                          self.ui_text("先核对 .reg 备份，随后只移除这个 DefaultIcon 子项。保留文件关联、上层登记和文件。"
                                       if icon else "程序会先导出 .reg 备份，再移除这一条失效的程序路径登记。")
                          + "\n\n" + row["path"] + "\n\n" + self.ui_text("目标文件已不存在：") + "\n" + row["target"],
                          name=row["name"], revision=row["revision"], **({"referenceKind":row["kind"]} if icon else {}))

    def _maintenance_folder(self):
        for key in ("target","path"):
            value = self._maintenance_detail.get(key)
            if not value:
                continue
            path = Path(value)
            if path.is_absolute() and len(path.drive)==2:
                if path.is_dir():
                    return path
                if path.parent.is_dir():
                    return path.parent
        return None

    @Slot(int)
    def showMaintenanceDetails(self, index):
        rows = self.maintenanceRows
        if not 0 <= index < len(rows):
            return
        self._maintenance_detail_row = rows[index]
        row = self._maintenance_detail = dict(rows[index])
        tr = self.ui_text
        facts = [tr(row["kind"]) + " · " + maintenance_text(row["scope"], tr)]
        if self._maintenance_mode==3:
            if row.get("deviceCount",-1)>=0:
                facts.append(tr("关联设备数")+" · "+str(row["deviceCount"]))
            if row.get("olderThan"):
                facts.append(tr("较新关联包")+" · "+row["olderThan"])
            facts.append(tr("未匹配的驱动仍可能供断开的设备使用。这里不删除或安装驱动。"))
        if row.get("reason"):
            facts.append(maintenance_text(row["reason"], tr))
        facts.append(tr("位置") + "\n" + row["path"])
        if row.get("target"):
            facts.append(tr("目标") + "\n" + row["target"])
        if row["kind"] == "注册表数值":
            facts.append(tr("数值名称") + "\n" + row["name"])
        self._maintenance_detail_text = "\n\n".join(facts)
        self.maintenanceDetailRequested.emit(row["name"], self._maintenance_detail_text,
            self._maintenance_folder() is not None, bool(row.get("ownerId")))

    @Slot()
    def copyMaintenanceDetails(self):
        if self._maintenance_detail_text:
            QGuiApplication.clipboard().setText(self._maintenance_detail_text)

    @Slot()
    def explainMaintenanceDetails(self):
        for index, row in enumerate(self.maintenanceRows):
            if row is self._maintenance_detail_row and row == self._maintenance_detail:
                self.explainScanItem("maintenance",index,row["path"])
                return
        self.information.emit(self.ui_text("结果说明"), self.ui_text(scan_explanation.STALE))

    @Slot()
    def openMaintenanceFolder(self):
        folder = self._maintenance_folder()
        if not folder or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.information.emit(self.ui_text("找不到可打开的目录"), self.ui_text("目标可能已被移动。可复制诊断信息核对原始位置。"))

    @Slot()
    def locateMaintenanceOwner(self):
        identity = self._maintenance_detail.get("ownerId")
        owner = next((app for app in self._all if app["id"] == identity), None)
        if self._busy or not owner:
            self.information.emit(self.ui_text("未找到关联软件"), self.ui_text("软件清单可能已变化。刷新后可按软件名称重新搜索。"))
            return
        self.navigate(0)
        self.setCategory({"apps":0,"system":1,"hidden":2,"components":5}.get(owner.get("category"),0))
        self.search(owner["name"])
        self.select(owner["id"])
        self.maintenanceOwnerSearch.emit(owner["name"])

    def _explanation_row(self, source, index):
        if self._busy or self._pending or self._picker.active or self._uninstall_queue.running:
            return None, True
        if source == "batch" and self.batchResidualPage:
            return self._batch_residuals.explanation_row(index)
        if source == "residual" and self._page == 1 and not self._maintenance_view:
            rows, restricted = self._residuals, bool(self._residual_interruption)
        elif source == "maintenance" and (self._page == 7 or (self._page == 1 and self._maintenance_view)):
            rows, restricted = self.maintenanceRows, bool(self._maintenance_notice)
        elif source == "disk" and self._page == 4 and self._space_section == 0 and not self._space.busy:
            rows, restricted = self._space.files, not self._space.canRecycle
        elif source == "cache" and self._page == 4 and self._space_section not in (0,4):
            rows, restricted = self._caches, self._cache_locked
        else:
            return None, True
        return (rows[index],restricted) if 0 <= index < len(rows) else (None,True)

    @Slot(str, int, str)
    def explainScanItem(self, source, index, expected_path):
        self.dismissExplanation()
        row, restricted = self._explanation_row(source,index)
        if row is None or not expected_path or expected_path != row.get("path"):
            return
        section = self._cache_section() if source == "cache" else source
        facts, summary = scan_explanation.describe(section,row,restricted,self.ui_text)
        self._explanation_context = (source,index,row,dict(row),restricted,self._scan_revision,summary)
        self.explanation.emit(facts)

    def _current_explanation(self):
        if not self._explanation_context:
            return ""
        source,index,original,snapshot,restricted,revision,summary = self._explanation_context
        row, locked = self._explanation_row(source,index)
        if row is original and row == snapshot and restricted == locked and revision == self._scan_revision:
            return summary
        return ""

    @Slot(str, str, result="QVariantMap")
    def previewAssistant(self, model, question):
        self._assistant_request = None
        summary = self._current_explanation()
        if not summary:
            return dict(error=self.ui_text(scan_explanation.STALE))
        request = dict(model=model.strip(),question=question.strip(),context=summary,
                       instruction=self.ui_text(scan_explanation.SYSTEM))
        try:
            probe, chat = scan_explanation.request_bodies(**request)
        except ValueError as error:
            return dict(error=self.ui_text(str(error)))
        self._assistant_request = request
        return dict(endpoint=scan_explanation.ENDPOINT, model=request["model"], summary=summary,
                    instruction=request["instruction"], question=request["question"],
                    preview="POST /api/show\n"+probe+"\n\nPOST /api/chat\n"+chat)

    def _service_ready(self):
        self._assistant_request=None
        return not self._busy and not self._pending and self._current_explanation()

    @Slot(result="QVariantMap")
    def loadModelService(self):
        if not self._service_ready():
            return dict(error=scan_explanation.STALE)
        return self._service.load(self._session.process)

    @Slot(str,str,str,bool,result="QVariantMap")
    def configureModelService(self,url,model,key,save):
        if not self._service_ready():
            return dict(error=scan_explanation.STALE)
        try:
            return self._service.configure(self._session.process,url,model,key,save)
        except (ValueError,OSError) as error:
            return self._service.public(str(error) if str(error) in model_service.ERRORS else model_service.UNSAVED)

    @Slot(result="QVariantMap")
    def removeModelService(self):
        if not self._service_ready():
            return dict(error=scan_explanation.STALE)
        try:
            return self._service.forget(self._session.process)
        except (ValueError,OSError) as error:
            return self._service.public(str(error) if str(error) in model_service.ERRORS else model_service.UNSAVED)

    @Slot(str,result="QVariantMap")
    def previewModelService(self,question):
        summary=self._service_ready()
        if not summary:
            return dict(error=self.ui_text(scan_explanation.STALE))
        try:
            ticket,preview=self._service.preview(self._session.process,question,summary,
                                                  self.ui_text(scan_explanation.SYSTEM))
        except (ValueError,OSError) as error:
            return dict(error=self.ui_text(str(error) if str(error) in model_service.ERRORS else model_service.UNREADABLE))
        self._assistant_request=ticket
        return preview

    @Slot(result=str)
    def sendAssistant(self):
        request, self._assistant_request = self._assistant_request, None
        if isinstance(request,model_service.Ticket):
            if (request.summary!=self._current_explanation() or request.service is not self._service.active
                    or self._pending or self._busy):
                return self.ui_text(model_service.STALE)
            try:
                request.valid()
                self._service_approval=request
                if not self._submit(model_service.ACTION,ticket=request):
                    return self.ui_text("无法提交，请核对当前账户与操作状态。")
            except (ValueError,OSError):
                return self.ui_text(model_service.CONFLICT)
            finally:
                self._service_approval=None
            return ""
        if not request or request["context"] != self._current_explanation():
            return self.ui_text(scan_explanation.STALE)
        if not self._submit("ask-local-model", **request):
            return self.ui_text("无法提交，请核对当前账户与操作状态。")
        return ""

    @Slot()
    def cancelAssistantPreview(self):
        self._assistant_request = None

    @Slot()
    def dismissExplanation(self):
        self._explanation_context = None
        self._assistant_request = None
        self._service_approval=None
        self._service.reset()
        for job in self._jobs:
            if job.action==model_service.ACTION:
                job.payload["ticket"].closed.set()

    @Slot()
    def verifyDownload(self):
        if not self._busy:
            self._picker.request("open","选择要校验的 ClearSweep EXE",
                                 lambda filename:self._submit("verify-download",filename=filename),extension=".exe")

    @Slot(int, bool)
    def toggleResidual(self, index, checked):
        if self.advancedPage:
            return
        if not self._busy and 0 <= index < len(self._residuals) and self._residuals[index]["canClean"] and self._residuals[index]["kind"] == "文件夹":
            row = self._residuals[index]
            row["selected"] = checked
            if self._batch_identity:
                self._batch_residuals.remember_selection(self._batch_identity, row, checked)
            self.residualsChanged.emit()
            self.changed.emit()

    @Slot()
    def recycle(self):
        if self.advancedPage:
            return
        selected = selected_roots(self._residuals)
        paths = [x["path"] for x in selected]
        if paths:
            scope = self._batch_residuals.review_scope(selected, self._residuals,
                                                        self._batch_identity or self._target.get("id"))
            included = {path for root in scope for path in root["included"]}
            nested = {row["path"]: row.get("stamp", "") for row in self._residuals if row.get("selected")
                      and row.get("canClean") and row["kind"] == "文件夹" and row["path"] in included}
            tr = self.ui_text
            notes = [tr("{count} 个目录 · 约 {size}").format(count=len(paths), size=self.cleanSize)]
            for root in scope:
                notes.append("\n".join([root["path"], *linked_folder_lines(root, True, tr)]))
            notes.append(tr("选择「先备份再回收」会额外保存文件副本，可在恢复中心逐个恢复目录。"))
            self._confirm("recycle", tr("将选中目录移入回收站？"), "\n\n".join(notes),
                          paths=paths, reviewScope=scope, nestedStamps=nested,
                          stamps={row["path"]: row.get("stamp", "") for row in selected},
                          **self._cleanup_payload())

    @Slot()
    def backupRegistryGroup(self):
        if self.advancedPage or not self.registryBackupCount:
            return
        rows = [row for row in self._residuals if row.get("registryBackup")]
        paths = [row["path"] for row in rows]
        self._confirm("backup-registry-group", self.ui_text("备份 {count} 条关联卸载登记？").format(count=len(rows)),
                      self.ui_text("每条登记分别导出为 .reg 文件，原登记保留。") + "\n\n" + "\n".join(paths),
                      anchor=dict(self._registry_anchor),
                      registrations=[dict(row["registryBackup"]) for row in rows], paths=paths)

    @Slot()
    def removeRegistry(self):
        if self.advancedPage:
            return
        rows = [x for x in self._residuals if x["kind"] == "注册表" and x["canClean"]]
        if len(rows) == 1:
            app = dict(self._target)
            details = [self.ui_text("先导出 .reg 备份，成功后移除孤立卸载记录。"),rows[0]["path"]]
            if app.get("hive")=="LocalMachine":
                if not self.machineActionsAvailable:
                    self.information.emit(self.ui_text("按操作申请管理员权限"),
                                          self.ui_text("请使用本机固定磁盘上的 ClearSweep 单文件程序完成此操作。"))
                    return
                details.insert(0,self.ui_text("仅为这一条系统登记请求管理员权限。请使用当前桌面账户，在 Windows 授权后再次核对目标。"))
                details.append(app["name"]+"  ·  "+app["view"])
            self._confirm("remove-registry", self.ui_text("备份并移除这条记录？"),
                          "\n\n".join(details),app=app)

    def _hideable_listing(self, target):
        identity = target.get("id", "").casefold()
        return next((app for app in self._all if app["id"].casefold() == identity and not app.get("readOnly")
                     and self._hidden_listings.identity(app) == self._hidden_listings.identity(target)), {})

    def _cleanup_listing(self):
        return self._hideable_listing(self._target)

    def _confirm_hide_listing(self, app):
        self._confirm("hide-listing", self.ui_text("隐藏这条软件清单记录？"),
                      app["name"] + "\n\n" + self.ui_text("更改仅保存在 ClearSweep。可从「隐藏项目」恢复清单显示。"), app=dict(app))

    @Slot()
    def hideSelectedListing(self):
        if self.canHideSelectedApp:
            self._confirm_hide_listing(self._selected)

    @Slot()
    def hideCleanupListing(self):
        if not self.advancedPage and self.canHideListing:
            self._confirm_hide_listing(self._cleanup_listing())

    @Slot()
    def showSelectedListing(self):
        if not self._busy and self._hidden_listings.contains(self._selected):
            self._change_listing_visibility(self._selected, False)

    def _change_listing_visibility(self, app, hidden):
        try:
            self._hidden_listings.set(app, hidden)
        except (OSError, ValueError) as error:
            self.operationFailed.emit("未能保存清单显示设置", str(error))
            return
        self._usage_inventory()
        self._filter()
        self._status = "已隐藏 · 可从「隐藏项目」恢复显示" if hidden else "已恢复清单显示"
        self.changed.emit()

    @Slot(int)
    def copyResidualPath(self, index):
        if 0 <= index < len(self._residuals):
            QGuiApplication.clipboard().setText(self._residuals[index]["path"])
            self._status = "已复制所选条目的路径"
            self.changed.emit()

    @Slot(int)
    def openResidualLocation(self, index):
        if 0 <= index < len(self._residuals) and self._residuals[index]["kind"] != "注册表":
            path = Path(self._residuals[index]["path"])
            try:
                if not path.is_absolute() or len(path.drive) != 2 or linked(path.lstat()):
                    raise ValueError(self.ui_text("该路径需要手工核对。"))
                self._open_recovery_location("/select," + str(path))
            except (OSError, ValueError) as error:
                self.information.emit(self.ui_text("无法定位条目"), str(error))

    @Slot()
    def changeStartup(self):
        item = self.startupSelected
        if not self._pending and self.startupCanChange:
            restore = item["disabled"]
            note = self.ui_text("同名恢复冲突时将停止并保留备份。")
            note += "\n" + self.ui_text("只移动启动入口及其备份，保留 Windows 的启动应用设置。")
            if restore and item["backupStatus"] == "startup-legacy":
                note = self.ui_text("旧备份缺少创建时的校验值，请确认来源。") + "\n" + note
            if restore:
                row = self._selected_backup()
                stamp = (row["savedLocal"] + " · " + row["batchKey"]) if row["savedLocal"] else self.ui_text("未分批")
                note = "\n".join((self.ui_text("备份批次") + " · " + stamp, row["recordName"], "", note))
            self._confirm("restore" if restore else "disable", self.ui_text("恢复启动入口？" if restore else "备份并禁用启动入口？"),
                          item["name"] + "\n\n" + item["command"] + "\n\n" + note,
                          item=dict(item))

    @Slot()
    def export(self):
        if not self._busy and not self._picker.active:
            rows = [inventory_csv_row(app) for app in self._filtered]
            self._picker.request("save", "导出应用清单", lambda path: self._export_csv(path, rows),
                                 extension=".csv", filename="ClearSweep-apps.csv")

    @Slot(int, int, int, result=str)
    def inventoryCommand(self, category, sort, fmt):
        from inventory_cli import powershell_example
        return powershell_example(category, sort, fmt)

    @Slot(int, int, int)
    def copyInventoryCommand(self, category, sort, fmt):
        example = self.inventoryCommand(category, sort, fmt)
        if example:
            QGuiApplication.clipboard().setText(example)

    def _stop_catalog(self):
        if self._catalog_job is not None:
            self._catalog_job.stop.set()
            self._catalog_job = None
        self._catalog = None
        self._catalog_error = False

    @Property("QVariantMap", notify=changed)
    def systemProtection(self):
        return protection.view(self._protection,self.machineActionsAvailable)

    def _system_recovery_ready(self):
        return (self._page==5 and self._recovery_only and not self.lockPage and not self._busy
                and not self._pending and not self._uninstall_queue.running)

    @Slot(bool)
    def showSystemProtection(self,active):
        if not active:
            if self._protection:
                self._protection={}
                self._protection_approval=None
                if not self._busy:
                    self._status=self._context_status()
                self.changed.emit()
            return
        if self._system_recovery_ready():
            self.showBackupFiles(False)
            self._protection_approval=None
            self._protection=dict(state="loading",message=protection.PROGRESS[protection.READ])
            if not self._submit(protection.READ,request=""):
                self._protection=dict(state="error",message=protection.INVALID)
                self.changed.emit()

    @Slot(bool)
    def requestSystemProtection(self,create):
        if not self._system_recovery_ready() or not self.systemProtection["canCreate" if create else "canInspect"]:
            return
        action=protection.CREATE if create else protection.INSPECT
        request,title,message=protection.preview(action,self.ui_text)
        self._protection_approval=(action,request)
        self._confirm(action,title,message,request=request)
        if not self._pending:
            self._protection_approval=None

    @Slot()
    def openSystemProtection(self):
        if self._system_recovery_ready() and self._protection and self._account_ok(protection.READ,{}):
            try:
                windows_tools.open_system_protection()
            except OSError as error:
                if getattr(error,"winerror",None)!=1223:
                    self.operationFailed.emit(self.ui_text("无法打开 Windows 维护入口"),str(error))

    @Property("QVariantMap", notify=backupFilesChanged)
    def backupFiles(self):
        data = self._catalog.view(*self._catalog_view) if self._catalog else dict(
            rows=[],total=0,page=1,pages=1,skipped=0,limited=False)
        return dict(data, active=self._catalog_open, failed=self._catalog_error,
                    loading=bool(self.historyLoading or self._catalog_job is not None))

    @Slot(bool)
    def showBackupFiles(self, active):
        if active and (self._page != 5 or self.lockPage or not self._recovery_only):
            return
        if active:
            self.showSystemProtection(False)
        if self._catalog_open == active:
            return
        self._catalog_open = active
        self._catalog_view = ("", False, 1)
        self._reload_catalog()

    def _reload_catalog(self):
        self._stop_catalog()
        if self._catalog_open and not self.historyLoading:
            job = self._catalog_job = Job("backup-catalog",{},self._session.process)
            job.catalog_root = self._journal.root.parent
            job.catalog_records = self._history_index.backups
            job.signals.done.connect(self._catalog_finished)
            QThreadPool.globalInstance().start(job)
        self.backupFilesChanged.emit()

    @Slot(str, object, str)
    def _catalog_finished(self, action, data, error):
        if self._catalog_job is None or self.sender() is not self._catalog_job.signals:
            return
        self._catalog_job.signals.deleteLater()
        self._catalog_job = None
        self._catalog_error = bool(error or data is None)
        self._catalog = None if self._catalog_error else data
        self.backupFilesChanged.emit()

    @Slot(str, bool, int)
    def filterBackupFiles(self, query, unmatched, page):
        view = (query.strip(),unmatched,page)
        if self._catalog_open and self._catalog_view != view:
            self._catalog_view = view
            self.backupFilesChanged.emit()

    @Slot(str)
    def locateBackupFile(self, token):
        if self._page != 5 or not self._catalog_open or not self._catalog:
            return
        try:
            desktop_account.require_account(self._catalog.sid)
            if self._catalog.root != self._journal.root.parent:
                raise ValueError("backup location changed")
            target = self._catalog.locate(token)
        except (KeyError,ValueError,OSError,OverflowError):
            self.information.emit(self.ui_text("无法定位备份"),
                                  self.ui_text("备份文件、目录或账户已变化，请刷新后重新核对。"))
            return
        self._open_recovery_location("/select," + str(target))

    def _stop_history_load(self):
        self._stop_catalog()
        if self._history_job is not None:
            self._history_job.stop.set()
            self._history_job = None

    def _load_history(self):
        self._stop_history_load()
        if self._page == 5 and self._journal.has_many_entries():
            job = Job("history-index", {}, self._session.process)
            job.journal = self._journal
            self._history_job = job
            job.signals.done.connect(self._history_loaded)
            self._install_history(HistoryIndex([]), 0)
            QThreadPool.globalInstance().start(job)
            return
        try:
            rows, skipped = self._journal.list_entries()
        except OSError as error:
            self._install_history(HistoryIndex([]), 0, str(error))
        else:
            self._install_history(HistoryIndex(rows), skipped)

    @Slot(str, object, str)
    def _history_loaded(self, action, result, error):
        if self._history_job is None or self.sender() is not self._history_job.signals:
            return
        self._history_job = None
        index, skipped = result if not error else (HistoryIndex([]), 0)
        self._install_history(index, skipped, error)
        self.changed.emit()

    def _install_history(self, index, skipped, error=""):
        self._history_index = index
        self._history = index.records
        self._history_warning = ("无法读取操作历史：" + error if error else
                                 f"有 {skipped} 条记录无法读取，已保留原文件。" if skipped else "")
        self._filter_history(refresh=True)
        if self._catalog_open:
            self._reload_catalog()

    def _filter_history(self, refresh=False):
        rows = self._history_index.scope(self._history_app, self._recovery_only, self._recovery_group)
        if self._config_history:
            rows = [row for row in rows if row["action"] in CONFIG_WRITES]
        if self._history_query:
            rows = [row for row in rows if HistoryIndex.matches(row, self._history_query, history_keywords)]
        self._history_filtered = rows if rows is not self._history else None
        self._history_page = 1
        if refresh and self._selected_history:
            for position, row in enumerate(rows):
                if row["id"] == self._selected_history:
                    self._history_page = position // HISTORY_PAGE_SIZE + 1
                    break
        self._show_history_page(notify=not refresh)

    def _show_history_page(self, notify=True):
        rows = self.history
        if not self.historyLoading and not any(row["id"] == self._selected_history for row in rows):
            self._selected_history = rows[0]["id"] if rows else ""
        if not self._busy and self._page == 5:
            self._status = self._context_status()
        self.refreshRecoveryStatuses()
        self.historyRowsChanged.emit()
        if notify:
            self.changed.emit()

    @Slot(str)
    def selectHistory(self, identity):
        if identity != self._selected_history and any(row["id"] == identity for row in self.history):
            self._selected_history = identity
            self.refreshRecoveryStatuses()
            self.changed.emit()

    @Slot(str, result=bool)
    def copyHistoryId(self, identity):
        if not identity or identity != self.selectedHistory.get("id"):
            return False
        QGuiApplication.clipboard().setText(identity)
        return True

    @staticmethod
    def _matches_file_backup(selected, item):
        batch, identity = selected.get("fileBatch"), item.get("backupId")
        return (isinstance(batch, str) and BACKUP_ID.fullmatch(batch) and selected["id"].endswith("-" + batch)
                and isinstance(identity, str) and BACKUP_ID.fullmatch(identity)
                and any(path.casefold() == item["path"].casefold() for path in selected.get("requested", [])))

    @Slot()
    def refreshRecoveryStatuses(self):
        if self._recovery_job is not None:
            self._recovery_job[1].stop.set()
        selected = self.selectedHistory if self._page == 5 else {}
        kinds = {"回收站", "注册表备份", "启动项备份", FILE_BACKUP_KIND}
        items = []
        for item in selected.get("items", []):
            kind = item["kind"] if item["kind"] in kinds else ""
            probe = {"kind": kind, "backup": item.get("backup", "")}
            if kind == FILE_BACKUP_KIND and self._matches_file_backup(selected, item):
                probe.update(path=item["path"], batch=selected["fileBatch"], backupId=item["backupId"])
            elif kind == "注册表备份":
                probe.update(path=item["path"], backupOnly=selected.get("action") == "backup-registry-group"
                             or (selected.get("action") in REGISTRY_CHANGES and selected.get("state") == "部分完成"),
                             **{key: item.get(key, "") for key in ("view", "account", "digest")})
            items.append(probe)
        if any(item["kind"] for item in items):
            self._recovery_request = (selected["id"], items)
            self._recovery_statuses = dict(record=selected["id"],
                                           states=["checking" if item["kind"] else "" for item in items])
        else:
            self._recovery_request = None
            self._recovery_statuses = {}
        self.recoveryStatusesChanged.emit()
        self._start_recovery_check()

    def _start_recovery_check(self):
        if self._recovery_job is None and self._recovery_request is not None:
            request = self._recovery_request
            job = Job("recovery-status", {"items": request[1]}, self._session.process)
            self._recovery_job = (request, job)
            job.signals.done.connect(self._recovery_check_finished)
            QThreadPool.globalInstance().start(job)

    @Slot(str, object, str)
    def _recovery_check_finished(self, action, data, error):
        if self._recovery_job is None or self.sender() is not self._recovery_job[1].signals:
            return
        request, job = self._recovery_job
        self._recovery_job = None
        job.signals.deleteLater()
        if request is self._recovery_request:
            self._recovery_request = None
            states = ["unknown" if item["kind"] else "" for item in request[1]] if error else data
            for index, item in enumerate(request[1]):
                if item["kind"] == FILE_BACKUP_KIND and "batch" not in item:
                    states[index] = "backup-incomplete"
            self._recovery_statuses = dict(record=request[0], states=states)
            self.recoveryStatusesChanged.emit()
        self._start_recovery_check()

    def _open_recovery_location(self, target):
        try:
            subprocess.Popen([str(Path(os.environ["WINDIR"]) / "explorer.exe"), target])
        except OSError as error:
            self.information.emit(self.ui_text("无法打开恢复位置"), str(error))

    @Slot()
    def openRecycleBin(self):
        self._open_recovery_location("shell:RecycleBinFolder")

    @Slot()
    def openSettingsDataDirectory(self):
        root = self._journal.root.parent
        if root.is_dir():
            self._open_recovery_location(str(root))
        else:
            self.information.emit(self.ui_text("用户数据目录"), self.ui_text("当前用户的数据目录尚未生成。"))

    @Slot()
    def openRegistryBackups(self):
        root = self._journal.root.parent / "Backups"
        if root.is_dir() and not linked(root.lstat()):
            self._open_recovery_location(str(root))
        else:
            self.information.emit(self.ui_text("注册表备份"), self.ui_text("当前用户没有可打开的备份目录。"))

    @Slot(int)
    def openBackupFolder(self, index):
        # Derive the location from the application's own root. Never launch a path from a record.
        root = self._journal.root.parent
        if index == -1:
            folders = [root / "DisabledStartupV2"]
        elif index == -2:
            folders = [root / "Backups", root / "Backups" / "DesktopIntegration"]
        else:
            selected = self.selectedHistory
            items = selected.get("items", [])
            if not 0 <= index < len(items):
                return
            item = items[index]
            if item["kind"] == "启动项备份":
                folders = [root / "DisabledStartupV2"]
            elif item["kind"] == FILE_BACKUP_KIND:
                folders = [root / "FileBackups"]
                batch, identity = selected.get("fileBatch") or "", item.get("backupId") or ""
                if BACKUP_ID.fullmatch(batch) and selected["id"].endswith("-" + batch) and BACKUP_ID.fullmatch(identity):
                    folders += [folders[0] / batch, folders[0] / batch / identity]
            else:
                return
        try:
            location = None
            for folder in [root, *folders]:
                if not folder.is_dir() or linked(folder.lstat()):
                    break
                location = folder
            if location and location != root and (index != -2 or location == folders[-1]):
                self._open_recovery_location(str(location))
                return
        except OSError:
            pass
        self.information.emit(self.ui_text("无法定位备份"), self.ui_text("备份目录不存在或无法访问。"))

    @Slot(int)
    def openRecoveryItem(self, index):
        tr = self.ui_text
        selected = self.selectedHistory
        items = selected.get("items", [])
        if not 0 <= index < len(items):
            return
        item = items[index]
        if item["kind"] == "回收站":
            QGuiApplication.clipboard().setText(item["path"])
            self.openRecycleBin()
        elif item["kind"] == "启动项备份":
            if self._busy:
                return
            self.setStartupBackups(True)
            self.filterStartupBackups("", "", "")
            if not item["backup"]:
                self.navigate(2)
                self.information.emit(tr("旧启动项记录"), tr("这条历史记录没有唯一备份编号。可在启动管理中核对已禁用项。"))
                return
            self._startup_recovery_record = Path(item["backup"])
            self.navigate(2)
            if not self._busy:
                self._submit("startup")
        elif item["kind"] == FILE_BACKUP_KIND:
            batch, identity = selected.get("fileBatch"), item.get("backupId")
            if not self._matches_file_backup(selected, item):
                self.information.emit(tr("无法定位文件备份"), tr("备份编号或原路径与所选操作不匹配。"))
                return
            checked = self._recovery_statuses
            states = checked.get("states", [])
            if (self._pending or checked.get("record") != selected["id"] or len(states) != len(items)
                    or states[index] != "present"):
                return
            self._confirm("restore-files", tr("将备份恢复到原位置？"),
                          tr("将核验备份内容和当前账户。原位置存在同名项目时会停止。") + "\n\n" + item["path"],
                          batch=batch, backupId=identity, path=item["path"], related=selected["group"], _checked=checked,
                          paths=[item["path"]], item={"name": selected["app"], "path": item["path"]})
        elif item["kind"] == "注册表备份":
            backup = Path(item["backup"])
            root = self._journal.root.parent / "Backups"
            try:
                if backup.parent != root or backup.suffix.casefold() != ".reg" or linked(root.lstat()):
                    raise ValueError(tr("备份位置与 ClearSweep 的备份目录不匹配。"))
                if not backup.is_file() or linked(backup.lstat()):
                    raise ValueError(tr("找不到普通的备份文件。"))
            except (OSError, ValueError) as error:
                self.information.emit(tr("无法定位备份"), str(error))
                return
            self._open_recovery_location("/select," + str(backup))

    @Slot(bool)
    @Slot(bool, str)
    def exportHistory(self, show_paths, language="zh-CN"):
        selected = self.selectedHistory
        if self._busy or not selected:
            return
        related = self._history_index.group(selected["group"])
        tr = self.ui_text
        rows = []
        for row in reversed(related):
            detail = tr("路径和诊断详情已隐藏")
            if show_paths:
                message = row["message"] if language == "zh-CN" else review_text(row["message"], tr)
                parts = [message, row["source"], row["location"]]
                if not row.get("reviewScope") and row["action"] not in SPACE_RECYCLES:
                    parts.extend(row["requested"])
                for item in row["items"]:
                    fields = (tr(item["kind"]), item["path"], item.get("view"), item["backup"], item.get("error"))
                    parts.append(" · ".join(str(field) for field in fields if field))
                detail = "\n".join(filter(None, parts))
            scope = review_details(row, show_paths, tr)
            if scope:
                detail = scope + "\n" + detail
            target = tr(row["app"]) if row["action"] in ACTIVITY_ACTIONS or row["action"] in CONFIG_WRITES else row["app"]
            rows.append((row["id"], row["time"], target, tr(row["label"]), tr(row["state"]), detail))
        headings = ("操作编号", "时间", "目标", "操作", "结果", "详情")
        self._choose_html("卸载结果报告", "ClearSweep-report.html",
                          tuple(map(tr, headings)), rows, language=language)

    @Slot()
    def exportAppsHtml(self):
        if not self._busy and not self._picker.active:
            rows = [inventory_html_row(app) for app in self._filtered]
            self._choose_html("应用清单", "ClearSweep-apps.html",
                              INVENTORY_HTML_COLUMNS, rows)

    def _choose_html(self, title, filename, headings, rows, *, language="zh"):
        report_title = self.ui_text(title) if language != "zh" else title
        def save(path):
            try:
                write_atomic(path, html_table(report_title, headings, rows, language=language))
                self._status = "已导出 " + title
            except OSError as error:
                self._status = str(error)
                self.operationFailed.emit(self.ui_text("导出未完成"), self._status)
            self.changed.emit()
        self._picker.request("save", "导出" + title, save, extension=".html", filename=filename)

    def _export_csv(self, file, rows):
        try:
            data = inventory_csv(rows)
            write_atomic(file, data)
            self._status = f"已导出 {len(rows)} 个应用"
        except (OSError, csv.Error, UnicodeError) as error:
            self._status = str(error)
            self.operationFailed.emit(self.ui_text("导出未完成"), self._status)
        self.changed.emit()


def host_origin(value: str, now: float) -> float | None:
    """Use a plausible same-boot QPC timestamp for diagnostics only."""
    if re.fullmatch(r"[0-9]{1,20}:[0-9]{1,12}", value):
        ticks, frequency = map(int, value.split(":"))
        if ticks and frequency:
            start = ticks / frequency
            if 0 <= now - start <= 180:
                return start
    return None


class Startup(QObject):
    """Track the first frame and the first successful inventory independently."""
    def __init__(self, backend):
        super().__init__(backend)
        self.backend = backend
        self.timings = {"pythonStarted": PYTHON_STARTED, **IMPORT_CHECKPOINTS, "importsReady": IMPORTS_READY}
        stamp = os.environ.pop("CLEARSWEEP_START_TICKS", "")
        if backend.menuSupported:
            start = host_origin(stamp, PYTHON_STARTED)
            if start is not None:
                self.timings["hostStarted"] = start
        backend._startup_timings = self.timings
        backend.loaded.connect(self.inventory_ready)

    def start_inventory(self):
        self.timings["inventoryStarted"] = perf_counter()
        self.backend._submit("inventory")

    @Slot()
    def first_frame(self):
        if "firstFrame" in self.timings:
            return
        self.timings["firstFrame"] = perf_counter()
        close_splash()
        self.write_report()
        result = self.backend._startup_inventory_result
        self.backend._startup_inventory_result = None
        if result is not None:
            self.backend._completed(*result)
        if "--exit-after-startup" not in sys.argv and "--smoke" not in sys.argv:
            QTimer.singleShot(1500, self.backend.updates, self.backend.updates.checkOnStartup)
            QTimer.singleShot(1800,self.backend.scanPlan,self.backend.scanPlan.activate)

    @Slot()
    def inventory_ready(self):
        self.backend.loaded.disconnect(self.inventory_ready)
        self.timings["inventoryReady"] = perf_counter()
        if '--check-tls' in sys.argv:
            from PySide6.QtNetwork import QSslSocket
            self.runtime_check=dict(tlsBackends=QSslSocket.availableBackends(),activeTlsBackend=QSslSocket.activeBackend(),tlsSupported=QSslSocket.supportsSsl())
        if {"--probe-privileges","--exit-after-startup","--startup-report"} <= set(sys.argv[1:]):
            self.runtime_check=getattr(self,"runtime_check",{})
            self.runtime_check.update(machineHost=self.backend.machineActionsAvailable,
                                      portableActive=self.backend.portableProfile.connected,
                                      qtPlatform=QGuiApplication.platformName(),
                                      inventoryComplete=self.backend._inventory_complete,
                                      accountVerified=self.backend.accountVerified,readOnlyProbe=True)
            if self.backend.machineActionsAvailable:
                try:
                    response=invoke(desktop_account.CHECK,request=uuid4().hex,expectedAccount=self.backend._session.process)
                    self.runtime_check["verifiedHost"]=response["state"]=="hosted"
                except (RuntimeError, PermissionError):
                    self.runtime_check["verifiedHost"]=False
        self.write_report()

    def write_report(self):
        if "--exit-after-startup" in sys.argv and "firstFrame" in self.timings and "inventoryReady" in self.timings:
            QTimer.singleShot(350, QGuiApplication.instance().quit)
        if "--startup-report" not in sys.argv:
            return
        from ctypes import windll

        origin = self.timings.get("hostStarted", PYTHON_STARTED)
        if "--launch-clock" in sys.argv:
            origin = float(sys.argv[sys.argv.index("--launch-clock") + 1])
        report = {key + "Ms": round((value-origin)*1000, 1) for key, value in self.timings.items()}
        report["includesBootloader"] = "--launch-clock" in sys.argv or "hostStarted" in self.timings
        report["elevated"] = bool(windll.shell32.IsUserAnAdmin())
        report['quickPythonBindingsLoaded']='PySide6.QtQuick' in sys.modules
        report['openGLPythonBindingsLoaded']='PySide6.QtOpenGL' in sys.modules
        if hasattr(self,'runtime_check'):report.update(self.runtime_check)
        try:
            Path(sys.argv[sys.argv.index("--startup-report") + 1]).write_text(json.dumps(report, indent=2), encoding="utf-8")
        except OSError:
            pass


def check_desktop(app, icon):
    """Before loading personal data, allow a failed shell check to be retried."""
    session = desktop_account.probe(labels=True)
    if session.verified:
        return session
    close_splash()
    locale = QLocale.system().name()
    language = ("zh-TW" if locale in ("zh_TW", "zh_HK", "zh_MO") else
                "zh-CN" if locale.startswith("zh") else "ja-JP" if locale.startswith("ja") else "en-US")
    style = Appearance(transient_language=language)
    gate = QQmlApplicationEngine()
    gate.rootContext().setContextProperty("appearance", style)
    gate.load(QUrl("qrc:/ClearSweep/ui/AccountCheck.qml") if getattr(sys, "frozen", False)
              else QUrl.fromLocalFile(str(BASE / "ui" / "AccountCheck.qml")))
    if not gate.rootObjects():
        raise RuntimeError("Cannot load account check")
    window = gate.rootObjects()[0]
    window.setIcon(icon)
    loop = QEventLoop()

    def show_state():
        window.setProperty("processName", session.process_name or session.process)
        window.setProperty("desktopName", session.desktop_name or session.desktop)
        window.setProperty("different", bool(session.process and session.desktop and session.process != session.desktop))

    def retry():
        nonlocal session
        session = desktop_account.probe(labels=True)
        if session.verified:
            window.close()
        else:
            show_state()
            window.setProperty("retried", True)

    show_state()
    window.retryRequested.connect(retry)
    window.visibleChanged.connect(lambda visible: None if visible else loop.quit())
    auto_quit = app.quitOnLastWindowClosed()
    app.setQuitOnLastWindowClosed(False)
    try:
        window.show()
        loop.exec()
    finally:
        app.setQuitOnLastWindowClosed(auto_quit)
    return session if session.verified else None


def main():
    app_started = perf_counter()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            ctypes.c_wchar_p("AirYang.ClearSweep.Desktop")
        )
    app = QGuiApplication(sys.argv)
    ui_font = QFont('Microsoft YaHei UI')
    ui_font.setPixelSize(13)
    app.setFont(ui_font)
    app.setApplicationName("ClearSweep")
    app.setOrganizationName("ClearSweep")
    if getattr(sys, "frozen", False):
        import resources_rc
        icon = QIcon(":/ClearSweep/ClearSweep.png")
        qml_url = QUrl("qrc:/ClearSweep/Main.qml")
    else:
        icon_file = BASE / "ClearSweep.png"
        icon = QIcon(str(icon_file if icon_file.is_file() else BASE / "ClearSweep.ico"))
        qml_url = QUrl.fromLocalFile(str(BASE / "Main.qml"))
    app.setWindowIcon(icon)
    # QML loads the native Quick renderer; Python Quick bindings are unused.
    os.environ['QT_QUICK_CONTROLS_STYLE']='Basic'
    session = check_desktop(app, icon)
    if session is None:
        return 0
    engine = QQmlApplicationEngine()
    backend = Backend(session)
    settings_path=sys.argv[sys.argv.index('--appearance-file')+1] if '--appearance-file' in sys.argv else None
    appearance=Appearance(settings_path, picker=backend.picker)
    backend.ui_text = appearance.ui_text
    if not settings_path and "--smoke" not in sys.argv:
        backend.portableProfile.attach(appearance)
    engine.rootContext().setContextProperty("backend", backend)
    engine.rootContext().setContextProperty("appearance", appearance)
    startup = Startup(backend)
    if LAUNCH_LOCATION is not None:
        backend.prime_location(LAUNCH_LOCATION)
    if "--smoke" not in sys.argv:
        startup.start_inventory()
    qml_started = perf_counter()
    report_stage('interface')
    engine.load(qml_url)
    if not engine.rootObjects(): return 1
    window = engine.rootObjects()[0]
    window.setIcon(icon)
    window.frameSwapped.connect(startup.first_frame, Qt.ConnectionType.QueuedConnection)
    startup.timings.update(appStarted=app_started, qmlStarted=qml_started, qmlLoaded=perf_counter())
    appearance.restore_window(window)
    appearance.attach_window(window)
    report_stage('window')
    for signal in (window.xChanged,window.yChanged,window.widthChanged,window.heightChanged,window.visibilityChanged):
        signal.connect(lambda *_:appearance.remember_window(window))
    app.aboutToQuit.connect(lambda:(appearance.remember_window(window),appearance.save()))
    app.aboutToQuit.connect(backend.space.cancel)
    app.aboutToQuit.connect(backend.cancelScan)
    app.commitDataRequest.connect(backend.sessionEnding, Qt.ConnectionType.DirectConnection)
    app.aboutToQuit.connect(backend.sessionEnding)
    if "--size" in sys.argv:
        width, height = map(int, sys.argv[sys.argv.index("--size") + 1].split("x"))
        window.setWidth(width)
        window.setHeight(height)
    if "--smoke" in sys.argv:
        output = Path(sys.argv[sys.argv.index("--smoke") + 1]); output.mkdir(parents=True, exist_ok=True)
        def capture():
            try:
                if not backend._all: raise AssertionError("Inventory is empty")
                original = backend.visibleCount
                backend.search("Adobe")
                assert all("adobe" in a["name"].casefold() or "adobe" in a["publisher"].casefold() for a in backend.apps)
                backend.search("")
                assert backend.visibleCount == original
                backend.sort(1)
                assert [a["sizeMB"] for a in backend.apps] == sorted((a["sizeMB"] for a in backend.apps), reverse=True)
                backend.sort(0)
                screenshots = []
                def capture_page(index=0):
                    if index >= 4:
                        result = {"apps": backend.count, "ownIcons": sum(a["ownIcon"] for a in backend._all), "startup": len(backend._startup), "screenshots": screenshots}
                        (output / "qt-verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                        app.exit(0)
                        return
                    if index == 3:
                        backend.navigate(4)
                        backend.space.choose()
                        backend.picker.browse(str(output.resolve()))
                    elif index == 1:
                        backend.scan()
                    else:
                        backend.navigate(index)
                    def snap():
                        if backend.busy: QTimer.singleShot(150, snap); return
                        if index == 3:
                            picker = window.findChild(QObject, "clearSweepFilePicker")
                            if picker is None or not picker.property("visible") or icon.pixmap(32).isNull():
                                (output / "qt-error.txt").write_text("Packaged file picker or icon unavailable", encoding="utf-8")
                                app.exit(2)
                                return
                        path = output / f"Qt-page-{index}.png"
                        if not window.screen().grabWindow(int(window.winId())).save(str(path)): raise AssertionError("Screenshot failed")
                        screenshots.append(str(path))
                        QTimer.singleShot(150, lambda: capture_page(index + 1))
                    QTimer.singleShot(700, snap)
                capture_page()
            except Exception:
                (output / "qt-error.txt").write_text(traceback.format_exc(), encoding="utf-8"); app.exit(2)
        backend.loaded.connect(lambda: QTimer.singleShot(700, capture))
        startup.start_inventory()
        QTimer.singleShot(60000, lambda: app.exit(3))
    return app.exec()


if __name__ == "__main__":
    try: sys.exit(main())
    except Exception:
        if desktop_account.probe().verified:
            (Path(os.environ.get("LOCALAPPDATA", ".")) / "ClearSweep-Qt-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise

