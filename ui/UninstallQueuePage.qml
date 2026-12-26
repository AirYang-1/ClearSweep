import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "uninstallQueuePage"
    readonly property var queue: backend.uninstallQueue
    spacing: 12

    GlassPanel {
        Layout.fillWidth: true
        implicitHeight: summary.implicitHeight + 28
        radius: 13

        ColumnLayout {
            id: summary
            anchors.fill: parent
            anchors.margins: 14
            spacing: 7

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    color: appearance.palette.text
                    objectName: "queueSummary"
                    text: appearance.localized("%1 项待运行 · 共 %2 项", appearance.language)
                                    .arg(page.queue.pendingCount).arg(page.queue.rows.length)
                    font.pixelSize: Math.round(14 * appearance.fontScale)
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                GlassButton {
                    objectName: "queueBatchResiduals"
                    text: "批量审阅残留"
                    iconName: "layers"
                    quiet: true
                    implicitHeight: 34
                    visible: page.queue.available
                    enabled: page.queue.reviewableCount > 0 && !page.queue.running && !backend.busy
                    onClicked: backend.openBatchResiduals()
                }
                GlassButton {
                    text: "操作历史"
                    iconName: "clock"
                    quiet: true
                    implicitHeight: 34
                    onClicked: backend.navigate(5)
                }
                GlassButton {
                    objectName: "uninstallQueueRun"
                    visible: page.queue.available
                    text: page.queue.running
                          ? (page.queue.pauseRequested ? "正在暂停…" : "暂停队列")
                          : "运行队列"
                    primary: true
                    implicitHeight: 34
                    enabled: page.queue.running ? !page.queue.pauseRequested
                                                : page.queue.pendingCount > 0 && !backend.busy
                    onClicked: page.queue.running ? page.queue.pause() : page.queue.requestStart()
                }
                GlassButton {
                    visible: !page.queue.available
                    text: "重新读取"
                    implicitHeight: 34
                    onClicked: page.queue.open()
                }
            }
            Text {
                Layout.fillWidth: true
                color: page.queue.needsCheck && !page.queue.running ? appearance.palette.warning : appearance.palette.muted
                objectName: "queueFeedback"
                text: appearance.localizedReview(page.queue.feedback || "按加入顺序逐个启动原卸载器。", appearance.language)
                font.pixelSize: Math.round(12 * appearance.fontScale)
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                HoverHandler { id: feedbackHover }
                DarkTip { visible: feedbackHover.hovered && parent.truncated; text: parent.text }
            }
        }
    }

    ListView {
        id: list
        objectName: "uninstallQueueList"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 6
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        model: page.queue.rows

        delegate: GlassPanel {
            id: row
            required property var modelData
            readonly property string message: appearance.localizedReview(modelData.message, appearance.language)
            readonly property color statusColor: modelData.canReview ? appearance.palette.success
                                                   : modelData.state === "卸载中" ? appearance.primaryForeground
                                                   : modelData.state === "排队中" ? appearance.palette.muted
                                                   : appearance.palette.warning
            width: list.width - 8
            height: Math.max(69, contents.implicitHeight + 22)
            radius: 10

            RowLayout {
                id: contents
                anchors.fill: parent
                anchors.margins: 11
                spacing: 12

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: 5
                    Text {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: row.modelData.name
                        color: appearance.palette.text
                        textFormat: Text.PlainText
                        font.pixelSize: Math.round(14 * appearance.fontScale)
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Text {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: [row.modelData.version, row.message].filter(Boolean).join(" · ")
                        color: appearance.palette.muted
                        textFormat: Text.PlainText
                        font.pixelSize: Math.round(12 * appearance.fontScale)
                        elide: Text.ElideRight
                    }
                }
                Text {
                    Layout.minimumWidth: Math.round(85 * appearance.fontScale)
                    horizontalAlignment: Text.AlignRight
                    text: appearance.localized(row.modelData.state, appearance.language)
                    color: row.statusColor
                    font.pixelSize: Math.round(12 * appearance.fontScale)
                }
                GlassButton {
                    objectName: "queueReview-" + row.modelData.id
                    visible: row.modelData.canReview
                    text: "审阅残留"
                    quiet: true
                    implicitHeight: 34
                    enabled: !page.queue.running && !backend.busy
                    onClicked: page.queue.review(row.modelData.id)
                }
                GlassButton {
                    objectName: "queueRemove-" + row.modelData.id
                    text: "移出"
                    quiet: true
                    implicitHeight: 34
                    enabled: !page.queue.running && !backend.busy
                    onClicked: page.queue.remove(row.modelData.id)
                }
            }
            HoverHandler { id: rowHover }
            DarkTip {
                visible: rowHover.hovered
                text: [row.modelData.name, row.modelData.source + " [" + row.modelData.view + "]",
                       row.modelData.command, row.message].filter(Boolean).join("\n")
            }
        }

        ColumnLayout {
            anchors.centerIn: parent
            visible: list.count === 0 && page.queue.available
            spacing: 9
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: appearance.localized("队列为空", appearance.language)
                color: appearance.palette.text
                font.pixelSize: Math.round(15 * appearance.fontScale)
            }
            GlassButton {
                Layout.alignment: Qt.AlignHCenter
                objectName: "queueChooseApps"
                text: "选择软件"
                iconName: "apps"
                implicitHeight: 34
                enabled: !backend.busy
                onClicked: {
                    backend.navigate(0)
                    if (!backend.uninstallQueue.selecting)
                        backend.uninstallQueue.toggleSelection()
                }
            }
        }
    }
}
