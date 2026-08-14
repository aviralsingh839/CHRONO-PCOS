# CHRONO-PCOS: Offline Chrono-Metabolic Digital Twin for PCOD/PCOS Risk Estimation

This repository contains a complete **Arduino + Python desktop dashboard** science-project implementation for **non-invasive PCOD/PCOS risk estimation** using multi-modal physiological signals.

> **Medical safety note:** This project is for education/research demonstration only. It **does not diagnose PCOD/PCOS**. PCOS diagnosis requires a clinician, accepted diagnostic criteria, lab/clinical assessment, and exclusion of other disorders. All hormone values shown by the dashboard are **Estimated Hormone Levels**, not measured hormone values.

## What it does

- Reads Arduino Mega/UNO sensor packets from:
  - MAX30102 / MAX3010x PPG: IR, red, HR, SpO₂ estimate, HRV, pulse amplitude
  - AD8232 ECG on Mega edition: more accurate beat timing / HRV
  - MPU6050: motion/activity/restlessness
  - DS18B20 x1/x2: wrist temperature and optional fingertip perfusion temperature
  - GSR: sympathetic arousal/stress
  - BH1750/VEML7700-style light: circadian exposure
  - BME280: room temperature/humidity/pressure artifact correction
  - FSR: finger-pressure correction for PPG amplitude
  - MAX4466 microphone: experimental VoxVasc voice proxy
  - manual glucometer/BP/anthropometric inputs in Python dashboard
- Computes:
  - heart rate, estimated SpO₂, HRV, motion index
  - acute stress, chronic stress, autonomic imbalance
  - sleep status, sleep efficiency, restlessness, REM/deep probability estimates
  - circadian rhythm stability index
  - metabolic/insulin resistance probability
  - estimated insulin, testosterone, LH, FSH, estrogen, progesterone, cortisol, AMH tendency
  - final PCOD/PCOS Risk % with confidence interval and explanations
- Runs fully offline with PySide6/PyQtGraph desktop UI.
- Includes a clearly labelled **demo simulator** if hardware is not connected.
- Includes a premium multi-tab interface:
  1. Overview
  2. Live Signals
  3. Hormone Twin
  4. Metabolic Challenge / MV-AST
  5. VoxVasc experimental voice module
  6. Sleep + Circadian
  7. Explainable AI
  8. Equipment + Protocol
  9. Sensor Diagnostics
  10. Data & Logs (sessions, calibration, 7-day profile, exports, event log)

## v1.1.0 feature pack

See [docs/features_status.md](docs/features_status.md) for the complete
65-item feature audit. Highlights added in v1.1.0 (`MODEL_VERSION = "1.1.0"`):

