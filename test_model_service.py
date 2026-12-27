"""No external network calls. Use synthetic keys and isolated Windows profile storage."""
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import re
import socket
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QCoreApplication

from config_history import _local_data
import desktop_account
import model_service as models
from qt_app import Backend
from ui_strings import LABELS

KEY="TEST-ONLY-123456"
URL="https://provider.example.org/v1"
MODEL="fixture:model-v1"
FULL=URL+"/chat/completions"


def reply(content="fixture response",status=200):
    message=dict(role="assistant",content=content)
    raw=json.dumps(dict(choices=[dict(message=message,finish_reason="stop")])).encode()
    response=MagicMock()
    response.__enter__.return_value=response
    response.status=status
    response.read.return_value=raw
    response.getheader.side_effect={"Content-Type":"application/json; charset=utf-8","Content-Length":str(len(raw))}.get
    return response


class Boundaries(unittest.TestCase):
    def test_static_messages_are_covered(self):
        for filename in ("ui/ScanExplanation.qml","model_service.py"):
            source=(Path(__file__).parent/filename).read_text(encoding="utf-8")
            for key in re.findall(r'"([^"\n]+)"',source):
                if re.search(r"[\u4e00-\u9fff]",key) and "\\" not in key:
                    self.assertIn(key,LABELS)

    def test_destination_normalization_and_denied_schemes(self):
        for address in (FULL,FULL+"/",URL,URL+"/","https://PROVIDER.example.org:443"):
            self.assertEqual(models.endpoint(address),FULL)
        self.assertEqual(models.endpoint("https://provider.example.org/compatible-mode/v1"),
                         "https://provider.example.org/compatible-mode/v1/chat/completions")
        for invalid in ("","file:///test","http://example.org","https://localhost", "https://127.0.0.1",
                        "https://service.local","https://me:pwd@example.org","https://127.0.0.1.nip.io:80",
                        "https://[::1]","https://example.org?token=example","https://example.org/#here",
                        URL+"/../unknown",URL+"//redirect",URL+"/a%2Fb",URL+"/a\\b",URL+"/sk-test-only",
                        URL+"\r\nOther: demo","https://example.org./v1","https://xn--example.org"):
            with self.subTest(address=invalid),self.assertRaises(ValueError):
                models.endpoint(invalid)

    def test_private_dns_mixed_answers_and_unsupported_addresses_rejected_before_socket(self):
        public=(socket.AF_INET,socket.SOCK_STREAM,6,"",("8.8.8.8",443))
        with patch("socket.getaddrinfo") as dns,patch("socket.socket") as create:
            for bad in ("127.0.0.1","192.168.0.1","10.0.0.9","100.64.0.1","169.254.1.1","0.0.0.0",
                        "224.0.0.2","::1","::","fc00::2","::ffff:127.0.0.1","fe80::1","ff02::1"):
                family=socket.AF_INET6 if ":" in bad else socket.AF_INET
                dns.return_value=[public,(family,socket.SOCK_STREAM,6,"",(bad,443,0,0))]
                with self.assertRaisesRegex(ValueError,models.REFUSED):
                    models._connect("provider.example.org",models.monotonic()+1)
            create.assert_not_called()
            dns.return_value=[public]
            create.return_value.getpeername.return_value=("127.0.0.1",443)
            with self.assertRaisesRegex(ValueError,models.REFUSED):
                models._connect("provider.example.org",models.monotonic()+1)
            create.return_value.connect.assert_called_once_with(public[-1])
            create.return_value.close.assert_called_once()

    def test_no_keys_in_service_model_or_headers_with_newlines(self):
        for args in ((URL,KEY,KEY),(URL+"/"+KEY,MODEL,KEY),(URL,"sk-placeholder",""),
                     (URL,"invalid model",""),(URL,"model","line1\r\nX-New: line2")):
            with self.assertRaises(ValueError):
                models.service(*args)

    def test_response_type_size_role_status_and_key_reflection(self):
        self.assertEqual(models._answer(reply("<a>plain text</a>"),KEY),"<a>plain text</a>")
        for status,reason in ((302,models.REDIRECT),(307,models.REDIRECT),(401,models.AUTH),
                              (403,models.AUTH),(429,models.RATE),(502,models.INVALID)):
            response=reply(KEY,status)
            with self.assertRaisesRegex(ValueError,reason):
                models._answer(response,KEY)
            response.read.assert_not_called()
        for invalid in ("",None,123,["text"],"x"*12001,KEY,"hidden\u202econtrol"):
            with self.assertRaises(ValueError):
                models._answer(reply(invalid),KEY)
        for headers in ({"Content-Type":"text/html"},{"Content-Type":"application/json","Content-Length":"9000000"},
                        {"Content-Type":"application/json","Content-Encoding":"gzip"},
                        {"Content-Type":"application/json","Content-Length":"40","Transfer-Encoding":"chunked"}):
            result=reply()
            result.getheader.side_effect=headers.get
            with self.assertRaises(ValueError):
                models._answer(result,KEY)
            result.read.assert_not_called()
        for raw in (b"{",b"x"*100000,b'{"error":"private"}',b'{"choices":[]}',
                    b'{"choices":[{"message":{"role":"user","content":"private"}}]}',
                    b'{"choices":[{"message":{"role":"assistant","content":"secret","tool_calls":[1]}}]}'):
            result=reply()
            result.getheader.side_effect={"Content-Type":"application/json"}.get
            result.read.return_value=raw
            with self.assertRaises(ValueError):
                models._answer(result,KEY)
            result.read.assert_called_once_with(models.REPLY_LIMIT+1)


class ProfileFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"AssistantService.dat"
        self.sid=desktop_account.require_account()
        self.profile=models.Profile(self.path)
        self.profile.load(self.sid)
        network=patch("socket.getaddrinfo",side_effect=AssertionError("unexpected DNS"))
        network.start()
        self.addCleanup(network.stop)

    def configure(self,save=True,key=KEY):
        return self.profile.configure(self.sid,URL,MODEL,key,save)

    def test_current_user_protected_config_is_local_and_removable(self):
        info=self.configure()
        self.assertTrue(info["saved"] and info["hasKey"])
        self.assertNotIn(KEY,repr(info)+repr(self.profile.active))
        data=self.path.read_bytes()
        for value in (KEY,MODEL,URL,self.sid):
            self.assertNotIn(value.encode(),data)
        with self.assertRaises(OSError):
            _local_data(data,True)
        peer=models.Profile(self.path)
        self.assertEqual(info,peer.load(self.sid))
        self.assertEqual(peer.active,self.profile.active)
        self.assertFalse(peer.forget(self.sid)["ready"])
        self.assertFalse(self.path.exists())

    def test_second_window_changed_profile_does_not_get_overwritten_or_reused(self):
        peer=models.Profile(self.path)
        peer.load(self.sid)
        self.configure()
        ticket,_=self.profile.preview(self.sid,"Question","Summary","Advice")
        with self.assertRaisesRegex(ValueError,models.CONFLICT):
            peer.configure(self.sid,URL,"other",KEY,True)
        peer.load(self.sid)
        peer.configure(self.sid,URL,"other",KEY,True)
        with patch("model_service._Connection") as client:
            with self.assertRaisesRegex(RuntimeError,models.CONFLICT):
                models.ask(ticket)
            client.assert_not_called()
        with self.assertRaisesRegex(ValueError,models.CONFLICT):
            self.profile.forget(self.sid)

    def test_damaged_record_never_becomes_an_implicit_key(self):
        self.path.write_bytes(b"invalid bytes")
        info=self.profile.load(self.sid)
        self.assertTrue(info["error"] and not info["ready"])
        configured=self.configure(False,"")
        self.assertFalse(configured["saved"] or configured["hasKey"])
        self.assertEqual(self.path.read_bytes(),b"invalid bytes")
        self.profile.reset()
        self.assertIsNone(self.profile.active)

    def test_unavailable_identity_refuses_credential_writes(self):
        with patch("desktop_account.require_account",side_effect=PermissionError("not verified")):
            with self.assertRaises(PermissionError):
                self.configure()
            self.assertFalse(self.profile.load(self.sid)["ready"])
        self.assertFalse(self.path.exists())

    def test_temporary_profile_and_private_question_checks(self):
        self.configure(False)
        for question in (" ",KEY,"user@example.org",r"D:\user\notes",r"\\example\share\file",
                         "file:///Users/test","token "+KEY,"x"*601,"abc\u202e",r"HKCU\private",
                         "access_token=sample","%USERPROFILE%","Authorization: Bearer sample"):
            with self.assertRaises(ValueError):
                self.profile.preview(self.sid,question,"Summary","Advice")
        ticket,view=self.profile.preview(self.sid,"Why?","Summary","Explain")
        self.assertNotIn(KEY,repr(ticket)+repr(view))
        with self.assertRaises(FrozenInstanceError):
            ticket.body="different"
        self.assertFalse(self.path.exists())

    def test_request_is_exact_once_no_key_when_none_and_no_retries(self):
        for key in ("",KEY):
            self.configure(False,key)
            ticket,view=self.profile.preview(self.sid,"Why?","Summary","Explain")
            with patch("model_service._Connection") as ctor:
                client=ctor.return_value
                client.getresponse.return_value=reply()
                self.assertEqual(models.ask(ticket),"fixture response")
                with self.assertRaisesRegex(RuntimeError,models.STALE):
                    models.ask(ticket)
                ctor.assert_called_once()
                client.request.assert_called_once()
                call=client.request.call_args
                self.assertEqual(call.args,("POST","/v1/chat/completions"))
                self.assertEqual(view["preview"].split("\n\n",1)[1].encode(),call.kwargs["body"])
                self.assertEqual(call.kwargs["headers"].get("Authorization"),"Bearer "+key if key else None)
                client.close.assert_called_once()
        ticket,_=self.profile.preview(self.sid,"Why?","Summary","Explain")
        with patch("model_service._Connection") as ctor:
            ctor.return_value.connect.side_effect=TimeoutError("private")
            with self.assertRaisesRegex(RuntimeError,models.TIMEOUT):
                models.ask(ticket)
            ctor.assert_called_once()
            ctor.return_value.request.assert_not_called()

    def test_closed_or_stale_request_never_sends_auth_header(self):
        self.configure(True)
        for close in (True,False):
            ticket,_=self.profile.preview(self.sid,"Why?","Summary","Explain")
            with patch("model_service._Connection") as ctor:
                ctor.return_value.connect.side_effect=ticket.closed.set if close else lambda:self.path.write_bytes(b"changed")
                with self.assertRaisesRegex(RuntimeError,models.STALE if close else models.CONFLICT):
                    models.ask(ticket)
                ctor.return_value.request.assert_not_called()


class ExplanationBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"AssistantService.dat"
        self.backend=b=Backend()
        b._service.path=self.path
        b._page=1
        self.item=dict(kind="文件夹",path=r"C:\Private\person\Files",app="Private",
                       evidence="PrivateDiagnostic",bytes=25,size="25 B",canClean=True)
        b._residuals=[self.item]
        self.replies=[]
        b.assistantReply.connect(lambda *args:self.replies.append(args))
        network=patch("socket.getaddrinfo",side_effect=AssertionError("unexpected DNS"))
        network.start()
        self.addCleanup(network.stop)

    def open(self,save=False):
        b=self.backend
        b.explainScanItem("residual",0,self.item["path"])
        self.assertFalse(b.loadModelService()["error"])
        config=b.configureModelService(URL,MODEL,KEY,save)
        self.assertTrue(config["ready"])
        self.assertFalse(config["error"])
        view=b.previewModelService("What does this do?")
        self.assertIn("preview",view)
        self.assertNotIn("Private",repr(view))
        self.assertNotIn(KEY,repr(view)+repr(config)+repr(b._assistant_request))
        return b._assistant_request

    def test_no_configuration_or_network_without_an_explanation(self):
        b=self.backend
        with patch("qt_app.QThreadPool.globalInstance") as workers:
            self.assertTrue(b.configureModelService(URL,MODEL,KEY,True)["error"])
            self.assertTrue(b.previewModelService("Question")["error"])
            self.assertTrue(b.sendAssistant())
            self.assertFalse(b._submit(models.ACTION,ticket=None))
            workers.return_value.start.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_context_changes_and_bypassed_confirmation_reject_the_ticket(self):
        b=self.backend
        with patch("qt_app.QThreadPool.globalInstance") as workers:
            for event in ("change","replace","refresh","edit","cancel","close","service","remove","reject"):
                b._residuals=[dict(self.item)]
                ticket=self.open(save=event=="remove")
                self.assertFalse(b._submit(models.ACTION,ticket=ticket))
                if event=="change": b._residuals[0]["canClean"]=False
                if event=="replace": b._residuals[0]=dict(self.item)
                if event=="refresh": b._invalidate_review()
                if event=="edit": b.configureModelService(URL,"changed","",False)
                if event=="cancel": b.cancelAssistantPreview()
                if event=="close": b.dismissExplanation()
                if event=="service": b.loadModelService()
                if event=="remove": self.assertFalse(b.removeModelService()["error"])
                if event=="reject": self.assertTrue(b.previewModelService("D:\\Private")["error"])
                self.assertTrue(b.sendAssistant(),event)
                workers.return_value.start.assert_not_called()

    def test_approval_consumed_once_only_and_queued_request_cancelled_on_close(self):
        b=self.backend
        with patch("qt_app.QThreadPool.globalInstance") as workers,patch("model_service._Connection") as client:
            ticket=self.open()
            self.assertFalse(b.sendAssistant())
            self.assertTrue(b.sendAssistant())
            job=workers.return_value.start.call_args.args[0]
            self.assertIs(job.payload["ticket"],ticket)
            self.assertIsNone(job.record)
            self.assertNotIn(KEY,str(job.payload))
            b.dismissExplanation()
            self.assertTrue(ticket.closed.is_set())
            job.run()
            client.assert_not_called()
            self.assertFalse(self.replies or b.busy or self.path.exists())

    def test_private_errors_are_not_displayed_or_recorded(self):
        b=self.backend
        self.open()
        with patch("qt_app.QThreadPool.globalInstance") as workers,\
                patch("model_service.ask",side_effect=RuntimeError(KEY+" untrusted message")):
            self.assertFalse(b.sendAssistant())
            job=workers.return_value.start.call_args.args[0]
            job.run()
        self.assertEqual(self.replies,[(models.INVALID,True)])
        self.assertNotIn(KEY,str(getattr(b,"_last_error",""))+str(b._status))

    def test_visible_dialog_leaves_wait_state_without_a_stale_reply(self):
        import scan_explanation
        b=self.backend
        with patch("qt_app.QThreadPool.globalInstance") as workers:
            self.open()
            self.assertFalse(b.sendAssistant())
            job=workers.return_value.start.call_args.args[0]
            b._residuals[0]["canClean"]=False
            job.signals.done.emit(models.ACTION,"Old response","")
            self.assertEqual(self.replies,[(scan_explanation.STALE,True)])

    def test_reopened_dialog_discards_a_reply_for_the_same_row(self):
        b=self.backend
        with patch("qt_app.QThreadPool.globalInstance") as workers:
            self.open()
            self.assertFalse(b.sendAssistant())
            job=workers.return_value.start.call_args.args[0]
            b.explainScanItem("residual",0,self.item["path"])
            job.signals.done.emit(models.ACTION,"Old response","")
            self.assertFalse(self.replies or b.busy)

    def test_real_worker_receives_only_current_plain_text_and_no_network_discovery(self):
        from PySide6.QtCore import QThreadPool
        b=self.backend
        with patch("model_service._Connection") as ctor:
            ctor.return_value.getresponse.return_value=reply("<b>text</b>")
            self.open()
            self.assertFalse(b.sendAssistant())
            self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
            self.app.processEvents()
            self.assertEqual(self.replies,[("<b>text</b>",False)])
            ctor.return_value.request.assert_called_once()
            self.assertFalse(b._jobs or self.path.exists())


if __name__=="__main__":
    unittest.main()
