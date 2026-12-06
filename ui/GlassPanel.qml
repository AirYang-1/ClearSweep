import QtQuick

Rectangle {
    radius: 18
    color: "transparent"
    gradient: Gradient {
        GradientStop {position:0;color:Qt.alpha(appearance.palette.panel,appearance.glassOpacity)}
        GradientStop {position:1;color:Qt.alpha(appearance.palette.background,appearance.glassOpacity)}
    }
    border.color: appearance.palette.line
    border.width: 1
    Rectangle {x:18;y:1;width:Math.max(0,parent.width-36);height:1;color:Qt.alpha(appearance.palette.overlay,.09*appearance.glowLevel)}
}
