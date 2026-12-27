"""Isolated fixtures. Do not observe a user's home, drives or running applications."""
from dataclasses import replace
import os
from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

import activity_engine as disk
from folder_activity import display
from qt_app import Backend


def entry(name="sample.txt",serial=1,size=64,mtime=25):
    return disk.Entry(name,(serial,963),size,mtime)


def frames():
    a=entry("notes.txt",1,4096)
    b=entry("preview.png",2,32768)
    c=entry("notes.txt",1,5632,27)
    d=entry("preview-final.png",2,32768)
    extra=entry("data.csv",3,77824)
    return [
        disk.Sample(0,2,1,(None,None),()),
        disk.Sample(1000,3,1,(24576,8192),(disk.Change(1000,1,None,extra),)),
        disk.Sample(2000,3,1,(524288,1024),(disk.Change(2000,2,a,c),)),
        disk.Sample(3000,2,1,(1024,32768),(disk.Change(3000,3,extra,None),)),
        disk.Sample(4000,2,1,(120832,57344),(disk.Change(4000,4,b,d),))]


class Algorithm(unittest.TestCase):
    def test_rename_and_modification_use_identity_not_similarity(self):
        a=entry()
        b=replace(a,name="中文 Ａ.txt",size=0)
        self.assertEqual(list(disk.differences({a.name:a},{b.name:b},101)),[disk.Change(101,4,a,b)])
        c=replace(a,modified=a.modified+1)
        self.assertEqual(list(disk.differences({a.name:a},{c.name:c},203)),[disk.Change(203,2,a,c)])
        self.assertFalse(list(disk.differences({a.name:a},{a.name:a},303)))

    def test_replaced_file_and_hardlinks_do_not_invent_a_rename(self):
        a=entry()
        b=replace(a,identity=(2,999))
        self.assertEqual([r.kind for r in disk.differences({a.name:a},{b.name:b},1)],[3,1])
        alias=replace(a,name="alias")
        new=replace(a,name="other")
        result=list(disk.differences({a.name:a,alias.name:alias},{a.name:a,new.name:new},1))
        self.assertEqual([r.kind for r in result],[3,1])

    def test_redaction_has_no_filename_id_process_path_or_formula(self):
        a=entry("=user.csv",549123)
        b=replace(a,name="+Secret新建.csv",size=555)
        raw=disk.export_csv([disk.Change(1500,4,a,b),disk.Change(2500,3,b,None)],True,False,str)
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        text=raw.decode("utf-8-sig")
        self.assertEqual(text.count("F001"),2)
        for private in ("549123","user","Secret",".csv","新建","\\"):
            self.assertNotIn(private,text)
        self.assertIn("已停止,1500,重命名,F001,64,555",text)
        self.assertNotIn("\u202e",display("abc\u202etxt"))

    def test_unknown_rates_missing_instead_of_zero(self):
        with disk.VolumeRates("?:") as measurement:
            self.assertEqual(measurement.sample(),(None,None))
            self.assertEqual(measurement.sample(),(None,None))
        meter=disk.VolumeRates("E:")
        meter.counters=[1,2]
        meter.collect=lambda query:1
        self.assertEqual(meter.sample(),(None,None))
        meter.collect=lambda query:0
        def sample(counter,format,ptype,out):
            out._obj.status=0 if counter==1 else 0xC0000BC6
            out._obj.value=0
            return 0
        meter.get=sample
        self.assertEqual(meter.sample(),(None,None))
        self.assertEqual(meter.sample(),(0,None))

    def test_broken_record_never_generates_removals(self):
        for buf in (b"abc",bytearray(104),disk._RECORD.pack(7,22,23,24,0,2,25)+b"A\0"):
            with self.assertRaises(ValueError):
                list(disk._entries(buf))

    def test_bad_time_never_loads_rules(self):
        for value in (0,1,61,True,15.0,"15"):
            with self.assertRaises(ValueError):
                disk.observe("unused",value,"sid",Event(),self.fail,self.fail)
        stop=Event()
        stop.set()
        self.assertTrue(disk.observe("unused",15,"sid",stop,self.fail,self.fail)["cancelled"])

    def test_no_disk_access_for_unc_roots_streams_and_parent_components(self):
        with patch("activity_engine._drive",side_effect=AssertionError):
            for value in ("C:\\",r"\\server\share\sub",r"C:\bad\..\go",r"C:\file:stream",
                          r"\\?\E:\data",r"temp\sub",r"D:\NUL\test",""):
                with self.assertRaises(ValueError):
                    disk.root_id(value)
        with patch("activity_engine._drive",return_value=3),patch("activity_engine._plain",side_effect=AssertionError):
            for value in (r"C:\Windows\logs",r"E:\OneDrive\private",r"E:\System Volume Information",
                          r"C:\Data\some\AppData\Local",r"E:\work\.ssh",r"C:\Users\Other\Downloads"):
                with self.assertRaises(ValueError):
                    disk.root_id(value)

    def test_excluded_parent_and_short_names(self):
        with patch("activity_engine.root_id",return_value=(1,2,3)),patch("activity_engine.revision",return_value=()),\
                patch("desktop_account.require_account",return_value="s"):
            def rules(action,**kwargs):
                return dict(scope=kwargs["directory"],paths=[r"D:\Data"],version=1)
            with self.assertRaisesRegex(ValueError,disk.BLOCKED):
                disk.scope_of(r"D:\DATA\folder","s",rules)
            disk.scope_of(r"D:\database","s",rules)
        self.assertFalse(disk._permitted("Very Long Name.txt",32,r"D:\test",{r"d:\test\verylo~1.txt"},"VERYLO~1.TXT"))
        for name,attr in (("secrets.pfx",32),(".config",32),("login data",32),("f.txt",0x400),
                          ("cloud",0x400000),("cloud",0x1000),("subdir",16),("system",4),("hidden",2)):
            self.assertFalse(disk._permitted(name,attr,r"D:\test",set(),""))


