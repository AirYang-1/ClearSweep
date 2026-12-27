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
    readonly property bool customThemeActive: appearance.themeId === "custom"

    function showWallpaper() {
        const view = page.contentItem
        view.cancelFlick()
        view.contentY = Math.max(0, Math.min(wallpaperHeading.y, view.contentHeight - view.height))
        const current = appearance.themeWallpaperEnabled ? themeOnly : shared
        current.forceActiveFocus(Qt.ShortcutFocusReason)
    }

    function applyColor(primary, value) {
        return primary ? appearance.setPrimaryColor(value) : appearance.setGlowColor(value)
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

    component HexColorField: TextField {
        id: hex
        property string colorValue
        property bool invalid: false
        signal colorSubmitted(string value)
        text: colorValue
        implicitHeight: 34
        maximumLength: 9
        color: appearance.palette.text
        font.pixelSize: Math.round(13 * appearance.fontScale)
        selectByMouse: true
        onColorValueChanged: {
            text = colorValue
            invalid = false
        }
        onTextEdited: invalid = false
        onEditingFinished: {
            const candidate = text.trim()
            if (candidate !== colorValue)
                colorSubmitted(candidate)
            text = colorValue
        }
        background: Rectangle {
            radius: 7
            color: appearance.palette.background
            border.color: hex.invalid ? appearance.palette.warning
                         : hex.activeFocus ? appearance.palette.focus : appearance.palette.line
        }
    }

    component ColorSetting: ColumnLayout {
        id: setting
        property bool primary: false
        readonly property string label: primary ? "主题主色" : "光效颜色"
        readonly property string prefix: primary ? "primaryColor" : "accentColor"
        readonly property string value: primary ? appearance.primaryColor : appearance.accentColor
        Layout.fillWidth: true
        spacing: 4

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
            HexColorField {
                id: field
                objectName: setting.prefix + "Input"
                colorValue: setting.value
                Layout.preferredWidth: 89
                Accessible.name: appearance.localized(setting.label + "十六进制色值", appearance.language)
                onColorSubmitted: value => field.invalid = !page.applyColor(setting.primary, value)
            }
            Item {
                Layout.preferredWidth: resetColor.implicitWidth
                Layout.preferredHeight: resetColor.implicitHeight
                GlassButton {
                    id: resetColor
                    objectName: setting.primary ? "resetPrimaryColor" : ""
                    anchors.fill: parent
                    visible: setting.primary
                    enabled: appearance.primaryCustomized
                    text: "还原主色"
                    quiet: true
                    implicitHeight: 34
                    onClicked: appearance.resetPrimaryColor()
                }
            }
        }
        ControlLabel {
            visible: field.invalid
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
                objectName: "wallpaperShortcut"
                text: "壁纸设置"
                iconName: "layers"
                implicitHeight: 34
                quiet: true
                onClicked: page.showWallpaper()
            }
            GlassButton {
                objectName: "restoreAppearance"
                text: "恢复默认外观"
                quiet: true
                implicitHeight: 34
                onClicked: appearance.reset()
            }
        }
        GridLayout {
            id: themeGrid
            columns: page.availableWidth >= 450 ? 3 : 2
            rowSpacing: 7
            columnSpacing: 7
            Layout.fillWidth: true
            component ThemeCard: AbstractButton {
                id: themeCard
                required property var modelData
                property string detail: ""
                readonly property bool selected: appearance.themeId === modelData.id
                readonly property color cardAccent: modelData.accent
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
                    Text {
                        visible: themeCard.detail.length > 0
                        text: themeCard.detail
                        color: themeCard.modelData.muted || "#AAA4B5"
                        font.pixelSize: Math.round(12 * appearance.fontScale)
                        elide: Text.ElideRight
                        Layout.maximumWidth: themeCard.width * .55
                    }
                    LineIcon {
                        visible: themeCard.selected && themeCard.width > 105
                        name: "check"; ink: themeCard.modelData.text || "#F1EDF5"
                        Layout.preferredWidth: 14; Layout.preferredHeight: 14
                    }
                }
                DarkTip { visible: themeCard.hovered; text: appearance.localized(themeCard.modelData.description, appearance.language) }
            }
            Repeater {
                model: appearance.themes
                delegate: ThemeCard {}
            }
            ThemeCard {
                modelData: appearance.customTheme
                detail: appearance.localized("底色 · " + modelData.baseName, appearance.language)
                Layout.columnSpan: themeGrid.columns
            }
        }
        Panel {
            ColorSetting { primary: true }
            Separator {}
            ColorSetting {}
            ControlLabel {
                visible: !page.customThemeActive
                text: appearance.localized("调整颜色后会切换到自定义主题。", appearance.language)
                color: appearance.palette.muted
                font.pixelSize: Math.round(12 * appearance.fontScale)
            }
            Separator { visible: page.customThemeActive }
            SettingsToggleRow {
                visible: page.customThemeActive
                objectName: "followGlowSettingRow"
                Layout.fillWidth: true
                title: appearance.localized("光效跟随主色", appearance.language)
                description: appearance.localized("手动选择光效颜色会关闭跟随。", appearance.language)
                switchName: "glowFollowsPrimarySwitch"
                checked: appearance.glowFollowsPrimary
                onToggled: value => appearance.setGlowFollowsPrimary(value)
            }
            Separator { visible: page.customThemeActive }
            RowLayout {
                visible: page.customThemeActive
                Layout.fillWidth: true
                Layout.minimumHeight: 43
                ControlLabel { text: appearance.localized("底色预设", appearance.language) }
                ComboBox {
                    id: baseThemePicker
                    objectName: "customBaseThemePicker"
                    implicitWidth: Math.round(140 * appearance.fontScale)
                    implicitHeight: 34
                    model: appearance.themes
                    textRole: "name"
                    currentIndex: appearance.themes.findIndex(theme => theme.id === appearance.customBaseTheme)
                    Accessible.name: appearance.localized("底色预设", appearance.language)
                    onActivated: index => appearance.selectCustomBase(appearance.themes[index].id)
                    background: Rectangle {
                        radius: 8
                        color: Qt.alpha(appearance.palette.overlay, .07)
                        border.color: baseThemePicker.visualFocus ? appearance.palette.focus : appearance.palette.line
                    }
                    contentItem: Text {
                        text: appearance.localized(baseThemePicker.displayText, appearance.language)
                        color: appearance.palette.text
                        leftPadding: 10
                        rightPadding: 22
                        verticalAlignment: Text.AlignVCenter
                        font.pixelSize: Math.round(13 * appearance.fontScale)
                        elide: Text.ElideRight
                    }
                    indicator: LineIcon {
                        name: "chevron"
                        x: baseThemePicker.width - 20
                        anchors.verticalCenter: parent.verticalCenter
                        width: 12
                        height: 12
                        ink: appearance.palette.muted
                        rotation: baseThemePicker.popup.visible ? 180 : 0
                        Behavior on rotation {
                            NumberAnimation { duration: Math.round(150 * appearance.motionScale) }
                        }
                    }
                    delegate: GlassMenuItem {
                        required property var modelData
                        required property int index
                        objectName: "customBase-" + modelData.id
                        width: baseThemePicker.width - 10
                        text: modelData.name
                        highlighted: index === baseThemePicker.highlightedIndex
                    }
                    popup: GlassPopup {
                        objectName: "customBaseThemePopup"
                        y: baseThemePicker.height + 5
                        width: baseThemePicker.width
                        padding: 5
                        implicitHeight: Math.min(contentItem.implicitHeight + 10, 330)
                        contentItem: ListView {
                            clip: true
                            implicitHeight: contentHeight
                            model: baseThemePicker.delegateModel
                            currentIndex: baseThemePicker.highlightedIndex
                            ScrollBar.vertical: ScrollBar {}
                        }
                    }
                }
            }
        }

        RowLayout {
            id: wallpaperHeading
            Layout.fillWidth: true
            Layout.topMargin: 6
            Heading { text: appearance.localized("主题壁纸", appearance.language) }
            GlassButton {
                objectName: "wallpaperBackToThemes"
                text: "切换主题"
                implicitHeight: 32; quiet: true
                onClicked: {
                    page.contentItem.cancelFlick()
                    page.contentItem.contentY = 0
                    for (let card of themeGrid.children) {
                        if (card.selected) {
                            card.forceActiveFocus(Qt.ShortcutFocusReason)
                            break
                        }
                    }
                }
            }
        }
        Panel {
            id: wallpaperPanel
            objectName: "wallpaperPanel"
            readonly property bool hasImage: !!appearance.wallpaperName
            readonly property bool available: !!appearance.wallpaperSource
            readonly property bool compact: width < 525 * appearance.fontScale
            RowLayout {
                Layout.fillWidth: true
                Layout.minimumHeight: 40
                spacing: 7
                ControlLabel {
                    objectName: "wallpaperThemeName"
                    text: appearance.localized(appearance.wallpaperThemeName, appearance.language)
                    font.weight: Font.DemiBold
                }
                GlassButton {
                    id: shared
                    objectName: "wallpaperShared"
                    text: "共用壁纸"; implicitHeight: 33
                    selected: !appearance.themeWallpaperEnabled
                    Accessible.role: Accessible.RadioButton
                    Accessible.checked: selected
                    onClicked: appearance.setThemeWallpaperEnabled(false)
                }
                GlassButton {
                    id: themeOnly
                    objectName: "wallpaperForTheme"
                    text: "仅此主题"; implicitHeight: 33
                    selected: appearance.themeWallpaperEnabled
                    Accessible.role: Accessible.RadioButton
                    Accessible.checked: selected
                    onClicked: appearance.setThemeWallpaperEnabled(true)
                }
            }
            ControlLabel {
                text: appearance.localized(appearance.themeWallpaperEnabled
                    ? "图片、显示方式和强度单独保存。切回共用时保留这套设置。"
                    : "使用共用壁纸的主题会同步更改。", appearance.language)
                font.pixelSize: Math.round(12 * appearance.fontScale)
                color: appearance.palette.muted
                Layout.bottomMargin: 8
            }
            Separator {}
            GridLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                Layout.bottomMargin: 5
                columns: wallpaperPanel.compact ? 1 : 2
                rowSpacing: 8; columnSpacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: 12
                    Rectangle {
                        Layout.preferredWidth: 84
                        Layout.preferredHeight: 52
                        radius: 7
                        border.color: appearance.palette.line
                        color: Qt.tint(appearance.palette.background, Qt.alpha(appearance.primaryColor,.08))
                        Image {
                            objectName: "wallpaperThumbnail"
                            anchors.fill: parent; anchors.margins: 5
                            fillMode: Image.PreserveAspectCrop
                            clip: true; asynchronous: true; cache: false; autoTransform: true
                            sourceSize: Qt.size(170, 100)
                            source: appearance.wallpaperSource
                            opacity: status === Image.Ready ? 1 : 0
                            Behavior on opacity {
                                enabled: appearance.motionScale > 0
                                NumberAnimation { duration: Math.round(160 * appearance.motionScale) }
                            }
                        }
                        LineIcon {
                            anchors.centerIn: parent
                            visible: !wallpaperPanel.available
                            name: appearance.wallpaperIssue ? "info" : "layers"
                            ink: appearance.wallpaperIssue ? appearance.palette.warning : appearance.primaryForeground
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 4
                        ControlLabel {
                            id: filename
                            objectName: "wallpaperFilename"
                            text: appearance.wallpaperName || appearance.localized("未设置壁纸", appearance.language)
                            wrapMode: Text.NoWrap
                            elide: Text.ElideMiddle
                            HoverHandler { id: filenameHover }
                            DarkTip { visible: filenameHover.hovered && filename.truncated; text: filename.text }
                        }
                        ControlLabel {
                            objectName: "wallpaperInfo"
                            text: appearance.localized(appearance.wallpaperIssue || (wallpaperPanel.available
                                ? "自动调整文字对比度" : "JPG、PNG、WebP · 最大 48 MB"), appearance.language)
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                            color: appearance.wallpaperIssue ? appearance.palette.warning : appearance.palette.muted
                        }
                    }
                }
                RowLayout {
                    Layout.alignment: Qt.AlignRight
                    spacing: 6
                    GlassButton {
                        objectName: "chooseWallpaper"
                        text: wallpaperPanel.hasImage ? "更换图片…" : "选择图片…"
                        iconName: "folder"; implicitHeight: 34
                        onClicked: appearance.chooseWallpaper()
                    }
                    GlassButton {
                        objectName: "removeWallpaper"
                        text: "移除"; quiet: true; implicitHeight: 34
                        enabled: wallpaperPanel.hasImage
                        Accessible.name: appearance.localized("移除壁纸", appearance.language)
                        onClicked: appearance.setOption("wallpaper", "")
                    }
                }
            }
            Separator { visible: wallpaperPanel.available }
            RowLayout {
                visible: wallpaperPanel.available
                Layout.fillWidth: true
                Layout.minimumHeight: 42
                spacing: 5
                ControlLabel {
                    text: appearance.localized("显示方式", appearance.language)
                    visible: !wallpaperPanel.compact
                }
                Repeater {
                    model: ["填充", "完整显示", "原始大小"]
                    delegate: GlassButton {
                        required property string modelData
                        required property int index
                        objectName: "wallpaperMode-" + index
                        text: modelData; selected: appearance.wallpaperMode === index; implicitHeight: 32
                        Layout.fillWidth: wallpaperPanel.compact
                        Accessible.role: Accessible.RadioButton
                        Accessible.checked: selected
                        onClicked: appearance.setOption("wallpaperMode", index)
                    }
                }
            }
            SliderRow {
                visible: wallpaperPanel.available
                title: "壁纸强度"; sliderName: "wallpaperStrengthSlider"; to: .55; value: appearance.wallpaperStrength
                onMoved: value => appearance.setOption("wallpaperStrength", value)
            }
        }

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

        Heading { text: appearance.localized("字体", appearance.language); Layout.topMargin: 6 }
        Panel {
            SliderRow {
                title: "字体大小"; sliderName: "settingsFontSlider"
                from: .9; to: 1.15; stepSize: .05; value: appearance.fontScale
                onMoved: value => appearance.setOption("fontScale", value)
            }
        }
        Heading { text: appearance.localized("主题文件", appearance.language); Layout.topMargin: 6 }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            GlassButton { text: "导入主题"; iconName: "folder"; onClicked: appearance.importTheme() }
            GlassButton { text: "导出主题"; iconName: "export"; onClicked: appearance.exportTheme() }
        }
        ControlLabel {
            text: appearance.localized("壁纸和显示方式仅保存在本机，导入主题不会覆盖壁纸设置。", appearance.language)
            color: appearance.palette.muted
            font.pixelSize: Math.round(12 * appearance.fontScale)
        }
        Item { implicitHeight: 8 }
    }
    GlassPopup {
        id: colorPicker
        objectName: "accentColorPicker"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: parent ? Math.min(326, parent.width - 24) : 326
        padding: 16
        focus: true
        modal: true
        dim: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: GlassOverlay { radius: 16 }

        property real hue: .76
        property real saturation: .58
        property real brightness: .95
        property bool primary: false
        readonly property string label: primary ? "主题主色" : "光效颜色"
        readonly property string value: primary ? appearance.primaryColor : appearance.accentColor
        readonly property real wheelSize: Math.min(216, availableWidth,
                                                   parent ? Math.max(88, parent.height - 216) : 216)

        function syncColor(hex) {
            const color = Qt.color(hex)
            hue = color.hsvHue < 0 ? .76 : color.hsvHue
            saturation = color.hsvSaturation
            brightness = color.hsvValue
        }

        function openFor(themeColor) {
            primary = themeColor
            syncColor(value)
            pickerHex.invalid = false
            open()
        }

        function choose(hue, saturation, brightness) {
            colorPicker.hue = hue
            colorPicker.saturation = saturation
            colorPicker.brightness = brightness
            page.applyColor(primary, Qt.hsva(hue, saturation, brightness, 1).toString())
        }

        function selectHex(hex) {
            if (!page.applyColor(primary, hex))
                return false
            syncColor(value)
            return true
        }

        onOpened: colorWheel.forceActiveFocus(Qt.PopupFocusReason)

        contentItem: ColumnLayout {
            spacing: 8
            Text {
                text: appearance.localized(colorPicker.label, appearance.language)
                color: appearance.palette.text
                font.pixelSize: Math.round(17 * appearance.fontScale)
                font.weight: Font.DemiBold
            }
            ColorWheel {
                id: colorWheel
                objectName: "colorWheel"
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: colorPicker.wheelSize
                Layout.preferredHeight: colorPicker.wheelSize
                hue: colorPicker.hue
                saturation: colorPicker.saturation
                brightness: colorPicker.brightness
                onColorMoved: (hue, saturation) => colorPicker.choose(hue, saturation, colorPicker.brightness)
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    text: appearance.localized("亮度", appearance.language)
                    color: appearance.palette.muted
                    font.pixelSize: Math.round(12 * appearance.fontScale)
                }
                GlassSlider {
                    id: brightnessSlider
                    objectName: "colorBrightnessSlider"
                    Layout.fillWidth: true
                    value: colorPicker.brightness
                    stepSize: 1 / 255
                    Accessible.name: appearance.localized("颜色亮度", appearance.language)
                    onMoved: colorPicker.choose(colorPicker.hue, colorPicker.saturation, value)
                    background: Rectangle {
                        x: brightnessSlider.leftPadding + brightnessSlider.handle.width / 2
                        y: brightnessSlider.topPadding + (brightnessSlider.availableHeight - height) / 2
                        width: Math.max(0, brightnessSlider.availableWidth - brightnessSlider.handle.width)
                        height: 8
                        radius: height / 2
                        border.color: Qt.alpha(appearance.palette.overlay, .25)
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0; color: "#000000" }
                            GradientStop { position: 1; color: Qt.hsva(colorPicker.hue, colorPicker.saturation, 1, 1) }
                        }
                    }
                }
                Text {
                    Layout.preferredWidth: 40
                    horizontalAlignment: Text.AlignRight
                    text: Math.round(colorPicker.brightness * 100) + "%"
                    color: appearance.palette.text
                    font.pixelSize: Math.round(12 * appearance.fontScale)
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: appearance.themes
                    delegate: AbstractButton {
                        id: preset
                        required property var modelData
                        readonly property bool selected: colorPicker.value === modelData.accent
                        objectName: "colorPreset-" + modelData.id
                        Layout.fillWidth: true
                        implicitHeight: 22
                        focusPolicy: Qt.StrongFocus
                        hoverEnabled: true
                        Accessible.name: appearance.localized(modelData.name, appearance.language)
                        onClicked: colorPicker.selectHex(modelData.accent)
                        background: Rectangle {
                            radius: 5
                            color: preset.modelData.accent
                            border.color: preset.visualFocus ? appearance.palette.focus
                                          : preset.selected || preset.hovered ? "#FFFFFF" : appearance.palette.line
                            border.width: preset.selected || preset.visualFocus ? 2 : 1
                        }
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 4
                spacing: 8
                Rectangle {
                    Layout.preferredWidth: 34
                    Layout.preferredHeight: 34
                    radius: 7
                    color: colorPicker.value
                    border.color: Qt.alpha(appearance.palette.overlay, .4)
                }
                HexColorField {
                    id: pickerHex
                    objectName: "colorPickerHex"
                    colorValue: colorPicker.value
                    Layout.preferredWidth: 102
                    Accessible.name: appearance.localized(colorPicker.label + "十六进制色值", appearance.language)
                    onColorSubmitted: value => pickerHex.invalid = !colorPicker.selectHex(value)
                }
                Item { Layout.fillWidth: true }
                GlassButton {
                    objectName: "colorPickerDone"
                    text: "完成"
                    implicitHeight: 34
                    onClicked: colorPicker.close()
                }
            }
            ControlLabel {
                visible: pickerHex.invalid
                text: appearance.localized("请输入 #RRGGBB 格式", appearance.language)
                color: appearance.palette.warning
            }
        }
    }
}
