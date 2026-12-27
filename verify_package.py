"""Check the as-invoker host, independent UI payload and bundled source without launching them."""
from pathlib import Path
import hashlib
import json
import marshal
import struct
import sys
import xml.etree.ElementTree as ET

import pefile
from PyInstaller.archive.readers import CArchiveReader
from app_meta import BUILD_FILE, DEV_MARKER, VERSION, read_build_info


def manifest_level(pe):
    manifests = []
    for resource in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if resource.id == 24:
            for name in resource.directory.entries:
                for language in name.directory.entries:
                    entry = language.data.struct
                    manifests.append(pe.get_data(entry.OffsetToData, entry.Size))
    levels = [(node.attrib.get('level'),node.attrib.get("uiAccess","false")) for raw in manifests
              for node in ET.fromstring(raw).iter()
              if node.tag.endswith('requestedExecutionLevel')]
    assert levels == [('asInvoker','false')], levels
    return levels[0][0]


def host_stamp(root):
    from tools.prepare_publication import PUBLIC_FILES
    inputs=[name for name in PUBLIC_FILES if name.endswith(".cs") and "/" not in name]
    inputs.extend(["DesktopHost.manifest","BuildQt.ps1"])
    records=[name+"="+hashlib.sha256((root/name).read_bytes()).hexdigest().upper()
             for name in sorted(inputs,key=str.casefold)]
    return ("ClearSweepHost-v1|"+"|".join(records)).encode("ascii")


def inner_payload(pe, *, expected_stamp=None):
    clr = pe.OPTIONAL_HEADER.DATA_DIRECTORY[14]
    assert clr.Size >= 32, "Missing .NET desktop host"
    offset,size = struct.unpack_from("<II",pe.get_data(clr.VirtualAddress,32),24)
    assert 0 < size <= 256 * 1024**2, "Unexpected desktop resource size"
    content = pe.get_data(offset,size)
    length = struct.unpack_from("<I",content)[0]
    assert 0 < length <= size-4 and content[4:6]==b'MZ'
    if expected_stamp is not None:
        from inventory_cli import USAGE
        tail=content[4+length:]
        for value in (expected_stamp,USAGE.encode("ascii")):
            resource=struct.pack("<I",len(value))+value
            index=tail.find(resource)
            assert 0<=index<8 and not any(tail[:index]), "Stale desktop host inputs or CLI help"
            tail=tail[index+len(resource):]
        assert len(tail)<8 and not any(tail), "Unexpected desktop host resource"
    return content[4:length+4]


