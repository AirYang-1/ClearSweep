"""Session exchange uses synthetic observations and disposable folders only."""
import copy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
import desktop_account
from operations import OperationJournal
from qt_app import Backend
import tracking_engine as engine
import tracking_logs as logs


def sample(n=1):
    root = r"C:\Example"
    moment = f"2026-10-{n:02d}T15:00:00+08:00"
    start = dict(start=moment,end=moment,rootState="present",rootId="c"*64,files=0,registrations=0,gaps={})
    finish = dict(start,files=2,registrations=1)
    normal = dict(kind="file",size=10,modified=101,identity="2"*64,shared=False)
    app = dict(source=r"HKEY_CURRENT_USER\Software\Example",name="示例软件",version="1",publisher="Studio",
               location=root,view="Registry64",revision="123",shared=True,restricted=False)
    def row(path,value):
        return dict(kind=value.get("kind","registration"),path=path,change="added",before=None,after=value,shared=False)
    return dict(format=engine.FORMAT,id=f"{n:032x}",directory=root,package=f"Example {n}.exe",
                started=start,finished=finish,launch="requested",concurrent=2,omitted=0,counts=dict(added=3),
                changes=[row(app["source"],app),row("data.txt",normal),row("common.bin",dict(normal,size=n))])


class LogTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory(dir=Path(__file__).resolve().parent/"fixtures")
        self.addCleanup(root.cleanup)
        self.folder = Path(root.name)
        self.home = self.folder/"ClearSweep"
        self.sid = desktop_account.require_account()
        self.stop = Event()
        self.name = "ClearSweep-Tracking-20261001-100000-abcdef01.json"

    def save(self,n=1):
        return engine.save_report(self.home,self.sid,sample(n))

    def test_single_json_roundtrip_pair_and_import_never_writes_catalog(self):
        target = self.save()
        rows = logs.catalog(self.home,self.stop)["rows"]
        self.assertEqual(logs.resolve(self.home,rows,self.stop),[sample()])
        file = logs.export(self.folder,self.home,self.sid,self.name,[sample(),sample(2)])
        items = logs.preview(file)
        self.assertEqual([item["session"] for item in items],[sample(),sample(2)])
        self.assertTrue(all(item["imported"] for item in items))
        self.assertEqual([item["original"] for item in items],[sample(n)["id"]+".json" for n in (1,2)])
        with self.assertRaises(ValueError):
            logs.read(file,local=True)
        self.assertEqual(list(target.parent.iterdir()),[target])
        self.assertEqual(logs.read(target)[0],[sample()])
        self.assertEqual(logs.resolve(self.home,items,self.stop),[sample(),sample(2)])
        self.assertEqual(logs.read(file)[0][1]["changes"][2]["after"]["size"],2)

    def test_conflict_groups_retain_both_versions_and_colliding_ids(self):
        a,b = sample(),sample(2)
        b["id"] = a["id"]
        view = logs.combine([a,b],self.stop)
        self.assertEqual((view["collisions"],view["conflicts"],len(view["groups"])),(1,1,3))
        self.assertEqual([v[1]["after"]["size"] for v in view["groups"][0]["entries"]],[1,2])
        self.assertEqual(sum(len(g["entries"]) for g in view["groups"]),6)
        b["changes"][0]["after"]["view"]="Registry32"
        b["directory"]=r"C:\Other"
        self.assertEqual(len(logs.combine([a,b],self.stop)["groups"]),6)

    def test_rejects_duplicate_keys_invalid_types_version_and_nonlocal_names(self):
        raw = logs._canonical(sample())
        bad = [b'{"x":1,"x":1}',b'[',b'[]',b'null',b'['*1300+b']'*1300,
               raw.replace(b'"omitted":0',b'"omitted":0,"omitted":0'),
               raw.replace(b'"added":3',b'"added":true'),raw.replace(b'"size":10',b'"size":NaN'),
               raw.replace(b'data.txt',b'../parent.txt'),raw.replace(b'data.txt',b'a:b'),
               raw.replace(b'data.txt',b'\\\\\\\\server\\\\test.json'),raw.replace(b'data.txt',b'\\ud800'),
               raw.replace(b'Example 1.exe',b'Example.sh'),raw.replace(b'InstallSession/1',b'InstallSession/2')]
        for data in bad:
            with self.subTest(value=data[:40]), self.assertRaises(ValueError):
                logs.decode(data)
        self.assertEqual(logs.decode(b'\xef\xbb\xbf'+raw),[sample()])

    def test_rejects_command_injection_unknown_fields_and_inconsistent_counts(self):
        for name,value in (("command","anything"),("launch","run"),("changes",[]),("omitted",1),
                           ("concurrent",True),("id","../home"),("started",{}),("package",r"C:\not.exe")):
            with self.subTest(key=name), self.assertRaises(ValueError):
                logs.decode(logs._canonical(dict(sample(),**{name:value})))
        for index,key,value in ((1,"size",True),(1,"identity","bad"),(2,"modified","0"),
                                (0,"command","anything"),(0,"view","Registry16")):
            report = sample()
            report["changes"][index]["after"][key] = value
            with self.assertRaises(ValueError):
                logs.decode(logs._canonical(report))

    def test_mixed_or_excessive_import_rejects_the_entire_file(self):
        for entries in ([],[sample(),{}],[sample()]*9):
            with self.assertRaises(ValueError):
                logs.decode(logs._canonical(dict(format=logs.BUNDLE,sessions=entries)))
        with patch.object(logs,"MAX_BUNDLE",5),self.assertRaises(ValueError):
            logs.decode(logs._canonical(sample()))

    def test_catalog_skips_corrupt_wrong_id_and_hard_links(self):
        good = self.save()
        other = self.save(2)
        other.write_text("invalid")
        wrong = self.save(3)
        wrong.write_bytes(good.read_bytes())
        hard = self.save(4)
        os.link(hard,self.folder/"alias.json")
        catalog = logs.catalog(self.home,self.stop)
        self.assertEqual(catalog["skipped"],3)
        self.assertEqual(len(catalog["rows"]),1)
        with self.assertRaises(ValueError):
            logs.preview(hard)

    def test_catalog_limit_cancellation_and_changed_evidence(self):
        target = self.save()
        record = logs.catalog(self.home,self.stop)["rows"]
        target.write_bytes(logs._canonical(dict(sample(),package="changed.exe")))
        with self.assertRaisesRegex(ValueError,logs.STALE):
            logs.resolve(self.home,record,self.stop)
        with patch.object(logs,"MAX_SCAN",1):
            self.assertTrue(logs.catalog(self.home,self.stop)["limited"])
        self.stop.set()
        with self.assertRaises(InterruptedError):
            logs.catalog(self.home,self.stop)
        with self.assertRaises(InterruptedError):
            logs.combine([sample()],self.stop)

    def test_export_cannot_replace_or_target_data_directory(self):
        self.save()
        target = self.folder/self.name
        target.write_bytes(b"old")
        with self.assertRaises(FileExistsError):
            logs.export(self.folder,self.home,self.sid,self.name,[sample()])
        self.assertEqual(target.read_bytes(),b"old")
        for parent,filename in ((self.home,self.name),(self.home/"InstallTracking",self.name),
                                (self.folder,"../bad.json"),(self.folder,"bad.exe")):
            with self.assertRaises(ValueError):
                logs.export(parent,self.home,self.sid,filename,[sample()])
        with self.assertRaises(PermissionError):
            logs.export(self.folder,self.home,"another",self.name,[sample()])

    def test_registry_only_and_file_to_folder_replacement(self):
        report = sample()
        row = report["changes"][1]
        row["before"] = dict(kind="folder",identity="0"*64,shared=False,size=0,modified=0)
        row["change"] = "changed"
        report["started"]["files"] = 1
        report["counts"] = dict(added=2,changed=1)
        self.assertEqual(logs.decode(logs._canonical(report))[0],report)
        reg = copy.deepcopy(sample())
        reg["directory"],reg["package"] = "",""
        reg["changes"] = reg["changes"][:1]
        reg["counts"] = dict(added=1)
        reg["launch"]="manual"
        for k in ("started","finished"):
            reg[k].update(rootId="",rootState="off",files=0)
        self.assertEqual(logs.decode(logs._canonical(reg)),[reg])


class LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        root = TemporaryDirectory(dir=Path(__file__).resolve().parent/"fixtures")
        self.addCleanup(root.cleanup)
        self.folder = Path(root.name)
        self.home = self.folder/"ClearSweep"
        self.owner = Backend()
        self.owner._journal = OperationJournal(self.home/"Operations")
        self.owner.navigate(8)
        self.lib = self.owner.trackingLogs
        self.sid = self.owner._session.process
        self.local = engine.save_report(self.home,self.sid,sample())
        mock = patch("tracking_browser.QThreadPool.globalInstance")
        self.pool = mock.start().return_value
        self.addCleanup(mock.stop)

    def work(self,op):
        job = self.pool.start.call_args.args[0]
        self.assertEqual(job.op,op)
        job.run()
        self.assertFalse(self.lib.busy)
        return job

    def test_stale_search_and_late_confirmation_have_no_effect(self):
        self.lib.show()
        old = self.lib._job
        self.owner.navigate(0)
        self.assertTrue(old.stop.is_set())
        self.owner.navigate(8)
        self.lib.show()
        old.signals.done.emit(None,"old")
        self.assertTrue(self.lib.busy)
        self.work("index")
        self.assertFalse(self.lib.error)
        self.lib.inspect(self.lib.model["rows"][0]["key"])
        self.work("view")
        self.lib.chooseExport()
        self.owner.picker.browse(str(self.folder))
        self.owner.picker.accept("")
        self.assertEqual(self.owner._pending[0],"tracking-export")
        self.owner.navigate(0)
        self.owner.accept()
        self.assertFalse(self.lib.visible)
        self.assertFalse(self.lib.busy)
        self.assertFalse(list(self.folder.glob("*.json")))

    def test_view_keeps_the_reviewed_copy_and_navigation_discards_imports(self):
        external = self.folder/"incoming.json"
        external.write_bytes(logs._canonical(sample(2)))
        self.lib.show()
        self.work("index")
        self.lib.chooseImport()
        self.owner.picker.accept(str(external))
        self.work("import")
        external.write_bytes(logs._canonical(sample(3)))
        self.lib.inspect("")
        self.work("view")
        self.assertEqual(self.lib._view["reports"],[sample(2)])
        self.lib.chooseExport()
        self.owner.picker.browse(str(self.folder))
        self.owner.picker.accept("")
        self.owner.accept()
        self.assertFalse(self.owner.requestClose())
        self.work("export")
        exported, = self.folder.glob("ClearSweep-Tracking-*.json")
        self.assertEqual(logs.read(exported)[0],[sample(2)])
        self.assertEqual(logs.preview(exported)[0]["original"],external.name)
        self.lib.back()
        self.owner.navigate(0)
        self.assertFalse(self.lib.model["hasImports"])
        self.assertFalse(self.lib._view)
        self.assertEqual(self.local.read_bytes(),json.dumps(sample(),separators=(",",":"),ensure_ascii=False).encode())

    def test_search_paging_and_wrong_account(self):
        self.lib.show()
        self.work("index")
        self.lib._rows = [dict(self.lib._rows[0],key=str(i),search=f"role {i}") for i in range(127)]
        self.lib.filter("",False,3)
        self.assertEqual(len(self.lib.model["rows"]),7)
        self.lib.filter("Role 126",False,1)
        self.assertEqual(self.lib.model["total"],1)
        self.lib.inspect("126")
        with patch("desktop_account.require_account",side_effect=PermissionError("wrong account")):
            self.work("view")
        self.assertFalse(self.lib.model["view"])
        self.assertIn("wrong account",self.lib.error)


if __name__=="__main__":
    unittest.main()
