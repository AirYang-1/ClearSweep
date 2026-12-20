"""Geometric regression checks for the actual QML, without user-data mutations."""
from __future__ import annotations
import json
import os
from pathlib import Path
import sys
import ctypes
from unittest.mock import patch

from PySide6.QtCore import QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from qt_app import Backend
from appearance import Appearance
from operations import OperationJournal


def visual_items(root):
    yield root
    for child in root.childItems():
        yield from visual_items(child)


def inspect_buttons(window):
    results = []
    for group in visual_items(window.contentItem()):
        if group.objectName() != "actionLabelGroup":
            continue
        if not group.isVisible():
            continue
        button = group.parentItem().parentItem()
        center = group.mapToItem(button, QPointF(group.width()/2, group.height()/2))
        dx, dy = center.x()-button.width()/2, center.y()-button.height()/2
        assert (button.property('alignLeft') or abs(dx) <= .75) and abs(dy) <= .75, (button.property("text"), dx, dy)
        assert group.width() <= button.width()+.75, (button.property("text"), "label overflow")
        origin = button.mapToScene(QPointF(0, 0))
        if origin.y()>=window.height() or origin.y()+button.height()<=0:
            continue
        assert origin.y() >= -.75 and origin.y()+button.height() <= window.height()+.75, (button.property("text"), "button clipped vertically", origin.y(), button.height(), window.height())
        results.append(dict(text=button.property("text"), dx=round(dx, 3), dy=round(dy, 3)))
    return results


