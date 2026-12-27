"""Read-only symptom checks and simulated Windows handoffs, without running system tools."""
import ctypes as ct
from dataclasses import replace
import os
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

import desktop_account
from qt_app import Backend
import repair_guides as guides
import ui_strings


def sample(case="print",value="已停止",complete=True):
    return guides.Reading(case,"12:30:00",(("Spooler","运行状态",value),),complete)


class ProbeTests(unittest.TestCase):
    def test_status_and_config_queries_use_distinct_read_only_handles(self):
        def status(handle,out):
            out._obj[1]=4
            return 1
        def config(handle,out,size,needed):
            self.assertEqual(size,8192)
            out._obj[1]=3
            return 1
        with (patch.object(guides,"_manager",return_value=42) as manager,
              patch.object(guides,"_service",side_effect=[14,18]) as service,
              patch.object(guides,"_status",side_effect=status),
              patch.object(guides,"_config",side_effect=config),
              patch.object(guides,"_close") as close):
            with self.assertRaises(ValueError):
                guides.service_info("custom")
            manager.assert_not_called()
            self.assertEqual(guides.service_info("msiserver"),("正在运行","按需启动"))
            manager.assert_called_once_with(None,None,1)
            self.assertEqual([c.args for c in service.call_args_list],[(42,"msiserver",4),(42,"msiserver",1)])
            self.assertEqual([c.args[0] for c in close.call_args_list],[14,18,42])

    def test_failed_service_read_does_not_guess_stopped(self):
        with (patch.object(guides,"_manager",return_value=42),
              patch.object(guides,"_service",return_value=None),
              patch.object(guides,"_close") as close,patch.object(ct,"get_last_error",return_value=5)):
            self.assertEqual(guides.service_info("WSearch"),(None,None))
            close.assert_called_once_with(42)

    def test_windows_support_gate_keeps_newer_entries_closed(self):
        with patch.object(guides.sys,"getwindowsversion",return_value=SimpleNamespace(major=10,product_type=1,build=15063)):
            self.assertFalse(guides.supported(guides.BY_ID["sound"]))
            self.assertTrue(guides.supported(guides.BY_ID["print"]))
        with patch.object(guides.sys,"getwindowsversion",return_value=SimpleNamespace(major=10,product_type=3,build=26100)):
            self.assertFalse(any(map(guides.supported,guides.GUIDES)))

    def test_network_check_aggregates_no_addresses_and_never_looks_up(self):
        data=dict(partial=False,items=[
            dict(type="loopback",state="up",gateways=[]),
            dict(type="ethernet",state="up",gateways=["192.0.2.1"]),
            dict(type="wifi",state="down",gateways=["192.0.2.1"])])
        sid=desktop_account.require_account()
        with (patch.object(guides.network_review,"adapters",return_value=data),
              patch.object(guides.network_review,"lookup",side_effect=AssertionError()),
              patch.object(guides.hosts_review,"read_snapshot",return_value=SimpleNamespace(
                  raw=b"127.0.0.1 internal.example\n"*2))):
            reading=guides.check(sid,"network")
            self.assertEqual([v for _,_,v in reading.rows],[2,1,1])
            self.assertNotIn("192.0",str(reading))
            data["partial"]=True
            self.assertFalse(guides.check(sid,"network").complete)
            hosts=guides.check(sid,"names")
            self.assertEqual(hosts.rows[0][-1],1)
            self.assertNotIn("internal.example",str(hosts))

    def test_path_omits_local_paths_and_keeps_incomplete_status(self):
        test=SimpleNamespace(partial=True,rows=[SimpleNamespace(state=guides.path_review.ABSENT,
                                                               raw="SECRET",repeat="")])
        with patch.object(guides.path_review,"collect",return_value=test):
            reading=guides.check(desktop_account.require_account(),"path")
            self.assertEqual([v for _,_,v in reading.rows],[1,1,0,0])
            self.assertFalse(reading.complete)
            self.assertNotIn("SECRET",str(reading))

    def test_distinct_check_sets_do_not_start_services_or_update_search(self):
        with (patch.object(guides,"service_info",return_value=("已停止","按需启动")) as svc,
              patch.object(guides,"_space",return_value=(0,20480)),
              patch("bridge_client.invoke",side_effect=AssertionError()),
              patch.object(os,"startfile",side_effect=AssertionError())):
            keyset={k for k,r in guides.BY_ID.items() if r.services or k=="space"}
            self.assertEqual(len(keyset),7)
            for key in keyset:
                result=guides.check(desktop_account.require_account(),key)
                self.assertTrue(result.complete)
                if key=="space":
                    self.assertEqual(result.rows[0][2],0)
            self.assertEqual({c.args[0] for c in svc.call_args_list},guides.SERVICE_NAMES)
            svc.side_effect=OSError()
            failed=guides.check(desktop_account.require_account(),"update")
            self.assertFalse(failed.complete)
            self.assertIsNone(failed.rows[0][-1])

    def test_compare_only_matching_complete_scopes(self):
        first=sample()
        for other in (first,sample("setup"),sample(complete=False),replace(first,rows=(("X","启动方式","已停止"),))):
            self.assertFalse(guides.comparison(first,other)[1])
        rows,paired=guides.comparison(first,sample(value="正在运行"))
        self.assertTrue(paired and rows[0]["changed"])
        self.assertEqual(rows[0]["previous"],"已停止")

    def test_all_fixed_destinations_and_unknown_input(self):
        sid=desktop_account.require_account()
        with (patch.object(os,"startfile") as start,
              patch.object(guides.path_review,"properties") as properties,
              patch.object(guides.windows_tools,"launch") as launch):
            for key in guides.BY_ID:
                guides.open_tool(sid,key)
            properties.assert_called_once_with(sid)
            self.assertEqual({c.args[0] for c in start.call_args_list},set(guides.SETTINGS.values()))
            self.assertEqual({guides.windows_tools.KEYS[c.args[0]] for c in launch.call_args_list},
                             {"storage","programs","index","update"})
            with self.assertRaises(KeyError):
                guides.open_tool(sid,"arbitrary")
            self.assertEqual(start.call_count+properties.call_count+launch.call_count,10)

    def test_all_labels(self):
        for name in ("repair_guides.py","ui/RepairGuidePage.qml","ui/ConfigurationTools.qml","diagnostic_tools.py"):
            text=(Path(__file__).parent/name).read_text(encoding="utf-8-sig")
            labels=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',text)
            self.assertFalse(set(labels)-set(ui_strings.LABELS))


