"""Bounded download, local proof and installer hand-off tests. No real network or installer calls."""
from dataclasses import replace
from email.message import Message
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QTest
import desktop_account
from operations import OperationJournal
import package_source as source
import package_review as module
from qt_app import Backend
import ui_strings

DATA=b"ClearSweep testing only\n"*12000
DIGEST=sha256(DATA).hexdigest()
FINGERPRINT="f"*64


def offer(key="git",**kw):
    tag,name={"git":("v2.54.1.windows.3","Git-2.54.1.3-64-bit.exe"),
              "notepad":("v8.8.3","npp.8.8.3.Installer.x64.exe"),
              "powertoys":("v0.99.11","PowerToysUserSetup-0.99.11.0-x64.exe")}[key]
    base="https://github.com/"+source.PROJECTS[key].repo+"/releases/"
    item=dict(name=name,digest="sha256:"+DIGEST,state="uploaded",size=len(DATA),
              browser_download_url=base+"download/"+tag+"/"+name)
    return dict(dict(tag_name=tag,draft=False,prerelease=False,html_url=base+"tag/"+tag,assets=[item]),**kw)


def parse(data,key="git"):
    return source.parse(key,json.dumps(data).encode())


def proof(path):
    return dict(windows="trusted",publisher="Johannes Schindelin",publisherId=FINGERPRINT,
                digest=sha256(path.read_bytes()).hexdigest())


def no_progress(*_):
    pass


def cdn(rid="23216272"):
    return "https://release-assets.githubusercontent.com/github-production-release-asset/"+rid+"/"+"1"*36+"?sig=test"


class Response(io.BytesIO):
    def __init__(self,data,url,length=None):
        super().__init__(data)
        self.url=url
        self.headers=Message()
        self.status=200
        if length is not None:
            self.headers["Content-Length"]=str(length)

    def geturl(self):
        return self.url


