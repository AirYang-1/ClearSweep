import QtQuick

Rectangle {
    radius: 18
    color: "transparent"
    gradient: Gradient {
        GradientStop {position:0;color:Qt.alpha(appearance.palette.panel,appearance.glassOpacity)}
        GradientStop {position:1;color:Qt.alpha(appearance.palette.background,appearance.glassOpacity)}
    }
    border.color: "#3DFFFFFF"; border.width: 1
    Rectangle {x:18;y:0;width:parent.width-36;height:1;color:"#18FFFFFF"}
}
