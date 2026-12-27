import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "residualEvidencePage"
    spacing: 11
    property string group: ""
    property string selectedPath: ""
    readonly property var rows: backend.residuals.map((row, index) => ({row: row, index: index}))
    readonly property var shown: rows.filter(entry => !group || entry.row.kind === group)
    readonly property var chosen: shown.find(entry => entry.row.path === selectedPath) || shown[0] || ({})
    readonly property var item: chosen.row || ({})
    readonly property string summary: appearance.localizedReview(backend.cleanupSummary, appearance.language)

    function label(value) { return appearance.localized(value, appearance.language) }

    function rowTitle(row) {
        return row.kind === "注册表" ? row.path.split("\\").pop().replace(/ \[Registry(?:32|64)\]$/, "") : row.path
    }

    function rowSummary(row) {
        if (row.kind !== "注册表") return [label(row.kind), label(rowState(row)), (row.size || "").replace(" ", "\u00a0")].join(" · ")
        const view = row.path.endsWith("[Registry32]") ? "32 位" : "64 位"
        return [label(row.relatedRegistry ? "关联登记" : "所选登记"), label(view), label(rowState(row))].join(" · ")
    }

    function rowState(row) {
        if (row.included) return "随父目录处理"
        if (row.parent) return rows.some(entry => entry.row.path === row.parent && entry.row.canClean)
                               ? "随目录处理" : "内容预览"
        if (row.canClean) return row.kind === "注册表" ? "需单独确认" : "可审阅回收"
        if (row.registryBackup) return "可备份"
        return "诊断"
    }

    component DetailText: Text {
        color: appearance.palette.muted
        textFormat: Text.PlainText
        font.pixelSize: Math.round(12 * appearance.fontScale)
    }

    GlassPanel {
        Layout.fillWidth: true; implicitHeight: Math.max(68, header.implicitHeight + 26)
        RowLayout {
            id: header
            anchors.fill: parent; anchors.margins: 13; spacing: 10
            ColumnLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 4
                DetailText {
                    Layout.fillWidth: true; text: backend.cleanupName || page.label("尚未选择应用")
                    color: appearance.palette.text; font.pixelSize: Math.round(16 * appearance.fontScale)
                    font.weight: Font.DemiBold; elide: Text.ElideRight
                }
                DetailText {
                    objectName: "residualSummary"
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    color: backend.cleanupNeedsRescan ? appearance.palette.warning : appearance.palette.muted
                    text: page.summary; wrapMode: Text.Wrap
                }
            }
            GlassButton {
                objectName: "residualRetry"
                visible: backend.cleanupNeedsRescan
                text: "重新扫描"; iconName: "refresh"; implicitHeight: 34
                enabled: !backend.busy
                onClicked: backend.refresh()
            }
            GlassButton {
                objectName:"advancedEvidenceAction"
                visible:backend.canInspectEvidence;enabled:!backend.busy
                text:"高级证据";iconName:page.width<760?"":"layers";quiet:true;implicitHeight:34
                onClicked:backend.inspectEvidence()
                DarkTip {visible:parent.hovered;text:page.label("核对服务、COM、文件关联和 MSI 组件")}
            }
            GlassButton {
                objectName: "returnToBatchResiduals"
                visible: backend.fromBatchReview
                text: "返回批量审阅"; iconName: "layers"; quiet: true; implicitHeight: 34
                enabled: !backend.busy
                onClicked: backend.openBatchResiduals()
            }
        }
    }
    GlassTabBar {
        objectName: "residualGroupTabs"
        Layout.fillWidth: true; spacing: 6
        Repeater {
            model: [{kind:"", name:"全部"}, {kind:"文件夹", name:"目录"}, {kind:"文件", name:"文件"},
                    {kind:"快捷方式", name:"快捷方式"}, {kind:"注册表", name:"卸载登记"}]
            GlassButton {
                required property var modelData
                objectName: "residualGroup" + modelData.kind
                text: page.label(modelData.name) + " · " + page.rows.filter(entry => !modelData.kind || entry.row.kind === modelData.kind).length
                selected: page.group === modelData.kind
                quiet: true
                selectionRail: true
                Layout.fillWidth: true; implicitHeight: 35
                onClicked: page.group = modelData.kind
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
        transform: MotionOffset { id: groupMotion; distance: 7 }
        GlassPanel {
            Layout.fillWidth: true; Layout.fillHeight: true
            ListView {
                id: list
                objectName: "residueList"
                anchors.fill: parent; anchors.margins: 9; clip: true; spacing: 4
                model: page.shown
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: rowBox
                    required property var modelData
                    readonly property var entry: modelData.row
                    readonly property bool picked: page.item.path === entry.path
                    width: ListView.view.width; height: 65; radius: 9
                    color: !picked && hover.hovered ? Qt.alpha(appearance.palette.overlay,.067) : "transparent"
                    SelectionRow { anchors.fill: parent; visible: rowBox.picked; cornerRadius: 9 }
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 9; anchors.leftMargin: 17; spacing: 8
                        GlassCheckBox {
                            objectName: "residualCheckbox"
                            visible: rowBox.entry.kind === "文件夹"
                            enabled: rowBox.entry.canClean && !backend.busy
                            checked: rowBox.entry.selected
                            onClicked: backend.toggleResidual(rowBox.modelData.index, checked)
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 5
                            DetailText {
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: page.rowTitle(rowBox.entry); elide: Text.ElideMiddle; color: appearance.palette.text
                            }
                            DetailText {
                                Layout.fillWidth: true; elide: Text.ElideRight
                                text: page.rowSummary(rowBox.entry)
                            }
                        }
                    }
                    HoverHandler { id: hover }
                    TapHandler { onTapped: page.selectedPath = rowBox.entry.path }
                    activeFocusOnTab: true
                    Keys.onReturnPressed: page.selectedPath = entry.path
                    Accessible.role: Accessible.Button
                    Accessible.name: entry.path
                    Accessible.onPressAction: page.selectedPath = entry.path
                    DarkTip { visible: hover.hovered; text: rowBox.entry.path }
                }
                DetailText {
                    anchors.centerIn: parent; width: parent.width - 20
                    visible: !list.count; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                    text: backend.busy ? page.label("正在审阅关联路径…") : page.rows.length ? page.label("此类别没有结果") : page.summary
                }
            }
        }
        GlassPanel {
            Layout.preferredWidth: Math.min(360, page.width * .43); Layout.minimumWidth: 235; Layout.fillHeight: true
            ScrollView {
                id: detailScroll
                objectName: "residualDetailScroll"
                property string activePath: page.item.path || ""
                onActivePathChanged: contentItem.contentY = 0
                anchors.fill: parent; anchors.margins: 13; clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                transform: MotionOffset { id: evidenceMotion; horizontal: false; distance: 6 }
                ColumnLayout {
                    width: detailScroll.availableWidth; spacing: page.width < 720 ? 5 : 9
                    RowLayout {
                        Layout.fillWidth:true
                        DetailText {
                            Layout.fillWidth:true;wrapMode:Text.Wrap
                            text: page.label("证据详情"); color: appearance.palette.text; font.weight: Font.DemiBold
                        }
                        GlassButton {
                            objectName:"explainResidual"; visible:!!page.item.path;enabled:!backend.busy
                            iconName:"info"; quiet:true;implicitWidth:34;implicitHeight:30
                            Accessible.name:page.label("解释此项")
                            DarkTip {visible:parent.hovered;text:page.label("解释此项")}
                            onClicked:backend.explainScanItem("residual",page.chosen.index,page.item.path)
                        }
                    }
                    DetailText { visible: !page.item.path; Layout.fillWidth: true; text: page.label("选择一项查看路径、依据和可用操作。"); wrapMode: Text.Wrap }
                    DetailText {
                        visible: !!page.item.path; Layout.fillWidth: true; Layout.minimumWidth: 0
                        wrapMode: Text.Wrap
                        text: page.item.path || ""; color: appearance.palette.text
                    }
                    DetailText {
                        Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
                        visible: !!page.item.path; text: page.item.path ? page.rowSummary(page.item) : ""
                    }
                    DetailText {
                        objectName: "residualEvidence"
                        visible: !!page.item.evidence; Layout.fillWidth: true; wrapMode: Text.Wrap
                        text: appearance.localizedReview(page.item.evidence || "", appearance.language)
                    }
                    DetailText {
                        objectName: "residualRisk"
                        visible: !!page.item.risk; Layout.fillWidth: true; wrapMode: Text.Wrap
                        color: page.item.kind === "文件夹" && !page.item.canClean
                               ? appearance.palette.warning : appearance.palette.muted
                        text: appearance.localizedReview(page.item.risk || "", appearance.language)
                    }
                    GlassButton {
                        visible: !!page.item.parent; text: "查看所在目录"; iconName: "folder"
                        implicitHeight: 34
                        Layout.fillWidth: true; alignLeft: true; quiet: true
                        onClicked: {
                            page.selectedPath = page.item.parent
                            page.group = "文件夹"
                            list.positionViewAtIndex(page.shown.findIndex(entry => entry.row.path === page.selectedPath), ListView.Contain)
                        }
                    }
                    GlassButton {
                        visible: !!page.item.path && page.item.kind !== "注册表"; text: "在资源管理器中定位"
                        implicitHeight: 34
                        iconName: "external"; Layout.fillWidth: true; alignLeft: true; quiet: true
                        onClicked: backend.openResidualLocation(page.chosen.index)
                    }
                    GlassButton {
                        visible: !!page.item.path; text: "复制路径"
                        implicitHeight: 34
                        iconName: "copy"; Layout.fillWidth: true; alignLeft: true; quiet: true
                        onClicked: backend.copyResidualPath(page.chosen.index)
                    }
                    GlassButton {
                        objectName: "hideCleanupListingAction"
                        visible: page.item.kind === "注册表" && !page.item.relatedRegistry && backend.canHideListing
                        text: "隐藏清单条目…"; iconName: "eye"; Layout.fillWidth: true; enabled: !backend.busy
                        onClicked: backend.hideCleanupListing()
                    }
                    GlassButton {
                        objectName: "removeCleanupRegistryAction"
                        visible: page.item.kind === "注册表" && page.item.canClean
                        text: "备份后移除登记…"; iconName: "trash"; Layout.fillWidth: true; enabled: !backend.busy
                        onClicked: backend.removeRegistry()
                    }
                }
            }
        }
    }
    onGroupChanged: groupMotion.play(1)
    onSelectedPathChanged: evidenceMotion.play(1)
    RowLayout {
        Layout.fillWidth: true
        visible: backend.registryBackupActive
        spacing: 10
        ProgressBar {
            id: backupProgress
            objectName: "registryBackupProgress"
            Layout.fillWidth: true
            implicitHeight: 7
            to: Math.max(1,backend.registryBackupTotal)
            value: backend.registryBackupProcessed
            background: Rectangle { radius: height / 2; color: appearance.palette.line }
            contentItem: Item {
                Rectangle {
                    id: fill
                    property real paintedWidth: backupProgress.visualPosition * parent.width
                    width: appearance.motionScale > 0 ? paintedWidth : backupProgress.visualPosition * parent.width
                    height: parent.height
                    radius: height / 2
                    color: appearance.primaryForeground
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: appearance.primaryForeground }
                        GradientStop {
                            position:1
                            color:Qt.tint(appearance.primaryForeground,Qt.alpha("white",.44*Math.min(1,appearance.glowLevel/.7)))
                        }
                    }
                    Glow {
                        anchors.verticalCenter: parent.verticalCenter
                        x:parent.width-width/2
                        width:24;height:24
                        opacity: .9 * appearance.glowLevel
                        visible:parent.width>0 && opacity>0
                    }
                    Behavior on paintedWidth {
                        enabled: appearance.motionScale > 0 && backupProgress.visible
                        NumberAnimation {
                            duration: Math.round(270*appearance.motionScale)
                            easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
                        }
                    }
                }
            }
            Accessible.name: page.label("关联登记备份进度")
        }
        DetailText { text: page.label("已处理 %1 / %2").arg(backend.registryBackupProcessed).arg(backend.registryBackupTotal) }
    }
    RowLayout {
        Layout.fillWidth: true
        DetailText {
            Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
            text: page.label("已选 %1 个目录").arg(backend.cleanCount) + " · " + backend.cleanSize.replace(" ", "\u00a0")
        }
        GlassButton {
            objectName: "residualLockAction"; text: "文件占用"; iconName: "search"; quiet: true
            visible: page.group !== "注册表"; enabled: !backend.busy; onClicked: backend.openLocks("residual")
        }
        GlassButton {
            objectName: "backupRegistryGroupAction"
            visible: backend.registryBackupCount > 0
            text: "备份关联登记…"
            iconName: "restore"
            enabled: !backend.busy
            onClicked: backend.backupRegistryGroup()
        }
        GlassButton {
            objectName: "recycleResidualAction"; text: "移入回收站…"; iconName: "trash"; primary: true
            visible: page.group !== "注册表"
            enabled: backend.cleanCount > 0 && !backend.busy; onClicked: backend.recycle()
        }
    }
}
