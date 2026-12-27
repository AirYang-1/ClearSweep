"""Permission prompts and return paths. No elevation or writes to system entries."""
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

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
