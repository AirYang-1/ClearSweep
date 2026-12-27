"""Windows transaction and dialog tests. No live Shell key is written or committed."""
import ctypes as ct
from pathlib import Path
import os
import re
import tempfile
import unittest
from test_entry_review import Sandbox
from operations import OperationJournal
from qt_app import Backend
import entry_targets as targets
import ui_strings
import path_check as checks
from contextlib import contextmanager
from uuid import uuid4
import winreg as reg
from unittest.mock import patch
import user_registry as u
import desktop_entries as d


@contextmanager
def fixture(sid):
    """Use a disposable private prefix inside a real transaction. Commit is always intercepted."""
    test=r"Software\ClearSweepDesktopFixture-"+uuid4().hex
    with u.Transaction(sid) as tx:
        @contextmanager
        def shared(account):
            if account!=sid:
                raise AssertionError("account")
            yield tx
        original=u._allow
        menu=test+r"\DesktopBackground\shell"
        apps=test+r"\App Paths"
        parents=(test+r"\DesktopBackground",menu,apps)
        def allow(path,empty):
            if path==test:
                return empty
            return path.startswith(test+"\\") and original(path,empty)
        with patch.object(u,"MENU",menu),patch.object(u,"APPS",apps),patch.object(u,"BASES",parents),\
             patch.object(u,"_allow",side_effect=allow),patch.object(u,"Transaction",side_effect=shared),\
             patch.object(tx,"commit") as commit,patch.object(u,"_finish",side_effect=AssertionError),\
             patch.object(d.ct.windll.shell32,"SHChangeNotify"),patch.object(d.path_check,"occupied",return_value=False):
            tx.create(test,{})
            yield tx,commit
    try:
        with reg.OpenKey(u.USER,test):
            raise AssertionError("transient testing key escaped the transaction")
    except FileNotFoundError:
        pass


