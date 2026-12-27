"""Focused tests for local installation observations. No third-party installer is started."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
from bridge_client import invoke, UnverifiedResult
from operations import OperationJournal
from qt_app import Backend
import tracking_engine as engine


def registration(view="Registry64", **values):
    app = dict(name="Example",publisher="Example",version="1",location="",revision="1",shared=False,
               restricted=False,source=r"HKEY_CURRENT_USER\Software\Example",view=view)
    return dict(app,**values)


class Samples(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=Path(__file__).resolve().parent/"fixtures")
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.path = self.home/"中文 跟踪"
        self.apps = []
        self.counts = dict(errors=0,skipped=0)
        self.rules = dict(version=1,paths=[],keys=[],scope=str(self.path))
        self.stop = Event()
        self.progress = []
        self.patch = patch.object(engine,"invoke",side_effect=self.data)
        self.mock = self.patch.start()
        self.addCleanup(self.patch.stop)

    def data(self,action,**params):
        if action=="exclusions":
            return self.rules
        self.assertEqual(action,"tracking-snapshot")
        proof = dict(stamp="C"*64,bytes=123)
        return dict(registrations=self.apps,rules=self.rules,installer=proof,**self.counts)

    def snapshot(self):
        return engine.capture(str(self.path),"","session",self.stop,lambda *args:self.progress.append(args))

    def compare(self,first,last):
        return engine.compare(first,last,dict(state="manual"),self.stop,lambda *args:self.progress.append(args))


class ObservationTests(Samples):
    def test_missing_leaf_then_files_and_only_metadata_saved(self):
        first = self.snapshot()
        self.assertEqual(first["summary"]["rootState"],"absent")
        self.path.mkdir()
        (self.path/"中文").mkdir()
        (self.path/"中文"/"app.data").write_text("private file contents")
        report = self.compare(first,self.snapshot())
        self.assertEqual(report["counts"],{"added":2})
        self.assertNotIn("private file contents",json.dumps(report))
        self.assertNotIn("session",json.dumps(report))
        self.assertEqual(self.progress[-1],("正在记录文件信息",2))
        with patch("desktop_account.require_account"):
            target = engine.save_report(self.home,"session",report)
            self.assertEqual(json.loads(target.read_text(encoding="utf8")),report)
            with self.assertRaises(FileExistsError):
                engine.save_report(self.home,"session",report)
            with self.assertRaises(ValueError):
                engine.save_report(self.home,"session",dict(report,id="../a"))
            with patch.object(engine,"MAX_LOG_BYTES",10), self.assertRaises(ValueError):
                engine.save_report(self.home,"session",dict(report,id="1"*32))

    def test_only_registration_no_file_read_and_no_commands(self):
        self.apps = [registration(),registration("Registry32",version="2",shared=True)]
        with patch.object(engine,"_root") as check:
            first = engine.capture("","","session",self.stop,lambda *_:None)
            self.assertEqual(first["summary"]["rootState"],"off")
            self.assertEqual(len(first["apps"]),2)
            check.assert_not_called()
        self.apps = [registration(command="not for logs")]
        with self.assertRaises(ValueError):
            self.snapshot()
        self.apps = [registration(),registration()]
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_changes_missing_and_replaced_file(self):
        self.path.mkdir()
        file = self.path/"same"
        file.write_text("one")
        (self.path/"gone").touch()
        first = self.snapshot()
        (self.path/"gone").unlink()
        new = self.path/"new"
        new.write_text("two")
        new.replace(file)
        changes = self.compare(first,self.snapshot())["changes"]
        self.assertEqual([(c["path"],c["change"]) for c in changes],[("gone","missing"),("same","changed")])
        self.assertNotEqual(changes[1]["before"]["identity"],changes[1]["after"]["identity"])

    def test_registry_identity_shared_location_and_unknown_across_unreadable(self):
        self.apps = [registration(location=str(self.path)),registration("Registry32",location=str(self.path))]
        first = self.snapshot()
        self.apps = [registration(version="2",location=str(self.path))]
        self.counts["errors"] = 1
        self.path.mkdir()
        (self.path/"hello").touch()
        last = self.snapshot()
        first["processes"],last["processes"] = {11,12},{12,13,14}
        report = self.compare(first,last)
        self.assertEqual(report["concurrent"],2)
        self.assertEqual(report["counts"],dict(unknown=1,changed=1,added=1))
        self.assertTrue(all(row["shared"] for row in report["changes"]))
        last["processes"] = None
        self.assertEqual(self.compare(first,last)["concurrent"],-1)

    def test_exclusions_links_and_depth_limits_are_explicit(self):
        self.path.mkdir()
        secret = self.path/"skip"
        secret.mkdir()
        (secret/"private").touch()
        self.rules["paths"] = [str(secret)]
        folder = self.path/"child"
        folder.mkdir()
        (folder/"never").touch()
        file = self.path/"normal"
        file.write_text("body")
        os.link(file,self.path/"alias")
        with patch.object(engine,"MAX_DEPTH",1):
            first = self.snapshot()
        self.assertEqual(first["summary"]["gaps"],{"excluded":1,"depth":1})
        self.assertEqual(set(first["files"]),{"alias","normal","child"})
        self.assertTrue(first["files"]["alias"]["shared"])
        report = self.compare(first,self.snapshot())
        self.assertEqual(report["counts"],{"unknown":1})
        self.assertNotIn("private",str(report))
        self.rules["paths"] = [str(self.home)]
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_enumeration_limit_does_not_assert_missing_or_new(self):
        self.path.mkdir()
        (self.path/"entry").touch()
        first = self.snapshot()
        with patch.object(engine,"MAX_ENTRIES",0):
            partial = self.snapshot()
        self.assertIn("limit",partial["summary"]["gaps"])
        self.assertEqual(self.compare(first,partial)["counts"],{"unknown":1})
        self.assertEqual(self.compare(partial,first)["counts"],{"unknown":1})
        with patch.object(engine,"MAX_SECONDS",0):
            self.assertIn("timeout",self.snapshot()["summary"]["gaps"])

    def test_rules_account_and_partial_scope_cannot_be_mixed(self):
        first = self.snapshot()
        self.path.mkdir()
        with self.assertRaisesRegex(ValueError,engine.SCOPE_ERROR):
            engine._scope(str(self.path),dict(self.rules,scope=str(self.home)))
        for key in ("directory","account","rules"):
            with self.assertRaises(ValueError):
                self.compare(first,dict(first,**{key:"other"}))
        self.mock.side_effect = [self.data("tracking-snapshot"),dict(self.rules,paths=["different"])]
        with self.assertRaisesRegex(ValueError,engine.SCOPE_ERROR):
            self.snapshot()

    def test_bad_paths_links_and_cancel(self):
        for path in ("relative",r"C:\folder\..\other",r"\\server\app","C:\\",r"C:\app:stream",r"C:\aux"):
            with self.assertRaises(ValueError):
                engine.local_path(path)
        with patch.object(engine,"linked",return_value=True),self.assertRaises(ValueError):
            self.snapshot()
        self.stop.set()
        with self.assertRaises(InterruptedError):
            self.snapshot()

    def test_detail_budget_retains_counts_and_omitted(self):
        first = self.snapshot()
        self.path.mkdir()
        for index in range(105):
            (self.path/str(index)).touch()
        with patch.object(engine,"MAX_CHANGES",100):
            report = self.compare(first,self.snapshot())
        self.assertEqual((report["counts"],report["omitted"],len(report["changes"])),({"added":105},5,100))

    def test_receipt_rejects_mismatched_identity_and_ambiguous_process(self):
        stamp = "0"*64
        ok = dict(pid=12,created="12345",stamp=stamp)
        def send(data):
            result = subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=data)),"")
            with patch("bridge_client.subprocess.run",return_value=result):
                return invoke("tracking-launch",package="fake",stamp=stamp)
        self.assertEqual(send(ok),ok)
        self.assertEqual(send(dict(ok,pid=0,created=""))["pid"],0)
        for wrong in (dict(pid=-1),dict(pid=True),dict(pid=0),dict(created=""),dict(created="0"),dict(stamp="1"*64)):
            with self.assertRaises(UnverifiedResult):
                send(dict(ok,**wrong))


class SessionTests(Samples):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        super().setUp()
        self.owner = Backend()
        self.owner._journal = OperationJournal(self.home/"Operations")
        self.owner.navigate(8)
        self.tracking = self.owner.tracking
        self.tracking.editDirectory(str(self.path))
        pool = patch("install_tracking.QThreadPool.globalInstance")
        self.pool = pool.start().return_value
        self.addCleanup(pool.stop)

    def work(self,action):
        task = self.pool.start.call_args.args[0]
        self.assertEqual(task.op,action)
        task.run()
        return task

    def test_until_baseline_user_consent_and_no_repeated_launch(self):
        t = self.tracking
        t._package = str(self.home/"example.exe")
        with patch("install_tracking.invoke",return_value=dict(pid=0,created="")) as launch:
            t.begin()
            self.work("baseline")
            launch.assert_not_called()
            self.assertFalse(self.owner.requestClose())
            self.owner.refresh()
            t.askLaunch()
            self.assertEqual(self.owner._pending[0],"tracking-launch")
            self.owner.cancel()
            launch.assert_not_called()
            t.askLaunch()
            self.owner.accept()
            self.work("launch")
            self.assertEqual(t.launchState,"requested")
            launch.assert_called_once_with("tracking-launch",expectedAccount=self.owner._session.process,
                                          package=t.package,stamp="C"*64)
            t.askLaunch()
            self.assertIsNone(self.owner._pending)
            t.reset()
            self.owner.cancel()
            self.assertEqual(t.phase,"waiting")
            t.reset()
            self.owner.accept()
            self.assertEqual(t.phase,"draft")
            self.assertTrue(self.owner.requestClose())

    def test_stale_confirmation_and_uncertain_launch(self):
        t = self.tracking
        t._package = str(self.home/"example.exe")
        t.begin()
        self.work("baseline")
        t.confirmed("tracking-launch","old session")
        self.assertFalse(t.busy)
        with patch("install_tracking.invoke",side_effect=UnverifiedResult("lost reply")) as launch:
            t.askLaunch()
            self.owner.accept()
            self.work("launch")
            t.askLaunch()
            self.assertEqual(t.launchState,"uncertain")
            self.assertIsNone(self.owner._pending)
            launch.assert_called_once()

    def test_cancel_late_signal_and_retry(self):
        t = self.tracking
        t.begin()
        stale = t._task
        t.stop()
        stale.signals.done.emit({"wrong":"baseline"},"")
        self.assertFalse(t.active)
        t.begin()
        stale.signals.progress.emit("old",10)
        stale.signals.done.emit(None,"old")
        self.assertTrue(t.busy)
        self.assertEqual(t.progress["count"],0)
        self.work("baseline")
        t.finish()
        t.stop()
        self.work("compare")
        self.assertEqual(t.phase,"waiting")
        self.assertTrue(t.active)
        self.assertIsNone(t._report)
        t.finish()
        self.work("compare")
        self.assertFalse(self.owner.requestClose())
        self.work("save")
        self.assertTrue(t.saved)
        self.assertTrue(self.owner.requestClose())

    def test_failed_save_preserves_diff_review_and_can_be_retried(self):
        t = self.tracking
        t.begin()
        self.work("baseline")
        self.apps = [registration()]
        self.path.mkdir()
        for n in range(104):
            (self.path/f"file{n:03d}.txt").touch()
        t.finish()
        self.work("compare")
        with patch.object(engine,"save_report",side_effect=OSError("save failure")):
            self.work("save")
        self.assertFalse(t.saved)
        self.assertEqual(t.error,"save failure")
        self.assertEqual(t.results["total"],105)
        t.search("","files",2)
        self.assertEqual(len(t.results["rows"]),4)
        t.search("EXAMPLE","registry",1)
        self.assertEqual(t.results["total"],1)
        self.assertFalse(self.owner.requestClose())
        t.retrySave()
        self.work("save")
        self.assertEqual(t.phase,"review")
        self.assertTrue(t.saved)
        self.assertFalse(t.active)
        with patch.object(self.owner,"_open_recovery_location") as locate:
            t.openLog()
            locate.assert_called_once()
            t._saved.unlink()
            t.openLog()
            locate.assert_called_once()

    def test_navigation_and_account_guard(self):
        self.owner.navigate(0)
        self.tracking.begin()
        self.pool.start.assert_not_called()
        self.owner.navigate(8)
        with patch("desktop_account.require_account",side_effect=PermissionError("wrong account")):
            self.tracking.begin()
            self.work("baseline")
        self.assertEqual(self.tracking.phase,"draft")
        self.mock.assert_not_called()
        self.tracking.begin()
        self.owner.sessionEnding()
        self.assertTrue(self.tracking._task.stop.is_set())
        self.work("baseline")
        self.assertFalse(self.tracking.active)


if __name__=="__main__":
    unittest.main()
