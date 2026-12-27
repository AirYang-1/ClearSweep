"""Permission prompts and return paths. No elevation or writes to system entries."""
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import desktop_account as account
from bridge_client import UnverifiedResult, invoke
from operations import OperationJournal
from qt_app import Backend

CANCELLED="已取消管理员授权，未更改目标。"
INCOMPLETE="无法确认系统操作结果。请先刷新核对，勿重复提交。"


def registration(system=True):
    key=r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\ScopeDemo"
    name="LocalMachine" if system else "CurrentUser"
    source=("HKEY_LOCAL_MACHINE" if system else "HKEY_CURRENT_USER")+"\\"+key
    return dict(id=name+"/Registry64/"+key,category="apps",hive=name,view="Registry64",
                key=key,name="Scope Demo",version="2",publisher="Fixture",location=r"D:\Missing",date="未提供",sizeMB=0,
                command=r"D:\Missing\Uninstall.exe",registryRevision="123",source=source,readOnly=False)


def receipt(entry, sid, *, cancelled=False, error="", uncertain=False, backup=True):
    saved=r"C:\Demo\ClearSweep\Backups\20261226-142536-"+("2"*32)+".reg" if backup else ""
    return dict(backup=saved,digest="A"*64 if saved else "",account=sid,path=entry["source"],view=entry["view"],
                message=CANCELLED if cancelled else "" if error else "已备份："+saved,
                cancelled=cancelled,unverified=uncertain,error=error)


