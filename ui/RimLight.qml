import QtQuick

Canvas {
    id: rim
    property real cornerRadius: 8
    property string cornerStyle: "rounded"
    property color tint: appearance.accentColor
    property color finishColor: appearance.palette.success
    property real degrees: 100
    property real level: 0
    property real halo: 0
    property real haloRadius: 14
    property bool sweep: false
    readonly property real padding: Math.ceil(haloRadius + 3)
    readonly property color highlight: Qt.tint(tint, Qt.alpha("white", appearance.palette.light ? .24 : .74))

    antialiasing: true
    visible: level > .005 || halo > .005
    onVisibleChanged: if (visible) requestPaint()
    onLevelChanged: if (visible) requestPaint()
    onHaloChanged: if (visible) requestPaint()
    onDegreesChanged: if (visible) requestPaint()
    onTintChanged: if (visible) requestPaint()
    onFinishColorChanged: if (visible) requestPaint()
    onHighlightChanged: if (visible) requestPaint()
    onCornerRadiusChanged: if (visible) requestPaint()
    onCornerStyleChanged: if (visible) requestPaint()
    onWidthChanged: if (visible) requestPaint()
    onHeightChanged: if (visible) requestPaint()

    ControlContour { id: contour; style: rim.cornerStyle; corner: rim.cornerRadius }
    onPaint: {
        const c = getContext("2d")
        c.clearRect(0,0,width,height)
        const w = width - 2 * padding
        const h = height - 2 * padding
        if (w <= 2 || h <= 2)
            return
        if (halo > 0) {
            // Paint the falloff beyond the rounded outline, with room for all four corners.
            for (let outward = haloRadius; outward > 0; outward -= 1.2) {
                const falloff = 1-outward/haloRadius
                contour.path(c,padding-outward,padding-outward,w+2*outward,h+2*outward,outward)
                c.strokeStyle = Qt.alpha(tint, halo * .13 * falloff * falloff)
                c.lineWidth = 1.9
                c.stroke()
            }
        }
        if (level <= .005)
            return
        // CSS advances clockwise from the top. Qt's conical gradient advances counterclockwise.
        const gradient = c.createConicalGradient(width/2,height/2,(90-degrees)*Math.PI/180)
        const stops = sweep
            ? [[0,"transparent",0],[34,"transparent",0],[90,tint,.36],[142,tint,1],
               [176,highlight,1],[208,finishColor,1],[260,"transparent",0],[360,"transparent",0]]
            : [[0,tint,.35],[100,tint,1],[180,highlight,1],[252,tint,1],[360,tint,.35]]
        for (const stop of stops)
            gradient.addColorStop(1-stop[0]/360,Qt.alpha(stop[1],Math.min(1,stop[2]*level)))
        contour.path(c,padding+.65,padding+.65,w-1.3,h-1.3,-.65)
        c.strokeStyle = gradient
        c.lineWidth = 1.4
        c.stroke()
    }
}
