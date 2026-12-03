"""Exercise all six Qt settings sections and their controls at desktop sizes."""
import json
from pathlib import Path
import sys

from PySide6.QtCore import QPointF, QUrl, Qt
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
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "settings-verification"
    output.mkdir(parents=True, exist_ok=True)
    settings = Appearance(output / "isolated.json")
    settings.setOption("animationsEnabled", False)
    backend = Backend()
    backend._submit = lambda *_args, **_kwargs: None
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("appearance", settings)
    engine.rootContext().setContextProperty("backend", backend)
    warnings = []
    engine.warnings.connect(lambda items: warnings.extend(str(item.toString()) for item in items))
    engine.load(QUrl.fromLocalFile(str(root / "Main.qml")))
    assert engine.rootObjects(), warnings
    window = engine.rootObjects()[0]
    backend.navigate(3)
    window.requestActivate()
    assert QTest.qWaitForWindowActive(window), "Settings test window could not gain focus"
    window.setMinimumWidth(840)

    def find(name):
        return next(item for item in visual_items(window.contentItem()) if item.objectName() == name)

    def midpoint(item):
        return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()

    def click(item):
        point = midpoint(item)
        assert 0 <= point.x() < window.width() and 0 <= point.y() < window.height(), (item.objectName(), point)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(55)

    def check_switch(row_name, switch_name, key):
        row, toggle = find(row_name), find(switch_name)
        copy = find(row_name + "Copy")
        description = find(row_name + "Description")
        assert abs(toggle.y() + toggle.height() / 2 - row.height() / 2) <= .5, row_name
        assert abs(copy.y() + copy.height() / 2 - row.height() / 2) <= .5, row_name
        assert copy.x() + copy.width() + 20 <= toggle.x(), row_name
        assert description.height() >= description.property("contentHeight") - .5, row_name
        for _ in range(2):
            previous = getattr(settings, key)
            click(toggle)
            assert getattr(settings, key) != previous, switch_name
        return toggle.mapToScene(QPointF(toggle.width(), 0)).x()

    reports = []
    sections = ("general", "appearance", "scan", "data", "integration", "about")
    for width, height in ((1280, 720), (1120, 700), (840, 700)):
        window.resize(width, height)
        QTest.qWait(90)
        for section in sections:
            click(find("settingsCategory-" + section))
            assert window.property("settingsSection") == section
            buttons = [find("settingsCategory-" + name) for name in sections]
            assert [button for button in buttons if button.property("selected")] == [find("settingsCategory-" + section)]
            assert inspect_buttons(window), section
            assert window.grabWindow().save(str(output / f"settings-{width}-{section}.png"))
            if section == "general":
                check_switch("compactSettingRow", "compactRowsSwitch", "compactRows")
            if section == "appearance":
                scroll = find("appearanceSettingsScroll").property("contentItem")
                panel = find("interfaceOptionsPanel")
                scroll.setProperty("contentY", min(panel.y() - 12, scroll.property("contentHeight") - scroll.height()))
                QTest.qWait(80)
                positions = [
                    check_switch("motionSettingRow", "animationsSwitch", "animationsEnabled"),
                    check_switch("softLightSettingRow", "softLightSwitch", "backdropEnabled"),
                ]
                assert max(positions) - min(positions) < .5, positions
                assert window.grabWindow().save(str(output / f"switches-{width}.png"))
        reports.append({"size": [width, height], "sections": list(sections)})
    assert not warnings, warnings
    settings.save()
    window.close()
    report = {"devicePixelRatio": app.primaryScreen().devicePixelRatio(), "windows": reports}
    (output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
