"""Explorer command boundary, data validation, launch and confirmation flows."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import desktop_account
import explorer_integration as menu
from bridge_client import invoke, UnverifiedResult
from operations import OperationJournal
from qt_app import Backend, Startup


def fixture(account, states=("off",)*3, language="zh-CN", exe=None):
    path = exe or sys.executable
    cmd = menu._command(path)
    label = menu.LANGUAGES[language]
    rows = []
    for state,kind in zip(states,menu.TYPES):
        command = cmd if state in ("active","overlap") else (
            menu._command(r"D:\Old Tools\ClearSweep.exe") if state=="moved" else "")
        rows.append(dict(kind=kind,key=menu._key(kind),state=state,label=label if command else "",command=command))
    return dict(target=path,account=account,caption=label,command=cmd,rows=rows,
                revision=("1" if states[0]=="off" else "2")*64)


class ExplorerArguments(unittest.TestCase):
    def test_single_path_consumed_before_qt_or_cli(self):
        for path in (r"C:\Tools & Music\清单 (1).exe",r"D:\Apps\1.2\更新 #2.lnk",r"E:\Apps\日本語",r"C:\%new%\a, b.exe"):
            args=["program","--locate",path]
            self.assertEqual(menu.take_launch(args),path)
            self.assertEqual(args,["program"])
        args=["program","--list","--output","example.csv"]
        self.assertIsNone(menu.take_launch(args))
        self.assertEqual(args,["program","--list","--output","example.csv"])

    def test_ambiguous_network_root_stream_and_mixed_flags_refused(self):
        for path in ("","\\\\host\\file","C:\\","c:x.exe",r"C:\..\app",r"C:\temp\\app",r"C:\test.exe:stream",
                     r"C:\NUL.exe",r'C:\app".exe',"--smoke","C:\\line\napp","C:\\trailing ",r"\\?\C:\A.exe"):
            args=["program","--locate",path]
            self.assertEqual(menu.take_launch(args),"",path)
            self.assertEqual(args,["program"])
        for bad in (["--locate"],["--locate=x","--list"],["--locate","C:/A.exe","D:/B.exe"],
                    ["--list","--locate","C:/file.exe"],["--locate","--appearance-file","C:/sample.json"]):
            args=["program",*bad]
            self.assertEqual(menu.take_launch(args),"")
            self.assertEqual(args,["program"])


class ExplorerTests(unittest.TestCase):
    def setUp(self):
        self.b=Backend()
        self.sid=self.b._session.process
        self.b._build=dict(self.b._build,channel="development")
        self.b._page=3
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.b._journal=OperationJournal(Path(temporary.name)/"History")
        self.b._journal.backup_root=Path(temporary.name)/"Backups"
        frozen=patch.object(sys,"frozen",True,create=True)
        frozen.start()
        self.addCleanup(frozen.stop)
        host=patch.dict(os.environ,CLEARSWEEP_HOST=sys.executable)
        host.start()
        self.addCleanup(host.stop)

    def test_only_package_on_integration_page_permits_read(self):
        b=self.b
        with patch.object(b,"_submit") as submit:
            with patch.object(sys,"frozen",False):
                b.readExplorerMenu("zh-CN")
            with patch.dict(os.environ,CLEARSWEEP_HOST=""):
                b.readExplorerMenu("zh-CN")
            with patch.object(b,"_page",6):
                b.readExplorerMenu("zh-CN")
            b.readExplorerMenu("unknown")
            submit.assert_not_called()
            b.readExplorerMenu("en-US")
            submit.assert_called_once_with(menu.READ,language="en-US",expectedAccount=self.sid)

    def test_no_automatic_selection_and_once_only_after_startup_inventory(self):
        b=self.b
        app=Startup(b)
        path=r"C:\Mock Installer\Example.exe"
        b.prime_location(path)
        with patch.object(b,"_submit") as submit,patch("qt_app.close_splash"),patch("qt_app.QTimer.singleShot"):
            app.start_inventory()
            b._completed("inventory",dict(apps=[],warnings=[]),"")
            submit.assert_called_once_with("inventory")
            app.first_frame()
            self.assertEqual(submit.call_count,2)
            submit.assert_called_with("rescue",path=path)
            b._completed("rescue",dict(input=path,items=[dict(app=dict(id="mock"),canUninstall=True)],complete=True),"")
            self.assertEqual(b.rescueSelected,{})
            self.assertIsNone(b._pending)
            b._completed("inventory",dict(apps=[],warnings=[]),"")
            self.assertEqual(submit.call_count,2)

    def test_navigating_or_failed_inventory_drops_deferred_lookup(self):
        b=self.b
        with patch.object(b,"_submit") as submit:
            b.prime_location("")
            self.assertTrue(b.rescueFeedback)
            b._completed("inventory",dict(apps=[],warnings=[]),"")
            b.prime_location(r"C:\Example")
            b.navigate(0)
            b.navigate(6)
            b._completed("inventory",dict(apps=[],warnings=[]),"")
            b.prime_location(r"C:\Example")
            b._completed("inventory",None,"failed")
            b._completed("inventory",dict(apps=[],warnings=[]),"")
            submit.assert_not_called()

    def test_cancel_and_account_change_never_submit(self):
        b=self.b
        b._completed(menu.READ,fixture(self.sid),"")
        with patch.object(b,"_submit") as submit:
            b.changeExplorerMenu("zh-CN")
            self.assertEqual(b.confirmAcceptText,"启用右键定位")
            self.assertEqual(b._pending[0],menu.ENABLE)
            b.cancel()
            b.accept()
            b.changeExplorerMenu("zh-CN")
            with patch("desktop_account.require_account",side_effect=PermissionError("changed")):
                b.accept()
            submit.assert_not_called()
            self.assertFalse(b.accountVerified)

    def test_approval_is_for_one_snapshot_and_account(self):
        b=self.b
        report=fixture(self.sid)
        b._completed(menu.READ,report,"")
        with patch.object(b,"_submit") as submit:
            b.changeExplorerMenu("zh-CN")
            b._explorer=dict(report,revision="3"*64)
            b.accept()
            submit.assert_not_called()
            b.changeExplorerMenu("zh-CN")
            b.accept()
            submit.assert_called_once_with(menu.ENABLE,revision="3"*64,expectedAccount=self.sid,language="zh-CN")
            b.changeExplorerMenu("ja-JP")
            submit.assert_called_with(menu.READ,language="ja-JP",expectedAccount=self.sid)

    def test_conflicts_skipped_and_old_path_previewed(self):
        b=self.b
        prompts=[]
        b.confirmation.connect(lambda title,text:prompts.append(text))
        b._completed(menu.READ,fixture(self.sid,("moved","off","conflict")),"")
        b.changeExplorerMenu("zh-CN")
        self.assertEqual(b._pending[0],menu.DISABLE)
        self.assertIn(r"D:\Old Tools\ClearSweep.exe",prompts[0])
        self.assertIn(menu._key("exe"),prompts[0])
        self.assertNotIn(menu._key("directory"),prompts[0])
        self.assertNotIn(menu._key("lnk"),prompts[0])
        b.cancel()
        b._completed(menu.READ,fixture(self.sid,("off","off","conflict")),"")
        b.changeExplorerMenu("zh-CN")
        self.assertIsNone(b._pending)

    def test_journal_and_uncertain_result_do_not_offer_stale_retry(self):
        b=self.b
        b._target={"name":"Unrelated target"}
        with patch("qt_app.QThreadPool.globalInstance") as pool:
            b._completed(menu.READ,fixture(self.sid),"")
            b.changeExplorerMenu("zh-CN")
            b.accept()
            job=pool.return_value.start.call_args[0][0]
            self.assertEqual(job.record["app"],"ClearSweep")
            self.assertEqual(b.explorerMenu["action"],"")
            with patch("qt_app.native",side_effect=UnverifiedResult(menu.INVALID)):
                job.run()
            self.assertFalse(b.busy)
            self.assertEqual(b.explorerMenu["action"],"")
            records,skipped=b._journal.list_entries(discover_backups=False)
            self.assertFalse(skipped)
            self.assertEqual(records[0]["state"],"待核对")
            self.assertEqual(records[0]["items"],[])

    def test_bridge_validates_scope_machine_receipt_and_language(self):
        def send(action,report):
            output=json.dumps(dict(ok=True,data=report))
            with patch("bridge_client.subprocess.run",return_value=subprocess.CompletedProcess([],0,output,"")):
                return invoke(action,language="zh-CN",revision="1"*64)
        enabled=fixture(self.sid,("active",)*3)
        self.assertEqual(send(menu.ENABLE,enabled)["message"],menu.DONE[menu.ENABLE])
        row=enabled["rows"][0]
        for invalid in (dict(enabled,rows=[]),dict(enabled,revision="1"*64),dict(enabled,account="other"),
                        dict(enabled,caption="untrusted"),dict(enabled,extra="command"),dict(enabled,target=r"D:\test.exe"),
                        fixture(self.sid,("active","active","off")),fixture(self.sid,("active","moved","active"))):
            with self.assertRaises(UnverifiedResult):
                send(menu.ENABLE,invalid)
        for extra in (dict(command="other.exe"),dict(state="off"),dict(key=r"HKCU\Other"),dict(label="Other"),
                      dict(command=menu._command(r"C:\bad %1.exe")),dict(state="unknown")):
            with self.assertRaises(UnverifiedResult):
                send(menu.READ,dict(enabled,rows=[dict(row,**extra),*enabled["rows"][1:]]))
        with self.assertRaises(UnverifiedResult):
            send(menu.DISABLE,enabled)

    def test_success_history_persists_a_summary_only(self):
        b=self.b
        b._completed(menu.READ,fixture(self.sid),"")
        with patch("qt_app.QThreadPool.globalInstance") as pool:
            b.changeExplorerMenu("zh-CN")
            b.accept()
            job=pool.return_value.start.call_args[0][0]
            payload=dict(fixture(self.sid,("active",)*3),message=menu.DONE[menu.ENABLE])
            job.signals.done.emit(menu.ENABLE,payload,"")
        self.assertEqual(b.explorerMenu["action"],menu.DISABLE)
        records,skipped=b._journal.list_entries(discover_backups=False)
        self.assertFalse(skipped)
        self.assertEqual(records[0]["state"],"完成")
        self.assertEqual(records[0]["message"],menu.DONE[menu.ENABLE])
        self.assertNotIn("--locate",str(records))
