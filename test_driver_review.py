"""Synthetic driver stores. Nothing is staged, installed, removed or exported from Windows."""
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

from qt_app import Backend
import activity_engine
import driver_backups as backups
import driver_packages as packages
import driver_review as review

INF=r"""
[Version]
Signature="$Windows NT$"
Provider=%Mfr%
Class=Media
ClassGuid={7e113c08-f089-408e-93ef-4d86542f84ca}
DriverVer=02/10/2025,1.0.2.3
CatalogFile=media.cat
[Manufacturer]
%Mfr%=Models,NTamd64.10.0
[Models.NTamd64.10.0]
%device%=install,Demo\Brand_01
%other%=install,Demo\Brand_02
[Strings]
Mfr="Sample Audio"
"""
ORIGINAL="demo.inf"
CATALOG="media.cat"


def driver(n,devices=0):
    return dict(inf=f"oem{n}.inf",deviceCount=devices,provider="Sample Audio",type="Media",
                version="1.0.2.3",referenced=devices>0)


def meta(data=INF,original=ORIGINAL):
    return dict(packages.metadata(data.encode("utf-16"),original),original=original,stamp="a"*64,
                path="C:\\Windows\\System32\\DriverStore\\FileRepository\\demo_amd64\\"+original)


def rows():
    records=[driver(1),driver(2,3),driver(3,1),driver(4,-1),driver(5)]
    with patch("driver_packages.describe",side_effect=[meta(),meta(INF.replace("1.0.2.3","2.0.0.0")),
               meta(original="video.inf"),OSError(),meta(original="tablet.inf")]):
        return packages.classify(records)["items"]


def result(path):
    return dict(equal=True,matched=4,total=4,missing=0,different=0,extra=0,examples=[],path=str(path))


class VersionEvidence(unittest.TestCase):
    def test_only_unlinked_older_exact_models_receive_a_hint(self):
        items=rows()
        self.assertEqual([r["olderThan"] for r in items],["oem2.inf","","","",""])
        self.assertEqual(items[1]["deviceCount"],3)
        self.assertIn("shared",review.groups(items[1]))
        self.assertNotIn("unmatched",review.groups(items[3]))
        self.assertIn("unknown",review.groups(items[3]))
        self.assertFalse(items[3]["canExport"])
        self.assertTrue(all(not r["canRemove"] and not r["canReview"] for r in items))

    def test_date_version_provider_device_class_and_model_sets_all_matter(self):
        base=meta()
        newer=INF.replace("1.0.2.3","2.0.0.0")
        for data in (INF,newer.replace("2025","2024"),newer.replace("Brand_01","Brand_02"),
                     newer.replace("amd64","arm64"),newer.replace("Sample Audio","Other Audio"),
                     newer.replace("7e113c08","8e113c08"),newer.replace("Brand_01","%MODEL%"),
                     newer.replace("Models,NTamd64","Incorrect,NTamd64"),newer.replace("2025","20250"),
                     newer.replace("2.0.0.0","65535.0.0.0"),newer.replace("Provider","NoProvider")):
            with patch("driver_packages.describe",side_effect=[base,meta(data)]):
                self.assertFalse(packages.classify([driver(1),driver(2,1)])["items"][0]["olderThan"],data)
        for n,m in ((1,2),(-1,1),(0,0),(0,-1)):
            with patch("driver_packages.describe",side_effect=[base,meta(newer)]):
                self.assertFalse(packages.classify([driver(1,n),driver(2,m)])["items"][0]["olderThan"])

    def test_emits_no_hardware_identifiers_and_normalizes_strings(self):
        items=rows()
        self.assertNotIn("Brand_01",repr(items))
        self.assertNotIn("DeviceID",repr(items))
        self.assertIn("Sample Audio",items[0]["name"])
        self.assertIn("2025-02-10",items[0]["target"])
        self.assertIn("demo.inf",items[0]["target"])
        self.assertNotIn("DeviceID=","".join(packages.INVENTORY.split()))
        self.assertNotIn("Get-WindowsDriver",packages.INVENTORY)

    def test_malformed_provider_data_never_resolves_unknown_package_names(self):
        with patch("driver_packages.describe",return_value={}) as describe:
            bad=[{"inf":v} for v in ("/add-driver","oemA.inf","oem21.inf/../","Oem2.inf\n","x.inf",1,"")]
            self.assertFalse(packages.classify(bad)["items"])
            describe.assert_not_called()
            with self.assertRaises(ValueError):
                packages.classify([driver(1),driver(1)])
            with self.assertRaises(ValueError):
                packages.classify([driver(1)]*8193)
        with patch("driver_packages._system") as directory:
            with self.assertRaises(ValueError):
                packages.resolve("../oem5.inf")
            directory.assert_not_called()

    def test_malformed_inventory_and_failed_pnputil_are_not_empty_inventories(self):
        with patch("subprocess.run") as proc:
            for stdout,code in (("",0),("[]",1),("invalid",0)):
                proc.return_value=subprocess.CompletedProcess([],code,stdout,"private")
                with self.assertRaises(RuntimeError) as failure:
                    packages.inventory()
                self.assertNotIn("private",str(failure.exception))

    def test_stop_preserves_only_observed_rows(self):
        stop=Event()
        with patch("driver_packages.describe",return_value=meta()):
            data=packages.classify([driver(1),driver(2)],stop,lambda stage,count:stop.set())
        self.assertEqual(len(data["items"]),1)
        self.assertTrue(data["scan"]["cancelled"])
        with patch("subprocess.Popen") as start:
            self.assertFalse(packages.inventory(stop)["items"])
            start.assert_not_called()