def main():
    app = QApplication(sys.argv)
    font=QFont("Microsoft YaHei UI"); font.setPixelSize(13); app.setFont(font)
    QQuickStyle.setStyle("Basic")
    backend=Backend()
    appearance=Appearance(Path(sys.argv[1])/'layout-preferences.json')
    appearance._values['animationsEnabled']=False
    fixture=dict(id="fixture",name="包含非常长名称的软件 / Long Application Name 2026 企业桌面管理版",
                 publisher="Long Publisher / 软件发布者",version="2026.11.08.12345-extended-build",
                 size="1.23 GB",sizeMB=1259,date="2026-11-08",location=r"C:\Program Files\Example\VeryLongFolder\Application",
                 command=r'"C:\Program Files\Example\uninstall.exe" /remove',category="apps",
                 readOnly=False,view="Registry32",iconUrl="",key="Fixture",hive="CurrentUser",registryRevision="42")
    component=dict(fixture,id='component',name='Creative USB Native ASIO',category='components')
    backend._all=[fixture,component];backend._filter()
    backend._startup_loaded=True
    backend._startup=[dict(name="Fixture Startup",command="Not executed",manage=True,disabled=False,scope="当前用户",state="已注册")]
    folder = dict(kind="文件夹",path=fixture["location"],evidence="只用于布局检查",canClean=True,selected=True,size="1.2 MB",bytes=1234567)
    backend._residuals=[folder,
        dict(folder,kind="文件",path=folder["path"]+r"\cache.db",parent=folder["path"],canClean=False,selected=False,size="16 KB"),
        dict(folder,kind="快捷方式",path=folder["path"]+r"\Example.lnk",parent=folder["path"],canClean=False,selected=False,size="1 KB"),
        dict(folder,kind="注册表",path=r"HKEY_CURRENT_USER\Software\Example [Registry32]",selected=False,size="—")]
    backend._residuals_scanned=True
    backend._target=fixture
    rescue_path = r"C:\Program Files\Example\VeryLongFolder\Application\example.exe"
    backend._completed("rescue", dict(input=rescue_path, target=rescue_path, kind="EXE",
                        signature="签名通过本地信任校验", complete=True, items=[
                            dict(app=dict(fixture,source=r"HKEY_CURRENT_USER\Fixture"),
                                 evidence=["路径位于登记的安装目录内"], canUninstall=True, canReview=True),
                            dict(app=dict(component,readOnly=True), evidence=["路径与登记的图标文件一致"],
                                 canUninstall=False, canReview=False)]), "")
    backend._journal = OperationJournal(Path(sys.argv[1]) / "history-fixtures")
    sample = backend._journal.start("recycle", {"paths": [fixture["location"]], "backupFiles": True}, fixture, "")
    backend._journal.complete(sample, {"message": "回收完成", "items": [
        {"path": fixture["location"], "recycledPath": "fixture-receipt"}],
        "backups": [{"path": fixture["location"], "backupId": "a" * 32}]}, "")
    engine=QQmlApplicationEngine();engine.rootContext().setContextProperty("backend",backend);engine.rootContext().setContextProperty('appearance',appearance)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parent/"Main.qml")))
    assert engine.rootObjects(), "QML failed to load"
    window=engine.rootObjects()[0]
    appearance.apply_backdrop(window)
    for signal in (window.widthChanged,window.heightChanged,window.visibilityChanged,window.screenChanged):
        signal.connect(lambda *_:appearance.apply_window_mask(window))
    output=Path(sys.argv[1]);output.mkdir(parents=True,exist_ok=True)
    results=[]
    for width,height in [(1380,860),(1120,700)]:
        window.setWidth(width);window.setHeight(height)
        for page in range(8):
            backend.navigate(page)
            if page==2:backend.selectStartup(0)
            for _ in range(4):app.processEvents()
            assert window.grabWindow().save(str(output/f'layout-{width}-page-{page}.png'))
            buttons=inspect_buttons(window)
            assert buttons, "No visible action buttons"
            items = {item.objectName(): item for item in visual_items(window.contentItem())
                     if item.objectName() and item.isVisible()}
            markers = [item for name, item in items.items() if name.endswith("Marker")
                       and name.removesuffix("Marker")+"Face" in items]
            for marker in markers:
                face = items[marker.objectName().removesuffix("Marker")+"Face"]
                right = marker.mapToScene(QPointF(marker.width(),marker.height()/2))
                edge = face.mapToScene(QPointF(0,face.height()/2))
                assert 2 <= edge.x()-right.x() <= 9 and abs(edge.y()-right.y()) < .75, marker.objectName()
            assert markers, "Selected workspace must have a visible external marker"
            if page == 1:
                evidence = next(item for item in visual_items(window.contentItem()) if item.objectName()=="residualEvidencePage")
                listing = evidence.findChild(QObject,"residueList")
                for kind in ("文件", "快捷方式", "注册表"):
                    group = next(item for item in visual_items(evidence) if item.objectName()=="residualGroup"+kind)
                    point = group.mapToScene(QPointF(group.width()/2,group.height()/2)).toPoint()
                    QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point)
                    app.processEvents()
                    assert evidence.property("group")==kind and listing.property("count")==1
                    assert [item.objectName() for item in visual_items(evidence)
                            if item.objectName().startswith("residualGroup") and item.property("selected")] == ["residualGroup"+kind]
                    assert backend.cleanCount==1, "Switching groups changed the pending folder selection"
                assert evidence.findChild(QObject,"hideCleanupListingAction").isVisible()
                assert evidence.findChild(QObject,"removeCleanupRegistryAction").isVisible()
                evidence.setProperty("group", "")
                app.processEvents()
            if page == 5:
                history = next(item for item in visual_items(window.contentItem())
                               if item.objectName() == "operationHistoryPage")
                search = history.findChild(QObject, "historySearch")
                export = history.findChild(QObject, "historyExportAction")
                assert export.property("enabled"), "Selected history record cannot be exported"
                search.setProperty("text", "no matching record")
                app.processEvents()
                assert not export.property("enabled"), "History export still targets a hidden record"
                search.setProperty("text", "")
                app.processEvents()
                assert export.property("enabled"), "Clearing the filter did not restore export"
                history.setProperty("recovery", True)
                for _ in range(4): app.processEvents()
                assert history.property("recovery") and backend.selectedHistory["state"] == "完成"
                for _ in range(120):
                    if backend.recoveryStatuses.get("states") == ["unknown", "missing"]:
                        break
                    QTest.qWait(20)
                states = [item.property("text") for item in visual_items(history)
                          if item.objectName().startswith("recoveryStateLabel") and item.isVisible()]
                assert states == ["无法核验", "备份已不存在"], states
                assert window.grabWindow().save(str(output / f"layout-{width}-recovery.png"))
                buttons += inspect_buttons(window)
                restore = next(item for item in visual_items(history) if item.objectName() == "restoreFileBackupAction")
                assert restore.isVisible()
                point = restore.mapToScene(QPointF(restore.width()/2, restore.height()/2)).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
                app.processEvents()
                dialog = window.findChild(QObject, "confirmationDialog")
                assert dialog.property("visible") and backend._pending[0] == "restore-files"
                assert fixture["location"] in dialog.property("message")
                QTest.keyClick(window, Qt.Key_Escape)
                app.processEvents()
                assert not backend._pending
            if page == 6:
                rescue = next(item for item in visual_items(window.contentItem()) if item.objectName()=="rescuePage")
                rows = [item for item in visual_items(rescue) if item.objectName()=="rescueMatchRow"]
                assert len(rows)==2 and rescue.findChild(QObject,"rescueSignature").isVisible()
                target = rows[0]
                point = target.mapToScene(QPointF(target.width()/2,target.height()/2)).toPoint()
                QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point)
                app.processEvents()
                assert backend.rescueSelected["app"]["id"]==fixture["id"]
                uninstall = rescue.findChild(QObject,"rescueUninstallAction")
                point = uninstall.mapToScene(QPointF(uninstall.width()/2,uninstall.height()/2)).toPoint()
                QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point)
                app.processEvents()
                assert backend._pending[0]=="uninstall" and backend._pending[1]["fromRescue"]
                QTest.keyClick(window,Qt.Key_Escape)
                app.processEvents()
                assert not backend._pending
                backend.selectRescueMatch(component["id"])
                app.processEvents()
                assert not uninstall.isEnabled() and not rescue.findChild(QObject,"rescueReviewAction").isEnabled()
                backend.selectRescueMatch(fixture["id"])
                app.processEvents()
                field = rescue.findChild(QObject,"rescuePathField")
                field.setProperty("text",r"C:\Fixture\different.exe")
                app.processEvents()
                assert not uninstall.isVisible(), "An edited path must hide the previous result"
                field.setProperty("text",rescue_path)
                app.processEvents()
                buttons += inspect_buttons(window)
            if page==0:
                items=list(visual_items(window.contentItem()))
                category=next(i for i in items if i.objectName()=='appCategory')
                assert category.property("count")==len(backend.categoryItems) and category.isVisible()
                search=next(i for i in items if i.objectName()=='appSearch')
                origin=category.mapToScene(QPointF(0,0))
                assert search.mapToScene(QPointF(search.width(),0)).x() < origin.x()
                assert origin.x()+category.width()<=window.width()+.75
                name=next(i for i in items if i.objectName()=='appNameCell')
                size=next(i for i in items if i.objectName()=='appSizeCell')
                if size.isVisible():
                    assert name.mapToScene(QPointF(name.width(),0)).x()<=size.mapToScene(QPointF(0,0)).x(), 'Long application name overlaps size column'
                identity=next(i for i in items if i.objectName()=='detailIdentityName')
                metadata=next(i for i in items if i.objectName()=='detailMetadataScroll')
                assert metadata.height() >= 75, ('Detail metadata viewport too small', metadata.height())
                folder=next(i for i in items if i.objectName()=='folderAction')
                assert identity.mapToScene(QPointF(0,identity.height())).y() < folder.mapToScene(QPointF(0,0)).y(), 'Detail title overlaps actions'
            file=output/f"layout-{width}-page-{page}.png"
            assert window.grabWindow().save(str(file))
            frame=window.grabWindow()
            step=max(1,round(5*frame.width()/window.width()))
            assert all(frame.pixelColor(x,y).alpha()==0 for x,y in [(step,step),(frame.width()-step-1,step),(step,frame.height()-step-1),(frame.width()-step-1,frame.height()-step-1)]),'Content leaked outside rounded window corners'
            results.append(dict(width=width,height=height,page=page,buttons=buttons))
            if page==0:
                backend.setCategory(5)
                for _ in range(4):app.processEvents()
                assert window.grabWindow().save(str(output/f'layout-{width}-components.png'))
                assert backend.selected['id']=='component' and backend.categoryCount==1
                results.append(dict(width=width,height=height,page=0,category=5,buttons=inspect_buttons(window)))
                backend.setCategory(0)
    # Recovery location uses the backend selection and scrolls to the same row.
    startup_folder = Path(r"C:\Fixture\DisabledStartupV2")
    first, wanted = (str(startup_folder / (digit * 32 + ".xml")) for digit in ("1", "2"))
    same_name = dict(name="Same name", command="Fixture command", manage=True, disabled=True,
                     scope="当前用户", state="已禁用 / 可恢复")
    startups = [dict(same_name, name=f"Fixture {i:02}", record=str(i)) for i in range(24)]
    startups += [dict(same_name, record=record) for record in (first, wanted)]
    registry = backend._journal.start("remove-registry", {}, fixture, "")
    backend._journal.complete(registry, dict(message="测试备份", path=r"HKEY_CURRENT_USER\Fixture",
                              backup=r"C:\Fixture\test.reg", view="Registry32", account="fixture", digest="a"*64), "")
    startup = backend._journal.start("disable", {}, same_name, "")
    backend._journal.complete(startup, dict(message="测试禁用", record=wanted), "")
    backend.navigate(5);backend.selectHistory(registry["id"])
    QTest.qWait(80)
    view = next(item for item in visual_items(window.contentItem()) if item.objectName()=="registryBackupView0")
    assert view.isVisible() and view.property("text") == "原登记视图 · 32 位"
    backend.selectHistory(startup["id"])
    QTest.qWait(80)
    locate = next(item for item in visual_items(window.contentItem()) if item.objectName()=="locateStartupBackupAction")
    point = locate.mapToScene(QPointF(locate.width()/2, locate.height()/2)).toPoint()
    with patch.object(backend, "_submit", side_effect=lambda action: backend._completed(action, {"items": startups}, "")):
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(80)
    listing = next(item for item in visual_items(window.contentItem()) if item.objectName()=="startupList")
    assert backend.page==2 and backend.startupSelected["record"]==wanted
    assert backend.startupBackups and listing.property("currentIndex") == 25
    assert listing.property("contentY") > 0

    # Exercise confirmation UI, then reject it. No native action is dispatched.
    backend.navigate(0)
    backend._confirm("uninstall","长路径确认框","用于检查的长路径\n"+(fixture["location"]+"\n")*15,app=fixture)
    for _ in range(4):app.processEvents()
    results.append(dict(dialog=inspect_buttons(window)))
    assert window.grabWindow().save(str(output/"confirmation.png"))
    assert window.grabWindow().pixelColor(5,5).alpha()==0,'Modal overlay leaked outside rounded corners'
    # Check actual maximize/restore glyph state.
    window.showMaximized()
    for _ in range(4):app.processEvents()
    glyph=next(item for item in visual_items(window.contentItem()) if item.objectName()=="maximizeGlyph")
    assert glyph.property("text")=="\uE923", "Maximized window still shows maximize glyph"
    assert window.grabWindow().pixelColor(5,5).alpha()>100,'Maximized window should use square corners'
    window.showNormal()
    for _ in range(4):app.processEvents()
    assert glyph.property("text")=="\uE922", "Restored window glyph incorrect"
    assert window.grabWindow().pixelColor(5,5).alpha()==0,'Rounded corner mask was not restored'
    assert window.mask().isEmpty(),'A hard native region would clip antialiased corner pixels'
    gdi=ctypes.windll.gdi32;user=ctypes.windll.user32
    gdi.CreateRectRgn.argtypes=[ctypes.c_int]*4;gdi.CreateRectRgn.restype=ctypes.c_void_p
    user.GetWindowRgn.argtypes=[ctypes.c_void_p,ctypes.c_void_p]
    gdi.PtInRegion.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_int]
    gdi.DeleteObject.argtypes=[ctypes.c_void_p]
    region=gdi.CreateRectRgn(0,0,0,0)
    try:
        assert user.GetWindowRgn(int(window.winId()),region)==0,'Windows still has an aliased clipping region'
    finally:gdi.DeleteObject(region)
    (output/"layout-results.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"layouts":sum('page' in r for r in results),"centeredButtonChecks":sum(len(r.get("buttons",[])) for r in results),"maxRestore":"PASS","scale":os.environ.get("QT_SCALE_FACTOR","1")},ensure_ascii=False))
    window.close()
    return 0


if __name__=="__main__":
    raise SystemExit(main())

