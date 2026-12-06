"""Build the Windows PE version resource from the displayed application version."""
from pathlib import Path
from app_meta import VERSION

parts=tuple(map(int,VERSION.split('.')))+(0,)
resource=f'''VSVersionInfo(
  ffi=FixedFileInfo(filevers={parts!r},prodvers={parts!r},mask=0x3f,flags=0x0,OS=0x40004,fileType=0x1,subtype=0x0,date=(0,0)),
  kids=[StringFileInfo([StringTable('080404B0',[
    StringStruct('CompanyName','ClearSweep'),
    StringStruct('FileDescription','ClearSweep 软件管理'),
    StringStruct('FileVersion','{VERSION}.0'),
    StringStruct('InternalName','ClearSweep'),
    StringStruct('OriginalFilename','ClearSweep.exe'),
    StringStruct('ProductName','ClearSweep'),
    StringStruct('ProductVersion','{VERSION}')
  ])]),VarFileInfo([VarStruct('Translation',[0x0804,1200])])]
)
'''
(Path(__file__).parent/'version_info.txt').write_text(resource,encoding='utf-8')
