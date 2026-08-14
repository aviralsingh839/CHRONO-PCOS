"""Real-time anomaly detection (features #10 and #28).

Per-metric deviation from a *personal* normal:
- if a calibrated personal baseline exists (#1/#2), its mean/SD are used;
- otherwise streaming exponential statistics are learned online after a
  short warm-up.

Robustness rules:
- anomalies are only raised when overall signal quality is acceptable
  (otherwise the "anomaly" is probably a sensor artifact, not physiology);
- a per-metric cooldown throttles repeated alerts;
- severity is graded from the |z|-score (moderate / severe).

This is an educational detector, not a medical alarm.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from src.config import (
    ANOMALY_COOLDOWN_S,
    ANOMALY_WARMUP_SAMPLES,
    ANOMALY_Z_MODERATE,
    ANOMALY_Z_SEVERE,
)
from src.data_models import AnomalyEvent, BaselineProfile, FeatureVector
from src.utils.math_utils import clamp

METRICS = [
    "hr_bpm",
    "rmssd_ms",
    "spo2_pct",
    "skin_temp_c",
    "gsr_tonic",
    "motion_index",
    "stress_index",
    "circadian_stability_index",
]

METRIC_LABELS = {
    "hr_bpm": "Heart rate",
    "rmssd_ms": "HRV (RMSSD)",
    "spo2_pct": "SpO₂ estimate",
    "skin_temp_c": "Skin temperature",
    "gsr_tonic": "GSR tonic level",
    "motion_index": "Motion index",
    "stress_index": "Stress index",
    "circadian_stability_index": "Circadian stability",
}


@dataclass
class _StreamStats:
    """Exponentially weighted running mean/variance."""

    n: int = 0
    mean: float = 0.0
    m2: float = 0.0

    def update(self, x: float, alpha: float = 0.05) -> None:
        self.n += 1
        if self.n == 1:
            self.mean = x
            self.m2 = 0.0
            return
        delta = x - self.mean
        self.mean += alpha * delta
        self.m2 = (1.0 - alpha) * (self.m2 + alpha * delta * delta)

    @property
    def sd(self) -> float:
        if self.n < 2:
            return 0.0
        return max((self.m2 / max(self.n - 1, 1)) ** 0.5, 1e-6)


class AnomalyDetector:
    def __init__(
        self,
        warmup_samples: int = ANOMALY_WARMUP_SAMPLES,
        cooldown_s: float = ANOMALY_COOLDOWN_S,
        baseline: Optional[BaselineProfile] = None,
        min_quality: float = 0.35,
    ):
        self.warmup_samples = int(warmup_samples)
        self.cooldown_s = float(cooldown_s)
        self.min_quality = float(min_quality)
        self.stats: Dict[str, _StreamStats] = {m: _StreamStats() for m in METRICS}
        self.baseline: Optional[BaselineProfile] = None
        if baseline is not None:
            self.set_baseline(baseline)
        self._last_event_s: Dict[str, float] = {}

    def set_baseline(self, baseline: Optional[BaselineProfile]) -> None:
        """Personalize the detector with calibrated normal ranges (#2)."""
        self.baseline = baseline
        if baseline is None:
            return
        for metric, stats in baseline.ranges.items():
            if metric in self.stats and stats.get("n", 0) > 0:
                s = self.stats[metric]
                s.n = max(s.n, self.warmup_samples)
                s.mean = stats.get("mean", 0.0)
                sd = stats.get("sd", 1e-6)
                s.m2 = sd * sd * max(s.n - 1, 1)

    def _z_for(self, metric: str, value: float) -> float:
        stats = self.stats[metric]
        if stats.n >= self.warmup_samples and stats.sd > 0:
            return (value - stats.mean) / stats.sd
        return 0.0

    def update(self, fv: FeatureVector, now: Optional[float] = None) -> List[AnomalyEvent]:
        """Learn from the current feature vector and emit anomalies.

        Returns events that should be shown/logged. Empty list if all quiet.
        """
        now = now if now is not None else time.time()
        events: List[AnomalyEvent] = []

        # Learn only from plausible-quality data so artifacts don't poison stats.
        quality_ok = fv.signal_quality >= self.min_quality
        for metric in METRICS:
            value = getattr(fv, metric, None)
            if value is None or float(value) != float(value):
                continue
            value = float(value)
            if quality_ok:
                self.stats[metric].update(value)
            z = self._z_for(metric, value)
            if abs(z) < ANOMALY_Z_MODERATE or not quality_ok:
                continue
            last = self._last_event_s.get(metric, 0.0)
            if now - last < self.cooldown_s:
                continue
            severity = "severe" if abs(z) >= ANOMALY_Z_SEVERE else "moderate"
            direction = "high" if z > 0 else "low"
            events.append(
                AnomalyEvent(
                    timestamp_s=now,
                    metric=metric,
                    value=value,
                    z=round(z, 2),
                    severity=severity,
                    message=(
                        f"Anomaly: {METRIC_LABELS[metric]} unusually {direction} "
                        f"({value:.1f}, z={z:+.1f}, {severity})"
                    ),
                )
            )
            self._last_event_s[metric] = now
        return events

    def warmup_status(self) -> Dict[str, int]:
        """Remaining warm-up counts per metric (for the diagnostics tab)."""
        return {m: max(0, self.warmup_samples - self.stats[m].n) for m in METRICS}

    def zscores(self, fv: FeatureVector) -> Dict[str, Optional[float]]:
        out: Dict[str, Optional[float]] = {}
        for metric in METRICS:
            value = getattr(fv, metric, None)
            if value is None or float(value) != float(value):
                out[metric] = None
                continue
            s = self.stats[metric]
            out[metric] = ((float(value) - s.mean) / s.sd) if (s.n >= self.warmup_samples and s.sd > 0) else 0.0
        return out
