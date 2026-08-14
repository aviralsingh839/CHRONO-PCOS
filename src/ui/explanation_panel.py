"""Risk explanation panel."""
from __future__ import annotations

from PySide6.QtWidgets import QLabel, QProgressBar, QVBoxLayout, QWidget

from src.data_models import RiskResult


class ExplanationPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.summary = QLabel("Waiting for data...")
        self.summary.setWordWrap(True)
        self.layout.addWidget(self.summary)
        self.bars: list[tuple[QLabel, QProgressBar]] = []
        for _ in range(8):
            label = QLabel("--")
            bar = QProgressBar()
            bar.setRange(0, 100)
            self.layout.addWidget(label)
            self.layout.addWidget(bar)
            self.bars.append((label, bar))
        self.notice = QLabel("Educational estimate only — not a medical diagnosis. Hormones are estimated, not measured.")
        self.notice.setWordWrap(True)
        self.notice.setObjectName("WarningText")
        self.layout.addWidget(self.notice)

    def update_result(self, result: RiskResult):
        self.summary.setText(result.explanation)
        for i, (label, bar) in enumerate(self.bars):
            if i < len(result.contributions):
                name, score, key = result.contributions[i]
                label.setText(f"{i+1}. {name}")
                bar.setValue(int(max(0, min(100, result.domain_scores.get(key, 0)))))
            else:
                label.setText("--")
                bar.setValue(0)
