"""Render the small bootloader startup card using the existing Qt visual assets."""
from pathlib import Path
import json
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QFont, QLinearGradient, QPen
from app_meta import VERSION

app = QGuiApplication([])
image = QImage(440, 240, QImage.Format.Format_ARGB32)
image.fill(Qt.GlobalColor.transparent)
p = QPainter(image)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
font = QFont('Microsoft YaHei UI'); font.setPixelSize(27); font.setWeight(QFont.Weight.DemiBold)
p.setFont(font); p.setPen(QColor('#F3EDF8')); p.drawText(104, 64, 'ClearSweep')
font.setPixelSize(12); font.setWeight(QFont.Weight.Normal); p.setFont(font)
p.setPen(QColor('#AEA3BC')); p.drawText(105, 87, f'桌面软件管理  ·  v{VERSION}')
font.setPixelSize(12); p.setFont(font); p.setPen(QColor('#AEA3BC'))
p.drawText(33, 173, '即将打开主界面，软件清单随后加载')
p.end()
if not image.save(str(Path(__file__).parent / 'startup.png')):
    raise RuntimeError('Could not generate startup card')
logo=QImage(60,60,QImage.Format.Format_ARGB32);logo.fill(Qt.GlobalColor.transparent)
paint=QPainter(logo);paint.setRenderHint(QPainter.RenderHint.Antialiasing)
pen=QPen(QColor('white'),7);pen.setCapStyle(Qt.PenCapStyle.RoundCap);paint.setPen(pen)
paint.drawArc(QRectF(10,10,40,40),45*16,270*16);paint.end()
(Path(__file__).parent/'startup_logo.json').write_text(json.dumps([logo.pixelColor(x,y).alpha() for y in range(60) for x in range(60)]),encoding='ascii')
