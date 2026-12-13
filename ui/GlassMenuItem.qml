import QtQuick
import QtQuick.Controls

ItemDelegate {
    id: entry
    property bool translateLabel: true
    Accessible.name: contentItem.text
    hoverEnabled: true
    implicitHeight: 35
    leftPadding: 9
    rightPadding: 9
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        radius: 7
        color: "transparent"
        SelectionFace { anchors.fill: parent; cornerRadius: 7; visible: entry.highlighted || entry.hovered }
        Rectangle {
            anchors.fill: parent
            radius: 7
            color: "transparent"
            border.color: appearance.palette.focus
            visible: entry.visualFocus
        }
    }
    contentItem: Text {
        text: entry.translateLabel ? appearance.localized(entry.text, appearance.language) : entry.text
        textFormat: Text.PlainText
        color: appearance.palette.text
        font.pixelSize: Math.round(12 * appearance.fontScale)
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        property real slide: entry.hovered || entry.highlighted ? 3 : 0
        transform: Translate { x: entry.contentItem.slide * appearance.motionScale }
        Behavior on slide { NumberAnimation { duration: Math.round(160 * appearance.motionScale); easing.type: Easing.OutCubic } }
    }
}
