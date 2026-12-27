import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 12
    readonly property bool compact: width < 720 * appearance.fontScale
    readonly property bool backups: backend.startupBackups
    readonly property var selected: backend.startupSelected
    readonly property var states: ["全部状态", "已启用", "已禁用", "已注册", "无法确认"]
    readonly property var codes: ["", "enabled", "disabled", "registered", "unknown"]
    property int stateIndex: 0
    readonly property string stateCode: codes[stateIndex]
    readonly property int nameWidth: compact ? 137 : Math.min(240, width * 0.23)
    readonly property int scopeWidth: Math.round((compact ? 96 : 112) * appearance.fontScale)
    readonly property int stateWidth: Math.round(102 * appearance.fontScale)
    readonly property var displayRows: backend.startups.map((row,index) => Object.assign({sourceIndex:index},row))
        .filter(row => !!row.disabled === page.backups && (page.backups || !page.stateCode
            || (row.approval || "registered") === page.stateCode))
    readonly property bool hasSelection: listing.currentIndex >= 0 && !!selected.name
    function label(key) { return appearance.localized(key, appearance.language) }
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
    }
    GlassTabBar {
        objectName: "startupTabs"
        Layout.fillWidth: true
        GlassButton {
            objectName: "startupEntriesTab"
            text: "启动项"; iconName: page.compact ? "" : "power"
            selected: !page.backups; quiet: true; selectionRail: true; enabled: !backend.busy
            onClicked: backend.setStartupBackups(false)
        }
        GlassButton {
            objectName: "startupBackupsTab"
            text: "已禁用备份"; iconName: page.compact ? "" : "restore"
            selected: page.backups; quiet: true; selectionRail: true; enabled: !backend.busy
            onClicked: backend.setStartupBackups(true)
        }
        Item { Layout.fillWidth: true }
        GlassButton {
            objectName: "windowsStartupSettings"
            visible: !page.backups
            text: page.compact ? "" : "Windows 启动应用"
            iconName: "external"; quiet: true; implicitHeight: 34
            enabled: !backend.busy
            Accessible.name: page.label("Windows 启动应用")
            onClicked: backend.openSystemTool(3)
            DarkTip { visible: parent.hovered; text: page.label("打开 Windows 启动应用，调整后返回这里重新核对。") }
        }
        GlassButton {
            objectName: "startupRecheck"
            text: page.compact && !page.backups ? "" : "重新核对"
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
    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        Caption {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            wrapMode: Text.Wrap
            color: backend.startupIncomplete ? appearance.palette.warning : appearance.palette.muted
            text: page.label(backend.startupIncomplete ? "部分启动项或备份无法读取或核对账户，已跳过并保留原项。"
                : page.backups ? "选择一份备份，查看恢复前的核验结果。"
                : "状态来自 Windows。仅登记的项目尚未确认启用，系统范围只读。")
        }
        ComboBox {
            id: stateFilter
            objectName: "startupStateFilter"
            visible: !page.backups
            enabled: !backend.busy
            implicitWidth: Math.round(145 * appearance.fontScale)
            implicitHeight: 35
            currentIndex: page.stateIndex
            model: page.states
            Accessible.name: page.label("启动状态")
            background: Rectangle {
                radius: 9
                color: Qt.alpha(appearance.palette.overlay, stateFilter.hovered ? 0.11 : 0.07)
                border.color: stateFilter.visualFocus ? appearance.primaryForeground : appearance.palette.line
            }
            contentItem: Caption {
                text: page.label(stateFilter.displayText)
                color: appearance.palette.text
                verticalAlignment: Text.AlignVCenter
                leftPadding: 12; rightPadding: 24
                elide: Text.ElideRight
            }
            indicator: LineIcon {
                name: "chevron"; width: 12; height: 12
                x: stateFilter.width-22; anchors.verticalCenter: parent.verticalCenter
                ink: appearance.palette.muted
                rotation: stateFilter.popup.visible ? 180 : 0
                Behavior on rotation { NumberAnimation { duration: Math.round(160 * appearance.motionScale) } }
            }
            delegate: GlassMenuItem {
                required property string modelData
                required property int index
                objectName: "startupFilter_" + index
                width: stateFilter.width-12
                text: modelData
                highlighted: stateFilter.highlightedIndex === index
            }
            popup: GlassPopup {
                y: stateFilter.height+5; width: stateFilter.width
                implicitHeight: contentItem.implicitHeight+12; padding: 6
                contentItem: ListView {
                    clip: true; implicitHeight: contentHeight
                    model: stateFilter.delegateModel; currentIndex: stateFilter.highlightedIndex
                }
            }
            onActivated: index => {
                page.stateIndex = index
                if (!page.displayRows.some(row => row.sourceIndex === backend.startupIndex))
                    backend.selectStartup(-1)
            }
        }
    }
    GlassPanel {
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
                Caption { text: page.label("范围"); Layout.preferredWidth: page.scopeWidth }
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
                                text: page.label(row.modelData.source || "")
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
                            text: page.label(row.modelData.scope)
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
                               page.explanation(row.modelData), row.modelData.approvalSource].filter(Boolean).join("\n")
                    }
                }
                Caption {
                    visible: listing.count === 0 && !backend.busy
                    anchors.centerIn: parent
                    text: page.label(page.backups ? "暂无已禁用备份" : page.stateIndex ? "没有符合条件的启动项" : "没有发现启动入口")
                }
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        Caption { text: page.label(page.backups ? "备份共 %1 份" : "启动入口共 %1 个").arg(listing.count) }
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
