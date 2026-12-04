import QtQuick

Item {
    id: pulse
    property real cornerRadius: 12
    property string cornerStyle: "rounded"
    property color tint: appearance.accentColor
    property color sparkColor: appearance.palette.success
    property bool confirmation: false
    property real timeScale: appearance.motionScale
    property real rimPhase: 1
    property real dotPhase: 1
    property real haloPhase: 1
    readonly property real intensity: appearance.glowLevel / .7
    visible: feedback.running && intensity > 0 && appearance.motionScale > 0

    function blend(phase, start, peak, end, peakTime) {
        if (phase <= peakTime)
            return start + (peak-start)*phase/peakTime
        return peak + (end-peak)*(phase-peakTime)/(1-peakTime)
    }

    function play() {
        if (appearance.motionScale > 0 && appearance.glowLevel > 0)
            feedback.restart()
    }
    function stop() {
        feedback.stop()
        rimPhase = 1
        dotPhase = 1
        haloPhase = 1
    }
    RimLight {
        anchors.fill: parent
        anchors.margins: -padding
        cornerRadius: pulse.cornerRadius
        cornerStyle: pulse.cornerStyle
        sweep: true
        tint: pulse.tint
        finishColor: pulse.sparkColor
        haloRadius: pulse.confirmation ? 14 : 25
        degrees: pulse.rimPhase * (pulse.confirmation ? 330 : 360)
        level: pulse.intensity * (pulse.confirmation
            ? pulse.blend(pulse.rimPhase,0,.78,0,.31)
            : pulse.rimPhase < .17 ? pulse.rimPhase/.17
            : pulse.rimPhase < .70 ? 1-.28*(pulse.rimPhase-.17)/.53
            : .72*(1-pulse.rimPhase)/.30)
        halo: pulse.confirmation ? 0 : Math.min(1,pulse.intensity*pulse.blend(pulse.haloPhase,0,.9,0,.32))
    }

    ControlContour { id: contour; style: pulse.cornerStyle; corner: pulse.cornerRadius }
    Canvas {
        id: beam
        objectName: "completionPixelSweep"
        anchors.fill: parent
        antialiasing: true
        readonly property real gridLevel: appearance.dotGridStrength
        visible: !pulse.confirmation && pulse.dotPhase < 1 && gridLevel > 0
        onVisibleChanged: if (visible) requestPaint()
        onGridLevelChanged: if (visible) requestPaint()
        readonly property real depth: pulse.cornerRadius
        readonly property string style: pulse.cornerStyle
        onDepthChanged: if (visible) requestPaint()
        onStyleChanged: if (visible) requestPaint()
        onPaint: {
            if (width < 4 || height < 4) return
            const c = getContext("2d")
            c.clearRect(0,0,width,height)
            const x = width * (1.55*pulse.dotPhase-.22)
            const radius = Math.max(12, width*.24)
            const strength = pulse.blend(pulse.dotPhase,0,.65,0,.35)*pulse.intensity*gridLevel
            const color = pulse.sparkColor
            contour.path(c,1,1,width-2,height-2,-1)
            c.save(); c.clip()
            for (let px=Math.max(3, Math.floor((x-radius)/6)*6); px<Math.min(width-3,x+radius); px+=6) {
                c.fillStyle=Qt.alpha(color,.65*strength*Math.max(0,1-Math.abs(px-x)/radius))
                c.beginPath()
                for (let py=4; py<height-3; py+=6) {
                    c.moveTo(px+1,py)
                    c.arc(px,py,1,0,2*Math.PI)
                }
                c.fill()
            }
            c.restore()
        }
    }
    onDotPhaseChanged: if (beam.visible) beam.requestPaint()
    ParallelAnimation {
        id: feedback
        NumberAnimation {
            target: pulse; property: "rimPhase"; from:0; to:1
            duration: Math.round((pulse.confirmation ? 550 : 1020)*pulse.timeScale)
            easing.type: Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
        }
        NumberAnimation {
            target: pulse; property: "dotPhase"; from:0; to:1
            duration: pulse.confirmation ? 0 : Math.round(860*pulse.timeScale)
            easing.type: Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
        }
        NumberAnimation {
            target: pulse; property: "haloPhase"; from:0; to:1
            duration: pulse.confirmation ? 0 : Math.round(1150*pulse.timeScale)
            easing.type: Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
        }
    }
    Connections {
        target: appearance
        function onChanged() {
            if (appearance.motionScale <= 0 || appearance.glowLevel <= 0)
                pulse.stop()
        }
    }
}