class BackupFiles(unittest.TestCase):
    def setUp(self):
        self.temp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source=self.temp/"demo.inf_amd64_0011"
        self.output=self.temp/"checked"
        self.backup=self.output/self.source.name
        self.inf=self.source/ORIGINAL
        for root in (self.source,self.backup):
            self.create(root)
        self.digest=backups.read_inf(self.inf)[1]
        self.ticket=backups.Ticket(backups.VERIFY,"oem1.inf",ORIGINAL,self.digest,str(self.output),"sid",1,(3,4,5))

    @staticmethod
    def create(folder):
        (folder/"nested").mkdir(parents=True,exist_ok=True)
        (folder/ORIGINAL).write_bytes(INF.encode("utf-16"))
        (folder/CATALOG).write_bytes(b"catalog metadata")
        (folder/"sample.sys").write_bytes(b"sample")
        (folder/"nested"/"audio.bin").write_bytes(b"audio")

    def compare(self,path=None,**options):
        return backups.compare(self.inf,self.digest,path or self.output,**options)

    def test_identical_direct_or_parent_folder(self):
        for directory in self.output,self.backup:
            report=self.compare(directory)
            self.assertEqual(report,result(self.backup))
            self.assertTrue(review._legitimate(report))

    def test_missing_added_and_same_size_modified_files_are_distinct(self):
        (self.backup/CATALOG).unlink()
        (self.backup/"sample.sys").write_bytes(b"change")
        extra=self.backup/"extra.txt"
        extra.write_bytes(b"private")
        (self.backup/"unrelated").mkdir()
        with patch("driver_backups._digest",wraps=backups._digest) as digest:
            report=self.compare()
        self.assertNotIn(extra,[entry.args[0][0] for entry in digest.call_args_list])
        self.assertEqual((report["missing"],report["different"],report["extra"]),(1,1,2))
        self.assertFalse(report["equal"])
        self.assertEqual(set(report["examples"]),{CATALOG,"sample.sys"})

    def test_wrong_directory_no_inf_no_catalog_and_source_as_backup(self):
        with self.assertRaisesRegex(ValueError,backups.BLOCKED):
            self.compare(self.source)
        with self.assertRaisesRegex(ValueError,backups.NOT_FOUND):
            self.compare(self.backup/"nested")
        (self.source/CATALOG).write_bytes(b"")
        with self.assertRaisesRegex(ValueError,backups.NO_CATALOG):
            self.compare()

    def test_exclusion_blocks_corresponding_file_or_folder(self):
        for path in (self.output,self.backup,self.backup/ORIGINAL,self.backup/"nested",self.backup/"sample.sys"):
            with self.assertRaisesRegex(ValueError,activity_engine.BLOCKED):
                self.compare(excluded={os.path.normcase(str(path))})

    def test_file_changed_while_processing_disallows_positive_result(self):
        target=self.backup/"sample.sys"
        def change(stage,count):
            if count==1:
                target.write_bytes(b"sample edited")
        with self.assertRaisesRegex(ValueError,backups.CHANGED):
            self.compare(progress=change)

    def test_cancelled_or_time_limited_hash_is_never_accepted(self):
        stop=Event()
        with self.assertRaisesRegex(ValueError,backups.STOPPED):
            self.compare(stop=stop,progress=lambda stage,count:stop.set())
        with patch("driver_backups.monotonic",side_effect=[1,122]):
            with self.assertRaisesRegex(ValueError,backups.LIMIT[:5]):
                self.compare()

    def test_entry_size_and_depth_limits_are_enforced(self):
        for key,value in (("MAX_ENTRIES",2),("MAX_SIZE",3),("MAX_DEPTH",1)):
            with patch.object(backups,key,value):
                with self.assertRaisesRegex(ValueError,backups.LIMIT[:5]):
                    self.compare()

    def test_backup_must_not_link_to_original(self):
        target=self.backup/"sample.sys"
        target.unlink()
        os.link(self.source/"sample.sys",target)
        with self.assertRaisesRegex(ValueError,backups.BLOCKED):
            self.compare()

    def test_guarded_file_open_rejects_directory_in_place_of_file(self):
        with self.assertRaises((OSError,ValueError)):
            backups.read_inf(self.source)
        (self.backup/ORIGINAL).unlink()
        (self.backup/ORIGINAL).mkdir()
        with self.assertRaisesRegex(ValueError,backups.BLOCKED):
            self.compare()

    def safe_scope(self):
        scope=activity_engine.Scope(str(self.output),self.ticket.folder_id,(),frozenset())
        self.enterContext(patch("desktop_account.require_account",return_value="sid"))
        self.enterContext(patch("driver_packages.resolve",return_value=self.inf))
        self.enterContext(patch("activity_engine.scope_of",return_value=scope))
        self.enterContext(patch("activity_engine.verify"))
        return self.enterContext(patch("subprocess.run"))

    def test_account_or_parent_identity_changed_or_wrong_inf_does_not_launch(self):
        proc=self.safe_scope()
        export=replace(self.ticket,action=backups.EXPORT,destination="ClearSweep-oem1-123456789abc")
        for wrong in (dict(inf="../pkg"),dict(sid="other"),dict(folder_id=(9,9,9)),dict(original="else.inf"),
                      dict(digest="0"*64),dict(destination="outside"),dict(destination="../ClearSweep-oem1-123456789abc")):
            with self.assertRaises(ValueError):
                backups.run(backups.EXPORT,replace(export,**wrong),"sid")
        proc.assert_not_called()

    def test_verification_never_launches_export_and_checks_account_again(self):
        proc=self.safe_scope()
        report=backups.run(backups.VERIFY,self.ticket,"sid")
        self.assertTrue(report["equal"])
        proc.assert_not_called()
        self.assertEqual(backups.activity_engine.verify.call_count,2)

    def test_fake_export_writes_only_new_folder_then_verifies_bytes(self):
        proc=self.safe_scope()
        ticket=replace(self.ticket,action=backups.EXPORT,destination="ClearSweep-oem1-123456789abc")
        def export(command,**kwargs):
            self.assertEqual(command[1:3],["/export-driver","oem1.inf"])
            self.assertEqual(Path(command[0]).name,"pnputil.exe")
            folder=Path(command[-1])
            self.assertEqual(folder,self.output/ticket.destination)
            self.assertFalse(list(folder.iterdir()))
            self.create(folder/self.source.name)
            return subprocess.CompletedProcess(command,0)
        proc.side_effect=export
        self.assertTrue(backups.run(ticket.action,ticket,"sid")["equal"])
        with self.assertRaises(FileExistsError):
            backups.run(ticket.action,ticket,"sid")
        proc.assert_called_once()

    def test_export_requires_more_than_a_success_exit_code(self):
        proc=self.safe_scope()
        proc.return_value=subprocess.CompletedProcess([],0)
        ticket=replace(self.ticket,action=backups.EXPORT,destination="ClearSweep-oem1-123456789abc")
        with self.assertRaisesRegex(ValueError,backups.NOT_FOUND):
            backups.run(ticket.action,ticket,"sid")
        proc.assert_called_once()


class DriverFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=self.temp))
        self.b=Backend()
        self.v=self.b.driverReview
        self.jobs=self.enterContext(patch("qt_app.QThreadPool.globalInstance")).return_value.start
        self.enterContext(patch("activity_engine.root_id",return_value=(1,2,3)))
        self.enterContext(patch("qt_app.driver_inventory",side_effect=lambda *args:dict(items=rows())))
        self.b.openMaintenance(3)
        self.b.refresh()
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action,"drivers")
        job.run()
        self.assertEqual(len(self.b.maintenanceRows),5)
        self.errors=[]
        self.b.operationFailed.connect(lambda *args:self.errors.append(args))

    def choose(self,action):
        self.b.picker.browse(self.temp)
        if action==backups.EXPORT:
            self.b.reviewMaintenanceRow(0)
        else:
            self.b.verifyDriverBackup(0)
        self.assertTrue(self.b.picker.active)
        self.b.picker.accept("")
        self.assertEqual(self.b._pending[0],action)
        return self.v.approval

    def test_filters_search_and_device_guide_only_on_request(self):
        for group,count in (("shared",1),("used",2),("unmatched",2),("older",1),("unknown",1)):
            self.v.filter(group)
            self.assertEqual(len(self.b.maintenanceRows),count)
        self.v.filter("all")
        self.v.search("media 2.0.0.0")
        self.assertEqual([r["id"] for r in self.b.maintenanceRows],["oem2.inf"])
        with patch("driver_review.subprocess.Popen") as start:
            self.v.recovery()
            start.assert_not_called()
            self.v.devices()
            self.assertEqual([Path(x).name for x in start.call_args.args[0]],["mmc.exe","devmgmt.msc"])

    def test_unresolved_rows_and_stale_picker_do_not_submit(self):
        self.v.filter("unknown")
        self.b.verifyDriverBackup(0)
        self.b.reviewMaintenanceRow(0)
        self.assertFalse(self.b.picker.active)
        self.v.filter("all")
        self.b.verifyDriverBackup(0)
        self.b.navigate(0)
        self.b.picker.accept("")
        self.assertFalse(self.v.approval or self.b._pending)
        self.jobs.assert_called_once()

    def test_cancellation_consumes_both_ticket_types_and_blocks_refresh(self):
        for action in backups.ACTIONS:
            ticket=self.choose(action)
            self.b.refresh()
            self.b.cancel()
            self.assertFalse(self.v.approval or self.b._pending)
            self.assertFalse(self.b._submit(action,ticket=ticket))
        self.jobs.assert_called_once()

    def test_confirmed_export_cannot_be_reused_or_interchanged(self):
        ticket=self.choose(backups.EXPORT)
        self.b.accept()
        job=self.jobs.call_args.args[0]
        self.assertEqual(job.action,backups.EXPORT)
        self.assertTrue(self.b.closingAction)
        self.assertNotIn("folder",job.payload)
        path=Path(self.temp)/ticket.destination/"test"
        with patch("driver_backups.run",return_value=result(path)):
            job.run()
        self.assertEqual(self.v.lastReport,backups.EQUAL)
        self.assertFalse(self.b._submit(ticket.action,ticket=ticket))
        ticket=self.choose(backups.VERIFY)
        self.b._pending=(backups.EXPORT,dict(ticket=ticket))
        self.b.accept()
        self.assertFalse(self.b.busy or self.v.approval)
        self.assertEqual(self.jobs.call_count,2)

    def test_check_rejects_changed_record_and_confirmation_after_account_switch(self):
        self.choose(backups.EXPORT)
        row=self.b.maintenanceRows[0]
        row["stamp"]="c"*64
        self.b.accept()
        self.assertFalse(self.b.busy)
        self.choose(backups.VERIFY)
        with patch("desktop_account.require_account",side_effect=PermissionError()):
            self.b.accept()
        self.assertFalse(self.b.busy or self.v.approval)
        self.jobs.assert_called_once()

    def test_delayed_success_after_stop_does_not_present_a_match(self):
        self.choose(backups.VERIFY)
        self.b.accept()
        job=self.jobs.call_args.args[0]
        self.b.cancelScan()
        self.assertTrue(job.stop.is_set())
        job.signals.done.emit(job.action,result(self.temp),"")
        self.assertFalse(self.b.busy or self.v.lastReport)
        self.assertEqual(self.b.status,backups.STOPPED)
        self.assertEqual(len(self.b.maintenanceRows),5)

    def test_failed_mismatched_and_cancelled_results_are_separate(self):
        for data,error in ((result(Path(self.temp).parent),""),(dict(result(self.temp),matched=0),""),
                           (None,backups.FAILED),(None,"raw local error")):
            self.choose(backups.VERIFY)
            self.b.accept()
            job=self.jobs.call_args.args[0]
            job.signals.done.emit(job.action,data,error)
            self.assertFalse(self.v.lastReport)
            self.assertNotIn("raw local error",self.errors[-1][1])
        self.choose(backups.VERIFY)
        self.b.accept()
        job=self.jobs.call_args.args[0]
        job.signals.done.emit(job.action,dict(result(self.temp),matched=3,missing=1,equal=False),"")
        self.assertEqual(self.v.lastReport,backups.DIFFERENT)
        self.b.refresh()
        self.assertFalse(self.v.lastReport)

    def test_switch_page_while_comparing_discards_late_result(self):
        self.choose(backups.VERIFY)
        self.b.accept()
        job=self.jobs.call_args.args[0]
        self.b.navigate(0)
        job.signals.done.emit(job.action,result(self.temp),"")
        self.assertFalse(self.b.busy or self.v.lastReport or self.b.maintenanceRows)

    def test_export_receipt_after_leaving_is_shown_once_without_restoring_stale_data(self):
        receipts=[]
        self.b.information.connect(lambda *args:receipts.append(args))
        ticket=self.choose(backups.EXPORT)
        self.b.accept()
        job=self.jobs.call_args.args[0]
        self.b.navigate(0)
        data=result(Path(self.temp)/ticket.destination)
        job.signals.done.emit(job.action,data,"")
        job.signals.done.emit(job.action,data,"")
        self.assertEqual(len(receipts),1)
        self.assertIn(ticket.destination,receipts[0][1])
        self.assertFalse(self.v.report or self.b.maintenanceRows or self.b.busy)
