"""Verify process release and retry against explicitly owned Windows fixtures."""

import ctypes
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4
import winreg

from bridge_client import invoke
from verify_uninstall_queue import VIEW, register_fixture, remove_fixture_registration


def worker(path, ready, stubborn):
    from PySide6.QtWidgets import QApplication, QWidget

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p,
                                   ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
    assert handle != ctypes.c_void_p(-1).value, ctypes.get_last_error()

    class Window(QWidget):
        def closeEvent(self, event):
            if stubborn:
                event.ignore()
            else:
                event.accept()

    app = QApplication([])
    window = Window()
    window.setWindowTitle("ClearSweep file-lock verification fixture")
    window.resize(380, 100)
    window.show()
    app.processEvents()
    ready.write_text("ready", encoding="ascii")
    try:
        return app.exec()
    finally:
        kernel.CloseHandle(handle)


def start_worker(path, directory, stubborn):
    ready = directory / ("worker-" + uuid4().hex)
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    desktop_python = Path(sys._base_executable).with_name("pythonw.exe")
    child = subprocess.Popen([str(desktop_python), str(Path(__file__).resolve()), "--worker", str(path), str(ready),
                              "stubborn" if stubborn else "normal"], env=environment, creationflags=subprocess.CREATE_NO_WINDOW)
    deadline = time.monotonic() + 15
    try:
        while time.monotonic() < deadline and not ready.is_file():
            assert child.poll() is None, "Owned file-lock worker exited before opening its window"
            time.sleep(.05)
        assert ready.is_file()
        return child
    except BaseException:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        raise


def main(folder):
    output = folder.resolve() / ("locks-" + uuid4().hex)
    output.mkdir(parents=True)
    account = invoke("store-account")["account"]
    assert account, "Run in the actual Windows desktop account."
    fixture_id = uuid4().hex
    name = "ClearSweep retry fixture " + fixture_id
    fixture = Path(__file__).resolve().parent / "fixtures" / "InstalledFixture.exe"
    key, root = register_fixture(output, fixture_id, name, fixture)
    path = root / "installed" / "fixture-data.txt"
    children = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | VIEW) as record:
            app = dict(name=name, version="1.0", publisher="ClearSweep queue verification", location=str(path.parent),
                       command=winreg.QueryValueEx(record, "UninstallString")[0], registryRevision=str(winreg.QueryInfoKey(record)[2]),
                       key=key, hive="CurrentUser", view="Registry64", category="apps", readOnly=False,
                       id="CurrentUser / Registry64/" + key, source="HKEY_CURRENT_USER\\" + key)
        review = dict(app=app, retryAccount=account, retryAfter="", retryPath=str(path))
        pending = dict(review, retryAfter=datetime.now().astimezone().isoformat())
        assert invoke("retry-review", **pending)["state"] == "restart"
        foreign = output / "unrelated.txt"
        foreign.write_text("unrelated", encoding="ascii")
        assert invoke("retry-review", **dict(review, retryPath=str(foreign)))["state"] == "blocked"
        call = dict(path=str(path), caller=os.getpid())
        for stubborn in (False, True):
            worker_process = start_worker(path, output, stubborn)
            children.append(worker_process)
            inspection = invoke("file-locks", **call)
            rows = [row for row in inspection["rows"] if row["pid"] == worker_process.pid]
            assert len(rows) == 1 and rows[0]["canClose"], rows
            owner = rows[0]
            release = dict(call, pid=owner["pid"], start=owner["start"], image=owner["image"])
            assert invoke("retry-review", **review)["state"] == "occupied"
            if stubborn:
                try:
                    invoke("lock-end", **dict(release, start="1"))
                except RuntimeError:
                    assert worker_process.poll() is None
                else:
                    raise AssertionError("A stale PID identity was accepted")
            closed = invoke("lock-close", **release)
            assert closed["exited"] is not stubborn, closed
            if stubborn:
                assert worker_process.poll() is None
                assert invoke("lock-end", **release)["exited"]
            worker_process.wait(timeout=10)
            assert not invoke("file-locks", **call)["rows"]
            assert path.read_text(encoding="ascii") == fixture_id
        assert invoke("retry-review", **review)["state"] == "ready"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_WRITE | VIEW) as record:
            winreg.SetValueEx(record, "DisplayVersion", 0, winreg.REG_SZ, "2.0")
        assert invoke("retry-review", **review)["state"] == "blocked"
        try:
            invoke("uninstall", **review, fromRetry=True)
        except RuntimeError:
            assert not (root / "uninstalled.receipt").exists()
        else:
            raise AssertionError("A stale retry reached the original uninstaller")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | VIEW) as record:
            review["app"] = dict(app, version="2.0", registryRevision=str(winreg.QueryInfoKey(record)[2]))
        assert invoke("retry-review", **review)["state"] == "ready"
        assert invoke("uninstall", **review, fromRetry=True)["canReview"]
        assert (root / "uninstalled.receipt").read_text(encoding="ascii") == fixture_id
        assert invoke("retry-review", **review)["state"] == "gone"
        print(json.dumps(dict(normalClose=True, forceEnd=True, unchangedFile=True, stalePidBlocked=True,
                              occupiedRetryBlocked=True, pendingRebootBlocked=True, changedRegistrationBlocked=True,
                              foreignPathBlocked=True, verifiedFixtureRetry=True, removedRegistrationConfirmed=True)))
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
        remove_fixture_registration(key, fixture_id)


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        sys.exit(worker(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4] == "stubborn"))
    main(Path(sys.argv[1]))
