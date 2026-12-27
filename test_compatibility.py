"""Failure recovery and owned uninstaller compatibility; never uninstall user apps."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from threading import Event
import uuid

from PySide6.QtCore import QCoreApplication, QThreadPool
from bridge_client import UnverifiedResult, activity_paths, invoke, run_scan
from qt_app import Backend, native


class BridgeFailureTests(unittest.TestCase):
    def test_release_evidence_never_infers_trust_from_a_name_or_a_missing_signature(self):
        result = dict(digest="a"*64,windows="absent",publisher="",publisherId="",signature="none",signerId="")
        def check(row,signature=""):
            with patch("bridge_client.subprocess.run",return_value=self.result(json.dumps(dict(ok=True,data=row)))):
                return invoke("release-evidence",filename="sample.exe",signature=signature)
        self.assertEqual(check(result),result)
        for invalid in [dict(result,digest=""),dict(result,publisher="Publisher"),dict(result,files=[]),
                        dict(result,windows="trusted",publisher="No fingerprint"),dict(result,signature="verified"),
                        dict(result,windows="maybe"),dict(result,signerId="b"*64)]:
            with self.assertRaisesRegex(RuntimeError,"回执不完整"):
                check(invalid)
        with self.assertRaisesRegex(RuntimeError,"回执不完整"):
            check(result,"submitted")
        signed = dict(result,windows="trusted",publisher="Example",publisherId="a"*64,signature="verified",signerId="b"*64)
        self.assertEqual(check(signed,"signature"),signed)

    def test_rule_reversal_rejects_incoherent_counts_and_unverifiable_changes(self):
        rules=dict(version=1,paths=[],keys=[])
        def call(action,data):
            with patch("bridge_client.subprocess.run",return_value=self.result(json.dumps(dict(ok=True,data=data)))):
                return invoke(action,profile="{}",selection="{}")
        preview=dict(paths=[r"C:\Example"],keys=[],revision="A"*44,skipped=0)
        self.assertEqual(call("preview-undo-exclusions",preview),preview)
        self.assertEqual(call("undo-exclusions",dict(rules=rules,removed=1))["rules"],rules)
        for item in [dict(preview,revision="x"),dict(preview,skipped=True),dict(preview,paths=["p"]*257)]:
            with self.assertRaises(RuntimeError):
                call("preview-undo-exclusions",item)
        for invalid in [dict(removed=True,rules=rules),dict(removed=1),dict(removed=0,rules=dict(rules,paths=[""])),
                        dict(added=1,rules=rules),dict(removed=257,rules=rules),None]:
            with self.assertRaises(UnverifiedResult):
                call("undo-exclusions",invalid)

    def test_rescue_reply_must_match_the_explicit_input_and_permissions(self):
        def read(value):
            with patch("bridge_client.subprocess.run",return_value=self.result(json.dumps(dict(ok=True,data=value)))):
                return invoke("rescue", path=r"C:\Tester\App.exe")
        row = dict(app=dict(id="fixture"), canUninstall=True, canReview=True, evidence=["checked"])
        data = dict(input=r"C:\Tester\App.exe",target=r"C:\Tester\App.exe",kind="EXE",signature="",complete=True,items=[row])
        self.assertEqual(read(data),data)
        for bad in (dict(data,input=r"C:\B.exe",target=r"C:\B.exe"), dict(data, target=r"C:\Tester\B.exe"),
                    dict(data,complete=False), dict(data,items=[dict(row,evidence=[])]), dict(data,kind="unknown")):
            with self.assertRaises(RuntimeError):
                read(bad)
        limited = dict(data,complete=False,items=[dict(row,canUninstall=False,canReview=False)])
        self.assertEqual(read(limited),limited)

    def test_diagnostics_reject_identifiers_bad_sizes_and_provider_text(self):
        def read(action, data):
            with patch("bridge_client.subprocess.run",return_value=self.result(json.dumps(dict(ok=True,data=data)))):
                return invoke("diagnostic-"+action)
        cpu = dict(vendor="AMD", cores=8, threads=16)
        hardware = dict(processors=[cpu], memory=[dict(size=2**35)], graphics=None)
        self.assertEqual(read("hardware",hardware),hardware)
        for invalid in (dict(hardware,computer="Work"), dict(hardware,processors=[dict(cpu, name="Secret")]),
                        dict(hardware,processors=[dict(cpu,cores=True)]),dict(hardware,processors=[dict(cpu,threads=0)]),
                        dict(hardware,memory=[dict(size=2**64)]),dict(hardware,graphics=[dict(vendor="Private")])):
            with self.assertRaisesRegex(RuntimeError,"诊断摘要"):
                read("hardware",invalid)
        disk = dict(bus="NVMe",media="SSD",size=2**40)
        storage = dict(disks=[disk],volumes=[dict(size=None,free=None),dict(size=100,free=0)])
        self.assertEqual(read("storage",storage),storage)
        for invalid in (dict(storage,disks=[dict(disk,serial="1")]),dict(storage,disks=[dict(disk,bus="drive C")]),
                        dict(storage,volumes=[dict(size=1,free=2)]),dict(storage,volumes=[dict(size=1,free=None)]),
                        dict(storage,volumes=[dict(size=1,free=1,label="Work")]),dict(storage,disks=[disk]*129)):
            with self.assertRaisesRegex(RuntimeError,"诊断摘要"):
                read("storage",invalid)
        stop = Event()
        stop.set()
        with patch("bridge_client.subprocess.Popen") as start, self.assertRaisesRegex(RuntimeError,"已中断"):
            invoke("diagnostic-storage",scan_stop=stop)
        start.assert_not_called()

    def test_shell_catalog_does_not_accept_removal_or_unverified_archives(self):
        row = dict(kind="send",name="Example",path=r"C:\Fixture\SendTo\Example.lnk",scope="user",target="",
                   state="unknown",handler="",clsid="",ownerName="",ownerId="",proof="unresolved",evidence="",
                   revision="A"*64,canBackup=True,limit="")
        def read(action, data):
            response=self.result(json.dumps(dict(ok=True,data=data)))
            with patch("bridge_client.subprocess.run",return_value=response):
                return invoke(action)
        self.assertEqual(read("shell-catalog",dict(items=[row],gaps=[]))["items"],[row])
        for invalid in [dict(row,canRemove=True),dict(row,revision=""),dict(row,limit="excluded"),dict(row,scope="")]:
            with self.assertRaisesRegex(RuntimeError,"桌面集成数据不完整"):
                read("shell-catalog",dict(items=[invalid],gaps=[]))
        valid="C:\\Fixture\\ClearSweep\\Backups\\DesktopIntegration\\Shell-20261227-101010-"+"a"*32+".zip"
        self.assertEqual(read("shell-backup",dict(archive=valid))["archive"],valid)
        for path in [None, valid+".exe",valid.replace("DesktopIntegration","Other"),r"\\server\backup.zip"]:
            with self.assertRaisesRegex(RuntimeError,"未能核对备份回执"):
                read("shell-backup",dict(archive=path))

    def test_origins_accept_only_read_only_evidence(self):
        row = dict(name="Example", source="Run", kind="run", scope="current", account="", trigger="",
                   target=r"C:\Example\tool.exe", owner="Example", publisher="Example Ltd.",
                   evidence=r"C:\Example", proof="directory", state="registered")
        def read(rows, gaps):
            response = self.result(json.dumps(dict(ok=True, data=dict(items=rows, gaps=gaps))))
            with patch("bridge_client.subprocess.run",return_value=response):
                return invoke("startup-origins")
        self.assertEqual(read([row], ["service"])["items"], [row])
        for invalid in [dict(row, command="secret"), dict(row, manage=True), dict(row, owner=""),
                        dict(row, proof="shared"),dict(row, account=None),dict(row, kind="new")]:
            with self.assertRaisesRegex(RuntimeError, "启动来源数据不完整"):
                read([invalid], [])
        with self.assertRaisesRegex(RuntimeError, "启动来源数据不完整"):
            read([row], ["unknown"])

    def test_advanced_report_allows_read_only_typed_evidence_only(self):
        row = dict(kind="service",role="binary",source="HKLM",name="Example",view="",target="",
                   use="stopped",start="disabled",references=["Child"],needs=["Network"],
                   status="unknown",shared=True,partial=False)
        component = dict(row, kind="msi",role="component",start="",use="source",needs=[])
        def read(items,**extra):
            data=dict(origin="live",installer="installed",items=items,gaps=[])
            data.update(extra)
            with patch("bridge_client.subprocess.run",return_value=self.result(json.dumps(dict(ok=True,data=data)))):
                return invoke("advanced-evidence")
        self.assertEqual(read([row,component])["items"],[row,component])
        for invalid in [dict(row,canClean=False),dict(row,command="secret"),dict(row,role="open"),
                        dict(row,use="installed"),dict(row,start="active"),dict(row,shared=1),dict(row,partial=None),
                        dict(row,needs="Network"),dict(row,source=""),dict(row,references=["a"]*49),
                        dict(component,use="running"),dict(component,status="definitely"),dict(component,view="16")]:
            with self.assertRaisesRegex(RuntimeError,"高级证据不完整"):
                read([invalid])
        for invalid in (dict(origin="unknown"),dict(gaps=["unrecognized"]),dict(installer="OK"),dict(items=[row]*1025)):
            with self.assertRaisesRegex(RuntimeError,"高级证据不完整"):
                read(**dict({"items":[row]},**invalid))

    def test_service_task_details_have_no_writable_or_unbounded_fields(self):
        row = dict(name="Service",source="HKLM",kind="service",scope="service",account="LocalService",trigger="",
                   target="",owner="",publisher="",evidence="",proof="unresolved",state="manual",
                   code="Example",runtime="running",complete=True,requires=["RPC"],groups=[],requiredBy=[],
                   triggers=[],conditions=[])
        task = dict(row,kind="task",scope="user",runtime="ready",state="enabled",requires=[],
                    triggers=["wnf:off","idle","logon"],conditions=["ac","network"])
        def read(items,**args):
            response=self.result(json.dumps(dict(ok=True,data=dict(items=items,gaps=[]))))
            with patch("bridge_client.subprocess.run",return_value=response):
                return invoke("startup-origins",**args)
        self.assertEqual(read([row,task],scope="services")["items"],[row,task])
        with self.assertRaisesRegex(RuntimeError,"启动来源数据不完整"):
            read([row])
        for invalid in [dict(row,manage=False),dict(row,runtime="enabled"),dict(row,requires="single"),
                        dict(row,complete=False),dict(row,scope="user"),dict(row,triggers=["boot"]),
                        dict(task,conditions=["secret"]),dict(task,requiredBy=["key"]),dict(task,rawXml="text"),
                        dict(task,command="secret"),dict(task,triggers=["idle"]*49),dict(task,complete=1),
                        dict(task,code=""),dict(task,triggers=[None])]:
            with self.assertRaisesRegex(RuntimeError,"启动来源数据不完整"):
                read([invalid],scope="services")

    def result(self, text, code=0, stderr=''):
        return subprocess.CompletedProcess([], code, text, stderr)

    def test_bad_results_fail_without_retry(self):
        cases=[('',-1073741515),('not json',0),('[]',0),('{"ok":"true","data":[]}',0),('{"ok":true}',0),('{"ok":true,"data":[]}',1)]
        for text,code in cases:
            with self.subTest(text=text,code=code),patch('bridge_client.subprocess.run',return_value=self.result(text,code)) as run:
                with self.assertRaisesRegex(RuntimeError,'读取应用清单失败'):invoke('inventory')
                run.assert_called_once()

    def test_timeout_and_missing_engine_are_actionable(self):
        for error,expected in [(subprocess.TimeoutExpired('owned fixture',180),'超时'),(FileNotFoundError('owned fixture engine missing'),'无法启动')]:
            with patch('bridge_client.subprocess.run',side_effect=error) as run:
                with self.assertRaisesRegex(RuntimeError,expected):invoke('inventory')
                run.assert_called_once()

    def test_marker_unicode_and_native_error_remain_readable(self):
        good='\ufeffowned diagnostic\nCLEARSWEEP_RESULT:'+json.dumps(dict(ok=True,data='中文路径'),ensure_ascii=False)
        with patch('bridge_client.subprocess.run',return_value=self.result(good)):
            self.assertEqual(invoke('cache-recycle'),'中文路径')
        with patch('bridge_client.subprocess.run',return_value=self.result(json.dumps(dict(ok=False,error='原生错误详情')),1)):
            with self.assertRaisesRegex(RuntimeError,'原生错误详情'):invoke('uninstall')

    def test_malformed_payload_does_not_reach_the_ui(self):
        for action,data in [('inventory',None),('startup',dict(items=[None])),('cleanup',dict(items='bad')),('uninstall',dict(exitCode='0',canReview=True)),('cache-recycle',False)]:
            with self.subTest(action=action),patch('bridge_client.subprocess.run',return_value=self.result(json.dumps(dict(ok=True,data=data)))):
                with self.assertRaises(RuntimeError):invoke(action)
        for action in ("cleanup", "cache-scan"):
            for stamp in (None, "FF", "Z"*64):
                row = dict(kind="文件夹", path=r"C:\sample", canClean=True, stamp=stamp, bytes=0, measured=True)
                result = self.result(json.dumps(dict(ok=True, data=dict(items=[row], coverage=[]))))
                with self.subTest(action=action, stamp=stamp), patch('bridge_client.subprocess.run', return_value=result):
                    with self.assertRaisesRegex(RuntimeError, "审阅数据不完整"):
                        invoke(action)

    def test_cache_scan_rejects_unverifiable_rule_sets_and_mixed_evidence(self):
        applied = dict(version="2026.12.27.1", section="apps", rules=["ai","browser"])
        row = dict(rule="browser", measured=True, bytes=0, canClean=False)
        gap = dict(rule="ai", app="test", reason="limit", path="test", limit=1, canBrowse=True)
        valid = dict(items=[row], coverage=[gap], ruleSet=applied)
        cases = [dict(valid,ruleSet=r) for r in (None, {}, dict(applied,version=""),
            dict(applied,version="2026.02.30.1"),dict(applied,section="models"),dict(applied,rules=["ai"]),
            dict(applied,rules=["ai","ai"]),dict(applied,rules=["browser","ai"]),dict(applied,unknown="data"))]
        cases += [dict(valid,items=[dict(row,rule="social")]),dict(valid,coverage=[dict(gap,rule="temp")])]
        for item in [valid]+cases:
            result = self.result(json.dumps(dict(ok=True, data=item)))
            with self.subTest(item=item),patch("bridge_client.subprocess.run",return_value=result):
                if item is valid:
                    self.assertEqual(invoke("cache-scan",section="apps",rules=["browser","ai"])["ruleSet"], applied)
                else:
                    with self.assertRaisesRegex(RuntimeError,"规则版本"):
                        invoke("cache-scan",section="apps",rules=["browser","ai"])

    def test_checked_recycle_receipt_cannot_change_cache_rule_version(self):
        from bridge_client import check_change_receipt, UnverifiedResult
        payload = dict(paths=["fixture"], desktopSid="account", section="apps", rules=["browser"],
                       ruleVersion="2026.12.27.1")
        data = dict(account="account",message="",error="",items=[dict(path="fixture", recycledPath="bin")])
        for version in (None, "", "2026.12.27.2", 1):
            with self.subTest(version=version),self.assertRaisesRegex(UnverifiedResult, "规则版本"):
                check_change_receipt("cache-recycle",payload,dict(data,ruleVersion=version))
        check_change_receipt("cache-recycle",payload,dict(data,ruleVersion=payload["ruleVersion"]))

    def test_invalid_coverage_and_unmeasured_cleanup_are_rejected(self):
        gap = dict(rule="temp", app="Temp", reason="匹配文件上限", path=r"C:\temp", limit=1500, canBrowse=True)
        row = dict(measured=False, bytes=0, canClean=False)
        for gaps, item in (([None], row), ([dict(gap, path="")], row), ([dict(gap, limit=0)], row),
                           ([], dict(row, bytes=55)), ([], dict(row, canClean=True, path="X", stamp="F"*64))):
            result = self.result(json.dumps(dict(ok=True, data=dict(items=[item], coverage=gaps))))
            with self.subTest(gaps=gaps, item=item), patch('bridge_client.subprocess.run', return_value=result):
                with self.assertRaisesRegex(RuntimeError, "审阅数据不完整"):
                    invoke("cache-scan", section="system")

    def test_engine_success_cannot_override_a_timeout_or_stop(self):
        row = dict(kind="文件夹", path=r"C:\Fixture", stamp="A"*64, selected=True, canClean=True)
        data = dict(items=[row], registryAnchor={"id": "old"})
        response = self.result(json.dumps(dict(ok=True, data=data, scan=dict(cancelled=False, stage="read", count=1))))
        for timeout in (False, True):
            stop = Event()
            if not timeout:
                stop.set()
            with patch("bridge_client.run_scan", return_value=(response, "已达扫描时间上限" if timeout else "")):
                result = invoke("cleanup", scan_stop=stop)
            self.assertTrue(result["scan"]["cancelled"])
            self.assertEqual(result["scan"]["reason"], "已达扫描时间上限" if timeout else "已取消")
            self.assertNotIn("registryAnchor", result)
            saved = result["items"][0]
            self.assertEqual(saved["path"], row["path"])
            self.assertFalse(saved["canClean"] or saved["selected"] or saved["stamp"])

    def test_success_requires_an_explicit_inventory_check(self):
        for value in (None, 1, "true"):
            response = self.result(json.dumps(dict(ok=True, data=dict(items=[], inventoryComplete=value),
                                                   scan=dict(cancelled=False, stage="", count=0))))
            with patch("bridge_client.run_scan", return_value=(response, "")):
                with self.assertRaisesRegex(RuntimeError, "审阅数据不完整"):
                    invoke("cleanup", scan_stop=Event())

    def test_inconsistent_msi_receipts_never_reach_review(self):
        good = dict(exitCode=0, msiRemoved=True, canReview=True, recordPresent=False,
                    msiProduct="{187662FB-1669-49E6-A00D-66659BF0B486}", msiReceipt="fixture")
        for action in ("uninstall", "msi-uninstall"):
            for changes in (dict(recordPresent=True), dict(exitCode=3010), dict(canReview=False),
                            dict(msiRemoved=False), dict(msiReceipt=123), dict(msiProduct="")):
                result = self.result(json.dumps(dict(ok=True, data=dict(good, **changes))))
                with self.subTest(action=action, changes=changes), patch("bridge_client.subprocess.run", return_value=result):
                    with self.assertRaisesRegex(RuntimeError, "未能核验结果"):
                        invoke(action)

    def test_recycle_receipts_must_match_confirmed_roots(self):
        root = r"C:\Example"
        item = dict(path=root, recycledPath="bin")
        for items in ([], [item, item], [dict(item, path=root + r"\Child")], [dict(item, path=root + "Two")]):
            result = self.result(json.dumps(dict(ok=True, data=dict(items=items, error="", message="ok"))))
            with self.subTest(items=items), patch("bridge_client.subprocess.run", return_value=result):
                with self.assertRaisesRegex(RuntimeError, "回收回执"):
                    invoke("recycle", paths=[root], receipts=True)
        data = dict(items=[item], backups=[dict(path=root+"Two", backupId="a"*32)], message="", error="partial")
        with patch("bridge_client.subprocess.run", return_value=self.result(json.dumps(dict(ok=True, data=data)))):
            with self.assertRaisesRegex(RuntimeError, "回收回执"):
                invoke("recycle", paths=[root], receipts=True, fileBatch="b"*32)

    def test_activity_receipts_must_match_selection_account_and_registration(self):
        from desktop_account import require_account
        account = require_account()
        def reject(action, payload, data):
            result = self.result(json.dumps(dict(ok=True, data=data)))
            with patch("bridge_client.subprocess.run", return_value=result) as run, self.assertRaises(UnverifiedResult):
                invoke(action, **payload)
            run.assert_called_once()

        item = dict(path=r"C:\Test\one.txt", recycledPath="bin")
        data = dict(items=[item], message="done", account=account, error="")
        payload = dict(items=[dict(path=item["path"])], receipts=True)
        for change in (dict(items=[]), dict(items=[item,item]), dict(account="other"), dict(items=[{}]),
                       dict(items=[dict(item, path=r"C:\Test\two.txt")], error="partial")):
            reject("download-recycle", payload, dict(data, **change))
        payload = dict(name="fixture.exe", receipt=True)
        backup = "C:\\Users\\Fixture\\ClearSweep\\Backups\\20261227-123456-" + "1"*32 + ".reg"
        data = dict(path=activity_paths("remove-reference", payload)[0], view="Registry64", backup=backup,
                    digest="1"*64, account=account, message="ok", error="")
        for change in (dict(account="other"), dict(view="Registry32"), dict(path="wrong"),
                       dict(backup=r"C:\wrong.reg"), dict(digest=""), dict(path="other", error="partial")):
            reject("remove-reference", payload, dict(data, **change))
        bin_row = dict(root="D:\\", volume="vol", readable=True, count=3, bytes=4, detail="")
        reject("recycle-bin-empty", dict(root="D:\\", volume="vol"),
               dict(item=bin_row, message="done", verifiedEmpty=True))

    def test_scan_stream_forwards_counts_and_stops_without_losing_a_result(self):
        script = """
