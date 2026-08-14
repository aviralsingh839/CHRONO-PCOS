"""Tests for real-time anomaly detection (#10, #28)."""
from __future__ import annotations

import time

from src.data_models import BaselineProfile, FeatureVector
from src.features.anomaly_detector import AnomalyDetector


def _fv(hr=72.0, stress=20.0, temp=32.5, ts=None):
    fv = FeatureVector(timestamp_s=ts if ts is not None else time.time())
    fv.hr_bpm = hr
    fv.rmssd_ms = 40.0
    fv.spo2_pct = 98.0
    fv.skin_temp_c = temp
    fv.gsr_tonic = 430.0
    fv.motion_index = 0.02
    fv.stress_index = stress
    fv.circadian_stability_index = 60.0
    fv.signal_quality = 0.85
    return fv


def test_no_anomalies_in_stable_stream():
    det = AnomalyDetector(warmup_samples=10, cooldown_s=30.0)
    t0 = time.time()
    for i in range(15):
        events = det.update(_fv(ts=t0 + i))
    assert events == []
    warmup = det.warmup_status()
    assert warmup["hr_bpm"] == 0  # learned


def test_hr_spike_raises_anomaly_then_cooldown():
    det = AnomalyDetector(warmup_samples=10, cooldown_s=30.0)
    t0 = time.time()
    for i in range(15):
        det.update(_fv(ts=t0 + i))
    events = det.update(_fv(hr=115.0, ts=t0 + 16))
    assert any(e.metric == "hr_bpm" for e in events)
    ev = [e for e in events if e.metric == "hr_bpm"][0]
    assert ev.severity in ("moderate", "severe")
    assert "Heart rate" in ev.message
    # Cooldown: another spike immediately after is not re-alerted.
    events2 = det.update(_fv(hr=115.0, ts=t0 + 17))
    assert events2 == []


def test_baseline_personalizes_thresholds():
    bp = BaselineProfile(
        ranges={
            "hr_bpm": {"mean": 58.0, "sd": 3.0, "low": 52.0, "high": 64.0, "unit": "bpm", "n": 100},
            "rmssd_ms": {"mean": 55.0, "sd": 8.0, "low": 39.0, "high": 71.0, "unit": "ms", "n": 100},
        }
    )
    det = AnomalyDetector(warmup_samples=10, cooldown_s=30.0, baseline=bp)
    t0 = time.time()
    # 75 bpm is normal for defaults but >4 SD from this athlete's baseline.
    for i in range(5):
        det.update(_fv(hr=58.0, ts=t0 + i))
    events = det.update(_fv(hr=75.0, ts=t0 + 6))
    assert any(e.metric == "hr_bpm" and e.severity == "severe" for e in events)


def test_low_quality_suppresses_events():
    det = AnomalyDetector(warmup_samples=10, cooldown_s=30.0)
    t0 = time.time()
    for i in range(15):
        det.update(_fv(ts=t0 + i))
    bad = _fv(hr=130.0, ts=t0 + 16)
    bad.signal_quality = 0.1  # sensor probably detached
    assert det.update(bad) == []
