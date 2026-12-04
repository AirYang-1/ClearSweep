import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: page
    objectName: "appearanceSettingsScroll"
    contentWidth: availableWidth
    rightPadding: 8
    clip: true
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical.policy: ScrollBar.AsNeeded

    function applyColor(primary, value) {
        return primary ? appearance.setPrimaryColor(value) : appearance.setOption("accentColor", value)
    }

    component Heading: Text {
        Layout.fillWidth: true
        color: appearance.palette.text
        font.pixelSize: Math.round(14 * appearance.fontScale)
        font.weight: Font.DemiBold
        textFormat: Text.PlainText
    }

    component ControlLabel: Text {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        color: appearance.palette.text
        font.pixelSize: Math.round(13 * appearance.fontScale)
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }

    component Panel: GlassPanel {
        id: panel
        default property alias rows: body.data
        Layout.fillWidth: true
        radius: 12
        implicitHeight: body.implicitHeight + 24
        data: ColumnLayout {
            id: body
            anchors.fill: parent
            anchors.margins: 12
            anchors.leftMargin: 15
            anchors.rightMargin: 15
            spacing: 4
        }
    }

    component Separator: Rectangle {
        Layout.fillWidth: true
        implicitHeight: 1
        color: appearance.palette.line
    }

    component SliderRow: RowLayout {
        id: row
        property string title: ""
        property string sliderName: ""
        property alias value: slider.value
        property alias from: slider.from
        property alias to: slider.to
        property alias stepSize: slider.stepSize
        signal moved(real value)
        Layout.fillWidth: true
        Layout.minimumHeight: 43
        spacing: 9
        ControlLabel { text: appearance.localized(row.title, appearance.language) }
        Text {
            Layout.preferredWidth: 44
            horizontalAlignment: Text.AlignRight
            text: Math.round(slider.value * 100) + "%"
            color: appearance.palette.text
            font.pixelSize: Math.round(12 * appearance.fontScale)
        }
        GlassSlider {
            id: slider
            objectName: row.sliderName
            Layout.preferredWidth: Math.min(224, page.availableWidth * .36)
            Layout.minimumWidth: 55
            Accessible.name: appearance.localized(row.title, appearance.language)
            onMoved: row.moved(value)
        }
    }

    component ColorSetting: ColumnLayout {
        id: setting
        property bool primary: false
        property bool invalid: false
        readonly property string label: primary ? "主题主色" : "光效颜色"
        readonly property string prefix: primary ? "primaryColor" : "accentColor"
        readonly property string value: primary ? appearance.primaryColor : appearance.accentColor
        Layout.fillWidth: true
        spacing: 4
        onValueChanged: {
            if (field)
                field.text = value
            invalid = false
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.minimumHeight: 43
            spacing: 8
            ControlLabel { text: appearance.localized(setting.label, appearance.language) }
            AbstractButton {
                id: swatch
                objectName: setting.prefix + "Swatch"
                Layout.preferredWidth: 34
                Layout.preferredHeight: 30
                focusPolicy: Qt.StrongFocus
                hoverEnabled: true
                Accessible.name: appearance.localized("选择" + setting.label, appearance.language)
                onClicked: colorPicker.openFor(setting.primary)
                background: Rectangle {
                    radius: 6
                    color: setting.value
                    border.color: swatch.visualFocus ? appearance.palette.focus : appearance.palette.line
                    border.width: swatch.visualFocus ? 2 : 1
                    RimLight {
                        anchors.fill: parent
                        anchors.margins: -padding
                        cornerRadius: 6
                        haloRadius: 8
                        level: swatch.hovered ? .55 * appearance.glowLevel : 0
                    }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                DarkTip { visible: swatch.hovered; text: swatch.Accessible.name }
            }
            TextField {
                id: field
                objectName: setting.prefix + "Input"
                text: setting.value
                Layout.preferredWidth: 89
                implicitHeight: 34
                maximumLength: 7
                color: appearance.palette.text
                font.pixelSize: Math.round(13*appearance.fontScale)
                selectByMouse: true
                Accessible.name: appearance.localized(setting.label + "十六进制色值", appearance.language)
                background: Rectangle {
                    radius: 7
                    color: appearance.palette.background
                    border.color: field.activeFocus ? appearance.palette.focus : appearance.palette.line
                }
                onEditingFinished: {
                    setting.invalid = !page.applyColor(setting.primary, text)
                    text = setting.value
                }
            }
            GlassButton {
                objectName: setting.primary ? "resetPrimaryColor" : ""
                visible: setting.primary
                enabled: appearance.primaryCustomized
                text: "还原主色"
                quiet: true
                implicitHeight: 34
                onClicked: appearance.resetPrimaryColor()
            }
        }
        ControlLabel {
            visible: setting.invalid
            text: appearance.localized("请输入 #RRGGBB 格式", appearance.language)
            color: appearance.palette.warning
        }
    }

    ColumnLayout {
        width: page.availableWidth
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            Heading { text: appearance.localized("主题", appearance.language) }
            GlassButton {
                objectName: "restoreAppearance"
                text: "恢复默认外观"
                quiet: true
                implicitHeight: 34
                onClicked: appearance.reset()
            }
        }
        GridLayout {
            columns: page.availableWidth >= 450 ? 3 : 2
            rowSpacing: 7
            columnSpacing: 7
            Layout.fillWidth: true
            Repeater {
                model: appearance.themes
                delegate: AbstractButton {
                    id: themeCard
                    required property var modelData
                    readonly property bool selected: appearance.themeId === modelData.id
                    readonly property color cardAccent: appearance.primaryColors[modelData.id] || modelData.accent
                    objectName: "theme-" + modelData.id
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.minimumWidth: 0
                    implicitHeight: 47
                    padding: 9
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    text: appearance.localized(modelData.name, appearance.language)
                    Accessible.role: Accessible.RadioButton
                    Accessible.checked: selected
                    onClicked: appearance.selectTheme(modelData.id)
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle {
                        radius: 8
                        color: themeCard.hovered ? Qt.tint(themeCard.modelData.panel, Qt.alpha(themeCard.cardAccent,.13))
                                                 : themeCard.modelData.panel
                        border.color: themeCard.visualFocus ? appearance.palette.text
                                    : themeCard.selected ? appearance.primaryForeground
                                    : themeCard.hovered ? themeCard.cardAccent
                                    : themeCard.modelData.line || "#595365"
                        Behavior on color { enabled: appearance.motionScale > 0; ColorAnimation { duration: Math.round(150 * appearance.motionScale) } }
                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: -2
                            radius: 10
                            color: "transparent"
                            border.color: Qt.alpha(themeCard.cardAccent, themeCard.hovered ? .52 * appearance.glowLevel : 0)
                        }
                    }
                    contentItem: RowLayout {
                        spacing: 8
                        scale: themeCard.down ? 1 - .035 * appearance.motionScale : 1
                        Behavior on scale { NumberAnimation { duration: Math.round(160 * appearance.motionScale); easing.type: Easing.OutCubic } }
                        Rectangle {
                            id: themeSample
                            Layout.preferredWidth: 19
                            Layout.preferredHeight: 19
                            radius: 5
                            property real lift: themeCard.hovered || themeCard.visualFocus ? 1 : 0
                            scale: 1+.12*lift*appearance.motionScale
                            transform: Translate { y: -1.5*themeSample.lift*appearance.motionScale }
                            Behavior on lift {
                                NumberAnimation {
                                    duration: Math.round(150*appearance.motionScale)
                                    easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
                                }
                            }
                            gradient: Gradient {
                                GradientStop { position: 0; color: themeCard.cardAccent }
                                GradientStop { position: 1; color: themeCard.modelData.background }
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: themeCard.text
                            color: themeCard.modelData.text || "#F1EDF5"
                            font.pixelSize: Math.round(13 * appearance.fontScale)
                            elide: Text.ElideRight
                        }
                        LineIcon {
                            visible: themeCard.selected && themeCard.width > 105
                            name: "check"; ink: themeCard.modelData.text || "#F1EDF5"
                            Layout.preferredWidth: 14; Layout.preferredHeight: 14
                        }
                    }
                    DarkTip { visible: themeCard.hovered; text: appearance.localized(themeCard.modelData.description, appearance.language) }
                }
            }
        }
        Panel { ColorSetting { primary: true } }

        Heading { text: appearance.localized("动效与光效", appearance.language); Layout.topMargin: 6 }
        Panel {
            objectName: "interfaceOptionsPanel"
            SettingsToggleRow {
                objectName: "motionSettingRow"
                Layout.fillWidth: true
                title: appearance.localized("界面动效", appearance.language)
                description: appearance.localized("按钮回弹、选中滑动、菜单和页面过渡", appearance.language)
                switchName: "animationsSwitch"
                checked: appearance.animationsEnabled
                onToggled: value => appearance.setOption("animationsEnabled", value)
            }
            SliderRow {
                title: "动效强度"; sliderName: "motionStrengthSlider"; value: appearance.motionStrength
                enabled: appearance.animationsEnabled
                opacity: enabled ? 1 : .52
                onMoved: value => appearance.setOption("motionStrength", value)
            }
            Separator {}
            SettingsToggleRow {
                objectName: "glowSettingRow"
                Layout.fillWidth: true
                title: appearance.localized("界面光效", appearance.language)
                description: appearance.localized("控制按钮、滑杆、开关、菜单和完成提示的光晕", appearance.language)
                switchName: "glowEnabledSwitch"
                checked: appearance.glowEnabled
                onToggled: value => appearance.setOption("glowEnabled", value)
            }
            SliderRow {
                title: "光效强度"; sliderName: "glowStrengthSlider"; value: appearance.glowStrength
                enabled: appearance.glowEnabled
                opacity: enabled ? 1 : .52
                onMoved: value => appearance.setOption("glowStrength", value)
            }
            Separator {}
            SliderRow {
                title: "按钮光效播放速度"; sliderName: "pressLightSpeedSlider"
                from: .50; to: 2.0; stepSize: .05; value: appearance.pressLightSpeed
                onMoved: value => appearance.setOption("pressLightSpeed", value)
            }
            SliderRow {
                title: "点状网格强度"; sliderName: "dotGridStrengthSlider"; value: appearance.dotGridStrength
                to: 1.5
                onMoved: value => appearance.setOption("dotGridStrength", value)
            }
        }

        Heading { text: appearance.localized("按钮外观", appearance.language); Layout.topMargin: 6 }
        Panel {
            id: buttonAppearance
            objectName: "buttonAppearancePanel"
            readonly property bool canAdjustCorners: appearance.buttonShape === "rounded" || appearance.buttonShape === "bevel"
            ControlLabel { text: appearance.localized("按钮形状", appearance.language); Layout.topMargin: 2; Layout.bottomMargin: 3 }
            GridLayout {
                Layout.fillWidth: true
                columns: page.availableWidth >= 390 ? 4 : 2
                columnSpacing: 6
                rowSpacing: 5
                Repeater {
                    model: [{key:"square", label:"直角"}, {key:"rounded", label:"圆角"},
                            {key:"bevel", label:"切角"}, {key:"capsule", label:"胶囊"}]
                    delegate: GlassButton {
                        required property var modelData
                        objectName: "buttonShape-" + modelData.key
                        text: modelData.label
                        buttonShape: modelData.key
                        selected: appearance.buttonShape === modelData.key
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.minimumWidth: 62
                        implicitHeight: 34
                        Accessible.role: Accessible.RadioButton
                        Accessible.checked: selected
                        onClicked: appearance.setOption("buttonShape", modelData.key)
                    }
                }
            }
            SliderRow {
                title: appearance.buttonShape === "bevel" ? "切角深度" : "圆角强度"
                sliderName: "buttonCornerStrengthSlider"
                value: buttonAppearance.canAdjustCorners ? appearance.buttonCornerStrength
                                                        : appearance.buttonShape === "capsule" ? 1 : 0
                enabled: buttonAppearance.canAdjustCorners
                opacity: enabled ? 1 : .52
                onMoved: value => appearance.setOption("buttonCornerStrength", value)
            }
            Separator {}
            RowLayout {
                Layout.fillWidth: true
                Layout.minimumHeight: 43
                ControlLabel { text: appearance.localized("实时预览", appearance.language) }
                GlassButton {
                    objectName: "appearancePreviewButton"; text: "预览动效"; iconName: "sparkles"; primary: true; implicitHeight: 33
                }
            }
        }

        Heading { text: appearance.localized("窗口与玻璃", appearance.language); Layout.topMargin: 6 }
        Panel {
            SliderRow {
                title: "窗口不透明度"; sliderName: "windowOpacitySlider"
                from: .75; to: 1; value: appearance.windowOpacity
                onMoved: value => appearance.setOption("windowOpacity", value)
            }
            Separator {}
            SliderRow {
                title: "玻璃面板浓度"; sliderName: "glassOpacitySlider"
                from: .65; to: 1; value: appearance.glassOpacity
                onMoved: value => appearance.setOption("glassOpacity", value)
            }
            Separator {}
            ColorSetting {}
            Separator {}
            SettingsToggleRow {
                objectName: "softLightSettingRow"
                Layout.fillWidth: true
                title: appearance.localized("玻璃柔光", appearance.language)
                description: appearance.localized("柔和的面板高光与玻璃层次", appearance.language)
                switchName: "softLightSwitch"
                checked: appearance.backdropEnabled
                onToggled: value => appearance.setOption("backdropEnabled", value)
            }
        }

        Heading { text: appearance.localized("字体与壁纸", appearance.language); Layout.topMargin: 6 }
        Panel {
            SliderRow {
                title: "字体大小"; sliderName: "settingsFontSlider"
                from: .9; to: 1.15; stepSize: .05; value: appearance.fontScale
                onMoved: value => appearance.setOption("fontScale", value)
            }
            Separator {}
            Flow {
                Layout.fillWidth: true
                spacing: 6
                GlassButton { text: "选择壁纸"; iconName: "folder"; implicitHeight: 34; onClicked: appearance.chooseWallpaper() }
                GlassButton { text: "移除壁纸"; quiet: true; implicitHeight: 34; enabled: !!appearance.wallpaperSource; onClicked: appearance.setOption("wallpaper", "") }
            }
            Flow {
                visible: !!appearance.wallpaperSource
                Layout.fillWidth: true
                spacing: 5
                Repeater {
                    model: ["填充", "完整显示", "原始大小"]
                    delegate: GlassButton {
                        required property string modelData
                        required property int index
                        text: modelData; selected: appearance.wallpaperMode === index; implicitHeight: 32
                        onClicked: appearance.setOption("wallpaperMode", index)
                    }
                }
            }
            SliderRow {
                visible: !!appearance.wallpaperSource
                title: "壁纸强度"; to: .55; value: appearance.wallpaperStrength
                onMoved: value => appearance.setOption("wallpaperStrength", value)
            }
        }
        Heading { text: appearance.localized("主题文件", appearance.language); Layout.topMargin: 6 }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            GlassButton { text: "导入主题"; iconName: "folder"; onClicked: appearance.importTheme() }
            GlassButton { text: "导出主题"; iconName: "export"; onClicked: appearance.exportTheme() }
        }
        Item { implicitHeight: 8 }
    }
    GlassPopup {
        id:colorPicker;objectName:"accentColorPicker"
        parent:Overlay.overlay;anchors.centerIn:parent;width:300;height:367;padding:20
        property real hue:.76;property real saturation:.58;property real brightness:.95
        property bool primary:false
        readonly property string value:primary?appearance.primaryColor:appearance.accentColor
        function syncSliders(hex) {
            const color = Qt.color(hex)
            hue = color.hsvHue < 0 ? .76 : color.hsvHue
            saturation = color.hsvSaturation
            brightness = color.hsvValue
        }
        function openFor(themeColor) {
            primary = themeColor
            syncSliders(value)
            open()
        }
        function updateColor() { page.applyColor(primary, Qt.hsva(hue,saturation,brightness,1).toString()) }
        closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutside
        background:GlassOverlay {radius:16}
        contentItem:ColumnLayout {
            spacing:10
            Text {text:appearance.localized(colorPicker.primary?"主题主色":"光效颜色", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(17 * appearance.fontScale);font.weight:Font.DemiBold}
            RowLayout {
                Layout.fillWidth:true;spacing:6
                Repeater {
                    model:appearance.themes
                    delegate:AbstractButton {
                        required property var modelData
                        Layout.fillWidth:true;implicitHeight:25
                        focusPolicy:Qt.StrongFocus
                        Accessible.name:appearance.localized(modelData.name, appearance.language)
                        background:Rectangle {radius:6;color:parent.modelData.accent;border.color:parent.visualFocus?appearance.palette.focus:appearance.palette.line}
                        onClicked: {
                            page.applyColor(colorPicker.primary, modelData.accent)
                            colorPicker.syncSliders(modelData.accent)
                        }
                    }
                }
            }
            Text {text:appearance.localized("色相", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {objectName:"hueSlider";Layout.fillWidth:true;value:colorPicker.hue;onMoved:{colorPicker.hue=value;colorPicker.updateColor()}}
            Text {text:appearance.localized("饱和度", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {Layout.fillWidth:true;value:colorPicker.saturation;onMoved:{colorPicker.saturation=value;colorPicker.updateColor()}}
            Text {text:appearance.localized("亮度", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {Layout.fillWidth:true;value:colorPicker.brightness;onMoved:{colorPicker.brightness=value;colorPicker.updateColor()}}
            RowLayout {Layout.fillWidth:true;Rectangle {width:27;height:27;radius:9;color:colorPicker.value;border.color:Qt.alpha(appearance.palette.overlay, 0.400)} Text {text:colorPicker.value;color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);Layout.fillWidth:true} GlassButton {text:appearance.localized("完成", appearance.language);onClicked:colorPicker.close()}}
        }
    }
}
