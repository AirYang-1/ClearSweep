"""Use stable Qt resource URLs so one-file temp paths do not defeat QML caching."""
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parent
document = ET.Element('RCC')
resource = ET.SubElement(document, 'qresource', prefix='/ClearSweep')
for path in [root/'Main.qml', root/'ClearSweep.png', *sorted((root/'ui').glob('*.qml'))]:
    ET.SubElement(resource, 'file').text = path.relative_to(root).as_posix()
qrc = root/'resources.qrc'
ET.ElementTree(document).write(qrc, encoding='utf-8', xml_declaration=True)
subprocess.run([str(Path(sys.executable).parent/'pyside6-rcc.exe'), str(qrc), '-o', str(root/'resources_rc.py')], check=True)
