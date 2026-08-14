"""Local offline database (SQLite) for CHRONO-PCOS.

Stores everything the dashboard needs to survive restarts without any network
connection:

- sessions            session recording (start/stop, source, model version)
- events              error/fault log + data-quality log + calibration/anomaly history
- calibrations        personal-baseline calibration history
- daily_summaries     multi-day trend / 7-day profile / long-term trajectory
- feature_snapshots   measurement history (throttled)
- sleep_log           sleep/wake timing input history

SQLite is in the Python standard library, so no extra dependency is required.
CSV export is layered on top (see export_* methods).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from src.config import DATA_DIR, DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    source TEXT NOT NULL DEFAULT 'unknown',
    model_version TEXT NOT NULL DEFAULT 'unknown',
    notes TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    session_id INTEGER,
    level TEXT NOT NULL DEFAULT 'INFO',
    category TEXT NOT NULL DEFAULT 'system',
    message TEXT NOT NULL,
    data TEXT
);
CREATE TABLE IF NOT EXISTS calibrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    session_id INTEGER,
    duration_s REAL,
    quality REAL,
    n_features INTEGER,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_summaries (
    date TEXT PRIMARY KEY,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feature_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    session_id INTEGER,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sleep_log (
    date TEXT PRIMARY KEY,
    bed_h REAL,
    wake_h REAL
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_snapshots_ts ON feature_snapshots(ts);
"""


