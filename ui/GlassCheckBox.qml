import QtQuick
import QtQuick.Controls

CheckBox {
    id: control
    hoverEnabled: true
    indicator: Rectangle {
        id: frame
        implicitWidth: 20
        implicitHeight: 20
        radius: 6
        x: control.leftPadding
        y: (control.height - height) / 2
        color: control.checked ? Qt.tint(appearance.palette.panel, Qt.alpha(appearance.primaryColor,.26))
                               : Qt.alpha(appearance.palette.overlay,.10)
        border.color: control.visualFocus ? appearance.palette.focus : control.enabled ? appearance.primaryForeground : appearance.palette.line
        border.width: control.visualFocus ? 2 : 1
        Behavior on color { enabled: appearance.motionScale > 0; ColorAnimation { duration: Math.round(135 * appearance.motionScale) } }
        Rectangle {
            anchors.fill: parent
            anchors.margins: -2
            radius: frame.radius + 2
            color: "transparent"
            border.color: Qt.alpha(appearance.accentColor, (control.hovered && control.enabled ? .48 : 0) * appearance.glowLevel)
        }
        LineIcon {
            anchors.centerIn: parent
            width: 13
            height: 13
            name: "check"
            ink: appearance.palette.text
            property real reveal: control.checked ? 1 : 0
            opacity: appearance.motionScale > 0 ? reveal : control.checked ? 1 : 0
            scale: 1 - .28 * (1-reveal) * appearance.motionScale
            Behavior on reveal {
                enabled: appearance.motionScale > 0
                NumberAnimation { duration: Math.round(185 * appearance.motionScale); easing.type: Easing.OutBack }
            }
        }
    }
}
