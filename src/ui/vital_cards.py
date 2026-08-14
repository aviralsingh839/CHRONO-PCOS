"""Reusable vital sign card widgets."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout


class VitalCard(QFrame):
    def __init__(self, title: str, unit: str = "", parent=None):
        super().__init__(parent)
        self.title = title
        self.unit = unit
        self.setObjectName("VitalCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        self.title_label = QLabel(title)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value_label = QLabel("--")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value_label.setObjectName("VitalValue")
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setObjectName("SmallMuted")
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.status_label)

    def set_value(self, value, status: str = "", decimals: int = 1):
        if value is None:
            text = "--"
        elif isinstance(value, str):
            text = value
        else:
            text = f"{float(value):.{decimals}f} {self.unit}".strip()
        self.value_label.setText(text)
        self.status_label.setText(status)

    def set_color_state(self, state: str):
        colors = {
            "green": "#1f8a4c",
            "yellow": "#9b7b16",
            "orange": "#a65313",
            "red": "#a83232",
            "blue": "#1c5a7a",
            "gray": "#333842",
        }
        color = colors.get(state, colors["gray"])
        self.setStyleSheet(f"QFrame#VitalCard {{ border-left: 5px solid {color}; }}")
