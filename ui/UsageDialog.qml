import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: dialog
    objectName: "usageDialog"
    modal: true
    focus: true
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(664, parent.width - 42)
    height: Math.min(416 * appearance.fontScale, parent.height - 38)
    padding: 22
    property string pending: ""
    readonly property var stats: backend.usage.stats
    readonly property string stateLabel: label(stats.error ? "已暂停" : stats.running ? "正在观察" : "观察已关闭")
    function label(value) { return appearance.localized(value,appearance.language) }
    onAboutToShow: { pending=""; backend.usage.reload() }
    onClosed: pending=""
    Overlay.modal: Rectangle { color:"#99060609"; radius:18 }

    component Note: Text {
        color: appearance.palette.muted
        font.pixelSize: Math.round(13 * appearance.fontScale)
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }

    contentItem: ColumnLayout {
        spacing: 14
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            LineIcon { name:"clock"; ink:appearance.primaryForeground }
            Note {
                color: appearance.palette.text
                font.pixelSize: Math.round(19 * appearance.fontScale)
                font.weight: Font.DemiBold
                text: dialog.label("本机使用观察")
            }
            Rectangle {
                implicitWidth: stateText.implicitWidth+26
                implicitHeight: 30
                radius: 9
                color: Qt.alpha(stateText.color,.095)
                Text {
                    id: stateText
                    anchors.centerIn: parent
                    color: dialog.stats.error ? appearance.palette.warning : dialog.stats.running ? appearance.palette.success : appearance.palette.muted
                    text: dialog.stateLabel
                    font.pixelSize: Math.round(12*appearance.fontScale)
                    font.weight: Font.DemiBold
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Repeater {
                model: [{label:"观察天数",value:dialog.stats.days},
                        {label:"有效样本",value:dialog.stats.total},
                        {label:"低频使用",value:dialog.stats.low}]
                delegate: Rectangle {
                    required property var modelData
                    Layout.preferredWidth: 1
                    Layout.fillWidth: true
                    implicitHeight: Math.round(78*appearance.fontScale)
                    radius: 12
                    color: Qt.alpha(appearance.palette.overlay,.05)
                    border.color: Qt.alpha(appearance.accentColor,.18)
                    Column {
                        x:16; width:parent.width-32
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 3
                        Text {
                            text: modelData.value
                            font.pixelSize: Math.round(23*appearance.fontScale)
                            font.weight: Font.DemiBold
                            color: appearance.primaryForeground
                        }
                        Text {
                            text: dialog.label(modelData.label)
                            font.pixelSize: Math.round(12*appearance.fontScale)
                            color: appearance.palette.muted
                        }
                    }
                }
            }
        }
        ScrollView {
            id: usageScroll
            Layout.fillHeight: true; Layout.fillWidth:true; Layout.minimumHeight: 45
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ColumnLayout {
                width: usageScroll.availableWidth-12
                spacing: 11
                Note {
                    objectName:"usagePeriod"
                    text: dialog.stats.days ? dialog.label("近 30 天 · %1 至 %2").arg(dialog.stats.since).arg(dialog.stats.until)
                                           : dialog.label("近 30 天暂无有效样本")
                    color: appearance.palette.text
                    font.weight: Font.DemiBold
                }
                Note { text:dialog.label("只在 ClearSweep 运行时，每分钟核对一次活跃的前台程序。仅统计能唯一匹配安装目录的普通桌面软件。") }
                Note { text:dialog.label("从首次观察到此版本起，至少覆盖 7 天、60 个有效样本。活跃天数占比不超过 25% 且样本占比不超过 10%，才列为低频。") }
                Note { text:dialog.label("没有观察到或样本不足时显示未知。只在本机保存编号和统计，不保存窗口标题、路径或输入内容。关闭观察可保留统计。") }
            }
        }
        Note {
            visible: !!dialog.pending || !!dialog.stats.error
            color: appearance.palette.warning
            text: dialog.pending==="clear" ? dialog.label("将停止观察并清除本机使用统计。此操作无法撤销。")
                : dialog.pending==="enable" ? dialog.label("启用后，以后打开 ClearSweep 也会观察，直到你主动关闭。")
                : dialog.label(dialog.stats.error)
        }
        RowLayout {
            Layout.fillWidth:true
            spacing: 9
            GlassButton {
                objectName: "usageClear"; visible: !dialog.pending && dialog.stats.canClear
                text: "清除统计"; quiet:true; implicitHeight:36
                onClicked:dialog.pending="clear"
            }
            Item {Layout.fillWidth:true}
            GlassButton {
                objectName: "usageClose"; text:dialog.pending ? "取消" : "关闭"
                quiet:true; implicitHeight:36
                onClicked:if(dialog.pending) dialog.pending=""; else dialog.close()
            }
            GlassButton {
                objectName: "usageToggle"; primary:true; implicitHeight:36
                text: dialog.pending==="clear" ? "确认清除" : dialog.pending==="enable" ? "确认启用"
                    : dialog.stats.retry ? "重试" : dialog.stats.enabled ? "停止观察" : "启用观察"
                onClicked:{
                    if(dialog.pending) {
                        backend.usage.change(dialog.pending)
                        dialog.pending=""
                    } else if(dialog.stats.retry) backend.usage.reload()
                    else if(dialog.stats.enabled) backend.usage.change("stop")
                    else dialog.pending="enable"
                }
            }
        }
    }
}