class LocalDB:
    """Thread-safe thin wrapper around a local SQLite file."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else DB_PATH
        self._lock = threading.RLock()
        self._conn: Optional[sqlite3.Connection] = None
        self._open()

    # ------------------------------------------------------------- lifecycle
    def _open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    @contextmanager
    def _cursor(self):
        with self._lock:
            if self._conn is None:
                self._open()
            conn = self._conn
            with conn:  # transaction per call
                yield conn.cursor()

    @staticmethod
    def _now() -> str:
        return time.strftime("%Y-%m-%d %H:%M:%S")

    # ------------------------------------------------------------- sessions
    def start_session(self, source: str = "unknown", model_version: str = "unknown", notes: str = "") -> int:
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO sessions (started_at, source, model_version, notes) VALUES (?, ?, ?, ?)",
                (self._now(), source, model_version, notes),
            )
            return int(cur.lastrowid)

    def end_session(self, session_id: int) -> None:
        with self._cursor() as cur:
            cur.execute("UPDATE sessions SET ended_at = ? WHERE id = ?", (self._now(), session_id))

    def sessions(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------- events
    def log_event(
        self,
        message: str,
        level: str = "INFO",
        category: str = "system",
        session_id: Optional[int] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO events (ts, session_id, level, category, message, data) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    self._now(),
                    session_id,
                    level.upper(),
                    category,
                    str(message),
                    json.dumps(data) if data else None,
                ),
            )

    def events(self, limit: int = 300, level: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._cursor() as cur:
            if level:
                cur.execute(
                    "SELECT * FROM events WHERE level = ? ORDER BY id DESC LIMIT ?",
                    (level.upper(), limit),
                )
            else:
                cur.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------- calibration history
    def save_calibration(self, payload: Dict[str, Any], session_id: Optional[int] = None) -> None:
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO calibrations (ts, session_id, duration_s, quality, n_features, payload) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    self._now(),
                    session_id,
                    payload.get("duration_s"),
                    payload.get("quality"),
                    payload.get("n_features"),
                    json.dumps(payload),
                ),
            )

    def calibration_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM calibrations ORDER BY id DESC LIMIT ?", (limit,))
            rows = [dict(r) for r in cur.fetchall()]
        for row in rows:
            try:
                row["payload"] = json.loads(row["payload"] or "{}")
            except Exception:
                row["payload"] = {}
        return rows

    def load_latest_calibration(self) -> Optional[Dict[str, Any]]:
        history = self.calibration_history(limit=1)
        return history[0]["payload"] if history else None

    # ------------------------------------------------------------- daily summaries (multi-day trends)
    def save_daily_summary(self, date_iso: str, payload: Dict[str, Any]) -> None:
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO daily_summaries (date, payload) VALUES (?, ?) "
                "ON CONFLICT(date) DO UPDATE SET payload = excluded.payload",
                (date_iso, json.dumps(payload)),
            )

    def load_daily_summaries(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._cursor() as cur:
            if limit:
                cur.execute("SELECT date, payload FROM daily_summaries ORDER BY date DESC LIMIT ?", (limit,))
            else:
                cur.execute("SELECT date, payload FROM daily_summaries ORDER BY date ASC")
            rows = cur.fetchall()
        out = []
        for r in rows:
            try:
                payload = json.loads(r["payload"])
            except Exception:
                payload = {}
            out.append({"date": r["date"], **payload})
        return out

    # ------------------------------------------------------------- feature snapshots (measurement history)
    def append_feature_snapshot(self, payload: Dict[str, Any], session_id: Optional[int] = None) -> None:
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO feature_snapshots (ts, session_id, payload) VALUES (?, ?, ?)",
                (self._now(), session_id, json.dumps(payload)),
            )

    def feature_snapshots(self, limit: Optional[int] = None, session_id: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._cursor() as cur:
            if session_id is not None:
                cur.execute(
                    "SELECT ts, payload FROM (SELECT ts, payload, id FROM feature_snapshots "
                    "WHERE session_id = ? ORDER BY id DESC LIMIT ?) ORDER BY ts ASC, id ASC",
                    (session_id, limit or 100000),
                )
            elif limit:
                cur.execute(
                    "SELECT ts, payload FROM (SELECT ts, payload, id FROM feature_snapshots "
                    "ORDER BY id DESC LIMIT ?) ORDER BY ts ASC, id ASC",
                    (limit,),
                )
            else:
                cur.execute("SELECT ts, payload FROM feature_snapshots ORDER BY id ASC")
            rows = cur.fetchall()
        out = []
        for r in rows:
            try:
                payload = json.loads(r["payload"])
            except Exception:
                payload = {}
            out.append({"ts": r["ts"], **payload})
        return out

    # ------------------------------------------------------------- sleep/wake timing
    def save_sleep_window(self, date_iso: str, bed_h: float, wake_h: float) -> None:
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO sleep_log (date, bed_h, wake_h) VALUES (?, ?, ?) "
                "ON CONFLICT(date) DO UPDATE SET bed_h = excluded.bed_h, wake_h = excluded.wake_h",
                (date_iso, bed_h, wake_h),
            )

    def load_sleep_windows(self, limit: int = 14) -> List[Dict[str, float]]:
        with self._cursor() as cur:
            cur.execute("SELECT date, bed_h, wake_h FROM sleep_log ORDER BY date DESC LIMIT ?", (limit,))
            rows = cur.fetchall()
        return [{"date": r["date"], "bed_h": r["bed_h"], "wake_h": r["wake_h"]} for r in rows]

    # ------------------------------------------------------------- CSV export
    def export_events_csv(self, path: str | Path) -> Path:
        path = Path(path)
        with self._lock:
            if self._conn is None:
                self._open()
            rows = list(self._conn.execute("SELECT * FROM events ORDER BY id ASC"))
        with open(path, "w", encoding="utf-8", newline="") as f:
            if rows:
                f.write(",".join(rows[0].keys()) + "\n")
            for r in rows:
                f.write(",".join(self._csv_escape(str(v)) for v in r) + "\n")
        return path

    @staticmethod
    def _csv_escape(value: str) -> str:
        if any(ch in value for ch in (",", '"', "\n")):
            return '"' + value.replace('"', '""') + '"'
        return value

    def count(self, table: str) -> int:
        with self._cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS n FROM {table}")
            return int(cur.fetchone()["n"])
