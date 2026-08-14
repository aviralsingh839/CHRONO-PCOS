"""TCP client for the optional ESP8266 Wi-Fi bridge (feature #45).

Connects to a CHRONO-PCOS ESP8266 serial bridge (see
arduino/chrono_pcos_esp8266_bridge) and reads the same $CP/$CP2 packet stream
that the USB-serial reader handles, so the dashboard can run wirelessly.

Start the dashboard with:

    python -m src.app --tcp 192.168.4.1:8266

or type `tcp:192.168.4.1:8266` into the port box.

Includes the same auto-reconnect behavior as ArduinoReader (#8, #64).
"""
from __future__ import annotations

import socket
import threading
import time
from typing import Optional

from PySide6.QtCore import QObject, Signal

from src.config import SERIAL_STALL_TIMEOUT_S
from src.data_models import SensorSample
from src.serial_io.packet_parser import PacketParseError, PacketParser


class TcpReader(QObject):
    sample_received = Signal(object)  # SensorSample
    error_received = Signal(str)
    state_changed = Signal(str)

    def __init__(
        self,
        host: str,
        port: int,
        require_crc: bool = True,
        stall_timeout_s: float = SERIAL_STALL_TIMEOUT_S,
        parent=None,
    ):
        super().__init__(parent)
        self.host = host
        self.port = int(port)
        self.require_crc = require_crc
        self.stall_timeout_s = float(stall_timeout_s)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._sock: Optional[socket.socket] = None
        self._buffer = b""
        self.parser = PacketParser(require_crc=require_crc)

        # Diagnostics counters (same interface as ArduinoReader).
        self.packets_received = 0
        self.parse_errors = 0
        self.reconnect_count = 0
        self.last_packet_time: Optional[float] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._close_sock()
        self.state_changed.emit("stopped")

    def write_command(self, command: str) -> None:
        """Send an LED/BEEP command through the bridge to the Arduino."""
        if self._sock is None:
            return
        if not command.endswith("\n"):
            command += "\n"
        try:
            self._sock.sendall(command.encode("ascii", errors="ignore"))
        except Exception as exc:
            self.error_received.emit(f"TCP write failed: {exc}")

    def _close_sock(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None

    def _open_sock(self) -> bool:
        try:
            sock = socket.create_connection((self.host, self.port), timeout=6.0)
            sock.settimeout(0.5)
            self._sock = sock
            return True
        except Exception as exc:
            self._sock = None
            self.error_received.emit(f"Could not connect to {self.host}:{self.port}: {exc}")
            return False

    def _reconnect_loop(self) -> None:
        backoff = 1.0
        first = True
        while not self._stop.is_set():
            if self._open_sock():
                if first:
                    self.state_changed.emit(f"connected:tcp:{self.host}:{self.port}")
                else:
                    self.reconnect_count += 1
                    self.state_changed.emit(f"reconnected:tcp:{self.host}:{self.port}")
                return
            first = False
            self.state_changed.emit("reconnecting")
            if self._stop.wait(backoff):
                return
            backoff = min(backoff * 1.6, 15.0)

    def _read_lines(self) -> bool:
        """Read available bytes, parse complete lines. True = reconnect needed."""
        self.last_packet_time = None
        while not self._stop.is_set():
            try:
                chunk = self._sock.recv(4096)
            except socket.timeout:
                chunk = b""
            except Exception as exc:
                self.error_received.emit(f"TCP read error: {exc}")
                return True
            if chunk:
                self._buffer += chunk
                while b"\n" in self._buffer:
                    line, self._buffer = self._buffer.split(b"\n", 1)
                    line_str = line.decode("ascii", errors="replace").strip()
                    if line_str:
                        try:
                            sample: SensorSample = self.parser.parse(line_str)
                        except PacketParseError as exc:
                            self.parse_errors += 1
                            self.error_received.emit(f"Packet parse error: {exc}")
                            continue
                        self.packets_received += 1
                        self.last_packet_time = time.time()
                        self.sample_received.emit(sample)
            elif self.last_packet_time is not None and self.stall_timeout_s > 0:
                if time.time() - self.last_packet_time > self.stall_timeout_s:
                    self.error_received.emit(
                        f"No packets for {self.stall_timeout_s:.0f}s — reconnecting to {self.host}:{self.port}"
                    )
                    return True
            else:
                time.sleep(0.05)
        return False

    def _run(self) -> None:
        self._reconnect_loop()
        while not self._stop.is_set():
            reconnect = self._read_lines()
            if self._stop.is_set():
                break
            if reconnect:
                self._close_sock()
                self.state_changed.emit("reconnecting")
                self._reconnect_loop()
                if self._sock is None:
                    break
        self._close_sock()
        self.state_changed.emit("stopped")


def parse_tcp_endpoint(text: str) -> Optional[tuple[str, int]]:
    """Parse 'host:port' (optionally 'tcp:host:port') into (host, port)."""
    text = text.strip()
    if not text:
        return None
    if text.lower().startswith("tcp:"):
        text = text[4:]
    if ":" not in text:
        return None
    host, _, port_str = text.rpartition(":")
    try:
        port = int(port_str)
    except ValueError:
        return None
    if not host or not (0 < port < 65536):
        return None
    return host, port