class Upstream(unittest.TestCase):
    def setUp(self):
        self.compatible=self.enterContext(patch.object(source,"compatible",return_value=True))
        self.session=self.enterContext(patch.object(source,"require_account"))
        self.net=self.enterContext(patch.object(source,"build_opener")).return_value.open

    def test_exact_key_version_variant_and_url(self):
        for key in source.PROJECTS:
            pkg=parse(offer(key),key)
            self.assertEqual(pkg.digest,DIGEST)
            self.assertEqual(pkg.url,offer(key)["assets"][0]["browser_download_url"])
            self.assertTrue(pkg.name.endswith(".exe"))
        self.assertEqual(source._expected("git","v2.50.1.windows.1")[0],"2.50.1")
        for tag in ("main","v2.5.1","v1.2.3.windows.1/extra","v1.1.1.windows.0","v2.4.1.windows.1rc",None):
            with self.subTest(tag=tag),self.assertRaises(source.Problem):
                source._expected("git",tag)

    def test_fails_closed_on_ambiguous_or_unstable_release(self):
        entry=offer()["assets"][0]
        for change in (dict(draft=True),dict(prerelease=True),dict(draft=0),dict(prerelease=None),
                       dict(html_url="https://example.invalid"),dict(assets=[]),dict(assets=[entry]*2)):
            with self.subTest(changes=change),self.assertRaises(source.Problem):
                parse(offer(**change))
        obj=offer("powertoys")
        obj["assets"][0]["name"]=obj["assets"][0]["name"].replace("User","")
        with self.assertRaises(source.Problem):
            parse(obj,"powertoys")

    def test_no_fallback_for_missing_digest_mismatched_filename_or_foreign_url(self):
        for value in (dict(digest=None),dict(digest="md5:abc"),dict(digest="sha256:"+"a"*63),
                      dict(state="new"),dict(name="Git-arm64.exe"),dict(size=True),dict(size=0),
                      dict(size=source.MAX_INSTALLER+1),dict(browser_download_url="https://github.com/else/asset")):
            obj=offer()
            obj["assets"][0].update(value)
            with self.subTest(value=value),self.assertRaises(source.Problem):
                parse(obj)

    def test_truncated_duplicate_deep_and_oversized_json(self):
        for raw in (b"",b"x"*(source.MAX_MANIFEST+1),b"\xff",b"["*1500+b"]"*1500,
                    b'{"draft":false,'+json.dumps(offer()).encode()[1:]):
            with self.assertRaisesRegex(source.Problem,source.BAD_RELEASE):
                source.parse("git",raw)

    def test_only_approved_asset_redirect_for_the_expected_repo(self):
        pkg=parse(offer())
        valid=cdn()
        h=Message()
        h["Location"]=valid
        def follow(pkg,target,request):
            return source._Redirects(pkg).redirect_request(Request(request),io.BytesIO(),302,"redirect",h,target)
        self.assertEqual(follow(pkg,valid,pkg.url).full_url,valid)
        for target in (valid.replace("https:","http:"),valid+"#tail",cdn("999"),
                       valid.replace(".com/",".com.evil/"),valid.replace("https://","https://user@"),
                       valid.replace(".com/",".com:443/"),valid.replace("/github-","/../github-"),
                       "file:///C:/",valid+"\\ignored",valid+"\nheader"):
            with self.subTest(target=target),self.assertRaisesRegex(source.Problem,source.REDIRECT):
                follow(pkg,target,pkg.url)
        for target in (pkg.url+"/",valid):
            with self.assertRaises(source.Problem):
                follow(pkg,valid,target)
        with self.assertRaises(source.Problem):
            follow(None,valid,source.PROJECTS["git"].api)
        h["Location"]=valid
        with self.assertRaises(source.Problem):
            follow(pkg,valid,pkg.url)

    def test_lookup_requests_only_fixed_metadata(self):
        project=source.PROJECTS["git"]
        self.net.return_value=Response(json.dumps(offer()).encode(),project.api)
        result=source.lookup("git","a",Event())
        self.assertEqual(result.digest,DIGEST)
        req=self.net.call_args.args[0]
        self.assertEqual(req.full_url,project.api)
        self.assertEqual(req.get_method(),"GET")
        self.assertIsNone(req.data)
        self.assertEqual(self.session.call_count,2)
        self.net.reset_mock()
        self.compatible.return_value=False
        for key in ("git","office","unknown"):
            with self.assertRaises(source.Problem):
                source.lookup(key,"a",Event())
        self.net.assert_not_called()

    def test_length_encoding_status_and_implicit_redirect_checked_before_body(self):
        pkg=parse(offer())
        for fault in ("foreign","double","encoded","bad length","bad status"):
            reply=Response(DATA,pkg.url,len(DATA))
            if fault=="foreign":
                reply.url="https://example.invalid"
            elif fault=="double":
                reply.headers["Content-Length"]=str(len(DATA))
            elif fault=="encoded":
                reply.headers["Content-Encoding"]="gzip"
            elif fault=="bad status":
                reply.status=206
            else:
                reply.headers.replace_header("Content-Length","one")
            self.net.return_value=reply
            with self.subTest(fault=fault),self.assertRaises(source.Problem),source._response("git",pkg):
                self.fail("bad response reached consumer")

    def test_stale_approval_deadlines_and_early_or_late_stop(self):
        pkg=replace(parse(offer()),checked=time.monotonic()-source.PREVIEW_TTL-1)
        with self.assertRaisesRegex(source.Problem,source.EXPIRED):
            pkg.validate()
        with self.assertRaisesRegex(source.Problem,source.FAILED):
            list(source._blocks(io.BytesIO(DATA),len(DATA),Event(),0))
        stop=Event()
        stop.set()
        with self.assertRaisesRegex(source.Problem,source.STOPPED):
            source.lookup("git","a",stop)
        self.net.assert_not_called()

    def test_new_labels_translated(self):
        for filename in ("package_source.py","package_review.py","ui/PackageReview.qml"):
            text=(Path(__file__).resolve().parent/filename).read_text(encoding="utf-8-sig")
            values=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',text)
            self.assertFalse(set(values)-set(ui_strings.LABELS))


