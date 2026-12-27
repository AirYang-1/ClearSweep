"""Current package links and explicit, single-use provisioning queries."""
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
import component_review as components
from bridge_client import invoke, UnverifiedResult
from qt_app import Backend
import system_review as system


def package(name,version="1.0.0.0",**values):
    row=dict(id=f"{name}_{version}_x64__123456789abcd",family=name+"_123456789abcd",name=name,
             version=version,signature="Store",status="Ok",protected=False,framework=False,
             resource=False,bundle=False,ordinary=True,dependencies=[],location="")
    row.update(values)
    return row


def examples():
    base=package("Audio.Core",framework=True)
    return [base,package("ClearDemo.Player",dependencies=[base["id"]]),
            package("ClearDemo.Player","2.0.0.0",dependencies=[base["id"]]),
            package("Desktop.Settings",signature="System"),package("KeyInput",protected=True),
            package("Reader.Resources",resource=True),package("Reader.Addon",ordinary=False),
            package("TestLauncher",signature="Developer"),package("Viewer.Tools",bundle=True)]


def provisioned(sid,request):
    return dict(action=components.INSPECT,account=sid,request=request,state="ready",
                families=["ClearDemo.Player_123456789abcd","Provision.Only_123456789abcd"])


class Classification(unittest.TestCase):
    def test_all_versions_stay_visible_and_direct_users_are_exact(self):
        rows=examples()
        rows[1]["dependencies"]*=2
        result=components.classify(rows+[rows[0]])
        self.assertFalse(result.partial)
        self.assertEqual(len(result.rows),len(rows))
        self.assertEqual([r["group"] for r in result.rows],
                         ["shared","ordinary","ordinary","system","system","other","shared","other","shared"])
        self.assertEqual(result.rows[0]["users"],[r["id"] for r in rows[1:3]])
        self.assertEqual(result.rows[1]["requires"],[rows[0]["id"]])

    def test_unknown_signatures_and_non_boolean_flags_never_count_as_ordinary(self):
        for change in (dict(signature="Unknown"),dict(protected=None),dict(ordinary=1),dict(bundle=1),
                       dict(signature="Enterprise"),dict(status="Tampered"),dict(ordinary=False)):
            with self.subTest(change=change):
                self.assertEqual(components.classify([package("Example",**change)]).rows[0]["group"],"other")

    def test_missing_reference_conflicting_alias_and_invalid_row_are_partial(self):
        base=package("Example")
        for item in (None,dict(base,signature="System"),package("Bad",family="../notvalid"),
                     package("Tool",dependencies=["NotInstalled"]),package("Tool",dependencies=None)):
            view=components.classify([base,item])
            self.assertTrue(view.partial)
            self.assertNotIn("ordinary",{r["group"] for r in view.rows})
        for records in (None,[],{},[{}],[base]*(components.LIMIT+1)):
            with self.assertRaises(ValueError):
                components.classify(records)

    def test_provisioning_is_by_family_and_unmatched_never_means_uninstalled(self):
        snap=components.classify(examples())
        rows=components.present(snap,None)
        self.assertTrue(all(not r["planned"] for r in rows))
        rows=components.present(snap,provisioned("sid","id")["families"])
        self.assertEqual(sum(r["planned"] for r in rows),3)
        self.assertEqual(len(rows),10)
        self.assertEqual(rows[-1]["group"],"provisioned")
        self.assertNotIn("lock",rows[-1])
        self.assertEqual(components.detail(rows[-1],[])[1],[])

    def test_current_scope_never_requests_an_admin_or_all_users(self):
        text=components.QUERY.lower()
        for forbidden in ("-allusers","remove-appx","add-appx","-user ","provisioned","runas"):
            self.assertNotIn(forbidden,text)
        with patch("desktop_account.require_account",side_effect=["sid",PermissionError()]), \
                patch("store_apps._run",return_value=examples()) as read:
            with self.assertRaises(PermissionError):
                components.collect("sid")
            read.assert_called_once_with(components.QUERY,timeout=40,CLEARSWEEP_COMPONENT_SID="sid")

    def test_report_binding_allowed_shapes_and_limits(self):
        request="a"*32
        shape=dict(request=request,desktopSid="sid")
        report=provisioned("sid",request)
        self.assertTrue(components.valid_report(report,shape))
        for state in components.STATES:
            self.assertTrue(components.valid_report(dict(report,state=state,families=[]),shape))
        for bad in (None,{},dict(report,action="other"),dict(report,request="b"*32),
                    dict(report,account="other"),dict(report,state="cancelled"),
                    dict(report,extra=0),dict(report,families="bad"),dict(report,families=[1]),
                    dict(report,families=[report["families"][0],report["families"][0].lower()]),
                    dict(report,families=[f"Name{i}_123456789abcd" for i in range(513)]),
                    dict(report,families=["x_123456789abcd?exec"]),dict(report,families=[r"D:\bad"])):
            self.assertFalse(components.valid_report(bad,shape))

    def test_bridge_accepts_only_the_fixed_read_and_checks_account_again(self):
        request="a"*32
        data=provisioned("sid",request)
        def answer(report):
            return subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=report)),"")
        with patch("bridge_client.subprocess.run",return_value=answer(data)) as run, \
                patch("bridge_client.require_account",return_value="sid") as account:
            for fields in ({},{"request":"0"*32},{"request":request,"id":"package"}):
                with self.assertRaises(RuntimeError):
                    invoke(components.INSPECT,**fields)
            run.assert_not_called()
            self.assertEqual(invoke(components.INSPECT,request=request),data)
            self.assertIsNone(run.call_args.kwargs["timeout"])
            run.return_value=answer(dict(data,request="b"*32))
            with self.assertRaises(UnverifiedResult):
                invoke(components.INSPECT,request=request)
            run.return_value=answer(data)
            account.side_effect=["sid",PermissionError()]
            with self.assertRaises(PermissionError):
                invoke(components.INSPECT,request=request)


class ReviewFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        root=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=root))
        self.b=Backend()
        self.review=self.b.systemReview
        self.enterContext(patch.object(Backend,"machineActionsAvailable",True))
        self.jobs=self.enterContext(patch("qt_app.QThreadPool.globalInstance")).return_value.start
        self.b.openSystemReview("components")
        self.jobs.assert_not_called()

    def read(self):
        self.b.refresh()
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action,system.READ)
        with patch("component_review.collect",return_value=components.classify(examples())):
            job.run()
        self.assertTrue(self.review.ready)
        self.assertFalse(self.b.busy)
        return job

    def test_search_filter_link_navigation_and_allowed_windows_tools(self):
        self.read()
        v=self.review
        self.assertEqual(v.userCount,9)
        v.filter("system")
        self.assertEqual(len(v.rows),2)
        v.filter("ordinary")
        v.search("PLAYER 2.0.0.0")
        self.assertEqual(len(v.rows),1)
        current=v.selected["id"]
        v.jump("invalid")
        self.assertEqual(v.selected["id"],current)
        v.jump(v.selected["links"][0]["target"])
        self.assertEqual(v.category,"all")
        self.assertEqual(len(v.selected["links"]),2)
        with patch("windows_tools.launch") as launch:
            v.openTool("unknown")
            v.openTool("update")
            launch.assert_not_called()
            v.openTool("apps")
            launch.assert_called_once_with(4)

    def test_app_settings_only_accept_one_known_family_from_ordinary_packages(self):
        self.read()
        v=self.review
        with patch("os.startfile") as start:
            v.openTool("app-options")
            start.assert_not_called()
            v.filter("ordinary")
            v.openTool("app-options")
            start.assert_called_once_with("ms-settings:appsfeatures-app?ClearDemo.Player_123456789abcd")
            start.reset_mock()
            with patch("desktop_account.require_account",side_effect=PermissionError()):
                v.openTool("app-options")
            components.open_options({"group":"ordinary","family":"bad?_123456789abcd"})
            components.open_options({"group":"system","family":"Example_123456789abcd"})
            start.assert_not_called()

    def test_duplicate_approval_and_refresh_never_raise_an_extra_prompt(self):
        self.read()
        v=self.review
        self.assertFalse(self.b._submit(components.INSPECT,request="a"*32))
        v.compare()
        request=v.approval
        self.b.cancel()
        self.assertIsNone(v.approval)
        self.assertFalse(self.b._submit(components.INSPECT,request=request))
        v.compare()
        self.b.refresh()
        self.assertEqual(self.jobs.call_count,1)
        self.b.accept()
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action,components.INSPECT)
        data=provisioned(self.b._session.process,job.payload["request"])
        job.signals.done.emit(job.action,data,"")
        self.assertEqual(v.provisionedCount,2)
        self.assertFalse(self.b._submit(job.action,request=job.payload["request"]))
        v.filter("provisioned")
        self.assertEqual(len(v.rows),3)
        self.b.refresh()
        self.assertEqual(self.jobs.call_args.args[0].action,system.READ)
        self.assertFalse(v.ready)
        self.assertEqual(v.provisionedCount,-1)

    def test_cancelled_or_ambiguous_provisioning_keeps_only_the_current_account(self):
        self.read()
        v=self.review
        for state in ("cancelled","mismatch"):
            v.compare()
            self.b.accept()
            job=self.jobs.call_args.args[0]
            data=provisioned(self.b._session.process,job.payload["request"])
            if state=="cancelled":
                data.update(state="cancelled",families=[])
            else:
                data.update(request="0"*32)
            job.signals.done.emit(job.action,data,"")
            self.assertEqual(len(v.rows),9)
            self.assertEqual(v.provisionedCount,-1)
            self.assertTrue(v.canCompare)
            self.assertIn(v.message,(components.INVALID,components.STATES["cancelled"]))

    def test_leaving_or_refreshing_discards_previous_and_late_data(self):
        job=self.read()
        self.b.refresh()
        self.assertFalse(self.review.selected)
        self.assertFalse(self.review.rows)
        other=self.jobs.call_args.args[0]
        job.signals.done.emit(job.action,None,"late")
        self.assertTrue(self.b.busy)
        self.b.navigate(0)
        other.signals.done.emit(other.action,None,"unavailable")
        self.assertFalse(self.review.ready or self.b.busy)
        self.b.openMaintenance(8)
        self.read()
        self.b.openMaintenance(4)
        self.assertFalse(self.review.ready)

    def test_reject_late_reply_or_changed_account_without_disclosing_packages(self):
        self.read()
        self.review.compare()
        with patch("desktop_account.require_account",side_effect=PermissionError()):
            self.b.accept()
        self.assertFalse(self.review.ready or self.review.approval)
        self.jobs.assert_called_once()
        self.b.refresh()
        job=self.jobs.call_args.args[0]
        job.signals.done.emit(job.action,system.Result("components",self.b._session.process,"a"*32,
                                                    components.classify(examples())),"")
        self.assertFalse(self.review.ready)
        self.assertEqual(self.review.message,system.INVALID)

    def test_source_ui_has_no_machine_action(self):
        self.read()
        with patch.object(Backend,"machineActionsAvailable",False):
            self.review.compare()
            self.assertIsNone(self.b._pending)
            self.jobs.assert_called_once()
