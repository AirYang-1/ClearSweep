import QtQuick
import QtQuick.Controls

Slider {
    id: control
    implicitHeight: 32
    from: 0
    to: 1
    stepSize: .01
    hoverEnabled: true
    readonly property real response: pressed ? 1 : hovered ? .55 : 0
    property real animatedResponse: response
    Behavior on animatedResponse {
        enabled: appearance.motionScale > 0
        NumberAnimation { duration: Math.round(160 * appearance.motionScale); easing.type: Easing.OutCubic }
    }
    background: Rectangle {
        x: control.leftPadding + control.handle.width / 2
        y: control.topPadding + (control.availableHeight - height) / 2
        width: Math.max(0, control.availableWidth - control.handle.width)
        height: 5 + 2 * control.animatedResponse * appearance.motionScale
        radius: height / 2
        color: appearance.palette.line
        Rectangle {
            width: parent.width * control.visualPosition
            height: parent.height
            radius: parent.radius
            color: appearance.primaryForeground
        }
    }
    handle: Rectangle {
        x: control.leftPadding + control.visualPosition * (control.availableWidth - width)
        y: control.topPadding + (control.availableHeight - height) / 2
        width: 16
        height: 16
        radius: 8
        color: appearance.palette.light ? appearance.palette.panel : appearance.palette.text
        border.color: control.visualFocus ? appearance.palette.focus : appearance.primaryForeground
        border.width: control.visualFocus ? 2 : 1
        scale: 1 + .16 * control.animatedResponse * appearance.motionScale
        RimLight {
            anchors.fill: parent
            anchors.margins: -padding
            cornerRadius: 8
            degrees: 100+130*control.visualPosition
            level: (.13+.6*control.response)*appearance.glowLevel/.7
            halo: .6*control.response*appearance.glowLevel
            haloRadius: 9
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