class LocalFiles(unittest.TestCase):
    def setUp(self):
        temp=self.enterContext(tempfile.TemporaryDirectory())
        self.root=Path(temp)/"ClearSweep"
        self.root.mkdir()
        self.sid=desktop_account.require_account()
        self.enterContext(patch.object(source,"compatible",return_value=True))
        self.shell=self.enterContext(patch("os.startfile"))
        self.proof=self.enterContext(patch("package_source.local_evidence",side_effect=proof))
        self.net=self.enterContext(patch.object(source,"build_opener")).return_value.open
        self.pkg=parse(offer())
        self.final=self.pkg.destination(self.root)
        self.stop=Event()
        self.net.side_effect=lambda *a,**k:Response(DATA,cdn(),len(DATA))
        self.progress=Mock()
        self.admin=self.enterContext(patch.object(source.ct.windll.shell32,"IsUserAnAdmin",return_value=0))

    def save(self):
        return source.download(self.pkg,self.root,self.sid,self.stop,self.progress)

    def launch(self,receipt):
        return source.launch(receipt,self.root,self.sid,self.stop)

    def test_download_file_and_zone_reuse_repeat_proof_before_explicit_open(self):
        receipt=self.save()
        self.assertEqual(receipt.fingerprint,FINGERPRINT)
        self.assertEqual(self.final.read_bytes(),DATA)
        self.assertIn("ZoneId=3",Path(str(self.final)+":Zone.Identifier").read_text())
        self.assertEqual(self.save(),receipt)
        self.net.assert_called_once()
        self.assertEqual(self.progress.call_args.args,(source.VERIFY,len(DATA)))
        self.shell.assert_not_called()
        self.launch(receipt)
        self.shell.assert_called_once_with(str(self.final),"open",cwd=str(self.final.parent))
        self.assertEqual(self.proof.call_count,3)

    def test_blocks_unknown_windows_trust_publisher_missing_fingerprint_and_hash_mismatch(self):
        for delta,reason in ((dict(windows="untrusted"),source.TRUST),(dict(publisher="other"),source.TRUST),
                             (dict(publisherId=""),source.TRUST),(dict(digest="0"*64),source.MISMATCH)):
            self.proof.side_effect=lambda path:dict(proof(path),**delta)
            with self.subTest(delta=delta),self.assertRaisesRegex(source.Problem,reason):
                self.save()
            self.assertFalse(list(self.final.parent.iterdir()))
        self.shell.assert_not_called()

    def test_missing_zone_altered_content_publisher_swap_neighbor_and_hardlink(self):
        receipt=self.save()
        marker=Path(str(self.final)+":Zone.Identifier")
        marker.write_bytes(b"[ZoneTransfer]\r\nZoneId=0\r\n")
        with self.assertRaisesRegex(source.Problem,source.ZONE):
            self.launch(receipt)
        self.final.write_bytes(b"X"+DATA[1:])
        marker.write_bytes(source._ZONE)
        with self.assertRaisesRegex(source.Problem,source.MISMATCH):
            self.launch(receipt)
        self.final.write_bytes(DATA)
        marker.write_bytes(source._ZONE)
        self.proof.side_effect=lambda path:dict(proof(path),publisherId="e"*64)
        with self.assertRaisesRegex(source.Problem,source.CHANGED):
            self.launch(receipt)
        self.proof.side_effect=proof
        extra=self.final.with_name("other.file")
        extra.write_bytes(b"safe")
        with self.assertRaisesRegex(source.Problem,source.CHANGED):
            self.launch(receipt)
        extra.unlink()
        os.link(self.final,self.root/"alias")
        with self.assertRaisesRegex(source.Problem,source.CHANGED):
            self.launch(receipt)
        self.shell.assert_not_called()

    def test_same_content_different_file_cannot_be_opened_on_previous_confirmation(self):
        receipt=self.save()
        self.final.rename(self.root/"original")
        self.final.write_bytes(DATA)
        Path(str(self.final)+":Zone.Identifier").write_bytes(source._ZONE)
        with self.assertRaisesRegex(source.Problem,source.CHANGED):
            self.launch(receipt)
        self.shell.assert_not_called()

    def test_duplicate_target_and_preexisting_partial_never_replaced_or_removed(self):
        self.final.parent.mkdir(parents=True)
        self.final.write_bytes(b"keep")
        with self.assertRaises(source.Problem):
            self.save()
        self.assertEqual(self.final.read_bytes(),b"keep")
        path=self.final.with_suffix(".exe.clearsweep-part")
        self.final.rename(path)
        with self.assertRaises(source.Problem):
            self.save()
        self.assertEqual(path.read_bytes(),b"keep")
        self.net.assert_not_called()

    def test_blocked_disk_exhaustion_or_identity_change_no_write(self):
        with patch.object(source.shutil,"disk_usage",return_value=Mock(free=0)),self.assertRaisesRegex(source.Problem,source.FULL):
            self.save()
        self.assertFalse(list(self.final.parent.iterdir()))
        with patch.object(source,"require_account",side_effect=PermissionError()),self.assertRaises(PermissionError):
            self.save()
        self.net.assert_not_called()

    def test_stop_before_first_write_midstream_and_after_proof_leaves_no_executable(self):
        self.stop.set()
        with self.assertRaisesRegex(source.Problem,source.CANCELLED):
            self.save()
        self.net.assert_not_called()
        self.stop.clear()
        self.progress.side_effect=lambda stage,n:self.stop.set() if n and stage==source.TRANSFER else None
        with self.assertRaisesRegex(source.Problem,source.CANCELLED):
            self.save()
        self.assertFalse(list(self.final.parent.iterdir()))
        self.stop.clear()
        self.progress.side_effect=None
        self.proof.side_effect=lambda file:self.stop.set() or proof(file)
        with self.assertRaisesRegex(source.Problem,source.CANCELLED):
            self.save()
        self.assertFalse(list(self.final.parent.iterdir()))

    def test_short_or_long_body_cannot_be_committed(self):
        for body in (DATA[:-1],DATA+b"x"):
            self.net.side_effect=lambda *a,**k:Response(body,cdn())
            with self.assertRaisesRegex(source.Problem,source.MISMATCH):
                self.save()
            self.assertFalse(list(self.final.parent.iterdir()))
        self.proof.assert_not_called()

    def test_commit_collision_and_swapped_temporary_file_preserve_third_party_data(self):
        self.proof.side_effect=lambda p:self.final.write_bytes(b"other") and proof(p)
        with self.assertRaisesRegex(source.Problem,source.CHANGED):
            self.save()
        self.assertEqual(list(self.final.parent.iterdir()),[self.final])
        self.assertEqual(self.final.read_bytes(),b"other")
        part=self.final.with_suffix(".exe.clearsweep-part")
        self.final.rename(part)
        with self.assertRaisesRegex(source.Problem,source.CHANGED):
            source._move(part,(1,1,1))
        self.assertEqual(part.read_bytes(),b"other")

    def test_no_elevated_or_stale_or_cancelled_handoff(self):
        receipt=self.save()
        self.admin.return_value=1
        with self.assertRaisesRegex(source.Problem,source.NOT_STARTED):
            self.launch(receipt)
        self.admin.return_value=0
        with self.assertRaisesRegex(source.Problem,source.EXPIRED):
            self.launch(replace(receipt,pkg=replace(self.pkg,checked=0-time.monotonic())))
        self.stop.set()
        with self.assertRaisesRegex(source.Problem,source.STOPPED):
            self.launch(receipt)
        self.shell.assert_not_called()


