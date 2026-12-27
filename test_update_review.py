"""Isolated Windows Update, Defender and consent checks. Never talk to a live update agent."""
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

import bridge_client
from qt_app import Backend
import system_review as system
import update_review as updates

KEY="33333333-1111-2222-4444-555555555555"
OTHER="33333333-1111-2222-4444-666666666666"
FIX="KB5056000"


def summary(**values):
    data=dict(hotfixes="ready",updatePolicy="present",protectionPolicy="absent",
              defender=dict(mode="active",antivirus=True,realTime=True,updated="2026-12-25 10:25"),
              items=[dict(kb=FIX,installed="12/16/2026"),dict(kb="KB5012301",installed="2026-11-18")])
    data.update(values)
    return data


def snapshot(data=None):
    with patch("update_review._get",return_value=data or summary()):
        return updates.collect("sid")


def event(**changes):
    data=dict(key=KEY,revision=8,title="Windows 11 Cumulative Update ("+FIX+")",operation=1,outcome=2,
              stamp="2026-12-16 11:02:28",code="00000000",articles=[],removable=None)
    data.update(changes)
    return data


def installed(**changes):
    data=event(operation=0,outcome=0,code="",stamp="",removable=True,articles=[FIX])
    data.update(changes)
    return data


def report(*rows):
    return dict(total=len(rows),partial=False,items=list(rows))


def source(account,action):
    if action==updates.BASE:
        return summary()
    if action==updates.HISTORY:
        return report(event(),event(outcome=4,code="800F0983",stamp="2026-12-12 08:10:40"),
                      event(key=OTHER,title="Windows Feature Pack",operation=2,outcome=5,code="800704C7"))
    if action==updates.CATALOG:
        return report(installed(),installed(revision=3,articles=[],removable=False,title="Windows 11 Feature Update"))
    raise AssertionError(action)


def expand(events,installed):
    with patch("desktop_account.require_account",return_value="sid"), \
            patch("update_review._get",side_effect=[events,installed]):
        return updates.expand("sid")


