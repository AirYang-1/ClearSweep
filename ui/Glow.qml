import QtQuick

Canvas {
    id: light
    property color tint: appearance.accentColor
    onTintChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
        var c=getContext("2d");c.clearRect(0,0,width,height)
        var g=c.createRadialGradient(width/2,height/2,0,width/2,height/2,width/2)
        g.addColorStop(0,Qt.rgba(tint.r,tint.g,tint.b,.45));g.addColorStop(.45,Qt.rgba(tint.r,tint.g,tint.b,.14));g.addColorStop(1,"transparent")
        c.fillStyle=g;c.fillRect(0,0,width,height)
    }
}
