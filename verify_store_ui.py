"""Exercise only the Store category, confirmation, system fallback and result UI."""

from pathlib import Path
import sys
from unittest.mock import patch

from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from appearance import Appearance
from desktop_account import DesktopSession, require_account
from qt_app import Backend
from store_apps import _inventory
from verify_layout import inspect_buttons, visual_items


def main():
    app = QApplication(sys.argv)
    if app.platformName() == "offscreen":
        QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\msyh.ttc")
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(13)
    app.setFont(font)
    QQuickStyle.setStyle("Basic")
    root = Path(__file__).resolve().parent
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    account = require_account()
    backend = Backend(DesktopSession(account, account, r"WORKSTATION\Example"))
    appearance = Appearance(output / "appearance.json", picker=backend.picker)
    records = [dict(id="ClearSweep.Fixture_1.0.0.0_neutral__example000001", name="应用 A · 商店测试工具",
                    version="1.0.0.0", publisher="ClearSweep", eligible=True),
               dict(id="ClearSweep.Protected_1.0.0.0_neutral__example000001", name="应用 B · 受保护组件",
                    version="1.0.0.0", publisher="ClearSweep", eligible=False)]
    backend._completed("store", _inventory(records, account), "")
    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\DesktopFixture"
    backend._all = [dict(id="desktop-fixture", name="桌面测试软件", category="apps", readOnly=False,
                         publisher="ClearSweep", version="1.0", date="未提供", location=r"C:\ClearSweep Fixture",
                         key=key, view="Registry64", hive="CurrentUser", source="HKCU\\" + key,
                         registryRevision="12", command=r'"C:\ClearSweep Fixture\uninstall.exe"',
                         iconUrl="", size="12 MB", sizeMB=12)]
    backend._filter()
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

    def find(name, caption=None):
        return next(item for item in visual_items(window.contentItem()) if item.objectName() == name
                    and (caption is None or caption == item.property("text")))

    def click(name, caption=None):
        item = find(name, caption)
        assert item.isVisible() and item.isEnabled(), name
        point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        assert 0 <= point.x() < window.width() and 0 <= point.y() < window.height(), (name, point)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(250)

    with patch.object(backend, "_submit") as submit, patch("qt_app.os.startfile") as settings:
        assert find("appSort").property("count") == 6
        backend.sort(1)
        click("appCategory")
        click("categoryTab4")
        assert find("appSort").property("count") == 4 and backend.sortMode == 0
        click("appSort")
        click("appSortMode4")
        assert backend.sortMode == 4 and find("appSort").property("currentIndex") == 2
        action = find("uninstallAction", "卸载商店应用")
        assert action.isVisible() and not find("toggleQueueSelection").isVisible()
        assert find("storeAppScope").isVisible()
        assert inspect_buttons(window)
        assert window.grabWindow().save(str(output / "store-app.png"))
        click("uninstallAction")
        assert backend.confirmAcceptText == "卸载此应用"
        assert backend.accountLabel in find("confirmationAccount").property("text")
        assert window.grabWindow().save(str(output / "store-confirmation.png"))
        click("confirmCancel")
        submit.assert_not_called()
        click("appNameCell", records[1]["name"])
        assert find("uninstallAction", "打开 Windows 设置").isVisible()
        click("uninstallAction")
        settings.assert_called_once_with("ms-settings:appsfeatures")
        click("appNameCell", records[0]["name"])
        click("uninstallAction")
        click("confirmAccept")
        submit.assert_called_once()
        assert submit.call_args.args == ("uninstall-store",)
        assert submit.call_args.kwargs["app"]["id"] == records[0]["id"]
        backend._completed("uninstall-store", dict(inventory=_inventory(records[1:], account), verified=True,
                                                  message="已核对该应用从当前用户清单移除。"), "")
        QTest.qWait(250)
        assert backend.visibleCount == 1
        assert find("informationClose").isVisible()
        click("informationClose")
        assert find("uninstallAction", "打开 Windows 设置").isVisible()
        click("appCategory")
        click("categoryTab0")
        assert find("appSort").property("count") == 6 and find("appSort").property("currentIndex") == 4
        click("uninstallAction", "卸载软件")
        assert backend.confirmAcceptText == "启动卸载" and not backend.confirmStoreUninstall
        assert backend.accountLabel in find("confirmationAccount").property("text")
        click("confirmCancel")
        assert submit.call_count == 1
    assert not warnings, warnings
    window.close()
    print("Store UI: category, selection, confirmation, cancellation, fallback and result passed")


if __name__ == "__main__":
    main()
