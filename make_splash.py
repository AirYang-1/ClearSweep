"""Render the small bootloader startup card using the existing Qt visual assets."""
from pathlib import Path
import json
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QPen

app = QGuiApplication([])
image = QImage(440, 240, QImage.Format.Format_ARGB32)
image.fill(Qt.GlobalColor.transparent)
# The bootloader uses the image dimensions. Tcl paints the themed text and background.
if not image.save(str(Path(__file__).parent / 'startup.png')):
    raise RuntimeError('Could not generate startup card')
logo=QImage(60,60,QImage.Format.Format_ARGB32);logo.fill(Qt.GlobalColor.transparent)
paint=QPainter(logo);paint.setRenderHint(QPainter.RenderHint.Antialiasing)
pen=QPen(QColor('white'),7);pen.setCapStyle(Qt.PenCapStyle.RoundCap);paint.setPen(pen)
paint.drawArc(QRectF(10,10,40,40),45*16,270*16);paint.end()
(Path(__file__).parent/'startup_logo.json').write_text(json.dumps([logo.pixelColor(x,y).alpha() for y in range(60) for x in range(60)]),encoding='ascii')
