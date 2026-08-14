"""24-hour circadian clock widget."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class CircadianClockWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.stability = 50.0
        self.sleep_prob = 0.0
        self.setMinimumSize(180, 180)

    def set_values(self, stability: float, sleep_prob: float):
        self.stability = stability
        self.sleep_prob = sleep_prob
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height()) - 30
        cx, cy = self.width() / 2, self.height() / 2
        r = size / 2
        p.setPen(QPen(QColor("#313844"), 10))
        p.drawEllipse(int(cx - r), int(cy - r), int(2 * r), int(2 * r))
        color = QColor("#25d366") if self.stability >= 70 else QColor("#ffd166") if self.stability >= 45 else QColor("#ff4d4d")
        p.setPen(QPen(color, 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(int(cx - r), int(cy - r), int(2 * r), int(2 * r), 90 * 16, int(-360 * 16 * self.stability / 100))
        p.setPen(QColor("#aeb7c4"))
        p.setFont(QFont("Arial", 8))
        for hour in [0, 6, 12, 18]:
            ang = math.radians(90 - hour / 24 * 360)
            x = cx + (r - 18) * math.cos(ang)
            y = cy - (r - 18) * math.sin(ang)
            p.drawText(int(x - 10), int(y - 8), 20, 16, Qt.AlignmentFlag.AlignCenter, str(hour))
        p.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        p.setPen(QColor("#e8eef6"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"CSI\n{self.stability:.0f}%")
