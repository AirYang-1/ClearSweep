import QtQuick
import QtQuick.Controls

Switch {
    id:control
    implicitWidth:46;implicitHeight:27;padding:0
    indicator:Rectangle {
        implicitWidth:44;implicitHeight:25;radius:13
        x:(control.width-width)/2;y:(control.height-height)/2
        color:control.checked?Qt.alpha(appearance.accentColor,.48):"#35323A"
        border.color:control.checked?Qt.alpha(appearance.accentColor,.65):"#504B57"
        Rectangle {x:control.checked?21:3;y:3;width:19;height:19;radius:10;color:"#F4EDF8";Behavior on x {NumberAnimation {duration:appearance.animationsEnabled?160:0;easing.type:Easing.OutCubic}}}
    }
    background:Rectangle {color:"transparent";radius:14;border.width:control.visualFocus?2:0;border.color:appearance.accentColor}
    HoverHandler {cursorShape:Qt.PointingHandCursor}
}
