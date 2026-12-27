import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "scanPlanPage"
    signal settingsRequested()
    readonly property var plan: backend.scanPlan
    readonly property var config: plan.settings
    readonly property var report: plan.report
    readonly property bool compact: width < 740 * appearance.fontScale
    readonly property bool available: !backend.busy && !config.blocked && !backend.uninstallQueue.running
    function label(key) { return appearance.localized(key || "",appearance.language) }
    function explain(part) { return part.labels.map(key => page.label(key)).join("  ·  ") }
    spacing: 9
    component Copy: Text {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        textFormat: Text.PlainText; wrapMode: Text.Wrap
        color: appearance.palette.muted; font.pixelSize: Math.round(12 * appearance.fontScale)
    }
    component Heading: Copy {
        color: appearance.palette.text
        font.pixelSize: Math.round(14 * appearance.fontScale); font.weight: Font.DemiBold
    }
    RowLayout {
        spacing: 8
        GlassButton {
            objectName: "reportSettings"
            text: "扫描提醒"; iconName: "settings"; implicitHeight: 35; sideInset: 9
            enabled: !backend.busy
            onClicked: page.settingsRequested()
        }
        Copy {
            objectName: "planTime"
            text: page.config.due ? page.label("提醒已到期") : page.config.next
                ? page.label("下次提醒") + "  " + page.config.next : page.label("提醒已关闭")
            elide: Text.ElideRight; wrapMode: Text.NoWrap
            HoverHandler { id: timeHover }
            DarkTip { visible: timeHover.hovered && parent.truncated; text: parent.text }
        }
        GlassButton {
            objectName: "exportScanReport"
            visible: page.report.ready
            text: "导出 CSV"; iconName: page.compact ? "" : "download"; quiet: true
            enabled: page.available; implicitHeight: 35; sideInset: 9
            onClicked: page.plan.exportReport()
        }
        GlassButton {
            objectName: "runReport"
            text: page.report.ready ? "重新生成" : "生成报告"
            iconName: page.compact ? "" : "search"; primary: true
            enabled: page.available; implicitHeight: 35; sideInset: 12
            onClicked: page.plan.preview()
        }
    }
    GlassPanel {
        visible: !!page.config.due
        Layout.fillWidth: true; implicitHeight: dueBox.implicitHeight+18
        RowLayout {
            id: dueBox
            anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            anchors.margins: 12; spacing: 7
            LineIcon { name: "clock"; ink: appearance.palette.warning }
            Copy {
                text: page.config.due + "   ·   " + page.label("等待确认，尚未扫描")
                color: appearance.palette.warning
            }
            GlassButton {
                objectName: "deferReport"; text: "延后 30 分钟"; sideInset: 9
                enabled: page.available; implicitHeight: 34
                onClicked: page.plan.dismiss(true)
            }
            GlassButton {
                objectName: "skipReport"; text: "跳过本次"; quiet: true; sideInset: 9
                enabled: page.available; implicitHeight: 34
                onClicked: page.plan.dismiss(false)
            }
        }
    }
    Copy {
        objectName: "planNotice"
        visible: !!text
        text: page.label(page.config.notice)
        color: page.config.blocked ? appearance.palette.warning : appearance.primaryForeground
    }
    Flickable {
        id: viewport
        objectName: "reportScroll"
        Layout.fillWidth: true; Layout.fillHeight: true
        clip: true; boundsBehavior: Flickable.StopAtBounds
        contentWidth: width; contentHeight: content.implicitHeight
        ScrollBar.vertical: ScrollBar { width: 6 }
        Connections { target: page.plan; function onChanged() { if (!page.report.ready) viewport.contentY=0 } }
        ColumnLayout {
            id: content
            width: Math.max(0,viewport.width-10)
            spacing: 10
            Heading {
                objectName: "reportStatus"
                text: page.report.summary ? page.label(page.report.summary) + (page.report.time ? "  ·  " + page.report.time : "")
                    : page.report.active ? page.label(page.report.active) : page.label("本次扫描队列")
                color: page.report.stopped ? appearance.palette.warning : appearance.palette.text
            }
            Copy { text: page.label(page.report.ready ? page.report.explanation : "按顺序核对所选范围，只生成统计，不执行清理。") }
            Repeater {
                model: page.report.queue
                GlassPanel {
                    id: group
                    required property int index
                    required property var modelData
                    readonly property var result: page.report.parts[index] || ({})
                    readonly property bool working: page.report.active===modelData.stage
                    objectName: "reportGroup" + index
                    Layout.fillWidth: true
                    implicitHeight: details.implicitHeight+28
                    border.color: working ? appearance.primaryForeground : appearance.palette.line
                    Behavior on border.color { ColorAnimation { duration: Math.round(160*appearance.motionScale) } }
                    ColumnLayout {
                        id: details
                        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14
                        spacing: 8
                        RowLayout {
                            spacing: 10
                            Rectangle {
                                implicitWidth: 27; implicitHeight: 27; radius: 8
                                color: Qt.alpha(appearance.accentColor,.11)
                                Text {
                                    anchors.centerIn: parent; text: group.index+1; color: appearance.primaryForeground
                                    font.pixelSize: Math.round(13 * appearance.fontScale); font.weight: Font.DemiBold
                                }
                            }
                            Heading {
                                objectName: "reportPart" + group.index
                                text: page.label(group.modelData.title)
                            }
                            Copy {
                                objectName: "reportPartState" + group.index
                                Layout.fillWidth: false
                                text: group.working ? page.label("正在扫描…") : group.result.state
                                    ? page.label(group.result.state) : page.label("待扫描")
                                color: group.working || group.result.state === "已核对" ? appearance.primaryForeground
                                    : group.result.state ? appearance.palette.warning : appearance.palette.muted
                            }
                        }
                        Copy {
                            visible: !group.result.rows?.length || !!group.result.version
                            text: group.result.version ? page.label("规则版本") + "   " + group.result.version : page.explain(group.modelData)
                        }
                        Repeater {
                            model: group.result.rows || []
                            Rectangle {
                                id: line
                                required property int index
                                required property var modelData
                                objectName: "planLine" + group.index + "_" + index
                                Layout.fillWidth: true
                                implicitHeight: values.implicitHeight + 16
                                radius: 8
                                color: Qt.alpha(appearance.accentColor,hover.hovered ? .11 : .045)
                                Behavior on color { ColorAnimation { duration: Math.round(140 * appearance.motionScale) } }
                                HoverHandler { id: hover }
                                RowLayout {
                                    id: values
                                    anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 12
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 12
                                    Copy {
                                        text: page.label(line.modelData.title)
                                        color: appearance.palette.text
                                    }
                                    Copy {
                                        text: page.label(line.modelData.state)
                                            + (group.modelData.title === "系统存储" ? "" : "   " + line.modelData.measured + "/" + line.modelData.count)
                                            + (line.modelData.gaps ? "   ·   " + page.label("跳过或范围提示") + " " + line.modelData.gaps : "")
                                    }
                                    Copy {
                                        objectName: "planAmount" + group.index + "_" + line.index
                                        Layout.fillWidth: false; Layout.preferredWidth: 102*appearance.fontScale
                                        horizontalAlignment: Text.AlignRight
                                        font.weight: Font.DemiBold; text: line.modelData.size; color: appearance.primaryForeground
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Copy {
                text: page.label(page.report.ready ? "仅在当前会话保留汇总，导出的 CSV 不含文件名和路径。"
                    : "可在扫描提醒中调整范围。保持提醒关闭也能手动生成报告。")
            }
        }
    }
}
