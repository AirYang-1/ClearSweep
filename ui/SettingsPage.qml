import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: page
    objectName: "settingsPage"
    required property string section
    readonly property bool planning: section==="reminders"
    readonly property bool portable: section==="portable"
    onSectionChanged: {
        if (section!=="portable") backend.portableProfile.cancel()
        if (section!=="integration" && backend.accountCheck.state) backend.resetAccountCheck()
    }
    signal sectionRequested(string section)
    signal recoveryRequested()
    signal reportRequested()

    readonly property bool compactNavigation: width < 660
    readonly property var categories: [
        { key: "general", title: "常规", icon: "settings", summary: "界面语言、列表密度和快捷键" },
        { key: "appearance", title: "外观", icon: "sparkles", summary: "主题、玻璃效果、动效和壁纸" },
        { key: "scan", title: "扫描规则", icon: "search", summary: "管理扫描排除项和本机提醒" },
        { key: "data", title: "数据与备份", icon: "folder", summary: "迁移配置、查看本机数据与恢复备份" },
        { key: "integration", title: "系统集成", icon: "chip", summary: "ClearSweep 与 Windows 的集成" },
        { key: "about", title: "更新与关于", icon: "info", summary: "版本、下载校验和启动诊断" }
    ]
    readonly property var currentCategory: categories.find(item => item.key === (planning?"scan":portable?"data":section)) || categories[0]

    function focusCurrentCategory() {
        const index = categories.indexOf(currentCategory)
        const button = categoryButtons.itemAt(index)
        if (button)
            button.forceActiveFocus(Qt.ShortcutFocusReason)
    }

    function showWallpaper() {
        if (section === "appearance" && sectionLoader.item)
            sectionLoader.item.showWallpaper()
    }

    function showAccountCheck() {
        if (section === "integration" && sectionLoader.item)
            sectionLoader.item.revealAccount()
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
            SelectionRail {
                objectName: "settingsSelectionRail"
                markerOffset: -7
                track: categoryGrid
                selectedItem: categoryButtons.count ? categoryButtons.itemAt(page.categories.indexOf(page.currentCategory)) : null
            }
            GridLayout {
                id: categoryGrid
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 9
                columns: page.compactNavigation ? (page.width < 405 ? 2 : 3) : 1
                columnSpacing: 8
                rowSpacing: 4
                Repeater {
                    id: categoryButtons
                    model: page.categories
                    delegate: GlassButton {
                        id: categoryButton
                        required property int index
                        required property var modelData
                        selected: modelData.key === page.currentCategory.key
                        objectName: "settingsCategory-" + modelData.key
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.minimumWidth: 0
                        implicitHeight: 42
                        text: modelData.title
                        iconName: modelData.icon
                        quiet: true
                        selectionRail: true
                        alignLeft: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.PageTab
                        Accessible.selected: selected
                        onClicked: page.sectionRequested(modelData.key)
                        Keys.onUpPressed: page.selectRelative(index, page.compactNavigation ? -categoryGrid.columns : -1)
                        Keys.onDownPressed: page.selectRelative(index, page.compactNavigation ? categoryGrid.columns : 1)
                        Keys.onLeftPressed: page.selectRelative(index, -1)
                        Keys.onRightPressed: page.selectRelative(index, 1)
                        DarkTip { visible: categoryButton.hovered; text: appearance.localized(categoryButton.text, appearance.language) }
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
                        text: appearance.localized(page.planning ? "扫描提醒" : page.portable ? "便携配置" : page.currentCategory.title, appearance.language)
                        color: appearance.palette.text
                        font.pixelSize: Math.round(24 * appearance.fontScale)
                        font.weight: Font.DemiBold
                    }
                    Caption {
                        objectName: "settingsSectionSummary"
                        Layout.fillWidth: true
                        text: appearance.localized(page.planning ? "选择提醒时间与只读报告范围" : page.portable ? "切换保存位置或恢复上一份偏好" : page.currentCategory.summary, appearance.language)
                    }
                }
                GlassButton {
                    objectName: "settingsPortableAction"
                    visible: page.section==="data" || page.portable
                    text: page.portable ? "返回" : "便携配置"
                    iconName: page.portable ? "previous" : "folder"
                    implicitHeight: 35; sideInset: 11
                    enabled: !backend.busy
                    onClicked: page.sectionRequested(page.portable ? "data" : "portable")
                }
                GlassButton {
                    objectName: "settingsReminderAction"
                    visible: page.section==="scan" || page.planning
                    text: page.planning ? "排除项" : "扫描提醒"
                    iconName: page.planning ? "previous" : "clock"
                    implicitHeight: 35; sideInset: 11
                    enabled: !backend.busy
                    onClicked: page.sectionRequested(page.planning ? "scan" : "reminders")
                }
                Caption {
                    id: saveStatus
                    objectName: "appearanceSaveStatus"
                    Layout.maximumWidth: appearance.saveFailed ? (page.compactNavigation ? 212 : 265)
                                                             : (page.compactNavigation ? 138 : 245)
                    Layout.minimumWidth: 0
                    visible: page.section === "general" || page.section === "appearance"
                    text: appearance.localized(appearance.saveMessage, appearance.language)
                    color: appearance.saveFailed ? appearance.palette.warning : appearance.palette.muted
                    elide: Text.ElideRight
                    wrapMode: appearance.saveFailed ? Text.Wrap : Text.NoWrap
                    maximumLineCount: appearance.saveFailed ? 2 : 1
                    horizontalAlignment: Text.AlignRight
                    HoverHandler { id: statusHover }
                    DarkTip {
                        visible: statusHover.hovered && (saveStatus.truncated || !!appearance.saveErrorDetail)
                        text: saveStatus.text + (appearance.saveErrorDetail ? "\n" + appearance.saveErrorDetail : "")
                    }
                }
                GlassButton {
                    objectName: "retryAppearanceSave"
                    visible: saveStatus.visible && appearance.saveFailed
                    text: "重试保存"
                    iconName: "refresh"
                    implicitHeight: 34
                    onClicked: appearance.save()
                }
            }
            Loader {
                id: sectionLoader
                objectName: "settingsSectionLoader"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                transform: MotionOffset { id: settingsMotion }
                property int sectionIndex: page.categories.indexOf(page.currentCategory)
                property int previousIndex: sectionIndex
                onSectionIndexChanged: {
                    settingsMotion.play(sectionIndex >= previousIndex ? 1 : -1)
                    previousIndex = sectionIndex
                }
                sourceComponent: ({
                    general: generalPage, appearance: appearancePage, scan: scanPage, reminders: reminderPage,
                    data: dataPage, portable: portablePage, integration: integrationPage, about: aboutPage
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
                    SectionHeading {
                        Layout.topMargin: 6
                        text: appearance.localized("界面语言", appearance.language)
                    }
                    GridLayout {
                        id: languageGrid
                        Layout.fillWidth: true
                        Layout.topMargin: 9
                        columns: width < 460 * appearance.fontScale ? 2 : 4
                        columnSpacing: 7
                        rowSpacing: 7
                        Repeater {
                            id: languages
                            model: [
                                { id: "zh-CN", label: "简体中文", name: "Simplified" },
                                { id: "zh-TW", label: "繁體中文", name: "Traditional" },
                                { id: "en-US", label: "English", name: "English" },
                                { id: "ja-JP", label: "日本語", name: "Japanese" }
                            ]
                            delegate: GlassButton {
                                required property int index
                                required property var modelData
                                objectName: "language" + modelData.name
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.minimumWidth: 0
                                implicitHeight: 36
                                text: modelData.label
                                selected: appearance.language === modelData.id
                                iconName: selected ? "check" : ""
                                Accessible.role: Accessible.RadioButton
                                Accessible.checked: selected
                                onClicked: appearance.setOption("language", modelData.id)
                                function focusLanguage(delta) {
                                    languages.itemAt((index + delta + languages.count) % languages.count).forceActiveFocus(Qt.TabFocusReason)
                                }
                                Keys.onLeftPressed: focusLanguage(-1)
                                Keys.onRightPressed: focusLanguage(1)
                                Keys.onUpPressed: focusLanguage(languageGrid.columns === 2 ? -2 : -1)
                                Keys.onDownPressed: focusLanguage(languageGrid.columns === 2 ? 2 : 1)
                            }
                        }
                    }
                    Caption {
                        objectName: "languageNotice"
                        Layout.fillWidth: true
                        Layout.topMargin: 8
                        Layout.bottomMargin: 12
                        text: appearance.localized("英日文为预览版，部分页面和操作提示仍显示中文。", appearance.language)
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
                                color: Qt.alpha(appearance.palette.overlay, 0.067); border.color: appearance.palette.line; radius: 5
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
    Component { id: reminderPage; ReminderSettings {} }

    Component {
        id: portablePage
        SettingsScroll {
            id: profileScroll
            ColumnLayout {
                width: profileScroll.availableWidth; spacing: 10
                PortablePane {
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    onReveal: profileScroll.contentItem.contentY = 0
                }
                SectionHeading { text: appearance.localized("保留在本机", appearance.language); Layout.topMargin: 5 }
                SettingsBlock {
                    SettingRow {
                        title: "用户数据目录"; detail: backend.settingsDataDirectory
                        GlassButton {
                            text: "打开目录"; iconName: "folder"; implicitHeight: 34
                            onClicked: backend.openSettingsDataDirectory()
                        }
                    }
                    Divider {}
                    Caption {
                        Layout.fillWidth: true; Layout.topMargin: 8; Layout.bottomMargin: 4
                        text: appearance.localized("注册表、文件和禁用的启动项备份仍从本机恢复。软件分组与扫描规则可在「数据与备份」中单独迁移。", appearance.language)
                    }
                }
            }
        }
    }

    Component {
        id: dataPage
        SettingsScroll {
            id: data
            readonly property bool selectedScope: columns.checked || groups.checked || exclusions.checked
            readonly property bool ready: selectedScope && !backend.busy && !backend.uninstallQueue.running
            function choose(exporting) {
                backend.chooseConfiguration(exporting, columns.checked, groups.checked, exclusions.checked)
            }

            component ScopeOption: GlassCheckBox {
                id: option
                checked: true
                enabled: !backend.busy
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                implicitHeight: Math.round(37 * appearance.fontScale)
                leftPadding: 6
                contentItem: Text {
                    text: appearance.localized(option.text, appearance.language)
                    leftPadding: option.indicator.width + 9
                    verticalAlignment: Text.AlignVCenter
                    color: appearance.palette.text
                    font.pixelSize: Math.round(13 * appearance.fontScale)
                }
                background: Rectangle {
                    radius: 7
                    color: Qt.alpha(appearance.palette.overlay, option.hovered || option.visualFocus ? .085 : 0)
                    Behavior on color {
                        enabled: appearance.motionScale > 0
                        ColorAnimation { duration: Math.round(135 * appearance.motionScale) }
                    }
                }
            }

            ColumnLayout {
                width: data.availableWidth
                spacing: 10
                RowLayout {
                    Layout.fillWidth:true
                    SectionHeading { text: appearance.localized("配置导入导出", appearance.language) }
                    GlassButton {
                        objectName:"configHistoryAction";text:"操作记录";iconName:"clock";implicitHeight:32;quiet:true
                        enabled:!backend.busy;onClicked:backend.showConfigHistory()
                        Accessible.description:appearance.localized("核对导入前后的值，逐项撤回仍匹配的更改。",appearance.language)
                        DarkTip {visible:parent.hovered;text:appearance.localized("核对导入前后的值，逐项撤回仍匹配的更改。",appearance.language)}
                    }
                }
                SettingsBlock {
                    GridLayout {
                        Layout.fillWidth: true
                        columns: width >= 520 * appearance.fontScale ? 3 : width >= 344 * appearance.fontScale ? 2 : 1
                        columnSpacing: 8
                        rowSpacing: 0
                        ScopeOption { id: columns; objectName: "configLayout"; text: "列与分组显示" }
                        ScopeOption { id: groups; objectName: "configAssignments"; text: "分组与收藏" }
                        ScopeOption { id: exclusions; objectName: "configExclusions"; text: "扫描排除规则" }
                    }
                    Caption {
                        Layout.fillWidth: true; Layout.topMargin: 4; Layout.bottomMargin: 12
                        Layout.leftMargin: 6
                        text: !data.selectedScope ? appearance.localized("请至少选择一项配置。", appearance.language)
                            : appearance.localized("仅迁移勾选项，导入前可核对变更。", appearance.language)
                              + (exclusions.checked ? " " + appearance.localized("规则含完整路径，请妥善保管文件。", appearance.language) : "")
                    }
                    Divider {}
                    GridLayout {
                        Layout.fillWidth: true; Layout.topMargin: 9; Layout.bottomMargin: 1
                        columns: width >= 500 * appearance.fontScale ? 2 : 1
                        rowSpacing: 8
                        Caption {
                            objectName: "configStatus"
                            Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.leftMargin: 6
                            color: backend.configStatus ? appearance.palette.text : appearance.palette.muted
                            text: appearance.localizedReview(backend.configStatus || "JSON 文件 · 兼容旧版扫描规则", appearance.language)
                        }
                        RowLayout {
                            Layout.alignment: Qt.AlignRight
                            spacing: 8
                            GlassButton {
                                objectName: "configImport"; text: "预览导入…"
                                iconName: "file"; implicitHeight: 34; enabled: data.ready
                                onClicked: data.choose(false)
                            }
                            GlassButton {
                                objectName: "configExport"; text: "导出配置…"
                                iconName: "download"; implicitHeight: 34; enabled: data.ready; primary: true
                                onClicked: data.choose(true)
                            }
                        }
                    }
                }
                SectionHeading { text: appearance.localized("数据位置与恢复", appearance.language); Layout.topMargin: 8 }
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
            }
        }
    }

    Component {
        id: integrationPage
        SettingsScroll {
            id: integration
            objectName: "integrationScroll"
            readonly property var check: backend.accountCheck
            function revealAccount() {
                contentItem.contentY = Math.max(0, contentHeight - availableHeight)
            }
            readonly property string checkState: check.state
            onCheckStateChanged: if (checkState && visible) Qt.callLater(revealAccount)
            readonly property var menu: backend.explorerMenu
            readonly property bool conflict: menu.rows.some(row=>["conflict","overlap"].includes(row.state))
            readonly property bool moved: menu.rows.some(row=>row.state==="moved")
            readonly property bool removing: menu.action==="disable-menu"
            readonly property var commands: [...new Set(menu.rows.filter(row=>!!row.command).map(row=>row.command))]
            function trLabel(text){return appearance.localized(text||"",appearance.language)}
            function refresh(){if(visible&&backend.menuSupported)backend.readExplorerMenu(appearance.language)}
            onVisibleChanged: if(visible)Qt.callLater(refresh)
            Component.onCompleted:Qt.callLater(refresh)
            ColumnLayout {
                width: integration.availableWidth
                spacing: 10
                SectionHeading { text: integration.trLabel("资源管理器右键入口") }
                SettingsBlock {
                    SettingRow {
                        title: "定位软件"
                        detail: integration.trLabel(backend.menuSupported?
                            "只打开卸载救援，核对登记后再选操作。":"请从本机固定磁盘上的 ClearSweep EXE 管理右键入口。")
                        GlassButton {
                            objectName:"refreshExplorerMenu";visible:backend.menuSupported
                            iconName:"refresh";implicitWidth:34;implicitHeight:34;quiet:true;enabled:!backend.busy
                            Accessible.name:integration.trLabel("核对右键菜单")
                            DarkTip {visible:parent.hovered;text:parent.Accessible.name+"  ·  F5"}
                            onClicked:integration.refresh()
                        }
                        GlassButton {
                            objectName:"changeExplorerMenu";visible:backend.menuSupported&&!!integration.menu.action
                            text:integration.removing?"撤回入口":"启用入口"
                            iconName:integration.removing?"restore":"check";primary:!integration.removing;implicitHeight:34
                            enabled:backend.accountVerified&&!backend.busy
                            onClicked:backend.changeExplorerMenu(appearance.language)
                        }
                    }
                    RowLayout {
                        Layout.fillWidth:true;Layout.topMargin:4;Layout.bottomMargin:9;spacing:8
                        visible:integration.menu.rows.length>0
                        Repeater {
                            model:integration.menu.rows
                            delegate:Rectangle {
                                id:entry
                                required property var modelData
                                readonly property bool problem:["conflict","moved","overlap"].includes(modelData.state)
                                Layout.fillWidth:true;Layout.preferredWidth:1;Layout.minimumWidth:0
                                implicitHeight:menuItem.implicitHeight+18;radius:8
                                color:Qt.alpha(appearance.palette.text,0.035);border.color:appearance.palette.line
                                ColumnLayout {
                                    id:menuItem; anchors.fill:parent;anchors.margins:9;spacing:3
                                    Caption {
                                        Layout.fillWidth:true;text:integration.trLabel(entry.modelData.scope)
                                        color:appearance.palette.text;font.weight:Font.Medium
                                    }
                                    Caption {
                                        Layout.fillWidth:true;objectName:"explorerState_"+entry.modelData.kind
                                        text:integration.trLabel(entry.modelData.status)
                                        color:entry.problem?appearance.palette.warning:entry.modelData.state==="active"?
                                            appearance.palette.success:appearance.palette.muted
                                    }
                                }
                                HoverHandler {id:menuHover}
                                DarkTip {visible:menuHover.hovered;text:entry.modelData.key+
                                    (entry.modelData.command?"\n"+entry.modelData.label+"\n"+entry.modelData.command:"")}
                            }
                        }
                    }
                    Caption {
                        objectName:"explorerMenuIssue"; Layout.fillWidth:true;visible:!!text
                        Layout.bottomMargin:7;color:appearance.palette.warning
                        text:integration.conflict?integration.trLabel("同名或已改动的登记将保留。仅可撤回核对通过的入口。"):
                            integration.moved?integration.trLabel("入口仍指向其他位置。如需换用本程序，请先撤回，再重新启用。"):""
                    }
                    Repeater {
                        model:integration.commands.length?integration.commands:integration.menu.action?[integration.menu.command]:[]
                        delegate:Caption {
                            required property string modelData
                            Layout.fillWidth:true;Layout.minimumWidth:0;Layout.bottomMargin:7;objectName:"explorerCommand"
                            text:modelData;maximumLineCount:2;elide:Text.ElideMiddle;wrapMode:Text.WrapAnywhere
                            HoverHandler {id:commandHover}
                            DarkTip {visible:commandHover.hovered&&parent.truncated;text:parent.text}
                        }
                    }
                    Divider {}
                    Caption {
                        Layout.fillWidth:true;Layout.topMargin:9;Layout.bottomMargin:4
                        text:integration.trLabel("只影响当前账户。右键单个项目，Windows 11 可在「显示更多选项」中查找。")
                    }
                    Caption {
                        Layout.fillWidth:true;Layout.bottomMargin:4;objectName:"explorerHint";visible:!!text
                        text:integration.trLabel(integration.menu.message)
                        color:!integration.menu.rows.length&&!backend.busy?appearance.palette.warning:appearance.palette.muted
                    }
                }
                SectionHeading { text: integration.trLabel("账户与权限") }
                SettingsBlock {
                    SettingRow {
                        title: "操作账户"
                        detail: backend.accountLabel
                        Caption {
                            objectName: "currentPrivilegeLevel"
                            text: integration.trLabel(backend.elevatedSession?"管理员权限":"普通权限")
                            color: backend.elevatedSession?appearance.palette.warning:appearance.palette.success
                        }
                    }
                    Divider {}
                    SettingRow {
                        title: "核对运行账户"
                        detail: integration.trLabel("核对界面、桌面和操作引擎的账户，不请求管理员权限。")
                        GlassButton {
                            objectName: "checkAccount"; text: "核对账户"; iconName: "refresh"
                            implicitHeight: 34; enabled: !backend.busy
                            onClicked: backend.checkAccount()
                        }
                    }
                    Divider {}
                    SettingRow {
                        title: "按操作申请管理员权限"
                        detail: integration.trLabel(backend.machineActionsAvailable?
                            "先核对账户，再按需测试一次授权。测试不会修改设置。":
                            "请从本机固定磁盘以普通权限打开单文件 EXE。")
                        GlassButton {
                            objectName: "testConsent"; text: "测试授权"; iconName: "check"
                            implicitHeight: 34; enabled: !backend.busy && integration.check.canTest
                            onClicked: backend.testAccountConsent()
                        }
                    }
                    Divider {}
                    Caption {
                        objectName: "accountCheckMessage"
                        Layout.fillWidth: true; Layout.topMargin: 9
                        visible: !!text
                        text: integration.trLabel(integration.check.message)
                        color: ["failed","local","elevated"].includes(integration.check.state) ? appearance.palette.warning
                             : ["approved","hosted"].includes(integration.check.state) ? appearance.palette.success : appearance.palette.muted
                    }
                    Caption {
                        Layout.fillWidth:true;Layout.topMargin:9;Layout.bottomMargin:5
                        text:integration.trLabel("安装器和卸载器可能自行请求授权。若 Windows 要求其他账户，请取消操作。")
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
                        objectName: "currentBuild"
                        title: "ClearSweep v" + backend.appVersion + " · " + appearance.localized(backend.buildChannel, appearance.language)
                            + (backend.buildRevision ? " · " + backend.buildRevision : "")
                        detail: appearance.localizedStatus(backend.updates.checking ? "正在查询 GitHub 上的正式版…"
                            : backend.updates.status || (backend.updates.version ? "打开官方发布页下载更新" : "启动时自动检查正式版"), appearance.language)
                        GlassButton {
                            objectName: "settingsUpdateAction"
                            text: appearance.localized(backend.updates.checking ? "检查中…" : backend.updates.version ? "下载更新"
                                : appearance.language === "en-US" ? "检查新版本" : "检查更新", appearance.language)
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
                        objectName: "officialVerification"
                        detail: appearance.localizedStatus(backend.verificationStatus || "核对发布哈希、独立签名和 Windows 发布者。只读取所选文件。", appearance.language)
                        GlassButton {
                            objectName:"reviewVerification";visible:!!backend.verificationReport.digest
                            iconName:"info";implicitHeight:34;implicitWidth:34;quiet:true
                            enabled:!backend.busy;onClicked:backend.reviewDownload()
                            Accessible.name:appearance.localized("校验详情",appearance.language)
                            DarkTip { visible:parent.hovered;text:appearance.localized("查看上次结果。文件变化后请重新选择校验。",appearance.language) }
                        }
                        GlassButton { objectName: "settingsVerifyAction"; text: "选择 EXE…"; iconName: "check"; implicitHeight: 34; enabled: !backend.busy; onClicked: backend.verifyDownload() }
                    }
                    Divider {}
                    SettingRow {
                        title: "启动诊断"
                        detail: appearance.localized("查看本次启动的首帧与软件清单可用耗时", appearance.language)
                        GlassButton { objectName: "startupDiagnosticsAction"; text: "查看指标"; iconName: "info"; implicitHeight: 34; onClicked: backend.showStartupDiagnostics() }
                    }
                    Divider {}
                    SettingRow {
                        title: "本机诊断报告"
                        detail: appearance.localized("按需查看硬件、磁盘和操作统计，选择内容后预览并保存。", appearance.language)
                        GlassButton { objectName: "diagnosticReportAction"; text: "预览报告"; iconName: "file"; implicitHeight: 34; onClicked: page.reportRequested() }
                    }
                }
            }
        }
    }
}
