"""Run the serial queue against two isolated Windows fixture installers."""

import json
from pathlib import Path
import shutil
import sys
import time
from uuid import uuid4
import winreg

from PySide6.QtCore import QCoreApplication

from operations import HiddenListings, OperationJournal
from qt_app import Backend, native


UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
VIEW = winreg.KEY_WOW64_64KEY


def register_fixture(parent, owner, name, executable):
    root = parent / ("ClearSweep-E2E-" + owner)
    directory = root / "installed"
    directory.mkdir(parents=True)
    (root / "fixture-owner.txt").write_text(owner, encoding="ascii")
    (directory / "fixture-data.txt").write_text(owner, encoding="ascii")
    shutil.copyfile(executable, root / "helper.exe")
    uninstaller = directory / "uninstall.exe"
    shutil.copyfile(executable, uninstaller)
    key = UNINSTALL_KEY + "\\ClearSweep.E2E." + owner
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | VIEW):
            raise AssertionError("Fixture registration already exists")
    except FileNotFoundError:
        pass
    values = dict(DisplayName=name, DisplayVersion="1.0", Publisher="ClearSweep queue verification",
                  InstallLocation=str(directory), UninstallString=f'"{uninstaller}" --uninstall "{root}"',
                  ClearSweepFixture=owner)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_WRITE | VIEW) as record:
        for field, value in values.items():
            winreg.SetValueEx(record, field, 0, winreg.REG_SZ, value)
    return key, root


def remove_fixture_registration(key, owner):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | VIEW) as record:
            assert winreg.QueryValueEx(record, "ClearSweepFixture")[0] == owner
        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, key, VIEW)
    except FileNotFoundError:
        pass


def main(output):
    source = Path(__file__).resolve().parent / "fixtures" / "InstalledFixture.exe"
    assert source.is_file(), "Build the owned fixture with BuildFixtures.ps1."
    output = output.resolve() / ("queue-" + uuid4().hex)
    output.mkdir(parents=True)
    qt = QCoreApplication([])
    backend = Backend()
    backend._journal = OperationJournal(output / "Operations")
    backend._hidden_listings = HiddenListings(output / "HiddenListings.json")
    queue = backend.uninstallQueue
    family = "ClearSweep queue fixture " + uuid4().hex
    owned = {}

    def wait_until(predicate):
        deadline = time.monotonic() + 95
        while time.monotonic() < deadline:
            qt.processEvents()
            if predicate():
                return
            time.sleep(.015)
        raise AssertionError((backend.status, queue.feedback, queue.rows))

    def inventory():
        data = native("inventory")
        assert not data["warnings"], "Fixture inventory must be complete"
        backend._completed("inventory", data, "")
        return [app for app in data["apps"] if app["key"].casefold() in owned]

    try:
        for suffix in ("A", "B"):
            owner = uuid4().hex
            key, folder = register_fixture(output, owner, family + " " + suffix, source)
            owned[key.casefold()] = (key, owner, folder)
        first, second = sorted(inventory(), key=lambda app: app["name"])
        first_key, _, first_folder = owned[first["key"].casefold()]
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, first_key, 0, winreg.KEY_WRITE | VIEW) as record:
            winreg.SetValueEx(record, "DisplayVersion", 0, winreg.REG_SZ, "2.0")
        try:
            native("uninstall", app=first, fromQueue=True)
        except RuntimeError as error:
            assert "登记已变化" in str(error)
        else:
            raise AssertionError("A stale queue registration reached the original uninstaller")
        assert not (first_folder / "uninstalled.receipt").exists()
        first, second = sorted(inventory(), key=lambda app: app["name"])
        targets = [first["id"], second["id"]]
        launched = []
        submit = backend._submit

        def watch(action, **payload):
            if action == "uninstall":
                assert payload.get("queued") and payload.get("fromQueue")
                app = payload["app"]
                assert app["id"] == targets[len(launched)] and app["key"].casefold() in owned
                if launched:
                    assert (first_folder / "uninstalled.receipt").is_file()
                    assert all(item["id"] != first["id"] for item in backend._all)
                launched.append(app["id"])
            return submit(action, **payload)

        backend._submit = watch
        backend.search(family)
        assert {app["id"] for app in backend.apps} == set(targets)
        queue.toggleSelection()
        for target in targets:
            queue.toggleApp(target)
        queue.addSelected()
        queue.requestStart()
        assert queue.pendingCount == 2 and launched == []
        backend.accept()
        wait_until(lambda: not queue.running and not backend.busy)
        assert launched == targets
        assert all(row["state"] == "待审阅残留" for row in queue.rows)
        for _, owner, folder in owned.values():
            assert (folder / "uninstalled.receipt").read_text() == owner
        records, skipped = backend._journal.list_entries()
        assert skipped == 0 and len(records) == 2
        assert {record["appId"] for record in records} == set(targets)
        group = next(record["id"] for record in records if record["appId"] == first["id"])
        queue.review(first["id"])
        wait_until(lambda: not backend.busy)
        assert backend.page == 1 and backend._cleanup_group == group
        assert any(item["path"] == first["location"] for item in backend._residuals)
        report = dict(ownedFixtures=len(owned), serialLaunch=True, staleRegistrationRejected=True,
                      inventoryRefreshed=True, operationRecords=len(records), residualReview=True)
        (output / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        if queue.available:
            queue._lock.unlock()
        for key, owner, _ in owned.values():
            remove_fixture_registration(key, owner)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "queue-verification")
