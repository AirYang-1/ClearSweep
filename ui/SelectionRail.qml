import QtQuick

Item {
    id: rail
    property Item track
    property Item selectedItem
    property real markerOffset: -10
    readonly property bool canMove: appearance.motionScale > 0 && visible
    visible: selectedItem !== null && selectedItem.width > 0
    x: track && selectedItem ? track.x + selectedItem.x : 0
    y: track && selectedItem ? track.y + selectedItem.y : 0
    width: Math.min(track ? track.width : 0, animatedWidth)
    height: selectedItem ? selectedItem.height : 0
    readonly property real targetWidth: selectedItem ? selectedItem.width : 0
    property real animatedWidth: targetWidth
    readonly property string cornerStyle: selectedItem ? selectedItem.cornerStyle : "rounded"
    readonly property real cornerRadius: selectedItem ? selectedItem.cornerRadius : 0
    SelectionFace {
        objectName: rail.objectName ? rail.objectName + "Face" : ""
        anchors.fill: parent
        cornerStyle: rail.cornerStyle
        cornerRadius: rail.cornerRadius
    }
    SelectionMarker {
        objectName: rail.objectName ? rail.objectName + "Marker" : ""
        x: rail.markerOffset
        anchors.verticalCenter: parent.verticalCenter
    }
    component TrackTravel: NumberAnimation {
        duration: Math.round(245*appearance.motionScale)
        easing.type: Easing.BezierSpline
        easing.bezierCurve: [.22,1,.36,1,1,1]
    }
    Behavior on x { enabled: rail.canMove; TrackTravel {} }
    Behavior on y { enabled: rail.canMove; TrackTravel {} }
    Behavior on animatedWidth { enabled: rail.canMove; TrackTravel {} }
}
