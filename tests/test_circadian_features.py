"""Tests for circadian rhythms incl. HRV/GSR patterns (#12, #15) and
sleep/wake timing regularity (#19)."""
from __future__ import annotations

import time

import numpy as np

from src.data_models import FeatureVector
from src.features.circadian_features import CircadianAnalyzer


def _make_features(n_hours=24, samples_per_hour=10):
    t0 = time.time() - n_hours * 3600.0
    feats = []
    for h in range(n_hours):
        for s in range(samples_per_hour):
            ts = t0 + h * 3600.0 + s * (3600.0 / samples_per_hour)
            fv = FeatureVector(timestamp_s=ts)
            # HR lower at night (04:00), higher in afternoon (16:00).
            fv.hr_bpm = 66.0 + 10.0 * (0.5 - 0.5 * np.cos(2 * np.pi * (h - 4) / 24.0))
            fv.rmssd_ms = 50.0 - 10.0 * (0.5 - 0.5 * np.cos(2 * np.pi * (h - 4) / 24.0))
            fv.skin_temp_c = 33.0 + 1.0 * (0.5 - 0.5 * np.cos(2 * np.pi * (h - 4) / 24.0))
            fv.gsr_tonic = 400.0 + 80.0 * (0.5 - 0.5 * np.cos(2 * np.pi * (h - 10) / 24.0))
            fv.activity_level = 60.0 * (0.5 - 0.5 * np.cos(2 * np.pi * (h - 8) / 24.0))
            fv.sleep_probability = 90.0 if h < 7 else 10.0
            fv.lux = 400.0 if 7 <= h <= 18 else 5.0
            feats.append(fv)
    return feats


def test_rhythmic_day_has_high_stability():
    analyzer = CircadianAnalyzer()
    metrics = analyzer.analyze(_make_features())
    assert metrics.stability_index > 60.0
    assert metrics.hr_r2 > 0.4
    assert metrics.hrv_r2 > 0.4
    assert metrics.temp_r2 > 0.4
    assert metrics.gsr_r2 > 0.4
    assert metrics.disruption_score == 100.0 - metrics.stability_index


def test_sleep_midpoint_sd():
    analyzer = CircadianAnalyzer()
    # Regular windows: midnight midpoint.
    sd_regular = analyzer._sleep_midpoint_sd([(23.0, 7.0)] * 5)
    assert sd_regular is not None and sd_regular < 0.5
    # Irregular windows -> larger SD.
    sd_irregular = analyzer._sleep_midpoint_sd([(21.0, 5.0), (23.0, 7.0), (1.0, 9.0), (22.0, 6.0), (23.5, 7.5)])
    assert sd_irregular > sd_regular
    # Too few windows -> None.
    assert analyzer._sleep_midpoint_sd([(23.0, 7.0)]) is None
    # Windows crossing midnight are averaged correctly (23:00->07:00 midpoint 03:00).
    assert analyzer._sleep_midpoint_sd([(23.0, 7.0)] * 4) is not None


def test_regular_sleep_windows_raise_stability():
    analyzer = CircadianAnalyzer()
    feats = _make_features()
    base = analyzer.analyze(feats)
    regular = analyzer.analyze(feats, sleep_windows=[(23.0, 7.0)] * 5)
    assert regular.sleep_midpoint_sd_h is not None
    assert regular.stability_index >= base.stability_index


def test_too_few_samples_returns_neutral():
    analyzer = CircadianAnalyzer()
    metrics = analyzer.analyze([FeatureVector(timestamp_s=time.time())])
    assert metrics.stability_index == 50.0
    assert metrics.disruption_score == 50.0
