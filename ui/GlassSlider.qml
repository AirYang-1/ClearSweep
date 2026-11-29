import QtQuick
import QtQuick.Controls

Slider {
    id:control
    implicitHeight:30;from:0;to:1;stepSize:.01
    background:Rectangle {x:control.leftPadding;y:control.topPadding+control.availableHeight/2-height/2;width:control.availableWidth;height:4;radius:2;color:"#37333F";Rectangle {width:control.visualPosition*parent.width;height:4;radius:2;color:appearance.accentColor}}
    handle:Rectangle {x:control.leftPadding+control.visualPosition*(control.availableWidth-width);y:control.topPadding+control.availableHeight/2-height/2;width:16;height:16;radius:8;color:"#EEE8F5";border.color:control.pressed?appearance.accentColor:"#807589";border.width:control.activeFocus?2:1;scale:control.pressed?1.15:1;Behavior on scale {NumberAnimation {duration:appearance.animationsEnabled?100:0}}}
    HoverHandler {cursorShape:Qt.PointingHandCursor}
}
