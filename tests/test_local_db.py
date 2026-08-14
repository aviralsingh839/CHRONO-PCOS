"""Tests for the local offline database (features #55, #57, #58, #60-63)."""
from __future__ import annotations

import json

from src.utils.local_db import LocalDB


def test_session_lifecycle(tmp_path):
    db = LocalDB(tmp_path / "test.db")
    sid = db.start_session(source="demo", model_version="1.1.0")
    assert sid > 0
    db.end_session(sid)
    sessions = db.sessions()
    assert sessions[0]["source"] == "demo"
    assert sessions[0]["ended_at"]
    db.close()


def test_events_log_and_export(tmp_path):
    db = LocalDB(tmp_path / "test.db")
    sid = db.start_session()
    db.log_event("PPG finger absent", level="WARN", category="sensor", session_id=sid)
    db.log_event("Anomaly: HR high", level="ERROR", category="anomaly", session_id=sid, data={"z": 3.2})
    events = db.events()
    assert len(events) == 2
    assert events[1]["level"] == "WARN"  # newest first
    out = tmp_path / "events.csv"
    db.export_events_csv(out)
    content = out.read_text(encoding="utf-8")
    assert "PPG finger absent" in content
    db.close()


def test_calibration_history(tmp_path):
    db = LocalDB(tmp_path / "test.db")
    payload = {
        "captured_at_s": 123.0,
        "duration_s": 95.0,
        "quality": 0.9,
        "n_features": 200,
        "ranges": {"hr_bpm": {"mean": 72.0, "sd": 4.0, "low": 64.0, "high": 80.0, "unit": "bpm", "n": 90}},
    }
    db.save_calibration(payload)
    latest = db.load_latest_calibration()
    assert latest["duration_s"] == 95.0
    assert latest["ranges"]["hr_bpm"]["mean"] == 72.0
    db.close()


def test_daily_summaries_and_sleep_windows(tmp_path):
    db = LocalDB(tmp_path / "test.db")
    db.save_daily_summary("2026-08-10", {"hr_bpm": 71.0, "n_features": 100})
    db.save_daily_summary("2026-08-10", {"hr_bpm": 70.5, "n_features": 200})  # upsert
    db.save_daily_summary("2026-08-11", {"hr_bpm": 69.0, "n_features": 150})
    rows = db.load_daily_summaries()
    assert len(rows) == 2
    assert rows[0]["hr_bpm"] == 70.5  # last upsert won
    db.save_sleep_window("2026-08-10", 23.5, 7.0)
    db.save_sleep_window("2026-08-11", 23.0, 6.5)
    windows = db.load_sleep_windows()
    assert len(windows) == 2
    assert windows[0]["bed_h"] == 23.0  # newest first
    db.close()


def test_feature_snapshots(tmp_path):
    db = LocalDB(tmp_path / "test.db")
    sid = db.start_session(source="serial")
    for hr in (70.0, 72.0, 71.0):
        db.append_feature_snapshot({"hr_bpm": hr, "stress_index": 20.0}, session_id=sid)
    snaps = db.feature_snapshots(session_id=sid)
    assert len(snaps) == 3
    assert snaps[0]["hr_bpm"] == 70.0  # oldest first
    db.close()


def test_count(tmp_path):
    db = LocalDB(tmp_path / "test.db")
    db.log_event("hello")
    assert db.count("events") == 1
    db.close()
