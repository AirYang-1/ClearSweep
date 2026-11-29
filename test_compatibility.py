"""Failure recovery and owned uninstaller compatibility; never uninstall user apps."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

from PySide6.QtCore import QCoreApplication, QThreadPool
from bridge_client import invoke
from qt_app import Backend, native


class BridgeFailureTests(unittest.TestCase):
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


class WorkerRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QCoreApplication.instance() or QCoreApplication([])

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
        for argument,code,review in [('--fail',1603,False),('--cancel',1602,False),('--restart',3010,True)]:
            with self.subTest(argument=argument):
                result=native('uninstall',app=self.app(exe,argument))
                self.assertEqual(result['exitCode'],code);self.assertEqual(result['canReview'],review)


if __name__=='__main__':unittest.main(verbosity=2)
