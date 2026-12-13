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
from batch_residual import ACTION as BATCH_RESIDUAL_ACTION
from operations import OperationJournal
from qt_app import Backend
from uninstall_queue import REVIEW, WAITING
from verify_layout import visual_items


def verify(root, temp, output, review_only=False):
    prefs = Appearance(temp / "appearance.json")
    prefs.setOption("animationsEnabled", False)
    backend = Backend()
    backend._journal = OperationJournal(temp / "Operations")
    backend.ui_text = prefs.ui_text
    prompts = []
    backend.confirmation.connect(lambda title, message: prompts.append((title, message)))
    requests = []
    backend._submit = lambda action, **kwargs: requests.append(action) or False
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
        if name == "removeCleanupRegistryAction":
            scroll = find("residualDetailScroll").property("contentItem")
            scroll.setProperty("contentY", max(0, scroll.property("contentHeight") - scroll.height()))
            QTest.qWait(80)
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
            if review_only:
                x = button.mapToScene(QPointF()).x()
                if x < -1 or x + button.width() > window.width() + 1:
                    overflows.append((name, button.objectName(), x, button.width(), window.width()))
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

    def review_flow():
        queue = backend.uninstallQueue
        assert queue.open()
        command = r'"C:\测试\设置 · 文件\移出.exe" /confirm'
        app = queue._snapshot(dict(fixture, name="设置 · 文件", command=command, source=r"HKCU\设置"))
        path = r"C:\测试\共享路径\设置"
        key = r"HKCU\Software\测试\设置 [Registry32]"
        rows = [
            dict(kind="文件夹", path=path, size="3 MB", bytes=3145728, selected=False, canClean=True,
                 evidence="卸载登记的安装目录、卸载程序所在目录；卸载前已记录该目录", risk="可由你审阅后移入回收站"),
            dict(kind="文件", path=path + r"\文件.txt", parent=path, size="3 MB", selected=False, canClean=False,
                 evidence="位于已核验残留目录的第一层", risk="通过所在目录审阅和回收"),
            dict(kind="注册表", path=key, selected=False, canClean=True, registryBackup=app,
                 evidence="已验证登记的安装目录和原卸载程序均已缺失", risk="需要单独确认并先备份 .reg"),
        ]
        assert queue._save([
            dict(app=app, state=REVIEW, message="原卸载器退出代码 0。可打开此软件的残留审阅。"),
            dict(app=dict(app, id="two", name="共享路径"), state=REVIEW, message="原卸载器退出代码 0。"),
            dict(app=dict(app, id="three", name="文件"), state=WAITING, message="等待确认后启动原卸载器。")])
        snapshot = queue._path.read_bytes()
        for language, theme, width in (("en-US", "smoke", 1120), ("ja-JP", "sand", 840)):
            prefs.selectTheme(theme)
            prefs.setOption("fontScale", 1.15)
            prefs.setOption("language", language)
            window.resize(width, 700)
            backend.openUninstallQueue()
            queue._status("已加入 3 项")
            capture(language + "-queue")
            assert find("queueSummary").property("text") == prefs.ui_text("%1 项待运行 · 共 %2 项").replace("%1", "1").replace("%2", "3")
            assert find("queueFeedback").property("text") == prefs.ui_text("已加入 {count} 项").format(count=3)
            click("uninstallQueueRun")
            assert prompts[-1][0] == prefs.ui_text("运行 {count} 项卸载队列？").format(count=1)
            assert prompts[-1][1].endswith(command)
            click("confirmCancel")
            assert backend._pending is None and not queue.running
            click("queueBatchResiduals")
            reports = [dict(target=target, data=dict(items=rows), error="") for target in queue.residual_targets()]
            backend._completed(BATCH_RESIDUAL_ACTION, dict(reports=reports, total=2, cancelled=False), "")
            capture(language + "-batch")
            assert "设置 · 文件" in find("batchResidualFocusTitle").property("text")
            choice = find("batchApp-fixture")
            assert choice.property("displayLabel") == choice.property("text")
            assert choice.property("displayLabel").startswith("设置")
            if not backend.batchResiduals.rows[0]["selected"]:
                click("batchResidualCheck-0")
            click("batchResidualSharedTab")
            capture(language + "-shared")
            assert find("batchResidualFocusTitle").property("text") == path
            click("batchOwner-fixture")
            click("batchResidualOpenReview")
            assert requests.pop() == "cleanup"
            backend._completed("cleanup", dict(items=[dict(item) for item in rows], registryAnchor=app), "")
            capture(language + "-review")
            window.resize(840 if width == 1120 else 1120, 700)
            capture(language + "-review-alt")
            window.resize(width, 700)
            QTest.qWait(120)
            assert find("residualCheckbox").property("checked") and backend.cleanCount == 1
            assert prefs.ui_text("卸载前已记录该目录") in find("residualEvidence").property("text")
            assert "设置 · 文件" in find("operationStatus").property("text")
            click("recycleResidualAction")
            assert prompts[-1][0] == prefs.ui_text("将选中目录移入回收站？")
            assert path in prompts[-1][1] and ("Shared paths" if language == "en-US" else "共有パス") in prompts[-1][1]
            assert backend._pending[1]["paths"] == [path]
            capture(language + "-recycle")
            click("confirmCancel")
            click("residualGroup注册表")
            capture(language + "-registry")
            assert find("residualRisk").property("text") == prefs.ui_text(rows[2]["risk"])
            for action in ("backupRegistryGroupAction", "removeCleanupRegistryAction"):
                click(action)
                assert backend._pending and backend._pending[0] == ("remove-registry" if action == "removeCleanupRegistryAction" else "backup-registry-group")
                assert ".reg" in prompts[-1][1] and prompts[-1][1].endswith(key)
                click("confirmCancel")
                assert backend._pending is None
            for lang, suffix in (("zh-TW", "Traditional"), ("zh-CN", "Simplified"),
                                 (language, "English" if language == "en-US" else "Japanese")):
                click("navPage3")
                click("language" + suffix)
                assert prefs.language == lang
                click("navPage1")
                assert find("residualGroup注册表").property("selected")
                assert find("residualRisk").property("text") == prefs.ui_text(rows[2]["risk"])
                assert backend.cleanCount == 1 and backend.residuals[0]["path"] == path
            assert not requests and queue._path.read_bytes() == snapshot

    try:
        if review_only:
            review_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: queue, shared paths, evidence, 4 languages, canceled actions, no native writes or QML warnings")
            return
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
        if backend.uninstallQueue.available:
            backend.uninstallQueue._lock.unlock()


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
        verify(root, Path(directory), output, "--review" in sys.argv)