@unittest.skipUnless(sys.platform=="win32","Windows directory handles")
class LocalFolder(unittest.TestCase):
    def setUp(self):
        # Place our own disposable subdirectory under the checkout, not AppData.
        temp=tempfile.TemporaryDirectory(prefix="sample-",dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.d=str(self.root)
        self.excluded=[]
        self.actions=[]
        self.stop=Event()
        account=patch("desktop_account.require_account",return_value="sid")
        account.start()
        self.addCleanup(account.stop)
        revision=patch("activity_engine.revision",return_value=())
        self.revision=revision.start()
        self.addCleanup(revision.stop)

    def invoke(self,action,**values):
        self.assertEqual(values["expectedAccount"],"sid")
        self.actions.append(action)
        if action=="exclusions":
            return dict(version=1,scope=self.d,paths=list(self.excluded))
        self.assertEqual(action,"file-locks")
        return dict(path=values["path"],rows=[dict(pid=951,image=r"D:\Private\example.exe",canClose=True)])

    def observe(self,callback):
        # Accelerate the clock; use the actual Windows folder handle and directory records.
        current=[0.]
        def wait(delay):
            current[0]+=delay
            return self.stop.is_set()
        with patch.object(self.stop,"wait",side_effect=wait),patch("activity_engine.VolumeRates") as meter:
            meter.return_value.__enter__.return_value.sample.return_value=(None,None)
            return disk.observe(self.d,15,"sid",self.stop,self.invoke,callback,clock=lambda:current[0])

    def test_top_level_changes_stopping_and_exclusions(self):
        changes=[]
        f=self.root/"文件 A.txt"
        new=self.root/"renamed.txt"
        skip=self.root/"excluded.txt"
        self.excluded.append(str(skip).upper())
        sub=self.root/"child"
        sub.mkdir()
        def collect(frame):
            changes.extend(frame.changes)
            if frame.ms==0:
                (sub/"never.txt").write_bytes(b"test")
                skip.write_bytes(b"skip")
                f.write_bytes(b"a")
            if frame.ms==1000:
                self.assertEqual((frame.count,frame.skipped),(1,2))
                f.write_bytes(b"ab")
            if frame.ms==2000:
                f.rename(new)
            if frame.ms==3000:
                new.unlink()
            if frame.ms==4000:
                self.stop.set()
        result=self.observe(collect)
        self.assertTrue(result["cancelled"])
        self.assertEqual([c.kind for c in changes],[1,2,4,3])
        self.assertEqual(self.actions,["exclusions"])

    def test_moving_to_and_from_exclusions_is_not_a_creation_or_deletion(self):
        visible=self.root/"visible.txt"
        excluded=self.root/"excluded.txt"
        visible.touch()
        self.excluded.append(str(excluded))
        frames=[]
        def collect(frame):
            frames.append(frame)
            if frame.ms==0:
                visible.rename(excluded)
            elif frame.ms==1000:
                excluded.rename(visible)
            else:
                self.stop.set()
        self.observe(collect)
        self.assertEqual([f.count for f in frames],[1,0,1])
        self.assertFalse(any(f.changes for f in frames))

    def test_limits_and_multi_buffer_scan(self):
        for index in range(620):
            (self.root/f"{index:03d}-testing.dat").touch()
        scope=disk.scope_of(self.d,"sid",self.invoke)
        with disk.Directory(scope) as source:
            self.assertEqual(len(source.snapshot(self.stop)[0]),620)
            self.assertEqual(len(source.snapshot(self.stop)[0]),620)
            with patch("activity_engine.MAX_ITEMS",600),self.assertRaisesRegex(ValueError,"3,000"):
                source.snapshot(self.stop)
        def collect(frame):
            if frame.ms==0:
                for index in range(306):
                    (self.root/f"{index:03d}-testing.dat").write_bytes(b"1")
            else:
                self.assertEqual(len(frame.changes),300)
        self.assertTrue(self.observe(collect)["limited"])

    def test_aborted_or_incomplete_sample_makes_no_fake_deletions(self):
        (self.root/"f").touch()
        seen=[]
        def collect(frame):
            seen.append(frame)
            self.revision.return_value=(1,2,3)
        with self.assertRaisesRegex(ValueError,disk.CHANGED):
            self.observe(collect)
        self.assertEqual(len(seen),1)
        self.assertFalse(seen[0].changes)

    def test_explicit_owner_query_redacts_paths_and_rejects_replacement(self):
        f=self.root/"test.txt"
        f.write_bytes(b"test")
        scope=disk.scope_of(self.d,"sid",self.invoke)
        with disk.Directory(scope) as source:
            item=source.snapshot(self.stop)[0][f.name]
        result=disk.occupants(scope,item,"sid",self.stop,self.invoke)
        self.assertEqual(result["owners"],[dict(pid="951",image="example.exe")])
        f.write_bytes(b"12345")
        with self.assertRaisesRegex(ValueError,disk.STALE):
            disk.occupants(scope,item,"sid",self.stop,self.invoke)
        self.assertEqual(self.actions.count("file-locks"),1)
        self.excluded=[str(f)]
        with self.assertRaisesRegex(ValueError,disk.CHANGED):
            disk.occupants(scope,item,"sid",self.stop,self.invoke)
        self.assertEqual(self.actions.count("file-locks"),1)

    def test_folder_changed_after_confirmation(self):
        with self.assertRaisesRegex(ValueError,disk.CHANGED):
            disk.observe(self.d,15,"sid",self.stop,self.invoke,self.fail,expected=(100,200,300))


class PageFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.backend=Backend()
        self.backend.navigate(4)
        self.backend.setSpaceSection(12)
        self.view=self.backend.folderActivity
        self.folder=r"E:\Fixture\Sample"
        self.scope=disk.Scope(self.folder,(1,2,3),(),frozenset())
        pool=patch("qt_app.QThreadPool.globalInstance")
        self.jobs=pool.start().return_value.start
        self.addCleanup(pool.stop)
        self.select()

    def select(self):
        with patch("activity_engine.root_id",return_value=self.scope.folder_id),\
                patch.object(self.backend.picker,"request",side_effect=lambda mode,title,callback:callback(self.folder)):
            self.view.choose()
        self.assertEqual(self.view.state["folder"],self.folder)

    def launch(self):
        self.backend.refresh()
        self.assertEqual(self.backend._pending[0],disk.OBSERVE)
        self.backend.accept()
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action,disk.OBSERVE)
        self.assertIsNone(job.record)
        return job

    def complete(self,stop=False):
        job=self.launch()
        for frame in frames():
            job.signals.snapshot.emit(frame)
        self.assertEqual(self.view.state["count"],4)
        if stop:
            self.backend.cancelScan()
        job.signals.done.emit(job.action,dict(scope=self.scope,cancelled=False,limited=False),"")
        return job

    def test_explicit_scope_first_and_cancel_never_dispatches(self):
        self.jobs.assert_not_called()
        self.view.preview()
        pending=self.backend._pending
        self.assertEqual(pending[1]["request"]["duration"],15)
        self.backend.cancel()
        self.assertFalse(self.backend._submit(disk.OBSERVE,**pending[1]))
        self.view.duration(250)
        self.assertEqual(self.view.state["duration"],15)
        self.view.duration(60)
        self.view.confirm(disk.OBSERVE,pending[1]["request"])
        self.jobs.assert_not_called()

    def test_stop_keeps_completed_samples_only_and_deletions_have_no_owner_button(self):
        self.complete(stop=True)
        self.assertEqual(self.view.state["message"],disk.STOPPED)
        self.assertEqual(self.view.state["elapsed"],4.0)
        for index in (0,2):
            self.view.select(index)
            self.assertFalse(self.view.state["canInspect"])
            self.view.inspect()
            self.assertIsNone(self.backend._pending)
        self.view.select(3)
        self.assertTrue(self.view.state["canInspect"])
        self.view.inspect()
        self.assertEqual(self.backend._pending[0],disk.INSPECT)
        self.backend.cancel()
        self.assertEqual(self.jobs.call_count,1)

    def test_frame_from_previous_task_and_late_failure_do_not_fill_new_scope(self):
        old=self.complete()
        job=self.launch()
        old.signals.snapshot.emit(frames()[-1])
        self.assertFalse(self.view.rows)
        old.signals.done.emit(disk.OBSERVE,None,disk.UNAVAILABLE)
        self.assertTrue(self.backend.busy)
        job.signals.snapshot.emit(frames()[1])
        job.signals.snapshot.emit(frames()[1])
        self.assertEqual(len(self.view.rows),1)
        job.signals.done.emit(disk.OBSERVE,None,disk.CHANGED)
        self.assertFalse(self.backend.busy or self.view.rows)
        self.assertEqual(self.view.state["message"],disk.CHANGED)

    def test_leave_or_exclusions_forget_running_observation_and_results(self):
        for changed in (False,True):
            with self.subTest(changed=changed):
                job=self.launch()
                job.signals.snapshot.emit(frames()[-1])
                if changed:
                    self.backend._refresh_exclusion_results()
                else:
                    self.backend.navigate(0)
                self.assertTrue(job.stop.is_set())
                job.signals.done.emit(disk.OBSERVE,dict(scope=self.scope,cancelled=True,limited=False),"")
                self.assertFalse(self.backend.busy or self.view.rows or self.view.state["folder"])
                self.backend.navigate(4)
                self.select()

    def test_exit_from_owner_check_rejects_late_reply(self):
        self.complete()
        self.view.select(3)
        self.view.inspect()
        self.backend.accept()
        job=self.jobs.call_args.args[0]
        self.backend.navigate(0)
        job.signals.done.emit(disk.INSPECT,dict(cancelled=False,owners=[dict(pid="12",image="sample")]),"")
        self.assertFalse(self.view.rows or self.view.state["owners"] or self.view.state["folder"])

    def test_export_does_not_follow_changed_filters_or_exclusions(self):
        self.complete()
        self.view.selectFilter(4)
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/"sample.csv"
            with patch.object(self.backend.picker,"request") as picker:
                self.view.exportEvents()
                save=picker.call_args.args[2]
                self.view.selectFilter(1)
                save(str(output))
                self.assertFalse(output.exists())
                self.view.exportEvents()
                with patch("activity_engine.verify",side_effect=ValueError()):
                    picker.call_args.args[2](str(output))
                self.assertFalse(output.exists() or self.view.rows)
                self.assertEqual(self.view.state["message"],disk.CHANGED)

    def test_report_and_activity_return_to_last_normal_tab(self):
        self.backend.setSpaceSection(3)
        self.backend.setSpaceSection(11)
        self.backend.setSpaceSection(12)
        self.backend.showScanPlan(False)
        self.assertEqual(self.backend.spaceSection,3)
        self.assertFalse(self.view.state["folder"])


if __name__=="__main__":
    unittest.main()
