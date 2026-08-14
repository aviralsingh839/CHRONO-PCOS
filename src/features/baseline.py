"""Personal baseline calibration and personalized normal ranges.

Feature #1 (personal baseline calibration) and #2 (personalized normal
ranges). The user presses the baseline-calibration button (dashboard or the
physical BTN_BASE on the Arduino) and sits still; the calibrator collects
FeatureVectors that pass stability gates and turns them into per-metric
normal ranges (mean +/- 2 SD, clipped to physiologically plausible bounds).

Those ranges then personalize:
- the anomaly detector thresholds (src/features/anomaly_detector.py),
- the stress estimator's resting references (src/models/stress_model.py),
- the diagnostics display.

Calibration results are persisted to the offline database (calibration
history, #60) and to data/personal_baseline.json.
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path
from typing import DefaultDict, Dict, List, Optional

from src.config import (
    BASELINE_JSON_PATH,
    BASELINE_MAX_DURATION_S,
    BASELINE_MAX_MOTION,
    BASELINE_MAX_STRESS,
    BASELINE_MIN_DURATION_S,
    BASELINE_MIN_QUALITY,
    BASELINE_MIN_SAMPLES,
)
from src.data_models import BaselineProfile, FeatureVector
from src.utils.math_utils import clamp

# metric -> (physiologically plausible low, high)
_PLAUSIBLE = {
    "hr_bpm": (40.0, 180.0),
    "rmssd_ms": (5.0, 200.0),
    "spo2_pct": (85.0, 100.0),
    "skin_temp_c": (28.0, 40.0),
    "gsr_tonic": (50.0, 1000.0),
    "motion_index": (0.0, 0.5),
    "activity_level": (0.0, 100.0),
}


class PersonalBaseline:
    """Collects a calm baseline and derives personalized normal ranges."""

    def __init__(
        self,
        min_duration_s: float = BASELINE_MIN_DURATION_S,
        max_duration_s: float = BASELINE_MAX_DURATION_S,
        min_quality: float = BASELINE_MIN_QUALITY,
        max_motion: float = BASELINE_MAX_MOTION,
        max_stress: float = BASELINE_MAX_STRESS,
        min_samples: int = BASELINE_MIN_SAMPLES,
    ):
        self.min_duration_s = float(min_duration_s)
        self.max_duration_s = float(max_duration_s)
        self.min_quality = float(min_quality)
        self.max_motion = float(max_motion)
        self.max_stress = float(max_stress)
        self.min_samples = int(min_samples)

        self.capturing = False
        self.start_ts: Optional[float] = None
        self.accepted_seconds: float = 0.0
        self.rejected_samples: int = 0
        self._values: DefaultDict[str, List[float]] = defaultdict(list)
        self._last_ts: Optional[float] = None
        self.last_result: Optional[BaselineProfile] = None

    # ------------------------------------------------------------- control
    def start(self) -> None:
        self.capturing = True
        self.start_ts = time.time()
        self.accepted_seconds = 0.0
        self.rejected_samples = 0
        self._values = defaultdict(list)
        self._last_ts = None
        self.last_result = None

    def cancel(self) -> None:
        self.capturing = False

    def is_capturing(self) -> bool:
        return self.capturing

    def progress_pct(self) -> float:
        """0-100 % completion of the minimum capture window."""
        if not self.capturing or self.start_ts is None:
            return 0.0
        return clamp(100.0 * self.accepted_seconds / self.min_duration_s, 0.0, 100.0)

    # ------------------------------------------------------------- capture
    def _stability_ok(self, fv: FeatureVector) -> tuple[bool, str]:
        if fv.signal_quality < self.min_quality:
            return False, "low signal quality"
        if fv.motion_index > self.max_motion:
            return False, "too much motion"
        if fv.stress_index > self.max_stress:
            return False, "elevated stress"
        return True, ""

    def add(self, fv: FeatureVector) -> Optional[BaselineProfile]:
        """Feed one feature vector. Returns a finalized profile when done."""
        if not self.capturing:
            return None
        ok, reason = self._stability_ok(fv)
        if not ok:
            self.rejected_samples += 1
            return None

        if self._last_ts is not None:
            dt = fv.timestamp_s - self._last_ts
            if 0 < dt < 30.0:  # guard against clock jumps
                self.accepted_seconds += dt
        self._last_ts = fv.timestamp_s

        for metric in _PLAUSIBLE:
            value = getattr(fv, metric, None)
            if value is not None and float(value) == float(value):  # finite
                self._values[metric].append(float(value))

        if self.accepted_seconds >= self.min_duration_s or self.accepted_seconds >= self.max_duration_s:
            return self.finalize()
        return None

    def finalize(self) -> Optional[BaselineProfile]:
        self.capturing = False
        n_total = sum(len(v) for v in self._values.values())
        if n_total < self.min_samples:
            self.last_result = None
            return None
        ranges: Dict[str, Dict[str, float]] = {}
        for metric, values in self._values.items():
            if len(values) < self.min_samples:
                continue
            mean = float(sum(values) / len(values))
            sd = float((sum((v - mean) ** 2 for v in values) / max(len(values) - 1, 1)) ** 0.5)
            low, high = _PLAUSIBLE[metric]
            sd = max(sd, 0.01)  # avoid degenerate (zero) normal ranges
            ranges[metric] = {
                "mean": round(mean, 3),
                "sd": round(sd, 4),
                "low": round(clamp(mean - 2.0 * sd, low, high), 3),
                "high": round(clamp(mean + 2.0 * sd, low, high), 3),
                "unit": BaselineProfile.METRIC_UNITS.get(metric, ""),
                "n": len(values),
            }
        self.last_result = BaselineProfile(
            captured_at_s=time.time(),
            duration_s=round(self.accepted_seconds, 1),
            quality=round(clamp(1.0 - self.rejected_samples / max(n_total + self.rejected_samples, 1), 0.0, 1.0), 3),
            n_features=n_total,
            ranges=ranges,
        )
        return self.last_result

    # ------------------------------------------------------------- persistence
    def save_json(self, path: str | Path = BASELINE_JSON_PATH) -> Path:
        if self.last_result is None:
            raise ValueError("no finalized baseline to save")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.last_result.to_dict(), indent=2), encoding="utf-8")
        return path

    @staticmethod
    def load_json(path: str | Path = BASELINE_JSON_PATH) -> Optional[BaselineProfile]:
        path = Path(path)
        if not path.exists():
            return None
        try:
            return BaselineProfile.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            return None
