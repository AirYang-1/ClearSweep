import unittest
from unittest.mock import patch
import base64
from datetime import date, timedelta
import os
from pathlib import Path
import uuid
import subprocess
import csv
import json
import tempfile
import winreg
from PySide6.QtCore import QCoreApplication, QThreadPool
from batch_residual import ACTION as BATCH_RESIDUAL_ACTION, remaining_rows, selected_roots
from qt_app import ALL_APPS_CATEGORY, FAVORITES_CATEGORY, Backend, Startup, native, observe_inventory, product_url, registry_location
from operations import FILE_BACKUP_KIND, HiddenListings, InventoryView, OperationJournal, html_table, msi_outcome
import store_apps
import desktop_account
from desktop_account import DesktopSession


def entry(identity, category, name, size=0, days=0):
    return dict(id=identity, category=category, name=name, publisher="Example",
                sizeMB=size, date=(date.today()-timedelta(days=days)).isoformat())


def desktop_entry(identity, name):
    key = "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + identity
    return dict(entry(identity, "apps", name), readOnly=False, version="1.0", registryRevision="42",
                key=key, hive="CurrentUser", view="Registry64", source="HKEY_CURRENT_USER\\" + key,
                location=r"C:\Fixture", command=f'"C:\\Fixture\\{identity}.exe"', icon="")