class GuideView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=self.enterContext(tempfile.TemporaryDirectory())))
        self.errors=[]
        self.enterContext(patch.object(sys,"excepthook",side_effect=lambda kind,exc,tb:self.errors.append(exc)))
        self.addCleanup(self.assertEqual,self.errors,[])
        self.pool=self.enterContext(patch("diagnostic_tools.QThreadPool.globalInstance")).return_value.start
        self.pool.side_effect=lambda task:task.run()
        self.check=self.enterContext(patch.object(guides,"check",return_value=sample()))
        self.tool=self.enterContext(patch.object(guides,"open_tool"))
        self.console=self.enterContext(patch.object(guides.windows_tools,"launch_console"))
        self.enterContext(patch("bridge_client.invoke",side_effect=AssertionError()))
        self.b=Backend()
        self.tools=self.b.configuration
        self.service=self.tools.repairs
        self.tools.open("repair:print")

    def test_catalog_routing_never_runs_a_check_on_navigation(self):
        self.assertEqual(len(self.tools.guideRoutes),10)
        for row in self.tools.guideRoutes:
            self.tools.open(row["configuration"])
            self.assertEqual(self.service.info["row"]["title"],row["title"])
        self.tools.open("repair:arbitrary")
        self.service.filter("apps","1603")
        self.assertEqual(self.service.info["row"]["key"],"setup")
        self.service.filter("system","WSearch")
        self.assertEqual(self.service.info["row"]["key"],"search")
        self.service.select("print")
        self.assertEqual(self.service.info["row"]["key"],"search")
        self.check.assert_not_called()
        self.console.assert_not_called()
        self.tool.assert_not_called()

    def test_session_pairs_only_the_current_case_and_never_calls_it_fixed(self):
        self.b.refresh()
        self.assertFalse(self.service.info["paired"])
        self.check.return_value=sample(value="正在运行")
        self.service.act("print","system")
        self.tool.assert_called_once_with(self.b._session.process,"print")
        self.service.act("print","detail")
        self.console.assert_called_once_with("service")
        self.service.select("setup")
        self.assertFalse(self.service.info["readings"])
        self.service.select("print")
        self.b.refresh()
        self.assertEqual(self.service.info["count"],1)
        self.assertEqual(self.service.info["message"],guides.AGAIN)
        self.assertEqual(self.service.info["readings"][0]["previous"],"已停止")
        self.service.act("print","reset")
        self.assertFalse(self.service.info["readings"])

    def test_failure_partial_and_foreign_result_cannot_displace_first_reading(self):
        self.check.side_effect=[sample(),sample(value=None,complete=False),OSError(),sample("clock"),sample(value="正在运行")]
        self.b.refresh()
        self.b.refresh()
        self.assertFalse(self.service.info["paired"])
        self.assertEqual(self.service.info["message"],guides.PARTIAL)
        self.assertTrue(self.service.info["readings"][0]["unavailable"])
        for _ in range(2):
            self.b.refresh()
            self.assertFalse(self.service.info["readings"])
            self.assertEqual(self.service.info["message"],guides.FAILED)
        self.b.refresh()
        self.assertEqual(self.service.info["readings"][0]["previous"],"已停止")

    def test_unavailable_and_stale_tool_requests_never_leave_the_page(self):
        self.service.act("sound","system")
        self.service.act("print","other")
        with patch.object(guides,"supported",return_value=False):
            self.service.act("print","system")
            self.service.act("print","detail")
            self.b.refresh()
            self.assertEqual(self.service.info["message"],guides.UNSUPPORTED)
        self.console.assert_not_called()
        self.check.assert_not_called()
        self.tool.assert_not_called()
        self.tool.side_effect=OSError("no tool")
        self.service.act("print","system")
        self.assertEqual(self.service.info["message"],guides.NO_LAUNCH)

    def test_internal_links_use_existing_sections_without_running_a_repair(self):
        with (patch.object(self.b,"locateSystemTool") as index,patch.object(self.b,"openSystemReview") as native,
              patch.object(self.tools,"open") as section):
            for key in ("names","network","path","update","space","search"):
                self.service.select(key)
                self.service.act(key,"detail")
            self.assertEqual([c.args[0] for c in section.call_args_list],["hosts","network","path"])
            self.assertEqual([c.args[0] for c in native.call_args_list],["updates","options"])
            index.assert_called_once_with(guides.windows_tools.KEYS.index("index"))
        self.check.assert_not_called()

    def test_cancelled_read_and_account_change_drop_untrusted_data(self):
        self.b.refresh()
        self.pool.side_effect=None
        self.b.refresh()
        waiting=self.pool.call_args.args[0]
        self.b.navigate(0)
        waiting.run()
        self.assertEqual(self.check.call_count,1)
        self.tools.open("repair")
        self.assertEqual(self.service.info["row"]["key"],"print")
        self.assertTrue(self.service.info["baseline"])
        with patch.object(desktop_account,"require_account",side_effect=PermissionError(desktop_account.BLOCKED)):
            self.service.act("print","system")
        self.tool.assert_not_called()
        self.assertFalse(self.service.baselines)
        self.assertFalse(self.service.recent)
