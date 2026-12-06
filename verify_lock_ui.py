"""Check lock/retry controls and history grouping without native writes."""

from pathlib import Path
import sys
from unittest.mock import patch

from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from appearance import Appearance
from operations import OperationJournal
from qt_app import Backend
from verify_layout import inspect_buttons, visual_items


def main():
    app = QApplication(sys.argv)
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(13)
    app.setFont(font)
    QQuickStyle.setStyle("Basic")
    root = Path(__file__).resolve().parent
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    backend = Backend()
    backend._journal = OperationJournal(output / "operations")
    appearance = Appearance(output / "appearance.json", picker=backend.picker)
    fixture = dict(id="lock-fixture", name="ClearSweep 占用测试", category="apps", command=r'"C:\Fixture\Uninstall.exe"',
                   version="1.0", date="未提供", size="未提供", sizeMB=0, publisher="ClearSweep", location=r"C:\Fixture",
                   key=r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Fixture", hive="CurrentUser", view="Registry64",
                   source=r"HKEY_CURRENT_USER\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Fixture",
                   registryRevision="42", readOnly=False)
    backend._all = [fixture]
    backend._filter()
    record = backend._journal.start("uninstall", {}, fixture, "")
    backend._journal.complete(record, dict(exitCode=1618, canReview=False, recordPresent=True,
                                          account="S-1-5-21-1-2-3-456"), "")
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    engine.rootContext().setContextProperty("appearance", appearance)
    warnings = []
    engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))
    engine.load(QUrl.fromLocalFile(str(root / "Main.qml")))
    window = engine.rootObjects()[0]
    window.resize(1120, 700)
    window.requestActivate()
    assert QTest.qWaitForWindowActive(window)

    def find(name):
        return next(item for item in visual_items(window.contentItem()) if item.objectName() == name and item.isVisible())

    def click(name):
        item = find(name)
        assert item.isEnabled(), name
        point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        assert 0 <= point.x() < window.width() and 0 <= point.y() < window.height(), (name, point)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(230)

    path = r"C:\Fixture\settings.db"
    rows = [dict(pid=1234, name="测试应用", kind="桌面应用", image=r"C:\Fixture\Editor.exe", start="12345678", canClose=True),
            dict(pid=5678, name="系统测试服务", kind="Windows 服务", image="", start="87654321", canClose=False)]
    result = dict(path=path, rows=rows, message="Windows 报告 2 个占用进程。")
    with patch.object(backend, "_submit") as submit:
        click("moreAppActions")
        click("detailFileLockAction")
        assert backend.lockPage and backend.lockReview.contextName == fixture["name"]
        click("lockReviewBack")
        assert backend.page == 0
        click("navPage5")
        click("historyLockReview")
        assert backend.lockReview.canReviewRetry
        click("checkUninstallRetry")
        assert submit.call_args.args == ("retry-review",)
        backend._completed("retry-review", dict(state="ready", path=path, message="登记与文件已核对。", msiToken=""), "")
        QTest.qWait(230)
        assert find("lockPathInput").property("text") == path
        click("confirmedUninstallRetry")
        click("confirmCancel")
        assert submit.call_count == 1
        click("confirmedUninstallRetry")
        click("confirmAccept")
        assert submit.call_args.args == ("uninstall",) and submit.call_args.kwargs["fromRetry"]
        assert submit.call_args.kwargs["related"] == record["id"]
        click("queryFileLock")
        assert submit.call_args.args == ("file-locks",)
        backend._completed("file-locks", result, "")
        QTest.qWait(230)
        assert find("fileLockOwners").property("count") == 2
        assert inspect_buttons(window)
        assert window.grabWindow().save(str(output / "file-lock-review.png"))
        click("requestLockClose-0")
        click("confirmAccept")
        assert submit.call_args.args == ("lock-close",)
        backend.lockReview.completed("lock-close", dict(exited=False, message="等待确认保存。"), "", submit.call_args.kwargs)
        backend._completed("file-locks", result, "")
        QTest.qWait(230)
        click("requestLockEnd-0")
        assert backend.confirmAcceptText == "结束进程"
        click("confirmCancel")
        assert submit.call_args.args == ("file-locks",)
        click("saveLockReport")
        report = next(r for r in backend._journal.list_entries()[0] if r["action"] == "lock-diagnostic")
        assert report["group"] == record["id"] and "1234" in report["message"]
        click("lockReviewBack")
        backend._lock_error = dict(record, action="recycle", requested=[fixture["location"]])
        backend.operationFailed.emit("回收未完成", "模拟占用")
        backend.changed.emit()
        QTest.qWait(230)
        click("lockFailureAction")
        assert backend.lockPage and backend.lockReview.contextName == fixture["name"]
    assert not warnings, warnings
    window.close()
    print("Lock UI: history, detail and failure entries, retry confirmation, release controls and grouped report passed")


if __name__ == "__main__":
    main()
