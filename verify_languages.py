"""Run the language switch, tool finder, settings and inventory with disposable data."""
import os
from pathlib import Path
import sys
import tempfile

from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from appearance import Appearance
from qt_app import Backend
from verify_layout import visual_items


def verify(root, temp, output):
    prefs = Appearance(temp / "appearance.json")
    prefs.setOption("animationsEnabled", False)
    backend = Backend()
    backend.ui_text = prefs.ui_text
    prompts = []
    backend.confirmation.connect(lambda title, message: prompts.append((title, message)))
    backend._submit = lambda *args, **kwargs: False
    fixture = dict(id="fixture", name="设置", publisher="常规", version="3.14", size="1 GB",
                   sizeMB=1024, date="2026-12-13", location=r"C:\测试\设置", command="unused",
                   category="apps", readOnly=False, view="Registry32", iconUrl="")
    backend._all = [fixture]
    backend._filter()
    backend._startup_loaded = True
    backend._startup = [dict(name="设置", command="No command", manage=True, disabled=False,
                             scope="当前用户", state="已注册")]
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    engine.rootContext().setContextProperty("appearance", prefs)
    warnings = []
    engine.warnings.connect(lambda items: warnings.extend(item.toString() for item in items))
    engine.load(QUrl.fromLocalFile(str(root / "Main.qml")))
    assert engine.rootObjects(), warnings
    window = engine.rootObjects()[0]
    window.setMinimumWidth(840)
    window.requestActivate()
    assert QTest.qWaitForWindowActive(window)
    window.resize(1280, 720)
    QTest.qWait(200)

    def find(name):
        item = next((i for i in visual_items(window.contentItem()) if i.objectName() == name and i.isVisible()), None)
        assert item is not None, (name, warnings)
        return item

    def click(name):
        item = find(name)
        center = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
        assert 0 <= center.x() < window.width() and 0 <= center.y() < window.height(), (name, center)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center)
        QTest.qWait(115)

    overflows = []

    def capture(name):
        QTest.qWait(125)
        assert window.grabWindow().save(str(output / f"{name}.png"))
        for item in visual_items(window.contentItem()):
            if not item.isVisible() or item.objectName() != "actionLabelGroup":
                continue
            button = item.parentItem().parentItem()
            origin = item.mapToItem(button, QPointF())
            if origin.x() < -1 or origin.x() + item.width() > button.width() + 1:
                overflows.append((name, button.property("displayLabel"), origin.x(), item.width(), button.width()))
            assert abs(origin.y() + (item.height() - button.height()) / 2) <= 1, name

    def search(query, expected):
        QTest.keyClick(window, Qt.Key_K, Qt.ControlModifier)
        QTest.qWait(170)
        find("featureSearchField").setProperty("text", query)
        QTest.qWait(125)
        result = find("featureResult0")
        texts = [child.property("text") for child in visual_items(result)]
        assert expected in texts, (query, expected, texts)
        QTest.keyClick(window, Qt.Key_Return)
        QTest.qWait(220)

    try:
        search("language", "常规设置")
        click("languageTraditional")
        assert prefs.language == "zh-TW" and find("languageSimplified").property("displayLabel") == "简体中文"
        QTest.keyClick(window, Qt.Key_Right)
        QTest.keyClick(window, Qt.Key_Space)
        QTest.qWait(140)
        assert prefs.language == "en-US", prefs.language
        for language, button, title, query, wallpaper, theme in (
            ("en-US", "English", "General", "壁紙", "Theme wallpaper", "smoke"),
            ("ja-JP", "Japanese", "一般", "WALLPAPER", "テーマの壁紙", "sand"),
        ):
            click("language" + button)
            assert prefs.language == language
            assert find("settingsSectionTitle").property("text") == title
            assert sum(find("language" + suffix).property("selected") for suffix in
                       ("Simplified", "Traditional", "English", "Japanese")) == 1
            prefs.selectTheme(theme)
            prefs.save()
            assert Appearance(prefs.path).language == language
            for width, height, scale in [(1280, 720, 1.0), (1120, 700, 1.15), (840, 700, 1.15)]:
                window.resize(width, height)
                prefs.setOption("fontScale", scale)
                QTest.qWait(170)
                capture(f"{language}-{width}-general")
                for key in ("data", "scan", "integration", "about", "appearance"):
                    click("settingsCategory-" + key)
                    capture(f"{language}-{width}-{key}")
                click("settingsCategory-general")
            window.resize(1120, 700)
            QTest.qWait(180)
            search(query, wallpaper)
            assert window.property("settingsSection") == "appearance"
            assert find("wallpaperShared").property("selected")
            capture(language + "-wallpaper")
            click("navPage2")
            capture(language + "-startup")
            click("navPage0")
            capture(language + "-apps")
            assert find("detailIdentityName").property("text") == fixture["name"]
            assert backend.selected["location"] == fixture["location"]
            click("appViewMenu")
            capture(language + "-view")
            QTest.keyClick(window, Qt.Key_Escape)
            QTest.qWait(170)
            click("uninstallAction")
            QTest.qWait(180)
            assert prompts[-1][0] == ("Uninstall 设置?" if language == "en-US" else "「设置」をアンインストールしますか？")
            assert prompts[-1][1].endswith("\n\n" + fixture["command"])
            capture(language + "-confirm")
            click("confirmCancel")
            QTest.qWait(180)
            assert backend._pending is None
            search("語言" if language == "en-US" else "语言", "General settings" if language == "en-US" else "一般設定")
        click("languageSimplified")
        assert prefs.language == "zh-CN" and find("settingsSectionTitle").property("text") == "常规"
        assert not overflows, overflows
        assert not warnings, warnings
        print("PASS: 4 languages, keyboard, search, 6 settings pages, inventory, startup, 3 sizes, no QML warnings")
    finally:
        window.close()
        engine.deleteLater()
        QTest.qWait(100)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else root / ".qa-languages"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root / "fixtures") as directory:
        os.environ["LOCALAPPDATA"] = directory
        app = QApplication(sys.argv)
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(13)
        app.setFont(font)
        QQuickStyle.setStyle("Basic")
        verify(root, Path(directory), output)
