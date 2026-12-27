"""Permissions use manifest evidence, never private data, and exact package identities."""
import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
import app_permissions as permissions
from qt_app import Backend
import store_apps
import system_review as system


def package(name="ClearDemo.Camera",version="1.2.3.4",**values):
    row=dict(id=f"{name}_{version}_x64__123456789abcd",family=name+"_123456789abcd",name=name,
             version=version,signature="Store",status="Ok",state="ready",location="",
             declared=["webcam","microphone",permissions.TASKS,permissions.LISTENER])
    row.update(values)
    return row


def examples():
    return [package(),package("Bookshelf",declared=["documentsLibrary"]),
            package("Unavailable",state="unknown",declared=[]),package("Simple.Clock",declared=[])]


def store(b):
    data=store_apps._inventory([dict(package(),eligible=True)],b._session.process)
    b._completed("store",data,"")
    b.setCategory(4)
    assert b.selected["id"]==package()["id"]


class ManifestEvidence(unittest.TestCase):
    def test_windows_powershell_manifest_shapes_with_inert_commands(self):
        import desktop_account
        mock=r"""
function Get-AppxPackage($PackageTypeFilter) {
    if ($PackageTypeFilter -ne 'Main') {throw 'wrong package scope'}
    foreach ($n in 'Camera','Simple','Missing','Hidden','Other','Protected','Multi') {
        [pscustomobject]@{
            PackageFullName=$n+'_1.0.0.0_neutral__123456789abcd';PackageFamilyName=$n+'_123456789abcd'
            Version='1.0.0.0';Name=$n;InstallLocation='';SignatureKind='Store';Status='Ok'
            NonRemovable=($n -eq 'Protected');IsResourcePackage=$false;IsBundle=$false
            IsDevelopmentMode=$false;IsPartiallyStaged=$false;IsFramework=$false
        }
    }
}
function Get-AppxPackageManifest($Package) {
    $name=$Package.Split('_')[0]
    if ($name -eq 'Missing') {throw 'No manifest'}
    $visibility=if ($name -eq 'Hidden') {'none'} else {'default'}
    $caps=switch ($name) {
        'Camera' {'<DeviceCapability Name="webcam"/><DeviceCapability Name="webcam"/>'}
        'Simple' {'<Capability Name="internetClient"/>'}
        'Multi' {'<u:Capability Name="userNotificationListener"/><Capability Name="musicLibrary"/>'}
        default {''}
    }
    $ext=if ($name -eq 'Multi') {'windows.backgroundTasks'} else {'windows.protocol'}
    [xml]"<Package xmlns='urn:test' xmlns:u='urn:test2'><Applications><Application Id='App'>
        <u:VisualElements AppListEntry='$visibility'/><Extensions><u:Extension Category='$ext'/></Extensions>
        </Application></Applications><Capabilities>$caps</Capabilities></Package>"
}
"""
        records=store_apps._run(mock+permissions.QUERY,timeout=20,CLEARSWEEP_PERMISSION_SID=desktop_account.require_account())
        d={row["name"]:row for row in records}
        self.assertEqual(set(d),{"Camera","Simple","Missing","Other","Multi"})
        self.assertEqual(d["Camera"]["declared"],["webcam"])
        self.assertEqual(d["Simple"]["declared"],[])
        self.assertEqual(d["Missing"]["state"],"unknown")
        self.assertCountEqual(d["Multi"]["declared"],["musicLibrary",permissions.LISTENER,permissions.TASKS])
        self.assertTrue(permissions.classify(records).partial)
        with self.assertRaises(RuntimeError):
            store_apps._run(mock+permissions.QUERY,timeout=20,CLEARSWEEP_PERMISSION_SID="S-1-0-0")

    def test_both_account_checks_and_no_permission_data_sources(self):
        with patch("desktop_account.require_account",side_effect=["sid",PermissionError()]),\
                patch("store_apps._run",return_value=examples()) as call:
            with self.assertRaises(PermissionError):
                system.collect("permissions","request","sid")
            call.assert_called_once_with(permissions.QUERY,timeout=40,CLEARSWEEP_PERMISSION_SID="sid")
        for forbidden in ("-AllUsers","-User ","Remove-","Set-","Invoke-","New-","Get-ItemProperty","Get-Content"):
            self.assertNotIn(forbidden,permissions.QUERY)

    def test_unknown_malformed_and_empty_declarations_are_distinct(self):
        self.assertFalse(permissions.classify([]).partial)
        for value in (None,{},"webcam",[{}],["webcam","unrelated"],["contacts"]*120):
            data=permissions.classify([package(declared=value)])
            self.assertTrue(data.partial)
            self.assertEqual(data.rows[-1]["group"],"unknown")
            self.assertFalse(data.rows[-1]["links"])
            self.assertNotIn("app-options",[k for k,*_ in permissions.tools(data.rows[-1])])
        app=permissions.classify([package(declared=[])]).rows[-1]
        self.assertEqual(app["group"],"ordinary")
        self.assertIn(("读取通知","未见声明",True),app["fields"])

    def test_conflicting_family_wrong_signature_version_or_uri_cannot_be_used(self):
        for records in ([package(),package(version="2.0.0.0")],[package(),package(declared=[])],
                        [package(signature="System")],[package(status="Disabled")],[None],
                        [package(family="Foo?other")],[package(id="mismatch")]):
            data=permissions.classify(records)
            self.assertTrue(data.partial)
            self.assertTrue(all(r["group"]=="category" for r in data.rows))
        self.assertEqual(len(permissions.classify([package(),package()]).rows),len(permissions.LABELS)+2)
        for records in (None,{},[None]*4097):
            with self.assertRaises(ValueError):
                permissions.classify(records)

    def test_settings_and_reverse_links_are_category_specific(self):
        data=permissions.classify([package(declared=list(permissions.LABELS))])
        rows={r["id"]:r for r in data.rows}
        self.assertEqual(rows["send"]["links"][0]["target"],permissions.LISTENER)
        with patch("os.startfile") as launch:
            for key,(_,path,_) in permissions.CAPABILITIES.items():
                self.assertEqual(rows[key]["links"][0]["target"],package()["id"])
                permissions.open_settings(rows[key],"privacy")
                launch.assert_called_once_with("ms-settings:"+path)
                launch.reset_mock()
            bg=rows[permissions.TASKS]
            with patch("app_permissions._legacy",return_value=False):
                permissions.open_settings(bg,"background")
                permissions.open_settings(rows["webcam"],"background")
                permissions.open_settings(rows["send"],"privacy")
                launch.assert_not_called()
            with patch("app_permissions._legacy",return_value=True):
                permissions.open_settings(bg,"background")
                launch.assert_called_once_with("ms-settings:privacy-backgroundapps")

    def test_ui_labels_have_english_and_japanese(self):
        from ui_strings import LABELS
        m=permissions
        keys={m.MISSING,m.TITLE,m.ABOUT,m.PARTIAL,m.CURRENT,m.PLACEHOLDER,"权限与后台","权限设置",
              "核对当前账户的软件包声明并定位此应用。","后台应用","启动应用"}
        keys.update(k for _,k in m.FILTERS)
        for r in m.classify(examples()).rows:
            keys.update([r["tag"],r["reason"]])
            if r["localizeTitle"]:
                keys.add(r["title"])
            keys.update(x[0] for x in r["fields"])
            keys.update(x[1] for x in r["fields"] if x[2])
            keys.update(x["title"] for x in r["links"])
            keys.update(x[1] for x in m.tools(r))
        self.assertFalse(keys-set(LABELS),keys-set(LABELS))


class PermissionFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        root=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=root))
        self.b=Backend()
        self.v=self.b.systemReview
        self.jobs=self.enterContext(patch("qt_app.QThreadPool.globalInstance")).return_value.start
        self.collect=self.enterContext(patch("app_permissions.collect",return_value=permissions.classify(examples())))
        store(self.b)

    def start(self):
        self.b.reviewAppPermissions()
        self.assertEqual((self.b.page,self.v.current),(7,"permissions"))
        job=self.jobs.call_args.args[0]
        self.assertIsNone(job.record)
        self.assertEqual(job.action,system.READ)
        job.run()
        self.assertFalse(self.b.busy)
        self.assertTrue(self.v.ready)
        return job

    def test_store_focus_and_localized_search_and_jump(self):
        self.start()
        self.assertEqual(self.v.selected["id"],package()["id"])
        self.assertTrue(self.v.hasWarning)
        self.assertFalse(self.v.canExpand or self.v.canCompare)
        self.v.jump("webcam")
        self.assertEqual(self.v.selected["id"],"webcam")
        self.v.jump("send")
        self.assertEqual(self.v.selected["id"],"webcam")
        self.v.jump(package()["id"])
        self.assertEqual(next(r["appCount"] for r in self.v.rows if r["id"]=="webcam"),1)
        for key,count in (("category",13),("ordinary",3),("device",1),("listener",1),("background",1),("unknown",1)):
            self.v.filter(key)
            self.assertEqual(len(self.v.rows),count)
        self.b.ui_text=lambda k:"LENS" if k=="摄像头" else k
        self.v.filter("ordinary")
        self.v.search("lens")
        self.assertEqual([x["id"] for x in self.v.rows],[package()["id"]])

    def test_protected_other_user_unlisted_and_stale_package(self):
        original=self.b._selected
        for changes in (dict(readOnly=True),dict(storeAccount="other"),dict(category="apps"),dict(storeAccount="")):
            self.b._selected=dict(original,**changes)
            self.b._store=[self.b._selected]
            self.b.reviewAppPermissions()
        self.b._selected=original
        self.b.reviewAppPermissions()
        self.jobs.assert_not_called()
        self.b._store=[original]
        self.collect.return_value=permissions.classify([package(version="1.2.3.6")])
        self.start()
        self.assertFalse(self.v.selected)
        self.assertEqual(self.v.message,permissions.MISSING)
        self.assertNotIn("app-options",[a["key"] for a in self.v.destinations])

    def test_settings_are_bound_to_selection_and_live_account(self):
        self.start()
        with patch("os.startfile") as launch,patch("windows_tools.launch") as tool:
            self.v.openTool("privacy")
            self.v.openTool("app-options")
            launch.assert_called_once_with("ms-settings:appsfeatures-app?"+package()["family"])
            launch.reset_mock()
            self.v.jump(permissions.LISTENER)
            self.v.openTool("app-options")
            self.v.openTool("privacy")
            launch.assert_called_once_with("ms-settings:privacy-notifications")
            launch.reset_mock()
            with patch("desktop_account.require_account",side_effect=PermissionError()):
                self.v.openTool("notifications")
                self.v.openTool("privacy")
                tool.assert_not_called()
                launch.assert_not_called()

    def test_previous_scope_does_not_return_after_leaving(self):
        job=self.start()
        self.b.refresh()
        next_job=self.jobs.call_args.args[0]
        job.signals.done.emit(system.READ,None,"late")
        self.assertTrue(self.b.busy)
        self.b.navigate(0)
        next_job.run()
        self.assertFalse(self.v.ready or self.v.rows or self.v.selected or self.b.busy)
