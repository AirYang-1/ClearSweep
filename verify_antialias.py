"""Compare actual desktop edge pixels with Qt's antialiased alpha output."""
from pathlib import Path
import json
from PySide6.QtCore import Qt,QUrl,QRectF
from PySide6.QtGui import QPainterPath,QRegion
from PySide6.QtWidgets import QApplication,QWidget
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from appearance import Appearance
from qt_app import Backend

app=QApplication([]);QQuickStyle.setStyle('Basic')
root=Path(__file__).parent;out=root/'chrome-verification'/('aa-'+str(app.primaryScreen().devicePixelRatio()));out.mkdir(parents=True,exist_ok=True)
settings=Appearance(out/'isolated.json');settings.setOption('windowOpacity',1);settings.setOption('glassOpacity',1);settings.setOption('glowStrength',0)
backend=Backend();back=QWidget();back.setWindowFlags(Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint);back.setStyleSheet('background:white;')
area=app.primaryScreen().availableGeometry();back.setGeometry(area.adjusted(30,30,-30,-30));back.show();QTest.qWait(150)
engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('appearance',settings);engine.rootContext().setContextProperty('backend',backend)
engine.load(QUrl.fromLocalFile(str(root/'Main.qml')));window=engine.rootObjects()[0]
window.setFlag(Qt.WindowStaysOnTopHint,True)
window.setGeometry(area.center().x()-560,area.center().y()-350,1120,700);window.show();window.raise_();settings.apply_backdrop(window);QTest.qWait(250)
reports=[]
for hard in (True,False):
    path=QPainterPath();path.addRoundedRect(QRectF(0,0,window.width(),window.height()),22,22)
    window.setMask(QRegion(path.toFillPolygon().toPolygon()) if hard else QRegion());QTest.qWait(250)
    surface=window.grabWindow();scale=surface.width()/window.width();width=surface.width();height=surface.height();radius=round(24*scale)
    desktop=window.screen().grabWindow(0,window.x(),window.y(),window.width(),window.height()).toImage()
    desktop.save(str(out/('native-region.png' if hard else 'alpha-only.png')))
    corners=[]
    for name,ox,oy in [('TL',0,0),('TR',width-radius,0),('BL',0,height-radius),('BR',width-radius,height-radius)]:
        samples=[]
        for x in range(ox,ox+radius):
            for y in range(oy,oy+radius):
                c=surface.pixelColor(x,y);a=c.alpha()/255
                if not 0<a<1:continue
                expected=[round(v*a+255*(1-a)) for v in c.getRgb()[:3]]
                actual=list(desktop.pixelColor(x,y).getRgb()[:3]);delta=max(abs(v-w) for v,w in zip(expected,actual))
                samples.append(dict(x=x-ox,y=y-oy,alpha=c.alpha(),expected=expected,actual=actual,delta=delta))
        bad=[p for p in samples if p['delta']>5]
        corners.append(dict(corner=name,antialiasPixels=len(samples),clippedPixels=len(bad),maxDelta=max((p['delta'] for p in samples),default=0),examples=bad[:3]))
    reports.append(dict(nativeRegion=hard,corners=corners))
window.close();back.close();(out/'edge-pixels.json').write_text(json.dumps(reports,indent=2));print(json.dumps(reports))
assert sum(c['clippedPixels'] for c in reports[0]['corners'])>0,'Baseline did not reproduce clipped antialiasing'
assert all(c['antialiasPixels']>0 and c['clippedPixels']==0 for c in reports[1]['corners']),'Alpha-only window does not match the expected smooth edge'
