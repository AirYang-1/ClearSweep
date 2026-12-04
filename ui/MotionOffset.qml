import QtQuick

Translate {
    id: offset
    property real distance: 10
    property int duration: 250
    property real fadeFrom: .58
    property bool horizontal: true
    property real phase: 0
    property int direction: 1
    x: horizontal ? displacement : 0
    y: horizontal ? 0 : displacement
    readonly property real displacement: phase * direction * distance * appearance.motionScale
    readonly property real opacityFactor: 1-(1-fadeFrom)*phase*appearance.motionScale

    function play(nextDirection: int) {
        travel.stop()
        phase = 0
        if (appearance.motionScale <= 0)
            return
        direction = nextDirection
        travel.restart()
    }

    property NumberAnimation travel: NumberAnimation {
        target: offset
        property: "phase"
        from: 1
        to: 0
        duration: Math.round(offset.duration * appearance.motionScale)
        easing.type: Easing.BezierSpline
        easing.bezierCurve: [.2,0,0,1,1,1]
    }

    property Connections preferences: Connections {
        target: appearance
        function onChanged() {
            if (appearance.motionScale <= 0) {
                travel.stop()
                offset.phase = 0
            }
        }
    }
}
