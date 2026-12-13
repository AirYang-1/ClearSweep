"""Exercise configuration export, preview and confirmation with isolated Qt settings."""
import os
from pathlib import Path
import sys
import tempfile
from time import monotonic

from PySide6.QtCore import QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from appearance import Appearance
from qt_app import Backend, FAVORITES_CATEGORY
from verify_layout import visual_items, inspect_buttons


def main(root, output):
    os.environ["LOCALAPPDATA"] = str(root)
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv)
    QQuickStyle.setStyle("Basic")
    QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\msyh.ttc")
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(13)
    app.setFont(font)
    backend = Backend()
    appearance = Appearance(root / "test-settings.json")
    appearance.setOption("animationsEnabled", False)
    fixture = dict(id="test", name="测试软件", publisher="示例厂商", version="3.0", view="Registry64",
                   date="2026-12-12", sizeMB=12, size="12 MB", category="apps", iconUrl="")
    backend._all = [fixture]
    backend._filter()
    backend.setAppGroup("test", "常用工具")
    backend.setAppFavorite("test", True)
    backend.setAppColumn("version", True)
    backend.picker.browse(str(root))
    backend.navigate(3)
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda items: warnings.extend(item.toString() for item in items))
    backend.operationFailed.connect(lambda title, detail: warnings.append(title + " " + detail))
    engine.rootContext().setContextProperty("backend", backend)
    engine.rootContext().setContextProperty("appearance", appearance)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "Main.qml")))
    assert engine.rootObjects(), warnings
    window = engine.rootObjects()[0]
    window.setMinimumWidth(840)
    window.requestActivate()

    def find(name):
        return next(item for item in visual_items(window.contentItem()) if item.objectName() == name and item.isVisible())

    def click(name):
        item = find(name)
        point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        assert item.isEnabled() and 0 <= point.x() < window.width() and 0 <= point.y() < window.height(), name
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(85)

    def choose(name):
        click(name)
        QTest.qWait(250)
        assert backend.picker.active and backend.picker.folder == str(root), warnings
        backend.picker.accept("sample.json")
        deadline = monotonic() + 5
        while backend.busy and monotonic() < deadline:
            QTest.qWait(20)
        QTest.qWait(350)
        assert not backend.busy and not backend.picker.active and not warnings, warnings

    QTest.qWait(120)
    QTest.keyClick(window, Qt.Key_K, Qt.ControlModifier)
    QTest.qWait(150)
    find("featureSearchField").setProperty("text", "配置迁移")
    QTest.qWait(80)
    QTest.keyClick(window, Qt.Key_Return)
    QTest.qWait(130)
    assert window.property("settingsSection") == "data", warnings
    click("settingsCategory-general")
    click("settingsCategory-data")
    for width, height in ((840, 700), (1120, 700), (1280, 720)):
        window.resize(width, height)
        QTest.qWait(140)
        assert inspect_buttons(window)
        for name in ("configLayout", "configAssignments", "configExclusions"):
            option = find(name)
            label = option.property("contentItem")
            assert label.property("implicitWidth") <= label.width() + 1, (name, label.width(), label.property("implicitWidth"))
            click(name)
            assert not option.property("checked"), name
        assert not find("configImport").isEnabled() and not find("configExport").isEnabled()
        for name in ("configLayout", "configAssignments", "configExclusions"):
            click(name)
        assert window.grabWindow().save(str(output / f"config-{width}.png"))
    click("configExclusions")
    appearance.setOption("animationsEnabled", True)
    choose("configExport")
    assert (root / "sample.json").is_file() and "已导出" in backend.configStatus
    backend.setAppGroup("test", "旧分组")
    backend.setAppFavorite("test", False)
    backend.resetAppColumns()
    choose("configImport")
    dialog = window.findChild(QObject, "confirmationDialog")
    assert dialog.property("visible") and "旧分组 → 常用工具" in dialog.property("message")
    assert window.grabWindow().save(str(output / "preview.png"))
    click("confirmCancel")
    QTest.qWait(240)
    assert backend.selectedAppGroup == "旧分组" and "已取消" in backend.configStatus
    choose("configImport")
    click("confirmAccept")
    deadline = monotonic() + 6
    while backend.busy and monotonic() < deadline:
        QTest.qWait(20)
    QTest.qWait(350)
    assert backend.selectedAppGroup == "常用工具" and "version" in backend.appColumns, (backend.configStatus, backend._pending, warnings)
    choose("configImport")
    assert not dialog.property("visible") and "没有需要" in backend.configStatus
    appearance.selectTheme("sand")
    QTest.qWait(350)
    assert window.grabWindow().save(str(output / "config-light.png"))
    backend.setCategory(FAVORITES_CATEGORY)
    assert len(backend.apps) == 1 and backend.apps[0]["viewGroupTitle"] == "常用工具"
    assert not warnings, warnings
    print("PASS: 840/1120/1280, scope selection, disabled actions, export, cancel, merge, repeat, favorites, no QML warnings")
    window.close()
    engine.deleteLater()
    QTest.qWait(50)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=Path(__file__).parent / "fixtures") as tmp:
        main(Path(tmp), Path(sys.argv[1]))
