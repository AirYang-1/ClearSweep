"""Check the MSI page and its entry points without launching Windows Installer."""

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
    appearance = Appearance(output / "appearance.json", picker=backend.picker)
    fixture = dict(id="msi-fixture", name="应用 A · MSI 示例", category="apps", command="", version="3.0.1",
                   date="未提供", size="未提供", sizeMB=0, publisher="ClearSweep", location=r"C:\ClearSweep Fixture",
                   registryRevision="42", msiProduct="{187662FB-1669-49E6-A00D-66659BF0B486}", readOnly=False)
    protected = dict(fixture, id="msi-read-only", name="应用 B · 受保护组件", category="components", readOnly=True,
                     msiProduct="{282D7F32-4E6B-4475-8D19-7F270D22F338}")
    result = dict(product=fixture["msiProduct"], installedName=fixture["name"], state="已安装", scope="整台电脑",
                  cache="本机缓存缺失", source=r"D:\Original setup", message="Windows Installer 可能要求提供原安装源。",
                  featureStatus="", token="test-token", canModify=True, canRepair=True, canUninstall=True,
                  features=[dict(name="CoreFiles", parent="", state="本机已安装"),
                            dict(name="OptionalTools", parent="CoreFiles", state="未安装")])
    backend._all = [fixture, protected]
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

    def find(name):
        return next(item for item in visual_items(window.contentItem()) if item.objectName() == name and item.isVisible())

    def click(name):
        item = find(name)
        assert item.isEnabled(), name
        point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        assert 0 <= point.x() < window.width() and 0 <= point.y() < window.height(), (name, point)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(230)

    with patch.object(backend, "_submit") as submit:
        click("moreAppActions")
        click("detailMsiAction")
        assert backend.msiPage and submit.call_args.args == ("msi-inspect",)
        backend._completed("msi-inspect", result, "")
        QTest.qWait(230)
        assert find("msiFeatureList").property("count") == 2
        assert inspect_buttons(window)
        assert window.grabWindow().save(str(output / "msi-diagnostics.png"))
        submit.reset_mock()
        for action, accepted, command in (("msiModify", "打开修改向导", "msi-modify"),
                                           ("msiRepair", "开始修复", "msi-repair"),
                                           ("msiUninstall", "启动 MSI 卸载", "msi-uninstall")):
            click(action)
            assert backend.confirmAcceptText == accepted
            if action == "msiUninstall":
                assert window.grabWindow().save(str(output / "msi-confirm.png"))
            click("confirmCancel")
            submit.assert_not_called()
            click(action)
            click("confirmAccept")
            submit.assert_called_once_with(command, app=fixture, token=result["token"])
            submit.reset_mock()
        click("msiProduct-msi-read-only")
        assert submit.call_args.kwargs["app"]["id"] == protected["id"]
        backend._completed("msi-inspect", dict(result, product=protected["msiProduct"], token="", canModify=False,
                                               canRepair=False, canUninstall=False, message="此登记受保护。"), "")
        QTest.qWait(230)
        assert all(not find(name).isEnabled() for name in ("msiModify", "msiRepair", "msiUninstall"))
        click("msiBack")
        assert backend.page == 0
        click("rescueAction")
        click("rescueMsiOverview")
        assert backend.msiPage and find("msiProductList").property("count") == 2
        click("msiBack")
        assert backend.page == 6 and not backend.msiPage
        backend._completed("rescue", dict(input=fixture["location"], target=fixture["location"], kind="目录", signature="",
                                          complete=True, items=[dict(app=fixture, evidence=["登记的安装位置"],
                                                                     canUninstall=False, canReview=True)]), "")
        QTest.qWait(230)
        click("rescueMatchRow")
        click("rescueMsiAction")
        assert backend.msiPage and backend.msiTarget["id"] == fixture["id"]
        click("msiBack")
        QTest.keyClick(window, Qt.Key_K, Qt.ControlModifier)
        QTest.qWait(230)
        find("featureSearchField").setProperty("text", "MSI")
        QTest.qWait(70)
        QTest.keyClick(window, Qt.Key_Return)
        QTest.qWait(230)
        assert backend.msiPage and not backend.msiTarget
    assert not warnings, warnings
    window.close()
    print("MSI UI: details, rescue, feature list, permissions, confirmations and cancellation passed")


if __name__ == "__main__":
    main()
