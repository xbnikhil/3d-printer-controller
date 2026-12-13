"""
G-Code sender: streams a .gcode file line-by-line to the printer over
Bluetooth or Wi-Fi. Waits for 'ok' after each line (flow control).
"""

import time
import os


class GCodeSender:
    def __init__(self, connection, on_progress=None, on_log=None):
        """
        connection: BluetoothPrinterConnection instance
        on_progress: callback(current_line, total_lines)
        on_log: callback(message_string)
        """
        self.connection = connection
        self.on_progress = on_progress
        self.on_log = on_log
        self._stop = False
        self._pause = False

    def log(self, message):
        if self.on_log:
            self.on_log(message)
        print(message)

    def stop(self):
        self._stop = True

    def reset(self):
        """Reset stop/pause flags for a new print job."""
        self._stop = False
        self._pause = False

    def pause(self):
        self._pause = True

    def resume(self):
        self._pause = False

    def send_file(self, filepath, delay_between_lines=0.01):
        """
        Send every line in a .gcode file to the printer.
        Waits for 'ok' after each line before sending the next.
        """
        if not self.connection.is_connected():
            self.log("ERROR: Not connected to printer")
            return False

        if not os.path.exists(filepath):
            self.log(f"ERROR: File not found: {filepath}")
            return False

        with open(filepath, "r") as f:
            lines = [line.strip() for line in f if line.strip()]

        total = len(lines)
        self.log(f"Starting print: {total} lines")

        for i, line in enumerate(lines):
            if self._stop:
                self.log("Print stopped by user")
                return False

            while self._pause:
                time.sleep(0.1)
                if self._stop:
                    return False

            # Skip comments (optional; some printers like them)
            # if line.startswith(";"):
            #     continue

            self.log(f"[{i+1}/{total}] Sending: {line}")
            success, response = self.connection.send_and_wait(line, expected="ok", timeout=10)

            if not success:
                self.log(f"WARNING: No 'ok' received for line: {line} ({response})")
                # Continue anyway; some printers don't reply ok to every line

            if self.on_progress:
                self.on_progress(i + 1, total)

            time.sleep(delay_between_lines)

        self.log("Print finished")
        return True

    def send_command(self, command):
        """Send a single G-code command and wait for ok."""
        if not self.connection.is_connected():
            self.log("ERROR: Not connected")
            return False
        success, response = self.connection.send_and_wait(command, expected="ok", timeout=10)
        self.log(f"{command} -> {response}")
        return success