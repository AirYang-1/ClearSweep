import QtQuick

Item {
    id:row
    property string title:""
    property string description:""
    property string switchName:""
    property alias checked:toggle.checked
    signal toggled(bool value)
    implicitHeight:Math.max(66,copy.implicitHeight+24)
    Column {
        id:copy;objectName:row.objectName+"Copy"
        anchors.left:parent.left;anchors.right:toggle.left;anchors.rightMargin:24
        anchors.verticalCenter:parent.verticalCenter;spacing:5
        Text {objectName:row.objectName+"Title";width:parent.width;text:row.title;textFormat:Text.PlainText;color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);font.weight:Font.Medium;wrapMode:Text.Wrap}
        Text {objectName:row.objectName+"Description";width:parent.width;text:row.description;textFormat:Text.PlainText;color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale);wrapMode:Text.Wrap;lineHeight:1.2}
    }
    GlassSwitch {
        id:toggle;objectName:row.switchName
        anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter
        width:46;height:27
        Accessible.name:row.title;Accessible.description:row.description
        onToggled:row.toggled(checked)
    }
}
