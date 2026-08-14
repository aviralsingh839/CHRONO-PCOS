# CHRONO-PCOS — Features/Additions Status

Status of every item on the project feature list, mapped to the code that
implements it. Status legend:

- ✅ **Implemented** — working code in this repository.
- 🆕 **New** — added in the v1.1.0 feature pack (model version `1.1.0`).
- ⚠️ **Partial** — exists but limited; see notes.
- 🛠️ **Hardware build** — a physical construction item (documented, not code).

> Educational risk estimation only — not a diagnostic medical device.

## Core software features

| # | Feature | Status | Where / notes |
|---|---------|--------|---------------|
| 1 | Personal baseline calibration | ✅ 🆕 | `src/features/baseline.py` (PersonalBaseline) + "Start Baseline Calibration" button (Tab 10) + hardware BASE button (D4). Calm-window gates: quality ≥ 0.5, motion < 0.15 g, stress < 60. |
| 2 | Personalized normal ranges | ✅ 🆕 | `BaselineProfile.ranges` (mean ± 2 SD, plausibility-clipped). Personalizes stress references (`src/models/stress_model.py`) and anomaly thresholds (`src/features/anomaly_detector.py`). |
| 3 | Multimodal sensor synchronization | ⚠️ | All sensors are packetized together on the Arduino and timestamped at arrival in Python (`SensorSample.timestamp_s` + Arduino `millis()`); no hardware sync pulse between independent sensors. |
| 4 | Automatic signal-quality scoring | ✅ | `src/utils/quality.py` (PPG quality: amplitude/saturation/motion), fused `FeatureVector.signal_quality` in `src/features/realtime_features.py`. |
| 5 | Motion-artifact detection | ✅ | `motion_index` (MPU6050) vs `MOTION_ARTIFACT_THRESHOLD` (0.25 g) flags `motion_artifact_rejected` in `src/signal_processing/ppg.py`. |
| 6 | Motion-artifact removal/rejection | ✅ 🆕 | During artifacts the beat-interval epoch is discarded (last good HR/HRV held) and quality is scaled ×0.35; `src/signal_processing/filters.py` provides DC-block/smoothing/detrend/RMS. |
| 7 | Missing-sensor handling | ✅ | Firmware status bitmask (`decode_status_flags`), `None`-guarded features, per-sensor rows on the diagnostics page. |
| 8 | Automatic sensor reconnection | ✅ 🆕 | `src/serial_io/arduino_reader.py`: exponential back-off reconnect loop (to 15 s) for serial; same in `src/serial_io/tcp_reader.py` for Wi-Fi. |
| 9 | Sensor-fusion confidence score | ✅ | Fused `signal_quality` (per-sensor quality + completeness) and risk confidence (data quality, baseline, CI width, hormone confidence, completeness). |
| 10 | Real-time anomaly detection | ✅ 🆕 | `src/features/anomaly_detector.py`: per-metric EWMA z-scores (9 metrics), warm-up 30 samples, per-metric 90 s cooldown, moderate/severe grading, low-quality suppression; alerts on Tab 07 + persisted in DB. |

## Chrono / temporal features

| # | Feature | Status | Where / notes |
|---|---------|--------|---------------|
| 11 | Circadian rhythm analysis | ✅ | `src/features/circadian_features.py` — cosinor fits + regularity; stability index shown on Tabs 01/06. |
| 12 | HR/HRV daily pattern analysis | ✅ 🆕 | Cosinor R² for `hr_bpm` (weight 0.20) and `rmssd_ms` (0.10) added to `CircadianMetrics`. |
| 13 | Skin-temperature rhythm analysis | ✅ | Cosinor R² for `skin_temp_c` (0.15). |
| 14 | Activity/rest rhythm analysis | ✅ | Hourly activity regularity (1 − CV/45, weight 0.20). |
| 15 | GSR/autonomic rhythm analysis | ✅ 🆕 | Cosinor R² for `gsr_tonic` (0.05) added. |
| 16 | Multi-day trend analysis | ✅ 🆕 | `src/features/trends.py` + `daily_summaries` table in `src/utils/local_db.py`; per-metric linear slopes. |
| 17 | 7-day physiological profile | ✅ 🆕 | `TrendAnalyzer.seven_day_profile()` + "Refresh Trends" panel (Tab 10). |
| 18 | Long-term personal trajectory | ✅ 🆕 | `TrendAnalyzer.long_term_trajectory()` over all recorded days. |
| 19 | Sleep/wake timing input | ✅ 🆕 | Bedtime/wake QTimeEdit inputs (control bar), persisted to `sleep_log`; nightly midpoint SD feeds sleep regularity (circadian CSI). |
| 20 | Menstrual-cycle phase input | ✅ | Cycle day/length inputs; `HormoneEstimator.phase()` (menses/follicular/ovulatory/luteal) adjusts hormone estimates. |

