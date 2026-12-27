import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "reminderSettingsPage"
    readonly property var plan: backend.scanPlan
    readonly property var saved: plan.settings
    readonly property bool editable: !backend.busy && !saved.blocked
    property bool active: false
    property var picks: []
    readonly property bool dirty: active !== saved.enabled || day.currentIndex !== saved.day
        || hour.currentIndex !== saved.hour || minute.currentIndex !== saved.minute
        || picks.length !== saved.scopes.length || picks.some(key => !saved.scopes.includes(key))
    function label(key) { return appearance.localized(key || "",appearance.language) }
    function resetDraft() {
        active = saved.enabled
        picks = saved.scopes.slice()
        day.currentIndex = saved.day
        hour.currentIndex = saved.hour
        minute.currentIndex = saved.minute
    }
    function choose(key, value) {
        picks = value ? picks.concat([key]) : picks.filter(k => k !== key)
    }
    Component.onCompleted: { plan.ensure(); day.model=saved.days; resetDraft() }
    Connections { target: page.plan; function onLoaded() { page.resetDraft() } }
    spacing: 10
    component Copy: Text {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        textFormat: Text.PlainText; wrapMode: Text.Wrap
        font.pixelSize: Math.round(12 * appearance.fontScale)
        color: appearance.palette.muted
    }
    component ClockField: StartupFilter {
        required property int limit
        translateItems: false
        implicitWidth: 72 * appearance.fontScale
        model: Array.from({length:limit},(_,i) => String(i).padStart(2,"0"))
        enabled: page.editable && page.active
    }
    Flickable {
        id: viewport
        objectName: "reminderScroll"
        Layout.fillWidth: true; Layout.fillHeight: true
        clip: true; boundsBehavior: Flickable.StopAtBounds
        contentWidth: width; contentHeight: content.implicitHeight
        ScrollBar.vertical: ScrollBar { width: 6 }
        ColumnLayout {
            id: content
            width: Math.max(0,viewport.width-9)
            spacing: 10
            GlassPanel {
                Layout.fillWidth: true; implicitHeight: calendar.implicitHeight+24
                ColumnLayout {
                    id: calendar
                    anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
                    anchors.topMargin: 6; anchors.leftMargin: 16; anchors.rightMargin: 16
                    spacing: 7
                    SettingsToggleRow {
                        objectName: "scheduledReminder"; switchName: "reminderEnabled"
                        Layout.fillWidth: true
                        enabled: page.editable
                        title: page.label("到点提醒我")
                        description: page.label(page.saved.help)
                        checked: page.active
                        onToggled: value => page.active = value
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        StartupFilter {
                            id: day
                            objectName: "reminderDay"; itemPrefix: "reminderWeekday"
                            implicitWidth: 151 * appearance.fontScale
                            enabled: page.editable && page.active
                            Accessible.name: page.label("提醒周期")
                        }
                        ClockField {
                            id: hour; limit: 24; objectName: "reminderHour"; itemPrefix: "reminderHourValue"
                            Accessible.name: page.label("小时")
                        }
                        Text { text: ":"; color: appearance.palette.muted; font.pixelSize: 16 }
                        ClockField {
                            id: minute; limit: 60; objectName: "reminderMinute"; itemPrefix: "reminderMinuteValue"
                            Accessible.name: page.label("分钟")
                        }
                        Item { Layout.fillWidth: true }
                    }
                    Copy {
                        objectName: "reminderWhen"
                        visible: !page.saved.blocked
                        text: page.dirty ? page.label("使用本机时间，保存后生效")
                            : page.saved.due ? page.label("提醒已到期") + "  ·  " + page.saved.due
                            : page.saved.next ? page.label("下次提醒") + "  ·  " + page.saved.next : page.label("提醒已关闭")
                        color: page.saved.due && !page.dirty ? appearance.palette.warning : appearance.palette.muted
                    }
                }
            }
            GlassPanel {
                Layout.fillWidth: true; implicitHeight: ranges.implicitHeight+28
                ColumnLayout {
                    id: ranges
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14
                    spacing: 9
                    Copy {
                        text: page.label("报告范围")
                        color: appearance.palette.text
                        font.pixelSize: Math.round(14 * appearance.fontScale); font.weight: Font.DemiBold
                    }
                    Copy { text: page.label(page.saved.selectionHelp) }
                    GridLayout {
                        Layout.fillWidth: true; columnSpacing: 10; rowSpacing: 5
                        columns: ranges.width > 710 * appearance.fontScale ? 3 : ranges.width > 440 * appearance.fontScale ? 2 : 1
                        Repeater {
                            model: page.saved.available
                            GlassCheckBox {
                                id: scope
                                required property var modelData
                                objectName: "planPick_" + modelData.key
                                Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
                                implicitHeight: Math.max(35,contentItem.implicitHeight+6)
                                enabled: page.editable
                                checked: page.picks.includes(modelData.key)
                                Accessible.name: page.label(modelData.title)
                                onClicked: page.choose(modelData.key,checked)
                                contentItem: Text {
                                    leftPadding: 31
                                    text: scope.Accessible.name
                                    textFormat: Text.PlainText; wrapMode: Text.Wrap
                                    verticalAlignment: Text.AlignVCenter
                                    color: scope.hovered || scope.checked ? appearance.palette.text : appearance.palette.muted
                                    font.pixelSize: Math.round(12 * appearance.fontScale)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    Copy {
        objectName: "reminderNotice"
        visible: !!text
        text: page.label(page.saved.blocked ? page.saved.notice : !page.picks.length ? "请至少选择一个统计范围"
            : page.dirty ? "尚未保存，离开将放弃修改" : page.saved.notice)
        color: page.saved.blocked || page.dirty ? appearance.palette.warning : appearance.primaryForeground
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 8
        GlassButton {
            objectName: "reminderReview"
            text: "扫描报告"; iconName: "clock"; quiet: true; implicitHeight: 35; sideInset: 8
            enabled: !page.dirty && page.editable && !backend.uninstallQueue.running
            onClicked: backend.showScanPlan(true)
        }
        Item { Layout.fillWidth: true }
        GlassButton {
            objectName: "reminderReload"
            text: page.saved.blocked ? "重新读取" : "撤销修改"
            visible: page.dirty || page.saved.blocked
            quiet: true; implicitHeight: 35; sideInset: 9; enabled: !backend.busy
            onClicked: page.plan.reload()
        }
        GlassButton {
            objectName: "saveReminder"
            text: "保存设置"; primary: true; implicitHeight: 35; sideInset: 12
            enabled: page.editable && page.dirty && page.picks.length>0
            onClicked: page.plan.save(page.active,day.currentIndex,hour.currentIndex,minute.currentIndex,page.picks)
        }
    }
}
