from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from uuid import uuid4
import winreg
from zipfile import ZipFile

from PySide6.QtNetwork import QNetworkReply

from space_analysis import SpaceAnalysis, compare_snapshot, read_saved_snapshot, scan_space, snapshot_comparison
from bridge_client import invoke
from qt_app import ask_local_model, driver_inventory
from app_meta import BUILD_FILE, VERSION, read_build_info, running_build
from updates import DEVELOPMENT_FILE, MAX_MANIFEST, MAX_RESPONSE, Updates, executable_version, newest_release, verify_download


def release(tag, **changes):
    return dict({"tag_name": tag, "draft": False, "prerelease": False,
                 "assets": [{"name": "ClearSweep.exe", "state": "uploaded", "size": 48_822_211}]},
                **changes)


class BuildChannelTests(unittest.TestCase):
    def test_only_frozen_metadata_drives_channel_and_invalid_data_cannot_claim_release(self):
        from make_version import identity
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            info = identity(root, True)
            self.assertEqual((info["version"], info["revision"], info["channel"]), (VERSION, "", "release"))
            path = root / BUILD_FILE
            path.write_text(json.dumps(info), encoding="utf-8")
            with patch.object(sys, "_MEIPASS", folder, create=True):
                self.assertEqual(running_build()["channel"], "source")
                with patch.object(sys, "frozen", True, create=True):
                    self.assertEqual(running_build(), info)
                    for invalid in (dict(info, version="0.1.2"), dict(info, revision="bad"),
                                    dict(info, dirty=1), dict(info, channel="preview"), []):
                        path.write_text(json.dumps(invalid), encoding="utf-8")
                        with self.assertRaises(ValueError):
                            read_build_info(path)
                        self.assertEqual(running_build()["channel"], "unknown")
                    path.unlink()
                    self.assertEqual(running_build()["channel"], "unknown")

    def test_default_build_uses_verified_git_revision_and_records_uncommitted_state(self):
        from make_version import identity
        root = Path(__file__).parent
        with tempfile.TemporaryDirectory(dir=root / "fixtures") as folder:
            checkout = Path(folder)
            (checkout / ".git").mkdir()
            with patch("make_version.subprocess.check_output", side_effect=[b"f"*40 + b"\n", b" M file"]):
                info = identity(checkout)
            self.assertEqual(info, dict(version=VERSION, channel="development", revision="f"*40, dirty=True))
            with patch("make_version.subprocess.check_output", side_effect=FileNotFoundError):
                self.assertEqual(identity(checkout)["revision"], "")

    def test_windows_reads_both_channel_resources_without_executing_the_file(self):
        from make_version import identity, resource_text
        from PyInstaller.utils.win32 import versioninfo
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            source = root / "channel.cs"
            source.write_text("class Example {static void Main(){}}", encoding="utf-8")
            compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
            path = root / "arbitrary-name.exe"
            subprocess.run([str(compiler), "/nologo", f"/out:{path}", str(source)], capture_output=True, check=True, timeout=20)
            resource = root / "metadata.txt"
            for release_build in (False, True):
                info = dict(identity(root, release_build), revision="a"*40)
                resource.write_text(resource_text(info), encoding="utf-8")
                versioninfo.write_version_info_to_executable(str(path), versioninfo.load_version_info_from_text_file(str(resource)))
                if release_build:
                    self.assertEqual(executable_version(path), VERSION)
                else:
                    with patch("urllib.request.urlopen") as opener, self.assertRaises(ValueError) as result:
                        verify_download(path)
                    self.assertEqual(str(result.exception), DEVELOPMENT_FILE)
                    opener.assert_not_called()

    def test_publication_rejects_dirty_development_stale_or_non_singlefile_reports(self):
        from tools.prepare_publication import require_release_verification
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            path = root / "package-verification.json"
            report = dict(version=VERSION, sha256="0"*64, channel="release", dirty=False,
                          payloadMatchesSource=True, layout="singlefile",adminManifest="asInvoker",uiManifest="asInvoker",
                          hostInputsMatch=True)
            path.write_text(json.dumps(report), encoding="utf-8")
            require_release_verification(root, report["sha256"])
            for field, value in (("channel", "development"), ("dirty", True), ("sha256", "1"*64),
                                 ("adminManifest","requireAdministrator"),("uiManifest","highestAvailable"),
                                 ("hostInputsMatch",False),
                                 ("layout", "portable"), ("payloadMatchesSource", False), ("version", "0.0.1")):
                path.write_text(json.dumps(dict(report, **{field:value})), encoding="utf-8")
                with self.subTest(field=field), self.assertRaises(RuntimeError):
                    require_release_verification(root, report["sha256"])

    def test_update_channels_compare_only_release_numbers(self):
        for channel in ("source", "development", "release", "unknown"):
            client = Updates(channel=channel)
            for version in (VERSION, "99.0.0"):
                reply = Mock()
                reply.error.return_value = QNetworkReply.NetworkError.NoError
                reply.bytesAvailable.return_value = 0
                reply.attribute.return_value = 200
                reply.readAll.return_value = json.dumps(release("v"+version)).encode()
                client._reply = reply
                client._finished()
                if version == VERSION:
                    self.assertEqual(client.version, "")
                    self.assertEqual(client.status, "已是最新版本" if channel=="release" else "没有更高版本的正式发行包")
                else:
                    self.assertEqual(client.version, version)
                    self.assertEqual(client._url, "https://github.com/AirYang-1/ClearSweep/releases/tag/v99.0.0")


