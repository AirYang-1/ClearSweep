"""Inspect the real desktop composite over our own white test background."""
from pathlib import Path
import json
import sys
from PySide6.QtCore import Qt, QUrl, QRect, QMetaObject, QObject
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from appearance import Appearance, THEMES
from qt_app import Backend

app=QApplication(sys.argv);font=QFont('Microsoft YaHei UI');font.setPixelSize(13);app.setFont(font);QQuickStyle.setStyle('Basic')
root=Path(__file__).parent;out=root/'chrome-verification'/('scale-'+str(app.primaryScreen().devicePixelRatio()));out.mkdir(parents=True,exist_ok=True)
appearance=Appearance(out/'isolated.json');backend=Backend()
back=QWidget();back.setWindowFlags(Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint);back.setStyleSheet('background:white;')
available=app.primaryScreen().availableGeometry();back.setGeometry(available.adjusted(50,50,-50,-50));back.show();QTest.qWait(200)
engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('backend',backend);engine.rootContext().setContextProperty('appearance',appearance)
engine.load(QUrl.fromLocalFile(str(root/'Main.qml')));window=engine.rootObjects()[0]
window.setFlag(Qt.WindowStaysOnTopHint,True)
window.setGeometry(QRect(available.center().x()-560,available.center().y()-350,1120,700));window.show();window.raise_();window.requestActivate()
if hasattr(appearance,'attach_window'):appearance.attach_window(window)
appearance.apply_backdrop(window)
results=[]
cases=[(1,.91,True),(.75,.65,True),(1,1,False),(.85,.8,False)]+[(.82,.88,True)]*len(THEMES)
for index,(opacity,glass,backdrop) in enumerate(cases):
    if index>=4:appearance.selectTheme(THEMES[index-4]['id'])
    if index==2:
        window.showMaximized();QTest.qWait(120);window.showNormal();QTest.qWait(120)
    if index==3:backend._completed('recycle',None,'只读测试：C:\\Example\\Locked fixture\nWindows 0x80270028')
    appearance.setOption('windowOpacity',opacity);appearance.setOption('glassOpacity',glass);appearance.setOption('backdropEnabled',backdrop)
    appearance.apply_backdrop(window);QTest.qWait(400)
    area=QRect(window.x()-12,window.y()-12,window.width()+24,window.height()+24)
    shot=window.screen().grabWindow(0,area.x(),area.y(),area.width(),area.height()).toImage()
    shot.save(str(out/f'composite-{index}.png'))
    scale=shot.width()/area.width();w=window.width();h=window.height()
    points=[(1,1),(5,5),(w-2,1),(w-6,5),(1,h-2),(5,h-6),(w-2,h-2),(w-6,h-6),(-3,10),(10,-3),(w+2,10),(w-10,-3),(-3,h-10),(10,h+2),(w+2,h-10),(w-10,h+2)]
    samples=[shot.pixelColor(round((x+12)*scale),round((y+12)*scale)).getRgb()[:3] for x,y in points]
    results.append(dict(theme=appearance.themeId,opacity=opacity,glass=glass,backdrop=backdrop,samples=samples,clean=all(min(c)>=250 for c in samples)))
    if index==3:QMetaObject.invokeMethod(window.findChild(QObject,'operationErrorDialog'),'close')
window.close();back.close()
(out/'results.json').write_text(json.dumps(results,indent=2));print(json.dumps(results))
if '--baseline' not in sys.argv:assert all(r['clean'] for r in results),'Native corner or shadow residue is visible on white'
