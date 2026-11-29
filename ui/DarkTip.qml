import QtQuick
import QtQuick.Controls

ToolTip {
    id:tip
    objectName:"darkToolTip"
    readonly property var lines:text.split("\n")
    readonly property string heading:lines[0]||""
    readonly property string detail:lines.slice(1).join("\n").trim()
    readonly property real naturalWidth:lines.reduce(function(w,s){return Math.max(w,metrics.advanceWidth(s));},0)
    implicitWidth:Math.min(520,parent?parent.Window.width-48:520,Math.ceil(naturalWidth)+32)
    implicitHeight:contentItem.implicitHeight+28
    padding:14;margins:12;delay:650;timeout:-1
    font.family:"Microsoft YaHei UI";font.pixelSize:Math.round(12 * appearance.fontScale)
    FontMetrics {id:metrics;font:tip.font}
    contentItem:Column {
        spacing:tip.detail?7:0
        Text {width:parent.width;text:tip.heading;textFormat:Text.PlainText;color:appearance.palette.text;font.family:tip.font.family;font.pixelSize:Math.round(13 * appearance.fontScale);font.weight:Font.DemiBold;wrapMode:Text.WrapAnywhere;maximumLineCount:3;elide:Text.ElideRight}
        Text {width:parent.width;visible:!!tip.detail;text:tip.detail;textFormat:Text.PlainText;color:appearance.palette.muted;font:tip.font;lineHeight:1.3;wrapMode:Text.WrapAnywhere;maximumLineCount:12;elide:Text.ElideRight}
    }
    background:Rectangle {objectName:"darkToolTipSurface";color:Qt.lighter(appearance.palette.panel,1.12);radius:13;border.color:Qt.alpha(appearance.accentColor,.4)}
    enter:Transition {NumberAnimation {property:"opacity";from:0;to:1;duration:appearance.animationsEnabled?110:0}}
    exit:Transition {NumberAnimation {property:"opacity";from:1;to:0;duration:appearance.animationsEnabled?75:0}}
}
