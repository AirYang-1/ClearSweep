import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: page
    objectName: "settingsPage"
    required property string section
    signal sectionRequested(string section)
    signal recoveryRequested()

    readonly property bool compactNavigation: width < 660
    readonly property var categories: [
        { key: "general", title: "常规", icon: "settings", summary: "界面语言、列表密度和快捷键" },
        { key: "appearance", title: "外观", icon: "sparkles", summary: "主题、玻璃效果、动效和壁纸" },
        { key: "scan", title: "扫描规则", icon: "search", summary: "保护需要保留的文件、目录和注册表登记" },
        { key: "data", title: "数据与备份", icon: "folder", summary: "本机数据位置与恢复入口" },
        { key: "integration", title: "系统集成", icon: "chip", summary: "ClearSweep 与 Windows 的集成" },
        { key: "about", title: "更新与关于", icon: "info", summary: "版本、下载校验和启动诊断" }
    ]
    readonly property var currentCategory: categories.find(item => item.key === section) || categories[0]

    function focusCurrentCategory() {
        const index = categories.indexOf(currentCategory)
        const button = categoryButtons.itemAt(index)
        if (button)
            button.forceActiveFocus(Qt.ShortcutFocusReason)
    }

    function selectRelative(index, delta) {
        const next = (index + categories.length + delta) % categories.length
        categoryButtons.itemAt(next).forceActiveFocus()
        sectionRequested(categories[next].key)
    }

    component Caption: Text {
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }

    component SectionHeading: Text {
        Layout.fillWidth: true
        color: appearance.palette.text
        font.pixelSize: Math.round(14 * appearance.fontScale)
        font.weight: Font.DemiBold
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }

    component SettingRow: RowLayout {
        id: setting
        property string title: ""
        property string detail: ""
        default property alias actions: trailing.data
        Layout.fillWidth: true
        Layout.minimumHeight: Math.max(54, copy.implicitHeight + 14)
        spacing: 12
        ColumnLayout {
            id: copy
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 4
            Text {
                Layout.fillWidth: true
                text: appearance.localized(setting.title, appearance.language)
                color: appearance.palette.text
                font.pixelSize: Math.round(13 * appearance.fontScale)
                font.weight: Font.Medium
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
            Caption { Layout.fillWidth: true; visible: text !== ""; text: setting.detail }
        }
        RowLayout { id: trailing; spacing: 7 }
    }

    component Divider: Rectangle {
        Layout.fillWidth: true
        implicitHeight: 1
        color: appearance.palette.line
    }

    component SettingsBlock: GlassPanel {
        id: block
        default property alias rows: blockBody.data
        Layout.fillWidth: true
        radius: 12
        implicitHeight: blockBody.implicitHeight + 16
        ColumnLayout {
            id: blockBody
            anchors.fill: parent
            anchors.margins: 8
            anchors.leftMargin: 13
            anchors.rightMargin: 13
            spacing: 0
        }
    }

    component SettingsScroll: ScrollView {
        id: scroller
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: ScrollBar.AsNeeded
        clip: true
    }

    GridLayout {
        anchors.fill: parent
        columns: page.compactNavigation ? 1 : 2
        columnSpacing: 20
        rowSpacing: 12
        GlassPanel {
            Layout.fillWidth: page.compactNavigation
            Layout.fillHeight: !page.compactNavigation
            Layout.preferredWidth: Math.round(148 * appearance.fontScale)
            implicitHeight: categoryGrid.implicitHeight + 18
            radius: 14
            GridLayout {
                id: categoryGrid
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 9
                columns: page.compactNavigation ? (page.width < 405 ? 2 : 3) : 1
                columnSpacing: 6
                rowSpacing: 4
                Repeater {
                    id: categoryButtons
                    model: page.categories
                    delegate: AbstractButton {
                        id: categoryButton
                        required property int index
                        required property var modelData
                        readonly property bool selected: modelData.key === page.section
                        objectName: "settingsCategory-" + modelData.key
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.minimumWidth: 0
                        implicitHeight: 42
                        text: appearance.localized(modelData.title, appearance.language)
                        padding: 10
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.PageTab
                        Accessible.selected: selected
                        onClicked: page.sectionRequested(modelData.key)
                        Keys.onUpPressed: page.selectRelative(index, page.compactNavigation ? -categoryGrid.columns : -1)
                        Keys.onDownPressed: page.selectRelative(index, page.compactNavigation ? categoryGrid.columns : 1)
                        Keys.onLeftPressed: page.selectRelative(index, -1)
                        Keys.onRightPressed: page.selectRelative(index, 1)
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        background: Rectangle {
                            radius: 8
                            color: categoryButton.selected ? Qt.alpha(appearance.accentColor, .13)
                                                          : categoryButton.hovered ? "#14FFFFFF" : "transparent"
                            border.color: categoryButton.visualFocus ? appearance.palette.text
                                        : categoryButton.selected ? Qt.alpha(appearance.accentColor, .34) : "transparent"
                            Rectangle {
                                x: 1; y: 9; height: parent.height - 18; width: 2; radius: 1
                                color: appearance.accentColor
                                visible: categoryButton.selected
                            }
                        }
                        contentItem: RowLayout {
                            spacing: 7
                            LineIcon {
                                name: categoryButton.modelData.icon
                                Layout.preferredWidth: 16
                                Layout.preferredHeight: 16
                                ink: categoryButton.selected ? appearance.accentColor : appearance.palette.muted
                            }
                            Text {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                text: categoryButton.text
                                color: categoryButton.selected ? appearance.palette.text : appearance.palette.muted
                                font.pixelSize: Math.round(13 * appearance.fontScale)
                                font.weight: categoryButton.selected ? Font.DemiBold : Font.Normal
                                elide: Text.ElideRight
                            }
                        }
                        DarkTip { visible: categoryButton.hovered; text: categoryButton.text }
                    }
                }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0
            spacing: 14
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: 4
                    Text {
                        objectName: "settingsSectionTitle"
                        Layout.fillWidth: true
                        text: appearance.localized(page.currentCategory.title, appearance.language)
                        color: appearance.palette.text
                        font.pixelSize: Math.round(24 * appearance.fontScale)
                        font.weight: Font.DemiBold
                    }
                    Caption {
                        Layout.fillWidth: true
                        text: appearance.localized(page.currentCategory.summary, appearance.language)
                    }
                }
                Caption {
                    id: saveStatus
                    objectName: "appearanceSaveStatus"
                    Layout.maximumWidth: page.compactNavigation ? 138 : 245
                    visible: page.section === "general" || page.section === "appearance"
                    text: appearance.localized(appearance.saveMessage, appearance.language)
                    elide: Text.ElideRight
                    wrapMode: Text.NoWrap
                    HoverHandler { id: statusHover }
                    DarkTip { visible: statusHover.hovered && saveStatus.truncated; text: saveStatus.text }
                }
            }
            Loader {
                objectName: "settingsSectionLoader"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                sourceComponent: ({
                    general: generalPage, appearance: appearancePage, scan: scanPage,
                    data: dataPage, integration: integrationPage, about: aboutPage
                })[page.section] || generalPage
            }
        }
    }

    Component {
        id: generalPage
        SettingsScroll {
            id: general
            ColumnLayout {
                width: general.availableWidth
                spacing: 10
                SectionHeading { text: appearance.localized("界面与列表", appearance.language) }
                SettingsBlock {
                    SettingRow {
                        title: "界面语言"
                        detail: appearance.localized("适用于 ClearSweep 的主要界面和菜单", appearance.language)
                        GlassButton {
                            objectName: "languageSimplified"
                            text: "简体中文"; implicitHeight: 34; selected: appearance.language === "zh-CN"
                            onClicked: appearance.setOption("language", "zh-CN")
                        }
                        GlassButton {
                            objectName: "languageTraditional"
                            text: "繁體中文"; implicitHeight: 34; selected: appearance.language === "zh-TW"
                            onClicked: appearance.setOption("language", "zh-TW")
                        }
                    }
                    Divider {}
                    SettingsToggleRow {
                        objectName: "compactSettingRow"
                        Layout.fillWidth: true
                        title: appearance.localized("紧凑列表", appearance.language)
                        description: appearance.localized("缩小行间距，每屏显示更多软件", appearance.language)
                        switchName: "compactRowsSwitch"
                        checked: appearance.compactRows
                        onToggled: value => appearance.setOption("compactRows", value)
                    }
                }
                SectionHeading { text: appearance.localized("快捷键", appearance.language); Layout.topMargin: 8 }
                SettingsBlock {
                    Repeater {
                        model: [
                            { action: "找功能", key: "Ctrl+K" },
                            { action: "搜索软件", key: "Ctrl+F" },
                            { action: "刷新当前列表", key: "F5" },
                            { action: "打开设置", key: "Ctrl+," }
                        ]
                        delegate: SettingRow {
                            required property var modelData
                            title: modelData.action
                            Layout.minimumHeight: 38
                            Rectangle {
                                color: "#11FFFFFF"; border.color: appearance.palette.line; radius: 5
                                implicitWidth: keyText.implicitWidth + 18; implicitHeight: 25
                                Caption { id: keyText; anchors.centerIn: parent; text: modelData.key }
                            }
                        }
                    }
                }
            }
        }
    }

    Component { id: appearancePage; AppearancePage {} }
    Component { id: scanPage; ScanExclusionsPage {} }

    Component {
        id: dataPage
        SettingsScroll {
            id: data
            ColumnLayout {
                width: data.availableWidth
                spacing: 10
                SectionHeading { text: appearance.localized("数据位置与恢复", appearance.language) }
                SettingsBlock {
                    SettingRow {
                        title: "用户数据目录"; detail: backend.settingsDataDirectory
                        GlassButton { objectName: "settingsOpenData"; text: "打开目录"; iconName: "folder"; implicitHeight: 34; onClicked: backend.openSettingsDataDirectory() }
                    }
                    Divider {}
                    SettingRow {
                        title: "注册表备份"
                        detail: appearance.localized("查看当前用户已保存的登记备份", appearance.language)
                        GlassButton { objectName: "settingsRegistryBackups"; text: "查看备份"; implicitHeight: 34; onClicked: backend.openRegistryBackups() }
                    }
                    Divider {}
                    SettingRow {
                        title: "恢复中心"
                        detail: appearance.localized("按操作查看回收记录、独立文件备份和禁用的启动项", appearance.language)
                        GlassButton { objectName: "settingsRecoveryAction"; text: "打开恢复中心"; iconName: "restore"; implicitHeight: 34; onClicked: page.recoveryRequested() }
                    }
                }
                SectionHeading { text: appearance.localized("配置", appearance.language); Layout.topMargin: 8 }
                SettingsBlock {
                    SettingRow {
                        title: "配置导入导出"
                        detail: appearance.localized("通用设置和扫描规则", appearance.language)
                        Caption { text: appearance.localized("二期规划", appearance.language) }
                    }
                }
            }
        }
    }

    Component {
        id: integrationPage
        SettingsScroll {
            id: integration
            ColumnLayout {
                width: integration.availableWidth
                spacing: 10
                SectionHeading { text: appearance.localized("资源管理器与权限", appearance.language) }
                SettingsBlock {
                    SettingRow {
                        title: "资源管理器右键入口"
                        detail: appearance.localized("从快捷方式或目录定位软件", appearance.language)
                        Caption { text: appearance.localized("三期规划", appearance.language) }
                    }
                    Divider {}
                    SettingRow {
                        title: "按操作申请管理员权限"
                        detail: appearance.localized("当前版本在启动时申请管理员权限", appearance.language)
                        Caption { text: appearance.localized("三期规划", appearance.language) }
                    }
                }
            }
        }
    }

    Component {
        id: aboutPage
        SettingsScroll {
            id: about
            ColumnLayout {
                width: about.availableWidth
                spacing: 10
                SectionHeading { text: appearance.localized("版本与下载", appearance.language) }
                SettingsBlock {
                    SettingRow {
                        title: "ClearSweep v" + backend.appVersion
                        detail: backend.updates.status ? appearance.localized(backend.updates.status, appearance.language) : "GitHub Releases"
                        GlassButton {
                            objectName: "settingsUpdateAction"
                            text: backend.updates.checking ? "检查中…" : backend.updates.version ? "下载更新" : "检查更新"
                            iconName: backend.updates.version ? "download" : "refresh"
                            implicitHeight: 34
                            enabled: !backend.updates.checking
                            primary: true
                            onClicked: backend.updates.version ? backend.updates.download() : backend.updates.check()
                        }
                    }
                    Divider {}
                    SettingRow {
                        title: "校验官方 EXE"
                        detail: appearance.localized("核对文件与对应版本发布的 SHA-256", appearance.language)
                        GlassButton { objectName: "settingsVerifyAction"; text: "选择 EXE…"; iconName: "check"; implicitHeight: 34; enabled: !backend.busy; onClicked: backend.verifyDownload() }
                    }
                    Divider {}
                    SettingRow {
                        title: "启动诊断"
                        detail: appearance.localized("查看本次启动的首帧与软件清单可用耗时", appearance.language)
                        GlassButton { objectName: "startupDiagnosticsAction"; text: "查看指标"; iconName: "info"; implicitHeight: 34; onClicked: backend.showStartupDiagnostics() }
                    }
                }
            }
        }
    }
}
