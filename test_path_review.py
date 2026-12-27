"""Test only synthetic PATH values and private, aborted Windows registry transactions."""
import re
import time
import unittest

from qt_app import Backend
import diagnostic_tools as tools
import ui_strings
from contextlib import contextmanager
from pathlib import Path
import os
import tempfile
from unittest.mock import patch
from uuid import uuid4
import winreg as reg

from PySide6.QtCore import QCoreApplication

import desktop_account as accounts
import path_review as paths
import user_registry as db
from operations import OperationJournal


@contextmanager
def fake_path(sid,raw,kind=reg.REG_EXPAND_SZ):
    """Inert private key, never the real Environment key, always rolled back."""
    prefix=r"Software\ClearSweepPathFixture-"+uuid4().hex
    location=prefix+r"\Sample"
    with db.Transaction(sid) as tx:
        @contextmanager
        def shared(account):
            if account!=sid:
                raise AssertionError("account")
            yield tx
        def allow(path,empty):
            return (path==prefix and empty) or path==location
        original=db._open
        def limited(root,path,options,access,*args):
            if access&reg.KEY_SET_VALUE and (root!=db.USER or path!=location):
                raise AssertionError("unexpected write")
            return original(root,path,options,access,*args)
        with (patch.object(db,"Transaction",side_effect=shared),
              patch.object(db,"_allow",side_effect=allow),patch.object(db,"_open",side_effect=limited),
              patch.object(db,"ENVIRONMENT",location),patch.object(db,"_finish",side_effect=AssertionError()),
              patch.object(paths,"_notify",return_value=True) as notification,patch.object(tx,"commit") as commits):
            tx.create(prefix,{})
            tx.create(location,{"Path":raw,"Other":"kept"})
            def change(value,newkind=kind):
                key=db._P()
                db._status(limited(db.USER,location,8,reg.KEY_SET_VALUE|db.NATIVE,
                                db.ct.byref(key),tx._active(),None))
                try:
                    reg.SetValueEx(key.value,"Path",0,newkind,value)
                finally:
                    reg.CloseKey(key.value)
            change(raw)
            read=paths.path_check.stored_path
            def current(tx,system,*,snapshot=False):
                if system:
                    return (r"C:\Windows",reg.REG_SZ,11) if snapshot else r"C:\Windows"
                return read(tx,system,snapshot=snapshot)
            with patch.object(paths.path_check,"stored_path",side_effect=current):
                yield tx,change,commits,notification
            with tx.open(location) as handle:
                assert db.read_string(handle,"Other")=="kept"
    try:
        with reg.OpenKey(db.USER,prefix):
            raise AssertionError("fixture was committed")
    except FileNotFoundError:
        pass


class Sandbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(self.root)))
        self.sid=accounts.require_account()
        self.enterContext(patch.object(paths.ct.windll.shell32,"IsUserAnAdmin",return_value=0))
        self.opened=self.enterContext(patch("os.startfile",side_effect=AssertionError("No real app launch")))
        self.journal=OperationJournal(self.root/"ClearSweep"/"Operations")
        self.test_folder=self.root/"Example 隔离"
        self.test_folder.mkdir()
        self.entry=str(self.test_folder)
        self.raw=";".join((self.entry,"","%UnknownToken%",self.entry,""))
        self.tx,self.change,self.commits,self.notices=self.enterContext(fake_path(self.sid,self.raw))

    def preview(self):
        return paths.preview(self.sid,paths.collect(self.sid),"u3")

    def apply(self):
        plan=self.preview()
        self.assertEqual(paths.commit(self.sid,self.journal,plan),paths.COMPLETED)
        return plan

    def recover(self):
        return paths.recovery(self.sid,self.journal,paths.collect(self.sid))


