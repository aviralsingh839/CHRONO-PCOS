"""Premium multi-tab PySide6 dashboard window."""
from __future__ import annotations

import time
from datetime import datetime

import pandas as pd
from PySide6.QtCore import QTime, QTimer, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
    QMainWindow,
)

from src.config import (
    DATA_DIR,
    DAILY_SUMMARY_INTERVAL_S,
    LOG_DIR,
    MODEL_VERSION,
    SERIAL_BAUD,
    SNAPSHOT_INTERVAL_S,
    UserProfile,
)
from src.data_models import FeatureVector, RiskResult, SensorSample
from src.features.anomaly_detector import AnomalyDetector, METRIC_LABELS
from src.features.baseline import PersonalBaseline
from src.features.circadian_features import CircadianAnalyzer
from src.features.realtime_features import RealtimeFeatureExtractor
from src.features.trends import TrendAnalyzer
from src.models.hormone_estimator import HormoneEstimator
from src.models.risk_engine import RiskEngine
from src.serial_io.arduino_reader import ArduinoReader
from src.serial_io.led_controller import LEDController
from src.serial_io.packet_parser import decode_status_flags
from src.serial_io.tcp_reader import TcpReader, parse_tcp_endpoint
from src.ui.circadian_clock import CircadianClockWidget
from src.ui.digital_twin import DigitalTwinWidget
from src.ui.explanation_panel import ExplanationPanel
from src.ui.gauges import GaugeWidget
from src.ui.hormone_panel import HormonePanel
from src.ui.live_plots import TimeSeriesPlot
from src.ui.metabolic_challenge import MetabolicChallengeWidget
from src.ui.radar_chart import RadarChartWidget
from src.ui.sleep_view import SleepViewWidget
from src.ui.vital_cards import VitalCard
from src.ui.voice_vasc_tab import VoiceVascTab
from src.utils.demo_stream import DemoSensorStream
from src.utils.local_db import LocalDB
from src.utils.storage import append_row_csv, save_dataframe


DARK_QSS = """
QWidget { background: #08111f; color: #e8eef6; font-family: Arial; font-size: 10pt; }
QGroupBox { background: #0c1728; border: 1px solid #24344d; border-radius: 12px; margin-top: 10px; padding: 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 6px; color: #9fd3ff; font-weight: bold; }
QFrame#VitalCard, QFrame#HormoneCard { background: #101d31; border: 1px solid #263a56; border-radius: 13px; }
QLabel#VitalValue { font-size: 18pt; font-weight: bold; color: #ffffff; }
QLabel#HormoneValue { font-size: 10pt; font-weight: bold; color: #ffffff; }
QLabel#HormoneTitle { color: #9fd3ff; font-weight: bold; }
QLabel#SmallMuted { color: #94a3b8; font-size: 8pt; }
QLabel#WarningText { color: #ffd166; font-weight: bold; }
QPushButton { background: #145c8c; border: 1px solid #287aad; border-radius: 8px; padding: 7px 12px; }
QPushButton:hover { background: #1d7fbd; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit { background: #101d31; border: 1px solid #263a56; border-radius: 7px; padding: 5px; }
QProgressBar { background: #16243a; border: 1px solid #263a56; border-radius: 6px; text-align: center; }
QProgressBar::chunk { background: #45aaf2; border-radius: 6px; }
QTabWidget::pane { border: 1px solid #24344d; border-radius: 10px; top: -1px; }
QTabBar::tab { background: #0c1728; border: 1px solid #24344d; padding: 10px 14px; margin: 2px; border-top-left-radius: 8px; border-top-right-radius: 8px; }
QTabBar::tab:selected { background: #145c8c; color: white; }
QTextEdit { background: #101d31; border: 1px solid #263a56; border-radius: 10px; padding: 8px; }
QTableWidget { background: #101d31; border: 1px solid #263a56; border-radius: 10px; gridline-color: #24344d; }
QHeaderView::section { background: #16243a; color: #9fd3ff; border: 1px solid #24344d; padding: 4px; }
"""


