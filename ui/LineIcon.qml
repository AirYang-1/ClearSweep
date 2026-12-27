import QtQuick

Canvas {
    id: icon
    property string name: "apps"
    property color ink: "#D9D2E3"
    implicitWidth: 20; implicitHeight: 20
    antialiasing: true
    onNameChanged: requestPaint()
    onInkChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
        var c=getContext("2d"); c.reset(); c.clearRect(0,0,width,height)
        c.scale(width/24,height/24); c.strokeStyle=ink; c.fillStyle=ink
        c.lineWidth=1.45; c.lineCap="round"; c.lineJoin="round"
        function line(p) {c.beginPath();for(var i=0;i<p.length;i+=2){if(!i)c.moveTo(p[i],p[i+1]);else c.lineTo(p[i],p[i+1]);}c.stroke()}
        function box(x,y,w,h,r) {c.beginPath();c.moveTo(x+r,y);c.lineTo(x+w-r,y);c.quadraticCurveTo(x+w,y,x+w,y+r);c.lineTo(x+w,y+h-r);c.quadraticCurveTo(x+w,y+h,x+w-r,y+h);c.lineTo(x+r,y+h);c.quadraticCurveTo(x,y+h,x,y+h-r);c.lineTo(x,y+r);c.quadraticCurveTo(x,y,x+r,y);c.stroke()}
        function circle(x,y,r) {c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.stroke()}
        switch(name) {
        case "apps": box(3,3,7,7,1.6);box(14,3,7,7,1.6);box(3,14,7,7,1.6);box(14,14,7,7,1.6);break
        case "layers": line([3,7,12,2,21,7,12,12,3,7]);line([3,12,12,17,21,12]);line([3,17,12,22,21,17]);break
        case "power": line([12,2,12,11]);c.beginPath();c.arc(12,13,8,-Math.PI*.28,Math.PI*1.28);c.stroke();break
        case "folder": line([3,7,3,5,9,5,12,8,21,8]);box(3,8,18,13,2.5);break
        case "file": line([5,3,14,3,19,8,19,21,5,21,5,3]);line([14,3,14,8,19,8]);break
        case "copy": box(8,7,13,15,2);line([16,4,16,2,3,2,3,17,5,17]);break
        case "trash": line([3,6,21,6]);line([9,6,9,3,15,3,15,6]);line([5,6,6,21,18,21,19,6]);line([10,10,10,17]);line([14,10,14,17]);break
        case "search": circle(10,10,6.7);line([15,15,21,21]);break
        case "target": circle(12,12,7.5);circle(12,12,2);line([12,1,12,7]);line([12,17,12,23]);line([1,12,7,12]);line([17,12,23,12]);break
        case "refresh": c.beginPath();c.arc(12,12,8,.7,Math.PI*1.92);c.stroke();line([20,3,20,9,14,9]);break
        case "export": line([12,15,12,2,7,7]);line([12,2,17,7]);line([3,12,3,21,21,21,21,12]);break
        case "external": line([11,5,4,5,4,20,19,20,19,13]);line([13,4,20,4,20,11]);line([20,4,11,13]);break
        case "download": line([12,2,12,16,7,11]);line([12,16,17,11]);line([3,14,3,21,21,21,21,14]);break
        case "disk": box(3,5,18,14,3);line([4,13,20,13]);line([7,16,9,16]);break
        case "chevron": line([6,9,12,15,18,9]);break
        case "previous": line([15,5,8,12,15,19]);break
        case "next": line([9,5,16,12,9,19]);break
        case "close": line([6,6,18,18]);line([18,6,6,18]);break
        case "minimize": line([5,12,19,12]);break
        case "maximize": box(5,5,14,14,1);break
        case "restore": box(4,8,12,12,1);line([8,5,8,3,21,3,21,16,19,16]);break
        case "clock": circle(12,12,9);line([12,6,12,12,16,15]);break
        case "pulse": line([2,12,6,12,9,4,14,20,17,9,19,12,22,12]);break
        case "store": box(3,7,18,15,2);c.beginPath();c.arc(12,7,5,Math.PI,Math.PI*2);c.stroke();break
        case "chip": box(6,6,12,12,2);box(9,9,6,6,1);for(var j=8;j<18;j+=4){line([j,2,j,5]);line([j,19,j,22]);line([2,j,5,j]);line([19,j,22,j]);}break
        case "eye": line([2,12,6,6,12,4,18,6,22,12,18,18,12,20,6,18,2,12]);circle(12,12,3);break
        case "check": line([5,12,10,17,20,6]);break
        case "star":
        case "star-filled":
            c.beginPath();c.moveTo(12,2.8);c.lineTo(14.8,8.7);c.lineTo(21.5,9.6);c.lineTo(16.7,14.2);c.lineTo(17.8,20.8);
            c.lineTo(12,17.7);c.lineTo(6.2,20.8);c.lineTo(7.3,14.2);c.lineTo(2.5,9.6);c.lineTo(9.2,8.7);c.closePath();
            if(name==="star-filled")c.fill();else c.stroke();break
        case "info": circle(12,12,9);line([12,11,12,17]);circle(12,7,.6);break
        case "sparkles": line([12,2,14,8,20,10,14,12,12,18,10,12,4,10,10,8,12,2]);line([20,15,21,18,24,19,21,20,20,23,19,20,16,19,19,18,20,15]);break
        case "settings": circle(12,12,4);for(var k=0;k<8;k++){var a=k*Math.PI/4;line([12+Math.cos(a)*7,12+Math.sin(a)*7,12+Math.cos(a)*10,12+Math.sin(a)*10]);}circle(12,12,8);break
        default: box(3,4,18,16,3);break
        }
    }
}
