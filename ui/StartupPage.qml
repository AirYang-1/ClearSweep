import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 12
    readonly property bool compact: width < 720 * appearance.fontScale
    readonly property bool backups: backend.startupBackups
    readonly property var backupView: backend.startupBackupView
    readonly property var backupStates: ["全部状态", "可恢复", "同名冲突", "需检查", "旧备份"]
    readonly property var backupCodes: ["", "ready", "conflict", "attention", "legacy"]
    readonly property var batchKeys: [""].concat(backupView.batches.map(g => g.key))
    readonly property var batchLabels: [label("全部批次")].concat(backupView.batches.map(group =>
        (group.latest ? group.latest.slice(0,16) + " · " + group.key.slice(0,6) : label("未分批")) + "  (" + group.count + ")"))
    readonly property bool origins: backend.startupOriginsPage
    readonly property bool detailed: backend.servicesPage
    readonly property bool detailOpen: !!originView.item && originView.item.detailOpen
    readonly property bool shortTabs: width < 930 * appearance.fontScale
    readonly property var selected: backend.startupSelected
    readonly property var states: ["全部状态", "已启用", "已禁用", "已注册", "无法确认"]
    readonly property var codes: ["", "enabled", "disabled", "registered", "unknown"]
    property int stateIndex: 0
    readonly property string stateCode: codes[stateIndex]
    readonly property int nameWidth: compact ? 137 : Math.min(240, width * 0.23)
    readonly property int scopeWidth: Math.round((compact ? 96 : 112) * appearance.fontScale)
    readonly property int stateWidth: Math.round(102 * appearance.fontScale)
    readonly property var displayRows: backups ? backupView.rows : backend.startups.map((row,index) => Object.assign({sourceIndex:index},row))
        .filter(row => !row.disabled && (!page.stateCode
            || (row.approval || "registered") === page.stateCode))
    readonly property bool hasSelection: listing.currentIndex >= 0 && !!selected.name
    function label(key) { return appearance.localized(key, appearance.language) }
    function recordLabel(row) {
        if (!row.disabled) return label(row.source || "")
        const kind = row.kind === "File" ? label("启动快捷方式") : row.kind === "Registry" ? "Run" : label("备份")
        return kind + "  ·  " + (row.recordName || "").replace(/\.xml$/i, "").slice(0,8)
    }
    function explanation(row) {
        if (row.disabled) return label(backend.backupCheckText(row.backupStatus || ""))
        if (row.approval === "disabled") return label("已在 Windows 中禁用。要恢复启动，请打开 Windows 启动应用。")
        if (row.approval === "unknown") return label("无法识别或读取 Windows 状态，请在系统设置中核对。")
        if (row.approval === "enabled") return label("Windows 标记为启用，实际运行还取决于程序和系统策略。")
        return label("发现启动入口，未找到对应的 Windows 启用标记。")
    }
    function tone(row) {
        if (row.disabled) return row.backupStatus === "present" ? appearance.palette.success : appearance.palette.warning
        if (row.approval === "enabled") return appearance.palette.success
        if (row.approval === "unknown") return appearance.palette.warning
        return row.approval === "registered" ? appearance.primaryForeground : appearance.palette.muted
    }
    onBackupsChanged: stateIndex = 0
    Connections {
        target:backend.entryReview
        function onFocused(){page.stateIndex=0}
    }

    component Caption: Text {
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 14
        Caption {
            text: page.label("启动管理")
            color: appearance.palette.text
            font.pixelSize: Math.round(22 * appearance.fontScale)
            font.weight: Font.DemiBold
        }
        Caption {
            objectName: "startupAccount"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: page.label("操作账户") + "  ·  " + backend.accountLabel
            horizontalAlignment: Text.AlignRight
            elide: Text.ElideMiddle
            HoverHandler { id: accountHover }
            DarkTip { visible: accountHover.hovered && parent.truncated; text: backend.accountLabel }
        }
        GlassButton {
            objectName:"startupEditEntries";text:"创建与编辑";iconName:"apps";implicitHeight:34
            sideInset:page.compact?9:13;enabled:!backend.busy&&!backend.uninstallQueue.running
            onClicked:backend.entryReview.show()
            DarkTip {visible:parent.hovered;text:page.label("管理当前账户的登录启动快捷方式")}
        }
    }
    GlassTabBar {
        objectName: "startupTabs"
        Layout.fillWidth: true
        GlassButton {
            objectName: "startupEntriesTab"
            text: "启动项"; iconName: page.shortTabs ? "" : "power"; sideInset:page.shortTabs?9:16
            selected: !page.backups && !page.origins; quiet: true; selectionRail: true; enabled: !backend.busy
            onClicked: backend.setStartupBackups(false)
        }
        GlassButton {
            objectName: "startupBackupsTab"
            text: "已禁用备份"; iconName: page.shortTabs ? "" : "restore"; sideInset:page.shortTabs?9:16
            selected: page.backups; quiet: true; selectionRail: true; enabled: !backend.busy
            onClicked: backend.setStartupBackups(true)
        }
        GlassButton {
            objectName: "startupOriginsTab"
            text: page.shortTabs ? "来源" : "来源与归属"; iconName: page.shortTabs ? "" : "layers"; sideInset:page.shortTabs?9:16
            selected: page.origins && !page.detailed; quiet: true; selectionRail: true; enabled: !backend.busy
            Accessible.name: page.label("来源与归属")
            onClicked: backend.showStartupOrigins()
            DarkTip { visible: parent.hovered; text: page.label("来源与归属") }
        }
        GlassButton {
            objectName:"startupServicesTab"; text:page.shortTabs?"服务与任务":"服务与计划任务"
            iconName: page.shortTabs ? "" : "clock"; sideInset:page.shortTabs?9:16
            selected:page.detailed; quiet:true; selectionRail:true; enabled:!backend.busy
            Accessible.name:page.label("服务与计划任务")
            onClicked:backend.showServices()
            DarkTip {visible:parent.hovered; text:page.label("服务与计划任务")}
        }
        Item { Layout.fillWidth: true }
        GlassButton {
            objectName: "windowsStartupSettings"
            visible: !page.backups && !page.origins
            text: page.shortTabs ? "" : "Windows 启动应用"
            iconName: "external"; quiet: true; implicitHeight: 34
            enabled: !backend.busy
            Accessible.name: page.label("Windows 启动应用")
            onClicked: backend.openSystemTool(3)
            DarkTip { visible: parent.hovered; text: page.label("打开 Windows 启动应用，调整后返回这里重新核对。") }
        }
        GlassButton {
            objectName: "startupRecheck"
            text: page.shortTabs ? "" : "重新核对"
            iconName: "refresh"; quiet: true; implicitHeight: 34
            Accessible.name: page.label("重新核对")
            enabled: !backend.busy; onClicked: backend.refresh()
            DarkTip { visible: parent.hovered; text: page.label("重新扫描 / F5") }
        }
        GlassButton {
            objectName: "startupBackupFolder"; visible: page.backups
            iconName: "folder"; quiet: true; implicitWidth: 36; implicitHeight: 34
            Accessible.name: page.label("打开备份目录")
            onClicked: backend.openBackupFolder(-1)
            DarkTip { visible: parent.hovered; text: page.label("打开备份目录") }
        }
    }
    Loader {
        id:originView
        Layout.fillWidth: true; Layout.fillHeight: true
        visible: page.origins; active: visible
        sourceComponent: page.detailed ? detailedOrigins : normalOrigins
    }
    Component {id:normalOrigins; StartupOrigins {}}
    Component {id:detailedOrigins; StartupOrigins {detailed:true}}
    RowLayout {
        visible: page.backups
        Layout.fillWidth: true
        spacing: 8
        StartupFilter {
            objectName: "startupBatchFilter"; itemPrefix: "startupBatch_"
            translateItems: false
            Accessible.name: page.label("备份批次")
            implicitWidth: Math.round(245 * appearance.fontScale)
            model: page.batchLabels
            currentIndex: page.batchKeys.indexOf(page.backupView.batch)
            onActivated: index => backend.filterStartupBackups(page.batchKeys[index],page.backupView.state,page.backupView.query)
            DarkTip {
                visible: parent.hovered && !parent.popup.visible
                text: [page.label("同一次打开 ClearSweep 期间禁用的入口归为一批。"),
                    page.backupView.batch && page.backupView.batch !== "unbatched" ? page.backupView.batch : ""].filter(Boolean).join("\n")
            }
        }
        StartupFilter {
            objectName: "startupBackupStatusFilter"; itemPrefix: "startupBackupStatus_"
            Accessible.name: page.label("核验状态")
            model: page.backupStates
            implicitWidth: Math.round(130 * appearance.fontScale)
            currentIndex: page.backupCodes.indexOf(page.backupView.state)
            onActivated: index => backend.filterStartupBackups(page.backupView.batch,page.backupCodes[index],page.backupView.query)
        }
        TextField {
            id: backupSearch
            objectName: "startupBackupSearch"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            implicitHeight: 35; leftPadding: 12; rightPadding: 8
            placeholderText: page.label(page.compact ? "搜索" : "名称、路径或备份编号")
            Accessible.name: page.label("搜索启动项备份")
            text: page.backupView.query
            enabled: !backend.busy
            color: appearance.palette.text
            font.pixelSize: Math.round(12 * appearance.fontScale)
            placeholderTextColor: appearance.palette.muted
            selectByMouse: true
            onTextEdited: backend.filterStartupBackups(page.backupView.batch,page.backupView.state,text)
            Keys.onEscapePressed: backend.filterStartupBackups(page.backupView.batch,page.backupView.state,"")
            background: Rectangle {
                radius: 9; color: Qt.alpha(appearance.palette.overlay,.08)
                border.color: backupSearch.activeFocus ? appearance.primaryForeground : appearance.palette.line
                Behavior on border.color { ColorAnimation { duration: Math.round(130 * appearance.motionScale) } }
            }
        }
        GlassButton {
            objectName: "startupClearFilters"
            iconName: "close"; quiet: true; implicitWidth: 35; implicitHeight: 35
            Accessible.name: page.label("清除筛选")
            enabled: !backend.busy && !!(page.backupView.query || page.backupView.state || page.backupView.batch)
            onClicked: backend.filterStartupBackups("", "", "")
            DarkTip { visible: parent.hovered; text: page.label("清除筛选") }
        }
    }
    RowLayout {
        visible: !page.origins
        Layout.fillWidth: true
        spacing: 10
        Caption {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            wrapMode: Text.Wrap
            color: backend.startupIncomplete ? appearance.palette.warning : appearance.palette.muted
            text: page.label(backend.startupIncomplete ? "部分启动项或备份无法读取或核对账户，已跳过并保留原项。"
                : page.backups ? "批次只用于整理，每次仅恢复选中的一项。"
                : "状态来自 Windows。仅登记的项目尚未确认启用，系统范围只读。")
        }
        Caption {
            visible: page.backups && page.backupView.conflicts > 0
            text: page.label("同名冲突") + " · " + page.backupView.conflicts
            color: appearance.palette.warning
        }
        StartupFilter {
            objectName: "startupStateFilter"
            itemPrefix: "startupFilter_"
            visible: !page.backups
            currentIndex: page.stateIndex
            model: page.states
            Accessible.name: page.label("启动状态")
            onActivated: index => {
                page.stateIndex = index
                if (!page.displayRows.some(row => row.sourceIndex === backend.startupIndex))
                    backend.selectStartup(-1)
            }
        }
    }
    GlassPanel {
        visible: !page.origins
        Layout.fillWidth: true; Layout.fillHeight: true
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8
            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                Layout.topMargin: 4; Layout.bottomMargin: 4; spacing: 10
                Caption { text: page.label("启动项目"); Layout.preferredWidth: page.nameWidth }
                Caption { text: page.label("命令或文件"); Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight }
                Caption { text: page.label(page.backups ? "备份时间" : "范围"); Layout.preferredWidth: page.scopeWidth }
                Caption { text: page.label("状态"); Layout.preferredWidth: page.stateWidth }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: appearance.palette.line }
            ListView {
                id: listing
                objectName: "startupList"
                currentIndex: model.findIndex(row => row.sourceIndex === backend.startupIndex)
                onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; spacing: 4; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { width: 7 }
                model: page.displayRows
                delegate: Item {
                    id: row
                    required property var modelData
                    required property int index
                    readonly property bool picked: backend.startupIndex === modelData.sourceIndex
                    objectName: "startupRow_" + modelData.sourceIndex
                    width: ListView.view.width - 8
                    height: Math.round((appearance.compactRows ? 49 : 60) * appearance.fontScale)
                    Accessible.role: Accessible.ListItem
                    Accessible.name: modelData.name + " · " + page.label(modelData.state)
                    Accessible.onPressAction: backend.selectStartup(modelData.sourceIndex)
                    Rectangle {
                        anchors.fill: parent; anchors.leftMargin: 9; radius: 12
                        color: !row.picked && hover.hovered ? Qt.alpha(appearance.palette.overlay, 0.052) : "transparent"
                        Behavior on color { ColorAnimation { duration: Math.round(130 * appearance.motionScale) } }
                    }
                    SelectionRow { anchors.fill: parent; visible: row.picked; cornerRadius: 12 }
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 10; anchors.leftMargin: 18
                        spacing: 10
                        ColumnLayout {
                            Layout.preferredWidth: page.nameWidth; Layout.maximumWidth: page.nameWidth
                            spacing: 1
                            Caption {
                                text: row.modelData.name
                                Layout.fillWidth: true
                                color: appearance.palette.text
                                font.pixelSize: Math.round(13 * appearance.fontScale)
                                elide: Text.ElideRight
                            }
                            Caption {
                                visible: !!text
                                text: page.recordLabel(row.modelData)
                                Layout.fillWidth: true
                                font.pixelSize: Math.round(11 * appearance.fontScale)
                                elide: Text.ElideRight
                            }
                        }
                        Caption {
                            text: row.modelData.command || "—"
                            elide: Text.ElideMiddle; Layout.fillWidth: true; Layout.minimumWidth: 0
                        }
                        Caption {
                            objectName: "startupScope_" + row.modelData.sourceIndex
                            text: !row.modelData.disabled ? page.label(row.modelData.scope)
                                : row.modelData.savedLocal ? row.modelData.savedLocal.replace(" ","\n") : page.label("未分批")
                            elide: Text.ElideRight; Layout.preferredWidth: page.scopeWidth
                        }
                        RowLayout {
                            Layout.preferredWidth: page.stateWidth
                            Layout.maximumWidth: page.stateWidth
                            spacing: 7
                            Rectangle {
                                implicitWidth: 6; implicitHeight: 6; radius: 3
                                color: page.tone(row.modelData)
                            }
                            Caption {
                                objectName: "startupState_" + row.modelData.sourceIndex
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: page.label(row.modelData.state)
                                elide: Text.ElideRight; color: page.tone(row.modelData)
                            }
                        }
                    }
                    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: backend.selectStartup(row.modelData.sourceIndex) }
                    DarkTip {
                        visible: hover.hovered
                        text: [row.modelData.name, row.modelData.command, page.label(row.modelData.scope),
                               page.explanation(row.modelData), row.modelData.approvalSource, row.modelData.recordName,
                               row.modelData.savedLocal, row.modelData.savedLocal ? row.modelData.batchKey : ""].filter(Boolean).join("\n")
                    }
                }
                Caption {
                    visible: listing.count === 0 && !backend.busy
                    anchors.centerIn: parent
                    text: page.label(page.backups ? (page.backupView.total ? "没有符合条件的备份" : "暂无已禁用备份")
                                     : page.stateIndex ? "没有符合条件的启动项" : "没有发现启动入口")
                }
            }
        }
    }
    RowLayout {
        visible: !page.origins
        Layout.fillWidth: true
        spacing: 12
        Caption { text: page.backups ? page.label("显示 %1 / %2 项").arg(listing.count).arg(page.backupView.total)
                                    : page.label("启动入口共 %1 个").arg(listing.count) }
        Caption {
            objectName: "startupCheckText"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignRight
            color: page.hasSelection && page.backups ? page.tone(page.selected) : appearance.palette.muted
            text: page.hasSelection ? page.explanation(page.selected) : ""
        }
        GlassButton {
            objectName: "startupChange"
            text: page.backups ? "恢复启动入口…" : "备份并禁用…"
            primary: true
            enabled: page.hasSelection && backend.startupCanChange && !backend.busy
            onClicked: backend.changeStartup()
        }
    }
}
