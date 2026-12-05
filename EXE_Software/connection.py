"""
Bluetooth Serial connection handler for 3D Printer EXE.

The ESP32 creates a Bluetooth Serial (SPP) connection. After pairing with
Windows, it appears as a virtual COM port (e.g., COM5). This module wraps
pyserial to connect, send commands, and read responses over Bluetooth.
"""

import serial
import serial.tools.list_ports
import threading
import time


class BluetoothPrinterConnection:
    def __init__(self):
        self.serial = None
        self.port = None
        self.baudrate = 115200
        self.connected = False
        self.lock = threading.Lock()
        self.read_thread = None
        self.stop_reading = False
        self.on_response_callback = None  # callback function for incoming lines
        self._latest_response = None      # thread-safe latest line from reader
        self._response_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Port discovery
    # ------------------------------------------------------------------
    @staticmethod
    def list_available_ports():
        """Return list of available serial port device names."""
        ports = serial.tools.list_ports.comports()
        return [p.device for p in ports]

    @staticmethod
    def find_bluetooth_ports():
        """
        Try to guess which ports are Bluetooth SPP ports.
        Returns list of port names that look like Bluetooth.
        (Windows usually names them COMx; we return all and let user choose.)
        """
        return BluetoothPrinterConnection.list_available_ports()

    # ------------------------------------------------------------------
    # Connect / Disconnect
    # ------------------------------------------------------------------
    def connect(self, port, baudrate=115200, timeout=2):
        """Open the Bluetooth COM port."""
        if self.connected:
            return True, "Already connected"

        try:
            self.serial = serial.Serial(
                port=port,
                baudrate=baudrate,
                timeout=timeout,
                write_timeout=timeout,
            )
            self.port = port
            self.baudrate = baudrate
            self.connected = True
            self.stop_reading = False
            self._latest_response = None

            # Start background reader thread
            self.read_thread = threading.Thread(target=self._read_loop, daemon=True)
            self.read_thread.start()

            return True, f"Connected to {port}"
        except serial.SerialException as e:
            self.connected = False
            self.serial = None
            return False, f"Failed to connect to {port}: {e}"

    def disconnect(self):
        """Close the Bluetooth COM port."""
        self.stop_reading = True
        if self.read_thread and self.read_thread.is_alive():
            self.read_thread.join(timeout=2)

        if self.serial:
            try:
                self.serial.close()
            except Exception:
                pass
            self.serial = None

        self.connected = False
        self.port = None
        with self._response_lock:
            self._latest_response = None
        return True, "Disconnected"

    # ------------------------------------------------------------------
    # Send / Receive
    # ------------------------------------------------------------------
    def send(self, command):
        """
        Send a command string to the ESP32 over Bluetooth.
        Returns (success, message).
        """
        if not self.connected or not self.serial:
            return False, "Not connected"

        try:
            with self.lock:
                line = command.strip() + "\n"
                self.serial.write(line.encode("utf-8"))
                self.serial.flush()
            return True, "Sent"
        except serial.SerialException as e:
            self.connected = False
            return False, f"Send error: {e}"

    def send_and_wait(self, command, expected="ok", timeout=10):
        """
        Send a command and wait for a specific response line.
        Useful for flow control (send G-code line, wait for 'ok').
        """
        if not self.connected:
            return False, "Not connected"

        self.send(command)

        deadline = time.time() + timeout
        while time.time() < deadline:
            response = self.read_line_nonblocking()
            if response and expected in response:
                return True, response
            time.sleep(0.01)

        return False, f"Timeout waiting for '{expected}'"

    def read_line_nonblocking(self):
        """
        Return the most recent line received from the reader thread,
        then clear it so it isn't returned again.
        """
        with self._response_lock:
            response = self._latest_response
            self._latest_response = None
        return response

    # ------------------------------------------------------------------
    # Internal reader thread
    # ------------------------------------------------------------------
    def _read_loop(self):
        """Background thread: continuously read lines from Bluetooth."""
        buffer = ""
        while not self.stop_reading and self.serial:
            try:
                data = self.serial.read(self.serial.in_waiting or 1)
                if not data:
                    time.sleep(0.01)
                    continue
                buffer += data.decode("utf-8", errors="replace")

                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip("\r")
                    if line:
                        if self.on_response_callback:
                            self.on_response_callback(line)
                        with self._response_lock:
                            self._latest_response = line
            except serial.SerialException:
                break
            except Exception:
                break

        self.connected = False

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------
    def is_connected(self):
        return self.connected
