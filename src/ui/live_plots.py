"""PyQtGraph plot wrappers."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel


class TimeSeriesPlot(QWidget):
    def __init__(self, title: str, y_label: str = "", color: str = "#45aaf2", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(title)
        self.plot = pg.PlotWidget()
        self.plot.setBackground("#111722")
        self.plot.showGrid(x=True, y=True, alpha=0.25)
        self.plot.setLabel("left", y_label)
        self.plot.setLabel("bottom", "seconds ago")
        self.curve = self.plot.plot(pen=pg.mkPen(color, width=2))
        layout.addWidget(self.label)
        layout.addWidget(self.plot)

    def set_data(self, x, y):
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        mask = np.isfinite(x) & np.isfinite(y)
        if mask.sum() == 0:
            self.curve.setData([], [])
        else:
            self.curve.setData(x[mask], y[mask])
