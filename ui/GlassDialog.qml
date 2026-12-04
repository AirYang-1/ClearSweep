import QtQuick
import QtQuick.Controls

Dialog {
    id: dialog
    property color edgeColor: appearance.accentColor
    transformOrigin: Item.Bottom
    background: GlassOverlay {
        radius: 18
        edgeColor: dialog.edgeColor
        FeedbackPulse {
            id: openingLight
            anchors.fill: parent
            cornerRadius: 18
            confirmation: true
            tint: dialog.edgeColor
        }
    }
    onAboutToShow: if(openingLight) openingLight.play()
    onAboutToHide: if(openingLight) openingLight.stop()
    enter: Transition {
        ParallelAnimation {
            NumberAnimation {
                property: "opacity"; from: .4; to: 1; duration: Math.round(255*appearance.motionScale)
                easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
            }
            NumberAnimation {
                property: "scale"; from: 1-.04*appearance.motionScale; to: 1; duration: Math.round(255*appearance.motionScale)
                easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
            }
        }
    }
    exit: Transition {
        ParallelAnimation {
            NumberAnimation {
                property: "opacity"; to: 0; duration: Math.round(175*appearance.motionScale)
                easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
            }
            NumberAnimation {
                property: "scale"; to: 1-.02*appearance.motionScale; duration: Math.round(175*appearance.motionScale)
                easing.type:Easing.BezierSpline; easing.bezierCurve:[.2,0,0,1,1,1]
            }
        }
    }
}
