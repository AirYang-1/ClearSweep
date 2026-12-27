import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "uninstallQueuePage"
    readonly property var queue: backend.uninstallQueue
    spacing: 12

    readonly property var policy: queue.options
    readonly property bool narrow: width < 785 * appearance.fontScale
    property bool advanced: false
    property int attentionIndex: -1
    function tr(text) { return appearance.localized(text,appearance.language) }
    function nextAttention() {
        const rows=list.model
        for (let offset=1;offset<=rows.length;offset++) {
            const index=(attentionIndex+offset)%rows.length
            if (rows[index].check?.attention) {
                attentionIndex=index
                list.positionViewAtIndex(index,ListView.Contain)
                return
            }
        }
    }

    component QueueOption: RowLayout {
        id:option
        required property string label
        required property string note
        required property string key
        Layout.fillWidth:true
        Layout.minimumWidth:0
        spacing:9
        Text {
            Layout.fillWidth:true;Layout.minimumWidth:0
            text:option.label;textFormat:Text.PlainText
            color:appearance.palette.text;font.weight:Font.Medium
            font.pixelSize:Math.round(13*appearance.fontScale)
            wrapMode:Text.Wrap
        }
        GlassSwitch {
            objectName:"queueOption_"+option.key
            Accessible.name:option.label;Accessible.description:option.note
            enabled:page.queue.available && !page.queue.running && !backend.busy
            checked:page.policy[option.key]===true
            onToggled:page.queue.choose(option.key,checked)
            DarkTip {visible:parent.hovered;text:option.note}
        }
    }

    GlassPanel {
        Layout.fillWidth:true
        implicitHeight:summary.implicitHeight+26
        radius:13

        ColumnLayout {
            id:summary
            anchors.fill:parent
            anchors.margins:13
            spacing:8

            RowLayout {
                Layout.fillWidth:true
                spacing:8
                Text {
                    Layout.fillWidth:true;Layout.minimumWidth:0
                    color:appearance.palette.text
                    objectName:"queueSummary"
                    text:page.tr("%1 项待运行 · 共 %2 项").arg(page.queue.pendingCount).arg(page.queue.rows.length)
                    font.pixelSize:Math.round(14*appearance.fontScale)
                    font.weight:Font.DemiBold
                    elide:Text.ElideRight
                    HoverHandler {id:summaryHover}
                    DarkTip {visible:summaryHover.hovered&&parent.truncated;text:parent.text}
                }
                GlassButton {
                    objectName:"queueOptions"
                    text:"高级选项";iconName:page.narrow?"":"settings"
                    visible:page.queue.available
                    selected:page.advanced;quiet:!selected
                    implicitHeight:34;sideInset:12
                    enabled:!backend.busy&&!page.queue.running
                    onClicked:page.advanced=!page.advanced
                    Accessible.description:page.tr("仅本次会话有效")
                }
                GlassButton {
                    objectName:"queueBatchResiduals"
                    text:page.narrow?"审阅残留":"批量审阅残留"
                    iconName:page.narrow?"":"layers";quiet:true
                    implicitHeight:34;sideInset:12
                    visible:page.queue.available
                    enabled:page.queue.reviewableCount>0&&!page.queue.running&&!backend.busy
                    onClicked:backend.openBatchResiduals()
                }
                GlassButton {
                    objectName:"uninstallQueueRun"
                    visible:page.queue.available
                    text:page.queue.running?(page.queue.pauseRequested?"正在暂停…":"暂停队列")
                         :page.policy.single?"运行下一项":"运行队列"
                    primary:true;implicitHeight:34
                    enabled:page.queue.running?!page.queue.pauseRequested:page.queue.pendingCount>0&&!backend.busy
                    onClicked:page.queue.running?page.queue.pause():page.queue.requestStart()
                }
                GlassButton {
                    visible:!page.queue.available;text:"重新读取";implicitHeight:34
                    onClicked:page.queue.open()
                }
            }
            RowLayout {
                Layout.fillWidth:true;spacing:8
                Text {
                    Layout.fillWidth:true;Layout.minimumWidth:0
                    color:page.queue.needsCheck&&!page.queue.running?appearance.palette.warning:appearance.palette.muted
                    objectName:"queueFeedback"
                    text:appearance.localizedReview(page.queue.feedback||(page.policy.single
                        ?"本次只运行第一项，其他软件继续排队。":"按加入顺序逐个启动原卸载器。"),appearance.language)
                    font.pixelSize:Math.round(12*appearance.fontScale)
                    textFormat:Text.PlainText;wrapMode:Text.Wrap
                    maximumLineCount:3;elide:Text.ElideRight
                    HoverHandler {id:feedbackHover}
                    DarkTip {visible:feedbackHover.hovered&&parent.truncated;text:parent.text}
                }
                GlassButton {
                    objectName:"queueHistory"
                    text:"操作历史";iconName:"clock";quiet:true
                    implicitHeight:30;sideInset:11
                    onClicked:backend.navigate(5)
                }
            }
            Rectangle {visible:page.advanced;Layout.fillWidth:true;implicitHeight:1;color:appearance.palette.line}
            RowLayout {
                visible:page.advanced;Layout.fillWidth:true;spacing:22
                QueueOption {
                    key:"single";label:page.tr("每次只运行一项")
                    note:page.tr("本次只运行第一项，其他软件继续排队。")
                }
                Rectangle {implicitWidth:1;implicitHeight:22;color:appearance.palette.line}
                QueueOption {
                    key:"review";label:page.tr("成功后打开审阅页")
                    note:page.tr("确认移除后打开批量审阅页。扫描和处理需要手动选择。")
                }
            }
            RowLayout {
                visible:page.advanced;Layout.fillWidth:true;spacing:12
                ColumnLayout {
                    Layout.fillWidth:true;Layout.minimumWidth:0;spacing:3
                    Text {
                        objectName:"queueCheckSummary"
                        Layout.fillWidth:true;Layout.minimumWidth:0
                        text:page.policy.message?page.tr(page.policy.message)
                            :page.policy.checked?page.tr("已核对 %1 项 · %2 项需留意").arg(page.policy.checked).arg(page.policy.attention)
                            :page.tr("检查原卸载器及静默声明")
                        color:page.policy.message||page.policy.attention?appearance.palette.warning:appearance.primaryForeground
                        font.pixelSize:Math.round(12*appearance.fontScale)
                        textFormat:Text.PlainText;wrapMode:Text.Wrap
                    }
                    Text {
                        Layout.fillWidth:true;Layout.minimumWidth:0
                        text:page.tr("选项仅本次会话有效。静默声明仅展示，不自动清理。")
                        color:appearance.palette.muted
                        font.pixelSize:Math.round(12*appearance.fontScale)
                        textFormat:Text.PlainText;wrapMode:Text.Wrap
                    }
                }
                GlassButton {
                    objectName:"queueLocate"
                    visible:page.policy.attention>0
                    text:page.narrow?"":"定位提示";iconName:"target"
                    Accessible.name:page.tr("定位下一项需留意的软件")
                    quiet:true;implicitHeight:34;sideInset:10
                    enabled:!page.queue.running&&!backend.busy
                    onClicked:page.nextAttention()
                    DarkTip {visible:parent.hovered;text:page.tr("定位下一项需留意的软件")}
                }
                GlassButton {
                    objectName:"queueCheck"
                    text:page.policy.checked?"重新检查":"检查队列";iconName:"check"
                    quiet:true;implicitHeight:34
                    enabled:page.queue.pendingCount>0&&!page.queue.running&&!backend.busy
                    onClicked:page.queue.inspect()
                }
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
        onModelChanged:page.attentionIndex=-1

        delegate: GlassPanel {
            id: row
            required property int index
            required property var modelData
            border.color:page.advanced && row.index===page.attentionIndex && row.modelData.check?.attention
                         ? appearance.palette.warning : appearance.palette.line
            Behavior on border.color {ColorAnimation {duration:Math.round(130*appearance.motionScale)}}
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
                    Text {
                        objectName:"queueCheckRow-"+row.modelData.id
                        visible:page.advanced && !!row.modelData.check?.status
                        Layout.fillWidth:true;Layout.minimumWidth:0
                        text:visible?page.tr(row.modelData.check.status)+" · "+page.tr(row.modelData.check.hint):""
                        color:row.modelData.check?.attention?appearance.palette.warning:appearance.primaryForeground
                        font.pixelSize:Math.round(12*appearance.fontScale)
                        textFormat:Text.PlainText;wrapMode:Text.Wrap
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