import json, sys
sys.stdin.readline()
print('CLEARSWEEP_PROGRESS:' + json.dumps(dict(stage='test phase', count=3)), flush=True)
assert sys.stdin.readline() == ''
print('CLEARSWEEP_RESULT:' + json.dumps(dict(ok=True, data=dict(items=[dict(path='verified')]),
      scan=dict(cancelled=True, stage='test phase', count=3))), flush=True)
"""
        stop, updates = Event(), []

        def progress(stage, count):
            updates.append((stage, count))
            stop.set()

        process, reason = run_scan([sys.executable, "-c", script], "{}", stop, progress, 10)
        self.assertEqual(updates, [("test phase", 3)])
        self.assertEqual(reason, "已取消")
        self.assertEqual(process.returncode, 0)
        self.assertEqual(json.loads(process.stdout.split("CLEARSWEEP_RESULT:")[1])["data"]["items"],
                         [{"path": "verified"}])


class WorkerRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QCoreApplication.instance() or QCoreApplication([])

    def test_real_directory_stop_on_delivery_then_refresh_same_path(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path = Path(folder, "preview.txt")
            path.write_bytes(b"fixture")
            backend = Backend()
            backend.navigate(1)
            backend._review_directory(folder)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(15000))
            backend.cancelScan()
            self.app.processEvents()
            self.assertTrue(backend.cleanupNeedsRescan)
            self.assertIn("已取消", backend.cleanupSummary)
            self.assertEqual([row["path"] for row in backend.residuals], [folder, str(path)])
            backend.refresh()
            self.assertEqual(backend._scan_job.payload, {"manualPath": folder})
            self.assertTrue(QThreadPool.globalInstance().waitForDone(15000))
            self.app.processEvents()
            self.assertFalse(backend.busy or backend.cleanupNeedsRescan or backend.cleanCount)
            self.assertEqual([row["path"] for row in backend.residuals], [folder, str(path)])
            self.assertEqual(path.read_bytes(), b"fixture")

    def test_repeated_workers_release_payloads_and_recover_after_failure(self):
        backend=Backend();messages=[]
        backend.operationFailed.connect(lambda title,message:messages.append((title,message)))
        for index in range(30):
            with patch('qt_app.native',side_effect=RuntimeError('owned fixture failure')) if index%2 else patch('qt_app.native',return_value=dict(items=[])):
                backend._submit('startup');deadline=time.monotonic()+5
                while backend.busy and time.monotonic()<deadline:self.app.processEvents();time.sleep(.002)
                self.assertFalse(backend.busy)
                self.assertEqual(backend._jobs,[])
                self.assertIsNone(backend._pending)
                QThreadPool.globalInstance().waitForDone(1000)
        self.assertEqual(len(messages),15)
        self.assertEqual(messages[-1],('启动项读取失败','owned fixture failure'))

    def test_uninstall_errors_never_start_cleanup(self):
        for code in (1,1603):
            backend=Backend();messages=[]
            backend._uninstall_target=dict(name='Owned failure fixture')
            backend.operationFailed.connect(lambda title,message:messages.append((title,message)))
            with patch.object(backend,'_submit') as submit:
                backend._completed('uninstall',dict(exitCode=code,canReview=False),'')
                submit.assert_not_called()
            self.assertIn(str(code),messages[0][1]);self.assertIsNone(backend._pending)


class NativeCompatibilityTests(unittest.TestCase):
    def test_target_window_belongs_to_owned_hidden_child(self):
        import rescue_inputs as picker
        # A hidden fixture never takes focus. Only the hit test is substituted.
        child = """
