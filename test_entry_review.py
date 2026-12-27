"""Exercise standard shortcut files entirely inside a disposable fixture directory."""
from hashlib import sha256
import os
from pathlib import Path
import re
import tempfile
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QFileInfo

import desktop_account
import entry_review as module
import entry_targets as targets
from operations import OperationJournal
from qt_app import Backend
import startup_entries as links
import ui_strings


class Sandbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(self.temp)))
        self.root=self.temp/"ClearSweep"
        self.user=self.temp/"Example"
        self.shared=self.temp/"Shared"
        self.exe=self.temp/targets.PROGRAMS["edge"].relative
        for path in (self.root,self.user,self.shared,self.exe.parent):
            path.mkdir(parents=True)
        self.exe.write_bytes(b"Fixture data only")
        self.sid=desktop_account.require_account()
        self.admin=self.enterContext(patch.object(targets.ct.windll.shell32,"IsUserAnAdmin",return_value=0))
        self.roots=self.enterContext(patch.object(targets,"_roots",return_value=(self.temp,)))
        self.folders=self.enterContext(patch.object(links,"folders",return_value=(self.user,self.shared)))
        self.mark=self.enterContext(patch.object(links,"_windows_mark",return_value=False))
        self.checks=self.enterContext(patch.object(targets,"local_evidence",side_effect=self.proof))
        self.read=self.enterContext(patch.object(module,"invoke",return_value=dict(items=[],warnings=[])))
        self.start=self.enterContext(patch("os.startfile",side_effect=AssertionError("fixture must never start a file")))
        self.addCleanup(self.start.assert_not_called)

    def proof(self,path):
        self.assertEqual(path,self.exe)
        return dict(windows="trusted",publisher="Microsoft Corporation",
                    digest=sha256(path.read_bytes()).hexdigest(),publisherId="a"*64)

    def preview(self,note="",rows=()):
        return links.preview("edge",note,self.sid,rows)

    def commit(self,plan,rows=()):
        return links.commit(plan,self.root,self.sid,rows)


