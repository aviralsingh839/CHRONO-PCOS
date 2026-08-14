"""Streaming feature extractor that fuses all signal processors."""
from __future__ import annotations

import time
from collections import deque
from typing import Deque, Optional

import numpy as np

from src.config import DEFAULT_PROFILE, UserProfile
from src.data_models import FeatureVector, SensorSample
from src.models.metabolic_model import MetabolicEstimator
from src.models.sleep_model import SleepEstimator
from src.models.stress_model import StressEstimator
from src.models.voice_vasc_model import VoiceVascEstimator
from src.signal_processing.ecg import ECGProcessor
from src.signal_processing.gsr import GSRProcessor
from src.signal_processing.imu import IMUProcessor
from src.signal_processing.ppg import PPGProcessor
from src.signal_processing.temperature import TemperatureProcessor
from src.utils.quality import completeness_score


class RealtimeFeatureExtractor:
    def __init__(self, profile: UserProfile | None = None):
        self.profile = profile or DEFAULT_PROFILE
        self.ppg = PPGProcessor()
        self.imu = IMUProcessor()
        self.gsr = GSRProcessor()
        self.temp = TemperatureProcessor(history_s=24 * 3600)
        self.ecg = ECGProcessor()
        self.voice_vasc = VoiceVascEstimator()
        self.stress_model = StressEstimator()
        self.sleep_model = SleepEstimator()
        self.metabolic_model = MetabolicEstimator()
        self.last_feature = FeatureVector(timestamp_s=time.time())
        self.last_lux: float | None = None
        self.last_sample: SensorSample | None = None
        self.feature_history: Deque[FeatureVector] = deque(maxlen=24 * 3600)
        self.start_time = time.time()
        self.baseline = None  # set via set_baseline() after calibration
        self.last_ppg_flags: dict = {}

    def set_profile(self, profile: UserProfile) -> None:
        self.profile = profile

    def set_baseline(self, baseline) -> None:
        """Personalize stress references with calibrated normal ranges (#2)."""
        self.baseline = baseline

    def add_sample(self, sample: SensorSample) -> None:
        self.last_sample = sample
        self.ppg.add_sample(sample.timestamp_s, sample.ir, sample.red)
        self.imu.add_sample(sample.timestamp_s, sample.ax_g, sample.ay_g, sample.az_g, sample.gx_dps, sample.gy_dps, sample.gz_dps)
        self.gsr.add_sample(sample.timestamp_s, sample.gsr_raw)
        self.temp.add_sample(sample.timestamp_s, sample.temp_c)
        self.ecg.add_sample(sample.timestamp_s, sample.ecg_raw)
        self.last_lux = sample.lux if sample.lux is not None and sample.lux >= 0 else self.last_lux

    def compute(self) -> FeatureVector:
        now = time.time()
        imu_f = self.imu.features()
        fsr_raw = self.last_sample.fsr_raw if self.last_sample else None
        ppg_f = self.ppg.features(motion_index=imu_f["motion_index"], fsr_raw=fsr_raw)
        self.last_ppg_flags = ppg_f  # diagnostics: artifact rejection / FSR state
        gsr_f = self.gsr.features()
        temp_f = self.temp.features()
        ecg_f = self.ecg.features()

        # Use ECG beat timing for HR/HRV when quality is good and beats exist;
        # otherwise fall back to PPG.
        ecg_good = (ecg_f.get("ecg_quality") or 0) > 0.55 and ecg_f.get("ecg_hr_bpm") is not None
        hr_best = ecg_f.get("ecg_hr_bpm") if ecg_good else ppg_f.get("hr_bpm")
        rmssd_best = ecg_f.get("ecg_rmssd_ms") if ecg_good else ppg_f.get("rmssd_ms")

        fv = FeatureVector(
            timestamp_s=now,
            hr_bpm=hr_best,
            spo2_pct=ppg_f.get("spo2_pct"),
            rmssd_ms=rmssd_best,
            sdnn_ms=ppg_f.get("sdnn_ms"),
            pnn50_pct=ppg_f.get("pnn50_pct"),
            ppg_pulse_amplitude=ppg_f.get("ppg_pulse_amplitude"),
            lux=self.last_lux,
            fsr_raw=self.last_sample.fsr_raw if self.last_sample else None,
            ecg_raw=self.last_sample.ecg_raw if self.last_sample else None,
            ecg_hr_bpm=ecg_f.get("ecg_hr_bpm"),
            ecg_rmssd_ms=ecg_f.get("ecg_rmssd_ms"),
            ecg_quality=ecg_f.get("ecg_quality") or 0.0,
            mic_rms=self.last_sample.mic_rms if self.last_sample else None,
            mic_pitch_hz=self.last_sample.mic_pitch_hz if self.last_sample else None,
            room_temp_c=self.last_sample.room_temp_c if self.last_sample else None,
            humidity_pct=self.last_sample.humidity_pct if self.last_sample else None,
            pressure_hpa=self.last_sample.pressure_hpa if self.last_sample else None,
            motion_index=imu_f["motion_index"],
            activity_level=imu_f["activity_level"],
            low_activity_risk=imu_f["low_activity_risk"],
            skin_temp_c=temp_f.get("skin_temp_c"),
            temp_slope_c_per_min=temp_f.get("temp_slope_c_per_min") or 0.0,
            gsr_tonic=gsr_f.get("gsr_tonic"),
            gsr_phasic_per_min=gsr_f.get("gsr_phasic_per_min") or 0.0,
        )
        fv.voice_vasc_score, _voice_note = self.voice_vasc.score(fv.mic_pitch_hz, fv.mic_rms)

        fv.signal_quality = float(np.mean([
            ppg_f.get("ppg_quality") or 0.0,
            max(fv.ecg_quality, 0.0),
            1.0 if fv.skin_temp_c is not None else 0.0,
            1.0 if fv.gsr_tonic is not None else 0.0,
            1.0 if fv.motion_index >= 0 else 0.0,
        ]))
        fv.baseline_completeness = min(1.0, (now - self.start_time) / (5 * 60.0))

        # Sleep estimate.
        import datetime as _dt
        dt = _dt.datetime.fromtimestamp(now)
        hour = dt.hour + dt.minute / 60.0
        sleep_f = self.sleep_model.estimate_epoch(fv, hour_of_day=hour)
        fv.sleep_probability = float(sleep_f["sleep_probability"])
        fv.deep_sleep_probability = float(sleep_f["deep_sleep_probability"])
        fv.rem_probability = float(sleep_f["rem_probability"])
        fv.sleep_status = str(sleep_f["sleep_status"])

        # Circadian placeholder improves as history grows. Full circadian analyzer can override.
        fv.circadian_stability_index = 50.0 + 20.0 * fv.baseline_completeness
        fv.circadian_stability_index = min(fv.circadian_stability_index, 70.0)
        fv.circadian_disruption = 100.0 - fv.circadian_stability_index
        fv.temperature_rhythm_disruption = 50.0 if len(self.temp.temp) < 3600 else 35.0

        # Stress (personalized by the calibrated baseline when available).
        stress_f = self.stress_model.estimate(fv, gsr_z=gsr_f.get("gsr_z") or 0.0, baseline=self.baseline)
        fv.acute_stress = stress_f["acute_stress"]
        fv.chronic_stress = stress_f["chronic_stress"]
        fv.autonomic_imbalance = stress_f["autonomic_imbalance"]
        fv.stress_index = stress_f["stress_index"]

        # Metabolic.
        metabolic = self.metabolic_model.estimate(fv, self.profile)
        fv.glucose_risk = metabolic["glucose_risk"]
        fv.insulin_resistance_probability = metabolic["insulin_resistance_probability"]
        fv.metabolic_syndrome_proxy = metabolic["metabolic_syndrome_proxy"]
        fv.inflammation_score = metabolic["inflammation_score"]

        # Feature completeness adjustment.
        c = completeness_score(fv.hr_bpm, fv.rmssd_ms, fv.skin_temp_c, fv.gsr_tonic, fv.spo2_pct)
        fv.signal_quality = 0.7 * fv.signal_quality + 0.3 * c

        self.last_feature = fv
        self.feature_history.append(fv)
        return fv

    def ppg_waveform(self, last_s: float = 20.0):
        return self.ppg.waveform(last_s=last_s)

    def history_arrays(self, attr: str, last_s: float = 180.0):
        if not self.feature_history:
            return np.array([]), np.array([])
        t = np.array([f.timestamp_s for f in self.feature_history])
        y = np.array([getattr(f, attr, np.nan) if getattr(f, attr, None) is not None else np.nan for f in self.feature_history], dtype=float)
        mask = t >= (t[-1] - last_s)
        return t[mask] - t[-1], y[mask]
