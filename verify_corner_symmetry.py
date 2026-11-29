"""Mirror the four real UI corners and compare their outer antialias/border band."""
from pathlib import Path
import json, math, sys
from PySide6.QtCore import QUrl, Qt, QObject, QMetaObject
from PySide6.QtWidgets import QApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from appearance import Appearance, THEMES
from qt_app import Backend

app=QApplication(sys.argv);QQuickStyle.setStyle('Basic')
root=Path(__file__).parent;scale=app.primaryScreen().devicePixelRatio()
out=root/'corner-symmetry'/str(scale);out.mkdir(parents=True,exist_ok=True)
settings=Appearance(out/'isolated.json');settings.setOption('animationsEnabled',False)
backend=Backend();backend._startup_loaded=True
engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('appearance',settings);engine.rootContext().setContextProperty('backend',backend)
engine.load(QUrl.fromLocalFile(str(root/'Main.qml')));window=engine.rootObjects()[0];settings.attach_window(window)
reports=[]
cases=[(1380,860,.91,0,t['id']) for t in THEMES]+[(1120,700,.65,0,'smoke'),(1121,701,1,0,'smoke'),(1249,779,.91,1,'smoke'),(1120,700,.91,2,'smoke'),(1120,700,.91,3,'smoke'),(1120,700,.91,4,'smoke'),(1120,700,.91,5,'smoke')]
if '--baseline' in sys.argv:cases=cases[:1]
for index,(width,height,glass,page,theme) in enumerate(cases):
    window.resize(width,height);settings.selectTheme(theme);settings.setOption('glassOpacity',glass);backend.navigate(min(page,3))
    if page==4:backend._confirm('uninstall','只读界面测试','只检查弹窗，不启动卸载。')
    if page==5:backend._completed('recycle',None,'只读界面测试，不执行清理。')
    QTest.qWait(100)
    frame=window.grabWindow();w=frame.width();h=frame.height();r=22*scale
    mismatches=[];maxalpha=0;maxrgb=0;samples=0
    for x in range(math.ceil(r+1)):
        for y in range(math.ceil(r+1)):
            distance=r-math.hypot(r-x-.5,r-y-.5)
            if not -1.0*scale<=distance<=.7*scale:continue
            colors=[frame.pixelColor(px,py).getRgb() for px,py in [(x,y),(w-x-1,y),(x,h-y-1),(w-x-1,h-y-1)]]
            a=max(c[3] for c in colors)-min(c[3] for c in colors)
            mixed=[[round(c[k]*c[3]/255+255-c[3]) for k in range(3)] for c in colors]
            rgb=max(max(c[k] for c in mixed)-min(c[k] for c in mixed) for k in range(3))
            maxalpha=max(maxalpha,a);maxrgb=max(maxrgb,rgb);samples+=1
            if a>1 or rgb>1:mismatches.append(dict(x=x,y=y,alphaDelta=a,compositeDelta=rgb,colors=colors))
    for name,ox,oy in [('TL',0,0),('TR',w-48,0),('BL',0,h-48),('BR',w-48,h-48)]:
        frame.copy(ox,oy,48,48).save(str(out/f'{index}-{name}.png'))
    reports.append(dict(size=[width,height],theme=theme,glass=glass,page=page,samples=samples,mismatched=len(mismatches),maxAlphaDelta=maxalpha,maxCompositeDelta=maxrgb,examples=mismatches[:3]))
    if page==4:QMetaObject.invokeMethod(window.findChild(QObject,'confirmationDialog'),'reject')
    if page==5:QMetaObject.invokeMethod(window.findChild(QObject,'operationErrorDialog'),'close')
window.close();(out/('baseline.json' if '--baseline' in sys.argv else 'results.json')).write_text(json.dumps(reports,indent=2));print(json.dumps(reports))
if '--baseline' not in sys.argv:assert all(c['maxAlphaDelta']<=1 and c['maxCompositeDelta']<=1 for c in reports),'Four corners have different edge profiles'
