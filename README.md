# 3D Printer Controller EXE (Bluetooth Only)

A Windows EXE software that connects to a 3D printer via **ESP32 38-Pin Development Board** using **Bluetooth Serial (SPP)** only.

## ⬇️ Download (no Python needed)

Grab the latest pre-built Windows EXE from the **Releases** page:

**👉 [Download 3DPrinterController.exe](https://github.com/xbnikhil/3d-printer-controller/releases/latest)**

Every push to `main` automatically builds a fresh EXE via GitHub Actions and publishes it as a release.

> **Windows SmartScreen:** the EXE is unsigned, so Windows may show "Unknown publisher".
> Choose **More info → Run anyway**. Removing that warning requires a paid trusted
> code-signing certificate; a self-signed certificate does not satisfy SmartScreen.

## Features

- **Bright light UI** with an 8px rounded window shell and segmented tab bar (Home / Upload / Preview / Print)
- **Native window behaviour** — resize, Aero Snap, Windows 11 Snap Layouts, native minimize / maximize
- **Crisp high-DPI rendering** — native pixels and scaled layout on 125% / 150% displays
- **GPU-accelerated 3D viewer** — OpenGL full-detail rendering, 4x MSAA, free 360° trackball orbit, smooth zoom / pan / spin
- **Drag & drop** — drop an STL / OBJ / 3MF / G-code file straight onto the window
- **Dense mesh support** — full detail on GPU; vertex-clustered fallback for machines without OpenGL
- **Upload & slice** STL, OBJ and 3MF models, including multi-part 3MF project files
- **Bluetooth SPP printing** with live console, progress, pause / resume / stop
- **Standalone EXE** — download and run, no Python install required

## How It Works

```
[ EXE on PC ] 
   |  (paired, virtual COM port via Bluetooth SPP)
   v
[ ESP32 38-pin board ]  <==>  [ 3D Printer hardware ]
      Bluetooth RX/TX           Stepper motors, Heater, Endstops
```

The ESP32 creates a Bluetooth Serial connection. After pairing with Windows, it appears as a COM port (e.g., `COM5`). The EXE opens that COM port and sends G-code commands just like a USB connection.

## Project Structure

```
Project 3D/
├── ESP32_Firmware/
│   └── printer.ino          # Arduino sketch for ESP32 Bluetooth Serial
├── EXE_Software/
│   ├── main.py              # GUI entry point
│   ├── connection.py        # Bluetooth serial connection handler
│   ├── gcode_sender.py      # Streams G-code to the printer
│   └── requirements.txt     # Python dependencies
├── build/                   # Compiled EXE output
├── docs/
│   └── connection_guide.md  # Step-by-step Bluetooth pairing guide
└── README.md
```

## Prerequisites

### Hardware
- ESP32 38-Pin Development Board (WiFi + Bluetooth, CP2102)
- 3D printer with stepper drivers, heaters, thermistors
- MOSFET/relay board for heater control (NEVER connect heaters directly to ESP32 GPIO)
- Windows PC with Bluetooth

### Software
- Arduino IDE (for ESP32 firmware)
- Python 3.9+ (for EXE software)
- `pyserial`, `Pillow`, `numpy`, `numpy-stl`, `moderngl`, `tkinter` (usually built-in with Python)

## Quick Start

### 1. Flash ESP32 Firmware
1. Open `ESP32_Firmware/printer.ino` in Arduino IDE
2. Select your ESP32 board and COM port
3. Upload the sketch

### 2. Pair ESP32 with Windows
1. Turn on the ESP32
2. Go to Windows Settings → Bluetooth & devices → Add device
3. Select `3D_Printer_ESP32` from the list
4. Pair it
5. Note the COM port assigned (e.g., `COM5`) in Device Manager

### 3. Run the EXE
1. Install Python dependencies: `pip install -r EXE_Software/requirements.txt`
2. Run: `python EXE_Software/main.py`
3. Select the Bluetooth COM port and click Connect
4. Upload an STL / OBJ / 3MF model (or a `.gcode` file), preview it, then slice and print

### 4. Build Standalone EXE
```bash
cd EXE_Software
pyinstaller --onefile --windowed main.py
```
The output EXE will be in `build/dist/main.exe`

## ⚠️ Safety Warnings

- **Never** connect a heated bed or nozzle heater directly to an ESP32 GPIO pin. Use a MOSFET, relay, or dedicated driver board.
- The ESP32 runs at 3.3V logic. Do not connect 5V logic directly to GPIO.
- Always test with the printer's power off before connecting motors/heaters.
- Bluetooth only replaces the data cable — power and heater circuits still need proper hardware.

## License

Personal / educational use.