class DesktopCases(Sandbox):
    def setUp(self):
        super().setUp()
        self.tx,self.writes=self.enterContext(fixture(self.sid))

    def selected(self,mode):
        return next(r for r in d.collect(mode,self.sid) if r.app.key=="edge")

    def prepare(self,mode,note=None):
        item=self.selected(mode)
        return d.preview(mode,"edge",note if note is not None else item.note,self.sid,item)

    def add(self,mode,note=None):
        plan=self.prepare(mode,note)
        d.commit(plan,self.sid)
        return plan

    def test_native_menu_create_and_revoke_only_exact_owned_argument_free_key(self):
        plan=self.prepare("menu","日本語")
        self.writes.assert_not_called()
        self.assertEqual(d.commit(plan,self.sid),d.ADDED)
        with self.tx.open(plan.path) as key:
            self.assertEqual(u.read_string(key,"MUIVerb"),"ClearSweep · Microsoft Edge [日本語]")
            self.assertEqual(reg.QueryInfoKey(key)[:2],(1,4))
        with self.tx.open(plan.path+r"\command") as key:
            self.assertEqual(u.read_string(key,""),'"'+str(self.exe)+'"')
        removal=self.prepare("menu")
        self.assertEqual(removal.action,"remove-desktop-menu")
        self.assertEqual(d.commit(removal,self.sid),d.REMOVED)
        with self.tx.open(u.MENU) as parent:
            self.assertIsNone(parent)
        self.assertTrue(self.exe.is_file())
        self.assertEqual(self.writes.call_count,2)

    def test_alias_uses_default_only_and_keeps_preexisting_parent(self):
        self.tx.create(u.APPS,{})
        plan=self.add("alias","work-1")
        self.assertTrue(plan.path.endswith(r"\cs-work-1.exe"))
        with self.tx.open(plan.path) as handle:
            self.assertEqual(reg.QueryInfoKey(handle)[:2],(0,2))
            self.assertEqual(u.read_string(handle,""),str(self.exe))
            self.assertIsNone(u.read_string(handle,"Path"))
        self.exe.unlink()
        old=self.prepare("alias")
        self.assertEqual(old.item.ownership.app.path,self.exe)
        self.assertEqual(d.commit(old,self.sid),d.REMOVED)
        with self.tx.open(u.APPS) as parent:
            self.assertEqual(reg.QueryInfoKey(parent)[:2],(0,0))

    def test_unrelated_alias_and_parent_kept_on_revoke(self):
        self.add("alias")
        other=u.APPS+r"\cs-other.exe"
        self.tx.create(other,{"":"other"})
        d.commit(self.prepare("alias"),self.sid)
        with self.tx.open(other) as handle:
            self.assertEqual(u.read_string(handle,""),"other")

    def test_write_failure_before_command_never_reaches_commit(self):
        plan=self.prepare("menu")
        create=self.tx.create
        def fail_command(path,values):
            if path.endswith(r"\command"):
                raise PermissionError()
            create(path,values)
        with patch.object(self.tx,"create",side_effect=fail_command),self.assertRaises(PermissionError):
            d.commit(plan,self.sid)
        self.writes.assert_not_called()

    def test_transaction_rejects_cross_scope_nonstandard_keys_and_existing_keys(self):
        for leaf in (r"Other\Product",r"Other\App Paths\cmd.exe",
                     u.APPS+r"\cmd.exe",u.APPS+r"\cs-..\a.exe",u.MENU+r"\ClearSweep.App.edge\data"):
            with self.subTest(leaf=leaf),self.assertRaises(ValueError):
                self.tx.create(leaf,{"":"data"})
        self.tx.create(u.APPS,{})
        with self.assertRaises(FileExistsError):
            self.tx.create(u.APPS,{})
        with self.assertRaises(ValueError):
            self.tx.remove(u.APPS,{"":"data"})
        self.writes.assert_not_called()

    def test_foreign_content_preserved_and_replaced_app_blocked(self):
        plan=self.prepare("alias")
        self.tx.create(u.APPS,{})
        self.tx.create(plan.path,{"":"unrelated"})
        with self.assertRaisesRegex(targets.Issue,d.BUSY):
            d.commit(plan,self.sid)
        with self.tx.open(plan.path) as key:
            self.assertEqual(u.read_string(key,""),"unrelated")
        plan=self.prepare("menu")
        self.exe.write_bytes(b"changed")
        with self.assertRaisesRegex(targets.Issue,targets.CHANGED):
            d.commit(plan,self.sid)
        self.writes.assert_not_called()

    def test_damaged_marker_wrong_account_or_foreign_child_kept(self):
        menu=self.add("menu")
        owned=self.prepare("menu")
        with self.assertRaises(targets.Issue):
            d._owned(self.tx,menu.path,"menu",self.sid+"-1")
        path=menu.path+r"\command"
        self.tx.remove(path,{"":'"'+str(self.exe)+'"'})
        self.tx.create(path,{"":"other"})
        self.assertEqual(self.selected("menu").reason,d.DAMAGED)
        with self.assertRaisesRegex(targets.Issue,targets.CHANGED):
            d.commit(owned,self.sid)
        with self.tx.open(path) as child:
            self.assertEqual(u.read_string(child,""),"other")
        self.assertEqual(self.writes.call_count,1)

    def test_same_name_reappears_after_preview_does_not_get_overwritten(self):
        old=self.prepare("menu")
        self.add("menu")
        with self.assertRaisesRegex(targets.Issue,targets.CHANGED):
            d.commit(old,self.sid)
        delete=self.prepare("menu")
        d.commit(delete,self.sid)
        self.add("menu")
        with self.assertRaisesRegex(targets.Issue,targets.CHANGED):
            d.commit(delete,self.sid)
        self.assertEqual(self.writes.call_count,3)

    def test_only_the_account_that_reviewed_the_change_can_commit(self):
        plan=self.prepare("alias")
        with patch.object(targets.desktop_account,"require_account",side_effect=PermissionError()),self.assertRaises(PermissionError):
            d.commit(plan,self.sid)
        self.admin.return_value=1
        with self.assertRaisesRegex(targets.Issue,targets.SCOPE):
            d.commit(plan,self.sid)
        self.writes.assert_not_called()

    def test_alias_occupied_by_local_file_or_unknown_search_path(self):
        plan=self.prepare("alias","work")
        checks.occupied.return_value=True
        with self.assertRaisesRegex(targets.Issue,d.BUSY):
            d.commit(plan,self.sid)
        checks.occupied.side_effect=OSError()
        with self.assertRaisesRegex(targets.Issue,d.UNSURE):
            self.prepare("alias","elsewhere")
        self.writes.assert_not_called()

    def test_invalid_names_and_user_supplied_commands_rejected_before_lookup(self):
        for note in ("","EDGE",".","a.exe","a/b","c:d","a\\b","%x%","1","a"*17,"  ","x\n","--arg","名称",None):
            with self.subTest(note=note),self.assertRaises(targets.Issue):
                d.name("alias","edge",note)
        for mode,key,label in (("menu","custom","ok"),("other","edge","ok"),("menu","edge","& cmd")):
            with self.assertRaises(targets.Issue):
                d._key(mode,key,label)

    def test_ui_cancel_confirm_reload_switch_and_terminal_gates(self):
        b=Backend()
        b._journal=OperationJournal(self.root/"Operations")
        view=b.entryReview
        queue=self.enterContext(patch("entry_review.QThreadPool.globalInstance"))
        queue.return_value.start.side_effect=lambda job:job.run()
        view.showDesktop("other")
        self.assertFalse(view.active)
        view.showDesktop("menu")
        self.assertEqual(view.info["mode"],"menu")
        view.preview()
        view.switchDesktop("alias")
        self.assertEqual(view.info["mode"],"menu")
        view.confirm(False)
        self.writes.assert_not_called()
        view.switchDesktop("alias")
        view.edit("work")
        view.preview()
        view.terminal()
        view.confirm(True)
        self.assertTrue(view.info["saved"],view.info)
        self.assertEqual(view.info["entryName"],"cs-work")
        view.dismiss()
        view.showDesktop("alias")
        self.assertTrue(view.info["remove"])
        view.edit("different")
        self.assertEqual(view.info["note"],"work")
        view.preview()
        view.confirm(True)
        self.assertTrue(view.info["saved"])
        view.dismiss()
        rows,errors=b._journal.list_entries()
        self.assertEqual(errors,0)
        self.assertEqual(sorted(r["action"] for r in rows),["add-desktop-alias","remove-desktop-alias"])
        self.assertTrue(all(r["state"]=="完成" for r in rows))
        self.assertEqual(self.writes.call_count,2)

    def test_no_write_on_missing_log_or_stale_preview(self):
        b=Backend()
        queue=self.enterContext(patch("entry_review.QThreadPool.globalInstance"))
        queue.return_value.start.side_effect=lambda job:job.run()
        view=b.entryReview
        view.showDesktop("menu")
        view.preview()
        with patch.object(b._journal,"start",side_effect=OSError()):
            view.confirm(True)
        self.assertTrue(view.info["warning"])
        view.preview()
        view.edit("later")
        view.confirm(True)
        self.writes.assert_not_called()
        view.dismiss()

    def test_terminal_is_only_the_packaged_app_without_arguments(self):
        with patch("os.startfile") as launch:
            d.terminal(self.sid)
            launch.assert_called_once_with(d.TERMINAL)
            launch.side_effect=OSError()
            with self.assertRaisesRegex(targets.Issue,d.NO_TERMINAL):
                d.terminal(self.sid)

    def test_same_program_and_alias_may_be_removed_even_if_replaced_on_disk(self):
        self.add("alias")
        self.exe.write_bytes(b"new app")
        self.checks.reset_mock()
        self.assertEqual(d.commit(self.prepare("alias"),self.sid),d.REMOVED)
        self.checks.assert_not_called()
        self.assertEqual(self.exe.read_bytes(),b"new app")

    def test_record_uncertain_outcome_on_failed_commit_readback(self):
        original=self.tx.commit
        def commit():
            original()
            self.tx.open=unittest.mock.Mock(side_effect=OSError())
        self.tx.commit=commit
        plan=self.prepare("menu")
        with self.assertRaisesRegex(targets.Issue,d.UNKNOWN):
            d.commit(plan,self.sid)
        self.assertEqual(self.writes.call_count,1)


