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
        self.assertEqual(list(self.view.path.parent.iterdir()), [self.view.path])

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
