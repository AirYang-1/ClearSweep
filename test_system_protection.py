"""No real restoration, elevation, backup or restore point creation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from bridge_client import invoke, UnverifiedResult
from operations import OperationJournal
import system_protection as sr
from qt_app import Backend


def point(n=4, title="Example"):
    return dict(title=title,sequence=n,kind=12,time="2026-12-27 10:24:58")


def report(account,action=sr.READ,request="",state="ready",rows=None):
    rows=[] if rows is None else rows
    return dict(account=account,action=action,request=request,state=state,rows=rows,
                total=len(rows),sequence=rows[0]["sequence"] if state=="created" else 0)


def response(data):
    return subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=data)),"")


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.sid="S-1-5-21-1-1-1-1024"
        self.request=uuid4().hex
        self.payload=dict(desktopSid=self.sid,request=self.request)
        self.new=point(42,sr.label(self.request))
        self.valid=report(self.sid,sr.CREATE,self.request,"created",[self.new,point(40)])

    def test_read_states_and_identifier_must_agree(self):
        for state in sr.READ_STATES:
            allowed=report(self.sid,state=state)
            self.assertTrue(sr.valid_report(allowed,sr.READ,dict(desktopSid=self.sid,request="")))
        self.assertFalse(sr.valid_request(sr.CREATE,"0"*32))
        self.assertFalse(sr.valid_request(sr.READ,self.request))
        self.assertFalse(sr.valid_request(sr.INSPECT,self.request.upper()+"!"))
        self.assertFalse(sr.valid_report(dict(self.valid,state="ready",sequence=0),sr.CREATE,self.payload))
        self.assertFalse(sr.valid_report(dict(self.valid,state="cancelled",sequence=0),sr.CREATE,self.payload))
        self.assertTrue(sr.valid_report(self.valid,sr.CREATE,self.payload))

    def test_inconsistent_or_extra_fields_do_not_confirm_creation(self):
        for change in (dict(account="another"),dict(action=sr.INSPECT),dict(request=""),dict(state="unverified"),
                       dict(sequence=99),dict(sequence=0),dict(sequence=True),dict(total=-1),dict(total=True),
                       dict(total=100),dict(total=1025),dict(added=1),dict(state=[]),dict(rows=[{}])):
            self.assertFalse(sr.valid_report(dict(self.valid,**change),sr.CREATE,self.payload),change)
        for change in (dict(title="foreign"),dict(title=None),dict(time="2026-02-31 01:01:01"),
                       dict(sequence=40),dict(kind=3.0),dict(time=None),dict(kind=-1),dict(path="D:/user")):
            bad=dict(self.valid,rows=[dict(self.new,**change),point(40)])
            self.assertFalse(sr.valid_report(bad,sr.CREATE,self.payload),change)
        for title in ("\u202eexample","a\nb","a"*201,sr.label(self.request)):
            bad=dict(self.valid,rows=[self.new,point(40,title)])
            self.assertFalse(sr.valid_report(bad,sr.CREATE,self.payload))

    def test_only_complete_bounded_pages_are_accepted(self):
        rows=[point(i) for i in range(100,76,-1)]
        data=report(self.sid,sr.INSPECT,self.request,rows=rows)
        self.assertTrue(sr.valid_report(dict(data,total=780),sr.INSPECT,self.payload))
        self.assertFalse(sr.valid_report(dict(data,total=780,rows=rows+[point(1)]),sr.INSPECT,self.payload))
        self.assertFalse(sr.valid_report(dict(data,total=780,rows=rows[:-1]),sr.INSPECT,self.payload))

    def test_bridge_rechecks_account_and_disallows_unbound_messages(self):
        with patch("bridge_client.subprocess.run",return_value=response(self.valid)) as run, \
                patch("bridge_client.require_account",return_value=self.sid) as check:
            result=invoke(sr.CREATE,request=self.request,expectedAccount=self.sid)
            self.assertEqual(check.call_count,2)
            self.assertEqual(result["message"],sr.STATUS["created"])
            self.assertIsNone(run.call_args.kwargs["timeout"])
            run.return_value=response(dict(self.valid,sequence=4))
            with self.assertRaises(UnverifiedResult):
                invoke(sr.CREATE,request=self.request,expectedAccount=self.sid)
            run.reset_mock()
            with self.assertRaises(RuntimeError):
                invoke(sr.CREATE,request="")
            run.assert_not_called()
            run.return_value=response(report(self.sid,state="denied"))
            self.assertEqual(invoke(sr.READ,request="")["state"],"denied")
            self.assertLessEqual(run.call_args.kwargs["timeout"],30)
            check.side_effect=[self.sid,PermissionError("identity changed")]
            with self.assertRaises(PermissionError):
                invoke(sr.READ,request="")

    def test_history_does_not_keep_the_list_or_claim_a_system_backup(self):
        with tempfile.TemporaryDirectory() as root:
            journal=OperationJournal(Path(root))
            for state,expected in (("created","完成"),("cancelled","已取消"),("unchanged","待核对"),
                                   ("unknown","待核对"),("policy","失败"),("partial","失败"),("failed","失败")):
                data=report(self.sid,sr.CREATE,self.request,state,[self.new,point(5,"private old title")] if state=="created" else [])
                data["message"]=sr.status(data)
                row=journal.start(sr.CREATE,dict(request=self.request,expectedAccount=self.sid),dict(name="unrelated app"),"old group")
                row=journal.complete(row,data,"")
                self.assertEqual(row["state"],expected)
                self.assertEqual(row["group"],row["id"])
                self.assertEqual(row["app"],sr.label(self.request))
                self.assertNotIn("private old title",json.dumps(row))
                self.assertEqual(row["version"],"#42" if state=="created" else "")
                self.assertEqual(row["items"],[])
            loaded,skipped=journal.list_entries()
            self.assertEqual((len(loaded),skipped),(7,0))

    def test_query_or_write_status_never_implies_protection_is_off(self):
        self.assertNotEqual(sr.status(report(self.sid)),sr.STATUS["policy"])
        self.assertNotEqual(sr.status(report(self.sid,sr.INSPECT,self.request,"denied")),sr.STATUS["denied"])
        for state in sr.CREATE_STATES|{"cancelled"}:
            self.assertFalse(sr.view(dict(state=state,action=sr.CREATE),True)["canCreate"])
        self.assertFalse(sr.view(dict(state="ready",action=sr.READ),False)["canCreate"])


class SystemRecoveryTests(unittest.TestCase):
    def setUp(self):
        b=self.b=Backend()
        b._build=dict(b._build,channel="development")
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        b._journal=OperationJournal(Path(t.name)/"Operations")
        b._page=5
        b._target=dict(name="Unrelated")
        self.sid=b._session.process
        self.prompts=[]
        b.confirmation.connect(lambda title,message:self.prompts.append((title,message)))
        for item in (patch.object(sys,"frozen",True,create=True),patch.dict(os.environ,CLEARSWEEP_HOST=r"D:\Apps\ClearSweep.exe"),
                     patch("ctypes.windll.shell32.IsUserAnAdmin",return_value=False)):
            item.start()
            self.addCleanup(item.stop)
        pool=patch("qt_app.QThreadPool.globalInstance")
        self.pool=pool.start().return_value
        self.addCleanup(pool.stop)

    def job(self,action):
        task=self.pool.start.call_args[0][0]
        self.assertEqual(task.action,action)
        self.assertEqual(task.payload["expectedAccount"],self.sid)
        return task

    def finish(self,task,state,rows=None):
        data=report(self.sid,task.action,task.payload["request"],state,rows)
        data["message"]=sr.status(data)
        task.signals.done.emit(task.action,data,"")

    def open(self,state="denied"):
        self.b._recovery_only=True
        self.b.showSystemProtection(True)
        self.finish(self.job(sr.READ),state)

    def test_only_in_recovery_and_no_automatic_uac(self):
        b=self.b
        b.showSystemProtection(True)
        self.pool.start.assert_not_called()
        self.open()
        self.assertTrue(b.systemProtection["canInspect"])
        self.assertEqual(self.prompts,[])
        b.refresh()
        self.finish(self.job(sr.READ),"ready")
        self.assertTrue(b.systemProtection["canCreate"])
        self.assertFalse(b.systemProtection["canInspect"])
        self.assertEqual(self.prompts,[])
        self.assertFalse(b._journal.root.exists())
        self.assertFalse(b._submit(sr.CREATE,request=uuid4().hex))

    def test_no_submit_after_cancel_switch_or_account_change(self):
        b=self.b
        self.open()
        for create in (False,True):
            b.requestSystemProtection(create)
            self.assertIn("当前桌面账户",self.prompts[-1][1])
            b.cancel()
            self.assertFalse(b._pending)
            self.assertFalse(b._protection_approval)
        b.requestSystemProtection(True)
        b.showSystemProtection(False)
        b.accept()
        self.assertEqual(self.pool.start.call_count,1)
        self.open("ready")
        b.requestSystemProtection(True)
        with patch("desktop_account.require_account",side_effect=PermissionError()):
            b.accept()
        self.assertIsNone(b._protection_approval)
        self.assertEqual(self.pool.start.call_count,2)
        self.assertFalse(b._journal.root.exists())

    def test_discard_late_protected_list_when_leaving_and_forget_titles(self):
        b=self.b
        self.open()
        b.requestSystemProtection(False)
        b.accept()
        task=self.job(sr.INSPECT)
        b.navigate(0)
        self.finish(task,"ready",[point(4,"sensitive")])
        self.assertEqual(b.systemProtection["rows"],[])
        self.assertFalse(b.systemProtection["active"])
        self.assertFalse(b._journal.root.exists())

    def test_created_status_and_history_are_independent_of_previous_app(self):
        b=self.b
        self.open()
        b.requestSystemProtection(True)
        b.accept()
        task=self.job(sr.CREATE)
        name=sr.label(task.payload["request"])
        self.assertIn(name,self.prompts[-1][1])
        b.requestSystemProtection(True)
        self.assertEqual(len(self.prompts),1)
        self.finish(task,"created",[point(99,name),point(4,"private title")])
        self.assertEqual(b.systemProtection["newSequence"],99)
        self.assertFalse(b.systemProtection["canCreate"])
        self.assertNotIn("private title",next(b._journal.root.iterdir()).read_text("utf-8"))
        b.setHistoryView("",False,"")
        self.assertFalse(b.systemProtection["active"])

    def test_interrupted_creation_locks_retry_and_leaves_unverified_history(self):
        b=self.b
        self.open()
        b.requestSystemProtection(True)
        b.accept()
        task=self.job(sr.CREATE)
        with patch("qt_app.native",side_effect=RuntimeError("interrupted")):
            task.run()
        self.assertEqual(b.systemProtection["state"],"error")
        self.assertFalse(b.systemProtection["canCreate"])
        self.assertEqual(b._journal.list_entries()[0][0]["state"],"待核对")

    def test_only_machine_host_can_authorize_and_windows_entry_is_fixed(self):
        b=self.b
        self.open()
        with patch.dict(os.environ,CLEARSWEEP_HOST=""),patch("windows_tools.os.startfile") as start:
            for create in (False,True):
                b.requestSystemProtection(create)
            self.assertFalse(b._pending)
            b.openSystemProtection()
            self.assertEqual(Path(start.call_args.args[0]).name,"SystemPropertiesProtection.exe")
            self.assertEqual(len(start.call_args.args),1)
            b.navigate(0)
            b.openSystemProtection()
            start.assert_called_once()
