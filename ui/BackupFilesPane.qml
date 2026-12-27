import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassPanel {
    id: pane
    objectName: "backupFilesPane"
    signal recordsRequested(string filename)
    readonly property var catalog: backend.backupFiles
    property bool unmatched: false
    function label(key) { return appearance.localized(key, appearance.language) }
    function filter(number) {
        backend.filterBackupFiles(search.text, unmatched, number)
        listing.positionViewAtBeginning()
    }
    readonly property var types: ({ registry:"注册表备份", startup:"启动项备份", files:"独立文件备份", shell:"桌面集成" })
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 17
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            TextField {
                id: search
                objectName: "backupFileSearch"
                Layout.fillWidth: true; Layout.minimumWidth: 64
                implicitHeight: 38; leftPadding: 34; rightPadding: 12
                placeholderText: pane.label("文件名、备份编号或日期")
                Accessible.name: placeholderText
                color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
                selectByMouse: true; maximumLength: 128
                onTextChanged: pane.filter(1)
                background: Rectangle {
                    radius: 9
                    color: Qt.alpha(appearance.palette.overlay,.075)
                    border.color: search.activeFocus ? appearance.primaryForeground : appearance.palette.line
                    LineIcon { x: 10; anchors.verticalCenter: parent.verticalCenter; name: "search"; ink: appearance.palette.muted }
                }
            }
            GlassButton {
                objectName: "onlyUnlinkedBackups"
                text: "仅看未关联"; iconName: selected ? "check" : "layers"
                implicitHeight: 38
                selected: pane.unmatched
                Accessible.role: Accessible.CheckBox
                Accessible.checked: selected
                onClicked: { pane.unmatched = !pane.unmatched; pane.filter(1) }
            }
            Text {
                objectName: "backupFileCount"
                text: pane.catalog.loading ? pane.label("正在查找备份…") : pane.label("共 %1 项").arg(pane.catalog.total)
                color: appearance.palette.muted
            }
        }
        Text {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: pane.label("当前账户的 ClearSweep 备份。按修改时间排列，匹配操作记录不代表可以恢复。")
            color: appearance.palette.muted
            font.pixelSize: Math.round(12 * appearance.fontScale)
        }
        Text {
            objectName: "backupFileWarning"
            visible: !!text
            Layout.fillWidth: true; wrapMode: Text.Wrap
            color: appearance.palette.warning
            text: [pane.catalog.limited ? pane.label("已达查找上限，仅显示部分备份。") : "",
                   pane.catalog.skipped ? pane.label("跳过 %1 个无法核对的位置。").arg(pane.catalog.skipped) : ""]
                   .filter(Boolean).join("  ")
        }
        ListView {
            id: listing
            objectName: "backupFileList"
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true; spacing: 6
            model: pane.catalog.rows
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: entry
                required property var modelData
                required property int index
                width: listing.width - 12
                height: Math.max(70, content.implicitHeight + 20)
                color: Qt.alpha(appearance.palette.overlay, hover.hovered ? .088 : .04)
                Behavior on color { ColorAnimation { duration: Math.round(110*appearance.motionScale) } }
                radius: 10
                HoverHandler { id: hover }
                RowLayout {
                    id: content
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: parent.left; anchors.right: parent.right
                    anchors.margins: 13; spacing: 9
                    LineIcon {
                        name: entry.modelData.kind==="files" ? "folder" : entry.modelData.kind==="startup" ? "power" : "file"
                        ink: appearance.primaryForeground
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 4
                        Text {
                            objectName: "backupFileName"+entry.index
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: entry.modelData.name; textFormat: Text.PlainText
                            font.pixelSize: Math.round(13 * appearance.fontScale)
                            color: appearance.palette.text; elide: Text.ElideMiddle
                            HoverHandler { id: nameHover }
                            DarkTip { visible: nameHover.hovered && parent.truncated; text: parent.text }
                        }
                        Text {
                            objectName: "backupFileStatus"+entry.index
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: [pane.label(pane.types[entry.modelData.kind]),entry.modelData.modified,
                                   entry.modelData.matches ? pane.label("关联记录 %1").arg(entry.modelData.matches)
                                                           : pane.label("未匹配操作记录"),
                                   entry.modelData.missing ? pane.label("备份清单缺失") : ""].filter(Boolean).join("  ·  ")
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                            color: entry.modelData.missing ? appearance.palette.warning : appearance.palette.muted
                            wrapMode: Text.Wrap
                        }
                        Text {
                            visible: !!entry.modelData.batch
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: pane.label("批次") + "  " + entry.modelData.batch
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                            color: appearance.palette.muted; elide: Text.ElideMiddle
                            HoverHandler { id: batchHover }
                            DarkTip { visible: batchHover.hovered && parent.truncated; text: parent.text }
                        }
                    }
                    GlassButton {
                        objectName: "backupRelated"+entry.index
                        visible: entry.modelData.matches > 0
                        text: pane.width<725 ? "" : "查看记录"
                        iconName: "clock"; quiet: true; implicitHeight: 34
                        Accessible.name: pane.label("查看记录")
                        DarkTip { visible: parent.hovered; text: pane.label("查看记录") }
                        onClicked: pane.recordsRequested(entry.modelData.name)
                    }
                    GlassButton {
                        objectName: "backupLocate"+entry.index
                        text: "定位备份文件"; iconName: "folder"; implicitHeight: 34
                        onClicked: backend.locateBackupFile(entry.modelData.token)
                    }
                }
            }
            Text {
                objectName: "backupFilesEmpty"
                visible: listing.count===0
                anchors.centerIn: parent; width: Math.max(0,parent.width-24)
                text: pane.label(pane.catalog.loading ? "正在查找备份…" : pane.catalog.failed
                    ? "备份目录读取失败，请核对当前账户后刷新。" : pane.unmatched || search.text
                    ? "没有符合条件的备份" : "未找到支持的备份文件")
                color: pane.catalog.failed ? appearance.palette.warning : appearance.palette.muted
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
            }
        }
        RowLayout {
            visible: pane.catalog.pages > 1
            Layout.alignment: Qt.AlignHCenter
            GlassButton {
                objectName: "previousBackups"; iconName: "previous"; text: "上一页"
                enabled: pane.catalog.page>1; implicitHeight: 34
                onClicked: pane.filter(pane.catalog.page-1)
            }
            Text { text: pane.catalog.page+" / "+pane.catalog.pages; color: appearance.palette.text }
            GlassButton {
                objectName: "nextBackups"; iconName: "next"; text: "下一页"
                enabled: pane.catalog.page<pane.catalog.pages; implicitHeight: 34
                onClicked: pane.filter(pane.catalog.page+1)
            }
        }
    }
}
