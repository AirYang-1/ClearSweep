import QtQuick
import QtQuick.Controls

Popup {
    padding: 6
    transformOrigin: Item.Top
    background: GlassOverlay {}
    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: .45; to: 1; duration: Math.round(205*appearance.motionScale); easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1] }
            NumberAnimation { property: "scale"; from: 1 - .035 * appearance.motionScale; to: 1; duration: Math.round(205*appearance.motionScale); easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1] }
        }
    }
    exit: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 1; to: .0; duration: Math.round(105 * appearance.motionScale) }
            NumberAnimation { property: "scale"; to: 1 - .018 * appearance.motionScale; duration: Math.round(105 * appearance.motionScale); easing.type: Easing.OutQuad }
        }
    }
}
