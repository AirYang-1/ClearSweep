"""Private metadata never comes from the host in these tests."""
import json
import subprocess
from threading import Event
import unittest
from unittest.mock import patch
from uuid import uuid4

from PySide6.QtCore import QCoreApplication

import privacy_review as privacy
from bridge_client import invoke
from qt_app import Backend
from space_analysis import size_text

def example(source,category,request):
    slots = privacy.FIXED.get(source,["#1","#2"] if source=="firefox" else ["Default","Profile 7"])
    rows=[dict(slot=slot,count=1 if category=="history" else 18 if idx==0 else 0,
               bytes=None if source=="office" else 32768 if idx==0 else 0,
               state="ready",limited=False,skipped=0) for idx,slot in enumerate(slots)]
    return dict(source=source,category=category,request=request,items=rows,state="ready",limited=False)


class Protocol(unittest.TestCase):
    def test_known_routes_and_context_before_measurement(self):
        for source in privacy.SOURCES:
            self.assertTrue(privacy.GUIDES[source].startswith("https://"))
            for category in privacy.categories(source):
                overview=privacy.describe(source,category,{},"",size_text)
                self.assertFalse(overview["reviewed"] or overview["rows"])
                self.assertTrue(overview["scope"] and overview["impact"] and overview["guide"])
                key=uuid4().hex
                if category=="signin":
                    self.assertFalse(privacy.valid_request(source,category,key))
                    self.assertFalse(overview["canReview"])
                else:
                    reply=example(source,category,key)
                    self.assertTrue(privacy.valid(reply,source,category,key))
                    self.assertTrue(privacy.describe(source,category,reply,"",size_text)["reviewed"])
        self.assertIn("书签",privacy.explain("firefox","history").scope)
        self.assertIn("标签页",privacy.explain("chrome","session").impact)
        self.assertIn("密码",privacy.explain("edge","signin").impact)

    def test_payload_contains_no_paths_or_duplicate_profile_aliases(self):
        for source,category in (("edge","cache"),("firefox","session"),("office","recent"),("windows","recent")):
            key=uuid4().hex
            args=source,category,key
            for field,value in (("request",uuid4().hex),("source","unknown"),("state",1),("items",[]),
                                ("privateName","private"),("limited",1)):
                response=example(*args)
                response[field]=value
                self.assertFalse(privacy.valid(response,*args),field)
            for field,value in (("slot",r"C:\Private"),("state","idle"),("skipped",1),("count",-1),("count",True),
                                ("title","secret"),("bytes",2**65),("limited",True),("state","missing"),("path","x")):
                data=example(*args)
                data["items"][0][field]=value
                self.assertFalse(privacy.valid(data,*args),(field,source))
            data=example(*args)
            data["items"][1]=data["items"][0]
            self.assertFalse(privacy.valid(data,*args))

    def test_incomplete_metadata_never_looks_like_a_checked_zero(self):
        key=uuid4().hex
        data=example("edge","cache",key)
        data["items"][0].update(state="partial",limited=True)
        data["items"][1].update(state="denied",bytes=None)
        data["limited"]=True
        self.assertTrue(privacy.valid(data,"edge","cache",key))
        view=privacy.describe("edge","cache",data,"",size_text)
        self.assertEqual(view["warnings"],[privacy.LIMIT,privacy.PARTIAL])
        self.assertEqual(view["rows"][0]["size"],"32.0 KiB")
        self.assertEqual(view["rows"][1]["size"],"—")
        self.assertEqual(view["rows"][1]["count"],"—")
        self.assertNotIn("request",view)
        self.assertNotIn(key,str(view))

    def test_no_arbitrary_sources_signin_or_unexpected_payloads_cross_bridge(self):
        key=uuid4().hex
        valid=dict(source="edge",category="history",request=key)
        with patch("bridge_client.subprocess.run") as runner:
            for patch_values in (dict(category="signin"),dict(category="all"),dict(path="extra"),dict(source=r"C:\Private"),
                                 dict(request="A"*32),dict(source="office"),dict(category="recent")):
                with self.assertRaisesRegex(RuntimeError,"隐私审阅"):
                    invoke(privacy.ACTION,**{**valid,**patch_values})
            runner.assert_not_called()
            data=example(**valid)
            def feed():
                runner.return_value=subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=data)),"")
                return invoke(privacy.ACTION,**valid)
            self.assertEqual(feed(),data)
            data["items"][0].update(url="not allowed")
            with self.assertRaisesRegex(RuntimeError,"无法核实"):
                feed()

    def test_early_stop_never_starts_a_worker(self):
        stop=Event()
        stop.set()
        with patch("bridge_client.subprocess.Popen") as start:
            result=invoke(privacy.ACTION,source="edge",category="cache",request=uuid4().hex,scan_stop=stop)
            self.assertTrue(result["scan"]["cancelled"])
            self.assertFalse(result["items"])
            start.assert_not_called()


class PrivacyFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        b=self.b=Backend()
        b._page=4
        b.setSpaceSection(10)
        pool=patch("qt_app.QThreadPool.globalInstance")
        self.start=pool.start().return_value.start
        self.addCleanup(pool.stop)
        self.prompts=[]
        b.confirmation.connect(lambda title,details:self.prompts.append((title,details)))

    def launch(self):
        previous=self.start.call_count
        self.b.refresh()
        self.assertEqual(self.b._pending[0],privacy.ACTION)
        self.assertEqual(self.start.call_count,previous)
        self.b.accept()
        job=self.start.call_args.args[0]
        self.assertEqual(job.action,privacy.ACTION)
        self.assertIsNone(job.record)
        self.assertEqual(job.payload["expectedAccount"],self.b._session.process)
        self.assertEqual(self.start.call_count,previous+1)
        args={k:job.payload[k] for k in ("source","category","request")}
        return job,example(**args)

    def finish(self):
        job,data=self.launch()
        job.signals.done.emit(job.action,data,"")
        self.assertTrue(self.b.privacyReview["reviewed"])
        self.assertFalse(self.b.busy)

    def test_never_scan_on_entry_and_one_confirmed_request_per_measurement(self):
        b=self.b
        b.showPrivacy("edge","history")
        b.reviewPrivacy()
        self.assertIn("Microsoft Edge",self.prompts[-1][1])
        self.assertIn("History",self.prompts[-1][1])
        b.showPrivacy("office","recent")
        self.assertEqual(b.privacyReview["source"],"edge")
        b.cancel()
        b.accept()
        self.start.assert_not_called()
        job,data=self.launch()
        self.assertEqual((job.payload["source"],job.payload["category"]),("edge","history"))
        b.accept()
        self.assertEqual(self.start.call_count,1)
        job.signals.done.emit(job.action,data,"")
        self.assertTrue(b.privacyReview["reviewed"])
        self.assertFalse(b._submit(privacy.ACTION,source="edge",category="history",request=job.payload["request"]))
        b.refresh()
        self.assertEqual(len(self.prompts),3)
        b.cancel()
        self.assertEqual(self.start.call_count,1)
        self.assertTrue(b.privacyReview["reviewed"])

    def test_switch_or_exit_forgets_results_without_logging_or_reusing_them(self):
        b=self.b
        self.finish()
        b.showPrivacy("edge","session")
        self.assertFalse(b.privacyReview["rows"])
        self.finish()
        b.selectPrivacySource(4)
        self.assertEqual(b.privacyReview["category"],"recent")
        self.assertFalse(b.privacyReview["rows"])
        self.finish()
        b.setSpaceSection(1)
        self.assertFalse(b.privacyReview["reviewed"])
        b.showPrivacy("windows","recent")
        self.finish()
        b.navigate(0)
        self.assertFalse(b.privacyReview["rows"])
        b.navigate(4)
        b.refresh()
        b.navigate(0)
        b.accept()
        self.assertEqual(self.start.call_count,4)

    def test_late_stop_stale_nonce_and_scope_change_discard_even_a_successful_reply(self):
        b=self.b
        job,data=self.launch()
        b.cancelScan()
        job.signals.done.emit(job.action,data,"")
        self.assertEqual(b.privacyReview["warnings"],[privacy.CANCELLED])
        self.assertFalse(b._privacy_report)
        job,data=self.launch()
        data["request"]=uuid4().hex
        job.signals.done.emit(job.action,data,"")
        self.assertEqual(b.privacyReview["warnings"],[privacy.INVALID_RESULT])
        self.assertFalse(b._privacy_report)
        job,data=self.launch()
        b.navigate(0)
        b.navigate(4)
        self.assertTrue(job.stop.is_set())
        job.signals.done.emit(job.action,data,"")
        self.assertFalse(b.privacyReview["reviewed"])
        job,data=self.launch()
        job.signals.done.emit(job.action,None,r"C:\Private\Name")
        self.assertNotIn("Private",str(b.privacyReview))
        self.assertNotIn("Private",b._status)

    def test_signins_do_not_invoke_any_read_or_cleanup_actions(self):
        b=self.b
        for browser in privacy.BROWSERS:
            b.showPrivacy(browser,"signin")
            b.reviewPrivacy()
            b.scanCaches()
            b.refresh()
            b.recycleCaches()
            self.assertFalse(b._pending)
            self.assertFalse(b.privacyReview["canReview"])
            self.assertFalse(b.privacyReview["rows"])
        self.assertFalse(self.prompts)
        self.start.assert_not_called()

    def test_official_help_and_settings_are_fixed_and_require_the_correct_view(self):
        b=self.b
        with patch("qt_app.QDesktopServices.openUrl",return_value=True) as url,patch("qt_app.os.startfile") as settings:
            b.openRecentSettings()
            settings.assert_not_called()
            for app in privacy.SOURCES:
                b.showPrivacy(app,privacy.categories(app)[0])
                b.openPrivacyGuide()
                self.assertEqual(url.call_args.args[0].toString(),privacy.GUIDES[app])
            b.openRecentSettings()
            settings.assert_called_once_with("ms-settings:personalization-start")
            b.setSpaceSection(1)
            b.openRecentSettings()
            b.openPrivacyGuide()
            self.assertEqual(url.call_count,6)
            self.assertEqual(settings.call_count,1)

    def test_browser_cache_shortcut_does_not_copy_paths_or_selections(self):
        b=self.b
        for app in ("Edge","Chrome","Brave"):
            b.setSpaceSection(1)
            b._caches=[dict(app=app+" · Profile 7",rule="browser",path=r"C:\Private",selected=True)]
            b.reviewBrowserCache(0)
            self.assertEqual(b.privacyReview["source"],app.lower())
            self.assertEqual(b.privacyReview["category"],"cache")
            self.assertFalse(b._caches)
            self.assertNotIn("Private",str(b.privacyReview))
        self.start.assert_not_called()