import os, sys, ctypes as c, ctypes.wintypes as w, json
user = c.windll.user32
user.CreateWindowExW.restype = w.HWND
hwnd = user.CreateWindowExW(0,'STATIC','',0,0,0,8,8,0,0,0,0)
image = c.create_unicode_buffer(32768)
assert hwnd and c.windll.kernel32.GetModuleFileNameW(None,image,len(image))
print(json.dumps([hwnd,image.value,os.getpid()]),flush=True)
sys.stdin.readline()
user.DestroyWindow(w.HWND(hwnd))
"""
        with subprocess.Popen([sys.executable,"-I","-c",child],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              creationflags=subprocess.CREATE_NO_WINDOW, text=True) as process:
            try:
                # The venv launcher can have a separate PID from the Python process.
                hwnd, image, owner = json.loads(process.stdout.readline())
                self.assertNotEqual(owner, os.getpid())
                self.assertEqual(picker._process(hwnd)[1], owner)
                with patch.object(picker,"_at",return_value=hwnd) as hit:
                    self.assertEqual(picker.pointed_executable().casefold(),image.casefold())
                    self.assertEqual(hit.call_count,2)
            finally:
                process.communicate("\n",timeout=10)
        self.assertEqual(process.returncode,0)

    def test_qt_rescue_local_directory_exe_and_shortcut_never_select_an_action(self):
        from PySide6.QtCore import QUrl
        from verify_uninstall_queue import register_fixture, remove_fixture_registration
        qt = QCoreApplication.instance() or QCoreApplication([])
        backend = Backend()
        backend._page = 6
        source = Path(__file__).resolve().parent / "ClearSweep.Engine.exe"
        owner = uuid.uuid4().hex
        failures = []
        backend.operationFailed.connect(lambda *args: failures.append(args))
        with tempfile.TemporaryDirectory(dir=source.parent) as tmp:
            key, root = register_fixture(Path(tmp),owner,"ClearSweep rescue fixture",source)
            try:
                exe = root / "installed" / "uninstall.exe"
                link = root / "快捷方式 #1.lnk"
                shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
                subprocess.run([str(shell),"-NoProfile","-NonInteractive","-Command",
                                "$ErrorActionPreference='Stop'; $shell=New-Object -ComObject WScript.Shell;"
                                "$link=$shell.CreateShortcut($env:CLEARSWEEP_TEST_LINK);"
                                "$link.TargetPath=$env:CLEARSWEEP_TEST_EXE; $link.Save()"],
                               env=dict(os.environ,CLEARSWEEP_TEST_LINK=str(link),CLEARSWEEP_TEST_EXE=str(exe)),
                               timeout=15, creationflags=subprocess.CREATE_NO_WINDOW, check=True)
                before = {p:p.read_bytes() for p in (link,exe)}
                for path, target, kind in ((exe.parent,exe.parent,"目录"),(exe,exe,"EXE"),(link,exe,"快捷方式")):
                    self.assertTrue(backend.dropRescuePaths([QUrl.fromLocalFile(str(path))]))
                    self.assertTrue(QThreadPool.globalInstance().waitForDone(30000))
                    qt.processEvents()
                    self.assertFalse(failures)
                    result = backend.rescueResult
                    self.assertEqual(result["kind"],kind)
                    self.assertEqual(Path(result["input"]),path)
                    self.assertEqual(Path(result["target"]),target)
                    match, = [r for r in result["items"] if r["app"]["key"].casefold() == key.casefold()]
                    self.assertTrue(match["evidence"])
                    self.assertFalse(backend.rescueSelected)
                    self.assertIsNone(backend._pending)
                    backend.selectRescueMatch(match["app"]["id"])
                invalid = exe.parent / "fixture-data.txt"
                backend.dropRescuePaths([QUrl.fromLocalFile(str(invalid))])
                self.assertTrue(QThreadPool.globalInstance().waitForDone(30000))
                qt.processEvents()
                self.assertEqual(len(failures),1)
                self.assertFalse(backend.rescueSelected or backend.rescueResult or backend._pending)
                self.assertEqual({p:p.read_bytes() for p in before},before)
            finally:
                remove_fixture_registration(key,owner)

    def test_background_backup_probe_reads_final_result_and_honors_stop(self):
        missing = dict(kind="独立文件备份", batch=uuid.uuid4().hex, backupId=uuid.uuid4().hex,
                       path=r"C:\Fixture\Sample", backup="")
        probes = [missing, dict(kind="启动项备份", backup="")]
        stop = Event()
        self.assertEqual(invoke("recovery-status", items=probes, scan_stop=stop), ["missing", "startup-unlinked"])
        stop.set()
        with patch("bridge_client.subprocess.Popen") as launch:
            with self.assertRaises(RuntimeError):
                invoke("recovery-status", items=probes, scan_stop=stop)
            launch.assert_not_called()

    def test_real_probe_in_qt_worker_delivers_missing_backup_and_does_not_allow_restore(self):
        app = QCoreApplication.instance() or QCoreApplication([])
        backend = Backend()
        batch = uuid.uuid4().hex
        backend._page = 5
        row = dict(id="op-"+batch, fileBatch=batch, requested=[r"C:\Fixture\Example"],
                   items=[dict(kind="独立文件备份", path=r"C:\Fixture\Example", backupId=uuid.uuid4().hex)])
        backend._history = [row]
        backend.selectHistory(row["id"])
        deadline = time.monotonic() + 10
        while backend._recovery_job and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        self.assertEqual(backend.recoveryStatuses["states"], ["missing"])
        backend.openRecoveryItem(0)
        self.assertIsNone(backend._pending)

    def test_activity_engine_does_not_claim_receipts_for_rejected_targets(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path = str(Path(folder) / "missing.txt")
            target = dict(path=path, bytes=5, stamp="old")
            for action, payload in (
                    ("cache-recycle", dict(section="apps", paths=[path], stamps={path: "1"*64})),
                    ("space-recycle", dict(path=path, bytes=5, modified="0")),
                    ("installer-recycle", dict(items=[target])),
                    ("organize-recycle", dict(items=[target])),
                    ("download-recycle", dict(items=[target], age=30)),
                    ("duplicate-recycle", dict(items=[dict(target, group="invalid", keepPath=path, keepStamp="old")]))):
                with self.subTest(action=action):
                    result = invoke(action, receipts=True, custom=folder, **payload)
                    self.assertTrue(result["error"])
                    self.assertEqual(result["items"], [])
                    if action == "cache-recycle":
                        rules = invoke("cache-scan",section="apps",rules=[])["ruleSet"]
                        self.assertEqual(result["ruleVersion"],rules["version"])
                        self.assertIn("规则版本",result["error"])
            for action, payload in (("remove-reference", dict(name="invalid/entry")),
                                    ("shell-change", dict(mode="verbs", path="invalid"))):
                result = invoke(action, receipt=True, revision="invalid", **payload)
                self.assertTrue(result["error"])
                self.assertFalse(result["backup"] or result["path"] or result["digest"])

    def test_generic_installer_is_never_a_residual_or_removal_proof(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            product = "{" + str(uuid.uuid4()).upper() + "}"
            app = self.app(Path(folder) / "missing.exe", "")
            app.update(key="SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + product,
                       registryRevision="42", previousPaths=[folder], msiProduct=product, msiReceipt="invalid")
            for command in ("MsiExec.exe /X" + product, '"%WINDIR%\\System32\\msiexec.exe" /I ' + product):
                data = invoke("cleanup", app=dict(app, command=command))
                paths = [row["path"] for row in data["items"] if row["kind"] == "文件夹"]
                self.assertIn(folder, paths)
                self.assertNotIn(os.path.normcase(os.path.join(os.environ["WINDIR"], "System32")), map(os.path.normcase, paths))
                self.assertFalse(any(row["canClean"] or row.get("stamp") for row in data["items"]))
                self.assertIn("MSI", next(row for row in data["items"] if row["path"] == folder)["risk"])

    def test_nested_recheck_cannot_expand_scope_or_ignore_a_stale_child(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            parent = Path(folder) / "App"
            child = parent / "Child"
            child.mkdir(parents=True)
            sibling = Path(folder) / "AppTwo"
            sibling.mkdir()
            app = self.app(child / "missing.exe", "")
            app["location"] = str(parent)
            item = child / "entry"
            item.write_bytes(b"alpha")
            def stamps():
                return {r["path"]: r["stamp"] for r in invoke("cleanup", app=app)["items"]
                        if r["kind"] == "文件夹" and r["canClean"]}
            before = stamps()
            item.write_bytes(b"bravo")
            after = stamps()
            self.assertNotEqual(before[str(child)], after[str(child)])
            request = dict(paths=[str(parent)], stamps={str(parent): after[str(parent)]}, app=app, receipts=True)
            with self.assertRaisesRegex(RuntimeError, "审阅数据不完整"):
                invoke("recycle", **request, nestedStamps={str(sibling): before[str(child)]})
            result = invoke("recycle", **request, nestedStamps={str(child): before[str(child)]})
            self.assertIn(str(child), result["error"])
            self.assertEqual(result["items"], [])
            self.assertTrue(sibling.is_dir())
            self.assertEqual(item.read_bytes(), b"bravo")

    def test_review_stamp_survives_bridge_and_blocks_stale_backup(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            item = root / "测试.txt"
            item.write_bytes(b"alpha")
            app = self.app(root / "missing.exe", "")
            def reviewed_stamp():
                result = invoke("cleanup", app=app)
                row = next(row for row in result["items"] if row["path"] == folder)
                self.assertTrue(row["canClean"], row["risk"])
                self.assertEqual(row["bytes"], 5)
                return row["stamp"]
            stamp = reviewed_stamp()
            self.assertEqual(stamp, reviewed_stamp())
            with self.assertRaisesRegex(RuntimeError, "审阅信息不完整"):
                invoke("recycle", app=app, paths=[folder], receipts=True)
            old = item.stat()
            item.write_bytes(b"bravo")
            os.utime(item, ns=(old.st_atime_ns, old.st_mtime_ns))
            self.assertNotEqual(stamp, reviewed_stamp())
            for batch in ("", uuid.uuid4().hex):
                result = invoke("recycle", app=app, paths=[folder], receipts=True, stamps={folder: stamp}, fileBatch=batch)
                self.assertIn("审阅后项目或扫描规则已变化", result["error"])
                self.assertIn(folder, result["error"])
                self.assertEqual(result["message"], "移入回收站未完成。")
                self.assertEqual((result["items"], result["backups"]), ([], []))
                self.assertEqual(item.read_bytes(), b"bravo")

    def test_keyword_search_preserves_real_unicode_evidence(self):
        from ui_strings import maintenance_text, translate
        query = "设置 · 软件 %1"
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path = Path(folder, query + ".txt")
            path.write_bytes(b"fixture")
            result = invoke("keyword-search", kind="file", scope=folder, query=query, view="", scan_stop=Event())
            self.assertEqual([row["path"] for row in result["items"]], [str(path)])
            row = result["items"][0]
            self.assertEqual(row["name"], path.name)
            for language in ("en-US", "ja-JP"):
                rendered = maintenance_text(row["reason"], lambda text: translate(text, language))
                self.assertNotEqual(rendered, row["reason"])
                self.assertIn(query, rendered)
            self.assertEqual(path.read_bytes(), b"fixture")

    def test_manual_directory_scan_reports_real_stages_and_read_only_findings(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path = Path(folder, "preview.txt")
            path.write_bytes(b"fixture")
            updates = []
            result = invoke("cleanup", manualPath=folder, scan_stop=Event(),
                            scan_progress=lambda stage, count: updates.append((stage, count)))
            self.assertEqual([stage for stage, count in updates if count == 0],
                             ["核对目标与读取软件登记", "核验目录归属和内容", "预览第一层文件"])
            self.assertEqual(result["scan"], dict(cancelled=False, stage="预览第一层文件", count=1))
            self.assertEqual([row["kind"] for row in result["items"]], ["文件夹", "文件"])
            self.assertTrue(all(not row["canClean"] and not row["selected"] for row in result["items"]))
            self.assertEqual(path.read_bytes(), b"fixture")

    def app(self,exe,arguments):
        return dict(name='ClearSweep owned compatibility fixture',publisher='Fixture',version='1',location=str(exe.parent),command=f'"{exe}" {arguments}',key='Software\\ClearSweepVerification\\Missing-'+uuid.uuid4().hex,hive='CurrentUser',view='Registry64',category='apps',readOnly=False)

    def test_unicode_spaces_arguments_and_working_directory(self):
        with tempfile.TemporaryDirectory(prefix='中文 软件 & ',dir=Path(__file__).parent/'fixtures') as directory:
            root=Path(directory);exe=root/'模拟 卸载器.exe';marker=root/'工作目录.txt'
            shutil.copyfile(Path(__file__).parent/'fixtures/FakeUninstaller.exe',exe)
            result=native('uninstall',app=self.app(exe,f'--cwd "{marker}"'))
            self.assertEqual(result['exitCode'],0)
            self.assertEqual(Path(marker.read_text(encoding='utf-8-sig')),root)

    def test_failure_cancel_and_restart_exit_codes(self):
        exe=Path(__file__).parent/'fixtures/FakeUninstaller.exe'
        for argument,code in [('--fail',1603),('--cancel',1602),('--restart',3010)]:
            with self.subTest(argument=argument):
                result=native('uninstall',app=self.app(exe,argument))
                self.assertEqual(result['exitCode'],code)
                self.assertFalse(result['canReview'])


if __name__=='__main__':unittest.main(verbosity=2)
