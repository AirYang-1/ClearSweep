"""No registry writes, clipboard access, web requests or real settings windows."""
from contextlib import contextmanager
import ctypes as ct
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
import winreg

from PySide6.QtCore import QCoreApplication

import desktop_account
import privacy_policy as policy
from qt_app import Backend
import ui_strings
import user_registry as reg


class Local:
    def __init__(self,values):
        self.values=values

    @contextmanager
    def open(self,key,hive):
        if key.startswith("\\") or hive not in policy.BOTH:
            raise AssertionError("foreign key")
        yield hive,key

    def read(self,handle,name):
        value=self.values.get((*handle,name))
        if isinstance(value,Exception):
            raise value
        return value


def model(values=None):
    if values is None:
        values={
            (reg.MACHINE,policy.WIN+r"\DataCollection","AllowTelemetry"):1,
            (reg.USER,policy.WIN+r"\DataCollection","AllowTelemetry"):3,
            (reg.MACHINE,policy.WIN+r"\AppPrivacy","LetAppsAccessCamera"):2,
            (reg.MACHINE,policy.WIN+r"\AppPrivacy","LetAppsAccessCamera_ForceAllowTheseApps"):True,
            (reg.MACHINE,policy.WIN+r"\AppPrivacy","LetAppsAccessMicrophone"):PermissionError(),
            (reg.USER,policy.OFFICE+r"\16.0\Common\Privacy","UserContentDisabled"):1,
            (reg.MACHINE,policy.EDGE,"SearchSuggestEnabled"):0,
            (reg.USER,policy.EDGE+r"\Recommended","SearchSuggestEnabled"):1,
            (reg.USER,policy.CHROME+r"\Recommended","MetricsReportingEnabled"):1,
            (reg.USER,policy.FIREFOX,"DisableFirefoxStudies"):1,
        }
    tx=Local(values)
    with patch.object(reg,"read_dword",side_effect=tx.read),patch.object(reg,"has_strings",side_effect=tx.read):
        return [policy._row(tx,rule) for rule in policy.RULES]


class Policies(unittest.TestCase):
    def test_catalog_has_fixed_known_origins_and_destinations(self):
        self.assertEqual(len(policy.BY_ID),15)
        self.assertEqual(sum(len(r["sources"]) for r in model()),28)
        settings={"privacy-location","privacy-webcam","privacy-microphone","privacy-feedback"}
        self.assertEqual({s.setting for s in policy.RULES if s.setting},settings)
        for code,rule in policy.BY_ID.items():
            self.assertEqual(code,rule.product+"."+rule.name)
            self.assertTrue(rule.key.startswith("Software\\Policies\\"))
            if not rule.setting:
                self.assertRegex(rule.link,r"^https://(support\.microsoft\.com|learn\.microsoft\.com|chromeenterprise\.google|mozilla\.github\.io)/")
        self.assertEqual(policy.PORTALS,dict(Edge="edge://policy",Chrome="chrome://policy",Firefox="about:policies"))

    def test_zero_unknown_and_missing_are_distinct(self):
        key=policy.WIN+r"\DataCollection"
        for value,tag in ((0,"请求关闭诊断数据"),(1,"必需诊断数据"),(3,"可选诊断数据"),
                          (12,"未知策略值"),(None,policy.MISSING)):
            row=model({(reg.MACHINE,key,"AllowTelemetry"):value})[0]
            self.assertEqual(row["sources"][0]["meaning"],tag)
            self.assertEqual(row["present"],value is not None)
            self.assertEqual(row["problem"],value==12)

    def test_distinct_values_not_effective_state_and_list_metadata(self):
        rows={r["name"]+r["product"]:r for r in model()}
        self.assertTrue(rows["AllowTelemetryWindows"]["mixed"])
        self.assertEqual(rows["LetAppsAccessCameraWindows"]["tag"],"强制拒绝")
        self.assertTrue(rows["LetAppsAccessCameraWindows"]["sources"][0]["lists"])
        self.assertEqual(rows["LetAppsAccessMicrophoneWindows"]["sources"][0]["meaning"],"无读取权限")
        self.assertEqual(rows["UserContentDisabledOffice"]["tag"],"策略允许")
        self.assertEqual(rows["SearchSuggestEnabledEdge"]["tag"],"来源取值不同")
        self.assertEqual(rows["MetricsReportingEnabledChrome"]["tag"],"仅有建议值")
        self.assertEqual(rows["MetricsReportingEnabledChrome"]["sources"][-1]["meaning"],"建议开启")
        self.assertEqual(rows["DisableFirefoxStudiesFirefox"]["tag"],"策略禁用")

    def test_inaccessible_and_malformed_never_infer_an_off_switch(self):
        for error in (ValueError("text"),PermissionError(),OSError()):
            row=model({(reg.MACHINE,policy.EDGE,"SearchSuggestEnabled"):error})[9]
            self.assertTrue(row["problem"])
            self.assertEqual(row["tag"],policy.UNCLEAR)
            self.assertNotIn("text",str(row))
        with patch.object(reg.Transaction,"open",side_effect=OSError()),patch.object(reg.Transaction,"commit") as commit:
            rows=policy.collect(desktop_account.require_account())
            self.assertTrue(all(r["problem"] for r in rows))
            commit.assert_not_called()

    def test_bounded_read_and_length_only_list_detection(self):
        def reply(handle,name,reserved,kind,out,size):
            self.assertEqual(handle,42)
            if name=="missing":
                return 2
            if name=="large":
                return 234
            if name=="list":
                self.assertIsNone(out)
                kind._obj.value=winreg.REG_MULTI_SZ
                size._obj.value=480
                return 0
            self.assertEqual(size._obj.value,4)
            self.assertEqual(ct.sizeof(out._obj),4)
            kind._obj.value=winreg.REG_DWORD if name!="type" else winreg.REG_SZ
            size._obj.value=2 if name=="short" else 4
            out._obj.value=0
            return 0
        with patch.object(reg,"_query",side_effect=reply):
            self.assertIsNone(reg.read_dword(42,"missing"))
            self.assertEqual(reg.read_dword(42,"zero"),0)
            self.assertTrue(reg.has_strings(42,"list"))
            self.assertFalse(reg.has_strings(42,"missing"))
            for name in ("type","short","large"):
                with self.assertRaises(ValueError):
                    reg.read_dword(42,name)

    def test_policy_reads_never_commit_or_open_targets(self):
        with (patch.object(reg.Transaction,"commit") as commit,patch.object(reg.Transaction,"create") as create,
              patch.object(os,"startfile") as start,patch.object(reg.Transaction,"open",side_effect=Local({}).open),
              patch.object(reg,"read_dword",return_value=None),patch.object(reg,"has_strings",return_value=False)):
            self.assertEqual(policy.collect(desktop_account.require_account()),model({}))
            commit.assert_not_called()
            create.assert_not_called()
            start.assert_not_called()

    def test_translation_keys(self):
        for name in ("diagnostic_tools.py","privacy_policy.py","ui/ConfigurationTools.qml","ui/PrivacyPolicyPage.qml"):
            text=(Path(__file__).parent/name).read_text(encoding="utf-8-sig")
            labels=re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"',text)
            self.assertFalse(set(labels)-set(ui_strings.LABELS))


