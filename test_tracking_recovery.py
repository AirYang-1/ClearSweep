"""Exercise one-item review with disposable observations, never a real uninstaller."""
import copy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

import desktop_account
from install_observation import evidence
from operations import OperationJournal
from qt_app import Backend
from space_analysis import snapshot_identity
from test_tracking_logs import sample
import tracking_engine as engine
import tracking_logs as logs
import tracking_recovery as recovery


def fixture(folder):
    root = folder/"Example"
    root.mkdir()
    file = root/"sample.txt"
    file.write_text("first")
    item = sample()
    item["started"].update(rootState="absent",rootId="")
    item["finished"].update(rootId=snapshot_identity(root.lstat()),files=1)
    item["directory"] = str(root)
    item["changes"] = item["changes"][:2]
    item["counts"]["added"] = 2
    app = item["changes"][0]["after"]
    app["location"] = str(root)
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Example"
    app["source"] = item["changes"][0]["path"] = "HKEY_CURRENT_USER\\"+key
    task = item["changes"][1]
    stat = file.lstat()
    task["path"] = file.name
    task["after"].update(size=stat.st_size,modified=stat.st_mtime_ns,identity=snapshot_identity(stat))
    after = dict(apps={engine._registration_key(app):app})
    observation = dict(state="ended",samples=4,skipped=0,children=[(134112345678901234,str(root/"Demo.exe"),1)])
    item["affinity"] = evidence(item,after,observation,True)
    current = dict(app,id="CurrentUser / Registry64/"+key,key=key,registryRevision=app["revision"],
                   category="apps",readOnly=False,hive="CurrentUser",command='"'+str(root/"demo-uninstall.exe")+'"')
    return item,current,file


def proof(action,**params):
    if action=="tracking-proof":
        return dict(rootId=":".join(["A"*16]*4),stamps=["B"*64])
    if action=="tracking-inspect" and params.get("path"):
        return dict(kind="file",path=params["path"],stamp=params["stamp"])
    raise AssertionError(action)


class LocalReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        directory = TemporaryDirectory(dir=Path(__file__).resolve().parent/"fixtures")
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.home = self.folder/"ClearSweep"
        self.report,self.current,self.file = fixture(self.folder)
        self.stop = Event()
        self.sid = desktop_account.require_account()
        with patch.object(recovery,"invoke",side_effect=proof):
            recovery.seal(self.report,self.sid,self.stop,lambda *_:None)
        self.log = engine.save_report(self.home,self.sid,self.report)

    def inspect(self,index=1):
        return recovery.inspect(self.home,self.report,index,self.sid,self.stop)

    def test_file_scope_matches_only_stamped_file(self):
        with patch.object(recovery,"invoke",side_effect=proof):
            action,payload = self.inspect()
            self.assertEqual((action,payload["path"]),("tracking-recycle",str(self.file)))
            self.assertNotIn("app",payload)
            self.assertNotIn("command",payload["tracking"])
            self.file.write_text("later data")
            with self.assertRaisesRegex(ValueError,recovery.CHANGED):
                self.inspect()

    def test_ineligible_records_no_native_submission(self):
        for mutation in ("shared","system","time","incomplete","independent","preexisting","missing","unmarked","version"):
            data = copy.deepcopy(self.report)
            row = data["changes"][0]
            if mutation=="shared":
                row["shared"] = True
            elif mutation=="system":
                row["after"]["restricted"]=True
            elif mutation=="time":
                data["affinity"]["rows"][0]["kind"]="time"
            elif mutation=="incomplete":
                data["finished"]["gaps"]={"unreadable":1}
            elif mutation=="independent":
                data.update(roles=[dict(index=0,role="independent")])
            elif mutation=="preexisting":
                data["started"]["rootState"]="present"
            elif mutation=="missing":
                data["changes"][1]["change"]="missing"
            elif mutation=="unmarked":
                del data["recovery"]
            elif mutation=="version":
                row["after"]["version"]=""
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                recovery.request(data,1)

    def test_missing_or_changed_native_fields_leave_files_untouched(self):
        with patch.object(recovery,"invoke",return_value=dict(kind="file",stamp="X",path=str(self.file))):
            with self.assertRaises(ValueError):
                self.inspect()
        with patch.object(recovery,"invoke",return_value=dict(kind="uninstall",app=dict(self.current,version="2"))):
            with self.assertRaisesRegex(ValueError,recovery.COMMAND):
                self.inspect(0)
        with patch.object(recovery,"invoke",return_value=dict(kind="orphan",app=self.current)):
            self.assertEqual(self.inspect(0)[0],"remove-registry")
        self.assertEqual(self.file.read_text(),"first")

    def test_links_overlaps_or_incomplete_snapshot_cannot_get_proofs(self):
        del self.report["recovery"]
        with patch.object(recovery,"invoke",side_effect=proof) as call:
            self.report["started"]["gaps"]={"limit":1}
            recovery.seal(self.report,self.sid,self.stop,lambda *_:None)
            self.assertNotIn("recovery",self.report)
            self.report["started"]["gaps"]={}
            other = copy.deepcopy(self.report["changes"][0])
            other["after"]["location"]=str(self.file.parent/"Second")
            self.report["changes"].append(other)
            recovery.seal(self.report,self.sid,self.stop,lambda *_:None)
            self.report["changes"].pop()
            os.link(self.file,self.file.with_suffix(".alias"))
            recovery.seal(self.report,self.sid,self.stop,lambda *_:None)
            call.assert_not_called()
        self.assertNotIn("recovery",self.report)

    def test_external_log_does_not_make_invalid_proof_valid(self):
        for field,value in (("owner",True),("rootId","x"),("files",[]),
                            ("files",[dict(index=0,stamp="B"*64)]),("files",[dict(index=1,stamp="wrong")])):
            data = copy.deepcopy(self.report)
            data["recovery"][field] = value
            with self.subTest(field=field),self.assertRaises(ValueError):
                logs.decode(logs._canonical(data))
        self.assertNotIn("command",self.log.read_text(encoding="utf8"))

    def test_old_confirmation_after_role_or_file_change_cannot_run(self):
        b = Backend()
        b._journal = OperationJournal(self.home/"Operations")
        b.navigate(8)
        t = b.tracking
        t.load_local(self.report)
        with patch("install_tracking.QThreadPool.globalInstance"),patch.object(recovery,"invoke",side_effect=proof), \
                patch.object(b,"_submit") as submit:
            t.checkAction(self.report["id"],1)
            t._task.run()
            self.assertEqual(b.confirmAcceptText,"移入回收站")
            logs.save_role(self.home,self.sid,self.report,0,"independent")
            b.accept()
            t._task.run()
            self.assertEqual(t.error,logs.STALE)
            submit.assert_not_called()

    def test_registration_command_reloaded_and_checked_again_after_accept(self):
        b = Backend()
        b._journal = OperationJournal(self.home/"Operations")
        b.navigate(8)
        t = b.tracking
        t.load_local(self.report)
        choice = dict(kind="uninstall",app=self.current)
        with patch("install_tracking.QThreadPool.globalInstance"),patch.object(recovery,"invoke",return_value=choice) as native, \
                patch.object(b,"_submit") as submit:
            t.checkAction(self.report["id"],0)
            t._task.run()
            self.assertEqual(b.confirmAcceptText,"启动卸载")
            b.cancel()
            submit.assert_not_called()
            t.checkAction(self.report["id"],0)
            t._task.run()
            b.accept()
            native.return_value=dict(kind="uninstall",app=dict(self.current,command="changed"))
            t._task.run()
            submit.assert_not_called()
            self.assertEqual(t.error,recovery.COMMAND)
            native.return_value=choice
            t.checkAction(self.report["id"],0)
            t._task.run()
            b.accept()
            t._task.run()
            submit.assert_called_once()
            self.assertEqual(submit.call_args.args,("uninstall",))
            self.assertEqual(submit.call_args.kwargs["app"]["command"],self.current["command"])

    def test_cancelled_or_late_probe_has_no_action(self):
        b = Backend()
        b._journal = OperationJournal(self.home/"Operations")
        b.navigate(8)
        t = b.tracking
        t.load_local(self.report)
        with patch("install_tracking.QThreadPool.globalInstance"),patch.object(recovery,"invoke",side_effect=proof), \
                patch.object(b,"_submit") as submit:
            t.checkAction(self.report["id"],1)
            t.stop()
            t._task.run()
            self.assertFalse(b._pending)
            t.checkAction(self.report["id"],1)
            b.navigate(0)
            t._task.run()
            self.assertFalse(b._pending)
            submit.assert_not_called()


if __name__=="__main__":
    unittest.main()