class PathChanges(Sandbox):
    def test_real_transacted_user_path_keeps_order_empty_strings_type_and_other_values(self):
        plan=self.apply()
        self.assertEqual(plan.after,self.entry+";;%UnknownToken%;")
        value=paths.collect(self.sid).user
        self.assertEqual((value.raw,value.kind),(plan.after,reg.REG_EXPAND_SZ))
        undo=self.recover()
        self.assertEqual(undo.index,3)
        self.assertEqual(paths.commit(self.sid,self.journal,undo),paths.RECOVERED)
        self.assertEqual(paths.collect(self.sid).user.raw,self.raw)
        history,skipped=self.journal.list_entries()
        self.assertEqual(skipped,0)
        self.assertEqual(len(history),2)
        self.assertTrue(all(r["group"]==undo.backup and r["state"]=="完成" for r in history))
        self.assertFalse(any(self.entry in str(v) for row in history for v in row.values()))
        file=paths._record(paths._folder(self.journal),undo.backup)
        data=file.read_bytes()
        self.assertNotIn(self.entry.encode("utf-8"),data)
        self.assertNotIn(self.entry.encode("utf-16-le"),data)
        self.assertEqual(self.commits.call_count,2)
        self.assertEqual(self.notices.call_count,2)
        with self.assertRaisesRegex(paths.Issue,paths.NO_BACKUP):
            self.recover()

    def test_changing_raw_value_kind_stamp_or_removed_directory_stops_write(self):
        plan=self.preview()
        self.change(self.raw,reg.REG_SZ)
        with self.assertRaisesRegex(paths.Issue,paths.CHANGED):
            paths.commit(self.sid,self.journal,plan)
        self.change(self.raw)
        plan=self.preview()
        self.change(self.raw+";other")
        with self.assertRaisesRegex(paths.Issue,paths.CHANGED):
            paths.commit(self.sid,self.journal,plan)
        self.assertTrue(paths.collect(self.sid).user.raw.endswith(";other"))
        self.change(self.raw)
        plan=self.preview()
        self.test_folder.rmdir()
        with self.assertRaises(paths.Issue):
            paths.commit(self.sid,self.journal,plan)
        self.commits.assert_not_called()
        self.notices.assert_not_called()

    def test_registry_method_rejects_injection_modification_and_invented_stamp(self):
        plan=self.preview()
        invalid=(plan.after+";extra","",plan.after+"extra",self.raw+";no-such",self.raw)
        for target in invalid:
            with self.subTest(target=target),self.assertRaises(ValueError):
                self.tx.replace_path(self.raw,target,plan.current.kind,plan.current.revision)
        with self.assertRaises(ValueError):
            self.tx.replace_path(self.raw,plan.after,plan.current.kind,plan.current.revision-1)
        self.assertEqual(paths.collect(self.sid).user.raw,self.raw)
        self.commits.assert_not_called()

    def test_partial_results_system_entries_ambiguous_quotes_and_unknown_expansions_never_writable(self):
        original=paths.path_check.stored_path
        def values(tx,system,**kw):
            if system:
                raise PermissionError()
            return original(tx,system,**kw)
        with patch.object(paths.path_check,"stored_path",side_effect=values):
            result=paths.collect(self.sid)
            self.assertTrue(result.partial)
            self.assertFalse(any(row.writable for row in result.rows))
            with self.assertRaises(paths.Issue):
                paths.preview(self.sid,result,"u3")
            with self.assertRaises(paths.Issue):
                paths.recovery(self.sid,self.journal,result)
        values=paths.collect(self.sid)
        for key in ("s0","u0","u1","u2","u4","x"):
            with self.assertRaises(paths.Issue):
                paths.preview(self.sid,values,key)
        self.change('";"'+self.raw)
        self.assertFalse(any(row.writable for row in paths.collect(self.sid).rows))
        self.commits.assert_not_called()

    def test_same_directory_different_spelling_or_scope_and_expansions(self):
        self.change(self.entry+";"+self.entry.upper()+";%LOCALAPPDATA%\\Example 隔离;"+self.entry)
        sample=paths.collect(self.sid)
        paths_only=[r for r in sample.rows if not r.system]
        self.assertEqual([r.writable for r in paths_only],[False,False,False,True])
        self.assertEqual(paths_only[2].expanded,self.entry)
        self.change(self.entry+";%LOCALAPPDATA%\\Example 隔离",reg.REG_SZ)
        self.assertEqual(paths.collect(self.sid).rows[-1].state,paths.VARIABLE)
        both=paths.analyze(paths.Value(self.entry,reg.REG_SZ,1),paths.Value(self.entry,reg.REG_SZ,2))
        self.assertEqual(both[-1].repeat,"s0")
        self.assertFalse(both[-1].writable)

    def test_backup_io_failure_readonly_and_changed_account_block_removal(self):
        plan=self.preview()
        with patch.object(paths.config_history,"_local_data",side_effect=OSError()),self.assertRaisesRegex(paths.Issue,paths.NO_LOG):
            paths.commit(self.sid,self.journal,plan)
        with patch.object(accounts,"require_account",side_effect=PermissionError()),self.assertRaises(PermissionError):
            paths.commit(self.sid,self.journal,plan)
        with patch.object(paths.ct.windll.shell32,"IsUserAnAdmin",return_value=1),self.assertRaises(paths.Issue):
            paths.commit(self.sid,self.journal,plan)
        self.assertEqual(paths.collect(self.sid).user.raw,self.raw)
        self.commits.assert_not_called()

    def test_corrupt_backup_wrong_identity_modified_after_value_and_restore_race(self):
        plan=self.apply()
        undo=self.recover()
        file=paths._record(paths._folder(self.journal),undo.backup)
        original=file.read_bytes()
        file.write_bytes(original[:-1])
        with self.assertRaisesRegex(paths.Issue,paths.DAMAGED):
            self.recover()
        with self.assertRaisesRegex(paths.Issue,paths.DAMAGED):
            paths.commit(self.sid,self.journal,undo)
        file.write_bytes(original)
        self.change(plan.after+";later")
        with self.assertRaisesRegex(paths.Issue,paths.NO_BACKUP):
            self.recover()
        with self.assertRaisesRegex(paths.Issue,paths.CHANGED):
            paths.commit(self.sid,self.journal,undo)
        self.assertEqual(self.commits.call_count,1)
        self.assertEqual(paths.collect(self.sid).user.raw,plan.after+";later")

    def test_sequential_restore_and_notification_failure(self):
        self.change(";".join([self.entry]*3))
        for _ in range(2):
            selected=paths.preview(self.sid,paths.collect(self.sid),"u1")
            paths.commit(self.sid,self.journal,selected)
        self.notices.return_value=False
        for n in (2,3):
            undo=self.recover()
            self.assertEqual(paths.commit(self.sid,self.journal,undo),paths.NOTIFY)
            self.assertEqual(paths.collect(self.sid).user.parts,[self.entry]*n)
        self.assertEqual(self.commits.call_count,4)

    def test_uncertain_readback_keeps_recoverable_backup_and_pending_record(self):
        plan=self.preview()
        self.commits.side_effect=lambda:self.change(plan.after+";other")
        with self.assertRaisesRegex(paths.Issue,paths.UNCONFIRMED):
            paths.commit(self.sid,self.journal,plan)
        self.assertEqual(self.journal.list_entries()[0][0]["state"],"待核对")
        self.assertEqual(len(list(paths._folder(self.journal).glob("*.cspath"))),1)
        self.notices.assert_not_called()