## AI / digital-twin features

| # | Feature | Status | Where / notes |
|---|---------|--------|---------------|
| 21 | Personalized risk-estimation model | ⚠️ | Risk engine personalizes inputs (personal baseline, BMI, cycle phase); it is not retrained per person. |
| 22 | Multimodal feature fusion | ✅ | `RiskEngine._risk_from_scores` fuses 10 domain scores with learned-style weights + interaction term. |
| 23 | Explainable AI | ✅ | Tab 07 "Explainable AI": natural-language explanation + top drivers. |
| 24 | Risk-contribution breakdown | ✅ | `RiskEngine._contributions` — every domain's weighted contribution, sorted. |
| 25 | Confidence/uncertainty estimation | ✅ | Bootstrap CI (n=250, seeded RNG) + confidence % on the gauge. |
| 26 | Individual-vs-population comparison | ✅ 🆕 | Hormone cards now show "Pop median X (▲ above / ▼ below / ≈ at)" from the offline prior DB. |
| 27 | Temporal-pattern detection | ✅ | Cosinor rhythm fits (circadian) + polyfit slopes (trends). |
| 28 | Anomaly detection | ✅ 🆕 | Same engine as #10. |
| 29 | Model version tracking | ✅ 🆕 | `MODEL_VERSION` (1.1.0) in `src/config.py`, shown in header + diagnostics, stored with every session in the DB. |
| 30 | Future self-learning model architecture | ⚠️ | Joblib model-loading hooks exist (stress, sleep, risk) + training scripts in `scripts/`; no online re-training. |

## Additional physiological inputs

| # | Input | Status | Where / notes |
|---|-------|--------|---------------|
| 31 | AD8232 ECG | ✅ | A2 + LO± D11/D12; `src/signal_processing/ecg.py`; ECG-first HR/HRV selection when ECG quality is good. |
| 32 | GSR electrodes | ✅ | A0; `src/signal_processing/gsr.py` (tonic/phasic/z). |
| 33 | MAX30102 PPG | ✅ | I2C; IR/red, HR, SpO₂, HRV, pulse amplitude. |
| 34 | Two DS18B20 temperature sensors | ✅ | D2 OneWire bus, `temp0`/`temp1` in the $CP2 packet. |
| 35 | MPU6050 motion sensor | ✅ | I2C; 6-axis with IMU bias calibration in firmware. |
| 36 | FSR finger-pressure correction | ✅ 🆕 | `pressure_correction()` in `src/utils/quality.py` scales PPG amplitude + quality outside the 150–850 ADC comfort band. |
| 37 | BH1750 ambient-light sensor | ✅ | I2C, optional; feeds light regularity + lux card. |
| 38 | BME280 environmental sensor | ✅ | I2C, optional; room temp/humidity/pressure in packet. |
| 39 | MAX4466 microphone / experimental signal | ✅ | A1; RMS + zero-crossing pitch → VoxVasc proxy (experimental). |
| 40 | Manual blood-pressure input | ✅ 🆕 | Systolic/diastolic inputs added to the control bar (profile fields existed; UI was missing). |
| 41 | Manual blood-glucose input | ✅ | Glucose value + context (fasting / 2hr post-meal / random). |
| 42 | Height/weight/BMI input | ✅ 🆕 | Height + weight inputs auto-compute BMI (`UserProfile.bmi_effective()`); manual BMI still possible. |
| 43 | Waist-circumference input | ✅ 🆕 | Waist input added; contributes a metabolic-risk add-on in `src/models/metabolic_model.py`. |

