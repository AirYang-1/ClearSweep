import QtQuick
import QtQuick.Controls

Button {
    id: action
    property bool translateLabel: true
    readonly property string displayLabel: translateLabel ? appearance.localized(text, appearance.language) : text
    Accessible.name: displayLabel
    property string iconName: ""
    property bool primary: false
    property bool quiet: false
    property bool selected: false
    property bool alignLeft: false
    property bool stacked: false
    property string buttonShape: appearance.buttonShape
    readonly property string cornerStyle: buttonShape === "capsule" ? "rounded" : buttonShape
    readonly property real cornerRadius: Math.min(width,height)/2 *
        (buttonShape === "capsule" ? 1 : buttonShape === "square" ? 0 : appearance.buttonCornerStrength)
    property bool selectionRail: false
    property real spotX: alignLeft?30:width/2
    property real spotY: height/2
    property real pressFlash: 0
    property real flashX: width / 2
    property real flashY: height / 2
    property real hoverPhase: enabled && (hovered || visualFocus) ? 1 : 0
    property real iconPhase: enabled && (hovered || visualFocus) ? 1 : 0
    readonly property real iconTravel: iconPhase * appearance.motionScale
    readonly property real shimmer: appearance.glowLevel / .7
    implicitHeight: 42
    property int sideInset: 16
    implicitWidth: labelRow.implicitWidth+2*sideInset
    padding: 0; hoverEnabled: true
    opacity: enabled ? 1 : .38
    Behavior on hoverPhase {
        enabled: appearance.motionScale > 0
        NumberAnimation {
            duration: Math.round(140 * appearance.motionScale)
            easing.type: Easing.BezierSpline; easing.bezierCurve: [.2,0,0,1,1,1]
        }
    }
    Behavior on iconPhase {
        enabled: appearance.motionScale > 0
        NumberAnimation {
            duration: Math.round((action.hovered ? 150 : 180) * appearance.motionScale)
            easing.type: Easing.BezierSpline; easing.bezierCurve: [.2,0,0,1,1,1]
        }
    }
    onHoverPhaseChanged: face.requestPaint()
    onSpotXChanged: if (hovered) face.requestPaint()
    onSpotYChanged: if (hovered) face.requestPaint()
    onQuietChanged: face.requestPaint()
    onPrimaryChanged: face.requestPaint()
    onPressFlashChanged: face.requestPaint()
    onSelectedChanged: face.requestPaint()
    onVisualFocusChanged: face.requestPaint()
    onCornerStyleChanged: face.requestPaint()
    onCornerRadiusChanged: face.requestPaint()
    onVisibleChanged: if (!visible && clickLight.item) clickLight.item.stop()
    onHoveredChanged:if(!hovered){spotX=alignLeft?30:width/2;spotY=height/2}
    onWidthChanged: face.requestPaint()
    onHeightChanged: face.requestPaint()
    onPressed: {
        if (appearance.motionScale > 0 && appearance.glowLevel > 0) {
            flashX = spotX
            flashY = spotY
            pressPulse.restart()
        }
    }
    HoverHandler {
        cursorShape: Qt.PointingHandCursor
        onPointChanged: if (action.hovered && appearance.motionScale > 0 && appearance.glowLevel > 0) {
            action.spotX = point.position.x
            action.spotY = point.position.y
        }
    }
    Connections {
        target: action
        function onClicked() {
            if (!action.visible || appearance.motionScale <= 0 || appearance.glowLevel <= 0)
                return
            if (clickLight.item)
                clickLight.item.play()
            else
                clickLight.active = true
        }
    }
    Connections {
        target: appearance
        function onChanged() {
            if (appearance.motionScale <= 0 || appearance.glowLevel <= 0) {
                pressPulse.stop()
                action.pressFlash = 0
                action.spotX = action.alignLeft ? 30 : action.width / 2
                action.spotY = action.height / 2
            }
            face.requestPaint()
        }
    }
    contentItem: Item {
        id: contents
        implicitWidth: labelRow.implicitWidth; implicitHeight: 22
        property real squeeze: action.down ? 1 : 0
        scale: 1 - .035 * squeeze * appearance.motionScale
        transform: Translate { y: contents.squeeze * appearance.motionScale * 1.5 }
        Behavior on squeeze {
            enabled: appearance.motionScale > 0
            NumberAnimation {
                duration: Math.round((action.down ? 85 : 170) * appearance.motionScale)
                easing.type: Easing.BezierSpline
                easing.bezierCurve: [.2,1.45,.5,1,1,1]
            }
        }
        Row {
            id:labelRow
            objectName:"actionLabelGroup"
            visible:!action.stacked
            spacing:9
            x:action.alignLeft?16:Math.round((parent.width-width)/2)
            anchors.verticalCenter:parent.verticalCenter
            LineIcon {
                objectName: action.objectName ? action.objectName + "Icon" : ""
                visible: action.iconName !== ""
                name: action.iconName; width:18; height:18
                ink: action.selected || action.hovered ? appearance.primaryForeground : appearance.palette.text
                anchors.verticalCenter: parent.verticalCenter
                scale: 1 + (action.alignLeft ? .05 : .09) * action.iconTravel
                transform: Translate {
                    x: (action.alignLeft ? 2.5 : 1) * action.iconTravel
                    y: action.alignLeft ? 0 : -1.5 * action.iconTravel
                }
            }
            Text {visible:action.text!=="";text:action.displayLabel;color:appearance.palette.text;font.family:"Microsoft YaHei UI";font.pixelSize:Math.round(13 * appearance.fontScale);font.weight:action.primary?Font.DemiBold:Font.Normal;anchors.verticalCenter:parent.verticalCenter}
        }
        Column {
            visible:action.stacked;objectName:"actionLabelGroup";anchors.centerIn:parent;spacing:6
            LineIcon {
                objectName: action.objectName ? action.objectName + "StackIcon" : ""
                name: action.iconName; width:19; height:19
                ink: action.hovered ? appearance.primaryForeground : appearance.palette.text
                anchors.horizontalCenter: parent.horizontalCenter
                scale: 1 + .12 * action.iconTravel
                transform: Translate { y: -2.5 * action.iconTravel }
            }
            Text {text:action.displayLabel;color:appearance.palette.text;font.family:"Microsoft YaHei UI";font.pixelSize:Math.round(11 * appearance.fontScale);anchors.horizontalCenter:parent.horizontalCenter}
        }
    }
    ControlContour { id: faceContour; style: action.cornerStyle; corner: action.cornerRadius }
    background: Item {
        Canvas {
            id:face;anchors.fill:parent;antialiasing:true
            onPaint:{
                if (width < 3 || height < 3) return
                const c=getContext("2d")
                c.clearRect(0,0,width,height)
                faceContour.path(c,1,1,width-2,height-2,-1)
                if ((!action.selectionRail || !action.selected) && (!action.quiet || action.hoverPhase > 0 || action.selected)) {
                    const alpha = action.quiet && !action.selected ? action.hoverPhase : 1
                    const base = c.createLinearGradient(0,0,0,height)
                    base.addColorStop(0,Qt.alpha(appearance.palette.panel,.96*alpha))
                    base.addColorStop(1,Qt.alpha(appearance.palette.background,.98*alpha))
                    c.fillStyle=base
                    c.fill()
                }
                const accent = appearance.accentColor
                const ambientColor = Qt.tint(appearance.primaryColor,Qt.alpha(accent,action.hoverPhase))
                const ambient = action.selected && !action.selectionRail ? .27 : action.primary ? .087 : 0
                const power = appearance.glowLevel * (ambient + (.48-ambient)*action.hoverPhase)
                if (power > .002) {
                    c.save()
                    c.clip()
                    const startX = action.hovered && appearance.motionScale > 0
                                   ? action.spotX : action.alignLeft ? 30 : width/2
                    const startY = action.hovered && appearance.motionScale > 0 ? action.spotY : height/2
                    const spotlight = c.createRadialGradient(startX,startY,0,startX,startY,Math.min(145,width*.88))
                    spotlight.addColorStop(0,Qt.alpha(ambientColor,power))
                    spotlight.addColorStop(.5,Qt.alpha(ambientColor,power*.27))
                    spotlight.addColorStop(1,"transparent")
                    c.fillStyle = spotlight
                    c.fillRect(0,0,width,height)
                    c.restore()
                }
                if (action.pressFlash > 0 && appearance.glowLevel > 0) {
                    c.save(); c.clip()
                    const radius = Math.max(width,height)
                    c.translate(action.flashX,action.flashY)
                    const ratio = Math.max(.22,height*1.85/width)
                    c.scale(1,ratio)
                    const flash = c.createRadialGradient(0,0,0,0,0,radius)
                    flash.addColorStop(0,Qt.alpha(Qt.tint(accent,Qt.alpha("white",.35)),Math.min(1,action.pressFlash*action.shimmer)))
                    flash.addColorStop(.7,"transparent")
                    flash.addColorStop(1,"transparent")
                    c.fillStyle=flash; c.fillRect(-width,-height/ratio,2*width,2*height/ratio); c.restore()
                }
                c.lineWidth=1
                if (!action.quiet || action.hovered || (action.selected && !action.selectionRail)) {
                    const outline = c.createLinearGradient(0,0,width,height)
                    const neutral = appearance.palette.overlay
                    outline.addColorStop(0,Qt.alpha(neutral,action.primary ? .30 : .38))
                    outline.addColorStop(.40,Qt.alpha(neutral,.235))
                    outline.addColorStop(1,Qt.alpha(neutral,.094))
                    c.strokeStyle = outline
                    c.stroke()
                }
                if(action.visualFocus){c.strokeStyle=appearance.palette.focus;c.lineWidth=1.5;c.setLineDash([3,3]);c.stroke();c.setLineDash([])}
            }
        }
        RimLight {
            objectName: action.objectName ? action.objectName + "Rim" : ""
            anchors.fill: parent
            anchors.margins: -padding
            cornerStyle: action.cornerStyle
            cornerRadius: action.cornerRadius
            degrees: action.hovered && appearance.motionScale > 0
                     ? Math.atan2(action.spotY-action.height/2,action.spotX-action.width/2)*180/Math.PI-90 : 100
            level: action.shimmer * action.hoverPhase * .94
            halo: Math.min(.85, action.shimmer * action.hoverPhase * .73)
        }
        Loader {
            id: clickLight
            anchors.fill: parent
            active: false
            onLoaded: item.play()
            sourceComponent: FeedbackPulse {
                objectName: action.objectName ? action.objectName + "ClickLight" : ""
                cornerRadius: action.cornerRadius
                cornerStyle: action.cornerStyle
                timeScale: 1 / appearance.pressLightSpeed
                sparkColor: appearance.palette.light ? appearance.accentColor : Qt.tint(appearance.accentColor,Qt.alpha("white",.25))
            }
        }
    }
    SequentialAnimation {
        id:pressPulse
        NumberAnimation {
            target: action; property:"pressFlash"; from:.3; to:.17
            duration:Math.round(92/appearance.pressLightSpeed)
            easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
        }
        NumberAnimation {
            target: action; property:"pressFlash"; to:0
            duration:Math.round(248/appearance.pressLightSpeed)
            easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
        }
    }
}
