"""Radar chart for risk domains."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget


class RadarChartWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.scores = {}
        self.setMinimumHeight(220)

    def set_scores(self, scores: dict[str, float]):
        self.scores = scores or {}
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        labels = list(self.scores.keys()) or ["metabolic", "endocrine", "sleep", "circadian", "stress", "glucose"]
        vals = [self.scores.get(k, 0.0) for k in labels]
        n = len(labels)
        cx, cy = self.width() / 2, self.height() / 2 + 8
        r = min(self.width(), self.height()) * 0.34
        p.setPen(QPen(QColor("#313844"), 1))
        for frac in [0.25, 0.5, 0.75, 1.0]:
            poly = QPolygonF()
            for i in range(n):
                ang = -math.pi / 2 + 2 * math.pi * i / n
                poly.append(QPointF(cx + r * frac * math.cos(ang), cy + r * frac * math.sin(ang)))
            p.drawPolygon(poly)
        p.setPen(QPen(QColor("#56657a"), 1))
        for i, label in enumerate(labels):
            ang = -math.pi / 2 + 2 * math.pi * i / n
            p.drawLine(QPointF(cx, cy), QPointF(cx + r * math.cos(ang), cy + r * math.sin(ang)))
            p.setFont(QFont("Arial", 7))
            p.setPen(QColor("#aeb7c4"))
            p.drawText(int(cx + (r + 16) * math.cos(ang) - 35), int(cy + (r + 16) * math.sin(ang) - 10), 70, 22, Qt.AlignmentFlag.AlignCenter, label.replace("_", "\n"))
            p.setPen(QPen(QColor("#56657a"), 1))
        poly = QPolygonF()
        for i, v in enumerate(vals):
            ang = -math.pi / 2 + 2 * math.pi * i / n
            rr = r * max(0.0, min(100.0, v)) / 100.0
            poly.append(QPointF(cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
        p.setBrush(QColor(69, 170, 242, 70))
        p.setPen(QPen(QColor("#45aaf2"), 2))
        p.drawPolygon(poly)
        p.setPen(QColor("#e8eef6"))
        p.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        p.drawText(0, 5, self.width(), 20, Qt.AlignmentFlag.AlignCenter, "Risk Domain Radar")
