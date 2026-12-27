"""Controlled clock, isolated settings and synthetic reports. No task is registered."""
import csv
from datetime import datetime,timedelta
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
from qt_app import Backend
import scan_reminders as plan
from test_windows_storage import example as windows_example


def mockscan(action,**args):
    assert action=="cache-scan" and args["custom"]==""
    assert args["expectedAccount"] and "paths" not in args
    if args["section"]=="managed":
        return dict(items=windows_example(),coverage=[],scan=dict(cancelled=False))
    rules=args["rules"]
    return dict(items=[dict(rule=key,bytes=8192 if key!="temp" else 0,measured=True,canClean=True,
                            selected=True,path=r"C:\HiddenAccount\private.txt",app="=hidden-formula",stamp="do not keep")
                       for key in rules],
                scan=dict(cancelled=False),coverage=[],
                ruleSet=dict(version="2026.12.27.3",section=args["section"],rules=sorted(rules)))


class Schedule(unittest.TestCase):
    def test_daily_catchup_and_local_clock_changes(self):
        before=datetime(2026,12,27,17,59,59)
        value=plan.config()
        self.assertEqual(plan.calendar(value,before),("",""))
        value.update(enabled=True,seen="2026-12-26T18:00")
        self.assertEqual(plan.calendar(value,before),("","2026-12-27T18:00"))
        self.assertEqual(plan.calendar(value,before+timedelta(seconds=1))[0],"2026-12-27T18:00")
        future=before+timedelta(days=15)
        self.assertEqual(plan.calendar(value,future)[0],"2027-01-10T18:00")
        value["seen"]="2027-01-10T18:00"
        self.assertEqual(plan.calendar(value,before),("","2027-01-11T18:00"))

    def test_weekends_and_leap_day(self):
        value=dict(plan.config(),enabled=True,day=7,hour=0,seen="2024-02-25T00:00")
        self.assertEqual(plan.calendar(value,datetime(2024,2,29,12)),("","2024-03-03T00:00"))
        self.assertEqual(plan.calendar(value,datetime(2024,3,3)),("2024-03-03T00:00","2024-03-10T00:00"))

    def test_invalid_input_rejected_instead_of_enabling_or_expanding_scopes(self):
        value=plan.config()
        self.assertEqual(plan.parse(json.dumps(value).encode()),value)
        for field,item in (("enabled",1),("enabled",True),("day",8),("hour",24),("hour",True),("minute",-1),
                           ("scopes",[]),("scopes",["temp","temp"]),("scopes",["social"]),("scopes",["login"]),
                           ("scopes",["temp","browser"]),("seen","bad"),("later",[]),("version",True),("extra",1)):
            with self.assertRaises(ValueError):
                plan.parse(json.dumps({**value,field:item}).encode())
        with self.assertRaises(ValueError):
            plan.parse(b'{"enabled":true,"enabled":false}')
        for stamp in ("2026-11-30T17:00","2026-02-31T18:00","2026-12-26T18:00:00","2026-12-26T18:00Z"):
            with self.assertRaises(ValueError):
                plan.parse(json.dumps(dict(value,enabled=True,seen=stamp)).encode())

    def test_sequential_scopes_read_only_and_redacted(self):
        requests=[]
        def measure(action,**kwargs):
            requests.append((action,kwargs))
            return mockscan(action,**kwargs)
        result=plan.collect(list(plan.SCOPES),"same",Event(),measure,lambda *args:None)
        self.assertEqual([call[1]["section"] for call in requests],["apps","system","managed"])
        self.assertNotIn("windows",requests[1][1]["rules"])
        self.assertNotIn("social",requests[0][1]["rules"])
        self.assertNotIn("rules",requests[2][1])
        self.assertFalse(result["cancelled"])
        parts=result["items"]
        self.assertEqual([len(p["rows"]) for p in parts],[3,3,15])
        self.assertEqual(parts[1]["rows"][0]["bytes"],0)
        self.assertIsNone(parts[2]["rows"][1]["bytes"])
        self.assertEqual(parts[2]["state"],"部分结果")
        text=plan.csv_report(parts,"2026-12-27 18:01",False,str)
        self.assertTrue(text.startswith(b"\xef\xbb\xbf"))
        for token in ("HiddenAccount","hidden-formula","private.txt","stamp","selected","canClean","path","do not keep"):
            self.assertNotIn(token,str(result))
            self.assertNotIn(token,text.decode("utf-8-sig"))
        self.assertEqual(len(list(csv.reader(text.decode("utf-8-sig").splitlines()))),22)

    def test_omit_unmeasured_rows_from_byte_total_and_preserve_coverage(self):
        data=mockscan("cache-scan",expectedAccount="fixture",custom="",section="system",rules=["temp","shader"])
        data["items"][0].update(measured=False)
        data["coverage"]=[dict(rule="temp",path="private",reason="private")]
        version,rows=plan.summarize("system",["temp","shader"],data)
        self.assertEqual(version,"2026.12.27.3")
        self.assertEqual(rows[0]["gaps"],1)
        self.assertIsNone(rows[0]["bytes"])
        self.assertEqual(rows[1]["bytes"],8192)
        self.assertEqual(rows[0]["state"],"部分结果")
        data["ruleSet"]["rules"]=["windows"]
        with self.assertRaises(ValueError):
            plan.summarize("system",["temp","shader"],data)

    def test_error_is_local_and_stop_prevents_next_group(self):
        visited=[]
        def broken(action,**args):
            visited.append(args["section"])
            if args["section"]=="system":
                raise OSError("secret-path")
            return mockscan(action,**args)
        scopes=["browser","temp","managed"]
        result=plan.collect(scopes,"sid",Event(),broken,lambda *_:None)
        self.assertNotIn("secret",str(result))
        self.assertEqual([r["state"] for r in result["items"]],["已核对",plan.ERROR,"部分结果"])
        self.assertEqual(visited,["apps","system","managed"])
        visited.clear()
        stop=Event()
        def cancelled(action,**args):
            if args["section"]=="system":
                stop.set()
                return dict(items=[])
            return broken(action,**args)
        result=plan.collect(scopes,"sid",stop,cancelled,lambda *_:None)
        self.assertTrue(result["cancelled"])
        self.assertEqual([r["state"] for r in result["items"]],["已核对","已取消",plan.SKIPPED])
        rows=plan.csv_report(result["items"],"2026-12-27 18:00",True,str).decode("utf-8-sig").splitlines()
        self.assertTrue(all(row.endswith(",,,,") for row in rows[-2:]))
        self.assertEqual(visited,["apps"])


class ReminderFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"ScanReminder.json"
        self.time=datetime(2026,12,27,19,5)
        self.backend=Backend()
        self.subject=self.backend._plan=plan.ScanPlan(self.backend,self.path,lambda:self.time)
        pool=patch("qt_app.QThreadPool.globalInstance")
        self.jobs=pool.start().return_value.start
        self.addCleanup(pool.stop)

    def at_due(self):
        self.assertTrue(self.subject.save(True,0,18,0,["temp","browser"]))
        self.assertFalse(self.subject.due)
        self.time+=timedelta(days=6)
        self.subject.tick()
        self.assertTrue(self.subject.due)
        self.backend.showScanPlan(True)
        self.assertEqual(self.backend.spaceSection,11)
        self.jobs.assert_not_called()

    def run_job(self):
        self.backend.refresh()
        self.assertEqual(self.backend._pending[0],plan.ACTION)
        self.backend.accept()
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action,plan.ACTION)
        self.assertIsNone(job.record)
        return job

    def test_disabled_by_default_no_file_or_work_on_activation(self):
        self.subject.activate()
        self.assertFalse(self.path.exists() or self.subject.due or self.subject._timer.isActive())
        self.jobs.assert_not_called()
        self.backend.showScanPlan(True)
        job=self.run_job()
        with patch("qt_app.invoke",side_effect=mockscan):
            job.run()
        self.assertFalse(self.path.exists())
        self.assertTrue(self.subject.report["ready"])
        self.assertFalse(self.backend._caches)

    def test_snooze_and_skip_survive_reopen_without_duplicate_jobs(self):
        self.at_due()
        reminder=self.subject.settings["due"]
        self.subject.dismiss(True)
        self.assertFalse(self.subject.due)
        peer=plan.ScanPlan(self.backend,self.path,lambda:self.time)
        peer.ensure()
        self.time+=timedelta(minutes=29)
        peer.tick()
        self.assertFalse(peer.due)
        self.time+=timedelta(minutes=1)
        peer.tick()
        self.assertEqual(peer.settings["due"],reminder)
        peer.dismiss(False)
        self.assertFalse(peer.due)
        self.subject.reload()
        self.assertFalse(self.subject.due)
        self.time+=timedelta(days=1)
        self.subject.tick()
        self.assertTrue(self.subject.due)
        self.assertTrue(self.subject.save(False,0,18,0,["managed"]))
        self.assertFalse(self.subject.due or self.subject.settings["next"])
        self.jobs.assert_not_called()

    def test_live_peer_snooze_and_skip_hide_badge_without_reloading_edited_fields(self):
        self.at_due()
        self.subject.activate()
        reloaded=[]
        self.subject.loaded.connect(lambda:reloaded.append(True))
        peer=plan.ScanPlan(self.backend,self.path,lambda:self.time)
        peer.activate()
        peer.dismiss(True)
        self.subject._timer.timeout.emit()
        self.assertFalse(self.subject.due)
        self.assertEqual(self.subject.settings["next"],peer.settings["next"])
        self.time+=timedelta(minutes=30)
        peer.tick()
        self.subject._timer.timeout.emit()
        self.assertTrue(self.subject.due)
        peer.dismiss(False)
        self.subject._timer.timeout.emit()
        self.assertFalse(self.subject.due)
        self.assertTrue(peer.save(False,0,18,0,["managed"]))
        self.subject._timer.timeout.emit()
        self.assertFalse(self.subject.due or self.subject._timer.isActive())
        self.assertEqual(self.subject.settings["notice"],plan.CONFLICT)
        self.assertEqual(reloaded,[])
        self.jobs.assert_not_called()

    def test_immediate_reply_is_not_cleared_by_submit(self):
        self.at_due()
        self.jobs.side_effect=lambda job:job.run()
        with patch("qt_app.invoke",side_effect=mockscan):
            self.run_job()
        self.assertTrue(self.subject.report["ready"])
        self.assertFalse(self.subject.report["active"] or self.subject.due)

    def test_overlapping_instances_and_damaged_settings_do_not_overwrite(self):
        peer=plan.ScanPlan(self.backend,self.path,lambda:self.time)
        peer.ensure()
        self.at_due()
        before=self.path.read_bytes()
        self.assertFalse(peer.save(False,1,12,15,["managed"]))
        self.assertEqual(peer.settings["notice"],plan.CONFLICT)
        self.assertEqual(before,self.path.read_bytes())
        self.path.write_bytes(b"{broken")
        peer.reload()
        self.assertEqual(peer.settings["notice"],plan.BAD)
        self.assertFalse(peer.save(False,0,18,0,["temp"]))
        self.assertEqual(self.path.read_bytes(),b"{broken")
        self.backend.refresh()
        self.assertIsNone(self.backend._pending)
        self.jobs.assert_not_called()

    def test_confirming_only_the_visible_scope_and_completed_report_acknowledges_once(self):
        self.at_due()
        before=self.path.read_bytes()
        self.backend.refresh()
        self.backend.cancel()
        self.assertEqual(before,self.path.read_bytes())
        self.jobs.assert_not_called()
        job=self.run_job()
        self.assertEqual(job.payload["scopes"],["browser","temp"])
        with patch("qt_app.invoke",side_effect=mockscan):
            job.run()
        self.assertFalse(self.subject.due)
        self.assertTrue(self.subject.report["ready"])
        self.assertEqual(self.subject.report["summary"],plan.OK)
        self.assertFalse(self.backend.busy)
        self.assertEqual(self.jobs.call_count,1)
        self.assertNotEqual(before,self.path.read_bytes())
        self.assertNotIn("private.txt",self.path.read_text())
        self.subject.exportReport()
        path=self.root/"Report.csv"
        self.backend.picker.accept(str(path))
        self.assertIn("浏览器缓存",path.read_text(encoding="utf-8-sig"))
        self.assertNotIn("HiddenAccount",path.read_text(encoding="utf-8-sig"))
        self.assertEqual(set(self.root.iterdir()),{self.path,path})

    def test_stop_after_reply_and_failed_reads_never_mark_reminder_done(self):
        self.at_due()
        original=self.path.read_bytes()
        job=self.run_job()
        data=plan.collect(job.payload["scopes"],"sid",Event(),mockscan,lambda *_:None)
        self.backend.cancelScan()
        job.signals.done.emit(plan.ACTION,data,"")
        self.assertTrue(self.subject.report["stopped"])
        self.assertTrue(self.subject.due)
        job=self.run_job()
        with patch("qt_app.invoke",side_effect=RuntimeError("private error")):
            job.run()
        self.assertTrue(self.subject.due)
        self.assertEqual(self.subject.report["summary"],plan.FINISHED)
        self.assertNotIn("private",str(self.subject.report))
        self.assertEqual(original,self.path.read_bytes())

    def test_scope_change_before_confirmation_or_during_run_forbids_acknowledgment(self):
        self.at_due()
        self.subject.preview()
        self.time+=timedelta(days=1)
        self.backend.accept()
        self.jobs.assert_not_called()
        job=self.run_job()
        other=Backend()
        peer=plan.ScanPlan(other,self.path,lambda:self.time)
        self.assertTrue(peer.save(True,1,12,15,["managed"]))
        latest=self.path.read_bytes()
        with patch("qt_app.invoke",side_effect=mockscan):
            job.run()
        self.assertFalse(self.subject.report["ready"])
        self.assertTrue(self.subject.settings["blocked"])
        self.assertEqual(self.path.read_bytes(),latest)

    def test_leaving_mid_scan_invalidates_queued_reply(self):
        self.at_due()
        job=self.run_job()
        self.backend.navigate(0)
        self.assertTrue(job.stop.is_set())
        job.signals.done.emit(plan.ACTION,dict(items=[],cancelled=True),"")
        self.assertFalse(self.backend.busy or self.subject.report["ready"])
        self.assertTrue(self.subject.due)

    def test_export_cancel_and_settings_change_do_not_write_previous_result(self):
        self.at_due()
        job=self.run_job()
        with patch("qt_app.invoke",side_effect=mockscan):
            job.run()
        self.subject.exportReport()
        self.backend.picker.cancel()
        self.assertEqual(set(self.root.iterdir()),{self.path})
        self.subject.exportReport()
        self.subject.invalidate()
        path=self.root/"never.csv"
        self.backend.picker.accept(str(path))
        self.assertFalse(path.exists())
