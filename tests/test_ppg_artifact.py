"""Tests for motion-artifact rejection (#6) and FSR pressure correction (#36)."""
from __future__ import annotations

import math

import numpy as np

from src.signal_processing.ppg import PPGProcessor
from src.utils.quality import pressure_correction


def _feed_sine(proc, freq_hz=1.2, seconds=12.0, amplitude=3000.0, baseline=48000.0):
    t0 = 1000.0
    for i in range(int(seconds * proc.fs_hz)):
        t = t0 + i / proc.fs_hz
        ir = baseline + amplitude * math.sin(2 * math.pi * freq_hz * t)
        red = baseline - 5000 + amplitude * 0.9 * math.sin(2 * math.pi * freq_hz * t + 0.1)
        proc.add_sample(t, int(ir), int(red))


def test_clean_signal_produces_hr():
    proc = PPGProcessor()
    # 30 s of signal so the startup transient of the DC blocker/smoother
    # stays outside the 20 s peak-detection window.
    _feed_sine(proc, seconds=30.0)
    feats = proc.features(motion_index=0.02)
    hr = feats["hr_bpm"]
    assert hr is not None
    assert 60.0 < hr < 85.0  # 1.2 Hz = 72 bpm
    assert not feats["motion_artifact_rejected"]
    assert feats["ppg_quality"] > 0.5


def test_motion_artifact_rejects_epoch():
    proc = PPGProcessor()
    _feed_sine(proc, seconds=30.0)
    feats = proc.features(motion_index=0.6)  # heavy motion
    assert feats["motion_artifact_rejected"] is True
    # Beat intervals from the corrupted window are dropped, so no HR update.
    assert proc.last_ibi_s == []
    assert feats["hr_bpm"] is None
    # Quality is heavily penalized.
    assert feats["ppg_quality"] < 0.4


def test_fsr_pressure_correction():
    # Inside the comfortable band -> no correction.
    factor, note = pressure_correction(500.0)
    assert factor == 1.0
    assert note == "pressure ok"
    # Too hard -> correction below 1.
    factor_hard, note_hard = pressure_correction(1020.0)
    assert factor_hard < 1.0
    assert "hard" in note_hard
    # Too light -> correction below 1.
    factor_light, note_light = pressure_correction(40.0)
    assert factor_light < 1.0
    assert "light" in note_light
    # Missing sensor -> neutral.
    factor_missing, note_missing = pressure_correction(-1)
    assert factor_missing == 1.0
    assert "no FSR" in note_missing
    factor_none, _ = pressure_correction(None)
    assert factor_none == 1.0


def test_fsr_correction_applied_to_amplitude():
    proc = PPGProcessor()
    _feed_sine(proc, amplitude=2500.0)
    feats = proc.features(motion_index=0.02, fsr_raw=1020.0)
    assert feats["fsr_correction"] < 1.0
    assert "hard" in feats["fsr_note"]
