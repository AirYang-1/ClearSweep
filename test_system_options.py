"""Only fixed-scope observations. The system settings actions are replaced by mocks."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
import bridge_client
from qt_app import Backend
import system_options as options
import system_review as system

GIB=2**30


def file(name,state="ready",size=GIB):
    return dict(name=name,state=state,length=size if state in ("ready","logical") else None,
                allocated=size if state=="ready" else None)


def sample(**changes):
    data=dict(drive="C:",total=256*GIB,free=86*GIB,s4=True,fileType="full",fast="on",fastPolicy="missing",
              animation="on",drag="on",cloudPolicy="missing",recordingPolicy="off",longPaths="on",search="running",
              files=[file(name,size=(8-i*3)*GIB) for i,name in enumerate(options.FILES)])
    data.update(changes)
    return data


def response(v,request="a"*32,account="sid"):
    return dict(action=options.ACTION,request=request,account=account,value=v)


def snapshot(build=22631,**changes):
    return options._options(sample(**changes),build)


def find(key,build=22631,**changes):
    return next(r for r in snapshot(build,**changes).rows if r["id"]==key)


class NativeOptions(unittest.TestCase):
    def test_strict_envelope_and_scope(self):
        data=response(sample())
        shape=dict(request="a"*32,desktopSid="sid")
        self.assertTrue(options.valid_report(data,shape))
        for change in (dict(account="different"),dict(request=None),dict(request="0"*32),
                       dict(action="other"),dict(value=None),dict(extra=True)):
            self.assertFalse(options.valid_report(dict(data,**change),shape))
        for change in (dict(drive="c:"),dict(drive="C:/"),dict(drive="D:\\Windows"),dict(s4=1),
                       dict(fileType="large"),dict(animation="missing"),dict(search="normal"),dict(another=False),
                       dict(free=True),dict(free=-1),dict(total=2**63),dict(total=0),dict(total=1),
                       dict(free=None),dict(files={}),dict(cloudPolicy=True),dict(fastPolicy=1),dict(recordingPolicy="user")):
            self.assertFalse(options.valid_report(response(sample(**change)),shape),change)
        self.assertTrue(options.valid_report(response(sample(free=None,total=None,s4=None)),shape))

    def test_files_cannot_be_substituted_or_counted_twice(self):
        files=sample()["files"]
        for bad in ([],files[::-1],[files[0]]*3,files*2):
            self.assertFalse(options.valid_report(response(sample(files=bad)),dict(request="a"*32,desktopSid="sid")))
        for first in (dict(name="../outside"),dict(state="denied"),dict(length=-1),dict(allocated=True),dict(link=True)):
            rows=[dict(files[0],**first),*files[1:]]
            self.assertFalse(options.valid_report(response(sample(files=rows)),dict(request="a"*32,desktopSid="sid")))

    def test_bridge_has_bounded_timeout_and_no_parameters(self):
        request="a"*32
        def result(value):
            return subprocess.CompletedProcess([],0,json.dumps(dict(ok=True,data=value)),"")
        with patch("bridge_client.require_account",return_value="sid") as account, \
                patch("bridge_client.subprocess.run",return_value=result(response(sample()))) as run:
            for extra in ({},dict(request="0"*32),dict(request=request,root="C:"),dict(request=request,actionName="set")):
                with self.assertRaises(RuntimeError):
                    bridge_client.invoke(options.ACTION,**extra)
            run.assert_not_called()
            self.assertEqual(bridge_client.invoke(options.ACTION,request=request),response(sample()))
            self.assertEqual(run.call_args.kwargs["timeout"],12)
            run.return_value=result(response(sample(),request="b"*32))
            with self.assertRaises(bridge_client.UnverifiedResult):
                bridge_client.invoke(options.ACTION,request=request)
            run.return_value=result(response(sample()))
            account.side_effect=["sid",PermissionError()]
            with self.assertRaises(PermissionError):
                bridge_client.invoke(options.ACTION,request=request)

    def test_collector_rejects_a_swapped_response(self):
        with patch("bridge_client.invoke",return_value=response(sample(),account="wrong")):
            with self.assertRaises(ValueError):
                options.collect("sid")


class Interpretation(unittest.TestCase):
    def test_all_observations_are_unique_and_references_resolve(self):
        snap=snapshot()
        self.assertFalse(snap.partial)
        identities={r["id"] for r in snap.rows}
        self.assertEqual(len(identities),11)
        self.assertEqual(len(identities),len(snap.rows))
        for r in snap.rows:
            self.assertFalse(r["copy"])
            self.assertTrue(r["localizeTitle"])
            for link in r["links"]:
                self.assertIn(link["target"],identities)
            self.assertTrue(options.tools(r))
            self.assertNotIn("canClean",r)

    def test_missing_busy_and_unknown_are_distinct(self):
        for state in ("busy","missing","denied","unavailable","blocked","logical"):
            data=sample()
            data["files"][1]=file("pagefile.sys",state)
            snap=options._options(data,22621)
            page=next(r for r in snap.rows if r["id"]=="page")
            self.assertEqual(snap.partial,state!="missing")
            self.assertEqual(page["fields"][2][1],"—")
            self.assertEqual(page["fields"][1][1],"1.0 GiB" if state=="logical" else "—")
            self.assertEqual("limited" in page["categories"],snap.partial)

    def test_power_file_and_support_are_independent_observations(self):
        self.assertEqual(find("hibernate")["tag"],"完整休眠文件")
        small=find("hibernate",fileType="reduced",s4=False)
        self.assertEqual(small["tag"],"精简休眠文件")
        self.assertIn("仅用于快速启动",small["reason"])
        self.assertEqual(small["fields"][1][1],"未报告支持")
        self.assertEqual(find("hibernate",s4=None)["fields"][1][1],"未知")
        self.assertEqual(find("hibernate",fileType="none")["tag"],"来源不一致")
        missing=[file(options.FILES[0],"missing"),*sample()["files"][1:]]
        self.assertEqual(find("hibernate",files=missing)["tag"],"来源不一致")
        self.assertEqual(find("hibernate",files=missing,fileType="none")["tag"],"未配置休眠文件")
        self.assertIn("limited",find("fast",files=missing,fileType="none",fast="on")["categories"])

    def test_policy_disabled_does_not_override_local_fast_startup(self):
        self.assertEqual(find("fast",fastPolicy="off")["tag"],"配置为开启")
        self.assertEqual(find("fast",fastPolicy="on",fast="off")["tag"],"策略要求快速启动")
        self.assertEqual(find("fast",fastPolicy="unknown",fast="on")["tag"],"需核对")
        self.assertEqual(find("fast",fast="missing")["tag"],"未找到指定值")

    def test_game_policy_not_enforced_on_windows_11(self):
        self.assertEqual(find("games",19045)["tag"],"策略限制")
        self.assertEqual(find("games",22000)["tag"],"仅核对记录")
        self.assertEqual(find("cloud",cloudPolicy="on")["tag"],"策略限制")
        self.assertEqual(find("cloud",cloudPolicy="off")["tag"],"未设此限制")
        self.assertEqual(find("path",longPaths="unknown")["tag"],"未知")
        self.assertIn("limited",find("search",search="unknown")["categories"])

    def test_fixed_destinations_never_accept_a_user_command(self):
        with patch("windows_tools._system_directory",return_value=Path("C:/Windows/System32")), \
                patch("os.startfile") as launch,patch("subprocess.Popen") as proc:
            with self.assertRaises(KeyError):
                options.open_settings("bad")
            launch.assert_not_called()
            proc.assert_not_called()
            options.open_settings("power-panel")
            self.assertEqual(proc.call_args.args[0],[r"C:\Windows\System32\control.exe","/name","Microsoft.PowerOptions"])
            options.open_settings("performance")
            launch.assert_called_once_with(r"C:\Windows\System32\SystemPropertiesPerformance.exe")
            for build,expected in ((19045,"ms-settings:easeofaccess-display"),(22000,"ms-settings:easeofaccess-visualeffects")):
                with patch("sys.getwindowsversion",return_value=SimpleNamespace(build=build)):
                    key=options.tools(find("animation"))[0][0]
                    options.open_settings(key)
                    self.assertEqual(launch.call_args.args[0],expected)


class OptionsFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        root=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=root))
        self.b=Backend()
        self.v=self.b.systemReview
        self.jobs=self.enterContext(patch("qt_app.QThreadPool.globalInstance")).return_value.start
        self.enterContext(patch("system_options.collect",return_value=snapshot()))
        self.b.openSystemReview("options")
        self.jobs.assert_not_called()
        self.assertFalse(self.v.ready or self.v.canCompare or self.v.canExpand)
        self.b.refresh()
        self.job=self.jobs.call_args.args[0]
        self.assertEqual(self.job.action,system.READ)
        self.job.run()
        self.assertFalse(self.b.busy or self.v.hasWarning)
        self.assertEqual(len(self.v.rows),11)

    def test_links_filters_search_and_localization(self):
        for key,count in (("power",2),("disk",4),("effects",2),("integrations",4),("limited",0)):
            self.v.filter(key)
            self.assertEqual(len(self.v.rows),count)
        self.v.filter("power")
        self.v.search("hiberfil.sys")
        self.assertEqual(self.v.selected["id"],"hibernate")
        self.v.jump("fake")
        self.assertEqual(self.v.selected["id"],"hibernate")
        self.v.jump("fast")
        self.assertEqual(self.v.selected["id"],"fast")
        self.assertEqual(self.v.category,"all")
        self.assertEqual(self.v.query,"")
        self.b.ui_text=lambda text:"power state file" if text=="休眠文件" else text
        self.v.search("POWER STATE")
        self.assertEqual(self.v.selected["id"],"hibernate")
        self.assertFalse(self.v.selected["canCopy"])
        self.assertFalse(self.v.copyIdentifier())

    def test_actions_require_the_right_card(self):
        with patch("system_options.open_settings") as open_setting,patch("windows_tools.launch") as tool:
            self.v.openTool("power-panel")
            self.v.openTool("apps")
            self.v.openTool("performance")
            open_setting.assert_not_called()
            tool.assert_not_called()
            self.v.select("fast")
            self.v.openTool("power-panel")
            open_setting.assert_called_once_with("power-panel")
            self.v.select("search")
            self.v.openTool("index")
            tool.assert_called_once()
            self.v.requestExtra()
            self.v.compare()
            self.assertIsNone(self.b._pending)

    def test_wrong_topic_or_old_result_never_replaces_current_data(self):
        self.b.refresh()
        new=self.jobs.call_args.args[0]
        self.job.signals.done.emit(system.READ,None,"late")
        self.assertTrue(self.b.busy)
        new.signals.done.emit(system.READ,system.Result("updates",self.b._session.process,new.payload["request"],snapshot()),"")
        self.assertFalse(self.v.ready or self.v.rows)
        self.assertTrue(self.v.hasWarning)
        self.v.choose("components")
        self.assertFalse(self.v.selected or self.v.rows or self.v.hasWarning)

    def test_interrupted_result_after_navigation_does_not_repopulate(self):
        self.b.refresh()
        job=self.jobs.call_args.args[0]
        self.b.navigate(0)
        job.run()
        self.assertFalse(self.v.rows or self.v.selected or self.v.ready or self.b.busy)

    def test_ui_labels_are_translated_for_both_preview_languages(self):
        import ui_strings
        keys=set()
        for build in (19045,22631):
            for data in ({},{"fileType":"reduced","s4":False},{"fileType":"unknown","fastPolicy":"unknown"},
                         {"fileType":"none"},{"fileType":"none","files":[file(k,"missing") for k in options.FILES]}):
                for r in snapshot(build,**data).rows:
                    keys.update((r["title"],r["reason"],r["tag"]))
                    keys.update(name for name,_,_ in r["fields"])
                    keys.update(label for _,label,tr in r["fields"] if tr)
                    keys.update(label for _,label,_ in options.tools(r))
        keys.update(title for _,title in options.FILTERS)
        keys.update([options.ABOUT,options.CURRENT,options.TITLE,options.PARTIAL,options.PLACEHOLDER])
        self.assertFalse(keys-set(ui_strings.LABELS),keys-set(ui_strings.LABELS))
