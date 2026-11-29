"""Exercise the real settings panel at narrow/wide sizes and switch both ways."""
from pathlib import Path
import json,sys
from PySide6.QtCore import QUrl,QPointF,Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from appearance import Appearance
from qt_app import Backend
from verify_layout import visual_items

app=QApplication(sys.argv);font=QFont('Microsoft YaHei UI');font.setPixelSize(13);app.setFont(font);QQuickStyle.setStyle('Basic')
root=Path(__file__).parent;out=root/'settings-verification'/str(app.primaryScreen().devicePixelRatio());out.mkdir(parents=True,exist_ok=True)
settings=Appearance(out/'isolated.json');settings.setOption('animationsEnabled',False)
backend=Backend();engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('appearance',settings);engine.rootContext().setContextProperty('backend',backend)
warnings=[];engine.warnings.connect(lambda items:warnings.extend(str(i.toString()) for i in items))
engine.load(QUrl.fromLocalFile(str(root/'Main.qml')));window=engine.rootObjects()[0];backend.navigate(3)
def find(name):return next(i for i in visual_items(window.contentItem()) if i.objectName()==name)
rows=[('motionSettingRow','animationsSwitch','animationsEnabled'),('softLightSettingRow','softLightSwitch','backdropEnabled'),('compactSettingRow','compactRowsSwitch','compactRows')]
reports=[]
for width,height in [(1380,860),(1120,700),(1121,701)]:
    window.resize(width,height);QTest.qWait(120)
    switches=[]
    for rowname,switchname,key in rows:
        row=find(rowname);toggle=find(switchname);copy=find(rowname+'Copy');description=find(rowname+'Description')
        assert abs(toggle.y()+toggle.height()/2-row.height()/2)<=.5,(rowname,'switch not centered',toggle.y(),toggle.height(),row.height())
        assert abs(copy.y()+copy.height()/2-row.height()/2)<=.5,(rowname,'text not centered')
        assert copy.x()+copy.width()+20<=toggle.x(),(rowname,'text overlaps switch')
        assert description.height()>=description.property('contentHeight')-.5,(rowname,'description clipped')
        switches.append(toggle.mapToScene(QPointF(toggle.width(),0)).x())
    assert max(switches)-min(switches)<.5,('Switch right edges differ',switches)
    # Scroll only the settings view to show the entire tested panel.
    scroller=find('appearanceSettingsScroll');flick=scroller.property('contentItem');panel=find('interfaceOptionsPanel')
    flick.setProperty('contentY',min(panel.y()-20,max(0,flick.property('contentHeight')-flick.height())))
    QTest.qWait(80);window.grabWindow().save(str(out/f'panel-{width}.png'))
    for rowname,switchname,key in rows:
        toggle=find(switchname)
        for _ in range(2):
            previous=getattr(settings,key)
            point=toggle.mapToScene(QPointF(toggle.width()/2,toggle.height()/2)).toPoint()
            assert 0<=point.y()<window.height(),(switchname,'not visible')
            QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point);QTest.qWait(35)
            assert getattr(settings,key)!=previous,(switchname,'toggle not connected')
    reports.append(dict(size=[width,height],switchRightEdges=switches,aligned=True,togglesBothWays=True))
assert not warnings,warnings
settings.save();window.close();(out/'results.json').write_text(json.dumps(reports,indent=2));print(json.dumps(reports))
