"""No external traffic or DNS changes. Simulate the native protocol and user gestures."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

import bridge_client
import desktop_account
import network_review as net
from operations import OperationJournal
from qt_app import Backend
import ui_strings


def adapter(**values):
    row=dict(label="Test Ethernet",type="ethernet",state="up",speed=1000000000,dhcp=True,partial=False,
             addresses=["192.0.2.20","fe80::1%2"],gateways=["192.0.2.1"],dns=["192.0.2.1"])
    return dict(row,**values)


def check(**values):
    response=dict(host="my-site.example",lookup="ok",requested=True,echo="ok",address="1.1.1.1",
                  limited=False,lookupMs=24,echoMs=11,answers=["1.1.1.1"])
    return dict(response,**values)


def envelope(action,value,request="a"*32,account="test"):
    return dict(action=action,value=value,request=request,account=account)


class Protocol(unittest.TestCase):
    def test_normalize_single_public_name_and_preview_idna(self):
        self.assertEqual(net.normalize("AbC.Example."),"abc.example")
        self.assertEqual(net.normalize("模型.example"),"模型.example".encode("idna").decode())
        for bad in ("",None,"one","127.0.0.1","::1","host.lan","a.local","x.localhost","a.example:443",
                    "https://a.example","a.example/b","a.example b.example","*.example","a.example\nb",
                    "a.example,b","-x.example","x%20x.example","a"*64+".example","a\u202e.example"):
            with self.subTest(bad=bad),self.assertRaises(net.Issue):
                net.normalize(bad)

    def test_strict_local_report_and_partial_results(self):
        def valid(rows,partial=False):
            return net.valid_report(envelope(net.READ,dict(items=rows,partial=partial)),net.READ,
                                    dict(desktopSid="test",request="a"*32))
        self.assertTrue(valid([adapter()]))
        self.assertTrue(valid([adapter(partial=True)],True))
        for row in (adapter(addresses=["unknown"]),adapter(speed=True),adapter(dhcp=1),adapter(type="custom"),
                    adapter(label="\u2066test"),adapter(gateways=["0.0.0.0"]*33),adapter(state="custom"),
                    adapter(partial=True),adapter(mac="not requested"),adapter(dns=["a.b"])):
            self.assertFalse(valid([row]))
        self.assertFalse(valid([adapter()]*257))

    def test_strict_lookup_result_bound_to_action_domain_and_echo(self):
        payload=dict(desktopSid="test",request="a"*32,host="my-site.example",echo=True)
        def valid(value):
            return net.valid_report(envelope(net.CHECK,value),net.CHECK,payload)
        self.assertTrue(valid(check()))
        self.assertTrue(valid(check(echo="timeout",echoMs=None)))
        self.assertTrue(valid(check(answers=[],lookup="timeout",address="",echo="skipped",echoMs=None)))
        for invalid in (check(host="different.example"),check(requested=False),check(echoMs=-1),check(lookupMs=True),
                        check(address="9.9.9.9"),check(answers=["192.168.1.1"],address="192.168.1.1"),
                        check(answers=["1.1.1.1","::1"]),check(answers=["1.1.1.1"]*2),
                        check(limited=True),check(lookup="failed"),check(echo="off"),check(content="no")):
            self.assertFalse(valid(invalid))

    def test_no_extra_parameters_or_unbound_replies(self):
        req=dict(request="a"*32)
        correct=dict(req,host="my-site.example",echo=True)
        output=lambda report:subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=report)),"")
        with (patch.object(bridge_client,"require_account",return_value="test") as account,
              patch("bridge_client.subprocess.run",return_value=output(envelope(net.CHECK,check()))) as runner):
            for action,payload in ((net.READ,correct),(net.CHECK,req),(net.CHECK,dict(correct,port=1)),
                                   (net.CHECK,dict(correct,host="1.1.1.1")),(net.CHECK,dict(correct,echo=1))):
                with self.assertRaises(RuntimeError):
                    bridge_client.invoke(action,**payload)
            runner.assert_not_called()
            self.assertEqual(bridge_client.invoke(net.CHECK,**correct)["value"],check())
            self.assertEqual(runner.call_args.kwargs["timeout"],12)
            runner.return_value=output(envelope(net.CHECK,check(),account="other"))
            with self.assertRaises(bridge_client.UnverifiedResult):
                bridge_client.invoke(net.CHECK,**correct)
            runner.return_value=output(envelope(net.CHECK,check()))
            account.side_effect=["test",PermissionError()]
            with self.assertRaises(PermissionError):
                bridge_client.invoke(net.CHECK,**correct)


class NetworkFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(self.root)))
        self.pool=self.enterContext(patch("diagnostic_tools.QThreadPool.globalInstance")).return_value.start
        self.pool.side_effect=lambda job:job.run()
        self.process=self.enterContext(patch("network_review.subprocess.run",return_value=subprocess.CompletedProcess([],0)))
        self.shell=self.enterContext(patch("os.startfile"))
        self.native=self.enterContext(patch("bridge_client.invoke",side_effect=self.respond))
        self.b=Backend()
        self.b._journal=OperationJournal(self.root/"ClearSweep"/"Operations")
        self.tools=self.b.configuration
        self.view=self.tools.network
        self.sid=self.b._session.process

    def respond(self,action,expectedAccount,request,**kwargs):
        if action==net.READ:
            value=dict(items=[adapter(type="loopback"),adapter(state="down"),adapter()],partial=False)
        elif action==net.CHECK:
            value=check(host=kwargs["host"])
            if not kwargs["echo"]:
                value.update(requested=False,address="",echoMs=None,echo="off")
        else:
            raise AssertionError("unexpected operation")
        return envelope(action,value,request,expectedAccount)

    def test_local_only_privacy_sort_and_settings_when_requested(self):
        self.tools.open("network")
        self.assertEqual(self.native.call_count,1)
        self.assertEqual(self.native.call_args.args,(net.READ,))
        self.assertFalse(self.view.info["visible"])
        self.assertEqual([r["type"] for r in self.view.info["items"]],["ethernet","ethernet","loopback"])
        self.assertEqual(self.view.info["current"]["state"],"up")
        self.view.reveal()
        self.assertTrue(self.view.info["visible"])
        self.view.select(1)
        self.assertFalse(self.view.info["visible"])
        self.shell.assert_not_called()
        self.view.settings()
        self.shell.assert_called_once_with("ms-settings:network-status")
        self.process.assert_not_called()
        self.b.navigate(0)
        self.assertFalse(self.view.info["items"])

    def test_dns_requires_preview_no_implicit_queries_or_history(self):
        self.tools.open("lookup")
        self.view.edit("bad.example:20")
        self.view.preview("resolve")
        self.view.confirm(True)
        self.assertTrue(self.view.info["warning"])
        self.view.edit("Example.COM")
        self.view.preview("echo")
        self.assertEqual(self.view.info["host"],"example.com")
        self.view.confirm(False)
        self.view.preview("resolve")
        self.view.edit("different.example")
        self.view.confirm(True)
        self.native.assert_not_called()
        self.view.preview("resolve")
        self.view.confirm(True)
        self.assertEqual(self.view.info["report"]["echo"],"off")
        self.view.preview("echo")
        self.view.confirm(True)
        self.assertEqual(self.view.info["report"]["echoMs"],11)
        self.b.refresh()
        self.assertEqual(self.native.call_count,2)
        self.assertFalse(self.view.info["report"])
        self.process.assert_not_called()
        self.assertFalse(self.b._journal.root.exists())

    def test_explicit_cache_clear_is_the_only_fixed_command_and_is_logged(self):
        self.tools.open("lookup")
        self.view.edit("private.example")
        self.view.preview("clear")
        self.view.confirm(False)
        self.process.assert_not_called()
        self.view.preview("clear")
        self.view.confirm(True)
        self.assertEqual(self.view.info["message"],net.CLEARED)
        command=self.process.call_args.args[0]
        self.assertEqual(command[1:],["/flushdns"])
        self.assertEqual(Path(command[0]).name,"ipconfig.exe")
        self.assertTrue(Path(command[0]).is_absolute())
        self.assertEqual(self.process.call_args.kwargs["timeout"],12)
        rows,errors=self.b._journal.list_entries()
        self.assertEqual((len(rows),rows[0]["state"],errors),(1,"完成",0))
        self.assertNotIn("private.example",str(rows))
        self.b._load_history()
        self.b.selectHistory(rows[0]["id"])
        for full in (False,True):
            with patch.object(self.b,"_choose_html") as export:
                self.b.exportHistory(full)
                self.assertEqual(len(export.call_args.args[3]),1)
                self.assertNotIn("private.example",str(export.call_args.args))
        self.native.assert_not_called()

    def test_timeout_uncertainty_failure_record_and_journal_error(self):
        self.process.side_effect=subprocess.TimeoutExpired("fixture",12)
        with self.assertRaisesRegex(net.Issue,net.PENDING):
            net.clear(self.sid,self.b._journal)
        self.assertEqual(self.b._journal.list_entries()[0][0]["state"],"待核对")
        self.process.side_effect=None
        self.process.return_value=subprocess.CompletedProcess([],1)
        with self.assertRaisesRegex(net.Issue,net.CLEAR_ERROR):
            net.clear(self.sid,self.b._journal)
        with patch.object(self.b._journal,"start",side_effect=OSError()),self.assertRaisesRegex(net.Issue,net.LOG_ERROR):
            net.clear(self.sid,self.b._journal)
        self.assertEqual(self.process.call_count,2)

    def test_navigation_forgets_late_results_and_busy_closure(self):
        self.pool.side_effect=None
        self.tools.open("network")
        stale=self.pool.call_args.args[0]
        self.b.navigate(0)
        self.tools.open("lookup")
        stale.run()
        self.assertFalse(self.view.info["items"])
        self.view.preview("clear")
        self.view.confirm(True)
        self.assertFalse(self.b.requestClose())
        self.tools.open("path")
        self.assertEqual(self.tools.current,"network")
        self.pool.call_args.args[0].run()
        self.assertTrue(self.b.requestClose())

    def test_queued_lookup_is_dropped_if_user_leaves_before_dispatch(self):
        self.pool.side_effect=None
        self.tools.open("lookup")
        self.view.edit("my-site.example")
        self.view.preview("resolve")
        self.view.confirm(True)
        waiting=self.pool.call_args.args[0]
        self.b.navigate(0)
        waiting.run()
        self.native.assert_not_called()
        self.assertFalse(self.view.info["target"])

    def test_other_account_never_sends_or_flushes(self):
        self.tools.open("lookup")
        self.view.edit("my-site.example")
        self.view.preview("echo")
        with patch.object(desktop_account,"require_account",side_effect=PermissionError(desktop_account.BLOCKED)):
            self.view.confirm(True)
            with self.assertRaises(PermissionError):
                net.clear(self.sid,self.b._journal)
        self.native.assert_not_called()
        self.process.assert_not_called()

    def test_labels(self):
        for name in ("diagnostic_tools.py","network_review.py","ui/ConfigurationTools.qml","ui/NetworkReviewPage.qml"):
            text=(Path(__file__).parent/name).read_text(encoding="utf-8-sig")
            labels=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',text)
            self.assertFalse(set(labels)-set(ui_strings.LABELS))
