"""Registration selection, read-only behavior and scoped backup receipts."""
import unittest
from unittest.mock import patch
from PySide6.QtCore import QCoreApplication

import bridge_client as bridge
from operations import activity_target
from qt_app import Backend, Job
from ui_strings import maintenance_text, translate
import windows_tools


def icon_entry(**override):
    row = dict(name="Example.exe",kind="应用图标登记",revision="A"*64,
               scope="当前用户 / 共享视图",target=r"C:\Example Studio\Example.exe",
               path=r"HKEY_CURRENT_USER\Software\Classes\Applications\Example.exe\DefaultIcon",
               reason="登记指向的 EXE 不存在。仅移除独立的 DefaultIcon 子项，保留上层登记",
               canReview=False,canRemove=True)
    row.update(override)
    return row


class ReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.enterContext(patch("qt_app.QThreadPool"))
        self.b=Backend()
        self.b.openMaintenance(6)

    def receive(self,*rows,**state):
        self.b._completed("maintenance",dict(items=list(rows),**state),"")

    def test_receipt_must_name_the_exact_user_leaf_and_have_the_expected_digest(self):
        payload=dict(name="Example.exe",referenceKind="应用图标登记",desktopSid="test")
        row=icon_entry()
        receipt=dict(path=row["path"],account="test",view="Registry64",message="saved",error="",
                     backup="D:\\Example\\ClearSweep\\Backups\\20261227-170101-"+"b"*32+".reg",digest="C"*64)
        self.assertEqual(bridge.activity_paths("remove-reference",payload),[row["path"]])
        self.assertEqual(activity_target("remove-reference",payload),"应用图标登记")
        bridge.check_change_receipt("remove-reference",payload,receipt)
        for diff in (dict(account="wrong"),dict(digest=""),dict(path=row["path"]+"\\child"),dict(view="Registry32"),
                     dict(path=bridge.activity_paths("remove-reference",dict(name=row["name"]))[0])):
            with self.assertRaises(bridge.UnverifiedResult):
                bridge.check_change_receipt("remove-reference",payload,dict(receipt,**diff))

    def test_untrusted_or_misrouted_candidates_never_open_confirmation(self):
        cases=[dict(kind="打开方式登记"),dict(revision=""),dict(revision="old"),dict(ownerId="live"),
               dict(name=r"child\Example.exe"),dict(name="Other.exe"),dict(path="HKCU\\Other"),
               dict(path=icon_entry()["path"]+"\\child"),dict(kind="App Paths"),
               dict(target=r"\\server\app\Example.exe"),dict(target=r"C:\..\Example.exe"),
               dict(path=icon_entry()["path"].replace("HKEY_CURRENT_USER","HKEY_LOCAL_MACHINE"))]
        for diff in cases:
            with self.subTest(diff=diff):
                row=icon_entry(**diff)
                self.receive(row)
                self.assertEqual(self.b.maintenanceActionCount,0)
                self.b.reviewMaintenanceRow(0)
                self.assertIsNone(self.b._pending)

    def test_click_requires_the_active_page_and_keeps_only_one_pending_entry(self):
        row=icon_entry()
        self.receive(row)
        with patch.object(self.b,"_submit") as submit:
            self.b.navigate(0)
            self.b.reviewMaintenanceRow(0)
            self.assertIsNone(self.b._pending)
            self.b.openMaintenance(6)
            self.b.reviewMaintenanceRow(0)
            self.assertEqual(self.b._pending,("remove-reference",dict(name=row["name"],
                             revision=row["revision"],referenceKind=row["kind"])))
            self.b.cancel()
            submit.assert_not_called()

    def test_open_with_never_writes_or_executes_the_missing_command(self):
        row=icon_entry(kind="打开方式登记",canReview=True)
        self.receive(row)
        self.assertEqual(self.b.referenceCounts,[0,0,1])
        with patch.object(self.b,"_submit") as submit,patch("qt_app.windows_tools.launch") as launch:
            self.b.reviewMaintenanceRow(0)
            submit.assert_not_called()
            launch.assert_not_called()
            self.assertIsNone(self.b._pending)
            self.b.openReferenceDefaults()
            self.b.openMaintenance(0)
            self.b.openReferenceDefaults()
            launch.assert_called_once_with(windows_tools.KEYS.index("defaults"))

    def test_partial_and_cancel_are_diagnostic_then_fresh_results_can_be_reviewed(self):
        for data in (dict(scan=dict(cancelled=True)),dict(warnings=["gap"])):
            self.receive(icon_entry(),**data)
            self.assertEqual(self.b.maintenanceActionCount,0)
            self.assertTrue(self.b.maintenanceNotice)
            self.assertTrue(self.b.maintenanceDiagnostics)
        self.receive(icon_entry())
        self.assertEqual(self.b.maintenanceActionCount,1)
        self.assertFalse(self.b.maintenanceNotice)

    def test_acknowledgement_only_clears_the_right_kind_and_revision(self):
        icon=icon_entry()
        app_path=icon_entry(kind="App Paths",path=bridge.activity_paths("remove-reference",icon)[0])
        command=icon_entry(kind="打开方式登记")
        self.receive(icon,app_path,command)
        self.assertEqual(self.b.referenceCounts,[1,1,1])
        self.b._jobs.append(Job("remove-reference",dict(name=icon["name"],revision=icon["revision"],
                                                      referenceKind=icon["kind"])))
        self.b._completed("remove-reference","saved","")
        self.assertEqual(self.b.referenceCounts,[1,0,1])
        self.assertEqual(self.b.maintenanceRows,[app_path])
        self.b.showMaintenanceDiagnostics(True)
        self.assertEqual(self.b.maintenanceRows,[command])

    def test_localized_multiple_reasons_keep_owner_punctuation(self):
        name="Private · 设置。Demo"
        for language in ("en-US","ja-JP"):
            tr=lambda text:translate(text,language)
            text=maintenance_text(f"登记指向的 EXE 不存在。路径仍在「{name}」的登记目录内。目标命中路径排除规则",tr)
            self.assertIn(name,text)
            self.assertIn(tr("目标命中路径排除规则"),text)
            self.assertNotIn("登记指向",text)
            self.assertNotIn("仅移除独立",maintenance_text(icon_entry()["reason"],tr))
