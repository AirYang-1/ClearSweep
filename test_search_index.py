"""Windows Search reads use fixed paths and simulated consent. Never rebuild an index."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from PySide6.QtCore import QCoreApplication
from bridge_client import invoke, UnverifiedResult
from qt_app import Backend
import search_index as ix
from space_analysis import size_text


def report(sid, action, request, state="ready"):
    known=state not in ("cancelled","unavailable")
    rows=[dict(name="Windows.db",state="ready",length=8388608,allocated=65536),
          dict(name="Windows.edb",state="missing",length=None,allocated=None)]
    return dict(account=sid,action=action,request=request,state=state,service="stopped" if known else "unknown",
                source="configured" if known else "",
                directory=r"C:\ProgramData\Microsoft\Search\Data\Applications\Windows" if known else "",
                rows=rows if state=="ready" else [])


class IndexReports(unittest.TestCase):
    def setUp(self):
        self.sid="S-1-5-21-1-2-3-9001"
        self.request=uuid4().hex
        self.payload=dict(desktopSid=self.sid, request=self.request)
        self.data=report(self.sid,ix.READ,self.request)

    def valid(self, data):
        return ix.valid_report(data,ix.READ,self.payload)

    def test_reject_late_foreign_unverified_or_expanded_scopes(self):
        self.assertTrue(self.valid(self.data))
        for change in [dict(directory=r"\\host\share\Applications\Windows"),dict(action=ix.INSPECT),
                       dict(directory=r"C:\..\Applications\Windows"),dict(directory=""),
                       dict(directory="C:\\x\\Applications\\Windows:other"),dict(account="other"),
                       dict(request=uuid4().hex),dict(service="started"),dict(state="cancelled"),dict(state=[]),
                       dict(rows=self.data["rows"][:1]),dict(rows=[None]*2),dict(content="unknown")]:
            with self.subTest(change=change):
                self.assertFalse(self.valid(dict(self.data,**change)))

    def test_checked_zero_is_distinct_from_unknown_and_length_only(self):
        zero,other=self.data["rows"]
        zero.update(allocated=0,length=0)
        other.update(length=1024,state="logical")
        self.assertTrue(self.valid(self.data))
        lines=ix.view(self.data,True,size_text)["rows"]
        self.assertEqual((lines[0]["size"],lines[1]["size"],lines[1]["logical"]),("0.0 B","—","1.0 KiB"))
        for patch_row in [dict(length=True),dict(allocated=-1),dict(state="busy"),dict(name="other.db"),
                          dict(allocated=None),dict(length=2**63),dict(value=12)]:
            forged=deepcopy(self.data)
            forged["rows"][0].update(patch_row)
            self.assertFalse(self.valid(forged))

    def test_permission_and_service_state_are_independent(self):
        self.data["rows"][0].update(allocated=None,length=None,state="denied")
        for service in ix.SERVICES:
            self.data["service"]=service
            self.assertTrue(self.valid(self.data))
            for hosted in (True,False):
                self.assertEqual(ix.view(self.data,hosted,size_text)["canInspect"],hosted)
        self.assertFalse(ix.view(dict(self.data,action=ix.INSPECT),True,size_text)["canInspect"])
        for state in ("blocked","missing","unavailable","excluded","busy"):
            data=report(self.sid,ix.READ,self.request,state)
            self.assertTrue(self.valid(data))
            self.assertFalse(ix.view(data,True,size_text)["canInspect"])

    def test_only_fixed_requests_and_bound_results_cross_the_bridge(self):
        def answer(data):
            return subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=data)),"")
        with patch("bridge_client.subprocess.run",return_value=answer(self.data)) as run,\
             patch("bridge_client.require_account",return_value=self.sid) as account:
            self.assertEqual(invoke(ix.READ,request=self.request),self.data)
            self.assertEqual(account.call_count,2)
            self.assertLessEqual(run.call_args.kwargs["timeout"],15)
            run.reset_mock()
            for fields in ({},{"request":"0"*32},{"request":"bad"},{"request":self.request,"path":r"C:\file"}):
                with self.assertRaises(RuntimeError):
                    invoke(ix.INSPECT,**fields)
            run.assert_not_called()
            with self.assertRaises(UnverifiedResult):
                invoke(ix.INSPECT,request=self.request)
            self.assertIsNone(run.call_args.kwargs["timeout"])
            account.side_effect=[self.sid,PermissionError()]
            with self.assertRaises(PermissionError):
                invoke(ix.READ,request=self.request)


class IndexFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        b=self.b=Backend()
        b._build=dict(b._build,channel="development")
        box=tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        b._windows_tools.path=Path(box.name)/"windows-tools.json"
        b._page=7
        b._maintenance_mode=4
        for context in (patch.object(sys,"frozen",True,create=True),
                        patch.dict(os.environ,CLEARSWEEP_HOST=r"D:\Demo\ClearSweep.exe"),
                        patch("ctypes.windll.shell32.IsUserAnAdmin",return_value=False)):
            context.start()
            self.addCleanup(context.stop)
        pool=patch("qt_app.QThreadPool.globalInstance")
        self.jobs=pool.start().return_value.start
        self.addCleanup(pool.stop)

    def job(self, action):
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action, action)
        self.assertEqual(job.payload["expectedAccount"],self.b._session.process)
        return job

    def finish(self, job, state="denied", request=None):
        data=report(self.b._session.process,job.action,request or job.payload["request"],state)
        job.signals.done.emit(job.action,data,"")

    def read(self,state="denied"):
        self.b.showIndexReview(True)
        self.finish(self.job(ix.READ),state)

    def test_direct_route_busy_and_manual_refresh_never_authorize(self):
        b=self.b
        b.locateSystemTool(2)
        task=self.job(ix.READ)
        b.requestIndexReview()
        b.showIndexReview(True)
        self.assertEqual(self.jobs.call_count,1)
        self.finish(task)
        self.assertTrue(b.indexReview["canInspect"])
        self.assertIsNone(b._pending)
        b.refresh()
        latest=self.job(ix.READ)
        self.assertNotEqual(task.payload["request"],latest.payload["request"])
        self.finish(latest,"ready")
        self.assertFalse(b.indexReview["canInspect"])
        b.requestIndexReview()
        self.assertEqual(self.jobs.call_count,2)
        self.assertFalse(b._submit(ix.INSPECT,request=uuid4().hex))

    def test_one_time_consent_and_cancellation_do_not_submit_twice(self):
        b=self.b
        self.read()
        b.requestIndexReview()
        self.assertEqual(b.confirmAcceptText,ix.LABELS[ix.INSPECT])
        b.cancel()
        b.accept()
        self.assertFalse(b._index_approval)
        self.assertEqual(self.jobs.call_count,1)
        b.requestIndexReview()
        key=b._pending[1]["request"]
        b.accept()
        b.accept()
        self.assertEqual(self.jobs.call_count,2)
        self.assertFalse(b._index_approval)
        task=self.job(ix.INSPECT)
        self.assertEqual(task.payload["request"],key)
        self.finish(task,"cancelled")
        self.assertEqual(b.indexReview["state"],"cancelled")
        self.assertFalse(b._submit(ix.INSPECT,request=key))
        b.refresh()
        self.finish(self.job(ix.READ))
        self.assertFalse(b._submit(ix.INSPECT,request=key))

    def test_page_switch_and_account_change_clear_pending_approval(self):
        b=self.b
        self.read()
        b.requestIndexReview()
        b.navigate(0)
        b.accept()
        b.showIndexReview(True)
        self.assertFalse(b.indexReview["active"] or b._index_approval)
        self.assertEqual(self.jobs.call_count,1)
        b._page=7
        self.read()
        b.requestIndexReview()
        with patch("desktop_account.require_account",side_effect=PermissionError()):
            b.accept()
        self.assertFalse(b._index_approval)
        self.assertEqual(self.jobs.call_count,2)

    def test_late_result_and_unverified_response_never_replace_current_data(self):
        b=self.b
        b.showIndexReview(True)
        task=self.job(ix.READ)
        b.navigate(0)
        self.finish(task,"ready")
        self.assertFalse(b.indexReview["active"])
        b._page=7
        b.showIndexReview(True)
        self.finish(self.job(ix.READ),"ready",uuid4().hex)
        self.assertEqual(b.indexReview["state"],"error")
        self.assertFalse(b.indexReview["rows"])
        self.read("ready")
        self.assertTrue(b.indexReview["rows"])
        b.setMaintenanceMode(1)
        self.assertFalse(b.indexReview["active"])

    def test_source_build_never_offers_elevation_or_automatic_native_launch(self):
        with patch.object(sys,"frozen",False),patch("windows_tools.launch") as launch:
            self.read()
            self.assertFalse(self.b.indexReview["canInspect"])
            self.b.requestIndexReview()
            self.assertFalse(self.b._pending)
            self.b.showIndexReview(False)
            launch.assert_not_called()
        self.assertEqual(self.jobs.call_count,1)


if __name__=="__main__":
    unittest.main()
