# Bluetooth Connection Guide

Step-by-step instructions to pair the ESP32 38-pin board with Windows and connect the EXE.

> The new firmware supports **both Bluetooth and Wi-Fi**. See
> [wireless_setup.md](wireless_setup.md) for the complete, current guide.
> When flashing, copy both `printer.ino` and `config.h`.

## Step 1: Flash the ESP32 Firmware

1. Install [Arduino IDE](https://www.arduino.cc/en/software)
2. Add ESP32 board support:
   - File → Preferences → Additional Boards Manager URLs:
     `https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json`
   - Tools → Board → Boards Manager → search "esp32" → install
3. Open `ESP32_Firmware/printer.ino`
4. Tools → Board → ESP32 Arduino → ESP32 Dev Module
5. Tools → Port → select your ESP32 COM port (USB cable for programming)
6. Click Upload
7. Open Serial Monitor (115200 baud) to verify it boots

## Step 2: Pair ESP32 with Windows (Bluetooth)

1. Power on the ESP32 (it will advertise as `3D_Printer_ESP32`)
2. On Windows: Settings → Bluetooth & devices → Add device → Bluetooth
3. Wait for `3D_Printer_ESP32` to appear, then click it
4. Click Pair / Connect
5. After pairing, Windows creates a **virtual COM port** (Bluetooth SPP)

## Step 3: Find the Bluetooth COM Port

1. Right-click Start → Device Manager
2. Expand **Ports (COM & LPT)**
3. Look for something like:
   - `ESP32 Serial Port (COM5)`
   - `Standard Serial over Bluetooth link (COM5)`
4. Note the COM number (e.g., **COM5**)

## Step 4: Run the EXE

1. Install Python: `python --version` (should be 3.8+)
2. Install dependencies:
   ```
   cd EXE_Software
   pip install -r requirements.txt
   ```
3. Run the software:
   ```
   python main.py
   ```
4. In the EXE:
   - Select your Bluetooth COM port from the dropdown
   - Click **Connect**
   - Status should turn green: `Connected to COM5`
5. You are now ready to send G-code!

## Step 5: Build Standalone EXE (Optional)

To create a single `.exe` file that runs without Python:

```
cd EXE_Software
pip install pyinstaller
pyinstaller --onefile --windowed --name "3DPrinterController" main.py
```

The output is in `build/dist/3DPrinterController.exe`

## Troubleshooting

| Problem | Solution |
|---|---|
| ESP32 not showing in Bluetooth list | Make sure firmware uploaded and ESP32 is powered. Try restarting Bluetooth on Windows. |
| COM port not appearing | Pair again. Some Windows versions need you to click "Connect" after pairing. |
| EXE says "Access denied" / port busy | Close Arduino Serial Monitor or any other program using that COM port. |
| Commands send but no reply | Check baud rate (must be 115200 on both sides). Verify ESP32 is powered. |
| Printer doesn't move | Remember: ESP32 GPIO cannot drive motors/heaters directly. Use stepper drivers + MOSFETs. |

## ⚠️ Safety

- **Never** connect a heated bed or nozzle heater directly to an ESP32 GPIO pin.
- Use a MOSFET or relay board between ESP32 and heater.
- The ESP32 runs at 3.3V logic.
- Always test with printer power disconnected until you are sure of your wiring.