class HiddenListingTests(unittest.TestCase):
    def test_persisted_hide_uses_registration_identity_and_version(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            path = Path(directory) / "HiddenListings.json"
            first = HiddenListings(path)
            app = dict(id="Registry32/Example", name="同名软件", version="1.0", location=r"C:\Fixture")
            first.set(app, True)
            second = HiddenListings(path)
            second.load()
            self.assertTrue(second.contains(app))
            self.assertFalse(second.contains(dict(app, version="2.0")))
            self.assertFalse(second.contains(dict(app, id="Registry64/Example")))
            second.set(dict(app, version="2.0"), False)
            self.assertTrue(second.contains(app))
            second.set(app, False)
            first.load()
            self.assertFalse(first.contains(app))


class InventoryViewTests(unittest.TestCase):
    def test_view_edits_preserve_other_instance_changes_and_product_identity(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            first = InventoryView(Path(directory) / "InventoryView.json")
            second = InventoryView(first.path)
            app = entry("Registry64/fixture", "apps", "Example App")
            first.show_column("version", True)
            second.assign_group(app, " Review   Tools ")
            first.show_column("version", False)
            self.assertEqual(first.group_for(dict(app, version="2.0")), "Review Tools")
            self.assertFalse(first.group_for(dict(app, publisher="Another publisher")))
            self.assertFalse(first.group_for(dict(app, id="Registry32/fixture")))
            second.load()
            self.assertEqual(second.state["columns"], list(second.default_columns))
            second.show_column("date", False)
            first.reset_columns()
            second.load()
            self.assertTrue(second.state["grouped"])
            self.assertEqual(second.state["columns"], list(second.default_columns))
            second.assign_group(app, "")
            self.assertFalse(second.group_for(app))

    def test_grouping_uses_filtered_rows_and_preserves_uninstall_identity_and_export(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            backend = Backend()
            backend._inventory_view = InventoryView(Path(directory) / "InventoryView.json")
            backend._hidden_listings = HiddenListings(Path(directory) / "HiddenListings.json")
            backend._all = [dict(entry("a", "apps", "Normal A", 12), version="1.0"),
                            dict(entry("b", "apps", "Normal B", 8), version="2.0")]
            backend._filter()
            backend.select("b")
            self.assertTrue(backend.setAppGroup("b", "测试分组"))
            self.assertEqual([(app["id"], app["viewGroupTitle"]) for app in backend.apps],
                             [("b", "测试分组"), ("a", "未分组")])
            backend.setAppColumn("publisher", False)
            self.assertEqual(backend.selected["id"], "b")
            with patch.object(backend, "_choose_html") as export:
                backend.exportAppsHtml()
                self.assertEqual([row[:3] for row in export.call_args.args[-1]],
                                 [("Normal B", "Example", "2.0"), ("Normal A", "Example", "1.0")])
            backend.hideSelectedListing()
            backend.cancel()
            self.assertEqual(backend.visibleCount, 2)
            backend.hideSelectedListing()
            backend.accept()
            self.assertEqual([app["id"] for app in backend.apps], ["a"])
            backend.setCategory(2)
            self.assertEqual(backend.selectedAppGroup, "测试分组")
            backend.showSelectedListing()
            backend.setCategory(0)
            backend.search("Normal B")
            self.assertEqual([(app["id"], app["viewGroupTitle"]) for app in backend.apps], [("b", "测试分组")])
            backend.setAppGroupsVisible(False)
            self.assertEqual(backend.apps[0]["viewGroupTitle"], "")

    def test_all_visible_search_and_favorites_preserve_scope_and_identity(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            backend = Backend()
            path = Path(directory) / "InventoryView.json"
            backend._inventory_view = InventoryView(path)
            backend._hidden_listings = HiddenListings(Path(directory) / "HiddenListings.json")
            app = dict(entry("desktop", "apps", "Desktop client"), location=r"C:\Programs\Common\Client")
            hidden = entry("hidden", "apps", "Hidden client")
            backend._hidden_listings.set(hidden, True)
            backend._all = [app, hidden, entry("system", "system", "System client")]
            with patch.object(backend, "_submit") as submit:
                backend.setCategory(ALL_APPS_CATEGORY)
                submit.assert_called_once_with("store")
            self.assertEqual({row["id"] for row in backend.apps}, {"desktop", "system"})
            store = dict(entry("store", "store", "Store client"), storeAccount="account", readOnly=False)
            backend._completed("store", dict(apps=[store], accountVerified=True), "")
            self.assertEqual({row["listCategory"] for row in backend.apps}, {"应用程序", "系统组件", "商店应用"})
            backend.search("Programs/Common")
            self.assertEqual([row["id"] for row in backend.apps], ["desktop"])
            backend.setAppFavorite("desktop", True)
            backend.search("")
            backend.setAppFavorite("store", True)
            reopened = InventoryView(path)
            reopened.load()
            self.assertTrue(reopened.is_favorite(dict(app, version="2.0")))
            self.assertFalse(reopened.is_favorite(dict(app, publisher="Different")))
            self.assertFalse(reopened.is_favorite(store))
            backend.setCategory(FAVORITES_CATEGORY)
            self.assertEqual([row["id"] for row in backend.apps], ["desktop"])
            backend.setAppFavorite("desktop", False)
            self.assertFalse(backend.apps)

    def test_quick_uninstall_confirms_clicked_row_and_protects_hidden_or_ineligible_apps(self):
        backend = Backend()
        apps = [desktop_entry(identity, name)
                for identity, name in (("a", "First"), ("b", "Second"), ("c", "Stale"))]
        apps[2]["registryRevision"] = ""
        backend._all = apps + [dict(entry("driver", "components", "Protected"), readOnly=True)]
        backend._store = [dict(entry("pkg", "store", "Store App"), readOnly=False, storeAccount="account", version="1")]
        backend._store_loaded = backend._store_account_verified = True
        backend.setCategory(ALL_APPS_CATEGORY)
        backend.select("a")
        with patch.object(backend, "_submit") as submit:
            for denied in ("c", "driver", "missing"):
                backend.uninstallFromList(denied)
                self.assertIsNone(backend._pending)
            backend.uninstallFromList("b")
            self.assertEqual(backend._pending[1]["app"]["id"], "b")
            self.assertEqual(backend.selected["id"], "a")
            backend.uninstallFromList("pkg")
            self.assertEqual(backend._pending[0], "uninstall")
            backend.cancel()
            submit.assert_not_called()
            backend.uninstallFromList("pkg")
            self.assertEqual(backend._pending[0], "uninstall-store")
            backend.accept()
            self.assertEqual(submit.call_args.kwargs["app"]["id"], "pkg")
        backend.search("first")
        backend.uninstallFromList("b")
        self.assertIsNone(backend._pending)


class OperationJournalTests(unittest.TestCase):
    def test_interruption_and_partial_results_keep_the_uninstall_group(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            journal = OperationJournal(Path(directory))
            uninstall = journal.start("uninstall", {}, {"name": "示例"}, "")
            self.assertEqual(journal.list_entries()[0][0]["state"], "待核对")
            result = journal.complete(uninstall, dict(exitCode=3010, canReview=True, recordPresent=False), "")
            self.assertEqual(result["state"], "待重启")
            cleanup = journal.start("recycle", {"paths": ["a", "b"]}, {"name": "示例"}, uninstall["id"])
            journal.complete(cleanup, dict(items=[dict(path="a", recycledPath="receipt")]), "b 占用")
            rows, skipped = journal.list_entries()
            self.assertEqual(skipped, 0)
            self.assertEqual(len(rows), 2)
            self.assertEqual({row["group"] for row in rows}, {uninstall["id"]})
            partial = next(row for row in rows if row["action"] == "recycle")
            self.assertEqual(partial["state"], "部分完成")
            self.assertEqual(partial["items"][0]["path"], "a")
            self.assertEqual(partial["requested"], ["a", "b"])

    def test_html_report_escapes_record_content(self):
        content = html_table("记录", ("应用",), [("<script>alert(1)</script>",)]).decode("utf-8")
        self.assertNotIn("<script>", content)
        self.assertIn("&lt;script&gt;", content)
        self.assertIn('lang="zh"', content)
        self.assertNotIn('lang="en" ', html_table("title", (), [], language='en" onload="x').decode())

    def test_history_refresh_clears_stale_selection_and_read_warnings(self):
        backend = Backend()
        backend._history = [dict(id="old")]
        backend._selected_history = "old"
        with patch.object(backend._journal, "list_entries", side_effect=[OSError("offline"), ([], 2), ([], 0)]):
            backend._load_history()
            self.assertEqual(backend.selectedHistory, {})
            self.assertIn("offline", backend.historyWarning)
            backend._load_history()
            self.assertIn("2", backend.historyWarning)
            backend._load_history()
            self.assertEqual(backend.historyWarning, "")

    def test_localized_restore_rejects_mismatched_path_or_backup_identity(self):
        backend = Backend()
        backend.ui_text = lambda key: "tr-" + key
        batch = "b" * 32
        path = r"C:\Fixture\设置"
        item = dict(kind=FILE_BACKUP_KIND, path=path, backupId="a" * 32)
        record = dict(id="operation-" + batch, app="设置", group="group", fileBatch=batch,
                      requested=[path], items=[item])
        backend._selected_history = record["id"]
        messages = []
        backend.information.connect(lambda title, body: messages.append((title, body)))
        for change in (dict(requested=[]), dict(fileBatch="c" * 32), dict(items=[dict(item, backupId="bad")])):
            backend._history = [dict(record, **change)]
            backend.openRecoveryItem(0)
            self.assertIsNone(backend._pending)
            self.assertEqual(messages.pop(), ("tr-无法定位文件备份", "tr-备份编号或原路径与所选操作不匹配。"))
        backend._history = [record]
        for state in ("", "checking", "missing", "conflict", "modified", "unknown", "restricted", "backup-incomplete",
                      "blocked", "other-account", "startup-legacy"):
            backend._recovery_statuses = dict(record=record["id"], states=[state])
            backend.openRecoveryItem(0)
            self.assertIsNone(backend._pending, state)
        backend._recovery_statuses = dict(record="different", states=["present"])
        backend.openRecoveryItem(0)
        self.assertIsNone(backend._pending)
        backend._recovery_statuses = dict(record=record["id"], states=["present"])
        backend.openRecoveryItem(0)
        self.assertEqual(backend._pending[1]["path"], path)
        self.assertEqual(backend._pending[1]["related"], "group")
        backend._recovery_statuses = dict(record=record["id"], states=["conflict"])
        with patch.object(backend, "_submit") as submit:
            backend.accept()
            submit.assert_not_called()
            backend._recovery_statuses = dict(record=record["id"], states=["present"])
            backend.openRecoveryItem(0)
            backend.accept()
            self.assertEqual(submit.call_args.args, ("restore-files",))
            self.assertNotIn("_checked", submit.call_args.kwargs)

    def test_backup_browser_only_opens_owned_folders_even_when_files_are_missing(self):
        backend = Backend()
        batch, identity = "a"*32, "b"*32
        with tempfile.TemporaryDirectory() as folder, patch.object(backend, "_open_recovery_location") as launch:
            root = Path(folder)
            backend._journal = OperationJournal(root / "Operations")
            row = dict(id="op-"+batch, fileBatch=batch,
                       items=[dict(kind=FILE_BACKUP_KIND, backupId=identity, backup=r"C:\Windows")])
            backend._history, backend._selected_history = [row], row["id"]
            backend.openBackupFolder(0)
            launch.assert_not_called()
            parent = root / "FileBackups" / batch
            parent.mkdir(parents=True)
            backend.openBackupFolder(0)
            launch.assert_called_once_with(str(parent))
            (parent / identity).mkdir()
            backend.openBackupFolder(0)
            launch.assert_called_with(str(parent / identity))
            row["items"][0]["backupId"] = ".."
            backend.openBackupFolder(0)
            launch.assert_called_with(str(root / "FileBackups"))
            (root / "DisabledStartupV2").mkdir()
            backend.openBackupFolder(-1)
            launch.assert_called_with(str(root / "DisabledStartupV2"))

    def test_mismatched_backup_is_not_probed_or_reported_as_restorable(self):
        backend = Backend()
        backend._page = 5
        row = dict(id="op-" + "a"*32, fileBatch="b"*32, requested=["fixture"],
                   items=[dict(kind=FILE_BACKUP_KIND, path="fixture", backupId="c"*32)])
        backend._history = [row]
        with patch.object(QThreadPool, "globalInstance") as pool:
            backend.selectHistory(row["id"])
            job = pool.return_value.start.call_args.args[0]
            self.assertNotIn("path", job.payload["items"][0])
            job.signals.done.emit("recovery-status", ["present"], "")
            self.assertEqual(backend.recoveryStatuses["states"], ["backup-incomplete"])

    def test_interrupted_recycle_only_indexes_committed_backups_for_requested_paths(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            journal = OperationJournal(Path(directory) / "Operations")
            original = r"C:\Fixture\数据"
            record = journal.start("recycle", {"paths": [original], "backupFiles": True}, {"name": "测试"}, "")
            batch = journal.backup_root / record["fileBatch"]
            valid_id = uuid.uuid4().hex
            for name, path in ((valid_id, original), (".pending-" + uuid.uuid4().hex, original),
                               (uuid.uuid4().hex, r"C:\Fixture\Other")):
                folder = batch / name
                folder.mkdir(parents=True)
                (folder / "snapshot.json").write_text(json.dumps({"path": path}), encoding="utf-8")
            entries, skipped = journal.list_entries()
            self.assertEqual(skipped, 0)
            self.assertEqual(entries[0]["state"], "待核对")
            self.assertEqual(entries[0]["items"], [dict(kind=FILE_BACKUP_KIND, path=original,
                                                       backup=str(batch / valid_id), backupId=valid_id)])

    def test_backup_location_cannot_open_arbitrary_history_file(self):
        backend = Backend()
        backend._history = [dict(id="fixture", items=[dict(kind="注册表备份", path="source", backup=r"C:\Windows\system.ini")])]
        backend._selected_history = "fixture"
        with patch.object(backend, "_open_recovery_location") as launch:
            backend.openRecoveryItem(0)
        launch.assert_not_called()

    def test_recovery_check_discards_previous_selection_and_does_not_set_global_busy(self):
        backend = Backend()
        backend._page = 5
        backend._history = [dict(id=identity, items=[dict(kind="回收站", backup=identity)])
                            for identity in ("first", "second")]
        with patch.object(QThreadPool, "globalInstance") as pool:
            start = pool.return_value.start
            backend.selectHistory("first")
            first = start.call_args.args[0]
            backend.selectHistory("second")
            self.assertTrue(first.stop.is_set())
            self.assertEqual(start.call_count, 1)
            self.assertFalse(backend.busy)
            first.signals.done.emit("recovery-status", ["present"], "")
            self.assertEqual(backend.recoveryStatuses, dict(record="second", states=["checking"]))
            self.assertEqual(start.call_count, 2)
            second = start.call_args.args[0]
            second.signals.done.emit("recovery-status", None, "timed out")
            self.assertEqual(backend.recoveryStatuses, dict(record="second", states=["unknown"]))
            backend.navigate(0)
            self.assertEqual(backend.recoveryStatuses, {})


class BackupFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        from threading import Event
        directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent/"fixtures")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)/"ClearSweep"
        self.stop = Event()
        self.journal = OperationJournal(self.root/"Operations")
        stamp = "20261227-100000-"+"a"*32
        self.reg = self.root/"Backups"/(stamp+".reg")
        self.xml = self.root/"DisabledStartupV2"/("b"*32+".xml")
        self.zip = self.reg.parent/"DesktopIntegration"/("Shell-"+stamp+".zip")
        self.files = self.root/"FileBackups"/("c"*32)/("d"*32)
        self.manifest = self.files/"snapshot.json"
        for path in (self.reg,self.xml,self.zip,self.manifest):
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b"private fixture; never parse")

    def scan(self, records=()):
        from backup_catalog import BackupCatalog
        return BackupCatalog.scan(self.root,"sid",records,self.stop)

    def test_discovery_without_a_journal_never_opens_or_promotes_backup_contents(self):
        with patch.object(Path,"read_bytes",side_effect=AssertionError),patch.object(Path,"read_text",side_effect=AssertionError):
            catalog = self.scan()
            result = catalog.view(unmatched=True)
            self.assertEqual((result["total"],result["limited"],result["skipped"]),(4,False,0))
            self.assertEqual({catalog.locate(row["token"]) for row in result["rows"]},
                             {self.reg,self.xml,self.zip,self.files})
            self.assertEqual(catalog.view(query="sHeLL-")["total"],1)
            self.assertEqual(catalog.view(query=self.files.parent.name)["total"],1)
            self.assertNotIn(str(self.root),str(result))
            self.assertNotIn("private",str(result))
        self.assertEqual(self.journal.list_entries(),([],0))
        self.assertFalse(self.journal.root.exists())

    def test_match_by_type_and_full_path_across_pages_without_trusting_history_targets(self):
        records = [dict(id=str(i),items=[]) for i in range(300)]
        records[-1]["items"] = [dict(kind="启动项备份",backup=str(self.xml).upper()),
                                dict(kind=FILE_BACKUP_KIND,backup=str(self.files)),
                                dict(kind="注册表备份",backup=str(self.xml.parent/self.reg.name)),
                                dict(kind="启动项备份",backup=str(self.reg))]
        catalog = self.scan(records)
        self.assertEqual({row["name"] for row in catalog.view(unmatched=True)["rows"]},{self.reg.name,self.zip.name})
        self.assertEqual(catalog.view(self.xml.name)["rows"][0]["matches"],1)
        multiple = self.scan(records+[dict(id="other",items=records[-1]["items"])])
        self.assertEqual(multiple.view(self.xml.name)["rows"][0]["matches"],2)

    def test_only_owned_layouts_are_listed_and_changes_invalidate_location(self):
        for path in (self.xml.parent/"other.xml", self.reg.parent/"history.reg",
                     self.reg.with_suffix(".reg.exe"), self.files/self.reg.name):
            path.write_bytes(b"not a backup")
        self.manifest.unlink()
        catalog = self.scan()
        self.assertEqual(catalog.view()["total"],4)
        missing = catalog.view(self.files.name)["rows"][0]
        self.assertTrue(missing["missing"])
        self.manifest.write_bytes(b"new")
        with self.assertRaises(ValueError):
            catalog.locate(missing["token"])
        old = catalog.view(self.reg.name)["rows"][0]["token"]
        self.reg.rename(self.reg.with_suffix(".old"))
        self.reg.write_bytes(b"replaced")
        with self.assertRaises(ValueError):
            catalog.locate(old)
        with self.assertRaises(KeyError):
            catalog.locate(str(self.reg))
        # Both names of a hard link must be ignored.
        (self.reg.parent/"copy").hardlink_to(self.reg)
        self.assertEqual(self.scan().view()["total"],3)
        self.assertEqual(self.scan().view()["skipped"],1)

    def test_linked_parent_read_failure_cancel_limit_and_paging_are_distinct(self):
        from backup_catalog import PAGE_SIZE
        with patch("backup_catalog.linked",return_value=True):
            report = self.scan().view()
            self.assertFalse(report["rows"])
            self.assertGreater(report["skipped"],0)
        with patch("backup_catalog.os.scandir",side_effect=PermissionError):
            report = self.scan().view()
            self.assertFalse(report["rows"])
            self.assertGreater(report["skipped"],0)
        with patch("backup_catalog.MAX_VISITS",1):
            self.assertTrue(self.scan().view()["limited"])
        for i in range(PAGE_SIZE):
            (self.xml.parent/f"{i:032x}.xml").write_bytes(b"test")
        catalog = self.scan()
        self.assertEqual((catalog.view()["pages"],len(catalog.view(page=45)["rows"])),(2,4))
        self.assertEqual(catalog.view("shell",page=2)["page"],1)
        self.assertGreaterEqual(catalog.view(catalog.view()["rows"][0]["modified"][:10])["total"],1)
        self.stop.set()
        self.assertIsNone(self.scan())

    def test_timestamps_within_a_minute_and_unreadable_history(self):
        from datetime import datetime
        moment = datetime(2026,1,1,12,0,15).timestamp()
        # Neither file names nor the display precision determine the order.
        for index, path in enumerate((self.zip,self.xml,self.reg,self.files)):
            os.utime(path,(moment+index,moment+index))
        self.journal.root.mkdir()
        unreadable = self.journal.root/"fixture.json"
        unreadable.write_bytes(b"invalid")
        records, skipped = self.journal.list_entries()
        self.assertEqual((records,skipped),([],1))
        rows = self.scan(records).view("2026-01-01",unmatched=True)["rows"]
        self.assertEqual([item["name"] for item in rows],[self.files.name,self.reg.name,self.xml.name,self.zip.name])
        self.assertEqual(unreadable.read_bytes(),b"invalid")

    def test_stale_worker_account_changes_and_replaced_files_never_launch_explorer(self):
        b = Backend()
        b._journal = self.journal
        with patch.object(QThreadPool, "globalInstance"),patch.object(b,"_open_recovery_location") as open_file:
            b.showBackupFiles(True)
            self.assertFalse(b.backupFiles["active"])
            b.navigate(5)
            b.setHistoryView("",True,"")
            b.showBackupFiles(True)
            old = b._catalog_job
            b.refresh()
            current = b._catalog_job
            self.assertTrue(old.stop.is_set())
            old.signals.done.emit("backup-catalog",self.scan(),"")
            self.assertTrue(b.backupFiles["loading"])
            current.run()
            self.assertFalse(b.backupFiles["loading"])
            xml = next(item for item in b.backupFiles["rows"] if item["kind"]=="startup")
            b.locateBackupFile(xml["token"])
            open_file.assert_called_once_with("/select,"+str(self.xml))
            open_file.reset_mock()
            with patch("desktop_account.require_account",side_effect=PermissionError):
                b.locateBackupFile(xml["token"])
            self.xml.unlink()
            b.locateBackupFile(xml["token"])
            b.locateBackupFile(str(self.reg))
            b.refresh()
            stale = b._catalog_job
            b.navigate(0)
            self.assertTrue(stale.stop.is_set())
            stale.signals.done.emit("backup-catalog",self.scan(),"")
            self.assertFalse(b.backupFiles["active"] or b.backupFiles["rows"])
            open_file.assert_not_called()

class ActivityHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.b = Backend()
        self.b._journal = OperationJournal(Path(folder.name) / "ClearSweep" / "Operations")
        self.b._target = dict(name="unrelated", location=r"C:\other")
        self.b._cleanup_group = "other-group"
        self.sid = self.b._session.process
        self.paths = [r"C:\private\first.txt", r"C:\private\second.txt"]
        self.backup = str(Path(folder.name) / "ClearSweep" / "Backups" / ("20261227-101010-" + "b"*32 + ".reg"))
        for obj, method in [(self.b, "_start_recovery_check"), (self.b.space, "scan"), (QThreadPool, "globalInstance")]:
            mock = patch.object(obj, method)
            mock.start()
            self.addCleanup(mock.stop)

    def dispatch(self, action, payload, reply):
        b = self.b
        if action == "cache-recycle":
            b.setSpaceSection(3)
            b._completed("cache-scan", dict(items=[dict(path=path, selected=False, canClean=True,
                         stamp="A"*64, bytes=20, measured=True, rule="models") for path in payload["paths"]],
                         ruleSet=dict(section="models",version="2026.12.27.1",rules=[])), "")
            for index in range(len(payload["paths"])):
                b.toggleCache(index, True)
            b.recycleCaches()
            reply["ruleVersion"] = b.cacheRuleVersion
        else:
            b._confirm(action, "test", "mock", **payload)
        b.accept()
        job = b._jobs[0]
        record = job.record
        self.assertEqual(record["group"], record["id"])
        self.assertEqual(record["account"], self.sid)
        self.assertNotIn("unrelated", str(record))
        self.assertEqual(job.payload["expectedAccount"], self.sid)
        def read():
            return json.loads((b._journal.root / (record["id"] + ".json")).read_text(encoding="utf8"))
        self.assertEqual(read()["state"], "待核对")
        with patch("bridge_client.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, json.dumps(dict(ok=True, data=reply)), "")
            job.run()
            run.assert_called_once()
        self.assertFalse(b.busy)
        return read()

    def test_all_space_actions_confirm_only_returned_paths_and_redact_reports(self):
        from bridge_client import SPACE_RECYCLES
        b = self.b
        for action in sorted(SPACE_RECYCLES):
            paths = self.paths[:1] if action in ("space-recycle","tracking-recycle") else self.paths
            payload = (dict(path=paths[0]) if action in ("space-recycle","tracking-recycle") else
                       dict(paths=paths, section="models") if action == "cache-recycle" else
                       dict(items=[dict(path=p, keepPath=r"C:\private\kept.txt") for p in paths]))
            for count in range(len(paths)+1):
                with self.subTest(action=action, count=count):
                    reply = dict(account=self.sid, items=[dict(path=p, recycledPath="bin-"+str(i))
                                 for i,p in enumerate(paths[:count])], message="ok",
                                 error="" if count == len(paths) else "locked " + paths[count])
                    row = self.dispatch(action, payload, reply)
                    self.assertEqual(row["requested"], paths)
                    self.assertEqual([item["path"] for item in row["items"]], paths[:count])
                    self.assertEqual(row["state"], "完成" if count == len(paths) else "部分完成" if count else "失败")
                    if reply["error"]:
                        self.assertEqual(row["message"], reply["error"])
                    b._load_history()
                    b.selectHistory(row["id"])
                    self.assertEqual(b.hasRelatedRecovery, bool(count))
                    with patch.object(b, "_choose_html") as export:
                        b.exportHistory(False)
                        hidden = export.call_args.args[3]
                        self.assertEqual(len(hidden), 1)
                        for token in ("private", "bin-", self.sid, "locked"):
                            self.assertNotIn(token, str(hidden))
                        self.assertIn(f"{count} / {len(paths)}", hidden[0][-1])
                        if action == "cache-recycle":
                            self.assertIn("2026.12.27.1", hidden[0][-1])
                            self.assertIn("AI 模型", hidden[0][-1])
                        b.exportHistory(True)
                        detail = export.call_args.args[3][0][-1]
                        for token in paths + [self.sid]:
                            self.assertIn(token, detail)
                        if action == "duplicate-recycle":
                            self.assertIn("kept.txt", detail)

    def test_cache_history_retains_reviewed_rules_and_never_invents_old_versions(self):
        from qt_app import review_details
        payload = dict(section="apps", rules=["browser", "editors"], ruleVersion="2026.12.27.1",
                       custom=r"C:\private\scope", paths=self.paths)
        record = self.b._journal.start("cache-recycle", payload, {}, "")
        payload["rules"].clear()
        self.assertEqual(record["cacheRuleSet"]["rules"], ["browser","editors"])
        hidden = review_details(record, False, str)
        for value in ("2026.12.27.1", "浏览器缓存", "编辑器缓存"):
            self.assertIn(value, hidden)
        self.assertNotIn("private", hidden)
        record["cacheRuleSet"]["rules"] = [self.paths[0]]
        invalid = review_details(record, False, str)
        self.assertNotIn("private", invalid)
        self.assertIn("无法核对", invalid)
        del record["cacheRuleSet"]
        legacy = review_details(record, False, str)
        self.assertIn("未记录清理规则版本", legacy)
        self.assertNotIn("2026.12", legacy)

    def test_registration_export_remains_locatable_on_post_backup_failure(self):
        from bridge_client import activity_paths
        b = self.b
        for action, payload in [
                ("remove-reference", dict(name="private.exe")),
                ("shell-change", dict(mode="verbs", path=r"HKEY_CURRENT_USER\Software\Classes\*\shell\private")),
                ("shell-change", dict(mode="icons", path=r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Explorer\MyComputer\NameSpace\{12345678-1111-2222-3333-444444444444}"))]:
            path = activity_paths(action, payload)[0]
            for state in ("完成", "部分完成", "失败"):
                with self.subTest(action=action, mode=payload.get("mode"), state=state):
                    saved = state != "失败"
                    data = dict(account=self.sid, view="Registry64", path=path if saved else "",
                                digest="A"*64 if saved else "", backup=self.backup if saved else "",
                                error="" if state=="完成" else "changed " + path, message="ok")
                    row = self.dispatch(action, payload, data)
                    self.assertEqual(row["state"], state)
                    self.assertEqual(row["requested"], [path])
                    b._load_history()
                    b.selectHistory(row["id"])
                    self.assertEqual(b.hasRelatedRecovery, saved)
                    with patch.object(b, "_choose_html") as export:
                        b.exportHistory(False)
                        hidden = str(export.call_args.args[3])
                        for token in ("HKEY_CURRENT_USER", self.sid, "private", ".reg"):
                            self.assertNotIn(token, hidden)
                    if not saved:
                        continue
                    Path(self.backup).parent.mkdir(exist_ok=True, parents=True)
                    Path(self.backup).write_bytes(b"fixture")
                    b._page = 5
                    b.refreshRecoveryStatuses()
                    probe = b._recovery_request[1][0]
                    self.assertEqual((probe["path"],probe["backup"],probe["account"],probe["view"],probe["digest"]),
                                     (path,self.backup,self.sid,"Registry64","A"*64))
                    self.assertEqual(probe["backupOnly"], state == "部分完成")
                    with patch.object(b, "_open_recovery_location") as show:
                        b.openRecoveryItem(0)
                        show.assert_called_once_with("/select," + self.backup)
                    b._page = 0

    def test_cancel_write_failure_and_unverified_response_do_not_invent_success(self):
        b = self.b
        b._confirm("space-recycle", "test", "test", path=self.paths[0])
        b.cancel()
        self.assertEqual(b._journal.list_entries(), ([], 0))
        with patch.object(b._journal, "_save", side_effect=OSError("no space")):
            self.assertFalse(b._submit("download-recycle", items=[dict(path=self.paths[0])]))
        self.assertFalse(b._jobs)
        for reply in (dict(account="other", items=[], message="ok", error=""), "legacy"):
            row = self.dispatch("space-recycle", dict(path=self.paths[0]), reply)
            self.assertEqual(row["state"], "待核对")
            self.assertFalse(row["items"])

    def test_failed_result_write_keeps_pending_and_warns(self):
        b = self.b
        notices, failures = [], []
        b.information.connect(lambda title, text: notices.append(text))
        b.operationFailed.connect(lambda title, text: failures.append(text))
        with patch.object(b._journal, "complete", side_effect=OSError("disk full")):
            for error in ("", "locked"):
                result = dict(account=self.sid, message="ok", error=error,
                              items=[] if error else [dict(path=self.paths[0], recycledPath="bin")])
                row = self.dispatch("space-recycle", dict(path=self.paths[0]), result)
                self.assertEqual(row["state"], "待核对")
                self.assertFalse(row["items"])
        self.assertEqual((len(notices), len(failures)), (1, 1))
        self.assertIn("locked", failures[0])
        for message in (notices[0], failures[0], b.historyWarning):
            self.assertIn("disk full", message)

    def test_permanent_actions_have_no_restore_item_or_clipboard_data(self):
        b = self.b
        payload = dict(account=self.sid, sequence=987654321)
        row = self.dispatch("clipboard-clear", payload, dict(cleared=True, content="unsaved clipboard"))
        self.assertNotIn("unsaved clipboard", str(row))
        self.assertNotIn("sequence", row)
        self.assertEqual(row["state"], "完成")
        for empty in (True, False):
            item = dict(root="D:\\", volume="volume", readable=True, count=0 if empty else 1, bytes=0, detail="")
            payload = dict(account=self.sid, root=item["root"], volume="volume", count=3, bytes=10)
            row = self.dispatch("recycle-bin-empty", payload, dict(item=item, verifiedEmpty=empty, message="done"))
            self.assertEqual(row["state"], "完成" if empty else "待核对")
            b._load_history()
            b.selectHistory(row["id"])
            self.assertIn("无法从恢复中心撤销", b.historyReviewDetails(False, "zh-CN"))
        b.setHistoryView("", True, "")
        self.assertEqual(b.historyTotal, 0)


class PagedHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.backend = Backend()
        self.root = Path(folder.name)
        self.backend._journal = OperationJournal(self.root / "Operations")
        self.backend._journal.root.mkdir()
        probe = patch.object(self.backend, "_start_recovery_check")
        probe.start()
        self.addCleanup(probe.stop)

    def put(self, number, **fields):
        identity = f"record-{number:05}"
        row = dict(id=identity, group=identity, action="uninstall", label="卸载软件", app="Other",
                   appId="other", time="2026-12-27", message="done", state="完成", version="1",
                   source="", location="", requested=[], items=[])
        row.update(fields)
        (self.backend._journal.root / (identity + ".json")).write_text(json.dumps(row), encoding="utf8")
        return row

    def test_boundaries_page_order_search_and_complete_group_from_both_ends(self):
        b = self.backend
        first = self.put(0, app="First", appId="first", location="private")
        count = 1
        for total in (249, 250, 251, 1000):
            with self.subTest(total=total):
                if count > 1:
                    self.put(count - 1)
                for n in range(count, total - 1):
                    self.put(n)
                last = self.put(total - 1, group=first["id"], action="disable", label="禁用启动入口",
                                app="Last", appId="first", items=[dict(kind="启动项备份", path="secret",
                                                                  backup=r"C:\Test\startup-unique.json")])
                count = total
                b._load_history()
                self.assertEqual((b.historyTotal, b.historyPages), (total, (total + 249) // 250))
                self.assertEqual(b.historyWarning, "")
                self.assertEqual(len(b.historyRows), min(total, 250))
                self.assertNotIn("items", b.historyRows[0])
                seen = []
                for page in range(1, b.historyPages + 1):
                    b.goToHistoryPage(page)
                    seen.extend(row["id"] for row in b.history)
                self.assertEqual(seen, [f"record-{n:05}" for n in reversed(range(total))])
                b.goToHistoryPage(0)
                b.goToHistoryPage(b.historyPages + 1)
                self.assertEqual(b.historyPage, b.historyPages)
                for query in ("First", "Last"):
                    b.setHistoryView(query, False, "")
                    self.assertEqual((b.historyPage, b.historyTotal), (1, 1))
                    self.assertTrue(b.hasRelatedRecovery)
                    with patch.object(b, "_choose_html") as save:
                        b.exportHistory(False)
                        report = save.call_args.args[3]
                        self.assertEqual([row[0] for row in report], [first["id"], last["id"]])
                        self.assertNotIn("secret", str(report))
                        self.assertNotIn("private", str(report))
                b.setHistoryView("STARTUP-UNIQUE", True, "")
                self.assertEqual(b.history, [last])
                b.setHistoryView("", False, "")

    def test_old_backups_use_independent_index_and_linked_receipts_stay_scoped(self):
        b = self.backend
        app = dict(id="other-target", name="Companion")
        first = self.put(0, app=app["name"], appId=app["id"])
        shared = self.put(1, action="recycle", label="回收残留", requested=["a", "b"],
                          items=[dict(kind=FILE_BACKUP_KIND, path=key, backup="folder", backupId=key*32)
                                 for key in ("a", "b")],
                          reviewScope=[dict(path="a", bytes=5, included=[], links=[
                              dict(group=first["id"], appId=app["id"], app=app["name"], path="a", relation="相同目录")]),
                                       dict(path="b", bytes=3, included=[], links=[])])
        self.put(2, items=[dict(kind="登记备份失败", path="bad", backup="")])
        reg = self.put(3, action="remove-registry",
                       items=[dict(kind="注册表备份", path="entry", backup=r"C:\Backup\unique.reg")])
        for n in range(4, 255):
            self.put(n)
        b._load_history()
        self.assertFalse(any(row["items"] for row in b.history))
        b.setHistoryView("", True, "")
        self.assertEqual(b.history, [reg, shared])
        for query in ("unique.reg", reg["id"]):
            b.setHistoryView(query, True, "")
            self.assertEqual(b.history, [reg])
        b.setHistoryView("Companion", True, "")
        self.assertEqual(b.selectedHistory["id"], shared["id"])
        b._history_app = app
        b.setHistoryView("a"*32, True, "")
        self.assertEqual(b.selectedHistory["requested"], ["a"])
        b.setHistoryView("b"*32, True, "")
        self.assertEqual(b.historyTotal, 0)
        self.assertFalse(b.selectedHistory)
        with patch.object(b, "_choose_html") as save:
            b.exportHistory(True)
            save.assert_not_called()
        b.setRecoveryGroup(first["id"])
        self.assertEqual(b.selectedHistory["items"], shared["items"][:1])
        with patch.object(b, "_choose_html") as save:
            b.exportHistory(True)
            self.assertEqual([r[0] for r in save.call_args.args[3]], [first["id"], shared["id"]])

    def test_unreadable_records_beyond_page_do_not_hide_older_receipts(self):
        b = self.backend
        backup = self.put(0, action="disable", items=[dict(kind="启动项备份", path="s", backup="old.json")])
        self.put(1, items=[dict(kind=FILE_BACKUP_KIND, path="s", backup="", backupId=[])])
        broken = b._journal.root / "record-00002.json"
        broken.write_text("{", encoding="utf8")
        for n in range(3, 253):
            self.put(n)
        b._load_history()
        self.assertEqual((b.historyTotal, b.historyPages), (251, 2))
        self.assertIn("2 条记录无法读取", b.historyWarning)
        b.setHistoryView("old.json", True, "")
        self.assertEqual(b.history, [backup])
        self.assertEqual(broken.read_bytes(), b"{")
        self.put(1)
        self.put(2)
        b._load_history()
        self.assertFalse(b.historyWarning)
        self.assertEqual(b.history, [backup])

    def test_late_index_cannot_replace_current_search_or_reopen_after_navigation(self):
        b = self.backend
        self.put(0, app="Needle")
        with patch.object(b._journal, "has_many_entries", return_value=True), patch.object(QThreadPool, "globalInstance") as pool:
            b.navigate(5)
            old = pool.return_value.start.call_args.args[0]
            self.assertTrue(b.historyLoading)
            b.refresh()
            self.assertTrue(old.stop.is_set())
            current = pool.return_value.start.call_args.args[0]
            b.setHistoryView("Needle", False, "")
            self.put(1)
            current.run()
            self.assertFalse(b.historyLoading)
            self.assertEqual(b.selectedHistory["app"], "Needle")
            old.signals.done.emit("history-index", None, "stale error")
            self.assertFalse(b.historyWarning)
            self.assertEqual(b.historyTotal, 1)
            b.refresh()
            closing = pool.return_value.start.call_args.args[0]
            self.assertFalse(b.selectedHistory)
            b.navigate(0)
            self.assertTrue(closing.stop.is_set())
            closing.signals.done.emit("history-index", None, "stale error")
            self.assertFalse(b.historyWarning)


class InventoryTimelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.path = self.directory / "InventoryTimeline.json"
        self.target = dict(desktop_entry("Example", "Example Editor"), date="未提供",
                           dateSource="未提供可用日期", reportedDate="", registryUpdated="")
        self.today = date.today()

    def day(self, ago):
        return (self.today - timedelta(days=ago)).isoformat()

    def scan(self, ago, *apps):
        result = observe_inventory(dict(apps=[dict(app) for app in apps], warnings=[]),
                                   self.directory, self.today - timedelta(days=ago))
        self.assertNotIn("timelineWarning", result)
        return result["apps"]

    def saved(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_disappearance_and_reused_key_after_65_days_starts_a_new_product(self):
        first, = self.scan(65, self.target)
        self.assertTrue(first["firstCatalog"])
        self.scan(64)
        replacement, = self.scan(0, dict(self.target, name="Other", publisher="Other Publisher"))
        self.assertFalse(replacement["firstCatalog"])
        self.assertEqual(replacement["firstSeen"], self.day(0))
        self.assertEqual(replacement["versionChanged"], "")
        self.assertEqual(self.saved()["archive"][0]["firstSeen"], self.day(65))
        b = Backend()
        b._all = [replacement]
        b.setCategory(3)
        self.assertEqual([a["id"] for a in b.apps], ["Example"])
        self.assertEqual(b.selected["dateDisplaySource"], "首次发现")
        self.assertEqual(next(c["count"] for c in b.categoryItems if c["category"] == 3), 1)

    def test_reinstall_same_day_does_not_inherit_a_previous_upgrade(self):
        self.scan(40, self.target)
        updated = dict(self.target, version="2")
        self.scan(4, updated)
        self.scan(0)
        app, = self.scan(0, updated)
        self.assertEqual((app["firstSeen"], app["firstCatalog"], app["versionChanged"]), (self.day(0), False, ""))
        self.assertEqual(self.saved()["archive"][0]["versionChanged"], self.day(4))
        self.scan(0, updated)
        self.assertEqual(len(self.saved()["archive"]), 1)

    def test_continuous_registration_replacement_does_not_inherit_the_previous_version(self):
        cases = [({}, dict(publisher="Other")), ({}, dict(location=r"D:\Other")),
                 (dict(location=""), dict(location="", name="Other")),
                 (dict(publisher="未知发布者"), dict(publisher="未知发布者", name="Other")),
                 (dict(msiProduct="{11111111-1111-1111-1111-111111111111}"),
                  dict(msiProduct="{22222222-2222-2222-2222-222222222222}"))]
        for index, (old, new) in enumerate(cases):
            with self.subTest(new=new):
                item = dict(self.target, id=str(index))
                self.scan(5, dict(item, **old))
                current, = self.scan(1, dict(item, version="2", **new))
                self.assertEqual((current["firstSeen"], current["versionChanged"]), (self.day(1), ""))
                self.assertFalse(current["firstCatalog"])

    def test_localized_name_and_missing_metadata_keep_the_last_known_anchors(self):
        self.scan(130, self.target)
        changed = dict(self.target, id="EXAMPLE", publisher="  EXAMPLE ", name="示例编辑器", location="c:/FIXTURE/")
        localized, = self.scan(80, changed)
        self.assertEqual(localized["firstSeen"], self.day(130))
        self.assertEqual(localized["versionChanged"], "")
        self.scan(4, dict(changed, version="—", publisher="未知发布者", location=""))
        updated, = self.scan(2, dict(changed, version="2"))
        stable, = self.scan(0, dict(changed, version="2"))
        for row in (updated, stable):
            self.assertEqual((row["firstSeen"], row["versionChanged"]), (self.day(130), self.day(2)))
        self.assertEqual(self.saved()["archive"], [])
        raw = self.path.read_text(encoding="utf-8")
        for value in ("示例编辑器", "FIXTURE", "Fixture", ".exe"):
            self.assertNotIn(value, raw)

    def test_msi_localization_and_concurrent_registry_views_remain_distinct(self):
        app = dict(self.target, msiProduct="{AA111111-1111-1111-1111-111111111111}", location="")
        other = dict(app, id="Registry32/Example", view="Registry32")
        self.scan(65, app)
        new, current = self.scan(0, other, dict(app, name="编辑工具", msiProduct=app["msiProduct"].lower(),
                                               version="2"))
        self.assertEqual((new["firstSeen"], new["versionChanged"]), (self.day(0), ""))
        self.assertEqual((current["firstSeen"], current["versionChanged"]), (self.day(65), self.day(0)))
        self.assertEqual(len(self.saved()["records"]), 2)

    def test_upgrade_with_versioned_name_and_folder_requires_matching_parent(self):
        def sample(version, parent="Editor"):
            return dict(self.target, name="Editor " + version, version=version,
                        location=rf"C:\Apps\{parent}\app-{version}")
        self.scan(68, sample("1.0"))
        upgrade, = self.scan(3, sample("2.0"))
        self.assertEqual((upgrade["firstSeen"], upgrade["versionChanged"]), (self.day(68), self.day(3)))
        moved, = self.scan(0, sample("3.0", "Other"))
        self.assertEqual((moved["firstSeen"], moved["versionChanged"]), (self.day(0), ""))

    def test_native_refresh_without_explicit_completeness_does_not_mark_apps_absent(self):
        with patch("qt_app.invoke", return_value={"apps": []}), patch("qt_app.observe_inventory") as observe:
            self.assertEqual(native("inventory"), {"apps": []})
            observe.assert_not_called()

    def test_locked_timeline_skips_scan_without_resetting_history(self):
        from PySide6.QtCore import QLockFile
        self.scan(67, self.target)
        lock = QLockFile(str(self.path) + ".lock")
        self.assertTrue(lock.tryLock(0))
        try:
            self.assertIn("timelineWarning", observe_inventory(dict(apps=[]), self.directory))
        finally:
            lock.unlock()
        current, = self.scan(0, self.target)
        self.assertEqual(current["firstSeen"], self.day(67))

    def test_partial_or_failed_refresh_does_not_observe_an_absence(self):
        self.scan(32, self.target)
        previous = self.path.read_bytes()
        observe_inventory(dict(warnings=["denied"], apps=[]), self.directory)
        with patch("inventory_timeline.write_atomic", side_effect=OSError("disk full")):
            failed = observe_inventory(dict(apps=[dict(self.target, publisher="Other")]), self.directory)
        self.assertIn("disk full", failed["timelineWarning"])
        self.assertNotIn("firstSeen", failed["apps"][0])
        self.assertEqual(self.path.read_bytes(), previous)
        app, = self.scan(0, self.target)
        self.assertEqual(app["firstSeen"], self.day(32))

    def test_legacy_inventory_rebaselines_only_previously_present_keys_and_keeps_history(self):
        prior = dict(firstSeen=self.day(100), initial=False, versionChanged=self.day(48),
                     version="0.9", lastSeen=self.day(7))
        legacy = dict(records={"example": prior, "removed": dict(prior, lastSeen=self.day(60))})
        self.path.write_text(json.dumps(legacy), encoding="utf-8")
        existing, new, returned = self.scan(2, self.target, dict(self.target, id="new"),
                                           dict(self.target, id="removed"))
        self.assertEqual([app["firstCatalog"] for app in (existing, new, returned)], [True, False, False])
        self.assertEqual((existing["firstSeen"], existing["versionChanged"]), (self.day(2), ""))
        payload = self.saved()
        self.assertEqual(payload["schema"], 2)
        self.assertIn(dict(prior, id="example"), payload["archive"])
        self.scan(0, self.target)
        self.assertEqual(len(self.saved()["archive"]), 4)

    def test_only_retired_records_expire_at_180_days(self):
        self.scan(181, self.target, dict(self.target, id="removed"))
        self.scan(1, self.target)
        self.assertEqual(len(self.saved()["archive"]), 1)
        stable, = self.scan(0, self.target)
        self.assertEqual(stable["firstSeen"], self.day(181))
        self.assertEqual(self.saved()["archive"], [])

    def test_invalid_or_newer_file_and_ambiguous_registration_do_not_overwrite_records(self):
        for content in ("{", '{"records":{"bad":{}}}', '{"schema":3,"records":{}}'):
            self.path.write_text(content, encoding="utf-8")
            result = observe_inventory(dict(apps=[dict(self.target)]), self.directory)
            self.assertIn("timelineWarning", result)
            self.assertEqual(self.path.read_text(encoding="utf-8"), content)
        self.path.write_text('{"records":{}}', encoding="utf-8")
        result = observe_inventory(dict(apps=[self.target, dict(self.target, id="example")]), self.directory)
        self.assertIn("timelineWarning", result)
        self.assertEqual(self.saved(), {"records": {}})

    def test_recent_sort_tooltip_and_html_share_evidence_without_overwriting_original_dates(self):
        declared = dict(self.target, date="2018-01-01", reportedDate="2018-01-01", dateSource="安装器登记 InstallDate")
        b = Backend()
        b._all = [dict(declared, registryUpdated=self.day(2)), dict(declared, id="version", versionChanged=self.day(1)),
                  dict(self.target, id="new", firstSeen=self.day(0), firstCatalog=False),
                  dict(self.target, id="first", firstSeen=self.day(0), firstCatalog=True),
                  dict(self.target, id="invalid", date=self.day(0)[:8] + "00"),
                  dict(self.target, id="tie", date=self.day(3), registryUpdated=self.day(3),
                       dateSource="安装器登记 InstallDate")]
        b.setCategory(3)
        expected = [(self.day(0), "首次发现"), (self.day(1), "观察到版本变化"),
                    (self.day(2) + " *", "卸载登记更新时间（参考）"), (self.day(3), "安装器登记 InstallDate")]
        self.assertEqual([(a["dateDisplay"], a["dateDisplaySource"]) for a in b.apps], expected)
        for app, (day, label) in zip(b.apps, expected):
            self.assertIn(day + " · " + label, app["listTooltip"])
        with patch.object(b, "_choose_html") as export:
            b.exportAppsHtml()
            self.assertEqual([row[-2:] for row in export.call_args.args[-1]], expected)
        b.setCategory(0)
        self.assertEqual(b._all[0]["dateDisplay"], "2018-01-01")
        self.assertEqual(b._all[0]["dateDisplaySource"], declared["dateSource"])
        self.assertEqual(b._all[0]["registryUpdated"], self.day(2))


class InventoryExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.b = Backend()
        self.b._inventory_view = InventoryView(self.folder / "view.json")
        self.b._hidden_listings = HiddenListings(self.folder / "hidden.json")
        self.today = date.today().isoformat()
        self.item = dict(desktop_entry("ExportFixture", "中文示例"), size="8 MB", sizeMB=8,
                         date="2018-01-02", reportedDate="2018-01-02", dateSource="安装器登记 InstallDate",
                         registryUpdated=self.today, firstSeen="2025-01-01", firstCatalog=True,
                         versionChanged="2025-04-13")

    def registration(self, view, **changes):
        key = self.item["key"]
        row = dict(self.item, hive="LocalMachine", view=view, source="HKEY_LOCAL_MACHINE\\" + key,
                   id="LocalMachine / " + view + "/" + key)
        row.update(changes)
        return row

    def csv_rows(self, name="apps.csv"):
        path = self.folder / name
        self.b.export()
        self.b.picker.accept(str(path))
        self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
        with path.open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def html(self):
        path = self.folder / "apps.html"
        self.b.exportAppsHtml()
        self.b.picker.accept(str(path))
        return path.read_text(encoding="utf-8")

    def test_identical_hklm_keys_in_two_views_keep_raw_dates_and_distinct_ids(self):
        self.b._all = [self.registration("Registry32"), self.registration("Registry64")]
        self.b.setCategory(3)
        rows = self.csv_rows()
        self.assertEqual(len(rows), 2)
        self.assertEqual(list(rows[0])[:15], [
            "应用", "发布者", "版本", "估算大小", "日期", "安装位置", "卸载命令", "注册表来源", "日期依据",
            "安装器申报日期", "登记更新时间", "首次发现", "发现类型", "最后一次观察到的版本变化", "条目状态"])
        self.assertEqual([r["稳定标识"] for r in rows], [a["id"] for a in self.b.apps])
        self.assertEqual([r["登记视图"] for r in rows], ["Registry32", "Registry64"])
        self.assertEqual(rows[0]["注册表来源"], rows[1]["注册表来源"])
        for row in rows:
            self.assertEqual((row["日期"], row["日期依据"]), ("2018-01-02", "安装器登记 InstallDate"))
            self.assertEqual((row["列表日期"], row["列表日期依据"]), (self.today + " *", "卸载登记更新时间（参考）"))
            self.assertEqual((row["安装器申报日期"], row["登记更新时间"]), ("2018-01-02", self.today))
            self.assertEqual((row["首次发现"], row["发现类型"], row["最后一次观察到的版本变化"]),
                             ("2025-01-01", "首次入库", "2025-04-13"))
        html = self.html()
        for label in ("本机 · 32 位", "本机 · 64 位", self.today + " *", "卸载登记更新时间（参考）"):
            self.assertIn(label, html)
        for hidden in ("2018-01-02", "安装器登记 InstallDate", self.item["location"], self.item["key"], ".exe"):
            self.assertNotIn(hidden, html)

    def test_csv_and_html_capture_the_same_filtered_order_before_the_save_dialog(self):
        for extension in ("csv", "html"):
            with self.subTest(extension=extension):
                self.b._all = [self.registration("Registry64", name="Sample A", registryUpdated="",
                                                 firstCatalog=False, firstSeen=(date.today()-timedelta(days=2)).isoformat()),
                               self.registration("Registry32", name="Sample B", registryUpdated="", versionChanged=self.today),
                               self.registration("Registry32", name="Other", id="other")]
                self.b.setCategory(3)
                self.b.search("Sample")
                self.assertEqual([a["name"] for a in self.b.apps], ["Sample B", "Sample A"])
                path = self.folder / ("report." + extension)
                path.write_text("original", encoding="utf-8")
                (self.b.export if extension == "csv" else self.b.exportAppsHtml)()
                self.b.picker.accept(str(path))
                self.assertTrue(self.b.picker.overwriting)
                self.b.setCategory(0)  # Mutate the displayed date on the original items.
                self.b.search("Other")
                self.b.picker.accept(str(path))
                text = path.read_text(encoding="utf-8-sig")
                self.assertLess(text.index("Sample B"), text.index("Sample A"))
                self.assertNotIn("Other", text)
                self.assertIn("观察到版本变化", text)
                self.assertIn("首次发现", text)
                if extension == "csv":
                    self.assertEqual(self.b.status, "已导出 2 个应用")

    def test_shared_user_registration_and_store_packages_keep_their_own_scope(self):
        user = dict(self.item, sharedUserRecord=True, id="CurrentUser / Registry64/" + self.item["key"])
        package = dict(entry("Sample_1.0.0.0_x64__fixture", "store", "Store App"), date="未提供",
                       view="Appx", source="当前登录用户 Appx", storeAccount="private-user", command="")
        self.b._all = [user, dict(self.item, id="other", name="Hidden", category="hidden")]
        self.b._store_loaded = True
        self.b._store = [package]
        self.b.setCategory(ALL_APPS_CATEGORY)
        rows = {r["稳定标识"]: r for r in self.csv_rows()}
        self.assertEqual(set(rows), {user["id"], package["id"]})
        self.assertEqual(rows[user["id"]]["用户共享登记"], "是")
        self.assertEqual(rows[user["id"]]["登记视图"], "Registry64")
        store = rows[package["id"]]
        self.assertEqual((store["登记视图"], store["用户共享登记"], store["条目状态"]), ("Appx", "", "商店应用"))
        self.assertEqual((store["列表日期"], store["列表日期依据"]), ("未提供", "未提供"))
        html = self.html()
        self.assertIn("当前用户 · 32/64 位共享", html)
        self.assertIn("商店应用 · Appx", html)
        self.assertNotIn("private-user", html)
        self.assertNotIn("private-user", (self.folder / "apps.csv").read_text(encoding="utf-8-sig"))

    def test_excel_prefix_protection_and_html_escaping_cover_new_fields(self):
        name = ' \t=1+2,"中文"\n<example>'
        self.b._all = [dict(self.item, name=name, version="+1", publisher="-2", id=" @record",
                            dateSource="=source", command='"C:\\含空格 的目录\\uninst.exe" /confirm')]
        self.b._filter()
        row, = self.csv_rows()
        for field, original in (("应用", name), ("版本", "+1"), ("发布者", "-2"),
                                ("稳定标识", " @record"), ("列表日期依据", "=source")):
            self.assertEqual(row[field], "'" + original)
        self.assertEqual(row["卸载命令"], self.b._all[0]["command"])
        html = self.html()
        self.assertIn("&lt;example&gt;", html)
        self.assertNotIn("<example>", html)

    def test_empty_filter_and_cancelled_picker_never_fall_back_to_all_apps(self):
        self.b._all = [self.item]
        self.b.search("no results")
        self.assertEqual(self.csv_rows(), [])
        self.assertIn("<tbody></tbody>", self.html())
        self.b.export()
        self.b.picker.cancel()
        self.b.picker.accept(str(self.folder / "cancelled.csv"))
        self.assertFalse((self.folder / "cancelled.csv").exists())

    def test_failed_save_warns_once_and_preserves_existing_file(self):
        self.b._all = [self.item]
        self.b._filter()
        notices = []
        self.b.operationFailed.connect(lambda title, detail: notices.append(detail))
        path = self.folder / "existing.csv"
        path.write_bytes(b"previous")
        self.b.export()
        self.b.picker.accept(str(path))
        with patch("qt_app.write_atomic", side_effect=OSError("disk full")):
            self.b.picker.accept(str(path))
        self.assertEqual(notices, ["disk full"])
        self.assertEqual(path.read_bytes(), b"previous")
        self.assertFalse(self.b.picker.active)


class InventoryDetailsTests(unittest.TestCase):
    def test_first_catalog_is_distinct_from_a_later_new_app_and_version_change(self):
        old = dict(entry("LocalMachine/Registry64/Example", "apps", "Example"), date="未提供", version="1")
        new = dict(entry("CurrentUser/Registry64/Example", "apps", "Example"), date="未提供", version="1")
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            directory = Path(directory)
            today = date.today()
            previous = today - timedelta(days=190)
            first = observe_inventory({"apps": [dict(old)]}, directory, previous)["apps"][0]
            self.assertTrue(first["firstCatalog"])
            second = observe_inventory({"apps": [dict(old), dict(new)]}, directory, today)["apps"]
            self.assertEqual(second[0]["firstSeen"], previous.isoformat())
            self.assertFalse(second[1]["firstCatalog"])
            backend = Backend()
            backend._all = second
            backend.setCategory(3)
            self.assertEqual([app["id"] for app in backend.apps], [new["id"]])
            updated = observe_inventory({"apps": [dict(old, version="2"), dict(new)]}, directory, today)["apps"]
            self.assertEqual(updated[0]["versionChanged"], today.isoformat())
            self.assertEqual(updated[0]["firstSeen"], previous.isoformat())

    def test_incomplete_inventory_does_not_replace_a_timeline(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            directory = Path(directory)
            scan = {"warnings": ["读取受限"], "apps": []}
            self.assertIs(observe_inventory(scan, directory), scan)
            self.assertFalse((directory / "InventoryTimeline.json").exists())

    def test_registry_navigation_respects_view_and_product_urls_have_web_schemes(self):
        key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Example"
        app = dict(hive="LocalMachine", view="Registry32", key=key)
        self.assertEqual(registry_location(app), r"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Example")
        self.assertEqual(registry_location(dict(app, hive="CurrentUser")), "HKEY_CURRENT_USER\\" + key)
        self.assertEqual(registry_location(dict(app, key="Software\\Other")), "")
        self.assertFalse(product_url("https://example.com/product").isEmpty())
        for invalid in ("file:///C:/test.exe", "https://some-site@example.com", "https:///missing-host"):
            self.assertTrue(product_url(invalid).isEmpty(), invalid)

    def test_measured_directory_keeps_shared_scope_and_skipped_count(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            (Path(directory) / "fixture.bin").write_bytes(b"clear")
            with patch("qt_app.invoke", side_effect=[{"path": directory, "shared": True},
                                                   {"paths": [], "scope": directory}]) as scope:
                measured = native("app-size", id="fixture", location=directory, version="1")
            self.assertEqual([invocation.args for invocation in scope.call_args_list],
                             [("app-size-scope",), ("exclusions",)])
            self.assertEqual(scope.call_args_list[0].kwargs, dict(id="fixture", location=directory, version="1"))
            self.assertEqual(scope.call_args_list[1].kwargs, dict(directory=directory))
            self.assertEqual(measured["total"], 5)
            self.assertTrue(measured["shared"])
            self.assertEqual(measured["skipped"], 0)


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.backend=Backend()
        self.backend._all=[
            entry("a","apps","Normal A",12,0), entry("b","apps","Normal B",8,50),
            entry("h","hidden","Hidden"), entry("s","system","System"),
        ]
        self.backend._filter()

    def test_regular_excludes_system_and_hidden(self):
        self.assertEqual([a["id"] for a in self.backend.apps],["a","b"])

    def test_categories_and_recent_dates(self):
        for category, expected in [(1,["s"]),(2,["h"]),(3,["a"])]:
            self.backend.setCategory(category)
            self.assertEqual([a["id"] for a in self.backend.apps],expected)

    def test_search_is_literal_and_sort_is_numeric(self):
        self.backend.sort(1)
        self.assertEqual([a["sizeMB"] for a in self.backend.apps],[12,8])
        self.backend.search("*")
        self.assertEqual(self.backend.visibleCount,0)
        self.backend.search("Normal")
        self.assertEqual(self.backend.visibleCount,2)

    def test_selection_survives_sort(self):
        self.backend.select("b")
        self.backend.sort(1)
        self.assertEqual(self.backend.selected["id"],"b")

    def test_version_segments_prereleases_and_text_labels_both_directions(self):
        b = self.backend
        values = ["1.2", "v1.10-beta2", "1.10-beta10", "1.10-rc.1", "1.10", "v2.0", "9"*5000,
                  "Preview 2", "preview 10", "", "—", "  ", None, "N/A"]
        rows = [dict(desktop_entry(f"id{i:02}", "Example"), version=value) for i, value in enumerate(values)]
        b._all = list(reversed(rows))
        b.select("id03")
        for mode, order in ((5, [*range(9)]), (4, [6, 5, 4, 3, 2, 1, 0, 8, 7])):
            b.sort(mode)
            self.assertEqual([a["id"] for a in b.apps], [rows[i]["id"] for i in (*order, *range(9, 14))])
            self.assertEqual(b.selected["id"], "id03")
            self.assertTrue(all(a["listVersion"] == "—" for a in b.apps[-5:]))
            self.assertEqual([row["version"] for row in rows], values)

    def test_equal_versions_have_stable_order_and_same_name_labels(self):
        b = self.backend
        b._all = [dict(desktop_entry(key, name), version=version) for key, name, version in
                  (("z", "Z", "1.2"), ("c", "App", "1.2.0"), ("d", "App", "1.2.0"), ("a", "App", "v01.02"))]
        labels = None
        for mode in (4, 5):
            b.sort(mode)
            self.assertEqual([a["id"] for a in b.apps], ["a", "c", "d", "z"])
            current = [a["listRegistration"] for a in b.apps]
            self.assertEqual(current, labels or ["", "2/3", "3/3", ""])
            labels = current
            b._all.reverse()

    def test_version_order_within_groups_filtered_export_and_store_categories(self):
        b = self.backend
        b._all = [dict(desktop_entry(key, "Sample " + key), version=version) for key, version in
                  (("a","1.2"),("b","1.10"),("c","—"),("d","2.0"))]
        b._store_loaded = True
        b._store = [dict(entry(k, "store", k), version=v) for k, v in (("x","1.9.1.0"), ("y","1.11.0.0"))]
        b._filter()
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as directory:
            b._inventory_view = InventoryView(Path(directory) / "view.json")
            for app in b._all[:3]:
                b._inventory_view.assign_group(app, "Batch")
            b.select("a")
            b.sort(4)
            self.assertEqual([a["id"] for a in b.apps], ["b","a","c","d"])
            self.assertEqual(b.selected["id"], "a")
            b.search("Sample")
            with patch.object(b, "_choose_html") as export:
                b.exportAppsHtml()
                self.assertEqual([row[2] for row in export.call_args.args[-1]], ["1.10","1.2","—","2.0"])
            b.search("")
            b.setCategory(4)
            self.assertEqual([m["mode"] for m in b.sortOptions], [0,2,4,5])
            self.assertEqual([a["id"] for a in b.apps], ["y","x"])
            b.sort(5)
            self.assertEqual([a["id"] for a in b.apps], ["x","y"])
            b.sort(3)
            self.assertEqual(b.sortMode, 0)
            b.sort(4)
            b.setCategory(3)
            self.assertEqual(b.sortMode, 3)

    def test_empty_category_has_no_stale_selection(self):
        self.backend._all=[]
        self.backend._filter()
        self.assertEqual(self.backend.selected,{})

    def test_category_switch_replaces_store_status(self):
        self.backend._status='90 个当前用户商店应用 · 通过 Windows 设置管理'
        self.backend._category=4
        self.backend.setCategory(0)
        self.assertIn('应用程序',self.backend.status)
        self.assertIn('2 / 2',self.backend.status)
        self.assertNotIn('商店应用',self.backend.status)

    def test_count_and_size_follow_category_not_search(self):
        self.assertEqual(self.backend.count,4)
        self.assertEqual(self.backend.categoryCount,2)
        self.assertEqual(self.backend.totalSize,'20.0 MB')
        self.backend.search('Normal A')
        self.assertEqual(self.backend.visibleCount,1)
        self.assertEqual(self.backend.categoryCount,2)
        self.assertIn('1 / 2',self.backend.status)

    def test_completion_does_not_publish_other_page_status(self):
        self.backend._page=2
        self.backend._startup_loaded=True
        self.backend._completed('store',{'apps':[]},'')
        self.assertIn('启动管理',self.backend.status)
        self.assertNotIn('商店应用',self.backend.status)

    def test_startup_navigation_while_loading_is_not_lost(self):
        self.backend._busy=True
        self.backend.navigate(2)
        with patch.object(self.backend,'_submit') as submit:
            self.backend._completed('store',{'apps':[]},'')
            submit.assert_called_once_with('startup')

    def test_single_file_start_clock_and_fallback_diagnostics(self):
        from qt_app import host_origin
        for stamp in ("", "20", "-1:1", "1:0", "0:1", "999:1", "1:1", "19.5:1", "3"*21+":1"):
            self.assertIsNone(host_origin(stamp, 200.0), stamp)
        self.assertEqual(host_origin("1987500:10000",200.0),198.75)
        with patch.dict(os.environ, {"CLEARSWEEP_START_TICKS":"1987500:10000"}), \
                patch("qt_app.PYTHON_STARTED",200.0), patch.object(Backend,"menuSupported", True):
            startup = Startup(self.backend)
            self.assertNotIn("CLEARSWEEP_START_TICKS", os.environ)
            startup.timings.update(firstFrame=201.0)
            lines = self.backend.startup_sections()[1]
            self.assertIn("含单文件解包",lines[0])
            self.assertIn("1.25",lines[1])
            self.assertIn("2.25",lines[2])
            self.assertIn("尚未完成",lines[3])
            startup.timings["inventoryReady"]=201.75
            self.assertIn("3.00",self.backend.startup_sections()[1][3])
            startup.timings.pop("hostStarted")
            lines = self.backend.startup_sections()[1]
            self.assertIn("Python",lines[0])
            self.assertIn("1.00",lines[1])
            self.assertIn("1.75",lines[2])

    def test_clean_desktop_defers_network_and_file_digest_work(self):
        import sys
        with tempfile.TemporaryDirectory() as folder:
            source = """
import sys
import qt_app
app = qt_app.QGuiApplication([])
backend = qt_app.Backend()
assert not backend.usage.stats["enabled"]
assert not ({"_ssl","_hashlib","http.client"} & set(sys.modules))
"""
            process = subprocess.run([sys.executable,"-c",source],cwd=Path(__file__).parent,
                env=dict(os.environ,LOCALAPPDATA=folder,APPDATA=folder,QT_QPA_PLATFORM="offscreen"),
                capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(process.returncode,0,process.stderr)

    def test_packaged_startup_probe_never_writes_inventory_or_date_history(self):
        with patch("sys.argv",["app.exe","--exit-after-startup","--startup-report","report.json","--probe-privileges"]), \
                patch("qt_app.invoke",return_value={"apps":[],"warnings":[]}) as engine, \
                patch("qt_app.observe_inventory") as observe:
            native("inventory")
            engine.assert_called_once_with("inventory-readonly")
            observe.assert_not_called()

    def test_initial_inventory_waits_for_render_without_blocking_refresh(self):
        startup = Startup(self.backend)
        with patch.object(self.backend, "_submit") as submit:
            startup.start_inventory()
            submit.assert_called_once_with("inventory")
        self.backend._busy = True
        result = dict(apps=[dict(entry("ready", "apps", "Test App"), icon="")], warnings=[])
        self.backend._completed("inventory", result, "")
        self.assertTrue(self.backend.busy)
        self.assertNotIn("inventoryReady", startup.timings)
        with patch("qt_app.QTimer.singleShot"):
            startup.first_frame()
        self.assertFalse(self.backend.busy)
        self.assertEqual([app["id"] for app in self.backend.apps], ["ready"])
        self.assertLessEqual(startup.timings["firstFrame"], startup.timings["inventoryReady"])
        initial = startup.timings["inventoryReady"]
        self.backend._completed("inventory", dict(apps=[], warnings=[]), "")
        self.assertEqual(self.backend.apps, [])
        self.assertEqual(startup.timings["inventoryReady"], initial)

    def test_refresh_preserves_category_and_visible_selection(self):
        self.backend.setCategory(2)
        apps=[dict(a,icon='') for a in self.backend._all]
        self.backend._completed('inventory',{'apps':apps,'warnings':[]},'')
        self.assertEqual(self.backend.selected['id'],'h')
        self.assertIn('隐藏项目',self.backend.status)

    def test_unknown_dates_sort_last_when_newest_first(self):
        self.backend._all.append(dict(entry('u','apps','Unknown'),date='未提供'))
        self.backend.sort(3)
        self.assertEqual(self.backend.apps[-1]['id'],'u')

    def test_new_cleanup_target_does_not_reuse_old_candidates(self):
        self.backend._residuals=[dict(kind='文件夹',path='old app',selected=True)]
        with patch.object(self.backend,'_submit'):
            self.backend.scan()
        self.assertEqual(self.backend._target['id'],'a')
        self.assertEqual(self.backend.residuals,[])

    def test_same_name_versions_are_identifiable(self):
        self.backend._all=[dict(entry('old','apps','WeChat'),version='3.9'),dict(entry('new','apps','WeChat'),version='4.1')]
        self.backend._filter()
        self.assertEqual(self.backend.visibleCount,2)
        self.assertTrue(all(a['version'] in a['listSubtitle'] for a in self.backend.apps))

    def test_same_name_record_numbers_stay_stable_when_sorting(self):
        self.backend._all=[dict(entry('one','apps','Example',20),version='1'),dict(entry('two','apps','Example',10),version='1')]
        self.backend._filter()
        labels={a['id']:a['listSubtitle'] for a in self.backend.apps}
        self.assertEqual(len(set(labels.values())),2)
        self.backend.sort(1)
        self.assertEqual(labels,{a['id']:a['listSubtitle'] for a in self.backend.apps})

    def test_tooltip_exposes_source_and_installation(self):
        self.backend._all=[dict(entry('one','apps','Example'),version='1',source='HKCU\\Uninstall\\Example',location='C:\\Example',view='Registry64')]
        self.backend._filter()
        self.assertIn('HKCU\\Uninstall\\Example',self.backend.apps[0]['listTooltip'])
        self.assertIn('C:\\Example',self.backend.apps[0]['listTooltip'])

    def test_components_have_separate_category_and_statistics(self):
        self.backend._all.append(entry('driver','components','Audio Driver',100))
        self.backend._filter()
        self.assertEqual(self.backend.visibleCount,2)
        self.assertEqual(self.backend.totalSize,'20.0 MB')
        self.backend.setCategory(5)
        self.assertEqual(self.backend.categoryLabel,'驱动与运行库')
        self.assertEqual([a['id'] for a in self.backend.apps],['driver'])
        self.assertEqual(self.backend.totalSize,'100.0 MB')
        self.backend.search('Audio')
        self.assertEqual(self.backend.visibleCount,1)
        self.backend.setCategory(0)
        self.assertEqual(self.backend.visibleCount,0)
        self.assertEqual(self.backend.selected,{})

    def test_recent_apps_excludes_drivers_and_runtime(self):
        self.backend._all.append(entry('runtime','components','Runtime',100))
        self.backend.setCategory(3)
        self.assertEqual([a['id'] for a in self.backend.apps],['a'])

    def test_refresh_keeps_component_filter(self):
        apps=[dict(entry('driver','components','Audio Driver'),icon=''),dict(entry('app','apps','Daily App'),icon='')]
        self.backend.setCategory(5)
        self.backend._completed('inventory',dict(apps=apps,warnings=[]),'')
        self.assertEqual(self.backend.selected['id'],'driver')
        self.assertIn('驱动与运行库',self.backend.status)

    def test_recent_includes_reference_dates_with_explanation(self):
        self.backend._all=[dict(entry('diodos','apps','Diodos'),dateEstimated=True,dateSource='卸载登记更新时间（参考）')]
        self.backend.setCategory(3)
        self.assertEqual(self.backend.visibleCount,1)
        self.assertTrue(self.backend.apps[0]['dateDisplay'].endswith(' *'))
        self.assertIn('参考',self.backend.apps[0]['listTooltip'])
        self.assertIn('参考',self.backend.dateHint)

    def test_recent_excludes_unknown_and_future_dates(self):
        self.backend._all=[dict(entry('unknown','apps','Unknown'),date='未提供'),entry('future','apps','Future',days=-2)]
        self.backend.setCategory(3)
        self.assertEqual(self.backend.visibleCount,0)

    def test_recent_defaults_to_newest_first(self):
        self.backend._all=[entry('old','apps','A older',days=5),entry('new','apps','Z newer')]
        self.backend.setCategory(3)
        self.assertEqual(self.backend.sortMode,3)
        self.assertEqual([a['id'] for a in self.backend.apps],['new','old'])

    def test_csv_preserves_date_evidence(self):
        self.backend._all=[dict(entry('date','apps','日期示例'),size='1 MB',version='1',location='',command='',source='HKCU',dateSource='卸载登记更新时间（参考）',dateEstimated=True)]
        self.backend._filter()
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/'fixtures') as directory:
            path=Path(directory)/'dates.csv'
            self.backend.export()
            self.backend.picker.accept(str(path))
            self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))
            with path.open(encoding='utf-8-sig',newline='') as stream:
                rows=list(csv.DictReader(stream))
            self.assertEqual(rows[0]['日期依据'],'卸载登记更新时间（参考）')

    def test_csv_cancel_and_overwrite_require_explicit_selection(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/'fixtures') as directory:
            path=Path(directory)/'existing.csv'
            path.write_text('original',encoding='utf-8')
            self.backend.export()
            self.backend.picker.accept(str(path))
            self.assertTrue(self.backend.picker.overwriting)
            self.assertEqual(path.read_text(encoding='utf-8'),'original')
            self.backend.picker.cancel()
            self.assertEqual(path.read_text(encoding='utf-8'),'original')
            self.backend.export()
            self.backend.picker.accept(str(path))
            self.backend.picker.accept(str(path))
            self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))

    def test_settings_page_does_not_start_inventory_jobs(self):
        with patch.object(self.backend,'_submit') as submit:
            self.backend.navigate(3);self.backend.refresh()
            submit.assert_not_called()
        self.assertIn('设置',self.backend.status)

    def test_sidebar_counts_keep_category_ids_and_store_unknown(self):
        counts={item['category']:item['count'] for item in self.backend.categoryItems}
        self.assertEqual(set(counts), {0, 1, 2, 3, 4, 5, ALL_APPS_CATEGORY, FAVORITES_CATEGORY, self.backend.usageCategory})
        self.assertEqual(counts[self.backend.usageCategory],0)
        self.assertEqual(counts[0],2)
        self.assertEqual(counts[4],-1)
        self.backend._store_loaded=True
        self.assertEqual(next(i['count'] for i in self.backend.categoryItems if i['category']==4),0)


class StartupBatchTests(unittest.TestCase):
    def setUp(self):
        self.backend = b = Backend()
        b._page = 2
        b._startup_loaded = True
        b.setStartupBackups(True)
        base = dict(name="Same", command=r"C:\Example\tool.exe", account=b._session.process, disabled=True,
                    record=r"C:\Test\same.xml", backupStatus="present", revision="A"*64, manage=True)
        self.first = dict(base, record=r"C:\Test\first.xml", batch="a"*32, savedUtc="2026-09-03T22:13:17.1111111Z")
        self.second = dict(base, record=r"C:\Test\second.xml", batch="a"*32, savedUtc="2026-09-03T22:13:17.1111112Z",
                           backupStatus="conflict", manage=False)
        self.third = dict(base, record=r"C:\Test\third.xml", batch="b"*32, savedUtc="2026-09-03T21:23:17.0000000Z",
                          backupStatus="modified", manage=False)
        self.older = dict(base, backupStatus="startup-legacy")
        self.load([self.third, self.first, self.older, self.second])

    def load(self, rows):
        self.backend._completed("startup", dict(items=rows, warnings=[]), "")

    def test_order_and_selection_use_batch_identity_and_record_not_name(self):
        b = self.backend
        v = b.startupBackupView
        self.assertEqual([row["sourceIndex"] for row in v["rows"]], [3, 1, 0, 2])
        self.assertEqual([group["count"] for group in v["batches"]], [2, 1, 1])
        self.assertEqual(v["conflicts"], 1)
        self.assertFalse(v["rows"][-1]["savedLocal"])
        b.selectStartup(1)
        self.assertTrue(b.startupCanChange)
        b.filterStartupBackups("a"*32, "ready", "ExAMPle First.xml")
        self.assertEqual(len(b.startupBackupView["rows"]), 1)
        self.assertEqual(b.startupIndex, 1)
        b.filterStartupBackups("a"*32, "conflict", "")
        self.assertFalse(b.startupCanChange)
        self.assertEqual(b.startupIndex,-1)
        b.selectStartup(1)
        b.changeStartup()
        self.assertIsNone(b._pending)
        b.filterStartupBackups("", "attention", "")
        self.assertEqual(b.startupBackupView["rows"][0]["recordName"], "third.xml")
        b.filterStartupBackups("unbatched", "legacy", "")
        self.assertEqual(b.startupBackupView["rows"][0]["sourceIndex"], 2)

    def test_recheck_reorders_and_duplicate_record_does_not_guess(self):
        b = self.backend
        b.filterStartupBackups("a"*32, "ready", "")
        b.selectStartup(1)
        with patch.object(b, "_submit"):
            b.refresh()
            self.load([self.first, self.second])
            self.assertEqual(b.startupIndex, 0)
            b.refresh()
            self.load([self.first, dict(self.first)])
            self.assertFalse(b.startupCanChange)
            self.assertEqual(b.startupIndex,-1)
            self.load([self.older])
            self.assertEqual(b.startupBackupView["batch"], "")
            self.assertFalse(b.startupBackupView["rows"])
            b.setStartupBackups(False)
            b.setStartupBackups(True)
            self.assertEqual(len(b.startupBackupView["rows"]), 1)

    def test_invalid_dates_and_batch_ids_stay_unbatched(self):
        invalid = [dict(self.first, savedUtc=x) for x in (None, "", "2026-02-29T01:00:00.0000000Z", "2026-01-01")]
        invalid += [dict(self.first, batch=x) for x in (False, None, "0"*32, "x", "123", "a"*33)]
        self.load(invalid)
        self.assertEqual(self.backend.startupBackupView["batches"], [dict(key="unbatched",latest="",count=len(invalid))])

    def test_restore_preview_includes_unique_record_and_rejects_changed_selection(self):
        b = self.backend
        messages = []
        b.confirmation.connect(lambda title,text: messages.append(text))
        b.selectStartup(1)
        b.changeStartup()
        self.assertIn("first.xml", messages[0])
        self.assertIn("a"*32, messages[0])
        b.filterStartupBackups("", "legacy", "")
        self.assertEqual(b.startupIndex,1)
        b.selectStartup(2)
        with patch.object(b,"_submit") as submit:
            b.accept()
            submit.assert_not_called()

    def test_same_session_shares_batch_and_new_instance_gets_new_key(self):
        b = self.backend
        with patch("qt_app.QThreadPool"),patch.object(b._journal,"start",return_value={"id":"example"}):
            b._submit("disable",item=dict(account=b._session.process, command="unused"))
            self.assertEqual(b._jobs[-1].payload["startupBatch"], b._startup_batch)
            self.assertRegex(b._startup_batch, r"^[0-9a-f]{32}$")
            self.assertNotEqual(b._startup_batch,Backend()._startup_batch)


class DesktopAccountTests(unittest.TestCase):
    def test_service_report_preserves_scope_across_refresh_and_ignores_superseded_results(self):
        b = Backend()
        rows = [dict(source="Service",kind="service",target="untouched"),dict(source="Task",kind="task")]
        with patch("qt_app.QThreadPool"), patch("windows_tools.launch_console") as launch:
            b.showServices()
            job = b._scan_job
            self.assertEqual(job.payload["scope"],"services")
            b.showStartupOrigins()
            b.setStartupBackups(False)
            self.assertTrue(b.servicesPage)
            b.cancelScan()
            job.signals.done.emit("startup-origins",dict(items=rows,gaps=["dependency"]),"")
            self.assertTrue(b.startupOrigins["stopped"])
            self.assertFalse(b.startupCanChange)
            b.refresh()
            self.assertEqual(b._scan_job.payload["scope"],"services")
            job.signals.done.emit("startup-origins",dict(items=rows,gaps=[]),"")
            self.assertTrue(b.busy)
            b.openServiceConsole(0)
            launch.assert_not_called()
            b._scan_job.signals.done.emit("startup-origins",dict(items=rows,gaps=[]),"")
            b.openServiceConsole(-1)
            b.openServiceConsole(2)
            with patch.object(b,"_account_ok",return_value=False):
                b.openServiceConsole(0)
            launch.assert_not_called()
            b.openServiceConsole(1)
            launch.assert_called_once_with("task")
            b.showStartupOrigins()
            self.assertFalse(b.servicesPage)
            self.assertNotIn("scope",b._scan_job.payload)
            b._scan_job.signals.done.emit("startup-origins",dict(items=rows,gaps=[]),"")
            b.openServiceConsole(0)
            launch.assert_called_once_with("task")

    def test_service_console_uses_only_known_system_tools_without_row_arguments(self):
        import windows_tools
        with patch("windows_tools.subprocess.Popen") as start:
            windows_tools.launch_console("service")
            windows_tools.launch_console("task")
            windows_tools.launch_console("task /arg")
            windows_tools.launch_console(r"C:\Example\unsafe.msc")
            self.assertEqual(start.call_count,2)
            for call,snapin in zip(start.call_args_list,["services.msc","taskschd.msc"]):
                command, = call.args
                self.assertEqual([Path(part).name for part in command],["mmc.exe",snapin])
                self.assertTrue(all(Path(part).parent==windows_tools._system_directory() for part in command))

    def test_origins_are_on_demand_and_separate_from_writable_entries(self):
        backend = Backend()
        item = dict(name="Fixture", command="test", account=backend._session.process, manage=True, disabled=False)
        backend._startup = [item]
        backend._startup_loaded = True
        with patch("qt_app.QThreadPool"):
            backend.navigate(2)
            self.assertFalse(backend.busy)
            backend.selectStartup(0)
            self.assertTrue(backend.startupCanChange)
            backend.showStartupOrigins()
            self.assertEqual(backend._scan_job.action, "startup-origins")
            backend.setStartupBackups(True)
            self.assertFalse(backend.startupBackups)
            backend.selectStartup(0)
            backend.changeStartup()
            self.assertFalse(backend.startupCanChange)
            self.assertIsNone(backend._pending)
            report = dict(items=[dict(source="Task", target="Tool")], gaps=["service"])
            backend._scan_job.signals.done.emit("startup-origins", report, "")
            self.assertEqual(backend.startupOrigins["gaps"], ["service"])
            self.assertEqual(backend.startups, [item])
            with patch("qt_app.QGuiApplication.clipboard") as clipboard:
                backend.copyStartupOrigin(0, "command")
                backend.copyStartupOrigin(-1, "source")
                backend.copyStartupOrigin(1, "target")
                clipboard.assert_not_called()
                backend.copyStartupOrigin(0, "target")
                clipboard.return_value.setText.assert_called_once_with("Tool")
            backend.setStartupBackups(True)
            self.assertTrue(backend.startupBackups)
            self.assertFalse(backend.startupOriginsPage)
            with patch("qt_app.QGuiApplication.clipboard") as clipboard:
                backend.copyStartupOrigin(0, "target")
                clipboard.assert_not_called()

    def test_origin_scan_can_stop_retry_and_return_to_normal_entries(self):
        backend = Backend()
        with patch("qt_app.QThreadPool"):
            backend.showStartupOrigins()
            self.assertEqual(backend.page, 2)
            job = backend._scan_job
            backend.cancelScan()
            job.signals.done.emit("startup-origins", dict(items=[dict(source="One")], gaps=[]), "")
            self.assertTrue(backend.startupOrigins["stopped"])
            self.assertEqual(backend.startupOrigins["items"], [dict(source="One")])
            backend.refresh()
            self.assertEqual(backend.startupOrigins, {})
            job.signals.done.emit("startup-origins", dict(items=[], gaps=[]), "")
            self.assertTrue(backend.busy)
            backend._scan_job.signals.done.emit("startup-origins", None, "scan failed")
            self.assertEqual(backend.startupOrigins["gaps"], ["failed"])
            self.assertFalse(backend.busy)
            backend.refresh()
            backend._scan_job.signals.done.emit("startup-origins", dict(items=[], gaps=[]), "")
            self.assertFalse(backend.startupOrigins["stopped"])
            self.assertFalse(backend.busy)
            backend.setStartupBackups(False)
            self.assertFalse(backend.startupOriginsPage)
            self.assertEqual(backend._jobs[-1].action, "startup")
            backend._jobs[-1].signals.done.emit("startup", dict(items=[]), "")
            self.assertFalse(backend.busy)

    def test_windows_startup_disabled_is_a_registration_and_recheck_does_not_drift(self):
        backend = Backend()
        backend._page = 2
        user = dict(name="Same", command="sample", scope="当前用户", kind="Registry", path="Run",
                    source="Run / Registry64", approval="enabled", manage=True, disabled=False,
                    account=backend._session.process)
        other = dict(user, scope="所有用户（只读）", manage=False)
        def refresh(items):
            backend._completed("startup", dict(items=items, warnings=[]), "")
        refresh([user, other])
        backend.selectStartup(0)
        self.assertTrue(backend.startupCanChange)
        for status in ("disabled", "unknown", "new-state"):
            refresh([other, dict(user, approval=status)])
            self.assertEqual(backend.startupIndex, 1)
            self.assertFalse(backend.startupSelected["disabled"])
            self.assertFalse(backend.startupCanChange)
            backend.changeStartup()
            self.assertIsNone(backend._pending)
        refresh([dict(user, approval="registered"), other])
        self.assertEqual(backend.startupIndex, 0)
        self.assertTrue(backend.startupCanChange)
        refresh([other, dict(user, command="replacement")])
        self.assertEqual(backend.startupIndex, -1)
        backend.selectStartup(0)
        refresh([other, dict(other)])
        self.assertEqual(backend.startupIndex, -1)
        with patch("qt_app.os.startfile") as launch:
            backend.openSystemTool(3)
            launch.assert_called_once_with("ms-settings:startupapps")

    def test_current_desktop_agrees_with_engine(self):
        sid = desktop_account.require_account()
        self.assertEqual(native("store-account")["account"], sid)
        rows = native("startup")["items"]
        self.assertTrue(all(item.get("account") == sid if item["manage"] or item["disabled"] else not item.get("account")
                            for item in rows))

    def test_startup_recheck_keeps_exact_record_and_blocks_stale_restore(self):
        backend = Backend()
        backend._page = 2
        backend.setStartupBackups(True)
        item = dict(name="same", command="test", account=backend._session.process, disabled=True, manage=True,
                    revision="A"*64, record=r"C:\Test\one.xml")
        other = dict(item, record=r"C:\Test\two.xml", backupStatus="present")
        backend._startup = [item, other]
        backend.selectStartup(0)
        for state in ("", "checking", "missing", "shortcut-missing", "conflict", "modified", "unknown", "restricted"):
            item["backupStatus"] = state
            backend.changeStartup()
            self.assertFalse(backend.startupCanChange)
            self.assertIsNone(backend._pending)
        with patch.object(backend, "_submit") as submit:
            backend.refresh()
            submit.assert_called_once_with("startup")
            item["backupStatus"] = "present"
            backend._completed("startup", dict(items=[other, item], warnings=[]), "")
            self.assertEqual(backend.startupIndex, 1)
            self.assertTrue(backend.startupCanChange)
            backend.changeStartup()
            self.assertEqual(backend._pending[0], "restore")
            backend.selectStartup(0)
            backend.accept()
            self.assertEqual(submit.call_count, 1)
            backend.selectStartup(1)
            item["backupStatus"] = "startup-legacy"
            messages = []
            backend.confirmation.connect(lambda title, text: messages.append(text))
            backend.changeStartup()
            self.assertIn("旧备份", messages[0])
            backend.accept()
            submit.assert_called_with("restore", item=item)

    def test_no_session_unmatched_service_or_missing_shell_never_loads_backend(self):
        for session in (DesktopSession(), DesktopSession("A"), DesktopSession("A", "B", "sam", "sam"),
                        *(DesktopSession(s, s) for s in ("S-1-5-18", "S-1-5-19", "S-1-5-20"))):
            with self.subTest(session=session), patch("qt_app.OperationJournal") as journal:
                with self.assertRaises(PermissionError):
                    Backend(session)
                journal.assert_not_called()
        with patch.object(desktop_account, "_shell_owner", return_value=(None, 0)):
            self.assertFalse(desktop_account.probe().verified)
        with patch.object(desktop_account, "_shell_owner",
                          side_effect=[desktop_account._shell_owner(), (None, 0)]):
            self.assertFalse(desktop_account.probe().verified)

    def test_unconfirmed_account_never_creates_a_job_or_history(self):
        backend = Backend()
        with patch.object(desktop_account, "probe", return_value=DesktopSession("A", "B")), \
             patch.object(backend._journal, "start") as start, patch("qt_app.Job") as job:
            for action in ("inventory", "startup", "disable", "restore", "recycle", "cache-recycle",
                           "restore-files", "uninstall", "remove-registry", "uninstall-store", "import-config"):
                self.assertFalse(backend._submit(action))
            start.assert_not_called()
            job.assert_not_called()
            self.assertFalse(backend.busy)

    def test_changed_account_cancels_the_pending_confirmation(self):
        backend = Backend()
        with patch.object(backend, "_submit") as submit:
            for action in ("disable", "restore", "recycle", "start-uninstall-queue", "hide-listing"):
                backend._confirm(action, "test", "test", item={"account": backend._session.process})
                self.assertIsNotNone(backend._pending)
                with patch.object(desktop_account, "probe", return_value=DesktopSession("other", "other")):
                    backend.accept()
                self.assertIsNone(backend._pending)
            submit.assert_not_called()

    def test_startup_selection_is_copied_and_bound_to_the_reviewed_account(self):
        backend = Backend()
        entry = dict(name="fixture", command="fixture", manage=True, disabled=False)
        backend._startup = [entry]
        backend.selectStartup(0)
        for account in ("", "other"):
            entry["account"] = account
            backend.changeStartup()
            self.assertIsNone(backend._pending)
        entry["account"] = backend._session.process
        backend.changeStartup()
        reviewed = dict(entry)
        entry["command"] = "different"
        with patch.object(backend, "_submit") as submit:
            backend.accept()
            submit.assert_called_once_with("disable", item=reviewed)
        backend._completed("startup", dict(items=[], warnings=["unknown"]), "")
        self.assertTrue(backend.startupIncomplete)
        backend._completed("startup", dict(items=[], warnings=[]), "")
        self.assertFalse(backend.startupIncomplete)

    def test_worker_rechecks_before_dispatch(self):
        from qt_app import Job
        job = Job("restore-files", {})
        results = []
        job.signals.done.connect(lambda *result: results.append(result))
        with patch("qt_app.native") as submit, patch.object(desktop_account, "probe", return_value=DesktopSession()):
            job.run()
            submit.assert_not_called()
        self.assertEqual(results, [("restore-files", None, desktop_account.BLOCKED)])

    def test_failed_check_never_replaces_user_files_or_creates_history(self):
        from operations import write_atomic
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path = Path(folder) / "original"
            path.write_bytes(b"before")
            with patch.object(desktop_account, "probe", side_effect=[DesktopSession("A", "A"), DesktopSession()]):
                with self.assertRaises(PermissionError):
                    write_atomic(path, b"after")
            self.assertEqual(path.read_bytes(), b"before")
            with patch.object(desktop_account, "probe", return_value=DesktopSession()):
                with self.assertRaises(PermissionError):
                    OperationJournal(path.parent / "history").start("disable", {}, {}, "")
                with self.assertRaises(PermissionError):
                    InventoryView(path.parent / "view.json").show_column("version", True)
                result = observe_inventory(dict(apps=[]), data_dir=path.parent / "timeline")
                self.assertIn("timelineWarning", result)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_failed_refresh_drops_startup_actions_until_rechecked(self):
        backend = Backend()
        backend._startup = [dict(manage=True, account=backend._session.process)]
        backend.selectStartup(0)
        backend._completed("startup", None, desktop_account.BLOCKED)
        self.assertFalse(backend.accountVerified)
        self.assertFalse(backend.startupSelected)
        self.assertFalse(backend.startups)
        self.assertTrue(backend._account_ok("startup", {}))
        self.assertTrue(backend.accountVerified)

    def test_native_dispatch_rejects_missing_or_mismatched_caller_before_payload_access(self):
        engine = Path(__file__).parent / "ClearSweep.Engine.exe"
        for action in ("inventory", "startup", "cache-scan", "disable", "restore", "restore-files", "recycle"):
            for fields in ({}, {"desktopSid": "S-1-5-21-1-2-3-1234"}):
                result = subprocess.run([str(engine)], input=json.dumps(dict(action=action, **fields)),
                                        capture_output=True, text=True, encoding="utf-8", timeout=10,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
                self.assertEqual(result.returncode, 1, action)
                self.assertEqual(json.loads(result.stdout.split("CLEARSWEEP_RESULT:")[-1])["error"],
                                 desktop_account.BLOCKED)


class NativeBridgeTests(unittest.TestCase):
    def test_shared_view_deduplication_with_mock_records(self):
        root=Path(__file__).parent
        result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',
                               str(root/'VerifyInventory.ps1'),'-InventoryOnly'],capture_output=True,text=True,
                              errors='replace',creationflags=subprocess.CREATE_NO_WINDOW,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
        for contract in ("shared user view appears once with stable identity","machine architecture views remain distinct",
                         "user and machine scopes remain distinct","protection flags never weakened",
                         "in-memory icon from local system resource","in-memory icon fallback without writing the cache"):
            self.assertIn("PASS: "+contract,result.stdout)

    def test_inventory_icons_and_categories(self):
        # Native LocalApplicationData is a Windows known folder and does not
        # follow a test's redirected LOCALAPPDATA environment variable.
        data=native("inventory-readonly")
        self.assertGreater(len(data["apps"]),0)
        self.assertEqual(len({a["id"] for a in data["apps"]}),len(data["apps"]))
        self.assertTrue(all(a["icon"]=="" for a in data["apps"]))
        self.assertTrue(all(a["category"] in ("apps","hidden","system","components") for a in data["apps"]))
        self.assertTrue(all(a["readOnly"] for a in data["apps"] if a["category"] in ('hidden','system')))

    def test_store_inventory_preserves_local_account_scope(self):
        data=native("store")
        self.assertEqual(len({app["id"] for app in data["apps"]}), len(data["apps"]))
        for app in data["apps"]:
            self.assertEqual(app["category"], "store")
            self.assertFalse(app["command"])
            self.assertEqual(bool(app["storeAccount"]), not app["readOnly"])
            if not data["accountVerified"]:
                self.assertTrue(app["readOnly"])

    def test_already_removed_registry_key_is_not_a_residual(self):
        app=desktop_entry('ClearSweep-Missing-'+uuid.uuid4().hex, 'Missing test app')
        app['location']=str(Path(__file__).parent/'fixtures'/'nonexistent-app')
        app['command']='"'+str(Path(app['location'])/'uninstall.exe')+'"'
        result=native('cleanup',app=app)
        self.assertFalse(any(item['kind']=='注册表' for item in result['items']))


class DesktopEngineTests(unittest.TestCase):
    """Run only the GUID-owned fixture, including changes invisible to the Qt list."""

    def setUp(self):
        from verify_uninstall_queue import register_fixture, remove_fixture_registration, VIEW
        folder = Path(__file__).resolve().parent / "fixtures"
        self.temp = tempfile.TemporaryDirectory(dir=folder)
        self.addCleanup(self.temp.cleanup)
        self.owner = uuid.uuid4().hex
        self.key, self.root = register_fixture(Path(self.temp.name), self.owner, "ClearSweep test " + self.owner,
                                               folder / "InstalledFixture.exe")
        self.addCleanup(remove_fixture_registration, self.key, self.owner)
        self.view = VIEW
        self.marker = self.root / "launch.txt"
        self.fake = folder / "FakeUninstaller.exe"
        self.assertTrue(self.fake.is_file(), "Run BuildFixtures.ps1 first")
        self.command = f'"{self.fake}" --cwd "{self.marker}"'

    def change(self, **values):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key, 0, winreg.KEY_SET_VALUE | self.view) as key:
            for field, value in values.items():
                winreg.SetValueEx(key, field, 0, winreg.REG_SZ, value)

    def target(self):
        result = native("rescue", path=str(self.root / "installed"))
        self.assertTrue(result["complete"])
        app, = [row["app"] for row in result["items"] if row["app"]["key"].casefold() == self.key.casefold()]
        return app

    def test_uninstall_waits_for_bootstrapper_child(self):
        app = self.target()
        self.assertEqual(app["command"], f'"{self.root / "installed" / "uninstall.exe"}" --uninstall "{self.root}"')
        data = native("uninstall", app=app)
        self.assertEqual((self.root / "uninstalled.receipt").read_text(), self.owner)
        self.assertEqual(data["exitCode"], 0)
        self.assertTrue(data["canReview"])

    def test_cancelled_uninstall_does_not_offer_cleanup(self):
        self.change(UninstallString=f'"{self.fake}" --cancel')
        app = self.target()
        for origin in ({}, {"fromQueue": True}, {"fromRescue": True}):
            with self.subTest(origin=origin):
                data = native("uninstall", app=app, **origin)
                self.assertEqual(data["exitCode"], 1602)
                self.assertFalse(data["canReview"])

    def test_live_key_changes_after_prompt_block_both_entry_points(self):
        from verify_uninstall_queue import remove_fixture_registration
        for change in ("command", "replacement", "missing"):
            self.change(UninstallString=self.command, DisplayName="ClearSweep test " + self.owner)
            app = self.target()
            self.assertEqual(app["command"], self.command)
            windows = {"row": Backend(), "detail": Backend()}
            for b in windows.values():
                b._all = [dict(app)]
                b._filter()
            windows["row"].uninstallFromList(app["id"])
            windows["detail"].uninstall()
            if change == "command":
                self.change(UninstallString=f'"{self.fake}" --cancel')
            elif change == "replacement":
                self.change(UninstallString=self.command, DisplayName="Replacement")
            else:
                remove_fixture_registration(self.key, self.owner)
            # Qt still holds the original row. Only the engine sees the change.
            for origin, b in windows.items():
                with self.subTest(change=change, origin=origin), patch.object(b, "_submit", side_effect=native) as submit:
                    with self.assertRaisesRegex(RuntimeError, "登记已变化"):
                        b.accept()
                    submit.assert_called_once()
                    self.assertFalse(self.marker.exists())

    def test_stale_or_inconsistent_registration_never_runs_the_command(self):
        from verify_uninstall_queue import remove_fixture_registration
        self.change(UninstallString=self.command)
        original = self.target()
        self.assertEqual(original["command"], self.command)
        for field, value in (("source", "wrong"), ("id", "other"), ("hive", "LocalMachine"),
                             ("view", "Registry32"), ("registryRevision", ""), ("category", "components"),
                             ("publisher", "other"), ("version", "2"), ("location", ""), ("readOnly", True)):
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                native("uninstall", app=dict(original, **{field: value}))
        self.change(UninstallString=f'"{self.fake}" --cancel')
        with self.assertRaises(RuntimeError):
            native("uninstall", app=original)
        self.change(UninstallString=self.command, DisplayName="Replacement")
        with self.assertRaises(RuntimeError):
            native("uninstall", app=original)
        self.change(DisplayName=original["name"])
        renewed = self.target()
        self.assertNotEqual(renewed["registryRevision"], original["registryRevision"])
        for origin in ({}, {"fromQueue": True}, {"fromRescue": True}):
            with self.subTest(origin=origin), self.assertRaisesRegex(RuntimeError, "登记已变化"):
                native("uninstall", app=original, **origin)
        self.change(NoRemove="1")
        with self.assertRaises(RuntimeError):
            native("uninstall", app=renewed)
        remove_fixture_registration(self.key, self.owner)
        with self.assertRaises(RuntimeError):
            native("uninstall", app=renewed)
        self.assertFalse(self.marker.exists())


class MsiFlowTests(unittest.TestCase):
    product = "{187662FB-1669-49E6-A00D-66659BF0B486}"

    def setUp(self):
        self.app = QCoreApplication.instance() or QCoreApplication([])
        self.backend = Backend()
        self.target = dict(entry("msi-fixture", "apps", "MSI 测试软件"), msiProduct=self.product,
                           version="1.0", registryRevision="42", readOnly=False)
        self.backend._all = [self.target]
        self.backend._filter()
        self.details = dict(product=self.product, installedName="Fixture Installer", scope="整台电脑",
                            state="已安装", cache="已找到本机缓存", canRepair=True, canModify=False,
                            canUninstall=True, token="fixture-token", features=[])

    def test_diagnose_confirm_cancel_and_enforce_capabilities(self):
        backend = self.backend
        prompts = []
        backend.confirmation.connect(lambda _title, text: prompts.append(text))
        with patch.object(backend, "_submit") as submit:
            backend.openMsi("details")
            self.assertTrue(backend.msiPage)
            self.assertEqual(backend.msiTarget["id"], self.target["id"])
            submit.assert_called_once_with("msi-inspect", app=self.target)
            backend._completed("msi-inspect", self.details, "")
            backend.runMsi("msi-modify")
            self.assertFalse(prompts)
            backend.runMsi("msi-repair")
            self.assertIn(self.product, prompts[0])
            self.assertIn("Fixture Installer", prompts[0])
            self.assertTrue(backend.confirmMsiOperation)
            backend.cancel()
            backend.accept()
            self.assertEqual(submit.call_count, 1)
            backend.runMsi("msi-uninstall")
            self.assertEqual(backend.confirmAcceptText, "启动 MSI 卸载")
            backend.accept()
            submit.assert_called_with("msi-uninstall", app=self.target, token="fixture-token")
            backend.closeMsi()
            self.assertFalse(backend.msiPage)
            self.assertEqual(backend.page, 0)

    def test_only_verified_msi_uninstall_opens_residual_flow(self):
        backend = self.backend
        backend._uninstall_target = dict(self.target)
        outcome = dict(exitCode=0, canReview=True, msiRemoved=True, recordPresent=False,
                       previousPaths=[r"C:\ClearSweep Fixture"])
        with patch.object(backend, "_submit") as submit:
            backend._completed("msi-uninstall", dict(outcome, canReview=False, msiRemoved=False), "")
            submit.assert_called_once_with("inventory")
            submit.reset_mock()
            backend._completed("msi-uninstall", outcome, "")
            self.assertEqual(submit.call_args.args, ("cleanup",))
            self.assertEqual(submit.call_args.kwargs["app"]["previousPaths"], outcome["previousPaths"])

    def test_msi_localized_result_preserves_raw_error_and_status(self):
        from ui_strings import translate
        backend = self.backend
        errors, messages = [], []
        backend.operationFailed.connect(lambda title, detail: errors.append((title, detail)))
        backend.information.connect(lambda title, detail: messages.append((title, detail)))
        for language in ("en-US", "ja-JP"):
            backend.ui_text = lambda text: translate(text, language)
            failure = dict(exitCode=1612)
            backend._completed("msi-repair", failure, "")
            self.assertEqual(errors[-1][0], backend.ui_text("MSI 修复未完成"))
            self.assertIn(backend.ui_text("无法获取安装源"), errors[-1][1])
            self.assertIn("1612", errors[-1][1])
            self.assertEqual(backend._last_error, msi_outcome("msi-repair", failure)[1])
            backend._completed("msi-uninstall", dict(exitCode=3010), "")
            self.assertIn(backend.ui_text("待重启"), messages[-1][0])
            self.assertIn("3010", messages[-1][1])
            self.assertNotEqual(messages[-1][1], backend.status)
            raw = r"C:\设置\{name} · %1 · error"
            backend._completed("rescue", None, raw)
            self.assertEqual(errors[-1], (backend.ui_text("无法定位软件"), raw))

    def test_receipt_reaches_refresh_and_recycle_but_not_retry_history(self):
        b = self.backend
        path = r"C:\Fixture"
        outcome = dict(exitCode=0, recordPresent=False, canReview=True, msiRemoved=True,
                       previousPaths=[path], msiProduct=self.product, msiReceipt="fixture-receipt")
        for action in ("msi-uninstall", "uninstall"):
            with self.subTest(action=action), patch.object(b, "_submit") as submit:
                b._uninstall_target = desktop_entry(self.product, "Fixture")
                b._completed(action, outcome, "")
                target = submit.call_args.kwargs["app"]
                self.assertEqual(target["msiReceipt"], "fixture-receipt")
                self.assertEqual(target["msiProduct"], self.product)
                b._completed("cleanup", dict(items=[dict(path=path, kind="文件夹", canClean=True,
                                                           stamp="A"*64, bytes=1)]), "")
                b._completed("inventory", dict(apps=[], warnings=[]), "")
                b.accept()
                self.assertFalse(b.cleanCount)
                b.refresh()
                submit.assert_called_with("cleanup", app=target)
                b.toggleResidual(0, True)
                b.recycle()
                self.assertEqual(b._pending[1]["app"]["msiReceipt"], "fixture-receipt")
                b.cancel()
                with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
                    journal = OperationJournal(Path(folder))
                    record = journal.start(action, {}, target, "")
                    saved = journal.complete(record, outcome, "")
                    self.assertNotIn("fixture-receipt", json.dumps(saved))

    def test_retry_on_unverifiable_record_clears_previous_file_and_blocks_actions(self):
        backend = self.backend
        backend._lock_error = dict(action="uninstall", app="设置", state="失败")
        backend.openLocks("failure")
        review = backend.lockReview
        with patch.object(backend, "_submit") as submit:
            review.completed("file-locks", dict(path="one.exe", message="previous",
                rows=[dict(pid=24, start="7", image="one.exe", name="设置", canClose=True)]), "", {})
            self.assertTrue(review.rows)
            review.reviewRetry("two.exe")
            self.assertEqual(review.path, "two.exe")
            self.assertFalse(review.rows)
            self.assertEqual(review.retryResult["state"], "blocked")
            review.release(0, False)
            review.retry()
            submit.assert_not_called()
            self.assertIsNone(backend._pending)

    def test_status_and_journal_for_msi_repair_cancel_and_uninstall_restart(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            journal = OperationJournal(Path(folder))
            for code, state in ((0, "待核对"), (1602, "已取消"), (3010, "待重启"), (1612, "失败")):
                with self.subTest(code=code):
                    data = dict(exitCode=code, msiRemoved=False, canReview=False)
                    record = journal.start("msi-uninstall", {}, self.target, "")
                    logged = journal.complete(record, data, "")
                    self.assertEqual(logged["state"], state)
                    self.assertEqual(logged["label"], "MSI 卸载")
            self.assertEqual(msi_outcome("msi-repair", dict(exitCode=0, msiRemoved=False))[0], "完成")


class StoreUninstallTests(unittest.TestCase):
    account = "S-1-5-21-11-22-33-1000"
    package = "ClearSweep.StoreFixture_1.0.0.0_neutral__fixture000000"

    def fixture(self, **properties):
        row = dict(id=self.package, name="商店测试应用", publisher="ClearSweep", version="1.0.0.0", eligible=True)
        return store_apps._inventory([dict(row, **properties)], self.account)["apps"][0]

    def test_command_line_skips_logo_search_but_desktop_keeps_name_and_icon(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/"AppxManifest.xml").write_text(
                "<Package><Properties><DisplayName>示例</DisplayName><Logo>Demo.png</Logo></Properties></Package>",
                encoding="utf-8")
            icon=root/"Demo.scale-125.png"
            icon.touch()
            records=[dict(id=self.package,location=folder)]
            with patch.object(Path,"glob",side_effect=AssertionError("logo search")):
                item=store_apps._inventory(records,self.account,icons=False)["apps"][0]
            self.assertEqual((item["name"],item["ownIcon"],item["iconUrl"]),("示例",False,""))
            item=store_apps._inventory(records,self.account)["apps"][0]
            self.assertEqual((item["name"],item["ownIcon"],item["icon"]),("示例",True,str(icon)))
            self.assertTrue(item["iconUrl"].startswith("file:///"))

    def test_unverified_or_protected_packages_keep_system_fallback(self):
        self.assertTrue(self.fixture(eligible=False)["readOnly"])
        with patch.object(store_apps, "_account", return_value=""), patch.object(
                store_apps, "_run", return_value=[dict(id=self.package, eligible=True)]):
            result = store_apps.store_inventory()
        item = result["apps"][0]
        self.assertFalse(result["accountVerified"])
        self.assertTrue(item["readOnly"])
        self.assertEqual(item["storeReason"], store_apps.ACCOUNT_REQUIRED)

    def test_stale_account_protected_or_invalid_package_never_reaches_appx(self):
        with patch.object(store_apps, "_account", return_value=self.account + "1"), patch.object(store_apps, "_run") as run:
            for target in (self.fixture(), self.fixture(eligible=False), dict(self.fixture(), id="*")):
                with self.subTest(target=target["id"]), self.assertRaises(RuntimeError):
                    store_apps.uninstall_store(target)
            run.assert_not_called()

    def test_uninstall_verification_uses_exact_package_and_account(self):
        with patch.object(store_apps, "_account", return_value=self.account), patch.object(store_apps, "_run") as run:
            run.return_value = dict(verified=True, packages=[])
            self.assertTrue(store_apps.uninstall_store(self.fixture())["verified"])
            run.assert_called_once_with(store_apps.REMOVE, timeout=180, CLEARSWEEP_STORE_PACKAGE=self.package,
                                        CLEARSWEEP_STORE_ACCOUNT=self.account)
            run.return_value = dict(verified=True, packages=[dict(id=self.package.upper(), eligible=True)])
            self.assertFalse(store_apps.uninstall_store(self.fixture())["verified"])
            run.side_effect = subprocess.TimeoutExpired("Windows Appx", 180)
            self.assertIsNone(store_apps.uninstall_store(self.fixture())["inventory"])

    def test_confirmation_cancellation_result_and_history(self):
        app = QCoreApplication.instance() or QCoreApplication([])
        backend = Backend()
        backend._category = 4
        target = self.fixture()
        backend._completed("store", dict(apps=[target], accountVerified=True), "")
        prompts = []
        backend.confirmation.connect(lambda _, message: prompts.append(message))
        with patch.object(backend, "_submit") as submit, patch("qt_app.os.startfile") as settings:
            self.assertFalse(backend.uninstallQueue._eligible(target))
            backend.uninstall()
            self.assertIn(self.package, prompts[0])
            self.assertIn("当前登录账户", prompts[0])
            self.assertEqual(backend.confirmAcceptText, "卸载此应用")
            backend.cancel()
            backend.accept()
            submit.assert_not_called()
            backend.uninstall()
            backend.accept()
            submit.assert_called_once_with("uninstall-store", app=target)
            backend._selected = self.fixture(eligible=False)
            backend.uninstall()
            settings.assert_called_once_with("ms-settings:appsfeatures")
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            journal = OperationJournal(Path(folder))
            for verified, state in ((True, "完成"), (False, "待核对")):
                record = journal.start("uninstall-store", {}, target, "")
                result = dict(inventory=dict(apps=[], accountVerified=True) if verified else None,
                              verified=verified, message="模拟结果")
                self.assertEqual(journal.complete(record, result, "")["state"], state)
                backend._completed("uninstall-store", result, "")
                self.assertEqual(backend.selected, {})
                self.assertIsNone(backend._pending)
                self.assertEqual(backend._store_loaded, verified)

    def test_real_powershell_guard_with_inert_appx_commands(self):
        fixture = r"""
$ErrorActionPreference = 'Stop'
$ordinary = [pscustomobject]@{ PackageFullName = 'ClearSweep.StoreFixture_1.0.0.0_neutral__fixture000000'
    PackageFamilyName = 'ClearSweep.StoreFixture_fixture000000'
    SignatureKind = 'Store'; Status = 'Ok'; IsFramework = $false; NonRemovable = $false
    IsResourcePackage = $false; IsBundle = $false; IsDevelopmentMode = $false; IsPartiallyStaged = $false }
function Get-AppxPackage($PackageTypeFilter) {
    if ($PackageTypeFilter -ne 'Main') { throw 'Invalid query scope' }
    if ($script:installed) { $ordinary }
    elseif ($scenario -eq 'family-present') {
        [pscustomobject]@{ PackageFullName = 'ClearSweep.StoreFixture_2.0.0.0_neutral__fixture000000'
            PackageFamilyName = $ordinary.PackageFamilyName }
    }
}
function Get-AppxPackageManifest($Package) {
    if ($Package -ne $ordinary.PackageFullName) { throw 'Invalid manifest target' }
    [xml]"<Package xmlns='urn:appx' xmlns:uap='urn:uap'><Applications><Application Id='Fixture'><uap:VisualElements AppListEntry='$script:entry'/></Application></Applications></Package>"
}
function Remove-AppxPackage {
    [CmdletBinding(SupportsShouldProcess)]param([string]$Package)
    if (!$script:installed -or $Package -ne $ordinary.PackageFullName) { throw 'Invalid removal target' }
    $script:requests++
    $script:installed = $false
}
if ((Get-Command Remove-AppxPackage).CommandType -ne 'Function') { throw 'Fixture is missing' }
$current = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
foreach ($scenario in @('wrong-account', 'stale-package', 'protected', 'background-only', 'allowed', 'family-present')) {
    $script:installed = $true
    $script:requests = 0
    $ordinary.NonRemovable = $scenario -eq 'protected'
    $script:entry = if ($scenario -eq 'background-only') { 'none' } else { 'default' }
    $env:CLEARSWEEP_STORE_ACCOUNT = if ($scenario -eq 'wrong-account') { 'S-1-5-21-1-2-3-1000' } else { $current }
    $env:CLEARSWEEP_STORE_PACKAGE = if ($scenario -eq 'stale-package') { 'ClearSweep.Missing' } else { $ordinary.PackageFullName }
    $failed = $false
    try { $result = & { __REMOVAL_SCRIPT__ } | ConvertFrom-Json } catch { $failed = $true }
    if ($scenario -in @('allowed', 'family-present')) {
        if ($failed -or $script:requests -ne 1 -or $script:installed -or ($result.verified -ne ($scenario -eq 'allowed'))) {
            throw "Result verification failed: $scenario"
        }
    } elseif (!$failed -or $script:requests -or !$script:installed) { throw "Guard failed: $scenario" }
    Write-Output $scenario
}
"""
        script = store_apps.PACKAGE_FUNCTIONS + fixture.replace("__REMOVAL_SCRIPT__", store_apps.REMOVE)
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                                capture_output=True, text=True, errors="replace", timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + "\n" + result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["wrong-account", "stale-package", "protected", "background-only",
                                                     "allowed", "family-present"])


class ExplanationBindingTests(unittest.TestCase):
    def test_all_sources_keep_identity_and_arbitrary_diagnostic_strings_local(self):
        import scan_explanation as exp
        from ui_strings import LABELS
        row = dict(kind="注册表数值", path=r"HKCU\Software\Private", name="Private Name", scope="PrivateScope",
                   app="PrivateApp", target="PrivateTarget", ownerName="PrivateOwner", risk="PrivateRisk",
                   group="PrivateGroup",type="PrivateType",rule="PrivateRule", reason="PrivateReason",
                   evidence="卸载登记的安装目录；PrivateEvidence", bytes=17,size="PrivateSize",canClean=True)
        for source,title in exp.SOURCES.items():
            facts,summary=exp.describe(source,row,False,str)
            self.assertEqual(facts["path"],row["path"])
            self.assertIn(title,summary)
            self.assertIn("17 B",summary)
            self.assertNotIn("Private",summary)
            self.assertNotIn("HKCU",summary)
            locked,limited=exp.describe(source,dict(row,measured=False),True,str)
            self.assertIn("重新扫描",locked["action"])
            self.assertNotIn("17 B",limited)
        for label in {*exp.SOURCES.values(),*exp.ADVICE.values(),*exp.EVIDENCE,*exp.RULES.values(),
                      *exp.MODEL_ERRORS, exp.STALE, exp.SYSTEM}:
            self.assertIn(label,LABELS)

    def test_preview_requires_the_same_live_row_and_is_single_use(self):
        path=r"C:\Fixture"
        b=Backend()
        b._page=1
        facts=[]
        b.explanation.connect(facts.append)
        item = dict(kind="文件夹",path=path,risk="仅按目录名称发现，归属待确认",canClean=False)
        with patch.object(b,"_submit",return_value=True) as submit:
            for invalid in ((-1,path),(0,""),(1,path),(0,r"C:\Old")):
                b._residuals=[item]
                b.explainScanItem("residual",*invalid)
                self.assertTrue(b.previewAssistant("demo","test").get("error"))
            self.assertFalse(facts)
            for event in ("change","replace","rescan","cancel","close","switch","reject"):
                b._page=1
                b._residuals=[dict(item)]
                b.explainScanItem("residual",0,path)
                self.assertIn("preview",b.previewAssistant("demo","test"))
                if event=="change": b._residuals[0]["canClean"]=True
                if event=="replace": b._residuals=[dict(item)]
                if event=="rescan": b._invalidate_review()
                if event=="cancel": b.cancelAssistantPreview()
                if event=="close": b.dismissExplanation()
                if event=="switch": b.navigate(0)
                if event=="reject": self.assertIn("error",b.previewAssistant("demo:cloud","test"))
                self.assertTrue(b.sendAssistant(),event)
                submit.assert_not_called()

    def test_maintenance_uses_selected_entry_and_discards_late_reply(self):
        b=Backend()
        b._page=7
        b._maintenance_mode=2
        b._maintenance_rows=[dict(path=r"HKCU\Fixture",name="Private",scope="PrivateSource",
                                  kind="App Paths",reason="登记指向的 EXE 不存在",canRemove=True)]
        shown=[]
        b.explanation.connect(shown.append)
        b.showMaintenanceDetails(0)
        b._maintenance_rows=[dict(b._maintenance_rows[0])]
        b.explainMaintenanceDetails()
        self.assertFalse(shown)
        b.showMaintenanceDetails(0)
        b.explainMaintenanceDetails()
        self.assertIn("PrivateSource",shown[0]["evidence"])
        preview=b.previewAssistant("demo","test")["preview"]
        self.assertNotIn("Private",preview)
        self.assertIn("登记指向的 EXE 不存在",preview)
        replies=[]
        b.assistantReply.connect(lambda *args:replies.append(args))
        b._completed("ask-local-model",None,"Private service failure")
        self.assertTrue(replies[0][1])
        self.assertNotIn("Private",replies[0][0])
        b.dismissExplanation()
        b._completed("ask-local-model","late","")
        self.assertEqual(len(replies),1)

    def test_readonly_file_batches_and_protected_space(self):
        b=Backend()
        facts=[]
        b.explanation.connect(facts.append)
        path=r"D:\Private\Cache"
        row = dict(kind="文件夹",path=path,canClean=False,bytes=3,size="3 B")
        b._page=0
        b._queue_view="residuals"
        b._batch_residuals._active="sample"
        b._batch_residuals._groups={"sample":dict(rows=[dict(row)],state="扫描中断")}
        b.explainScanItem("batch",0,path)
        self.assertIn("重新扫描",facts[-1]["action"])
        b._page=4
        b._space._files=[dict(row, protectedData=True)]
        b.explainScanItem("disk",0,path)
        self.assertIn("个人数据",facts[-1]["action"])
        b._space._cancelled=True
        self.assertTrue(b.previewAssistant("demo","test").get("error"))
        b._space_section=1
        b._caches=[dict(row,rule="browser",measured=False,app="Private")]
        b._cache_locked=True
        b.explainScanItem("cache",0,path)
        self.assertIn("重新扫描",facts[-1]["action"])
        preview=b.previewAssistant("demo","test")["preview"]
        self.assertIn("浏览器缓存",preview)
        self.assertNotIn("3 B",preview)
        self.assertNotIn("Private",preview)

    def test_preview_through_real_qt_worker_only_shows_the_current_reply(self):
        qt=QCoreApplication.instance() or QCoreApplication([])
        b=Backend()
        b._page=1
        b._residuals=[dict(kind="文件夹",path=r"C:\Fixture",canClean=True)]
        replies=[]
        b.assistantReply.connect(lambda *args:replies.append(args))
        with patch("http.client.HTTPConnection") as connection:
            api=connection.return_value
            api.getresponse.return_value.status=200
            api.getresponse.return_value.read.side_effect=[
                b'{"model_info":{"general.architecture":"sample"}}', b'{"message":{"content":"sample"}}',
                b'{"model_info":{"general.architecture":"sample"}}', b'{"message":{"content":"old"}}']
            for closed in (False,True):
                b.explainScanItem("residual",0,r"C:\Fixture")
                self.assertIn("preview",b.previewAssistant("fixture","explain"))
                self.assertFalse(b.sendAssistant())
                self.assertTrue(b.busy)
                if closed:
                    b.dismissExplanation()
                self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
                qt.processEvents()
                self.assertFalse(b.busy)
                self.assertFalse(b._jobs)
            self.assertEqual(replies,[("sample",False)])
            self.assertEqual(api.request.call_count,4)


class VendorGuideTests(unittest.TestCase):
    def test_edition_and_release_must_be_explicit(self):
        import vendor_guides as v
        def status(name, version, publisher="Microsoft Corporation"):
            info = v.catalog(dict(name=name,version=version,publisher=publisher))
            return info["guides"][0]["status"]
        matched = "产品与版本系列匹配"
        unknown = "产品相关，需核对版本与安装来源"
        for name in ("Microsoft 365 Apps for enterprise - en-us", "Microsoft Office 家庭和学生版 2019 - zh-cn",
                     "Microsoft Office LTSC Professional Plus 2021", "Microsoft Office 2016"):
            self.assertEqual(status(name, "16.0.1234.1"), matched)
            self.assertEqual(status(name, "16.1.1"), unknown)
            self.assertEqual(status(name, "16.0", "Microsoft Corporation Inc"), "")
        self.assertEqual(status("Microsoft Office Professional Plus 2024","16.0"), "疑难解答不适用")
        vs="Visual Studio Community 2022"
        self.assertEqual(status(vs,"17.12.43"),matched)
        for version in ("", "17", "17.0-preview", "18.1", None):
            self.assertEqual(status(vs,version),unknown)
        for name in ("Microsoft Office Language Pack 2016", "Microsoft Office", "Microsoft Office 16.0",
                     "Visual Studio Code", "Visual Studio Installer", "Visual Studio Community 2019",
                     "Microsoft .NET Framework 4.8", "Microsoft 365 Copilot", "Not "+vs, vs+" helper"):
            self.assertFalse(status(name, "16.0"))

    def test_matching_scopes_exclude_other_products_and_untrusted_fields(self):
        import vendor_guides as v
        for name, publisher, key in (("Zoom Workplace (64-bit)", "Zoom Video Communications, Inc.", "zoom"),
                                    ("AMD Software: Adrenalin Edition","Advanced Micro Devices, Inc.","amd"),
                                    ("Java 8 Update 441 (64-bit)","Oracle Corporation","java"),
                                    ("Adobe Creative Cloud","Adobe Inc.","adobe"),
                                    ("Microsoft Windows Desktop Runtime - 8.0.13 (x64)", "Microsoft Corporation","dotnet"),
                                    ("Docker Desktop","Docker Inc.", "docker")):
            app = dict(name=name, publisher=publisher, version="1.0", website="file:///C:/run.exe")
            report = v.catalog(app)
            self.assertTrue(report["matched"])
            self.assertEqual(report["guides"][0]["id"],key)
            self.assertNotIn("file:",str(report))
            self.assertFalse(v.catalog(dict(app, category="store"))["matched"])
            self.assertFalse(v.catalog(dict(app, publisher=""))["matched"])
            self.assertFalse(v.catalog(dict(app, name=name+" SDK Addon"))["matched"])
        self.assertFalse(v.catalog(dict(name="AMD Chipset Software",publisher="Advanced Micro Devices, Inc."))["matched"])
        self.assertFalse(v.catalog(dict(name="Zoom Outlook Plugin",publisher="Zoom Communications, Inc."))["matched"])

    def test_catalog_has_dated_official_pages_and_translation_coverage(self):
        from urllib.parse import urlsplit
        import vendor_guides as v
        from ui_strings import LABELS
        guides = v.catalog()["guides"]
        self.assertEqual(len(guides),len({item["id"] for item in guides}))
        for item in guides:
            url = urlsplit(v.official_page(item["id"]))
            self.assertEqual(url.scheme,"https")
            self.assertIn(url.netloc,{"support.microsoft.com","learn.microsoft.com","www.amd.com",
                                     "helpx.adobe.com","support.zoom.com","www.java.com","docs.docker.com"})
            self.assertFalse(url.path.lower().endswith((".exe",".msi",".zip")))
            if item["updated"]:
                self.assertLessEqual(date.fromisoformat(item["updated"]), date.fromisoformat(v.REVIEWED))
            if item["published"]:
                self.assertTrue(item["release"])
                self.assertEqual(urlsplit(item["releaseSource"]).hostname,"github.com")
                self.assertLessEqual(date.fromisoformat(item["published"]), date.fromisoformat(v.REVIEWED))
            for key in ("scope","note","tool"):
                if not item[key].isascii():
                    self.assertIn(item[key],LABELS)

    def test_browser_accepts_only_catalog_ids_on_request(self):
        b = Backend()
        b._selected = dict(name="Docker Desktop", publisher="Docker Inc.", website="file:///C:/run.exe")
        with patch("qt_app.QDesktopServices.openUrl",return_value=True) as browser:
            rows = b.vendorGuides("details")
            self.assertTrue(rows["matched"])
            rows["guides"][0]["source"]="https://example.invalid"
            for key in ("not-a-product", "docker/a", "https://example.invalid", "", "Docker"):
                self.assertFalse(b.openVendorGuide(key))
            with patch.object(b,"_pending",("uninstall",{})):
                self.assertFalse(b.openVendorGuide("docker"))
            browser.assert_not_called()
            self.assertTrue(b.openVendorGuide("docker"))
            self.assertEqual(browser.call_args.args[0].toString(),"https://docs.docker.com/desktop/uninstall")
            browser.return_value=False
            self.assertFalse(b.openVendorGuide("zoom"))


class RescueInputTests(unittest.TestCase):
    def test_single_local_url_and_quoted_path(self):
        from PySide6.QtCore import QUrl
        from rescue_inputs import dropped_path, local_path
        path = r"E:\示例 #2\demo 1.exe"
        self.assertEqual(local_path('  "' + path + '"  '), path)
        self.assertEqual(dropped_path([QUrl.fromLocalFile(path)]), path)
        self.assertEqual(dropped_path([QUrl("file:///D:/folder%20name/")]), "D:\\folder name\\")
        for invalid in ("", "relative.lnk", "C:x", "C:/a/../b", r"C:\a.exe:stream", r"\\host\a\x",
                        r"\\?\C:\demo.exe", "C:/a\nD:/b", "C:/CON/b", r'C:\a"b.exe', "file:///D:/a"):
            with self.subTest(path=invalid), self.assertRaises(ValueError):
                local_path(invalid)
        for urls in ([], [QUrl.fromLocalFile(path)] * 2, ["C:/a"], [QUrl("https://example.org/a.exe")],
                     [QUrl("file://host/share/a.exe")], [QUrl("file:///C:/a?q")], [QUrl("file:///C:/a#b")]):
            with self.subTest(urls=urls), self.assertRaises(ValueError):
                dropped_path(urls)

    def test_picker_or_pending_or_msi_cannot_replace_target(self):
        b = Backend()
        b._page = 6
        b._rescue_path = r"C:\Original"
        with patch("rescue_inputs.pointed_executable") as point, patch.object(b, "_submit") as submit:
            for field, value in (("_page",0), ("_busy",True), ("_pending",("uninstall",{})), ("_msi_open",True)):
                with patch.object(b, field, value):
                    b.locateRescueWindow()
                    self.assertFalse(b.dropRescuePaths([]))
            b.chooseRescuePath(False)
            self.assertTrue(b.picker.active)
            b.locateRescueWindow()
            b.picker.cancel()
            self.assertEqual(b.rescuePath, r"C:\Original")
            point.assert_not_called()
            submit.assert_not_called()

    def test_invalid_target_resets_previous_actions_and_requires_explicit_selection(self):
        from PySide6.QtCore import QUrl
        b = Backend()
        b._page = 6
        item = dict(app=desktop_entry("old","Old"), canUninstall=True, canReview=True)
        with patch.object(b, "_submit") as submit:
            b._rescue = dict(complete=True,items=[item])
            b.selectRescueMatch("old")
            self.assertTrue(b.rescueSelected)
            self.assertFalse(b.dropRescuePaths([QUrl("https://example.org/test.exe")]))
            self.assertTrue(b.rescueFeedback)
            self.assertFalse(b.rescueSelected)
            b.useRescueMatch("uninstall")
            self.assertIsNone(b._pending)
            submit.assert_not_called()
            self.assertTrue(b.dropRescuePaths([QUrl("file:///C:/new.lnk")]))
            submit.assert_called_once_with("rescue", path=r"C:\new.lnk")
            self.assertFalse(b.rescueFeedback)
            b._completed("rescue", dict(input=r"C:\new.lnk", complete=False, items=[item]), "")
            self.assertFalse(b.rescueSelected)
            b.selectRescueMatch("old")
            b.useRescueMatch("uninstall")
            self.assertIsNone(b._pending)

    def test_account_failure_never_reads_clipboard_or_window(self):
        b = Backend()
        b._page = 6
        with patch("qt_app.QGuiApplication.clipboard") as clipboard, patch("rescue_inputs.pointed_executable") as point, \
             patch("desktop_account.require_account", side_effect=PermissionError), patch.object(b, "_submit") as submit:
            b.locateRescueWindow()
            self.assertTrue(b.pasteRescuePath(True))
            self.assertEqual(b.rescueFeedback, "无法核对操作账户")
            for call in (point, clipboard, submit):
                call.assert_not_called()

    def test_point_ownership_access_race_and_handle_cleanup(self):
        import rescue_inputs as r
        def image(handle, flags, output, size):
            output.value = r"D:\Sample.exe"
            return True
        with patch.multiple(r, _cursor=lambda p: True, _at=lambda p: 23, _root=lambda hwnd, flag: hwnd,
                            _desktop=lambda: 24, _shell=lambda: 25, _image=image), \
                patch.object(r, "_process") as owner, patch.object(r, "_open") as op, patch.object(r, "_close") as close:
            owner.return_value = (7, os.getpid())
            with self.assertRaisesRegex(ValueError, r.NO_WINDOW):
                r.pointed_executable()
            op.assert_not_called()
            owner.return_value = (7, os.getpid()+1)
            op.return_value = None
            with self.assertRaisesRegex(ValueError, r.UNREADABLE):
                r.pointed_executable()
            close.assert_not_called()
            op.assert_called_once_with(0x1000, False, os.getpid()+1)
            op.return_value = 8
            self.assertEqual(r.pointed_executable(), r"D:\Sample.exe")
            close.assert_called_once_with(8)
            for token in ((0,0), (8, os.getpid()+1), (7, os.getpid()+2)):
                owner.side_effect = [owner.return_value, token]
                with self.assertRaisesRegex(ValueError,r.CHANGED):
                    r.pointed_executable()
            owner.side_effect = None
            with patch.object(r,"_at", side_effect=[23,24]), self.assertRaisesRegex(ValueError,r.CHANGED):
                r.pointed_executable()
            with patch.object(r,"_image",return_value=False), self.assertRaisesRegex(ValueError,r.UNREADABLE):
                r.pointed_executable()
            self.assertEqual(close.call_count, 6)


class DesktopConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.backend = Backend()
        self.app = desktop_entry("target", "Same name")
        self.other = desktop_entry("other", "Same name")
        self.backend._all = [self.app, self.other]
        self.backend._filter()
        self.alerts = []
        self.backend.information.connect(lambda title, body: self.alerts.append(body))

    def prompt(self, origin):
        self.backend.select("other" if origin == "row" else "target")
        if origin == "row":
            self.backend.uninstallFromList("target")
        else:
            self.backend.uninstall()
        self.assertEqual(self.backend._pending[1]["app"]["id"], "target")

    def test_each_entry_rejects_stale_missing_or_ambiguous_targets(self):
        b = self.backend
        for origin in ("row", "detail"):
            for change in ({"command": "replacement.exe"}, {"name": "Replacement"}, {"publisher": "other"},
                           {"version": "2"}, {"registryRevision": "43"}, {"readOnly": True}, {"location": ""},
                           {"hive": "LocalMachine"}, {"view": "Registry32"}, {"key": "other"},
                           {"source": "other"}, {"category": "hidden"}, "missing", "duplicate", "partial", "failed"):
                with self.subTest(origin=origin, change=change), patch.object(b, "_submit") as submit:
                    b._completed("inventory", dict(apps=[self.app, self.other], warnings=[]), "")
                    self.prompt(origin)
                    if change == "failed":
                        b._completed("inventory", None, "test error")
                    elif change == "partial":
                        b._completed("inventory", dict(apps=[self.app], warnings=["test"]), "")
                    elif change == "missing":
                        b._all = [self.other]
                    elif change == "duplicate":
                        b._all = [self.app, dict(self.app, id="TARGET")]
                    else:
                        b._all = [dict(self.app, **change), self.other]
                    self.alerts.clear()
                    b.accept()
                    b.accept()
                    submit.assert_not_called()
                    self.assertTrue(self.alerts)
                    self.assertIsNone(b._pending)

    def test_each_entry_submits_only_once_and_keeps_the_confirmed_target(self):
        b = self.backend
        for origin in ("row", "detail"):
            with self.subTest(origin=origin), patch.object(b, "_submit") as submit:
                self.prompt(origin)
                b.select("other")
                b.uninstall()
                b.accept()
                b.accept()
                submit.assert_called_once_with("uninstall", app=self.app)
                self.prompt(origin)
                b.cancel()
                b.accept()
                self.assertEqual(submit.call_count, 1)

    def test_missing_revision_and_in_place_changes_do_not_submit(self):
        b = self.backend
        with patch.object(b, "_submit") as submit:
            self.prompt("detail")
            self.app["command"] = "different"
            b.accept()
            self.app["registryRevision"] = ""
            b.uninstall()
            self.assertIsNone(b._pending)
            submit.assert_not_called()

    def test_component_requires_details_and_rescue_uses_its_own_snapshot(self):
        b = self.backend
        component = dict(self.app, category="components")
        b._all = [component]
        b.setCategory(5)
        with patch.object(b, "_submit") as submit:
            b.uninstallFromList(component["id"])
            self.assertIsNone(b._pending)
            self.assertFalse(b.uninstallQueue._eligible(component))
            b.uninstall()
            b.accept()
            submit.assert_called_once_with("uninstall", app=component)
            submit.reset_mock()
            b._page = 6
            b._rescue = dict(complete=True, items=[dict(app=self.other, canUninstall=True)])
            b.selectRescueMatch(self.other["id"])
            b.useRescueMatch("uninstall")
            self.assertTrue(b._pending[1]["fromRescue"])
            b._rescue["complete"] = False
            b.accept()
            submit.assert_not_called()


class UninstallFlowTests(unittest.TestCase):
    def test_localized_prompts_preserve_raw_target_and_cancel(self):
        from ui_strings import translate
        backend = self.backend
        prompts = []
        backend.confirmation.connect(lambda title, message: prompts.append((title, message)))
        app = dict(self.target, name="设置 {name} · %1", command=r'"C:\设置\启动项.exe" /remove')
        backend._all = [app]
        with patch.object(backend, "_submit") as submit:
            for language in ("en-US", "ja-JP"):
                backend.ui_text = lambda text: translate(text, language)
                backend._choose_uninstall(app)
                self.assertIn(app["name"], prompts[-1][0])
                self.assertIn(app["command"], prompts[-1][1])
                for field in ("publisher", "version", "source", "view"):
                    self.assertIn(app[field], prompts[-1][1])
                self.assertEqual(backend._pending[1]["app"], app)
                backend.cancel()
                package = dict(app, category="store", storeAccount="account", readOnly=False, version="1.0")
                backend._choose_uninstall(package)
                self.assertIn(package["id"], prompts[-1][1])
                self.assertIn("deleted" if language == "en-US" else "削除", prompts[-1][1])
                backend.cancel()
                backend._confirm_hide_listing(app)
                self.assertTrue(prompts[-1][1].startswith(app["name"] + "\n\n"))
                backend.cancel()
            submit.assert_not_called()

    def setUp(self):
        self.backend=Backend()
        self.target=desktop_entry('removed','Original software')
        self.backend._uninstall_target=dict(self.target)

    def test_scan_and_refresh_then_confirm_original_target(self):
        b=self.backend
        with patch.object(b,'_submit') as submit:
            b._completed('uninstall',{'exitCode':0,'canReview':True},'')
            submit.assert_called_with('cleanup',app=self.target)
            self.assertIsNone(b._pending)
            b._completed('cleanup',{'items':[dict(kind='注册表',canClean=True,selected=False,path='mock key')]},'')
            submit.assert_called_with('inventory')
            self.assertIsNone(b._pending)
            other=dict(entry('other','apps','Other software'),icon='')
            b._completed('inventory',{'apps':[other],'warnings':[]},'')
            self.assertEqual(b._pending[0],'show-cleanup')
            self.assertEqual(b._pending[1]['app']['id'],'removed')
            self.assertEqual(b.confirmAcceptText,'查看残留')
            submit.reset_mock()
            b.accept()
            submit.assert_not_called()
            self.assertEqual(b.page,1)
            self.assertEqual(b._target['id'],'removed')

    def test_rejecting_review_never_deletes(self):
        b=self.backend
        with patch.object(b,'_submit') as submit:
            b._confirm('show-cleanup','Review?','Mock',app=self.target)
            b.cancel()
            submit.assert_not_called()
            self.assertIsNone(b._pending)

    def test_cancelled_or_unconfirmed_result_does_not_scan(self):
        for code in (1602,1):
            with patch.object(self.backend,'_submit') as submit:
                self.backend._completed('uninstall',{'exitCode':code,'canReview':False},'')
                submit.assert_not_called()
                self.assertIsNone(self.backend._pending)


    def test_localized_failure_keeps_original_name_and_native_error(self):
        from ui_strings import translate
        backend = self.backend
        backend.ui_text = lambda text: translate(text, "en-US")
        backend._uninstall_target["name"] = "文件 · 设置"
        failures = []
        backend.operationFailed.connect(lambda title, message: failures.append((title, message)))
        with patch.object(backend, "_submit") as submit:
            backend._completed("uninstall", dict(exitCode=1603), "")
            self.assertEqual(failures[-1][0], "Uninstall incomplete")
            self.assertTrue(failures[-1][1].startswith("文件 · 设置\n\nUninstaller error code · 1603"))
            detail = r"C:\测试\文件.exe · Windows error 0x80270028"
            backend._completed("recycle", None, detail)
            self.assertEqual(failures[-1], ("Recycling incomplete", detail))
            submit.assert_not_called()

    def test_restart_result_defers_residual_review(self):
        for code in (1641, 3010):
            with self.subTest(code=code), patch.object(self.backend, '_submit') as submit:
                self.backend._completed('uninstall', {'exitCode': code, 'canReview': True}, '')
                submit.assert_not_called()
                self.assertIsNone(self.backend._pending)
                self.assertIn('重启', self.backend.status)


class WindowCloseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.b = Backend()
        self.b._journal = OperationJournal(Path(temporary.name) / "Operations")
        self.target = dict(id="sample", name="Example app")
        pool = patch("qt_app.QThreadPool.globalInstance")
        self.pool = pool.start().return_value
        self.addCleanup(pool.stop)

    def test_close_policy_is_based_on_dispatched_action_not_busy_or_confirmation(self):
        from qt_app import Job
        from operations import TRACKED
        b = self.b
        b._confirm("uninstall", "fixture", "fixture", app=self.target)
        self.assertTrue(b.requestClose())
        self.assertIsNone(b._pending)
        b.accept()
        self.pool.start.assert_not_called()
        b._busy = True
        for action in (*TRACKED, "change-exclusion", "import-config", "export-config", "export-driver"):
            b._jobs = [Job(action, {})]
            self.assertFalse(b.requestClose(), action)
        for action in ("inventory", "startup", "preview-config", "file-locks", "cleanup", "cache-scan"):
            b._jobs = [Job(action, {})]
            self.assertTrue(b.requestClose(), action)

    def test_single_uninstall_waits_for_cancellation_receipt_and_never_runs_twice(self):
        b = self.b
        self.assertTrue(b._submit("uninstall", app=self.target))
        self.assertIn("Example app", b.closingAction)
        self.assertFalse(b.requestClose())
        self.assertFalse(b.requestClose())
        self.assertFalse(b._submit("uninstall", app=self.target))
        self.assertEqual(b._journal.list_entries()[0][0]["state"], "待核对")
        job = b._jobs[0]
        job.signals.done.emit("uninstall", dict(exitCode=1602, canReview=False), "")
        self.assertTrue(b.requestClose())
        self.assertEqual(b._journal.list_entries()[0][0]["state"], "已取消")
        self.pool.start.assert_called_once()

    def test_interrupted_single_remains_unconfirmed_after_reopening(self):
        b = self.b
        b._submit("uninstall", app=self.target)
        b.sessionEnding()
        reopened = Backend()
        reopened._journal = OperationJournal(b._journal.root)
        reopened.navigate(5)
        self.assertEqual(reopened.selectedHistory["state"], "待核对")
        self.assertFalse(reopened._jobs)
        self.assertIsNone(reopened._pending)
        self.pool.start.assert_called_once()

    def test_unverified_reply_is_not_a_failure_or_automatic_retry(self):
        from bridge_client import UnverifiedResult
        b = self.b
        b._submit("uninstall", app=self.target)
        with patch("qt_app.native", side_effect=UnverifiedResult("unknown response")):
            b._jobs[0].run()
        self.assertEqual(b._journal.list_entries()[0][0]["state"], "待核对")
        self.assertFalse(b._jobs)
        self.assertFalse(b.busy)
        self.pool.start.assert_called_once()

    def test_restore_completion_keeps_history_warning_in_the_same_dialog(self):
        b = self.b
        notices = []
        b.information.connect(lambda title, text: notices.append(text))
        self.assertTrue(b._submit("restore-files", app=self.target))
        self.assertFalse(b.requestClose())
        with patch.object(b._journal, "_save", side_effect=OSError("disk full")):
            b._jobs[0].signals.done.emit("restore-files", "restored", "")
        self.assertEqual(len(notices), 1)
        self.assertIn("restored", notices[0])
        self.assertIn("disk full", notices[0])
        self.assertTrue(b.requestClose())

    def test_missing_final_history_write_blocks_follow_up_cleanup(self):
        b = self.b
        notices = []
        b.information.connect(lambda title, text: notices.append(text))
        b._submit("uninstall", app=self.target)
        with patch.object(b._journal, "_save", side_effect=OSError("disk full")):
            b._jobs[0].signals.done.emit("uninstall", dict(exitCode=0, canReview=True), "")
        self.assertIn("disk full", notices[0])
        self.assertEqual(b._journal.list_entries()[0][0]["state"], "待核对")
        self.assertEqual([job.action for job in b._jobs], ["inventory"])
        self.assertIsNone(b._post_uninstall_stage)
        self.assertTrue(b.requestClose())


class UninstallQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures")
        directory = Path(self.temp.name)
        self.backend = Backend()
        self.backend._journal = OperationJournal(directory / "Operations")
        self.backend._hidden_listings = HiddenListings(directory / "HiddenListings.json")
        self.queue = self.backend.uninstallQueue
        self.apps = [dict(entry(name, "apps", "Fixture " + name),
                          version="1.0", location=r"C:\Fixture", command=f'"C:\\Fixture\\{name}.exe"',
                          key="Uninstall\\" + name, source="HKCU\\" + name,
                          hive="CurrentUser", view="Registry64", registryRevision="121", icon="", readOnly=False)
                     for name in ("one", "two")]
        self.backend._all = self.apps
        self.backend._filter()
        self.pool = patch("qt_app.QThreadPool")
        self.pool.start()

    def tearDown(self):
        if self.queue.available:
            self.queue._lock.unlock()
        self.pool.stop()
        self.temp.cleanup()

    def prepare(self):
        self.queue.toggleSelection()
        for app in self.apps:
            self.queue.toggleApp(app["id"])
        self.queue.addSelected()
        self.assertTrue(self.backend.queuePage)
        self.assertEqual(self.queue.pendingCount, 2)

    def complete(self, action, data=None, error=""):
        self.assertEqual([job.action for job in self.backend._jobs], [action])
        self.backend._completed(action, data, error)

    def launch_first(self):
        self.prepare()
        self.queue.requestStart()
        self.assertEqual(self.backend.confirmAcceptText, "运行队列")
        self.backend.accept()
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        row = self.backend._jobs[0]
        self.assertTrue(row.queued and row.payload["fromQueue"])
        self.assertEqual(row.payload["app"]["id"], "one")
        return row.record["id"]

    def finish_successful_queue(self):
        group = self.launch_first()
        self.assertFalse(self.backend._submit("uninstall", app=self.apps[1]))
        self.complete("uninstall", dict(exitCode=0, recordPresent=False, canReview=True, previousPaths=[r"C:\Fixture"]))
        self.complete("inventory", {"apps": [self.apps[1]], "warnings": []})
        self.assertEqual(self.backend._jobs[0].payload["app"]["id"], "two")
        self.complete("uninstall", dict(exitCode=0, recordPresent=False, canReview=True))
        self.complete("inventory", {"apps": [], "warnings": []})
        self.assertFalse(self.queue.running)
        self.assertEqual([row["state"] for row in self.queue.rows], ["待审阅残留", "待审阅残留"])
        self.assertEqual(len(self.backend._journal.list_entries()[0]), 2)
        return group

    def test_serial_refresh_and_residuals_retain_operation_group(self):
        group = self.finish_successful_queue()
        self.queue.review("one")
        self.assertEqual(self.backend.page, 1)
        self.assertEqual(self.backend._cleanup_group, group)
        self.assertEqual(self.backend._jobs[0].payload["app"]["previousPaths"], [r"C:\Fixture"])
        self.complete("cleanup", {"items": []})

    def test_batch_groups_share_evidence_and_revalidate_independent_ticks(self):
        group = self.finish_successful_queue()
        backend = self.backend
        batch = backend.batchResiduals
        backend.openBatchResiduals()
        batch.scan()
        job = backend._jobs[0]
        self.assertEqual(job.action, BATCH_RESIDUAL_ACTION)
        self.assertTrue(backend.batchResidualPage and backend.scanActive)
        self.assertEqual(job.payload["targets"][0]["group"], group)
        self.assertEqual(job.payload["targets"][0]["app"]["previousPaths"], [r"C:\Fixture"])
        first = dict(kind="文件夹", path=r"C:\Fixture", evidence="A 的安装登记", risk="可审阅", bytes=12,
                     stamp="A"*64, canClean=True)
        second = dict(first, path="c:/fixture/.", evidence="B 的卸载程序目录")
        with patch("qt_app.invoke", side_effect=[{"items": [first]}, {"items": [second]}]) as scan:
            job.run()
        self.assertEqual([call.args for call in scan.call_args_list], [("cleanup",), ("cleanup",)])
        self.assertEqual(batch.activeId, "one")
        self.assertEqual(len(batch.shared), 1)
        self.assertEqual([item["evidence"] for item in batch.shared[0]["owners"]], [first["evidence"], second["evidence"]])
        self.assertFalse(batch.rows[0]["selected"])
        batch.toggle(0, True)
        batch.select("two")
        self.assertFalse(batch.rows[0]["selected"])
        batch.select("one")
        self.assertTrue(batch.rows[0]["selected"])
        batch.openReview()
        self.assertTrue(backend.fromBatchReview)
        self.assertEqual(backend._cleanup_group, group)
        self.complete("cleanup", {"items": [dict(first, bytes=13)]})
        self.assertEqual(backend.cleanCount, 0, "Changed evidence or size needs a new selection")
        backend.toggleResidual(0, True)
        backend.openBatchResiduals()
        self.assertTrue(batch.rows[0]["selected"])
        batch.openReview()
        self.complete("cleanup", {"items": [dict(first, bytes=13)]})
        self.assertEqual(backend.cleanCount, 1)
        backend.openBatchResiduals()
        batch.openReview()
        self.complete("cleanup", {"items": [dict(first, bytes=13, stamp="B"*64)]})
        self.assertEqual(backend.cleanCount, 0, "A new identity invalidates an otherwise identical selection")
        backend.openBatchResiduals()
        backend._refresh_exclusion_results()
        self.assertFalse(batch.rows[0]["canClean"] or batch.rows[0]["selected"])
        self.queue.remove("one")
        self.assertEqual(batch.activeId, "two")
        self.assertEqual(batch.shared, [])

    def test_batch_cancel_preserves_completed_groups_and_locks_partial_group(self):
        self.finish_successful_queue()
        backend = self.backend
        backend.openBatchResiduals()
        batch = backend.batchResiduals
        batch.scan()
        job = backend._jobs[0]
        first = dict(kind="文件夹", path=r"C:\One", canClean=True)
        second = dict(kind="文件夹", path=r"C:\Two", canClean=True)

        def invoke(action, *, app, scan_stop, scan_progress):
            if app["id"] == "one":
                return {"items": [first]}
            scan_progress("核对文件内容", 3)
            backend.cancelScan()
            self.assertTrue(scan_stop.is_set())
            return dict(items=[second], scan=dict(cancelled=True, reason="用户取消"))

        with patch("qt_app.invoke", side_effect=invoke):
            job.run()
        self.assertFalse(backend.scanActive or backend.busy)
        self.assertIn("已停止", batch.message)
        self.assertEqual([row["state"] for row in batch.groups], ["已扫描", "扫描中断"])
        batch.toggle(0, True)
        self.assertTrue(batch.rows[0]["selected"])
        batch.select("two")
        batch.toggle(0, True)
        self.assertFalse(batch.rows[0]["canClean"] or batch.rows[0]["selected"])

    def test_batch_late_stop_and_failed_rescan_revoke_only_stale_choices(self):
        self.finish_successful_queue()
        backend, batch = self.backend, self.backend.batchResiduals
        backend.openBatchResiduals()
        batch.scan()
        reports = [dict(target=target, data=dict(items=[dict(kind="文件夹", path="C:\\" + target["app"]["id"],
                        canClean=True, stamp="A"*64)]), error="") for target in self.queue.residual_targets()]
        backend.cancelScan()
        self.complete(BATCH_RESIDUAL_ACTION, dict(cancelled=False, total=2, reports=reports))
        self.assertEqual([group["state"] for group in batch.groups], ["已扫描", "扫描中断"])
        batch.toggle(0, True)
        self.assertEqual(batch.groups[0]["selection"], 1)
        batch.openReview()
        self.complete("cleanup", error="unavailable")
        self.assertFalse(batch.rows[0]["canClean"] or batch.rows[0]["selected"])
        backend.openBatchResiduals()
        batch.scan()
        self.complete(BATCH_RESIDUAL_ACTION, error="failed")
        self.assertTrue(all(group["state"] == "需重新扫描" for group in batch.groups))
        self.assertFalse(backend.scanActive or backend.busy)

    def open_nested_review(self, first, second):
        group = self.finish_successful_queue()
        backend = self.backend
        backend.openBatchResiduals()
        batch = backend.batchResiduals
        batch.scan()
        targets = self.queue.residual_targets()
        self.complete(BATCH_RESIDUAL_ACTION, dict(cancelled=False, total=2, reports=[
            dict(target=target, data=dict(items=rows), error="") for target, rows in zip(targets, [first, second])]))
        batch.openReview()
        self.complete("cleanup", dict(items=[dict(row) for row in first]))
        return group, targets[1]["group"]

    def test_scope_deduplicates_aliases_and_respects_sibling_and_drive_boundaries(self):
        def row(path):
            return dict(kind="文件夹", path=path, canClean=True, selected=True)
        paths = [r"C:\App\child", r"C:\App2", r"D:\App\child", r"C:\App", "c:/app/.", r"C:\App\child\more"]
        rows = [row(path) for path in paths] + [dict(row(r"C:\Other"), canClean=False)]
        self.assertEqual([r["path"] for r in selected_roots(rows)], paths[1:4])
        self.assertEqual([r["path"] for r in remaining_rows(rows, [r"c:\app"])], paths[1:3]+[r"C:\Other"])
        self.backend._residuals = [dict(rows[0], bytes=17), dict(rows[3], bytes=17)]
        self.assertEqual((self.backend.cleanCount, self.backend.cleanSize), (1, "17 B"))
        self.backend._residuals[1]["bytes"] = 2048
        self.assertEqual(self.backend.cleanSize, "2.0 KB")

    def test_nested_receipts_are_scoped_to_each_group_and_export_hides_paths(self):
        backend = self.backend
        parent = dict(kind="文件夹", path=r"C:\Example", bytes=1048576, stamp="A"*64, canClean=True)
        child = dict(parent, path=r"C:\Example\Child", stamp="B"*64)
        sibling = dict(parent, path=r"C:\Example-private", stamp="C"*64)
        other = dict(parent, path=r"D:\Example", stamp="D"*64)
        primary, linked = self.open_nested_review([child, parent, sibling], [dict(child, canClean=False), other])
        batch = backend.batchResiduals
        self.assertEqual([row["path"] for row in batch.shared], [parent["path"]])
        self.assertEqual(len(batch.shared[0]["owners"]), 2)
        self.assertTrue(batch.shared[0]["owners"][1]["entries"][0]["nested"])
        for index in (0, 1):
            backend.toggleResidual(index, True)
        self.assertEqual((backend.cleanCount, backend.cleanSize, batch.groups[0]["selection"]), (1, "1.0 MB", 1))
        self.assertTrue(backend.residuals[0]["included"] and batch.rows[0]["included"])
        backend.toggleResidual(1, False)
        self.assertNotIn("included", backend.residuals[0])
        self.assertTrue(backend.residuals[0]["selected"])
        backend.toggleResidual(1, True)
        backend.toggleResidual(2, True)
        prompts = []
        backend.confirmation.connect(lambda title, message: prompts.append(message))
        backend.recycle()
        self.assertIn("2 个目录 · 约 2.0 MB", prompts[0])
        self.assertIn("Fixture two · 随父目录处理 · " + child["path"], prompts[0])
        self.assertEqual(prompts[0].count(child["path"]), 1)
        self.assertNotIn(other["path"], prompts[0])
        backend.cancel()
        self.assertEqual(len(backend._journal.list_entries()[0]), 2)
        backend.recycle()
        backend.acceptWithBackup()
        job = backend._jobs[0]
        self.assertEqual(job.payload["paths"], [parent["path"], sibling["path"]])
        self.assertEqual(job.payload["stamps"], {r["path"]: r["stamp"] for r in (parent, sibling)})
        self.assertEqual(job.payload["nestedStamps"], {child["path"]: child["stamp"]})
        self.assertNotIn("reviewScope", job.payload)
        backend._history_app = self.apps[1]
        backend._load_history()
        self.assertEqual(backend.history[0]["state"], "待核对")
        self.complete("recycle", dict(items=[dict(path=parent["path"].lower(), recycledPath="bin-receipt")],
                                       backups=[dict(path=parent["path"], backupId="a"*32),
                                                dict(path=sibling["path"], backupId="b"*32)],
                                       error="locked " + sibling["path"]))
        backend._load_history()
        self.assertEqual(len(backend._history), 3, "one physical receipt")
        self.assertEqual((backend._history[0]["group"], backend._history[0]["state"]), (primary, "部分完成"))
        row = backend.history[0]
        self.assertEqual((row["id"], row["group"], row["state"]), (job.record["id"], linked, "完成"))
        self.assertEqual(row["requested"], [parent["path"]])
        self.assertEqual(len(row["items"]), 2)
        self.assertEqual(row["reviewScope"][0]["links"][0]["path"], child["path"])
        self.assertNotIn(sibling["path"], str(row.values()).replace("\\\\", "\\"))
        self.assertEqual([r["path"] for r in batch.rows], [sibling["path"]])
        batch.select("two")
        self.assertEqual([r["path"] for r in batch.rows], [other["path"]])
        backend.selectHistory(linked)
        self.assertTrue(backend.hasRelatedRecovery)
        with patch.object(backend, "_choose_html") as save:
            backend.exportHistory(False)
            detail = save.call_args.args[3][-1][-1]
            self.assertIn("1 个目录 · 约 1.0 MB", detail)
            self.assertNotIn("C:", detail)
            self.assertNotIn("bin-receipt", detail)
            backend.exportHistory(True)
            full = save.call_args.args[3][-1][-1]
            self.assertIn(child["path"], full)
            self.assertIn("bin-receipt", full)
            self.assertNotIn(sibling["path"], full)
        backend.clearHistoryApp()
        backend.setRecoveryGroup(linked)
        backend.selectHistory(row["id"])
        backend._recovery_statuses = dict(record=row["id"], states=["present", "present"])
        backend.openRecoveryItem(1)
        self.assertEqual(backend._pending[1]["path"], parent["path"])
        self.assertEqual(backend._pending[1]["backupId"], "a"*32)
        backend.cancel()
        backend.setRecoveryGroup("")
        self.assertEqual(len(backend.history), 3)

    def test_child_only_recycle_keeps_parent_and_clears_stale_selection(self):
        parent = dict(kind="文件夹", path=r"C:\Example", bytes=1048576, stamp="A"*64, canClean=True)
        child = dict(parent, path=r"C:\Example\Part", stamp="B"*64)
        primary, linked = self.open_nested_review([child], [parent])
        backend = self.backend
        batch = backend.batchResiduals
        batch.select("two")
        batch.toggle(0, True)
        backend.toggleResidual(0, True)
        backend.recycle()
        self.assertEqual(backend._pending[1]["paths"], [child["path"]])
        self.assertEqual(backend._pending[1]["reviewScope"][0]["links"][0]["relation"], "仅处理其中的子目录")
        backend.accept()
        self.complete("recycle", dict(items=[dict(path=child["path"], recycledPath="bin")], error="", message="已移入回收站。"))
        self.complete("cleanup", dict(items=[]))
        self.assertEqual(batch.rows[0]["path"], parent["path"])
        self.assertFalse(batch.rows[0]["canClean"] or batch.rows[0]["selected"] or batch.rows[0]["stamp"])
        self.assertEqual(batch.rows[0]["size"], "—")
        self.assertEqual(batch.groups[1]["state"], "需重新扫描")
        backend._load_history()
        backend.setRecoveryGroup(linked)
        self.assertEqual(backend.history[0]["requested"], [child["path"]])
        self.assertEqual(backend.history[0]["items"][0]["path"], child["path"])
        self.assertNotEqual(primary, linked)

    def test_partial_recycle_removes_shared_receipts_and_keeps_history_group(self):
        group = self.finish_successful_queue()
        backend = self.backend
        batch = backend.batchResiduals
        backend.openBatchResiduals()
        batch.scan()
        shared = dict(kind="文件夹", path=r"C:\Fixture", evidence="安装登记", bytes=9, stamp="A"*64, canClean=True)
        child = dict(kind="文件", path=r"C:\Fixture\data.txt", canClean=False)
        locked = dict(shared, path=r"C:\Fixture-locked", stamp="B"*64)
        rows = [shared, child, locked]
        self.complete(BATCH_RESIDUAL_ACTION, dict(cancelled=False, total=2, reports=[
            dict(target=target, data=dict(items=rows), error="") for target in self.queue.residual_targets()]))
        batch.openReview()
        self.complete("cleanup", {"items": [dict(row) for row in rows]})
        backend.toggleResidual(0, True)
        backend.toggleResidual(2, True)
        confirms = []
        backend.confirmation.connect(lambda _title, message: confirms.append(message))
        backend.recycle()
        self.assertIn("共享路径", confirms[0])
        backend.accept()
        self.assertEqual(backend._jobs[0].payload["stamps"], {shared["path"]: "A"*64, locked["path"]: "B"*64})
        self.complete("recycle", dict(items=[dict(path=shared["path"].lower(), recycledPath="receipt")],
                                      error="仍占用：" + locked["path"]))
        self.assertEqual([row["path"] for row in backend.residuals], [locked["path"]])
        self.assertFalse(backend.residuals[0]["selected"] or batch.rows[0]["selected"])
        self.assertEqual([row["path"] for row in batch.shared], [locked["path"]])
        batch.select("two")
        self.assertEqual([row["path"] for row in batch.rows], [locked["path"]])
        record = next(item for item in backend._journal.list_entries()[0] if item["action"] == "recycle")
        self.assertEqual((record["group"], record["state"]), (group, "部分完成"))

    def check_report(self):
        return dict(items=[dict(id=app["id"],revision="121",state=state,declaration=declaration)
                           for app,state,declaration in zip(self.apps,("found","missing"),("declared","none"))],
                    incomplete=False,scan=dict(cancelled=False))

    def test_queue_assessment_is_read_only_and_does_not_enter_history_or_persist(self):
        self.prepare()
        before=self.queue._path.read_bytes()
        self.queue.inspect()
        job=self.backend._jobs[0]
        self.assertEqual(job.action,"queue-assess")
        self.assertEqual(job.payload["targets"],self.queue._waiting_apps())
        self.assertEqual(job.payload["expectedAccount"],self.backend._session.process)
        self.complete(job.action,self.check_report())
        self.assertEqual((self.queue.options["checked"],self.queue.options["attention"]),(2,1))
        self.assertIn("静默",self.queue.rows[0]["check"]["hint"])
        self.assertEqual(self.queue._path.read_bytes(),before)
        self.assertFalse(self.backend._journal.list_entries()[0])
        self.queue.remove("two")
        self.assertEqual(self.queue.options["checked"],0)

    def test_queue_check_rejects_mixed_rows_extra_data_and_stale_replies(self):
        self.prepare()
        for mutate in (lambda rows:rows.reverse(),lambda rows:rows.pop(),
                       lambda rows:rows[1].update(revision="22"),lambda rows:rows[0].update(command="hidden"),
                       lambda rows:rows[0].update(declaration="mystery"),lambda rows:rows[0].update(state="unknown")):
            report=self.check_report()
            mutate(report["items"])
            self.queue.inspect()
            self.complete("queue-assess",report)
            self.assertEqual(self.queue.options["checked"],0)
            self.assertTrue(self.queue.options["message"])
        self.queue.inspect()
        self.backend.navigate(0)
        self.backend.openUninstallQueue()
        self.complete("queue-assess",self.check_report())
        self.assertEqual(self.queue.options["checked"],0)
        self.assertFalse(self.backend._jobs or self.queue.running)
        self.assertFalse(self.backend._submit("queue-assess",targets=[self.queue._waiting_apps()[0]]))

    def test_queue_assessment_stop_partial_and_failure_do_not_reuse_an_earlier_result(self):
        self.prepare()
        for mode in ("stop","partial","failure","account"):
            self.queue.inspect()
            self.complete("queue-assess",self.check_report())
            self.assertEqual(self.queue.options["checked"],2)
            if mode=="account":
                with patch("qt_app.desktop_account.require_account",side_effect=PermissionError("blocked")):
                    self.queue.inspect()
            else:
                self.queue.inspect()
                report=self.check_report()
                if mode=="stop": self.backend.cancelScan()
                if mode=="partial": report["incomplete"]=True
                self.complete("queue-assess",report,"failed" if mode=="failure" else "")
            self.assertEqual(self.queue.options["checked"],0)
            self.assertTrue(self.queue.options["message"])
            self.assertFalse(self.backend._jobs)
        self.assertEqual(self.queue.pendingCount,2)

    def start_with_options(self,single=True,review=True):
        self.prepare()
        self.queue.choose("single",single)
        self.queue.choose("review",review)
        self.queue.requestStart()
        self.assertEqual(self.backend._pending[1]["options"],(single,review))
        self.assertEqual(self.backend.confirmAcceptText,"运行下一项" if single else "运行队列")
        self.assertEqual(len(self.backend._pending[1]["items"]),1 if single else 2)
        self.queue.choose("single",not single)
        self.assertEqual(self.queue.options["single"],single)
        self.backend.accept()
        self.complete("inventory",dict(apps=self.apps,warnings=[]))
        self.assertEqual(self.backend._jobs[0].payload["app"]["command"],self.apps[0]["command"])
        self.assertEqual(self.backend._jobs[0].action,"uninstall")
        self.assertNotIn("options",self.backend._jobs[0].payload)

    def test_queue_one_per_confirmation_stops_and_opens_review_without_scanning(self):
        self.start_with_options()
        self.complete("uninstall",dict(exitCode=0,recordPresent=False,canReview=True))
        self.complete("inventory",dict(apps=self.apps[1:],warnings=[]))
        self.assertTrue(self.backend.batchResidualPage)
        self.assertEqual((self.queue.pendingCount,self.queue.reviewableCount),(1,1))
        self.assertFalse(self.queue.running or self.backend._jobs)
        self.backend.openUninstallQueue()
        self.queue.requestStart()
        self.assertEqual([a["id"] for a in self.backend._pending[1]["items"]],["two"])
        self.backend.cancel()
        self.assertFalse(self.backend._jobs)
        self.assertNotIn("options",self.queue._path.read_text(encoding="utf-8"))

    def test_queue_review_after_only_activates_on_final_verified_success(self):
        self.start_with_options(single=False)
        self.complete("uninstall",dict(exitCode=0,recordPresent=False,canReview=True))
        self.complete("inventory",dict(apps=self.apps[1:],warnings=[]))
        self.assertFalse(self.backend.batchResidualPage)
        self.complete("uninstall",dict(exitCode=0,recordPresent=False,canReview=True))
        self.complete("inventory",dict(apps=[],warnings=[]))
        self.assertTrue(self.backend.batchResidualPage)
        self.assertFalse(self.queue.running or self.backend._jobs)

    def test_queue_single_without_review_leaves_remaining_items_waiting(self):
        self.start_with_options(review=False)
        self.complete("uninstall",dict(exitCode=0,recordPresent=False,canReview=True))
        self.complete("inventory",dict(apps=self.apps[1:],warnings=[]))
        self.assertEqual(self.queue.pendingCount,1)
        self.assertFalse(self.queue.running or self.backend.batchResidualPage or self.backend._jobs)

    def test_queue_success_does_not_change_page_after_user_has_left(self):
        self.start_with_options()
        self.backend.navigate(3)
        self.complete("uninstall",dict(exitCode=0,recordPresent=False,canReview=True))
        self.complete("inventory",dict(apps=self.apps[1:],warnings=[]))
        self.assertEqual(self.backend._page,3)
        self.assertFalse(self.queue.running or self.backend._jobs)

    def test_queue_respects_manual_pause_on_final_refresh_even_with_review_enabled(self):
        self.start_with_options()
        self.complete("uninstall",dict(exitCode=0,recordPresent=False,canReview=True))
        self.queue.pause()
        self.complete("inventory",dict(apps=self.apps[1:],warnings=[]))
        self.assertFalse(self.backend.batchResidualPage or self.backend._jobs)
        self.assertEqual(self.queue.pendingCount,1)

    def test_queue_reappearing_registration_prevents_auto_review(self):
        self.start_with_options()
        self.complete("uninstall",dict(exitCode=0,recordPresent=False,canReview=True))
        self.complete("inventory",dict(apps=self.apps,warnings=[]))
        self.assertFalse(self.backend.batchResidualPage or self.backend._jobs)
        self.assertIn("原登记",self.queue.feedback)

    def test_queue_interrupted_result_never_advances_to_review_or_the_next_app(self):
        self.start_with_options()
        self.complete("uninstall",dict(exitCode=3010,recordPresent=False,canReview=False))
        self.complete("inventory",dict(apps=self.apps[1:],warnings=[]))
        self.assertFalse(self.backend.batchResidualPage or self.backend._jobs)
        self.assertEqual([row["state"] for row in self.queue.rows],["待重启","排队中"])

    def test_declining_does_not_start_and_reboot_pauses_remaining(self):
        self.prepare()
        self.queue.requestStart()
        self.backend.cancel()
        self.assertEqual(self.backend._jobs, [])
        self.assertEqual(self.queue.pendingCount, 2)
        self.queue.requestStart()
        self.backend.accept()
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.complete("uninstall", dict(exitCode=3010, recordPresent=True, canReview=False))
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.assertFalse(self.queue.running)
        self.assertEqual([row["state"] for row in self.queue.rows], ["待重启", "排队中"])
        self.assertEqual(self.backend._jobs, [])
        self.queue.requestStart()
        self.backend.accept()
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.assertEqual(self.backend._jobs[0].payload["app"]["id"], "two")

    def test_localized_resume_keeps_original_pending_app_and_command(self):
        from ui_strings import translate
        self.apps[1].update(name="设置 · 共享路径", command=r'"C:\设置\卸载中.exe" /test')
        self.launch_first()
        self.complete("uninstall", dict(exitCode=3010, recordPresent=True, canReview=False))
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        saved = self.queue._path.read_bytes()
        prompts = []
        self.backend.confirmation.connect(lambda title, message: prompts.append((title, message)))
        for language, warning in (("en-US", "restart"), ("ja-JP", "再起動待ち")):
            self.backend.ui_text = lambda value: translate(value, language)
            self.queue.requestStart()
            self.assertIn(warning, prompts[-1][1])
            self.assertIn(self.apps[1]["name"], prompts[-1][1])
            self.assertTrue(prompts[-1][1].endswith(self.apps[1]["command"]))
            self.assertEqual(self.backend._pending[1]["items"], [self.queue._snapshot(self.apps[1])])
            self.backend.cancel()
            self.assertEqual(self.queue._path.read_bytes(), saved)
            self.assertEqual(self.backend._jobs, [])

    def test_manual_pause_keeps_remaining_items_waiting(self):
        self.launch_first()
        self.queue.pause()
        self.assertTrue(self.queue.pauseRequested)
        self.complete("uninstall", dict(exitCode=0, recordPresent=False, canReview=True))
        self.complete("inventory", {"apps": [self.apps[1]], "warnings": []})
        self.assertEqual([row["state"] for row in self.queue.rows], ["待审阅残留", "排队中"])
        self.assertFalse(self.queue.running)
        self.assertEqual(self.backend._jobs, [])

    def test_changed_registration_is_never_launched(self):
        self.prepare()
        self.queue.requestStart()
        self.backend.accept()
        changed = [dict(self.apps[0], registryRevision="122"), self.apps[1]]
        self.complete("inventory", {"apps": changed, "warnings": []})
        self.assertEqual([row["state"] for row in self.queue.rows], ["登记已变化", "排队中"])
        self.assertFalse(self.queue.running)
        self.assertEqual(self.backend._journal.list_entries()[0], [])

    def test_queue_rejects_in_place_change_and_ambiguous_or_partial_refresh(self):
        self.prepare()
        self.queue.requestStart()
        self.queue._rows[0]["app"]["command"] = "different.exe"
        self.backend.accept()
        self.assertFalse(self.queue.running)
        self.assertEqual(self.backend._jobs, [])
        self.queue._rows[0]["app"]["command"] = self.apps[0]["command"]
        for warnings in (None, ["incomplete"]):
            self.queue.requestStart()
            self.backend.accept()
            self.complete("inventory", {"apps": self.apps, "warnings": warnings} if warnings else {"apps": self.apps})
            self.assertFalse(self.queue.running)
            self.assertEqual(self.queue.pendingCount, 2)
        self.queue.requestStart()
        self.backend.accept()
        self.complete("inventory", {"apps": self.apps + [dict(self.apps[0], id="ONE")], "warnings": []})
        self.assertFalse(self.queue.running)
        self.assertEqual(self.queue.rows[0]["state"], "登记已变化")
        self.assertEqual(self.backend._jobs, [])
        self.assertEqual(self.backend._journal.list_entries()[0], [])

    def test_msi_receipt_survives_reopening_only_for_its_own_queue_group(self):
        self.launch_first()
        self.complete("uninstall", dict(exitCode=0, recordPresent=False, canReview=True, msiRemoved=True,
                                        previousPaths=[r"C:\Fixture"], msiProduct=MsiFlowTests.product,
                                        msiReceipt="fixture-receipt"))
        self.complete("inventory", {"apps": [self.apps[1]], "warnings": []})
        self.complete("uninstall", dict(exitCode=0, recordPresent=False, canReview=True))
        self.complete("inventory", {"apps": [], "warnings": []})
        self.queue._lock.unlock()
        reopened = Backend()
        reopened._journal = self.backend._journal
        queue = reopened.uninstallQueue
        self.assertTrue(queue.open())
        try:
            first, second = queue.residual_targets()
            self.assertEqual(first["app"]["msiProduct"], MsiFlowTests.product)
            self.assertEqual(first["app"]["msiReceipt"], "fixture-receipt")
            self.assertNotIn("msiReceipt", second["app"])
            queue.review("one")
            self.assertEqual(reopened._scan_job.payload["app"], first["app"])
        finally:
            queue._lock.unlock()

    def test_queue_save_failure_after_dispatch_is_immediately_unconfirmed_even_after_reopen(self):
        group = self.launch_first()
        with patch("uninstall_queue.write_atomic", side_effect=OSError("disk full")) as save:
            self.complete("uninstall", dict(exitCode=0, canReview=True, previousPaths=["unused"]))
            save.assert_called_once()
        self.assertFalse(self.queue.running or self.backend.busy or self.backend._jobs)
        self.assertEqual([row["state"] for row in self.queue.rows], ["待核对", "排队中"])
        self.assertIn("disk full", self.queue.feedback)
        self.assertEqual(self.queue.reviewableCount, 0)
        self.assertEqual(self.backend._journal.list_entries()[0][0]["id"], group)
        self.assertEqual(json.loads(self.queue._path.read_text(encoding="utf-8"))[0]["state"], "卸载中")
        self.queue._lock.unlock()
        resumed = Backend()
        resumed._journal = self.backend._journal
        queue = resumed.uninstallQueue
        self.assertTrue(queue.open())
        try:
            self.assertEqual([row["state"] for row in queue.rows], ["待核对", "排队中"])
            self.assertTrue(queue.needsCheck and queue.feedback)
            self.assertFalse(resumed._jobs)
            queue.requestStart()
            self.assertEqual([app["id"] for app in resumed._pending[1]["items"]], ["two"])
            resumed.accept()
            resumed._completed("inventory", {"apps": self.apps, "warnings": []}, "")
            self.assertEqual([job.payload["app"]["id"] for job in resumed._jobs], ["two"])
        finally:
            queue._lock.unlock()

    def test_write_failure_before_dispatch_does_not_claim_an_uninstall(self):
        self.prepare()
        self.queue.requestStart()
        self.backend.accept()
        with patch("uninstall_queue.write_atomic", side_effect=OSError("disk full")):
            self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.assertFalse(self.queue.running or self.backend._jobs)
        self.assertEqual(self.queue.pendingCount, 2)
        self.assertFalse(self.queue.needsCheck)
        self.assertEqual(self.backend._journal.list_entries()[0], [])

    def test_both_history_start_and_queue_fallback_write_fail_without_launch(self):
        self.prepare()
        self.queue.requestStart()
        self.backend.accept()
        from uninstall_queue import write_atomic
        def save(path, payload):
            if b"operationId" in payload or json.loads(payload)[0]["state"] != "卸载中":
                raise OSError("second write failed")
            write_atomic(path, payload)
        with patch("uninstall_queue.write_atomic", side_effect=save), patch.object(
                self.backend._journal, "start", side_effect=OSError("cannot save history")):
            self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.assertFalse(self.queue.running or self.backend._jobs)
        self.assertEqual([row["state"] for row in self.queue.rows], ["待核对", "排队中"])
        self.assertEqual(self.backend._journal.list_entries()[0], [])

    def test_history_result_write_failure_pauses_and_cannot_repeat(self):
        self.launch_first()
        with patch.object(self.backend._journal, "_save", side_effect=OSError("disk full")):
            self.complete("uninstall", dict(exitCode=0, canReview=True))
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.assertTrue(self.queue.needsCheck)
        self.assertIn("disk full", self.queue.rows[0]["message"])
        self.assertEqual(self.backend._journal.list_entries()[0][0]["state"], "待核对")
        self.assertFalse(self.queue.running or self.backend._jobs)

    def test_session_end_during_inventory_prevents_dispatch(self):
        self.prepare()
        self.queue.requestStart()
        self.backend.accept()
        self.backend.sessionEnding()
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.assertFalse(self.queue.running or self.backend._jobs)
        self.assertEqual(self.queue.pendingCount, 2)

    def test_close_during_queue_pauses_after_receipt_and_stale_signal_cannot_advance_it(self):
        self.launch_first()
        first = self.backend._jobs[0]
        self.assertFalse(self.backend.requestClose())
        self.assertTrue(self.queue.pauseRequested)
        first.signals.done.emit("uninstall", dict(exitCode=0, canReview=True), "")
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.assertFalse(self.queue.running or self.backend._jobs)
        self.assertTrue(self.backend.requestClose())
        self.queue.requestStart()
        self.backend.accept()
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        second = self.backend._jobs[0]
        first.signals.done.emit("uninstall", dict(exitCode=0, canReview=True), "")
        self.assertEqual(self.backend._jobs, [second])
        self.backend.sessionEnding()
        second.signals.done.emit("uninstall", dict(exitCode=1602, canReview=False), "")
        self.complete("inventory", {"apps": self.apps, "warnings": []})
        self.assertEqual([row["state"] for row in self.queue.rows], ["待审阅残留", "已取消"])
        self.assertFalse(self.queue.running or self.backend._jobs)

    def test_reopened_queue_does_not_repeat_an_interrupted_operation(self):
        self.launch_first()
        reopened = Backend()
        reopened._journal = self.backend._journal
        self.assertFalse(reopened.uninstallQueue.open(), "Only one instance can edit or run the queue")
        self.queue._lock.unlock()
        self.assertTrue(reopened.uninstallQueue.open())
        try:
            self.assertEqual([row["state"] for row in reopened.uninstallQueue.rows], ["待核对", "排队中"])
            self.assertEqual(reopened._jobs, [])
            self.assertFalse(reopened.uninstallQueue.running)
        finally:
            reopened.uninstallQueue._lock.unlock()


class CacheCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.backend = Backend()
        self.backend.setSpaceSection(1)
        self.rules = dict(section="apps",version="2026.12.27.1",rules=self.backend.cacheRuleSelection)
        self.row = dict(rule="browser", app="Edge", path=r"C:\Example\Cache", measured=True,
                        bytes=0, size="0.0 KB", canClean=True, selected=False, stamp="A"*64)
        self.gap = dict(rule="browser", app="Edge", path=r"C:\Example", reason="浏览器配置档上限",
                        limit=32, canBrowse=True)

    def test_missing_or_mismatched_rules_leave_measurements_read_only(self):
        b = self.backend
        for rules in (None, dict(self.rules, section="system"),dict(self.rules,version="2025.02.29.1"),
                      dict(self.rules,rules=["browser"]),dict(self.rules,rules=["invalid"])):
            with self.subTest(rules=rules):
                b._completed("cache-scan", dict(items=[dict(self.row, selected=True)],ruleSet=rules), "")
                self.assertEqual(b.cacheRuleVersion, "")
                self.assertIn("重新扫描", b.cacheInterruption)
                self.assertTrue(b.cacheRuleStats["total"]["partial"])
                self.assertEqual(b.cacheRuleStats["total"]["eligible"], "—")
                self.assertTrue(b.caches[0]["measured"])
                b.toggleCache(0, True)
                b.recycleCaches()
                self.assertFalse(b.caches[0]["selected"] or b.caches[0]["canClean"] or b._pending)

    def test_cache_rule_version_is_verified_again_after_confirmation(self):
        b = self.backend
        prompts = []
        b.confirmation.connect(lambda title, body: prompts.append(body))
        for change in ("version", "custom", "selection", "none"):
            with self.subTest(change=change), patch.object(b,"_submit") as submit:
                b._completed("cache-scan", dict(items=[dict(self.row)], ruleSet=self.rules), "")
                b.toggleCache(0, True)
                b.recycleCaches()
                self.assertIn("2026.12.27.1", prompts[-1])
                self.assertIn("浏览器缓存", prompts[-1])
                b.setCacheRule("browser", False)
                b.setSpaceSection(2)
                self.assertEqual(b.spaceSection, 1)
                self.assertIn("browser", b.cacheRuleSelection)
                if change == "version":
                    b._cache_applied["version"] = "2026.12.27.2"
                elif change == "custom":
                    b._cache_roots["apps"] = r"C:\new"
                elif change == "selection":
                    b._caches[0]["selected"] = False
                b.accept()
                if change == "none":
                    submit.assert_called_once_with("cache-recycle", section="apps", custom=r"C:\new",
                        paths=[self.row["path"]], stamps={self.row["path"]:self.row["stamp"]},
                        rules=self.rules["rules"],ruleVersion=self.rules["version"])
                else:
                    submit.assert_not_called()
                    self.assertFalse(b.caches or b.cacheRuleVersion)

    def test_zero_unmeasured_gap_empty_and_eligible_are_distinct(self):
        b = self.backend
        b._completed("cache-scan", dict(items=[self.row, dict(self.row, rule="social", measured=False),
            dict(self.row, rule="ai", bytes=9, canClean=False), dict(self.row, rule="ai", bytes=17)],
            coverage=[self.gap],ruleSet=self.rules), "")
        stats = b.cacheRuleStats
        self.assertEqual(stats["browser"]["measured"], "0.0 B")
        self.assertTrue(stats["browser"]["partial"])
        self.assertEqual(stats["editors"]["count"], 0)
        self.assertFalse(stats["editors"]["partial"])
        self.assertEqual(stats["social"]["measured"], "—")
        self.assertEqual(stats["social"]["eligible"], "—")
        self.assertEqual(stats["total"], dict(count=4, measured="26.0 B", eligible="17.0 B",
                                               partial=True, unmeasured=1))
        self.assertEqual(len(b.cacheCoverage), 2)
        b.toggleCache(3, True)
        self.assertEqual(b.cacheCount, 0)
        b.toggleCache(0, True)
        self.assertEqual(b.cacheCount, 1)
        b.setCacheRule("social", False)
        self.assertEqual((b.cacheCount, b.cacheCoverage, b.cacheRuleStats), (0, [], {}))

    def test_cancel_preserves_measurement_and_disables_actions_even_on_empty_rules(self):
        b = self.backend
        b._completed("cache-scan", dict(items=[self.row], coverage=[self.gap],
                     scan=dict(cancelled=True, stage="读取", reason="已取消")), "")
        self.assertIn("已取消", b.cacheInterruption)
        self.assertTrue(all(item["partial"] and item["eligible"]=="—" for item in b.cacheRuleStats.values()))
        self.assertEqual(b.cacheRuleStats["ai"]["measured"], "—")
        self.assertFalse(b.caches[0]["canClean"])
        b._completed("cache-scan", dict(items=[],ruleSet=self.rules), "")
        self.assertFalse(b.cacheCoverage or b.cacheInterruption or b.cacheRuleStats["total"]["partial"])

    def test_drill_down_uses_only_reported_limited_folder_and_clears_old_scope(self):
        b = self.backend
        b.setSpaceSection(3)
        gap = dict(self.gap, rule="models", reason="匹配文件上限", limit=1500)
        b._completed("cache-scan", dict(items=[],coverage=[gap,dict(gap,limit=0,canBrowse=False)],
                     ruleSet=dict(self.rules,section="models",rules=[])), "")
        self.assertTrue(b.cacheRuleStats["total"]["partial"])
        with patch.object(b.space, "scan") as scan:
            for invalid in (-1, 1, 2):
                b.inspectCacheCoverage(invalid)
            scan.assert_not_called()
            b.inspectCacheCoverage(0)
            scan.assert_called_once_with(gap["path"])
            self.assertEqual(b.spaceSection, 0)
            self.assertFalse(b.cacheCoverage or b.cacheRuleStats)


class ScanLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.pool = self.enterContext(patch("qt_app.QThreadPool"))
        self.backend = b = Backend()
        b._all = [desktop_entry("fixture", "Fixture")]
        b._set_cleanup_target(b._all[0])
        b.navigate(1)
        b._completed("cleanup", self.reply(), "")
        b.toggleResidual(0, True)
        b.toggleResidual(1, True)
        self.assertEqual(b.cleanCount, 2)
        self.assertTrue(b.registryBackupCount and b.canRegistry and b.canHideListing)

    def reply(self, **extra):
        rows = [dict(kind="文件夹", path="C:\\Example" + name, bytes=10, stamp="A"*64,
                     canClean=True, selected=True) for name in ("One", "Two")]
        rows.append(dict(kind="注册表", path=r"HKCU\Example", canClean=True, registryBackup={"id": "test"}))
        return dict(items=rows, registryAnchor={"id": "test"}, **extra)

    def assert_locked(self):
        b = self.backend
        self.assertFalse(b.cleanCount or b.canRegistry or b.canHideListing or b.registryBackupCount)
        self.assertFalse(any(row.get("stamp") or row.get("registryBackup") for row in b.residuals))
        b.toggleResidual(0, True)
        b.recycle()
        b.removeRegistry()
        b.backupRegistryGroup()
        b.hideCleanupListing()
        self.assertIsNone(b._pending)

    def test_advanced_evidence_has_no_clean_or_backup_controls_and_returns_to_same_ticks(self):
        b = self.backend
        b.inspectEvidence()
        self.assertTrue(b.advancedPage and b.scanActive)
        row = dict(source="HKCU", target="File", command="secret")
        b._scan_job.signals.done.emit("advanced-evidence", dict(items=[row],origin="history",gaps=["parameters"]), "")
        self.assertEqual(b.advancedReport["origin"],"history")
        b.toggleResidual(0,False)
        b.recycle()
        b.removeRegistry()
        b.backupRegistryGroup()
        b.hideCleanupListing()
        self.assertIsNone(b._pending)
        with patch("qt_app.QGuiApplication.clipboard") as clipboard:
            b.copyEvidence(0,"command")
            b.copyEvidence(-1,"source")
            clipboard.assert_not_called()
            b.copyEvidence(0,"source")
            clipboard.return_value.setText.assert_called_once_with("HKCU")
            b.closeEvidence()
            b.copyEvidence(0,"target")
            clipboard.return_value.setText.assert_called_once_with("HKCU")
        self.assertEqual(b.cleanCount,2)
        self.assertFalse(b.advancedPage or b.advancedReport)
        self.assertTrue(b.canRegistry)

    def test_advanced_partial_retry_changed_registration_and_stale_job(self):
        b = self.backend
        b.inspectEvidence()
        job = b._scan_job
        b.cancelScan()
        job.signals.done.emit("advanced-evidence",dict(items=[{"source":"partial"}]),"")
        self.assertEqual(b.advancedReport["stopped"],"已取消")
        self.assertEqual(b.cleanCount,2)
        b.refresh()
        job.signals.done.emit("advanced-evidence",dict(items=[{"source":"old"}]),"")
        self.assertFalse(b.advancedReport)
        b.cancelScan()
        b._scan_job.signals.done.emit("advanced-evidence",dict(items=[],origin="unknown",gaps=["changed"]),"")
        self.assertFalse(b.canInspectEvidence)
        self.assert_locked()
        b.refresh()
        self.assertFalse(b.advancedPage)
        b._scan_job.signals.done.emit("cleanup",self.reply(),"")
        self.assertTrue(b.canInspectEvidence)
        b.inspectEvidence()
        b._set_cleanup_target(desktop_entry("new","New"))
        b._scan_job.signals.done.emit("advanced-evidence",dict(items=[{"source":"old"}]),"")
        self.assertFalse(b.advancedReport or b.advancedPage or b.scanActive)

    def test_advanced_requires_a_verified_scope_and_must_not_displace_confirmation(self):
        b = self.backend
        b.recycle()
        self.assertTrue(b._pending)
        b.inspectEvidence()
        self.assertFalse(b.scanActive)
        b._set_cleanup_target({"manualPath":r"C:\Example"})
        b._completed("cleanup",self.reply(),"")
        b.inspectEvidence()
        self.assertFalse(b.scanActive or b.canInspectEvidence)
        b._set_cleanup_target({"manualPath":r"C:\Example","historyId":"verified"})
        b._completed("cleanup",self.reply(),"")
        b.inspectEvidence()
        b._scan_job.signals.done.emit("advanced-evidence",None,"failed")
        self.assertEqual(b.advancedReport["gaps"],["failed"])
        b.refresh()
        b._scan_job.signals.done.emit("advanced-evidence",dict(items=[],scan=dict(cancelled=True,reason="已达扫描时间上限")),"")
        self.assertEqual(b.advancedReport["stopped"],"已达扫描时间上限")

    def test_failed_refresh_freezes_on_start_and_retry_requires_new_ticks(self):
        b = self.backend
        b.refresh()
        self.assert_locked()
        b._scan_job.signals.done.emit("cleanup", None, "failed")
        self.assertEqual(len(b.residuals), 3)
        self.assertIn("上次结果仅供查看", b.cleanupSummary)
        self.assert_locked()
        b.refresh()
        b._scan_job.signals.done.emit("cleanup", self.reply(filePreviewPartial=True), "")
        self.assertIn("部分目录内容预览", b.cleanupSummary)
        self.assertFalse(b.cleanCount or b.cleanupNeedsRescan)
        b.toggleResidual(0, True)
        b.recycle()
        self.assertEqual(b._pending[1]["paths"], [r"C:\ExampleOne"])
        self.assertEqual(self.pool.globalInstance.return_value.start.call_count, 2)

    def test_stop_after_worker_queued_success_locks_actions_on_qt_delivery(self):
        b = self.backend
        pool = QThreadPool()
        self.pool.globalInstance.return_value = pool
        with patch("qt_app.invoke", return_value=self.reply(scan=dict(cancelled=False, stage="核验目录归属和内容"))):
            b.refresh()
            self.assertTrue(pool.waitForDone(4000))
            self.assertTrue(b.scanActive)
            b.cancelScan()
            self.app.processEvents()
        self.assertFalse(b.busy or b.scanActive)
        self.assertIn("已取消", b.cleanupSummary)
        self.assertIn("核验目录归属和内容", b.cleanupSummary)
        self.assert_locked()

    def test_old_signals_cannot_finish_a_new_job_or_restore_the_previous_target(self):
        b = self.backend
        b.refresh()
        previous = b._scan_job
        b._set_cleanup_target(desktop_entry("new", "New"))
        previous.signals.done.emit("cleanup", self.reply(), "")
        self.assertFalse(b.residuals or b.busy or b.scanActive)
        b.refresh()
        current = b._scan_job
        current.signals.progress.emit("current", 25)
        previous.signals.progress.emit("old", 7)
        previous.signals.done.emit("cleanup", None, "stale")
        self.assertIn("current", b.status)
        self.assertIs(b._scan_job, current)
        b._refresh_exclusion_results()
        current.signals.done.emit("cleanup", self.reply(), "")
        self.assertFalse(b.residuals or b.busy or b.scanActive)
        self.assert_locked()

    def test_pending_confirmation_blocks_refresh_and_cannot_follow_a_changed_target(self):
        b = self.backend
        b.recycle()
        self.assertIsNotNone(b._pending)
        b.refresh()
        b._set_cleanup_target(desktop_entry("new", "New"))
        b.accept()
        self.pool.globalInstance.return_value.start.assert_not_called()
        self.assertIsNone(b._pending)

    def test_incomplete_inventory_and_failed_account_check_revoke_actions(self):
        b = self.backend
        with patch("desktop_account.require_account", side_effect=PermissionError):
            b.refresh()
        self.assert_locked()
        self.assertFalse(b.scanActive)
        b.refresh()
        b._scan_job.signals.done.emit("cleanup", self.reply(inventoryComplete=False), "")
        self.assertIn("清单读取不完整", b.cleanupSummary)
        self.assert_locked()

    def test_late_stop_covers_cache_search_shell_and_driver_actions(self):
        b = self.backend
        for action in ("cache-scan", "keyword-search", "shell-review", "maintenance", "drivers"):
            with self.subTest(action=action):
                self.assertTrue(b._submit(action))
                b.cancelScan()
                row = dict(canClean=True, canReview=True, canExport=True, canRemove=True, selected=True,
                           searchReview="审阅目录", directory=r"C:\Example")
                b._scan_job.signals.done.emit(action, dict(items=[row]), "")
                self.assertFalse(any(row.get(key) for key in (
                    "canClean", "canReview", "canExport", "canRemove", "selected", "searchReview")))

    def test_rescue_recheck_and_incomplete_special_scan(self):
        b = self.backend
        b._begin_residual_review(b._all[0], fromRescue=True)
        b._scan_job.signals.done.emit("cleanup", None, "failed")
        b.refresh()
        self.assertTrue(b._scan_job.payload["fromRescue"])
        b._scan_job.signals.done.emit("cleanup", self.reply(), "")
        b.openMaintenance(6)
        b.scanMaintenance()
        b._scan_job.signals.done.emit("maintenance", dict(
            items=[dict(canRemove=True, canReview=False)], warnings=["unreadable"]), "")
        self.assertIn("部分记录未能读取", b.maintenanceMessage)
        self.assertEqual(b.maintenanceActionCount, 0)
        b.reviewMaintenanceRow(0)
        self.assertIsNone(b._pending)

    def test_cancel_does_not_discard_registry_backup_receipt(self):
        b = self.backend
        b.backupRegistryGroup()
        with patch.object(b._journal, "start", return_value={"id": "backup"}):
            b.accept()
        self.assertTrue(b.registryBackupActive)
        b.cancelScan()
        b._scan_job.signals.done.emit("backup-registry-group", dict(message="已停止，剩余 1 条未处理。", state="停止"), "")
        self.assertIn("剩余 1 条", b.status)
        self.assertFalse(b.scanActive or b.busy)


class DiagnosticReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA":str(self.work)}))
        self.backend = Backend()
        self.report = self.backend.diagnostics
        self.report.begin()
        self.addCleanup(self.report.close)

    def test_opt_in_only_and_late_results_cannot_resurrect_a_section(self):
        report = self.report
        with patch("diagnostic_report.QThreadPool") as pool:
            report.begin()
            self.assertTrue(report.ready)
            self.assertEqual(report.selected,["system","timing"])
            pool.globalInstance().start.assert_not_called()
            report.toggle("hardware")
            old = report._jobs["hardware"]
            self.assertTrue(report.loading)
            report.save()
            self.assertFalse(self.backend.picker.active)
            report.refresh()
            job = report._jobs["hardware"]
            self.assertTrue(old.stop.is_set())
            old.signal.done.emit("hardware",None)
            self.assertTrue(report.loading)
            job.signal.done.emit("hardware",dict(processors=[dict(vendor="Intel",cores=6,threads=12)],
                graphics=None,memory=[dict(size=32*2**30)]))
            self.assertTrue(report.ready)
            self.assertIn("32.00 GiB",report.preview)
            self.assertIn("无法读取",report.preview)
            report.toggle("hardware")
            self.assertNotIn("Intel",report.preview)
            report.toggle("storage")
            job = report._jobs["storage"]
            report.toggle("storage")
            self.assertTrue(job.stop.is_set())
            job.signal.done.emit("storage",dict(volumes=[],disks=[]))
            self.assertNotIn("物理磁盘",report.preview)
            report.toggle("history")
            job = report._jobs["history"]
            report.close()
            self.assertTrue(job.stop.is_set())
            job.signal.done.emit("history",dict(raw="private"))
            self.assertFalse(report.preview)
            self.assertFalse(report.ready)

    def test_real_history_worker_counts_only_whitelisted_states_no_paths_or_backups(self):
        journal = self.backend._journal
        journal.root.mkdir(exist_ok=True,parents=True)
        secret = r"C:\Users\Alice\Private"
        for idx,state in enumerate(["完成","待核对",secret]):
            row = dict(id=str(idx),group=secret,action="uninstall",label=secret,app=secret,
                       time="2026",message=secret,state=state,version=secret,source=secret,location=secret,
                       fileBatch="x",requested=[secret],items=[])
            (journal.root/f"{idx}.json").write_text(json.dumps(row),encoding="utf-8")
        (journal.root/"invalid.json").write_bytes(b"!")
        with patch.object(journal,"_discover_backups") as discovery:
            self.report.toggle("history")
            self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
            self.app.processEvents()
            discovery.assert_not_called()
        self.assertTrue(self.report.ready)
        text = self.report.preview
        self.assertNotIn("Private",text)
        self.assertIn("记录总数  ·  3",text)
        for label in ["完成","待核对","其他状态","无法读取的记录"]:
            self.assertIn(label+"  ·  1",text)
        self.report.save()
        target = self.work / "中文.txt"
        self.backend.picker.accept(str(target))
        self.assertEqual(target.read_text(encoding="utf-8-sig"),text)

    def test_close_cancels_optional_workers(self):
        with patch("diagnostic_report.QThreadPool"):
            self.report.toggle("storage")
            job = self.report._jobs["storage"]
            self.assertTrue(self.backend.requestClose())
            self.assertTrue(job.stop.is_set())
            self.assertFalse(self.report.preview)

    def test_account_preview_and_overwrite_are_bound_to_the_same_export(self):
        path = self.work / "report.txt"
        path.write_bytes(b"unchanged")
        report, picker = self.report,self.backend.picker
        for action in ("cancel","modify","account","failure","close"):
            report.begin()
            report.save()
            picker.accept(str(path))
            self.assertTrue(picker.overwriting)
            if action == "cancel":
                picker.cancel()
            elif action == "modify":
                report.toggle("timing")
                picker.accept(str(path))
                self.assertIn("已变化",report.notice)
            elif action == "account":
                with patch("desktop_account.require_account",side_effect=PermissionError):
                    picker.accept(str(path))
            elif action == "failure":
                with patch("diagnostic_report.write_atomic",side_effect=OSError("Secret")):
                    picker.accept(str(path))
                    self.assertNotIn("Secret",report.notice)
                    self.assertIn("保存失败",report.notice)
            else:
                report.close()
                picker.accept(str(path))
            self.assertFalse(picker.active)
            self.assertEqual(path.read_bytes(),b"unchanged")

    def test_provider_failure_and_untrusted_fields_are_not_in_preview(self):
        with patch.dict(os.environ,{"PROCESSOR_ARCHITECTURE":"private-name"}), \
                patch("diagnostic_report.QThreadPool") as pool, \
                patch("diagnostic_report.invoke",side_effect=RuntimeError(r"private-host C:\private")):
            self.backend._build = dict(self.backend._build,revision="private")
            r = self.report
            r.begin()
            r.toggle("storage")
            pool.globalInstance().start.call_args.args[0].run()
            self.assertIn("无法读取此项",r.preview)
            self.assertNotIn("private",r.preview)
            r.toggle("history")
            r._jobs["history"].signal.done.emit("history",{"private":1})
            self.assertNotIn("private",r.preview)
            for key in r.selected:
                r.toggle(key)
            self.assertFalse(r.ready)
            self.assertFalse(r.preview)


class WindowsToolsTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA":str(self.work)}))
        self.backend = Backend()
        self.tools = self.backend.windowsTools
        self.tools.reload()

    def test_stable_ids_and_order_survive_reload_and_invalid_moves(self):
        self.assertFalse(self.tools.path.exists())
        for n in [3, 0, 2]:
            self.tools.edit(n, 0)
        for n, step in [(-1,0), (500,0), (3,-1), (2,1), (1,1), (0,-3)]:
            self.tools.edit(n, step)
        self.assertEqual(self.tools.pins, ["startup","features","index"])
        self.tools.edit(0, -1)
        self.tools.edit(3, 1)
        self.tools.edit(0, 0)
        self.assertEqual(json.loads(self.tools.path.read_bytes()), {"schema":1, "pins":["index","startup"]})
        other = Backend()
        other.openMaintenance(4)
        other.refresh()
        self.assertEqual(other.windowsTools.pins, ["index","startup"])

    def test_no_overwrite_after_concurrent_edit_or_corrupt_preferences(self):
        other = Backend()
        other.windowsTools.reload()
        other.windowsTools.edit(3,0)
        self.tools.edit(0,0)
        self.assertIn("F5",self.tools.problem)
        self.assertFalse(self.tools.canEdit)
        self.tools.reload()
        self.assertEqual(self.tools.pins, ["startup"])
        for data in (b"{", b"[]" * 3000, b'{"schema":1,"pins":["startup","startup"]}',
                     b'{"schema":1,"pins":["file:///unknown"]}', b'{"schema":1,"pins":[],"cmd":"test"}',
                     b'{"schema":true,"pins":[]}', b'{"schema":2,"pins":[]}', b'{"schema":1,"pins":[{}]}'):
            self.tools.path.write_bytes(data)
            self.tools.reload()
            self.tools.edit(1,0)
            self.assertFalse(self.tools.canEdit)
            self.assertTrue(self.tools.problem)
            self.assertEqual(self.tools.path.read_bytes(),data)

    def test_no_write_on_unverified_account_and_retry_after_busy_file(self):
        with patch("desktop_account.require_account", side_effect=PermissionError):
            self.tools.edit(3,0)
            self.assertFalse(self.tools.path.exists())
        with patch("windows_tools.write_atomic", side_effect=OSError):
            self.tools.edit(3,0)
            self.assertTrue(self.tools.problem)
            self.assertEqual(self.tools.pins, [])
        self.tools.edit(3,0)
        self.assertFalse(self.tools.problem)
        self.assertEqual(self.tools.pins, ["startup"])

    def test_locate_does_not_launch_and_targets_are_fixed(self):
        routes = []
        self.tools.locate.connect(routes.append)
        with patch("windows_tools.os.startfile") as uri, patch("windows_tools.subprocess.Popen") as control:
            for n in [-1,14,999,3]:
                self.backend.locateSystemTool(n)
            self.backend._busy = True
            self.backend.locateSystemTool(2)
            self.backend._busy = False
            self.assertEqual(routes,[3])
            self.assertEqual(self.backend.maintenanceMode,4)
            self.assertEqual(self.backend.page,7)
            self.backend.openSystemTool(-1)
            self.backend.openSystemTool(14)
            uri.assert_not_called()
            control.assert_not_called()
            for n in range(14):
                self.backend.openSystemTool(n)
            self.assertEqual([c.args for c in uri.call_args_list], [("ms-settings:"+slug,) for slug in (
                "optionalfeatures","storagesense","startupapps","appsfeatures","defaultapps","storagepolicies",
                "powersleep","notifications","about","windowsupdate","troubleshoot","recovery")])
            self.assertEqual([c.args[0][1:] for c in control.call_args_list], [
                ["/name","Microsoft.IndexingOptions"], ["/name","Microsoft.ProgramsAndFeatures"]])
            for call in control.call_args_list:
                self.assertEqual(Path(call.args[0][0]),Path(os.environ["WINDIR"])/"System32/control.exe")
                self.assertEqual(call.kwargs, {"creationflags":subprocess.CREATE_NO_WINDOW})
        failed = []
        self.backend.operationFailed.connect(lambda title,detail:failed.append(detail))
        with patch("windows_tools.os.startfile", side_effect=OSError("unavailable")):
            self.backend.openSystemTool(0)
        self.assertEqual(failed, ["unavailable"])


class ShellCatalogTests(unittest.TestCase):
    def setUp(self):
        self.pool = self.enterContext(patch("qt_app.QThreadPool"))
        self.backend = b = Backend()
        b.openMaintenance(7)
        self.catalog = b.shellCatalog
        self.base = dict(kind="send", name="Example", path=r"C:\SendTo\Example.lnk",
                         scope="user", target=r"C:\Example\tool.exe", state="present",
                         handler="", clsid="", ownerName="Example", ownerId="example", proof="directory",
                         evidence=r"C:\Example", limit="", revision="A"*64, canBackup=True)

    def respond(self, rows, gaps=None):
        b = self.backend
        b.scanMaintenance()
        self.assertEqual(b._scan_job.action,"shell-catalog")
        self.assertFalse(self.catalog.view["ready"])
        b._scan_job.signals.done.emit("shell-catalog", dict(items=rows, gaps=gaps or []), "")

    def test_paging_and_filtering_precede_scoped_backup_confirmation(self):
        b, c = self.backend, self.catalog
        rows = [dict(self.base, path=r"C:\Fixture\Link%d.lnk"%i) for i in range(201)]
        rows[164].update(kind="extension",scope="machine",clsid="Fixture-ID",state="missing",revision="B"*64)
        self.respond(rows)
        self.assertEqual(c.view["pages"],3)
        c.turn(-1)
        self.assertEqual(c.view["page"],1)
        c.turn(1)
        self.assertEqual(c.selected(64)["path"], rows[164]["path"])
        c.filter("extension", "Example FixtuRE-ID", True)
        self.assertEqual((c.view["count"],c.view["page"]),(1,1))
        c.details(0)
        self.assertIn("Fixture-ID",b._maintenance_detail_text)
        self.assertIn(rows[164]["path"],b._maintenance_detail_text)
        c.backup(1)
        self.assertIsNone(b._pending)
        c.backup(0)
        self.assertEqual(b._pending,("shell-backup",dict(path=rows[164]["path"],revision="B"*64)))
        c.filter("send","",False)
        self.assertEqual(c.view["count"],1)
        with patch.object(b,"_submit") as submit:
            b.accept()
            submit.assert_called_once_with("shell-backup",path=rows[164]["path"],revision="B"*64)

    def test_stopped_incomplete_and_excluded_catalogs_are_inspectable_only(self):
        b, c = self.backend, self.catalog
        self.respond([dict(self.base)], ["registry"])
        self.assertFalse(c.selected(0)["canBackup"])
        c.backup(0)
        self.assertIsNone(b._pending)
        self.respond([dict(self.base, canBackup=False, revision="", limit="excluded")])
        c.backup(0)
        self.assertIsNone(b._pending)
        b.refresh()
        job = b._scan_job
        b.cancelScan()
        job.signals.done.emit("shell-catalog", dict(items=[dict(self.base)],gaps=[]), "")
        self.assertTrue(c.view["stopped"])
        c.details(0)
        self.assertIn(self.base["target"], b._maintenance_detail_text)
        c.backup(0)
        self.assertIsNone(b._pending)
        b.refresh()
        job.signals.done.emit("shell-catalog",dict(items=[dict(self.base)],gaps=[]),"")
        self.assertFalse(c.view["ready"])
        b._scan_job.signals.done.emit("shell-catalog", None, "failed")
        self.assertFalse(c.view["ready"])
        self.assertEqual(c.view["gaps"],["failed"])

    def test_pending_backup_cannot_survive_rule_or_item_changes(self):
        b, c = self.backend, self.catalog
        self.respond([dict(self.base)])
        c.backup(0)
        b._refresh_exclusion_results()
        self.assertIsNone(b._pending)
        self.assertIsNone(c.selected(0))
        self.respond([dict(self.base)])
        c.backup(0)
        c.receive(dict(items=[dict(self.base, revision="C"*64)]), "")
        with patch.object(b, "_submit") as submit:
            b.accept()
            submit.assert_not_called()
        b.openMaintenance(1)
        self.assertFalse(c.view["ready"])
        self.assertIsNone(c.selected(0))

    def test_archive_folder_never_falls_back_to_an_unrelated_directory(self):
        b = self.backend
        with tempfile.TemporaryDirectory() as temp,patch.object(b,"_open_recovery_location") as open_local:
            b._journal = OperationJournal(Path(temp)/"Operations")
            root = Path(temp)/"Backups"
            root.mkdir()
            b.openBackupFolder(-2)
            open_local.assert_not_called()
            actual = root/"DesktopIntegration"
            actual.mkdir()
            b.openBackupFolder(-2)
            open_local.assert_called_once_with(str(actual))


class MaintenanceFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.backend = Backend()

    def test_conflicting_history_is_diagnostic_and_keeps_product_names(self):
        from ui_strings import maintenance_text, review_text, translate
        names = "设置 · 100% {X}、Beta。Preview"
        reason = "多个历史安装记录指向同一目录，无法确认唯一归属。关联软件：" + names
        backend = self.backend
        backend.openMaintenance(0)
        entry = dict(name="Beta", kind="历史安装目录", id="old", path=r"C:\Example", target="",
                     scope="原登记与卸载程序均已不存在", canReview=False, canRemove=False, reason=reason)
        backend._completed("maintenance", dict(items=[entry]), "")
        self.assertTrue(backend.maintenanceDiagnostics)
        self.assertEqual(backend.maintenanceActionCount, 0)
        with patch.object(backend, "_submit") as submit:
            backend.reviewMaintenanceRow(0)
            submit.assert_not_called()
        for language in ("en-US", "ja-JP"):
            for render in (maintenance_text, review_text):
                result = render(reason, lambda text: translate(text, language))
                self.assertNotIn("无法确认唯一归属", result)
                self.assertIn(names, result)

    def test_only_diagnostics_and_cancelled_scans_do_not_offer_removal(self):
        backend = self.backend
        backend.openMaintenance(6)
        entry = dict(name="设置.exe", kind="App Paths", path=r"HKLM\Software\设置",
                     scope="系统 / 64 位", target=r"C:\设置.exe", revision="r", canReview=False, canRemove=False)
        for cancelled in (False, True):
            result = dict(items=[dict(entry, canRemove=cancelled)],
                          scan=dict(cancelled=cancelled, stage="检查 App Paths 登记"))
            backend._completed("maintenance", result, "")
            self.assertTrue(backend.maintenanceDiagnostics)
            self.assertEqual(backend.maintenanceRows, [entry])
            self.assertEqual(backend.maintenanceActionCount, 0)
            backend.reviewMaintenanceRow(0)
            self.assertIsNone(backend._pending)

    def test_removing_last_action_selects_remaining_diagnostics(self):
        from qt_app import Job
        backend = self.backend
        backend.openMaintenance(1)
        rows = [dict(path="user", canRemove=True), dict(path="protected", canRemove=False)]
        backend._completed("shell-review", dict(items=rows), "")
        self.assertEqual(backend.maintenanceRows, [rows[0]])
        backend._jobs.append(Job("shell-change", {"path": "user"}))
        backend._completed("shell-change", "已备份：fixture.reg", "")
        self.assertTrue(backend.maintenanceDiagnostics)
        self.assertEqual(backend.maintenanceRows, [rows[1]])

    def test_keyword_limit_empty_and_rescan_keep_original_scope(self):
        backend = self.backend
        backend.openMaintenance(5)
        location = r"C:\文件 · 设置"
        query = "设置 · %1"
        match = dict(kind="目录", directory=location, name=query, path=location)
        with patch.object(backend, "_submit") as submit:
            for outcome in ("已达搜索时间上限", "cancel", "empty", "ok"):
                backend.startKeywordSearch("file", location, query, "Registry64")
                self.assertFalse(backend.maintenanceNotice)
                submit.assert_called_with("keyword-search", scope=location, query=query, view="Registry64", kind="file")
                data = dict(items=[] if outcome == "empty" else [dict(match)])
                if outcome == "cancel":
                    data["scan"] = dict(cancelled=True, stage="查找文件和目录名称")
                elif outcome == "已达搜索时间上限":
                    data["limit"] = outcome
                backend._completed("keyword-search", data, "")
                self.assertEqual(bool(backend.maintenanceNotice), outcome != "ok")
                self.assertIn(query, backend.status)
                submit.reset_mock()
                backend.reviewMaintenanceRow(0)
                if outcome == "ok":
                    submit.assert_called_once_with("cleanup", manualPath=location)
                else:
                    submit.assert_not_called()


class OperationErrorTests(unittest.TestCase):
    def test_confirmation_keeps_reviewed_stamps_for_backup_and_models(self):
        backend = Backend()
        backend._target = {"id": "removed", "name": "Fixture"}
        path = r"C:\Fixture"
        row = dict(kind="文件夹", path=path, bytes=3, stamp="A"*64, selected=True, canClean=True)
        backend._residuals = [row]
        backend.recycle()
        row["stamp"] = "B"*64
        with patch.object(backend, "_submit") as submit:
            backend.acceptWithBackup()
            self.assertEqual(submit.call_args.args, ("recycle",))
            self.assertEqual(submit.call_args.kwargs["stamps"], {path: "A"*64})
            self.assertTrue(submit.call_args.kwargs["backupFiles"])
        backend._space_section = 3
        model = path + r"\sample.safetensors"
        backend._completed("cache-scan",dict(items=[dict(row,path=model,measured=True),dict(row,selected=False,measured=True)],
                           ruleSet=dict(section="models",version="2026.12.27.1",rules=[])),"")
        backend.recycleCaches()
        backend._caches[0]["stamp"] = "C"*64
        with patch.object(backend, "_submit") as submit:
            backend.accept()
            self.assertEqual(submit.call_args.args, ("cache-recycle",))
            self.assertEqual(submit.call_args.kwargs["section"], "models")
            self.assertEqual(submit.call_args.kwargs["stamps"], {model: "B"*64})

    def test_review_error_translates_without_modifying_path(self):
        from ui_strings import review_text, translate
        path = r"C:\测试 · 日本語\file"
        prefix = "审阅后项目或扫描规则已变化，请重新扫描并确认："
        for language in ("en-US", "ja-JP"):
            rendered = review_text("独立备份未完成，尚未开始回收。\n" + prefix + path, lambda s: translate(s, language))
            self.assertNotIn(prefix, rendered)
            self.assertTrue(rendered.endswith(path))

    def test_recycle_failure_exposes_path_without_retry_or_pending_action(self):
        backend=Backend();messages=[]
        backend.operationFailed.connect(lambda title,message:messages.append((title,message)))
        detail='C:\\Example\\长目录\\locked.txt\nWindows error 0x80270028'
        with patch.object(backend,'_submit') as submit:
            backend._completed('recycle',None,detail)
            submit.assert_not_called()
        self.assertEqual(messages,[('移入回收站未完成',detail)])
        self.assertFalse(backend.busy)
        self.assertIsNone(backend._pending)


if __name__=="__main__":
    unittest.main(verbosity=2)

