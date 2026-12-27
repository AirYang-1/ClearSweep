"""Software sources use a reviewed local catalog and inert, ordered setup files."""
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QTest

import desktop_account
import source_catalog as catalog
import source_review as module
import ui_strings
from qt_app import Backend
from operations import OperationJournal


def sample(ext,sid):
    return dict(extension=ext,default="Viewer",executable="Reader.exe",identifier="Example.1",
                others=["Other.1"],partial=False)


class LocalCatalog(unittest.TestCase):
    def test_unique_apps_https_and_single_source_of_truth_for_extensions(self):
        self.assertEqual(len(catalog.CATALOG),len(catalog.BY_ID))
        self.assertGreaterEqual(len(catalog.CATALOG),15)
        for product in catalog.CATALOG:
            card=product.card()
            url=urlsplit(product.website)
            self.assertEqual((url.scheme,url.username,url.password,url.port,url.query,url.fragment),("https",None,None,None,"",""))
            self.assertRegex(url.hostname,r"^[a-z0-9.\-]+\.[a-z]+$")
            self.assertIn(card["category"],catalog.GROUPS.values())
            self.assertIn(product.summary,ui_strings.LABELS)
            for ext in product.extensions:
                self.assertEqual(catalog.extension(ext),ext)
                self.assertIn(product.key,catalog.suggested(ext.upper()))
                self.assertNotIn(ext,module.ACTIVE_TYPES)

    def test_extension_never_forwards_path_file_or_commands(self):
        self.assertEqual(catalog.extension(" Pdf "),".pdf")
        self.assertEqual(catalog.file_extension(r"C:\Private\Work.个人.PDF"),".pdf")
        self.assertIn("pdf",catalog.suggested(".pdf"))
        self.assertNotIn("office",catalog.suggested(".exe"))
        self.assertFalse(catalog.suggested(".zunknown"))
        for text in (True,None,3,"",".","a.b","*.exe",r"C:\file.pdf","pdf?","<html>","pdf:stream",".".ljust(45,"a"),"a b","\u202efile"):
            with self.subTest(ext=text),self.assertRaises(ValueError):
                catalog.extension(text)

    def test_query_omits_full_path_and_excludes_default_from_alternatives(self):
        values={catalog.PROGID:"Viewer.Book",catalog.EXECUTABLE:r"C:\Example\Reader.exe",catalog.FRIENDLY:"Local Reader"}
        with (patch.object(catalog,"require_account") as guard,
              patch.object(catalog,"_assoc",side_effect=lambda ext,kind:values[kind]),
              patch.object(catalog,"_registered",return_value=({"viewer.book":"VIEWER.Book","alt":"Alt"},False))):
            result=catalog.query("epub","current")
        self.assertEqual(guard.call_count,2)
        self.assertEqual(result,dict(extension=".epub",default="Local Reader",identifier="Viewer.Book",
                                     executable="Reader.exe",others=["Alt"],partial=False))

    def test_missing_access_denied_and_nonlocal_registration(self):
        with (patch.object(catalog,"require_account"),patch.object(catalog,"_registered",return_value=({},False)),
              patch.object(catalog,"_assoc",side_effect=["",OSError(),"Document",r"\\host\share\file.exe"]) as assoc):
            self.assertFalse(catalog.query("epub","local")["partial"])
            self.assertTrue(catalog.query(".abc","local")["partial"])
            result=catalog.query("abc","local")
            self.assertEqual(result["executable"],"")
            self.assertNotIn(catalog.FRIENDLY,[c.args[1] for c in assoc.call_args_list])

    def test_open_with_names_bounded_and_duplicate_case_folded(self):
        import winreg
        def enum(handle,index,buffer,*args):
            if index>=2:
                return 234
            buffer.value=["Example.PDF","example.pdf"][index]
            return 0
        with (patch.object(winreg,"OpenKey"),patch.object(winreg,"QueryInfoKey",return_value=(0,1500,0)),
              patch.object(catalog,"_enum",side_effect=enum) as calls,patch.object(winreg,"EnumValue") as values):
            self.assertEqual(catalog._registered(".pdf"),({"example.pdf":"Example.PDF"},True))
            self.assertEqual(calls.call_count,128)
            values.assert_not_called()

    def test_label_coverage(self):
        path=Path(__file__).resolve().parent
        for name in ("source_review.py","ui/SoftwareSources.qml"):
            texts=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',(path/name).read_text(encoding="utf-8-sig"))
            self.assertFalse(set(texts)-set(ui_strings.LABELS))
        for label in (*catalog.GROUPS.values(),catalog.BAD_LIST,catalog.BAD_EXTENSION,catalog.NO_OPEN,catalog.UNAVAILABLE,
                      catalog.CHANGED,catalog.BAD_PATH,catalog.NEW_NAME):
            self.assertIn(label,ui_strings.LABELS)