class UpdateData(unittest.TestCase):
    def valid(self,action,value,**changes):
        data=dict(action=action,account="sid",request="a"*32,value=value)
        data.update(changes)
        return updates.valid_report(data,action,dict(desktopSid="sid",request="a"*32))

    def test_summary_unknown_status_never_becomes_off_or_zero_installed(self):
        missing=summary(defender=None,hotfixes="unavailable",items=[],updatePolicy="unknown")
        self.assertTrue(self.valid(updates.BASE,missing))
        snap=snapshot(missing)
        self.assertTrue(snap.partial)
        self.assertEqual(snap.rows[0]["tag"],"未知")
        self.assertNotIn("已关闭",snap.rows[0]["keywords"])
        self.assertEqual(snap.rows[1]["fields"][1][1],"—")
        self.assertFalse(snapshot().partial)
        for mode in updates.MODES:
            v=summary()
            v["defender"].update(mode=mode,antivirus=False,realTime=None)
            row=snapshot(v).rows[0]
            self.assertEqual(row["fields"][1][1],"已关闭")
            self.assertEqual(row["fields"][2][1],"未知")

    def test_rejects_injected_or_ambiguous_data(self):
        for action in updates.ACTIONS:
            valid=source("sid",action)
            self.assertTrue(self.valid(action,valid))
            for change in (dict(account="other"),dict(request="0"*32),dict(request="b"*32),
                           dict(extra="payload"),dict(request=None)):
                self.assertFalse(self.valid(action,valid,**change))
        for bad in (None,{},summary(hotfixes="unavailable"),summary(items="items"),summary(updatePolicy=1),
                    summary(defender={}),summary(defender=dict(summary()["defender"],realTime=1)),
                    summary(defender=dict(summary()["defender"],updated="2026-02-29 18:30")),
                    summary(items=[dict(kb="KB12",installed="today")]),summary(items=summary()["items"]*257)):
            self.assertFalse(self.valid(updates.BASE,bad))
        for action,record in ((updates.HISTORY,event),(updates.CATALOG,installed)):
            for changes in (dict(key="0"*36),dict(key=KEY.upper().replace("3","B")),dict(title=""),
                            dict(key="00000000-0000-0000-0000-000000000000"),
                            dict(title="\u202eTXT"),dict(revision=True),dict(revision=-1),dict(operation=True),
                            dict(title="x"*421),dict(stamp="bad"),dict(outcome=False),dict(removable=2),
                            dict(code="0x0"),dict(articles=["KB1"]),dict(articles=[FIX]*17)):
                self.assertFalse(self.valid(action,report(record(**changes))),changes)
        self.assertFalse(self.valid(updates.HISTORY,report(installed())))
        self.assertFalse(self.valid(updates.CATALOG,report(event())))
        self.assertFalse(self.valid(updates.HISTORY,report(event(operation=2,removable=True))))

    def test_limits_counts_and_partial_results(self):
        for action,row,limit in ((updates.HISTORY,event(),200),(updates.CATALOG,installed(),512)):
            full=report(*([row]*limit))
            self.assertTrue(self.valid(action,full))
            self.assertFalse(self.valid(action,dict(full,total=limit+1)))
            self.assertTrue(self.valid(action,dict(full,total=limit+1,partial=True)))
            self.assertFalse(self.valid(action,report(*([row]*(limit+1)))))
            self.assertFalse(self.valid(action,dict(full,total=True)))
            self.assertFalse(self.valid(action,dict(full,partial=1)))
            self.assertTrue(self.valid(action,report()))

    def test_group_attempts_by_revision_without_losing_previous_errors(self):
        cat=expand(source("sid",updates.HISTORY),source("sid",updates.CATALOG))
        self.assertFalse(cat.partial)
        rows=updates.present(snapshot(),cat)
        self.assertEqual(len(rows),6)
        same=rows[2]
        self.assertEqual(set(same["categories"]),{"installed","events","failed","removable"})
        self.assertEqual(same["copy"],FIX)
        self.assertIn("12/16/2026",same["keywords"])
        self.assertIn("0x800F0983",same["keywords"])
        self.assertEqual([v for k,v,_ in same["fields"] if k=="安装"],["成功","失败"])
        self.assertEqual(rows[3]["categories"],("events","failed"))
        self.assertEqual(rows[4]["categories"],("installed",))
        self.assertNotIn("0x800F0983",rows[4]["keywords"])
        self.assertEqual(rows[5]["title"],"KB5012301")

    def test_ambiguous_kb_keeps_quick_fix_separate_and_dates_visible(self):
        snap=snapshot(summary(items=[dict(kb=FIX,installed=d) for d in ("04/07/2026","", "2026-04-10","04/07/2026")]))
        cat=expand(report(),report(installed(),installed(key=OTHER,removable=None)))
        rows=updates.present(snap,cat)
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[-1]["subtitle"],"04/07/2026 · 2026-04-10")
        self.assertNotIn("removable",rows[-1]["categories"])
        self.assertEqual(rows[3]["fields"][1][1],"未知")

    def test_history_does_not_infer_installation_or_removal(self):
        for operation in (1,2):
            for outcome in range(6):
                cat=expand(report(event(operation=operation,outcome=outcome)),RuntimeError("unavailable"))
                self.assertTrue(cat.partial)
                row=updates.present(snapshot(),cat)[2]
                self.assertNotIn("installed",row["categories"])
                self.assertNotIn("removable",row["categories"])
                self.assertEqual(row["fields"][0][1],"未知")
                self.assertEqual("failed" in row["categories"],outcome>=3)

    def test_incomplete_catalog_never_suppresses_a_quick_fix_by_number(self):
        cat=expand(report(),dict(report(installed()),total=2,partial=True))
        rows=updates.present(snapshot(),cat)
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[-2]["title"],FIX)

    def test_repeated_catalog_identity_is_not_removable_or_installed_evidence(self):
        cat=expand(report(event()),report(installed(),installed(removable=False)))
        self.assertTrue(cat.partial)
        self.assertIsNone(cat.installed)
        self.assertNotIn("removable",updates.present(snapshot(),cat)[2]["categories"])
        cat=expand(OSError(),report(installed()))
        self.assertTrue(cat.partial)
        self.assertIsNone(cat.history)
        self.assertIn("removable",updates.present(snapshot(),cat)[2]["categories"])

    def test_account_changed_during_query_prevents_second_request(self):
        with patch("desktop_account.require_account",side_effect=["sid",PermissionError()]), \
                patch("update_review._get",return_value=report()) as read:
            with self.assertRaises(PermissionError):
                updates.expand("sid")
            read.assert_called_once_with("sid",updates.HISTORY)

    def test_only_official_tools_are_offered(self):
        self.assertEqual({t[0] for t in updates.tools(None)},set(updates.UPDATE_URI))
        with patch("os.startfile") as launch:
            with self.assertRaises(KeyError):
                updates.open_settings("ms-settings:windowsupdate")
            launch.assert_not_called()
            updates.open_settings("update-history")
            launch.assert_called_once_with("ms-settings:windowsupdate-history")

    def test_bridge_requires_unique_request_and_rechecks_identity(self):
        request="a"*32
        for action in updates.ACTIONS:
            data=dict(action=action,account="sid",request=request,value=source("sid",action))
            def reply(d):
                return subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=d)),"")
            with patch("bridge_client.subprocess.run",return_value=reply(data)) as run, \
                    patch("bridge_client.require_account",return_value="sid") as account:
                for bad in ({},dict(request="0"*32),dict(request=request,url="custom"),dict(request=request,id=FIX)):
                    with self.assertRaises(RuntimeError):
                        bridge_client.invoke(action,**bad)
                run.assert_not_called()
                self.assertEqual(bridge_client.invoke(action,request=request),data)
                self.assertIn(run.call_args.kwargs["timeout"],(15,25))
                run.return_value=reply(dict(data,account="another"))
                with self.assertRaises(bridge_client.UnverifiedResult):
                    bridge_client.invoke(action,request=request)
                run.return_value=reply(data)
                account.side_effect=["sid",PermissionError()]
                with self.assertRaises(PermissionError):
                    bridge_client.invoke(action,request=request)


class UpdateFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        root=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=root))
        self.b=Backend()
        self.v=self.b.systemReview
        self.enterContext(patch.object(Backend,"machineActionsAvailable",False))
        self.jobs=self.enterContext(patch("qt_app.QThreadPool.globalInstance")).return_value.start
        self.read=self.enterContext(patch("update_review._get",side_effect=source))
        self.b.openSystemReview("updates")
        self.assertFalse(self.v.ready or self.v.canCompare or self.v.canExpand)
        self.jobs.assert_not_called()
        self.b.refresh()
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action,system.READ)
        job.run()
        self.assertTrue(self.v.ready and self.v.canExpand)
        self.assertFalse(self.v.canCompare or self.b.busy)
        self.read.assert_called_once_with(self.b._session.process,updates.BASE)

    def approve(self):
        self.v.requestExtra()
        self.assertFalse(self.b.confirmExplorerMenu)
        self.assertEqual(self.b.confirmAcceptText,"读取历史")
        self.b.accept()
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action,system.EXTRA)
        self.assertIsNone(job.record)
        return job

    def test_cancel_refresh_and_alias_do_not_read_history(self):
        self.assertFalse(self.b._submit(system.EXTRA,request="a"*32))
        self.v.requestExtra()
        ticket=self.v.approval
        self.b.refresh()
        self.b.cancel()
        self.assertIsNone(self.v.approval)
        self.assertFalse(self.b._submit(system.EXTRA,request=ticket))
        self.v.compare()
        self.assertFalse(self.b._pending)
        self.jobs.assert_called_once()
        self.assertFalse(self.v.copyIdentifier())
        self.assertNotIn("events",{r["key"] for r in self.v.filters})
        self.v.choose("components")
        self.assertFalse(self.v.ready or self.v.canExpand)
        self.v.requestExtra()
        self.jobs.assert_called_once()

    def test_filter_works_for_current_and_failed_attempts_together(self):
        self.approve().run()
        self.assertFalse(self.v.canExpand or self.v.hasWarning)
        self.assertEqual([c.args[1] for c in self.read.call_args_list],[updates.BASE,updates.HISTORY,updates.CATALOG])
        for category,expected in (("health",2),("installed",3),("events",2),("failed",2),("removable",1)):
            self.v.filter(category)
            self.assertEqual(len(self.v.rows),expected)
        self.v.search("kb5056000 800f0983")
        self.assertEqual(len(self.v.rows),1)
        self.assertTrue(self.v.selected["canCopy"])
        with patch("system_review.QGuiApplication.clipboard") as clipboard:
            self.assertTrue(self.v.copyIdentifier())
            clipboard.return_value.setText.assert_called_once_with(FIX)
        self.b.refresh()
        self.assertFalse(self.v.ready or self.v.selected or self.v.catalog)
        self.jobs.call_args.args[0].run()
        self.assertEqual(self.v.category,"all")
        self.assertEqual(len(self.v.rows),4)
        self.assertEqual(self.read.call_count,4)

    def test_expired_or_wrong_result_never_enables_history_filter(self):
        job=self.approve()
        forged=system.Result("updates",self.b._session.process,"b"*32,updates.Catalog(None,None,False))
        job.signals.done.emit(job.action,forged,"")
        self.assertTrue(self.v.canExpand and self.v.hasWarning)
        self.assertEqual(len(self.v.rows),4)
        self.assertFalse(self.b._submit(job.action,request=job.payload["request"]))
        self.b.navigate(0)
        self.assertFalse(self.v.ready or self.v.selected or self.v.approval)

    def test_leaving_during_history_and_late_reply_discards_the_records(self):
        job=self.approve()
        self.b.navigate(0)
        job.run()
        self.assertFalse(self.v.rows or self.v.ready or self.b.busy or self.v.catalog)
        self.b.openSystemReview("updates")
        self.assertFalse(self.v.rows or self.v.ready)

    def test_machine_tools_never_called_from_unknown_destinations(self):
        with patch("os.startfile") as launch:
            for wrong in ("features","app-options","ms-settings:windowsdefender","invalid"):
                self.v.openTool(wrong)
            launch.assert_not_called()
            self.v.openTool("security")
            launch.assert_called_once_with("ms-settings:windowsdefender")

    def test_partial_read_discloses_only_valid_sources_and_offers_retry(self):
        self.read.side_effect=[RuntimeError(),report(installed())]
        self.approve().run()
        self.assertTrue(self.v.canExpand and self.v.hasWarning)
        self.assertEqual(self.v.message,updates.INCOMPLETE)
        self.v.filter("removable")
        self.assertEqual(len(self.v.rows),1)
        self.read.side_effect=source
        self.approve().run()
        self.assertFalse(self.v.hasWarning or self.v.canExpand)
        self.assertEqual(len(self.v.rows),1)

    def test_account_change_clears_base_before_reading_extra(self):
        self.v.requestExtra()
        with patch("desktop_account.require_account",side_effect=PermissionError()):
            self.b.accept()
        self.assertFalse(self.v.ready or self.v.approval or self.v.rows)
        self.jobs.assert_called_once()

    def test_retry_with_lost_source_resets_unavailable_category(self):
        self.read.side_effect=[RuntimeError(),report(installed())]
        self.approve().run()
        self.v.filter("removable")
        self.assertEqual(self.v.category,"removable")
        self.read.side_effect=[report(event()),RuntimeError()]
        self.approve().run()
        self.assertNotIn("removable",{r["key"] for r in self.v.filters})
        self.assertEqual(self.v.category,"all")
        self.assertTrue(self.v.rows and self.v.hasWarning)
        self.assertFalse(any(r["tag"]=="标记可卸载" for r in self.v.rows))
