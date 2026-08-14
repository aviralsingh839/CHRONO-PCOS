"""Animated digital twin flow diagram."""
from __future__ import annotations

import math

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class DigitalTwinWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.phase = 0.0
        self.risk = 0.0
        self.metabolic = 0.0
        self.endocrine = 0.0
        self.stress = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._animate)
        self.timer.start(40)
        self.setMinimumHeight(170)

    def set_state(self, risk: float, metabolic: float, endocrine: float, stress: float):
        self.risk = risk
        self.metabolic = metabolic
        self.endocrine = endocrine
        self.stress = stress
        self.update()

    def _animate(self):
        self.phase = (self.phase + 0.04) % (2 * math.pi)
        self.update()

    def _color(self, v):
        if v < 35:
            return QColor("#25d366")
        if v < 65:
            return QColor("#ffd166")
        return QColor("#ff4d4d")

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        nodes = [
            ("Physiological\nstate", 0.16 * w, 0.50 * h, self.stress),
            ("Metabolic\nstate", 0.40 * w, 0.50 * h, self.metabolic),
            ("Endocrine\nstate", 0.64 * w, 0.50 * h, self.endocrine),
            ("Estimated\nPCOD Risk", 0.88 * w, 0.50 * h, self.risk),
        ]
        p.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        for i, (label, x, y, val) in enumerate(nodes):
            color = self._color(val)
            p.setPen(QPen(color, 3))
            p.setBrush(color.darker(250))
            p.drawRoundedRect(int(x - 55), int(y - 35), 110, 70, 12, 12)
            p.setPen(QColor("#e8eef6"))
            p.drawText(int(x - 50), int(y - 28), 100, 40, Qt.AlignmentFlag.AlignCenter, label)
            p.setFont(QFont("Arial", 11, QFont.Weight.Bold))
            p.drawText(int(x - 50), int(y + 10), 100, 20, Qt.AlignmentFlag.AlignCenter, f"{val:.0f}%")
            p.setFont(QFont("Arial", 10, QFont.Weight.Bold))
            if i < len(nodes) - 1:
                x2 = nodes[i + 1][1]
                amp = 3 + 2 * math.sin(self.phase + i)
                p.setPen(QPen(QColor("#55c7ff"), 2 + amp / 3))
                p.drawLine(int(x + 57), int(y), int(x2 - 57), int(y))
                p.drawLine(int(x2 - 68), int(y - 6), int(x2 - 57), int(y))
                p.drawLine(int(x2 - 68), int(y + 6), int(x2 - 57), int(y))
