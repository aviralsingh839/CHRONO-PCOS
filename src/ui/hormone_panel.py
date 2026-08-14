"""Hormone estimate panel."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QFrame, QVBoxLayout, QWidget

from src.data_models import HormoneEstimate


class HormoneCard(QFrame):
    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.setObjectName("HormoneCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        self.title = QLabel(name)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setObjectName("HormoneTitle")
        self.value = QLabel("--")
        self.value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value.setObjectName("HormoneValue")
        self.note = QLabel("Estimated Hormone Level\nnot measured")
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note.setWordWrap(True)
        self.note.setObjectName("SmallMuted")
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.note)

    def update_estimate(self, est: HormoneEstimate, population_median: float | None = None):
        pop_line = ""
        if population_median is not None:
            marker = "▲ above" if est.value > population_median else ("▼ below" if est.value < population_median else "≈ at")
            pop_line = f"\nPop median {population_median:.2f} ({marker})"
        self.value.setText(f"{est.value:.2f} {est.unit}\nCI {est.ci_low:.2f}–{est.ci_high:.2f}{pop_line}")
        self.note.setText(f"Estimated Hormone Level\nConfidence {est.confidence:.0f}%")


class HormonePanel(QWidget):
    NAMES = ["Insulin", "Testosterone", "LH", "FSH", "Estrogen", "Progesterone", "Cortisol", "AMH"]

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QGridLayout(self)
        self.cards = {}
        for i, name in enumerate(self.NAMES):
            card = HormoneCard(name)
            self.cards[name] = card
            layout.addWidget(card, i // 2, i % 2)

    def update_hormones(self, hormones: dict[str, HormoneEstimate], population_medians: dict[str, float] | None = None):
        population_medians = population_medians or {}
        for name, est in hormones.items():
            if name in self.cards:
                self.cards[name].update_estimate(est, population_medians.get(name))
