"""Run the language switch, tool finder, settings and inventory with disposable data."""
import csv
import os
from datetime import date, timedelta
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QObject, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from appearance import Appearance
from app_meta import THEMES, VERSION
from updates import DEVELOPMENT_FILE
from batch_residual import ACTION as BATCH_RESIDUAL_ACTION
from operations import OperationJournal
from qt_app import Backend, Job, check_desktop
import desktop_account
from uninstall_queue import REVIEW, WAITING
from verify_layout import visual_items


def verify_gate(app, output):
    """Only the probes are simulated. Use the real startup window and its controls."""
    from PySide6.QtGui import QIcon
    mismatch = desktop_account.DesktopSession("A", "B", r"WORKSTATION\Administrator",
                                               "S-1-5-21-1234567890-1234567890-1234567890-1001")
    unknown = desktop_account.DesktopSession("A", "", r"WORKSTATION\Administrator")
    valid = desktop_account.DesktopSession("A", "A")
    for locale, close in (("zh_CN", False), ("en_US", True), ("zh_TW", False), ("ja_JP", True)):
        errors = []
        def interact():
            gate = next(w for w in app.topLevelWindows() if w.objectName() == "accountCheck" and w.isVisible())
            def click_gate(name):
                button = next(i for i in visual_items(gate.contentItem()) if i.objectName() == name)
                center = button.mapToScene(QPointF(button.width()/2, button.height()/2)).toPoint()
                assert gate.geometry().size().height() > center.y() > 0 and 0 < center.x() < gate.width()
                QTest.mouseClick(gate, Qt.LeftButton, Qt.NoModifier, center)
            try:
                assert gate.property("different") and gate.property("desktopName") == mismatch.desktop_name
                accounts = [i for i in visual_items(gate.contentItem()) if i.objectName() == "accountValue"]
                assert len(accounts) == 2 and all(i.property("lineCount") == 1 for i in accounts)
                image = gate.grabWindow()
                assert not image.isNull() and image.save(str(output / (locale + "-mismatch.png")))
                click_gate("accountRetry")
                QTest.qWait(200)
                assert gate.property("retried") and not gate.property("different") and not gate.property("desktopName")
                assert gate.grabWindow().save(str(output / (locale + "-unavailable.png")))
                click_gate("accountClose" if close else "accountRetry")
            except Exception as error:
                errors.append(error)
                gate.close()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: (errors.append("timeout"), app.closeAllWindows()))
        timer.start(5000)
        with patch("qt_app.QLocale.system") as system, patch.object(desktop_account, "probe",
                side_effect=[mismatch, unknown, valid]), patch("qt_app.Backend") as backend:
            system.return_value.name.return_value = locale
            QTimer.singleShot(220, interact)
            result = check_desktop(app, QIcon())
            timer.stop()
            assert not errors, errors
            assert result == (None if close else valid)
            backend.assert_not_called()