## Hardware / UI

| # | Item | Status | Where / notes |
|---|------|--------|---------------|
| 44 | Arduino Mega 2560 | ✅ | Full pin map in `arduino/chrono_pcos_mega_firmware/`; legacy UNO firmware also kept. |
| 45 | ESP8266 Wi-Fi | ✅ 🆕 | `arduino/chrono_pcos_esp8266_bridge/` (TCP bridge on port 8266) + `src/serial_io/tcp_reader.py` + `--tcp` CLI flag / `tcp:host:port` in the port box. Mega must run at 38400 baud with the bridge. |
| 46 | OLED display | ✅ | SSD1306 on Mega (optional, compile flag), live values + safety notice. |
| 47 | Green/yellow/red status LEDs | ✅ | D8/D9/D10; risk-state driven from Python (`LEDController`) + button/boot states in firmware. |
| 48 | Buzzer alerts | ✅ | D6; beeps on buttons, calibration, startup. |
| 49 | Physical mode button | ✅ | D3 — logged as an event + beep. |
| 50 | Baseline-calibration button | ✅ 🆕 | D4 — triggers the same calibration flow as the UI button. |
| 51 | Post-meal/event button | ✅ 🆕 | D5 — stores a marker with current glucose context + HR/stress/GSR snapshot. |
| 52 | Wrist sensor band | 🛠️ | Physical build — see `docs/wiring.md` / Tab 08. |
| 53 | Fingertip PPG holder | 🛠️ | Physical build — see `docs/wiring.md` / Tab 08. |
| 54 | Cable-management/enclosure | 🛠️ | Physical build — see `docs/wiring.md` / Tab 08. |

## Data & reliability

| # | Feature | Status | Where / notes |
|---|---------|--------|---------------|
| 55 | Local offline database | ✅ 🆕 | SQLite (`src/utils/local_db.py`, `data/chrono_pcos.db`): sessions, events, calibrations, daily summaries, feature snapshots, sleep log. Fully offline. |
| 56 | Automatic timestamping | ✅ | Python wall-clock + Arduino millis per sample. |
| 57 | Session recording | ✅ 🆕 | Auto-start on first sample + manual start/stop; stored with source + model version. |
| 58 | CSV export | ✅ 🆕 | Raw stream CSV (every 50th sample) + "Export Measurement History CSV" and "Export Event/Error Log CSV" buttons (Tab 10). |
| 59 | Sensor diagnostic page | ✅ 🆕 | Tab 09: 17 rows — link counters (packets/parse errors/reconnects/rate), each sensor's state + value + error flags, baseline, anomaly warm-up, DB, model version. |
| 60 | Calibration history | ✅ 🆕 | `calibrations` table + `data/personal_baseline.json`; latest baseline auto-restored at startup. |
| 61 | Measurement history | ✅ 🆕 | 10 s feature snapshots in DB; in-session 24 h in-memory history; Data & Logs tab. |
| 62 | Data-quality log | ✅ 🆕 | Quality warnings (sensor status, artifacts, low confidence) persist to the `events` table (WARN) and appear on Tab 07 + Tab 10. |
| 63 | Error/fault log | ✅ 🆕 | Parse/read errors, reconnects and anomalies persist to the `events` table (ERROR/WARN) — same viewer/export. |
| 64 | Automatic recovery after sensor disconnect | ✅ 🆕 | 8 s stall watchdog closes and reopens the link; exponential back-off; reconnect counters on Tab 09. |
| 65 | Demo/simulation mode | ✅ | `src/utils/demo_stream.py` (rest/stress/movement phases), clearly labelled as synthetic. |

## Verification

- Unit tests: `tests/` (27 tests — packet parser, risk engine, local DB, baseline, anomaly detector, trends, PPG artifacts/FSR, circadian rhythms).
  Run with: `python -m pytest tests/ -q`
- Headless GUI smoke test (offscreen platform) exercised session recording,
  risk estimation, baseline calibration flow, diagnostics, trends and exports.