class GuidedSetup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(root)))
        self.b=Backend()
        self.b._journal=OperationJournal(root/"ClearSweep"/"Operations")
        self.view=self.b.sources
        self.p=self.view.packages
        self.b.openSources("library")
        self.enterContext(patch.object(source,"compatible",return_value=True))
        self.pkg=parse(offer())
        self.receipt=source.Receipt(self.pkg,(8,8,8),FINGERPRINT)
        self.lookup=self.enterContext(patch.object(source,"lookup",return_value=self.pkg))
        self.get=self.enterContext(patch.object(source,"download",return_value=self.receipt))
        self.launch=self.enterContext(patch.object(source,"launch"))
        self.site=self.enterContext(patch("source_review.QDesktopServices.openUrl",return_value=True))
        self.enterContext(patch("os.startfile",side_effect=AssertionError("no real handoff")))
        self.thread_pool=module.QThreadPool.globalInstance()
        self.pool=self.enterContext(patch("package_review.QThreadPool.globalInstance")).return_value.start

    def job(self):
        return self.pool.call_args.args[0]

    def records(self):
        return self.b._journal.list_entries()[0]

    def preview(self):
        self.p.present("git")
        self.p.check()
        self.assertTrue(self.p.info["busy"])
        self.job().run()
        self.assertEqual(self.p.info["mode"],"preview")

    def verify(self):
        self.preview()
        self.p.download()
        self.job().run()
        self.assertEqual(self.p.info["mode"],"verified")

    def test_no_network_on_selection_or_website_only_rows(self):
        self.p.present("office")
        self.assertFalse(self.p.active)
        self.view.toggle("office")
        self.view.toggle("git")
        self.view.show("setup")
        self.p.present("")
        self.assertTrue(self.p.active)
        self.p.check()
        self.p.download()
        self.p.askOpen()
        self.p.acceptOpen(True)
        self.assertFalse(self.p.info["supported"])
        self.p.move(1)
        self.assertTrue(self.p.info["supported"])
        self.p.download()
        self.p.acceptOpen(True)
        self.pool.assert_not_called()
        self.launch.assert_not_called()
        self.site.assert_not_called()

    def test_reject_unknown_keys_hidden_current_target_and_interleaved_confirmation(self):
        self.view.toggle("office")
        self.view.show("setup")
        for key in ("git","https://example.invalid"):
            self.p.present(key)
            self.assertFalse(self.p.active)
        self.view.show("library")
        self.b._pending=("something",)
        self.p.present("git")
        self.assertFalse(self.p.active)
        self.b._pending=None
        self.p.present("git")
        self.view.toggle("git")
        self.view.show("opener")
        self.b.navigate(0)
        self.assertEqual((self.b.page,self.view.mode,self.view.plan),(9,"library",["office"]))

    def test_pause_resumes_position_but_never_an_approval_and_edit_resets_cursor(self):
        for k in ("pdf","git","notepad"):
            self.view.toggle(k)
        self.view.show("setup")
        self.p.present("")
        self.p.move(1)
        self.p.check()
        self.job().run()
        self.p.pause()
        self.assertTrue(self.p.resumable)
        self.p.present("")
        self.assertEqual((self.p.key,self.p.info["mode"]),("git","idle"))
        self.p.download()
        self.assertEqual(self.pool.call_count,1)
        self.p.pause()
        self.view.move("notepad",-1)
        self.assertFalse(self.p.resumable)
        self.p.present("")
        self.assertEqual(self.p.key,"pdf")

    def test_no_duplicate_dispatch_and_explicit_final_confirmation(self):
        self.verify()
        self.p.download()
        self.p.acceptOpen(True)
        self.p.askOpen()
        self.p.check()
        self.p.website()
        self.p.acceptOpen(False)
        self.assertEqual(self.p.info["mode"],"verified")
        self.get.assert_called_once()
        self.launch.assert_not_called()
        self.site.assert_not_called()
        self.p.askOpen()
        self.p.acceptOpen(True)
        self.p.acceptOpen(True)
        self.p.stop()
        self.assertFalse(self.job().stop.is_set())
        self.assertFalse(self.b.requestClose())
        self.job().run()
        self.assertEqual(self.p.info["mode"],"sent")
        self.p.askOpen()
        self.p.acceptOpen(True)
        self.assertEqual(self.pool.call_count,3)
        self.launch.assert_called_once()
        self.assertEqual(self.launch.call_args.args[0],self.receipt)
        first,second=self.records()
        self.assertEqual((first["message"],second["message"]),(source.HANDOFF,source.READY))
        self.assertEqual(first["version"],self.pkg.version)
        self.assertEqual(first["source"],self.pkg.url)
        self.assertFalse(first["appId"])

    def test_stale_job_and_late_stop_cannot_create_approval(self):
        self.p.present("git")
        self.p.check()
        a=self.job()
        self.p.stop()
        self.p.pause()
        self.assertTrue(self.p.active)
        a.run()
        self.assertEqual(self.p.info["mode"],"paused")
        self.p.check()
        a.signals.done.emit(a.token,module.Outcome(module.REQUEST,self.pkg))
        self.assertTrue(self.p.info["busy"])
        self.job().run()
        self.p.download()
        b=self.job()
        b.signals.progress.emit(a.token,source.TRANSFER,55)
        self.assertEqual(self.p.info["count"],0)
        b.signals.progress.emit(b.token,source.TRANSFER,100)
        self.assertEqual(self.p.info["count"],100)
        self.p.stop()
        b.signals.progress.emit(b.token,source.TRANSFER,200)
        self.assertEqual(self.p.info["count"],100)
        self.get.side_effect=source.Problem(source.CANCELLED)
        b.run()
        self.assertEqual(self.records()[0]["state"],"已取消")
        self.assertEqual(self.p.info["mode"],"paused")
        self.p.askOpen()
        self.p.acceptOpen(True)
        self.launch.assert_not_called()
        self.assertTrue(self.b.requestClose())

    def test_history_required_before_actions_and_incomplete_write_disables_open(self):
        self.preview()
        self.p.download()
        with patch.object(self.b._journal,"start",side_effect=OSError("private")):
            self.job().run()
        self.assertEqual(self.p.info["message"],source.UNSAVED)
        self.get.assert_not_called()
        self.p.check()
        self.job().run()
        self.p.download()
        with patch.object(self.b._journal,"complete",side_effect=OSError("private")):
            self.job().run()
        self.assertEqual(self.p.info["message"],source.UNKNOWN)
        self.assertEqual(self.records()[0]["state"],"待核对")
        self.p.askOpen()
        self.p.acceptOpen(True)
        self.launch.assert_not_called()

    def test_account_change_after_confirm_aborts_handoff(self):
        self.verify()
        self.p.askOpen()
        self.p.acceptOpen(True)
        with patch.object(desktop_account,"require_account",side_effect=PermissionError(desktop_account.BLOCKED)):
            self.job().run()
        self.launch.assert_not_called()
        self.assertFalse(self.p.active)
        self.assertEqual(len(self.records()),1)

    def test_real_queued_worker_cannot_cross_a_cancelled_session(self):
        self.p.present("git")
        with patch("package_review.QThreadPool.globalInstance",return_value=self.thread_pool):
            self.p.check()
            self.b.sessionEnding()
            for _ in range(250):
                if not self.p.running:
                    break
                QTest.qWait(10)
        self.assertFalse(self.p.running)
        self.assertFalse(self.p.info["name"])
        self.get.assert_not_called()
