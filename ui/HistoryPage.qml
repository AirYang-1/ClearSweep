import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "operationHistoryPage"
    property bool recovery: false
    property string recoveryGroup: ""
    property bool showPaths: false
    readonly property var visibleRows: backend.history.filter(row =>
        (!recovery || row.items.some(item => item.kind !== "登记备份失败")) &&
        (!recoveryGroup || row.group === recoveryGroup) &&
        (!searchBox.text || (row.app + " " + row.label + " " + row.state).toLowerCase().includes(searchBox.text.toLowerCase().trim())))
    readonly property var selected: backend.selectedHistory
    readonly property var detail: visibleRows.some(row => row.id === selected.id) ? selected : ({})
    readonly property var recoveryStatuses: backend.recoveryStatuses.record === detail.id
                                            ? backend.recoveryStatuses.states || [] : []
    spacing: 12

    function switchView(restore, group) {
        recovery = restore
        recoveryGroup = restore && group ? group : ""
        if (recoveryGroup) searchBox.clear()
        selectVisibleRecord()
    }

    function selectVisibleRecord() {
        if (visibleRows.length && !visibleRows.some(row => row.id === detail.id))
            backend.selectHistory(visibleRows[0].id)
    }

    function recoveryText(kind, status) {
        switch (status) {
        case "checking": return "正在核验…"
        case "present": return kind === "回收站" ? "仍在回收站" : "备份已找到"
        case "missing": return kind === "回收站" ? "未在回收站找到" : "备份已不存在"
        case "offline": return "回收项所在磁盘不可访问"
        case "incomplete": return "回收记录不完整"
        case "conflict": return "原位置已有同名项目"
        case "blocked": return "原位置暂不可用于恢复"
        case "registry-clear": return "备份校验通过 · 原视图无同名登记"
        case "registry-conflict": return "原视图已有同名登记"
        case "registry-original-present": return "备份校验通过 · 原位置仍有登记"
        case "registry-unlinked": return "备份已找到 · 旧记录缺少视图信息"
        case "startup-unlinked": return "旧记录缺少唯一备份编号"
        case "other-account": return "备份来自其他 Windows 账户"
        case "modified": return "注册表备份内容已变化"
        case "unknown": return "无法核验"
        default: return ""
        }
    }

    component LabelText: Text {
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
    }

    Text {
        text:"操作与恢复";color:appearance.palette.text
        font.pixelSize:Math.round(21 * appearance.fontScale);font.weight:Font.DemiBold
    }
    GlassTabBar {
        objectName: "historyTabs"
        Layout.fillWidth: true
        GlassButton { objectName:"operationHistoryTab";text: "操作历史"; iconName: "clock"; quiet:true; selectionRail:true; selected: !page.recovery; onClicked: page.switchView(false) }
        GlassButton {
            objectName: "recoveryCenterTab"
            text: "恢复中心"; iconName: "restore"; quiet:true; selectionRail:true; selected: page.recovery; onClicked: page.switchView(true)
        }
        GlassButton {objectName:"lockReviewTab";text:"占用与重试";iconName:"search";quiet:true;enabled:!backend.busy;onClicked:backend.openLocks("overview")}
        Item { Layout.fillWidth: true }
        GlassButton {
            text: page.showPaths ? "隐藏路径" : "显示路径"
            iconName: "eye"; quiet: true; onClicked: page.showPaths = !page.showPaths
        }
        GlassButton {
            objectName: "historyExportAction"
            text: "导出报告"
            iconName: "export"; primary: true
            enabled: !!page.detail.id && !backend.busy
            onClicked: backend.exportHistory(page.showPaths)
        }
    }
    RowLayout {
        Layout.fillWidth:true;visible:!!backend.historyAppName||!!page.recoveryGroup
        LabelText {
            text:backend.historyAppName ? "软件 · "+backend.historyAppName : "当前操作的关联备份"
            Layout.fillWidth:true;elide:Text.ElideRight
        }
        GlassButton {
            text:page.recoveryGroup?"查看所有备份":"查看所有软件的记录";quiet:true;implicitHeight:32
            onClicked:{
                page.recoveryGroup=""
                backend.clearHistoryApp()
                page.selectVisibleRecord()
            }
        }
    }
    LabelText {
        visible: !!backend.historyWarning; text: backend.historyWarning
        Layout.fillWidth: true; wrapMode: Text.Wrap
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 12
        GlassPanel {
            Layout.preferredWidth: Math.min(350, page.width * 0.39)
            Layout.minimumWidth: 200
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 13
                spacing: 9
                LabelText { text: page.recovery ? "包含回收项或备份的操作" : "最近操作" }
                TextField {
                    id: searchBox
                    objectName: "historySearch"
                    Layout.fillWidth: true
                    placeholderText: "搜索目标、操作或结果"
                    color: appearance.palette.text
                    placeholderTextColor: appearance.palette.muted
                    selectByMouse: true
                    onTextEdited: page.selectVisibleRecord()
                    background: Rectangle { radius: 9; color: Qt.alpha(appearance.palette.overlay, 0.094); border.color: searchBox.activeFocus ? appearance.primaryForeground : Qt.alpha(appearance.palette.overlay, 0.204) }
                }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: page.visibleRows
                    spacing: 6
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: recordRow
                        required property var modelData
                        width: ListView.view.width
                        height: Math.max(64, labels.implicitHeight + 18)
                        radius: 10
                        readonly property bool selected: modelData.id === page.detail.id
                        color: !selected && hit.hovered ? Qt.alpha(appearance.palette.overlay,.094) : "transparent"
                        border.color: selected ? "transparent" : Qt.alpha(appearance.palette.overlay,.141)
                        SelectionRow { anchors.fill: parent; visible: recordRow.selected }
                        ColumnLayout {
                            id: labels
                            anchors.left: parent.left; anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter; anchors.margins: 11; anchors.leftMargin: 19
                            spacing: 4
                            LabelText { text: recordRow.modelData.app; color: appearance.palette.text; elide: Text.ElideRight; Layout.fillWidth: true }
                            LabelText {
                                text: recordRow.modelData.label + " · " + recordRow.modelData.state
                                color: recordRow.selected ? appearance.palette.text : appearance.palette.muted
                                elide: Text.ElideRight; Layout.fillWidth: true
                            }
                        }
                        HoverHandler { id: hit }
                        TapHandler { onTapped: backend.selectHistory(recordRow.modelData.id) }
                        activeFocusOnTab: true
                        Keys.onReturnPressed: backend.selectHistory(modelData.id)
                        Accessible.role: Accessible.Button
                        Accessible.name: modelData.app + " · " + modelData.label + " · " + modelData.state
                        Accessible.onPressAction: backend.selectHistory(modelData.id)
                        DarkTip { visible: hit.hovered; text: recordRow.modelData.app + "\n" + recordRow.modelData.time }
                    }
                    LabelText {
                        anchors.centerIn: parent
                        visible: !page.visibleRows.length
                        text: searchBox.text ? "没有匹配的记录" : page.recovery ? "暂无关联备份" : "暂无操作记录"
                    }
                }
            }
        }
        GlassPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ScrollView {
                id: detailScroll
                anchors.fill: parent
                anchors.margins: 16
                clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: detailScroll.availableWidth
                    spacing: page.height < 590 ? 8 : 11
                    LabelText {
                        text: page.detail.app || (page.recovery ? "恢复入口" : "选择一条操作")
                        color: appearance.palette.text
                        font.pixelSize: Math.round(20 * appearance.fontScale)
                        font.weight: Font.DemiBold
                        Layout.fillWidth: true
                        wrapMode: Text.WrapAnywhere
                    }
                    LabelText {
                        visible: !!page.detail.id
                        text: (page.detail.label || "") + " · " + (page.detail.state || "") + " · " + (page.detail.time || "").replace("T", " ")
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                    }
                    LabelText {
                        visible: !!page.detail.id
                        text: page.showPaths ? (page.detail.message || "") : "路径和诊断详情已隐藏。导出将采用相同设置。"
                        Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                    }
                    LabelText {
                        visible: page.showPaths && !!page.detail.id
                        text: [page.detail.location, page.detail.source, ...(page.detail.requested || [])].filter(Boolean).join("\n")
                        Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                    }
                    GlassButton {
                        objectName:"historyLockReview"
                        visible:!page.recovery && ["uninstall","msi-uninstall","recycle"].includes(page.detail.action)
                        text:"核对占用与重试";iconName:"search";quiet:true;alignLeft:true;Layout.fillWidth:true
                        enabled:!backend.busy;onClicked:backend.openLocks("history")
                    }
                    GlassButton {
                        objectName:"historyRelatedRecovery"
                        visible:!page.recovery&&!!page.detail.group&&backend.history.some(row =>
                            row.group===page.detail.group&&row.items.some(item=>item.kind!=="登记备份失败"))
                        text:"查看关联备份";iconName:"restore";quiet:true;alignLeft:true;Layout.fillWidth:true
                        onClicked:page.switchView(true,page.detail.group)
                    }
                    Repeater {
                        model: page.detail.items || []
                        delegate: ColumnLayout {
                            id: recoveryItem
                            required property var modelData
                            required property int index
                            readonly property string checkStatus: page.recoveryStatuses[index] || ""
                            Layout.fillWidth: true
                            spacing: 4
                            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Qt.alpha(appearance.palette.overlay, 0.145) }
                            LabelText {
                                text: modelData.kind === "独立文件备份" ? modelData.kind + " · " + modelData.path.split(/[\\/]/).pop() : modelData.kind
                                color: appearance.palette.text
                                Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                            }
                            LabelText {
                                objectName: "recoveryStateLabel" + index
                                text: page.recoveryText(modelData.kind, recoveryItem.checkStatus)
                                visible: !!text
                                color: ["present", "registry-clear", "registry-original-present"].includes(recoveryItem.checkStatus) ? appearance.palette.success : appearance.palette.muted
                                Layout.fillWidth: true; wrapMode: Text.Wrap
                            }
                            LabelText {
                                objectName: "registryBackupView" + index
                                visible: !!text
                                text: modelData.view === "Registry32" ? "原登记视图 · 32 位" :
                                      modelData.view === "Registry64" ? "原登记视图 · 64 位" : ""
                                Layout.fillWidth: true; wrapMode: Text.Wrap
                            }
                            LabelText {
                                visible: page.showPaths
                                text: [modelData.path, modelData.backup].filter(Boolean).join("\n")
                                Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                            }
                            LabelText {
                                visible: page.showPaths && !!modelData.error
                                text: modelData.error || ""
                                Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                            }
                            GlassButton {
                                visible: modelData.kind !== "登记备份失败"
                                objectName: modelData.kind === "独立文件备份" ? "restoreFileBackupAction" :
                                            modelData.kind === "启动项备份" ? "locateStartupBackupAction" : ""
                                text: modelData.kind === "回收站" ? "复制原路径并打开回收站" :
                                      modelData.kind === "独立文件备份" ? "从备份恢复目录…" :
                                      modelData.kind === "注册表备份" ? "定位备份文件" :
                                      modelData.backup ? "定位启动项备份" : "转到启动管理"
                                iconName: modelData.kind === "独立文件备份" ? "restore" : "folder"
                                alignLeft: true; quiet: true; Layout.fillWidth: true
                                enabled: !backend.busy
                                onClicked: backend.openRecoveryItem(index)
                            }
                        }
                    }
                    LabelText {
                        visible: page.recovery; text: "系统恢复入口"; color: appearance.palette.text
                        Layout.topMargin: 8
                    }
                    GlassButton {
                        visible: page.recovery; text: "打开 Windows 回收站"; iconName: "trash"
                        alignLeft: true; quiet: true; Layout.fillWidth: true; onClicked: backend.openRecycleBin()
                    }
                    GlassButton {
                        visible: page.recovery; text: "查看注册表备份目录"; iconName: "folder"
                        alignLeft: true; quiet: true; Layout.fillWidth: true; onClicked: backend.openRegistryBackups()
                    }
                    GlassButton {
                        visible: page.recovery; text: "在启动管理恢复禁用项"; iconName: "power"
                        alignLeft: true; quiet: true; Layout.fillWidth: true; onClicked: backend.navigate(2)
                    }
                }
            }
        }
    }
}
