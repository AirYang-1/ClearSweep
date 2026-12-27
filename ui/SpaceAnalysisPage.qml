import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    required property var analysis
    property bool showingFiles: false
    property bool showingHistory: false
    property bool showingChanges: false
    readonly property bool listingHistory: showingHistory && !showingChanges
    readonly property bool compact: width < 710 * appearance.fontScale
    readonly property var comparison: analysis.comparisonInfo
    readonly property bool noOverlap: showingChanges && comparison.partial === true && comparison.covered === 0
    spacing: 10

    function label(key) { return appearance.localized(key, appearance.language) }
    function report(text) { return appearance.localizedSpace(text, appearance.language) }

    function comparisonTitle() {
        if (!comparison.created) return ""
        const total = comparison.count
        const shown = analysis.changes.length
        const count = total > shown ? label("%1 项变化，显示前 %2 项").arg(total).arg(shown)
                                    : label("%1 项变化").arg(total)
        return comparison.created + " · " + (noOverlap ? label("没有可对比的项目") : count)
    }

    function sizeChange(row) {
        if (!row.before || !row.after) return ""
        if (row.before === "—") return label("仅本次记录 · %1").arg(row.after)
        if (row.after === "—") return label("仅历史记录 · %1").arg(row.before)
        return label("历史 %1 → 本次 %2").arg(row.before).arg(row.after)
    }

    function showComparison(identity) {
        if (analysis.compareSnapshot(identity)) {
            showingChanges = true
            backFromComparison.forceActiveFocus()
        }
    }
    Connections {
        target:page.analysis
        function onChanged(){if(!page.analysis.canSnapshot)page.showingChanges=false}
    }

    component Note: Text {
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
        color: appearance.palette.muted
        wrapMode: Text.Wrap
        Layout.fillWidth: true
    }
    RowLayout {
        Layout.fillWidth: true
        Text {
            objectName: "spacePath"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: page.analysis.path || page.label("空间分析")
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            color: appearance.palette.text
            font.pixelSize: Math.round(15 * appearance.fontScale)
            font.weight: Font.DemiBold
            HoverHandler { id: pathHover }
            DarkTip { visible: pathHover.hovered && parent.truncated; text: parent.text }
        }
        GlassButton {
            objectName: "spaceUpAction"
            text: "上一级"
            quiet: true
            enabled: page.analysis.canGoUp && !page.analysis.busy
            onClicked: page.analysis.up()
        }
        GlassButton {
            objectName: "rescanSpaceAction"
            text: "重新扫描"
            iconName: "refresh"
            quiet: true
            enabled: !!page.analysis.path && !page.analysis.busy
            onClicked: page.analysis.scan(page.analysis.path)
        }
        GlassButton {
            objectName: "spaceScanAction"
            text: page.analysis.stopping ? "正在停止…" : page.analysis.busy ? "取消扫描" : "选择盘或目录"
            iconName: page.analysis.busy ? "close" : "folder"
            primary: true
            enabled: !page.analysis.stopping
            onClicked: page.analysis.busy ? page.analysis.cancel() : page.analysis.choose()
        }
    }

    Note {
        objectName: "spaceScanStatus"
        visible: !!page.analysis.path && !!text
        text: page.report(page.analysis.status)
        color: page.analysis.statusWarning ? appearance.palette.warning : appearance.palette.muted
        maximumLineCount: 2; elide: Text.ElideRight
        HoverHandler { id: statusHover }
        DarkTip { visible: statusHover.hovered && parent.truncated; text: parent.text }
    }

    GlassTabBar {
        objectName:"spaceResultTabs"
        Layout.fillWidth: true
        spacing: 8
        GlassButton {
            objectName: "spaceDirectoriesTab"
            text: "大目录"
            selected: !page.showingFiles && !page.showingHistory
            quiet: true; selectionRail: true
            onClicked: {page.showingFiles = false; page.showingHistory = false; page.showingChanges = false}
        }
        GlassButton {
            objectName: "spaceFilesTab"
            text: "大文件"
            selected: page.showingFiles && !page.showingHistory
            quiet: true; selectionRail: true
            onClicked: {page.showingFiles = true; page.showingHistory = false; page.showingChanges = false}
        }
        GlassButton {
            objectName: "snapshotHistoryAction"
            text: "快照历史"
            selected: page.showingHistory
            quiet: true; selectionRail: true
            enabled: !!page.analysis.path
            onClicked: {
                page.showingFiles = false
                page.showingHistory = true
                page.showingChanges = false
                page.analysis.refreshSnapshots()
            }
        }
        Item { Layout.fillWidth: true }
        GlassButton {
            objectName:"saveSnapshotAction"
            text:page.analysis.canSnapshot && !page.analysis.canSaveSnapshot ? "快照已保存" : "保存快照"
            quiet:true
            enabled:page.analysis.canSaveSnapshot && !backend.busy
            onClicked:backend.saveSpaceSnapshot()
            DarkTip {visible:parent.hovered;text:page.label("新增一条本目录快照")}
        }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: page.showingHistory
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 3
            Note {
                objectName: "spaceComparisonTitle"
                visible: page.showingChanges
                text: page.comparisonTitle()
                color: appearance.palette.text; font.weight: Font.DemiBold
            }
            Note {
                objectName: "spaceSnapshotDetail"
                text: page.showingChanges ? page.report(page.analysis.comparisonCoverage)
                    : page.analysis.historyWarning ? page.report(page.analysis.historyWarning)
                    : page.label(page.analysis.canSnapshot ? "选择历史快照，与本次扫描对比。" : "完成扫描后可对比快照。")
                color: (page.showingChanges ? page.comparison.partial : !!page.analysis.historyWarning)
                       ? appearance.palette.warning : appearance.palette.muted
            }
        }
        GlassButton {
            id: backFromComparison
            objectName: "backToSnapshotHistory"
            visible: page.showingChanges
            text: "返回历史"
            quiet: true
            onClicked: page.showingChanges = false
        }
    }

    GlassPanel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ListView {
            id: entries
            objectName: "spaceResults"
            anchors.fill: parent
            anchors.margins: 8
            clip: true
            spacing: 3
            model: page.listingHistory ? page.analysis.snapshotHistory : page.showingChanges
                ? page.analysis.changes : page.showingFiles ? page.analysis.files : page.analysis.directories
            onModelChanged: positionViewAtBeginning()
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                required property var modelData
                required property int index
                width: ListView.view.width - 8
                height: Math.max(66, rowContent.implicitHeight + 18)
                radius: 10
                color: Qt.alpha(appearance.palette.overlay, hover.hovered ? 0.085 : 0.04)
                Behavior on color {
                    enabled: appearance.motionScale > 0
                    ColorAnimation { duration: Math.round(115 * appearance.motionScale) }
                }
                GridLayout {
                    id: rowContent
                    anchors.fill: parent
                    anchors.margins: 9
                    readonly property bool stackActions: page.showingFiles && page.compact
                    columns: stackActions ? 2 : 3
                    columnSpacing: 10
                    rowSpacing: 4
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.columnSpan: page.listingHistory ? 2 : 1
                        spacing: 3
                        HoverHandler { id: nameHover }
                        DarkTip { visible: nameHover.hovered && !page.listingHistory; text: row.modelData.path || "" }
                        Text {
                            objectName: "spaceItemName"
                            Layout.fillWidth: true
                            text: page.listingHistory ? (row.modelData.created || "") : (row.modelData.name || "")
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                            color: appearance.palette.text
                            font.pixelSize: Math.round(14 * appearance.fontScale)
                        }
                        Note {
                            objectName: "spaceItemDetail"
                            text: page.listingHistory ? page.report(row.modelData.coverage || "")
                                : page.showingChanges ? page.sizeChange(row.modelData)
                                : row.modelData.path || ""
                            wrapMode: page.showingHistory ? Text.Wrap : Text.NoWrap
                            elide: page.showingHistory ? Text.ElideNone : Text.ElideMiddle
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                        }
                    }
                    Text {
                        objectName: "spaceItemSize"
                        visible: !page.listingHistory
                        text: row.modelData.size || ""
                        horizontalAlignment: Text.AlignRight
                        font.pixelSize: Math.round(13 * appearance.fontScale)
                        font.weight: Font.DemiBold
                        color: !page.showingChanges ? appearance.palette.text
                               : text.startsWith("+") ? appearance.palette.warning : appearance.palette.success
                    }
                    RowLayout {
                        Layout.columnSpan: rowContent.stackActions ? 2 : 1
                        Layout.alignment: Qt.AlignRight
                        GlassButton {
                            objectName: "spaceDrillDown"
                            visible: !page.showingFiles && !page.showingHistory
                            text: "查看下一级"
                            enabled: !page.analysis.busy
                            onClicked: page.analysis.scan(row.modelData.path)
                        }
                        GlassButton {
                            visible:page.showingFiles && !page.showingChanges
                            objectName:"spaceExplainAction"
                            iconName:"info";implicitWidth:36;quiet:true
                            Accessible.name:page.label("解释此项")
                            enabled:!page.analysis.busy && !backend.busy
                            onClicked:backend.explainScanItem("disk",row.index,row.modelData.path)
                            DarkTip {visible:parent.hovered;text:page.label("解释此项")}
                        }
                        GlassButton {
                            visible:page.showingFiles && !page.showingChanges && !row.modelData.protectedData
                            objectName:"spaceRecycleAction"
                            text:"移入回收站…"
                            Layout.preferredWidth: Math.round(150 * appearance.fontScale)
                            quiet:true
                            enabled:!!row.modelData.modified && page.analysis.canRecycle && !backend.busy
                            onClicked:backend.recycleSpaceFile(row.modelData.path)
                        }
                        Text {
                            objectName: "protectedSpaceData"
                            visible: page.showingFiles && !page.showingChanges && !!row.modelData.protectedData
                            text: page.label(row.modelData.systemDataProtected ? "系统数据 · 只读"
                                : row.modelData.modelDataProtected ? "模型文件 · 只读" : "社交数据 · 只读")
                            Layout.preferredWidth: Math.round(150 * appearance.fontScale)
                            horizontalAlignment: Text.AlignHCenter
                            color: appearance.palette.warning
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                        }
                        GlassButton {
                            objectName: "compareSnapshotAction"
                            visible: page.listingHistory
                            text: "对比本次"
                            iconName: "history"
                            quiet: true
                            enabled: page.analysis.canSnapshot
                            onClicked: page.showComparison(row.modelData.id)
                        }
                        GlassButton {
                            visible: !page.listingHistory
                            text: "打开位置"
                            iconName: "folder"
                            quiet: true
                            onClicked: page.analysis.reveal(row.modelData.path)
                        }
                    }
                }
                HoverHandler { id: hover }
            }
            Text {
                anchors.centerIn: parent
                objectName: "spaceEmptyState"
                visible: !entries.count
                width: parent.width - 20; horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: page.label(page.analysis.busy ? "正在统计文件大小…" :
                    page.listingHistory ? "本目录暂无已保存的快照" :
                    page.noOverlap ? "两次扫描没有共同读完的项目，请重新扫描。" :
                    page.showingChanges ? "暂无可列出的变化" :
                    !page.showingFiles && page.analysis.files.length ? "没有子目录，可切换到「大文件」。" :
                    page.analysis.path ? "当前视图暂无结果" : "选择目录后开始扫描")
                color: appearance.palette.muted
            }
        }
    }
}
