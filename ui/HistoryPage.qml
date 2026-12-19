import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "operationHistoryPage"
    property bool recovery: false
    property string recoveryGroup: ""
    onRecoveryGroupChanged: backend.setRecoveryGroup(recoveryGroup)
    property bool showPaths: false
    readonly property string query: searchBox.text.trim().toLowerCase()
    readonly property var visibleRows: backend.history.filter(row =>
        (!recovery || row.items.some(item => item.kind !== "登记备份失败")) &&
        (!query || page.matches(row)))
    readonly property var selected: backend.selectedHistory
    readonly property var detail: visibleRows.some(row => row.id === selected.id) ? selected : ({})
    readonly property string detailId: detail.id || ""
    readonly property var recoveryStatuses: backend.recoveryStatuses.record === detail.id
                                            ? backend.recoveryStatuses.states || [] : []
    spacing: 12
    onVisibleRowsChanged: Qt.callLater(page.selectVisibleRecord)
    onDetailIdChanged: if (detailScroll.contentItem) detailScroll.contentItem.contentY = 0

    function label(key) { return appearance.localized(key, appearance.language) }
    function summary(row) { return label(row.label) + " · " + label(row.state) }
    function matches(row) {
        const name = row.app.toLowerCase()
        if (name.includes(query)) return true
        if ((row.reviewScope || []).some(root => root.links.some(link => link.app.toLowerCase().includes(query)))) return true
        const keywords = appearance.historyKeywords(row.label, row.state)
        return keywords.includes(query) || (query.includes(" ") &&
            keywords.split("\n").some(pair => (name + " " + pair).includes(query)))
    }

    function switchView(restore, group) {
        recovery = restore
        recoveryGroup = restore && group ? group : ""
        if (recoveryGroup) searchBox.clear()
    }

    function selectVisibleRecord() {
        if (visibleRows.length && !detailId)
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

    RowLayout {
        Layout.fillWidth: true
        Text {
            text: page.label("操作与恢复")
            color: appearance.palette.text
            font.pixelSize: Math.round(21 * appearance.fontScale)
            font.weight: Font.DemiBold
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        GlassButton {
            objectName: "historyPathsAction"
            text: page.showPaths ? "隐藏路径" : "显示路径"
            iconName: "eye"; quiet: true; selected: page.showPaths
            onClicked: page.showPaths = !page.showPaths
        }
        GlassButton {
            objectName: "historyExportAction"
            text: "导出报告"
            iconName: "export"; primary: true
            enabled: !!page.detailId && !backend.busy
            onClicked: backend.exportHistory(page.showPaths, appearance.language)
        }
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
    }
    RowLayout {
        Layout.fillWidth:true;visible:!!backend.historyAppName||!!page.recoveryGroup
        LabelText {
            text: [page.recoveryGroup ? page.label("当前操作的关联备份") : "",
                   backend.historyAppName].filter(Boolean).join(" · ")
            Layout.fillWidth:true;elide:Text.ElideRight
        }
        GlassButton {
            objectName: "historyClearScope"
            text: page.recoveryGroup ? (backend.historyAppName ? "查看此软件的备份" : "查看所有备份") : "查看所有软件的记录"
            quiet:true;implicitHeight:32
            onClicked:{
                if (page.recoveryGroup) page.recoveryGroup = ""
                else backend.clearHistoryApp()
            }
        }
    }
    LabelText {
        visible: !!backend.historyWarning
        text: appearance.localizedReview(backend.historyWarning, appearance.language)
        color: appearance.palette.warning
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
                LabelText {
                    objectName: "historyCount"
                    text: page.label(page.recovery ? "备份与回收项" : "最近操作") + " · " + page.visibleRows.length
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                }
                TextField {
                    id: searchBox
                    objectName: "historySearch"
                    Layout.fillWidth: true
                    placeholderText: page.label("搜索目标、操作或结果")
                    Accessible.name: placeholderText
                    color: appearance.palette.text
                    placeholderTextColor: appearance.palette.muted
                    selectByMouse: true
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
                            LabelText {
                                text: recordRow.modelData.app
                                color: appearance.palette.text; font.weight: Font.DemiBold
                                elide: Text.ElideRight; Layout.fillWidth: true
                            }
                            LabelText {
                                text: page.label(recordRow.modelData.label)
                                elide: Text.ElideRight; Layout.fillWidth: true
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                LabelText {
                                    objectName: "historyRowState"
                                    text: page.label(recordRow.modelData.state)
                                    color: recordRow.modelData.state === "完成" ? appearance.palette.success :
                                           recordRow.modelData.state === "已取消" ? appearance.palette.muted : appearance.palette.warning
                                }
                                LabelText {
                                    readonly property string stamp: recordRow.modelData.time.replace("T", " ")
                                    text: stamp.slice(width >= 118 ? 0 : width >= 83 ? 5 : 11, 16)
                                    Layout.fillWidth: true; Layout.preferredWidth: 0
                                    font.pixelSize: Math.round(11 * appearance.fontScale)
                                    horizontalAlignment: Text.AlignRight; elide: Text.ElideLeft
                                }
                            }
                        }
                        HoverHandler { id: hit }
                        TapHandler { onTapped: backend.selectHistory(recordRow.modelData.id) }
                        activeFocusOnTab: true
                        Keys.onReturnPressed: backend.selectHistory(modelData.id)
                        Accessible.role: Accessible.Button
                        Accessible.name: modelData.app + " · " + page.summary(modelData) + "\n" + modelData.time
                        Accessible.onPressAction: backend.selectHistory(modelData.id)
                        DarkTip { visible: hit.hovered; text: recordRow.Accessible.name }
                    }
                    LabelText {
                        anchors.centerIn: parent
                        visible: !page.visibleRows.length
                        text: page.label(page.query ? "没有匹配的记录" : page.recovery ? "暂无关联备份" : "暂无操作记录")
                        width: parent.width; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter
                    }
                }
            }
        }
        GlassPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ScrollView {
                id: detailScroll
                objectName: "historyDetailScroll"
                anchors.fill: parent
                anchors.margins: 16
                clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: detailScroll.availableWidth
                    spacing: page.height < 590 ? 8 : 11
                    LabelText {
                        text: page.detail.app || page.label(page.recovery ? "恢复中心" : "选择一条操作")
                        color: appearance.palette.text
                        font.pixelSize: Math.round(20 * appearance.fontScale)
                        font.weight: Font.DemiBold
                        Layout.fillWidth: true
                        wrapMode: Text.WrapAnywhere
                    }
                    LabelText {
                        visible: !!page.detail.id
                        objectName: "historySummary"
                        text: page.detailId ? page.summary(page.detail) + (width < 405 ? "\n" : " · ") +
                                              page.detail.time.replace("T", " ") : ""
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                    }
                    LabelText {
                        visible: !!page.detail.id
                        objectName: "historyDiagnostic"
                        text: page.showPaths ? appearance.localizedReview(page.detail.message || "", appearance.language)
                                             : page.label("路径和诊断详情已隐藏。导出将采用相同设置。")
                        Layout.fillWidth: true; wrapMode: Text.Wrap
                    }
                    LabelText {
                        objectName: "historyReviewDetails"
                        visible: !!text
                        text: page.detail.reviewScope ? backend.historyReviewDetails(page.showPaths, appearance.language) : ""
                        color: appearance.palette.text
                        Layout.fillWidth: true; wrapMode: Text.Wrap
                    }
                    LabelText {
                        visible: page.showPaths && !!text
                        text: [page.detail.location, page.detail.source, ...(page.detail.reviewScope ? [] : page.detail.requested || [])].filter(Boolean).join("\n")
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
                        visible:!page.recovery&&!!page.detail.group&&backend.hasRelatedRecovery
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
                                text: page.label(modelData.kind) + (modelData.kind === "独立文件备份" ? " · " + modelData.path.split(/[\\/]/).pop() : "")
                                color: appearance.palette.text
                                Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                            }
                            LabelText {
                                objectName: "recoveryStateLabel" + index
                                text: page.label(page.recoveryText(modelData.kind, recoveryItem.checkStatus))
                                visible: !!text
                                color: ["present", "registry-clear", "registry-original-present"].includes(recoveryItem.checkStatus)
                                       ? appearance.palette.success : recoveryItem.checkStatus === "checking"
                                       ? appearance.palette.muted : appearance.palette.warning
                                Layout.fillWidth: true; wrapMode: Text.Wrap
                            }
                            LabelText {
                                objectName: "registryBackupView" + index
                                visible: !!text
                                text: modelData.view === "Registry32" ? page.label("原登记视图 · 32 位") :
                                      modelData.view === "Registry64" ? page.label("原登记视图 · 64 位") : ""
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
                        visible: page.recovery; text: page.label("系统恢复入口"); color: appearance.palette.text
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
