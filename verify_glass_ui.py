"""Exercise the actual QML with isolated preferences and inert software records."""
from pathlib import Path
import json
from datetime import date
import sys
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QPointF, Qt, QUrl, QObject, QMetaObject
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from appearance import Appearance, THEMES
from app_meta import VERSION
from batch_residual import ACTION as BATCH_RESIDUAL_ACTION
from operations import OperationJournal
from qt_app import Backend, Job, PYTHON_STARTED
from updates import newest_release
from verify_layout import visual_items, inspect_buttons


def main():
    app=QApplication(sys.argv);font=QFont('Microsoft YaHei UI');font.setPixelSize(13);app.setFont(font)
    QQuickStyle.setStyle('Basic')
    root=Path(__file__).resolve().parent
    output=Path(sys.argv[1] if len(sys.argv)>1 else root/'glass-ui-verification');output.mkdir(parents=True,exist_ok=True)
    preferences=output/'isolated-appearance.json'
    if preferences.exists():preferences.unlink()
    backend=Backend()
    appearance=Appearance(preferences, picker=backend.picker)
    # Keep UI regression checks reproducible without publishing machine inventory.
    snapshot=[]
    for index,(name,category) in enumerate([('Diodos','apps'),('Example Desktop','apps'),('Example Runtime','components'),('Example System','system'),('Example Hidden','hidden')]):
        snapshot.append(dict(id='ui-fixture-'+str(index),name=name,publisher='ClearSweep UI fixture',version='1.0',category=category,readOnly=category in ('system','hidden'),size='12 MB',sizeMB=12,date=date.today().isoformat(),dateEstimated=True,dateSource='卸载登记更新时间（参考）',location=r'C:\Program Files\ClearSweep UI Fixture',command=r'"C:\Program Files\ClearSweep UI Fixture\uninstall.exe"',source='自建测试数据',view='Registry64',icon='',iconUrl='',ownIcon=False))
        snapshot[-1].update(registryRevision="123", hive="CurrentUser", key="ui-fixture-" + str(index))
    backend._all=snapshot;backend._filter()
    backend._store_loaded=True
    backend._store=[dict(snapshot[0],id='fixture-store',name='Store preview',category='store',command='',readOnly=True)]
    backend._startup_loaded=True
    backend._startup=[dict(name='Current user example',command='Inert example command',scope='当前用户',state='已注册',manage=True,disabled=False),dict(name='System example',command='Inert system command',scope='所有用户',state='只读',manage=False,disabled=False)]
    operations=[]
    backend._submit=lambda action,**payload:operations.append((action,payload))
    engine=QQmlApplicationEngine();engine.rootContext().setContextProperty('backend',backend);engine.rootContext().setContextProperty('appearance',appearance)
    warnings=[]
    engine.warnings.connect(lambda values:warnings.extend(str(v.toString()) for v in values))
    engine.load(QUrl.fromLocalFile(str(root/'Main.qml')))
    assert engine.rootObjects(),warnings
    window=engine.rootObjects()[0]
    window.setProperty('nativeWindowMoveEnabled',False)
    appearance.apply_backdrop(window)
    window.setWidth(1380);window.setHeight(860);QTest.qWait(200)
    window.requestActivate()
    assert QTest.qWaitForWindowActive(window), 'Test window could not gain focus'
    drag_requests=[]
    window.systemMoveRequested.connect(lambda:drag_requests.append(True))
    for point in ((95,45),(520,8),(window.width()-60,72)):
        QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,QPointF(*point).toPoint());QTest.qWait(20)
    assert len(drag_requests)==3,'Top bar and logo must both request native movement'

    def find(name):
        items=[i for i in visual_items(window.contentItem()) if i.objectName()==name]
        assert items,name
        return items[0]

    def click(name):
        if not window.isActive():
            window.requestActivate()
            assert QTest.qWaitForWindowActive(window), f'Could not activate window before {name}'
        target=find(name)
        point=target.mapToScene(QPointF(target.width()/2,target.height()/2)).toPoint()
        assert 0<=point.x()<window.width() and 0<=point.y()<window.height(),(name,point)
        QTest.mouseMove(window,point);QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point);QTest.qWait(240)
        if not window.isActive():
            window.requestActivate()
            assert QTest.qWaitForWindowActive(window), f'Could not restore window focus after {name}'

    def choose_category(category):
        if backend.page!=0:
            click("navPage0")
        click("appCategory")
        click("categoryTab"+str(category))

    # Check real rendered hover frames, pointer tracking and label-only press feedback.
    initial_motion = appearance.animationsEnabled
    appearance.setOption("animationsEnabled", True)
    action = find("uninstallAction")
    action_icon = find("uninstallActionIcon")
    action_rim = find("uninstallActionRim")
    outside = action.mapToScene(QPointF(40, -24)).toPoint()
    left = action.mapToScene(QPointF(22, action.height()/2)).toPoint()
    right = action.mapToScene(QPointF(action.width()-22, action.height()/2)).toPoint()
    QTest.mouseMove(window, outside)
    QTest.qWait(190)
    resting_frame = window.grabWindow()
    icon_position = action_icon.mapToScene(QPointF(0,0))
    QTest.mouseMove(window, left)
    QTest.qWait(195)
    assert action_rim.isVisible() and action_rim.property("level") > .8
    action_light = (action_rim.property("level"), action_rim.property("halo"))
    assert action_icon.scale() > 1.06 and action_icon.mapToScene(QPointF(0,0)).y() < icon_position.y()-1
    left_angle = action_rim.property("degrees")
    left_frame = window.grabWindow()
    origin = action.mapToScene(QPointF(0,0))
    ratio = left_frame.width() / window.width()
    def sample(frame, x, y):
        return frame.pixelColor(round((origin.x()+x)*ratio), round((origin.y()+y)*ratio)).rgb()
    for x,y in ((-3,14),(action.width()+2,14),(action.width()/2,-3),(action.width()/2,action.height()+2)):
        assert sample(resting_frame,x,y) != sample(left_frame,x,y), ("Missing outer halo", x, y)
    QTest.mouseMove(window,right)
    QTest.qWait(120)
    assert abs(action_rim.property("degrees") - left_angle) > 90
    right_frame = window.grabWindow()
    for side, frame in (("left",left_frame),("right",right_frame)):
        frame.copy(round((origin.x()-16)*ratio),round((origin.y()-16)*ratio),
                   round((action.width()+32)*ratio),round((action.height()+32)*ratio)).save(str(output/f"hover-{side}.png"))
    QTest.mousePress(window,Qt.LeftButton,Qt.NoModifier,right)
    QTest.qWait(74)
    assert action.property("pressFlash") > .10 and action.property("contentItem").scale() < .99
    QTest.mouseRelease(window,Qt.LeftButton,Qt.NoModifier,outside)
    assert not backend._pending
    click("navPage0")
    click_effect = find("navPage0ClickLight")
    nav_rim = find("navPage0Rim")
    assert click_effect.isVisible() and 0 < click_effect.property("rimPhase") < 1
    assert all(abs(nav_rim.property(key)-strength) < .02 for key,strength in zip(("level","halo"),action_light))
    assert window.grabWindow().save(str(output/"sidebar-click-light.png"))
    appearance.setOption("animationsEnabled", initial_motion)

    # Press different parts of the persistent history workspace button.
    history_clicks = 0
    with patch.object(backend._journal, 'list_entries', return_value=([], 0)):
        for width, height, opacity in ((1380, 860, 1.0), (1120, 700, .75)):
            window.resize(width, height)
            appearance.setOption('windowOpacity', opacity)
            for fraction in (.12, .5, .88):
                QTest.qWait(80)
                history = find('navPage5')
                point = history.mapToScene(QPointF(history.width() * fraction, history.height() / 2)).toPoint()
                QTest.mouseMove(window, point)
                if fraction == .88:
                    QTest.qWait(730)
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
                QTest.qWait(80)
                assert backend.page == 5, ('History click missed', width, fraction, point, len(drag_requests))
                history_clicks += 1
                assert history.property('selected')
                click('navPage0')
                assert backend.page == 0, 'Software workspace did not return to the installed list'
    appearance.setOption('windowOpacity', 1.0)
    window.resize(1380, 860)
    QTest.qWait(80)
    click('appSearch')
    assert find('appSearch').hasActiveFocus(), 'Search did not receive the title-bar click'
    for name, extension in (('exportAction', '.csv'), ('exportHtmlAction', '.html')):
        click('appExport')
        click(name)
        assert backend.picker.active and backend.picker.extension == extension, name
        backend.picker.cancel()
        QTest.qWait(100)
    click('refreshAction')
    assert operations.pop() == ('inventory', {})
    click('rescueAction')
    assert backend.page == 6
    click('rescueFilePickerAction')
    assert backend.picker.active and backend.picker.nameFilters == ['*.exe', '*.lnk']
    backend.picker.cancel()
    QTest.qWait(100)
    click('rescueFolderPickerAction')
    assert backend.picker.active and backend.picker.mode == 'folder'
    backend.picker.cancel()
    QTest.qWait(100)
    click('historyBackAction')
    assert backend.page == 0
    assert len(drag_requests) == 3, 'A toolbar control also started a window drag'

    lazy_settings=find('settingsPageLoader')
    assert not lazy_settings.property('active') and lazy_settings.property('item') is None,'Settings loaded before first visit'
    for name,page in (('residualPageLoader',1),('startupPageLoader',2)):
        loader=find(name)
        assert not loader.property('active') and loader.property('item') is None, name
        backend.navigate(page);QTest.qWait(60)
        item=loader.property('item')
        assert item is not None, name
        backend.navigate(0);QTest.qWait(60)
        assert loader.property('item')==item and not loader.isVisible(), name
    backend.navigate(3);QTest.qWait(100);settings_item=lazy_settings.property('item')
    assert settings_item is not None,'Settings did not load on first visit'
    backend.navigate(0);backend.navigate(3);QTest.qWait(30)
    assert lazy_settings.property('item')==settings_item,'Settings were recreated after navigation'
    backend.navigate(0)

    # A mouse category click must retire the previous navigation button's focus.
    focus_transitions=[]
    for source_page in (1,2,3,4):
        for category in (0,5,4):
            click('navPage'+str(source_page))
            retired=find('navPage'+str(source_page))
            assert retired.hasActiveFocus(), (source_page, category, backend.page, window.isActive())
            choose_category(category)
            if backend.page!=0 or backend.category!=category:
                window.grabWindow().save(str(output/'navigation-failure.png'))
            assert backend.page==0 and backend.category==category, (source_page, category, backend.page, backend.category)
            assert not retired.hasActiveFocus(),('Stale navigation focus',source_page,category)
            assert [i for i in range(5) if find('navPage'+str(i)).property('selected')]==[0]
            focus_transitions.append([source_page,category])
    keyboard_target=find('navPage1')
    keyboard_target.forceActiveFocus(Qt.TabFocusReason);QTest.qWait(20)
    assert keyboard_target.property('visualFocus'),'Keyboard focus cue disappeared'
    QTest.keyClick(window,Qt.Key_Space);QTest.qWait(220)
    assert backend.page==1,'Keyboard navigation activation failed'
    choose_category(0);assert not keyboard_target.property('visualFocus')

    # Every category dispatches its own stable ID, including the moved driver category.
    for category in [5,1,2,3,4,0]:
        choose_category(category)
        if backend.category!=category:
            window.grabWindow().save(str(output/'click-failure.png'))
        assert backend.category==category,(category,backend.category,find('categoryTab'+str(category)).width(),find('categoryTab'+str(category)).height())
    diodos=next(a for a in backend._all if a['name']=='Diodos')
    backend.select(diodos['id'])
    index=next(i for i,a in enumerate(backend.apps) if a['id']==diodos['id'])
    find('applicationList').setProperty('contentY',index*67)
    QTest.qWait(150);window.grabWindow().save(str(output/'software-management.png'))
    assert VERSION in find('appVersionLabel').property('text')

    QTest.keyClick(window,Qt.Key_K,Qt.ControlModifier);QTest.qWait(120)
    finder=window.findChild(QObject,'featureSearchDialog')
    assert finder.property('visible') and find('featureSearchField').hasActiveFocus()
    find('featureSearchField').setProperty('text','右键菜单')
    assert find('featureSearchResults').property('count')==1
    QTest.keyClick(window,Qt.Key_Return);QTest.qWait(120)
    assert backend.page==7 and backend.maintenanceMode==1 and not finder.property('visible')
    click('featureSearchAction')
    find('featureSearchField').setProperty('text','卸载查询')
    assert find('featureSearchResults').property('count')==1
    QTest.keyClick(window,Qt.Key_Return);QTest.qWait(120)
    assert backend.page==5 and not find('operationHistoryPage').property('recovery')
    click('navPage0')
    assert backend.selected['id']==diodos['id']

    record=dict(id='app-fixture',group='app-fixture',appId=diodos['id'],app=diodos['name'],version=diodos['version'],
                source='',location='',time='2026-12-04T10:00',state='完成',label='备份关联登记',
                requested=[],message='',items=[dict(kind='注册表备份',path='登记路径',backup='测试文件')])
    unrelated=dict(record,id='other-fixture',group='other-fixture',appId='another-app',app=diodos['name'])
    with patch.object(backend._journal,'list_entries',return_value=([unrelated,record],0)), \
            patch.object(backend,'_start_recovery_check'):
        click('selectedAppHistoryAction')
        assert backend.historyAppName==diodos['name'] and backend.history==[record]
        find('historySearch').setProperty('text','备份关联登记')
        click('historyRelatedRecovery')
        assert not find('historySearch').property('text')
        assert find('operationHistoryPage').property('recoveryGroup')==record['group']
        assert backend.selectedHistory['id']==record['id']
        click('historyBackFromAppAction')

    # The destructive action only opens its confirmation; reject it through the real button.
    appearance.setOption('windowOpacity',.83)
    click('uninstallAction')
    dialog=window.findChild(QObject,'confirmationDialog')
    assert dialog.property('visible') and backend._pending[0]=='uninstall'
    assert window.opacity()==1
    click('confirmCancel')
    assert not backend._pending and not operations
    assert abs(window.opacity()-.83)<.001
    appearance.setOption('windowOpacity',1.0)

    backend._completed('recycle',None,'C:\\Example\\Locked fixture\nWindows error 0x80270028')
    QTest.qWait(120)
    error=window.findChild(QObject,'operationErrorDialog')
    assert error.property('visible') and '0x80270028' in error.property('message')
    assert not backend._pending and not operations
    click('operationErrorClose')
    assert not error.property('visible') and not operations

    click('navPage2')
    startup=find('startupList')
    # A system entry may be selected but the UI must keep it read-only.
    backend.selectStartup(1);QTest.qWait(20)
    protected=[i.parentItem().parentItem() for i in visual_items(window.contentItem()) if i.objectName()=='actionLabelGroup' and i.isVisible() and i.parentItem().parentItem().property('text')=='备份并禁用…']
    assert protected and not protected[0].isEnabled()
    window.grabWindow().save(str(output/'startup-management.png'))
    backend._target=dict(diodos)
    backend._residuals=[dict(kind='文件夹',path=r'C:\Example\Review-only-fixture',evidence='只用于界面检查',canClean=True,selected=False,size='1 MB',bytes=1048576)]
    backend.residualsChanged.emit();click('navPage1')
    assert backend.cleanCount==0
    click('residualCheckbox');assert backend.cleanCount==1
    click('recycleResidualAction')
    assert find('confirmBackupAndRecycle').isVisible() and backend.confirmCanBackup
    assert backend._residuals[0]['path'] in dialog.property('message')
    click('confirmCancel');assert not backend._pending and not operations
    click('recycleResidualAction');click('confirmBackupAndRecycle')
    action, payload = operations.pop()
    assert action == 'recycle' and payload['backupFiles'] and payload['paths'] == [backend._residuals[0]['path']]
    click('residualCheckbox');assert backend.cleanCount==0
    window.grabWindow().save(str(output/'residual-review.png'))
    registry = r'HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Uninstall'
    anchor = dict(diodos, source=registry + r'\FixtureAnchor', view="Registry64")
    sibling = dict(anchor, source=registry + r'\FixtureRelated', view="Registry32")
    registrations = [dict(kind="注册表", path=item["source"]+" ["+item["view"]+"]",
                          canClean=item is anchor, selected=False, size="—", bytes=0,
                          evidence="同一应用和卸载程序", risk="测试登记", registryBackup=item,
                          relatedRegistry=item is sibling) for item in (sibling, anchor)]
    backend._completed('cleanup', {"items": registrations, "registryAnchor": anchor}, "")
    appearance.setOption("animationsEnabled", True)
    rail = find("residualGroupTabsSelection")
    tab = find("residualGroup注册表")
    previous_x = rail.x()
    target_x = tab.mapToItem(rail.parentItem(), QPointF(0,0)).x()
    assert rail.isVisible() and target_x > previous_x
    point = tab.mapToScene(QPointF(tab.width()/2,tab.height()/2)).toPoint()
    QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point)
    QTest.qWait(48)
    assert previous_x < rail.x() < target_x, (previous_x,rail.x(),target_x)
    QTest.qWait(245)
    assert abs(rail.x()-target_x) < 1 and tab.property("selected")
    marker = find("residualGroupTabsSelectionMarker")
    assert marker.isVisible() and marker.x()+marker.width() < 0
    appearance.setOption("animationsEnabled", initial_motion)
    assert not find("removeCleanupRegistryAction").isVisible(), "Related row exposes primary removal"
    click("backupRegistryGroupAction")
    assert dialog.property("visible") and all(row["path"] in dialog.property("message") for row in registrations)
    assert not find("confirmBackupAndRecycle").isVisible()
    window.grabWindow().save(str(output/'registry-group-confirmation.png'))
    click('confirmCancel');assert not backend._pending and not operations
    click("backupRegistryGroupAction");click("confirmAccept")
    action, payload=operations.pop()
    assert action=="backup-registry-group" and payload["registrations"]==[sibling,anchor]
    appearance.setOption("animationsEnabled", True)
    backend._completed("backup-registry-group",dict(message="备份成功 2 条，失败 0 条。",state="完成"),"")
    QTest.qWait(220)
    pulse = find("backupResultPulse")
    assert pulse.isVisible() and .02 < pulse.property("rimPhase") < .99
    assert .02 < pulse.property("dotPhase") < .99
    assert window.grabWindow().save(str(output/"backup-result-sweep.png"))
    QTest.qWait(140)
    assert pulse.property("rimPhase") > .4
    appearance.setOption("glowEnabled",False)
    assert not pulse.isVisible()
    appearance.setOption("glowEnabled",True)
    appearance.setOption("animationsEnabled",initial_motion)
    click("informationClose")
    assert inspect_buttons(window)
    window.grabWindow().save(str(output/'registry-group-review.png'))
    click('registryReferencesTab')
    assert backend.maintenanceView and backend.maintenanceMode==6
    click('maintenanceScan')
    assert operations.pop()==('maintenance',{'section':'references'})
    backend._completed('maintenance',dict(items=[
        dict(kind='App Paths',id='test-app.exe',name='test-app.exe',path=r'HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\App Paths\test-app.exe',
             target=r'C:\Example\TestApp\test-app.exe',scope='当前用户 / 64 位',canReview=False,canRemove=True,revision='sample'),
        dict(kind='App Paths',id='protected-test',name='setup.exe',path=r'HKEY_LOCAL_MACHINE\Software\Microsoft\Windows\CurrentVersion\App Paths\setup.exe',
             target=r'C:\Example\Diodos\setup.exe',scope='系统 / 64 位',canReview=False,canRemove=False,revision='',
             ownerName=diodos['name'],ownerId=diodos['id'],reason='目标 EXE 已丢失，但路径仍关联 Diodos'),
    ]),'')
    QTest.qWait(80)
    assert backend.maintenanceActionCount==1 and backend.maintenanceDiagnosticCount==1
    assert len(backend.maintenanceRows)==1
    assert window.grabWindow().save(str(output/'maintenance-review.png'))
    click('removeAppPath')
    assert backend._pending[0]=='remove-reference'
    click('confirmCancel')
    assert not operations
    click('maintenanceDiagnostics')
    assert len(backend.maintenanceRows)==1 and backend.maintenanceRows[0]['id']=='protected-test'
    click('maintenanceDetails')
    dialog=window.findChild(QObject,'informationDialog')
    assert dialog.property('visible') and '路径仍关联 Diodos' in dialog.property('message')
    with patch.object(QGuiApplication, 'clipboard') as clipboard:
        click('copyMaintenanceDetails')
        assert find('copyMaintenanceDetails').property('text')=='已复制', 'Diagnostics button did not receive click'
        copied = clipboard.return_value.setText.call_args.args[0]
        assert 'HKEY_LOCAL_MACHINE' in copied
    assert window.grabWindow().save(str(output/'maintenance-diagnostics.png'))
    click('locateMaintenanceOwner')
    assert backend.page==0 and backend.selected['id']==diodos['id']
    assert find('appSearch').property('text')=='Diodos'
    find('appSearch').setProperty('text','')
    click('navPage1')
    click('maintenanceTab')
    click('maintenanceScan')
    assert operations.pop()==('maintenance',{'section':'history'})
    backend._completed('maintenance',dict(items=[
        dict(kind='历史安装目录',id='historical-fixture',name='测试软件',path=r'C:\Example\TestApp',
             target='',scope='原登记与卸载程序均已不存在',canReview=True,canRemove=False,revision='')
    ]),'')
    click('reviewHistory')
    assert not backend.maintenanceView
    assert operations.pop()==('cleanup',dict(historyId='historical-fixture'))
    backend.showMaintenance(True)
    window.setWidth(1120);window.setHeight(700);QTest.qWait(150)
    click('maintenanceChooseDirectory')
    assert backend.picker.active and backend.picker.mode=='folder'
    QTest.keyClick(window,Qt.Key_Escape);QTest.qWait(120)
    assert not backend.picker.active and backend.maintenanceView and not operations
    click('maintenanceChooseDirectory')
    folder=find('pickerAddress')
    folder.setProperty('text',str(output.resolve()))
    folder.forceActiveFocus()
    QTest.keyClick(window,Qt.Key_Return);QTest.qWait(120)
    click('pickerAccept')
    assert operations.pop()==('cleanup',dict(manualPath=str(output.resolve())))
    assert not backend.maintenanceView and backend.manualCleanup
    directory=str(output.resolve())
    backend._completed('cleanup',dict(manualPath=directory,historyId='',historyName='',items=[
        dict(kind='文件夹',path=directory,parent='',size='16 B',bytes=16,canClean=False,
             selected=False,evidence='手动指定的本机目录',risk='归属待确认'),
        dict(kind='文件',path=str(output.resolve()/'test.txt'),parent=directory,size='16 B',bytes=16,
             canClean=False,selected=False,evidence='位于指定目录的第一层',risk='仅支持定位和复制路径'),
    ]),'')
    QTest.qWait(240)
    assert not find('recycleResidualAction').isEnabled() and backend.cleanCount==0
    assert window.grabWindow().save(str(output/'manual-residual-review.png'))
    click('residualGroup文件')
    assert find('residualEvidencePage').property('group')=='文件'
    assert find('residueList').property('count')==1
    visible_text=[item.property('text') for item in visual_items(window.contentItem()) if item.isVisible()]
    assert '文件 · 内容预览 · 16 B' in visible_text, (visible_text, warnings)
    click('residualGroup')
    backend.showMaintenance(True)
    window.setWidth(1380);window.setHeight(860);QTest.qWait(150)
    click('navPage7')
    assert find('shellToolsTab').property('selected'), 'The system tools workspace lost its last tab'
    click('windowsToolsTab')
    assert backend.maintenanceMode==4
    for mode, tab, expected in [(1,'shellToolsTab',('shell-review',{'mode':'verbs'})),
                                 (2,'computerIconsTab',('shell-review',{'mode':'icons'})),
                                 (3,'driverToolsTab',('drivers',{}))]:
        click(tab)
        assert backend.page==7 and backend.maintenanceMode==mode
        click('maintenanceScan')
        assert operations.pop()==expected
        if mode == 2:
            backend._completed('shell-review',dict(items=[],ignored=12),'')
            assert not backend.maintenanceRows and '已略过 12 条正常图标登记' in backend.maintenanceMessage
        if mode == 3:
            backend._completed('drivers',dict(items=[
                dict(kind='第三方驱动包',id='oem1.inf',name='oem1.inf · Fixture',
                     path=r'C:\Example\test.inf',target='Display · 1.2',scope='已关联设备',
                     canReview=False,canRemove=False,revision='',canExport=True)
            ]),'')
            click('removeAppPath')
            assert backend.picker.active
            backend.picker.cancel()
            assert not operations
    click('windowsToolsTab')
    assert window.grabWindow().save(str(output/'windows-maintenance.png'))
    click('navPage1')
    window.resize(1120,700)
    QTest.qWait(180)
    click('maintenanceKeywordSearch')
    assert backend.maintenanceMode==5, backend.maintenanceMode
    assert not find('keywordStart').isEnabled()
    click('keywordChooseDirectory')
    assert backend.picker.active
    with tempfile.TemporaryDirectory(dir=root/'fixtures') as keyword_directory:
        backend.picker.browse(keyword_directory)
        click('pickerAccept')
        find('keywordQuery').setProperty('text','Example')
        click('keywordStart')
        action,payload=operations.pop()
        assert action=='keyword-search' and payload==dict(kind='file',scope=keyword_directory,query='Example',view='Registry64')
        hit=dict(kind='文件',name='Example.txt',path=keyword_directory+r'\Example.txt',
                 scope='名称命中',directory=keyword_directory,reason='用于核对搜索证据')
        backend._completed(action,dict(items=[hit],count=5,excluded=1,skipped=0,limit=''),'')
        QTest.qWait(100)
        assert find('reviewKeywordResult').property('text')=='审阅目录'
        assert [item.objectName() for item in visual_items(window.contentItem())
                if item.isVisible() and item.property('text')==backend.status]==['operationStatus']
        assert inspect_buttons(window)
        assert window.grabWindow().save(str(output/'keyword-search.png'))
        click('maintenanceDetails')
        assert '用于核对搜索证据' in window.findChild(QObject,'informationDialog').property('message')
        click('informationClose')
        click('reviewKeywordResult')
        assert operations.pop()==('cleanup',dict(manualPath=keyword_directory))
        assert backend.manualCleanup and not backend.maintenanceView
    backend.showMaintenance(True)
    click('keywordRegistry')
    click('keywordRegistry32')
    click('keywordStart')
    action,payload=operations.pop()
    assert action=='keyword-search' and payload==dict(kind='registry',scope=r'HKCU\Software',query='Example',view='Registry32')
    reg=dict(kind='注册表数值',name='Example',path=r'HKEY_CURRENT_USER\Software\Example',
             scope='32 位 · 数值名称命中',hive='CurrentUser',key=r'Software\Example',view='Registry32',reason='登记名称匹配')
    backend._completed(action,dict(items=[reg],limit=''),'')
    QTest.qWait(100)
    assert not any(item.isVisible() and item.objectName() in ('removeAppPath','reviewKeywordResult')
                   for item in visual_items(window.contentItem()))
    assert window.grabWindow().save(str(output/'keyword-registry.png'))
    click('registryReferencesTab')
    job=Job("maintenance", {"section":"references"})
    backend._scan_job=job
    backend._jobs.append(job)
    backend._busy=True
    job.signals.progress.connect(backend._scan_progress)
    job.signals.progress.emit("检查 App Paths 登记", 123)
    QTest.qWait(100)
    assert find('cancelNativeScan').isVisible()
    assert '123' in find('operationStatus').property('text')
    assert [item.objectName() for item in visual_items(window.contentItem())
            if item.isVisible() and item.property('text') == backend.status] == ['operationStatus']
    assert window.grabWindow().save(str(output/'scan-progress.png'))
    click('cancelNativeScan')
    assert job.stop.is_set() and not find('cancelNativeScan').isEnabled()
    backend._completed("maintenance", dict(items=[dict(kind="App Paths", id="partial-example", name="测试路径",
        path=r'HKEY_CURRENT_USER\Software\Example', target="", scope="当前用户",
        revision="", canReview=False, canRemove=True)],
        scan=dict(cancelled=True, stage="检查 App Paths 登记", count=123)), "")
    QTest.qWait(100)
    assert not find('cancelNativeScan').isVisible() and backend.maintenanceDiagnosticCount==1
    assert backend.maintenanceDiagnostics and not backend.maintenanceRows[0]["canRemove"]
    assert '保留 1 项部分结果' in backend.maintenanceMessage
    assert window.grabWindow().save(str(output/'scan-partial.png'))
    backend.showMaintenance(False)

    click('navPage3')
    assert backend.page==3 and window.property('settingsSection')=='general'
    click('languageTraditional')
    assert appearance.language=='zh-TW'
    click('languageSimplified')
    assert appearance.language=='zh-CN'
    click('compactRowsSwitch')
    assert appearance.compactRows
    appearance.save()
    assert Appearance(preferences).compactRows
    click('compactRowsSwitch')
    assert not appearance.compactRows
    assert window.grabWindow().save(str(output/'settings-general.png'))
    click('settingsCategory-data')
    data_directory=backend._journal.root.parent
    data_directory.mkdir(parents=True,exist_ok=True)
    with patch.object(backend,'_open_recovery_location') as open_location:
        click('settingsOpenData')
        open_location.assert_called_once_with(str(data_directory))
    with patch.object(backend._journal,'list_entries',return_value=([],0)):
        click('settingsRecoveryAction')
        assert backend.page==5 and find('operationHistoryPage').property('recovery')
        click('navPage0')
    QTest.keyClick(window,Qt.Key_Comma,Qt.ControlModifier);QTest.qWait(120)
    assert backend.page==3 and window.property('settingsSection')=='general'
    assert find('settingsCategory-general').hasActiveFocus()
    QTest.keyClick(window,Qt.Key_Down);QTest.qWait(90)
    assert window.property('settingsSection')=='appearance'
    assert find('settingsCategory-appearance').hasActiveFocus()
    click('settingsCategory-integration')
    assert find('settingsSectionTitle').property('text')=='系统集成'
    click('appVersionLabel')
    assert window.property('settingsSection')=='about'
    click('settingsVerifyAction')
    assert backend.picker.active and backend.picker.extension=='.exe'
    backend.picker.cancel();QTest.qWait(100)
    backend._startup_timings={"firstFrame":PYTHON_STARTED+1.25,"inventoryReady":PYTHON_STARTED+1.75}
    click('startupDiagnosticsAction')
    dialog=window.findChild(QObject,'informationDialog')
    message=dialog.property('message')
    assert dialog.property('visible') and dialog.property('title')=='关于与诊断'
    assert f'ClearSweep v{VERSION}' in message and '主窗口已显示　1.25 秒' in message
    assert '应用清单可用　1.75 秒' in message and '解包与 UAC 确认另计' in message
    assert window.grabWindow().save(str(output/'startup-diagnostics.png'))
    click('informationClose')
    window.setWidth(1120);window.setHeight(700);QTest.qWait(150)
    click('settingsCategory-scan')
    assert operations.pop()==('exclusions',{})
    backend._completed('exclusions', dict(version=1,paths=[r'C:\Example\Keep'],keys=[]),'')
    click('chooseExcludedDirectory')
    assert backend.picker.active and backend.picker.mode=='folder'
    backend.picker.cancel();QTest.qWait(160)
    click('chooseExcludedFile')
    assert backend.picker.active and backend.picker.mode=='open'
    backend.picker.cancel();QTest.qWait(160)
    click('registryRulesTab')
    key=r'HKCU\Software\Fixture\Keep'
    find('exclusionInput').setProperty('text',key)
    click('addExclusionAction')
    assert operations.pop()==('change-exclusion',dict(operation='add',kind='registry',value=key))
    backend._completed('change-exclusion',dict(rules=dict(version=1, paths=[r'C:\Example\Keep'],
        keys=[r'HKEY_CURRENT_USER\Software\Fixture\Keep']),changed=True),'')
    assert len(backend.exclusionRows)==2 and not backend.residuals and not backend.maintenanceRows
    click('removeExclusionAction')
    assert backend._pending[1]==dict(operation='remove',kind='path',value=r'C:\Example\Keep')
    click('confirmCancel')
    assert len(backend.exclusionRows)==2 and not operations
    assert window.grabWindow().save(str(output/'scan-exclusions.png'))
    QTest.keyClick(window,Qt.Key_F5);QTest.qWait(80)
    assert operations.pop()==('exclusions',{})
    click('settingsCategory-appearance')
    window.setWidth(1380);window.setHeight(860);QTest.qWait(150)
    for theme in THEMES:
        click('theme-'+theme['id'])
        assert appearance.themeId==theme['id']
        window.grabWindow().save(str(output/('theme-'+theme['id']+'.png')))
        frame=window.grabWindow()
        assert frame.pixelColor(5,5).alpha()==0 and frame.pixelColor(5,frame.height()-6).alpha()==0
    click('theme-smoke')
    window.grabWindow().save(str(output/'appearance-settings.png'))

    def reveal_appearance(name):
        scroll = find('appearanceSettingsScroll').property('contentItem')
        item = find(name)
        center = item.mapToItem(scroll, QPointF(0,item.height()/2)).y()
        limit = max(0, scroll.property('contentHeight')-scroll.height())
        scroll.setProperty('contentY', max(0,min(limit,scroll.property('contentY')+center-scroll.height()/2)))
        QTest.qWait(90)

    reveal_appearance('accentColorSwatch')
    click('accentColorSwatch')
    picker=window.findChild(QObject,'accentColorPicker')
    assert picker.property('visible')
    wheel=find('colorWheel')
    point=wheel.mapToScene(QPointF(wheel.width()*.35,wheel.height()*.71)).toPoint()
    QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point);QTest.qWait(60)
    assert appearance.themeId=='custom' and not appearance.glowFollowsPrimary
    assert appearance.accentColor!='#B66BFF' and appearance.primaryColor=='#B66BFF'
    window.grabWindow().save(str(output/'color-picker.png'))
    QMetaObject.invokeMethod(picker,'close');QTest.qWait(245)

    # Real slider hit testing must change a persisted value, not merely its label.
    reveal_appearance('windowOpacitySlider')
    slider=find('windowOpacitySlider')
    start=slider.mapToScene(QPointF(slider.width()*.95,slider.height()/2)).toPoint()
    end=slider.mapToScene(QPointF(slider.width()*.4,slider.height()/2)).toPoint()
    QTest.mousePress(window,Qt.LeftButton,Qt.NoModifier,start);QTest.mouseMove(window,end,40);QTest.mouseRelease(window,Qt.LeftButton,Qt.NoModifier,end);QTest.qWait(120)
    assert .77<appearance.windowOpacity<.94,appearance.windowOpacity
    appearance.setOption('accentColor','#5FD9B7');appearance.setOption('glowStrength',.48);appearance.save()
    restored=Appearance(preferences)
    assert restored.accentColor=='#5FD9B7' and restored.glowStrength==.48
    assert abs(restored.windowOpacity-appearance.windowOpacity)<.001
    def assert_appearance_feedback(expected):
        assert find('appearanceSaveStatus').property('text').startswith(expected)
        assert [item.objectName() for item in visual_items(window.contentItem())
                if item.isVisible() and str(item.property('text') or '').startswith(expected)]==['appearanceSaveStatus']
    assert_appearance_feedback('设置已保存')
    assert window.grabWindow().save(str(output/'appearance-saved.png'))
    with tempfile.TemporaryDirectory(dir=root/'fixtures') as folder:
        assert appearance.exportFile(str(Path(folder)/'theme.json'))
        assert_appearance_feedback('主题已导出')
        with patch.object(appearance,'path',Path(folder)):
            appearance.setOption('glowStrength',.45)
            appearance.save()
            assert_appearance_feedback('保存失败')

    # Reset UI must restore a readable opacity even after a customized appearance.
    reveal_appearance('restoreAppearance')
    click('restoreAppearance')
    assert appearance.themeId=='smoke' and appearance.windowOpacity==1
    assert appearance.glowStrength==.7
    appearance.setOption('animationsEnabled',False)
    choose_category(0)
    assert backend.page==0
    action=find('uninstallAction')
    QTest.mouseMove(window,action.mapToScene(QPointF(18,20)).toPoint());QTest.qWait(30)
    assert abs(action.property('spotX')-action.width()/2)<.1
    QTest.mouseMove(window,action.mapToScene(QPointF(action.width()-18,20)).toPoint());QTest.qWait(30)
    assert abs(action.property('spotX')-action.width()/2)<.1

    # Off-screen geometry is brought back onto an attached display.
    appearance._values['windowGeometry']=dict(x=90000,y=90000,width=1120,height=700)
    appearance.restore_window(window);QTest.qWait(50)
    assert window.screen().availableGeometry().contains(window.geometry().center())
    appearance.remember_window(window);appearance.save()
    assert Appearance(preferences)._values['windowGeometry']['x']<90000
    # Verify first launch placement against every real attached monitor.
    displays=[]
    for screen in QGuiApplication.screens():
        appearance._values['windowGeometry']={}
        with patch('appearance.QCursor') as cursor:
            cursor.pos.return_value=screen.geometry().center()
            appearance.restore_window(window)
        QTest.qWait(40)
        assert screen.availableGeometry().contains(window.geometry()),(screen.name(),window.geometry())
        displays.append(screen.name())
    for width,height in [(1120,700),(900,600)]:
        window.setMinimumWidth(900);window.setMinimumHeight(600);window.resize(width,height);QTest.qWait(60)
        assert find('detailMetadataScroll').height()>=75
        inspect_buttons(window)
        window.grabWindow().save(str(output/f'compact-{width}.png'))
    click('moreAppActions')
    assert find('measureAppAction').isVisible()
    inspect_buttons(window)
    QTest.keyClick(window,Qt.Key_Escape);QTest.qWait(80)
    assert not any(item.isVisible() and item.objectName()=='measureAppAction'
                   for item in visual_items(window.contentItem()))
    click('navPage4')
    with tempfile.TemporaryDirectory(dir=root/'fixtures') as folder:
        test_root=Path(folder)
        child=test_root/'测试目录'
        child.mkdir()
        (child/'sample.bin').write_bytes(b'12345678')
        backend.space.choose()
        backend.picker.browse(str(test_root))
        QTest.qWait(220)
        assert backend.picker.active
        assert find('pickerEntries').property('count')==1
        assert find('pickerAddress').property('text')==str(test_root)
        window.grabWindow().save(str(output/'directory-picker.png'))
        click('pickerAccept')
        for _ in range(100):
            if not backend.space.busy:
                break
            QTest.qWait(20)
        assert not backend.space.busy
        assert find('spaceResults').property('count')==1
        assert backend.space.directories[0]['path']==str(child)
        window.grabWindow().save(str(output/'space-analysis.png'))
        baseline=test_root/'isolated-baseline.json'
        with patch.object(backend.space,'_snapshot_file',return_value=baseline):
            click('saveSnapshotAction')
            first=backend.space.snapshotHistory[0]['id']
            stored=baseline.with_suffix('')/first
            saved=stored.read_bytes()
            (child/'growth.bin').write_bytes(b'larger than before')
            backend.space.scan(str(backend.space.path))
            for _ in range(100):
                if not backend.space.busy:
                    break
                QTest.qWait(20)
            click('snapshotHistoryAction')
            click('compareSnapshotAction')
            assert any(row['name']==child.name and row['size'].startswith('+') for row in backend.space.changes)
            assert window.grabWindow().save(str(output/'snapshot-comparison.png'))
            click('saveSnapshotAction')
            assert len(backend.space.snapshotHistory)==2
            assert stored.read_bytes()==saved
            click('backToSnapshotHistory')
            assert find('spaceResults').property('count')==2

        click('cacheTab')
        backend._completed('cache-scan', dict(ruleSet=dict(version="2026.12.27.1",section="apps",rules=backend.cacheRuleSelection),items=[
            dict(app="Edge · Default", type="Cache", path=r"C:\Users\Demo\AppData\Local\Microsoft\Edge\User Data\Default\Cache",
                 reason="应用可重建的缓存", size="284.1 MB", bytes=297900000, canBrowse=True, canClean=True, selected=False),
            dict(app="Cursor", type="GPUCache", path=r"C:\Users\Demo\AppData\Roaming\Cursor\GPUCache",
                 reason="应用仍在运行，请退出后重新扫描", size="46.8 MB", bytes=49070000, canBrowse=True, canClean=False, selected=False),
            dict(app="微信", type="聊天数据目录", path=r"C:\Users\Demo\Documents\xwechat_files",
                 reason="聊天记录与附件目录，仅供空间分析", size="—", bytes=0, canBrowse=True, canClean=False, selected=False),
        ]),'')
        assert not backend.cacheCount
        backend.toggleCache(2,True)
        assert not backend.cacheCount
        backend.toggleCache(0,True)
        backend.recycleCaches()
        assert backend._pending[1]['paths']==[backend.caches[0]['path']]
        click('confirmCancel')
        QTest.qWait(160)
        window.grabWindow().save(str(output/'application-caches.png'))

        theme=test_root/'主题.json'
        appearance.selectTheme('ice')
        appearance.exportTheme()
        backend.picker.browse(str(test_root))
        QTest.qWait(220)
        find('pickerFilename').setProperty('text',theme.name)
        click('pickerAccept')
        assert theme.is_file()
        appearance.selectTheme('smoke')
        appearance.importTheme()
        backend.picker.browse(str(test_root))
        QTest.qWait(220)
        find('pickerFilename').setProperty('text',theme.name)
        click('pickerAccept')
        assert appearance.themeId=='ice'
        image=QImage(20,20,QImage.Format_RGB32)
        image.fill(QColor("#2F82A1"))
        wallpaper=test_root/'壁纸.png'
        assert image.save(str(wallpaper))
        appearance.chooseWallpaper()
        backend.picker.browse(str(test_root))
        QTest.qWait(220)
        find('pickerFilename').setProperty('text',wallpaper.name)
        click('pickerAccept')
        assert not backend.picker.active
        assert appearance.setOption("fontScale",1.15)
        assert appearance.setOption("language","zh-TW")
        QTest.qWait(160)
        assert find('desktopWallpaper').isVisible()
        assert appearance.localized("软件管理",appearance.language)=="軟體管理"
        assert window.grabWindow().save(str(output/'customized-interface.png'))
        appearance.setOption("language","zh-CN")
        appearance.setOption("fontScale",1.0)
        appearance.setOption("wallpaper","")

    updates=backend.updates
    window.requestActivate()
    assert QTest.qWaitForWindowActive(window), 'Update test requires the window to be active'
    update_dialog=window.findChild(QObject,'availableUpdateDialog')
    def discover(tag):
        updates._version, updates._url=newest_release(dict(tag_name=tag,draft=False,prerelease=False,
            assets=[dict(name='ClearSweep.exe',state='uploaded',size=100)]))
        updates.changed.emit()
        QTest.qWait(220)

    assert not update_dialog.property('visible')
    backend.confirmation.emit('确认测试','关闭后显示更新提示')
    discover('v99.0.0')
    assert not update_dialog.property('visible'), 'Update interrupted a confirmation'
    click('confirmCancel')
    QTest.qWait(200)
    assert update_dialog.property('visible'), 'Update reminder did not open after confirmation'
    assert window.grabWindow().save(str(output/'update-reminder.png'))
    with patch('updates.QDesktopServices.openUrl',return_value=True) as open_release:
        click('availableUpdateLater')
        assert not update_dialog.property('visible') and not open_release.called
        discover('v99.0.0')
        assert not update_dialog.property('visible'), 'Dismissed release was shown twice'

    version_label=find('appVersionLabel')
    update_button=find('updateAction')
    local_status=find('localRunStatus')
    assert version_label.mapToScene(QPointF(version_label.width(),0)).x()<=update_button.mapToScene(QPointF(0,0)).x()
    assert abs(version_label.mapToScene(QPointF(0,version_label.height()/2)).y()
               -update_button.mapToScene(QPointF(0,update_button.height()/2)).y())<=1
    assert local_status.mapToScene(QPointF(0,0)).y()>update_button.mapToScene(QPointF(0,update_button.height())).y()
    assert not find('updateFeedback').isVisible()
    assert window.grabWindow().save(str(output/'update-card.png'))
    assert update_button.property('text')=='下载更新'
    with patch('updates.QDesktopServices.openUrl',return_value=True) as open_release:
        click('updateAction')
        assert open_release.call_args.args[0].toString().endswith('/releases/tag/v99.0.0')
        open_release.reset_mock()
        click('appVersionLabel')
        click('settingsUpdateAction')
        assert open_release.call_args.args[0].toString().endswith('/releases/tag/v99.0.0')
        open_release.reset_mock()
        discover('v99.0.1')
        assert update_dialog.property('visible')
        click('availableUpdateDownload')
        assert not update_dialog.property('visible')
        assert open_release.call_args.args[0].toString().endswith('/releases/tag/v99.0.1')

    with tempfile.TemporaryDirectory(dir=output) as directory:
        original_journal = backend._journal
        backend._journal = OperationJournal(Path(directory) / "Operations")
        queue = backend.uninstallQueue
        try:
            window.resize(1120, 700)
            choose_category(0)
            find("appSearch").setProperty("text", "")
            click("toggleQueueSelection")
            click("queuePick-ui-fixture-0")
            click("queuePick-ui-fixture-1")
            assert queue.markedCount == 2
            assert window.grabWindow().save(str(output / "uninstall-queue-selection.png"))
            click("addToUninstallQueue")
            assert backend.queuePage and queue.pendingCount == 2
            assert find("uninstallQueueTab").property("selected") and not find("installedAppsTab").property("selected")
            assert inspect_buttons(window)
            assert window.grabWindow().save(str(output / "uninstall-queue.png"))
            click("uninstallQueueRun")
            assert backend._pending[0] == "start-uninstall-queue"
            assert [app["id"] for app in backend._pending[1]["items"]] == ["ui-fixture-0", "ui-fixture-1"]
            click("confirmCancel")
            assert queue.pendingCount == 2 and not queue.running and not operations
            assert not find("queueBatchResiduals").isEnabled()
            assert queue._save([dict(row, state="待审阅残留", operationId="queue-history-" + row["app"]["id"])
                                for row in queue._rows])
            click("queueBatchResiduals")
            assert backend.batchResidualPage and find("uninstallQueueTab").property("selected")
            assert not operations, "Entering the review view must leave scan initiation to the user"
            click("batchResidualScan")
            action, payload = operations.pop()
            assert action == BATCH_RESIDUAL_ACTION and len(payload["targets"]) == 2
            shared_path = r"C:\Program Files\ClearSweep UI Fixture"
            fixture = dict(kind="文件夹", path=shared_path, risk="可审阅回收", bytes=12582912, size="12 MB",
                           canClean=True, selected=False)
            reports = [dict(target=target, data=dict(items=[dict(fixture, evidence=evidence)]), error="")
                       for target, evidence in zip(payload["targets"], ("卸载登记的安装目录", "原卸载器目录"))]
            backend._completed(BATCH_RESIDUAL_ACTION, dict(reports=reports, total=2, cancelled=False), "")
            QTest.qWait(240)
            assert find("batchResidualGroups").property("count") == 2
            assert find("batchApp-ui-fixture-0SelectionMarker").isVisible()
            assert not find("batchApp-ui-fixture-1SelectionMarker").isVisible()
            assert not find("batchResidualCheck-0").property("checked")
            click("batchResidualCheck-0")
            assert backend.batchResiduals.rows[0]["selected"]
            assert inspect_buttons(window)
            assert window.grabWindow().save(str(output / "batch-residual-apps.png"))
            click("batchResidualSharedTab")
            assert find("batchResidualGroups").property("count") == 1
            assert find("batchResidualRows").property("count") == 2
            assert find("batchResidualFocusTitle").property("text") == shared_path
            assert not find("batchResidualCheck-0").isVisible()
            assert inspect_buttons(window)
            assert window.grabWindow().save(str(output / "batch-residual-shared.png"))
            click("batchOwner-ui-fixture-1")
            assert backend.batchResiduals.activeId == "ui-fixture-1"
            assert find("batchApp-ui-fixture-1SelectionMarker").isVisible()
            assert not find("batchResidualCheck-0").property("checked")
            click("batchApp-ui-fixture-0")
            assert find("batchResidualCheck-0").property("checked")
            click("batchResidualOpenReview")
            assert backend.fromBatchReview and backend._cleanup_group == "queue-history-ui-fixture-0"
            assert operations.pop()[0] == "cleanup"
            backend._completed("cleanup", reports[0]["data"], "")
            QTest.qWait(240)
            assert backend.cleanCount == 1 and find("recycleResidualAction").isEnabled()
            click("returnToBatchResiduals")
            assert backend.batchResidualPage and find("batchResidualCheck-0").property("checked")
            click("batchResidualBack")
            assert backend.queuePage and not backend.batchResidualPage
            click("queueRemove-ui-fixture-1")
            assert queue.reviewableCount == 1 and not backend.batchResiduals.shared
            click("installedAppsTab")
            assert not backend.queuePage and find("installedAppsTab").property("selected")
        finally:
            if queue.available:
                queue._lock.unlock()
            backend._journal = original_journal
    # No read-only mock exercise was allowed to dispatch a native write.
    assert not operations,operations
    assert not warnings,warnings
    report=dict(categories=6,themes=len(THEMES),pages=6,navigationFocusTransitions=focus_transitions,keyboardFocus=True,topBarDragRegions=len(drag_requests),historySingleClicks=history_clicks,roundedThemeCorners=True,modalCancel=True,uninstallQueue=True,batchResidualReview=True,settingsPersist=True,sliderUpdates=True,colorPicker=True,offscreenGeometryRestored=True,monitorPlacement=displays,animationOffStopsTracking=True,nativeWrites=0,qmlWarnings=warnings,backdropAvailable=appearance.backdropAvailable)
    (output/'ui-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True));window.close()


if __name__=='__main__':main()
