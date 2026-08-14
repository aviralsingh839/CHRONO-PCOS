"""Tests for personal baseline calibration and personalized ranges (#1, #2)."""
from __future__ import annotations

import time

from src.data_models import FeatureVector
from src.features.baseline import PersonalBaseline


def _stable_fv(hr=72.0, ts=None):
    fv = FeatureVector(timestamp_s=ts if ts is not None else time.time())
    fv.hr_bpm = hr
    fv.rmssd_ms = 40.0
    fv.spo2_pct = 98.0
    fv.skin_temp_c = 32.5
    fv.gsr_tonic = 430.0
    fv.motion_index = 0.02
    fv.activity_level = 5.0
    fv.stress_index = 20.0
    fv.signal_quality = 0.85
    return fv


def test_capture_stable_profile():
    b = PersonalBaseline(min_duration_s=30.0)  # short window for tests
    b.start()
    t0 = time.time()
    result = None
    for i in range(40):
        fv = _stable_fv(hr=72.0 + (i % 3), ts=t0 + i * 1.0)
        result = b.add(fv)
        if result is not None:
            break
    assert result is not None
    assert not b.is_capturing()
    stats = result.ranges["hr_bpm"]
    assert 68.0 <= stats["mean"] <= 76.0
    assert stats["low"] < stats["mean"] < stats["high"]
    assert result.quality >= 0.9
    assert result.duration_s >= 30.0


def test_unstable_samples_rejected():
    b = PersonalBaseline(min_duration_s=30.0)
    b.start()
    t0 = time.time()
    # Moving sample must not be accepted.
    moving = _stable_fv(ts=t0)
    moving.motion_index = 0.9
    assert b.add(moving) is None
    assert b.rejected_samples == 1
    result = None
    for i in range(1, 40):
        result = b.add(_stable_fv(ts=t0 + i))
        if result is not None:
            break
    assert result is not None
    # Low motion samples only -> motion range present but motion stays low.
    assert result.ranges["motion_index"]["high"] < 0.5


def test_not_ready_before_min_duration():
    b = PersonalBaseline(min_duration_s=60.0)
    b.start()
    t0 = time.time()
    result = None
    for i in range(5):
        result = b.add(_stable_fv(ts=t0 + i))
    assert result is None
    assert b.is_capturing()
    assert 0 < b.progress_pct() < 100
    b.cancel()
    assert not b.is_capturing()


def test_personalized_zscore_and_json_roundtrip(tmp_path):
    b = PersonalBaseline(min_duration_s=30.0)
    b.start()
    t0 = time.time()
    result = None
    for i in range(35):
        result = b.add(_stable_fv(hr=72.0 + 0.1 * (i % 3), ts=t0 + i))
        if result:
            break
    assert result is not None
    z_ok = result.zscore("hr_bpm", 72.0)
    z_high = result.zscore("hr_bpm", 90.0)
    assert abs(z_ok) < 1.5
    assert z_high > 3.0
    assert result.is_inside("hr_bpm", 72.0) is True
    assert result.is_inside("hr_bpm", 90.0) is False

    path = tmp_path / "baseline.json"
    b.save_json(path)
    loaded = PersonalBaseline.load_json(path)
    assert loaded is not None
    assert loaded.ranges["hr_bpm"]["mean"] == result.ranges["hr_bpm"]["mean"]