class SetupFiles(unittest.TestCase):
    def setUp(self):
        self.base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=self.base/"新机.json"
        self.private=self.base/"Data"
        self.sid=desktop_account.require_account()
        self.keys=["zip","office","pdf"]

    def load(self):
        return catalog.load_plan(self.path,self.private,self.sid)

    def save(self):
        return catalog.export_plan(self.path,self.private,self.sid,self.keys)

    def test_round_trip_carries_only_known_keys_and_preserves_order(self):
        self.assertEqual(self.save(),self.path)
        ordered,data=self.load()
        self.assertEqual(ordered,tuple(self.keys))
        self.assertEqual(json.loads(data),dict(format="ClearSweep.SetupList",version=1,items=self.keys))
        self.keys.reverse()
        with self.assertRaisesRegex(ValueError,catalog.NEW_NAME):
            self.save()
        self.assertEqual(self.path.read_bytes(),data)

    def test_reject_commands_urls_wrong_versions_and_unknown_or_duplicate_items(self):
        doc=dict(format="ClearSweep.SetupList",version=1,items=self.keys)
        for value in [None,[],{},dict(doc,version=True),dict(doc,version=2),dict(doc,format="Other"),
                      dict(doc,url="https://example.invalid"),dict(doc,args="anything"),
                      *(dict(doc,items=k) for k in ([],True,["office","office"],["UNKNOWN"],["zip",{}],["a.exe"],"zip"))]:
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.path.write_text(json.dumps(value),encoding="utf-8-sig")
                self.load()

    def test_reject_duplicate_fields_truncation_and_unbounded_input(self):
        for data in (b'{"format":"ClearSweep.SetupList","version":1,"version":1,"items":["zip"]}',
                     b"\xff",b" ",b"["*1200+b"]"*1200,b" "*(catalog.MAX_LIST+1)):
            self.path.write_bytes(data)
            with self.assertRaisesRegex(ValueError,catalog.BAD_LIST):
                self.load()

    def test_rejects_links_profile_data_streams_relative_and_other_formats(self):
        self.save()
        other=self.base/"link.json"
        os.link(self.path,other)
        with self.assertRaises(ValueError):
            self.load()
        for name in (self.private/"settings.json",self.base/"ClearSweep.Profile"/"copy.json","..\\items.json",
                     self.base/"out.txt",self.base/".."/"outside.json",self.base/"inner:stream.json",
                     r"\\server\share\list.json",self.base/"CON.json"):
            with self.subTest(name=name),self.assertRaises(ValueError):
                catalog.export_plan(name,self.private,self.sid,self.keys)

    def test_changed_account_prevents_creation_and_return_of_results(self):
        with patch.object(catalog,"require_account",side_effect=["a",PermissionError()]),self.assertRaises(PermissionError):
            self.save()
        self.assertFalse(self.path.exists())
        self.save()
        with patch.object(catalog,"require_account",side_effect=["a",PermissionError()]),self.assertRaises(PermissionError):
            self.load()


class SourceInteraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        root=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=root))
        self.base=Path(root)
        self.file=self.base/"plan.json"
        self.b=Backend()
        self.b._journal=OperationJournal(self.base/"data"/"Operations")
        self.view=self.b.sources
        self.b.openSources("library")
        self.site=self.enterContext(patch("source_review.QDesktopServices.openUrl",return_value=True))
        self.b.picker.browse(root)

    def defer(self):
        return self.enterContext(patch("source_review.QThreadPool.globalInstance")).return_value.start

    def test_stale_callbacks_ignored_on_edit_leave_and_later_request(self):
        view=self.view
        start=self.defer()
        view.show("opener")
        view.check("pdf")
        first=start.call_args.args[0]
        view.editExtension("pp")
        with patch.object(catalog,"query",side_effect=sample):
            first.run()
            self.assertFalse(view.info["answer"])
            view.check("PDF")
            second=start.call_args.args[0]
            view.check("txt")
            third=start.call_args.args[0]
            second.run()
            self.assertTrue(view.info["busy"])
            self.assertFalse(view.info["answer"])
            third.run()
            self.assertEqual(view.info["answer"]["extension"],".txt")
            self.b.refresh()
            last=start.call_args.args[0]
            self.b.navigate(0)
            last.run()
            self.assertFalse(view.info["answer"])
            self.assertEqual(view.currentExtension,"")

    def test_current_account_and_extension_must_match_at_completion(self):
        start=self.defer()
        self.view.show("opener")
        self.view.check("pdf")
        job=start.call_args.args[0]
        job.signals.done.emit(job.token,sample(".txt",job.sid))
        self.assertTrue(self.view.info["warning"])
        self.assertFalse(self.view.info["answer"])
        self.view.check("pdf")
        job=start.call_args.args[0]
        with patch.object(desktop_account,"require_account",side_effect=PermissionError()):
            job.signals.done.emit(job.token,sample(".pdf",job.sid))
        self.assertEqual(self.view.info["message"],desktop_account.BLOCKED)
        self.assertFalse(self.view.info["canSuggest"])

    def test_picker_only_queries_suffix_then_offers_local_matches_on_request(self):
        self.defer().side_effect=lambda job:job.run()
        self.view.show("opener")
        doc=self.base/"私人文档.PDF"
        doc.write_bytes(b"")
        self.view.pickFile()
        with patch.object(catalog,"query",side_effect=sample) as query,patch.object(Path,"open",side_effect=AssertionError()):
            self.b.picker.accept(doc.name)
        query.assert_called_once_with(".pdf",self.view.sid)
        self.assertFalse(self.view.info["matches"])
        self.view.openOfficial("pdf")
        self.view.recommend()
        self.view.openOfficial("git")
        self.view.toggle("git")
        self.assertFalse(self.view.plan)
        self.site.assert_not_called()
        self.view.openOfficial("pdf")
        self.assertEqual(self.site.call_args.args[0].toString(),catalog.BY_ID["pdf"].website)
        self.view.toggle("pdf")
        self.assertEqual(self.view.plan,["pdf"])

    def test_script_unknown_and_denied_are_distinct(self):
        self.defer().side_effect=lambda job:job.run()
        self.view.show("opener")
        with patch.object(catalog,"query",side_effect=sample):
            self.view.check("msi")
            self.view.recommend()
            self.assertEqual(self.view.info["message"],module.BLOCKED)
            self.assertFalse(self.view.info["recommended"])
            self.view.check("unlisted")
            self.view.recommend()
            self.assertTrue(self.view.info["recommended"])
            self.assertFalse(self.view.info["matches"])
        with patch.object(catalog,"query",side_effect=OSError()):
            self.view.check("epub")
        self.assertFalse(self.view.info["canSuggest"])
        self.assertEqual(self.view.info["message"],catalog.UNAVAILABLE)
        self.view.check("..pdf")
        self.assertEqual(self.view.info["message"],catalog.BAD_EXTENSION)

    def test_ignores_busy_pending_picker_different_account_and_arbitrary_url(self):
        self.view.openOfficial("https://example.invalid")
        self.view.toggle("unknown")
        self.b._busy=True
        self.view.openOfficial("zip")
        self.b._busy=False
        self.b._pending=("noop",)
        self.view.openOfficial("zip")
        self.b._pending=None
        self.b.picker.request("open","",lambda f:None)
        self.view.openOfficial("zip")
        self.b.picker.cancel()
        with patch.object(desktop_account,"require_account",side_effect=PermissionError()):
            self.view.openOfficial("zip")
            self.view.toggle("pdf")
        self.site.assert_not_called()
        self.assertFalse(self.view.plan)

    def test_keep_in_session_order_and_limit_each_move(self):
        for key in ("office","pdf","git"):
            self.view.toggle(key)
        self.view.move("git",-1)
        self.b.navigate(0)
        self.b.openSources("setup")
        self.view.move("git",1)
        self.view.move("git",-3)
        self.assertEqual(self.view.plan,["office","pdf","git"])
        self.view.move("office",1)
        self.b.refresh()
        self.assertEqual(self.view.plan,["pdf","office","git"])
        self.view.openOfficial("zip")
        self.site.assert_not_called()

    def start_import(self):
        catalog.export_plan(self.file,self.base/"data",self.view.sid,["git","pdf","office"])
        self.view.toggle("pdf")
        self.view.show("setup")
        self.view.chooseList(False)
        self.b.picker.accept(self.file.name)
        self.assertEqual(self.view.info["additions"],2,self.view.info)
        self.assertEqual([row["added"] for row in self.view.info["preview"]],[False,True,False])

    def test_cancel_preview_block_stale_content_and_no_implicit_execution(self):
        self.start_import()
        self.view.toggle("pdf")
        self.view.openOfficial("pdf")
        self.view.confirmList(False)
        self.assertEqual(self.view.plan,["pdf"])
        self.view._load(str(self.file))
        self.file.write_bytes(self.file.read_bytes()+b"\n")
        self.view.confirmList(True)
        self.assertEqual(self.view.info["message"],catalog.CHANGED)
        self.assertEqual(self.view.plan,["pdf"])
        self.view._load(str(self.file))
        self.view.confirmList(True)
        self.assertEqual(self.view.plan,["pdf","git","office"])
        self.site.assert_not_called()

    def test_export_conflict_keeps_picker_open_and_preserves_existing_data(self):
        self.view.toggle("zip")
        self.view.show("setup")
        self.view.chooseList(True)
        self.file.write_bytes(b"keep")
        self.b.picker.accept(self.file.name)
        self.assertTrue(self.b.picker.active)
        self.assertFalse(self.b.picker.overwriting)
        self.assertEqual(self.b.picker.notice,catalog.NEW_NAME)
        self.b.picker.accept("new")
        self.assertEqual(self.file.read_bytes(),b"keep")
        self.assertEqual(json.loads((self.base/"new.json").read_bytes())["items"],["zip"])

    def test_real_windows_read_only_queries_use_queued_completion(self):
        self.view.show("opener")
        for ext in (".txt",".clearsweepunknown"):
            self.view.check(ext)
            for _ in range(300):
                if not self.view.info["busy"]:
                    break
                QTest.qWait(10)
            self.assertFalse(self.view.info["busy"])
            self.assertEqual(self.view.info["answer"].get("extension"),ext)
            self.assertFalse(self.view.info["recommended"])
        self.site.assert_not_called()
