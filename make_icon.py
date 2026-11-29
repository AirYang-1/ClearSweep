from pathlib import Path
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QFont, QLinearGradient, QPen
from PySide6.QtCore import Qt, QRectF
app = QGuiApplication([])
image = QImage(128, 128, QImage.Format.Format_ARGB32)
image.fill(Qt.GlobalColor.transparent)
p = QPainter(image)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setBrush(QColor("#17151D"))
p.setPen(Qt.PenStyle.NoPen)
p.drawRoundedRect(QRectF(4, 4, 120, 120), 32, 32)
gradient=QLinearGradient(30,25,100,105)
gradient.setColorAt(0,QColor('#EEE8F5'));gradient.setColorAt(.4,QColor('#B66BFF'));gradient.setColorAt(1,QColor('#A89AB8'))
p.setBrush(Qt.BrushStyle.NoBrush)
pen=QPen(gradient,15);pen.setCapStyle(Qt.PenCapStyle.RoundCap);p.setPen(pen)
p.drawArc(QRectF(29,29,70,70),45*16,270*16)
p.end()
root=Path(__file__).parent
if not image.save(str(root / "ClearSweep.ico"), "ICO"):
    raise RuntimeError("Could not generate EXE icon")
if not image.save(str(root / "ClearSweep.png"), "PNG"):
    raise RuntimeError("Could not generate window icon")