class Paths(unittest.TestCase):
    def test_unresolved_paths_are_never_probed_or_exposed(self):
        with patch.dict(os.environ,EXAMPLE_PRIVATE="hidden",USERPROFILE=r"D:\User"):
            self.assertEqual(checks.expand("%EXAMPLE_PRIVATE%"),"%EXAMPLE_PRIVATE%")
            self.assertEqual(checks.expand(r"%USERPROFILE%\Tools"),r"D:\User\Tools")
        with patch.object(Path,"lstat",side_effect=AssertionError()) as probe:
            for value in (r"\\example\folder",r"relative","",r"%UNKNOWN%\bin",r"C:\a\..\b",r"C:\nul",r"C:\x:y"):
                with self.subTest(value=value),self.assertRaises(ValueError):
                    checks.local_directory(value)
        probe.assert_not_called()

    def test_missing_path_and_native_alias_conflict(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            self.assertEqual(checks.local_directory('"'+temp+'"'),root)
            self.assertIsNone(checks.local_directory(str(root/"unknown")))
            with patch.object(checks,"search_folders",return_value=(root,)):
                self.assertFalse(checks.occupied(None,"cs-work"))
                for ext in ("cmd","lnk","exe"):
                    file=root/("CS-work."+ext)
                    file.write_bytes(b"No app")
                    self.assertTrue(checks.occupied(None,"cs-work"))
                    file.unlink()

    def test_link_must_match_the_windows_account_and_native_shared_view(self):
        def check(root,name,view,value,kind=reg.REG_LINK):
            data=value.encode("utf-16-le")
            def query(h,n,r,k,raw,size):
                k._obj.value=kind
                size._obj.value=len(data)
                ct.memmove(raw,data,len(data))
                return 0
            with patch.object(u,"_query",side_effect=query):
                return u._link(0,root,name,"test-user",view)
        machine="\\Registry\\Machine\\"+u.APPS
        classes=r"\Registry\User\test-user_Classes"
        self.assertTrue(check(u.USER,r"Software\Classes",u.NATIVE,classes))
        self.assertTrue(check(u.MACHINE,u.APPS,u.WOW,machine))
        for args in ((u.USER,r"Software\Classes",u.NATIVE,classes+"2"),(u.MACHINE,u.APPS,u.NATIVE,machine),
                     (u.USER,u.APPS,u.WOW,machine),(u.MACHINE,u.APPS,u.WOW,machine,reg.REG_SZ)):
            with self.assertRaises(ValueError):
                check(*args)

    def test_local_junction_loop_and_unc_target_blocked(self):
        from types import SimpleNamespace
        import stat
        junction=SimpleNamespace(st_file_attributes=0x400,st_reparse_tag=stat.IO_REPARSE_TAG_MOUNT_POINT)
        normal=SimpleNamespace(st_file_attributes=16,st_mode=stat.S_IFDIR)
        with patch.object(Path,"lstat",lambda path:normal if str(path)==path.anchor else junction):
            for remote in (r"\\?\UNC\example\remote",r"\\?\C:\loop"):
                with patch("os.readlink",return_value=remote),self.assertRaises(ValueError):
                    checks.local_directory(r"C:\loop")

    def test_terms(self):
        for name in ("desktop_entries.py","entry_review.py","ui/EntryReview.qml","ui/MaintenancePage.qml"):
            text=(Path(__file__).parent/name).read_text(encoding="utf-8-sig")
            labels=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',text)
            self.assertFalse(set(labels)-set(ui_strings.LABELS))
