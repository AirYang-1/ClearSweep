import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "operationHistoryPage"
    property bool recovery: false
    readonly property bool filesOpen: backend.backupFiles.active
    readonly property bool protectionOpen: backend.systemProtection.active
    readonly property bool subview: filesOpen || protectionOpen
    property string recoveryGroup: ""
    property bool switching: false
    onRecoveryGroupChanged: updateFilter()
    onRecoveryChanged: updateFilter()
    property bool showPaths: false
    readonly property string query: searchBox.text.trim().toLowerCase()
    readonly property var visibleRows: backend.historyRows
    readonly property var detail: backend.selectedHistory
    readonly property string detailId: detail.id || ""
    readonly property var recoveryStatuses: backend.recoveryStatuses.record === detail.id
                                            ? backend.recoveryStatuses.states || [] : []
    spacing: 12
    onVisibleRowsChanged: Qt.callLater(page.showSelection)
    onDetailIdChanged: {
        copied.stop()
        if (detailScroll.contentItem) detailScroll.contentItem.contentY = 0
    }
    Timer { id: copied; interval: 1300 }

    function label(key) { return appearance.localized(key, appearance.language) }
    function target(row) { return row.activity || ["import-config","undo-config"].includes(row.action) ? label(row.app) : row.app }
    function summary(row) { return label(row.label) + " · " + label(row.state) }
    function updateFilter() {
        if (!switching && searchBox && backend.page === 5)
            backend.setHistoryView(query, recovery, recoveryGroup)
    }
    onQueryChanged: updateFilter()

    function switchView(restore, group) {
        backend.clearConfigScope()
        backend.showBackupFiles(false)
        backend.showSystemProtection(false)
        switching = true
        recovery = restore
        recoveryGroup = restore && group ? group : ""
        if (recoveryGroup) searchBox.clear()
        switching = false
        updateFilter()
    }

    function showSelection() {
        if (!records || !visibleRows.length) return
        const index = visibleRows.findIndex(row => row.id === detailId)
        if (index > 0) records.positionViewAtIndex(index, ListView.Contain)
        else records.positionViewAtBeginning()
    }

    function recoveryText(kind, status) {
        if (kind === "独立文件备份" || kind === "启动项备份")
            return backend.backupCheckText(status || "checking")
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
            text: page.label(page.protectionOpen ? "系统恢复" : page.filesOpen ? "备份文件" : "操作与恢复")
            color: appearance.palette.text
            font.pixelSize: Math.round(21 * appearance.fontScale)
            font.weight: Font.DemiBold
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        GlassButton {
            objectName: "backupFilesAction"
            visible: page.recovery
            selected: page.subview
            text: page.subview ? "返回恢复中心" : "备份文件"
            iconName: page.subview ? "previous" : "folder"
            onClicked: page.protectionOpen ? backend.showSystemProtection(false) : backend.showBackupFiles(!page.filesOpen)
        }
        GlassButton {
            objectName: "historyPathsAction"
            visible: !page.subview
            text: page.showPaths ? "隐藏路径" : "显示路径"
            iconName: "eye"; quiet: true; selected: page.showPaths
            onClicked: page.showPaths = !page.showPaths
        }
        GlassButton {
            objectName: "historyExportAction"
            visible: !page.subview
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
        GlassButton {
            objectName: "systemProtectionAction"
            text: "还原点"; iconName: "clock"; sideInset: 10
            visible: page.recovery && !page.subview
            enabled: !backend.busy
            onClicked: backend.showSystemProtection(true)
        }
    }
    RowLayout {
        Layout.fillWidth:true;visible:!page.subview&&(!!backend.historyAppName||!!page.recoveryGroup||backend.configHistoryOnly)
        LabelText {
            text: [page.recoveryGroup ? page.label("当前操作的关联备份") : "",
                   backend.historyAppName,backend.configHistoryOnly?page.label("配置变更记录"):""].filter(Boolean).join(" · ")
            Layout.fillWidth:true;elide:Text.ElideRight
        }
        GlassButton {
            objectName: "historyClearScope"
            text: backend.configHistoryOnly?"全部操作记录":page.recoveryGroup ? (backend.historyAppName ? "查看此软件的备份" : "查看所有备份") : "查看所有软件的记录"
            quiet:true;implicitHeight:32
            onClicked:{
                if (backend.configHistoryOnly) backend.clearConfigScope()
                else if (page.recoveryGroup) page.recoveryGroup = ""
                else backend.clearHistoryApp()
            }
        }
    }
    LabelText {
        objectName: "historyReadWarning"
        visible: !page.protectionOpen && !!backend.historyWarning
        text: appearance.localizedReview(backend.historyWarning, appearance.language)
        color: appearance.palette.warning
        Layout.fillWidth: true; wrapMode: Text.Wrap
    }
    Loader {
        Layout.fillWidth: true; Layout.fillHeight: true
        active: page.protectionOpen
        visible: active
        sourceComponent: SystemProtectionPane {}
    }
    Loader {
        Layout.fillWidth: true; Layout.fillHeight: true
        active: page.filesOpen
        visible: active
        sourceComponent: BackupFilesPane {
            onRecordsRequested: filename => {
                backend.clearHistoryApp()
                page.switchView(true)
                searchBox.text = filename
                page.updateFilter()
            }
        }
    }
    RowLayout {
        visible: !page.subview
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
                    text: backend.historyLoading ? page.label("正在读取操作历史…")
                          : page.label(page.recovery ? "备份与回收项" : "操作历史") + " · " + backend.historyTotal
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                }
                TextField {
                    id: searchBox
                    objectName: "historySearch"
                    Layout.fillWidth: true
                    placeholderText: page.label("软件、操作、结果或编号")
                    Accessible.name: placeholderText
                    color: appearance.palette.text
                    placeholderTextColor: appearance.palette.muted
                    selectByMouse: true
                    background: Rectangle { radius: 9; color: Qt.alpha(appearance.palette.overlay, 0.094); border.color: searchBox.activeFocus ? appearance.primaryForeground : Qt.alpha(appearance.palette.overlay, 0.204) }
                }
                ListView {
                    id: records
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
                                text: page.target(recordRow.modelData)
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
                        Accessible.name: page.target(modelData) + " · " + page.summary(modelData) + "\n" + modelData.time
                        Accessible.onPressAction: backend.selectHistory(modelData.id)
                        DarkTip { visible: hit.hovered; text: recordRow.Accessible.name }
                    }
                    LabelText {
                        anchors.centerIn: parent
                        visible: !backend.historyLoading && !page.visibleRows.length
                        text: page.label(page.query ? "没有匹配的记录" : page.recovery ? "暂无关联备份" : "暂无操作记录")
                        width: parent.width; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: backend.historyPages > 1
                    GlassButton {
                        objectName: "historyPrevious"
                        Accessible.name: page.label("上一页")
                        quiet: true; iconName: "previous"
                        implicitWidth: 38; implicitHeight: 32
                        enabled: backend.historyPage > 1
                        onClicked: backend.goToHistoryPage(backend.historyPage - 1)
                        DarkTip { visible: parent.hovered; text: page.label("上一页") }
                    }
                    LabelText {
                        objectName: "historyPageNumber"
                        Layout.fillWidth: true
                        text: backend.historyPage + "  /  " + backend.historyPages
                        color: appearance.palette.text
                        horizontalAlignment: Text.AlignHCenter
                    }
                    GlassButton {
                        objectName: "historyNext"
                        Accessible.name: page.label("下一页")
                        quiet: true; iconName: "next"
                        implicitWidth: 38; implicitHeight: 32
                        enabled: backend.historyPage < backend.historyPages
                        onClicked: backend.goToHistoryPage(backend.historyPage + 1)
                        DarkTip { visible: parent.hovered; text: page.label("下一页") }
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
                        text: page.target(page.detail) || page.label(page.recovery ? "恢复中心" : "选择一条操作")
                        color: appearance.palette.text
                        font.pixelSize: Math.round(20 * appearance.fontScale)
                        font.weight: Font.DemiBold
                        Layout.fillWidth: true
                        wrapMode: Text.WrapAnywhere
                    }
                    LabelText {
                        visible: !!page.detail.id
                        objectName: "historySummary"
                        text: page.detailId ? page.summary(page.detail) + (page.width < 760 ? "\n" : " · ") +
                                              page.detail.time.replace("T", " ") : ""
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                    }
                    LabelText {
                        objectName: "historyPendingNotice"
                        visible: page.detail.state === "待核对"
                        text: page.label("结果尚未确认。请先检查实际状态，避免重复执行。")
                        color: appearance.palette.warning
                        Layout.fillWidth: true; wrapMode: Text.Wrap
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
                        text: page.detail.reviewScope || page.detail.activity
                              ? backend.historyReviewDetails(page.showPaths, appearance.language) : ""
                        color: page.detail.irreversible || (page.detail.activity && page.detail.state !== "完成")
                               ? appearance.palette.warning : appearance.palette.text
                        Layout.fillWidth: true; wrapMode: Text.Wrap
                    }
                    RowLayout {
                        visible: !!page.detailId
                        Layout.fillWidth: true
                        spacing: 8
                        LabelText { text: page.label("操作编号") }
                        LabelText {
                            id: operationId
                            objectName: "historyOperationId"
                            text: page.detailId
                            elide: Text.ElideMiddle
                            Layout.fillWidth: true; Layout.preferredWidth: 0
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                            HoverHandler { id: idHover }
                            DarkTip { visible: idHover.hovered && operationId.truncated; text: page.detailId }
                        }
                        GlassButton {
                            objectName: "historyCopyId"
                            Accessible.name: page.label(copied.running ? "已复制" : "复制操作编号")
                            quiet: true; implicitWidth: 32; implicitHeight: 30
                            iconName: copied.running ? "check" : "copy"
                            onClicked: if (backend.copyHistoryId(page.detailId)) copied.restart()
                            DarkTip { visible: parent.hovered; text: page.label(copied.running ? "已复制" : "复制操作编号") }
                        }
                    }
                    LabelText {
                        visible: page.showPaths && !!text
                        text: [page.detail.location, page.detail.source,
                               ...(page.detail.reviewScope || page.detail.spaceReceipt ? [] : page.detail.requested || [])].filter(Boolean).join("\n")
                        Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                    }
                    GlassPanel {
                        visible:!page.recovery && ["import-config","undo-config"].includes(page.detail.action) && !!page.detail.settingsCount
                        Layout.fillWidth:true
                        implicitHeight:impact.implicitHeight+24
                        ColumnLayout {
                            id:impact;anchors.fill:parent;anchors.margins:12;spacing:7
                            readonly property var tally:page.detail.settingsCount||{}
                            LabelText {
                                Layout.fillWidth:true;wrapMode:Text.Wrap
                                color:appearance.palette.text;font.weight:Font.DemiBold
                                text:page.label("已核实 %1 / %2 项").arg(impact.tally.applied||0)
                                     .arg((impact.tally.layout||0)+(impact.tally.assignments||0)+(impact.tally.rules||0))
                            }
                            LabelText {
                                Layout.fillWidth:true;wrapMode:Text.Wrap
                                objectName:"historyConfigImpact"
                                text:[["列与分组显示","layout"],["分组与收藏","assignments"],["扫描排除规则","rules"]]
                                    .filter(r=>impact.tally[r[1]]).map(r=>page.label(r[0])+"  "+impact.tally[r[1]]).join("    ·    ")
                            }
                        }
                    }
                    GlassButton {
                        objectName:"historyConfigReview"
                        visible:!page.recovery && ["import-config","undo-config"].includes(page.detail.action)
                        text:"核对配置差异";iconName:"layers";quiet:true;alignLeft:true;Layout.fillWidth:true
                        enabled:!backend.busy && !backend.historyLoading
                        onClicked:backend.previewConfigHistory()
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
                            readonly property bool fileBackup: modelData.kind === "独立文件备份"
                            readonly property bool canInspect: fileBackup || modelData.kind === "启动项备份"
                            Layout.fillWidth: true
                            spacing: 4
                            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Qt.alpha(appearance.palette.overlay, 0.145) }
                            LabelText {
                                text: page.label(modelData.kind) + (modelData.kind === "独立文件备份" ? " · " + modelData.path.split(/[\\/]/).pop() : "")
                                color: appearance.palette.text
                                Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                            }
                            RowLayout {
                                Layout.fillWidth: true; spacing: 4
                                visible: !!checkLabel.text
                                LabelText {
                                    id: checkLabel
                                    objectName: "recoveryStateLabel" + index
                                    text: page.label(page.recoveryText(modelData.kind, recoveryItem.checkStatus))
                                    color: ["present", "registry-clear", "registry-original-present"].includes(recoveryItem.checkStatus)
                                           ? appearance.palette.success : recoveryItem.checkStatus === "checking"
                                           ? appearance.palette.muted : appearance.palette.warning
                                    Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
                                }
                                GlassButton {
                                    objectName: "recheckBackup" + index
                                    visible: recoveryItem.canInspect
                                    Accessible.name: page.label("重新核对")
                                    quiet: true; iconName: "refresh"; implicitWidth: 34; implicitHeight: 32
                                    enabled: !backend.busy && recoveryItem.checkStatus !== "checking"
                                    onClicked: backend.refreshRecoveryStatuses()
                                    DarkTip { visible: parent.hovered; text: page.label("重新核对") }
                                }
                                GlassButton {
                                    objectName: "browseBackup" + index
                                    visible: recoveryItem.canInspect
                                    Accessible.name: page.label("打开备份目录")
                                    quiet: true; iconName: "folder"; implicitWidth: 34; implicitHeight: 32
                                    onClicked: backend.openBackupFolder(index)
                                    DarkTip { visible: parent.hovered; text: page.label("打开备份目录") }
                                }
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
                                enabled: !backend.busy && (!recoveryItem.fileBackup || recoveryItem.checkStatus === "present")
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