class PolicyView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=self.enterContext(tempfile.TemporaryDirectory())))
        self.errors=[]
        self.enterContext(patch.object(sys,"excepthook",side_effect=lambda kind,exc,tb:self.errors.append(exc)))
        self.addCleanup(self.assertEqual,self.errors,[])
        self.pool=self.enterContext(patch("diagnostic_tools.QThreadPool.globalInstance")).return_value.start
        self.pool.side_effect=lambda job:job.run()
        self.open=self.enterContext(patch("os.startfile"))
        self.copy=self.enterContext(patch("PySide6.QtGui.QGuiApplication.clipboard")).return_value.setText
        self.collect=self.enterContext(patch.object(policy,"collect",return_value=model()))
        self.b=Backend()
        self.tools=self.b.configuration
        self.view=self.tools.privacyPolicy
        self.tools.open("policy")

    def test_search_scope_issues_and_f5_preserve_selection(self):
        self.assertEqual(self.view.info["total"],15)
        self.assertTrue(self.view.info["warning"])
        self.view.filter("office","",True)
        self.assertFalse(self.view.info["warning"])
        self.assertEqual(self.view.info["found"],1)
        self.view.filter("browser","",False)
        self.assertEqual(len(self.view.info["items"]),6)
        self.view.select(2)
        row=self.view.info["row"]
        self.b.refresh()
        self.assertEqual(self.view.info["row"],row)
        self.view.filter("browser","DISABLETELEMETRY",False)
        self.assertEqual(self.view.info["row"]["portal"],"about:policies")
        self.view.filter("windows","missing",True)
        self.assertFalse(self.view.info["row"])
        self.open.assert_not_called()
        self.copy.assert_not_called()

    def test_stale_code_or_invalid_action_is_ignored(self):
        self.view.filter("windows","LetAppsAccessCamera",False)
        self.view.use("Firefox.DisableTelemetry","open")
        self.view.use("Windows.LetAppsAccessCamera","copy")
        self.view.use("Windows.LetAppsAccessCamera","ms-settings:about")
        self.view.use("https://example.test/","open")
        self.open.assert_not_called()
        self.copy.assert_not_called()
        self.view.use("Windows.LetAppsAccessCamera","open")
        self.open.assert_called_once_with("ms-settings:privacy-webcam")

    def test_portal_and_docs_are_fixed_by_identity(self):
        self.view.filter("browser","chrome",False)
        selected=self.view.info["row"]
        selected["portal"]="https://example.test/"
        self.view.use(selected["code"],"copy")
        self.copy.assert_called_once_with("chrome://policy")
        self.view.use(selected["code"],"open")
        self.assertTrue(self.open.call_args.args[0].startswith("https://chromeenterprise.google/policies/#"))
        self.open.side_effect=OSError()
        self.view.use(selected["code"],"open")
        self.assertTrue(self.view.info["warning"])

    def test_late_or_failed_reads_forget_last_policy(self):
        self.collect.side_effect=OSError()
        self.b.refresh()
        self.assertFalse(self.view.info["row"])
        self.assertEqual(self.view.info["found"],0)
        self.assertEqual(self.view.info["message"],policy.UNAVAILABLE)
        self.pool.side_effect=None
        self.b.refresh()
        late=self.pool.call_args.args[0]
        self.tools.open("lookup")
        late.run()
        self.assertFalse(self.view.info["items"])
        self.assertEqual(self.tools.current,"network")

    def test_changed_account_blocks_actions(self):
        code=self.view.info["row"]["code"]
        with patch.object(desktop_account,"require_account",side_effect=PermissionError(desktop_account.BLOCKED)):
            self.view.use(code,"open")
        self.open.assert_not_called()
        self.copy.assert_not_called()
