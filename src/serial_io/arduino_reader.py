"""Threaded PySerial reader for Arduino packets.

Includes automatic sensor reconnection (#8) and automatic recovery after a
sensor disconnect (#64):

- the port is opened with exponential back-off retries;
- a stall watchdog detects "port open but no data" and triggers a reconnect;
- read/parse errors close the port and reopen it instead of dying.

Diagnostics counters (packets, parse errors, reconnects) are exposed for the
sensor diagnostic page (#59).
"""
from __future__ import annotations

import threading
import time
from typing import Optional

try:
    import serial
    from serial.tools import list_ports
except Exception:  # pragma: no cover - import error shown in UI
    serial = None
    list_ports = None

from PySide6.QtCore import QObject, Signal

from src.config import (
    SERIAL_BAUD,
    SERIAL_RECONNECT_MAX_BACKOFF_S,
    SERIAL_STALL_TIMEOUT_S,
    SERIAL_TIMEOUT_S,
)
from src.data_models import SensorSample
from src.serial_io.packet_parser import PacketParseError, PacketParser


class ArduinoReader(QObject):
    sample_received = Signal(object)  # SensorSample
    error_received = Signal(str)
    state_changed = Signal(str)

    def __init__(
        self,
        port: str,
        baud: int = SERIAL_BAUD,
        require_crc: bool = True,
        stall_timeout_s: float = SERIAL_STALL_TIMEOUT_S,
        parent=None,
    ):
        super().__init__(parent)
        self.port = port
        self.baud = baud
        self.require_crc = require_crc
        self.stall_timeout_s = float(stall_timeout_s)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._serial = None
        self.parser = PacketParser(require_crc=require_crc)

        # Diagnostics counters (read from the UI thread; GIL-atomic enough
        # for display purposes).
        self.packets_received = 0
        self.parse_errors = 0
        self.reconnect_count = 0
        self.last_packet_time: Optional[float] = None

    @staticmethod
    def available_ports() -> list[str]:
        if list_ports is None:
            return []
        return [p.device for p in list_ports.comports()]

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:
                pass
        self.state_changed.emit("stopped")

    def write_command(self, command: str) -> None:
        if self._serial is None:
            return
        if not command.endswith("\n"):
            command += "\n"
        try:
            self._serial.write(command.encode("ascii", errors="ignore"))
        except Exception as exc:
            self.error_received.emit(f"Serial write failed: {exc}")

    # ------------------------------------------------------------ connection
    def _open_port(self) -> bool:
        """Try to open the port with retries/back-off. Returns success."""
        if self._stop.is_set():
            return False
        try:
            self._serial = serial.Serial(self.port, self.baud, timeout=SERIAL_TIMEOUT_S)
            time.sleep(1.8)  # UNO reset after serial open
            return True
        except Exception as exc:
            self._serial = None
            self.error_received.emit(f"Could not open {self.port}: {exc}")
            # Back off a little before retrying, then hand back to the loop.
            time.sleep(1.0)
            return False

    def _reconnect_loop(self) -> None:
        """Keep trying to (re)open the port until stopped."""
        backoff = 1.0
        first = True
        while not self._stop.is_set():
            if self._open_port():
                if first:
                    self.state_changed.emit(f"connected:{self.port}")
                else:
                    self.reconnect_count += 1
                    self.state_changed.emit(f"reconnected:{self.port}")
                return
            self.reconnect_count += 1 if not first else 0
            first = False
            self.state_changed.emit("reconnecting")
            if self._stop.wait(backoff):
                return
            backoff = min(backoff * 1.6, SERIAL_RECONNECT_MAX_BACKOFF_S)

    # ------------------------------------------------------------ read loop
    def _read_loop(self) -> bool:
        """Read until failure/stall/stop. Returns True if a reconnect is wanted."""
        self.last_packet_time = None
        while not self._stop.is_set():
            try:
                line = self._serial.readline().decode("ascii", errors="replace").strip()
            except Exception as exc:
                self.error_received.emit(f"Serial read error: {exc}")
                return True  # reconnect
            if line:
                try:
                    sample: SensorSample = self.parser.parse(line)
                except PacketParseError as exc:
                    self.parse_errors += 1
                    self.error_received.emit(f"Packet parse error: {exc}")
                    continue
                self.packets_received += 1
                self.last_packet_time = time.time()
                self.sample_received.emit(sample)
            elif self.last_packet_time is not None and self.stall_timeout_s > 0:
                # Port is open but silent for too long -> assume the sensor
                # dropped off the bus and recover automatically (#64).
                if time.time() - self.last_packet_time > self.stall_timeout_s:
                    self.error_received.emit(
                        f"No packets for {self.stall_timeout_s:.0f}s — reconnecting to {self.port}"
                    )
                    return True
        return False

    def _close_port(self) -> None:
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:
                pass
            self._serial = None

    def _run(self) -> None:
        if serial is None:
            self.error_received.emit("pyserial is not installed")
            return
        self._reconnect_loop()
        while not self._stop.is_set():
            reconnect = self._read_loop()
            if self._stop.is_set():
                break
            if reconnect:
                self._close_port()
                self.state_changed.emit("reconnecting")
                self._reconnect_loop()
                if self._serial is None:
                    break  # stopped while reconnecting
        self._close_port()
        self.state_changed.emit("stopped")
