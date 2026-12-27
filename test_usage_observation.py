"""Usage statistics tests use an isolated path, simulated activity and fake installers."""
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

import desktop_account
from operations import HiddenListings
import rescue_inputs as inputs
from qt_app import Backend, USAGE_CATEGORY
import usage_observation as u


def entry(name, **overrides):
    obj = dict(id=name,name=name,version="1.0",category="apps",registryRevision="42",
               location="D:\\Programs\\"+name,source="HKCU\\"+name,publisher="Publisher",
               date="2025-01-01",sizeMB=10,icon="",iconUrl="",view="Registry64",
               size="10 MB",command="unused",key=name,hive="CurrentUser",readOnly=False)
    return dict(obj,**overrides)


def observations(days=8, samples=10, active=1, hits=1):
    rows = {}
    for index in range(days):
        counts = {"rare":hits} if index<active else {}
        counts["often"] = samples-sum(counts.values())
        rows[(date.today()-timedelta(days=days-index-1)).isoformat()] = counts
    return rows


class CriteriaTests(unittest.TestCase):
    def test_both_boundaries_and_minimum_coverage(self):
        for args,status in [((6,20),u.UNKNOWN), ((7,8),u.UNKNOWN), ((7,9),u.LOW),
                            ((8,10,2,4),u.LOW), ((8,10,2,5),u.OFTEN), ((8,10,3,1),u.OFTEN)]:
            with self.subTest(args=args):
                found = u.summarize(observations(*args))
                self.assertEqual(found["rare"]["status"],status)
                self.assertNotIn("never",found)
        self.assertEqual(found["often"]["status"],u.OFTEN)

    def test_late_first_sighting_does_not_acquire_an_old_history(self):
        rows = observations(29)
        rows[max(rows)]["new"] = 1
        result = u.summarize(rows)
        self.assertEqual(result["new"]["days"],1)
        self.assertEqual(result["new"]["total"],11)
        self.assertEqual(result["new"]["status"],u.UNKNOWN)
        self.assertEqual(result["rare"]["days"],29)

    def test_directory_boundaries_and_shared_locations(self):
        app = entry("Tool")
        hidden = HiddenListings(None)
        owners = u.Owners([app],hidden,"salt")
        self.assertEqual(owners.match(r"d:\Programs\TOOL\bin\Tool.exe"),owners.keys["Tool"])
        for image in (r"D:\Programs\ToolKit\tool.exe",r"D:\Programs\Tool\bin\test.dll",
                      r"D:\Programs\Tool\..\Tool\test.exe",r"\\remote\Tool\bin.exe",""):
            self.assertIsNone(owners.match(image))
        for extra in [entry("B",location=app["location"].lower()),entry("B",location=r"D:\Programs",category="hidden"),
                      entry("B",location=app["location"]+r"\bin",category="system")]:
            self.assertFalse(u.Owners([app,extra],hidden,"salt").match(r"D:\Programs\Tool\bin\tool.exe"))

    def test_unsupported_items_and_changed_install_identity(self):
        app = entry("Tool")
        hidden = HiddenListings(None)
        for diff in (dict(category="store"),dict(category="components"),dict(registryRevision=""),
                     dict(readOnly=True),dict(location=os.environ["SystemRoot"]+r"\Misc"),
                     dict(location=os.environ["ProgramFiles"]),dict(location="D:\\")):
            self.assertFalse(u.Owners([dict(app,**diff)],hidden,"salt").keys)
        base = u.Owners([app],hidden,"salt")
        for k in ("name","publisher","location","view","version","source","registryRevision"):
            changed = u.Owners([dict(app,**{k:app[k]+"1"})],hidden,"salt")
            self.assertNotEqual(changed.keys,base.keys)
        hidden.records["tool"] = hidden.identity(app)
        self.assertFalse(u.Owners([app],hidden,"salt").keys)

    def test_foreground_has_to_remain_owned_and_non_idle(self):
        def read_image(handle,flags,out,size):
            out.value = r"D:\Sample\app.exe"
            return True
        with patch.multiple(inputs,_desktop=lambda:7,_shell=lambda:8,_last_input=lambda info:True,
                            _foreground=lambda:23,_ticks=lambda:500,_process=lambda w:(9,os.getpid()+2),
                            _open=lambda *a:75,_image=read_image), \
                patch.object(inputs,"_close") as close, patch.object(desktop_account,"_identity",return_value="owner"):
            self.assertEqual(inputs.foreground_executable("owner"),r"D:\Sample\app.exe")
            self.assertEqual(inputs.foreground_executable("other"),"")
            with patch.object(inputs,"_foreground",side_effect=[23,24]):
                self.assertEqual(inputs.foreground_executable("owner"),"")
            with patch.object(inputs,"_ticks",return_value=60_000):
                self.assertEqual(inputs.foreground_executable("owner"),"")
            with patch.object(inputs,"_foreground",return_value=None):
                self.assertEqual(inputs.foreground_executable("owner"),"")
            with patch.object(inputs,"_image",return_value=False):
                self.assertEqual(inputs.foreground_executable("owner"),"")
            self.assertEqual(close.call_count,4)


class ObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        local = patch.dict(os.environ,LOCALAPPDATA=self.folder.name)
        local.start()
        self.addCleanup(local.stop)
        self.source = patch.object(u,"foreground_executable",return_value=r"D:\Programs\Rare\Rare.exe")
        self.sample = self.source.start()
        self.addCleanup(self.source.stop)
        self.apps = [entry("Rare"),entry("Editor"),entry("New")]
        self.backend = Backend()
        self.backend._all = self.apps
        self.backend._usage_inventory()
        self.backend._filter()
        self.obs = self.backend.usage
        self.addCleanup(self.obs._timer.stop)

    def test_no_read_or_file_before_consent_and_no_implicit_consent_after_clear(self):
        obs = self.obs
        self.backend.setCategory(USAGE_CATEGORY)
        self.assertEqual(self.backend.categoryCount,0)
        self.assertFalse(obs.change("bogus"))
        self.assertFalse(obs.path.exists())
        obs.sample()
        self.sample.assert_not_called()
        self.assertTrue(obs.change("enable"))
        self.assertTrue(obs.stats["running"])
        obs.sample()
        self.assertEqual(obs.stats["total"],1)
        raw = obs.path.read_text()
        for part in ["Rare","Editor","Programs",".exe","HKCU","Publisher",obs.sid]:
            self.assertNotIn(part,raw)
        self.assertTrue(obs.change("stop"))
        obs.sample()
        self.assertEqual(obs.evidence("Rare")["status"],u.UNKNOWN)
        self.assertEqual(obs.stats["total"],1)
        self.assertFalse(obs.stats["running"])
        self.assertTrue(obs.change("clear"))
        self.assertFalse(obs.path.exists())
        self.assertFalse(obs.stats["enabled"])
        self.sample.assert_called_once_with(obs.sid)

    def test_two_windows_take_one_sample_and_respect_stop_in_other_window(self):
        self.obs.change("enable")
        other = u.UsageObservation(None,self.obs.path,self.obs.sid)
        self.addCleanup(lambda: other._timer.stop())
        other.inventory(self.apps,self.backend._hidden_listings,True)
        now = datetime.now()
        self.obs._update("sample",now)
        other._update("sample",now)
        self.assertEqual(other.stats["total"],1)
        self.sample.assert_called_once()
        self.assertTrue(other.change("stop"))
        self.obs._update("sample",now+timedelta(minutes=1))
        self.assertFalse(self.obs.stats["running"])
        self.sample.assert_called_once()

    def test_foreign_or_unreadable_observations_are_not_replaced(self):
        obs = self.obs
        obs.change("enable")
        valid = obs.path.read_bytes()
        obs.path.write_bytes(b'{"enabled":true,"enabled":false}')
        obs.reload()
        self.assertEqual(obs.stats["error"],u.BAD)
        self.assertFalse(obs.change("enable"))
        obs.path.write_bytes(valid)
        self.assertFalse(obs.change("clear"))
        self.assertEqual(obs.path.read_bytes(),valid)
        for diff in (dict(enabled=1),dict(salt=0),dict(days={"bad":{}}),dict(days={str(date.today()):{"1"*64:True}})):
            with self.assertRaises(ValueError):
                u._decode(json.dumps(dict(json.loads(valid),**diff)),obs.sid,date.today())
        with self.assertRaises(PermissionError):
            u._decode(valid,"not-owner",date.today())
        with patch("desktop_account.require_account",side_effect=PermissionError):
            obs.reload()
            self.assertFalse(obs.change("clear"))
            self.assertEqual(obs.stats["error"],desktop_account.BLOCKED)
        self.assertEqual(obs.path.read_bytes(),valid)
        self.sample.assert_not_called()

    def test_skip_unmatched_incomplete_and_changed_accounts(self):
        obs = self.obs
        obs.change("enable")
        self.sample.return_value = ""
        obs.sample()
        self.assertEqual(obs.stats["total"],0)
        self.backend._completed("inventory",{"apps":self.apps,"warnings":["partial"]},"")
        self.assertFalse(obs.stats["running"])
        obs.sample()
        self.backend._completed("inventory",{"apps":self.apps,"warnings":[]},"")
        self.assertTrue(obs.stats["running"])
        with patch("desktop_account.require_account",side_effect=PermissionError):
            obs.sample()
        self.assertEqual(obs.stats["error"],desktop_account.BLOCKED)
        self.sample.assert_called_once()

    def test_other_window_hide_and_clear_are_honored_before_sampling(self):
        obs = self.obs
        obs.change("enable")
        hidden = HiddenListings(self.backend._hidden_listings.path)
        hidden.set(self.apps[0],True)
        obs.sample()
        self.assertEqual(obs.stats["total"],0)
        other = u.UsageObservation(None,obs.path,obs.sid)
        self.assertTrue(other.change("clear"))
        self.sample.reset_mock()
        obs.sample()
        self.sample.assert_not_called()
        self.assertFalse(obs.stats["enabled"])
        self.assertFalse(obs.path.exists())

    def test_replaced_hard_link_never_overwrites_or_clears_the_target(self):
        obs = self.obs
        self.assertTrue(obs.change("enable"))
        original = obs.path.read_bytes()
        target = self.root/"retained.json"
        os.link(obs.path,target)
        obs.sample()
        self.assertFalse(obs.stats["running"])
        self.assertFalse(obs.change("clear"))
        self.assertEqual(target.read_bytes(),original)
        self.sample.assert_not_called()

    def seed(self):
        self.obs.change("enable")
        tokens = self.obs._owners.keys
        state = json.loads(self.obs.path.read_text())
        state["days"] = {d:{tokens["Rare" if key=="rare" else "Editor"]:v for key,v in counts.items()}
                         for d,counts in observations().items()}
        state["days"][str(date.today()-timedelta(days=30))] = {tokens["Rare"]:500}
        self.obs.path.write_text(json.dumps(state))
        self.obs.reload()

    def test_low_use_filter_search_export_and_hidden_changes(self):
        self.seed()
        self.assertEqual(self.obs.stats["total"],80)
        self.assertEqual(self.obs.evidence("Rare")["status"],u.LOW)
        self.assertEqual(self.obs.evidence("New")["status"],u.UNKNOWN)
        b = self.backend
        b.setCategory(USAGE_CATEGORY)
        self.assertEqual(b.categoryLabel,u.LOW)
        self.assertEqual(b.categoryCount,1)
        self.assertEqual(b.selected["id"],"Rare")
        b.search("Editor")
        self.assertEqual(b.visibleCount,0)
        b.search("rare")
        b.sort(4)
        self.assertEqual(b.visibleCount,1)
        for fmt,save in (("csv",b.export),("html",b.exportAppsHtml)):
            dest = self.root/("output."+fmt)
            save()
            b.picker.accept(str(dest))
            report = dest.read_text(encoding="utf-8-sig")
            self.assertIn("Rare",report)
            for phrase in ("Editor",self.obs._owners.keys["Rare"],"Usage.json",u.LOW):
                self.assertNotIn(phrase,report)
        b._change_listing_visibility(self.apps[0],True)
        self.assertFalse(b.visibleCount)
        b._change_listing_visibility(self.apps[0],False)
        self.assertEqual(b.visibleCount,1)
        self.obs.change("stop")
        self.assertFalse(b.visibleCount)
        self.obs.change("enable")
        self.assertEqual(b.visibleCount,1)
        self.obs.change("clear")
        self.assertFalse(b.visibleCount)

    def test_replaced_version_or_failed_refresh_retracts_low_use(self):
        self.seed()
        b = self.backend
        b.setCategory(USAGE_CATEGORY)
        self.assertEqual(b.visibleCount,1)
        b._completed("inventory",{},"unavailable")
        self.assertEqual(b.visibleCount,0)
        b._completed("inventory",dict(apps=self.apps,warnings=[]),"")
        self.assertEqual(b.visibleCount,1)
        b._completed("inventory",dict(apps=[entry("Rare",version="2.0")],warnings=[]),"")
        self.assertEqual(b.visibleCount,0)
        self.assertEqual(self.obs.evidence("Rare")["status"],u.UNKNOWN)


if __name__=="__main__":
    unittest.main()