def verify(root, temp, output, mode=""):
    if mode == "--account":
        verify_gate(QApplication.instance(), output)
    prefs = Appearance(temp / "appearance.json")
    prefs.setOption("animationsEnabled", False)
    session = desktop_account.probe()
    account = desktop_account.DesktopSession(session.process, session.desktop, r"WORKSTATION\Example")
    if mode in ("--build", "--release-build"):
        info = dict(channel="development" if mode=="--build" else "release", revision="fb6630a88e"*4,
                    dirty=mode=="--build", version=VERSION)
        with patch("qt_app.running_build", return_value=info):
            backend = Backend(account)
    else:
        backend = Backend(account)
    backend._journal = OperationJournal(temp / "Operations")
    backend.ui_text = prefs.ui_text
    prompts = []
    backend.confirmation.connect(lambda title, message: prompts.append((title, message)))
    requests = []
    backend._submit = lambda action, **kwargs: requests.append(action) or False
    fixture = dict(id="fixture", name="设置", publisher="常规", version="3.14", size="1 GB",
                   sizeMB=1024, date="2026-12-13", location=r"C:\测试\设置", command="unused",
                   category="apps", readOnly=False, view="Registry32", iconUrl="", hive="CurrentUser",
                   key="Fixture", source=r"HKEY_CURRENT_USER\Software\Fixture", registryRevision="123")
    backend._all = [fixture]
    backend._filter()
    backend._startup_loaded = True
    backend._startup = [dict(name="设置", command="No command", manage=True, disabled=False, account=session.process,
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
        image = window.grabWindow()
        assert image.save(str(output / f"{name}.png"))
        assert len({image.pixel(x, y) for x in range(30, image.width()-30, 16)
                    for y in range(30, image.height()-30, 16)}) > 8, (name, "empty window content")
        inspect_buttons(name)

    def inspect_buttons(name):
        for item in visual_items(window.contentItem()):
            if not item.isVisible() or item.objectName() != "actionLabelGroup":
                continue
            button = item.parentItem().parentItem()
            if mode:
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

    def startup_state_flow():
        codes = ("enabled", "disabled", "registered", "unknown")
        states = ("已启用", "已禁用", "已注册", "无法确认")
        rows = [dict(name="Example " + str(n), command=r"C:\Demo\设置.exe /open", path="Run",
                     source="Run / Registry64", approval=code, state=states[n], scope="当前用户",
                     manage=code in ("enabled", "registered"), disabled=False, account=session.process)
                for n, code in enumerate(codes)]
        rows.append(dict(rows[0], scope="所有用户（只读）", manage=False))
        rows.append(dict(rows[0], disabled=True, source="ClearSweep 备份", state="可恢复",
                         backupStatus="present", record="fixture.xml", revision="B"*64, approval=""))
        backend.navigate(2)
        prefs.setOption("fontScale", 1.15)
        for lang, theme, width in (("zh-CN","smoke",1120), ("zh-TW","sand",1280),
                                   ("en-US","smoke",1120), ("ja-JP","sand",840)):
            prefs.selectTheme(theme)
            prefs.setOption("language", lang)
            window.resize(width,700)
            backend._completed("startup", dict(items=rows), "")
            QTest.qWait(150)
            assert find("startupList").property("count") == 5
            for index, state in enumerate(states):
                label = find("startupState_" + str(index))
                assert label.property("text") == prefs.ui_text(state) and not label.property("truncated")
            click("startupRow_0")
            assert find("startupChange").isEnabled()
            capture(lang+"-states")
            click("startupStateFilter")
            capture(lang+"-state-filter")
            click("startupFilter_2")
            assert find("startupList").property("count") == 1 and backend.startupIndex == -1
            click("startupRow_1")
            assert not find("startupChange").isEnabled() and not backend.startupBackups
            capture(lang+"-windows-disabled")
            with patch("qt_app.os.startfile") as system:
                click("windowsStartupSettings")
                system.assert_called_once_with("ms-settings:startupapps")
            click("startupRecheck")
            assert requests.pop() == "startup"
            backend._completed("startup", dict(items=[rows[1],rows[0],*rows[2:]]), "")
            QTest.qWait(120)
            assert backend.startupIndex == 0 and not find("startupChange").isEnabled()
            click("startupBackupsTab")
            assert find("startupList").property("count") == 1
            click("startupRow_5")
            assert find("startupChange").isEnabled()
            click("startupEntriesTab")
            assert find("startupList").property("count") == 5
            assert find("startupStateFilter").property("currentIndex") == 0
            click("startupRow_4")
            assert not find("startupChange").isEnabled() and not requests

    def service_flow():
        base = dict(name="Studio Agent",kind="service",code="Studio",target=r"C:\Studio\agent.exe",
                    source=r"HKLM\SYSTEM\CurrentControlSet\Services\Studio",scope="service",
                    account="LocalService",trigger="",state="auto",owner="Example Studio",
                    publisher="Example Ltd.",proof="directory",evidence=r"C:\Studio",
                    runtime="stopped",complete=True,requires=["ExampleRpc"],groups=["Audio"],
                    requiredBy=[],triggers=[],conditions=[])
        second = dict(base,name="Example RPC",code="ExampleRpc",runtime="running",state="manual",
                      source=r"HKLM\SYSTEM\CurrentControlSet\Services\ExampleRpc",requires=[],groups=[],
                      requiredBy=["Studio"],target="",proof="unresolved",owner="",evidence="")
        task = dict(base,kind="task",name="Evening report",code=r"\Studio\Report",source=r"\Studio\Report",
                    scope="user",runtime="ready",state="enabled",account=r"EXAMPLE\Operator",requires=[],
                    groups=[],triggers=["calendar","wnf:off"],conditions=["ac","network"])
        backend.navigate(2)
        with patch("windows_tools.subprocess.Popen") as launch:
            for lang, theme, width in (("zh-CN","smoke",1280), ("zh-TW","sand",1120),
                                       ("en-US","smoke",840), ("ja-JP","sand",840)):
                prefs.selectTheme(theme)
                prefs.setOption("language",lang)
                prefs.setOption("fontScale",1.0 if lang=="zh-CN" else 1.15)
                window.resize(width,700)
                QTest.qWait(120)
                if lang=="zh-CN":
                    search("taskschd.msc",prefs.ui_text("服务与计划任务"))
                else:
                    click("startupServicesTab")
                assert requests.pop()=="startup-origins" and backend.servicesPage
                backend._completed("startup-origins",dict(items=[base,second,task],gaps=[]),"")
                QTest.qWait(120)
                assert find("originList").property("count")==3 and not backend.startupCanChange
                assert find("startupServicesTab").property("selected") and not find("startupOriginsTab").property("selected")
                assert prefs.ui_text("已停止") in find("originDetail_0").property("text")
                capture(lang+"-list")
                click("originInspect")
                assert find("runtimeField3").property("text")=="ExampleRpc"
                assert "Audio" in find("runtimeField4").property("text")
                QTest.keyClick(window,Qt.Key_F5)
                assert not requests
                capture(lang+"-service")
                click("openNativeConsole")
                assert launch.call_args.args[0][-1].lower().endswith("services.msc")
                click("locateRelated")
                assert "ExampleRpc" in find("originDetail_2").property("text")
                click("runtimeFilter")
                click("runtimeKind_1")
                assert find("originList").property("count")==1
                click("runtimeFilter")
                click("runtimeKind_0")
                click("originFilter")
                click("originKind_2")
                find("originSearch").setProperty("text","wnf")
                QTest.qWait(100)
                assert find("originList").property("count")==1
                click("originInspect")
                assert "WNF" in find("runtimeField3").property("text")
                assert prefs.ui_text("网络可用") in find("runtimeField4").property("text")
                capture(lang+"-task")
                click("openNativeConsole")
                assert launch.call_args.args[0][-1].lower().endswith("taskschd.msc")
                click("closeRuntime")
                click("startupRecheck")
                assert requests.pop()=="startup-origins"
                backend._completed("startup-origins",dict(items=[task],gaps=["dependency","state"]),"")
                QTest.qWait(100)
                assert prefs.ui_text("依赖读取受限") in find("originCoverage").property("text")
                click("startupOriginsTab")
                assert requests.pop()=="startup-origins" and not backend.servicesPage
                backend._completed("startup-origins",dict(items=[],gaps=[]),"")
                click("startupEntriesTab")
                assert not requests and not backend.startupOriginsPage and not prompts
            assert launch.call_count==8

    def origin_flow():
        base = dict(name="Example Agent", kind="run", target=r"C:\Example\agent.exe",
                    source=r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run [64]",
                    scope="current", account="", trigger="", state="enabled", owner="Example Studio",
                    publisher="Example Ltd.", proof="directory", evidence=r"C:\Example")
        task = dict(base, name="Example login task", kind="task", scope="user", trigger=r"QA\Reader",
                    account="SYSTEM", state="trigger-off", source=r"\Example\Login", target=r"C:\Windows\System32\cmd.exe",
                    owner="", evidence="", publisher="", proof="host")
        rows = [base, task, dict(task, kind="service", name="Example Service", scope="service", trigger="",
                                target="", state="manual", account="LocalService", proof="unresolved"),
                dict(base, name="!Post install", kind="once", state="once", scope="admin"),
                dict(base, name="Example.lnk", kind="link", source=r"C:\Startup\Example.lnk")]
        backend.navigate(2)
        prefs.setOption("fontScale", 1.15)
        for lang, theme, width in (("zh-CN","smoke",1280), ("zh-TW","sand",1120),
                                   ("en-US","smoke",840), ("ja-JP","sand",840)):
            prefs.selectTheme(theme)
            prefs.setOption("language", lang)
            window.resize(width,700)
            QTest.qWait(150)
            if lang == "zh-CN":
                search("RunOnce", prefs.ui_text("来源与归属"))
            else:
                click("startupOriginsTab")
            assert requests.pop() == "startup-origins" and backend.startupOriginsPage
            backend._completed("startup-origins", dict(items=rows, gaps=[]), "")
            QTest.qWait(100)
            assert find("originList").property("count") == 5 and not backend.startupCanChange
            if lang == "en-US":
                assert find("originSearch").property("placeholderText") == "Search"
            click("originRow_1")
            identity = find("originDetail_0").property("text")
            assert r"QA\Reader" in identity and "SYSTEM" in identity, identity
            assert find("originCopyTarget").isEnabled()
            capture(lang+"-origins")
            click("originUnassigned")
            assert find("originList").property("count") == 2
            click("originFilter")
            capture(lang+"-origins-filter")
            for n in range(6):
                for text in visual_items(find("originKind_" + str(n))):
                    assert not text.property("truncated"), (lang, n, text.property("text"))
            click("originKind_5")
            assert find("originList").property("count") == 1 and not find("originCopyTarget").isEnabled()
            click("originUnassigned")
            click("originFilter")
            click("originKind_0")
            find("originSearch").setProperty("text", "ExaMPle SYSTEM")
            QTest.qWait(85)
            assert find("originList").property("count") == 1
            with patch("qt_app.QGuiApplication.clipboard") as clipboard:
                click("originCopySource")
                clipboard.return_value.setText.assert_called_once_with(task["source"])
                click("originCopyTarget")
                clipboard.return_value.setText.assert_called_with(task["target"])
            find("originSearch").setProperty("text", "")
            QTest.keyClick(window, Qt.Key_F5)
            QTest.qWait(120)
            assert requests.pop() == "startup-origins"
            backend._completed("startup-origins", dict(items=rows[:1], gaps=["task","service"],
                                                        scan=dict(cancelled=True)), "")
            QTest.qWait(90)
            assert prefs.ui_text("部分结果") in find("originCoverage").property("text")
            capture(lang+"-origins-partial")
            click("startupEntriesTab")
            assert not backend.startupOriginsPage and not requests and not prompts

    def batch_flow():
        base = dict(name="Example Agent", command=r"C:\Example\agent.exe /start", account=session.process,
                    path="Run", scope="当前用户", kind="Registry", manage=True, disabled=True,
                    state="可恢复", backupStatus="present", revision="A"*64, batch="a"*32,
                    savedUtc="2026-12-18T10:09:42.0000000Z", record="C:\\Test\\" + "1"*32 + ".xml")
        rows = [base, dict(base, backupStatus="conflict", state="同名冲突", manage=False,
                           record="C:\\Test\\" + "2"*32 + ".xml", savedUtc="2026-12-18T10:10:07.0000000Z"),
                dict(base, name="Archive.lnk", kind="File", state="旧备份", backupStatus="startup-legacy",
                     command=r"C:\Startup\Archive.lnk", batch="", savedUtc="", record="C:\\Test\\old.xml"),
                dict(base, name="Example.lnk", kind="File", state="备份不完整", backupStatus="shortcut-missing",
                     manage=False, command=r"C:\Startup\Example.lnk", batch="b"*32, record="C:\\Test\\missing.xml",
                     savedUtc="2026-12-12T14:15:12.0000000Z")]
        backend.navigate(2)
        prefs.setOption("fontScale", 1.15)
        for lang, theme, width in (("zh-CN","smoke",1280), ("zh-TW","sand",1120),
                                   ("en-US","smoke",840), ("ja-JP","sand",840)):
            prefs.selectTheme(theme)
            prefs.setOption("language", lang)
            window.resize(width,700)
            backend._completed("startup", dict(items=rows), "")
            QTest.qWait(125)
            click("startupBackupsTab")
            assert find("startupList").property("count") == 4
            click("startupRow_1")
            assert not find("startupChange").isEnabled()
            click("startupRow_0")
            assert find("startupChange").isEnabled()
            assert "\n" in find("startupScope_0").property("text")
            capture(lang+"-batches")
            click("startupBatchFilter")
            capture(lang+"-batches-filter")
            for n in range(4):
                item = find("startupBatch_" + str(n))
                for text in visual_items(item):
                    assert not text.property("truncated"), (lang, n, text.property("text"))
            click("startupBatch_1")
            assert find("startupList").property("count") == 2 and backend.startupIndex==0
            click("startupBackupStatusFilter")
            click("startupBackupStatus_2")
            assert find("startupList").property("count")==1 and backend.startupIndex==-1
            click("startupClearFilters")
            click("startupBackupSearch")
            for k in range(5):
                QTest.keyClick(window, Qt.Key_1)
            QTest.qWait(110)
            assert find("startupList").property("count")==1 and backend.startupBackupView["query"]=="11111"
            click("startupRow_0")
            click("startupRecheck")
            assert requests.pop()=="startup"
            backend._completed("startup", dict(items=list(reversed(rows))), "")
            QTest.qWait(130)
            assert backend.startupIndex == 3 and find("startupList").property("currentIndex")==0
            click("startupChange")
            assert backend._pending[0]=="restore" and backend._pending[1]["item"]["record"]==base["record"]
            assert "1"*32+".xml" in prompts[-1][1] and "a"*32 in prompts[-1][1]
            capture(lang+"-batch-confirm")
            click("confirmCancel")
            click("startupClearFilters")
            click("startupBatchFilter")
            click("startupBatch_3")
            assert find("startupList").property("count")==1
            click("startupRow_1")
            assert find("startupChange").isEnabled() and backend.startupSelected["record"].endswith("old.xml")
            capture(lang+"-unbatched")
            click("startupEntriesTab")
            assert not backend._pending and not requests
        # A deep link from recovery must reveal its record even if a previous
        # filter hid it. Use a local journal, no startup writes or Windows probes.
        backend._completed("startup", dict(items=rows), "")
        backend.setStartupBackups(True)
        backend.filterStartupBackups("b"*32,"attention","missing")
        record = backend._journal.start("disable", {}, base, "")
        backend._journal.complete(record, dict(message="Fixture",record=base["record"]), "")
        backend.navigate(5)
        backend.selectHistory(record["id"])
        QTest.qWait(160)
        click("locateStartupBackupAction")
        assert requests.pop()=="startup"
        recent = [dict(base, batch=f"{n+1:032x}", savedUtc=f"2026-12-{n+19:02}T05:00:00.0000000Z",
                       record=f"C:\\Test\\fixture-{n}.xml") for n in range(10)]
        backend._completed("startup",dict(items=rows+recent),"")
        QTest.qWait(180)
        assert backend.page==2 and backend.startupIndex==0 and backend.startupBackups
        assert find("startupList").property("count")==14 and find("startupList").property("currentIndex")==11
        assert find("startupList").property("contentY")>0
        click("startupBatchFilter")
        capture("many-batches")
        QTest.keyClick(window, Qt.Key_End)
        QTest.keyClick(window, Qt.Key_Return)
        QTest.qWait(150)
        assert backend.startupBackupView["batch"]=="unbatched" and backend.startupIndex==-1

    def account_flow():
        for language, width in (("zh-CN", 1280), ("zh-TW", 1120), ("en-US", 840), ("ja-JP", 840)):
            prefs.setOption("language", language)
            prefs.setOption("fontScale", 1.15 if width == 840 else 1)
            window.resize(width, 720)
            backend.navigate(2)
            backend._completed("startup", dict(items=backend._startup, warnings=["skipped"]), "")
            backend.selectStartup(0)
            QTest.qWait(180)
            assert backend.accountLabel in find("startupAccount").property("text")
            capture(language + "-startup")
            backend.changeStartup()
            QTest.qWait(150)
            assert backend.accountLabel in find("confirmationAccount").property("text")
            capture(language + "-account-confirm")
            click("confirmCancel")
            assert not backend._pending and not requests
            original = backend._startup[:1]
            sample = dict(original[0], name="Editor.lnk", command=r"C:\Startup\Editor.lnk",
                          record=r"C:\Test\backup.xml", disabled=True, manage=False, state="备份不完整",
                          backupStatus="shortcut-missing", revision="A"*64)
            backend._completed("startup", dict(items=original+[sample], warnings=[]), "")
            click("startupBackupsTab")
            backend.selectStartup(1)
            QTest.qWait(100)
            assert not find("startupChange").isEnabled()
            assert backend.status == "启动管理 · 恢复时将再次核对备份与原位置"
            assert find("startupCheckText").property("text") == prefs.ui_text("缺少备份的快捷方式")
            capture(language + "-startup-missing")
            click("startupRecheck")
            assert requests.pop() == "startup"
            updated = dict(sample, manage=True, backupStatus="present", state="可恢复")
            backend._completed("startup", dict(items=original+[updated], warnings=[]), "")
            QTest.qWait(100)
            assert backend.startupIndex == 1 and find("startupChange").isEnabled()
            capture(language + "-startup-ready")
            click("startupChange")
            assert backend._pending[0] == "restore"
            click("confirmCancel")
            click("startupEntriesTab")
            assert backend.status == "启动管理 · 1 个入口 · 系统范围只读"
            backend._completed("startup", dict(items=original, warnings=[]), "")
            assert not backend._pending and not requests
            backend.navigate(3)
            window.setProperty("settingsSection", "integration")
            QTest.qWait(170)
            assert any(item.property("text") == backend.accountLabel and item.isVisible()
                       for item in visual_items(window.contentItem()))
            capture(language + "-account-settings")

    def uninstall_flow():
        target = dict(fixture, name="ClearSweep Demo", publisher="Example Studio", version="3.14.0",
                      key=r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\ClearSweepDemo",
                      command=r'"C:\Program Files\ClearSweep Demo\remove.exe" /confirm')
        target["source"] = "HKEY_CURRENT_USER\\" + target["key"]
        second = dict(target, id="other", version="3.15.0", command="different")
        backend._all = [target, second]
        backend._filter()
        info = window.findChild(QObject, "informationDialog")
        for language, theme, width in (("zh-CN", "smoke", 1280), ("zh-TW", "sand", 1120),
                                       ("en-US", "smoke", 1120), ("ja-JP", "sand", 840)):
            prefs.setOption("language", language)
            prefs.setOption("fontScale", 1.15 if width < 1280 else 1)
            prefs.selectTheme(theme)
            window.resize(width, 720)
            backend.select(second["id"])
            QTest.qWait(160)
            listing = find("applicationList")
            action = find("appQuickUninstall-fixture")
            assert action.mapToItem(listing, QPointF(action.width(), 0)).x() < listing.width() - 6
            assert find("appNameCell").width() >= 130
            assert listing.property("showDate") == (width >= 1120)
            capture(language + "-list")
            click("appQuickUninstall-fixture")
            assert backend.selected["id"] == second["id"]
            assert backend._pending[1]["app"]["id"] == target["id"]
            assert all(target[field] in prompts[-1][1] for field in ("publisher", "version", "source", "view", "command"))
            capture(language + "-row")
            click("confirmCancel")
            assert not requests and backend._pending is None
            backend.select(target["id"])
            click("uninstallAction")
            assert prompts[-1] == prompts[-2]
            target["registryRevision"] = str(int(target["registryRevision"]) + 1)
            click("confirmAccept")
            assert not requests and backend._pending is None
            assert info.property("visible") and info.property("title") == prefs.ui_text("未启动卸载")
            assert info.property("message") == prefs.ui_text("卸载登记已变化或无法核对，请刷新后重新选择软件。")
            capture(language + "-changed")
            click("informationClose")
            click("uninstallAction")
            click("confirmAccept")
            assert requests == ["uninstall"]
            requests.clear()
        click("toggleAppDetails")
        assert listing.property("showDate") and listing.property("showSize")

    def disk_flow():
        from threading import Event
        from space_analysis import scan_space

        space = backend.space
        tr = prefs.ui_text

        def finished():
            for _ in range(200):
                if not space.busy:
                    break
                QTest.qWait(20)
            QTest.qWait(100)
            assert not space.busy and space.canSnapshot, space.status

        for language, theme in (("en-US", "smoke"), ("ja-JP", "sand")):
            prefs.selectTheme(theme)
            prefs.setOption("language", language)
            prefs.setOption("fontScale", 1.15)
            window.resize(840, 700)
            target = temp / (language + " 设置 %1 {size}")
            sub = target / "文件 · 设置 ABC"
            sub.mkdir(parents=True)
            file = sub / ("设置 · " + "long name " * 6 + "%1.bin")
            file.write_bytes(b"x" * 2048)
            social = sub / "xwechat_files"
            social.mkdir()
            chat = social / "chat.db"
            chat.write_bytes(b"test")
            backend.navigate(4)
            QTest.qWait(150)
            assert find("diskUsageTab").property("selected")
            click("spaceDirectoriesTab")
            click("spaceScanAction")
            backend.picker.browse(str(target))
            QTest.qWait(125)
            click("pickerAccept")
            finished()
            assert find("spacePath").property("text") == str(target)
            assert find("spaceItemName").property("text") == sub.name
            assert tr("已检查 {count} 项").format(count=4) in find("spaceScanStatus").property("text")
            capture(language + "-disk")
            click("spaceDrillDown")
            finished()
            assert space.path == str(sub)
            click("spaceFilesTab")
            assert find("protectedSpaceData").property("text") == tr("社交数据 · 只读")
            backend.recycleSpaceFile(str(chat))
            assert not backend._pending
            assert find("spaceItemDetail").property("text") == str(file)
            capture(language + "-disk-files")
            click("spaceExplainAction")
            assert str(file) in find("explanationPath").property("text")
            click("closeExplanation")
            click("spaceRecycleAction")
            assert backend._pending[0] == "space-recycle" and backend._pending[1]["path"] == str(file)
            assert prompts[-1] == (tr("将此文件移入回收站？"), "2.0 KiB\n\n" + str(file))
            assert find("confirmAccept").property("displayLabel") == tr("移入回收站")
            click("confirmCancel")
            assert not backend._pending and not requests
            window.resize(1120, 700)
            capture(language + "-disk-wide")
            click("spaceUpAction")
            finished()
            click("saveSnapshotAction")
            assert len(space.snapshotHistory) == 1 and not space.canSaveSnapshot
            saved = space._snapshot_file().with_suffix("") / space.snapshotHistory[0]["id"]
            original = saved.read_bytes()
            file.write_bytes(b"y" * 8192)
            sub = sub.rename(target / "文件 · 设置 abc")
            file = sub / file.name
            chat = sub / "xwechat_files" / chat.name
            for i in range(104):
                (target / f"新增 {i}.txt").write_bytes(b"x")
            click("rescanSpaceAction")
            finished()
            window.resize(840, 700)
            click("snapshotHistoryAction")
            assert find("spaceItemDetail").property("text") == tr("完整范围")
            capture(language + "-snapshots")
            click("compareSnapshotAction")
            assert space.comparisonInfo["count"] == 105 and find("spaceResults").property("count") == 100
            assert space.comparisonInfo["covered"] == 105 and space.changes[0]["path"] == str(sub)
            assert find("spaceItemDetail").property("text") == tr("历史 %1 → 本次 %2").replace("%1", "2.0 KiB").replace("%2", "8.0 KiB")
            assert find("spaceItemSize").property("text") == "+6.0 KiB"
            assert any(item.objectName() == "spaceItemDetail" and
                       item.property("text") == tr("仅本次记录 · %1").replace("%1", "1.0 B")
                       for item in visual_items(find("spaceResults")))
            title = find("spaceComparisonTitle").property("text")
            assert "105" in title and "100" in title
            assert tr("完整范围") in find("spaceSnapshotDetail").property("text")
            capture(language + "-comparison")
            click("saveSnapshotAction")
            assert len(space.snapshotHistory) == 2 and find("spaceComparisonTitle").property("text") == title
            for lang in ("zh-CN", "zh-TW", language):
                prefs.setOption("language", lang)
                QTest.qWait(90)
                assert find("spaceItemName").property("text") == sub.name
                assert tr("逻辑大小 · 历史：") in find("spaceSnapshotDetail").property("text")
            click("backToSnapshotHistory")
            assert find("spaceResults").property("count") == 2
            with patch("space_analysis.QThreadPool.globalInstance") as pool:
                click("rescanSpaceAction")
                job = pool.return_value.start.call_args.args[0]
                job.signals.progress.emit(1234)
                assert "1,234" in find("spaceScanStatus").property("text")
                click("spaceScanAction")
                assert space.stopping and not find("spaceScanAction").isEnabled()
                job.signals.done.emit(scan_space(target, Event(), lambda _: None), "")
                QTest.qWait(100)
            assert space.cancelled and not find("compareSnapshotAction").isEnabled()
            assert not find("saveSnapshotAction").isEnabled()
            click("spaceFilesTab")
            assert not find("spaceRecycleAction").isEnabled()
            capture(language + "-disk-cancelled")
            assert saved.read_bytes() == original and file.read_bytes() == b"y" * 8192
            assert chat.read_bytes() == b"test" and not requests

            # Two partial samples of the same folder with no comparable entries.
            limited = temp / ("partial-" + language)
            limited.mkdir()
            (limited / "one.bin").write_bytes(b"before")
            (limited / "two.bin").write_bytes(b"before")
            with patch("space_analysis.QThreadPool.globalInstance") as pool:
                for index in range(2):
                    space.scan(str(limited))
                    sample = scan_space(limited, Event(), lambda _: None, max_entries=1)
                    pool.return_value.start.call_args.args[0].signals.done.emit(sample, "")
                    QTest.qWait(90)
                    assert tr("已达检查项数上限") in find("spaceScanStatus").property("text")
                    if not index:
                        click("saveSnapshotAction")
                        for filename in ("three.bin", "four.bin"):
                            (limited / filename).write_bytes(b"after")
                        for filename in ("one.bin", "two.bin"):
                            (limited / filename).rename(temp / (language + "-" + filename))
            click("snapshotHistoryAction")
            click("compareSnapshotAction")
            assert space.comparisonInfo["partial"] and not space.comparisonInfo["covered"]
            assert find("spaceEmptyState").property("text") == tr("两次扫描没有共同读完的项目，请重新扫描。")
            capture(language + "-disk-no-overlap")
            backend.navigate(0)
            QTest.qWait(120)

    def history_flow():
        from html import escape
        journal = backend._journal
        path = r"C:\测试\设置 · %1 {name}"
        app = dict(fixture, name="设置 · <Example> & %1", location=path, source=r"HKCU\Software\测试")
        backend._all = [app]
        backend._filter()
        backend.select(app["id"])
        uninstall = journal.start("uninstall", {}, app, "")
        journal.complete(uninstall, dict(exitCode=3010, canReview=False, recordPresent=True), "")
        group = uninstall["id"]
        cleanup = journal.start("recycle", dict(paths=[path], backupFiles=True), app, group)
        journal.complete(cleanup, dict(items=[dict(path=path, recycledPath="bin-receipt")],
                                      backups=[dict(path=path, backupId="a" * 32)],
                                      message="已保存独立备份并移入回收站。"), "")
        registry = journal.start("remove-registry", {}, app, "")
        journal.complete(registry, dict(path=app["source"], view="Registry32", account="test", digest="",
                                        backup="registry.reg", message="已备份：registry.reg"), "")
        other = journal.start("disable", {}, dict(app, id="other"), "")
        journal.complete(other, dict(record="other-record", message="已备份并禁用启动入口。"), "")
        snapshot = {p: p.read_bytes() for p in journal.root.glob("*.json")}
        tr = prefs.ui_text

        def query(value):
            find("historySearch").setProperty("text", value)
            QTest.qWait(110)

        def statuses(*values):
            backend._recovery_statuses = dict(record=backend.selectedHistory["id"], states=list(values))
            backend.recoveryStatusesChanged.emit()
            QTest.qWait(85)

        with patch.object(backend, "_start_recovery_check"):
            for language, theme, width in (("zh-CN", "smoke", 1280), ("zh-TW", "sand", 1120),
                                           ("en-US", "smoke", 1120), ("ja-JP", "sand", 840)):
                prefs.selectTheme(theme)
                prefs.setOption("fontScale", 1.15)
                prefs.setOption("language", language)
                window.resize(width, 700)
                backend.showSelectedAppHistory()
                QTest.qWait(160)
                assert {row["id"] for row in backend.history} == {group, cleanup["id"], registry["id"]}
                assert find("historySearch").property("placeholderText") == tr("软件、操作、结果或编号")
                query(app["name"] + " Uninstall")
                assert backend.selectedHistory["id"] == group
                query("missing-query")
                assert not find("historyExportAction").isEnabled()
                for lang in ("zh-CN", "zh-TW", "ja-JP", "en-US"):
                    query(prefs.localized("待重启", lang))
                    assert backend.selectedHistory["id"] == group and find("historyExportAction").isEnabled()
                assert tr("卸载软件") in find("historySummary").property("text")
                assert "3010" not in find("historyDiagnostic").property("text")
                capture(language + "-history")
                window.resize(840, 700)
                capture(language + "-history-compact")
                state = find("historyRowState")
                assert state.property("text") == tr("待重启") and state.property("implicitWidth") <= state.width() + 1
                click("historyExportAction")
                report = temp / (language + "-设置「%1」.html")
                backend.picker.accept(str(report))
                QTest.qWait(100)
                hidden = report.read_text(encoding="utf-8")
                assert f'lang="{language}"' in hidden and tr("操作编号") in hidden
                assert tr("路径和诊断详情已隐藏") in hidden and escape(app["name"]) in hidden
                assert all(s not in hidden for s in (path, "bin-receipt", "3010", app["source"], "<Example>"))
                assert hidden.index(group) < hidden.index(cleanup["id"]) and other["id"] not in hidden
                click("historyPathsAction")
                assert tr("卸载登记仍存在。") in find("historyDiagnostic").property("text")
                click("historyExportAction")
                backend.picker.accept(str(report))
                QTest.qWait(100)
                assert find("pickerNotice").property("text") == tr("文件「{name}」已存在。确认替换？").format(name=report.name)
                assert report.read_text(encoding="utf-8") == hidden
                backend.picker.accept(str(report))
                QTest.qWait(100)
                shown = report.read_text(encoding="utf-8")
                assert all(s in shown for s in (tr("卸载结果报告"), tr("独立文件备份"), tr("回收残留"),
                                                path, "bin-receipt", "3010", app["source"], tr("卸载登记仍存在。")))
                assert registry["id"] not in shown and other["id"] not in shown
                click("historyPathsAction")
                click("historyRelatedRecovery")
                assert backend.selectedHistory["id"] == cleanup["id"]
                assert find("historyCount").property("text").endswith(" · 1")
                statuses("present", "conflict")
                assert find("recoveryStateLabel1").property("text") == tr("原位置已有同名项目")
                assert not find("restoreFileBackupAction").isEnabled()
                scroll = find("historyDetailScroll").property("contentItem")
                scroll.setProperty("contentY", max(0, scroll.property("contentHeight") - scroll.height()))
                QTest.qWait(100)
                capture(language + "-recovery")
                click("recheckBackup1")
                assert not find("restoreFileBackupAction").isEnabled() and not find("recheckBackup1").isEnabled()
                statuses("present", "modified")
                assert not find("restoreFileBackupAction").isEnabled() and find("recheckBackup1").isEnabled()
                assert find("recoveryStateLabel1").property("text") == tr("备份内容已变化，已停止恢复。")
                with patch.object(backend, "_open_recovery_location") as browse:
                    (journal.root.parent / "FileBackups").mkdir(exist_ok=True)
                    click("browseBackup1")
                    browse.assert_called_once_with(str(journal.root.parent / "FileBackups"))
                window.resize(width, 700)
                QTest.qWait(110)
                statuses("present", "present")
                assert find("restoreFileBackupAction").isEnabled()
                scroll = find("historyDetailScroll").property("contentItem")
                restore = find("restoreFileBackupAction")
                scroll.setProperty("contentY", max(0, min(scroll.property("contentHeight") - scroll.height(),
                                                        restore.mapToItem(scroll, QPointF()).y() - 40)))
                QTest.qWait(80)
                click("restoreFileBackupAction")
                assert backend._pending[1]["backupId"] == "a" * 32 and backend._pending[1]["related"] == group
                assert prompts[-1][0] == tr("将备份恢复到原位置？") and prompts[-1][1].endswith("\n\n" + path)
                capture(language + "-restore")
                click("confirmCancel")
                assert backend._pending is None and not requests
                click("historyClearScope")
                assert backend.historyAppName == app["name"] and find("historyCount").property("text").endswith(" · 2")
                query("移除孤立登记")
                statuses("registry-clear")
                assert backend.selectedHistory["id"] == registry["id"] and scroll.property("contentY") == 0
                assert find("registryBackupView0").property("text") == tr("原登记视图 · 32 位")
                capture(language + "-registry")
                click("historyClearScope")
                query("disable startup")
                assert backend.selectedHistory["id"] == other["id"]
                for lang in ("zh-TW", "zh-CN"):
                    prefs.setOption("language", lang)
                    QTest.qWait(90)
                    assert find("locateStartupBackupAction").property("displayLabel") == tr("定位启动项备份")
                    assert backend.selectedHistory["id"] == other["id"]
                backend.navigate(0)
                QTest.qWait(140)
        assert not requests and {p: p.read_bytes() for p in journal.root.glob("*.json")} == snapshot

        # A related app gets a scoped view of the original receipt and backup.
        child = path + r"\User Data"
        linked = dict(app, id="linked", name="Companion", location=child)
        removal = journal.start("uninstall", {}, linked, "")
        journal.complete(removal, dict(exitCode=0, canReview=True, recordPresent=False), "")
        private = r"D:\Private"
        scope = [dict(path=path, bytes=3145728, included=[child],
                      links=[dict(group=removal["id"], app=linked["name"], appId=linked["id"],
                                  path=child, relation="随父目录处理")]),
                 dict(path=private, bytes=1048576, included=[], links=[])]
        shared = journal.start("recycle", dict(paths=[path, private], reviewScope=scope, backupFiles=True), app, group)
        journal.complete(shared, dict(items=[dict(path=path, recycledPath="shared-bin")],
                                      backups=[dict(path=path, backupId="d"*32)]), "locked " + private)
        with patch.object(backend, "_start_recovery_check"):
            for language, width in (("zh-CN", 1280), ("ja-JP", 840)):
                prefs.setOption("language", language)
                window.resize(width, 720)
                backend.navigate(5)
                QTest.qWait(180)
                backend.selectHistory(removal["id"])
                QTest.qWait(120)
                click("historyRelatedRecovery")
                assert backend.selectedHistory["id"] == shared["id"]
                assert backend.selectedHistory["state"] == "完成"
                assert len(backend.history) == 1
                hidden = find("historyReviewDetails").property("text")
                assert tr("随父目录处理") in hidden and path not in hidden
                click("historyPathsAction")
                shown = find("historyReviewDetails").property("text")
                assert shown.count(child) == 1 and private not in shown
                capture(language + "-shared-receipt")
                click("historyClearScope")
                backend.navigate(0)
                QTest.qWait(100)
            assert not requests

    def paged_history_flow():
        import json
        journal = backend._journal = OperationJournal(temp / "PagedOperations")
        journal.root.mkdir()
        old, recent = "20260101-010203-000000-" + "a"*32, "20261227-010203-000000-" + "b"*32
        item_id = "f"*32
        def save(identity, **changes):
            row = dict(id=identity, group=identity, time="2026-12-27T01:02:03", action="uninstall",
                       app="Example", label="卸载软件", appId="other", location="", source="", version="",
                       state="完成", message="done", items=[], requested=[])
            row.update(changes)
            (journal.root / (identity + ".json")).write_text(json.dumps(row), encoding="utf8")
        save(old, app="Archive Kit", appId="first", time="2026-01-01T01:02:03", action="recycle",
             label="回收残留", fileBatch="a"*32, requested=["private-path"],
             items=[dict(kind="独立文件备份", backupId=item_id, backup="backup-only", path="private-path")])
        for i in range(249):
            save(f"202606-{i:03}", app=f"Example {i}")
        save(recent, app="Archive Kit", appId="first", group=old, action="restore-files", label="从备份恢复目录")
        (journal.root / "202602-broken.json").write_text("{", encoding="utf8")
        before = {p: p.read_bytes() for p in journal.root.iterdir()}

        def wait_index():
            # Run Qt's event loop so the Python I/O worker can acquire the GIL.
            if backend.historyLoading:
                loop = QEventLoop()
                timer = QTimer()
                timer.setSingleShot(True)
                timer.timeout.connect(loop.quit)
                backend.historyRowsChanged.connect(loop.quit)
                timer.start(5000)
                loop.exec()
                timer.stop()
                backend.historyRowsChanged.disconnect(loop.quit)
            assert not backend.historyLoading, "History worker did not complete"
            QTest.qWait(100)

        with patch.object(backend, "_start_recovery_check"):
            for language, width in (("zh-CN", 1280), ("zh-TW", 840), ("en-US", 840), ("ja-JP", 840)):
                prefs.setOption("language", language)
                prefs.setOption("fontScale", 1.15)
                prefs.selectTheme("smoke" if language in ("zh-CN", "en-US") else "sand")
                window.resize(width, 720)
                backend.navigate(5)
                assert backend.historyLoading and not backend.selectedHistory
                wait_index()
                assert backend.historyTotal == 251 and backend.historyPages == 2
                assert "1" in find("historyReadWarning").property("text")
                if backend.historyPage == 2:
                    click("historyPrevious")
                assert not find("historyPrevious").isEnabled()
                click("historyNext")
                assert backend.historyPage == 2 and backend.selectedHistory["id"] == old
                assert not find("historyNext").isEnabled()
                assert old in find("historyOperationId").property("text")
                capture(language + "-history-page-2")
                with patch("qt_app.QGuiApplication") as gui:
                    click("historyCopyId")
                    gui.clipboard.return_value.setText.assert_called_once_with(old)
                    assert find("historyCopyId").property("iconName") == "check"
                QTest.keyClick(window, Qt.Key_F5)
                wait_index()
                assert backend.historyPage == 2 and backend.selectedHistory["id"] == old
                click("historyPrevious")
                assert backend.historyPage == 1 and backend.selectedHistory["id"] == recent
                click("historyRelatedRecovery")
                assert backend.historyTotal == 1 and backend.selectedHistory["id"] == old
                click("historyClearScope")
                find("historySearch").setProperty("text", item_id)
                QTest.qWait(80)
                assert backend.historyTotal == 1 and backend.selectedHistory["id"] == old
                click("historyExportAction")
                report = temp / (language + "-cross-page.html")
                backend.picker.accept(str(report))
                QTest.qWait(90)
                content = report.read_text(encoding="utf8")
                assert content.index(old) < content.index(recent) and "Example" not in content
                assert "private-path" not in content and "backup-only" not in content
                backend.navigate(0)
                QTest.qWait(90)
        assert not requests and {p: p.read_bytes() for p in journal.root.iterdir()} == before

    def tracked_recovery_flow():
        from threading import Event
        from test_tracking_recovery import fixture as tracked_fixture, proof
        import tracking_engine as tracking
        import tracking_recovery as review
        tracker = backend.tracking
        report,current,file = tracked_fixture(temp)
        with patch.object(review,"invoke",side_effect=proof):
            review.seal(report,session.process,Event(),lambda *_:None)
        tracking.save_report(temp,session.process,report)
        backend.navigate(8)
        tracker.load_local(report)
        def ready():
            for i in range(160):
                if not tracker.busy:
                    break
                QTest.qWait(25)
            QTest.qWait(110)
            assert not tracker.busy and not tracker.error,(tracker.error,warnings)
        for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
            prefs.setOption("language",language)
            prefs.setOption("fontScale",1.15)
            window.resize((1280,1120,840,840)[n],700)
            prefs.selectTheme("smoke" if n%2 else "sand")
            QTest.qWait(180)
            click("trackingFilter_all")
            capture(language+"-tracked-recovery")
            with patch.object(review,"invoke",return_value=dict(kind="uninstall",app=current)):
                click("checkTracked_0")
                ready()
                assert current["command"] in prompts[-1][1]
                click("confirmCancel")
            with patch.object(review,"invoke",return_value=dict(kind="orphan",app=current)):
                click("checkTracked_0")
                ready()
                assert current["source"] in prompts[-1][1] and current["command"] not in prompts[-1][1]
                click("confirmCancel")
            with patch.object(review,"invoke",side_effect=proof):
                click("checkTracked_1")
                ready()
                assert str(file) in prompts[-1][1]
                capture(language+"-tracked-confirm")
                click("confirmCancel")
                assert len(requests)==n
                click("checkTracked_1")
                ready()
                click("confirmAccept")
                ready()
                assert requests==["tracking-recycle"]*(n+1), requests
            assert file.read_text()=="first"

    def tracking_logs_flow():
        import tracking_engine as tracking
        import tracking_logs as files
        from test_tracking_logs import sample
        logs = backend.trackingLogs
        home = temp/"ClearSweep"
        backend._journal = OperationJournal(home/"Operations")
        for n in (1,2):
            tracking.save_report(home,session.process,sample(n))
        source = temp/"external.json"
        source.write_bytes(files._canonical(sample()))
        def done():
            for n in range(200):
                QTest.qWait(25)
                if not logs.busy:
                    break
            QTest.qWait(70)
            assert not logs.busy and not logs.error,(logs.error,warnings)
        for n,lang in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
            prefs.setOption("fontScale",1.15)
            prefs.setOption("language",lang)
            prefs.selectTheme("sand" if n%2 else "smoke")
            window.resize((1280,1120,840,840)[n],700)
            QTest.qWait(160)
            if not n:
                search("session logs",prefs.ui_text("跟踪日志库"))
            else:
                click("trackingLibrary")
            done()
            assert logs.visible and logs.model["total"]==2,logs.model
            QTest.keyClick(window,Qt.Key_F5)
            done()
            click("trackingImport")
            backend.picker.accept(str(source))
            done()
            assert logs.model["total"]==3 and logs.model["selected"]==1
            click("trackingLogSelect_1")
            click("trackingLogSelect_2")
            assert logs.model["selected"]==3
            capture(lang+"-log-selection")
            click("trackingMerge")
            done()
            assert logs.model["conflicts"]==1 and logs.model["collisions"]==1 and logs.model["sources"]==3
            capture(lang+"-log-merge")
            click("trackingConflicts")
            assert logs.model["total"]==1
            click("trackingLogOpen_0")
            click("informationClose")
            click("trackingSources")
            click("informationClose")
            out = temp/lang
            out.mkdir()
            for action in ("confirmCancel","confirmAccept"):
                click("trackingExport")
                backend.picker.browse(str(out))
                backend.picker.accept("")
                QTest.qWait(150)
                assert str(out) in prompts[-1][1],prompts[-1]
                click(action)
                done()
                if action=="confirmCancel":
                    assert not list(out.iterdir())
            click("informationClose")
            target, = list(out.iterdir())
            assert len(files.read(target)[0])==3
            click("trackingLogBack")
            click("trackingClearImports")
            assert logs.model["total"]==2
            click("trackingLogSearch")
            QTest.keyClick(window,Qt.Key_9)
            assert logs.model["total"]==0
            click("trackingLogBack")
            assert not logs.visible
            find("trackingBegin")
        assert not requests

    def tracking_flow():
        import tracking_engine as tracking
        monitor = backend.tracking
        def ready(expected):
            for attempt in range(300):
                if not monitor.busy:
                    break
                QTest.qWait(25)
            assert monitor.phase==expected, (monitor.phase,monitor.error,expected,warnings)
            QTest.qWait(50)
        def snapshot(action,**params):
            assert action in ("tracking-snapshot","exclusions")
            path = Path(params["directory"])
            rules = dict(version=1,scope=str(path),paths=[],keys=[])
            if action=="exclusions":
                return rules
            apps = []
            if path.exists():
                apps.append(dict(name="Example Studio",source=r"HKEY_CURRENT_USER\Software\Example",
                    view="Registry64",publisher="Example",version="1.0",location=str(path),
                    revision="123",shared=True,restricted=False))
            return dict(rules=rules,installer=dict(bytes=14,stamp="A"*64),skipped=0,errors=0,registrations=apps)
        with patch.object(tracking,"invoke",side_effect=snapshot), patch("install_tracking.invoke") as launch, \
                patch.object(backend,"_open_recovery_location") as locate:
            launch.return_value=dict(pid=0,created="")
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.setOption("fontScale",1.15 if n else 1.0)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize((1280,1120,840,840)[n],700)
                QTest.qWait(150)
                inspect_buttons("tracking-header-"+language)
                if n==0:
                    search("install tracking",prefs.ui_text("安装跟踪"))
                else:
                    click("installTrackingTab")
                assert backend.page==8 and monitor.phase=="draft"
                assert find("trackingHeader").property("text")==prefs.ui_text("新建跟踪")
                assert not any(i.isVisible() and i.objectName()=="trackingReset" for i in visual_items(window.contentItem()))
                root = temp / ("示例目录 "+language)
                sample = temp / (language+" sample.exe")
                sample.write_bytes(b"non-executable")
                monitor.editDirectory(str(root))
                assert not monitor.observe
                click("observeInstaller")
                assert monitor.observe
                click("trackingChoosePackage")
                backend.picker.accept(str(sample))
                QTest.qWait(170)
                assert monitor.package==str(sample) and find("trackingDirectory").property("text")==str(root)
                capture(language+"-tracking-draft")
                click("trackingBegin")
                ready("waiting")
                assert not root.exists() and monitor.active
                QTest.keyClick(window,Qt.Key_F5)
                click("installedAppsTab")
                assert backend.page==0
                assert not window.close()
                QTest.qWait(160)
                click("closeGuardStay")
                assert backend.page==8 and monitor.phase=="waiting"
                capture(language+"-tracking-wait")
                click("trackingLaunch")
                assert str(sample) in prompts[-1][1]
                click("confirmCancel")
                assert launch.call_count==n
                click("trackingLaunch")
                click("confirmAccept")
                ready("waiting")
                assert launch.call_count==n+1
                root.mkdir()
                (root/"sample.txt").write_text("never logged")
                (root/"Empty").mkdir()
                click("trackingFinish")
                ready("review")
                assert monitor.results["total"]==3 and monitor.saved and not monitor.active
                capture(language+"-tracking-review")
                click("trackingFilter_affinity")
                assert monitor.results["total"]==1 and monitor.results["rows"][0]["label"]=="仅时间相邻"
                click("assignRole_0")
                click("trackingRole_main")
                capture(language+"-tracking-roles")
                click("saveTrackingRole")
                ready("review")
                assert monitor.results["rows"][0]["role"]=="main",monitor.error
                click("trackingChange_0")
                click("informationClose")
                click("trackingScope")
                click("informationClose")
                click("trackingFilter_registry")
                assert monitor.results["total"]==1
                click("checkTracked_0")
                assert not backend._pending
                click("informationClose")
                click("trackingChange_0")
                click("informationClose")
                click("trackingFilter_files")
                assert monitor.results["total"]==2
                click("trackingSearch")
                for key in "SAMPLE":
                    QTest.keyClick(window,ord(key))
                QTest.qWait(100)
                assert monitor.results["total"]==1
                click("trackingLog")
                assert locate.call_count==n+1
                group = monitor._report["id"]
                click("trackingLibrary")
                for _ in range(80):
                    if not backend.trackingLogs.busy:
                        break
                    QTest.qWait(25)
                backend.trackingLogs.filter(group,False,1)
                QTest.qWait(120)
                assert backend.trackingLogs.model["total"]==1, backend.trackingLogs.error
                click("trackingLogOpen_0")
                for _ in range(80):
                    if not backend.trackingLogs.busy:
                        break
                    QTest.qWait(25)
                click("trackingOpenLocal")
                assert monitor.results["rows"][0]["role"]=="main" and not backend.trackingLogs.visible
                click("trackingContinue")
                stage = "firstRun" if n%2==0 else "update"
                click(stage+"Tracking")
                assert monitor._continuation["stage"]==stage and not monitor.package and not monitor.observe
                assert find("trackingHeader").property("text")==prefs.ui_text("首启续录" if stage=="firstRun" else "更新续录")
                click("trackingBegin")
                ready("waiting")
                (root/"new.ini").write_text("new setting")
                click("trackingFinish")
                ready("review")
                assert monitor._report["continuation"]==dict(batch=group,parent=group,stage=stage)
                assert monitor.results["total"]==1 and "roles" not in monitor._report
                click("trackingReset")
                assert monitor.phase=="draft" and not monitor.package
                click("installedAppsTab")
            assert not requests

    def backup_files_flow():
        from backup_catalog import PAGE_SIZE
        home = temp/"ClearSweep"
        journal = backend._journal = OperationJournal(home/"Operations")
        stamp = "20261227-120000-"+"f"*32
        reg = home/"Backups"/(stamp+".reg")
        startup = home/"DisabledStartupV2"/("a"*32+".xml")
        shell = reg.parent/"DesktopIntegration"/("Shell-"+stamp+".zip")
        folder = home/"FileBackups"/("b"*32)/("c"*32)
        for path in (reg,startup,shell,folder/"snapshot.json"):
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b"sample only")
        with patch("operations.require_account",return_value=backend._session.process):
            record = journal.start("disable",{},dict(name="Fixture application",location=r"C:\Private\startup"),"")
            journal.complete(record,dict(record=str(startup)),"")
        before = {p:p.read_bytes() for p in home.rglob("*") if p.is_file()}
        def ready():
            for _ in range(120):
                if backend.backupFiles["active"] and not backend.backupFiles["loading"]:
                    break
                QTest.qWait(30)
            QTest.qWait(100)
            assert backend.backupFiles["active"] and not backend.backupFiles["failed"], (backend.backupFiles,warnings)
        with patch.object(backend,"_start_recovery_check"), patch.object(backend,"_open_recovery_location") as locate:
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("fontScale",1.15)
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize((1280,1120,840,840)[n],720)
                search("未关联备份",prefs.ui_text("备份文件"))
                ready()
                assert backend.backupFiles["total"]==4
                assert not any(row.get("path") for row in backend.backupFiles["rows"])
                capture(language+"-backup-files")
                click("onlyUnlinkedBackups")
                assert backend.backupFiles["total"]==3
                field = find("backupFileSearch")
                field.setProperty("text","shell-")
                QTest.qWait(110)
                assert find("backupFileName0").property("text")==shell.name
                click("backupLocate0")
                locate.assert_called_once_with("/select,"+str(shell))
                locate.reset_mock()
                QTest.keyClick(window, Qt.Key_F5)
                ready()
                assert backend.backupFiles["total"]==1 and field.property("text")=="shell-"
                click("onlyUnlinkedBackups")
                field.setProperty("text","a"*32)
                QTest.qWait(120)
                click("backupRelated0")
                assert backend.historyTotal==1 and backend.selectedHistory["id"]==record["id"]
                assert not backend.backupFiles["active"]
                click("backupFilesAction")
                ready()
                assert backend.backupFiles["total"]==4
                click("backupFilesAction")
                assert find("historySearch").property("text")==startup.name
                backend.navigate(0)
                QTest.qWait(110)
            assert {p:p.read_bytes() for p in home.rglob("*") if p.is_file()}==before
            for index in range(PAGE_SIZE):
                (startup.parent/(f"{index:032x}.xml")).write_bytes(b"test")
            search("未关联备份",prefs.ui_text("备份文件"))
            ready()
            click("nextBackups")
            assert backend.backupFiles["page"]==2 and len(backend.backupFiles["rows"])==4
            capture("backup-files-last-page")
            click("previousBackups")
            assert backend.backupFiles["page"]==1
            click("operationHistoryTab")
            assert not backend.backupFiles["active"] and not backend.backupFiles["rows"]
            assert not requests

    def theme_dialog_flow():
        # Long user data must survive language and font changes literally.
        backend.navigate(0)
        nav = ("zh-CN","zh-TW","en-US","ja-JP")
        fixture.update(name="示例应用 · "+("Example Design Suite 2026 " * 7).strip(),
                       publisher="示例发布者",location=r"C:\示例\原始名称")
        backend._filter()
        QTest.qWait(100)
        search_box = find("appSearch")
        search_box.setProperty("text","Design Suite")
        for n,theme in enumerate(THEMES):
            prefs.selectTheme(theme["id"])
            prefs.setOption("language",nav[n%4])
            prefs.setOption("fontScale",1.15 if n%2 else 1.0)
            window.resize(1120 if n%2 else 1280,720)
            QTest.qWait(130)
            assert search_box.property("text")=="Design Suite"
            assert find("detailIdentityName").property("text")==fixture["name"]
            click("uninstallAction")
            QTest.qWait(120)
            title = find("confirmationTitle")
            assert fixture["name"] in title.property("text")
            assert fixture["source"] in find("confirmationBody").property("text")
            if title.property("truncated"):
                assert fixture["name"] in find("confirmationBody").property("text")
            scroll = find("confirmationScroll")
            assert scroll.height()>100 and scroll.property("contentHeight") <= scroll.height()+1, (
                theme["id"],scroll.height(),scroll.property("contentHeight"))
            capture(theme["id"]+"-long-confirm")
            click("confirmCancel")
            assert not backend._pending
        long_title = "示例 <i> " + "Application"*120
        backend._confirm("uninstall",long_title,"Long command\n"*75+"end",app=dict(fixture))
        QTest.qWait(185)
        assert find("confirmationTitle").property("truncated")
        assert find("confirmationBody").property("text").startswith(long_title+"\n\n")
        scroll = find("confirmationScroll")
        flick = scroll.property("contentItem")
        assert scroll.height()>100 and flick.property("contentHeight")>scroll.height()
        flick.setProperty("contentY",flick.property("contentHeight")-scroll.height())
        QTest.qWait(100)
        assert flick.property("contentY")>0
        click("confirmCancel")
        QTest.qWait(100)
        click("uninstallAction")
        assert find("confirmationScroll").property("contentItem").property("contentY")<=1
        click("confirmCancel")
        assert not requests,requests
        prefs.save()
        restored = Appearance(prefs.path)
        assert (restored.themeId,restored.language,restored.fontScale)==(prefs.themeId,prefs.language,prefs.fontScale)

    def themes_flow():
        from appearance import _luminance
        from PySide6.QtGui import QColor, QImage
        import json

        def contrast(a, b):
            values = [_luminance(c) + .05 for c in (a,b)]
            return max(values)/min(values)

        def verify_header(tag):
            labels = [find(key) for key in ("workspaceCrumb","settingsSectionTitle","settingsSectionSummary","developmentMark")]
            for label in labels:
                label.setOpacity(0)
            QTest.qWait(40)
            background = window.grabWindow()
            # Some offscreen grabbers return physical pixels with image DPR=1.
            scale = background.width()/window.width()
            assert abs(scale-background.height()/window.height()) < .01
            assert abs(scale-window.devicePixelRatio()) < .01
            for label in labels:
                label.setOpacity(1)
                name = label.objectName()
                color = label.property("color").name()
                samples = []
                for fraction in (.2,.5,.8):
                    point = label.mapToScene(QPointF(min(label.width(),label.property("contentWidth"))*fraction,
                                                     label.height()/2))
                    sample = background.pixelColor(round(point.x()*scale), round(point.y()*scale))
                    desktop = 0 if prefs.palette["light"] else 255
                    base = QColor(*[round(component*sample.alphaF() + desktop*(1-sample.alphaF()))
                                    for component in sample.getRgb()[:3]]).name()
                    samples.append((contrast(base,color),base))
                ratio, base = min(samples)
                measurements.append([tag,name,color,base,round(ratio,3)])
                if name != "workspaceCrumb":
                    assert not label.property("truncated"), (tag,name,label.property("text"))
            QTest.qWait(30)

        measurements = []
        prefs.setOption("fontScale",1.15)
        click("navPage3")
        for theme in THEMES:
            prefs.selectTheme(theme["id"])
            window.resize(1120,700)
            QTest.qWait(70)
            verify_header(theme["id"]+"-base")
            path = temp / ("opaque-" + theme["id"] + ".png")
            wallpaper = QImage(64,64,QImage.Format.Format_RGB32)
            wallpaper.fill(QColor("black" if theme.get("light") else "white"))
            assert wallpaper.save(str(path))
            prefs.setOption("wallpaper",str(path))
            prefs.setOption("wallpaperStrength",.55)
            for _ in range(50):
                QTest.qWait(25)
                if any(i.objectName()=="desktopWallpaper" and i.isVisible() for i in visual_items(window.contentItem())):
                    break
            assert find("desktopWallpaper").isVisible() and find("wallpaperShade").opacity()>0
            QTest.qWait(100)
            verify_header(theme["id"]+"-wallpaper")
            capture(theme["id"]+"-wallpaper")
            prefs.setOption("glassOpacity",.65)
            QTest.qWait(65)
            verify_header(theme["id"]+"-glass")
            prefs.setOption("glassOpacity",.91)
            prefs.setOption("wallpaper","")
        import re
        languages = ("zh-CN", "zh-TW", "en-US", "ja-JP")
        fixture.update(name="测试应用："+("Example Studio 2026 " * 7),publisher="测试发布商",location=r"C:\测试\原始名称")
        backend._startup[0]["name"] = "Fixture"
        backend._filter()
        unknown = set()
        def inspect(tag):
            QTest.qWait(90)
            inspect_buttons(tag)
            for item in visual_items(window.contentItem()):
                if not item.isVisible() or not item.metaObject().className().startswith(("QQuickText","Label","SmallText","TitleText")):
                    continue
                text = item.property("text")
                if prefs.language == "en-US" and isinstance(text, str):
                    for allowed in ("简体中文","繁體中文","日本語",fixture["location"],fixture["name"],fixture["publisher"]):
                        text = text.replace(allowed,"")
                    if re.search(r"[\u4e00-\u9fff]",text):
                        unknown.add(text[:120])
                if item.objectName() in ("settingsSectionTitle","settingsSectionSummary"):
                    assert not item.property("truncated"), (tag, text)

        for index, theme in enumerate(THEMES):
            prefs.selectTheme(theme["id"])
            for n, lang in enumerate(languages):
                window.resize((1120,1280)[(index+n)%2],700)
                prefs.setOption("language",lang)
                tag = theme["id"]+"-"+lang
                inspect(tag+"-general")
                verify_header(tag)
                for section in ("appearance","about","integration","general"):
                    window.setProperty("settingsSection",section)
                    inspect(tag+"-"+section)
                assert prefs.themeId == theme["id"] and prefs.primaryColor == theme["accent"]
            assert prefs.setPrimaryColor(theme["panel"])
            assert prefs.setGlowColor(theme["background"])
            verify_header(theme["id"]+"-custom")
            assert prefs.accentColor == theme["background"] and prefs.primaryColor == theme["panel"]
        for n,lang in enumerate(languages):
            prefs.setOption("language",lang)
            prefs.selectTheme("sand" if n%2 else "smoke")
            window.resize(1120,700)
            for page in (0,6,1,4,2,7,5,3):
                backend.navigate(page)
                inspect(lang+"-page"+str(page))
                if page == 0:
                    assert find("detailIdentityName").property("text")==fixture["name"]
                if page == 4:
                    backend.setSpaceSection(1)
                    inspect(lang+"-caches")
                if page == 7:
                    backend.openMaintenance(1)
                    inspect(lang+"-shell")
                    backend.openMaintenance(4)
            QTest.keyClick(window,Qt.Key_K,Qt.ControlModifier)
            QTest.qWait(160)
            find("featureSearchField").setProperty("text","Windows")
            inspect(lang+"-windows-search")
            QTest.keyClick(window,Qt.Key_Escape)
            QTest.qWait(100)
        print("theme combinations",len(THEMES)*len(languages),"missing",sorted(unknown))
        (output/"contrast.json").write_text(json.dumps(measurements,indent=2),encoding="utf8")
        print("theme labels",len(measurements),"minimum",min(x[4] for x in measurements))
        assert not unknown, sorted(unknown)
        assert min(x[4] for x in measurements) >= 4.5, [row for row in measurements if row[4]<4.5][:4]

    def activity_history_flow():
        journal = backend._journal = OperationJournal(temp / "ActivityOperations")
        private = r"C:\Private\sample"
        paths = [private + suffix for suffix in ("-1.zip", "-2.zip")]
        with patch("operations.require_account", return_value="S-1-5-21-123456789-1001"):
            downloads = journal.start("download-recycle", dict(items=[dict(path=p) for p in paths]), {}, "")
            journal.complete(downloads, dict(items=[dict(path=paths[0], recycledPath="private-bin")]),
                             "locked " + paths[1])
            cache = journal.start("cache-recycle",dict(section="apps",paths=[private],
                rules=["ai","browser","editors","social"],ruleVersion="2026.12.27.1"), {}, "")
            journal.complete(cache,dict(items=[dict(path=private,recycledPath="private-bin")]),"")
            path = r"HKEY_CURRENT_USER\Software\Classes\Directory\shell\Private"
            entry = journal.start("shell-change", dict(mode="verbs", path=path), {}, "")
            journal.complete(entry, dict(backup=private+".reg", view="Registry64", path=path,
                                         account=entry["account"], digest="a"*64), "changed " + path)
            clip = journal.start("clipboard-clear", {}, {}, "")
            journal.complete(clip, dict(cleared=True), "")
        before = {p: p.read_bytes() for p in journal.root.iterdir()}
        with patch.object(backend, "_start_recovery_check"):
            for language, width in (("zh-CN", 1280), ("zh-TW", 840), ("en-US", 840), ("ja-JP", 840)):
                prefs.setOption("language", language)
                prefs.selectTheme("smoke" if language in ("en-US", "zh-CN") else "sand")
                window.resize(width, 720)
                backend.navigate(5)
                QTest.qWait(100)
                backend.selectHistory(clip["id"])
                QTest.qWait(90)
                assert prefs.ui_text("此操作无法从恢复中心撤销。") in find("historyReviewDetails").property("text")
                assert not backend.hasRelatedRecovery
                click("recoveryCenterTab")
                assert backend.historyTotal == 3
                backend.selectHistory(cache["id"])
                QTest.qWait(100)
                details = find("historyReviewDetails").property("text")
                for value in ("2026.12.27.1",prefs.ui_text("浏览器缓存"),prefs.ui_text("社交软件")):
                    assert value in details, (language, value, details)
                assert private not in details and cache["account"] not in details
                capture(language+"-cache-history")
                backend.selectHistory(entry["id"])
                QTest.qWait(85)
                assert prefs.ui_text("备份已保留，请核对原登记。") in find("historyReviewDetails").property("text")
                assert backend._recovery_request[1][0]["backupOnly"]
                find("historySearch").setProperty("text", prefs.ui_text("下载文件"))
                QTest.qWait(120)
                assert backend.historyTotal == 1 and backend.selectedHistory["id"] == downloads["id"]
                backend._recovery_statuses = dict(record=downloads["id"], states=["present"])
                backend.recoveryStatusesChanged.emit()
                QTest.qWait(90)
                info = find("historyReviewDetails").property("text")
                assert prefs.ui_text("已确认回收 {done} / {total} 项").format(done=1, total=2) in info
                assert private not in info and downloads["account"] not in info
                assert prefs.ui_text("部分完成") in find("historySummary").property("text")
                capture(language + "-activity-partial")
                click("historyExportAction")
                report = temp / (language + "-private-activity.html")
                backend.picker.accept(str(report))
                QTest.qWait(100)
                hidden = report.read_text(encoding="utf8")
                assert prefs.ui_text("下载文件") in hidden and info in hidden
                assert not any(s in hidden for s in (private, downloads["account"], "private-bin", "locked"))
                click("historyPathsAction")
                shown = find("historyReviewDetails").property("text")
                assert paths[1] in shown and downloads["account"] in shown
                assert "locked " + paths[1] in find("historyDiagnostic").property("text")
                backend.navigate(0)
                QTest.qWait(80)
        assert not requests and {p: p.read_bytes() for p in journal.root.iterdir()} == before

    def cache_scope():
        return dict(section=backend._cache_section(),rules=backend.cacheRuleSelection,version="2026.12.27.1")

    def model_service_flow():
        import model_service as model
        prefs.setOption("fontScale",1.15)
        secret="TEST-KEY-123456"
        value=r"D:\private\Local example"
        service="https://model.example.org/compatible-mode/v1"
        row=dict(app="PrivateID",type="Cache",rule="social",source="手选位置",risk="personal",
                 selected=False,reason="PrivateDiagnostic "+value,path=value,bytes=12288,size="12.0 KiB",
                 canClean=False,canBrowse=True,measured=True)
        with patch("socket.getaddrinfo",side_effect=AssertionError("No DNS during UI tests")),\
                patch("model_service._Connection",side_effect=AssertionError("No external client")):
            for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),("en-US","smoke",840),("ja-JP","sand",840)):
                prefs.selectTheme(theme)
                prefs.setOption("language",language)
                file=temp/(language+"-AssistantService.dat")
                backend._service.path=file
                window.resize(width,700)
                backend.navigate(4)
                backend.setSpaceSection(1)
                backend._completed("cache-scan",dict(items=[dict(row)],note="",ruleSet=cache_scope()),"")
                QTest.qWait(150)
                click("cacheExplain_0")
                assert find("modelServiceLocal").property("selected")
                find("explanationQuestion").setProperty("text","local only")
                click("modelServiceExternal")
                assert not file.exists()
                assert not find("modelServiceRemember").property("checked")
                find("modelServiceUrl").setProperty("text","http://localhost")
                find("modelServiceName").setProperty("text","fixture")
                find("modelServiceKey").setProperty("text",secret)
                click("explanationNext")
                assert find("assistantProblem").property("text")==prefs.ui_text(model.BAD_ENDPOINT)
                find("modelServiceUrl").setProperty("text",service)
                find("modelServiceUrl").forceActiveFocus()
                QTest.keyClick(window,Qt.Key_Slash)
                QTest.keyClick(window,Qt.Key_Backspace)
                click("modelServiceRemember")
                assert not any(i.objectName()=="assistantProblem" and i.isVisible() for i in visual_items(window.contentItem()))
                capture(language+"-setup")
                click("explanationNext")
                assert file.exists() and secret.encode() not in file.read_bytes()
                assert not find("explanationQuestion").property("text")
                find("explanationQuestion").setProperty("text",value)
                click("explanationNext")
                assert find("assistantProblem").property("text")==prefs.ui_text(model.PRIVATE)
                find("explanationQuestion").setProperty("text","Explain the selected row")
                click("explanationNext")
                assert find("explanationEndpoint").property("text")==service+"/chat/completions"
                assert "Private" not in find("explanationSummary").property("text")
                capture(language+"-preview")
                click("explanationRaw")
                preview=find("explanationText").property("text")
                assert secret not in preview and "Private" not in preview and "Bearer" in preview and "Explain the selected row" in preview
                capture(language+"-payload")
                click("explanationBack")
                assert backend._assistant_request is None
                click("explanationNext")
                with patch.object(backend,"_submit",return_value=True) as submit:
                    click("explanationNext")
                    submit.assert_called_once()
                    assert submit.call_args.args[0]==model.ACTION and secret not in str(submit.call_args)
                    backend._completed(model.ACTION,"<b>plain text</b>","")
                    QTest.qWait(100)
                    assert find("explanationText").property("text")=="<b>plain text</b>"
                click("closeExplanation")
                assert backend._service.active is None
                click("cacheExplain_0")
                assert find("modelServiceLocal").property("selected")
                click("modelServiceExternal")
                assert "model.example.org" in find("modelServiceTarget").property("text")
                capture(language+"-service")
                click("modelServiceEdit")
                assert not find("modelServiceKey").property("text")
                click("modelServiceRemove")
                click("modelServiceBack")
                assert file.exists()
                click("modelServiceRemove")
                click("explanationNext")
                assert not file.exists()
                find("modelServiceName").setProperty("text","fixture")
                find("modelServiceUrl").setProperty("text",service)
                click("explanationNext")
                assert not file.exists()
                click("modelServiceLocal")
                assert find("modelServiceLocal").property("selected")
                click("closeExplanation")
                assert not requests

    def explanation_flow():
        import scan_explanation
        prefs.setOption("fontScale",1.15)
        path=r"C:\Users\PrivateID\Account <b>PrivateFolder</b>\Data"
        row=dict(app="PrivateID", type="Cache", rule="social", source="手选位置",
                 risk="personal", selected=False, reason="PrivateDiagnostic "+path, path=path,
                 bytes=12288,size="12.0 KiB",canClean=False,canBrowse=True,measured=True)
        with patch("http.client.HTTPConnection") as network:
            for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),("en-US","smoke",840),("ja-JP","sand",840)):
                prefs.selectTheme(theme)
                prefs.setOption("language",language)
                window.resize(width,700)
                backend.navigate(4)
                backend.setSpaceSection(1)
                backend._completed("cache-scan",dict(items=[dict(row)],note="",ruleSet=cache_scope()),"")
                QTest.qWait(160)
                click("cacheExplain_0")
                tr=prefs.ui_text
                local="\n".join(find("explanation"+part).property("text") for part in ("Path","Evidence","Action"))
                assert path in local and "PrivateDiagnostic" in local and tr("个人数据受保护，仅供查看。") in local,local
                capture(language+"-local")
                find("explanationQuestion").setProperty("text","My question 1")
                find("explanationModel").setProperty("text","fixture:cloud")
                click("explanationNext")
                assert find("assistantProblem").property("text")==tr(scan_explanation.NOT_LOCAL)
                find("explanationModel").setProperty("text","fixture:1")
                click("explanationNext")
                assert "Private" not in find("explanationSummary").property("text")
                assert find("explanationPreviewQuestion").property("text")=="My question 1"
                click("explanationRaw")
                preview=find("explanationText").property("text")
                assert "Private" not in preview and "My question 1" in preview and "POST /api/chat" in preview,preview
                assert tr("社交软件") in preview
                QTest.keyClick(window,Qt.Key_F5)
                QTest.keyClick(window,Qt.Key_F,Qt.ControlModifier)
                QTest.qWait(60)
                assert not requests and backend.page==4
                click("explanationBack")
                assert backend._assistant_request is None
                find("explanationQuestion").setProperty("text","My question 2")
                click("explanationNext")
                assert "My question 2" in find("explanationPreviewQuestion").property("text")
                capture(language+"-preview")
                with patch.object(backend,"_submit",return_value=True) as submit:
                    submit.assert_not_called()
                    click("explanationNext")
                    assert submit.call_count==1 and submit.call_args.args[0]=="ask-local-model"
                    assert "Private" not in str(submit.call_args)
                    assert not find("explanationNext").isEnabled()
                    answer="<b>sample</b> file:///fixture"
                    backend._completed("ask-local-model",answer,"")
                    QTest.qWait(70)
                    assert find("explanationText").property("text")==answer
                    click("explanationNext")
                    click("explanationNext")
                    backend._caches=[dict(backend._caches[0])]
                    click("explanationNext")
                    assert find("assistantProblem").property("text")==tr(scan_explanation.STALE)
                    assert submit.call_count==1
                click("closeExplanation")
                click("cacheExplain_0")
                assert not find("explanationQuestion").property("text")
                find("explanationQuestion").setProperty("text","Cancel me")
                click("explanationNext")
                QTest.keyClick(window,Qt.Key_Escape)
                QTest.qWait(100)
                assert backend._assistant_request is None and not backend._explanation_context
                assert not requests and not prompts
                network.assert_not_called()

    def guides_flow():
        prefs.setOption("fontScale",1.15)
        target = dict(fixture,name="Microsoft Office LTSC Professional Plus 2024 - zh-cn",
                      publisher="Microsoft Corporation",version="16.0.19902.0",website="https://example.invalid/")
        backend._all=[target]
        backend._filter()
        backend.select(target["id"])
        for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),("en-US","smoke",840),("ja-JP","sand",840)):
            prefs.selectTheme(theme)
            prefs.setOption("language",language)
            window.resize(width,700)
            with patch("qt_app.QDesktopServices.openUrl",return_value=False) as browser:
                search("vendor tools",prefs.ui_text("厂商工具"))
                assert find("vendorStatus").property("text")==prefs.ui_text("手动查阅")
                field=find("vendorSearch")
                field.setProperty("text","no result please")
                QTest.qWait(60)
                assert not find("openGuide").isEnabled()
                field.setProperty("text","zoom")
                QTest.qWait(90)
                assert find("vendorSource").property("text")=="support.zoom.com"
                browser.assert_not_called()
                click("openGuide")
                assert browser.call_args.args[0].host()=="support.zoom.com"
                assert find("vendorNotice").property("text")==prefs.ui_text("无法打开官网。请检查默认浏览器。")
                field.setProperty("text","")
                QTest.qWait(60)
                click("vendor-dotnet")
                rail=find("vendorSelectionRail")
                picked=find("vendor-dotnet")
                assert abs(rail.mapToScene(QPointF()).y()-picked.mapToScene(QPointF()).y())<1
                QTest.keyClick(window,Qt.Key_F5)
                QTest.keyClick(window,Qt.Key_K,Qt.ControlModifier)
                QTest.qWait(60)
                assert not requests
                assert find("vendorSource").property("text")=="learn.microsoft.com"
                assert "1.7.756201" in find("vendorRelease").property("text")
                capture(language+"-guide")
                click("closeGuides")
                path=r"C:\Test\Fixture.exe"
                backend._completed("rescue",dict(input=path,target=path,kind="EXE",signature="",complete=True,
                                    items=[dict(app=target,evidence=["路径与登记的显示图标文件一致"],canReview=True,canUninstall=True)]),"")
                QTest.qWait(90)
                click("rescueMatchRow")
                click("rescueGuidesAction")
                assert find("vendorStatus").property("text")==prefs.ui_text("疑难解答不适用")
                assert find("vendorSelectionRail").width()>0
                assert target["name"] in find("vendorTarget").property("text")
                capture(language+"-edition")
                browser.return_value=True
                click("openGuide")
                assert browser.call_args.args[0].host()=="support.microsoft.com"
                click("closeGuides")
                find("rescuePathField").setProperty("text",r"C:\Other.exe")
                click("rescueGuidesAction")
                assert find("vendorStatus").property("text")==prefs.ui_text("手动查阅")
                QTest.keyClick(window, Qt.Key_Escape)
                QTest.qWait(120)
                backend.navigate(0)
                window.setProperty("appDetailsOpen",True)
                QTest.qWait(145)
                click("moreAppActions")
                click("detailGuidesAction")
                assert find("vendorStatus").property("text")==prefs.ui_text("疑难解答不适用")
                click("closeGuides")
                assert browser.call_count == 2 and not requests and not prompts

    def target_flow():
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDragLeaveEvent, QDropEvent
        prefs.setOption("fontScale",1.15)
        file = temp / "拖入 #1.exe"
        file.write_bytes(b"inert fixture")
        other = temp / "第二个文件.lnk"
        for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),("en-US","smoke",840),("ja-JP","sand",840)):
            prefs.selectTheme(theme)
            prefs.setOption("language",language)
            window.resize(width,700)
            search("window picker",prefs.ui_text("卸载救援"))
            target = find("rescueDropArea")
            center = target.mapToScene(QPointF(target.width()/2,target.height()/2))
            def drop(files, expected=True, actions=Qt.CopyAction|Qt.MoveAction):
                mime = QMimeData()
                mime.setUrls([QUrl.fromLocalFile(str(path)) for path in files])
                enter = QDragEnterEvent(center,actions,mime,Qt.LeftButton,Qt.NoModifier)
                QApplication.sendEvent(window,enter)
                move = QDragMoveEvent(center,actions,mime,Qt.LeftButton,Qt.NoModifier)
                QApplication.sendEvent(window,move)
                QTest.qWait(70)
                if actions == Qt.MoveAction:
                    assert not move.isAccepted()
                    QApplication.sendEvent(window,QDragLeaveEvent())
                    return
                assert target.property("containsDrag"), (language,enter.isAccepted(),move.isAccepted(),center,target.property("available"),warnings)
                if expected:
                    capture(language+"-drop")
                event = QDropEvent(center,actions,mime,Qt.LeftButton,Qt.NoModifier)
                QApplication.sendEvent(window,event)
                QTest.qWait(105)
                assert event.isAccepted()==expected and (not expected or event.dropAction()==Qt.CopyAction)
                assert not target.property("containsDrag")
            drop([file],False,Qt.MoveAction)
            drop([file])
            assert requests==["rescue"] and backend.rescuePath==str(file), (requests,backend.rescueFeedback)
            requests.clear()
            item = dict(app=fixture,evidence=["路径与登记的显示图标文件一致"],canUninstall=True,canReview=True)
            backend._completed("rescue",dict(input=str(file),target=str(file),kind="EXE",signature="",
                                              complete=True,items=[item]),"")
            QTest.qWait(115)
            click("rescueMatchRow")
            drop([file,other],False)
            assert backend.rescueFeedback and not backend.rescueSelected and not requests
            assert find("rescuePathStatus").property("text")==prefs.ui_text(backend.rescueFeedback)
            with patch("qt_app.QGuiApplication.clipboard") as clipboard:
                mime=QMimeData()
                mime.setUrls([QUrl.fromLocalFile(str(other))])
                clipboard.return_value.mimeData.return_value=mime
                click("rescuePasteAction")
                assert requests==["rescue"] and backend.rescuePath==str(other)
                requests.clear()
                mime.setUrls([QUrl.fromLocalFile(str(file))])
                find("rescuePathField").forceActiveFocus()
                QTest.keyClick(window,Qt.Key_V,Qt.ControlModifier)
                QTest.qWait(100)
                assert requests==["rescue"] and backend.rescuePath==str(file)
                requests.clear()
            with patch("rescue_inputs.pointed_executable",return_value=r"C:\Example\Window.exe") as point:
                button=find("rescueWindowAction")
                start=button.mapToScene(QPointF(button.width()/2,button.height()/2)).toPoint()
                QTest.mousePress(window,Qt.LeftButton,Qt.NoModifier,start)
                QTest.mouseMove(window,center.toPoint())
                QTest.qWait(100)
                point.assert_not_called()
                capture(language+"-aim")
                QTest.mouseRelease(window,Qt.LeftButton,Qt.NoModifier,center.toPoint())
                QTest.qWait(110)
                point.assert_called_once_with()
                assert requests==["rescue"] and find("rescuePathField").property("text")==point.return_value
                requests.clear()
            click("rescueFilePickerAction")
            assert backend.picker.active
            backend.picker.cancel()
            QTest.qWait(100)
            assert not requests and not prompts and file.read_bytes()==b"inert fixture"
            click("navPage0")

    def rescue_flow():
        name = "设置 · 检查 %1 {code}"
        path = r"C:\测试\设置 · %1\检查.exe"
        product = "{187662FB-1669-49E6-A00D-66659BF0B486}"
        target = dict(fixture, name=name, msiProduct=product, location=r"C:\测试",
                      registryRevision="42", command='"' + path + '" /remove', source=r"HKCU\Software\设置")
        backend._all = [target]
        backend._filter()
        signature = "签名通过本地信任校验"
        evidence = ["路径位于登记的安装目录内", "路径与登记的显示图标文件一致"]
        shortcut = r"C:\测试\设置.lnk"
        match = dict(app=target, evidence=evidence, canUninstall=True, canReview=True)
        warning = "本机缓存未核实，Windows Installer 可能要求提供原安装源。"
        diagnosis = dict(product=product, installedName=name + " MSI", scope="整台电脑", state="已安装",
                         source=r"D:\设置 · %1", cache="本机缓存缺失", token="test-token", message=warning,
                         features=[dict(name="设置", parent="", state="本机已安装"),
                                   dict(name=name, parent="设置", state="状态未确认（1605）")],
                         featureStatus="", canModify=True, canRepair=True, canUninstall=True)
        record = backend._journal.start("uninstall", {}, target, "")
        record = backend._journal.complete(record, dict(exitCode=1618, canReview=False, recordPresent=True,
                                             account="S-1-5-21-1-2-3-456"), "")
        tr = prefs.ui_text
        for language, theme, width in (("en-US", "smoke", 1120), ("ja-JP", "sand", 840)):
            prefs.selectTheme(theme)
            prefs.setOption("fontScale", 1.15)
            prefs.setOption("language", language)
            window.resize(width, 700)
            backend.navigate(0)
            QTest.qWait(160)
            click("rescueAction")
            find("rescuePathField").setProperty("text", shortcut)
            QTest.keyClick(window, Qt.Key_F5)
            QTest.qWait(90)
            assert requests.pop() == "rescue" and backend.rescuePath == shortcut
            backend._completed("rescue", dict(input=shortcut, target=path, kind="快捷方式", signature=signature,
                                             complete=True, items=[match]), "")
            QTest.qWait(100)
            click("rescueMatchRow")
            assert find("rescuePathStatus").property("text").endswith(path)
            assert tr(signature) in find("rescueSignature").property("text")
            assert find("rescueEvidence").property("text") == "\n".join(map(tr, evidence))
            assert tr("卸载救援 · 找到 {count} 条关联登记").format(count=1) == find("operationStatus").property("text")
            capture(language + "-rescue")
            window.resize(840, 700)
            capture(language + "-rescue-compact")
            website = find("rescueWebsiteAction")
            assert website.mapToScene(QPointF(0, website.height())).y() < window.height() - 30
            click("rescueUninstallAction")
            assert prompts[-1][0] == tr("卸载 {name}？").format(name=name) and target["command"] in prompts[-1][1]
            click("confirmCancel")
            click("rescueMsiAction")
            assert requests.pop() == "msi-inspect" and backend.msiTarget["id"] == target["id"]
            backend._completed("msi-inspect", diagnosis, "")
            capture(language + "-msi")
            assert find("msiTargetName").property("text") == name
            assert find("msiFact2").property("text") == tr("本机缓存缺失")
            assert find("msiAvailability").property("text") == tr(warning)
            assert find("msiFeatureList").property("count") == 2
            assert find("msiFact0").property("lineCount") == 1
            for button, action, title in (("msiRepair", "msi-repair", "修复 {name}？"),
                                          ("msiModify", "msi-modify", "修改 {name}？"),
                                          ("msiUninstall", "msi-uninstall", "卸载 {name}？")):
                click(button)
                assert backend._pending == (action, dict(app=target, token="test-token"))
                assert prompts[-1][0] == tr(title).format(name=name)
                assert all(value in prompts[-1][1] for value in (name + " MSI", product, tr("整台电脑"), tr("本机缓存缺失")))
                if button == "msiModify":
                    capture(language + "-msi-prompt")
                click("confirmCancel")
                assert not backend._pending and not requests
            restriction = "安装登记未开放修改与修复。"
            backend._completed("msi-inspect", dict(diagnosis, message=warning + " " + restriction,
                                                   canRepair=False, canModify=False), "")
            QTest.qWait(100)
            assert not find("msiModify").isEnabled() and not find("msiRepair").isEnabled()
            assert tr(restriction) in find("msiAvailability").property("text")
            click("msiBack")
            window.resize(width, 700)
            backend._lock_error = record
            backend.openLocks("failure")
            QTest.qWait(100)
            click("checkUninstallRetry")
            assert requests.pop() == "retry-review"
            ready = "登记与历史快照匹配，Windows 未报告此文件的占用。可再次确认卸载。"
            backend._completed("retry-review", dict(state="ready", message=ready, path=path, msiToken=""), "")
            capture(language + "-retry")
            assert find("retryStatus").property("text") == tr(ready)
            click("confirmedUninstallRetry")
            assert prompts[-1][0] == tr("重试卸载 {name}？").format(name=name) and path in prompts[-1][1]
            assert backend._pending[1]["related"] == record["group"]
            click("confirmCancel")
            click("saveLockReport")
            assert find("fileLockFeedback").property("text") == tr("诊断已加入操作报告。")
            file = path + ".db"
            find("lockPathInput").setProperty("text", file)
            assert not find("saveLockReport").isEnabled()
            click("refreshAction")
            assert requests.pop() == "file-locks" and backend.lockReview.path == file
            rows = [dict(name=name, pid=1223, image=path, kind="桌面应用", start="41", canClose=True),
                    dict(name="设置", pid=1224, image="", kind="Windows 服务", start="42", canClose=False)]
            locks = dict(path=file, rows=rows, message="Windows 报告 2 个占用进程。")
            backend._completed("file-locks", locks, "")
            QTest.qWait(120)
            assert find("fileLockFeedback").property("text") == tr("Windows 报告 {count} 个占用进程。").format(count=2)
            assert not any(item.isVisible() and item.objectName() in ("requestLockClose-1", "requestLockEnd-0")
                           for item in visual_items(window.contentItem()))
            click("requestLockClose-0")
            assert prompts[-1][0] == tr("请求正常关闭？")
            payload = backend._pending[1]
            click("confirmCancel")
            backend.lockReview.completed("lock-close", dict(exited=False, message="已请求正常关闭。应用可能还在等待保存或退出。"), "", payload)
            assert requests.pop() == "file-locks"
            backend._completed("file-locks", locks, "")
            capture(language + "-locks")
            click("requestLockEnd-0")
            assert prompts[-1][0] == tr("结束进程？")
            assert all(value in prompts[-1][1] for value in (name, path, file, "1223", tr("将立即结束此应用，未保存的内容可能丢失。")))
            capture(language + "-end-prompt")
            click("confirmCancel")
            assert not backend._pending and not requests

    def shell_flow():
        dialog = window.findChild(QObject, "informationDialog")
        base = dict(name="Example.lnk",kind="send",scope="user",path=r"C:\Fixture\SendTo\Example.lnk",
                    target=r"C:\Fixture\Example.exe",state="present",handler="",clsid="",ownerName="Example Studio",
                    ownerId="fixture",proof="directory",evidence=r"C:\Fixture",revision="A"*64,canBackup=True,limit="")
        ext = dict(base, name="Example Context", kind="extension", handler="ContextMenuHandlers",
                   path=r"HKEY_LOCAL_MACHINE\Software\Classes\Directory\shellex\ContextMenuHandlers\Example",
                   clsid="{12345678-1234-5678-8888-123456789ABC}", scope="machine", state="missing",
                   target=r"C:\Fixture\Extension.dll", revision="B"*64)
        rows = [base, ext, dict(base, name="Protected", state="unknown", canBackup=False, limit="excluded",
                                path=r"C:\Fixture\SendTo\Protected.lnk",target="",ownerName="",ownerId="",revision="")]
        rows += [dict(base,kind="verb", name="Menu "+str(n), path="HKEY_CURRENT_USER\\Software\\Classes\\*\\shell\\item"+str(n),
                      state="unknown",target="",ownerName="",ownerId="",proof="ambiguous",evidence="") for n in range(101)]
        prefs.setOption("fontScale",1.15)
        for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),("en-US","smoke",840),("ja-JP","sand",840)):
            prefs.selectTheme(theme)
            prefs.setOption("language",language)
            window.resize(width,700)
            if language == "zh-CN":
                search("sendto",prefs.ui_text("发送到与扩展"))
            else:
                click("shellToolsTab")
                click("shellSourcesTab")
            QTest.qWait(150)
            assert backend.maintenanceMode==7 and backend.page==7 and find("shellToolsTab").property("selected")
            assert not find("shellArchive").isEnabled()
            capture(language+"-catalog-empty")
            click("maintenanceScan")
            assert requests.pop()=="shell-catalog"
            backend._completed("shell-catalog",dict(items=[dict(r) for r in rows],gaps=[]),"")
            QTest.qWait(140)
            assert find("shellCatalogList").property("count")==100
            click("shellNext")
            assert find("shellCatalogList").property("count")==4
            click("shellPrevious")
            click("shellSource_2")
            assert not find("shellArchive").isEnabled()
            click("shellSource_1")
            assert not find("shellCategory_1").property("truncated")
            capture(language+"-catalog")
            click("shellCatalogDetails")
            assert ext["clsid"] in dialog.property("message") and ext["path"] in dialog.property("message")
            capture(language+"-shell-detail")
            click("informationClose")
            click("shellArchive")
            assert backend._pending==("shell-backup",dict(path=ext["path"],revision=ext["revision"]))
            assert prefs.ui_text("仅导出所选登记及其子项，不包含指向的程序或 DLL。") in prompts[-1][1]
            capture(language+"-shell-confirm")
            click("confirmCancel")
            click("shellMissingOnly")
            assert find("shellCatalogList").property("count")==1
            click("shellReset")
            click("shellSourceSearch")
            for key in (Qt.Key_1,Qt.Key_0,Qt.Key_0):
                QTest.keyClick(window,key)
            QTest.qWait(90)
            assert backend.shellCatalog.view["count"]==1 and backend.shellCatalog.view["rows"][0]["name"]=="Menu 100"
            click("shellReset")
            click("shellKindFilter")
            capture(language+"-shell-filter")
            click("shellKind_1")
            assert find("shellCatalogList").property("count")==2
            click("shellSource_0")
            click("shellArchive")
            assert prefs.ui_text("仅保存所选发送到入口，不包含它指向的文件。") in prompts[-1][1]
            click("confirmCancel")
            click("shellReset")
            QTest.keyClick(window, Qt.Key_F5)
            QTest.qWait(120)
            assert requests.pop()=="shell-catalog"
            backend._completed("shell-catalog",dict(items=[dict(base)],gaps=["registry"],scan={"cancelled":True}),"")
            QTest.qWait(100)
            assert not find("shellArchive").isEnabled() and find("shellCatalogDetails").isEnabled()
            capture(language+"-shell-partial")
            click("computerIconsTab")
            assert not backend._pending and not requests
            click("windowsToolsTab")

    def windows_tools_flow():
        prefs.setOption("fontScale",1.15)
        tools = backend.windowsTools
        with patch("windows_tools.os.startfile") as settings, patch("windows_tools.subprocess.Popen") as control:
            for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),("en-US","smoke",840),("ja-JP","sand",840)):
                prefs.selectTheme(theme)
                prefs.setOption("language",language)
                window.resize(width,700)
                click("navPage7")
                assert tools.canEdit and not tools.pins
                capture(language+"-tools")
                for n in range(14):
                    title, hint = [find(prefix+str(n)) for prefix in ("systemToolTitle","systemToolHint")]
                    assert title.property("text") == prefs.ui_text(tools.catalog[n]["title"])
                    for label in (title,hint):
                        assert not label.property("truncated") and label.width() >= 120
                click("pinTool0")
                click("pinTool2")
                click("favoriteTools")
                click("toolUp2")
                assert tools.pins == ["index","features"]
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(120)
                capture(language+"-pins")
                assert find("systemToolTitle2").mapToScene(QPointF()).y() < find("systemToolTitle0").mapToScene(QPointF()).y()
                click("toolDown2")
                click("pinTool2")
                click("pinTool0")
                assert not tools.pins and find("toolEmpty")
                click("favoriteTools")
                click("toolCategory")
                click("toolGroup3")
                assert find("toolCategory").property("currentIndex") == 3
                find("toolQuery").setProperty("text","存储感知")
                QTest.qWait(80)
                assert find("systemToolTitle7").property("text") == prefs.ui_text("存储感知")
                find("toolQuery").setProperty("text","no-results")
                assert find("toolEmpty")
                click("navPage0")
                search("ms-settings:powersleep",prefs.ui_text("电源和睡眠"))
                assert backend.page == 7 and backend.maintenanceMode == 4
                assert find("toolQuery").property("text") == prefs.ui_text("电源和睡眠")
                settings.assert_not_called()
                control.assert_not_called()
                click("systemToolOpen8")
                settings.assert_called_once_with("ms-settings:powersleep")
                settings.reset_mock()
                click("clearToolQuery")
                tools.path.write_bytes(b'{"schema":2}')
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(80)
                assert not find("pinTool0").isEnabled() and not tools.canEdit
                capture(language+"-unavailable")
                tools.path.unlink()
                click("reloadTools")
                assert tools.canEdit and not tools.problem
                click("navPage0")
        assert not requests and not prompts

    def tools_flow():
        dialog = window.findChild(QObject, "informationDialog")
        query = "设置 · 文件。测试 %1"
        location = str(temp / "设置.exe")
        key = r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\App Paths\设置.exe"
        ref = dict(kind="App Paths", id="ref", name="设置.exe", scope="当前用户 / 64 位",
                   path=key, target=location, canReview=False, canRemove=True, revision="A"*64,
                   reason="登记指向的 EXE 不存在")
        protected = dict(ref, id="owner", name="工具 · " + "Network Tools " * 11,
                         scope="系统 / 32 位", canRemove=False, ownerName=query, ownerId=fixture["id"],
                         reason=f"登记指向的 EXE 不存在。路径仍在「{query}」的登记目录内。此登记为系统范围，改动会影响所有用户")
        for language, theme, width in (("en-US", "smoke", 1120), ("ja-JP", "sand", 840)):
            prefs.selectTheme(theme)
            prefs.setOption("fontScale", 1.15)
            prefs.setOption("language", language)
            window.resize(width, 700)
            click("navPage1")
            click("maintenanceKeywordSearch")
            click("keywordFiles")
            backend.keywordDirectoryChosen.emit(str(temp))
            find("keywordQuery").setProperty("text", query)
            click("navPage3")
            click("languageTraditional")
            click("navPage1")
            assert find("keywordQuery").property("text") == query and find("keywordScope").property("text") == str(temp)
            click("navPage3")
            click("languageEnglish" if language == "en-US" else "languageJapanese")
            click("navPage1")
            click("keywordStart")
            assert requests.pop() == "keyword-search" and backend.keywordRequest["scope"] == str(temp)
            hit = dict(kind="文件", name="设置.exe", path=location, directory=str(temp), scope="名称命中",
                       reason=f"在指定目录中匹配「{query}」。进入审阅后会重新核对目录归属。")
            backend._completed("keyword-search", dict(items=[hit], count=1305, excluded=8, skipped=1), "")
            capture(language + "-files")
            assert find("reviewKeywordResult").property("displayLabel") == prefs.ui_text("审阅目录")
            assert query in find("operationStatus").property("text")
            click("maintenanceDetails")
            assert query in dialog.property("message") and location in dialog.property("message")
            assert prefs.ui_text("位置") in dialog.property("message")
            click("explainDiagnostic")
            assert location in find("explanationPath").property("text")
            click("closeExplanation")
            results = find("maintenanceResults")
            find("keywordQuery").setProperty("text", "")
            QTest.keyClick(window, Qt.Key_F5)
            QTest.qWait(80)
            assert not requests and results.property("count") == 0
            find("keywordQuery").setProperty("text", query + " 2")
            assert find("maintenanceEmpty").property("text") == prefs.ui_text("查找条件已更改，请重新查找。")
            click("refreshAction")
            assert requests.pop() == "keyword-search" and backend.keywordRequest["query"] == query + " 2"
            backend._completed("keyword-search", dict(items=[], count=5), "")
            assert find("maintenanceEmpty").property("text") == prefs.ui_text("当前没有命中结果")
            find("keywordQuery").setProperty("text", query)
            click("keywordStart")
            assert requests.pop() == "keyword-search"
            backend._completed("keyword-search", dict(items=[hit]), "")
            backend.keywordDirectoryChosen.emit(str(temp / "changed"))
            assert results.property("count") == 0
            backend.keywordDirectoryChosen.emit(str(temp))
            assert results.property("count") == 1
            click("keywordRegistry")
            assert results.property("count") == 0
            click("keywordRegistry32")
            QTest.keyClick(window, Qt.Key_F5)
            QTest.qWait(100)
            assert requests.pop() == "keyword-search" and backend.keywordRequest["view"] == "Registry32"
            assert backend.keywordRequest["kind"] == "registry" and backend.keywordRequest["scope"] == r"HKCU\Software"
            value = dict(kind="注册表数值", name="设置", path=key, scope="32 位 · 数值名称命中",
                         reason=f"数值名称匹配「{query}」。", view="Registry32", key="设置", hive="CurrentUser")
            limit = "已达 250 条结果上限，请缩小搜索范围"
            backend._completed("keyword-search", dict(items=[dict(value) for _ in range(250)], count=300, limit=limit), "")
            capture(language + "-registry-search")
            assert find("maintenanceNotice").property("text") == prefs.ui_text(limit)
            assert prefs.ui_text(limit) not in find("operationStatus").property("text")
            assert "searchReview" not in backend.maintenanceRows[0]
            click("keywordRegistry64")
            assert results.property("count") == 0
            click("keywordRegistry32")
            assert results.property("count") == 250
            click("maintenanceDetails")
            assert dialog.property("message").endswith(prefs.ui_text("数值名称") + "\n设置")
            click("informationClose")
            job = Job("keyword-search", dict(backend.keywordRequest))
            backend._jobs.append(job)
            backend._scan_job = job
            backend._busy = True
            job.signals.progress.connect(backend._scan_progress)
            job.signals.progress.emit("查找注册表键和数值名称", 123)
            QTest.qWait(100)
            assert prefs.ui_text("查找注册表键和数值名称") in find("operationStatus").property("text")
            click("cancelNativeScan")
            assert job.stop.is_set()
            backend._completed("keyword-search", dict(items=[value], count=123,
                scan=dict(cancelled=True, stage="查找注册表键和数值名称")), "")
            capture(language + "-stopped")
            assert prefs.ui_text("已取消") in find("maintenanceNotice").property("text")
            assert not any(item.objectName() == "reviewKeywordResult" and item.isVisible()
                           for item in visual_items(window.contentItem()))
            click("maintenanceTab")
            click("maintenanceScan")
            assert requests.pop() == "maintenance"
            history = dict(ref, kind="历史安装目录", canReview=True, canRemove=False, target="",
                           scope="原登记与卸载程序均已不存在", reason="")
            backend._completed("maintenance", dict(items=[history]), "")
            capture(language + "-history")
            assert find("reviewHistory").property("displayLabel") == prefs.ui_text("审阅目录")
            click("registryReferencesTab")
            backend._completed("maintenance", dict(items=[ref, protected]), "")
            capture(language + "-app-paths")
            click("removeAppPath")
            assert backend._pending == ("remove-reference", dict(name=ref["name"], revision=ref["revision"]))
            assert find("confirmAccept").property("displayLabel") == prefs.ui_text("备份并移除")
            assert key in prompts[-1][1] and prompts[-1][1].endswith(location)
            click("confirmCancel")
            click("maintenanceDiagnostics")
            assert find("maintenanceRowScope").property("text").endswith(query)
            click("maintenanceDetails")
            capture(language + "-diagnostic")
            assert dialog.property("title") == protected["name"]
            assert query in dialog.property("message") and key in dialog.property("message")
            assert prefs.ui_text("此登记为系统范围，改动会影响所有用户") in dialog.property("message")
            with patch("qt_app.QGuiApplication.clipboard") as clipboard:
                click("copyMaintenanceDetails")
                clipboard.return_value.setText.assert_called_once_with(dialog.property("message"))
            click("informationClose")
            click("navPage7")
            click("windowsToolsTab")
            capture(language + "-windows")
            assert find("systemToolTitle2").property("text") == prefs.ui_text("搜索索引")
            with patch("qt_app.os.startfile") as settings, patch("qt_app.subprocess.Popen") as control:
                for i in range(2):
                    click("systemToolOpen" + str(i))
                click("systemToolOpen2")
                assert requests.pop()=="search-index"
                click("indexOptions")
                click("leaveIndex")
                assert [call.args[0] for call in settings.call_args_list] == [
                    "ms-settings:optionalfeatures", "ms-settings:storagesense"]
                assert control.call_args.args[0][-1] == "Microsoft.IndexingOptions"
            for tab, mode in (("shellToolsTab", "verbs"), ("computerIconsTab", "icons")):
                click(tab)
                click("maintenanceScan")
                assert requests.pop() == "shell-review"
                menu = dict(ref, kind="右键菜单" if mode == "verbs" else "此电脑图标", revision="original",
                            scope="当前用户 · 目标 EXE 不存在" if mode == "verbs" else "当前用户 · 目标标识未注册",
                            reason="静态菜单指向的 EXE 已不存在" if mode == "verbs" else "图标指向的 Windows 标识已不存在")
                backend._completed("shell-review", dict(items=[menu], ignored=5), "")
                capture(language + "-" + mode)
                click("removeAppPath")
                assert backend._pending == ("shell-change", dict(mode=mode, path=key, revision="original"))
                assert key in prompts[-1][1] and location in prompts[-1][1]
                click("confirmCancel")
            backend._completed("shell-review", dict(items=[dict(menu, canRemove=False)]), "")
            capture(language + "-only-diagnostics")
            assert find("maintenanceDiagnostics").property("selected") and len(backend.maintenanceRows) == 1
            click("driverToolsTab")
            driver = dict(ref, kind="第三方驱动包", name="oem3.inf · 设置", id="oem3.inf",
                          canRemove=False, canExport=True, scope="未在当前设备清单中关联", reason="",
                          deviceCount=0,stamp="a"*64,original="example.inf")
            backend._completed("drivers", dict(items=[driver]), "")
            capture(language + "-drivers")
            assert prefs.ui_text(driver["scope"]) in find("maintenanceRowScope").property("text")
            click("removeAppPath")
            assert backend.picker.active and backend.picker.title == "选择驱动包备份目录"
            backend.picker.cancel()
            QTest.qWait(180)
            assert not backend._pending and not requests

    def diagnostics_flow():
        report = backend.diagnostics
        backend._startup_timings = dict(hostStarted=15.0,pythonStarted=17.25,firstFrame=20.0,inventoryReady=20.75)
        prefs.setOption("fontScale",1.15)
        hardware = dict(processors=[dict(vendor="Intel",cores=8,threads=16)],
                        memory=[dict(size=32*2**30)],graphics=[dict(vendor="Intel"),dict(vendor="NVIDIA")])
        storage = dict(disks=[dict(media="SSD",bus="NVMe",size=2**40)],
                       volumes=[dict(size=400*2**30,free=230*2**30),dict(size=None,free=None)])
        def read(action, **kwargs):
            return {"diagnostic-hardware":hardware, "diagnostic-storage":storage}[action]

        def settle():
            for _ in range(100):
                QTest.qWait(20)
                if not report.loading:
                    return
            raise AssertionError("timed out reading diagnostic sections")

        for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),("en-US","smoke",840),("ja-JP","sand",840)):
            prefs.selectTheme(theme)
            prefs.setOption("language",language)
            window.resize(width,700)
            with patch("diagnostic_report.invoke",side_effect=read) as probes:
                if width >= 1100:
                    click("appVersionLabel")
                    click("diagnosticReportAction")
                else:
                    search("hardware",prefs.ui_text("本机诊断报告"))
                probes.assert_not_called()
                assert report.selected == ["system","timing"]
                assert prefs.ui_text("运行环境就绪") in report.preview and "5.75" in report.preview
                click("reportSection-system")
                click("reportSection-timing")
                assert not report.preview and not find("saveReport").isEnabled()
                for key in ["hardware","storage","history"]:
                    click("reportSection-"+key)
                settle()
                assert probes.call_count == 2 and report.ready
                text = find("diagnosticPreview").property("text")
                preview = find("diagnosticPreview")
                panel = find("reportPreviewPanel")
                assert panel.width() >= 400 and panel.height() >= 300, (panel.width(),panel.height())
                assert 350 <= preview.width() < panel.width() and preview.height() > 200
                assert preview.mapToScene(QPointF()).x() < window.width() - 350
                assert text == report.preview and "Intel" in text and "NVMe" in text and "32.00 GiB" in text
                assert prefs.ui_text("记录总数") in text and prefs.ui_text("无法读取") in text
                if language=="en-US":
                    assert not any("\u4e00" <= ch <= "\u9fff" for ch in text), text
                capture(language+"-report")
                area = find("reportScroll").property("contentItem")
                bar = find("previewScrollBar")
                assert bar.height() > 280 and bar.mapToScene(QPointF()).x() >= panel.mapToScene(QPointF(panel.width()-24,0)).x()
                end = area.property("contentHeight")-area.height()
                assert end > 0
                area.setProperty("contentY",end)
                QTest.qWait(70)
                assert abs(area.property("contentY")-end) < 2
                assert preview.mapToScene(QPointF(0,preview.height())).y() <= panel.mapToScene(QPointF(0,panel.height())).y()+2
                click("refreshReport")
                settle()
                assert probes.call_count == 4 and report.preview == text
                click("saveReport")
                assert backend.picker.active
                QTest.keyClick(window,Qt.Key_Escape)
                QTest.qWait(180)
                assert not backend.picker.active and report.ready
                click("reportSection-storage")
                assert "NVMe" not in report.preview
                click("saveReport")
                file = temp / (language+"-test.txt")
                find("pickerFilename").setProperty("text",str(file))
                click("pickerAccept")
                assert file.read_text(encoding="utf-8-sig") == find("diagnosticPreview").property("text")
                assert find("diagnosticNotice").property("text") == prefs.ui_text("诊断报告已保存。")
                capture(language+"-saved")
                click("closeReport")
                assert not report.ready and not report.preview and not requests
                click("navPage0")

    def folder_activity_flow():
        import activity_engine as live
        from test_folder_activity import frames
        prefs.setOption("fontScale",1.15)
        view=backend.folderActivity
        folder=r"E:\Example\Build output"
        scope=live.Scope(folder,(1,2,3),(),frozenset())
        with patch("qt_app.QThreadPool.globalInstance") as pool,patch("activity_engine.root_id",return_value=scope.folder_id),\
                patch("activity_engine.verify"),patch("qt_app.invoke",side_effect=AssertionError("unexpected native call")):
            del backend._submit
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                click("navPage0")
                search("disk activity",prefs.ui_text("磁盘活动"))
                assert backend.spaceSection==12 and not view.state["folder"]
                assert not find("startActivity").isEnabled()
                actions=pool.return_value.start
                actions.reset_mock()
                def fill(mode,title,callback,**kw):
                    assert mode=="folder"
                    callback(folder)
                with patch.object(backend.picker,"request",side_effect=fill):
                    click("chooseActivityFolder")
                assert view.state["folder"]==folder
                click("activityDuration")
                click("activitySeconds1")
                assert view.state["duration"]==30
                capture(language+"-ready")
                click("startActivity")
                assert folder in prompts[-1][1] and "30 s" in prompts[-1][1]
                click("confirmCancel")
                assert not backend.busy and not actions.call_count
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(130)
                click("confirmAccept")
                job=actions.call_args.args[0]
                assert job.action==live.OBSERVE and job.record is None
                for sample in frames():
                    job.signals.snapshot.emit(sample)
                    QTest.qWait(20)
                assert view.state["count"]==4 and find("activityFile0").property("text")=="preview.png  →  preview-final.png"
                assert not find("activityTotal").property("truncated")
                assert not any(i.objectName()=="cancelNativeScan" and i.isVisible() for i in visual_items(window.contentItem()))
                capture(language+"-live-small")
                window.resize(1280,720)
                capture(language+"-live")
                click("stopActivity")
                assert job.stop.is_set()
                job.signals.done.emit(live.OBSERVE,dict(scope=scope,cancelled=False,limited=False),"")
                QTest.qWait(150)
                assert view.state["message"]==live.STOPPED
                assert find("operationStatus").property("text")==prefs.ui_text(live.STOPPED)
                click("activityRow1")
                assert not find("activityOwners").isEnabled()
                click("activityRow0")
                assert find("activityOwners").isEnabled()
                click("activityOwners")
                click("confirmAccept")
                owner=actions.call_args.args[0]
                assert owner.action==live.INSPECT and owner.record is None and actions.call_count==2
                owner.signals.done.emit(live.INSPECT,dict(cancelled=False,owners=[dict(pid="200",image="Example.exe")]),"")
                QTest.qWait(140)
                assert "Example.exe" in find("activityMessage").property("text")
                capture(language+"-owners")
                click("activityFilter")
                click("activityFilterKind4")
                assert len(view.rows)==1 and view.state["kind"]==4
                click("exportActivity")
                target=temp/(language+"-test-changes.csv")
                find("pickerFilename").setProperty("text",str(target))
                click("pickerAccept")
                result=target.read_text(encoding="utf-8-sig")
                assert len(result.splitlines())==2 and "F001" in result and "preview" not in result and "Example" not in result
                click("spaceReportAction")
                assert not view.rows and not view.state["folder"] and backend.spaceSection==0
                window.resize(840,700)
                capture(language+"-entry")
                click("spaceActivityAction")
                assert backend.spaceSection==12
                assert not requests

    def reminder_flow():
        from datetime import datetime,timedelta
        from test_scan_reminders import mockscan
        import scan_reminders as reminders
        prefs.setOption("fontScale",1.15)
        plan=backend.scanPlan
        with patch("qt_app.QThreadPool.globalInstance") as pool,patch("qt_app.invoke",side_effect=mockscan):
            del backend._submit
            launches=0
            def complete(stop=False):
                nonlocal launches
                click("confirmAccept")
                launches+=1
                assert pool.return_value.start.call_count==launches,pool.return_value.start.call_args_list
                job=pool.return_value.start.call_args.args[0]
                assert job.action==reminders.ACTION
                if stop:
                    click("cancelNativeScan")
                job.run()
                QTest.qWait(135)
                assert not backend.busy
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                now=datetime(2026,12,25,17,35)
                plan.path=temp/(language+"-test-reminder.json")
                plan.now=lambda:now
                plan.reload()
                window.resize(840,700)
                click("navPage0")
                search("scan reminder",prefs.ui_text("扫描提醒"))
                assert not find("reminderEnabled").property("checked")
                assert not plan.path.exists() and not plan.due
                assert find("settingsCategory-scan").property("selected")
                click("reminderEnabled")
                click("reminderDay")
                click("reminderWeekday1")
                assert find("reminderDay").property("currentIndex")==1
                scroll=find("reminderScroll")
                scroll.setProperty("contentY",max(0,scroll.property("contentHeight")-scroll.height()))
                QTest.qWait(140)
                click("planPick_managed")
                click("planPick_browser")
                assert find("saveReminder").isEnabled()
                capture(language+"-rules-small")
                click("saveReminder")
                assert plan.settings["enabled"] and plan.settings["scopes"]==["browser","temp","shader","thumbnails","managed"],plan.settings
                assert plan.settings["next"]=="2026-12-28 18:00",plan.settings
                assert not find("saveReminder").isEnabled()
                window.resize(1280,720)
                scroll.setProperty("contentY",0)
                capture(language+"-rules")
                click("navPage0")
                now+=timedelta(days=5)
                plan.tick()
                QTest.qWait(140)
                assert plan.due and not backend.busy
                click("dueScanReminder")
                assert backend.spaceSection==11 and not plan.report["ready"]
                window.resize(840,700)
                capture(language+"-due")
                click("deferReport")
                assert not plan.due
                now+=timedelta(minutes=30)
                plan.tick()
                QTest.qWait(140)
                click("runReport")
                assert prefs.ui_text("浏览器缓存") in prompts[-1][1] and "HiddenAccount" not in prompts[-1][1]
                click("confirmCancel")
                assert plan.due and pool.return_value.start.call_count==launches
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(125)
                complete(True)
                assert plan.report["stopped"] and plan.due
                click("runReport")
                complete()
                assert not plan.report["stopped"] and not plan.due
                assert find("planAmount0_0").property("text")=="8.0 KiB"
                assert find("planAmount1_0").property("text")=="0.0 B"
                capture(language+"-report-small")
                window.resize(1280,720)
                capture(language+"-report")
                click("exportScanReport")
                target=temp/(language+"-test-report.csv")
                find("pickerFilename").setProperty("text",str(target))
                click("pickerAccept")
                output=target.read_text(encoding="utf-8-sig")
                assert prefs.ui_text("浏览器缓存") in output and "HiddenAccount" not in output
                click("reportSettings")
                assert find("reminderEnabled").property("checked")
                click("reminderEnabled")
                click("saveReminder")
                assert not plan.settings["enabled"]
                click("reminderReview")
                click("spaceReportAction")
                assert backend.spaceSection==0
                assert not requests

    def privacy_flow():
        import re
        import privacy_review as privacy
        from test_privacy_review import example
        prefs.setOption("fontScale",1.15)
        with patch("qt_app.QThreadPool.globalInstance") as pool,patch("qt_app.os.startfile") as settings,\
                patch("qt_app.QDesktopServices.openUrl",return_value=True) as guide:
            del backend._submit
            count=0
            def respond(cancel=False):
                nonlocal count
                click("confirmAccept")
                count+=1
                assert pool.return_value.start.call_count==count,(count,pool.return_value.start.call_args_list)
                job=pool.return_value.start.call_args.args[0]
                assert job.action==privacy.ACTION
                data=example(**{k:job.payload[k] for k in ("source","category","request")})
                if cancel:
                    click("cancelNativeScan")
                job.signals.done.emit(job.action,data,"")
                QTest.qWait(140)
                assert backend.privacyReview["reviewed"]!=cancel
            def check(name):
                capture(language+"-"+name)
                if language=="en-US":
                    for item in visual_items(window.contentItem()):
                        if not item.isVisible() or not item.metaObject().className().startswith(("QQuickText","Label")):
                            continue
                        value=item.property("text")
                        assert not isinstance(value,str) or not re.search(r"[\u4e00-\u9fff]",value),(name,value)
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                click("navPage4")
                click("cacheTab")
                item=dict(app="Chrome · Profile 7",type="Cache",path=r"C:\Example\Chrome\Profile 7\Cache",
                          rule="browser",reason="可重建的缓存",bytes=1024,measured=True,size="1.0 KiB",stamp="A",
                          canClean=True,canBrowse=True,selected=False,source="",risk="")
                backend._completed("cache-scan",dict(items=[item],note="",coverage=[],ruleSet=cache_scope()),"")
                QTest.qWait(160)
                click("cachePrivacy_0")
                assert backend.privacyReview["source"]=="chrome"
                assert find("privacyTab").property("selected")
                click("privacyKind_history")
                click("privacyPreview")
                assert backend._pending[0]==privacy.ACTION
                assert "Google Chrome" in prompts[-1][1] and "History" in prompts[-1][1]
                assert "Example" not in prompts[-1][1]
                check("privacy-prompt")
                click("confirmCancel")
                assert pool.return_value.start.call_count==count
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(120)
                respond()
                assert find("privacyName0").property("text")=="Default"
                check("privacy-narrow")
                click("privacyProfiles")
                click("privacyProfile2")
                assert not any(
                    i.isVisible() and i.objectName()=="privacyRow0" for i in visual_items(window.contentItem()))
                assert find("privacyName1").property("text")=="Profile 7"
                window.resize(1280,720)
                check("privacy")
                click("privacyKind_signin")
                assert not backend.privacyReview["rows"]
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(100)
                assert not backend._pending and pool.return_value.start.call_count==count
                check("privacy-signin")
                click("privacyHelp")
                assert guide.call_args.args[0].toString()==privacy.GUIDES["chrome"]
                click("privacySource")
                click("privacyApp3")
                click("privacyKind_session")
                click("privacyPreview")
                respond(True)
                assert find("privacyNotice0").property("text")==prefs.ui_text(privacy.CANCELLED)
                search("File MRU",prefs.ui_text("Office 最近记录"))
                assert backend.privacyReview["source"]=="office"
                click("privacyPreview")
                respond()
                assert find("privacyName0").property("text")=="Word"
                assert "18" in find("privacyMeasure0").property("text")
                check("privacy-office")
                click("privacySource")
                click("privacyApp5")
                assert not backend.privacyReview["rows"]
                click("recentSettings")
                assert settings.call_args.args[0]=="ms-settings:personalization-start"
                click("privacyPreview")
                respond()
                assert find("privacyName1").property("text")==prefs.ui_text("自动跳转列表")
                click("diskUsageTab")
                assert not backend.privacyReview["rows"]
                click("navPage0")

    def managed_flow():
        from test_windows_storage import example
        prefs.setOption("fontScale",1.15)
        def handoff(name):
            panel=find("managedScroll")
            panel.setProperty("contentY",max(0,panel.property("contentHeight")-panel.height()))
            QTest.qWait(85)
            click(name)
        with patch("windows_tools.subprocess.Popen") as launch,patch("windows_tools.os.startfile") as uri:
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                click("navPage3")
                search("Windows.old",prefs.ui_text("以前的 Windows 安装"))
                assert backend.spaceSection==9 and find("managedStorageTab").property("selected")
                assert find("managedTitle").property("text")==prefs.ui_text("以前的 Windows 安装")
                assert "Windows.old" in find("managedExplanation").property("text")
                assert find("managedAmount0").property("text")=="—"
                click("managedScan")
                assert requests.pop()=="cache-scan"
                backend._completed("cache-scan",dict(items=example(),note="",coverage=[]),"")
                QTest.qWait(120)
                assert find("managedTitle").property("text")==prefs.ui_text("以前的 Windows 安装")
                assert "11 / 15" in find("managedCount").property("text")
                assert find("managedAmount0").property("text")=="8.0 MiB"
                capture(language+"-managed-narrow")
                marker=find("managedMarker")
                selected=find("managedRow_previous")
                location=marker.mapToItem(selected,QPointF(marker.width(),marker.height()/2))
                assert location.x()<0 and abs(location.y()-selected.height()/2)<1
                handoff("managedOpen")
                assert uri.call_args.args[0]=="ms-settings:recovery"
                click("managedFilter")
                click("managedGroup4")
                assert find("managedTitle").property("text")==prefs.ui_text("应用崩溃转储")
                click("managedRow_mini")
                QTest.keyClick(window,Qt.Key_Down)
                QTest.qWait(120)
                assert find("managedTitle").property("text")==prefs.ui_text("系统内存转储")
                assert find("managedAmount0").property("text")=="—"
                search("DoSvc",prefs.ui_text("传递优化缓存"))
                assert find("managedFilter").property("currentIndex")==0
                assert find("managedTitle").property("text")==prefs.ui_text("传递优化缓存")
                assert find("managedAmount0").property("text")=="8.0 MiB"
                assert not any(i.isVisible() and i.objectName()=="managedPath" for i in visual_items(window.contentItem()))
                handoff("managedCleanup")
                assert len(launch.call_args.args[0])==1 and launch.call_args.args[0][0].endswith("cleanmgr.exe")
                handoff("managedOpen")
                assert uri.call_args.args[0]=="ms-settings:delivery-optimization-activity"
                window.resize(1280,720)
                capture(language+"-managed")
                click("managedSettings")
                assert uri.call_args.args[0]=="ms-settings:storagesense"
                click("tempCacheTab")
                backend._completed("cache-scan",dict(items=example()[:2],ruleSet=cache_scope(),note="",coverage=[]),"")
                QTest.qWait(145)
                click("cacheInspect_0")
                assert backend.spaceSection==9
                assert find("managedTitle").property("text")==prefs.ui_text("Windows 更新缓存")
                assert find("managedNotice").property("text")==prefs.ui_text(backend.cacheInterruption)
                assert prefs.ui_text("达到统计上限") in find("managedScope").property("text")
                capture(language+"-transferred")
                QTest.keyClick(window,Qt.Key_F5)
                assert requests.pop()=="cache-scan"
                backend._completed("cache-scan",dict(items=example()[:3],note="",scan=dict(cancelled=True)),"")
                QTest.qWait(100)
                assert find("managedNotice").property("text")
                assert not requests and not prompts
                click("tempCacheTab")
                click("navPage7")
                find("toolQuery").setProperty("text",prefs.ui_text("存储设置"))
                QTest.qWait(150)
                click("reviewSystemStorage1")
                assert backend.spaceSection==9 and not backend.cachesScanned
                click("navPage0")

    def components_flow():
        import component_review as components
        import system_review as system
        from test_component_review import examples,provisioned
        prefs.setOption("fontScale",1.15)
        view=backend.systemReview
        with patch.object(Backend,"machineActionsAvailable",True),patch("qt_app.QThreadPool.globalInstance") as pool,\
                patch("component_review.collect",return_value=components.classify(examples())),\
                patch("windows_tools.launch") as launch,patch("qt_app.invoke",side_effect=AssertionError("real query")):
            del backend._submit
            jobs=pool.return_value.start
            def read():
                job=jobs.call_args.args[0]
                assert job.action==system.READ and job.record is None
                job.run()
                QTest.qWait(155)
                assert view.userCount==9 and view.provisionedCount==-1
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                click("navPage0")
                jobs.reset_mock()
                search("provisioned",prefs.ui_text("Windows 组件"))
                assert backend.page==7 and backend.maintenanceMode==8 and not view.ready
                assert find("systemReviewTab").property("selected") and not find("windowsToolsTab").property("selected")
                jobs.assert_not_called()
                capture(language+"-start")
                click("readSystemReview")
                read()
                assert len(view.selected["links"])==2
                capture(language+"-small")
                click("systemReviewRow_1")
                assert view.selected["id"].startswith("ClearDemo.Player")
                with patch("os.startfile") as open_page:
                    click("systemReviewTool_app-options")
                    open_page.assert_called_once_with("ms-settings:appsfeatures-app?ClearDemo.Player_123456789abcd")
                click("reviewLinks")
                capture(language+"-linked")
                click("reviewRelation_0")
                assert view.selected["id"].startswith("Audio.Core")
                click("systemReviewSearch")
                for code in (Qt.Key_P,Qt.Key_L,Qt.Key_A,Qt.Key_Y):
                    QTest.keyClick(window,code)
                QTest.qWait(100)
                assert len(view.rows)==2
                click("clearSystemReview")
                click("systemReviewFilter")
                click("systemFilter_system")
                assert len(view.rows)==2 and view.category=="system"
                click("reviewProvisioned")
                assert prompts[-1][0]==prefs.ui_text("授权核对新用户预装？")
                capture(language+"-approval")
                click("confirmCancel")
                assert jobs.call_count==1 and not view.approval
                click("reviewProvisioned")
                click("confirmAccept")
                job=jobs.call_args.args[0]
                assert job.action==components.INSPECT and job.record is None
                job.signals.done.emit(job.action,provisioned(session.process,job.payload["request"]),"")
                QTest.qWait(130)
                assert view.provisionedCount==2
                click("systemReviewFilter")
                click("systemFilter_provisioned")
                assert len(view.rows)==3
                click("systemReviewRow_2")
                assert view.selected["id"].startswith("Provision.Only")
                capture(language+"-compared")
                window.resize(1280,720)
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(125)
                read()
                assert jobs.call_count==3
                capture(language+"-desktop")
                click("systemReviewTool_apps")
                launch.assert_called_once_with(4)
                launch.reset_mock()
                click("windowsToolsTab")
                assert not view.ready and backend.maintenanceMode==4
                click("systemReviewTab")
                assert find("readSystemReview").isEnabled()
                click("navPage0")

    def update_status_flow():
        import system_review as system
        import update_review as updates
        from test_update_review import source,FIX
        prefs.setOption("fontScale",1.15)
        view=backend.systemReview
        with patch.object(Backend,"machineActionsAvailable",False),patch("qt_app.QThreadPool.globalInstance") as pool,\
                patch("update_review._get",side_effect=source) as fetch,patch("os.startfile") as launch,\
                patch("bridge_client.invoke",side_effect=AssertionError("real query")),\
                patch("qt_app.invoke",side_effect=AssertionError("real query")):
            del backend._submit
            jobs=pool.return_value.start
            def resolve(action):
                job=jobs.call_args.args[0]
                assert job.action==action and job.record is None
                job.run()
                QTest.qWait(155)
                assert view.ready and not backend.busy
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                click("navPage0")
                jobs.reset_mock()
                fetch.reset_mock()
                search("wua",prefs.ui_text("更新与防护"))
                assert backend.page==7 and backend.maintenanceMode==8 and not view.ready
                jobs.assert_not_called()
                assert view.current=="updates"
                click("systemTopic")
                capture(language+"-switch")
                click("topic_components")
                assert view.current=="components" and not view.ready
                click("systemTopic")
                click("topic_updates")
                click("readSystemReview")
                resolve(system.READ)
                assert not view.selected["canCopy"] and view.canExpand and len(view.rows)==4
                capture(language+"-small")
                click("updateReviewHistory")
                assert prompts[-1][0]==prefs.ui_text("补充本机更新历史？") and not backend.confirmExplorerMenu
                capture(language+"-approval")
                click("confirmCancel")
                assert jobs.call_count==1 and not view.approval
                click("updateReviewHistory")
                click("confirmAccept")
                resolve(system.EXTRA)
                assert not view.canExpand and len(view.rows)==6
                click("systemReviewFilter")
                click("systemFilter_failed")
                assert len(view.rows)==2 and view.category=="failed"
                click("systemReviewSearch")
                for code in (Qt.Key_8,Qt.Key_0,Qt.Key_0,Qt.Key_F):
                    QTest.keyClick(window,code)
                QTest.qWait(100)
                assert len(view.rows)==1
                assert FIX in view.selected["title"]
                capture(language+"-filtered")
                click("clearSystemReview")
                click("systemReviewFilter")
                click("systemFilter_removable")
                assert len(view.rows)==1 and view.selected["canCopy"]
                window.resize(1280,720)
                QTest.qWait(110)
                capture(language+"-desktop")
                info=find("systemReviewDetails")
                info.setProperty("contentY",max(0,info.property("contentHeight")-info.height()))
                QTest.qWait(80)
                capture(language+"-history")
                click("systemReviewTool_update-history")
                launch.assert_called_once_with("ms-settings:windowsupdate-history")
                launch.reset_mock()
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(125)
                resolve(system.READ)
                assert view.canExpand and view.category=="all" and len(view.rows)==4
                assert [c.args[1] for c in fetch.call_args_list]==[updates.BASE,updates.HISTORY,updates.CATALOG,updates.BASE]
                click("windowsToolsTab")
                assert not view.ready and not view.catalog and not view.rows
                click("navPage0")

    def system_options_flow():
        import system_options as options
        import system_review as system
        from test_system_options import snapshot,file,sample
        prefs.setOption("fontScale",1.15)
        view=backend.systemReview
        with patch("qt_app.QThreadPool.globalInstance") as pool,patch("system_options.collect") as collect,\
                patch("system_options.open_settings") as launch,patch("windows_tools.launch") as tool,\
                patch("bridge_client.invoke",side_effect=AssertionError("real query")),\
                patch("qt_app.invoke",side_effect=AssertionError("real query")):
            del backend._submit
            jobs=pool.return_value.start
            def resolve(data):
                job=jobs.call_args.args[0]
                assert job.action==system.READ and job.record is None
                collect.return_value=data
                job.run()
                QTest.qWait(155)
                assert view.ready and not backend.busy and len(view.rows)==11
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                click("navPage0")
                jobs.reset_mock()
                search("hiberfil.sys",prefs.ui_text(options.TITLE))
                assert backend.page==7 and backend.maintenanceMode==8 and not view.ready
                jobs.assert_not_called()
                assert view.current=="options"
                click("readSystemReview")
                resolve(snapshot())
                assert view.selected["id"]=="volume" and not view.selected["canCopy"]
                capture(language+"-small")
                click("reviewLinks")
                click("reviewRelation_0")
                assert view.selected["id"]=="hibernate"
                capture(language+"-file")
                click("systemReviewTool_power-panel")
                launch.assert_called_once_with("power-panel")
                launch.reset_mock()
                click("systemReviewFilter")
                click("systemFilter_power")
                assert len(view.rows)==2
                click("systemReviewRow_1")
                assert view.selected["id"]=="fast"
                click("reviewLinks")
                click("reviewRelation_0")
                assert view.selected["id"]=="hibernate" and view.category=="all"
                click("systemReviewSearch")
                for code in (Qt.Key_O,Qt.Key_N,Qt.Key_E,Qt.Key_D):
                    QTest.keyClick(window,code)
                QTest.qWait(100)
                assert len(view.rows)==1 and view.selected["id"]=="cloud"
                capture(language+"-cloud")
                click("clearSystemReview")
                window.resize(1280,720)
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(120)
                resolve(snapshot(fileType="reduced",s4=False,files=[file("hiberfil.sys","logical"),*sample()["files"][1:]]))
                assert view.hasWarning
                click("systemReviewFilter")
                click("systemFilter_limited")
                assert len(view.rows)==1
                capture(language+"-desktop")
                click("systemReviewFilter")
                click("systemFilter_integrations")
                click("systemReviewRow_1")
                click("systemReviewTool_index")
                tool.assert_called_once()
                tool.reset_mock()
                click("systemTopic")
                click("topic_updates")
                assert not view.ready and view.current=="updates"
                click("navPage0")

    def drivers_flow():
        import driver_backups as backup
        from test_driver_review import rows,result
        prefs.setOption("fontScale",1.15)
        view=backend.driverReview
        backend.picker.browse(str(temp))
        with patch("qt_app.QThreadPool.globalInstance") as pool,patch("activity_engine.root_id",return_value=(1,2,3)), \
                patch("driver_backups.run",side_effect=AssertionError("actual backup")), \
                patch("qt_app.driver_inventory",side_effect=lambda *args:dict(items=rows())), \
                patch("driver_review.subprocess.Popen") as launch:
            del backend._submit
            jobs=pool.return_value.start
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                click("navPage0")
                jobs.reset_mock()
                search("pnputil",prefs.ui_text("驱动包"))
                assert backend.page==7 and backend.maintenanceMode==3 and not backend.maintenanceRows
                click("maintenanceScan")
                job=jobs.call_args.args[0]
                assert job.action=="drivers"
                job.run()
                QTest.qWait(140)
                assert len(backend.maintenanceRows)==5
                capture(language+"-small")
                click("driverFilter")
                click("driverGroup_shared")
                assert len(backend.maintenanceRows)==1
                assert "3" in find("maintenanceRowScope").property("text")
                click("driverFilter")
                click("driverGroup_older")
                assert len(backend.maintenanceRows)==1
                capture(language+"-older")
                click("driverCheck_0")
                assert backend.picker.active
                click("pickerAccept")
                assert prompts[-1][0]==prefs.ui_text("核对选定的驱动备份？")
                capture(language+"-approval")
                click("confirmCancel")
                assert not view.approval and jobs.call_count==1
                click("driverCheck_0")
                click("pickerAccept")
                click("confirmAccept")
                job=jobs.call_args.args[0]
                assert job.action==backup.VERIFY and job.stop is not None
                sample=dict(result(temp),matched=2,missing=1,different=1,extra=1,equal=False,
                            examples=["media.cat","nested\\audio.bin"])
                job.signals.done.emit(job.action,sample,"")
                QTest.qWait(145)
                assert view.lastReport==backup.DIFFERENT
                capture(language+"-mismatch")
                click("informationClose")
                click("driverReport")
                click("informationClose")
                click("removeAppPath")
                click("pickerAccept")
                assert prompts[-1][0]==prefs.ui_text("备份并核对驱动包？")
                assert "ClearSweep-oem1-" in prompts[-1][1]
                click("confirmCancel")
                assert jobs.call_count==2
                click("driverGuide")
                capture(language+"-guide")
                click("informationClose")
                click("driverDevices")
                launch.assert_called_once()
                launch.reset_mock()
                click("driverFilter")
                click("driverGroup_all")
                click("driverQuery")
                for code in (Qt.Key_O,Qt.Key_E,Qt.Key_M,Qt.Key_2):
                    QTest.keyClick(window,code)
                QTest.qWait(100)
                assert len(backend.maintenanceRows)==2
                click("driverClear")
                window.resize(1280,720)
                capture(language+"-desktop")
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(110)
                assert jobs.call_count==3 and not view.lastReport
                jobs.call_args.args[0].run()
                click("windowsToolsTab")
                assert not backend.maintenanceRows
                click("navPage0")

    def permissions_flow():
        import app_permissions as permissions
        import system_review as system
        from test_app_permissions import examples,package,store
        prefs.setOption("fontScale",1.15)
        view=backend.systemReview
        with patch("qt_app.QThreadPool.globalInstance") as pool,patch("app_permissions.collect") as collect,\
                patch("os.startfile") as launch,patch("windows_tools.launch") as tool,\
                patch("store_apps._run",side_effect=AssertionError("real Appx request")),\
                patch("qt_app.invoke",side_effect=AssertionError("real query")):
            del backend._submit
            jobs=pool.return_value.start
            def resolve(data):
                job=jobs.call_args.args[0]
                assert job.action==system.READ and job.record is None
                collect.return_value=permissions.classify(data)
                job.run()
                QTest.qWait(165)
                assert view.ready and not backend.busy
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                click("navPage0")
                jobs.reset_mock()
                search("appprivacy",prefs.ui_text(permissions.TITLE))
                assert backend.page==7 and view.current=="permissions" and not view.ready
                jobs.assert_not_called()
                click("readSystemReview")
                resolve(examples())
                assert view.hasWarning and view.selected["id"]=="send"
                click("systemReviewTool_notifications")
                tool.assert_called_once()
                tool.reset_mock()
                click("reviewLinks")
                click("reviewRelation_0")
                assert view.selected["id"]==permissions.LISTENER
                click("systemReviewTool_privacy")
                launch.assert_called_once_with("ms-settings:privacy-notifications")
                launch.reset_mock()
                capture(language+"-small")
                click("reviewLinks")
                click("reviewRelation_0")
                assert view.selected["id"]==package()["id"]
                click("systemReviewFilter")
                click("systemFilter_device")
                assert len(view.rows)==1
                click("systemReviewTool_app-options")
                launch.assert_called_once_with("ms-settings:appsfeatures-app?"+package()["family"])
                launch.reset_mock()
                click("navPage0")
                store(backend)
                QTest.qWait(155)
                capture(language+"-inspector")
                click("reviewAppPermissions")
                assert backend.page==7 and view.current=="permissions"
                resolve(examples()[:2])
                assert view.selected["id"]==package()["id"] and not view.hasWarning
                assert find("systemReviewRows").property("currentIndex")==len(view.rows)-1
                window.resize(1280,720)
                QTest.qWait(120)
                capture(language+"-desktop")
                click("reviewLinks")
                click("reviewRelation_0")
                assert view.selected["id"]=="webcam"
                click("navPage0")
                click("reviewAppPermissions")
                resolve([package(version="2.0.0.0")])
                assert view.hasWarning and not view.selected and view.message==permissions.MISSING
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(120)
                resolve([])
                assert view.selected["id"]=="send" and not view.hasWarning
                click("systemTopic")
                click("topic_components")
                assert not view.ready and view.current=="components"
                click("navPage0")

    def portable_flow():
        import portable_profile as module
        service=backend.portableProfile
        service.attach(prefs)
        prefs.setOption("fontScale",1.15)
        for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
            root=temp/("Profile-"+language)
            root.mkdir()
            prefs.setOption("language",language)
            prefs.selectTheme("sand" if n%2 else "smoke")
            prefs.save()
            with patch("portable_profile._program",return_value=root):
                service.changed.emit()
                window.resize(840,700)
                click("navPage0")
                search("portable profile",prefs.ui_text("便携配置"))
                assert backend.page==3 and window.property("settingsSection")=="portable"
                QTest.qWait(160)
                capture(language+"-small")
                click("portableAdjacent")
                assert service.info["pending"]=="create" and not (root/module.FOLDER).exists(),service.info
                capture(language+"-prompt")
                click("portableCancel")
                assert not (root/module.FOLDER).exists()
                backend.picker.browse(str(root))
                click("portableChoose")
                assert backend.picker.active
                backend.picker.accept("")
                QTest.qWait(180)
                click("portableConfirm")
                assert service.connected and not service.info["warning"],service.info
                old=prefs.dotGridStrength
                prefs.setOption("dotGridStrength",.05)
                prefs.save()
                QTest.qWait(150)
                assert service.info["previous"] and not prefs.saveFailed,service.info
                capture(language+"-linked")
                with patch("portable_profile._commit",side_effect=ValueError(module.CHANGED)):
                    prefs.setOption("dotGridStrength",.77)
                    prefs.save()
                    QTest.qWait(140)
                    assert service.info["warning"] and prefs.saveFailed
                capture(language+"-conflict")
                click("portableReload")
                assert service.info["pending"]=="reload"
                click("portableConfirm")
                assert not prefs.saveFailed and prefs.dotGridStrength==.05
                click("portablePrevious")
                click("portableConfirm")
                assert prefs.dotGridStrength==old
                click("portableReset")
                click("portableConfirm")
                assert not service.connected
                window.resize(1280,720)
                QTest.qWait(170)
                click("portableAdjacent")
                assert service.info["pending"]=="use"
                click("portableConfirm")
                assert service.connected
                capture(language+"-desktop")
                click("portableReset")
                click("settingsCategory-general")
                assert service.connected and not service.plan
                click("settingsCategory-data")
                click("settingsPortableAction")
                click("portableReset")
                click("portableConfirm")
                assert not service.connected

    def sources_flow():
        import source_review
        import source_catalog as catalog
        import windows_tools
        backend._journal=OperationJournal(temp/"ClearSweep"/"Operations")
        service=backend.sources
        prefs.setOption("fontScale",1.15)
        def association(ext,sid):
            return dict(extension=ext,default="Example Reader",identifier="Reader.Document.1",executable="Reader.exe",
                        others=["Other.Reader","Example.PDF"],partial=False)
        with (patch("source_review.QThreadPool.globalInstance") as pool,
              patch("source_catalog.query",side_effect=association) as query,
              patch("source_review.QDesktopServices.openUrl",return_value=True) as website,
              patch("windows_tools.launch") as launch):
            pool.return_value.start.side_effect=lambda job:job.run()
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                root=temp/("Lists-"+language)
                root.mkdir()
                backend.picker.browse(str(root))
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                prefs.save()
                window.resize(840,700)
                click("navPage0")
                capture(language+"-tabs")
                for width in (930,1030,1100,1120,1200,1280,840):
                    window.resize(width,700)
                    QTest.qWait(75)
                    inspect_buttons(language+"-tabs-"+str(width))
                click("softwareSourcesTab")
                assert backend.page==source_review.PAGE and service.mode=="library"
                QTest.keyClick(window,Qt.Key_F,Qt.ControlModifier)
                QTest.qWait(80)
                assert find("catalogSearch").hasActiveFocus()
                click("sourceToggle")
                click("sourceProduct_pdf")
                click("sourceToggle")
                assert service.plan==["zip","pdf"],service.plan
                click("sourceFilter")
                click("sourceGroup_media")
                assert find("sourceProducts").property("count")==2
                capture(language+"-library")
                find("catalogSearch").setProperty("text","impossible")
                QTest.qWait(100)
                click("sourceAll")
                assert find("sourceProducts").property("count")==len(catalog.CATALOG)
                click("sourceSetup")
                click("moveSourceDown")
                assert service.plan==["pdf","zip"]
                capture(language+"-setup")
                marker=find("sourceMarker")
                row=find("sourceProduct_zip")
                assert abs(marker.mapToScene(QPointF(0,marker.height()/2)).y() -
                           row.mapToScene(QPointF(0,row.height()/2)).y())<=1,language
                click("exportSetup")
                assert backend.picker.active
                backend.picker.accept("order.json")
                QTest.qWait(160)
                assert (root/"order.json").exists(),service.info
                click("sourceToggle")
                assert service.plan==["pdf"],service.plan
                click("importSetup")
                backend.picker.accept("order.json")
                QTest.qWait(160)
                assert service.info["pending"] and service.info["additions"]==1,service.info
                capture(language+"-merge")
                click("confirmSetup")
                assert service.plan==["pdf","zip"]
                click("sourceOpener")
                click("extensionQuery")
                for key in (Qt.Key_P,Qt.Key_D,Qt.Key_F):
                    QTest.keyClick(window,key)
                click("checkExtension")
                query.assert_called_with(".pdf",session.process)
                assert service.info["canSuggest"]
                capture(language+"-opener")
                click("sourceDefaults")
                launch.assert_called_with(windows_tools.KEYS.index("defaults"))
                click("sourceSuggest")
                capture(language+"-matches")
                click("sourceWebsite")
                assert website.call_args.args[0].toString()==catalog.BY_ID["pdf"].website
                click("backToAssociation")
                click("extensionQuery")
                QTest.keyClick(window,Qt.Key_A,Qt.ControlModifier)
                QTest.keyClick(window,Qt.Key_X)
                assert not service.info["answer"]
                window.resize(1280,720)
                click("sourceLibrary")
                capture(language+"-desktop")
                click("sourceSetup")
                click("sourceToggle")
                click("sourceToggle")
                assert not service.plan
                click("installedAppsTab")
                search("openwith",prefs.ui_text("打开方式"))
                assert service.mode=="opener" and backend.page==source_review.PAGE
                click("installedAppsTab")
            assert website.call_count==4 and launch.call_count==4
            assert not prompts and not requests,(prompts,requests)

    def packages_flow():
        import package_source as source
        import time
        backend._journal=OperationJournal(temp/"ClearSweep"/"Operations")
        service=backend.sources
        view=service.packages
        prefs.setOption("fontScale",1.15)
        pkg=source.Package("notepad","v8.8.2","8.8.2","npp.8.8.2.Installer.x64.exe",7812106,"c"*64,time.monotonic())
        receipt=source.Receipt(pkg,(9,9,9),"e"*64)
        with (patch("package_review.QThreadPool.globalInstance") as pool,
              patch("package_source.lookup",return_value=pkg) as lookup,
              patch("package_source.compatible",return_value=True),
              patch("package_source.launch") as launch,patch("package_source.download",return_value=receipt) as grab,
              patch("source_review.QDesktopServices.openUrl",return_value=True) as site,
              patch("package_source.open_folder") as folder):
            def complete():
                pool.return_value.start.call_args.args[0].run()
                QTest.qWait(120)
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                prefs.save()
                view._checked.clear()
                view._sent.clear()
                window.resize(840,700)
                click("navPage0")
                click("softwareSourcesTab")
                click("sourceToggle")
                find("catalogSearch").setProperty("text","notepad++")
                QTest.qWait(110)
                click("sourceToggle")
                assert service.plan==["zip","notepad"]
                capture(language+"-catalog")
                click("sourceSetup")
                click("setupBatch")
                assert view.active and view.info["batch"] and not view.info["supported"],view.info
                capture(language+"-website")
                click("packageWebsite")
                click("packageNext")
                assert view.info["key"]=="notepad" and view.info["supported"]
                click("packagePause")
                assert not view.active and view.resumable
                click("setupBatch")
                assert view.info["key"]=="notepad"
                QTest.keyClick(window,Qt.Key_K,Qt.ControlModifier)
                QTest.keyClick(window,Qt.Key_F,Qt.ControlModifier)
                assert view.active and backend.page==9
                capture(language+"-check")
                click("packageCheck")
                assert view.info["busy"] and not backend.requestClose()
                complete()
                capture(language+"-preview")
                assert view.info["mode"]=="preview",view.info
                click("packageDownload")
                job=pool.return_value.start.call_args.args[0]
                job.signals.progress.emit(job.token,source.TRANSFER,3214505)
                capture(language+"-transfer")
                assert view.info["count"]==3214505
                click("packageStop")
                assert job.stop.is_set()
                with patch("package_source.download",side_effect=source.Problem(source.CANCELLED)):
                    complete()
                capture(language+"-paused")
                assert view.info["mode"]=="paused",view.info
                click("packageCheck")
                complete()
                click("packageDownload")
                complete()
                capture(language+"-ready")
                assert view.info["mode"]=="verified"
                click("packageFolder")
                click("packagePrepare")
                capture(language+"-confirm")
                click("packageNo")
                assert launch.call_count==n
                click("packagePrepare")
                click("packageYes")
                complete()
                capture(language+"-sent")
                assert view.info["mode"]=="sent" and launch.call_count==n+1
                click("packagePause")
                click("sourceProduct_notepad")
                click("sourceToggle")
                click("sourceToggle")
                assert not service.plan and not view.resumable
                click("sourceLibrary")
                window.resize(1280,720)
                find("catalogSearch").setProperty("text","notepad++")
                QTest.qWait(110)
                click("sourcePackage")
                assert view.info["mode"]=="sent" and not view.info["batch"]
                click("packageCheck")
                with patch("package_source.lookup",side_effect=source.Problem(source.BAD_RELEASE)):
                    complete()
                capture(language+"-failed")
                QTest.keyClick(window,Qt.Key_Escape)
                QTest.qWait(140)
                assert not view.active
                click("installedAppsTab")
            assert site.call_count==4 and folder.call_count==4 and launch.call_count==4 and grab.call_count==4
            assert not prompts and not requests,(prompts,requests)
            rows,skipped=backend._journal.list_entries()
            assert len(rows)==12 and not skipped and sum(row["state"]=="已取消" for row in rows)==4

    def entries_flow():
        import entry_targets as targets
        import startup_entries as links
        backend._journal=OperationJournal(temp/"ClearSweep"/"Operations")
        service=backend.entryReview
        prefs.setOption("fontScale",1.15)
        backend.navigate(2)
        sandbox=temp/"EntryFixtures"
        sandbox.mkdir()
        shared=sandbox/"Shared"
        shared.mkdir()
        for key in ("edge","vscode","notepad"):
            path=sandbox/targets.PROGRAMS[key].relative
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b"Inert demo data")
        (shared/"Visual Studio Code.lnk").write_bytes(b"Other user")
        evidence=dict(windows="trusted",publisher="Microsoft Corporation",publisherId="a"*64,digest="c"*64)
        with (patch("entry_review._current",return_value=()),
              patch.object(targets,"_roots",return_value=(sandbox,)),
              patch.object(targets,"guard",side_effect=desktop_account.require_account),
              patch.object(links,"_windows_mark",return_value=False),
              patch.object(targets,"local_evidence",return_value=evidence),
              patch("windows_tools.launch") as launch,
              patch("entry_review.QThreadPool.globalInstance") as pool):
            pool.return_value.start.side_effect=lambda job:job.run()
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                user=sandbox/language
                user.mkdir()
                with patch.object(links,"folders",return_value=(user,shared)):
                    prefs.setOption("language",language)
                    prefs.selectTheme("sand" if n%2 else "smoke")
                    window.resize(840,700)
                    backend._completed("startup",dict(items=[]),"")
                    QTest.qWait(130)
                    capture(language+"-entry")
                    click("startupEditEntries")
                    assert service.active and service.info["key"]=="edge",service.info
                    click("entryApp_vscode")
                    assert service.info["reason"]==links.CONFLICT and not find("entryPreview").isEnabled()
                    capture(language+"-conflict")
                    click("entryWindows")
                    launch.assert_called_with(3)
                    click("entryApp_edge")
                    click("entryNote")
                    QTest.keyClick(window,Qt.Key_A)
                    assert service.info["note"]=="a"
                    capture(language+"-create")
                    click("entryPreview")
                    assert service.info["review"] and not list(user.iterdir()),service.info
                    capture(language+"-preview")
                    click("entryCancel")
                    assert not list(user.iterdir())
                    click("entryPreview")
                    click("entryConfirm")
                    assert service.info["saved"] and len(list(user.iterdir()))==1,service.info
                    capture(language+"-saved")
                    saved=Path(service.info["destination"])
                    click("entryFinish")
                    assert not service.active
                    row=dict(name=saved.name,path=str(saved),command=str(saved),scope="当前用户",account=session.process,
                             source="启动文件夹",approval="registered",state="已注册",disabled=False,manage=True,kind="File")
                    backend._completed("startup",dict(items=[row]),"")
                    QTest.qWait(160)
                    assert backend.startupSelected==row and find("startupChange").isEnabled()
                    capture(language+"-selected")
                    window.resize(1280,720)
                    search("create startup shortcut",prefs.ui_text("创建与编辑"))
                    assert service.info["edit"] and service.info["note"]=="a",service.info
                    click("entryNote")
                    QTest.keyClick(window,Qt.Key_A,Qt.ControlModifier)
                    QTest.keyClick(window,Qt.Key_B)
                    click("entryPreview")
                    assert service.info["review"] and service.info["note"]=="b"
                    capture(language+"-rename")
                    click("entryConfirm")
                    assert service.info["saved"] and not saved.exists(),service.info
                    assert len(list(user.iterdir()))==1
                    click("entryFinish")
            assert launch.call_count==4 and not prompts and set(requests)=={"startup"}
            rows,skipped=backend._journal.list_entries()
            assert len(rows)==8 and all(r["state"]=="完成" for r in rows) and not skipped

    def desktop_entries_flow():
        import desktop_entries as links
        from entry_targets import Candidate, Identity
        service=backend.entryReview
        backend._journal=OperationJournal(temp/"ClearSweep"/"Operations")
        prefs.setOption("fontScale",1.15)
        program=Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
        app=Identity("edge",program,"d"*64,"Microsoft Corporation","e"*64,())
        record=links.Receipt(app,"office",0,"proof",(23,))
        current=Candidate("edge",program)
        registered=False
        def listing(mode,sid):
            owned=mode==links.ALIAS and registered
            return [links.Item(current,"",("HKCU\\"+links._key(mode,"edge","office")) if owned else "",
                       ("office" if owned else "edge") if mode==links.ALIAS else "",record if owned else None),
                    links.Item(Candidate("notepad"),links.CONFLICT)]
        def preview(mode,key,note,sid,item):
            return links.Plan(mode,item,app,note,links._key(mode,key,note),0)
        def commit(plan,sid):
            nonlocal registered
            registered=not bool(plan.item.ownership)
            return links.REGISTERED if registered else links.REMOVED
        with (patch.object(links,"collect",side_effect=listing),patch.object(links,"preview",side_effect=preview),
              patch.object(links,"commit",side_effect=commit) as saves,patch.object(links,"terminal") as terminal,
              patch("entry_targets.guard",side_effect=desktop_account.require_account),
              patch("entry_review.QThreadPool.globalInstance") as pool):
            pool.return_value.start.side_effect=lambda job:job.run()
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                backend.openMaintenance(1)
                QTest.qWait(210)
                capture(language+"-desktop")
                click("desktopEntries")
                assert service.active and service.info["mode"]=="menu"
                click("entryApp_notepad")
                assert not find("entryPreview").isEnabled()
                click("entryApp_edge")
                click("entryNote")
                QTest.keyClick(window,Qt.Key_A)
                click("entryPreview")
                assert service.info["review"] and "ClearSweep · Microsoft Edge [a]"==service.info["entryName"]
                assert not find("entryAliasTab").isEnabled()
                capture(language+"-preview")
                click("entryCancel")
                click("entryAliasTab")
                assert service.info["alias"] and not service.info["review"]
                click("entryTerminal")
                terminal.assert_called_with(session.process)
                click("entryNote")
                QTest.keyClick(window,Qt.Key_A,Qt.ControlModifier)
                for key in (Qt.Key_O,Qt.Key_F,Qt.Key_F,Qt.Key_I,Qt.Key_C,Qt.Key_E):
                    QTest.keyClick(window,key)
                assert service.info["entryName"]=="cs-office",service.info
                capture(language+"-alias")
                click("entryPreview")
                click("entryConfirm")
                assert registered and service.info["saved"]
                capture(language+"-saved")
                click("entryFinish")
                window.resize(1280,720)
                search("Win+R",prefs.ui_text("运行别名"))
                assert service.info["remove"] and service.info["entryName"]=="cs-office"
                click("entryPreview")
                capture(language+"-remove")
                click("entryConfirm")
                assert service.info["saved"] and not registered
                click("entryFinish")
                assert not service.active
            assert saves.call_count==8 and terminal.call_count==4 and not prompts
            rows,skipped=backend._journal.list_entries()
            assert len(rows)==8 and not skipped and all(r["state"]=="完成" for r in rows)

    def path_review_flow():
        import path_review as paths
        import diagnostic_tools
        from dataclasses import replace
        service=backend.configuration.paths
        prefs.setOption("fontScale",1.15)
        one=r"C:\Program Files\Example\bin"
        missing=r"D:\Missing\old"
        more=r"%USERPROFILE%\Tools"
        def data(repeated=True):
            user=paths.Value(";".join([one,missing,more]+([one] if repeated else [])),2,110)
            system=paths.Value(r"C:\Windows;C:\Windows\System32",1,9)
            def probe(value,kind):
                expanded=value.replace("%USERPROFILE%",r"C:\Users\Example")
                return expanded,(paths.ABSENT if value==missing else paths.AVAILABLE),expanded.casefold()
            with patch.object(paths,"_probe",side_effect=probe):
                return paths.Snapshot(user,system,paths.analyze(user,system))
        original,after=data(),data(False)
        change=paths.Plan(original.user,after.user.raw,3,0)
        undo=paths.Plan(after.user,original.user.raw,3,0,"20261227-123456-000000-"+"f"*32)
        with (patch.object(paths,"collect",return_value=original) as read,
              patch.object(paths,"preview",return_value=change),
              patch.object(paths,"recovery",return_value=undo),
              patch.object(paths,"properties") as settings,
              patch.object(diagnostic_tools,"_save") as save,
              patch("diagnostic_tools.QThreadPool.globalInstance") as pool):
            pool.return_value.start.side_effect=lambda job:job.run()
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                backend.openMaintenance(4)
                QTest.qWait(140)
                read.return_value=original
                click("configurationTab")
                assert service.info["count"]==4 and service.info["systemCount"]==2,service.info
                capture(language+"-paths")
                click("pathSystem")
                assert service.info["system"] and not find("pathUndo").isEnabled()
                click("pathNative")
                settings.assert_called_with(session.process)
                click("pathUser")
                click("path_u2")
                capture(language+"-variable")
                click("pathProblems")
                assert len(service.info["rows"])==2
                click("path_u3")
                click("pathPreview")
                assert service.info["review"]
                capture(language+"-preview")
                click("pathCancel")
                assert save.call_count==n*2
                click("pathPreview")
                save.return_value=paths.COMPLETED,after
                click("pathConfirm")
                assert service.info["count"]==3
                click("pathUndo")
                assert service.info["selected"]["raw"]==one and service.info["selected"]["number"]==4
                assert service.info["selected"]["state"]=="将恢复" and service.info["rows"][0]["state"]=="原位保留"
                capture(language+"-restore")
                save.return_value=paths.RECOVERED,original
                click("pathConfirm")
                assert service.info["count"]==4 and save.call_count==n*2+2
                read.return_value=replace(original,partial=True,rows=tuple(replace(r,writable=False) for r in original.rows))
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(180)
                assert service.info["warning"] and not service.info["available"]
                capture(language+"-partial")
                backend.navigate(0)
                assert not service.info["ready"]
                window.resize(1280,720)
                read.return_value=original
                search("environment PATH",prefs.ui_text("环境变量"))
                click("pathSearch")
                QTest.keyClick(window,Qt.Key_X)
                assert len(service.info["rows"])==3
                capture(language+"-filter")
            assert not prompts and save.call_count==8

    def network_flow():
        import network_review as net
        service=backend.configuration.network
        prefs.setOption("fontScale",1.15)
        adapter=dict(label="Office Ethernet",kind="以太网",status="已连接",state="up",index=0,speed=1000000000,dhcp=True,
                     partial=False,addresses=["192.0.2.48","2001:db8::12"],dns=["192.0.2.1"],gateways=["192.0.2.2"])
        rows=dict(items=[adapter,dict(adapter,index=1,label="Wi-Fi",kind="Wi-Fi",state="down",status="已断开",addresses=[])],
                  partial=False)
        def resolve(sid,host,echo):
            return dict(host=host,requested=echo,lookup="ok",lookupText=net.RESOLVE["ok"],echo="timeout" if echo else "off",
                        echoText=net.ECHO["timeout" if echo else "off"],lookupMs=22,answers=["1.1.1.1"],limited=False,
                        echoMs=None,address="1.1.1.1" if echo else "")
        with (patch.object(net,"adapters",return_value=rows),patch.object(net,"lookup",side_effect=resolve) as lookup,
              patch.object(net,"clear",return_value=net.CLEARED) as flush,patch.object(net,"settings") as settings,
              patch("diagnostic_tools.QThreadPool.globalInstance") as pool,patch("bridge_client.invoke",side_effect=AssertionError())):
            pool.return_value.start.side_effect=lambda job:job.run()
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                backend.openMaintenance(4)
                QTest.qWait(125)
                search("network adapter",prefs.ui_text("网络诊断"))
                assert backend.configuration.current=="network" and not service.info["visible"]
                assert adapter["addresses"][0] not in find("netAddresses").property("value")
                capture(language+"-adapters")
                click("revealNetwork")
                assert adapter["addresses"][0] in find("netAddresses").property("value")
                click("netAdapter_1")
                assert not service.info["visible"] and service.info["index"]==1
                click("networkSettings")
                settings.assert_called_with(session.process)
                click("resolverTab")
                click("networkHost")
                for key in (Qt.Key_A,Qt.Key_Period,Qt.Key_C,Qt.Key_O,Qt.Key_M):
                    QTest.keyClick(window,key)
                assert service.info["target"]=="a.com"
                click("networkResolve")
                assert service.info["plan"]=="resolve" and lookup.call_count==n
                click("networkCancel")
                click("networkEcho")
                capture(language+"-confirm")
                click("networkConfirm")
                assert service.info["report"]["host"]=="a.com"
                capture(language+"-timeout")
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(170)
                assert not service.info["report"] and lookup.call_count==n+1
                click("clearDns")
                assert flush.call_count==n
                capture(language+"-clear")
                click("networkCancel")
                click("clearDns")
                click("networkConfirm")
                assert service.info["message"]==net.CLEARED and flush.call_count==n+1
                backend.navigate(0)
                assert not service.info["target"] and not service.info["items"]
                window.resize(1280,720)
                search("DNS domain",prefs.ui_text("名称解析"))
                assert service.info["detail"]=="lookup"
                capture(language+"-empty")
            assert not prompts and lookup.call_count==4 and flush.call_count==4

    def hosts_flow():
        import hosts_review as hr
        from hashlib import sha256
        service=backend.configuration.hosts
        prefs.setOption("fontScale",1.15)
        backend._build=dict(backend._build,channel="development")
        file=temp/"hosts-sample"
        raw=(b"127.0.0.1   docs.example\r\n"*2+b"::1 mixed.example\n127.0.0.1 mixed.example\n# Notes\n")
        def native(action,expectedAccount,request):
            assert action in hr.ACTIONS and expectedAccount==session.process
            plan=hr.pause(hr.Snapshot(raw,()),2)
            data=plan.desired if action==hr.PAUSE else raw
            assert file.read_bytes()==(raw if action==hr.PAUSE else plan.desired)
            file.write_bytes(data)
            return dict(account=expectedAccount,request=request,action=action,cancelled=False,digest=sha256(data).hexdigest())
        with (patch.object(sys,"frozen",True,create=True),patch.dict(os.environ,CLEARSWEEP_HOST=r"D:\Test\ClearSweep.exe"),
              patch("ctypes.windll.shell32.IsUserAnAdmin",return_value=False),
              patch.object(hr,"_system_file",return_value=file),
              patch("diagnostic_tools.QThreadPool.globalInstance") as pool,
              patch("bridge_client.invoke",side_effect=native) as engine):
            pool.return_value.start.side_effect=lambda job:job.run()
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                backend._journal=OperationJournal(temp/language/"ClearSweep"/"Operations")
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                file.write_bytes(raw)
                window.resize(840,700)
                backend.openMaintenance(4)
                QTest.qWait(125)
                search("hosts mapping","Hosts")
                assert service.info["issues"]==3,service.info
                click("hostsBackup")
                click("hostsConfirm")
                assert service.info["backups"]==1,service.info
                click("hostsIssues")
                capture(language+"-issues")
                click("hostsPause")
                capture(language+"-preview")
                click("hostsCancel")
                assert engine.call_count==n*2
                click("hostsPause")
                click("hostsConfirm")
                assert service.info["backups"]==2,service.info
                click("hostsBackups")
                assert service.info["undo"],service.info
                capture(language+"-compare")
                click("hostsResume")
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(170)
                assert not service.info["plan"] and engine.call_count==n*2+1
                click("hostsBackups")
                window.resize(1280,720)
                QTest.qWait(110)
                click("hostsResume")
                capture(language+"-resume")
                click("hostsConfirm")
                assert file.read_bytes()==raw and engine.call_count==n*2+2
                click("resolverTab")
                assert backend.configuration.current=="network" and not service.info["ready"]
                click("hostsTab")
                capture(language+"-desktop")
                backend.navigate(0)
                assert not service.info["rows"]
            assert not prompts

    def policy_flow():
        import privacy_policy as policy
        from test_privacy_policy import model
        service=backend.configuration.privacyPolicy
        prefs.setOption("fontScale",1.15)
        with (patch.object(policy,"collect",return_value=model()) as read,
              patch("diagnostic_tools.QThreadPool.globalInstance") as pool,
              patch.object(policy.os,"startfile") as launch,patch.object(policy,"copy_portal") as copy,
              patch("bridge_client.invoke",side_effect=AssertionError())):
            pool.return_value.start.side_effect=lambda task:task.run()
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                backend.openMaintenance(4)
                QTest.qWait(110)
                search("privacy policy",prefs.ui_text("隐私策略"))
                assert service.info["total"]==15,service.info
                click("policyWindows")
                click("policy_Windows.LetAppsAccessCamera")
                capture(language+"-windows")
                click("policyOpen")
                launch.assert_called_with("ms-settings:privacy-webcam")
                click("policyBrowsers")
                click("policyFocus")
                assert len(service.info["items"])==3
                capture(language+"-browser")
                click("policyCopy")
                copy.assert_called_with(session.process,"Edge.SearchSuggestEnabled")
                click("policyOpen")
                launch.assert_called_with(policy.BY_ID["Edge.SearchSuggestEnabled"].link)
                click("policy_Chrome.MetricsReportingEnabled")
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(140)
                assert service.info["row"]["product"]=="Chrome"
                click("policyOffice")
                capture(language+"-office")
                click("policyFocus")
                assert not service.info["focused"] and len(service.info["items"])==5
                click("policyQuery")
                QTest.keyClick(window,Qt.Key_D)
                QTest.keyClick(window,Qt.Key_O)
                QTest.keyClick(window,Qt.Key_W)
                assert service.info["row"]["name"]=="DownloadContentDisabled",service.info
                click("policyFocus")
                capture(language+"-empty")
                click("policyClear")
                assert len(service.info["items"])==1 and not service.info["warning"]
                backend.navigate(0)
                assert not service.info["row"]
                window.resize(1280,720)
                search("AllowTelemetry",prefs.ui_text("隐私策略"))
                click("policyBrowsers")
                capture(language+"-desktop")
            assert not prompts and launch.call_count==8 and copy.call_count==4

    def repair_flow():
        import repair_guides as guides
        service=backend.configuration.repairs
        prefs.setOption("fontScale",1.15)
        snapshots=[]
        def observe(sid,key):
            assert sid==session.process
            snapshots.append(key)
            complete=key!="update"
            state="正在运行" if snapshots.count(key)%2==0 else "已停止"
            rows=[("Spooler","运行状态",state),("Spooler","启动方式","按需启动")] if complete else [
                ("wuauserv","运行状态",None),("BITS","运行状态","正在运行"),("","账户可用空间 (MiB)",30689)]
            return guides.Reading(key,"14:3"+str(len(snapshots)%10)+":00",tuple(rows),complete)
        with (patch.object(guides,"check",side_effect=observe),patch.object(guides,"supported",return_value=True),
              patch("diagnostic_tools.QThreadPool.globalInstance") as pool,
              patch.object(guides,"open_tool") as launch,patch("windows_tools.launch_console") as console,
              patch("bridge_client.invoke",side_effect=AssertionError())):
            pool.return_value.start.side_effect=lambda task:task.run()
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                backend.openMaintenance(4)
                QTest.qWait(125)
                search("Spooler",prefs.ui_text("打印任务卡住"))
                assert service.info["row"]["key"]=="print" and len(snapshots)==n*3
                capture(language+"-guide")
                click("repairCheck")
                assert service.info["baseline"]
                click("repairTool")
                launch.assert_called_with(session.process,"print")
                click("repairDetail")
                console.assert_called_with("service")
                backend.navigate(0)
                QTest.qWait(110)
                backend.navigate(7)
                QTest.qWait(150)
                assert service.info["row"]["key"]=="print" and service.info["baseline"]
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(150)
                assert service.info["paired"] and service.info["count"]==1
                capture(language+"-compare")
                click("repairReset")
                assert not service.info["baseline"]
                click("repairSystem")
                click("guide_update")
                click("repairCheck")
                assert service.info["warning"] and not service.info["paired"]
                capture(language+"-incomplete")
                click("repairReset")
                click("repairNetwork")
                click("guide_names")
                assert service.info["row"]["key"]=="names" and not service.info["baseline"]
                click("repairAll")
                click("repairQuery")
                for letter in (Qt.Key_M,Qt.Key_S,Qt.Key_I):
                    QTest.keyClick(window,letter)
                assert service.info["row"]["key"]=="setup"
                click("repairClear")
                assert len(service.info["items"])==10
                window.resize(1280,720)
                capture(language+"-desktop")
            assert not prompts and len(snapshots)==12 and launch.call_count==4 and console.call_count==4

    def references_flow():
        import windows_tools
        icon = dict(kind="应用图标登记", id="icon", name="Example.exe", scope="当前用户 / 共享视图",
                    path=r"HKEY_CURRENT_USER\Software\Classes\Applications\Example.exe\DefaultIcon",
                    target=r"C:\Example Studio\Example.exe", canReview=False, canRemove=True, revision="C"*64,
                    reason="登记指向的 EXE 不存在。仅移除独立的 DefaultIcon 子项，保留上层登记")
        other = dict(icon, kind="打开方式登记", id="other", name="Reader.exe", target=r"C:\Viewer\Reader.exe",
                     path=r"HKEY_CURRENT_USER\Software\Classes\Applications\Reader.exe\shell\open\command",
                     reason="登记指向的 EXE 不存在。打开方式可能被文件关联使用，请在默认应用中核对")
        alias = dict(icon,kind="App Paths", id="alias",name="Studio.exe",target=r"C:\Studio\Studio.exe",
                     path=r"HKEY_LOCAL_MACHINE\Software\Microsoft\Windows\CurrentVersion\App Paths\Studio.exe",
                     scope="系统 / 64 位",canRemove=False,reason="登记指向的 EXE 不存在。此登记为系统范围，改动会影响所有用户")
        click("navPage1")
        click("registryReferencesTab")
        for language, theme, width in (("zh-CN","smoke",1120),("zh-TW","sand",840),("en-US","smoke",840),("ja-JP","sand",920)):
            prefs.selectTheme(theme)
            prefs.setOption("fontScale",1.15)
            prefs.setOption("language",language)
            window.resize(width,710)
            QTest.qWait(180)
            click("maintenanceScan")
            assert requests.pop()=="maintenance"
            backend._completed("maintenance",dict(items=[dict(icon),dict(other),dict(alias)]),"")
            capture(language+"-icons")
            assert backend.referenceCounts==[1,1,1] and backend.maintenanceRows==[icon]
            assert prefs.ui_text("打开方式") in find("maintenanceSummary").property("text")
            click("removeAppPath")
            assert backend._pending==("remove-reference",dict(referenceKind=icon["kind"],name=icon["name"],revision=icon["revision"]))
            assert icon["path"] in prompts[-1][1] and "DefaultIcon" in prompts[-1][1]
            capture(language+"-confirm")
            click("confirmCancel")
            click("maintenanceDiagnostics")
            capture(language+"-commands")
            assert all(not row["canRemove"] for row in backend.maintenanceRows)
            click("maintenanceDetails")
            dialog=window.findChild(QObject,"informationDialog")
            assert other["path"] in dialog.property("message")
            assert prefs.ui_text(other["reason"].split("。")[1]) in dialog.property("message")
            click("informationClose")
            with patch("qt_app.windows_tools.launch") as launch:
                click("referenceDefaults")
                launch.assert_called_once_with(windows_tools.KEYS.index("defaults"))
            backend._completed("maintenance",dict(items=[dict(icon)],warnings=["partial"]),"")
            capture(language+"-incomplete")
            assert backend.maintenanceActionCount==0 and find("maintenanceNotice").isVisible()
            assert find("maintenanceNotice").property("text")!=find("operationStatus").property("text")
        assert not requests and len(prompts)==4

    def queue_options_flow():
        queue=backend.uninstallQueue
        assert queue.open()
        rows=[dict(app=queue._snapshot(dict(fixture,id="fixture"+str(i),name=name,
                                      command=r'"C:\Example\Remove.exe" /review'+str(i))),
                   state=WAITING,message="等待确认后启动原卸载器。")
              for i,name in enumerate(("Example Studio","Reader 程序","Toolkit – Workspace"))]
        assert queue._save(rows)
        initial=queue._path.read_bytes()
        findings=[dict(id=row["app"]["id"],revision="123",state=state,declaration=hint)
                  for row,(state,hint) in zip(rows,[("found","declared"),("changed","unknown"),("msi","none")])]
        callback=backend._submit
        def enqueue(action,**payload):
            requests.append(action)
            return True
        backend._submit=enqueue
        backend.openUninstallQueue()
        for language,theme,width in (("zh-CN","smoke",1120),("zh-TW","sand",840),("en-US","smoke",840),("ja-JP","sand",900)):
            prefs.selectTheme(theme)
            prefs.setOption("fontScale",1.15)
            prefs.setOption("language",language)
            window.resize(width,700)
            QTest.qWait(160)
            click("queueOptions")
            click("queueCheck")
            assert requests.pop()=="queue-assess"
            queue.checked(dict(items=findings,incomplete=False),"")
            click("queueOption_single")
            click("queueOption_review")
            click("queueLocate")
            assert find("uninstallQueuePage").property("attentionIndex")==1
            capture(language+"-preview")
            assert queue.options["checked"]==3 and queue.options["attention"]==1
            assert queue.options["single"] and queue.options["review"]
            assert prefs.ui_text("同一程序另有静默参数") in find("queueCheckRow-fixture0").property("text")
            click("uninstallQueueRun")
            assert backend._pending[0]=="start-uninstall-queue" and len(backend._pending[1]["items"])==1
            assert "/review0" in prompts[-1][1] and "/review1" not in prompts[-1][1]
            assert find("confirmAccept").property("displayLabel")==prefs.ui_text("运行下一项")
            assert prefs.ui_text("本次只运行第一项，其他软件继续排队。") in prompts[-1][1]
            capture(language+"-confirm")
            click("confirmCancel")
            click("queueOption_single")
            click("queueOption_review")
            click("queueCheck")
            assert requests.pop()=="queue-assess"
            queue.checked(dict(items=[],incomplete=True),"")
            capture(language+"-incomplete")
            assert not queue.options["checked"]
            click("queueOptions")
            queue.invalidate_checks()
            capture(language+"-closed")
            assert not queue.options["single"] and not queue.options["review"]
        backend._submit=callback
        assert not requests and queue._path.read_bytes()==initial and not queue.running

    def consent_flow():
        # Opening Settings may refresh the Explorer rows. It must not test UAC.
        from test_explorer import fixture as registration
        import explorer_integration as menu
        exe=r"D:\App\ClearSweep.exe"
        backend._build=dict(backend._build,channel="development")
        with patch.object(sys,"frozen",True,create=True),patch.dict(os.environ,CLEARSWEEP_HOST=exe), \
                patch("qt_app.QThreadPool.globalInstance") as pool:
            backend._submit=Backend._submit.__get__(backend)
            def finish(state, error=""):
                job=pool.return_value.start.call_args[0][0]
                assert job.action in desktop_account.CHECKS and backend.busy
                job.signals.done.emit(job.action,dict(request=job.payload["request"],action=job.action,state=state),error)
                QTest.qWait(190)
                assert not backend.busy and backend.accountCheck["state"]==state
                assert find("accountCheckMessage").property("text")==prefs.ui_text(desktop_account.CHECK_MESSAGES[state])
            for language,width in (("zh-CN",1280),("zh-TW",1120),("en-US",840),("ja-JP",840)):
                backend.navigate(0)
                window.setProperty("settingsSection","general")
                window.resize(width,720)
                prefs.setOption("language",language)
                prefs.setOption("fontScale",1.15 if width==840 else 1)
                QTest.qWait(150)
                search("UAC",prefs.ui_text("账户与权限"))
                assert backend.page==3 and window.property("settingsSection")=="integration"
                task=pool.return_value.start.call_args[0][0]
                assert task.action==menu.READ
                task.signals.done.emit(task.action,registration(session.process,("off",)*3,language,exe),"")
                QTest.qWait(180)
                assert not find("testConsent").isEnabled()
                click("checkAccount")
                assert not find("checkAccount").isEnabled()
                finish("hosted")
                assert find("testConsent").isEnabled()
                capture(language+"-ready")
                count=pool.return_value.start.call_count
                click("testConsent")
                assert backend._pending[0]==desktop_account.CONSENT and pool.return_value.start.call_count==count
                assert find("confirmationTitle").property("text")==prefs.ui_text("测试管理员授权")
                capture(language+"-confirm")
                click("confirmCancel")
                assert not backend._pending and pool.return_value.start.call_count==count
                assert backend.accountCheck["state"]=="cancelled" and not find("testConsent").isEnabled()
                for state in ("approved","failed"):
                    click("checkAccount")
                    finish("hosted")
                    click("testConsent")
                    click("confirmAccept")
                    assert backend.busy and not find("testConsent").isEnabled()
                    finish(state, "sensitive" if state=="failed" else "")
                    assert not find("testConsent").isEnabled()
                    capture(language+"-"+state)
                backend.navigate(0)
                assert not backend.accountCheck["message"]

    def index_flow():
        import search_index as ix
        from test_search_index import report
        backend._build=dict(backend._build,channel="development")
        prefs.setOption("fontScale",1.15)
        with patch.object(sys,"frozen",True,create=True),patch.dict(os.environ,CLEARSWEEP_HOST=r"D:\Test\ClearSweep.exe"),\
             patch("ctypes.windll.shell32.IsUserAnAdmin",return_value=False),patch("qt_app.QThreadPool.globalInstance") as pool,\
             patch("windows_tools.subprocess.Popen") as launch:
            del backend._submit
            counter=0
            def answer(action,state):
                nonlocal counter
                counter+=1
                assert pool.return_value.start.call_count==counter,(counter,pool.return_value.start.call_args_list)
                job=pool.return_value.start.call_args.args[0]
                assert job.action==action,job.action
                data=report(session.process,action,job.payload["request"],state)
                job.signals.done.emit(action,data,"")
                QTest.qWait(160)
                assert find("indexMessage").property("text")==prefs.ui_text(backend.indexReview["message"])
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                prefs.setOption("language",language)
                prefs.selectTheme("sand" if n%2 else "smoke")
                window.resize(840,700)
                search("Windows.db",prefs.ui_text("搜索索引"))
                answer(ix.READ,"denied")
                assert find("indexValue0_2").property("text")=="—"
                assert prefs.ui_text("已停止") in find("indexService").property("text")
                assert find("indexAuthorize").isEnabled()
                capture(language+"-denied")
                click("indexAuthorize")
                assert backend._pending[0]==ix.INSPECT and "Windows.db" in prompts[-1][1]
                click("confirmCancel")
                assert not backend._pending and not backend._index_approval
                click("indexAuthorize")
                click("confirmAccept")
                answer(ix.INSPECT,"ready")
                assert find("indexValue0_2").property("text")=="64.0 KiB"
                assert find("indexValue0_1").property("text")=="8.0 MiB"
                assert find("indexValue1_2").property("text")==prefs.ui_text("未找到")
                assert "Windows" in find("indexPath").property("text")
                capture(language+"-index-narrow")
                window.resize(1280,720)
                capture(language+"-index")
                assert find("indexScroll").property("contentHeight")<=find("indexScroll").height()+1
                click("indexOptions")
                assert launch.call_count==n+1
                assert launch.call_args.args[0][1:]==["/name","Microsoft.IndexingOptions"]
                QTest.keyClick(window,Qt.Key_F5)
                answer(ix.READ,"excluded")
                assert not backend.indexReview["canInspect"]
                click("leaveIndex")
                assert not backend.indexReview["active"]
                find("toolQuery").setProperty("text","Windows.edb")
                QTest.qWait(120)
                click("systemToolOpen2")
                answer(ix.READ,"missing")
                click("leaveIndex")
                assert find("toolQuery").property("text")=="Windows.edb"
                click("navPage0")
                assert not requests

    def system_protection_flow():
        import system_protection as sr
        from test_system_protection import report,point
        backend._build=dict(backend._build,channel="development")
        window.resize(840,700)
        with patch.object(sys,"frozen",True,create=True),patch.dict(os.environ,CLEARSWEEP_HOST=r"D:\Test\ClearSweep.exe"),\
             patch("ctypes.windll.shell32.IsUserAnAdmin",return_value=False),patch("qt_app.QThreadPool.globalInstance") as pool,\
             patch("windows_tools.os.startfile") as launch:
            del backend._submit
            counter=0
            def answer(action,state,rows=None):
                nonlocal counter
                counter+=1
                assert pool.return_value.start.call_count==counter,(counter,pool.return_value.start.call_args_list)
                job=pool.return_value.start.call_args.args[0]
                assert job.action==action,job.action
                key=job.payload["request"]
                if state=="created":
                    rows=[point(100,sr.label(key))]+rows
                value=report(session.process,action,key,state,rows)
                value["message"]=sr.status(value)
                job.signals.done.emit(action,value,"")
                QTest.qWait(180)
                assert find("restorePointStatus").property("text")==prefs.ui_text(sr.status(value))
            for n,language in enumerate(("zh-CN","zh-TW","en-US","ja-JP")):
                backend.navigate(0)
                prefs.setOption("language",language)
                prefs.setOption("fontScale",1.15)
                prefs.selectTheme("smoke" if n%2==0 else "sand")
                window.resize(840,700)
                QTest.qWait(150)
                search("system protection",prefs.ui_text("还原点"))
                QTest.qWait(140)
                assert backend.page==5 and backend.busy
                assert not find("createRestorePoint").isEnabled()
                answer(sr.READ,"denied")
                capture(language+"-needs-approval")
                click("readProtectedPoints")
                assert backend._pending[0]==sr.INSPECT
                click("confirmCancel")
                assert not backend._pending
                click("readProtectedPoints")
                click("confirmAccept")
                rows=[point(40,"Scope Demo · "+"重要な情報"*24),point(38,"Example"),point(36,"")]
                answer(sr.INSPECT,"ready",rows)
                assert find("restorePointList").property("count")==3
                assert find("restorePointTitle0").property("truncated")
                capture(language+"-list")
                click("createRestorePoint")
                assert sr.label(backend._pending[1]["request"]) in prompts[-1][1]
                capture(language+"-approval")
                click("confirmCancel")
                click("createRestorePoint")
                click("confirmAccept")
                answer(sr.CREATE,"unchanged",rows)
                assert not find("createRestorePoint").isEnabled()
                capture(language+"-unchanged")
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(90)
                answer(sr.READ,"ready",rows)
                window.resize(1150,720)
                click("createRestorePoint")
                click("confirmAccept")
                answer(sr.CREATE,"created",rows)
                assert find("restorePointTitle0").property("text").startswith("ClearSweep ")
                capture(language+"-confirmed")
                click("openWindowsProtection")
                assert launch.call_count==n+1
                click("backupFilesAction")
                assert not backend.systemProtection["active"]
                window.resize(840,700)
                capture(language+"-entry")
                click("systemProtectionAction")
                answer(sr.READ,"policy")
                assert not find("createRestorePoint").isEnabled()
                click("refreshProtection")
                answer(sr.READ,"ready")
                assert backend.systemProtection["total"]==0
                click("operationHistoryTab")
                assert not backend.systemProtection["active"]
                assert not requests

    def explorer_flow():
        from test_explorer import fixture as registration
        import explorer_integration as menu
        exe=r"D:\Apps & Tools\ClearSweep.exe"
        backend._build=dict(backend._build,channel="development")
        with patch.object(sys,"frozen",True,create=True),patch.dict(os.environ,CLEARSWEEP_HOST=exe):
            for language in ("zh-CN","zh-TW","en-US","ja-JP"):
                backend.navigate(0)
                window.setProperty("settingsSection","general")
                prefs.setOption("language",language)
                prefs.setOption("fontScale",1.15)
                window.resize(1120,700)
                QTest.qWait(180)
                search("explorer locate",prefs.ui_text("资源管理器右键入口"))
                assert backend.page==3 and window.property("settingsSection")=="integration"
                assert requests==[menu.READ],requests
                requests.clear()
                def show(states,action=menu.READ):
                    backend._completed(action,registration(session.process,states,language,exe),"")
                    QTest.qWait(110)
                show(("off",)*3)
                assert find("explorerCommand").property("text")==menu._command(exe)
                assert find("currentPrivilegeLevel").property("text")==prefs.ui_text("普通权限")
                assert find("explorerState_exe").property("text")==prefs.ui_text("未启用")
                capture(language+"-off")
                click("changeExplorerMenu")
                assert menu._command(exe) in prompts[-1][1] and menu._key("lnk") in prompts[-1][1]
                assert backend.accountLabel not in prompts[-1][1]
                assert backend.accountLabel in find("confirmationAccount").property("text")
                capture(language+"-approval")
                click("confirmCancel")
                assert backend._pending is None and not requests
                click("changeExplorerMenu")
                click("confirmAccept")
                assert requests==[menu.ENABLE],requests
                requests.clear()
                show(("active",)*3,menu.ENABLE)
                assert find("explorerState_lnk").property("text")==prefs.ui_text("已启用")
                capture(language+"-active")
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(130)
                assert requests==[menu.READ],requests
                requests.clear()
                window.resize(840,700)
                show(("moved","active","conflict"))
                assert find("explorerMenuIssue").property("text")
                capture(language+"-conflict")
                click("changeExplorerMenu")
                assert menu._key("exe") in prompts[-1][1] and menu._key("directory") not in prompts[-1][1]
                click("confirmAccept")
                assert requests==[menu.DISABLE]
                requests.clear()
                show(("off","off","conflict"),menu.DISABLE)
                assert not backend.explorerMenu["action"]
                assert find("explorerState_directory").property("text")==prefs.ui_text("登记冲突")
                click("refreshExplorerMenu")
                assert requests==[menu.READ]
                requests.clear()
                show(("off",)*3)
                backend.prime_location(r"D:\Apps & Tools\sample.lnk")
                backend._completed("inventory",dict(apps=[dict(fixture,icon="")],warnings=[]),"")
                QTest.qWait(130)
                assert requests==["rescue"] and backend.page==6
                requests.clear()
                assert find("rescuePathField").property("text")==r"D:\Apps & Tools\sample.lnk"
                assert not backend.rescueSelected and backend._pending is None
                from test_privileges import registration as system_entry
                target=system_entry()
                backend._begin_residual_review(target)
                assert requests==["cleanup"],requests
                requests.clear()
                row=dict(kind="注册表",path=target["source"],selected=False,canClean=True,
                         evidence="已验证登记的安装目录和原卸载程序均已缺失",risk="需要单独确认并先备份 .reg")
                backend._completed("cleanup",dict(items=[row]),"")
                QTest.qWait(140)
                click("residualGroup注册表")
                for action in ("confirmCancel","confirmAccept"):
                    click("removeCleanupRegistryAction")
                    message=prompts[-1][1]
                    assert target["source"] in message and target["view"] in message
                    assert prefs.ui_text("仅为这一条系统登记请求管理员权限。请使用当前桌面账户，在 Windows 授权后再次核对目标。") in message
                    if action=="confirmCancel":
                        capture(language+"-system-approval")
                    click(action)
                    assert backend._pending is None
                    assert requests==([] if action=="confirmCancel" else ["remove-registry"])
                    requests.clear()
                backend._set_cleanup_target({})

    def channel_flow():
        dev = mode == "--build"
        backend._startup_timings = dict(hostStarted=15.0,pythonStarted=17.25,firstFrame=20.0,inventoryReady=20.75)
        backend._updates._status = "没有更高版本的正式发行包" if dev else "已是最新版本"
        backend._updates.changed.emit()
        click("appVersionLabel")
        assert backend.page == 3 and window.property("settingsSection") == "about"
        assert ("DEV" in [item.property("text").split()[-1] for item in visual_items(window.contentItem())
               if item.objectName()=="developmentMark" and item.isVisible()]) == dev
        for language in ("zh-CN", "zh-TW", "en-US", "ja-JP"):
            prefs.setOption("language", language)
            window.resize(1120, 700)
            prefs.setOption("fontScale", 1.15)
            QTest.qWait(180)
            title = find("currentBuild").property("title")
            revision = "fb6630a88e" + ("+" if dev else "")
            assert title == window.title() and revision in title and VERSION in title, (title, window.title())
            assert prefs.ui_text("开发版" if dev else "正式构建") in title
            label, update = find("appVersionLabel"), find("updateAction")
            assert label.mapToScene(QPointF(label.width(), 0)).x() <= update.mapToScene(QPointF(0, 0)).x()
            click("startupDiagnosticsAction")
            dialog = window.findChild(QObject, "informationDialog")
            assert title in dialog.property("message") and dialog.property("visible")
            assert prefs.ui_text("运行环境就绪") in dialog.property("message")
            assert all(value in dialog.property("message") for value in ("2.25","5.00","5.75"))
            capture(language + "-channel-diagnostics")
            click("informationClose")
            base = dict(digest="1"*64,expected="",version="",filename="ClearSweep.exe",windows="absent",
                        path=r"C:\Downloads\ClearSweep.exe",checkedAt="2026-12-27 09:30:10",
                        publisher="",publisherId="",signerId="",signature="unchecked",checksum="development",
                        status=DEVELOPMENT_FILE,message=DEVELOPMENT_FILE)
            backend._completed("verify-download",base,"")
            QTest.qWait(120)
            assert find("hashDetail").property("text")==prefs.ui_text(DEVELOPMENT_FILE)
            assert find("releaseState").property("text")==prefs.ui_text("未核验")
            click("closeVerification")
            assert find("officialVerification").property("detail") == prefs.ui_text(DEVELOPMENT_FILE)
            capture(language + "-channel")
            public = dict(base,version=VERSION,checksum="match",signature="absent",expected=base["digest"],
                          status="哈希一致，部分签名未核实。",message=f"SHA-256 与官方 v{VERSION} 发布文件一致。")
            backend._completed("verify-download",public,"")
            QTest.qWait(100)
            expected = prefs.ui_text("SHA-256 与官方 v{version} 发布文件一致。").format(version=VERSION)
            assert find("hashDetail").property("text")==expected
            assert find("releaseState").property("text")==prefs.ui_text("未提供")
            assert find("windowsState").property("text")==prefs.ui_text("未检出")
            capture(language+"-hash-only")
            with patch("qt_app.QGuiApplication.clipboard") as clipboard:
                click("copyCheckedDigest")
                clipboard.return_value.setText.assert_called_once_with(base["digest"])
            click("closeVerification")
            assert find("officialVerification").property("detail")==prefs.ui_text(public["status"])
            click("reviewVerification")
            assert find("hashDetail").property("text")==expected
            assert base["path"] in find("checkedFilename").property("text")
            assert find("checkedTime").property("text").endswith(base["checkedAt"])
            click("closeVerification")
            window.resize(840,700)
            QTest.qWait(100)
            mismatch=dict(public,checksum="mismatch",expected="2"*64,signature="invalid",windows="trusted",
                          publisher="Example Publisher",publisherId="a"*64,
                          message=f"该文件与官方 v{VERSION} 的 SHA-256 不一致。自行构建的文件可能不同。请从官方发布页重新下载后校验。")
            backend._completed("verify-download",dict(mismatch,status=mismatch["message"]),"")
            QTest.qWait(100)
            assert find("hashState").property("text")==prefs.ui_text("不一致")
            assert find("windowsDetail").property("text")=="Example Publisher"
            assert find("releaseState").property("text")==prefs.ui_text("签名无效")
            capture(language+"-mismatch")
            click("verifyAnother")
            assert backend.picker.active
            backend.picker.cancel()
            QTest.qWait(110)
        assert not requests

    def storage_flow():
        import re
        # No disk, clipboard or bin writes. Only the review/confirmation UI runs.
        click("navPage4")
        prefs.setOption("fontScale", 1.15)
        raw = "设置 %1 {size}"
        path = "C:\\Example\\" + raw
        keep = path + " (2)"
        sample = dict(app=raw, path=path, size="12.0 KiB", bytes=12288, measured=True, modified="2026-12-25",
                      version="3.1", stamp="A", source="", risk="", canClean=True, canBrowse=True, selected=False)
        rows = {
            1: dict(rule="social", app="微信 · " + raw, type="Cache", risk="cache", source="手选位置",
                    reason="可重建的缓存"),
            2: dict(rule="temp", app="用户临时文件", type=raw, reason="七天未修改的临时文件"),
            3: dict(app="ComfyUI · loras", type=raw, reason="本地模型文件，回收后需要重新获取"),
            5: dict(type="EXE 安装包", reason="安装包可能用于重新安装、修复或回退"),
            6: dict(type="快捷方式", reason="固定本机磁盘上的目标路径已缺失", target=keep),
            7: dict(type="独立文件", reason="SHA-256 内容一致", group="hash",
                    groupTitle="重复组 1 · 2 份独立文件 · 2 个路径"),
            8: dict(type="文档与数据", reason="请核对这份下载文件是否仍需保留", target="带 Windows 互联网下载标记",
                    group="files", groupTitle="文档与数据 · 1 项 · 12.0 KiB"),
        }
        routes = [(1, "cacheTab"), (2, "tempCacheTab"), (5, "installerReviewTab"), (8, "downloadReviewTab"),
                  (4, "desktopCleanupTab"), (6, "fileOrganizerTab"), (7, "duplicateFilesTab"), (3, "modelStorageTab")]
        unlocalized = []

        def check(name, screenshot=False):
            QTest.qWait(55)
            if screenshot:
                capture(name)
            for item in visual_items(window.contentItem()):
                if not item.isVisible():
                    continue
                if item.objectName() == "actionLabelGroup":
                    button = item.parentItem().parentItem()
                    for target in (button, item):
                        pt = target.mapToScene(QPointF())
                        assert pt.x() >= -1 and pt.x()+target.width() <= window.width()+1, (name, button.objectName(), pt)
                        assert pt.y() >= -1 and pt.y()+target.height() <= window.height()+1, (name, button.objectName(), pt)
                    start = item.mapToItem(button, QPointF()).x()
                    assert start >= -1 and start+item.width() <= button.width()+1, (name, button.property("displayLabel"))
                if not item.metaObject().className().startswith(("QQuickText", "Label", "SmallText", "TitleText")):
                    continue
                text = item.property("text")
                if language == "en-US" and isinstance(text, str) and re.search(r"[\u4e00-\u9fff]", text.replace(raw, "")):
                    unlocalized.append((name, text))

        def cancel(name, action, expected):
            assert backend._pending and backend._pending[0] == action, (name, prompts[-1:])
            assert find("confirmationTitle").property("text") == prompts[-1][0]
            assert find("confirmationBody").property("text") == prompts[-1][1]
            assert all(part in prompts[-1][1] for part in expected), prompts[-1]
            check(name, name.endswith(("-7-confirm", "-4-bin")))
            click("confirmCancel")
            assert not backend._pending

        for language in ("en-US", "ja-JP", "zh-CN", "zh-TW"):
            prefs.setOption("language", language)
            tr = prefs.ui_text
            for width, height in ((1120, 700), (1280, 720)):
                window.resize(width, height)
                backend.setSpaceSection(0)
                QTest.qWait(90)
                for section, tab in routes:
                    click(tab)
                    assert backend.spaceSection == section and find(tab).property("selected")
                    name = f"{language}-{width}-{section}"
                    check(name + "-empty")
                    if section == 4:
                        assert requests.pop() == "recycle-bin-summary"
                        bin_row = dict(root="X:\\", count=1234, bytes=12288, readable=True, volume="TEST", detail="")
                        backend._completed("recycle-bin-summary", dict(account=session.process, items=[bin_row,
                            dict(bin_row, root="Y:\\", readable=False, detail="Windows 无法读取（0x80070005）")]), "")
                        check(name, True)
                        assert "1,234" in find("desktopCleanupStatus").property("text")
                        click("desktopCleanupEmptyBin")
                        cancel(name+"-bin", "recycle-bin-empty", ("X:", "1,234", "12.0 KiB"))
                        click("desktopCleanupClearClipboard")
                        assert requests.pop() == "clipboard-inspect"
                        backend._completed("clipboard-inspect", dict(account=session.process, sequence=12, hasContent=True), "")
                        QTest.qWait(120)
                        cancel(name+"-clipboard", "clipboard-clear", ("Win+V",))
                        assert find("desktopClipboardStatus").property("text") == tr("已取消清除剪贴板。")
                        continue
                    if section in (1, 2):
                        click("cacheRuleButton")
                        check(name+"-rules", width == 1120)
                        QTest.keyClick(window, Qt.Key_Escape)
                        QTest.qWait(125)
                        assert find("cacheRuleButton").hasActiveFocus()
                    row = dict(sample, **rows[section])
                    items = [row]
                    if section == 7:
                        items.append(dict(row, path=keep, stamp="B"))
                    note = "已达检查上限，显示已核对的部分结果。 有 7 个项目未能核验。" if section == 8 else ""
                    backend._completed("cache-scan", dict(items=items, note=note,ruleSet=cache_scope()), "")
                    check(name, width == 1120 or section == 8)
                    assert raw in find("cacheEntryName_0").property("text")
                    assert tr(row["reason"]) in find("cacheEntryReason_0").property("text")
                    if section == 7:
                        assert tr("重复组 {group} · {copies} 份独立文件 · {paths} 个路径").format(
                            group=1, copies=2, paths=2) == find("duplicateGroupTitle").property("text")
                    if section == 8:
                        assert tr("有 {count} 个项目未能核验。").format(count=7) in find("cacheScopeSummary").property("text")
                    click("cacheEntrySelect")
                    assert backend.cacheCount == 1 and "12.0 KiB" in find("cacheSelectedSummary").property("text")
                    click("cacheRecycleAction")
                    action = {5:"installer-recycle", 6:"organize-recycle", 7:"duplicate-recycle",
                              8:"download-recycle"}.get(section, "cache-recycle")
                    if action == "cache-recycle":
                        assert cache_scope()["version"] in find("cacheAppliedVersion").property("text")
                        assert cache_scope()["version"] in prompts[-1][1]
                        assert backend._pending[1]["rules"] == backend.cacheRuleSelection
                    cancel(name+"-confirm", action, (path, keep, tr("用于复核的保留副本")) if section == 7 else (path,))
                    assert backend.cacheCount == 1 and not requests, (name, requests)
        assert not unlocalized, unlocalized[:12]

    def models_flow():
        search("LoRA", prefs.ui_text("AI 模型"))
        assert backend.page==4 and backend.spaceSection==3
        prefs.setOption("fontScale", 1.15)
        title = "示例 <b> · 设置 %1.safetensors"
        path = r"C:\Demo\ComfyUI\models\loras" + "\\" + title + ".index.json"
        sizes = [i * 1024**2 for i in range(1, 50)]
        info = dict(provider="comfy", kind="lora", family=title, incomplete=True,
                    expected=49, shards=48, missing=1, snapshots=0, files=49, sharedFiles=1,
                    bytes=sum(sizes), counted=sum(sizes[1:]), sharedBytes=sizes[0],
                    members=[dict(name=f"示例-{i+1:05}-of-00049.safetensors", bytes=size,
                                  references=2 if i==0 else 1, shared=i==0) for i, size in enumerate(sizes[:48])])
        sample = dict(app="ComfyUI", rule="models", path=path, type=title, modelInfo=info,
                      measured=True, bytes=info["bytes"], size="", canClean=False, canBrowse=True,
                      selected=False, source="", risk="", stamp="", reason="模型引用未核实，保留文件")
        for n, language in enumerate(("zh-CN", "zh-TW", "en-US", "ja-JP")):
            prefs.setOption("language", language)
            for width in (1120, 1280):
                window.resize(width, 700 if width==1120 else 720)
                backend._completed("cache-scan", dict(items=[dict(sample)], coverage=[],
                    ruleSet=dict(cache_scope(),version="2026.12.27.2")), "")
                QTest.qWait(145)
                data = backend.modelFamily(0, path)
                assert data["category"] == "LoRA" and not backend.modelFamily(0, path+".old")
                assert data["addedSize"] in find("cacheScopeSummary").property("text")
                assert title in find("cacheEntryName_0").property("text")
                if n == 0:
                    capture(f"{language}-{width}-models")
                click("modelDetails_0")
                QTest.qWait(190)
                assert find("modelFamilyName").property("text") == title
                assert "48/49" in find("modelSummary").property("text")
                shown = prefs.ui_text("显示 %1 / %2").replace("%1", "48").replace("%2", "49")
                assert shown == find("modelMemberCount").property("text")
                assert "≥ 2" in find("modelReferences0").property("text")
                for k, field in enumerate(("size", "shareSize", "addedSize")):
                    assert find("modelMetric"+str(k)).property("text") == data[field]
                assert prefs.ui_text(sample["reason"]) in find("modelProtection").property("text")
                assert find("modelMemberList").height() > 84
                QTest.keyClick(window, Qt.Key_F, Qt.ControlModifier)
                QTest.keyClick(window, Qt.Key_F5)
                assert backend.page==4 and backend.spaceSection==3 and not requests
                capture(f"{language}-{width}-family")
                if width == 1120:
                    click("closeModelFamily")
                elif n==0:
                    backend.cachesChanged.emit()
                else:
                    QTest.keyClick(window, Qt.Key_Escape)
                QTest.qWait(215)
                assert not any(i.isVisible() and i.objectName()=="modelFamilyName" for i in visual_items(window.contentItem()))
        assert not requests and backend.cacheCount==0

    def coverage_flow():
        click("navPage4")
        click("cacheTab")
        root = str(temp / "Browser")
        row = dict(app="Edge · Default", rule="browser", path=root + r"\Default\Cache",
                   type="Cache", measured=True, bytes=0, size="0.0 KB", canClean=True, canBrowse=True,
                   selected=False, source="", risk="", reason="可重建的缓存")
        gap = dict(rule="browser", app="Edge", path=root, limit=32, canBrowse=True, reason="浏览器配置档上限")
        for language in ("zh-CN", "zh-TW", "en-US", "ja-JP"):
            prefs.setOption("language", language)
            window.resize(1120, 700)
            prefs.setOption("fontScale", 1.15)
            backend._completed("cache-scan", dict(items=[dict(row), dict(row, measured=False, rule="social",
                app="QQ", reason="账户目录未核对完整，未统计根目录其他内容")], coverage=[gap],ruleSet=cache_scope()), "")
            QTest.qWait(150)
            assert prefs.ui_text("部分结果") in find("cacheScopeSummary").property("text")
            assert find("cacheSize_0").property("text") == "0.0 B"
            assert find("cacheSize_1").property("text") == prefs.ui_text("未统计")
            click("cacheRuleButton")
            assert prefs.ui_text("部分结果") in find("cacheRuleStats_browser").property("text")
            assert cache_scope()["version"] in find("cacheRulesVersion").property("text")
            capture(language+"-rules-version")
            QTest.keyClick(window, Qt.Key_Escape)
            QTest.qWait(120)
            click("cacheScopeButton")
            assert prefs.ui_text(gap["reason"]) in find("cacheScopeReason_0").property("text")
            capture(language + "-coverage")
            click("closeCacheScope")
        backend.setSpaceSection(3)
        backend._completed("cache-scan", dict(items=[], coverage=[dict(gap, rule="models", limit=1500,
                           reason="匹配文件上限")],ruleSet=cache_scope()), "")
        QTest.qWait(150)
        click("cacheScopeButton")
        assert "1500" in find("cacheScopeReason_0").property("text")
        capture("models-limit")
        with patch.object(backend.space, "scan") as scan:
            click("cacheInspectScope_0")
            assert backend.spaceSection == 0, (backend.spaceSection, backend.cacheCoverage, warnings)
            scan.assert_called_once_with(root)
        assert backend.spaceSection == 0 and not backend.cacheCoverage and not requests

    def preferences_flow():
        prefs.save()
        other = Appearance(prefs.path)
        peer = Backend()
        peer.ui_text = other.ui_text
        peer._submit = backend._submit
        second_engine = QQmlApplicationEngine()
        second_engine.rootContext().setContextProperty("backend", peer)
        second_engine.rootContext().setContextProperty("appearance", other)
        second_engine.warnings.connect(lambda items: warnings.extend(item.toString() for item in items))
        second_engine.load(QUrl.fromLocalFile(str(root / "Main.qml")))
        second = second_engine.rootObjects()[0]

        def other_click(name):
            item = next(i for i in visual_items(second.contentItem()) if i.isVisible() and i.objectName() == name)
            position = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
            QTest.mouseClick(second, Qt.LeftButton, Qt.NoModifier, position)
            QTest.qWait(130)

        try:
            QTest.qWait(150)
            click("navPage3")
            other_click("navPage3")
            other_click("settingsCategory-appearance")
            other_click("theme-ice")
            QTest.qWait(350)
            assert Appearance(prefs.path).themeId == "ice"
            click("compactRowsSwitch")
            QTest.qWait(350)
            restored = Appearance(prefs.path)
            assert restored.themeId == "ice" and restored.compactRows
            assert prefs.themeId == "smoke" and not other.compactRows
            for language, width, section in (("zh-CN", 1280, "general"), ("zh-TW", 1120, "appearance"),
                                             ("en-US", 840, "general"), ("ja-JP", 840, "appearance")):
                window.resize(width, 720)
                click("settingsCategory-" + section)
                prefs.setOption("language", language)
                prefs.setOption("fontScale", 1.15 if width == 840 else 1)
                prefs.setOption("glowEnabled", not prefs.glowEnabled)
                with patch("appearance.write_atomic", side_effect=OSError("Disk full")):
                    prefs.save()
                QTest.qWait(120)
                assert prefs.saveFailed and prefs.saveErrorDetail == "Disk full"
                status = find("appearanceSaveStatus")
                assert status.property("text") == prefs.ui_text(prefs.saveMessage)
                assert not status.property("truncated"), (language, status.width(), status.property("text"))
                assert find("retryAppearanceSave").property("displayLabel") == prefs.ui_text("重试保存")
                capture(language + "-preferences")
                other.setOption("pressLightSpeed", 1.25 if other.pressLightSpeed == 1 else 1)
                other.save()
                click("retryAppearanceSave")
                assert not prefs.saveFailed and not prefs._dirty
                assert find("appearanceSaveStatus").property("text") == prefs.ui_text("设置已保存")
                restored = Appearance(prefs.path)
                assert restored.compactRows and restored.language == language and restored.themeId == "ice"
                assert restored.glowEnabled == prefs.glowEnabled and restored.pressLightSpeed == other.pressLightSpeed
            other.remember_window(second)
            other.save()
            assert Appearance(prefs.path).language == "ja-JP"
            assert not requests
        finally:
            second.close()
            second_engine.deleteLater()
            QTest.qWait(100)

    def usage_flow():
        import json
        stats = backend.usage
        other = dict(fixture,id="other",name="Editor",location=r"C:\Tools\Editor",source="Other")
        backend._all = [fixture,other]
        backend._usage_inventory()
        backend._filter()
        assert not stats.path.exists() and not stats.stats["running"]
        with patch("usage_observation.foreground_executable",return_value="") as sample:
            for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),
                                         ("en-US","smoke",1120),("ja-JP","sand",1120)):
                prefs.setOption("language",language)
                prefs.setOption("fontScale",1 if language=="zh-CN" else 1.15)
                prefs.selectTheme(theme)
                window.resize(width,700)
                backend.setCategory(0)
                QTest.qWait(100)
                click("appCategory")
                click("categoryTab"+str(backend.usageCategory))
                assert backend.category==backend.usageCategory and not backend.visibleCount
                click("usageAction")
                click("usageToggle")
                click("usageClose")
                assert not stats.path.exists()
                click("usageToggle")
                capture(language+"-enable")
                click("usageToggle")
                assert stats.stats["running"]
                click("usageClose")
                data = json.loads(stats.path.read_bytes())
                ids = stats._owners.keys
                for day in range(8):
                    data["days"][(date.today()-timedelta(days=day)).isoformat()] = {ids["other"]:10}
                data["days"][min(data["days"])][ids["fixture"]] = 2
                stats.path.write_text(json.dumps(data),encoding="utf8")
                stats.reload()
                QTest.qWait(120)
                assert backend.visibleCount==1 and backend.selected["id"]=="fixture"
                assert "2" in find("appUsageEvidence").property("text")
                capture(language+"-low")
                click("appExport")
                click("inventoryCommandAction")
                assert "--category apps" in find("cliExample").property("text")
                click("closeCli")
                backend.setCategory(0)
                click("usageIndicator")
                capture(language+"-stats")
                click("usageToggle")
                assert not stats.stats["running"] and stats.stats["total"]==82
                click("usageClose")
                search("usagehistory",prefs.ui_text("低频使用"))
                assert backend.category==backend.usageCategory and not backend.visibleCount
                click("usageClear")
                click("usageClose")
                assert stats.path.is_file()
                click("usageClear")
                click("usageToggle")
                assert not stats.path.exists() and stats.stats["total"]==0
                click("usageClose")
            sample.assert_not_called()
        assert not requests and not backend.picker.active

    def cli_flow():
        prefs.setOption("fontScale",1.15)
        backend.setCategory(3)
        backend.sort(4)
        backend.search("private input")
        with patch("qt_app.QGuiApplication.clipboard") as clipboard:
            for language,theme,width in (("zh-CN","smoke",1280),("zh-TW","sand",1120),("en-US","smoke",1120),("ja-JP","sand",1120)):
                prefs.setOption("language",language)
                prefs.selectTheme(theme)
                window.resize(width,700)
                QTest.qWait(130)
                click("appExport")
                capture(language+"-menu")
                click("inventoryCommandAction")
                for idx,fmt in enumerate(["json","csv","html"]):
                    click("cliFormat"+str(idx))
                    example = find("cliExample")
                    cmd = example.property("text")
                    assert "--category recent --sort version-desc" in cmd and "private input" not in cmd
                    assert "ClearSweep-recent."+fmt in cmd and fmt.upper() in find("cliPrivacy").property("text")
                    assert example.width()>440 and example.height()>100
                    click("copyCli")
                    clipboard.return_value.setText.assert_called_once_with(cmd)
                    clipboard.reset_mock()
                    if idx==1:
                        capture(language+"-usage")
                click("cliOrder")
                click("cliOrderItem1")
                assert "--sort size" in find("cliExample").property("text")
                click("cliScope")
                click("cliScopeItem4")
                assert "--category store --sort name" in find("cliExample").property("text")
                assert backend.category == 3 and backend.sortMode == 4
                click("closeCli")
                click("navPage3")
                search("powershell",prefs.ui_text("命令行用法"))
                assert "ClearSweep-recent.json" in find("cliExample").property("text")
                click("closeCli")
                assert not requests and not backend.picker.active

    def inventory_export_flow():
        today = date.today().isoformat()
        key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Sample"
        entries = [dict(fixture, name="清单示例", publisher="Example", hive="LocalMachine",
                        view=view, key=key, id="LocalMachine / " + view + "/" + key,
                        source="HKEY_LOCAL_MACHINE\\" + key, date="2018-01-01",
                        dateSource="安装器登记 InstallDate", reportedDate="2018-01-01", registryUpdated=today)
                   for view in ("Registry32", "Registry64")]
        backend._all = entries + [dict(fixture, name="Excluded", date=today)]
        backend.setCategory(3)
        backend.picker.browse(str(temp))
        for language, width in (("zh-CN", 1280), ("zh-TW", 1120), ("en-US", 1120), ("ja-JP", 1280)):
            prefs.setOption("language", language)
            window.resize(width, 720)
            for action, extension in (("exportAction", ".csv"), ("exportHtmlAction", ".html")):
                backend.search("清单")
                QTest.qWait(100)
                click("appExport")
                click(action)
                assert backend.picker.active and backend.picker.extension == extension
                field = find("pickerFilename")
                assert field.property("text") == "ClearSweep-apps" + extension
                path = temp / (language + "-清单" + extension)
                field.setProperty("text", str(path))
                if extension == ".csv":
                    capture(language + "-export")
                backend.search("Excluded")
                click("pickerAccept")
                assert not backend.picker.active and path.is_file()
                if extension == ".csv":
                    with path.open(encoding="utf-8-sig", newline="") as stream:
                        rows = list(csv.DictReader(stream))
                    assert [row["稳定标识"] for row in rows] == [app["id"] for app in entries]
                    assert all(row["列表日期"] == today + " *" and row["日期"] == "2018-01-01" for row in rows)
                else:
                    html = path.read_text(encoding="utf-8")
                    assert all(s in html for s in ("本机 · 32 位", "本机 · 64 位", today + " *", "卸载登记更新时间（参考）"))
                    assert all(s not in html for s in ("Excluded", "InstallDate", key, fixture["location"]))
        assert not requests

    def version_order_flow():
        rows = [dict(fixture, id=identity, name="Studio " + identity, publisher="Example", version=version)
                for identity, version in (("A","1.2"), ("B","1.10"), ("C","2.0-rc.1"), ("D","—"))]
        backend._all = rows
        backend._filter()
        backend.select("B")
        initial = list(backend.appColumns)
        prefs.setOption("fontScale", 1.15)
        for lang, width, theme in (("zh-CN",1120,"smoke"), ("zh-TW",1280,"sand"),
                                   ("en-US",1120,"sand"), ("ja-JP",1120,"smoke")):
            prefs.setOption("language", lang)
            prefs.selectTheme(theme)
            window.resize(width, 700)
            backend.sort(0)
            QTest.qWait(150)
            for mode, expected in ((4,"CBAD"), (5,"ABCD")):
                click("appSort")
                choice = find("appSortMode" + str(mode))
                label = choice.property("contentItem")
                assert not label.property("truncated") and label.property("text") == prefs.ui_text(
                    "版本从高到低" if mode == 4 else "版本从低到高")
                if mode == 4:
                    capture(lang + "-versions-menu")
                click(choice.objectName())
                assert backend.sortMode == find("appSort").property("currentIndex") == mode
                assert "".join(row["id"] for row in backend.apps) == expected
                assert backend.selected["id"] == "B" and backend.appColumns == initial
                assert not find("applicationList").property("showVersion")
                subtitles = [i.property("text") for i in visual_items(find("applicationList"))
                             if i.isVisible() and i.objectName() == "appPublisherCell"]
                assert all(any(text.startswith(row["version"] + " · ") for text in subtitles) for row in rows), subtitles
            capture(lang + "-versions-inline")
            click("toggleAppDetails")
            backend.setAppColumn("version", True)
            QTest.qWait(150)
            assert find("applicationList").property("showVersion")
            assert find("appPublisherCell").property("text") == "Example"
            assert find("appVersionCell").property("text") in ("1.2", "1.10", "2.0-rc.1", "—")
            capture(lang + "-versions-column")
            backend.setAppColumn("version", False)
            click("toggleAppDetails")
            assert backend.appColumns == initial and backend.selected["id"] == "B" and not requests

    def dates_flow():
        today = date.today().isoformat()
        original = dict(fixture, name="Example Editor", publisher="Example", date="2018-01-01",
                        reportedDate="2018-01-01", dateSource="安装器登记 InstallDate",
                        firstSeen=(date.today() - timedelta(days=60)).isoformat(), firstCatalog=True)
        for language, theme, width in (("zh-CN", "smoke", 1280), ("zh-TW", "sand", 1120),
                                       ("en-US", "smoke", 1120), ("ja-JP", "sand", 1280)):
            prefs.selectTheme(theme)
            prefs.setOption("language", language)
            window.resize(width, 720)
            for changes, source in ((dict(registryUpdated=today), "卸载登记更新时间（参考）"),
                                    (dict(firstCatalog=False, firstSeen=today), "首次发现"),
                                    (dict(versionChanged=today), "观察到版本变化")):
                QTest.mouseMove(window, QPointF(10, 10).toPoint())
                backend._all = [dict(original, **changes)]
                backend.setCategory(3)
                QTest.qWait(110)
                cell = find("appDateCell")
                expected = today + (" *" if "registryUpdated" in changes else "")
                assert cell.property("text") == expected
                QTest.mouseMove(window, cell.mapToScene(QPointF(cell.width()/2, cell.height()/2)).toPoint())
                QTest.qWait(780)
                popup = find("darkToolTipSurface").parentItem()
                tips = [item.property("text") for item in visual_items(popup)
                        if item.isVisible() and expected in str(item.property("text"))]
                assert len(tips) == 1 and expected + " · " + prefs.ui_text(source) in tips[0], (language, tips)
                assert "2018-01-01" not in tips[0]
                if "registryUpdated" in changes:
                    capture(language + "-dates")
            backend.setCategory(0)
            QTest.qWait(120)
            assert find("appDateCell").property("text") == "2018-01-01"
        assert not requests

    def closing_flow():
        queue = backend.uninstallQueue
        backend._submit = Backend._submit.__get__(backend)
        assert queue.open()
        target = dict(fixture, name="ClearSweep Sample · 设计工具", icon="")
        second = dict(target, id="other", name="Example Editor", key="Other")
        backend._all = [target, second]
        backend._filter()
        app = QApplication.instance()
        app.commitDataRequest.connect(backend.sessionEnding, Qt.ConnectionType.DirectConnection)

        def finish(action, data):
            job, = backend._jobs
            assert job.action == action
            job.signals.done.emit(action, data, "")
            QTest.qWait(90)

        def active():
            popup = window.findChild(QObject, "closeGuard")
            return popup.property("visible")

        with patch("qt_app.QThreadPool.globalInstance") as pool:
            for language, theme, width in (("zh-CN", "smoke", 1280), ("zh-TW", "sand", 1120),
                                           ("en-US", "smoke", 840), ("ja-JP", "sand", 840)):
                prefs.selectTheme(theme)
                prefs.setOption("language", language)
                prefs.setOption("fontScale", 1.15 if width == 840 else 1)
                window.resize(width, 720)
                backend.navigate(0)
                QTest.qWait(90)
                calls = pool.return_value.start.call_count
                assert backend._submit("uninstall", app=dict(target))
                click("caption-close")
                assert active() and window.isVisible()
                assert find("closeGuardTarget").property("text").endswith(target["name"])
                capture(language + "-closing")
                click("closeGuardStay")
                assert not active() and backend.busy and not window.close()
                QTest.qWait(90)
                click("closeGuardMinimize")
                assert window.visibility() == window.Visibility.Minimized and backend.busy
                window.showNormal()
                QTest.qWait(100)
                assert not window.close()
                finish("uninstall", dict(exitCode=1602, canReview=False))
                assert not active() and not backend.busy and window.isVisible()
                assert pool.return_value.start.call_count == calls + 1

                assert queue._save([dict(app=queue._snapshot(item), state=WAITING, message="")
                                    for item in (target, second)])
                backend.openUninstallQueue()
                QTest.qWait(130)
                click("uninstallQueueRun")
                click("confirmAccept")
                finish("inventory", dict(apps=[target, second], warnings=[]))
                click("caption-close")
                assert queue.pauseRequested and not active() and window.isVisible()
                with patch("uninstall_queue.write_atomic", side_effect=OSError("Disk full")):
                    finish("uninstall", dict(exitCode=0, canReview=True))
                assert [row["state"] for row in queue.rows] == ["待核对", WAITING]
                assert not queue.running and not backend._jobs
                assert find("queueFeedback").property("text").startswith(
                    prefs.ui_text("队列已暂停，未保存当前结果。请核对清单和操作历史。"))
                capture(language + "-paused")
                click("uninstallQueueRun")
                assert [item["id"] for item in backend._pending[1]["items"]] == ["other"]
                click("confirmCancel")
                assert not backend._pending and pool.return_value.start.call_count == calls + 3

            # Simulate a Windows session end without asking Windows to log off.
            backend.navigate(0)
            assert backend._submit("uninstall", app=dict(target))
            with patch.object(app, "isSavingSession", return_value=True):
                assert backend.requestClose() and not active()
            record = backend._journal.list_entries()[0][0]
            assert record["state"] == "待核对"
            backend.navigate(5)
            backend.selectHistory(record["id"])
            QTest.qWait(120)
            assert find("historyPendingNotice").isVisible()
            finish("uninstall", dict(exitCode=1602, canReview=False))
            assert not backend._jobs and not queue.running
            assert window.close()

    def evidence_flow():
        backend._submit = Backend._submit.__get__(backend)
        backend._set_cleanup_target(fixture)
        backend.navigate(1)
        candidate = dict(kind="文件夹", path=fixture["location"], size="1 MB", bytes=1048576, stamp="A"*64,
                         canClean=True,evidence="卸载登记的安装目录", risk="可由你审阅后移入回收站")
        backend._completed("cleanup",dict(items=[candidate],registryAnchor=fixture),"")
        backend.toggleResidual(0,True)
        base=dict(kind="service",role="binary",name="StudioAgent",source=r"HKLM\SYSTEM\CurrentControlSet\Services\StudioAgent",
                  target=r"C:\Example Studio\Agent.exe",view="",status="present",use="running",start="auto",
                  shared=True,partial=False,references=["StudioUpdate"],needs=["ExampleRpc","+Audio"])
        server=dict(base,kind="com",role="inproc",name="{73B52175-6CF1-471F-92C7-61EEC4716FCF}",
                    source=r"HKEY_LOCAL_MACHINE\Software\Classes\CLSID\{73B52175-6CF1-471F-92C7-61EEC4716FCF}\InprocServer32",
                    target=r"C:\Example Studio\Viewer.dll",view="both",use="registered",start="",status="missing",
                    references=[r"HKCU\Software\Classes\Example\shellex\ContextMenuHandlers\Viewer"],needs=[])
        filetype=dict(server,kind="association",role="open",name="Example.Document",status="present",shared=False,
                      source=r"HKCU\Software\Classes\Example.Document\shell\open\command",
                      target=r"C:\Example Studio\Studio.exe",references=[r"HKCU\Software\Classes\.example"])
        msi=dict(server,kind="msi",role="product",source=fixture["source"],name="{1243A40E-D3FE-44F0-AB2D-1F5D247BFA97}",
                 target="",use="installed",status="unknown",shared=False,references=[])
        component=dict(msi,role="component",name="{99554165-A90A-41BB-BBF1-D53B99373681}",source=msi["name"],
                       target=r"C:\Example Studio\Media.dll",shared=True,references=["{64999B53-6905-408A-AC58-17D39F02EDEA}"])
        data=dict(items=[base,server,filetype,msi,component],origin="live",installer="installed",gaps=["parameters"])
        with patch("qt_app.QThreadPool.globalInstance") as pool, patch("qt_app.QGuiApplication.clipboard") as clipboard:
            for lang,theme,width in (("zh-CN","smoke",1280), ("zh-TW","sand",1120),
                                     ("en-US","smoke",840), ("ja-JP","sand",840)):
                prefs.selectTheme(theme)
                prefs.setOption("language",lang)
                prefs.setOption("fontScale",1.0 if lang=="zh-CN" else 1.15)
                window.resize(width,700)
                QTest.qWait(140)
                capture(lang+"-review")
                click("advancedEvidenceAction")
                assert backend.scanActive and backend.advancedPage and backend._scan_job.action=="advanced-evidence"
                backend._scan_job.signals.done.emit("advanced-evidence",dict(data),"")
                QTest.qWait(140)
                assert not backend.advancedReport["stopped"]
                assert find("evidenceList").property("count")==5 and find("advancedName").property("text")==base["name"]
                assert prefs.ui_text("部分服务参数受限") in find("advancedScope").property("text")
                capture(lang+"-service")
                click("evidenceType")
                click("evidenceType_2")
                assert find("evidenceList").property("count")==1 and find("advancedName").property("text")==server["name"]
                click("copyEvidenceSource")
                clipboard.return_value.setText.assert_called_with(server["source"])
                click("copyEvidenceTarget")
                clipboard.return_value.setText.assert_called_with(server["target"])
                capture(lang+"-com")
                click("evidenceType")
                click("evidenceType_0")
                click("evidenceState")
                click("evidenceState_1")
                assert find("evidenceList").property("count")==3
                find("evidenceSearch").setProperty("text","mEDia 64999")
                QTest.qWait(100)
                assert find("evidenceList").property("count")==1 and find("advancedName").property("text")==component["name"]
                QTest.keyClick(window,Qt.Key_F5)
                QTest.qWait(120)
                click("cancelNativeScan")
                backend._scan_job.signals.done.emit("advanced-evidence",dict(data),"")
                QTest.qWait(120)
                assert prefs.ui_text("已取消") in find("advancedScope").property("text")
                capture(lang+"-stopped")
                click("evidenceBack")
                assert not backend.advancedPage and backend.cleanCount==1 and backend._residuals[0]["selected"]
            assert pool.return_value.start.call_count==8 and not prompts

    def scan_flow():
        # Exercise the real refresh dispatcher and signal connections without
        # starting the engine or invoking a write operation.
        backend._submit = Backend._submit.__get__(backend)
        backend._set_cleanup_target(fixture)
        backend.navigate(1)
        prefs.setOption("fontScale", 1.15)
        path = r"C:\Example\测试 · 文件"
        def result():
            return dict(items=[
                dict(kind="文件夹", path=path, size="3 MB", bytes=3145728, stamp="A"*64, canClean=True,
                     evidence="卸载登记的安装目录", risk="可由你审阅后移入回收站"),
                dict(kind="注册表", path=r"HKCU\Software\Example [Registry32]", canClean=True,
                     registryBackup=fixture, evidence="已验证登记的安装目录和原卸载程序均已缺失",
                     risk="需要单独确认并先备份 .reg")], registryAnchor=fixture,
                scan=dict(cancelled=False, stage="核验归属和残留目录", count=2))

        with patch("qt_app.QThreadPool.globalInstance") as pool:
            backend._completed("cleanup", result(), "")
            for language, width in (("zh-CN", 1280), ("en-US", 840), ("ja-JP", 840), ("zh-TW", 980)):
                prefs.setOption("language", language)
                window.resize(width, 700)
                QTest.qWait(120)
                click("residualCheckbox")
                assert backend.cleanCount == 1
                QTest.keyClick(window, Qt.Key_F5)
                QTest.qWait(100)
                assert backend.scanActive and not backend.cleanCount and not backend.registryBackupCount
                backend._scan_job.signals.done.emit("cleanup", None, "Fixture failure")
                QTest.qWait(120)
                click("operationErrorClose")
                capture(language + "-refresh-failure")
                assert prefs.ui_text("上次结果仅供查看") in find("residualSummary").property("text")
                assert not find("residualCheckbox").isEnabled()
                click("residualRetry")
                job = backend._scan_job
                job.signals.progress.emit("核验归属和残留目录", 2)
                click("cancelNativeScan")
                job.signals.done.emit("cleanup", result(), "")
                capture(language + "-late-stop")
                assert prefs.ui_text("已取消") in find("residualSummary").property("text")
                assert find("residualSummary").property("text") != find("operationStatus").property("text")
                assert not find("recycleResidualAction").isEnabled() and not backend.canRegistry
                click("residualRetry")
                backend._scan_job.signals.done.emit("cleanup", result(), "")
                QTest.qWait(130)
                assert find("residualCheckbox").isEnabled() and not backend.cleanCount
                assert not backend.cleanupNeedsRescan and backend.registryBackupCount == 1
            assert pool.return_value.start.call_count == 12 and not prompts

    def msi_review_flow():
        product = "{187662FB-1669-49E6-A00D-66659BF0B486}"
        path = r"C:\Program Files\Example\MSI Demo"
        backend._set_cleanup_target(dict(fixture, name="MSI Demo", location=path, msiProduct=product))
        backend.navigate(1)
        prefs.setOption("fontScale", 1.15)
        evidence = "卸载登记的安装目录；卸载前已记录该目录"
        checked = "已核实 MSI 产品移除和原安装目录"
        denied = "MSI 产品仍有登记或无法核对全部账户，仅供查看"
        unknown = "无法核实 MSI 产品已移除且目录属于原安装，请保留此项"
        for language, width in (("zh-CN", 1280), ("en-US", 840), ("ja-JP", 840), ("zh-TW", 980)):
            prefs.setOption("language", language)
            window.resize(width, 700)
            for index, reason in enumerate((unknown, denied, "可由你审阅后移入回收站")):
                allowed = index == 2
                row = dict(kind="文件夹", path=path, bytes=2048, size="2 KB", canClean=allowed, risk=reason,
                           stamp="A"*64 if allowed else "", evidence=evidence + ("；" + checked if allowed else ""))
                backend._completed("cleanup", dict(items=[row]), "")
                QTest.qWait(100)
                assert find("residualRisk").property("text") == prefs.ui_text(reason)
                assert find("residualCheckbox").isEnabled() == allowed
                assert not find("recycleResidualAction").isEnabled()
                if allowed:
                    assert prefs.ui_text(checked) in find("residualEvidence").property("text")
                    click("residualCheckbox")
                    assert find("recycleResidualAction").isEnabled()
                    click("recycleResidualAction")
                    assert backend._pending[1]["paths"] == [path]
                    click("confirmCancel")
                    assert backend._pending is None
                capture(language + "-msi-review-" + str(index))
        assert not requests
        backend._set_cleanup_target({})
        backend.navigate(0)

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
            child = path + r"\Shared Data\Profile A"
            reports = [dict(target=target, data=dict(items=rows if target["app"]["id"] == app["id"] else
                            [dict(rows[0], path=child)]), error="") for target in queue.residual_targets()]
            backend._completed(BATCH_RESIDUAL_ACTION, dict(reports=reports, total=2, cancelled=False), "")
            capture(language + "-batch")
            assert "设置 · 文件" in find("batchResidualFocusTitle").property("text")
            choice = find("batchApp-fixture")
            click("batchExplain-0")
            assert path in find("explanationPath").property("text")
            click("closeExplanation")
            assert choice.property("displayLabel") == choice.property("text")
            assert choice.property("displayLabel").startswith("设置")
            if not backend.batchResiduals.rows[0]["selected"]:
                click("batchResidualCheck-0")
            click("batchResidualSharedTab")
            capture(language + "-shared")
            assert find("batchResidualFocusTitle").property("text") == path
            assert find("batchResidualRows").property("count") == 2
            click("batchOwner-fixture")
            click("batchResidualOpenReview")
            assert requests.pop() == "cleanup"
            backend._completed("cleanup", dict(items=[dict(item) for item in rows], registryAnchor=app), "")
            capture(language + "-review")
            click("explainResidual")
            assert path in find("explanationPath").property("text")
            click("closeExplanation")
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
            assert child in prompts[-1][1] and prefs.ui_text("随父目录处理") in prompts[-1][1]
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
        if mode=="--model-service":
            model_service_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4-language opt-in HTTPS setup, redacted preview, clear, local default and single confirmation")
            return
        if mode=="--folder-activity":
            folder_activity_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4-language folder activity, approvals, stop, occupants, filter and anonymized CSV")
            return
        if mode=="--reminders":
            reminder_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4-language reminder controls, due badge, stop, queue, report and redacted export")
            return
        if mode=="--privacy":
            privacy_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4-language private metadata, per-category confirmation, discard, profile filter and local handoffs")
            return
        if mode=="--managed":
            managed_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4-language system storage, category filters, keyboard, Ctrl+K, fixed handoffs, transfer and stop")
            return
        if mode == "--components":
            components_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Windows components in four languages, package links, filters, explicit provisioning and F5")
            return
        if mode == "--update-status":
            update_status_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: update status and consent, filters, KB and error search, read-only settings handoff, F5 and topic switches")
            return
        if mode == "--system-options":
            system_options_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Windows options in four languages, power links, filters, search, limited metadata, destinations and F5")
            return
        if mode == "--drivers":
            drivers_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four-language driver evidence, verification, mismatches, cancellation and Windows recovery handoff")
            return
        if mode == "--permissions":
            permissions_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: permissions, notification settings, app links, Store inspector and changed package")
            return
        if mode == "--portable":
            portable_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: portable profile creation, reuse, previous copy, reset and navigation in four languages")
            return
        if mode == "--sources":
            sources_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Software sources, ordered setup lists, import review and local extension matches at both widths")
            return
        if mode == "--packages":
            packages_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Reviewed official package, pause and resume, transfer, cancellation, handoff, and failure states")
            return
        if mode == "--entries":
            entries_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Isolated startup shortcut, account scope, conflicts, explicit preview and cancellation, rename and selected row")
            return
        if mode == "--desktop-entries":
            desktop_entries_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Desktop menu, Run aliases and explicit withdrawals")
            return
        if mode == "--path-review":
            path_review_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: User and system PATH, filters, duplicate review, undo, partial data and search")
            return
        if mode == "--network":
            network_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Network interface privacy, single lookup, timeout, F5 and cache confirmation")
            return
        if mode == "--hosts":
            hosts_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Hosts lines, review, protected backup comparison, cancellation and matched single-line restore")
            return
        if mode == "--policy":
            policy_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Privacy policy scope, exception indicators, address copying, official destinations and F5")
            return
        if mode == "--repair":
            repair_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Symptom search, readings, tool handoff, re-entry, F5 comparison and partial probes")
            return
        if mode == "--references":
            references_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: isolated icon confirmations, Open With, partial scans and default apps in four languages")
            return
        if mode == "--queue-options":
            queue_options_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: queue options, preflight, single-item confirmation and cancellation in four languages")
            return
        if mode == "--consent":
            consent_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Account check, explicit consent, cancellation and redacted results in four languages")
            return
        if mode=="--index":
            index_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4-language index view, read-only size, blocked query, simulate/cancel authorization and OS handoff")
            return
        if mode=="--protection":
            system_protection_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: restore points in 4 languages, mock consent, read, skip, verify, clear, no system changes")
            return
        if mode=="--explorer":
            explorer_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4 languages, Explorer locate settings, preview, cancellation, conflict, withdrawal and rescue handoff")
            return
        if mode in ("--build", "--release-build"):
            channel_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: build identity, localized timings and official verification prompts", mode)
            return
        if mode == "--batches":
            batch_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4 languages, backup batches, filters, search, preview, legacy backups and recovery link")
            return
        if mode == "--services":
            service_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: service dependencies, task triggers, filtered navigation and mocked consoles in 4 languages")
            return
        if mode == "--origins":
            origin_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4 languages, startup sources, evidence, filters, copy fields and partial results")
            return
        if mode == "--startup-state":
            startup_state_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four languages, Windows approval states, recheck, backup separation and account scope")
            return
        if mode == "--storage":
            storage_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four languages, two widths, eight storage tabs, rules, review and cancelled confirmations")
            return
        if mode == "--models":
            models_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: model references, unique size, literal names, narrow layout and modal shortcuts in four languages")
            return
        if mode == "--coverage":
            coverage_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: coverage details, measured zero, unmeasured, limits and folder inspection")
            return
        if mode == "--preferences":
            preferences_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: two Qt windows, automatic saves, four-language recovery and retry, window placement")
            return
        if mode == "--export":
            inventory_export_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four languages, CSV and HTML menus, file dialog, snapshot, dates and registration views")
            return
        if mode == "--versions":
            version_order_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: version sorting in four languages, stable selection and responsive version display")
            return
        if mode == "--dates":
            dates_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four languages, recent date cells, hover sources and return to original installer dates")
            return
        if mode == "--closing":
            closing_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four languages, title bar and window close, minimize, cancellation, paused queue, simulated session end")
            return
        if mode == "--account":
            account_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4 languages, account gate recheck and close, startup, cancellation, integration, no native writes")
            return
        if mode == "--uninstall":
            uninstall_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 4 languages, row and details, cancel, changed registration blocked, one mock submission")
            return
        if mode == "--disk":
            disk_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four-language disk usage, snapshot counts, protected files, late cancel and recycle confirmation")
            return
        if mode == "--tracked-recovery":
            tracked_recovery_flow()
            assert not overflows and not warnings, (overflows,warnings)
            print("PASS: audited uninstall, orphan and individual file gates with no actual changes in four languages")
            return
        if mode == "--tracking-logs":
            tracking_logs_flow()
            assert not overflows and not warnings, (overflows,warnings)
            print("PASS: local sessions, import preview, conflicts, detail, source and explicit export in four languages")
            return
        if mode == "--tracking":
            tracking_flow()
            assert not overflows and not warnings, (overflows,warnings)
            print("PASS: installation baselines, explicit launch, guarded close, diff details, search and local save in four languages")
            return
        if mode == "--backup-files":
            backup_files_flow()
            assert not overflows and not warnings, (overflows,warnings)
            print("PASS: local backup discovery, four languages, refresh, unmatched, location, related history and paging")
            return
        if mode == "--theme-dialog":
            theme_dialog_flow()
            assert not overflows and not warnings, (overflows,warnings)
            print("PASS: input preservation, long confirmation titles and cancelled actions across presets")
            return
        if mode == "--themes":
            themes_flow()
            assert not overflows and not warnings, (overflows,warnings)
            print("PASS: theme and language combinations, long labels and wallpaper contrast")
            return
        if mode == "--activity":
            activity_history_flow()
            assert not overflows and not warnings, (overflows,warnings)
            print("PASS: activity history, rule versions, partial receipts and HTML privacy")
            return
        if mode == "--history":
            history_flow()
            paged_history_flow()
            activity_history_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four-language history, paging, refresh, recovery, partial receipts, permanent actions and HTML privacy")
            return
        if mode == "--explanation":
            explanation_flow()
            assert not overflows,overflows
            assert not warnings,warnings
            print("PASS: 4 languages, local-only evidence, exact preview, edit, stale row, Esc and reply")
            return
        if mode == "--guides":
            guides_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four-language vendor guides, matching, stale target, search, fixed page and browser errors")
            return
        if mode == "--target":
            target_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Qt drag/drop, reject moves and multiple URLs, paste, Ctrl+V, pointer release, no file execution")
            return
        if mode == "--rescue":
            rescue_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: localized rescue, MSI, retry, report and lock confirmations with simulated operations")
            return
        if mode == "--shell":
            shell_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: Shell source paging, filtering, diagnostic details and two cancelled archive previews in 4 languages")
            return
        if mode == "--usage":
            usage_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: foreground opt-in, low-use filter, private CLI boundary, disable and clear in 4 languages")
            return
        if mode == "--cli":
            cli_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: CLI help and 3 PowerShell examples in 4 languages, isolated clipboard")
            return
        if mode == "--diagnostics":
            diagnostics_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: opt-in diagnostics in 4 languages, preview equals save, cancel and refresh")
            return
        if mode == "--windows-tools":
            windows_tools_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: 14 Windows pages, filters, favorites, reorder, Ctrl+K and preference recovery, 4 languages")
            return
        if mode == "--tools":
            tools_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: file and registry search, history, App Paths, shell, drivers, Windows tools, no writes or QML warnings")
            return
        if mode == "--evidence":
            evidence_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four evidence classes, filters, copy, stop and return in four languages, no writes")
            return
        if mode == "--scan":
            scan_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: four languages, F5, failed refresh, late stop, retry, no confirmation or QML warnings")
            return
        if mode == "--review":
            msi_review_flow()
            review_flow()
            assert not overflows, overflows
            assert not warnings, warnings
            print("PASS: MSI evidence and read-only results, queue, shared paths, 4 languages, canceled actions, no native writes or QML warnings")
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
            assert all(fixture[key] in prompts[-1][1] for key in ("publisher", "version", "source", "view"))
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
        if app.platformName() == "offscreen":
            QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\msyh.ttc")
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(13)
        app.setFont(font)
        QQuickStyle.setStyle("Basic")
        verify(root, Path(directory), output, next((arg for arg in sys.argv[2:]
               if arg in ("--review", "--consent", "--queue-options", "--references", "--repair", "--policy", "--hosts", "--network", "--path-review", "--desktop-entries", "--entries", "--packages", "--sources", "--portable", "--permissions", "--drivers", "--system-options", "--update-status", "--components", "--model-service", "--folder-activity", "--reminders", "--privacy", "--managed", "--index", "--models", "--protection", "--explorer", "--evidence", "--services", "--usage", "--tracked-recovery", "--tracking-logs", "--tracking", "--backup-files", "--theme-dialog", "--themes", "--activity", "--target", "--explanation", "--guides", "--cli", "--diagnostics", "--scan", "--tools", "--windows-tools", "--shell", "--rescue", "--history", "--disk", "--storage", "--uninstall", "--account", "--startup-state", "--origins", "--batches", "--closing", "--dates", "--versions", "--export", "--preferences", "--coverage", "--build", "--release-build")), ""))