class MainWindow(QMainWindow):
    def __init__(self, start_demo: bool = False, port: str | None = None, tcp: str | None = None):
        super().__init__()
        self.setWindowTitle("CHRONO-PCOS Premium Dashboard — Educational Risk Estimation")
        self.resize(1540, 940)
        self.setStyleSheet(DARK_QSS)

        self.profile = UserProfile()
        self.extractor = RealtimeFeatureExtractor(self.profile)
        self.hormones = HormoneEstimator()
        self.risk_engine = RiskEngine()
        self.circadian = CircadianAnalyzer()
        self.led = LEDController()
        self.stream = None
        self.sample_count = 0
        self.last_sample: SensorSample | None = None
        self.last_result: RiskResult | None = None
        self.raw_log_path = LOG_DIR / "live_samples.csv"
        self._started_at = time.time()

        # Offline database, calibration, anomaly detection, trends.
        self.db = LocalDB()
        self.trends = TrendAnalyzer(self.db)
        self.baseline = PersonalBaseline()
        self.anomaly_detector = AnomalyDetector()
        self.session_id = None
        self.last_button_mask = 0
        self.sleep_times_set = False

        self._build_ui()

        # Restore a previous personal baseline if one was calibrated before.
        loaded = PersonalBaseline.load_json()
        if loaded is not None:
            self._apply_baseline(loaded, silent=True)

        self.feature_timer = QTimer(self)
        self.feature_timer.timeout.connect(self._update_features_and_ui)
        self.feature_timer.start(1000)

        self.circadian_timer = QTimer(self)
        self.circadian_timer.timeout.connect(self._update_circadian_from_history)
        self.circadian_timer.start(60_000)

        self.diag_timer = QTimer(self)
        self.diag_timer.timeout.connect(self._update_diagnostics)
        self.diag_timer.start(2000)

        self.snapshot_timer = QTimer(self)
        self.snapshot_timer.timeout.connect(self._store_snapshot)
        self.snapshot_timer.start(int(SNAPSHOT_INTERVAL_S * 1000))

        self.daily_timer = QTimer(self)
        self.daily_timer.timeout.connect(self._store_daily_summary)
        self.daily_timer.start(int(DAILY_SUMMARY_INTERVAL_S * 1000))

        self.log_timer = QTimer(self)
        self.log_timer.timeout.connect(self._refresh_event_log)
        self.log_timer.start(10_000)

        self._refresh_event_log()
        self._refresh_trend_view()

        if start_demo:
            self.start_demo()
        elif tcp:
            self.port_combo.setEditText(f"tcp:{tcp}")
            self.connect_serial()
        elif port:
            self.port_combo.setEditText(port)
            self.connect_serial()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)
        self.setCentralWidget(central)

        header = QHBoxLayout()
        title = QLabel("CHRONO-PCOS Digital Twin")
        title.setStyleSheet("font-size: 22pt; font-weight: bold; color: #9fd3ff;")
        subtitle = QLabel(
            f"Multi-modal physiology • estimated hormones • explainable risk • offline • model v{MODEL_VERSION}"
        )
        subtitle.setStyleSheet("color: #94a3b8;")
        title_box = QVBoxLayout(); title_box.addWidget(title); title_box.addWidget(subtitle)
        self.status_label = QLabel("Disconnected")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.status_label.setStyleSheet("font-size: 11pt; color: #7bed9f;")
        header.addLayout(title_box, 3)
        header.addWidget(self.status_label, 1)
        root.addLayout(header)

        root.addWidget(self._make_controls())

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_overview_tab()
        self._build_live_tab()
        self._build_hormone_tab()
        self._build_challenge_tab()
        self._build_voice_vasc_tab()
        self._build_sleep_circadian_tab()
        self._build_explain_tab()
        self._build_protocol_tab()
        self._build_diagnostics_tab()
        self._build_data_tab()

    def _make_controls(self) -> QGroupBox:
        box = QGroupBox("Connection + participant inputs")
        layout = QVBoxLayout(box)

        row1 = QHBoxLayout()
        self.port_combo = QComboBox(); self.port_combo.setEditable(True); self.refresh_ports()
        self.port_combo.setPlaceholderText("COM5, /dev/ttyACM0, or tcp:192.168.4.1:8266")
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_ports)
        connect_btn = QPushButton("Connect Arduino")
        connect_btn.clicked.connect(self.connect_serial)
        demo_btn = QPushButton("Demo Mode")
        demo_btn.clicked.connect(self.start_demo)
        stop_btn = QPushButton("Stop")
        stop_btn.clicked.connect(self.stop_stream)
        row1.addWidget(QLabel("Port")); row1.addWidget(self.port_combo, 1)
        row1.addWidget(refresh_btn); row1.addWidget(connect_btn); row1.addWidget(demo_btn); row1.addWidget(stop_btn)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.age_spin = QDoubleSpinBox(); self.age_spin.setRange(10, 60); self.age_spin.setValue(17); self.age_spin.setSuffix(" y")
        self.height_spin = QDoubleSpinBox(); self.height_spin.setRange(100, 220); self.height_spin.setDecimals(1); self.height_spin.setSpecialValueText("none"); self.height_spin.setSuffix(" cm")
        self.weight_spin = QDoubleSpinBox(); self.weight_spin.setRange(25, 200); self.weight_spin.setDecimals(1); self.weight_spin.setSpecialValueText("none"); self.weight_spin.setSuffix(" kg")
        self.bmi_spin = QDoubleSpinBox(); self.bmi_spin.setRange(10, 60); self.bmi_spin.setValue(23); self.bmi_spin.setDecimals(1)
        self.waist_spin = QDoubleSpinBox(); self.waist_spin.setRange(0, 200); self.waist_spin.setDecimals(1); self.waist_spin.setSpecialValueText("none"); self.waist_spin.setSuffix(" cm")
        self.bp_sys_spin = QSpinBox(); self.bp_sys_spin.setRange(0, 300); self.bp_sys_spin.setSpecialValueText("none"); self.bp_sys_spin.setSuffix(" mmHg")
        self.bp_dia_spin = QSpinBox(); self.bp_dia_spin.setRange(0, 200); self.bp_dia_spin.setSpecialValueText("none"); self.bp_dia_spin.setSuffix(" mmHg")
        self.cycle_spin = QSpinBox(); self.cycle_spin.setRange(0, 120); self.cycle_spin.setValue(0); self.cycle_spin.setSpecialValueText("unknown")
        self.length_spin = QSpinBox(); self.length_spin.setRange(0, 120); self.length_spin.setValue(0); self.length_spin.setSpecialValueText("unknown")
        self.glucose_spin = QDoubleSpinBox(); self.glucose_spin.setRange(0, 500); self.glucose_spin.setValue(0); self.glucose_spin.setSpecialValueText("none"); self.glucose_spin.setSuffix(" mg/dL")
        self.glucose_context = QComboBox(); self.glucose_context.addItems(["unknown", "fasting", "2hr post-meal", "random"])
        self.bed_time = QTimeEdit(); self.bed_time.setDisplayFormat("HH:mm"); self.bed_time.setTime(QTime.fromString("23:00", "HH:mm"))
        self.wake_time = QTimeEdit(); self.wake_time.setDisplayFormat("HH:mm"); self.wake_time.setTime(QTime.fromString("07:00", "HH:mm"))

        for w in [self.age_spin, self.height_spin, self.weight_spin, self.bmi_spin, self.waist_spin,
                  self.bp_sys_spin, self.bp_dia_spin, self.cycle_spin, self.length_spin, self.glucose_spin]:
            w.valueChanged.connect(self._profile_changed)
        self.glucose_context.currentTextChanged.connect(self._profile_changed)
        self.bed_time.timeChanged.connect(self._sleep_time_changed)
        self.wake_time.timeChanged.connect(self._sleep_time_changed)

        row2.addWidget(QLabel("Age")); row2.addWidget(self.age_spin)
        row2.addWidget(QLabel("H")); row2.addWidget(self.height_spin)
        row2.addWidget(QLabel("W")); row2.addWidget(self.weight_spin)
        row2.addWidget(QLabel("BMI")); row2.addWidget(self.bmi_spin)
        row2.addWidget(QLabel("Waist")); row2.addWidget(self.waist_spin)
        row2.addWidget(QLabel("BP")); row2.addWidget(self.bp_sys_spin); row2.addWidget(QLabel("/")); row2.addWidget(self.bp_dia_spin)
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        row3.addWidget(QLabel("Cycle day")); row3.addWidget(self.cycle_spin)
        row3.addWidget(QLabel("Length")); row3.addWidget(self.length_spin)
        row3.addWidget(QLabel("Glucose")); row3.addWidget(self.glucose_spin)
        row3.addWidget(self.glucose_context)
        row3.addSpacing(18)
        row3.addWidget(QLabel("Bedtime")); row3.addWidget(self.bed_time)
        row3.addWidget(QLabel("Wake")); row3.addWidget(self.wake_time)
        row3.addStretch(1)
        layout.addLayout(row3)
        return box

    def _build_overview_tab(self):
        tab = QWidget(); root = QGridLayout(tab)
        root.setSpacing(12)
        self.risk_gauge = GaugeWidget("Estimated PCOD/PCOS Risk")
        root.addWidget(self.risk_gauge, 0, 0, 2, 1)

        vitals_box = QGroupBox("Live Biomedical Cards")
        vg = QGridLayout(vitals_box)
        self.cards = {
            "hr": VitalCard("Heart Rate", "bpm"),
            "spo2": VitalCard("SpO₂ Estimate", "%"),
            "temp": VitalCard("Skin Temp", "°C"),
            "activity": VitalCard("Activity", "%"),
            "motion": VitalCard("Motion Index", ""),
            "stress": VitalCard("Stress Index", "%"),
            "glucose": VitalCard("Blood Glucose", "mg/dL"),
            "sleep": VitalCard("Sleep Status", ""),
            "circadian": VitalCard("Circadian Stability", "%"),
            "metabolic": VitalCard("IR Probability", "%"),
            "quality": VitalCard("Signal Quality", "%"),
            "lux": VitalCard("Light", "lux"),
            "ecgq": VitalCard("ECG Quality", "%"),
            "voice": VitalCard("VoxVasc Proxy", "%"),
            "mv": VitalCard("MV Challenge", "%"),
            "fsr": VitalCard("Finger Pressure", "raw"),
        }
        for i, card in enumerate(self.cards.values()):
            vg.addWidget(card, i // 4, i % 4)
        root.addWidget(vitals_box, 0, 1, 1, 3)

        self.digital_twin = DigitalTwinWidget()
        twin_box = QGroupBox("Digital Twin Flow")
        tb = QVBoxLayout(twin_box); tb.addWidget(self.digital_twin)
        root.addWidget(twin_box, 1, 1, 1, 2)

        self.radar = RadarChartWidget()
        radar_box = QGroupBox("Risk Fingerprint")
        rb = QVBoxLayout(radar_box); rb.addWidget(self.radar)
        root.addWidget(radar_box, 1, 3, 1, 1)
        self.tabs.addTab(tab, "01 Overview")

    def _build_live_tab(self):
        tab = QWidget(); layout = QGridLayout(tab); layout.setSpacing(12)
        self.ppg_plot = TimeSeriesPlot("PPG waveform", "a.u.", "#45aaf2")
        self.hr_plot = TimeSeriesPlot("Heart Rate", "bpm", "#7bed9f")
        self.hrv_plot = TimeSeriesPlot("RMSSD HRV", "ms", "#ffdd59")
        self.gsr_plot = TimeSeriesPlot("GSR tonic", "raw", "#ff6bcb")
        self.temp_plot = TimeSeriesPlot("Skin Temperature", "°C", "#ff8c42")
        self.stress_plot = TimeSeriesPlot("Stress Index", "%", "#ff4d4d")
        plots = [self.ppg_plot, self.hr_plot, self.hrv_plot, self.gsr_plot, self.temp_plot, self.stress_plot]
        for i, p in enumerate(plots):
            layout.addWidget(p, i // 2, i % 2)
        self.tabs.addTab(tab, "02 Live Signals")

    def _build_hormone_tab(self):
        tab = QWidget(); layout = QHBoxLayout(tab)
        hormone_box = QGroupBox("Estimated Hormone Levels — clearly not measured")
        hb = QVBoxLayout(hormone_box)
        self.hormone_panel = HormonePanel()
        hb.addWidget(self.hormone_panel)
        note = QLabel(
            "These values are a digital-twin estimate from physiology, glucose, cycle phase and "
            "uncertainty models. They are not blood/urine hormone tests. Population medians come "
            "from the offline prior database (individual-vs-population comparison)."
        )
        note.setObjectName("WarningText"); note.setWordWrap(True); hb.addWidget(note)
        layout.addWidget(hormone_box, 2)
        pathway = QTextEdit(); pathway.setReadOnly(True)
        pathway.setText(
            "Digital Hormone Twin pathway:\n\n"
            "Current physiology → stress/autonomic state → metabolic state → endocrine tendency → risk estimate\n\n"
            "Most reliable estimates: insulin tendency, cortisol tendency.\n"
            "Low-confidence estimates: testosterone, LH, FSH, estrogen, progesterone, AMH.\n\n"
            "The dashboard intentionally shows confidence intervals so judges understand scientific uncertainty."
        )
        layout.addWidget(pathway, 1)
        self.tabs.addTab(tab, "03 Hormone Twin")

    def _build_challenge_tab(self):
        self.challenge_widget = MetabolicChallengeWidget()
        self.tabs.addTab(self.challenge_widget, "04 Metabolic Challenge")

    def _build_voice_vasc_tab(self):
        self.voice_vasc_tab = VoiceVascTab()
        self.tabs.addTab(self.voice_vasc_tab, "05 VoxVasc")

    def _build_sleep_circadian_tab(self):
        tab = QWidget(); layout = QHBoxLayout(tab); layout.setSpacing(12)
        self.sleep_view = SleepViewWidget()
        clock_box = QGroupBox("Circadian Clock")
        cb = QVBoxLayout(clock_box)
        self.clock = CircadianClockWidget(); cb.addWidget(self.clock)
        explain = QLabel(
            "CSI uses HR rhythm, HRV rhythm, temperature rhythm, GSR rhythm, activity rhythm, "
            "sleep timing and optional light exposure."
        )
        explain.setWordWrap(True); explain.setObjectName("SmallMuted"); cb.addWidget(explain)
        layout.addWidget(self.sleep_view, 3)
        layout.addWidget(clock_box, 1)
        self.tabs.addTab(tab, "06 Sleep + Circadian")

    def _build_explain_tab(self):
        tab = QWidget(); layout = QHBoxLayout(tab); layout.setSpacing(12)
        self.explanation = ExplanationPanel()
        self.alert_text = QTextEdit(); self.alert_text.setReadOnly(True)
        self.alert_text.setPlaceholderText("Alerts, sensor errors, and data-quality warnings appear here.")
        layout.addWidget(self.explanation, 2)
        layout.addWidget(self.alert_text, 1)
        self.tabs.addTab(tab, "07 Explainable AI")

    def _build_protocol_tab(self):
        tab = QWidget(); layout = QVBoxLayout(tab)
        txt = QTextEdit(); txt.setReadOnly(True)
        txt.setText(
            "Recommended optional equipment and connections:\n\n"
            "1) GSR sensor: VCC→5V, GND→GND, AO→A0.\n"
            "2) MAX4466 microphone for VoxVasc proxy: VCC→5V, GND→GND, OUT→A1. Experimental only.\n"
            "3) AD8232 ECG: 3.3V→3.3V, GND→GND, OUTPUT→A2, LO+→D11, LO-→D12. Use only on battery-powered laptop.\n"
            "4) FSR pressure: 5V→FSR→A3→10kΩ→GND. Corrects PPG pressure artifacts.\n"
            "5) SSD1306 OLED on Mega: VCC→5V, GND→GND, SDA→20, SCL→21. I2C address usually 0x3C.\n"
            "6) BH1750/VEML7700 light sensor on Mega: VCC→3.3/5V, GND→GND, SDA→20, SCL→21.\n"
            "7) BME280: VCC→3.3/5V, GND→GND, SDA→20, SCL→21.\n"
            "8) Push buttons: one side→D3/D4/D5, other side→GND, use INPUT_PULLUP.\n"
            "   MODE (D3) = mode, BASE (D4) = start baseline calibration, POST (D5) = post-meal/event marker.\n"
            "9) Second DS18B20: connect in parallel on D2 OneWire bus with same 4.7k pull-up. Use one at wrist and one at fingertip.\n"
            "10) Optional digital BP monitor: enter BP manually; do not wire a medical BP cuff to Arduino.\n"
            "11) Optional ESP8266 Wi-Fi bridge: flash arduino/chrono_pcos_esp8266_bridge, set the Mega to "
            "38400 baud, then connect with tcp:192.168.4.1:8266 in the port box.\n\n"
            "Safety protocol:\n"
            "• Do not claim diagnosis.\n"
            "• Do not do a 75g glucose challenge on visitors. Use normal snack data or pre-recorded/volunteer data with consent.\n"
            "• Avoid finger-prick demonstration unless allowed by school safety rules.\n"
            "• Keep the laptop on battery if using body-connected electrodes.\n"
        )
        layout.addWidget(txt)
        self.tabs.addTab(tab, "08 Equipment + Protocol")

    def _build_diagnostics_tab(self):
        tab = QWidget(); layout = QVBoxLayout(tab); layout.setSpacing(10)
        title = QLabel("Sensor diagnostic page — live per-sensor state, quality, and error flags")
        title.setObjectName("SmallMuted")
        layout.addWidget(title)
        self.diag_table = QTableWidget()
        self.diag_table.setColumnCount(3)
        self.diag_table.setHorizontalHeaderLabels(["Component", "State", "Details"])
        self.diag_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.diag_table.verticalHeader().setVisible(False)
        self.diag_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.diag_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.diag_rows = [
            "link", "ppg", "ecg", "gsr", "temp0", "temp1", "imu",
            "light", "env", "mic", "fsr", "oled", "buttons",
            "baseline", "anomaly", "db", "model",
        ]
        self.diag_table.setRowCount(len(self.diag_rows))
        layout.addWidget(self.diag_table, 1)
        self.tabs.addTab(tab, "09 Sensor Diagnostics")

    def _build_data_tab(self):
        tab = QWidget(); layout = QHBoxLayout(tab); layout.setSpacing(12)

        left = QVBoxLayout()
        session_box = QGroupBox("Session recording")
        sb = QVBoxLayout(session_box)
        self.session_label = QLabel("Not recording yet")
        self.session_btn = QPushButton("Start Session")
        self.session_btn.clicked.connect(self.toggle_session)
        sb.addWidget(self.session_label)
        sb.addWidget(self.session_btn)
        left.addWidget(session_box)

        baseline_box = QGroupBox("Personal baseline calibration")
        bb = QVBoxLayout(baseline_box)
        self.baseline_progress = QProgressBar()
        self.baseline_progress.setRange(0, 100)
        self.baseline_progress.setValue(0)
        self.baseline_btn = QPushButton("Start Baseline Calibration (90 s)")
        self.baseline_btn.clicked.connect(lambda: self.start_baseline_calibration("UI button"))
        self.baseline_label = QLabel("No personal baseline yet — defaults are used.")
        self.baseline_label.setWordWrap(True)
        self.baseline_label.setObjectName("SmallMuted")
        bb.addWidget(self.baseline_progress)
        bb.addWidget(self.baseline_btn)
        bb.addWidget(self.baseline_label)
        left.addWidget(baseline_box)

        export_box = QGroupBox("Export")
        eb = QVBoxLayout(export_box)
        export_feat_btn = QPushButton("Export Measurement History CSV")
        export_feat_btn.clicked.connect(self.export_feature_csv)
        export_ev_btn = QPushButton("Export Event/Error Log CSV")
        export_ev_btn.clicked.connect(self.export_event_log)
        self.db_label = QLabel("")
        self.db_label.setObjectName("SmallMuted"); self.db_label.setWordWrap(True)
        eb.addWidget(export_feat_btn)
        eb.addWidget(export_ev_btn)
        eb.addWidget(self.db_label)
        left.addWidget(export_box)
        left.addStretch(1)

        trend_box = QGroupBox("7-day profile & personal trajectory")
        tb = QVBoxLayout(trend_box)
        refresh_trend_btn = QPushButton("Refresh Trends")
        refresh_trend_btn.clicked.connect(self._refresh_trend_view)
        self.trend_text = QTextEdit(); self.trend_text.setReadOnly(True)
        tb.addWidget(refresh_trend_btn)
        tb.addWidget(self.trend_text, 1)
        left.addWidget(trend_box, 1)

        right = QVBoxLayout()
        log_box = QGroupBox("Measurement history / data-quality log / error & fault log")
        lb = QVBoxLayout(log_box)
        refresh_log_btn = QPushButton("Refresh Log")
        refresh_log_btn.clicked.connect(self._refresh_event_log)
        self.event_text = QTextEdit(); self.event_text.setReadOnly(True)
        lb.addWidget(refresh_log_btn)
        lb.addWidget(self.event_text, 1)
        right.addWidget(log_box, 1)

        layout.addLayout(left, 1)
        layout.addLayout(right, 1)
        self.tabs.addTab(tab, "10 Data & Logs")

    # --------------------------------------------------------------- control
    def refresh_ports(self):
        current = self.port_combo.currentText() if hasattr(self, "port_combo") else ""
        if not hasattr(self, "port_combo"):
            return
        self.port_combo.clear()
        self.port_combo.addItems(ArduinoReader.available_ports())
        if current:
            self.port_combo.setEditText(current)

    def _profile_changed(self, *args):
        height = self.height_spin.value() if self.height_spin.value() > 0 else None
        weight = self.weight_spin.value() if self.weight_spin.value() > 0 else None
        bmi = None
        if height and weight:
            m = height / 100.0
            bmi = round(weight / (m * m), 1)
            # Mirror the computed BMI into the spin box without recursion.
            self.bmi_spin.blockSignals(True)
            self.bmi_spin.setValue(bmi)
            self.bmi_spin.blockSignals(False)
        elif self.bmi_spin.value() > 0:
            bmi = self.bmi_spin.value()
        self.profile = UserProfile(
            age_years=float(self.age_spin.value()),
            height_cm=height,
            weight_kg=weight,
            bmi=bmi,
            waist_cm=self.waist_spin.value() if self.waist_spin.value() > 0 else None,
            systolic_bp=self.bp_sys_spin.value() if self.bp_sys_spin.value() > 0 else None,
            diastolic_bp=self.bp_dia_spin.value() if self.bp_dia_spin.value() > 0 else None,
            cycle_day=int(self.cycle_spin.value()) if self.cycle_spin.value() > 0 else None,
            usual_cycle_length_days=int(self.length_spin.value()) if self.length_spin.value() > 0 else None,
            glucose_mg_dl=float(self.glucose_spin.value()) if self.glucose_spin.value() > 0 else None,
            glucose_context=self.glucose_context.currentText(),
            bedtime_h=self._bed_h() if self.sleep_times_set else None,
            wake_h=self._wake_h() if self.sleep_times_set else None,
        )
        self.extractor.set_profile(self.profile)

    def _sleep_time_changed(self, *args):
        self.sleep_times_set = True
        self._profile_changed()
        # Persist the sleep/wake timing input for circadian regularity (#19).
        today = datetime.now().strftime("%Y-%m-%d")
        self.db.save_sleep_window(today, self._bed_h(), self._wake_h())
        self.db.log_event(
            f"Sleep/wake timing input updated: bed {self._bed_h():.2f}h, wake {self._wake_h():.2f}h",
            category="input",
            session_id=self.session_id,
        )

    def _bed_h(self) -> float:
        t = self.bed_time.time()
        return t.hour() + t.minute() / 60.0

    def _wake_h(self) -> float:
        t = self.wake_time.time()
        return t.hour() + t.minute() / 60.0

    def connect_serial(self):
        self.stop_stream()
        text = self.port_combo.currentText().strip()
        if not text:
            self._alert("Choose a serial port or tcp:host:port first.")
            return
        endpoint = parse_tcp_endpoint(text)
        if endpoint is not None:
            host, port = endpoint
            self.stream = TcpReader(host=host, port=port, require_crc=True)
        else:
            self.stream = ArduinoReader(port=text, baud=SERIAL_BAUD, require_crc=True)
        self.stream.sample_received.connect(self._on_sample)
        self.stream.error_received.connect(self._alert)
        self.stream.state_changed.connect(self.status_label.setText)
        self.led.set_writer(self.stream.write_command)
        self.stream.start()

    def start_demo(self):
        self.stop_stream()
        self.stream = DemoSensorStream()
        self.stream.sample_received.connect(self._on_sample)
        self.stream.error_received.connect(self._alert)
        self.stream.state_changed.connect(self.status_label.setText)
        self.led.set_writer(self.stream.write_command)
        self.stream.start()
        self._alert("Demo stream is synthetic for UI testing only. Do not use it as a dataset.")

    def stop_stream(self):
        if self.stream is not None:
            try:
                self.stream.stop()
            except Exception:
                pass
            self.stream = None
        if hasattr(self, "status_label"):
            self.status_label.setText("Stopped")

    # ------------------------------------------------- sessions / storage
    def _ensure_session(self, source: str) -> None:
        if self.session_id is not None:
            return
        self.session_id = self.db.start_session(source=source, model_version=MODEL_VERSION)
        self.db.log_event(f"Session started (source={source}, model v{MODEL_VERSION})", category="session", session_id=self.session_id)
        self.session_label.setText(f"Recording — session #{self.session_id} ({source})")
        self.session_btn.setText("Stop Session")

    def toggle_session(self):
        if self.session_id is None:
            self._ensure_session("manual")
        else:
            self.db.end_session(self.session_id)
            self.db.log_event("Session stopped", category="session", session_id=self.session_id)
            self.session_label.setText("Session stopped (recorded)")
            self.session_btn.setText("Start Session")
            self.session_id = None

    def _store_snapshot(self):
        if self.session_id is None or self.extractor.last_feature is None:
            return
        try:
            self.db.append_feature_snapshot(self.extractor.last_feature.as_dict(), session_id=self.session_id)
        except Exception as exc:
            self._alert(f"Snapshot storage failed: {exc}")

    def _store_daily_summary(self):
        summary = self.trends.record_today(self.extractor.feature_history)
        if summary:
            self.db.log_event(
                f"Daily summary recorded ({summary.get('n_features', 0):.0f} features)",
                category="data",
                session_id=self.session_id,
            )

    def export_feature_csv(self):
        default_path = str(DATA_DIR / "chrono_pcos_features.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Export measurement history", default_path, "CSV (*.csv)")
        if not path:
            return
        rows = self.db.feature_snapshots()
        if not rows:
            rows = [f.as_dict() for f in self.extractor.feature_history]
        if not rows:
            self._alert("No measurement history to export yet.")
            return
        save_dataframe(path, pd.DataFrame(rows))
        self._alert(f"Exported {len(rows)} measurement rows to {path}")

    def export_event_log(self):
        default_path = str(DATA_DIR / "chrono_pcos_events.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Export event/error log", default_path, "CSV (*.csv)")
        if not path:
            return
        self.db.export_events_csv(path)
        self._alert(f"Event log exported to {path}")

    # ------------------------------------------------- baseline calibration
    def start_baseline_calibration(self, trigger: str = "UI button") -> None:
        if self.baseline.is_capturing():
            return
        if self.session_id is None and self.last_sample is not None:
            self._ensure_session(getattr(self.last_sample, "source", "unknown"))
        self.baseline.start()
        self.baseline_progress.setValue(0)
        self.baseline_btn.setEnabled(False)
        self._alert(
            "Baseline calibration started — sit still with sensors on for ~90 s. "
            f"(trigger: {trigger})"
        )
        self.db.log_event(
            f"Baseline calibration started (trigger: {trigger})",
            category="calibration",
            session_id=self.session_id,
        )

    def _tick_baseline(self, fv: FeatureVector) -> None:
        if not self.baseline.is_capturing():
            return
        self.baseline_progress.setValue(int(self.baseline.progress_pct()))
        result = self.baseline.add(fv)
        if result is not None:
            self._apply_baseline(result, silent=False)

    def _apply_baseline(self, result, silent: bool = False) -> None:
        self.baseline.last_result = result
        self.extractor.set_baseline(result)
        self.anomaly_detector.set_baseline(result)
        self.baseline_btn.setEnabled(True)
        self.baseline_progress.setValue(100)
        try:
            saved = self.baseline.save_json()
        except Exception as exc:
            saved = None
            self._alert(f"Could not save baseline JSON: {exc}")
        self.db.save_calibration(result.to_dict(), session_id=self.session_id)
        names = ", ".join(f"{k} {v['mean']:.1f}{v['unit']}" for k, v in sorted(result.ranges.items()))
        text = (
            f"Personal baseline ready ({result.duration_s:.0f}s, quality {result.quality:.2f}).\n"
            f"Personalized normal ranges:\n{names}"
        )
        self.baseline_label.setText(text)
        if not silent:
            self._alert("Personal baseline calibrated — personalized normal ranges now active.")
        self.db.log_event(
            f"Baseline calibration completed: {result.duration_s:.0f}s, quality {result.quality:.2f}",
            category="calibration",
            session_id=self.session_id,
            data=result.to_dict(),
        )

    # ------------------------------------------------- hardware buttons (#49/#50/#51)
    def _handle_buttons(self, sample: SensorSample) -> None:
        if not sample.buttons:
            self.last_button_mask = 0
            return
        rising = sample.buttons & ~self.last_button_mask
        self.last_button_mask = sample.buttons
        if rising & 1:  # MODE
            self.led.beep()
            self._alert("Mode button pressed (D3).")
            self.db.log_event("Mode button pressed", category="button", session_id=self.session_id)
        if rising & 2:  # BASE -> baseline calibration
            self.led.beep()
            self.start_baseline_calibration(trigger="hardware baseline button")
        if rising & 4:  # POST -> post-meal/event marker
            self.led.beep()
            self._post_meal_marker()

    def _post_meal_marker(self) -> None:
        fv = self.extractor.last_feature
        ctx = self.glucose_context.currentText()
        glucose = self.profile.glucose_mg_dl
        data = {
            "glucose_mg_dl": glucose,
            "glucose_context": ctx,
            "hr_bpm": fv.hr_bpm,
            "stress_index": round(fv.stress_index, 1),
            "gsr_tonic": fv.gsr_tonic,
        }
        self.db.log_event(
            f"Post-meal/event marker (glucose context: {ctx}, value: {glucose} mg/dL)",
            category="event",
            session_id=self.session_id,
            data=data,
        )
        self._alert(
            f"Post-meal/event marker recorded. Current glucose context: {ctx}"
            + (f" ({glucose:.0f} mg/dL)." if glucose else ". Enter the post-meal glucose value if available.")
        )

    # --------------------------------------------------------------- updates
    def _on_sample(self, sample: SensorSample):
        self.last_sample = sample
        self.sample_count += 1
        self._ensure_session(getattr(sample, "source", "unknown"))
        self.extractor.add_sample(sample)
        self._handle_buttons(sample)
        if self.sample_count % 50 == 0:
            append_row_csv(self.raw_log_path, sample.__dict__)
        if sample.status:
            message = "Sensor status: " + ", ".join(decode_status_flags(sample.status))
            self._alert(message)
            self.db.log_event(message, level="WARN", category="sensor", session_id=self.session_id)

    def _update_features_and_ui(self):
        fv = self.extractor.compute()
        self._update_vital_cards(fv)
        self._update_plots(fv)
        self._update_risk(fv)
        self.challenge_widget.set_current_feature(fv)
        self.voice_vasc_tab.update_live(fv.mic_pitch_hz, fv.mic_rms)
        self._tick_baseline(fv)

        # Real-time anomaly detection (#10, #28).
        for ev in self.anomaly_detector.update(fv):
            level = "ERROR" if ev.severity == "severe" else "WARN"
            self._alert(ev.message)
            self.db.log_event(ev.message, level=level, category="anomaly", session_id=self.session_id, data=ev.to_dict())

    def _update_vital_cards(self, fv: FeatureVector):
        self.cards["hr"].set_value(fv.hr_bpm, decimals=0)
        self.cards["spo2"].set_value(fv.spo2_pct, "educational", decimals=1)
        self.cards["temp"].set_value(fv.skin_temp_c, decimals=2)
        self.cards["activity"].set_value(fv.activity_level, decimals=0)
        self.cards["motion"].set_value(fv.motion_index, decimals=3)
        self.cards["stress"].set_value(fv.stress_index, decimals=0)
        self.cards["glucose"].set_value(self.profile.glucose_mg_dl, self.profile.glucose_context, decimals=0)
        self.cards["sleep"].set_value(fv.sleep_status, f"P={fv.sleep_probability:.0f}%")
        self.cards["circadian"].set_value(fv.circadian_stability_index, decimals=0)
        self.cards["metabolic"].set_value(fv.insulin_resistance_probability, decimals=0)
        self.cards["quality"].set_value(fv.signal_quality * 100.0, decimals=0)
        self.cards["lux"].set_value(fv.lux, decimals=0)
        self.cards["ecgq"].set_value(fv.ecg_quality * 100.0, decimals=0)
        self.cards["voice"].set_value(fv.voice_vasc_score, "experimental", decimals=0)
        self.cards["mv"].set_value(getattr(self.challenge_widget, "mv_risk", 0.0), decimals=0)
        self.cards["fsr"].set_value(fv.fsr_raw, decimals=0)

        self.cards["stress"].set_color_state("red" if fv.stress_index > 70 else "yellow" if fv.stress_index > 45 else "green")
        self.cards["sleep"].set_color_state("blue" if fv.sleep_status == "sleep" else "gray")
        self.cards["quality"].set_color_state("green" if fv.signal_quality > 0.7 else "yellow" if fv.signal_quality > 0.4 else "red")

    def _update_plots(self, fv: FeatureVector):
        x, y = self.extractor.ppg_waveform(last_s=20)
        self.ppg_plot.set_data(x, y)
        for attr, plot in [
            ("hr_bpm", self.hr_plot),
            ("rmssd_ms", self.hrv_plot),
            ("gsr_tonic", self.gsr_plot),
            ("skin_temp_c", self.temp_plot),
            ("stress_index", self.stress_plot),
        ]:
            px, py = self.extractor.history_arrays(attr, last_s=180)
            plot.set_data(px, py)
        self.sleep_view.add(fv.timestamp_s, fv.sleep_probability, fv.deep_sleep_probability, fv.rem_probability)
        self.clock.set_values(fv.circadian_stability_index, fv.sleep_probability)

    def _update_risk(self, fv: FeatureVector):
        fv.mv_challenge_risk = getattr(self.challenge_widget, "mv_risk", 0.0)
        phase = self.hormones.phase(self.profile)
        hormone_est = self.hormones.estimate(fv, self.profile)
        result = self.risk_engine.estimate(fv, hormone_est, phase=phase)
        self.last_result = result
        self.risk_gauge.set_value(result.risk_percent, result.ci_low, result.ci_high)
        # Individual-vs-population comparison (#26): population medians from the
        # offline prior database shown next to the personal estimates.
        pop_medians = {
            name: self.hormones.priors.median(name, self.profile.age_years)
            for name in HormonePanel.NAMES
        }
        self.hormone_panel.update_hormones(hormone_est, pop_medians)
        self.explanation.update_result(result)
        self.radar.set_scores(result.domain_scores)
        self.digital_twin.set_state(
            result.risk_percent,
            result.domain_scores.get("metabolic", 0),
            result.domain_scores.get("endocrine", 0),
            result.domain_scores.get("stress_autonomic", 0),
        )
        self.led.set_risk_state(result.risk_percent, result.confidence)
        if result.confidence < 35:
            self._alert("Low confidence: collect longer baseline, improve PPG contact, and add real glucose/sleep data.")

    def _update_circadian_from_history(self):
        # Sleep/wake timing input (#19) improves sleep regularity.
        windows = [(w["bed_h"], w["wake_h"]) for w in self.db.load_sleep_windows(limit=7)]
        metrics = self.circadian.analyze(self.extractor.feature_history, sleep_windows=windows)
        self.extractor.last_feature.circadian_stability_index = metrics.stability_index
        self.extractor.last_feature.circadian_disruption = metrics.disruption_score

    def _update_diagnostics(self):
        if not hasattr(self, "diag_table"):
            return
        sample = self.last_sample
        fv = self.extractor.last_feature
        flags = decode_status_flags(sample.status) if sample else []

        def flag(needle: str) -> str:
            return "; ".join(f for f in flags if needle in f)

        rows = {}
        # Link (#8, #64, #56): packets, parse errors, reconnects, packet rate.
        if self.stream is not None and hasattr(self.stream, "packets_received"):
            pkts = self.stream.packets_received
            errs = getattr(self.stream, "parse_errors", 0)
            recs = getattr(self.stream, "reconnect_count", 0)
            rate = pkts / max(time.time() - self._started_at, 1.0)
            rows["link"] = ("OK" if pkts > 0 else "waiting", f"{pkts} packets, {errs} parse errors, {recs} reconnects, {rate:.1f} pkt/s")
        else:
            rows["link"] = ("idle", self.status_label.text())
        # PPG (#4, #5, #6, #36).
        ppg_q = (fv.signal_quality * 100.0) if fv else 0.0
        ppg_details = flag("PPG")
        ppg_flags = self.extractor.last_ppg_flags or {}
        if ppg_flags.get("motion_artifact_rejected"):
            ppg_details = (ppg_details + "; " if ppg_details else "") + "motion artifact rejected"
        fsr_note = ppg_flags.get("fsr_note")
        if fsr_note and fsr_note != "pressure ok":
            ppg_details = (ppg_details + "; " if ppg_details else "") + fsr_note
        rows["ppg"] = ("OK" if ppg_q > 40 else "degraded", f"quality {ppg_q:.0f}%" + (f" — {ppg_details}" if ppg_details else ""))
        rows["ecg"] = ("OK" if fv and fv.ecg_quality > 0.3 else ("error" if flag("ECG") else "off"), f"quality {(fv.ecg_quality * 100.0) if fv else 0:.0f}% " + flag("ECG"))
        rows["gsr"] = ("OK" if sample and sample.gsr_raw > 0 else "missing", f"raw {sample.gsr_raw if sample else '-'} " + flag("GSR"))
        t0 = sample.temp_c if sample else None
        t1 = sample.temp1_c if sample else None
        rows["temp0"] = ("OK" if t0 is not None and t0 == t0 else "missing", f"{t0:.2f} °C" if t0 is not None and t0 == t0 else flag("DS18B20"))
        rows["temp1"] = ("OK" if t1 is not None and t1 == t1 else "missing", f"{t1:.2f} °C" if t1 is not None and t1 == t1 else "-")
        rows["imu"] = ("OK" if sample else "missing", flag("MPU6050") or (f"motion {fv.motion_index:.3f} g" if fv else ""))
        rows["light"] = ("OK" if sample and sample.lux >= 0 else "missing", f"{sample.lux:.0f} lux" if sample and sample.lux >= 0 else "-")
        rows["env"] = ("OK" if sample and sample.room_temp_c == sample.room_temp_c else "missing",
                       f"room {sample.room_temp_c:.1f}°C, {sample.humidity_pct:.0f}%, {sample.pressure_hpa:.0f} hPa" if sample and sample.room_temp_c == sample.room_temp_c else flag("BME280"))
        rows["mic"] = ("OK" if sample and sample.mic_raw >= 0 else "missing", f"pitch {sample.mic_pitch_hz:.0f} Hz" if sample else "-")
        rows["fsr"] = ("OK" if sample and sample.fsr_raw >= 0 else "missing", f"raw {sample.fsr_raw if sample else '-'} " + flag("FSR"))
        rows["oled"] = ("OK" if not flag("OLED") else "error", flag("OLED") or "display active")
        rows["buttons"] = ("idle", f"mask {sample.buttons if sample else 0} (1=mode 2=baseline 4=post-meal)")

        bp = self.baseline.last_result
        if bp is not None:
            names = ", ".join(f"{k}: {v['low']:.0f}–{v['high']:.0f}" for k, v in sorted(bp.ranges.items()) if k in ("hr_bpm", "skin_temp_c", "gsr_tonic"))
            rows["baseline"] = ("calibrated", f"{bp.duration_s:.0f}s capture • {names}")
        elif self.baseline.is_capturing():
            rows["baseline"] = ("capturing", f"{self.baseline.progress_pct():.0f}% of min window")
        else:
            rows["baseline"] = ("defaults", "no personal baseline — population defaults active")
        warm = self.anomaly_detector.warmup_status()
        pending = [METRIC_LABELS[m] for m, n in warm.items() if n > 0 and m in ("hr_bpm", "rmssd_ms", "skin_temp_c")]
        rows["anomaly"] = ("learning" if pending else "ready", f"warm-up remaining: {', '.join(pending) if pending else 'none'}")
        try:
            rows["db"] = ("OK", f"{self.db.path} • sessions {self.db.count('sessions')}, events {self.db.count('events')}, snapshots {self.db.count('feature_snapshots')}, days {self.db.count('daily_summaries')}")
        except Exception as exc:
            rows["db"] = ("error", str(exc))
        rows["model"] = ("OK", f"model v{MODEL_VERSION} • risk engine + hormone twin + anomaly detector")

        for i, key in enumerate(self.diag_rows):
            state, details = rows.get(key, ("-", "-"))
            self._set_cell(i, 0, self._diag_name(key))
            self._set_cell(i, 1, state)
            self._set_cell(i, 2, details)

    @staticmethod
    def _diag_name(key: str) -> str:
        return {
            "link": "Serial / Wi-Fi link",
            "ppg": "PPG (MAX30102)",
            "ecg": "ECG (AD8232)",
            "gsr": "GSR electrodes",
            "temp0": "Temp 0 (DS18B20 wrist)",
            "temp1": "Temp 1 (DS18B20 fingertip)",
            "imu": "IMU (MPU6050)",
            "light": "Light (BH1750)",
            "env": "Env (BME280)",
            "mic": "Mic (MAX4466)",
            "fsr": "FSR finger pressure",
            "oled": "OLED display",
            "buttons": "Mode/Baseline/Post buttons",
            "baseline": "Personal baseline",
            "anomaly": "Anomaly detector",
            "db": "Offline database",
            "model": "Model version",
        }.get(key, key)

    def _set_cell(self, row: int, col: int, text: str) -> None:
        item = self.diag_table.item(row, col)
        if item is None:
            item = QTableWidgetItem(text)
            self.diag_table.setItem(row, col, item)
        elif item.text() != text:
            item.setText(text)

    def _refresh_event_log(self):
        if not hasattr(self, "event_text"):
            return
        events = self.db.events(limit=300)
        lines = []
        for e in reversed(events):
            lines.append(f"[{e['ts']}] [{e['level']}] ({e['category']}) {e['message']}")
        self.event_text.setPlainText("\n".join(lines))
        if hasattr(self, "db_label"):
            self.db_label.setText(f"Offline database: {self.db.path}")

    def _refresh_trend_view(self):
        if not hasattr(self, "trend_text"):
            return
        self._store_daily_summary()
        profile = self.trends.seven_day_profile()
        trajectory = self.trends.trend_text()
        self.trend_text.setPlainText(profile["summary"] + "\n\n" + trajectory)

    def _alert(self, text: str):
        if not hasattr(self, "alert_text"):
            return
        timestamp = time.strftime("%H:%M:%S")
        self.alert_text.append(f"[{timestamp}] {text}")

    # ------------------------------------------------------------- shutdown
    def closeEvent(self, event):
        try:
            self._store_daily_summary()
            if self.session_id is not None:
                self.db.end_session(self.session_id)
                self.db.log_event("Session ended (app closed)", category="session", session_id=self.session_id)
                self.session_id = None
        except Exception:
            pass
        self.stop_stream()
        try:
            self.db.close()
        except Exception:
            pass
        super().closeEvent(event)
