"""
Printer connection handler for the 3D Printer Controller.

Supports two transports:
  * Bluetooth Classic SPP - appears as a virtual COM port after pairing.
  * Wi-Fi - a plain TCP socket to the ESP32 (default port 8888).

The rest of the app talks to this class the same way for both transports.
"""

import socket
import threading
import time

import serial
import serial.tools.list_ports


class PrinterConnection:
    def __init__(self):
        self.serial = None
        self.sock = None
        self.transport = None          # "bluetooth" | "wifi"
        self.port = None               # COM port or host:port
        self.baudrate = 115200
        self.connected = False
        self.lock = threading.Lock()
        self.read_thread = None
        self.stop_reading = False
        self.on_response_callback = None
        self.on_disconnect_callback = None
        self._latest_response = None
        self._response_lock = threading.Lock()
        self._disconnect_notified = False

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    @staticmethod
    def list_available_ports():
        """Return serial port names (COM5, ...)."""
        return [p.device for p in serial.tools.list_ports.comports()]

    @staticmethod
    def list_port_details():
        """Return (device, description) pairs for the connection dialog."""
        return [(p.device, p.description or "Serial port")
                for p in serial.tools.list_ports.comports()]

    @staticmethod
    def find_bluetooth_ports():
        """Best-effort list of ports that look like Bluetooth SPP."""
        return [p.device for p in serial.tools.list_ports.comports()]

    @staticmethod
    def find_printer_ports(baudrate=115200, timeout=1.6,
                           bluetooth_only=False):
        """Probe serial/Bluetooth ports and return ones that answer M105.

        Windows creates several 'Standard Serial over Bluetooth link' ports.
        Only one belongs to the ESP32 and is an outgoing SPP port. This opens
        each candidate, sends M105 and waits for an 'ok' reply.
        """
        found = []
        for dev, desc in PrinterConnection.list_port_details():
            low = (desc or "").lower()
            if not any(k in low for k in ("bluetooth", "serial", "spp")):
                continue
            if bluetooth_only and not ("bluetooth" in low or "spp" in low):
                continue
            s = None
            try:
                s = serial.Serial(dev, baudrate=baudrate, timeout=0.2,
                                  write_timeout=0.6)
                try:
                    s.reset_input_buffer()
                except Exception:
                    pass
                s.write(b"M105\n")
                s.flush()
                deadline = time.time() + timeout
                data = b""
                while time.time() < deadline:
                    chunk = s.read(128)
                    if chunk:
                        data += chunk
                    if b"ok" in data.lower():
                        break
                if b"ok" in data.lower():
                    found.append((dev, desc))
            except Exception:
                pass
            finally:
                try:
                    if s:
                        s.close()
                except Exception:
                    pass
        return found

    # ------------------------------------------------------------------
    # Connect / disconnect
    # ------------------------------------------------------------------
    def connect_bluetooth(self, port, baudrate=115200, timeout=2):
        return self.connect_serial(port, baudrate, "bluetooth", timeout)

    def connect_usb(self, port, baudrate=115200, timeout=2):
        return self.connect_serial(port, baudrate, "usb", timeout)

    def connect_serial(self, port, baudrate=115200, transport="bluetooth",
                       timeout=2):
        if self.connected:
            return True, "Already connected"
        label = "USB" if transport == "usb" else "Bluetooth"
        try:
            self.serial = serial.Serial(
                port=port, baudrate=baudrate,
                timeout=0.25, write_timeout=timeout)
            self.transport = transport
            self.port = port
            self.baudrate = baudrate
            self.connected = True
            self._start_reader()
            ok, _ = self.send_and_wait("M105", expected="ok", timeout=2.5)
            if not ok:
                self.disconnect()
                if transport == "usb":
                    return False, (
                        "USB port opened but the ESP32 did not reply. "
                        "Choose the CP210x USB port, close Arduino Serial "
                        "Monitor, and try again.")
                return False, (
                    "Bluetooth port opened but the ESP32 did not reply. "
                    "Choose the SPP port (Standard Serial over Bluetooth "
                    "link), not CP2102. If it is the SPP port, remove the "
                    "device in Windows and pair again (PIN 1234).")
            return True, f"Connected to {port} ({label})"
        except Exception as e:
            try:
                if self.serial:
                    self.serial.close()
            except Exception:
                pass
            self.serial = None
            self.connected = False
            return False, f"{label} connection failed: {e}"

    def connect_wifi(self, host, port=8888, timeout=4):
        if self.connected:
            return True, "Already connected"
        host = (host or "").strip()
        if not host:
            return False, "Enter the ESP32 IP address"
        try:
            port = int(port)
            self.sock = socket.create_connection((host, port), timeout=timeout)
            self.sock.settimeout(0.3)
            try:
                self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except Exception:
                pass
            self.transport = "wifi"
            self.port = f"{host}:{port}"
            self.connected = True
            self._start_reader()
            ok, _ = self.send_and_wait("M105", expected="ok", timeout=2.5)
            if not ok:
                self.disconnect()
                return False, (
                    "TCP connected but the ESP32 did not reply. Check the "
                    "IP address and port 8888, and that the PC is on the "
                    "same Wi-Fi network.")
            return True, f"Connected to {host}:{port} (Wi-Fi)"
        except Exception as e:
            try:
                if self.sock:
                    self.sock.close()
            except Exception:
                pass
            self.sock = None
            self.connected = False
            return False, f"Wi-Fi connection failed: {e}"

    # Backwards-compatible alias used by older code paths.
    def connect(self, port, baudrate=115200, timeout=2):
        return self.connect_bluetooth(port, baudrate, timeout)

    def _start_reader(self):
        self.stop_reading = False
        self._disconnect_notified = False
        self._latest_response = None
        self.read_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.read_thread.start()

    def _notify_disconnect(self):
        if self._disconnect_notified:
            return
        self._disconnect_notified = True
        if self.on_disconnect_callback:
            try:
                self.on_disconnect_callback()
            except Exception:
                pass

    def disconnect(self):
        self.stop_reading = True
        self.connected = False
        if self.read_thread and self.read_thread.is_alive():
            self.read_thread.join(timeout=1.5)
        try:
            if self.serial:
                self.serial.close()
        except Exception:
            pass
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        self.serial = None
        self.sock = None
        self.connected = False
        self.transport = None
        self.port = None
        with self._response_lock:
            self._latest_response = None
        return True, "Disconnected"

    # ------------------------------------------------------------------
    # Send / receive
    # ------------------------------------------------------------------
    def send(self, command):
        if not self.connected:
            return False, "Not connected"
        line = command.strip() + "\n"
        try:
            with self.lock:
                if self.transport in ("bluetooth", "usb") and self.serial:
                    self.serial.write(line.encode("utf-8"))
                    self.serial.flush()
                elif self.transport == "wifi" and self.sock:
                    self.sock.sendall(line.encode("utf-8"))
            return True, "Sent"
        except Exception as e:
            self.connected = False
            self._notify_disconnect()
            return False, f"Send error: {e}"

    def send_and_wait(self, command, expected="ok", timeout=10):
        if not self.connected:
            return False, "Not connected"
        self.send(command)
        deadline = time.time() + timeout
        while time.time() < deadline:
            response = self.read_line_nonblocking()
            if response and expected in response:
                return True, response
            if not self.connected:
                break
            time.sleep(0.01)
        return False, f"Timeout waiting for '{expected}'"

    def read_line_nonblocking(self):
        with self._response_lock:
            response = self._latest_response
            self._latest_response = None
        return response

    # ------------------------------------------------------------------
    # Reader thread
    # ------------------------------------------------------------------
    def _read_loop(self):
        buffer = ""
        while not self.stop_reading and self.connected:
            data = None
            try:
                if self.transport in ("bluetooth", "usb") and self.serial:
                    waiting = self.serial.in_waiting
                    data = self.serial.read(waiting or 1)
                elif self.transport == "wifi" and self.sock:
                    data = self.sock.recv(4096)
                    if data == b"":
                        break
            except socket.timeout:
                continue
            except Exception:
                break

            if not data:
                time.sleep(0.01)
                continue
            buffer += data.decode("utf-8", errors="replace")
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                line = line.strip("\r")
                if not line:
                    continue
                if self.on_response_callback:
                    self.on_response_callback(line)
                with self._response_lock:
                    self._latest_response = line

        was_connected = self.connected
        self.connected = False
        if was_connected and not self.stop_reading:
            self._notify_disconnect()

    def is_connected(self):
        return self.connected


# Old name kept so imports elsewhere do not break.
BluetoothPrinterConnection = PrinterConnection
