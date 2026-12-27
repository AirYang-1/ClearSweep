# Qt Quick-only bundle. Keep native engine and exactly the QML modules this UI imports.
from pathlib import Path
import os
import sys
root = Path(SPECPATH)
sys.path.insert(0,str(root))
from startup_splash import ActivitySplash
a = Analysis(
    [str(root / "qt_app.py")], pathex=[str(root)],
    binaries=[(str(root / "ClearSweep.Engine.exe"), ".")],
    # Application QML is embedded once in resources_rc, with stable qrc URLs.
    datas=[(str(root / "ClearSweep.ico"), "."), (str(root / "build-info.json"), ".")],
    hiddenimports=[], hookspath=[], runtime_hooks=[],
    excludes=["PySide6.QtQuick", "PySide6.QtQuickControls2", "PySide6.QtOpenGL", "PySide6.QtWidgets", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets"],
    noarchive=False,
)
qt_libraries = {
    "Qt6Core.dll", "Qt6Gui.dll", "Qt6Network.dll",
    "Qt6Qml.dll", "Qt6QmlCore.dll", "Qt6QmlMeta.dll", "Qt6QmlModels.dll",
    "Qt6QmlWorkerScript.dll", "Qt6QmlNetwork.dll", "Qt6Quick.dll", "Qt6QuickLayouts.dll",
    "Qt6QuickTemplates2.dll", "Qt6QuickControls2.dll", "Qt6QuickControls2Impl.dll",
    "Qt6QuickControls2Basic.dll", "Qt6QuickControls2BasicStyleImpl.dll",
    "Qt6ShaderTools.dll", "Qt6OpenGL.dll", "Qt6Svg.dll", "Qt6Concurrent.dll", "Qt6QuickEffects.dll", "Qt6LabsFolderListModel.dll",
}
qml_roots = {
    "QtQuick", "QtQuick/Window", "QtQuick/Layouts", "QtQuick/Templates", "QtQuick/Effects",
    "QtQuick/Controls", "QtQuick/Controls/impl", "QtQuick/Controls/Basic",
    "QtQuick/Controls/Basic/impl", "QtQml", "QtQml/Models", "QtQml/WorkerScript", "Qt/labs/folderlistmodel",
}
def keep(entry):
    dest = entry[0].replace("\\", "/")
    if dest.endswith(".qmltypes"):  # design-time metadata only
        return False
    if dest.endswith(".qm"):
        return dest.endswith(("_zh_CN.qm","_zh_TW.qm","_en.qm","_ja.qm"))
    if "/qml/" in dest:
        relative = dest.split("/qml/", 1)[1]
        return str(Path(relative).parent).replace("\\", "/") in qml_roots
    name = Path(dest).name
    # Keep Windows Schannel/certificate backends; the Qt OpenSSL copy is optional.
    # Python's separate OpenSSL runtime (libcrypto-3.dll) remains bundled.
    if name.lower() in {'qopensslbackend.dll','libcrypto-3-x64.dll','libssl-3-x64.dll'}:
        return False
    if name.startswith("Qt6") and name.endswith(".dll"):
        return name in qt_libraries
    if name.lower().startswith(("icudt", "icuuc", "icuin")):
        return False
    return True
a.binaries = [x for x in a.binaries if keep(x)]
a.datas = [x for x in a.datas if keep(x)]
pyz = PYZ(a.pure)
# The Qt payload only runs at the user's normal level, including in release builds.
benchmark = os.environ.get("CLEARSWEEP_DEV_BENCHMARK") == "1"
portable = os.environ.get("CLEARSWEEP_LAYOUT") == "onedir"
options = dict(name="ClearSweep.StartupBench" if benchmark else "ClearSweep", debug=False,
               strip=False, upx=False, console=False, uac_admin=False,
               icon=str(root / "ClearSweep.ico"),version=str(root / "version_info.txt"))
if portable:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **options)
    collection = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False,
                         name="ClearSweep-Portable-Bench" if benchmark else "ClearSweep-Portable")
else:
    splash = ActivitySplash(str(root / "startup.png"), binaries=a.binaries, datas=a.datas,
                    center="active", always_on_top=False)
    exe = EXE(pyz, a.scripts, splash, splash.binaries, a.binaries, a.datas, [], **options)