class UpdateTests(unittest.TestCase):
    def test_dispose_and_recreate_update_controller_across_event_loop_turns(self):
        # A local Qt data reply exercises the same deferred deletion as HTTPS.
        # Isolate a native failure from the rest of the test process.
        script = """
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
import updates
app = QCoreApplication([])
updates.LATEST_URL = "data:text/plain,fixture"
for index in range(20):
    client = updates.Updates()
    loop = QEventLoop()
    client.changed.connect(lambda: loop.quit() if not client.checking else None)
    client.check()
    QTimer.singleShot(1000, loop.quit)
    if client.checking:
        loop.exec()
    assert client._reply is None and client._timeout is None
"""
        result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).parent,
                                timeout=15, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_separate_checksum_release_signature_and_windows_trust(self):
        from updates import verification_report
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/"fixtures") as folder:
            path=Path(folder)/"fixture.exe"
            path.write_bytes(b"example")
            expected=sha256(path.read_bytes()).hexdigest()
            manifest=(expected+"  ClearSweep.exe\n").encode("ascii")
            native=dict(digest=expected,windows="absent",publisher="",publisherId="",signature="none",signerId="")
            with patch("updates.executable_version",return_value="1.2.3"), patch("updates._asset") as assets, \
                    patch("updates.local_evidence") as evidence:
                assets.side_effect=[manifest,None]
                evidence.return_value=native
                report=verification_report(path)
                self.assertEqual((report["checksum"],report["signature"],report["windows"]),("match","absent","absent"))
                self.assertEqual(report["path"],str(path))
                self.assertRegex(report["checkedAt"],r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
                self.assertIn("未核实",report["status"])
                assets.side_effect=[manifest,ValueError("network")]
                self.assertEqual(verification_report(path)["signature"],"unavailable")
                assets.side_effect=[manifest,b"sample"]
                evidence.return_value=dict(native,signature="unrecognized",signerId="a"*64,windows="trusted")
                report=verification_report(path)
                self.assertIn("签名存在疑问",report["status"])
                assets.side_effect=[manifest,b"sample"]
                evidence.return_value=dict(native,digest="3"*64,signature="verified",signerId="b"*64,windows="trusted")
                report=verification_report(path)
                self.assertEqual(report["checksum"],"mismatch")
                self.assertIn("不一致",report["status"])
                self.assertEqual(report["expected"],expected)
                assets.side_effect=[ValueError("offline")]
                report=verification_report(path)
                self.assertEqual((report["checksum"],report["signature"],report["windows"]),("unavailable","unchecked","trusted"))

    def test_native_proof_only_requests_fixed_assets_and_rejects_changed_selection(self):
        from updates import verification_report,MAX_SIGNATURE,FILE_CHANGED
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/"fixtures") as folder:
            path=Path(folder)/"personal file.exe"
            path.write_bytes(b"data")
            expected=sha256(path.read_bytes()).hexdigest()
            manifest=(expected+"  ClearSweep.exe\n").encode()
            with patch("updates.executable_version",return_value="2.0.0"), patch("urllib.request.urlopen") as opener, \
                    patch("updates.local_evidence",return_value=dict(digest=expected,signature="none",windows="absent")) as evidence:
                response=opener.return_value.__enter__.return_value
                response.geturl.return_value="https://release-assets.githubusercontent.com/download"
                response.read.side_effect=[manifest,b"x"*(MAX_SIGNATURE+1)]
                report=verification_report(path)
                self.assertEqual(report["signature"],"invalid")
                self.assertEqual([call.args[0].full_url for call in opener.call_args_list],
                    ["https://github.com/AirYang-1/ClearSweep/releases/download/v2.0.0/"+name
                     for name in ("SHA256SUMS.txt","SHA256SUMS.txt.p7s")])
                self.assertTrue(all(call.args[0].data is None for call in opener.call_args_list))
                response.geturl.return_value="https://example.com/manifest"
                self.assertEqual(verification_report(path)["checksum"],"unavailable")
                evidence.reset_mock()
                def changed(limit):
                    path.write_bytes(b"replacement of file")
                    return manifest if limit<MAX_SIGNATURE else b"x"
                response.geturl.return_value="https://github.com/download"
                response.read.side_effect=changed
                with self.assertRaisesRegex(ValueError,FILE_CHANGED):
                    verification_report(path)
                evidence.assert_not_called()
                with self.assertRaisesRegex(ValueError,"本机"):
                    verification_report(Path(r"\\server\drive\unknown.exe"))

    def test_dev_file_skips_github_but_still_checks_local_publisher(self):
        from updates import verification_report
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/"fixtures") as folder:
            path=Path(folder)/"local.exe"
            path.write_bytes(b"demo")
            with patch("updates.executable_version",side_effect=ValueError(DEVELOPMENT_FILE)), \
                 patch("urllib.request.urlopen") as fetch,patch("updates.local_evidence",
                     return_value=dict(digest="a"*64,windows="trusted",signature="none")) as local:
                report=verification_report(path)
                self.assertEqual((report["checksum"],report["signature"],report["windows"]),("development","unchecked","trusted"))
                fetch.assert_not_called()
                local.assert_called_once_with(path,b"",b"")

    def test_publisher_allows_only_an_explicitly_verified_optional_signature(self):
        from tools.prepare_publication import optional_signature, DETACHED
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/"fixtures") as folder:
            root=Path(folder)
            digest="1"*64
            self.assertEqual(optional_signature(root,digest),"")
            (root/"SHA256SUMS.txt").write_bytes((digest+"  ClearSweep.exe\n").encode())
            (root/DETACHED).write_bytes(b"abc")
            with patch("updates.local_evidence") as evidence:
                for outcome in ("none","invalid","unrecognized"):
                    evidence.return_value=dict(digest=digest,signature=outcome)
                    with self.assertRaises(RuntimeError):
                        optional_signature(root,digest)
                evidence.return_value=dict(digest=digest,signature="verified")
                self.assertEqual(optional_signature(root,digest),sha256(b"abc").hexdigest())
                with self.assertRaises(RuntimeError):
                    optional_signature(root,"3"*64)

    def test_download_verifier_matches_only_expected_file_hash(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            filename=Path(folder)/"ClearSweep.exe"
            filename.write_bytes(b"expected build")
            manifest=(sha256(b"expected build").hexdigest()+"  ClearSweep.exe\n").encode()
            with patch("updates.executable_version",return_value="2.1.1"), patch("urllib.request.urlopen") as opener:
                response=opener.return_value.__enter__.return_value
                response.read.return_value=manifest
                response.geturl.return_value="https://github.com/download"
                self.assertIn("SHA-256",verify_download(filename))
                filename.write_bytes(b"modified")
                with self.assertRaisesRegex(ValueError,"不一致.*重新下载"):
                    verify_download(filename)
                response.read.return_value = manifest + b" " * MAX_MANIFEST
                with self.assertRaisesRegex(ValueError, "格式无效"):
                    verify_download(filename)

    def test_verifier_distinguishes_connection_errors_and_missing_checksums(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            filename = Path(folder) / "ClearSweep.exe"
            filename.write_bytes(b"fixture")
            with patch("updates.executable_version", return_value="2.1.1"), patch("urllib.request.urlopen") as opener:
                cases = (
                    (URLError("offline"), "无法连接 GitHub"),
                    (URLError(TimeoutError()), "超时"),
                    (HTTPError("https://github.com", 404, "", {}, None), "暂无公开校验文件"),
                    (HTTPError("https://github.com", 429, "", {}, None), "次数已达上限"),
                    (HTTPError("https://github.com", 503, "", {}, None), "服务暂不可用"),
                )
                for error, message in cases:
                    with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                        opener.side_effect = error
                        verify_download(filename)

    def test_update_errors_and_successful_retry_keep_startup_feedback_in_settings(self):
        updates = Updates()
        reply = Mock()
        reply.error.return_value = QNetworkReply.NetworkError.NoError
        reply.bytesAvailable.return_value = 0
        reply.rawHeader.return_value = b"0"
        cases = (
            (None, 0, "无法连接 GitHub"),
            (403, 0, "次数已达上限"),
            (503, 0, "服务暂不可用"),
            (200, MAX_RESPONSE + 1, "版本信息过大"),
            (200, 0, "版本信息无效"),
        )
        for status, size, message in cases:
            with self.subTest(message=message):
                updates._reply = reply
                reply.attribute.return_value = status
                reply.bytesAvailable.return_value = size
                reply.readAll.return_value = b"malformed"
                updates._finished()
                self.assertIn(message, updates.status)
                self.assertEqual(updates.sidebarStatus, "")
                self.assertFalse(updates.checking)
                self.assertEqual(updates.version, "")

        updates._manual = True
        updates._reply = reply
        updates._abort(reply, "检查更新超时，请稍后重试。")
        reply.abort.assert_called_once()
        updates._finished()
        self.assertIn("超时", updates.sidebarStatus)

        updates._request_issue = ""
        updates._reply = reply
        reply.readAll.return_value = json.dumps(release("v99.0.0")).encode()
        updates._finished()
        self.assertEqual(updates.version, "99.0.0")
        self.assertEqual(updates.status, "")
    def test_numeric_comparison_and_fixed_official_destination(self):
        data = release("v2.10.0", html_url="https://example.com/incorrect")
        version, url = newest_release(data, installed="2.9.9")
        self.assertEqual((version, url),
                         ("2.10.0", "https://github.com/AirYang-1/ClearSweep/releases/tag/v2.10.0"))
        for installed in ("2.10.0", "3.0.0"):
            self.assertEqual(newest_release(data, installed=installed), ("", ""))

    def test_invalid_or_unavailable_releases_do_not_offer_download(self):
        for data in (release("v3.0.0", draft=True), release("v3.0.0", prerelease=True),
                     release("v3.0.0", assets=[]), release("v3.0.0/../elsewhere"), []):
            with self.subTest(data=data), self.assertRaises(ValueError):
                newest_release(data, installed="2.0.6")

    def test_download_opens_release_in_browser_only_after_selection(self):
        updates = Updates()
        with patch("updates.QDesktopServices.openUrl", return_value=True) as opener:
            updates.download()
            opener.assert_not_called()
            updates._version, updates._url = newest_release(release("v3.0.0"))
            updates.download()
            self.assertEqual(opener.call_args.args[0].toString(),
                             "https://github.com/AirYang-1/ClearSweep/releases/tag/v3.0.0")


class MaintenanceTests(unittest.TestCase):
    def test_driver_reader_keeps_only_store_packages_and_reports_device_association(self):
        rows=[
            dict(inf="oem42.inf",provider="Fixture",type="Display",file="",version="1.2",referenced=True),
            dict(inf="shell.inf",provider="Microsoft",type="System",file="",version="1.0",referenced=False),
        ]
        with patch("qt_app.subprocess.run") as process,patch("driver_packages.describe",return_value={}):
            process.return_value.returncode=0
            process.return_value.stdout=json.dumps(rows)
            items=driver_inventory()["items"]
        self.assertEqual([row["id"] for row in items],["oem42.inf"])
        self.assertEqual(items[0]["scope"],"已关联设备")

    def test_optional_model_uses_loopback_and_reports_timeout(self):
        with patch("http.client.HTTPConnection") as connection:
            client=connection.return_value
            response=client.getresponse.return_value
            response.status=200
            response.read.side_effect=[b'{"model_info":{"general.architecture":"fixture"}}',b'{"message":{"content":"fixture answer"}}']
            self.assertEqual(ask_local_model("fixture:1","what is this","cache"),"fixture answer")
            connection.assert_called_once_with("127.0.0.1",11434,timeout=45)
            self.assertEqual(client.request.call_args.args[:2],("POST","/api/chat"))
            body=json.loads(client.request.call_args.kwargs["body"])
            self.assertIn("cache",body["messages"][1]["content"])
            client.getresponse.side_effect=TimeoutError()
            with self.assertRaisesRegex(RuntimeError,"模型超时"):
                ask_local_model("fixture:1","what is this","cache")


class ScanExplanationTests(unittest.TestCase):
    def test_preview_is_identical_to_both_requests_on_an_owned_loopback_server(self):
        from http.client import HTTPConnection
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        from qt_app import Backend, native
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")
                seen.append((self.path,raw))
                data = ({"model_info":{"general.architecture":"local"}} if self.path == "/api/show"
                        else {"message":{"content":"<b>local fixture</b> 设置"}})
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        b=Backend()
        b._page=1
        path = r"C:\Users\PrivateUser\private.txt"
        b._residuals=[dict(kind="文件夹",path=path,bytes=1089,size="1 KiB",
                           evidence="卸载程序所在目录；"+path,risk="PrivateUser",canClean=True)]
        facts=[]
        b.explanation.connect(facts.append)
        with HTTPServer(("127.0.0.1",0),Handler) as server:
            thread=Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True)
            thread.start()
            try:
                def test_connection(host,port,timeout):
                    self.assertEqual((host,port),("127.0.0.1",11434))
                    return HTTPConnection(host,server.server_port,timeout=3)
                with patch("http.client.HTTPConnection",side_effect=test_connection),patch.object(b,"_submit",return_value=True) as submit:
                    b.explainScanItem("residual",0,path)
                    self.assertEqual(facts[0]["path"],path)
                    report=b.previewAssistant("fixture:1","解释引号 \" 和换行\n会丢失什么？")
                    self.assertNotIn("PrivateUser",report["preview"])
                    self.assertIn("卸载程序所在目录",report["preview"])
                    self.assertFalse(seen)
                    submit.assert_not_called()
                    self.assertEqual(b.sendAssistant(),"")
                    result=native(*submit.call_args.args,**submit.call_args.kwargs)
                    self.assertIn("<b>local fixture</b>",result)
                    self.assertEqual([item[0] for item in seen],["/api/show","/api/chat"])
                    self.assertEqual(json.loads(seen[0][1]),{"model":"fixture:1"})
                    self.assertEqual(report["preview"],"\n\n".join("POST "+path+"\n"+raw for path,raw in seen))
                    self.assertTrue(b.sendAssistant())
                    self.assertEqual(submit.call_count,1)
            finally:
                server.shutdown()
                thread.join(timeout=3)

    def test_cloud_metadata_or_unknown_model_never_receives_question(self):
        import scan_explanation as exp
        for info in ({"remote_host":"host","model_info":{"general.architecture":"local"}}, {"remote_model":"remote"},
                     {"model_info":{"general.architecture":"local","remote_host":"host"}}, {}, {"model_info":{}},
                     {"model_info":{"general.architecture":" "}}, {"model_info":{"value":1}}, {"error":"private details"}):
            with patch("http.client.HTTPConnection") as connection:
                api=connection.return_value
                api.getresponse.return_value.status=200
                api.getresponse.return_value.read.return_value=json.dumps(info).encode()
                with self.assertRaises(RuntimeError) as failure:
                    exp.ask_local_model("fixture", "private question","private scan")
                self.assertNotIn("private",str(failure.exception))
                self.assertEqual(api.request.call_count,1)
                self.assertEqual(json.loads(api.request.call_args.kwargs["body"]),{"model":"fixture"})
                api.close.assert_called_once()
        with patch("http.client.HTTPConnection") as connection:
            for model in ("demo:cloud","model-Cloud:10b", "cloud/vendor",":bad/", "name with space"):
                with self.assertRaises(ValueError):
                    exp.ask_local_model(model,"question","context")
            for question in ("", " ", "x"*601):
                with self.assertRaises(ValueError):
                    exp.ask_local_model("demo",question,"context")
            connection.assert_not_called()

    def test_redirect_truncated_or_oversized_reply_is_not_a_model_answer(self):
        for code, raw in ((302,b""),(200,b'{"done":false,"message":{"content":"partial"}}'),
                          (200,b'x'*262145),(200,b'bad'),(200,b'[]'),(200,b'{"message":{"content":1}}')):
            with patch("http.client.HTTPConnection") as connection:
                api = connection.return_value
                api.getresponse.side_effect=[
                    Mock(status=200,read=Mock(return_value=b'{"model_info":{"general.architecture":"local"}}')),
                    Mock(status=code,read=Mock(return_value=raw))]
                with self.assertRaises(RuntimeError):
                    ask_local_model("fixture","question","context")
                self.assertEqual(api.request.call_count,2)
                api.close.assert_called_once()


class InstallerReviewTests(unittest.TestCase):
    def test_scope_and_age_filter_and_changed_file_guard(self):
        def package(path, age, version="1.2.3.4"):
            with ZipFile(path, "w") as archive:
                archive.writestr("AppxManifest.xml", '<Package><Identity Name="ClearSweep.Fixture" Version="'
                                 + version + '"/></Package>')
            stamp = time.time() - age * 86400
            os.utime(path, (stamp, stamp))

        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            old = root / "旧安装包.msix"
            package(old, 46)
            package(root / "recent.msix", 2)
            nested = root / "nested"
            nested.mkdir()
            package(nested / "inner.msix", 46)
            package(root / "unrelated.zip", 46)
            package(root / "unknown.appx", 46, "invalid")
            result = invoke("cache-scan", section="installers", custom=str(root),
                            scan_stop=Event(), scan_progress=lambda *_: None)
            self.assertEqual(len(result["items"]), 1)
            row = result["items"][0]
            self.assertEqual((row["path"], row["version"], row["type"]), (str(old), "1.2.3.4", "MSIX"))
            self.assertFalse(row["selected"])
            self.assertTrue(row["modified"] and row["stamp"])
            if row["canClean"]:
                target = {key: row[key] for key in ("path", "bytes", "stamp")}
                package(old, 36, "2.0.0.0")
                with self.assertRaisesRegex(RuntimeError, "已变化"):
                    invoke("installer-recycle", custom=str(root), items=[target])
                self.assertTrue(old.is_file())
            with self.assertRaisesRegex(RuntimeError, "按本次审阅"):
                invoke("cache-recycle", section="installers", custom=str(root), paths=[str(old)])

    def test_windows_directory_is_outside_installer_review(self):
        with self.assertRaisesRegex(RuntimeError, "请选择本机固定磁盘"):
            invoke("cache-scan", section="installers", custom=os.environ["WINDIR"])


class FileOrganizerTests(unittest.TestCase):
    def test_scan_and_recheck_real_windows_shortcuts_and_empty_directories(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            keep = root / "occupied"
            keep.mkdir()
            present = keep / "present.txt"
            present.write_text("fixture", encoding="utf-8")
            empty = root / "empty"
            empty.mkdir()
            nested = root / "nested"
            nested.mkdir()
            nested_empty = nested / "空目录"
            nested_empty.mkdir()
            missing = root / "missing.exe"
            used_letters = {drive[0].upper() for drive in os.listdrives()}
            offline_letter = next(letter for letter in "ZYXWVUTSRQPONMLKJIHGFED" if letter not in used_letters)
            model = [
                {"path": str(root / "missing.lnk"), "target": str(missing)},
                {"path": str(root / "present.lnk"), "target": str(present)},
                {"path": str(root / "offline.lnk"), "target": f"{offline_letter}:\\ClearSweepFixture\\missing.exe"},
                {"path": str(root / "network.lnk"), "target": r"\\127.0.0.1\ClearSweepFixture\missing.exe"},
                {"path": str(root / "junction.lnk"), "target": str(root / "junction" / "missing.exe")},
            ]
            powershell = Path(os.environ["WINDIR"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            ps_script = ("$ErrorActionPreference='Stop'\n"
                         "$fixture = $env:CLEARSWEEP_TEST_SHORTCUT_ROOT\n"
                         "New-Item -ItemType Junction -Path (Join-Path $fixture 'junction') -Target (Join-Path $fixture 'occupied') | Out-Null\n"
                         "$maker = New-Object -ComObject WScript.Shell\n"
                         "foreach ($entry in ($env:CLEARSWEEP_TEST_SHORTCUTS | ConvertFrom-Json)) {\n"
                         "    $shortcut = $maker.CreateShortcut($entry.path)\n"
                         "    $shortcut.TargetPath = $entry.target\n"
                         "    $shortcut.Save()\n"
                         "}")
            subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", ps_script],
                           env=dict(os.environ, CLEARSWEEP_TEST_SHORTCUTS=json.dumps(model),
                                    CLEARSWEEP_TEST_SHORTCUT_ROOT=str(root)), check=True,
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)

            result = invoke("cache-scan", section="organize", custom=str(root),
                            scan_stop=Event(), scan_progress=lambda *_: None)
            rows = {row["app"]: row for row in result["items"]}
            self.assertEqual(set(rows), {"empty", "空目录", "missing.lnk", "offline.lnk", "network.lnk", "junction.lnk"})
            self.assertEqual(rows["missing.lnk"]["target"], str(missing))
            self.assertIn("已缺失", rows["missing.lnk"]["reason"])
            self.assertFalse(rows["offline.lnk"]["canClean"] or rows["network.lnk"]["canClean"])
            self.assertFalse(rows["junction.lnk"]["canClean"])
            self.assertIn("含链接", rows["junction.lnk"]["reason"])
            self.assertTrue(all(not row["selected"] for row in rows.values()))
            if rows["empty"]["canClean"] and rows["missing.lnk"]["canClean"]:
                def target(name):
                    return {field: rows[name][field] for field in ("path", "stamp", "bytes")}

                missing.write_bytes(b"target returned")
                with self.assertRaisesRegex(RuntimeError, "已变化"):
                    invoke("organize-recycle", custom=str(root), items=[target("空目录"), target("missing.lnk")])
                self.assertTrue(nested_empty.is_dir())
                (empty / "added.txt").write_text("keep", encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "已变化"):
                    invoke("organize-recycle", custom=str(root), items=[target("empty")])
                self.assertTrue((empty / "added.txt").is_file())
            with self.assertRaisesRegex(RuntimeError, "按本次审阅"):
                invoke("cache-recycle", section="organize", custom=str(root), paths=[str(nested_empty)])


class DuplicateReviewTests(unittest.TestCase):
    def test_hash_groups_keep_hard_links_distinct_and_recheck_files(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            original = root / "原始.txt"
            independent = root / "独立.txt"
            alias = root / "alias.txt"
            different = root / "different.txt"
            program = root / "portable.exe"
            original.write_bytes(b"the same bytes")
            independent.write_bytes(original.read_bytes())
            program.write_bytes(original.read_bytes())
            different.write_bytes(b"distinct data!")
            os.link(original, alias)
            result = invoke("cache-scan", section="duplicates", custom=str(root),
                            scan_stop=Event(), scan_progress=lambda *_: None)
            rows = {row["app"]: row for row in result["items"]}
            self.assertEqual(set(rows), {original.name, independent.name, alias.name, program.name})
            self.assertEqual(len({row["group"] for row in rows.values()}), 1)
            self.assertIn("3 份独立文件", rows[original.name]["groupTitle"])
            self.assertFalse(rows[original.name]["canClean"] or rows[alias.name]["canClean"] or rows[program.name]["canClean"])
            self.assertEqual(rows[original.name]["stamp"], rows[alias.name]["stamp"])
            self.assertNotEqual(rows[original.name]["stamp"], rows[independent.name]["stamp"])
            self.assertTrue(all(not row["selected"] for row in rows.values()))
            if rows[independent.name]["canClean"]:
                row = rows[independent.name]
                pick = {key: row[key] for key in ("path", "bytes", "stamp", "group")}
                pick.update(keepPath=str(independent), keepStamp=row["stamp"])
                with self.assertRaisesRegex(RuntimeError, "每组须保留"):
                    invoke("duplicate-recycle", custom=str(root), items=[pick])
                pick.update(keepPath=str(original), keepStamp=rows[original.name]["stamp"])
                modified = independent.stat().st_mtime_ns
                independent.write_bytes(b"changed bytes!")
                os.utime(independent, ns=(modified, modified))
                with self.assertRaisesRegex(RuntimeError, "内容已与原重复组不同|已变化"):
                    invoke("duplicate-recycle", custom=str(root), items=[pick])
                self.assertTrue(independent.is_file() and original.is_file())

    def test_replaced_retained_copy_stops_recycle(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            original = root / "retain.txt"
            candidate = root / "candidate.txt"
            original.write_bytes(b"verified")
            candidate.write_bytes(b"verified")
            rows = {row["app"]: row for row in invoke("cache-scan", section="duplicates", custom=str(root))["items"]}
            if rows[candidate.name]["canClean"]:
                row = rows[candidate.name]
                pick = {key: row[key] for key in ("path", "bytes", "stamp", "group")}
                pick.update(keepPath=str(original), keepStamp=rows[original.name]["stamp"])
                replacement = root / "replacement.txt"
                replacement.write_bytes(b"verified")
                replacement.replace(original)
                with self.assertRaisesRegex(RuntimeError, "保留副本已变化"):
                    invoke("duplicate-recycle", custom=str(root), items=[pick])
                self.assertTrue(candidate.is_file())


class DownloadReviewTests(unittest.TestCase):
    def test_filters_groups_and_reads_only_the_download_zone_marker(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            document = root / "旧文档.pdf"
            archive = root / "old.zip"
            image = root / "recent.jpg"
            program = root / "setup.exe"
            partial = root / "still.crdownload"
            nested = root / "nested"
            nested.mkdir()
            files = [(archive, 100), (image, 15), (program, 100), (partial, 100), (nested / "old.txt", 100)]
            document.write_bytes(b"owned document")
            with open(str(document) + ":Zone.Identifier", "w", encoding="ascii") as marker:
                marker.write("[ZoneTransfer]\nZoneId=3\nHostUrl=https://fixture.invalid/private-token\n")
            stamp = time.time() - 45 * 86400
            os.utime(document, (stamp, stamp))
            for path, age in files:
                path.write_bytes(b"fixture")
                stamp = time.time() - age * 86400
                os.utime(path, (stamp, stamp))

            def scan(days):
                result = invoke("cache-scan", section="downloads", custom=str(root), age=days)
                return {row["app"]: row for row in result["items"]}

            rows = scan(30)
            self.assertEqual(set(rows), {document.name, archive.name, program.name, partial.name})
            self.assertIn("互联网下载标记", rows[document.name]["target"])
            self.assertNotIn("private-token", json.dumps(rows, ensure_ascii=False))
            self.assertIn("文档与数据", rows[document.name]["groupTitle"])
            self.assertFalse(rows[program.name]["canClean"] or rows[partial.name]["canClean"])
            self.assertIn(image.name, scan(7))
            self.assertEqual(set(scan(90)), {archive.name, program.name, partial.name})
            self.assertTrue(all(not row["selected"] for row in rows.values()))
            if rows[document.name]["canClean"]:
                target = {key: rows[document.name][key] for key in ("path", "bytes", "stamp")}
                with self.assertRaisesRegex(RuntimeError, "已变化"):
                    invoke("download-recycle", custom=str(root), age=90, items=[target])
                document.write_bytes(b"edited download")
                with self.assertRaisesRegex(RuntimeError, "已变化"):
                    invoke("download-recycle", custom=str(root), age=30, items=[target])
                self.assertTrue(document.is_file())


class CacheRuleTests(unittest.TestCase):
    def test_engine_returns_sorted_categories_and_rejects_duplicate_rules(self):
        import cache_rules
        report = invoke("cache-scan", section="apps", rules=["social","ai"])
        self.assertTrue(cache_rules.valid_rule_set(report["ruleSet"]))
        self.assertEqual(report["ruleSet"]["rules"], ["ai","social"])
        with self.assertRaisesRegex(RuntimeError, "扫描类别"):
            invoke("cache-scan", section="apps",rules=["social","social"])

    def test_engine_rejects_missing_or_stale_version_before_recycling_owned_fixture(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder) / "models"
            model = root / "checkpoints" / "fixture.safetensors"
            model.parent.mkdir(parents=True)
            model.write_bytes(b"fixture")
            report = invoke("cache-scan", section="models", custom=str(root), rules=[])
            row = next(item for item in report["items"] if Path(item["path"]) == model)
            for value in ({},dict(ruleVersion="2000.01.01.1"),dict(ruleVersion=1)):
                with self.subTest(value=value), self.assertRaisesRegex(RuntimeError,"规则版本已变化"):
                    invoke("cache-recycle", section="models", custom=str(root),rules=[],paths=[str(model)],
                           stamps={str(model): row["stamp"] or "A"*64},**value)
                self.assertEqual(model.read_bytes(), b"fixture")

    def test_missing_custom_root_has_a_coverage_notice_without_a_cleanup_candidate(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            for section, name, rules in (("models", "models", []), ("apps", "Tencent Files", ["social"])):
                with self.subTest(section=section):
                    missing = str(Path(folder) / name)
                    result = invoke("cache-scan", section=section, custom=missing, rules=rules)
                    [gap] = [item for item in result["coverage"] if item["path"] == missing]
                    self.assertEqual(gap["reason"], "手选目录已不可用")
                    self.assertFalse(gap["canBrowse"])
                    self.assertFalse(any(row["path"] == missing for row in result["items"]))

    def test_account_limit_never_counts_extra_chats_as_shared_content(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder) / "Tencent Files"
            for i in range(97):
                account = root / str(10000 + i)
                account.mkdir(parents=True)
                (account / "chat.db").write_bytes(b"sample")
            result = invoke("cache-scan", section="apps", custom=str(root), rules=["social"])
            [gap] = [item for item in result["coverage"] if item["path"] == str(root)]
            self.assertEqual((gap["limit"], gap["canBrowse"]), (96, True))
            [row] = [item for item in result["items"] if item["path"] == str(root)]
            self.assertFalse(row["measured"] or row["canClean"] or row["selected"] or row["bytes"])
            self.assertEqual(len([item for item in result["items"] if Path(item["path"]).parent == root]), 96)

    def test_older_ai_runtime_requires_both_versions_and_cannot_be_recycled(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            install = root / "installed"
            previous, current, mismatched = (install / name for name in ("app-1.4.0", "app-2.2.0", "app-1.3.0"))
            compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
            source = root / "RuntimeFixture.cs"
            for directory, version in ((previous, "1.4.0"), (current, "2.2.0")):
                directory.mkdir(parents=True)
                source.write_text(f'using System.Reflection; [assembly: AssemblyProduct("Claude")]\n'
                                  f'[assembly: AssemblyInformationalVersion("{version}")]\n'
                                  'class RuntimeFixture { static void Main() {} }', encoding="utf-8")
                subprocess.run([str(compiler), "/nologo", f"/out:{directory / 'Claude.exe'}", str(source)],
                               capture_output=True, check=True, timeout=20)
            mismatched.mkdir()
            (mismatched / "Claude.exe").write_bytes((previous / "Claude.exe").read_bytes())
            path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ClearSweep.AiFixture." + uuid4().hex
            key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY)
            try:
                with key:
                    for name, value in (("DisplayName", "Claude"), ("DisplayVersion", "2.2.0"),
                                        ("InstallLocation", str(install)), ("Publisher", "ClearSweep fixture")):
                        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
                def find_fixture_rows():
                    report = invoke("cache-scan", section="apps", rules=["ai"])
                    return [row for row in report["items"] if Path(row["path"]).parent == install], report["ruleSet"]["version"]

                rows, version = find_fixture_rows()
                self.assertEqual([Path(row["path"]) for row in rows], [previous])
                self.assertEqual(rows[0]["type"], "较早版本目录")
                self.assertGreater(rows[0]["bytes"], 0)
                self.assertFalse(rows[0]["canClean"] or rows[0]["selected"])
                with self.assertRaisesRegex(RuntimeError, "目录已变化"):
                    invoke("cache-recycle", section="apps", rules=["ai"], paths=[str(previous)],
                           ruleVersion=version,
                           stamps={str(previous): "A"*64})
                (current / "Claude.exe").unlink()
                self.assertEqual(find_fixture_rows()[0], [])
                self.assertTrue((previous / "Claude.exe").is_file())
            finally:
                winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, path, winreg.KEY_WOW64_64KEY, 0)

    def test_migrated_social_cache_is_scoped_and_account_data_is_protected(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder) / "xwechat_files"
            cache = root / "wxid_rule_fixture" / "cache" / "GPUCache"
            cache.mkdir(parents=True)
            (cache / "entry").write_bytes(b"fixture")
            chat = root / "wxid_rule_fixture" / "chat.db"
            chat.write_bytes(b"private fixture")
            shared = root / "shared.dat"
            shared.write_bytes(b"unassigned")
            unopened = root / "unrecognized_account" / "history.db"
            unopened.parent.mkdir()
            unopened.write_bytes(b"unknown")

            report = invoke("cache-scan", section="apps", custom=str(root) + "\\.", rules=["social"])
            rows = report["items"]
            self.assertTrue(all(row["rule"] == "social" and not row["selected"] for row in rows))
            root_row = next(row for row in rows if Path(row["path"]) == root)
            account_row = next(row for row in rows if Path(row["path"]) == chat.parent)
            cache_row = next(row for row in rows if Path(row["path"]) == cache)
            self.assertFalse(root_row["canClean"] or account_row["canClean"])
            self.assertEqual(root_row["bytes"], shared.stat().st_size + unopened.stat().st_size)
            self.assertEqual(account_row["bytes"], chat.stat().st_size)
            self.assertEqual(cache_row["bytes"], 7)
            self.assertEqual([row["risk"] for row in (root_row, account_row, cache_row)], ["personal", "personal", "cache"])
            self.assertTrue(all(row["source"] == "手选位置" for row in (root_row, account_row, cache_row)))
            self.assertIn("wxid_rule_fixture", cache_row["app"])
            self.assertFalse(any(Path(row["path"]) == chat for row in rows))
            self.assertFalse(invoke("cache-scan", section="apps", custom=str(root), rules=[])["items"])
            def recycle(path, rules):
                invoke("cache-recycle", section="apps", custom=str(root) + "\\.", rules=rules, paths=[str(path)],
                       ruleVersion=report["ruleSet"]["version"],
                       stamps={str(path): cache_row["stamp"] or "A"*64})
            for target, rules in ((cache, ["editors"]), (root, ["social"]), (chat.parent, ["social"])):
                with self.assertRaisesRegex(RuntimeError, "目录已变化"):
                    recycle(target, rules)
            if cache_row["canClean"]:
                self.assertEqual(len(cache_row["stamp"]), 64)
                with self.assertRaisesRegex(RuntimeError, "审阅后项目或扫描规则已变化"):
                    recycle(cache, ["social", "browser"])
                entry = cache / "entry"
                old = entry.stat()
                entry.write_bytes(b"changed")
                os.utime(entry, ns=(old.st_atime_ns, old.st_mtime_ns))
                with self.assertRaisesRegex(RuntimeError, "审阅后项目或扫描规则已变化"):
                    recycle(cache, ["social"])
                self.assertEqual(entry.read_bytes(), b"changed")
            else:
                self.assertIn("应用仍在运行", cache_row["reason"])
                self.assertFalse(cache_row["stamp"])
            [chat_row] = [row for row in scan_space(folder, Event(), lambda _: None)["files"] if Path(row["path"]) == chat]
            self.assertTrue(chat_row["protectedData"])
            with self.assertRaisesRegex(RuntimeError, "只可查看占用"):
                invoke("space-recycle", **{field: chat_row[field] for field in ("path", "bytes", "modified")})
            self.assertTrue(cache.is_dir() and chat.is_file())

    def test_invalid_or_cross_section_rules_do_not_fall_back_to_all(self):
        for rules in (["browser"], "temp", [1]):
            with self.subTest(rules=rules), self.assertRaisesRegex(RuntimeError, "扫描类别"):
                invoke("cache-scan", section="system", rules=rules)


class SpaceTests(unittest.TestCase):
    def test_case_only_changes_are_counted_once_with_current_spelling(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            original = root / "Example.txt"
            original.write_bytes(b"1234567")
            sub = root / "资料-ABC"
            sub.mkdir()
            (sub / "child").write_bytes(b"abc")
            def scan():
                return scan_space(root, Event(), lambda _: None)["snapshot"]
            before = scan()
            self.assertIs(before["caseSensitive"], False)
            self.assertEqual(set(before["identities"]), {original.name, sub.name})
            changed = original.rename(root / "example.txt")
            renamed = sub.rename(root / "资料-abc")
            self.assertEqual(snapshot_comparison(root, before, scan()), ([], 0, 2))
            changed.write_bytes(b"123456789")
            (renamed / "child").write_bytes(b"xy")
            rows, total, covered = snapshot_comparison(root, before, scan())
            self.assertEqual((total, covered), (2, 2))
            self.assertEqual([(r["name"], r["size"]) for r in rows],
                             [("example.txt", "+2.0 B"), ("资料-abc", "−1.0 B")])
            self.assertEqual((rows[0]["path"], rows[0]["before"], rows[0]["after"]),
                             (str(changed), "7.0 B", "9.0 B"))

    def test_snapshot_different_objects_hardlinks_and_unknown_ids_stay_distinct(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            work = Path(folder)
            root = work / "data"
            root.mkdir()
            original = root / "One"
            original.write_bytes(b"abc")
            def scan():
                return scan_space(root, Event(), lambda _: None)["snapshot"]
            before = scan()
            original.rename(work / "keep")
            changed = root / "one"
            changed.write_bytes(b"abc")
            self.assertEqual(snapshot_comparison(root, before, scan())[1:], (2, 2))
            alias = root / "alias"
            os.link(changed, alias)
            linked = scan()
            self.assertEqual(linked["identities"], {})
            changed.rename(original)
            self.assertEqual(snapshot_comparison(root, linked, scan())[1:], (2, 3))
            with patch("space_analysis.directory_case_sensitive", return_value=None):
                unknown = scan()
                self.assertIsNone(unknown["caseSensitive"])
                self.assertEqual(unknown["identities"], {})
            root.rename(work / "old")
            root.mkdir()
            with self.assertRaisesRegex(ValueError, "目录不匹配"):
                snapshot_comparison(root, before, scan())

    def test_case_matching_requires_two_known_rules_and_unique_evidence(self):
        base = dict(omitted=[], caseSensitive=False, directoryIdentity="a"*64)
        token = "b"*64
        before = dict(base, entries={"One": 4}, identities={"One": token})
        after = dict(base, entries={"one": 6}, identities={"one": token})
        def compare(left, right=after):
            return snapshot_comparison("C:/Example", left, right)
        self.assertEqual(compare(dict(before, complete=False))[1:], (1, 1))
        self.assertEqual(compare(dict(before, entries={}, identities={}, omitted=["One"])), ([], 0, 0))
        for sample in (dict(before, caseSensitive=True), dict(before, caseSensitive=None),
                       dict(before, identities={}), dict(entries=before["entries"], omitted=[])):
            self.assertEqual(compare(sample)[1:], (2, 2))
            self.assertEqual(compare(sample, dict(after, complete=False)), ([], 0, 0))
        for left in (dict(before, entries={"One":4,"ONE":3}),
                     dict(before, entries={"One":4,"other":4}, identities={"One":token,"other":token})):
            self.assertEqual(compare(left)[1:], (3, 3))
        sensitive = dict(base, caseSensitive=True, entries={"One":1, "one":4}, identities={})
        result = compare(sensitive, dict(sensitive, entries={"One":4, "one":3}))
        self.assertEqual([(r["name"], r["size"]) for r in result[0]], [("One","+3.0 B"), ("one","−1.0 B")])
        self.assertEqual(compare(dict(before, entries={"ß": 4}, identities={"ß": token}),
                                 dict(after, entries={"ss": 6}, identities={"ss": token}))[1:], (2, 2))

    def test_snapshot_identity_data_is_optional_bounded_and_validated(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path = Path(folder) / "sample.json"
            def read(**fields):
                data = dict(entries={"a":3}, omitted=[], **fields)
                path.write_text(json.dumps(dict(created="2026-12-27T00:00:00", data=data)), encoding="utf-8")
                return read_saved_snapshot(path)[1]
            self.assertEqual(read()["entries"], {"a":3})
            for fields in (dict(caseSensitive=0), dict(directoryIdentity="broken"), dict(identities=[]),
                           dict(identities={"b":"0"*64}), dict(identities={"a":"z"*64})):
                with self.assertRaisesRegex(ValueError, "统计数据无效"):
                    read(**fields)
            with patch("space_analysis.SNAPSHOT_ENTRIES", 1), patch("space_analysis.entry_identity") as lookup:
                (Path(folder) / "extra").touch()
                lookup.return_value = None
                limited = scan_space(folder, Event(), lambda _: None)["snapshot"]
                self.assertFalse(limited["complete"])
                self.assertEqual(lookup.call_count, 1)
                self.assertEqual(limited["identities"], {})

    def test_catalog_distinguishes_custom_comfy_model_and_chat_data(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root=Path(folder)
            models=root/"models"
            (models/"checkpoints").mkdir(parents=True)
            model=models/"checkpoints"/"sample.safetensors"
            model.write_bytes(b"test")
            rows=invoke("cache-scan",section="models",custom=str(models))["items"]
            match=next(row for row in rows if Path(row["path"])==model)
            self.assertEqual(match["bytes"],4)
            self.assertFalse(match["selected"])
            social=root/"xwechat_files"
            cache=social/"wxid_fixture"/"cache"/"GPUCache"
            cache.mkdir(parents=True)
            (cache/"sample").write_bytes(b"cache")
            (social/"chat.db").write_bytes(b"owned fixture")
            rows=invoke("cache-scan",section="apps",custom=str(social))["items"]
            parent=next(row for row in rows if Path(row["path"])==social)
            self.assertFalse(parent["canClean"])
            self.assertTrue(any(Path(row["path"])==cache for row in rows))

    def test_partial_snapshot_compares_only_observed_entries(self):
        before=dict(entries={"known":5,"never visited":10},omitted=[],complete=True)
        after=dict(entries={"known":8,"other":20},omitted=[],complete=False)
        result=compare_snapshot(Path("C:/Example"),before,after)
        self.assertEqual([(row["name"],row["size"]) for row in result],[("known","+3.0 B")])
        self.assertEqual((result[0]["before"], result[0]["after"]), ("5.0 B", "8.0 B"))

    def test_snapshot_counts_before_truncation_and_distinguishes_unobserved_from_zero(self):
        before = dict(entries={"removed": 200, "zero": 0, "fixed": 20}, omitted=["skipped"])
        after = dict(entries={str(i): i for i in range(1, 111)}, omitted=[])
        after["entries"].update(zero=300, fixed=20, skipped=800)
        rows, total, covered = snapshot_comparison("C:/Example", before, after)
        self.assertEqual((len(rows), total, covered), (100, 112, 113))
        self.assertEqual([(r["before"], r["after"], r["size"]) for r in rows[:3]],
                         [("0.0 B", "300.0 B", "+300.0 B"), ("200.0 B", "—", "−200.0 B"),
                          ("—", "110.0 B", "+110.0 B")])
        limited = dict(entries={"other": 5}, omitted=[], complete=False)
        self.assertEqual(snapshot_comparison("C:/Example", before, limited), ([], 0, 0))
        limited["entries"]["zero"] = 0
        self.assertEqual(snapshot_comparison("C:/Example", before, limited), ([], 0, 1))

    def test_late_cancel_leaves_results_read_only_and_prevents_snapshot(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path = Path(folder) / "设置 %1.txt"
            path.write_bytes(b"1234")
            space = SpaceAnalysis(picker=None)
            with patch("space_analysis.QThreadPool.globalInstance") as pool, patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                space.scan(folder)
                job = pool.return_value.start.call_args.args[0]
                ready = scan_space(folder, job.stop, lambda _: None)
                space.cancel()
                job.signals.done.emit(ready, "")
                self.assertTrue(space.cancelled)
                self.assertFalse(space.canSnapshot)
                self.assertEqual(space.files[0]["path"], str(path))
                self.assertIn("已取消", space.status)
                space.saveSnapshot()
                self.assertFalse(space.snapshotHistory)
                self.assertEqual(path.read_bytes(), b"1234")

    def test_old_disk_scan_signals_and_scan_limit_cannot_enable_recycle(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path = Path(folder) / "data.bin"
            path.write_bytes(b"1234")
            space = SpaceAnalysis(picker=None)
            with patch("space_analysis.QThreadPool.globalInstance"), patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                space.scan(folder)
                old = space._job
                ready = scan_space(folder, old.stop, lambda _: None)
                space.cancel()
                old.signals.done.emit(ready, "")
                self.assertFalse(space.canRecycle)
                space.scan(folder)
                current = space._job
                self.assertTrue(old.stop.is_set())
                current.signals.progress.emit(123)
                old.signals.progress.emit(456)
                old.signals.done.emit(ready, "")
                self.assertIn("123", space.status)
                self.assertIs(space._job, current)
                current.signals.done.emit(dict(ready, reason="已达扫描上限"), "")
                self.assertTrue(space.files and space.canSnapshot)
                self.assertFalse(space.canRecycle)
                space.scan(folder)
                space._job.signals.done.emit(ready, "")
                self.assertTrue(space.canRecycle)

    def test_snapshot_shows_deltas_without_guessing_unread_directories(self):
        before=dict(entries={"photo":3,"unread":10,"removed":8},omitted=["not scanned"])
        after=dict(entries={"photo":7,"not scanned":20},omitted=["unread"])
        result=compare_snapshot(Path("C:/Example"),before,after)
        self.assertEqual([(row["name"],row["size"]) for row in result],[("removed","−8.0 B"),("photo","+4.0 B")])

    def test_snapshot_history_preserves_legacy_and_uses_the_selected_baseline(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            work = Path(folder)
            root = work / "data"
            root.mkdir()
            sample = root / "历史占用.bin"
            space = SpaceAnalysis(picker=None)
            space._path = str(root)
            with patch.dict("os.environ", {"LOCALAPPDATA": str(work)}):
                legacy = space._snapshot_file()
                legacy.parent.mkdir(parents=True)
                old = dict(created="2022-01-02T12:00:00", data=dict(entries={sample.name: 1}, omitted=[]))
                legacy.write_text(json.dumps(old), encoding="utf-8")
                for size in (4, 8):
                    sample.write_bytes(b"x" * size)
                    space._snapshot = scan_space(root, Event(), lambda _: None)["snapshot"]
                    space._saved_current_snapshot = False
                    space.saveSnapshot()
                    space.saveSnapshot()  # A second click on the same scan cannot add a duplicate.
                self.assertEqual(len(space.snapshotHistory), 3)
                self.assertEqual(space.snapshotHistory[-1]["id"], "legacy")
                self.assertEqual(json.loads(legacy.read_bytes()), old)
                self.assertTrue(space.compareSnapshot(space.snapshotHistory[1]["id"]))
                self.assertEqual(space.changes[0]["size"], "+4.0 B")
                self.assertTrue(space.compareSnapshot("legacy"))
                self.assertEqual(space.changes[0]["size"], "+7.0 B")
                self.assertIn("逻辑大小", space.comparisonCoverage)

                other = work / "other"
                other.mkdir()
                space._path = str(other)
                space.refreshSnapshots()
                self.assertEqual(space.snapshotHistory, [])
                self.assertFalse(space.compareSnapshot("legacy"))

    def test_partial_history_preserves_coverage_and_rejects_an_unsafe_entry(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            work = Path(folder)
            root = work / "data"
            root.mkdir()
            for name in ("first", "second"):
                (root / name).write_bytes(b"x")
            space = SpaceAnalysis(picker=None)
            space._path = str(root)
            with patch.dict("os.environ", {"LOCALAPPDATA": str(work)}):
                before = scan_space(root, Event(), lambda _: None, max_entries=1)["snapshot"]
                space._snapshot = before
                space.saveSnapshot()
                saved = space.snapshotHistory[0]
                self.assertEqual(saved["coverage"], "部分范围")
                self.assertIn("已达检查项数上限", before["details"]["reason"])
                visited = next(iter(before["entries"]))
                (root / visited).write_bytes(b"grown")
                (root / "third").write_bytes(b"new")
                space._snapshot = scan_space(root, Event(), lambda _: None)["snapshot"]
                self.assertTrue(space.compareSnapshot(saved["id"]))
                self.assertEqual(space.comparisonInfo["count"], 1)
                self.assertTrue(space.comparisonInfo["partial"])
                self.assertEqual([row["name"] for row in space.changes], [visited])
                self.assertIn("已达检查项数上限", space.comparisonCoverage)
                path = space._snapshot_file().with_suffix("") / saved["id"]
                record = json.loads(path.read_bytes())
                record["data"]["entries"]["../outside"] = 42
                path.write_text(json.dumps(record), encoding="utf-8")
                self.assertFalse(space.compareSnapshot(saved["id"]))
                self.assertEqual(space.changes, [])
                self.assertEqual(space.comparisonInfo, {})

    def test_large_file_changed_since_scan_is_not_recycled(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            path=Path(folder)/"fixture.bin"
            path.write_bytes(b"original")
            entry=scan_space(folder,Event(),lambda _:None)["files"][0]
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError,"目标文件已变化"):
                invoke("space-recycle",path=entry["path"],bytes=entry["bytes"],modified=entry["modified"])
            self.assertEqual(path.read_bytes(),b"changed")

    def test_cache_engine_rejects_unlisted_directory(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            cache = Path(folder) / "Cache"
            cache.mkdir()
            item = cache / "private.bin"
            item.write_bytes(b"owned fixture")
            with self.assertRaisesRegex(RuntimeError, "请重新扫描"):
                invoke("cache-recycle", paths=[str(cache)])
            self.assertEqual(item.read_bytes(), b"owned fixture")

    def test_totals_drill_down_and_read_only(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            sub = root / "中文 目录"
            sub.mkdir()
            small = root / "small.txt"
            large = sub / "large.txt"
            small.write_bytes(b"123")
            large.write_bytes(b"45678")
            result = scan_space(root, Event(), lambda count: None)
            self.assertEqual(result["total"], 8)
            self.assertEqual(result["directories"][0]["bytes"], 5)
            self.assertEqual([entry["bytes"] for entry in result["files"]], [5, 3])
            self.assertEqual(scan_space(sub, Event(), lambda count: None)["total"], 5)
            self.assertEqual(large.read_bytes(), b"45678")
            self.assertEqual(small.read_bytes(), b"123")

    def test_cancelled_and_limited_results_are_explicitly_partial(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            (root / "a").write_bytes(b"a")
            (root / "b").write_bytes(b"b")
            stop = Event()
            limited = scan_space(root, stop, lambda count: None, max_entries=1)
            self.assertEqual((limited["entries"], limited["reason"]), (1, "已达扫描上限"))
            stop.set()
            cancelled = scan_space(root, stop, lambda count: None)
            self.assertEqual((cancelled["entries"], cancelled["reason"]), (0, "已取消"))
            stop.clear()
            partial = scan_space(root, stop, lambda count: stop.set())
            self.assertEqual((partial["entries"], partial["reason"], len(partial["files"])), (1, "已取消", 1))
            self.assertIsNone(partial["snapshot"])

    def test_path_exclusions_skip_subtrees_without_affecting_similar_names(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as folder:
            root = Path(folder)
            storage = root / "data"
            storage.mkdir()
            (storage / "keep.bin").write_bytes(b"keep")
            sibling = root / "data-other.bin"
            sibling.write_bytes(b"other")
            baseline = scan_space(root, Event(), lambda _: None)["snapshot"]
            result = scan_space(root, Event(), lambda _: None, excluded_paths=[str(storage).upper()])
            self.assertEqual((result["total"], result["excluded"]), (5, 1))
            self.assertEqual([row["path"] for row in result["files"]], [str(sibling)])
            self.assertFalse(result["directories"])
            with self.assertRaisesRegex(ValueError, "路径排除规则不同"):
                compare_snapshot(root, baseline, result["snapshot"])
            with self.assertRaisesRegex(ValueError, "所选目录命中"):
                scan_space(storage, Event(), lambda _: None, excluded_paths=[str(storage)])
