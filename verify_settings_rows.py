"""Exercise all six Qt settings sections and their controls at desktop sizes."""
import json
from pathlib import Path
import sys

from PySide6.QtCore import QObject, QPointF, QUrl, Qt
from PySide6.QtGui import QColor, QFont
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
    settings.reset()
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

    def reveal(item):
        scroll = find("appearanceSettingsScroll").property("contentItem")
        center = item.mapToItem(scroll, QPointF(0, item.height() / 2)).y()
        maximum = max(0, scroll.property("contentHeight") - scroll.height())
        scroll.setProperty("contentY", max(0, min(maximum, scroll.property("contentY") + center - scroll.height() / 2)))
        QTest.qWait(60)

    def click(item):
        point = midpoint(item)
        assert 0 <= point.x() < window.width() and 0 <= point.y() < window.height(), (item.objectName(), point)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(55)

    def enter_hex(field, value):
        click(field)
        QTest.keyClick(window, Qt.Key_A, Qt.ControlModifier)
        for character in value:
            QTest.keyClick(window, Qt.Key(ord(character)))
        QTest.keyClick(window, Qt.Key_Return)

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

    def check_primary_color(width):
        field = find("primaryColorInput")
        reset = find("resetPrimaryColor")
        preset_card, custom_card = find("theme-smoke"), find("theme-custom")
        assert not reset.isEnabled()
        reveal(field)
        enter_hex(field, "#E48761")
        assert settings.themeId == "custom" and settings.baseThemeId == "smoke"
        assert custom_card.property("selected") and not preset_card.property("selected")
        assert preset_card.property("cardAccent") == QColor("#B66BFF")
        assert settings.primaryColor == "#E48761", field.property("text")
        assert reset.isEnabled()
        assert settings.accentColor == "#E48761" and settings.glowFollowsPrimary
        assert find("navPage3Icon").property("ink") == QColor("#E48761")
        glow_field = find("accentColorInput")
        reveal(glow_field)
        enter_hex(glow_field, "#52B3EC")
        assert settings.accentColor == "#52B3EC" and not settings.glowFollowsPrimary
        assert find("navPage3Rim").property("tint") == QColor("#52B3EC")
        assert find("navPage3Icon").property("ink") == QColor("#E48761")
        assert window.grabWindow().save(str(output / f"theme-primary-{width}.png"))

        swatch = find("primaryColorSwatch")
        reveal(swatch)
        click(swatch)
        picker = window.findChild(QObject, "accentColorPicker")
        assert picker.property("visible") and picker.property("primary")
        wheel = find("colorWheel")
        assert wheel.hasActiveFocus(), "The color wheel should receive keyboard focus when opened"
        picker_hex = find("colorPickerHex")
        assert picker_hex.property("text") == "#E48761"
        radius = wheel.property("radius")

        def wheel_point(horizontal, vertical):
            return wheel.mapToScene(QPointF(wheel.width() / 2 + radius * horizontal,
                                          wheel.height() / 2 + radius * vertical)).toPoint()

        point = wheel_point(-.40, .55)
        sample = window.grabWindow()
        scale = sample.devicePixelRatio()
        shade = sample.pixelColor(round(point.x() * scale), round(point.y() * scale))
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        picked = QColor(settings.primaryColor)
        assert max(abs(a - b) for a, b in zip(shade.getRgb()[:3], picked.getRgb()[:3])) <= 8, (shade.name(), picked.name())
        assert picker_hex.property("text") == settings.primaryColor
        assert settings.accentColor == "#52B3EC"
        assert window.grabWindow().save(str(output / f"color-wheel-{width}.png"))

        QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, point)
        edge = wheel_point(.82, -.82)
        QTest.mouseMove(window, edge, 40)
        assert settings.primaryColor != picked.name().upper(), "Dragging should update the color before release"
        assert wheel.property("saturation") == 1, "Dragging beyond the circle should clamp at the rim"
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, edge)
        previous = settings.primaryColor
        QTest.keyClick(window, Qt.Key_Right)
        assert settings.primaryColor != previous

        slider = find("colorBrightnessSlider")
        for x, level in ((1, 0), (slider.width() - 1, 1)):
            at = slider.mapToScene(QPointF(x, slider.height() / 2)).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, at)
            assert picker.property("brightness") == level
            assert QColor(settings.primaryColor).value() == 255 * level
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, wheel_point(0, 0))
        assert settings.primaryColor == "#FFFFFF"
        enter_hex(picker_hex, "#102A4D")
        assert settings.primaryColor == "#102A4D"
        enter_hex(picker_hex, "#11223344")
        assert picker_hex.property("invalid") and settings.primaryColor == "#102A4D"
        click(find("colorPreset-jade"))
        assert settings.primaryColor == "#6BDCC0" and not picker_hex.property("invalid")
        assert settings.accentColor == "#52B3EC"
        settings.save()
        restored = Appearance(settings.path)
        assert (restored.primaryColor, restored.accentColor) == ("#6BDCC0", "#52B3EC")
        if width == 1280:
            click(find("colorPickerDone"))
        else:
            QTest.keyClick(window, Qt.Key_Escape)
            QTest.qWait(100)
        assert not picker.property("visible")

        reveal(preset_card)
        click(preset_card)
        assert (settings.themeId, settings.primaryColor, settings.accentColor) == ("smoke", "#B66BFF", "#B66BFF")
        reveal(custom_card)
        click(custom_card)
        assert (settings.themeId, settings.primaryColor, settings.accentColor) == ("custom", "#6BDCC0", "#52B3EC")

        base = find("customBaseThemePicker")
        if width == 1280:
            for identity, primary, glow in (("jade", "#6BDCC0", "#6BDCC0"), ("smoke", "#6BDCC0", "#52B3EC")):
                reveal(base)
                click(base)
                popup = window.findChild(QObject, "customBaseThemePopup")
                assert popup.property("visible")
                item = find("customBase-" + identity)
                assert window.grabWindow().save(str(output / f"custom-base-{identity}.png"))
                click(item)
                actual = settings.baseThemeId, settings.primaryColor, settings.accentColor
                assert actual == (identity, primary, glow), (actual, identity, base.property("currentIndex"))

        reveal(reset)
        click(reset)
        assert settings.primaryColor == "#B66BFF" and settings.accentColor == "#52B3EC"
        assert not reset.isEnabled() and field.property("text") == "#B66BFF"
        follow = find("glowFollowsPrimarySwitch")
        reveal(follow)
        click(follow)
        assert settings.glowFollowsPrimary and settings.accentColor == "#B66BFF"
        reveal(preset_card)
        click(preset_card)
        assert settings.themeId == "smoke"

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
                check_primary_color(width)
                reveal(find("interfaceOptionsPanel"))
                positions = [
                    check_switch("motionSettingRow", "animationsSwitch", "animationsEnabled"),
                    check_switch("glowSettingRow", "glowEnabledSwitch", "glowEnabled"),
                ]
                assert max(positions) - min(positions) < .5, positions
                assert window.grabWindow().save(str(output / f"switches-{width}.png"))
                settings.setOption("animationsEnabled", True)
                settings.setOption("glowEnabled", True)
                for slider_name, strength, share in (
                    ("motionStrengthSlider", "motionStrength", .64),
                    ("glowStrengthSlider", "glowStrength", .36),
                ):
                    slider = find(slider_name)
                    point = slider.mapToScene(QPointF(slider.width() * share, slider.height() / 2)).toPoint()
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
                    assert abs(getattr(settings, strength) - share) < .07
                speed = find("pressLightSpeedSlider")
                reveal(speed)
                point = speed.mapToScene(QPointF(speed.width()*.63,speed.height()/2)).toPoint()
                QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point)
                assert 1.35 <= settings.pressLightSpeed <= 1.55
                dots = find("dotGridStrengthSlider")
                assert dots.property("to") == 1.5
                reveal(dots)
                point = dots.mapToScene(QPointF(1,dots.height()/2)).toPoint()
                QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point)
                assert settings.dotGridStrength == 0
                preview = find("appearancePreviewButton")
                reveal(preview)
                click(preview)
                pulse = find("appearancePreviewButtonClickLight")
                assert pulse.isVisible(), "Preview glow should respond to the button"
                assert abs(pulse.property("timeScale") - 1/settings.pressLightSpeed) < .001
                grid = next(item for item in visual_items(pulse) if item.objectName()=="completionPixelSweep")
                assert not grid.isVisible() and grid.property("gridLevel")==0, "Dots off should preserve the other click effects"
                if width == 1280:
                    settings.setOption("dotGridStrength",.65)
                    assert grid.isVisible() and abs(grid.property("gridLevel")-.65) < .001
                    settings.setOption("pressLightSpeed",.5)
                    click(preview)
                    QTest.qWait(90)
                    slow_phase = pulse.property("rimPhase")
                    settings.setOption("pressLightSpeed",2)
                    click(preview)
                    QTest.qWait(90)
                    assert pulse.property("rimPhase") > slow_phase+.15, "Faster playback should advance the actual sweep"
                settings.setOption("animationsEnabled", False)
                assert not pulse.isVisible(), "Disabling motion must stop the active glow sweep"
                assert settings.glowLevel > 0, "Static glow is independently enabled"
                settings.setOption("pressLightSpeed",1)
                settings.setOption("dotGridStrength",1.2)

                reveal(find("buttonAppearancePanel"))
                corner = find("buttonCornerStrengthSlider")
                for shape, expected_enabled in (("square",False),("capsule",False),("bevel",True),("rounded",True)):
                    click(find("buttonShape-" + shape))
                    assert settings.buttonShape == shape and corner.isEnabled() == expected_enabled
                    assert preview.property("buttonShape") == shape
                    assert find("navPage3").property("buttonShape") == shape
                    if shape in ("square","capsule"):
                        expected = 0 if shape == "square" else preview.height()/2
                        assert abs(preview.property("cornerRadius")-expected) < .1
                    if width == 1280 and shape in ("bevel","capsule"):
                        assert window.grabWindow().save(str(output / f"button-shape-{shape}.png"))
                starting_radius = preview.property("cornerRadius")
                point = corner.mapToScene(QPointF(corner.width()*.81,corner.height()/2)).toPoint()
                QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point)
                assert settings.buttonCornerStrength >= .75
                assert preview.property("cornerRadius") > starting_radius
                assert find("navPage3").property("cornerRadius") > starting_radius
                settings.setOption("buttonCornerStrength",.42)
                reveal(find("softLightSwitch"))
                check_switch("softLightSettingRow", "softLightSwitch", "backdropEnabled")
        reports.append({"size": [width, height], "sections": list(sections)})
    assert not warnings, warnings
    settings.save()
    window.close()
    report = {"devicePixelRatio": app.primaryScreen().devicePixelRatio(), "windows": reports,
              "primaryColorVerified": True, "colorWheelVerified": True}
    (output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
