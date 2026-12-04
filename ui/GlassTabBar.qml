import QtQuick
import QtQuick.Layouts

Item {
    id: tabs
    default property alias items: buttons.data
    property real spacing: 6
    Layout.fillWidth: true
    implicitHeight: buttons.implicitHeight

    SelectionRail {
        objectName: tabs.objectName ? tabs.objectName + "Selection" : ""
        track: buttons
        selectedItem: buttons.children.find(child => child.selected && child.visible) || null
    }
    RowLayout {
        id: buttons
        anchors.fill: parent
        anchors.leftMargin: 10
        spacing: Math.max(tabs.spacing,11)
    }
}
