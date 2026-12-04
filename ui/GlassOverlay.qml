import QtQuick

Rectangle {
    id: surface
    property real light: 1
    property color edgeColor: appearance.accentColor
    radius: 12
    color: appearance.palette.panel
    border.color: Qt.tint(appearance.palette.line, Qt.alpha(edgeColor, appearance.glowLevel * light * .64))
    antialiasing: true
    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        radius: surface.radius + 3
        color: "transparent"
        border.color: Qt.alpha(surface.edgeColor, .20 * appearance.glowLevel * surface.light)
        visible: appearance.glowLevel > 0
    }
}
