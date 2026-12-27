"""Read-only, opt-in installer evidence, using synthetic processes and registrations."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
import install_observation as watch
from install_tracking import describe_evidence
from qt_app import Backend
from test_tracking_logs import sample
import tracking_engine as engine
import tracking_logs as logs


class TreeTests(unittest.TestCase):
    def test_chain_parent_and_creation_time_checked_and_children_count_once(self):
        tree = watch.Tree(11,"101")
        facts = {11:(101,"a"),12:(105,"b"),13:(108,"c"),14:(99,"other")}
        edges = {11:[12,14,15],12:[13],42:[75]}
        def read(pid,image=False):
            self.assertNotIn(pid,(42,75))
            return facts.get(pid)
        tree.sample(edges,read)
        tree.sample(edges,read)
        self.assertEqual(tree.observed,[(105,"b",1),(108,"c",2)])
        self.assertEqual(tree.missed,{14,15})
        self.assertEqual(set(tree.alive),{11,12,13})
        del facts[11]
        facts[16]=(122,"d")
        tree.sample({13:[16]},read)
        self.assertEqual(tree.observed[-1],(122,"d",3))

    def test_reused_pid_or_snapshot_race_does_not_create_evidence(self):
        tree = watch.Tree(12,"123")
        tree.sample({12:[13]},lambda pid,image=False:(124,"reused"))
        self.assertFalse(tree.alive)
        self.assertEqual(tree.observed,[])
        tree = watch.Tree(12,"123")
        def read(pid,image=False):
            return (123,"first") if pid==12 else (180,"child")
        tree.sample({12:[13]},read,cutoff=170)
        self.assertEqual(tree.missed,{13})
        self.assertFalse(tree.observed)
        tree.sample({12:[13]},read,cutoff=190)
        self.assertFalse(tree.missed)
        self.assertEqual(tree.observed,[(180,"child",1)])

    def test_empty_snapshot_and_access_denied_never_claim_links(self):
        tree = watch.Tree(99,"123")
        tree.sample({99:[100]},lambda pid,image=False:None)
        self.assertFalse(tree.observed)
        self.assertFalse(tree.alive)
        with patch.object(watch,"parents",side_effect=OSError("access denied")), \
                patch.object(watch.desktop_account,"require_account"):
            observer = watch.Observer(99,"123","test")
            observer._thread.join(2)
            self.assertEqual(observer.finish()["state"],"unavailable")


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.report = sample()
        self.app = self.report["changes"][0]["after"]
        self.apps = {engine._registration_key(self.app):self.app}
        self.observer = dict(state="ended",samples=2,skipped=0,
                children=[(134112345678901234,r"C:\Example\bin\sample.exe",2),
                          (134112345678901235,r"C:\Example-other\private.exe",1)])
        self.event = dict(source=self.app["source"],view=self.app["view"],time="2026-10-01T07:00:00+00:00")
        self.after = dict(events=dict(state="checked",matches=[self.event]),apps=self.apps)

    def compare(self,enabled=True):
        info = watch.evidence(self.report,self.after,self.observer,enabled)
        self.report["affinity"] = info
        data = logs._canonical(self.report)
        self.assertEqual(logs.decode(data)[0],self.report)
        self.assertNotIn("private",data.decode())
        return info["rows"][0]

    def test_separate_msi_success_from_verified_child_and_timing_only(self):
        row = self.compare()
        self.assertEqual((row["kind"],row["image"],row["depth"]),("child","sample.exe",2))
        self.assertEqual(row["event"],self.event["time"])
        self.assertIn("Windows Installer",describe_evidence(row,str))
        self.observer = None
        self.assertEqual(self.compare()["kind"],"msi")
        self.assertEqual(self.compare(False)["kind"],"time")
        self.after["events"]["matches"] = []
        self.assertEqual(self.compare()["kind"],"time")

    def test_shared_or_excluded_and_duplicate_roots_never_attribute_a_child(self):
        self.report["changes"][0]["shared"]=True
        self.assertEqual(self.compare()["kind"],"msi")
        self.report["changes"][0]["shared"]=False
        self.after["excluded"] = [r"C:\Example\bin"]
        self.assertEqual(self.compare()["kind"],"msi")
        self.after["excluded"] = []
        self.apps["different"]=dict(self.app,source="different")
        self.assertEqual(self.compare()["kind"],"msi")

    def test_unreadable_event_and_untrusted_affinity_fail_closed(self):
        self.event["time"]="broken"
        self.observer = None
        self.assertEqual(self.compare()["kind"],"time")
        self.assertEqual(self.report["affinity"]["events"],"unavailable")
        row = self.report["affinity"]["rows"][0]
        for key,value in (("image","bad.exe"),("event","2022"),("kind","child"),("index",1),("depth",True)):
            old = row[key]
            row[key] = value
            with self.assertRaises(ValueError):
                logs.decode(json.dumps(self.report).encode())
            row[key] = old

    def test_only_observed_changed_registrations_count(self):
        self.report["changes"][0]["change"]="unknown"
        self.assertEqual(watch.evidence(self.report,self.after,None,True)["rows"],[])
        self.report["changes"][0]["change"]="changed"
        self.report["changes"][0]["before"]=dict(self.app,version="0.9")
        self.assertEqual(watch.evidence(self.report,self.after,None,True)["rows"][0]["kind"],"msi")


class RelationshipTests(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from threading import Event
        import desktop_account
        root = TemporaryDirectory(dir=Path(__file__).resolve().parent/"fixtures")
        self.addCleanup(root.cleanup)
        self.home = Path(root.name)/"ClearSweep"
        self.sid = desktop_account.require_account()
        self.stop = Event()
        self.report = sample()
        self.report["changes"][1] = dict(self.report["changes"][0],path="other",
            after=dict(self.report["changes"][0]["after"],name="Other",source="other",location=""))
        self.report["finished"].update(files=1,registrations=2)
        self.report["affinity"] = watch.evidence(self.report,dict(apps={}),None,False)
        self.path = engine.save_report(self.home,self.sid,self.report)

    def read(self):
        items = logs.catalog(self.home,self.stop)["rows"]
        return logs.resolve(self.home,items,self.stop)[0]

    def test_manual_roles_are_separate_switchable_and_removable(self):
        original = self.path.read_bytes()
        updated = logs.save_role(self.home,self.sid,self.report,0,"main")
        updated = logs.save_role(self.home,self.sid,updated,1,"extra")
        self.assertEqual(self.read()["roles"],[dict(index=0,role="main"),dict(index=1,role="extra")])
        updated = logs.save_role(self.home,self.sid,updated,1,"main")
        self.assertEqual(self.read()["roles"],[dict(index=1,role="main")])
        updated = logs.save_role(self.home,self.sid,updated,0,"independent")
        self.assertEqual(self.read()["roles"][0]["role"],"independent")
        updated = logs.save_role(self.home,self.sid,updated,0,"unset")
        logs.save_role(self.home,self.sid,updated,1,"unset")
        self.assertEqual(self.read(),self.report)
        self.assertEqual(original,self.path.read_bytes())

    def test_concurrent_edit_or_changed_log_requires_new_review(self):
        changed = logs.save_role(self.home,self.sid,self.report,0,"main")
        with self.assertRaises(ValueError):
            logs.save_role(self.home,self.sid,self.report,1,"main")
        self.path.write_bytes(logs._canonical(dict(self.report,package="other.exe")))
        with self.assertRaises(ValueError):
            logs.save_role(self.home,self.sid,changed,1,"extra")
        with self.assertRaises(ValueError):
            self.read()

    def test_rejects_unknown_roles_and_files_and_copied_labels(self):
        for index,label in ((2,"main"),(-1,"main"),(True,"main"),(0,"remove")):
            with self.assertRaises(ValueError):
                logs.save_role(self.home,self.sid,self.report,index,label)
        with self.assertRaises(ValueError):
            logs.decode(logs._canonical(dict(self.report,roles=[dict(index=0,role="main"),dict(index=1,role="main")])))
        changed = logs.save_role(self.home,self.sid,self.report,0,"main")
        self.assertEqual(logs.decode(logs._canonical(changed)),[changed])
        with self.assertRaises(ValueError):
            logs.decode(logs._canonical(changed),local=True)

    def test_follow_up_chain_and_export_keep_each_observation(self):
        first = dict(sample(2),continuation=logs.next_session(self.report,"firstRun"))
        update = dict(sample(3),continuation=logs.next_session(first,"update"))
        for report in (first,update):
            self.assertEqual(logs.batch(report),self.report["id"])
            engine.save_report(self.home,self.sid,report)
        self.assertEqual(update["continuation"]["parent"],first["id"])
        selected = logs.catalog(self.home,self.stop)["rows"]
        self.assertTrue(all(self.report["id"] in row["search"] for row in selected))
        reports = logs.resolve(self.home,selected,self.stop)
        file = logs.export(self.home.parent,self.home,self.sid,"ClearSweep-Tracking-20261001-120000-abcdef01.json",reports)
        self.assertEqual(logs.read(file)[0],reports)
        with self.assertRaises(ValueError):
            logs.next_session(first,"run")
        with self.assertRaises(ValueError):
            logs.decode(logs._canonical(dict(first,continuation=logs.next_session(first,"update"))))


class TrackingChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_opt_in_is_per_session_only_and_discard_stops_observation(self):
        b = Backend()
        b.navigate(8)
        t = b.tracking
        self.assertFalse(t.observe)
        t.setObserve(True)
        t._package = str(Path(__file__).with_suffix(".exe"))
        t._baseline = dict(package=t.package,proof=dict(stamp="A"*64,bytes=10))
        t.setObserve(False)
        self.assertTrue(t.observe)
        with patch("install_tracking.Observer") as observer,patch("install_tracking.QThreadPool.globalInstance"):
            t.askLaunch()
            b.cancel()
            observer.assert_not_called()
            t.askLaunch()
            b.accept()
            t._task.signals.done.emit(dict(pid=1234,created="12345"),"")
            observer.assert_called_once()
            t.reset()
            b.accept()
            observer.return_value.stop.set.assert_called_once()
            self.assertFalse(t.observe)
            self.assertIsNone(t._watch)


if __name__=="__main__":
    unittest.main()
