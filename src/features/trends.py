"""Multi-day trend analysis, 7-day physiological profile, and long-term
personal trajectory (features #16, #17, #18).

The dashboard stores one daily summary per calendar day in the offline
database. This module turns those summaries into:

- a 7-day physiological profile (current day vs the previous six),
- per-metric multi-day trends (least-squares slope),
- a long-term personal trajectory (slope over all stored days).

All values are educational summaries, not medical metrics.
"""
from __future__ import annotations

import time
from typing import Any, Dict, Iterable, List, Optional

import numpy as np

from src.data_models import FeatureVector, MetricTrend
from src.utils.local_db import LocalDB
from src.utils.math_utils import safe_mean

PROFILE_METRICS = {
    "hr_bpm": ("Heart rate", "bpm"),
    "rmssd_ms": ("HRV (RMSSD)", "ms"),
    "skin_temp_c": ("Skin temperature", "°C"),
    "activity_level": ("Activity", "%"),
    "stress_index": ("Stress index", "%"),
    "sleep_probability": ("Sleep probability", "%"),
    "circadian_stability_index": ("Circadian stability", "%"),
    "gsr_tonic": ("GSR tonic", "raw"),
    "signal_quality": ("Signal quality", "0-1"),
}


def daily_summary_from_features(features: Iterable[FeatureVector]) -> Dict[str, float]:
    """Aggregate one day of feature vectors into a compact summary."""
    rows = [f.as_dict() for f in features]
    if not rows:
        return {}
    out: Dict[str, float] = {}
    for metric in PROFILE_METRICS:
        values = [r.get(metric) for r in rows]
        out[metric] = safe_mean(values, default=float("nan"))
    hr = [r["hr_bpm"] for r in rows if r.get("hr_bpm") is not None]
    temp = [r["skin_temp_c"] for r in rows if r.get("skin_temp_c") is not None]
    if hr:
        out["hr_min"] = float(min(hr))
        out["hr_max"] = float(max(hr))
    if temp:
        out["temp_min"] = float(min(temp))
        out["temp_max"] = float(max(temp))
    out["n_features"] = float(len(rows))
    out["timestamp_s"] = float(rows[-1].get("timestamp_s", time.time()))
    return out


def _slope_per_day(x: np.ndarray, y: np.ndarray) -> float:
    """Least-squares slope of y vs day index x."""
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    mask = np.isfinite(y)
    y, x = y[mask], x[mask]
    if y.size < 2 or np.ptp(x) < 1e-9:
        return 0.0
    return float(np.polyfit(x, y, 1)[0])


def _direction(slope: float, tolerance: float = 0.05) -> str:
    if slope > tolerance:
        return "rising"
    if slope < -tolerance:
        return "falling"
    return "stable"


class TrendAnalyzer:
    """Reads daily summaries from the local database and derives trends."""

    def __init__(self, db: Optional[LocalDB] = None):
        self.db = db or LocalDB()

    def record_today(self, features: Iterable[FeatureVector], now: Optional[float] = None) -> Optional[Dict[str, float]]:
        summary = daily_summary_from_features(features)
        if not summary:
            return None
        date_iso = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
        self.db.save_daily_summary(date_iso, summary)
        return summary

    # ------------------------------------------------------------- 7-day profile (#17)
    def seven_day_profile(self, days: int = 7) -> Dict[str, Any]:
        rows = self.db.load_daily_summaries(limit=days)
        if not rows:
            return {"days": [], "metrics": {}, "summary": "No daily summaries recorded yet. Keep the dashboard running for a few days."}
        rows = sorted(rows, key=lambda r: r["date"])
        profile: Dict[str, Any] = {"days": [r["date"] for r in rows], "metrics": {}}
        for metric, (label, unit) in PROFILE_METRICS.items():
            values = [r.get(metric) for r in rows]
            finite = [v for v in values if v is not None and np.isfinite(v)]
            if not finite:
                continue
            latest = float(finite[-1])
            baseline = float(np.nanmean(finite[:-1])) if len(finite) > 1 else latest
            slope = _slope_per_day(np.arange(len(finite)), finite)
            profile["metrics"][metric] = {
                "label": label,
                "unit": unit,
                "values": [None if v is None or not np.isfinite(v) else float(v) for v in values],
                "latest": latest,
                "mean": float(np.nanmean(finite)),
                "delta_7d": round(latest - baseline, 3),
                "slope_per_day": round(slope, 4),
                "direction": _direction(slope),
            }
        summary = self._profile_summary(profile)
        profile["summary"] = summary
        return profile

    def _profile_summary(self, profile: Dict[str, Any]) -> str:
        lines: List[str] = []
        for metric, info in profile["metrics"].items():
            label = info["label"]
            if metric == "sleep_probability":
                note = "upward trend in sleep probability is favorable"
            elif metric in ("stress_index", "hr_bpm", "gsr_tonic"):
                note = "downward trend is favorable"
            elif metric == "signal_quality":
                note = "higher is better"
            else:
                note = "watch direction"
            lines.append(
                f"{label}: {info['latest']:.1f} {info['unit']} "
                f"(7-day change {info['delta_7d']:+.1f}, {info['direction']}; {note})"
            )
        if not lines:
            return "Not enough data for a 7-day profile yet."
        return "7-day physiological profile:\n" + "\n".join(lines)

    # ------------------------------------------------------------- long-term trajectory (#18, #16)
    def long_term_trajectory(self) -> List[MetricTrend]:
        rows = self.db.load_daily_summaries()
        trends: List[MetricTrend] = []
        if not rows:
            return trends
        rows = sorted(rows, key=lambda r: r["date"])
        x = np.arange(len(rows))
        for metric, (label, unit) in PROFILE_METRICS.items():
            y = [r.get(metric) for r in rows]
            finite = [v for v in y if v is not None and np.isfinite(v)]
            if len(finite) < 2:
                continue
            slope = _slope_per_day(x, y)
            trends.append(
                MetricTrend(
                    metric=label,
                    unit=unit,
                    n_days=len(rows),
                    slope_per_day=round(slope, 4),
                    direction=_direction(slope),
                    latest_value=float(finite[-1]),
                )
            )
        trends.sort(key=lambda t: abs(t.slope_per_day), reverse=True)
        return trends

    def trend_text(self, trends: Optional[List[MetricTrend]] = None) -> str:
        trends = trends if trends is not None else self.long_term_trajectory()
        if not trends:
            return "Not enough days recorded for a personal trajectory yet."
        lines = ["Long-term personal trajectory:"]
        for t in trends[:10]:
            lines.append(f"• {t.metric}: {t.latest_value:.1f} {t.unit}, {t.direction} "
                         f"({t.slope_per_day:+.3f} {t.unit}/day over {t.n_days} days)")
        return "\n".join(lines)
