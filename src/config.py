"""Global configuration for CHRONO-PCOS.

The constants below are intentionally conservative because this is an
educational risk-estimation system, not a medical device.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
MODEL_DIR = PROJECT_ROOT / "models"
LOG_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "chrono_pcos.db"
BASELINE_JSON_PATH = DATA_DIR / "personal_baseline.json"

# Model version tracking: bump when the risk/hormone/anomaly engines change.
# The version is stored with every recorded session so old measurements can be
# re-evaluated against the correct model later.
MODEL_VERSION = "1.1.0"
MODEL_CHANGELOG = [
    "1.0.0: initial educational risk engine",
    "1.1.0: personal baseline calibration, personalized normal ranges, "
    "real-time anomaly detection, motion-artifact rejection, FSR pressure "
    "correction, GSR/HRV circadian rhythms, sleep-window regularity, "
    "multi-day trends, offline SQLite database, auto sensor reconnection",
]

SERIAL_BAUD = 115200
SERIAL_TIMEOUT_S = 0.2
# Auto-reconnection: if no valid packet arrives for this long, close the port
# and try to reopen it. See ArduinoReader.
SERIAL_STALL_TIMEOUT_S = 8.0
SERIAL_RECONNECT_MAX_BACKOFF_S = 15.0

# Arduino sampling target. Actual packet rate may vary.
PPG_FS_HZ = 50.0
IMU_FS_HZ = 50.0
GSR_FS_HZ = 10.0
TEMP_FS_HZ = 1.0

# PPG/HR limits.
MIN_HR_BPM = 35.0
MAX_HR_BPM = 210.0
MIN_IBI_S = 60.0 / MAX_HR_BPM
MAX_IBI_S = 60.0 / MIN_HR_BPM

# Signal-quality thresholds.
MIN_IR_FINGER_PRESENT = 5000
MAX_ADC_18BIT = 262143
PPG_SATURATION_MARGIN = 4000

# Risk category thresholds.
RISK_LOW = 25.0
RISK_MEDIUM = 50.0
RISK_HIGH = 75.0

# Physiology normalization defaults. These are used only when a personal
# baseline is not yet available.
DEFAULT_RESTING_HR = 72.0
DEFAULT_RMSSD_MS = 42.0
DEFAULT_SKIN_TEMP_C = 32.5
DEFAULT_GSR_RAW = 450.0
DEFAULT_ACTIVITY = 0.10

# Dashboard update timing.
UI_PLOT_HISTORY_S = 180
RISK_UPDATE_INTERVAL_S = 2.0
FEATURE_UPDATE_INTERVAL_S = 1.0

# Personal baseline calibration (personalized normal ranges).
BASELINE_MIN_DURATION_S = 90.0
BASELINE_MAX_DURATION_S = 300.0
BASELINE_MIN_QUALITY = 0.5
BASELINE_MAX_MOTION = 0.15
BASELINE_MAX_STRESS = 60.0
BASELINE_MIN_SAMPLES = 12

# Real-time anomaly detection (personalized when a baseline exists).
ANOMALY_WARMUP_SAMPLES = 30
ANOMALY_COOLDOWN_S = 90.0
ANOMALY_Z_MODERATE = 2.0
ANOMALY_Z_SEVERE = 3.0

# Motion-artifact handling for PPG/HRV.
MOTION_ARTIFACT_THRESHOLD = 0.25

# FSR finger-pressure correction band (raw ADC units; -1 = sensor absent).
FSR_GOOD_MIN = 150.0
FSR_GOOD_MAX = 850.0

# Local database recording cadence.
SNAPSHOT_INTERVAL_S = 10.0
DAILY_SUMMARY_INTERVAL_S = 600.0


@dataclass
class UserProfile:
    """Non-sensitive user inputs used by the educational risk engine.

    Avoid storing names or identifiers. BMI and cycle information are optional.
    The dashboard can run without these values, but confidence is lower.
    """

    age_years: float = 17.0
    height_cm: float | None = None
    weight_kg: float | None = None
    bmi: float | None = None
    waist_cm: float | None = None
    systolic_bp: float | None = None
    diastolic_bp: float | None = None
    cycle_day: int | None = None
    usual_cycle_length_days: int | None = None
    days_since_last_period: int | None = None
    years_post_menarche: float | None = None
    glucose_mg_dl: float | None = None
    glucose_context: str = "unknown"  # fasting, 2hr, random, unknown
    time_since_meal_min: float | None = None
    bedtime_h: float | None = None  # sleep/wake timing input, 0-24 hours
    wake_h: float | None = None

    def bmi_effective(self) -> float | None:
        """BMI from height/weight when available, otherwise the stored BMI."""
        if self.height_cm and self.weight_kg and self.height_cm > 0:
            m = self.height_cm / 100.0
            return round(self.weight_kg / (m * m), 1)
        return self.bmi


DEFAULT_PROFILE = UserProfile()
