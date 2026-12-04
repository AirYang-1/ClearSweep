import QtQuick

Rectangle {
    width: 3
    height: 18
    radius: width / 2
    color: appearance.primaryForeground
    Glow {
        anchors.centerIn: parent
        width: 34
        height: width
        opacity: appearance.glowLevel * .85
        visible: opacity > 0
    }
}
