import QtQuick
import QtQuick.Controls

Switch {
    id: control
    implicitWidth: 46
    implicitHeight: 27
    padding: 0
    hoverEnabled: true
    opacity: enabled ? 1 : .48
    indicator: Rectangle {
        id: track
        property real travel: control.visualPosition
        implicitWidth: 44
        implicitHeight: 25
        radius: height / 2
        x: (control.width-width) / 2
        y: (control.height-height) / 2
        color: control.checked ? Qt.tint(appearance.palette.panel, Qt.alpha(appearance.primaryColor,.26))
                               : Qt.tint(appearance.palette.panel, Qt.alpha(appearance.palette.overlay,.10))
        border.color: control.checked || control.hovered ? Qt.alpha(appearance.primaryForeground,.74) : appearance.palette.line
        Behavior on travel {
            enabled: !control.pressed && appearance.motionScale > 0
            NumberAnimation {
                duration: Math.round(220*appearance.motionScale)
                easing.type: Easing.BezierSpline; easing.bezierCurve: [.25,1.4,.5,1,1,1]
            }
        }
        Behavior on color { enabled: appearance.motionScale > 0; ColorAnimation { duration: Math.round(155 * appearance.motionScale) } }
        RimLight {
            anchors.fill: parent
            anchors.margins: -padding
            cornerRadius: track.radius
            degrees: control.visualPosition*180
            level: (control.hovered||control.pressed ? .7 : control.checked ? .16 : 0) * appearance.glowLevel/.7
            halo: (control.hovered||control.pressed ? .54 : 0) * appearance.glowLevel
            haloRadius: 10
        }
        Rectangle {
            objectName: control.objectName + "Thumb"
            x: 3 + (appearance.motionScale > 0 ? track.travel : control.visualPosition) * (track.width - width - 6)
            anchors.verticalCenter: parent.verticalCenter
            width: 17
            height: width
            radius: width / 2
            color: control.checked ? appearance.primaryForeground : appearance.palette.muted
            scale: control.pressed ? 1 - .09 * appearance.motionScale : 1
            Behavior on scale { NumberAnimation { duration: Math.round(110 * appearance.motionScale) } }
        }
    }
    background: Rectangle {
        color: "transparent"
        radius: 14
        border.width: control.visualFocus ? 2 : 0
        border.color: appearance.palette.focus
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