class PathView(Sandbox):
    def setUp(self):
        super().setUp()
        self.b=Backend()
        self.b._journal=self.journal
        self.manager=self.b.configuration
        self.view=self.manager.paths

    def pool(self):
        return self.enterContext(patch("diagnostic_tools.QThreadPool.globalInstance")).return_value.start

    def test_info_has_a_valid_qt_notify_signal_in_each_subclass(self):
        for section in self.manager.sections.values():
            meta=section.metaObject()
            field=meta.property(meta.indexOfProperty("info"))
            self.assertTrue(field.hasNotifySignal())
            self.assertEqual(bytes(field.notifySignal().methodSignature()),b"changed()")
            self.assertGreaterEqual(field.notifySignalIndex(),0)

    def test_no_implicit_write_cancel_refresh_filter_and_original_undo_selection(self):
        self.pool().side_effect=lambda job:job.run()
        self.manager.open("path")
        self.assertEqual((self.b.page,self.b.maintenanceMode),(7,9))
        self.view.select("u3")
        self.view.preview(False)
        self.assertTrue(self.view.info["review"])
        self.view.confirm(False)
        self.commits.assert_not_called()
        self.view.preview(False)
        self.b.refresh()
        self.view.confirm(True)
        self.commits.assert_not_called()
        self.view.scope(True)
        self.view.preview(True)
        self.assertFalse(self.view.info["review"])
        self.view.scope(False)
        self.view.filter("Example",True)
        self.view.select("u3")
        self.view.preview(False)
        self.view.confirm(True)
        self.assertEqual(self.commits.call_count,1)
        self.view.preview(True)
        info=self.view.info
        self.assertTrue(info["preview"]["restore"])
        self.assertEqual(info["selected"]["number"],4)
        self.assertEqual(info["selected"]["raw"],self.entry)
        self.view.confirm(True)
        self.assertEqual(self.commits.call_count,2)
        self.assertEqual(paths.collect(self.sid).user.raw,self.raw)
        self.b.openMaintenance(1)
        self.assertFalse(self.view.info["rows"])

    def test_stale_work_does_not_reopen_after_navigation_and_close_waits_for_writes(self):
        pool=self.pool()
        self.manager.open("path")
        stale=pool.call_args.args[0]
        self.b.navigate(0)
        self.manager.open("path")
        stale.run()
        self.assertTrue(self.view.loading)
        pool.call_args.args[0].run()
        self.view.select("u3")
        self.view.preview(False)
        pool.call_args.args[0].run()
        self.view.confirm(True)
        save=pool.call_args.args[0]
        self.assertTrue(self.b.busy)
        self.assertFalse(self.b.requestClose())
        self.b.navigate(0)
        self.assertEqual(self.b.page,7)
        self.view.confirm(True)
        self.assertIs(pool.call_args.args[0],save)
        save.run()
        self.assertFalse(self.b.busy)
        self.assertTrue(self.b.requestClose())
        self.assertEqual(self.commits.call_count,1)

    def test_real_qt_queued_response_and_native_dialog_explicit(self):
        fixture=paths.collect(self.sid)
        with patch.object(paths,"collect",return_value=fixture),patch.object(paths,"properties") as properties:
            self.manager.open("path")
            for _ in range(500):
                if not self.view.loading:
                    break
                self.app.processEvents()
                time.sleep(.002)
            self.assertEqual(self.view.info["count"],5)
            properties.assert_not_called()
            self.view.properties()
            properties.assert_called_once_with(self.sid)
        self.commits.assert_not_called()

    def test_terms(self):
        for name in ("diagnostic_tools.py","path_review.py","ui/ConfigurationTools.qml","ui/PathReviewPage.qml"):
            text=(Path(__file__).parent/name).read_text(encoding="utf-8-sig")
            labels=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',text)
            self.assertFalse(set(labels)-set(ui_strings.LABELS))
