"""Owned files only. No model weights, external requests or recycle calls."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

from bridge_client import invoke
import model_families as families
from qt_app import Backend
from space_analysis import scan_space, size_text


class ModelFamiliesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        box = TemporaryDirectory(dir=Path(__file__).parent / "fixtures")
        self.addCleanup(box.cleanup)
        self.root = Path(box.name)
        self.hub = self.root / "hub"
        self.ollama = self.root / "ollama"
        self.models = self.root / "ComfyUI" / "models"
        self.models.mkdir(parents=True)
        self.checkpoints = self.models / "checkpoints"
        context = patch.dict(os.environ, {
            "HF_HUB_CACHE": str(self.hub), "OLLAMA_MODELS": str(self.ollama)})
        context.start()
        self.addCleanup(context.stop)

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, dict):
            data = json.dumps(data,ensure_ascii=False).encode("utf-8")
        path.write_bytes(data)
        return path

    def scan(self):
        result = invoke("cache-scan", section="models", custom=str(self.models), rules=[])
        self.assertEqual(result["ruleSet"]["section"], "models")
        self.assertFalse(any(row["selected"] for row in result["items"]))
        self.assertTrue(all(families.valid(row) for row in result["items"]))
        self.assertEqual(len(set(row["path"] for row in result["items"])), len(result["items"]))
        return result

    @staticmethod
    def index(report):
        return {row["type"]: row["modelInfo"] for row in report["items"]}

    def assert_unique_total(self, report):
        physical = {}
        for path in self.root.rglob("*"):
            if path.is_file():
                stat = path.stat()
                physical[stat.st_dev, stat.st_ino] = stat.st_size
        self.assertEqual(sum(physical.values()), sum(row["modelInfo"]["counted"] for row in report["items"]))

    def test_sharded_files_missing_names_and_distinct_comfy_components(self):
        for i in (1,2):
            self.write(self.checkpoints / f"模型-{i:05}-of-00002.safetensors", b"x" * (15+i))
        self.write(self.checkpoints / "absent-00002-of-00003.gguf", b"12")
        self.write(self.models / "loras" / "tone.safetensors", b"123")
        self.write(self.models / "embeddings" / "example.pt", b"123")
        self.write(self.models / "text_encoders" / "nested" / "encode.safetensors", b"abc")
        report = self.scan()
        index = self.index(report)
        self.assertEqual(len(index),5)
        whole = index["模型.safetensors"]
        self.assertEqual((whole["shards"],whole["expected"],whole["bytes"]),(2,2,33))
        self.assertFalse(whole["incomplete"])
        self.assertEqual(index["absent.gguf"]["missing"], 2)
        self.assertTrue(index["absent.gguf"]["incomplete"] and report["coverage"])
        for name,kind in [("tone.safetensors","lora"), ("example.pt","embedding"), ("encode.safetensors","encoder")]:
            self.assertEqual(index[name]["kind"],kind)
        self.assertFalse(any(r["canClean"] for r in report["items"] if r["type"]!="tone.safetensors"))
        self.assert_unique_total(report)

    def test_weight_map_deduplicates_parameters_and_shared_references(self):
        for name in ("a","b","c"):
            self.write(self.checkpoints / (name + ".safetensors"), name.encode()*8)
        for name in ("a","b"):
            self.write(self.checkpoints / (name+".safetensors.index.json"),
                       {"weight_map":{"0":"c.safetensors","1":name+".safetensors","2":"c.safetensors"}})
        report = self.scan()
        self.assertFalse(report["coverage"])
        self.assertEqual(len(report["items"]), 2)
        for row in report["items"]:
            info = row["modelInfo"]
            self.assertEqual((info["expected"],info["shards"],info["files"]),(2,2,3))
            self.assertEqual((info["sharedFiles"],info["sharedBytes"]),(1,8))
            self.assertEqual([p["references"] for p in info["members"] if p["shared"]],[2])
            self.assertFalse(row["canClean"] or info["incomplete"])
        self.assert_unique_total(report)
        self.check_ui(report)

    def check_ui(self,report):
        backend=Backend()
        backend.setSpaceSection(3)
        backend._completed("cache-scan",report,"")
        total = sum(row["modelInfo"]["counted"] for row in report["items"])
        self.assertEqual(backend.cacheRuleStats["total"]["measured"],size_text(total))
        for index,row in enumerate(report["items"]):
            detail=backend.modelFamily(index,row["path"])
            self.assertEqual(detail["family"],row["type"])
            self.assertEqual(detail["category"],row["modelRole"])
            self.assertEqual(detail["addedSize"],size_text(row["modelInfo"]["counted"]))
            self.assertFalse(backend.modelFamily(index,row["path"]+".old"))
            backend.toggleCache(index,True)
        self.assertEqual(backend.cacheCount,0)
        backend.setSpaceSection(2)
        self.assertFalse(backend.modelFamily(0,report["items"][0]["path"]))

    def test_malformed_index_and_traversal_never_follow_an_external_target(self):
        self.write(self.root / "outside.safetensors", b"private contents")
        self.write(self.checkpoints / "unsafe.index.json", {"weight_map":{"x":r"..\..\..\outside.safetensors"}})
        self.write(self.checkpoints / "broken.index.json", b"bad json")
        self.write(self.checkpoints / "independent.safetensors", b"weight")
        report = self.scan()
        self.assertTrue(report["coverage"])
        self.assertEqual(len(report["items"]),3)
        self.assertTrue(all(r["modelInfo"]["incomplete"] and not r["canClean"] for r in report["items"]))
        self.assertNotIn("outside.safetensors",json.dumps(report))
        self.assertNotIn("private contents",json.dumps(report))

    def test_ollama_shared_layers_unclaimed_blobs_and_missing_config(self):
        for key in "abc":
            self.write(self.ollama / "blobs" / ("sha256-" + key*64), key.encode()*17)
        manifest = self.ollama / "manifests" / "registry" / "org" / "sample"
        for tag,key in (("latest","b"),("other","d")):
            self.write(manifest / tag, dict(schemaVersion=2, config={"digest":"sha256:"+key*64},
                                          layers=[{"digest":"sha256:"+"a"*64}]*2))
        report = self.scan()
        index = self.index(report)
        self.assertEqual(len(index),3)
        first = index["registry/org/sample:latest"]
        other = index["registry/org/sample:other"]
        self.assertEqual((first["sharedFiles"], first["sharedBytes"], first["files"]),(1,17,3))
        self.assertFalse(first["incomplete"])
        self.assertTrue(other["incomplete"])
        self.assertEqual((other["missing"],other["sharedBytes"]),(1,17))
        self.assertEqual(index["blobs"]["bytes"],17)
        self.assertFalse(any(row["canClean"] for row in report["items"]))
        self.assert_unique_total(report)
        self.check_ui(report)

    def test_hub_snapshot_missing_shards_are_checked_per_revision_and_hardlinks_once(self):
        repo = self.hub / "models--example--one"
        original = self.write(repo / "blobs" / "content", b"weights")
        for revision,part in (("revA",1),("revB",2)):
            target=repo / "snapshots" / revision / f"text-{part:05}-of-00002.safetensors"
            target.parent.mkdir(parents=True)
            target.hardlink_to(original)
        self.checkpoints.mkdir()
        (self.checkpoints/"same.safetensors").hardlink_to(original)
        report=self.scan()
        info=self.index(report)["example/one"]
        self.assertEqual((info["files"],info["snapshots"],info["expected"],info["missing"]),(1,2,4,2))
        self.assertTrue(info["incomplete"])
        self.assertEqual(info["members"][0]["references"],4)
        self.assertTrue(all(r["modelInfo"]["sharedBytes"]==7 and not r["canClean"] for r in report["items"]))
        self.assert_unique_total(report)
        self.check_ui(report)

    def test_hardlinks_do_not_merge_identical_independent_copies(self):
        original=self.write(self.checkpoints/"first.safetensors",b"identical")
        (self.checkpoints/"other.safetensors").hardlink_to(original)
        self.write(self.checkpoints/"third.safetensors",original.read_bytes())
        report=self.scan()
        for name,info in self.index(report).items():
            self.assertEqual(info["members"][0]["name"],name)
            self.assertEqual(info["sharedFiles"],int(name!="third.safetensors"))
        self.assert_unique_total(report)

    def test_preview_is_bounded_and_member_counts_are_validated(self):
        for i in range(1,52):
            self.write(self.models/"vae"/f"sample-{i:05}-of-00051.safetensors", b"A")
        [row]=self.scan()["items"]
        self.assertEqual(len(row["modelInfo"]["members"]),48)
        self.assertEqual(row["bytes"],51)
        self.assertFalse(families.valid(dict(row,canClean=True)))
        for patch_info in (dict(files=47),dict(shards=52),dict(sharedFiles=True),dict(counted=-1),
                           dict(sharedBytes=52),dict(missing=2),dict(provider="unknown"),dict(members=[])):
            self.assertFalse(families.valid(dict(row,modelInfo=dict(row["modelInfo"], **patch_info))))
        forged=deepcopy(row)
        forged["modelInfo"]["members"][0]["references"]=2
        self.assertFalse(families.valid(forged))

    def test_protection_applies_to_disk_duplicates_and_download_review(self):
        files=[self.write(self.checkpoints / name,b"same") for name in ("demo.bin","weights.safetensors","copy.dat")]
        for path in files:
            stamp=time.time()-100*86400
            os.utime(path,(stamp,stamp))
        analysis=scan_space(str(self.checkpoints),Event(),lambda *_:None)
        self.assertEqual(len(analysis["files"]),3)
        self.assertTrue(all(row["protectedData"] and row["modelDataProtected"] for row in analysis["files"]))
        for section in ("duplicates","downloads"):
            result=invoke("cache-scan",section=section,custom=str(self.checkpoints),age=30)
            self.assertEqual(len(result["items"]),3)
            self.assertTrue(all(not item["canClean"] and item["reason"]==families.MODEL_WARNING for item in result["items"]))
        self.assertTrue(families.protected(self.hub/"other"/"x"))
        self.assertTrue(families.protected(self.ollama/"blobs"/"x"))
        self.assertTrue(families.protected(self.root/"a-shard2.pt"))
        self.assertFalse(families.protected(self.root/"ordinary.bin"))


if __name__ == "__main__":
    unittest.main()
