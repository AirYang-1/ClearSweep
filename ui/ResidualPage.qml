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

    function rowTitle(row) {
        return row.kind === "注册表" ? row.path.split("\\").pop().replace(/ \[Registry(?:32|64)\]$/, "") : row.path
    }

    function rowSummary(row) {
        if (row.kind !== "注册表") return row.kind + " · " + rowState(row) + " · " + row.size
        const view = row.path.endsWith("[Registry32]") ? "32 位" : "64 位"
        return [row.relatedRegistry ? "关联登记" : "所选登记", view, rowState(row)].join(" · ")
    }

    function rowState(row) {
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
        Layout.fillWidth: true; implicitHeight: 68
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 13; spacing: 4
            DetailText {
                Layout.fillWidth: true; text: backend.cleanupName
                color: appearance.palette.text; font.pixelSize: Math.round(16 * appearance.fontScale)
                font.weight: Font.DemiBold; elide: Text.ElideRight
            }
            DetailText { Layout.fillWidth: true; text: backend.cleanupSummary; elide: Text.ElideRight }
        }
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 6
        Repeater {
            model: [{kind:"", name:"全部"}, {kind:"文件夹", name:"目录"}, {kind:"文件", name:"文件"},
                    {kind:"快捷方式", name:"快捷方式"}, {kind:"注册表", name:"卸载登记"}]
            GlassButton {
                required property var modelData
                objectName: "residualGroup" + modelData.kind
                text: modelData.name + " · " + page.rows.filter(entry => !modelData.kind || entry.row.kind === modelData.kind).length
                selected: page.group === modelData.kind
                quiet: !selected
                primary: selected
                light: selected ? .82 : hovered ? .16 : 0
                Layout.fillWidth: true; implicitHeight: 35
                onClicked: page.group = modelData.kind
                Rectangle {
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 3; anchors.horizontalCenter: parent.horizontalCenter
                    width: 18; height: 2; radius: 1; color: appearance.accentColor; visible: parent.selected
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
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
                    width: ListView.view.width; height: 65; radius: 9
                    color: page.item.path === entry.path ? Qt.alpha(appearance.accentColor, .14) : hover.hovered ? "#11FFFFFF" : "transparent"
                    border.color: page.item.path === entry.path ? Qt.alpha(appearance.accentColor, .4) : "transparent"
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 9; spacing: 8
                        CheckBox {
                            id: selection
                            objectName: "residualCheckbox"
                            visible: rowBox.entry.kind === "文件夹"
                            enabled: rowBox.entry.canClean && !backend.busy
                            checked: rowBox.entry.selected
                            onClicked: backend.toggleResidual(rowBox.modelData.index, checked)
                            indicator: Rectangle {
                                implicitWidth: 20; implicitHeight: 20; radius: 6
                                color: selection.checked ? Qt.alpha(appearance.accentColor, .4) : "#19FFFFFF"
                                border.color: selection.enabled ? appearance.accentColor : "#514C5B"
                                Text {
                                    anchors.centerIn: parent; text: "✓"; font.pixelSize: 15
                                    color: appearance.palette.text; visible: selection.checked
                                }
                            }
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
                    text: backend.busy ? "正在审阅关联路径…" : page.rows.length ? "此类别没有结果" : backend.cleanupSummary
                }
            }
        }
        GlassPanel {
            Layout.preferredWidth: Math.min(360, page.width * .43); Layout.minimumWidth: 235; Layout.fillHeight: true
            ScrollView {
                id: detailScroll
                anchors.fill: parent; anchors.margins: 13; clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: detailScroll.availableWidth; spacing: 9
                    DetailText { text: "证据详情"; color: appearance.palette.text; font.weight: Font.DemiBold }
                    DetailText { visible: !page.item.path; Layout.fillWidth: true; text: "选择一项查看路径、依据和可用操作。"; wrapMode: Text.Wrap }
                    DetailText {
                        visible: !!page.item.path; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                        text: page.item.path || ""; color: appearance.palette.text
                    }
                    DetailText { visible: !!page.item.path; text: page.item.path ? page.rowSummary(page.item) : "" }
                    DetailText {
                        visible: !!page.item.evidence; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                        text: page.item.evidence || ""
                    }
                    DetailText {
                        visible: !!page.item.risk; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                        text: page.item.risk || ""
                    }
                    GlassButton {
                        visible: !!page.item.parent; text: "查看所在目录"; iconName: "folder"
                        Layout.fillWidth: true; alignLeft: true; quiet: true
                        onClicked: {
                            page.selectedPath = page.item.parent
                            page.group = "文件夹"
                            list.positionViewAtIndex(page.shown.findIndex(entry => entry.row.path === page.selectedPath), ListView.Contain)
                        }
                    }
                    GlassButton {
                        visible: !!page.item.path && page.item.kind !== "注册表"; text: "在资源管理器中定位"
                        iconName: "external"; Layout.fillWidth: true; alignLeft: true; quiet: true
                        onClicked: backend.openResidualLocation(page.chosen.index)
                    }
                    GlassButton {
                        visible: !!page.item.path; text: "复制路径"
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
    RowLayout {
        Layout.fillWidth: true
        DetailText { text: "已选 " + backend.cleanCount + " 个目录 · " + backend.cleanSize }
        Item { Layout.fillWidth: true }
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