class PermissionTests(unittest.TestCase):
    def setUp(self):
        errors=[]
        self.enterContext(patch.object(sys,"excepthook",side_effect=lambda kind,error,tb:errors.append(error)))
        self.addCleanup(self.assertEqual,errors,[],"unexpected Qt callback failure")
        self.b=Backend()
        self.sid=self.b._session.process
        self.b._build=dict(self.b._build,channel="development")
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.b._journal=OperationJournal(Path(temp.name)/"Operations")
        self.b._page=1
        self.b._target=registration()
        self.b._all=[self.b._target]
        self.b._residuals=[dict(path=self.b._target["source"],kind="注册表",canClean=True)]
        self.prompts=[]
        self.b.confirmation.connect(lambda title,message:self.prompts.append((title,message)))
        for item in (patch.object(sys,"frozen",True,create=True),patch.dict(os.environ,CLEARSWEEP_HOST=r"D:\App\ClearSweep.exe"),
                     patch("ctypes.windll.shell32.IsUserAnAdmin",return_value=False)):
            item.start()
            self.addCleanup(item.stop)
        blocker=patch("qt_app.QThreadPool.globalInstance")
        self.pool=blocker.start().return_value
        self.addCleanup(blocker.stop)

    def probe(self, state="hosted"):
        b=self.b
        b._page=3
        b.checkAccount()
        task=self.pool.start.call_args[0][0]
        self.assertEqual(task.action,account.CHECK)
        self.assertEqual(task.account,self.sid)
        data=dict(action=task.action,request=task.payload["request"],state=state)
        task.signals.done.emit(task.action,data,"")
        self.assertEqual(b.accountCheck["state"],state)
        return task

    def test_ordinary_account_check_requires_matching_native_identity_and_returns_no_identifiers(self):
        # Source process, no single-file host and no UAC.
        request="b"*32
        with patch.dict(os.environ,CLEARSWEEP_HOST=""):
            result=invoke(account.CHECK,request=request,expectedAccount=self.sid)
        self.assertEqual(result,dict(request=request,action=account.CHECK,state="local"))
        self.probe("local")
        self.b.testAccountConsent()
        self.assertFalse(self.prompts)
        self.assertEqual(self.pool.start.call_count,1)

    def test_consent_requires_checked_single_file_and_explicit_fresh_approval(self):
        b=self.b
        b._page=3
        b.testAccountConsent()
        self.assertIsNone(b._pending)
        first=self.probe()
        self.assertFalse(b._submit(account.CONSENT,request=first.payload["request"]))
        b.testAccountConsent()
        old=dict(b._pending[1])
        self.assertIn("其他账户",self.prompts[-1][1])
        self.assertEqual(b.confirmAcceptText,"测试授权")
        self.assertFalse(b._submit(account.CONSENT,**old))
        b.cancel()
        b.accept()
        self.assertEqual(self.pool.start.call_count,1)
        self.assertEqual(b.accountCheck["state"],"cancelled")
        self.assertFalse(b._submit(account.CONSENT,**old))
        self.assertFalse(b._journal.root.exists())

    def test_consent_results_do_not_grant_another_operation_or_save_a_record(self):
        b=self.b
        for state in ("approved","cancelled"):
            self.probe()
            b.testAccountConsent()
            b.accept()
            b.accept()
            task=self.pool.start.call_args[0][0]
            self.assertEqual(task.action,account.CONSENT)
            self.assertEqual(set(task.payload),{"request","expectedAccount"})
            self.assertEqual(task.payload["expectedAccount"],self.sid)
            self.assertEqual(b.accountCheck["state"],"waiting")
            self.assertFalse(b.accountCheck["canTest"])
            task.signals.done.emit(task.action,dict(request=task.payload["request"],action=task.action,state=state),"")
            self.assertEqual(b.accountCheck["state"],state)
            self.assertFalse(b.accountCheck["canTest"])
            self.assertNotIn(self.sid,str(b.accountCheck))
            self.assertIsNone(b._index_approval)
            self.assertIsNone(b._protection_approval)
            b.testAccountConsent()
            self.assertIsNone(b._pending)
        self.assertEqual(self.pool.start.call_count,4)
        self.assertFalse(b._journal.root.exists())

    def test_no_queued_or_late_consent_after_navigation_or_account_switch(self):
        b=self.b
        self.probe()
        b.testAccountConsent()
        b.navigate(0)
        b.accept()
        self.assertEqual(self.pool.start.call_count,1)
        self.probe()
        b.testAccountConsent()
        with patch("desktop_account.probe",return_value=account.DesktopSession("other","other")):
            b.accept()
        self.assertFalse(b.accountVerified)
        self.assertEqual(self.pool.start.call_count,2)
        self.probe()
        b.testAccountConsent()
        b.accept()
        task=self.pool.start.call_args[0][0]
        with patch("desktop_account.probe",return_value=account.DesktopSession()):
            task.signals.done.emit(task.action,dict(action=task.action,request=task.payload["request"],state="approved"),"")
        self.assertEqual(b.accountCheck["state"],"failed")
        self.assertFalse(b.accountVerified)
        self.assertFalse(b.busy)
        self.assertFalse(b._journal.root.exists())

    def test_stale_reply_and_raw_engine_error_never_reach_settings(self):
        b=self.b
        first=self.probe()
        b.checkAccount()
        task=self.pool.start.call_args[0][0]
        first.signals.done.emit(first.action,{},"stale")
        self.assertTrue(b.busy)
        task.signals.done.emit(task.action,dict(request=first.payload["request"],action=first.action,state="hosted"),"")
        self.assertEqual(b.accountCheck["state"],"failed")
        self.probe()
        b.testAccountConsent()
        b.accept()
        task=self.pool.start.call_args[0][0]
        task.signals.done.emit(task.action,None,"private error "+self.sid)
        self.assertEqual(b.accountCheck["message"],account.CHECK_FAILED)
        self.assertNotIn(self.sid,b.status)
        self.assertFalse(b.accountCheck["canTest"])
        b.checkAccount()
        task=self.pool.start.call_args[0][0]
        b.resetAccountCheck()
        task.signals.done.emit(task.action,dict(request=task.payload["request"],action=task.action,state="hosted"),"")
        self.assertFalse(b.accountCheck["message"] or b.accountCheck["canTest"] or b.busy)

    def test_work_item_holds_launch_account_through_worker_and_nested_bridge_calls(self):
        b=self.b
        self.assertTrue(b._submit("startup"))
        task=self.pool.start.call_args[0][0]
        with patch("desktop_account.probe",return_value=account.DesktopSession("other","other")), \
                patch("qt_app.native") as native:
            task.run()
            native.assert_not_called()
        self.assertIsNone(account.job_account.get())
        self.assertFalse(b.accountVerified)
        self.assertTrue(b._submit("startup"))
        task=self.pool.start.call_args[0][0]
        sessions=[account.DesktopSession(self.sid,self.sid),account.DesktopSession("other","other")]
        with patch("desktop_account.probe",side_effect=sessions),patch("bridge_client.subprocess.run") as run:
            task.run()
            run.assert_not_called()
        self.assertFalse(b.accountVerified)
        self.assertIsNone(account.job_account.get())
        self.assertEqual(account.require_account(),self.sid)

    def test_probe_bridge_has_fixed_schema_timeout_and_account_recheck(self):
        request="a"*32
        for action,state,timeout in ((account.CHECK,"hosted",12),(account.CONSENT,"approved",None)):
            valid=dict(action=action,request=request,state=state)
            def call(data):
                reply=subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=data)),"")
                with patch("bridge_client.subprocess.run",return_value=reply) as run:
                    result=invoke(action,request=request,expectedAccount=self.sid)
                    self.assertEqual(run.call_args.kwargs["timeout"],timeout)
                    return result
            self.assertEqual(call(valid),valid)
            for bad in (dict(valid,request="b"*32),dict(valid,action="other"),dict(valid,account=self.sid),
                        dict(valid,state="approved" if action==account.CHECK else "hosted"),None):
                with self.assertRaises(UnverifiedResult):
                    call(bad)
            with patch("bridge_client.require_account",side_effect=[self.sid,PermissionError(account.BLOCKED)]):
                with self.assertRaises(PermissionError):
                    call(valid)
            with patch("bridge_client.subprocess.run") as run:
                for args in (dict(request=request),dict(request="0"*32,expectedAccount=self.sid),
                             dict(request=request,expectedAccount=self.sid,target="another")):
                    with self.assertRaises(RuntimeError):
                        invoke(action,**args)
                run.assert_not_called()

    def start(self):
        self.b.removeRegistry()
        self.b.accept()
        self.assertEqual(self.pool.start.call_count,1)
        task=self.pool.start.call_args[0][0]
        self.assertEqual(task.action,"remove-registry")
        self.assertTrue(task.payload["receipt"])
        self.assertEqual(task.payload["expectedAccount"],self.sid)
        return task

    def record(self):
        entries,skipped=self.b._journal.list_entries(discover_backups=False)
        self.assertEqual(skipped,0)
        self.assertEqual(len(entries),1)
        return entries[0]

    def test_system_prompt_explains_account_scope_target_and_cancellation(self):
        self.b.removeRegistry()
        body=self.prompts[0][1]
        self.assertIn("管理员权限",body)
        self.assertIn("当前桌面账户",body)
        self.assertIn("Registry64",body)
        self.assertIn(self.b._target["source"],body)
        self.b.cancel()
        self.pool.start.assert_not_called()
        self.assertFalse(self.b._journal.root.exists())

    def test_user_key_never_requests_a_system_worker(self):
        b=self.b
        b._target=registration(False)
        b._all=[b._target]
        b._residuals[0]["path"]=b._target["source"]
        with patch.object(sys,"frozen",False):
            task=self.start()
        self.assertNotIn("管理员权限",self.prompts[0][1])
        self.assertEqual(task.payload["app"]["hive"],"CurrentUser")

    def test_unhosted_or_elevated_ui_cannot_dispatch_system_change(self):
        for guard in (patch.object(sys,"frozen",False),patch.dict(os.environ,CLEARSWEEP_HOST=""),
                      patch("ctypes.windll.shell32.IsUserAnAdmin",return_value=True)):
            with guard:
                self.b.removeRegistry()
                self.assertIsNone(self.b._pending)
                self.assertFalse(self.b._submit("remove-registry",app=self.b._target))
        self.pool.start.assert_not_called()
        self.assertFalse(self.b._journal.root.exists())

    def test_changed_account_stops_before_history(self):
        self.b.removeRegistry()
        with patch("desktop_account.require_account",side_effect=PermissionError("other account")):
            self.b.accept()
        self.assertFalse(self.b.accountVerified)
        self.pool.start.assert_not_called()
        self.assertFalse(self.b._journal.root.exists())

    def test_cancelled_consent_keeps_selection_and_records_no_backup(self):
        b=self.b
        task=self.start()
        target=b._target.copy()
        data=receipt(target,self.sid,cancelled=True,backup=False)
        task.signals.done.emit(task.action,data,"")
        self.assertEqual(b._all,[target])
        self.assertEqual(b._status,CANCELLED)
        self.assertEqual(self.record()["state"],"已取消")
        self.assertEqual(self.record()["items"],[])
        self.assertEqual(self.pool.start.call_count,1)
        self.assertTrue(b._residuals[0]["canClean"])

    def test_stale_system_result_never_removes_the_row_or_loses_the_backup(self):
        b=self.b
        task=self.start()
        data=receipt(b._target,self.sid,error=INCOMPLETE,uncertain=True)
        task.signals.done.emit(task.action,data,"")
        self.assertEqual(len(b._all),1)
        self.assertFalse(b._residuals[0]["canClean"])
        self.assertEqual(self.record()["state"],"待核对")
        self.assertEqual(self.record()["items"][0]["backup"],data["backup"])
        self.assertEqual(self.pool.start.call_count,1)

    def test_success_removes_only_approved_row_and_records_backup(self):
        b=self.b
        unrelated=registration(False)
        b._all.append(unrelated)
        task=self.start()
        data=receipt(b._target,self.sid)
        task.signals.done.emit(task.action,data,"")
        self.assertEqual(b._all,[unrelated])
        self.assertEqual(self.record()["state"],"完成")
        self.assertEqual(self.record()["items"][0]["digest"],data["digest"])

    def test_nonresponse_is_never_retried_or_treated_as_cancellation(self):
        task=self.start()
        with patch("qt_app.native",side_effect=UnverifiedResult(INCOMPLETE)):
            task.run()
        self.assertEqual(self.record()["state"],"待核对")
        self.assertEqual(len(self.b._all),1)
        self.assertFalse(self.b._residuals[0]["canClean"])
        self.assertEqual(self.pool.start.call_count,1)

    def test_receipt_rejects_foreign_account_view_key_or_inconsistent_state(self):
        entry=self.b._target
        def verify(row):
            result=subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=row)),"")
            with patch("bridge_client.subprocess.run",return_value=result) as run:
                data=invoke("remove-registry",app=entry,receipt=True,expectedAccount=self.sid)
                self.assertIsNone(run.call_args.kwargs["timeout"])
                return data
        ok=receipt(entry,self.sid)
        self.assertEqual(verify(ok),ok)
        cancel=receipt(entry,self.sid,cancelled=True,backup=False)
        self.assertEqual(verify(cancel),cancel)
        fail=receipt(entry,self.sid,error=INCOMPLETE,uncertain=True)
        self.assertEqual(verify(fail),fail)
        for row in (dict(ok,account="another"),dict(ok,view="Registry32"),dict(ok,path="other"),dict(ok,backup=""),
                    dict(ok,digest=""),dict(ok,unverified=True),dict(cancel,digest="A"*64),
                    dict(cancel,message="ok"),dict(cancel,cancelled=1),dict(fail,message="success")):
            with self.subTest(row=row),self.assertRaises(UnverifiedResult):
                verify(row)
