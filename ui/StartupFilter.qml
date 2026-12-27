import QtQuick
import QtQuick.Controls

ComboBox {
    id: stateFilter
    required property string itemPrefix
    property bool translateItems: true
    enabled: !backend.busy
    implicitWidth: Math.round(145 * appearance.fontScale)
    implicitHeight: 35
    background: Rectangle {
        radius: 9
        color: Qt.alpha(appearance.palette.overlay, stateFilter.hovered ? 0.11 : 0.07)
        border.color: stateFilter.visualFocus ? appearance.primaryForeground : appearance.palette.line
    }
    contentItem: Text {
        textFormat: Text.PlainText
        font.pixelSize: Math.round(12 * appearance.fontScale)
        text: stateFilter.translateItems ? appearance.localized(stateFilter.displayText, appearance.language) : stateFilter.displayText
        color: appearance.palette.text
        verticalAlignment: Text.AlignVCenter
        leftPadding: 12; rightPadding: 24
        elide: Text.ElideRight
    }
    indicator: LineIcon {
        name: "chevron"; width: 12; height: 12
        x: stateFilter.width-22; anchors.verticalCenter: parent.verticalCenter
        ink: appearance.palette.muted
        rotation: stateFilter.popup.visible ? 180 : 0
        Behavior on rotation { NumberAnimation { duration: Math.round(160 * appearance.motionScale) } }
    }
    delegate: GlassMenuItem {
        required property string modelData
        required property int index
        objectName: stateFilter.itemPrefix + index
        width: stateFilter.width-12
        translateLabel: stateFilter.translateItems
        text: modelData
        highlighted: stateFilter.highlightedIndex === index
    }
    popup: GlassPopup {
        y: stateFilter.height+5; width: stateFilter.width
        implicitHeight: contentItem.implicitHeight+12; padding: 6
        contentItem: ListView {
            clip: true; implicitHeight: Math.min(contentHeight, 245)
            ScrollBar.vertical: ScrollBar { width: 5 }
            model: stateFilter.delegateModel; currentIndex: stateFilter.highlightedIndex
        }
    }
}
