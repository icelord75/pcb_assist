"""A light that runs along a thin line while the program is at work."""
import time

from PyQt6.QtCore import QRectF, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QSizePolicy, QWidget


class Pulse(QWidget):
    """A light that runs along a thin line as long as it is on. It keeps its height, so nothing jumps."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(5)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.on = False
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.update)

    def run(self, on):
        if on != self.on:
            self.on = on
            self.timer.start() if on else self.timer.stop()
            self.update()

    def paintEvent(self, event):
        if not self.on:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(0, 0, 0, 0))
        painter.setBrush(QColor('#28404e'))
        painter.drawRoundedRect(QRectF(self.rect()), 2, 2)
        size = self.width()/4
        left = time.monotonic() % 1.8/1.8*(self.width()+size)-size
        painter.setBrush(QColor('#67dcc8'))
        painter.drawRoundedRect(QRectF(left, 0, size, self.height()), 2, 2)
