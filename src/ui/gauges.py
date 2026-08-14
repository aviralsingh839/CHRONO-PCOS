"""Gauge widgets."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class GaugeWidget(QWidget):
    def __init__(self, title: str = "Risk", parent=None):
        super().__init__(parent)
        self.title = title
        self.value = 0.0
        self.ci = (0.0, 0.0)
        self.setMinimumSize(180, 160)

    def set_value(self, value: float, ci_low: float | None = None, ci_high: float | None = None):
        self.value = max(0.0, min(100.0, float(value)))
        if ci_low is not None and ci_high is not None:
            self.ci = (float(ci_low), float(ci_high))
        self.update()

    def _color(self):
        if self.value < 25:
            return QColor("#25d366")
        if self.value < 50:
            return QColor("#ffd166")
        if self.value < 75:
            return QColor("#ff8c42")
        return QColor("#ff4d4d")

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(15, 20, self.width() - 30, self.height() - 45)
        start = 210 * 16
        span_total = -240 * 16
        p.setPen(QPen(QColor("#313844"), 16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, start, span_total)
        p.setPen(QPen(self._color(), 16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, start, int(span_total * self.value / 100.0))
        p.setPen(QColor("#e8eef6"))
        p.setFont(QFont("Arial", 11))
        p.drawText(self.rect().adjusted(0, 5, 0, 0), Qt.AlignmentFlag.AlignHCenter, self.title)
        p.setFont(QFont("Arial", 24, QFont.Weight.Bold))
        p.drawText(self.rect().adjusted(0, 35, 0, 0), Qt.AlignmentFlag.AlignCenter, f"{self.value:.0f}%")
        p.setFont(QFont("Arial", 9))
        p.setPen(QColor("#aeb7c4"))
        p.drawText(self.rect().adjusted(0, self.height() - 35, 0, -5), Qt.AlignmentFlag.AlignHCenter, f"90% CI {self.ci[0]:.0f}–{self.ci[1]:.0f}%")
