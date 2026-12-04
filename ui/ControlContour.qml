import QtQuick

QtObject {
    property string style: "rounded"
    property real corner: 0

    function path(context, x, y, width, height, outset) {
        const bevel = style === "bevel"
        const depth = Math.max(0, Math.min((width-.02)/2,(height-.02)/2,
                                           corner + outset*(bevel ? 2-Math.SQRT2 : 1)))
        context.beginPath()
        if (style === "square" || depth === 0) {
            context.rect(x,y,width,height)
        } else if (bevel) {
            const right = x+width
            const bottom = y+height
            context.moveTo(x+depth,y)
            context.lineTo(right-depth,y)
            context.lineTo(right,y+depth)
            context.lineTo(right,bottom-depth)
            context.lineTo(right-depth,bottom)
            context.lineTo(x+depth,bottom)
            context.lineTo(x,bottom-depth)
            context.lineTo(x,y+depth)
            context.closePath()
        } else {
            context.roundedRect(x,y,width,height,depth,depth)
        }
    }
}