def main():
    root = Path(__file__).resolve().parent
    portable = '--portable' in sys.argv
    folder = root / 'qt-dist' / 'ClearSweep-Portable'
    exe = folder / 'ClearSweep.exe' if portable else root / 'ClearSweep.exe'
    external = folder / '_internal'
    pe = pefile.PE(str(exe))
    level = manifest_level(pe)
    ui_level = level
    if not portable:
        desktop = inner_payload(pe,expected_stamp=host_stamp(root))
        intermediate = root/'.qt-build'/'ui'/'ClearSweep.exe'
        if intermediate.exists():
            assert desktop==intermediate.read_bytes(), 'Different desktop payload'
        with pefile.PE(data=desktop) as ui:
            ui_level=manifest_level(ui)
        del desktop
    archive = CArchiveReader(str(exe))
    names = list(archive.toc)
    if portable:
        names += [path.relative_to(external).as_posix() for path in external.rglob('*') if path.is_file()]
    normalized={name.replace('\\','/'):name for name in names}
    def payload(name):
        return (external/name).read_bytes() if portable else archive.extract(normalized[name])
    info = read_build_info(root / BUILD_FILE)
    if '--release' in sys.argv:
        assert not portable and info['channel']=='release' and not info['dirty'], 'Not a clean release build'
    for name in ('ClearSweep.Engine.exe', 'ClearSweep.ico', BUILD_FILE):
        assert payload(name) == (root / name).read_bytes(), f'Stale payload: {name}'
    assert 'Main.qml' not in normalized and not any(key.startswith('ui/') and key.endswith('.qml')
            for key in normalized), 'Application QML must ship only in the compiled Qt resource'
    assert not any(key.endswith('.qmltypes') for key in normalized), 'Qt design-time metadata was packaged'
    translations=[key for key in normalized if key.endswith('.qm')]
    supported=('_zh_CN.qm','_zh_TW.qm','_en.qm','_ja.qm')
    assert all(key.endswith(supported) for key in translations), 'Unexpected translation language'
    assert all(any(key.endswith('/qtbase'+suffix) for key in translations)
               for suffix in supported), 'Missing supported Qt translations'
    embedded=archive.open_embedded_archive('PYZ.pyz')
    assert all(name in embedded.toc for name in ('appearance','app_meta','ui_strings')),'Missing settings/version/translation module'
    for module in ('config_history','explorer_integration','system_protection','model_families','search_index','windows_storage','privacy_review','scan_reminders',
                   'component_review','system_review','update_review','system_options','system_cards',
                   'app_permissions',
                   'pinned_paths','portable_profile',
                   'source_catalog','source_review',
                   'package_source','package_review',
                   'entry_targets','startup_entries','entry_review',
                   'desktop_entries','user_registry','path_check',
                   'diagnostic_tools','path_review',
                   'network_review',
                   'hosts_review',
                   'privacy_policy',
                   'repair_guides',
                   'driver_packages','driver_backups','driver_review',
                   'activity_engine','folder_activity',
                   'model_service',
                   'appearance','ui_strings','app_meta','resources_rc','startup_feedback','bridge_client','desktop_account','file_dialogs','updates','space_analysis','operations','inventory_timeline','configuration','uninstall_queue','batch_residual','store_apps','lock_review',
                   'inventory_listing','inventory_cli','diagnostic_report','shell_catalog','windows_tools','rescue_inputs',
                   'vendor_guides','scan_explanation','cache_rules','backup_catalog','tracking_engine','install_tracking',
                   'tracking_logs','tracking_browser','install_observation','tracking_recovery','usage_observation'):
        packed=embedded.extract(module)
        assert packed==compile((root/(module+'.py')).read_bytes(),packed.co_filename,'exec',dont_inherit=True),f'Stale Python module: {module}'
    import resources_rc
    from PySide6.QtCore import QFile, QIODevice
    for path in [root/'Main.qml',root/'ClearSweep.png',*sorted((root/'ui').glob('*.qml'))]:
        resource=QFile(':/ClearSweep/'+path.relative_to(root).as_posix())
        assert resource.open(QIODevice.ReadOnly),f'Missing QML resource: {path.name}'
        assert bytes(resource.readAll())==path.read_bytes(),f'Stale QML resource: {path.name}'
    packed_main=marshal.loads(archive.extract('qt_app'))
    assert packed_main==compile((root/'qt_app.py').read_bytes(),packed_main.co_filename,'exec',dont_inherit=True),'Stale main controller'
    filevers=pe.VS_FIXEDFILEINFO[0]
    actual=(filevers.FileVersionMS>>16,filevers.FileVersionMS&65535,filevers.FileVersionLS>>16,filevers.FileVersionLS&65535)
    assert actual==tuple(map(int,VERSION.split('.')))+(0,),('PE version mismatch',actual)
    is_dev = info['channel']=='development'
    assert (filevers.FileFlags & filevers.FileFlagsMask & 0x0a)==(0x0a if is_dev else 0), 'PE channel mismatch'
    strings=next(table.entries for group in pe.FileInfo for block in group
                 if block.Key==b'StringFileInfo' for table in block.StringTable)
    assert strings.get(b'PrivateBuild')==(DEV_MARKER.encode() if is_dev else None), 'PE private build marker mismatch'
    assert strings[b'ProductVersion'].decode()==VERSION
    assert strings[b'Comments'].decode()==info['channel']+' '+info['revision'][:10]+('+' if info['dirty'] else '')
    required=['python314.dll', 'Qt6Core.dll', 'Qt6Quick.dll', 'qwindows.dll', 'Qt6QuickEffects.dll', 'effectsplugin.dll', 'qschannelbackend.dll','libcrypto-3.dll','libssl-3.dll','Qt6LabsFolderListModel.dll','qmlfolderlistmodelplugin.dll']
    required += ['imageformats/qjpeg.dll', 'imageformats/qwebp.dll', 'opengl32sw.dll']
    if not portable:required += ['tcl86t.dll', 'tk86t.dll']
    for suffix in required:
        assert any(name.replace('\\', '/').endswith(suffix) for name in names), suffix
    assert 'pyi_splash' in embedded.toc, 'Missing startup handoff module'
    if not portable:
        assert any(entry[-1] == 'l' for entry in archive.toc.values()), 'Missing bootloader splash resource'
        splash=archive.extract(next(name for name,entry in archive.toc.items() if entry[-1]=='l'))
        assert (root/'startup_activity.tcl').read_text(encoding='utf-8').encode('utf-8') in splash,'Stale or missing animated splash script'
        from startup_splash import theme_script
        assert theme_script(info['channel']).encode('utf-8') in splash,'Stale startup channel, theme catalog or logo'
        assert (root/'startup.png').read_bytes() in splash,'Stale splash background'
    assert not any(name.endswith(('QtQuick.pyd','QtQuickControls2.pyd','QtOpenGL.pyd')) for name in names),'Unused Python Quick bindings remain bundled'
    assert not any(name.replace('\\','/').rsplit('/',1)[-1].lower() in {'qopensslbackend.dll','libcrypto-3-x64.dll','libssl-3-x64.dll'} for name in names),'Duplicate optional Qt TLS backend remains'
    assert not any(name.endswith(('QtWidgets.pyd','Qt6Widgets.dll')) for name in names),'Unused Qt Widgets runtime is bundled'
    report = dict(sizeBytes=exe.stat().st_size, sha256=hashlib.sha256(exe.read_bytes()).hexdigest(),
                  adminManifest=level, uiManifest=ui_level, hostInputsMatch=not portable,
                  bundledEntries=len(names), payloadMatchesSource=True,
                  layout='portable' if portable else 'singlefile', **info)
    (root / ('portable-package-verification.json' if portable else 'package-verification.json')).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
