import QtQuick

Item {
    id: row
    property real cornerRadius: 10
    property real markerHeight: 18
    readonly property int gutter: 9

    SelectionFace {
        objectName: row.objectName ? row.objectName + "Face" : ""
        anchors.fill: parent
        anchors.leftMargin: row.gutter
        anchors.rightMargin: 1
        cornerRadius: row.cornerRadius
        listRow: true
    }
    SelectionMarker {
        objectName: row.objectName ? row.objectName + "Marker" : ""
        x: 1
        height: row.markerHeight
        anchors.verticalCenter: parent.verticalCenter
    }
}
