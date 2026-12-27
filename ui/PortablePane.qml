import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassPanel {
    id: pane
    objectName: "portablePane"
    readonly property var service: backend.portableProfile
    readonly property var info: service.info
    readonly property bool pending: !!info.pending
    readonly property bool ready: info.available && !backend.busy && !backend.uninstallQueue.running && !backend.picker.active
    signal reveal()
    function trLabel(value) { return appearance.localized(value || "",appearance.language) }
    radius: 12
    implicitHeight: content.implicitHeight+26
    onPendingChanged: if (pending && visible) Qt.callLater(function(){pane.reveal(); cancel.forceActiveFocus()})
    onVisibleChanged: if (!visible && pending) service.cancel()
    component Copy: Text {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        font.pixelSize: Math.round(12 * appearance.fontScale)
        color: appearance.palette.muted
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        lineHeight: 1.12
    }
    component Action: GlassButton {
        sideInset: 10
        implicitHeight: 34
        enabled: pane.ready
    }
    ColumnLayout {
        id: content
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        anchors.margins: 13; spacing: 8
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            LineIcon {
                name: pane.pending ? "folder" : pane.info.active ? "check" : "disk"
                implicitWidth: 18; implicitHeight: 18
                ink: appearance.primaryForeground
            }
            Copy {
                objectName: "portableStatus"
                text: pane.trLabel(pane.pending ? "核对数据位置" : pane.info.name)
                color: appearance.palette.text
                font.weight: Font.DemiBold
                font.pixelSize: Math.round(13*appearance.fontScale)
            }
            Action {
                objectName: "portableReset"; visible: !pane.pending && pane.info.linked
                quiet: true; text: "切回本机"; iconName: "previous"; onClicked: pane.service.reset()
            }
        }
        Copy {
            objectName: "portablePath"
            visible: !!text
            text: pane.pending ? pane.info.target : pane.info.path
            color: appearance.primaryForeground
            wrapMode: Text.WrapAnywhere
        }
        Copy {
            text: pane.trLabel(pane.pending ? pane.info.notice : pane.info.intro)
        }
        Copy {
            visible: pane.pending
            text: pane.info.count < 0 ? pane.trLabel("部分本机备份目录不可访问。请在恢复中心核对。")
                  : pane.trLabel("本机保留 %1 类备份目录，内容不随偏好转移。").replace("%1",pane.info.count)
            color: pane.info.count < 0 ? appearance.palette.warning : appearance.palette.muted
        }
        Copy {
            objectName: "portableMessage"
            visible: !!text
            text: pane.trLabel(pane.info.message)
            color: pane.info.warning ? appearance.palette.warning : appearance.primaryForeground
        }
        Flow {
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            spacing: 7
            Action {
                objectName: "portableChoose"; visible: !pane.pending && !appearance.saveFailed
                text: "选择位置…"; iconName: "folder"; primary: true
                onClicked: pane.service.choose()
            }
            Action {
                objectName: "portableAdjacent"; visible: !pane.pending && pane.info.adjacent && !appearance.saveFailed
                text: "放在程序旁"; iconName: "apps"; onClicked: pane.service.adjacent()
            }
            Action {
                objectName: "portablePrevious"; visible: !pane.pending && pane.info.previous && !appearance.saveFailed
                text: "恢复上一份"; iconName: "restore"; onClicked: pane.service.previous()
            }
            Action {
                objectName: "portableReload"; visible: !pane.pending && (pane.info.warning || appearance.saveFailed)
                text: "重新载入"; iconName: "restore"; onClicked: pane.service.reload()
            }
            Action {
                objectName: "portableRetry"; visible: !pane.pending && appearance.saveFailed
                text: "重试保存"; iconName: "refresh"; onClicked: appearance.save()
            }
            Action {
                id: cancel
                objectName: "portableCancel"; visible: pane.pending; text: "取消"
                onClicked: pane.service.cancel()
                Keys.onEscapePressed: pane.service.cancel()
            }
            Action {
                objectName: "portableConfirm"; visible: pane.pending
                text: pane.info.button; primary: true; iconName: "check"
                onClicked: pane.service.confirm()
                Keys.onEscapePressed: pane.service.cancel()
            }
        }
    }
}