class StartupFiles(Sandbox):
    def test_creates_one_link_without_parameters_and_relabels_same_bytes(self):
        plan=self.preview()
        self.assertEqual(plan.action,links.CREATE)
        self.assertFalse(list(self.user.iterdir()))
        self.assertEqual(self.commit(plan),links.ADDED)
        self.assertEqual(list(self.user.iterdir()),[plan.destination])
        self.assertEqual(Path(QFileInfo(str(plan.destination)).symLinkTarget()),self.exe)
        data=plan.destination.read_bytes()
        # Shell Link header flags, HasArguments must be clear.
        self.assertFalse(int.from_bytes(data[20:24],"little") & 0x20)
        self.assertFalse(list(self.shared.iterdir()))
        self.assertFalse(list(self.root.iterdir()))
        with self.assertRaisesRegex(targets.Issue,links.NO_CHANGE):
            self.preview()
        edit=self.preview("办公")
        self.assertEqual(edit.action,links.EDIT)
        self.assertEqual(self.commit(edit),links.EDITED)
        self.assertEqual(edit.destination.read_bytes(),data)
        self.assertEqual(list(self.user.iterdir()),[edit.destination])
        self.assertEqual(links.collect(self.sid,())[0].note,"办公")
        self.assertEqual(self.commit(self.preview()),links.EDITED)
        self.assertEqual(list(self.user.iterdir()),[plan.destination])

    def test_disabled_link_keeps_ownership_and_cannot_be_created_a_second_time(self):
        plan=self.preview("Office")
        self.commit(plan)
        saved=self.temp/"disabled"/"saved.lnk"
        saved.parent.mkdir()
        plan.destination.rename(saved)
        with self.assertRaisesRegex(targets.Issue,links.DISABLED):
            self.preview("other",((plan.destination.name,str(saved),True),))
        self.assertFalse(list(self.user.iterdir()))
        saved.rename(plan.destination)
        with self.assertRaisesRegex(targets.Issue,links.FOREIGN):
            links._owner(plan.destination,self.sid+"-1","edge",self.exe)
        edit=self.preview("restored")
        self.assertEqual(edit.item.note,"Office")
        self.assertEqual(self.commit(edit),links.EDITED)
        self.assertEqual(list(self.user.iterdir()),[edit.destination])

    def test_no_commands_paths_or_punctuation_as_label(self):
        for value in ("-a /b","X.lnk",r"C:\Apps\Tool","X:stream","%windir%","a&b",'"x"',"  test",None,"x"*25,"a\nb"):
            with self.subTest(value=value),self.assertRaises(targets.Issue):
                self.preview(value)
        self.assertNotIn(" ",targets.label("Office-日本語"))
        for key in ("unknown",str(self.exe),"../edge","cmd"):
            with self.assertRaises(targets.Issue):
                links.preview(key,"",self.sid,())
        self.checks.assert_not_called()

    def test_first_run_and_current_or_all_accounts_conflicts(self):
        path=self.shared/"Microsoft Edge.lnk"
        path.write_bytes(b"reserved")
        self.assertEqual(links.collect(self.sid,())[0].reason,links.CONFLICT)
        path.rename(self.user/"msedge.lnk")
        self.assertEqual(links.collect(self.sid,())[0].reason,links.CONFLICT)
        with self.assertRaisesRegex(targets.Issue,links.CONFLICT):
            self.preview()
        self.assertEqual((self.user/"msedge.lnk").read_bytes(),b"reserved")

    def test_preexisting_disabled_registration_and_task_manager_marker_never_bypassed(self):
        for row,reason in ((("Example",str(self.exe),False),links.CONFLICT),
                           (("Other",'"'+str(self.exe)+'" /test',True),links.DISABLED),
                           ((links.filename("edge","old"),"disabled",True),links.DISABLED)):
            with self.subTest(row=row),self.assertRaisesRegex(targets.Issue,reason):
                self.preview(rows=(row,))
        self.mark.return_value=True
        with self.assertRaisesRegex(targets.Issue,links.WINDOWS):
            self.preview()
        self.mark.return_value=False
        self.commit(self.preview())
        self.mark.return_value=True
        with self.assertRaisesRegex(targets.Issue,links.WINDOWS):
            self.preview("different")

    def test_label_and_name_collision_during_review_preserve_other_link(self):
        plan=self.preview("demo")
        plan.destination.write_bytes(b"Other contents")
        with self.assertRaises(targets.Issue):
            self.commit(plan)
        self.assertEqual(plan.destination.read_bytes(),b"Other contents")
        self.assertFalse(list(self.root.iterdir()))

    def test_corrupt_marker_modified_bytes_and_links_not_considered_owned(self):
        plan=self.preview()
        self.commit(plan)
        marker=Path(str(plan.destination)+links.STREAM)
        original=marker.read_bytes()
        marker.write_bytes(b"invalid")
        with self.assertRaisesRegex(targets.Issue,links.FOREIGN):
            self.preview("demo")
        marker.write_bytes(original)
        data=plan.destination.read_bytes()
        plan.destination.write_bytes(data+b"x")
        marker.write_bytes(original)
        with self.assertRaisesRegex(targets.Issue,links.FOREIGN):
            self.preview("demo")
        plan.destination.write_bytes(data)
        marker.write_bytes(original)
        os.link(plan.destination,self.temp/"other.lnk")
        with self.assertRaisesRegex(targets.Issue,links.FOREIGN):
            self.preview("demo")

    def test_detected_application_signature_and_identity_must_match(self):
        plan=self.preview()
        self.exe.write_bytes(b"changed fixture")
        with self.assertRaisesRegex(targets.Issue,targets.CHANGED):
            self.commit(plan)
        for field,bad in (("windows","absent"),("publisher","another publisher"),
                          ("publisherId","1"),("digest","")):
            self.checks.side_effect=lambda path:dict(self.proof(path),**{field:bad})
            with self.assertRaisesRegex(targets.Issue,targets.UNTRUSTED):
                self.preview()
        self.assertFalse(list(self.user.iterdir()))

    def test_ambiguous_multiple_installations_or_missing_app_not_ready(self):
        other=self.temp/"Other"
        alt=other/targets.PROGRAMS["edge"].relative
        alt.parent.mkdir(parents=True)
        alt.write_bytes(b"other")
        self.roots.return_value=(self.temp,other)
        with self.assertRaisesRegex(targets.Issue,targets.AMBIGUOUS):
            self.preview()
        self.roots.return_value=()
        with self.assertRaisesRegex(targets.Issue,targets.MISSING):
            self.preview()

    def test_directory_replacement_after_preview_stops_create(self):
        plan=self.preview()
        self.user.rename(self.temp/"Old")
        self.user.mkdir()
        with self.assertRaisesRegex(targets.Issue,targets.CHANGED):
            self.commit(plan)
        self.assertFalse(list(self.user.iterdir()))

    def test_signature_or_account_failure_at_commit_removes_only_own_staging(self):
        plan=self.preview()
        self.admin.return_value=1
        with self.assertRaisesRegex(targets.Issue,targets.SCOPE):
            self.commit(plan)
        self.admin.return_value=0
        with patch.object(targets,"guard",side_effect=[None,None,PermissionError()]),self.assertRaises(PermissionError):
            self.commit(plan)
        self.assertFalse(list(self.user.iterdir()))
        self.assertFalse(list(self.root.iterdir()))
        with patch.object(links,"_local_data",side_effect=OSError()),self.assertRaises(OSError):
            self.commit(plan)
        self.assertFalse(list(self.user.iterdir()))
        self.assertFalse(list(self.root.iterdir()))

    def test_real_local_login_view_uses_supported_labels(self):
        for filename in ("entry_review.py","entry_targets.py","startup_entries.py","ui/EntryReview.qml"):
            text=(Path(__file__).parent/filename).read_text(encoding="utf-8-sig")
            labels=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',text)
            self.assertFalse(set(labels)-set(ui_strings.LABELS))


