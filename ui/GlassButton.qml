import QtQuick
import QtQuick.Controls

Button {
    id: action
    property string iconName: ""
    property bool primary: false
    property bool quiet: false
    property bool selected: false
    property bool alignLeft: false
    property bool stacked: false
    property real spotX: alignLeft?30:width/2
    property real spotY: height/2
    property real light: !enabled ? 0 : hovered ? 1 : selected ? .75 : primary ? .18 : 0
    implicitHeight: 42
    implicitWidth: labelRow.implicitWidth+32
    padding: 0; hoverEnabled: true
    opacity: enabled ? 1 : .38
    scale: down && appearance.animationsEnabled ? .978 : 1
    Behavior on scale {NumberAnimation {duration:appearance.animationsEnabled?110:0;easing.type:Easing.OutCubic}}
    Behavior on light {NumberAnimation {duration:appearance.animationsEnabled?180:0;easing.type:Easing.OutCubic}}
    onLightChanged: face.requestPaint()
    onSpotXChanged: face.requestPaint()
    onSpotYChanged: face.requestPaint()
    onQuietChanged: face.requestPaint()
    onSelectedChanged: face.requestPaint()
    onVisualFocusChanged: face.requestPaint()
    onHoveredChanged:if(!hovered){spotX=alignLeft?30:width/2;spotY=height/2}
    onWidthChanged: face.requestPaint()
    onHeightChanged: face.requestPaint()
    onPressed: {if(appearance.animationsEnabled && appearance.glowStrength>0)rippleAnimation.restart()}
    HoverHandler {id: hover;cursorShape:Qt.PointingHandCursor;onPointChanged:{if(hovered&&appearance.animationsEnabled){action.spotX=point.position.x;action.spotY=point.position.y}else{action.spotX=action.alignLeft?30:action.width/2;action.spotY=action.height/2}}}
    Connections {target:appearance;function onChanged(){if(!appearance.animationsEnabled){rippleAnimation.stop();ripple.opacity=0;action.spotX=action.alignLeft?30:action.width/2;action.spotY=action.height/2}face.requestPaint()}}
    contentItem: Item {
        implicitWidth: labelRow.implicitWidth; implicitHeight: 22
        Row {
            id:labelRow
            objectName:"actionLabelGroup"
            visible:!action.stacked
            spacing:9
            x:action.alignLeft?16:Math.round((parent.width-width)/2)
            anchors.verticalCenter:parent.verticalCenter
            LineIcon {visible:action.iconName!=="";name:action.iconName;width:18;height:18;ink:action.selected?appearance.accentColor:appearance.palette.text;anchors.verticalCenter:parent.verticalCenter}
            Text {visible:action.text!=="";text:appearance.localized(action.text,appearance.language);color:appearance.palette.text;font.family:"Microsoft YaHei UI";font.pixelSize:Math.round(13 * appearance.fontScale);font.weight:action.primary?Font.DemiBold:Font.Normal;anchors.verticalCenter:parent.verticalCenter}
        }
        Column {
            visible:action.stacked;objectName:"actionLabelGroup";anchors.centerIn:parent;spacing:6
            LineIcon {name:action.iconName;width:19;height:19;ink:appearance.palette.text;anchors.horizontalCenter:parent.horizontalCenter}
            Text {text:appearance.localized(action.text,appearance.language);color:appearance.palette.text;font.family:"Microsoft YaHei UI";font.pixelSize:Math.round(11 * appearance.fontScale);anchors.horizontalCenter:parent.horizontalCenter}
        }
    }
    background: Item {
        Glow {x:action.spotX-100;y:height/2-100;width:200;height:200;opacity:action.quiet?0:action.light*appearance.glowStrength*.26;visible:opacity>.01}
        Canvas {
            id:face;anchors.fill:parent;antialiasing:true
            function path(c,r){c.beginPath();c.moveTo(r,1);c.lineTo(width-r,1);c.quadraticCurveTo(width-1,1,width-1,r);c.lineTo(width-1,height-r);c.quadraticCurveTo(width-1,height-1,width-r,height-1);c.lineTo(r,height-1);c.quadraticCurveTo(1,height-1,1,height-r);c.lineTo(1,r);c.quadraticCurveTo(1,1,r,1);c.closePath()}
            onPaint:{
                var c=getContext("2d");c.clearRect(0,0,width,height);var r=Math.min(18,height/2);path(c,r)
                if(!action.quiet||action.hovered||action.selected){
                    var base=c.createLinearGradient(0,0,0,height);base.addColorStop(0,Qt.alpha(appearance.palette.panel,.96));base.addColorStop(1,Qt.alpha(appearance.palette.background,.98));c.fillStyle=base;c.fill()
                }
                var ink=Qt.color(appearance.accentColor);var power=action.light*appearance.glowStrength
                c.save();c.clip();var g=c.createRadialGradient(action.spotX,action.spotY,0,action.spotX,action.spotY,145)
                g.addColorStop(0,Qt.rgba(ink.r,ink.g,ink.b,power*.48));g.addColorStop(.5,Qt.rgba(ink.r,ink.g,ink.b,power*.13));g.addColorStop(1,"transparent");c.fillStyle=g;c.fillRect(0,0,width,height);c.restore()
                path(c,r);var rim=c.createLinearGradient(0,0,width,height);rim.addColorStop(0,action.quiet?"transparent":"#69727A");rim.addColorStop(.4,action.quiet?"transparent":"#3AFFFFFF");rim.addColorStop(1,action.quiet?"transparent":"#18FFFFFF");c.strokeStyle=rim;c.lineWidth=1;c.stroke()
                var shine=c.createRadialGradient(action.spotX,action.spotY,6,action.spotX,action.spotY,160);shine.addColorStop(0,Qt.rgba(ink.r,ink.g,ink.b,power));shine.addColorStop(.6,Qt.rgba(ink.r,ink.g,ink.b,power*.5));shine.addColorStop(1,"transparent");c.strokeStyle=shine;c.stroke()
                if(action.visualFocus){c.strokeStyle="#D8CDDF";c.lineWidth=1.5;c.setLineDash([3,3]);c.stroke();c.setLineDash([])}
            }
        }
        Item {anchors.fill:parent;clip:true;Rectangle {id:ripple;property real diameter:0;x:action.spotX-width/2;y:action.spotY-height/2;width:diameter;height:diameter;radius:width/2;color:appearance.accentColor;opacity:0}}
    }
    ParallelAnimation {
        id:rippleAnimation
        NumberAnimation {target:ripple;property:"diameter";from:6;to:230;duration:400;easing.type:Easing.OutCubic}
        NumberAnimation {target:ripple;property:"opacity";from:appearance.glowStrength*.25;to:0;duration:400}
    }
}
