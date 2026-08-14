"""Signal-quality scoring utilities."""
from __future__ import annotations

import numpy as np

from src.config import (
    FSR_GOOD_MAX,
    FSR_GOOD_MIN,
    MAX_ADC_18BIT,
    MIN_IR_FINGER_PRESENT,
    PPG_SATURATION_MARGIN,
)
from src.utils.math_utils import clamp


def ppg_quality(ir_values, red_values=None, motion_index: float = 0.0) -> float:
    """Return 0-1 PPG quality based on amplitude, saturation, and motion.

    This is a heuristic, not a certified signal-quality index.
    """
    ir = np.asarray(ir_values, dtype=float)
    if ir.size < 10:
        return 0.0
    finite = np.isfinite(ir)
    if finite.mean() < 0.95:
        return 0.0
    ir = ir[finite]
    dc = float(np.median(ir))
    ac = float(np.percentile(ir, 95) - np.percentile(ir, 5))
    if dc < MIN_IR_FINGER_PRESENT:
        return 0.0
    amp_score = clamp((ac - 100.0) / 1500.0, 0.0, 1.0)
    saturation_score = 0.0 if dc > MAX_ADC_18BIT - PPG_SATURATION_MARGIN else 1.0
    motion_penalty = clamp(1.0 - motion_index / 1.5, 0.0, 1.0)
    return float(clamp(0.55 * amp_score + 0.30 * saturation_score + 0.15 * motion_penalty, 0.0, 1.0))


def pressure_correction(fsr_raw: float | None) -> tuple[float, str]:
    """FSR finger-pressure correction factor for PPG pulse amplitude.

    Returns (factor, note). factor < 1 when finger pressure is outside the
    comfortable band (too light or too hard). If no FSR is present the
    factor is 1.0 (no correction).
    """
    if fsr_raw is None or float(fsr_raw) < 0:
        return 1.0, "no FSR correction"
    fsr = float(fsr_raw)
    center = (FSR_GOOD_MIN + FSR_GOOD_MAX) / 2.0
    half = (FSR_GOOD_MAX - FSR_GOOD_MIN) / 2.0
    if FSR_GOOD_MIN <= fsr <= FSR_GOOD_MAX:
        return 1.0, "pressure ok"
    distance = (abs(fsr - center) - half) / half  # 0 at band edge, grows outside
    factor = clamp(1.0 - 0.4 * min(distance, 2.0), 0.2, 1.0)
    note = "pressure too hard" if fsr > FSR_GOOD_MAX else "pressure too light"
    return float(factor), f"{note} (correction {factor:.2f})"


def completeness_score(*values) -> float:
    if not values:
        return 0.0
    return float(sum(v is not None and np.isfinite(v) for v in values) / len(values))
