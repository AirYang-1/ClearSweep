"""Configuration transfers use temporary views and an isolated rule engine double."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QLockFile

from configuration import FORMAT, MAX_BYTES, SCOPES, transfer
from operations import InventoryView
from qt_app import Backend


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.path = root / "迁移.json"
        self.source = InventoryView(root / "source" / "InventoryView.json")
        self.view = InventoryView(root / "destination" / "InventoryView.json")
        self.app = dict(id="Registry64/PrivateKey", name="示例软件", publisher="甲公司",
                        command="uninstall.exe", location=r"C:\PrivatePath")
        self.apps = [self.app, dict(self.app, id="other", name="另一个软件")]
        self.source.assign_group(self.app, "办公")
        self.source.set_favorite(self.app, True)
        self.source.show_column("version", True)
        self.rules = dict(keys=[r"HKCU\Software\Test"], paths=[r"C:\Test"])
        engine_patch = patch("configuration.invoke")
        self.engine = engine_patch.start()
        self.addCleanup(engine_patch.stop)
        self.engine.return_value = self.rules
        self.run_config("export-config")
        self.engine.reset_mock()

    def run_config(self, action, scopes=SCOPES, **kwargs):
        path = self.source.path if action == "export-config" else self.view.path
        return transfer(action, self.path, scopes, path, self.apps, **kwargs)

    def test_combined_changes_are_previewed_and_repeated_import_is_a_noop(self):
        raw = self.path.read_text(encoding="utf-8")
        for field in ("command", "location", "name", "publisher", "id"):
            self.assertNotIn(self.app[field].casefold(), raw.casefold())
        self.view.assign_group(self.app, "原分组")
        self.view.assign_group(self.apps[1], "保留")
        self.view.set_favorite(self.apps[1], True)
        self.view.show_groups(False)
        before = self.view.path.read_bytes()
        rules = dict(revision="r1", paths=self.rules["paths"], keys=[], skipped=1)
        self.engine.side_effect = [rules, rules, dict(added=1, rules=self.rules),
                                   dict(revision="r2", paths=[], keys=[], skipped=2)]
        preview = self.run_config("preview-config")
        self.assertEqual(self.view.path.read_bytes(), before)
        for term in ("原分组 → 办公", "新增收藏", "版本", "关闭 → 开启", r"C:\Test", "跳过 1 条"):
            self.assertIn(term, preview["message"])
        outcome = self.run_config("import-config", revision=preview["revision"])
        self.assertEqual(outcome["rules"], self.rules)
        self.assertEqual(self.engine.call_args.kwargs["revision"], "r1")
        self.assertEqual(json.loads(self.engine.call_args.kwargs["profile"]),
                         dict(format=FORMAT, version=1, scanExclusions=self.rules))
        self.view.load()
        self.assertEqual(self.view.state, outcome["view"])
        self.assertEqual(self.view.group_for(self.app), "办公")
        self.assertEqual(self.view.group_for(self.apps[1]), "保留")
        self.assertTrue(all(self.view.is_favorite(app) for app in self.apps))
        self.assertNotIn("revision", self.run_config("preview-config"))

    def test_subset_skips_other_settings_and_does_not_drop_local_favorites(self):
        self.source.set_favorite(self.app, False)
        self.run_config("export-config", ["assignments"])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")).keys(), {"format", "version", "assignments"})
        self.view.set_favorite(self.app, True)
        self.apps[0] = dict(self.app, version="2.0", publisher=" 甲公司 ")
        preview = self.run_config("preview-config")
        self.assertIn("新增分组归属", preview["message"])
        self.run_config("import-config", revision=preview["revision"])
        self.view.load()
        self.assertTrue(self.view.is_favorite(self.app))
        self.assertFalse(self.view.state["grouped"])
        self.assertEqual(self.view.state["columns"], list(InventoryView.default_columns))
        with self.assertRaisesRegex(ValueError, "没有勾选"):
            self.run_config("preview-config", ["layout"])
        self.engine.assert_not_called()

    def test_no_match_for_different_registration_name_publisher_or_absent_app(self):
        for change in (dict(id="Registry32/PrivateKey"), dict(name="不同"), dict(publisher="乙公司"), None):
            self.apps = [dict(self.app, **change)] if change else []
            result = self.run_config("preview-config", ["assignments"])
            self.assertNotIn("revision", result)
            self.assertIn("跳过 1 条", result["status"])
        self.engine.assert_not_called()
        self.assertFalse(self.view.path.exists())

    def test_preview_binds_file_local_view_and_visible_products(self):
        scopes = ["assignments", "layout"]
        for change in (lambda: self.view.assign_group(self.app, "并发修改"),
                       lambda: self.apps.clear(),
                       lambda: self.path.write_bytes(self.path.read_bytes() + b"\n")):
            preview = self.run_config("preview-config", scopes)
            change()
            previous = self.view.path.read_bytes()
            with self.assertRaisesRegex(ValueError, "重新导入"):
                self.run_config("import-config", scopes, revision=preview["revision"])
            self.assertEqual(self.view.path.read_bytes(), previous)
        self.engine.assert_not_called()

    def test_failed_rule_write_and_busy_view_do_not_apply_changes(self):
        self.view.assign_group(self.app, "原分组")
        previous = self.view.path.read_bytes()
        self.engine.return_value = dict(revision="v1", skipped=0, **self.rules)
        preview = self.run_config("preview-config")
        lock = QLockFile(str(self.view.path) + ".lock")
        self.assertTrue(lock.tryLock(0))
        try:
            with self.assertRaisesRegex(OSError, "另一实例"):
                self.run_config("import-config", revision=preview["revision"])
        finally:
            lock.unlock()
        self.assertEqual(self.engine.call_count, 1)
        self.engine.side_effect = [self.engine.return_value, RuntimeError("规则已变化")]
        with self.assertRaisesRegex(RuntimeError, "规则已变化"):
            self.run_config("import-config", revision=preview["revision"])
        self.assertEqual(previous, self.view.path.read_bytes())
        self.assertEqual(set(self.view.path.parent.iterdir()), {self.view.path,self.view.path.parent/"Operations"})
        records = list((self.view.path.parent/"Operations").glob("*.json"))
        self.assertEqual(len(records),1)
        logged = json.loads(records[0].read_text(encoding="utf-8"))
        self.assertEqual(logged["state"],"失败")
        self.assertNotIn("原分组",str(logged))

    def test_legacy_profile_does_not_require_a_working_inventory_database(self):
        self.view.path.parent.mkdir()
        self.view.path.write_text("{", encoding="utf-8")
        self.path.write_text(json.dumps(dict(format=FORMAT, version=1, scanExclusions=self.rules)), encoding="utf-8-sig")
        self.engine.return_value = dict(revision="legacy", skipped=0, **self.rules)
        preview = self.run_config("preview-config")
        self.assertIn("新增 2 条", preview["message"])
        self.engine.side_effect = [self.engine.return_value, dict(added=2, rules=self.rules)]
        applied = self.run_config("import-config", revision=preview["revision"])
        self.assertNotIn("view", applied)
        self.assertEqual(self.view.path.read_text(), "{")

    def test_invalid_file_is_rejected_before_engine_or_settings_changes(self):
        document = json.loads(self.path.read_text(encoding="utf-8"))
        tag = next(iter(document["assignments"]))
        for change in (dict(version=3), dict(version=True), dict(version=1), dict(command="untrusted"),
                       dict(layout=dict(grouped=True, columns=["version", "version"])),
                       dict(layout=dict(grouped=True, columns=["unknown"])),
                       dict(layout=dict(grouped=1, columns=[])),
                       dict(assignments={tag: dict(group="未分组", favorite=False)}),
                       dict(assignments={tag: dict(group="a"*41, favorite=False)}),
                       dict(assignments={tag: dict(group="A\nB", favorite=False)}),
                       dict(assignments={tag: dict(group="A", favorite=1)}),
                       dict(scanExclusions=dict(paths=[None], keys=[]))):
            self.path.write_text(json.dumps({**document, **change}), encoding="utf-8")
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_config("preview-config")
        for data in (b'{"version":1,"version":2}', b"x" * (MAX_BYTES+1), b"\xff"):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                self.run_config("preview-config")
        self.assertFalse(self.view.path.exists())
        self.engine.assert_not_called()

    def test_export_cannot_replace_live_files_or_other_formats(self):
        original = self.source.path.read_bytes()
        for path in (self.source.path, self.source.path.parent / "other.json", self.path.with_suffix(".txt")):
            self.path = path
            with self.assertRaises(ValueError):
                self.run_config("export-config")
        self.assertEqual(original, self.source.path.read_bytes())
        self.engine.assert_not_called()

    def test_backend_limits_scope_and_rechecks_after_preview(self):
        backend = Backend()
        backend._inventory_view = self.view
        backend._all = [dict(self.app, category="apps"), dict(self.apps[1], category="system")]
        backend._residuals = ["keep"]
        with patch("qt_app.QThreadPool.globalInstance"):
            backend.chooseConfiguration(False, False, False, False)
            self.assertFalse(backend.picker.active)
            backend.chooseConfiguration(False, False, True, False)
            backend.picker.accept(str(self.path))
            job = backend._jobs[0]
            self.assertEqual([a["id"] for a in job.payload["apps"]], [self.app["id"]])
            self.assertNotIn("command", job.payload["apps"][0])
            backend._completed(job.action, transfer(job.action, **job.payload), "")
            backend._all.clear()
            backend.accept()
            job = backend._jobs[0]
            self.assertEqual(job.payload["apps"], [])
            with self.assertRaisesRegex(ValueError, "重新导入"):
                transfer(job.action, **job.payload)
            self.assertEqual(backend._residuals, ["keep"])
            self.assertFalse(self.view.path.exists())

    def test_rules_entry_extracts_only_exclusions_and_invalidates_scan_after_accept(self):
        backend = Backend()
        backend._inventory_view = self.view
        backend._residuals = ["old"]
        self.engine.side_effect = [dict(revision="r", skipped=0, **self.rules)] * 2 + [dict(added=2, rules=self.rules)]
        with patch("qt_app.QThreadPool.globalInstance"):
            backend.chooseExclusionExport()
            self.assertEqual(backend.picker.filename, "ClearSweep-ScanRules.json")
            backend.picker.cancel()
            backend.chooseExclusionImport()
            backend.picker.accept(str(self.path))
            job = backend._jobs[0]
            self.assertEqual(job.payload["scopes"], ["scanExclusions"])
            backend._completed(job.action, transfer(job.action, **job.payload), "")
            self.assertEqual(backend.confirmAcceptText, "合并规则")
            self.assertEqual(backend._residuals, ["old"])
            backend.accept()
            job = backend._jobs[0]
            backend._completed(job.action, transfer(job.action, **job.payload), "")
            self.assertIn("已合并 2 条规则", backend.exclusionTransferStatus)
            self.assertEqual(backend._residuals, [])
            self.assertEqual(len(backend.exclusionRows), 2)
            self.assertFalse(self.view.path.exists())

    def imported(self, picks=None):
        scopes = ["layout","assignments"]
        preview = self.run_config("preview-config",scopes)
        applied = self.run_config("import-config",scopes,revision=preview["revision"],picks=picks)
        return applied["operation"]

    def restore(self, identity, preview=None, picks=None):
        if not preview:
            return transfer("preview-undo-config",identity,SCOPES,self.view.path,self.apps)
        return transfer("undo-config",identity,SCOPES,self.view.path,self.apps,preview["revision"],picks)

    def test_individual_columns_groups_and_favorites_are_independently_reversible(self):
        self.view.assign_group(self.app,"旧组")
        identity = self.imported()
        self.view.show_column("size",False)
        self.view.assign_group(self.app,"用户后改")
        preview = self.restore(identity)
        self.assertEqual([r["kind"] for r in preview["changes"]],["column","group","favorite"])
        self.assertEqual(preview["changes"][1]["current"],"用户后改")
        self.assertEqual(preview["changes"][1]["block"],"conflict")
        before = self.view.path.read_bytes()
        for picks in [[],None,[False],[0.5],[-1],[99],[1],[0,1],[2,2]]:
            with self.assertRaisesRegex(ValueError,"预览"):
                self.restore(identity,preview,picks)
        self.assertEqual(before,self.view.path.read_bytes())
        applied = self.restore(identity,preview,[0])
        self.view.load()
        self.assertTrue(self.view.is_favorite(self.app))
        self.assertEqual(self.view.group_for(self.app),"用户后改")
        self.assertEqual(self.view.state["columns"],["publisher","date"])
        child = self.restore(applied["operation"])
        self.assertTrue(child["receipt"])
        self.assertEqual(child["changes"][0]["block"],"undone")
        with self.assertRaises(ValueError):
            self.restore(applied["operation"],child,[0])
        self.view.show_column("version",True)
        again = self.restore(identity)
        self.assertEqual(again["changes"][0]["block"],"undone")
        self.restore(identity,again,[2])
        self.view.load()
        self.assertFalse(self.view.is_favorite(self.app))
        self.assertIn("version",self.view.state["columns"])
        self.engine.assert_not_called()

    def test_apply_selected_subset_and_restore_group_without_moving_other_products(self):
        self.view.assign_group(self.app,"原组")
        self.view.assign_group(self.apps[1],"保留")
        identifier = self.imported([1])
        self.view.load()
        self.assertEqual(self.view.group_for(self.app),"办公")
        self.assertNotIn("version",self.view.state["columns"])
        self.assertFalse(self.view.is_favorite(self.app))
        preview = self.restore(identifier)
        self.assertEqual(len(preview["changes"]),1)
        self.restore(identifier,preview,[0])
        self.view.load()
        self.assertEqual(self.view.group_for(self.app),"原组")
        self.assertEqual(self.view.group_for(self.apps[1]),"保留")

    def test_changed_product_and_simultaneous_edits_revoke_selection_before_undo(self):
        identity = self.imported()
        preview = self.restore(identity)
        self.apps[0] = dict(self.app,publisher="不同发布者")
        with self.assertRaisesRegex(ValueError,"已变化"):
            self.restore(identity,preview,[0])
        changed = self.restore(identity)
        self.assertEqual([r["block"] for r in changed["changes"]][-2:],["unmatched","unmatched"])
        self.view.show_column("publisher",False)
        with self.assertRaisesRegex(ValueError,"已变化"):
            self.restore(identity,changed,[0])
        self.view.load()
        self.assertIn("version",self.view.state["columns"])
        self.assertTrue(self.view.is_favorite(self.app))

    def test_protected_receipt_not_exposed_to_list_or_reports_and_changes_fail_closed(self):
        from config_history import ConfigHistory
        identity = self.imported()
        history = ConfigHistory(self.view.path.parent)
        rows, skipped = history.journal.list_entries()
        self.assertEqual((skipped,len(rows)),(0,1))
        self.assertNotIn("settingsReceipt",rows[0])
        path = history.journal.root/(identity+".json")
        data = path.read_text(encoding="utf-8")
        self.assertNotIn("办公",data)
        self.assertNotIn(self.app["name"],data)
        saved = json.loads(data)
        for change in [dict(id="another"),dict(account="S-1-5-18"),dict(action="undo-config"),
                       dict(settingsReceipt="broken"),dict(settingsReceipt=saved["settingsReceipt"][:-8])]:
            path.write_text(json.dumps(dict(saved,**change)),encoding="utf-8")
            with self.assertRaises((OSError,ValueError)):
                self.restore(identity)
        for name in ("../InventoryView",identity+".json",identity+"/../other",""):
            with self.assertRaises(ValueError):
                self.restore(name)
        path.write_text(data,encoding="utf-8")
        with patch("config_history.require_account",side_effect=PermissionError("account")):
            with self.assertRaises(PermissionError):
                self.restore(identity)
        self.view.load()
        self.assertTrue(self.view.is_favorite(self.app))

    def test_journal_save_failure_and_concurrent_undo_have_no_write_permission(self):
        from config_history import ConfigHistory
        with patch.object(ConfigHistory,"save",side_effect=OSError("cannot save")):
            with self.assertRaisesRegex(OSError,"cannot save"):
                self.imported()
        self.assertFalse(self.view.path.exists())
        identity = self.imported()
        preview = self.restore(identity)
        lock = QLockFile(str(self.view.path.parent/"ConfigurationChanges.lock"))
        self.assertTrue(lock.tryLock(0))
        try:
            with self.assertRaisesRegex(BlockingIOError,"另一实例"):
                self.restore(identity,preview,[0])
        finally:
            lock.unlock()
        self.restore(identity,preview,[0])
        with self.assertRaisesRegex(ValueError,"已变化"):
            self.restore(identity,preview,[0])

    def test_rule_rollback_previews_only_successful_additions_and_invalidates_stale_scan(self):
        self.engine.return_value = dict(revision="first",skipped=0,**self.rules)
        preview = self.run_config("preview-config")
        index = next(i for i,row in enumerate(preview["changes"]) if row["kind"]=="registry")
        self.engine.side_effect = [self.engine.return_value,dict(added=1,rules=dict(paths=[],keys=self.rules["keys"]))]
        operation = self.run_config("import-config",revision=preview["revision"],picks=[index])["operation"]
        self.assertFalse(self.view.path.exists())
        expected = dict(paths=[],keys=self.rules["keys"])
        self.assertEqual(json.loads(self.engine.call_args.kwargs["selection"])["scanExclusions"],expected)
        before = dict(revision="second",skipped=0,**expected)
        self.engine.side_effect = [before,before,dict(removed=1,rules=dict(paths=[],keys=[]))]
        backend = Backend()
        backend._inventory_view = self.view
        from config_history import ConfigHistory
        backend._journal = ConfigHistory(self.view.path.parent).journal
        backend._residuals = ["old"]
        with patch("qt_app.QThreadPool.globalInstance"):
            backend.showConfigHistory()
            self.assertEqual(backend.selectedHistory["id"],operation)
            backend.previewConfigHistory()
            job = backend._jobs[0]
            backend._completed(job.action,transfer(job.action,**job.payload),"")
            self.assertEqual(json.loads(self.engine.call_args.kwargs["profile"])["scanExclusions"],expected)
            backend.acceptConfig([0.0])
            job = backend._jobs[0]
            result=transfer(job.action,**job.payload)
            self.assertEqual(self.engine.call_args.args,("undo-exclusions",))
            self.assertEqual(self.engine.call_args.kwargs["revision"],"second")
            self.assertEqual(json.loads(self.engine.call_args.kwargs["selection"])["scanExclusions"],expected)
            backend._completed(job.action,result,"")
            self.assertEqual(backend._residuals,[])
            self.assertEqual(backend.historyTotal,2)
            self.assertEqual(backend.selectedHistory["action"],"undo-config")

    def test_unverified_rule_undo_reserves_only_affected_entries(self):
        from bridge_client import UnverifiedResult
        before = dict(revision="initial",skipped=0,**self.rules)
        after = dict(revision="next",skipped=0,**self.rules)
        self.engine.side_effect = [before,before,dict(added=2,rules=self.rules),after,after,UnverifiedResult("unknown")]
        preview = self.run_config("preview-config")
        identity = self.run_config("import-config",revision=preview["revision"])["operation"]
        rollback = self.restore(identity)
        index = next(i for i,row in enumerate(rollback["changes"]) if row["kind"]=="registry")
        with self.assertRaisesRegex(UnverifiedResult,"unknown"):
            self.restore(identity,rollback,[index])
        self.engine.side_effect = [dict(revision="next",skipped=0,paths=self.rules["paths"],keys=[])]
        check = self.restore(identity)
        self.assertEqual(check["changes"][index]["block"],"locked")
        self.assertEqual([r["block"] for i,r in enumerate(check["changes"]) if i!=index],[""]*(len(check["changes"])-1))

    def test_late_view_commit_failure_reports_which_part_was_applied(self):
        self.engine.side_effect = [dict(revision="r", skipped=0, **self.rules)] * 2 + [dict(added=2, rules=self.rules)]
        preview = self.run_config("preview-config")
        with patch("configuration.QSaveFile") as output:
            file = output.return_value
            file.write.side_effect = len
            file.commit.return_value = False
            file.errorString.return_value = "空间不足"
            result = self.run_config("import-config", revision=preview["revision"])
        self.assertEqual(result["rules"], self.rules)
        self.assertEqual(result["warning"], "空间不足")
        self.assertIn("软件视图未保存", result["status"])
        self.assertNotIn("view", result)
        self.assertFalse(self.view.path.exists())
        self.engine.side_effect = [dict(revision="rollback",skipped=0,**self.rules)]
        rows = self.restore(result["operation"])["changes"]
        self.assertEqual([r["kind"] for r in rows if not r["block"]], ["path","registry"])
        self.assertTrue(all(r["block"]=="failed" for r in rows if r["kind"] not in ("path","registry")))