- **Personal baseline calibration** (UI button or hardware BASE button) and
  **personalized normal ranges** that tune the stress estimator and anomaly
  detector (features #1, #2, #50).
- **Real-time anomaly detection** with per-metric z-scores, severity grading,
  cooldowns, and personal-baseline thresholds (#10, #28).
- **Motion-artifact rejection** in PPG/HRV epochs and **FSR finger-pressure
  correction** of pulse amplitude (#6, #36).
- **HRV and GSR circadian rhythms** plus sleep/wake-timing regularity via
  nightly midpoint deviation (#12, #15, #19).
- **Multi-day trends, 7-day physiological profile, long-term personal
  trajectory** stored in a local offline SQLite database (#16, #17, #18, #55).
- **Offline SQLite database**: sessions, event/error & data-quality logs,
  calibration history, measurement snapshots, sleep log, daily summaries;
  CSV export buttons (#55–#63).
- **Automatic sensor reconnection** with a data-stall watchdog and
  back-off retries for USB serial and Wi-Fi links (#8, #64).
- **ESP8266 Wi-Fi bridge** (optional): flash
  `arduino/chrono_pcos_esp8266_bridge` and connect with `--tcp IP:8266`
  or `tcp:IP:8266` in the port box (#45). Set the Mega firmware
  `BAUD_RATE` to 38400 when using the bridge.
- **Sensor diagnostics page** (Tab 09) and **population-median comparison**
  on the hormone cards (#59, #26).
- **Model version tracking**: every recorded session stores the engine
  version (#29).

## Enhanced optional module

The uploaded PCOS-VoxVasc style metabolic-vascular challenge is included as a **safe educational module**, not a diagnostic OGTT. See:

```text
docs/enhanced_equipment_and_connections.md
```

Recommended extra modules are GSR, BH1750 light sensor, SSD1306 OLED, push buttons, optional MAX4466 microphone, and optional second DS18B20.

## Quick start

```bash
cd chrono_pcos_project
python -m venv .venv
# Windows:
# .venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate
pip install -r requirements.txt
python -m src.app --demo
```

To connect Arduino:

```bash
python -m src.app --port COM5
# or on Linux/macOS:
python -m src.app --port /dev/ttyACM0
# or over the optional ESP8266 Wi-Fi bridge:
python -m src.app --tcp 192.168.4.1:8266
```

Run the test suite (27 tests):

```bash
.venv/bin/python -m pytest tests/ -q
```

## Arduino setup

For Arduino Mega premium build, open:

```text
arduino/chrono_pcos_mega_firmware/chrono_pcos_mega_firmware.ino
```

For the older minimal UNO build, open:

```text
arduino/chrono_pcos_firmware/chrono_pcos_firmware.ino
```

Install Arduino libraries:

- SparkFun MAX3010x Pulse and Proximity Sensor Library
- Adafruit MPU6050
- Adafruit Unified Sensor
- OneWire
- DallasTemperature
- Optional: BH1750 library by Christopher Laws
- Optional for Mega premium: Adafruit SSD1306
- Optional for Mega premium: Adafruit GFX Library
- Optional for Mega premium: Adafruit BME280 Library
- Optional for Mega premium: Adafruit BusIO

Board: **Arduino Mega 2560 recommended** for the full premium build. UNO still works for the minimal build.  
Baud rate: **115200**

## Serial protocol

Mega firmware sends:

```text
$CP2,ms,ir,red,ax,ay,az,gx,gy,gz,temp0,temp1,gsr,micRaw,micRms,micPitch,ecg,fsr,lux,roomT,hum,press,buttons,status,crc
```

Legacy UNO firmware sends:

```text
$CP,ms,ir,red,ax,ay,az,gx,gy,gz,tempC,gsr,lux,status,crc
```

- `ax,ay,az` are in g.
- `gx,gy,gz` are in deg/s.
- `tempC` is skin temperature from DS18B20.
- `gsr` is raw analog value.
- `lux` is optional light sensor value; `-1` if not used.
- `status` is an error bitmask.
- `crc` is XOR of payload before the final comma.

## Important accuracy limitations

1. The project estimates risk, not diagnosis.
2. PPG-derived HRV is motion sensitive.
3. MAX30102 SpO₂ is educational unless calibrated.
4. Skin temperature is not core body temperature.
5. Sleep staging without EEG is approximate.
6. Hormone values are inferred with wide uncertainty; they are not blood/urine hormone tests.
7. AMH cannot be estimated accurately in real time; the dashboard reports only an AMH tendency.
8. Glucose readings must be manually entered with context.

## Offline hormone database mode

The app can use a local file:

```text
models/hormone_priors.json
```

This file can be generated from online public hormone databases before the exhibition. During the demo, the dashboard stays offline. Supported sources in the scripts/docs include NHANES sex-steroid hormone panels, mcPHASES menstrual hormone data, MMASH cortisol/melatonin data, and PCOS clinical datasets.

## Public datasets recommended for training/validation

Do not invent fake medical datasets. Download these datasets manually according to each repository's terms:

| Use | Dataset | Link |
|---|---|---|
| PCOS clinical risk | Polycystic Ovary Syndrome dataset | https://www.kaggle.com/datasets/prasoonkottarathil/polycystic-ovary-syndrome-pcos |
| Wearable stress | WESAD | https://archive.ics.uci.edu/dataset/465/wesad+wearable+stress+and+affect+detection |
| Sleep HR+ACC+EEG labels | PhysioNet BIDSleep | https://physionet.org/content/bidsleep-dataset/1.0.0/ |
| Sleep/circadian | MESA Sleep, NSRR | https://sleepdata.org/datasets/mesa |
| PPG/SpO₂/respiration | BIDMC PPG and Respiration | https://physionet.org/content/bidmc/1.0.0/ |
| Activity/sleep/cortisol/melatonin | MMASH | https://physionet.org/content/mmash/1.0.0/ |
| Menstrual hormone digital twin | mcPHASES | https://physionet.org/content/mcphases/ |
| Glucose/insulin | Pima Diabetes | https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/XFOZQR |
| Hormone priors | NHANES Sex Steroid Hormone Panel | https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/TST_L.htm |

## Folder structure

```text
arduino/      Arduino UNO firmware
docs/         Scientific model, wiring, validation notes
scripts/      Training and data-preparation scripts
src/          Python application source code
tests/        Basic unit tests
data/         Place downloaded public data here; not committed by default
models/       Trained .joblib model files; fallback equations work if empty
```

## Best demonstration strategy

For a science exhibition, collect at least:

- 5 minutes of calm baseline data
- 2 minutes of mental arithmetic stress task
- a manual glucose entry
- one overnight sleep recording if possible
- 3–7 days of bedtime/wake-time and resting HR/temperature trend if possible

If you cannot collect overnight data during the exhibition, use the demo mode to show how stored overnight data would appear, and clearly label it as **demo replay**, not participant data.
