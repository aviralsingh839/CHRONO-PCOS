"""Tests for multi-day trends / 7-day profile / trajectory (#16, #17, #18)."""
from __future__ import annotations

import time

from src.data_models import FeatureVector
from src.features.trends import TrendAnalyzer, daily_summary_from_features
from src.utils.local_db import LocalDB


def _fv(hr, stress, activity):
    fv = FeatureVector(timestamp_s=time.time())
    fv.hr_bpm = hr
    fv.rmssd_ms = 40.0
    fv.skin_temp_c = 32.5
    fv.gsr_tonic = 430.0
    fv.activity_level = activity
    fv.stress_index = stress
    fv.sleep_probability = 80.0
    fv.circadian_stability_index = 60.0
    fv.signal_quality = 0.8
    return fv


def test_daily_summary_aggregation():
    feats = [_fv(70.0, 20.0, 5.0), _fv(72.0, 22.0, 8.0), _fv(74.0, 24.0, 12.0)]
    s = daily_summary_from_features(feats)
    assert s["hr_bpm"] == 72.0
    assert s["hr_min"] == 70.0
    assert s["hr_max"] == 74.0
    assert s["n_features"] == 3


def test_seven_day_profile_and_trajectory(tmp_path):
    db = LocalDB(tmp_path / "test.db")
    ta = TrendAnalyzer(db)
    for day, hr in enumerate([80.0, 78.0, 76.0, 74.0, 73.0, 72.0, 71.0]):
        feats = [_fv(hr + (i % 2), 20.0 + day, 5.0) for i in range(4)]
        db.save_daily_summary(f"2026-08-{10 + day:02d}", daily_summary_from_features(feats))

    profile = ta.seven_day_profile()
    assert len(profile["days"]) == 7
    hr_info = profile["metrics"]["hr_bpm"]
    assert hr_info["latest"] == 71.5  # last day: 71.0 and 72.0
    assert hr_info["direction"] == "falling"
    assert hr_info["delta_7d"] < 0

    trends = ta.long_term_trajectory()
    hr_trend = [t for t in trends if t.metric == "Heart rate"][0]
    assert hr_trend.direction == "falling"
    assert hr_trend.slope_per_day < -1.0
    text = ta.trend_text(trends)
    assert "Heart rate" in text
    db.close()


def test_empty_db_handled(tmp_path):
    db = LocalDB(tmp_path / "test.db")
    ta = TrendAnalyzer(db)
    profile = ta.seven_day_profile()
    assert "No daily summaries" in profile["summary"]
    assert ta.long_term_trajectory() == []
    db.close()
