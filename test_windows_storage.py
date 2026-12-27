"""Read-only Windows storage checks. Native actions are intercepted, never launched."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
from bridge_client import invoke
from qt_app import Backend
from space_analysis import scan_space, size_text
import windows_storage as storage
import windows_tools


def category(key, state="ready", size=1048576):
    scope = storage.SCOPES[key]
    service = key == "delivery"
    measured = state in ("ready","partial")
    files = int(bool(size and measured and not service))
    entry = dict(kind=key, state=state, files=files, skipped=int(state=="partial"),
                 allocated=None if service or not measured else size, limited=state=="partial")
    return dict(app=scope.name, type=key, rule="windows", managed=entry,
                path="" if service else "C:\\Example\\"+key, browsePath="", stamp="",
                measured=measured, bytes=size if measured else 0, size=size_text(size) if measured else "—",
                canClean=False, canBrowse=False, selected=False, risk="", reason="", source="", modelInfo=None)


def example():
    states = {"download":"partial","temporary":"denied","memory":"missing","dism":"excluded"}
    return [category(key,states.get(key,"ready"),0 if key=="font" else 8*1024*1024) for key in storage.SCOPES]


class SystemStorageTests(unittest.TestCase):
    def test_all_statuses_and_hidden_missing_sizes(self):
        data=storage.catalog(example(),True,"previous",size_text)
        rows={r["key"]:r for r in data["rows"]}
        self.assertEqual((len(rows),data["ready"]),(15,11))
        self.assertEqual(rows["delivery"]["disk"],"—")
        self.assertTrue(rows["delivery"]["measured"])
        self.assertNotEqual(rows["font"]["disk"],"—")
        for key in ("temporary","dism","memory"):
            self.assertEqual((rows[key]["size"],rows[key]["disk"]),("—","—"))
        self.assertTrue(rows["download"]["limited"] and rows["download"]["skipped"])
        self.assertIn("回退",rows["previous"]["explanation"])
        self.assertIn("私人信息",rows["crashes"]["explanation"])
        self.assertIn("重新下载",rows["delivery"]["explanation"])
        self.assertIn("变慢",rows["font"]["explanation"])
        for status in storage.STATES:
            self.assertEqual(storage.valid_item(category("temporary",status)),status not in ("unread","idle"))

    def test_tampered_or_writeable_data_is_rejected(self):
        original=example()
        self.assertTrue(storage.validate(original,"managed",False))
        for key,value in (("stamp","A"*64),("path",r"\\remote\share\data"),("rule","temp"),("selected",True),
                          ("canClean",True),("canBrowse",True),("browsePath","D:\\"),("modelInfo",{}),
                          ("bytes",True),("bytes",-1),("measured",False)):
            rows=deepcopy(original)
            rows[0][key]=value
            self.assertFalse(storage.validate(rows,"managed",False),key)
        for key,value in (("state","idle"),("state",[]),("files",True),("files",-1),("kind",{}),
                          ("kind","other"),("skipped",12001),("limited","1"),("allocated",-1),("script","")):
            row=category("temporary")
            row["managed"][key]=value
            self.assertFalse(storage.valid_item(row),key)
        for row in (dict(category("delivery"),path="D:\\Example"),category("delivery","missing"),
                    dict(category("temporary","missing"),bytes=1)):
            self.assertFalse(storage.valid_item(row))

    def test_order_and_incomplete_scopes_require_a_cancelled_scan(self):
        rows=example()
        for bad in ([], rows[:3], rows[1:], list(reversed(rows)), rows+[rows[0]]):
            self.assertFalse(storage.validate(bad,"managed",False))
        self.assertTrue(storage.validate(rows[:4],"managed",True))
        self.assertFalse(storage.validate(rows[1:],"managed",True))
        self.assertTrue(storage.validate(rows[:2][::-1],"system",False))
        self.assertFalse(storage.validate(rows[:3],"system",False))
        self.assertFalse(storage.validate([rows[0]]*2,"system",False))
        self.assertTrue(storage.validate([dict(rule="user")]+rows[:2],"system",False))
        self.assertFalse(storage.validate([dict(rule="windows")],"system",False))
        rows[0]=category("download","cancelled")
        self.assertFalse(storage.validate(rows,"managed",False))

    def test_bridge_validates_the_whole_report_before_display(self):
        def read(rows):
            reply=json.dumps(dict(ok=True,data=dict(items=rows,coverage=[],note="",ruleSet=None)))
            with patch("bridge_client.subprocess.run",return_value=subprocess.CompletedProcess([],0,reply,"")):
                return invoke("cache-scan",section="managed",custom="")["items"]
        self.assertEqual(read(example()),example())
        for rows in (example()[:-1],example()[1:]+[example()[0]],example()+[category("delivery")]):
            with self.assertRaisesRegex(RuntimeError,"系统存储"):
                read(rows)

    def test_protected_data_stays_out_of_normal_file_actions(self):
        for path in (r"C:\Windows.old\Downloads\test.pdf",r"D:\test\report.WER",r"D:\test\report.MDMP",
                     r"D:\Windows\Logs\CBS\example.log",r"D:\Data\Microsoft\Windows\WER\ReportArchive\x",
                     r"E:\Temp\FNTCACHE.DAT",r"E:\Windows\SoftwareDistribution\Download\file.bin"):
            self.assertTrue(storage.protected(path),path)
        self.assertFalse(storage.protected(r"C:\Windows.older\report.wer.old"))
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/"fixtures") as tmp:
            root=Path(tmp)
            for name in ("ordinary.pdf","copy.pdf","secret.dmp","trace.hdmp"):
                p=root/name
                p.write_bytes(b"identical synthetic files")
                stamp=time.time()-125*86400
                os.utime(p,(stamp,stamp))
            files=scan_space(root,Event(),lambda *args:None)["files"]
            self.assertEqual({r["name"] for r in files if r["systemDataProtected"]},{"secret.dmp","trace.hdmp"})
            duplicates=invoke("cache-scan",section="duplicates",custom=tmp)["items"]
            self.assertEqual({r["app"] for r in duplicates},{"ordinary.pdf","copy.pdf"})
            downloads=invoke("cache-scan",section="downloads",custom=tmp,age=30)["items"]
            self.assertTrue(all(not r["canClean"] for r in downloads if r["app"].endswith(("dmp","hdmp"))))
            self.assertEqual(len(list(root.iterdir())),4)
            for injected in (dict(custom=tmp),dict(rules=["windows"])):
                with self.assertRaisesRegex(RuntimeError,"固定范围"):
                    invoke("cache-scan",section="managed",**injected)

    def test_every_system_handoff_has_a_fixed_destination(self):
        with patch("windows_tools.os.startfile") as open_uri,patch("windows_tools.subprocess.Popen") as launch:
            for key in ("download","unknown","https://example.invalid","cleanmgr.exe /sagerun:1"):
                windows_tools.open_storage_tool(key)
            open_uri.assert_not_called()
            launch.assert_not_called()
            for key in ("delivery","fonts","recovery","update","troubleshoot","storage"):
                windows_tools.open_storage_tool(key)
            self.assertEqual([c.args[0] for c in open_uri.call_args_list],
                             ["ms-settings:"+v for v in ("delivery-optimization-activity","fonts","recovery",
                                                          "windowsupdate","troubleshoot","storagesense")])
            windows_tools.open_storage_tool("cleanup")
            self.assertEqual(launch.call_args.args[0],[str(windows_tools._system_directory()/"cleanmgr.exe")])


class SystemStorageFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.b=Backend()
        self.b._page=4
        pool=patch("qt_app.QThreadPool.globalInstance")
        self.start=pool.start().return_value.start
        self.addCleanup(pool.stop)

    def test_refresh_and_cancel_preserve_verified_prefix_without_cleanup(self):
        b=self.b
        b.showWindowsStorage("previous")
        self.assertEqual(b.spaceSection,9)
        self.assertEqual(b.windowsStorage["focus"],"previous")
        self.assertTrue(all(r["state"]=="idle" for r in b.windowsStorage["rows"]))
        b.refresh()
        job=self.start.call_args.args[0]
        self.assertEqual((job.action,job.payload["section"],job.payload["custom"]),("cache-scan","managed",""))
        self.assertNotIn("rules",job.payload)
        b.showWindowsStorage("delivery")
        self.assertEqual(b.windowsStorage["focus"],"previous")
        b.cancelScan()
        job.signals.done.emit(job.action,dict(items=example()[:3],scan=dict(cancelled=True),note=""),"")
        self.assertFalse(b.busy)
        self.assertEqual(b.windowsStorage["rows"][3]["state"],"unread")
        self.assertTrue(b.cacheInterruption)
        b.scanCaches()
        job=self.start.call_args.args[0]
        job.signals.done.emit(job.action,dict(items=example(),scan=dict(cancelled=False),note=""),"")
        self.assertEqual(b.windowsStorage["ready"],11)
        self.assertFalse(b.cacheInterruption)
        b._caches[0].update(canClean=True)
        b.toggleCache(0,True)
        self.assertFalse(b._caches[0]["selected"])
        b._caches[0].update(selected=True)
        b.recycleCaches()
        self.assertFalse(b._pending)
        self.assertEqual(self.start.call_count,2)

    def test_transfer_only_windows_rows_without_another_scan(self):
        b=self.b
        b.setSpaceSection(2)
        b._completed("cache-scan",dict(items=example()[:2],coverage=[],note="",
            ruleSet=dict(section="system",rules=b.cacheRuleSelection,version="2026.12.27.3")),"")
        b._caches.append(dict(path=r"C:\Example\Private",selected=True,canClean=True))
        b.showWindowsStorage("temporary")
        self.assertEqual(b.windowsStorage["focus"],"temporary")
        self.assertEqual(len(b._caches),2)
        self.assertFalse(any(r["canClean"] or r["selected"] for r in b._caches))
        self.assertEqual([r["state"] for r in b.windowsStorage["rows"][:3]],["partial","denied","unread"])
        self.assertIn("临时文件",b.cacheInterruption)
        self.start.assert_not_called()
        b.setSpaceSection(0)
        self.assertFalse(b.windowsStorage)
        self.assertFalse(b._caches)

    def test_only_valid_active_scope_can_open_tools(self):
        b=self.b
        with patch("windows_tools.open_storage_tool") as launch:
            b.openStorageTool("delivery",False)
            b.showWindowsStorage("unknown")
            self.assertNotEqual(b.spaceSection,9)
            b.showWindowsStorage("delivery")
            b.openStorageTool("untrusted",True)
            b._busy=True
            b.openStorageTool("delivery",False)
            b._busy=False
            launch.assert_not_called()
            b.openStorageTool("delivery",False)
            launch.assert_called_once_with("delivery")
            b.openStorageTool("delivery",True)
            launch.assert_called_with("cleanup")
