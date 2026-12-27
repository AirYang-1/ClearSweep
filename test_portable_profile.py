"""Portable profiles use synthetic directories and the current user's disposable DPAPI binding."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
from appearance import Appearance
import portable_profile as profile
from qt_app import Backend
from windows_tools import KEYS


class PortableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.drive=self.root/"移动盘"
        self.drive.mkdir()
        self.dest=self.drive/profile.FOLDER
        self.local=self.root/"Account"/"ClearSweep"
        self.local.mkdir(parents=True)
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(self.local.parent)))
        self.b,self.a,self.p=self.open()

    def open(self):
        b=Backend()
        a=Appearance()
        self.addCleanup(a._timer.stop)
        p=b.portableProfile
        p.attach(a)
        b.navigate(3)
        return b,a,p

    def use(self):
        self.p._choose(self.drive)
        self.assertEqual(self.p.info["pending"],"create",self.p.info)
        self.assertFalse(self.dest.exists())
        self.p.confirm()
        self.assertTrue(self.p.connected,self.p.info)
        return self.dest/profile.FILE

    def test_create_and_use_only_transfer_positive_list_of_preferences(self):
        self.a.setOption("language","ja-JP")
        self.a.setPrimaryColor("#C065DA")
        self.a.setOption("buttonShape","bevel")
        self.a.setOption("fontScale",1.15)
        self.a.setOption("dotGridStrength",0.42)
        self.a._values["wallpaper"]=str(self.root/"private.jpg")
        self.a._values["windowGeometry"]=dict(x=30,y=34,width=1024,height=700)
        self.a.save()
        self.b.windowsTools.reload()
        self.b.windowsTools.edit(3,0)
        old=self.a.path.read_bytes()
        for name in ("Backups","FileBackups","DisabledStartupV2"):
            folder=self.local/name
            folder.mkdir()
            (folder/"private.txt").write_text("private")
        (self.local/"AssistantService.dat").write_bytes(b"account-secret")
        self.p._choose(self.drive)
        self.assertEqual(self.p.info["count"],3)
        self.p.cancel()
        file=self.use()
        self.assertEqual({f.name for f in self.dest.iterdir()},{profile.FILE})
        data=json.loads(file.read_bytes())
        prefs=data["appearance"]
        self.assertEqual(prefs["language"],"ja-JP")
        self.assertEqual(prefs["buttonShape"],"bevel")
        self.assertEqual(set(prefs),set(profile.FIELDS))
        self.assertEqual(data["pins"],[KEYS[3]])
        self.assertFalse({"windowGeometry","themeWallpapers","wallpaper","maximized"}&set(prefs))
        self.assertNotIn("private",file.read_text(encoding="utf-8"))
        self.assertNotIn(str(self.root),file.read_text(encoding="utf-8"))
        self.assertNotIn("account-secret",file.read_text(encoding="utf-8"))
        self.assertNotIn(self.p.sid,file.read_text(encoding="utf-8"))
        self.assertNotIn("移动盘",self.p.marker.read_text(encoding="utf-8"))
        self.assertEqual(self.a.path.read_bytes(),old)
        self.assertEqual(self.a.primaryColor,"#C065DA")
        _,other,p=self.open()
        self.assertEqual(other.primaryColor,"#C065DA")
        self.assertTrue(p.connected)
        self.assertEqual(p.pins(),(KEYS[3],))

    def test_different_account_root_does_not_auto_use_an_adjacent_directory(self):
        self.use()
        self.a.setOption("compactRows",True)
        self.a.save()
        new=self.root/"second"
        new.mkdir()
        with patch.dict(os.environ,LOCALAPPDATA=str(new)),patch("portable_profile._program",return_value=self.drive):
            b,a,p=self.open()
            self.assertFalse(p.connected or a.compactRows)
            p.adjacent()
            self.assertFalse(p.connected)
            self.assertEqual(p.info["pending"],"use")
            p.confirm()
            self.assertTrue(p.connected and a.compactRows)
            p.reset()
            p.confirm()
            self.assertFalse(p.connected or a.compactRows)
            self.assertTrue(self.dest.exists())
            self.assertFalse(self.open()[2].connected)

    def test_portable_save_keeps_local_preferences_and_preserves_local_window_fields(self):
        self.a.selectTheme("ice")
        self.a.save()
        file=self.use()
        before=file.read_bytes()
        self.a.selectTheme("sand")
        self.a.setOption("language","en-US")
        self.a._values["windowGeometry"]=dict(x=50,y=75,width=970,height=780)
        self.a.save()
        self.assertFalse(self.a.saveFailed)
        self.assertNotEqual(before,file.read_bytes())
        local=json.loads(self.a.path.read_bytes())
        self.assertEqual(local["themeId"],"ice")
        self.assertEqual(local["language"],"zh-CN")
        self.assertEqual(local["windowGeometry"]["x"],50)
        self.assertEqual(json.loads(self.p.marker.read_bytes())["themeId"],"sand")
        self.assertEqual(json.loads(self.p.current.previous),profile._unpack(before)[0])
        b,a,p=self.open()
        self.assertEqual((a.themeId,a.language),("sand","en-US"))
        self.assertEqual(a._values["windowGeometry"]["y"],75)
        p.reset()
        p.confirm()
        self.assertEqual((a.themeId,a.language),("ice","zh-CN"))
        self.assertFalse(self.open()[2].connected)
        self.assertTrue(file.is_file())

    def test_restore_previous_requires_confirmation_and_swaps_without_touching_account(self):
        file=self.use()
        first=file.read_bytes()
        self.b.windowsTools.edit(1,0)
        second=file.read_bytes()
        self.assertNotEqual(first,second)
        self.p.previous()
        self.p.cancel()
        self.p.confirm()
        self.assertEqual(second,file.read_bytes())
        self.p.previous()
        self.p.confirm()
        self.assertEqual(profile._unpack(first)[0],self.p.current.document)
        self.assertEqual(json.loads(self.p.current.previous),profile._unpack(second)[0])
        self.assertFalse(self.b.windowsTools.pins)
        self.p.previous()
        self.p.confirm()
        self.assertEqual(self.b.windowsTools.pins,[KEYS[1]])
        self.assertFalse(self.b.windowsTools.path.exists())

    def test_cancel_navigation_busy_account_and_external_changes_prevent_commit(self):
        self.p._choose(self.drive)
        self.b.navigate(0)
        self.b.navigate(3)
        self.p.confirm()
        self.assertFalse(self.dest.exists())
        self.p._choose(self.drive)
        self.b._busy=True
        self.p.confirm()
        self.b._busy=False
        self.p.confirm()
        self.assertFalse(self.dest.exists())
        self.p._choose(self.drive)
        with patch("portable_profile.require_account",side_effect=PermissionError()):
            self.p.confirm()
        self.assertFalse(self.dest.exists())
        self.p._choose(self.drive)
        (self.local/"Backups").mkdir()
        self.p.confirm()
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.p.info["message"],profile.CHANGED)
        self.p._choose(self.drive)
        self.a.selectTheme("ice")
        self.a.save()
        self.p.confirm()
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.p.info["message"],profile.CHANGED)

    def test_previous_revision_and_drive_directory_identity_must_match(self):
        file=self.use()
        self.a.selectTheme("ice")
        self.a.save()
        self.p.previous()
        before=file.read_bytes()
        other=self.drive/"other"
        self.dest.rename(other)
        shutil.copytree(other,self.dest)
        self.p.confirm()
        self.assertEqual(file.read_bytes(),before)
        self.assertEqual(self.p.info["message"],profile.CHANGED)
        b,a,p=self.open()
        self.assertFalse(p.connected)
        self.assertEqual(p.info["message"],profile.OFFLINE)
        self.assertNotEqual(a.themeId,"ice")
        p._choose(self.dest)
        p.confirm()
        self.assertTrue(p.connected)
        self.assertEqual(a.themeId,"ice")

    def test_missing_folder_does_not_recreate_or_clobber_local_preferences(self):
        self.a.selectTheme("sand")
        self.a.save()
        self.use()
        old=self.a.path.read_bytes()
        moved=self.root/"missing"
        self.drive.rename(moved)
        self.a.selectTheme("ice")
        self.a.save()
        self.assertTrue(self.a.saveFailed)
        self.assertTrue(self.p.info["warning"])
        self.assertEqual(self.a.path.read_bytes(),old)
        self.assertFalse(self.drive.exists())
        b,a,p=self.open()
        self.assertTrue(p.info["linked"])
        self.assertFalse(p.connected)
        self.assertEqual(a.themeId,"sand")
        self.p.reset()
        self.assertEqual(self.p.info["pending"],"discard")
        self.p.confirm()
        self.assertEqual(self.a.themeId,"sand")
        self.assertFalse(self.a.saveFailed or self.p.connected)

    def test_device_retry_after_interruption_and_concurrent_pin_conflict(self):
        file=self.use()
        b,a,p=self.open()
        self.drive.rename(self.root/"offline")
        self.a.setOption("motionStrength",.13)
        self.a.save()
        self.assertTrue(self.a.saveFailed)
        (self.root/"offline").rename(self.drive)
        self.a.save()
        self.assertFalse(self.a.saveFailed)
        before=file.read_bytes()
        b.windowsTools.edit(2,0)
        self.assertTrue(b.windowsTools.problem)
        self.assertEqual(before,file.read_bytes())
        self.assertNotIn(KEYS[2],b.windowsTools.pins)
        self.assertFalse(b.windowsTools.path.exists())
        p.reload()
        p.confirm()
        self.assertEqual(a.motionStrength,.13)

    def test_another_window_cannot_overwrite_a_newer_profile_even_if_only_pins_changed(self):
        file=self.use()
        b,a,p=self.open()
        self.b.windowsTools.edit(3,0)
        before=file.read_bytes()
        a.selectTheme("ice")
        a.save()
        self.assertTrue(a.saveFailed)
        self.assertEqual(before,file.read_bytes())
        self.assertEqual(self.b.windowsTools.pins,[KEYS[3]])
        self.assertEqual(p.info["message"],profile.CHANGED)
        p.reload()
        self.assertEqual(p.info["pending"],"reload")
        self.assertTrue(a.saveFailed)
        p.confirm()
        self.assertFalse(a.saveFailed)
        self.assertEqual(b.windowsTools.pins,[KEYS[3]])
        self.assertEqual(file.read_bytes(),before)


    def test_revision_changed_during_reload_and_external_switch(self):
        file=self.use()
        b,a,p=self.open()
        self.a.selectTheme("sand")
        self.a.save()
        p.reload()
        self.p.reset()
        self.p.confirm()
        p.confirm()
        self.assertEqual(p.info["message"],profile.CHANGED)
        self.assertTrue(p.connected)
        p.reload()
        p.confirm()
        self.assertFalse(p.connected)
        self.assertTrue(file.exists())

    def test_no_links_hardlinks_special_names_or_local_backups(self):
        for name in ("relative",r"\\example.invalid\share",r"\\?\C:\Folder",r"C:\a\..\evil",
                     r"C:\nul",r"C:\file:stream",r"C:\spaced. ",str(self.local),str(self.local/"Backups")):
            self.p._choose(name)
            self.assertFalse(self.p.info["pending"],name)
        file=self.use()
        older=file.read_bytes()
        os.link(file,self.root/"outside.txt")
        self.a.selectTheme("ice")
        self.a.save()
        self.assertTrue(self.a.saveFailed)
        self.assertEqual(file.read_bytes(),older)
        self.assertEqual((self.root/"outside.txt").read_bytes(),older)
        self.assertFalse(self.open()[2].connected)

    def test_unsupported_unknown_or_corrupt_content_never_overwritten(self):
        file=self.use()
        old=json.loads(file.read_bytes())
        self.p.reset()
        self.p.confirm()
        bad=[]
        for key,new in (("version",True),("format","other"),("unknown","ignored"),("pins",["not-a-known-tool"]),
                        ("pins",["startup","startup"]),("identity","../../bad"),("previous",{"themeId":"smoke"})):
            bad.append(profile._encode(dict(old,**{key:new})))
        for key,new in (("language","qq"),("wallpaper",r"C:\any.png"),("manualGlowColors",{"bad":"#CCAA00"}),
                        ("primaryColors",{"ice":"invalid"}),("motionStrength",1000),("fontScale",True)):
            copy=deepcopy(old)
            copy["appearance"][key]=new
            bad.append(profile._encode(copy))
        bad.extend((b"{",b"\xff",b"[]",b"x"*(profile.LIMIT+1),b'{"version":1,"version":1}',b""))
        for data in bad:
            file.write_bytes(data)
            self.p._choose(self.drive)
            self.p.confirm()
            self.assertFalse(self.p.connected)
            self.assertTrue(self.p.info["warning"])
            self.assertEqual(data,file.read_bytes())
        file.unlink()
        (self.dest/"unrelated.txt").write_text("preserve")
        self.p._choose(self.drive)
        self.p.confirm()
        self.assertFalse(file.exists())
        self.assertEqual((self.dest/"unrelated.txt").read_text(),"preserve")

    def test_failed_write_retains_two_revisions_and_can_retry(self):
        file=self.use()
        self.a.selectTheme("ice")
        self.a.save()
        old=file.read_bytes()
        self.a.selectTheme("sand")
        with patch("portable_profile.write_atomic",side_effect=OSError()):
            self.a.save()
        self.assertTrue(self.a.saveFailed)
        self.assertEqual(file.read_bytes(),old)
        self.assertFalse((self.dest/".writing").exists())
        self.a.save()
        self.assertFalse(self.a.saveFailed)
        self.assertEqual(self.p.current.document["appearance"]["themeId"],"sand")
        self.assertEqual(json.loads(self.p.current.previous)["appearance"]["themeId"],"ice")

    def test_interrupted_creation_recovers_empty_folder_and_keeps_binding_local(self):
        self.p._choose(self.drive)
        with patch("portable_profile.write_atomic",side_effect=PermissionError()):
            self.p.confirm()
        self.assertFalse(self.p.connected)
        self.assertFalse(self.p.marker.exists())
        self.assertTrue(self.dest.is_dir())
        self.assertFalse(list(self.dest.iterdir()))
        self.p._choose(self.drive)
        self.p.confirm()
        self.assertTrue(self.p.connected)

    def test_folder_creation_race_existing_file_lock_and_first_use_never_writes_over_other_data(self):
        self.p._choose(self.drive)
        self.dest.mkdir()
        other=self.dest/"notes"
        other.write_text("untouched")
        self.p.confirm()
        self.assertFalse(self.p.connected)
        self.assertEqual(other.read_text(),"untouched")
        other.unlink()
        self.p._choose(self.drive)
        self.p.confirm()
        file=self.dest/profile.FILE
        old=file.read_bytes()
        lease=self.dest/".writing"
        lease.write_bytes(b"occupied")
        self.b.windowsTools.edit(3,0)
        self.assertTrue(self.b.windowsTools.problem)
        self.assertEqual(file.read_bytes(),old)
        self.assertEqual(lease.read_bytes(),b"occupied")

    def test_mismatched_marker_wrong_sid_and_oversize_fail_closed(self):
        self.use()
        raw=self.p.marker.read_bytes()
        self.assertNotIn(self.p.sid.encode(),raw)
        with self.assertRaises(ValueError):
            profile._address(raw,self.p.sid+"99")
        for data in (b"{",raw.replace(b'"target": "',b'"target": "a'),b"x"*65537):
            self.p.marker.write_bytes(data)
            b,a,p=self.open()
            self.assertFalse(p.connected)
            self.assertEqual(p.info["message"],profile.BAD_POINTER)
            p._choose(self.drive)
            p.confirm()
            self.assertEqual(p.marker.read_bytes(),data)

    def test_new_target_or_original_backup_root_replaced_after_confirmation_prompt(self):
        self.use()
        self.p.reset()
        self.p.confirm()
        self.p._choose(self.drive)
        self.assertEqual(self.p.info["pending"],"use")
        file=self.dest/profile.FILE
        original=file.read_bytes()
        file.write_bytes(original+b" ")
        self.p.confirm()
        self.assertFalse(self.p.connected)
        self.assertEqual(self.p.info["message"],profile.CHANGED)
        self.assertEqual(file.read_bytes(),original+b" ")

    def test_startup_tcl_uses_local_palette_and_honors_explicit_override(self):
        import tkinter
        self.a.selectTheme("sand")
        self.a.save()
        self.use()
        self.a.selectTheme("ice")
        self.a.setOption("language","ja-JP")
        self.a.save()
        script=(Path(__file__).parent/"startup_theme.tcl").read_text(encoding="utf-8")
        def read(override=None):
            t=tkinter.Tcl()
            t.call("set","env(LOCALAPPDATA)",str(self.local.parent))
            if override:
                t.call("set","env(CLEARSWEEP_APPEARANCE_FILE)",str(override))
            else:
                t.eval("unset -nocomplain env(CLEARSWEEP_APPEARANCE_FILE)")
            prefix,route=script.rsplit("set csSettingsPath \"\"",1)
            t.eval(prefix)
            t.eval('proc cs_apply_theme {path} {set ::loaded [cs_read_settings $path]}')
            t.eval('set csSettingsPath ""'+route)
            return (t.eval("dict get $::loaded themeId"),t.eval("dict get $::loaded language"))
        with patch.dict(os.environ,{}):
            self.assertEqual(read(),("ice","ja-JP"))
            self.assertEqual(read(self.a.path),("sand","zh-CN"))
            self.p.reset()
            self.p.confirm()
            self.assertEqual(read(),("sand","zh-CN"))

    def test_only_a_real_packaged_directory_is_suggested(self):
        with patch.object(profile.sys,"frozen",True,create=True),patch.dict(os.environ,CLEARSWEEP_HOST=str(self.root/"App.exe")):
            self.assertEqual(profile._program(),self.root)
            os.environ["CLEARSWEEP_HOST"]="relative.exe"
            self.assertIsNone(profile._program())

    def test_new_texts_follow_existing_language_catalog(self):
        from ui_strings import LABELS
        keys=list(profile.ACTIONS.values())+list(profile.NOTICES.values())
        keys.extend([profile.LOCAL,profile.ACTIVE,profile.INTRO,profile.FAILED,profile.UNSAVED,profile.CACHE_WARNING,
                     profile.OFFLINE,profile.BAD_LOCAL,profile.BLOCKED,profile.BAD_POINTER,profile.CHANGED,profile.INVALID,
                     profile.SAVED,profile.RESET,profile.RESTORED,"选择便携目录或其上级目录","便携配置"])
        self.assertFalse(set(keys)-set(LABELS),set(keys)-set(LABELS))
