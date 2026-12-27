import QtQuick

DropArea {
    id: dropTarget
    objectName: "rescueDropArea"
    signal guidesRequested(bool selectedApp)
    required property bool blocked
    readonly property bool available: !blocked && !backend.busy && !backend.picker.active
    onEntered: drag => {
        // Never tell Explorer that the item was moved, including on Shift-drag.
        drag.accepted = available && drag.hasUrls && !!(drag.supportedActions & Qt.CopyAction)
        if (drag.accepted) drag.action = Qt.CopyAction
    }
    onPositionChanged: drag => {
        drag.accepted = available && !!(drag.supportedActions & Qt.CopyAction)
        if (drag.accepted) drag.action = Qt.CopyAction
    }
    onDropped: drop => {
        drop.accepted = available && drop.hasUrls && !!(drop.supportedActions & Qt.CopyAction)
            && backend.dropRescuePaths(drop.urls)
        if (drop.accepted) drop.action = Qt.CopyAction
    }
    RescuePage {
        anchors.fill:parent
        onGuidesRequested:selectedApp=>dropTarget.guidesRequested(selectedApp)
    }
    Rectangle {
        anchors.fill:parent; radius:16; z:5
        color:Qt.alpha(appearance.palette.panel,.97)
        border.color:appearance.primaryForeground; border.width:2
        opacity:dropTarget.containsDrag && dropTarget.available ? 1 : 0
        visible:opacity>0
        Behavior on opacity {NumberAnimation { duration: Math.round(95*appearance.motionScale) }}
        Column {
            anchors.centerIn:parent; width:parent.width-50; spacing:14
            LineIcon {
                name:"target";width:44;height:44;ink:appearance.primaryForeground
                anchors.horizontalCenter:parent.horizontalCenter
                scale:.8+.2*parent.parent.opacity
            }
            Text {
                width:parent.width; horizontalAlignment:Text.AlignHCenter; wrapMode:Text.Wrap
                text:appearance.localized("松开以查找关联软件，不会运行或移动文件。",appearance.language)
                font.pixelSize:Math.round(16*appearance.fontScale);color:appearance.palette.text
            }
        }
    }
}
