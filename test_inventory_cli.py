"""The command line must not start a desktop session or mutate observation data."""
from copy import deepcopy
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import inventory_cli as cli
import benchmark_startup as benchmark
from inventory_timeline import observe_inventory
from operations import HiddenListings, InventoryView


def row(key, category="apps", version="1.2"):
    return dict(id=key, name="示例 "+key, category=category, version=version, publisher="Example",
                location=r"C:\Private\Tool", date="未提供", view="Registry64", command="NeverRun.exe",
                size="2 MB", sizeMB=2, readOnly=False)


class CompatibilityTests(unittest.TestCase):
    def test_strict_benchmark_requires_all_evidence_and_ordered_timings(self):
        sample=dict(includesBootloader=True, readOnlyProbe=True,accountVerified=True,elevated=False,
                    machineHost=True,verifiedHost=True,inventoryComplete=True,tlsSupported=True,
                    hostStartedMs=1,pythonStartedMs=2,firstFrameMs=3,inventoryReadyMs=4,qtPlatform="offscreen")
        def check(data):
            benchmark.check_launch(data,tls=False,compatibility=True)
        check(sample)
        for key in sample:
            with self.subTest(key=key),self.assertRaises(ValueError):
                check({k:v for k,v in sample.items() if k!=key})
        for updates in (dict(verifiedHost=1),dict(machineHost=False),dict(inventoryComplete=False),
                        dict(tlsSupported=False),dict(elevated=True),dict(qtPlatform="unsupported"),
                        dict(hostStartedMs=True),dict(firstFrameMs=5),dict(firstFrameMs=float("nan"))):
            with self.assertRaises(ValueError):
                check(dict(sample,**updates))
        benchmark.check_launch(dict(sample,machineHost=False,verifiedHost=False),tls=False,compatibility=False)

    def test_compatibility_cli_checks_help_empty_export_and_failure(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        fake=root/"example.exe"
        def run(args, **options):
            if "--help" in args:
                return subprocess.CompletedProcess(args,0,cli.USAGE.encode("utf-8"))
            self.assertEqual(args[1:5],["--list","--category","apps","--search"])
            self.assertRegex(args[5],r"^[a-f0-9]{32}$")
            self.assertEqual(args[6],"--output")
            Path(args[7]).write_text(json.dumps(response),encoding="utf-8")
            return subprocess.CompletedProcess(args,0,b"")
        response=dict(schema=1,count=0,apps=[])
        with patch("benchmark_startup.subprocess.run",side_effect=run):
            benchmark.check_cli(fake,root,{})
            for response in (dict(schema=1,count=1,apps=["private"]),dict(schema=1,count=False,apps=[]),
                             dict(schema=1,count=0,apps=[],account="private")):
                with self.assertRaises(ValueError):
                    benchmark.check_cli(fake,root,{})
        with patch("benchmark_startup.subprocess.run",return_value=subprocess.CompletedProcess([],3,b"")) as start:
            with self.assertRaises(ValueError):
                benchmark.check_cli(fake,root,{})
            self.assertEqual(start.call_count,1)


class InventoryCommandTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = self.root/"ClearSweep"
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA":str(self.root)}))
        self.logs = self.enterContext(patch("inventory_cli._write_stream"))
        self.desktop = self.enterContext(patch("inventory_cli.invoke"))
        self.store = self.enterContext(patch("inventory_cli.store_inventory"))
        self.store.return_value = dict(apps=[row("Appx","store")],accountVerified=True)
        self.rows = [row("A"),row("B",version="1.10"),row("Driver","components"),
                     row("System","system"),row("Hidden","hidden")]
        self.desktop.side_effect = lambda *a,**kw:dict(apps=deepcopy(self.rows),warnings=[])

    def items(self,*args):
        self.assertEqual(cli.main(["--list",*args]),0)
        value = json.loads(self.logs.call_args.args[0])
        self.assertEqual(value["count"],len(value["apps"]))
        return value["apps"]

    def test_read_only_default_and_path_version_filter(self):
        result = self.items("--search","C:/PRIvate","--sort","version-desc")
        self.assertEqual([r["id"] for r in result],["B","A"])
        self.assertTrue(all("command" not in r and "location" not in r for r in result))
        self.assertEqual(self.desktop.call_args.args,("inventory-readonly",))
        self.store.assert_not_called()
        self.assertFalse(self.data.exists())
        self.assertEqual(self.items("--search","[.*]"),[])

    def test_category_boundaries_hidden_favorites_and_all(self):
        hidden = HiddenListings(self.data/"HiddenListings.json")
        hidden.set(self.rows[0],True)
        view = InventoryView(self.data/"InventoryView.json")
        view.set_favorite(self.rows[1],True)
        for category, ids in (("hidden",{"A","Hidden"}),("favorites",{"B"}),("system",{"System"}),
                              ("components",{"Driver"}),("store",{"Appx"}),("all",{"B","System","Driver","Appx"})):
            actual = self.items("--category",category)
            self.assertEqual({r["id"] for r in actual},ids)
            if category == "hidden":
                self.assertEqual({r["category"] for r in actual},{"hidden"})
        self.assertEqual(self.store.call_count,2)
        self.assertTrue(all(call.kwargs == {"icons":False} for call in self.store.call_args_list))

    def test_known_dates_are_read_without_assuming_a_new_observation(self):
        observe_inventory(dict(apps=[deepcopy(self.rows[0])]),self.data)
        observe_inventory(dict(apps=deepcopy(self.rows[:2])),self.data)
        path = self.data/"InventoryTimeline.json"
        before = path.read_bytes()
        self.assertEqual([r["id"] for r in self.items("--category","recent")],["B"])
        self.rows[1]["publisher"] = "Other"
        self.assertFalse(self.items("--category","recent"))
        self.assertEqual(path.read_bytes(),before)
        self.assertEqual(list(self.data.iterdir()),[path])

    def test_reject_invalid_or_mutating_options_before_read(self):
        for args in ([],["--uninstall","A"],["--list","--uninstall","B"],["--list","--sort","bad"],
                     ["--list","--category","store","--sort","size"],["--list","--category","all","--category","hidden"],
                     ["--list","--search"],["--list","--output","file.ps1"],["--list","--search","   "],
                     ["--list","--list","--help"]):
            self.assertEqual(cli.main(args),2)
        self.assertEqual(cli.main(["--help"]),0)
        self.desktop.assert_not_called()
        self.store.assert_not_called()
        self.assertEqual(list(self.root.iterdir()),[])

    def test_no_file_on_incomplete_inventory_or_account_change(self):
        output = self.root/"test.json"
        args = ["--list","--output",str(output)]
        with patch("inventory_cli.require_account",side_effect=["sid",PermissionError()]):
            self.assertEqual(cli.main(args),3)
        with patch("inventory_cli.require_account",side_effect=["sid","sid",PermissionError()]):
            self.assertEqual(cli.main(args),3)
        self.store.return_value["accountVerified"] = False
        self.assertEqual(cli.main([*args,"--category","all"]),3)
        self.desktop.side_effect = None
        for result in (dict(apps=self.rows,warnings=["failure"]),dict(apps=[]),
                       dict(apps=[row("A"),row("a")],warnings=[]),dict(apps=[dict(row("A"),sizeMB=float("nan"))],warnings=[])):
            self.desktop.return_value = result
            self.assertEqual(cli.main(args),3)
            self.assertFalse(output.exists())
        self.assertEqual(list(self.root.iterdir()),[])

    def test_file_formats_unicode_formula_escaping_and_no_overwrite(self):
        self.rows[0]["name"] = " =示例<script>"
        for fmt in ("json","csv","html"):
            path = self.root/("清单 1."+fmt)
            args = ["--list","--output",str(path)]
            self.assertEqual(cli.main(args),0)
            data = path.read_bytes()
            self.assertEqual(cli.main(args),4)
            self.assertEqual(path.read_bytes(),data)
            if fmt == "json":
                self.assertEqual(json.loads(data)["count"],2)
            if fmt == "csv":
                rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
                self.assertEqual(rows[0]["应用"],"' =示例<script>")
                self.assertEqual(rows[0]["卸载命令"],"NeverRun.exe")
            if fmt == "html":
                self.assertNotIn(b"NeverRun.exe",data)
                self.assertNotIn(b"Private",data)
                self.assertIn(b"&lt;script&gt;",data)

    def test_race_at_rename_does_not_replace_or_leave_temp_file(self):
        destination = self.root/"occupied.json"
        def publish(target):
            destination.write_bytes(b"keep")
            raise FileExistsError()
        with patch.object(Path,"rename",side_effect=publish):
            self.assertEqual(cli.main(["--list","--output",str(destination)]),4)
        self.assertEqual(destination.read_bytes(),b"keep")
        self.assertEqual(list(self.root.iterdir()),[destination])

    def test_generated_commands_and_new_local_destinations_only(self):
        for category, scope in enumerate(cli.CATEGORIES):
            for fmt, ext in enumerate(["json","csv","html"]):
                cmd = cli.powershell_example(category,4,fmt)
                self.assertIn(f"--list --category {scope} --sort version-desc",cmd)
                self.assertIn(f"ClearSweep-{scope}.{ext}",cmd)
                self.assertNotIn("uninstall",cmd)
        self.assertEqual(cli.powershell_example(-1,0,0),"")
        for path in [r"\\server\share\apps.json",r"\\?\C:\x.json",r"C:apps.csv",
                     str(self.root/"NUL.csv"),str(self.root/"missing"/"apps.json"),str(self.root/"x:stream.json")]:
            self.assertEqual(cli.main(["--list","--output",path]),4)
        self.desktop.assert_not_called()

    def test_entry_point_uses_stdout_without_loading_qml_or_writing_preferences(self):
        root = Path(__file__).parent
        run = subprocess.run([sys.executable,str(root/"qt_app.py"),"--list","--help"],
            capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(run.returncode,0)
        self.assertEqual(run.stdout,cli.USAGE.encode("ascii"))
        self.assertFalse(self.data.exists())

    def test_inventory_entry_does_not_import_qt_or_touch_observation_metadata(self):
        source = """
import runpy, sys
from unittest.mock import patch
sys.argv = ["qt_app.py", "--list", "--category", "all"]
with patch("inventory_cli.invoke", return_value={"apps":[],"warnings":[]}), \
     patch("inventory_cli.require_account", return_value="verified"), \
     patch("inventory_cli.store_inventory",return_value={"apps":[],"accountVerified":True}):
    try:
        runpy.run_module("qt_app",run_name="__main__")
    except SystemExit as e:
        assert e.code == 0
    else:
        raise AssertionError("Desktop startup reached")
assert not any(name.startswith("PySide6") for name in sys.modules)
"""
        run = subprocess.run([sys.executable, "-c", source], cwd=Path(__file__).parent,
            capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertEqual(json.loads(run.stdout)["apps"],[])
        self.assertFalse(self.data.exists())


if __name__ == "__main__":
    unittest.main()
