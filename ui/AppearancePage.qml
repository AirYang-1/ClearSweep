import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: page
    objectName: "appearanceSettingsScroll"
    property string colorError: ""
    contentWidth: availableWidth
    rightPadding: 8
    clip: true
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical.policy: ScrollBar.AsNeeded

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
            color: appearance.accentColor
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
                        color: themeCard.hovered ? Qt.lighter(themeCard.modelData.panel, 1.23) : themeCard.modelData.panel
                        border.color: themeCard.visualFocus ? appearance.palette.text
                                    : themeCard.selected ? themeCard.modelData.accent : appearance.palette.line
                    }
                    contentItem: RowLayout {
                        spacing: 8
                        Rectangle {
                            Layout.preferredWidth: 19
                            Layout.preferredHeight: 19
                            radius: 5
                            gradient: Gradient {
                                GradientStop { position: 0; color: themeCard.modelData.accent }
                                GradientStop { position: 1; color: themeCard.modelData.background }
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: themeCard.text
                            color: appearance.palette.text
                            font.pixelSize: Math.round(13 * appearance.fontScale)
                            elide: Text.ElideRight
                        }
                        LineIcon {
                            visible: themeCard.selected && themeCard.width > 105
                            name: "check"; ink: themeCard.modelData.accent
                            Layout.preferredWidth: 14; Layout.preferredHeight: 14
                        }
                    }
                    DarkTip { visible: themeCard.hovered; text: appearance.localized(themeCard.modelData.description, appearance.language) }
                }
            }
        }

        Heading { text: appearance.localized("窗口与光效", appearance.language); Layout.topMargin: 6 }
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
            SliderRow {
                title: "光效强度"; sliderName: "glowStrengthSlider"; value: appearance.glowStrength
                onMoved: value => appearance.setOption("glowStrength", value)
            }
            Separator {}
            RowLayout {
                Layout.fillWidth: true
                Layout.minimumHeight: 43
                spacing: 8
                ControlLabel { text: appearance.localized("光效颜色", appearance.language) }
                AbstractButton {
                    id: swatch
                    objectName: "accentColorSwatch"
                    Layout.preferredWidth: 34
                    Layout.preferredHeight: 30
                    focusPolicy: Qt.StrongFocus
                    hoverEnabled: true
                    Accessible.name: appearance.localized("选择光效颜色", appearance.language)
                    onClicked: colorPicker.open()
                    background: Rectangle {
                        radius: 6; color: appearance.accentColor
                        border.color: swatch.visualFocus ? appearance.palette.text : "#88FFFFFF"
                        border.width: swatch.visualFocus ? 2 : 1
                    }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    DarkTip { visible: swatch.hovered; text: swatch.Accessible.name }
                }
                TextField {
                    id: colorInput
                    objectName: "accentColorInput"
                    text: appearance.accentColor
                    Layout.preferredWidth: 103
                    implicitHeight: 34
                    maximumLength: 7
                    color: appearance.palette.text
                    font.pixelSize: Math.round(13 * appearance.fontScale)
                    selectByMouse: true
                    Accessible.name: appearance.localized("光效颜色十六进制色值", appearance.language)
                    background: Rectangle {
                        radius: 7; color: "#50101014"
                        border.color: colorInput.activeFocus ? appearance.accentColor : "#3BFFFFFF"
                    }
                    onEditingFinished: {
                        page.colorError = appearance.setOption("accentColor", text) ? "" : "请输入 #RRGGBB 格式"
                        if (page.colorError)
                            text = appearance.accentColor
                    }
                }
            }
            ControlLabel {
                visible: page.colorError !== ""
                text: appearance.localized(page.colorError, appearance.language)
                color: "#F1BC8A"
            }
        }

        Heading { text: appearance.localized("界面效果", appearance.language); Layout.topMargin: 6 }
        Panel {
            objectName: "interfaceOptionsPanel"
            SettingsToggleRow {
                objectName: "motionSettingRow"
                Layout.fillWidth: true
                title: appearance.localized("界面动效", appearance.language)
                description: appearance.localized("悬停光晕、点击反馈与页面过渡", appearance.language)
                switchName: "animationsSwitch"
                checked: appearance.animationsEnabled
                onToggled: value => appearance.setOption("animationsEnabled", value)
            }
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
            Separator {}
            RowLayout {
                Layout.fillWidth: true
                Layout.minimumHeight: 43
                ControlLabel { text: appearance.localized("实时预览", appearance.language) }
                GlassButton { objectName: "appearancePreviewButton"; text: "预览按钮"; iconName: "sparkles"; primary: true; implicitHeight: 33 }
                GlassButton { visible: page.availableWidth >= 390; text: "选中状态"; iconName: "check"; selected: true; implicitHeight: 33 }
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
    Connections {target:appearance;function onChanged(){if(!colorInput.activeFocus)colorInput.text=appearance.accentColor}}
    Popup {
        id:colorPicker;objectName:"accentColorPicker"
        parent:Overlay.overlay;anchors.centerIn:parent;width:300;height:367;padding:20
        property real hue:.76;property real saturation:.58;property real brightness:.95
        function updateColor(){appearance.setOption("accentColor",Qt.hsva(hue,saturation,brightness,1).toString())}
        onOpened:{var c=Qt.color(appearance.accentColor);hue=c.hsvHue<0?.76:c.hsvHue;saturation=c.hsvSaturation;brightness=c.hsvValue}
        closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutside
        background:Rectangle {radius:20;color:appearance.palette.panel;border.color:Qt.alpha(appearance.accentColor,.45)}
        contentItem:ColumnLayout {
            spacing:10
            Text {text:appearance.localized("光效颜色", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(17 * appearance.fontScale);font.weight:Font.DemiBold}
            RowLayout {Layout.fillWidth:true;spacing:7;Repeater {model:["#B66BFF","#76BAFF","#6BDCC0","#E9B76D","#ED95BC","#C2CAD8"];delegate:Rectangle {required property string modelData;Layout.fillWidth:true;implicitHeight:25;radius:8;color:modelData;TapHandler {onTapped:{appearance.setOption("accentColor",parent.modelData);var c=Qt.color(parent.modelData);colorPicker.hue=c.hsvHue;colorPicker.saturation=c.hsvSaturation;colorPicker.brightness=c.hsvValue}}}}}
            Text {text:appearance.localized("色相", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {objectName:"hueSlider";Layout.fillWidth:true;value:colorPicker.hue;onMoved:{colorPicker.hue=value;colorPicker.updateColor()}}
            Text {text:appearance.localized("饱和度", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {Layout.fillWidth:true;value:colorPicker.saturation;onMoved:{colorPicker.saturation=value;colorPicker.updateColor()}}
            Text {text:appearance.localized("亮度", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {Layout.fillWidth:true;value:colorPicker.brightness;onMoved:{colorPicker.brightness=value;colorPicker.updateColor()}}
            RowLayout {Layout.fillWidth:true;Rectangle {width:27;height:27;radius:9;color:appearance.accentColor;border.color:"#66FFFFFF"} Text {text:appearance.accentColor;color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);Layout.fillWidth:true} GlassButton {text:appearance.localized("完成", appearance.language);onClicked:colorPicker.close()}}
        }
    }
}
