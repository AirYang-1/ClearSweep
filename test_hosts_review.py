"""Exercise Hosts using a private temporary file, never the Windows system file."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

import bridge_client
import desktop_account
import hosts_review as hr
from operations import OperationJournal
from qt_app import Backend
import ui_strings


LINE=b"127.0.0.1  my-site.example"
ORIGINAL=b"\xef\xbb\xbf# note\r\n"+LINE+b"\n"+LINE+b"\r\n# Notes\n"
PAUSED=ORIGINAL.replace(LINE+b"\r",hr.MARKER.encode()+LINE+b"\r")


class Validation(unittest.TestCase):
    def test_retains_original_and_marks_only_complete_redundancy(self):
        rows=hr.classify(ORIGINAL)
        self.assertEqual([x["state"] for x in rows],["注释","地址映射","完全重复","注释"])
        self.assertEqual([x["editable"] for x in rows],[False,False,True,False])
        self.assertEqual(rows[2]["first"],2)
        for tail in (b"\n::1 MY-SITE.EXAMPLE.",b"\n127.0.0.1 name.test my-site.example"):
            self.assertFalse(any(r["editable"] for r in hr.classify(ORIGINAL+tail)))
        for line in (LINE+b" # info",b"#"+LINE,b"0.0.0.0 a.test b.test",b"::1 localhost",b"127.1 example.test",
                     b"::1 malformed!.test",b"127.0.0.1 test.123",b"::ffff:192.0.2.1 name.test",b"   "):
            self.assertFalse(any(r["editable"] for r in hr.classify(line+b"\n"+line)))
        self.assertEqual(hr.classify(PAUSED)[2]["state"],"带暂停标记")

    def test_limits_invalid_format_and_ambiguous_bytes(self):
        for data in (b"a\rb",b"bad\0line",b"\xff\xfeA",b"\x1b",b"\n"*(hr.ROWS+1),b"#"*(hr.LIMIT+1),
                     "\u202ehidden.example".encode()):
            with self.assertRaises(hr.Issue):
                hr.classify(data)
        self.assertEqual(hr.classify(b""),[])
        self.assertEqual(len(hr.classify(b"\n\n")),2)
        self.assertTrue(hr.classify(b"::1 a.example\n::1 a.example")[1]["editable"])

    def test_bounded_request_and_no_path_or_content_arguments(self):
        req=hr.pause(hr.Snapshot(ORIGINAL,()),3).request
        report=dict(action=hr.PAUSE,request=req,account="test",cancelled=False,digest=sha256(PAUSED).hexdigest())
        with (patch.object(bridge_client,"require_account",return_value="test"),
              patch("bridge_client.subprocess.run") as run):
            for args in (dict(request="0"*32),dict(request=req.upper()),dict(request=req,path="a"),
                         dict(request=req,contents="new"),dict(request=1)):
                with self.assertRaises(RuntimeError):
                    bridge_client.invoke(hr.PAUSE,**args)
            run.assert_not_called()
            for fields in (dict(account="other"),dict(request="b"*32),dict(action=hr.RESUME),dict(other="extra"),
                           dict(digest=""),dict(cancelled=True),dict(cancelled=0),{}):
                run.return_value=subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=dict(report,**fields))),"")
                if fields:
                    with self.assertRaises(bridge_client.UnverifiedResult):
                        bridge_client.invoke(hr.PAUSE,request=req)
                else:
                    self.assertEqual(bridge_client.invoke(hr.PAUSE,request=req),report)
                    self.assertIsNone(run.call_args.kwargs["timeout"])
                    self.assertEqual(set(json.loads(run.call_args.kwargs["input"])),{"action","request","desktopSid"})

    def test_labels(self):
        for name in ("diagnostic_tools.py","hosts_review.py","ui/HostsReviewPage.qml"):
            text=(Path(__file__).parent/name).read_text(encoding="utf-8-sig")
            labels=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',text)
            self.assertFalse(set(labels)-set(ui_strings.LABELS))


class HostsFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        root=self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file=root/"hosts"
        self.file.write_bytes(ORIGINAL)
        self.enterContext(patch.object(hr,"_system_file",return_value=self.file))
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(root),CLEARSWEEP_HOST=str(root/"test.exe")))
        self.enterContext(patch("ctypes.windll.shell32.IsUserAnAdmin",return_value=False))
        self.pool=self.enterContext(patch("diagnostic_tools.QThreadPool.globalInstance")).return_value.start
        self.pool.side_effect=lambda job:job.run()
        self.native=self.enterContext(patch("bridge_client.invoke",side_effect=self.answer))
        self.b=Backend()
        self.b._build=dict(self.b._build,channel="development")
        self.enterContext(patch.object(sys,"frozen",True,create=True))
        self.b._journal=self.journal=OperationJournal(root/"ClearSweep"/"Operations")
        self.sid=self.b._session.process
        self.tools=self.b.configuration
        self.view=self.tools.hosts
        self.tools.open("hosts")
        self.assertTrue(self.view.info["ready"],self.view.info)

    def answer(self,action,expectedAccount,request):
        self.assertEqual(expectedAccount,self.sid)
        self.assertIn(action,hr.ACTIONS)
        data=self.file.read_bytes()
        self.assertEqual(data,ORIGINAL if action==hr.PAUSE else PAUSED)
        self.assertEqual(request,"00000003"+sha256(data).hexdigest()[:24])
        self.assertTrue(list(hr._folder(self.journal).glob("*.cshosts")))
        desired=PAUSED if action==hr.PAUSE else ORIGINAL
        self.file.write_bytes(desired)
        return dict(account=self.sid,action=action,request=request,digest=sha256(desired).hexdigest(),cancelled=False)

    def history(self):
        rows,errors=self.journal.list_entries()
        self.assertEqual(errors,0)
        self.assertNotIn("my-site.example",str(rows))
        self.assertNotIn("127.0.0.1",str(rows))
        return rows

    def preview(self):
        self.view.filter("issues","MY-SITE")
        self.assertEqual(self.view.info["row"]["number"],3)
        self.view.preview(hr.PAUSE)
        self.assertEqual(self.view.info["plan"]["first"],2)

    def test_backup_pause_and_verified_restore_without_raw_history(self):
        self.preview()
        self.view.confirm(False)
        self.assertFalse(self.history())
        self.native.assert_not_called()
        self.preview()
        self.view.confirm(True)
        self.assertEqual(self.file.read_bytes(),PAUSED)
        self.assertEqual(self.view.info["backups"],1)
        self.assertNotIn(b"my-site.example",next(hr._folder(self.journal).iterdir()).read_bytes())
        self.view.filter("backups","")
        self.assertEqual(self.view.info["row"]["state"],"暂停前")
        diff=self.view.info["comparison"]
        self.assertEqual((diff["count"],diff["rows"][0]["number"]),(1,3))
        self.view.preview(hr.RESUME)
        self.assertEqual(self.view.info["plan"]["new"],LINE.decode())
        self.view.confirm(True)
        self.assertEqual(self.file.read_bytes(),ORIGINAL)
        self.assertEqual(self.view.info["backups"],2)
        records=self.history()
        self.assertEqual([r["state"] for r in records],["完成","完成"])
        self.assertEqual(records[0]["group"],records[1]["id"])
        self.b._load_history()
        self.b.selectHistory(records[0]["id"])
        for full in (False,True):
            with patch.object(self.b,"_choose_html") as export:
                self.b.exportHistory(full)
                self.assertNotIn("my-site.example",str(export.call_args.args))

    def test_manual_backup_compare_with_mixed_endings_and_no_overwrite(self):
        self.view.preview(hr.BACKUP)
        self.view.confirm(True)
        for replacement,count in ((ORIGINAL,0),(ORIGINAL.replace(b"\r\n",b"\n"),0),(b"# test\n"*500,500)):
            self.file.write_bytes(replacement)
            self.tools.refresh()
            self.view.filter("backups","")
            info=self.view.info
            self.assertEqual(info["comparison"]["identical"],replacement==ORIGINAL)
            self.assertEqual(info["comparison"]["count"],count)
            self.assertLessEqual(len(info["comparison"]["rows"]),100)
            self.assertFalse(info["undo"])
            self.view.preview(hr.RESUME)
            self.view.confirm(True)
        self.native.assert_not_called()

    def test_corrupt_or_unrelated_backup_cannot_authorize_restore(self):
        self.preview()
        self.view.confirm(True)
        file=next(hr._folder(self.journal).iterdir())
        data=file.read_bytes()
        file.write_bytes(data.replace(b"hosts-pause\n",b"hosts-backup\n",1))
        self.view.filter("backups","")
        self.assertFalse(self.view.info["undo"])
        self.assertEqual(self.view.info["message"],hr.DAMAGED)
        file.write_bytes(data[:-1]+bytes([data[-1]^1]))
        self.view.filter("backups","")
        self.assertFalse(self.view.info["undo"])
        self.assertEqual(self.view.info["message"],hr.DAMAGED)
        file.write_bytes(data)
        old=file.rename(file.with_name(file.name[:-9]+("1" if file.name[-9]!="1" else "0")+".cshosts"))
        self.tools.refresh()
        self.view.filter("backups","")
        self.assertFalse(self.view.info["undo"])
        old.rename(file)
        self.tools.refresh()
        self.view.filter("backups","")
        self.view.preview(hr.RESUME)
        file.write_bytes(b"corrupt")
        self.view.confirm(True)
        self.assertEqual(self.native.call_count,1)
        self.assertEqual(self.file.read_bytes(),PAUSED)

    def test_no_changes_if_history_or_backup_not_verified(self):
        for source in ("start","save"):
            self.tools.refresh()
            self.preview()
            with (patch.object(self.journal,"start",side_effect=OSError()) if source=="start" else
                  patch.object(hr,"_load",side_effect=ValueError())):
                self.view.confirm(True)
            self.assertEqual(self.view.info["message"],hr.NO_LOG)
        self.native.assert_not_called()

    def test_changed_content_refresh_stale_plan_and_second_link(self):
        self.preview()
        self.file.write_bytes(ORIGINAL+b"# new")
        self.view.confirm(True)
        self.assertEqual(self.view.info["message"],hr.CHANGED)
        self.file.write_bytes(ORIGINAL)
        self.tools.refresh()
        self.preview()
        self.b.refresh()
        self.view.confirm(True)
        os.link(self.file,self.root/"linked")
        self.tools.refresh()
        self.assertFalse(self.view.info["ready"])
        self.native.assert_not_called()

    def test_non_matching_tail_after_pause_blocks_undo_and_marker_is_not_authority(self):
        self.preview()
        self.view.confirm(True)
        self.file.write_bytes(PAUSED+b"\n")
        self.tools.refresh()
        self.view.filter("backups","")
        self.assertFalse(self.view.info["undo"])
        self.file.write_bytes(PAUSED)
        self.tools.refresh()
        self.view.filter("backups","")
        self.view.preview(hr.RESUME)
        self.file.write_bytes(PAUSED+b"# more")
        self.view.confirm(True)
        self.assertEqual(self.native.call_count,1)

    def test_reject_forged_restore_or_cross_target(self):
        snapshot=self.view.snapshot
        for value in (replace(hr.pause(snapshot,3),desired=b"other"),hr.Plan(snapshot,hr.RESUME,ORIGINAL,3,2,"../bad"),
                      hr.Plan(snapshot,hr.BACKUP,PAUSED)):
            with self.assertRaises(hr.Issue):
                hr.commit(self.sid,self.journal,value)
        self.native.assert_not_called()

    def test_cancelled_uac_and_unconfirmed_result_are_distinct(self):
        for cancelled,state in ((True,"已取消"),(False,"待核对")):
            self.tools.refresh()
            self.preview()
            self.native.side_effect=lambda action,expectedAccount,request:dict(
                action=action,account=expectedAccount,request=request,cancelled=cancelled,
                digest="" if cancelled else sha256(PAUSED).hexdigest())
            self.view.confirm(True)
            self.assertEqual(self.history()[0]["state"],state)
            self.assertEqual(self.file.read_bytes(),ORIGINAL)
        self.assertEqual(self.native.call_count,2)

    def test_source_build_can_only_back_up_and_compare(self):
        self.b._build["channel"]="source"
        self.view.filter("issues","")
        self.view.preview(hr.PAUSE)
        self.assertFalse(self.view.info["plan"])
        self.view.preview(hr.BACKUP)
        self.view.confirm(True)
        self.assertEqual(self.view.info["backups"],1)
        self.native.assert_not_called()

    def test_pagination_navigation_and_close_protection(self):
        self.file.write_bytes(b"# test\n"*201)
        self.tools.refresh()
        self.view.step(1)
        self.assertEqual(self.view.info["row"]["number"],101)
        self.view.step(1)
        self.assertEqual(len(self.view.info["rows"]),1)
        self.view.step(-1)
        self.view.preview(hr.BACKUP)
        self.pool.side_effect=None
        self.view.confirm(True)
        self.assertFalse(self.b.requestClose())
        self.tools.open("network")
        self.assertEqual(self.tools.current,"hosts")
        self.pool.call_args.args[0].run()
        self.assertTrue(self.b.requestClose())
        self.tools.refresh()
        job=self.pool.call_args.args[0]
        self.tools.open("lookup")
        job.run()
        self.assertFalse(self.view.info["rows"])

    def test_other_desktop_does_not_start_authorization(self):
        self.preview()
        with patch.object(desktop_account,"require_account",side_effect=PermissionError(desktop_account.BLOCKED)):
            self.view.confirm(True)
        self.native.assert_not_called()