class StartupFlow(Sandbox):
    def setUp(self):
        super().setUp()
        self.b=Backend()
        self.b._journal=OperationJournal(self.root/"Operations")
        self.b._startup_loaded=True
        self.b.navigate(2)
        self.submitted=self.enterContext(patch.object(self.b,"_submit",return_value=False))
        self.view=self.b.entryReview

    def immediate(self):
        return self.enterContext(patch("entry_review.QThreadPool.globalInstance")).return_value.start

    def test_real_queued_file_operations_and_explicit_cancel_and_account_bound_selection(self):
        def settled():
            for _ in range(400):
                if not self.view.info["loading"]:
                    break
                self.app.processEvents()
                time.sleep(.005)
            self.assertFalse(self.view.info["loading"])
        self.view.show()
        settled()
        self.view.edit("桌面")
        self.view.preview()
        settled()
        self.assertTrue(self.view.info["review"],self.view.info)
        self.view.confirm(False)
        self.assertFalse(list(self.user.iterdir()))
        self.view.preview()
        settled()
        self.view.confirm(True)
        self.view.confirm(True)
        self.assertFalse(self.b.requestClose())
        settled()
        self.assertTrue(self.view.info["saved"],self.view.info)
        self.assertTrue(self.b.requestClose())
        self.assertEqual(len(list(self.user.iterdir())),1)
        path=self.view.info["destination"]
        self.view.dismiss()
        self.submitted.assert_called_once_with("startup")
        row=dict(name=Path(path).name,path=path,command=path,account=self.sid,source="启动文件夹",kind="File",
                 scope="当前用户",manage=True,disabled=False,approval="registered")
        self.b._completed("startup",dict(items=[dict(row,account="other"),row]),"")
        self.assertEqual(self.b.startupIndex,1)
        self.assertTrue(self.b.startupCanChange)
        history,skipped=self.b._journal.list_entries()
        self.assertEqual((len(history),skipped),(1,0))
        self.assertEqual((history[0]["action"],history[0]["state"]),(links.CREATE,"完成"))

    def test_dismiss_during_read_discards_stale_result(self):
        pool=self.immediate()
        self.view.show()
        old=pool.call_args.args[0]
        self.view.dismiss()
        self.view.show()
        old.run()
        self.assertTrue(self.view.info["loading"])
        pool.call_args.args[0].run()
        self.view.preview()
        deferred=pool.call_args.args[0]
        self.view.dismiss()
        deferred.run()
        self.assertFalse(self.view.info["review"])
        self.assertFalse(list(self.user.iterdir()))

    def test_changed_input_or_inventory_drops_confirmation(self):
        self.immediate().side_effect=lambda job:job.run()
        self.view.show()
        self.view.preview()
        self.view.edit("different")
        self.view.confirm(True)
        self.assertFalse(list(self.user.iterdir()))
        self.view.preview()
        self.read.return_value=dict(items=[dict(name="Other",command=str(self.exe),disabled=True)],warnings=[])
        self.view.confirm(True)
        self.assertFalse(list(self.user.iterdir()))
        self.assertEqual(self.view.info["message"],links.DISABLED)
        self.assertEqual(self.b._journal.list_entries()[0][0]["state"],"失败")

    def test_failed_inventory_and_journal_block_writes(self):
        self.immediate().side_effect=lambda job:job.run()
        self.read.return_value=dict(items=[],warnings=["partial"])
        self.view.show()
        self.assertFalse(self.view.info["rows"])
        self.assertEqual(self.view.info["message"],links.INCOMPLETE)
        self.read.return_value=dict(items=[])
        self.view.reload()
        self.view.preview()
        with patch.object(self.b._journal,"start",side_effect=OSError()):
            self.view.confirm(True)
        self.assertFalse(list(self.user.iterdir()))
        self.assertEqual(self.view.info["message"],module.FAILED)

    def test_stale_account_between_read_and_preview_and_changes_while_saving(self):
        pool=self.immediate()
        self.view.show()
        pool.call_args.args[0].run()
        self.view.preview()
        pool.call_args.args[0].run()
        self.view.confirm(True)
        self.b.navigate(7)
        self.view.dismiss()
        self.assertTrue(self.view.active)
        self.assertEqual(self.b.page,2)
        with patch.object(desktop_account,"require_account",side_effect=PermissionError(desktop_account.BLOCKED)):
            pool.call_args.args[0].run()
        self.assertFalse(self.view.active)
        self.assertFalse(list(self.user.iterdir()))

    def test_no_actions_on_unsupported_inputs_or_another_modal(self):
        pool=self.immediate()
        self.b._pending=("other",)
        self.view.show()
        self.b._pending=None
        self.b.picker.request("open","",lambda f:None)
        self.view.show()
        self.b.picker.cancel()
        self.b._busy=True
        self.view.show()
        self.b._busy=False
        self.assertFalse(self.view.active)
        pool.assert_not_called()
