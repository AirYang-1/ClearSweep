import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication, QLockFile, QRect, QUrl
from PySide6.QtGui import QImage, QWindow
from PySide6.QtTest import QTest
from appearance import Appearance, THEMES, _luminance, fit_window


class AppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'fixtures')
        self.root=Path(self.temp.name)
        self.file=self.root/'appearance.json'
        self.settings=Appearance(self.file)

    def tearDown(self):
        self.settings._timer.stop()
        self.temp.cleanup()

    def test_defaults_do_not_write_until_user_changes(self):
        self.assertEqual(self.settings.themeId,'smoke')
        self.assertEqual(len(self.settings.themes),9)
        self.assertFalse(self.file.exists())

    def test_alternating_windows_merge_theme_density_language_and_geometry(self):
        first, second = self.settings, Appearance(self.file)
        first.selectTheme("ice")
        first.save()
        second.setOption("compactRows", True)
        second.save()
        self.assertEqual(second.themeId, "smoke")  # Keep the active preview stable.
        restored = Appearance(self.file)
        self.assertEqual((restored.themeId, restored.compactRows), ("ice", True))
        first.setOption("language", "ja-JP")
        first.save()
        window = Mock()
        window.visibility.return_value = QWindow.Windowed
        window.x.return_value, window.y.return_value = -320, 140
        window.width.return_value, window.height.return_value = 1300, 820
        second.remember_window(window)
        second.save()
        first.setOption("motionStrength", .7)
        first.save()
        restored = Appearance(self.file)
        self.assertEqual((restored.themeId, restored.compactRows, restored.language, restored.motionStrength),
                         ("ice", True, "ja-JP", .7))
        self.assertEqual(restored._values["windowGeometry"], dict(x=-320, y=140, width=1300, height=820))

    def test_last_saved_edit_wins_without_replaying_unchanged_or_reverted_values(self):
        first, second = self.settings, Appearance(self.file)
        first.selectTheme("ice")
        second.selectTheme("jade")
        second.save()
        first.save()
        second.setOption("fontScale", 1.1)
        second.save()
        self.assertEqual(Appearance(self.file).themeId, "ice")
        first.setOption("fontScale", .9)
        first.setOption("fontScale", 1.0)
        first.save()
        self.assertEqual(Appearance(self.file).fontScale, 1.1)
        second.selectTheme("sand")
        second.save()
        self.assertEqual(Appearance(self.file).themeId, "sand")

    def test_concurrent_custom_bases_and_color_removal_survive_unrelated_edits(self):
        first, second = self.settings, Appearance(self.file)
        first.selectTheme("ice")
        first.setPrimaryColor("#123456")
        first.setGlowColor("#AA4400")
        first.save()
        second.setPrimaryColor("#223344")
        second.save()
        saved = Appearance(self.file)
        self.assertEqual((saved.themeId, saved.customBaseTheme), ("custom", "smoke"))
        self.assertEqual(saved.primaryColors, {"ice": "#123456", "smoke": "#223344"})
        saved.selectCustomBase("ice")
        self.assertEqual(saved.accentColor, "#AA4400")
        saved.setPrimaryColor("#BBCCDD")
        saved.save()
        first.setGlowFollowsPrimary(True)
        first.save()
        result = Appearance(self.file)
        self.assertTrue(result.glowFollowsPrimary)
        self.assertEqual(result.accentColor, "#BBCCDD")
        result.resetPrimaryColor()
        result.save()
        second.setGlowColor("#ABCDEF")
        second.save()
        self.assertEqual(Appearance(self.file).primaryColors, {"smoke": "#223344"})

    def test_concurrent_profile_creation_and_nested_wallpaper_edits(self):
        photo = self.image("独立.png")
        first, second = self.settings, Appearance(self.file)
        for settings in (first, second):
            settings.setThemeWallpaperEnabled(True)
        first.setOption("wallpaper", photo)
        first.save()
        second.setOption("wallpaperStrength", .51)
        second.save()
        saved = Appearance(self.file)
        self.assertEqual((saved.wallpaperName, saved.wallpaperStrength), ("独立.png", .51))
        a, b = Appearance(self.file), Appearance(self.file)
        a.setOption("wallpaperMode", 2)
        b.setOption("wallpaperStrength", .13)
        a.save()
        b.save()
        second.selectTheme("ice")
        second.setThemeWallpaperEnabled(True)
        second.setOption("wallpaperStrength", .41)
        second.save()
        saved = Appearance(self.file)
        self.assertEqual((saved.themeId, saved.wallpaperStrength), ("ice", .41))
        saved.selectTheme("smoke")
        self.assertEqual((saved.wallpaperName, saved.wallpaperMode, saved.wallpaperStrength), ("独立.png", 2, .13))
        saved._timer.stop()

    def test_strength_edit_does_not_restore_another_windows_reset_wallpaper(self):
        first = self.settings
        first.setThemeWallpaperEnabled(True)
        first.setOption("wallpaper", self.image("原图.png"))
        first.save()
        second = Appearance(self.file)
        first.reset()
        first.save()
        second.setOption("wallpaperStrength", .4)
        second.save()
        saved = Appearance(self.file)
        self.assertFalse(saved.themeWallpaperEnabled)
        saved.setThemeWallpaperEnabled(True)
        self.assertEqual((saved.wallpaperName, saved.wallpaperStrength), ("", .4))
        saved._timer.stop()

    def test_reset_and_explicit_theme_import_keep_other_windows_general_preferences(self):
        first, second = self.settings, Appearance(self.file)
        first.setOption("compactRows", True)
        first.setOption("language", "en-US")
        first.selectTheme("ice")
        first.setThemeWallpaperEnabled(True)
        first.save()
        second.reset()
        second.save()
        saved = Appearance(self.file)
        self.assertEqual((saved.themeId, saved.language, saved.compactRows), ("smoke", "en-US", True))
        self.assertEqual(saved._values["themeWallpapers"], {})
        incoming = self.root / "theme.json"
        incoming.write_text(json.dumps(dict(format="ClearSweep.Appearance", version=2,
                                             appearance=dict(themeId="smoke", language="zh-TW"))), encoding="utf-8")
        first.selectTheme("sand")
        first.setOption("fontScale", 1.1)
        first.save()
        self.assertTrue(second.importFile(str(incoming)))
        second.save()
        saved = Appearance(self.file)
        self.assertEqual((saved.themeId, saved.language, saved.fontScale), ("smoke", "en-US", 1.1))

    def test_legacy_reread_does_not_use_stale_local_colors(self):
        self.file.write_text(json.dumps(dict(themeId="smoke", accentColor="#123ABC")), encoding="utf-8")
        a, b = Appearance(self.file), Appearance(self.file)
        a.selectCustomBase("ice")
        a.setPrimaryColor("#CCDDEE")
        a.save()
        b.setOption("compactRows", True)
        b.save()
        restored = Appearance(self.file)
        self.assertEqual(restored.primaryColors, {"smoke": "#123ABC", "ice": "#CCDDEE"})
        self.assertEqual((restored.customBaseTheme, restored.compactRows), ("ice", True))

    def test_incomplete_or_failed_save_preserves_bytes_and_retries_only_local_edits(self):
        first, second = self.settings, Appearance(self.file)
        first.selectTheme("ice")
        first.save()
        previous = self.file.read_bytes()
        second.setOption("compactRows", True)
        with patch("appearance.write_atomic", side_effect=OSError("disk full")):
            second.save()
        self.assertTrue(second.saveFailed and second._dirty)
        self.assertIn("disk full", second.saveErrorDetail)
        self.assertEqual(self.file.read_bytes(), previous)
        self.assertFalse(Path(str(self.file) + ".lock").exists())
        self.file.write_bytes(b"{broken")
        second.save()
        self.assertTrue(second.saveFailed and second._dirty)
        self.assertEqual(self.file.read_bytes(), b"{broken")
        self.file.write_bytes(previous)
        first.selectTheme("jade")
        first.save()
        second.save()
        self.assertFalse(second.saveFailed or second._dirty or second.saveErrorDetail)
        restored = Appearance(self.file)
        self.assertEqual((restored.themeId, restored.compactRows), ("jade", True))

    def test_automatic_retry_waits_for_lock_and_reads_latest_values(self):
        lock = QLockFile(str(self.file) + ".lock")
        self.assertTrue(lock.tryLock(0))
        try:
            self.settings.setOption("compactRows", True)
            self.settings._timer.setInterval(60)
            QTest.qWait(100)
            self.assertTrue(self.settings._dirty and self.settings._timer.isActive())
            self.assertFalse(self.file.exists())
            self.file.write_text(json.dumps(dict(themeId="ice")), encoding="utf-8")
        finally:
            lock.unlock()
        QTest.qWait(180)
        self.assertFalse(self.settings._dirty or self.settings.saveFailed)
        restored = Appearance(self.file)
        self.assertEqual((restored.themeId, restored.compactRows), ("ice", True))

    def test_persistent_lock_stops_automatic_attempts_and_keeps_changes_for_retry(self):
        lock = QLockFile(str(self.file) + ".lock")
        self.assertTrue(lock.tryLock(0))
        try:
            self.settings.selectTheme("ice")
            self.settings._timer.setInterval(30)
            QTest.qWait(350)
            self.assertTrue(self.settings.saveFailed and self.settings._dirty)
            self.assertFalse(self.settings._timer.isActive() or self.file.exists())
        finally:
            lock.unlock()
        self.settings.save()
        self.assertEqual(Appearance(self.file).themeId, "ice")

    def test_account_gate_does_not_read_personal_settings_or_save_while_unverified(self):
        from unittest.mock import patch
        from desktop_account import DesktopSession
        with patch.object(Path, "read_text", side_effect=AssertionError("unexpected settings read")):
            style = Appearance(transient_language="ja-JP")
            self.assertEqual(style.language, "ja-JP")
            self.assertIsNone(style.path)
        self.settings.setOption("compactRows", True)
        with patch("desktop_account.probe", return_value=DesktopSession()):
            self.settings.save()
            self.assertFalse(self.file.exists())
            self.assertFalse(self.settings.exportFile(str(self.root / "export.json")))
            self.assertFalse((self.root / "export.json").exists())
        self.settings.save()
        self.assertTrue(self.file.exists())

    def test_language_persists_but_stays_out_of_theme_files(self):
        exported = self.root / "theme.json"
        for language in ("en-US", "ja-JP", "zh-TW", "zh-CN"):
            self.assertTrue(self.settings.setOption("language", language))
            self.settings.reset()
            self.settings.save()
            self.assertEqual(Appearance(self.file).language, language)
            self.assertTrue(self.settings.exportFile(str(exported)))
            data = json.loads(exported.read_text(encoding="utf-8"))
            self.assertNotIn("language", data["appearance"])
            data["appearance"]["language"] = "en-US"
            exported.write_text(json.dumps(data), encoding="utf-8")
            self.assertTrue(self.settings.importFile(str(exported)))
            self.assertEqual(self.settings.language, language)
        for bad in ("fr-FR", "", None, 3, False):
            self.assertFalse(self.settings.setOption("language", bad))
        self.file.write_text('{"language":"unknown"}', encoding="utf-8")
        self.assertEqual(Appearance(self.file).language, "zh-CN")

    def test_language_catalog_preserves_placeholders_and_covers_finder_and_settings(self):
        import re
        from string import Formatter
        from ui_strings import LABELS
        def fields(value):
            return sorted(name for _, name, _, _ in Formatter().parse(value) if name is not None)
        for key, pair in LABELS.items():
            for translation in pair:
                self.assertTrue(translation.strip(), key)
                self.assertEqual(fields(key), fields(translation), key)
                self.assertEqual(sorted(re.findall(r"%\d", key)), sorted(re.findall(r"%\d", translation)), key)
        ui = Path(__file__).parent / "ui"
        for name in ("FeatureSearch", "SettingsPage"):
            source = (ui / (name + ".qml")).read_text(encoding="utf-8")
            for value in re.findall(r'\b(?:title|summary|area|action):\s*"([^"]+)"', source):
                for part in value.split(" · "):
                    if re.search(r"[\u4e00-\u9fff]", part):
                        self.assertTrue(part in LABELS, part)
        for theme in THEMES:
            self.assertTrue(theme["name"] in LABELS, theme["name"])
            self.assertTrue(theme["description"] in LABELS, theme["description"])

    def test_language_status_and_untranslated_values(self):
        s = self.settings
        for language in ("en-US", "ja-JP"):
            s.setOption("language", language)
            for value in (r"C:\设置\常规.exe", "设置.exe", "简体中文", "繁體中文", "English", "日本語"):
                self.assertEqual(s.ui_text(value), value)
        self.assertEqual(s.ui_text("选择壁纸 · 自定义 · 烟黑紫"), "壁紙を選択 · カスタム · スモーク紫")
        self.assertEqual(s.localizedStatus("应用程序 · 显示 2 / 33 项 · 桌面记录共 67 条", "en-US"),
                         "Desktop apps · Showing 2 of 33 · Desktop records · 67")

    def test_language_queue_and_review_messages_preserve_raw_data(self):
        render = self.settings.localizedReview
        status = self.settings.localizedStatus
        app = "设置 · 文件 · %1 {name}"
        error = r"C:\临时\设置、文件；软件.exe · 文件"
        for language in ("zh-CN", "zh-TW", "en-US", "ja-JP"):
            for message in (f"正在卸载 · {app}", f"队列已暂停 · {app} · 登记已变化",
                            f"此目录与已安装软件「{app}」的路径重叠。"):
                self.assertIn(app, render(message, language))
            self.assertIn(app, status(f"残留审阅 · {app} · 31 个关联项", language))
            self.assertIn(app, status(f"1/3 · {app} · 预览第一层文件 · 本阶段已检查 1,200 次", language))
            for message in (error, "无法完整核验目录：" + error, "无法读取卸载队列。\n" + error):
                self.assertTrue(render(message, language).endswith(error))
        for message in (
            "已加入 12 项 · 2 项登记已变化", "原卸载器退出代码 3010。请重启 Windows 后核对清单。",
            "扫描已停止 · 已处理 1 / 3 组 · 1 组读取失败", "正在备份关联登记 · 2/3",
            "已取消 · 停在「核验归属和残留目录」 · 保留 3 项部分结果，仅供查看",
            "2 个可审阅目录 · 1 项诊断 · 2 条登记可分组备份 · 1 条孤立登记 · 部分目录内容预览",
            "备份成功 1 条，失败 1 条。 已停止，剩余 3 条未处理。",
            "当前用户 AppData中的应用全名、卸载登记的安装目录；卸载前已记录该目录",
        ):
            self.assertNotRegex(render(message, "en-US"), r"[\u4e00-\u9fff]", message)
            self.assertNotEqual(render(message, "ja-JP"), message)
            self.assertEqual(render(message, "zh-CN"), message)

    def test_language_catalog_covers_review_pages_and_saved_queue_states(self):
        import re
        from operations import TRACKED
        from ui_strings import LABELS
        from uninstall_queue import TERMINAL, RUNNING, WAITING
        self.assertFalse((TERMINAL | {RUNNING, WAITING}) - LABELS.keys())
        self.assertFalse(set(TRACKED.values()) - LABELS.keys())
        for page in ("UninstallQueuePage", "BatchResidualPage", "ResidualPage", "MaintenancePage",
                     "RescuePage", "RescueDrop", "VendorGuides", "ScanExplanation", "MsiPage", "LockReviewPage",
                     "HistoryPage", "SpaceAnalysisPage", "ConfigurationReview", "AdvancedEvidencePage", "VerificationDialog"):
            source = (Path(__file__).parent / "ui" / (page + ".qml")).read_text(encoding="utf-8")
            strings = re.findall(r'"([^"\n]*[\u4e00-\u9fff][^"\n]*)"', source)
            self.assertEqual(set(strings) - LABELS.keys(), set(), page)

    def test_language_space_preserves_raw_errors_amounts_and_snapshot_coverage(self):
        prefs = self.settings
        path = r"C:\测试 · 设置\数据 {size} %1"
        for lang in ("zh-TW", "en-US", "ja-JP"):
            def translated(key):
                return prefs.localized(key, lang)
            for prefix in ("扫描失败：", "无法读取快照历史：", "保存快照失败：", "无法对比快照：", "无法完整核验目录："):
                self.assertEqual(prefs.localizedSpace(prefix + path, lang), translated(prefix) + path)
            self.assertEqual(prefs.localizedStatus("已移入回收站：" + path, lang), translated("已移入回收站：") + path)
            summary = "已检查 5,123 项 · 文件大小合计 3.5 GiB · 按规则排除 4 项 · 已取消 · 部分结果"
            result = prefs.localizedSpace(summary, lang)
            self.assertIn(translated("已检查 {count} 项").format(count="5,123"), result)
            self.assertIn(translated("文件大小合计 {size}").format(size="3.5 GiB"), result)
            self.assertIn(translated("按规则排除 {count} 项").format(count=4), result)
            self.assertTrue(result.endswith(translated("部分结果")))
            coverage = prefs.localizedSpace("逻辑大小 · 历史：部分范围 · 跳过 2 项\n本次：完整范围 · 排除 3 项", lang)
            self.assertIn(translated("跳过 {count} 项").format(count=2), coverage)
            self.assertIn("\n" + translated("本次：") + translated("完整范围"), coverage)
            self.assertTrue(coverage.endswith(translated("排除 {count} 项").format(count=3)))
    def test_storage_review_includes_all_static_labels_and_scan_stages(self):
        import re
        from ui_strings import LABELS
        root = Path(__file__).parent
        for filename in ("ui/CacheReviewPage.qml", "ui/DesktopCleanupPage.qml", "ui/ModelFamilyDialog.qml",
                         "ui/WindowsStoragePane.qml","windows_storage.py","ui/PrivacyReviewPane.qml","privacy_review.py",
                         "ui/ScanPlanPane.qml","ui/ReminderSettings.qml","scan_reminders.py",
                         "ui/FolderActivityPage.qml","activity_engine.py","folder_activity.py"):
            source = (root / filename).read_text(encoding="utf-8")
            for value in re.findall(r'"([^"\n]+)"', source):
                if re.search(r"[\u4e00-\u9fff]", value):
                    self.assertTrue(value.replace(r"\n", "\n") in LABELS, (filename, value))
        for filename in ("CacheReview.cs", "DownloadReview.cs", "FileOrganizer.cs", "WindowsStorage.cs", "PrivacyReview.cs",
                         "InstallerReview.cs", "DuplicateReview.cs", "ModelReview.cs", "Bridge.cs"):
            source = (root / filename).read_text(encoding="utf-8")
            if filename == "Bridge.cs":
                source = source.split('action=="cache-scan"', 1)[-1].split('action=="cache-recycle"', 1)[0]
            for stage in re.findall(r'\.Begin\("([^"]+)"\)', source):
                if re.search(r"[\u4e00-\u9fff]", stage):
                    self.assertTrue(stage in LABELS, (filename, stage))

    def test_language_storage_counts_confirmations_and_errors_keep_data(self):
        from ui_strings import storage_text
        path = r"C:\设置 · 数据\目录 {count} %1"
        for lang in ("zh-TW", "en-US", "ja-JP"):
            def tr(key):
                return self.settings.localized(key, lang)
            def result(value):
                return self.settings.localizedStatus(value, lang)
            self.assertEqual(result("计算内容 SHA-256 · 本阶段已检查 1,234 次"),
                             tr("计算内容 SHA-256") + " · " + tr("本阶段已检查 {count} 次").format(count="1,234"))
            self.assertEqual(result("已读取 2 个磁盘 · 1,234 项 · 10.0 GiB · 1 个磁盘无法读取"),
                             tr("已读取 {drives} 个磁盘 · {count} 项 · {size}").format(
                                 drives=2, count="1,234", size="10.0 GiB") + " · " + tr("{count} 个磁盘无法读取").format(count=1))
            self.assertEqual(result("共发现 12 个重复文件路径"), tr("共发现 {count} 个重复文件路径").format(count=12))
            self.assertEqual(result("已清空 X: 的回收站。"), tr("已清空 {drive} 的回收站。").format(drive="X:"))
            self.assertEqual(result("Windows 无法读取（0x80004005）"), tr("Windows 无法读取（{code}）").format(code="0x80004005"))
            self.assertEqual(result("文档与数据 · 1 项 · 23.0 KB"), tr("{kind} · {count} 项 · {size}").format(
                kind=tr("文档与数据"), count=1, size="23.0 KB"))
            self.assertEqual(result("已移入回收站 3 个下载文件。请重新扫描查看剩余文件。"),
                             tr("已移入回收站 {count} 个下载文件。").format(count=3) + " " + tr("请重新扫描查看剩余文件。"))
            error = "文件或保护状态已变化，请重新扫描："
            self.assertEqual(storage_text(error + path, tr), tr(error) + path)
            partial = "已移入回收站 1 个项目。\n未完成：" + path + "\n[WinError 5] 拒绝访问"
            self.assertEqual(storage_text(partial, tr), tr("已移入回收站 {count} 个项目").format(count=1)
                             + "\n" + tr("未完成：") + path + "\n[WinError 5] 拒绝访问")
            self.assertEqual(self.settings.localizedSpace("已取消 · 停在「计算内容 SHA-256」 · 保留 2 项部分结果，仅供查看", lang),
                             " · ".join((tr("已取消"), tr("停在「{stage}」").format(stage=tr("计算内容 SHA-256")),
                                         tr("保留 {count} 项部分结果，仅供查看").format(count=2))))
            for key in ("已达检查上限，显示已完成核验的部分结果。", "有 {count} 个文件超过单次哈希上限。"):
                self.assertIn(tr(key).format(count=7),
                              result("已达检查上限，显示已完成核验的部分结果。 有 3 个项目未能核验。 有 7 个文件超过单次哈希上限。"))

    def test_language_history_preserves_paths_filenames_and_unrecognized_diagnostics(self):
        settings = self.settings
        path = r"C:\设置 · 失败\测试「%1」{name}.html"
        error = "原位置已有同名文件或目录，已停止恢复："
        for language in ("zh-TW", "en-US", "ja-JP"):
            def localize(message):
                return settings.localizedReview(message, language)
            self.assertEqual(localize(error + path), settings.localized(error, language) + path)
            self.assertIn(path, localize(f"文件「{path}」已存在。确认替换？"))
            self.assertEqual(localize("原卸载器退出代码 -5。" + path), "原卸载器退出代码 -5。" + path)
            self.assertIn("17", localize("有 17 条记录无法读取，已保留原文件。"))
            for outcome in ("卸载登记仍存在。", "卸载登记已不存在。"):
                text = localize("原卸载器退出代码 -5。" + outcome)
                self.assertIn("-5", text)
                self.assertTrue(text.endswith(settings.localized(outcome, language)))
            self.assertIn(settings.localized("部分完成", language).lower(),
                          settings.historyKeywords("回收残留", "部分完成"))

    def test_language_maintenance_preserves_owner_keyword_and_diagnostics(self):
        settings = self.settings
        name = "设置 · 文件。测试「定位」 · %1 {count}"
        match = f"数值名称匹配「{name}」。"
        scope = "系统 / 32 位"
        facts = f"登记指向的 EXE 不存在。路径仍在「{name}」的登记目录内。此登记为系统范围，改动会影响所有用户"
        summary = f"上次查找「{name}」· 17 条命中 · 检查 1,234 项 · 排除 10 项 · 跳过 2 项（链接或无法遍历）"
        for language in ("zh-CN", "zh-TW", "en-US", "ja-JP"):
            settings.setOption("language", language)
            tr = settings.ui_text
            self.assertEqual(settings.localizedMaintenance(scope, language), tr("系统") + " / " + tr("32 位"))
            self.assertIn(name, settings.localizedMaintenance(facts, language))
            self.assertIn(tr("此登记为系统范围，改动会影响所有用户"), settings.localizedMaintenance(facts, language))
            self.assertEqual(settings.localizedMaintenance(match, language), tr("数值名称匹配「{query}」。").format(query=name))
            self.assertEqual(settings.localizedMaintenance("external · " + name, language), "external · " + name)
            displayed = settings.localizedStatus(summary, language)
            self.assertIn(name, displayed)
            self.assertIn(tr("检查 {count} 项").format(count="1,234"), displayed)
        self.assertEqual(settings.localizedStatus("已备份驱动包 OEM13.inf", "en-US"), "Driver backed up · OEM13.inf")
        self.assertEqual(settings.localizedStatus("可处理 2 项 · 3 项可查看诊断 · 已略过 18 条正常图标登记", "en-US"),
                         "Actions available · 2 · Diagnostics · 3 · Valid icon entries skipped · 18")

    def test_language_rescue_msi_and_retry_keep_codes_and_paths(self):
        from operations import msi_outcome
        path = r"C:\设置 · 卸载 %1\检查 {code}.dll"
        first = "本机缓存未核实，Windows Installer 可能要求提供原安装源。"
        second = "安装登记未开放修改与修复。"
        for language in ("zh-CN", "zh-TW", "en-US", "ja-JP"):
            self.settings.setOption("language", language)
            tr = self.settings.ui_text
            show = lambda s: self.settings.localizedReview(s, language)
            self.assertEqual(show(first + " " + second), tr(first) + " " + tr(second))
            self.assertEqual(show("所选文件已不存在：" + path), tr("所选文件已不存在：") + path)
            self.assertEqual(show("Windows 报告 3 个占用进程。"), tr("Windows 报告 {count} 个占用进程。").format(count=3))
            self.assertEqual(show("卸载救援 · 找到 2 条关联登记"), tr("卸载救援 · 找到 {count} 条关联登记").format(count=2))
            self.assertEqual(show("MSI 诊断 · 已安装"), tr("MSI 诊断") + " · " + tr("已安装"))
            for template in ("功能组件读取不完整（{code}）。", "状态未确认（{code}）", "Windows Installer 无法读取产品范围（{code}）。"):
                self.assertEqual(show(template.format(code=1605)), tr(template).format(code=1605))
            for code in (1602, 1605, 1612, 1618, 1625, 1641, 3010, 9999):
                _, message = msi_outcome("msi-repair", dict(exitCode=code))
                rendered = show(message)
                if language in ("en-US", "ja-JP"):
                    self.assertNotEqual(rendered, message)
                if code != 1602:
                    self.assertIn(str(code), rendered)
            self.assertEqual(show("Windows Installer 返回 83（" + path + "）。"), "Windows Installer 返回 83（" + path + "）。")

    def image(self, name):
        path = self.root / name
        image = QImage(32, 24, QImage.Format_RGB32)
        image.fill(0xff216168)
        self.assertTrue(image.save(str(path)))
        return str(path)

    def test_wallpaper_legacy_scope_toggle_clear_and_restart(self):
        shared = self.image("共用 100% #1.png")
        local = self.image("仅此主题.webp")
        old = dict(themeId="ice", wallpaper=shared, wallpaperMode=1, wallpaperStrength=.35)
        self.file.write_text(json.dumps(old), encoding="utf-8")
        settings = Appearance(self.file)
        self.assertEqual(json.loads(self.file.read_text()), old)
        self.assertFalse(settings.themeWallpaperEnabled)
        self.assertEqual(Path(QUrl(settings.wallpaperSource).toLocalFile()), Path(shared))
        settings.setThemeWallpaperEnabled(True)
        self.assertEqual((settings.wallpaperMode, settings.wallpaperStrength), (1, .35))
        self.assertTrue(settings._use_wallpaper(local))
        settings.setOption("wallpaperMode", 2)
        settings.setOption("wallpaperStrength", .45)
        settings.setThemeWallpaperEnabled(False)
        self.assertEqual((settings.wallpaperName, settings.wallpaperMode, settings.wallpaperStrength),
                         (Path(shared).name, 1, .35))
        settings.save()
        restored = Appearance(self.file)
        restored.setThemeWallpaperEnabled(True)
        self.assertEqual((restored.wallpaperName, restored.wallpaperMode, restored.wallpaperStrength),
                         (Path(local).name, 2, .45))
        restored.setOption("wallpaper", "")
        restored.save()
        again = Appearance(self.file)
        self.assertTrue(again.themeWallpaperEnabled)
        self.assertEqual(again.wallpaperSource, "")
        again.selectTheme("sand")
        self.assertEqual(again.wallpaperName, Path(shared).name)
        self.assertTrue(Path(local).exists())

    def test_wallpaper_custom_bases_are_independent_of_presets(self):
        settings = self.settings
        settings.setThemeWallpaperEnabled(True)
        self.assertTrue(settings._use_wallpaper(self.image("烟黑紫.jpg")))
        settings.setPrimaryColor("#112233")
        self.assertEqual(settings.wallpaperName, "烟黑紫.jpg")
        self.assertTrue(settings._use_wallpaper(self.image("自定义.jpeg")))
        settings.selectCustomBase("sand")
        self.assertFalse(settings.themeWallpaperEnabled)
        self.assertEqual(settings.wallpaperSource, "")
        settings.setThemeWallpaperEnabled(True)
        settings.setOption("wallpaperStrength", .07)
        settings.selectTheme("smoke")
        self.assertEqual(settings.wallpaperName, "烟黑紫.jpg")
        settings.setGlowColor("#612233")
        self.assertEqual(settings.wallpaperName, "自定义.jpeg")
        settings.save()
        restored = Appearance(self.file)
        self.assertEqual(restored.wallpaperName, "自定义.jpeg")
        restored.selectCustomBase("sand")
        self.assertEqual(restored.wallpaperStrength, .07)
        restored.selectTheme("sand")
        self.assertFalse(restored.themeWallpaperEnabled)
        self.assertEqual(restored.wallpaperStrength, .28)
        restored.reset()
        restored.save()
        self.assertEqual(json.loads(self.file.read_text())["themeWallpapers"], {})

    def test_wallpaper_is_local_and_theme_import_cannot_replace_it(self):
        settings = self.settings
        settings._use_wallpaper(self.image("private.png"))
        settings.setThemeWallpaperEnabled(True)
        settings._use_wallpaper(self.image("private-override.png"))
        settings.setOption("wallpaperMode", 2)
        export = self.root / "theme.json"
        self.assertTrue(settings.exportFile(str(export)))
        text = export.read_text(encoding="utf-8")
        self.assertNotIn("wallpaper", text.casefold())
        self.assertNotIn("private", text)
        doc = json.loads(text)
        doc["appearance"].update(wallpaper="C:/Other.png", themeWallpapers={}, wallpaperMode=1, wallpaperStrength=0)
        export.write_text(json.dumps(doc), encoding="utf-8")
        self.assertTrue(settings.importFile(str(export)))
        self.assertEqual((settings.wallpaperName, settings.wallpaperMode), ("private-override.png", 2))
        settings.setThemeWallpaperEnabled(False)
        self.assertEqual((settings.wallpaperName, settings.wallpaperMode, settings.wallpaperStrength),
                         ("private.png", 0, .28))

    def test_wallpaper_missing_corrupt_and_unsupported_profiles(self):
        shared = self.image("可用.png")
        missing = str(self.root / "已移动.png")
        profile = dict(enabled=True, wallpaper=missing, wallpaperMode=2, wallpaperStrength=.2)
        self.file.write_text(json.dumps(dict(wallpaper=shared, themeWallpapers=dict(
            smoke=profile, ice=dict(profile, wallpaperMode=True), sand=dict(profile, wallpaper="https://example.org/a.png"),
            other=profile, jade=dict(profile, enabled="yes")))), encoding="utf-8")
        settings = Appearance(self.file)
        self.assertEqual(settings.wallpaperSource, "")
        self.assertTrue(settings.wallpaperIssue)
        self.assertEqual(settings.wallpaperName, "已移动.png")
        settings.setOption("wallpaper", "")
        self.assertEqual(settings.wallpaperIssue, "")
        settings.selectTheme("ice")
        self.assertEqual(settings.wallpaperName, "可用.png")
        bad = self.root / "bad.jpg"
        bad.write_bytes(b"not an image")
        self.assertFalse(settings._use_wallpaper(str(bad)))
        self.assertEqual(settings.wallpaperName, "可用.png")
        self.assertIn("未更换", settings.wallpaperIssue)
        settings.selectTheme("sand")
        self.assertEqual(settings.wallpaperIssue, "")
        self.assertEqual(settings.wallpaperName, "可用.png")
        self.assertFalse(settings.setOption("themeWallpapers", {}))
        settings.save()
        self.assertEqual(list(json.loads(self.file.read_text(encoding="utf-8"))["themeWallpapers"]), ["smoke"])

    def test_wallpaper_changes_do_not_reopen_images_on_each_slider_tick(self):
        self.settings._use_wallpaper(self.image("背景.png"))
        original = self.settings.wallpaperSource
        self.assertTrue(original)
        with patch.object(self.settings, "_check_image") as check:
            for i in range(20):
                self.settings.setOption("wallpaperStrength", i / 100)
                self.assertEqual(self.settings.wallpaperSource, original)
            check.assert_not_called()
        self.settings._use_wallpaper(self.image("替换.png"))
        self.settings.wallpaperLoadFailed(original)
        self.assertTrue(self.settings.wallpaperSource)
        self.settings.wallpaperLoadFailed(self.settings.wallpaperSource)
        self.assertEqual(self.settings.wallpaperSource, "")
        self.assertTrue(self.settings.wallpaperIssue)

    def test_every_preset_updates_palette_and_persists(self):
        for theme in THEMES:
            self.settings.selectTheme(theme['id']);self.settings.save()
            restored=Appearance(self.file)
            self.assertEqual(restored.accentColor,theme['accent'].upper())
            self.assertEqual(restored.primaryColor,theme['accent'].upper())
            self.assertFalse(restored.primaryCustomized)
            self.assertEqual(restored.palette['panel'],theme['panel'])

    def test_custom_settings_round_trip(self):
        for key,value in dict(accentColor='#aabbcc',windowOpacity=.82,glassOpacity=.73,glowStrength=.3,animationsEnabled=False,compactRows=True,backdropEnabled=False).items():
            self.assertTrue(self.settings.setOption(key,value))
        self.settings.save();restored=Appearance(self.file)
        self.assertEqual(restored.themeId, "custom")
        self.assertEqual(restored.accentColor,'#AABBCC')
        self.assertEqual(restored.primaryColor,'#B66BFF')
        self.assertFalse(restored.glowFollowsPrimary)
        self.assertEqual(restored.windowOpacity,.82)
        self.assertEqual(restored.glassOpacity,.73)
        self.assertEqual(restored.glowStrength,.3)
        self.assertFalse(restored.animationsEnabled)
        self.assertTrue(restored.compactRows)

    def test_effect_switches_preserve_independent_strengths(self):
        self.settings.setOption("animationsEnabled", True)
        self.settings.setOption("motionStrength", .56)
        self.settings.setOption("glowStrength", .24)
        self.settings.setOption("glowEnabled", False)
        self.assertEqual((self.settings.motionScale, self.settings.glowLevel), (.56, 0))
        self.settings.setOption("animationsEnabled", False)
        self.settings.setOption("glowEnabled", True)
        self.assertEqual((self.settings.motionScale, self.settings.glowLevel), (0, .24))
        self.settings.save()
        restored = Appearance(self.file)
        self.assertEqual((restored.motionStrength, restored.glowStrength), (.56, .24))
        self.assertEqual((restored.motionScale, restored.glowLevel), (0, .24))
        restored.setOption("animationsEnabled", True)
        self.assertEqual(restored.motionScale, .56)

    def test_legacy_appearance_and_system_default(self):
        with patch("appearance.system_animations", return_value=False):
            self.assertEqual(Appearance(self.file).motionScale, 0)
            self.file.write_text(json.dumps({"animationsEnabled": True, "glowStrength": .32}), encoding="utf-8")
            settings = Appearance(self.file)
        self.assertEqual((settings.motionScale, settings.glowLevel), (1, .32))

    def test_primary_color_saved_and_reset_for_each_theme(self):
        self.assertTrue(self.settings.setPrimaryColor("#e48761"))
        self.assertEqual((self.settings.themeId, self.settings.baseThemeId), ("custom", "smoke"))
        self.assertEqual(self.settings.accentColor, "#E48761")
        self.assertTrue(self.settings.glowFollowsPrimary)
        self.settings.selectTheme("jade")
        self.assertTrue(self.settings.setPrimaryColor("#41a7df"))
        self.settings.setGlowColor("#E99ABF")
        self.settings.save()
        restored = Appearance(self.file)
        self.assertEqual((restored.themeId, restored.baseThemeId), ("custom", "jade"))
        self.assertEqual((restored.primaryColor, restored.accentColor), ("#41A7DF", "#E99ABF"))
        self.assertFalse(restored.glowFollowsPrimary)
        self.assertTrue(restored.primaryCustomized)
        self.assertFalse(restored.setPrimaryColor("invalid"))
        self.assertFalse(restored.setOption("primaryColors", {"unknown": "#123456"}))
        restored.resetPrimaryColor()
        restored.save()
        self.assertEqual((restored.primaryColor, restored.accentColor), ("#6BDCC0", "#E99ABF"))
        self.assertFalse(restored.primaryCustomized)
        restored.selectTheme("smoke")
        self.assertEqual((restored.primaryColor, restored.accentColor), ("#B66BFF", "#B66BFF"))
        restored.selectTheme("custom")
        restored.selectCustomBase("smoke")
        self.assertEqual((restored.primaryColor, restored.accentColor), ("#E48761", "#E48761"))
        self.assertEqual(restored.primaryColors, {"smoke": "#E48761"})

    def test_custom_glow_can_be_held_and_recoupled(self):
        self.settings.selectTheme("sand")
        self.assertTrue(self.settings.setPrimaryColor("#9C4F17"))
        self.assertTrue(self.settings.palette["light"])
        self.settings.setGlowFollowsPrimary(False)
        self.settings.setPrimaryColor("#136B42")
        self.assertFalse(self.settings.glowFollowsPrimary)
        self.assertEqual(self.settings.accentColor, "#9C4F17")
        self.assertTrue(self.settings.setGlowColor("#B72680"))
        self.assertEqual(self.settings.primaryColor, "#136B42")
        self.settings.selectTheme("sand")
        self.assertEqual((self.settings.primaryColor, self.settings.accentColor), ("#216168", "#216168"))
        self.settings.selectTheme("custom")
        self.assertEqual((self.settings.primaryColor, self.settings.accentColor), ("#136B42", "#B72680"))
        self.settings.setGlowFollowsPrimary(True)
        self.settings.setPrimaryColor("#3D4DB6")
        self.assertTrue(self.settings.glowFollowsPrimary)
        self.assertEqual(self.settings.accentColor, "#3D4DB6")

    def test_legacy_custom_color_is_restored_in_preferences_and_import(self):
        legacy = {"themeId": "jade", "accentColor": "#e48761"}
        self.file.write_text(json.dumps(legacy), encoding="utf-8")
        restored = Appearance(self.file)
        self.assertEqual((restored.themeId, restored.baseThemeId), ("custom", "jade"))
        self.assertEqual((restored.primaryColor, restored.accentColor), ("#E48761", "#E48761"))
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), legacy)
        self.settings.setPrimaryColor("#5A99FF")
        export = self.root / "legacy-theme.json"
        export.write_text(json.dumps(dict(format="ClearSweep.Appearance", version=1, appearance=legacy)),
                          encoding="utf-8")
        self.assertTrue(self.settings.importFile(str(export)))
        self.assertEqual(self.settings.primaryColors, {"smoke": "#5A99FF", "jade": "#E48761"})
        self.assertEqual((self.settings.primaryColor, self.settings.accentColor), ("#E48761", "#E48761"))

    def test_previous_color_profiles_migrate_out_of_presets(self):
        data = dict(themeId="jade", primaryColors={"smoke": "#AA381A", "jade": "#347ED1"}, accentColor="#E77A60")
        self.file.write_text(json.dumps(data), encoding="utf-8")
        migrated = Appearance(self.file)
        self.assertEqual((migrated.themeId, migrated.baseThemeId), ("custom", "jade"))
        self.assertEqual((migrated.primaryColor, migrated.accentColor), ("#347ED1", "#E77A60"))
        self.assertFalse(migrated.glowFollowsPrimary)
        migrated.selectTheme("jade")
        self.assertEqual((migrated.primaryColor, migrated.accentColor), ("#6BDCC0", "#6BDCC0"))
        migrated.selectTheme("custom")
        migrated.selectCustomBase("smoke")
        self.assertEqual((migrated.primaryColor, migrated.accentColor), ("#AA381A", "#AA381A"))
        self.assertTrue(migrated.glowFollowsPrimary)
        data["accentColor"] = "#6BDCC0"
        self.file.write_text(json.dumps(data), encoding="utf-8")
        following = Appearance(self.file)
        self.assertTrue(following.glowFollowsPrimary)
        self.assertEqual(following.accentColor, "#347ED1")

    def test_inactive_legacy_color_remains_available(self):
        self.file.write_text(json.dumps(dict(themeId="ice", primaryColors={"jade": "#F58730"},
                                             accentColor="#76BAFF")), encoding="utf-8")
        migrated = Appearance(self.file)
        self.assertEqual((migrated.themeId, migrated.primaryColor), ("ice", "#76BAFF"))
        migrated.selectTheme("custom")
        self.assertEqual((migrated.baseThemeId, migrated.primaryColor), ("jade", "#F58730"))

    def test_all_themes_keep_readable_ink_without_changing_primary_glow_or_wallpaper(self):
        def contrast(a,b):
            a,b = _luminance(a)+.05, _luminance(b)+.05
            return max(a,b)/min(a,b)
        s = self.settings
        image = self.image("背景.png")
        s.setOption("wallpaper",image)
        for theme in THEMES:
            s.selectTheme(theme["id"])
            for primary in (theme["accent"], theme["panel"], "#888888"):
                s.setPrimaryColor(primary)
                s.setGlowColor(theme["sidebar"])
                for opacity in (.65,.91,1.0):
                    s.setOption("glassOpacity",opacity)
                    previous = -1
                    for strength in (0,.10,.28,.55):
                        s.setOption("wallpaperStrength",strength)
                        with self.subTest(theme=theme["id"],glass=opacity,strength=strength,primary=primary):
                            surface = s._reading_surface()[0]
                            palette = s.palette
                            for ink in (palette["text"], palette["muted"], palette["success"],
                                        palette["warning"], s.primaryForeground):
                                for background in (surface,theme["panel"],theme["sidebar"],theme["background"]):
                                    self.assertGreaterEqual(contrast(ink,background),4.5,(ink,background))
                            self.assertGreaterEqual(contrast(primary,s.primarySelectionText),4.5)
                            self.assertEqual((s.primaryColor,s.accentColor,s.wallpaperStrength,s.glassOpacity),
                                             (primary,theme["sidebar"],strength,opacity))
                            effective = strength * (1-s.wallpaperShade)
                            self.assertGreater(effective,previous)
                            previous = effective
        s.setOption("wallpaper","")
        self.assertEqual(s.wallpaperShade,0)
        self.assertEqual(s.wallpaperStrength,.55)

    def test_low_contrast_custom_primary_keeps_controls_visible(self):
        for theme, color in (("smoke", "#101013"), ("sand", "#F3EBDE")):
            with self.subTest(theme=theme):
                self.settings.selectTheme(theme)
                self.assertTrue(self.settings.setPrimaryColor(color))
                self.assertEqual(self.settings.primaryColor, color)
                foreground = _luminance(self.settings.primaryForeground) + .05
                surface = _luminance(self.settings.palette["panel"]) + .05
                self.assertGreaterEqual(max(foreground, surface) / min(foreground, surface), 4.5)
        self.settings.setPrimaryColor("#00FF00")
        self.assertEqual(self.settings.primarySelectionText, "#000000")

    def test_button_shape_validation_and_theme_round_trip(self):
        self.assertEqual((self.settings.buttonShape, self.settings.buttonCornerStrength), ("rounded", .42))
        self.assertFalse(self.settings.setOption("buttonShape", "triangle"))
        self.assertFalse(self.settings.setOption("buttonCornerStrength", True))
        self.assertTrue(self.settings.setOption("buttonShape", "bevel"))
        self.assertTrue(self.settings.setOption("buttonCornerStrength", .76))
        self.settings.save()
        restored = Appearance(self.file)
        self.assertEqual((restored.buttonShape, restored.buttonCornerStrength), ("bevel", .76))
        exported = self.root / "button-appearance.json"
        self.assertTrue(restored.exportFile(str(exported)))
        restored.reset()
        self.assertEqual((restored.buttonShape, restored.buttonCornerStrength), ("rounded", .42))
        self.assertTrue(restored.importFile(str(exported)))
        self.assertEqual((restored.buttonShape, restored.buttonCornerStrength), ("bevel", .76))

    def test_press_light_speed_and_grid_strength_round_trip(self):
        self.assertEqual((self.settings.pressLightSpeed, self.settings.dotGridStrength), (1, 1.2))
        self.assertFalse(self.settings.setOption("pressLightSpeed", float("inf")))
        self.assertTrue(self.settings.setOption("pressLightSpeed", 1.65))
        self.assertTrue(self.settings.setOption("dotGridStrength", 0))
        self.settings.save()
        restored = Appearance(self.file)
        self.assertEqual((restored.pressLightSpeed, restored.dotGridStrength), (1.65, 0))
        self.assertEqual(restored.glowLevel, .7)
        restored.reset()
        self.assertEqual((restored.pressLightSpeed, restored.dotGridStrength), (1, 1.2))
        self.assertTrue(restored.setOption("dotGridStrength", 1.65))
        self.assertEqual(restored.dotGridStrength, 1.5)
        self.file.write_text(json.dumps({"dotGridStrength": 1.0}), encoding="utf-8")
        self.assertEqual(Appearance(self.file).dotGridStrength, 1)

    def test_invalid_types_and_nonfinite_numbers_rejected(self):
        for key,value in [('accentColor','red'),('accentColor','#00000000'),('themeId',[]),('windowOpacity',True),('glowStrength',float('nan')),('glowStrength',float('inf')),('animationsEnabled','false'),('uninstall','anything')]:
            self.assertFalse(self.settings.setOption(key,value),(key,value))
        self.assertEqual(self.settings.accentColor,'#B66BFF')

    def test_opacity_has_readable_lower_limit(self):
        self.settings.setOption('windowOpacity',.05)
        self.assertEqual(self.settings.windowOpacity,.75)
        self.settings.setOption('glassOpacity',2)
        self.assertEqual(self.settings.glassOpacity,1)

    def test_bad_settings_file_is_not_overwritten_on_load(self):
        self.file.write_text('{broken',encoding='utf-8')
        loaded=Appearance(self.file);loaded.save()
        self.assertEqual(loaded.themeId,'smoke')
        self.assertEqual(self.file.read_text(encoding='utf-8'),'{broken')

    def test_import_failure_is_atomic(self):
        incoming=self.root/'bad.json'
        incoming.write_text(json.dumps(dict(format='ClearSweep.Appearance',version=1,appearance=dict(accentColor='#112233',animationsEnabled='yes'))),encoding='utf-8')
        self.assertFalse(self.settings.importFile(str(incoming)))
        self.assertEqual(self.settings.accentColor,'#B66BFF')
        self.assertFalse(self.file.exists())

    def test_export_import_round_trip_excludes_geometry(self):
        self.settings.setPrimaryColor("#E48761")
        self.settings.selectTheme('jade');self.settings.setOption('glowStrength',.36)
        self.settings.setPrimaryColor("#41A7DF")
        self.settings.setOption("accentColor", "#E99ABF")
        self.settings._values['windowGeometry']=dict(x=90000,y=90000,width=1200,height=800)
        export=self.root/'theme.json'
        self.assertTrue(self.settings.exportFile(str(export)))
        blob=json.loads(export.read_text(encoding='utf-8'))
        self.assertEqual(blob["version"], 2)
        self.assertNotIn('windowGeometry',blob['appearance'])
        self.settings.reset()
        self.assertTrue(self.settings.importFile(str(export)))
        self.assertEqual((self.settings.themeId, self.settings.baseThemeId), ("custom", "jade"))
        self.assertEqual(self.settings.glowStrength,.36)
        self.assertEqual((self.settings.primaryColor, self.settings.accentColor), ("#41A7DF", "#E99ABF"))
        self.assertEqual(self.settings.primaryColors, {"smoke": "#E48761", "jade": "#41A7DF"})

    def test_incompatible_theme_and_oversized_file_rejected(self):
        incoming=self.root/'bad.json'
        incoming.write_text(json.dumps(dict(format='ClearSweep.Appearance',version=3,appearance=dict(themeId='jade'))),encoding='utf-8')
        self.assertFalse(self.settings.importFile(str(incoming)))
        incoming.write_text(' '*65537,encoding='utf-8')
        self.assertFalse(self.settings.importFile(str(incoming)))

    def test_reset_preserves_window_position_and_general_settings(self):
        geometry=dict(x=20,y=30,width=1200,height=800)
        self.settings._values['windowGeometry']=geometry
        self.settings.setOption("language","zh-TW")
        self.settings.setOption("compactRows",True)
        self.settings.selectTheme('rose');self.settings.reset()
        self.assertEqual(self.settings.themeId,'smoke')
        self.assertEqual(self.settings.windowOpacity,1)
        self.assertEqual(self.settings._values['windowGeometry'],geometry)
        self.assertEqual(self.settings.language,"zh-TW")
        self.assertTrue(self.settings.compactRows)

    def test_save_error_keeps_settings_for_retry(self):
        occupied=self.root/'not-a-folder';occupied.write_text('data')
        loaded=Appearance(occupied/'settings.json')
        loaded.selectTheme('ice');loaded.save()
        self.assertIn('保存失败',loaded.saveMessage)
        self.assertTrue(loaded._dirty)
        self.assertEqual(loaded.themeId,'ice')

    def test_first_launch_centers_inside_one_of_two_monitors(self):
        for screen in [QRect(0,0,1920,1040),QRect(1920,0,1920,1040),QRect(-1600,120,1600,860)]:
            rectangle=fit_window({},screen)
            self.assertTrue(screen.contains(rectangle))
            self.assertLessEqual(abs(rectangle.center().x()-screen.center().x()),1)

    def test_straddled_saved_window_is_clamped_to_selected_monitor(self):
        screen=QRect(1920,0,1920,1040)
        rectangle=fit_window(dict(x=1400,y=100,width=1380,height=860),screen)
        self.assertTrue(screen.contains(rectangle))
        self.assertGreater(rectangle.x(),1920)

    def test_small_work_area_and_disconnected_monitor(self):
        screen=QRect(0,0,1024,720)
        rectangle=fit_window(dict(x=90000,y=90000,width=1380,height=860),screen)
        self.assertTrue(screen.contains(rectangle))
        self.assertLessEqual(rectangle.width(),1000)
        self.assertLessEqual(rectangle.height(),696)


if __name__=='__main__':unittest.main(verbosity=2)
