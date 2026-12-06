import QtQuick

Canvas {
    id: face
    property string cornerStyle: "rounded"
    property real cornerRadius: 10
    property bool listRow: false
    antialiasing: true

    ControlContour { id: contour; style: face.cornerStyle; corner: face.cornerRadius }
    onWidthChanged: if (visible) requestPaint()
    onHeightChanged: if (visible) requestPaint()
    onCornerStyleChanged: if (visible) requestPaint()
    onCornerRadiusChanged: if (visible) requestPaint()
    onVisibleChanged: if (visible) requestPaint()
    Connections { target: appearance; function onChanged() {
        if (face.visible)
            face.requestPaint()
    } }

    onPaint: {
        if (width <= 2 || height <= 2)
            return
        const c = getContext("2d")
        const palette = appearance.palette
        const accent = appearance.primaryColor
        c.clearRect(0,0,width,height)
        contour.path(c,.5,.5,width-1,height-1,-.5)
        const base = c.createLinearGradient(0,0,0,height)
        base.addColorStop(0,listRow ? Qt.alpha(palette.overlay,.122) : Qt.alpha(palette.panel,.96))
        base.addColorStop(1,listRow ? Qt.alpha(palette.overlay,.092) : Qt.alpha(palette.background,.94))
        c.fillStyle = base
        c.fill()

        // Anchor the ambient accent near the leading edge so the other end stays neutral.
        const origin = listRow ? 19 : Math.min(30,width*.27)
        const reach = listRow ? 124 : Math.min(145,width*.83)
        const power = Math.min(1,appearance.glowLevel) * (listRow ? .25 : .36)
        if (power > 0) {
            c.save()
            c.clip()
            const light = c.createRadialGradient(origin,height/2,0,origin,height/2,reach)
            light.addColorStop(0,Qt.alpha(accent,power))
            light.addColorStop(.50,Qt.alpha(accent,.29*power))
            light.addColorStop(1,"transparent")
            c.fillStyle = light
            c.fillRect(0,0,width,height)
            c.restore()
        }
        const outline = c.createLinearGradient(0,0,width,0)
        outline.addColorStop(0,Qt.alpha(accent,(listRow ? .24 : .36) + .15*appearance.glowLevel))
        outline.addColorStop(.58,Qt.alpha(palette.line,listRow ? .58 : .83))
        outline.addColorStop(1,Qt.alpha(palette.line,listRow ? .36 : .65))
        c.strokeStyle = outline
        c.lineWidth = 1
        c.stroke()
    }
}
