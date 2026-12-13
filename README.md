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
- **GPU-accelerated 3D viewer** — OpenGL full-detail rendering, 4x MSAA, free 360° trackball orbit, smooth zoom / pan / spin, model color swatches + custom color
- **Drag & drop** — drop an STL / OBJ / 3MF / G-code file straight onto the window
- **Dense mesh support** — full detail on GPU; vertex-clustered fallback for machines without OpenGL
- **Upload & slice** STL, OBJ and 3MF models, including multi-part 3MF project files
- **Bluetooth SPP, Wi-Fi TCP or USB cable printing** with live console, progress, pause / resume / stop
- **Standalone EXE** — download and run, no Python install required

## How It Works

```
[ EXE on PC ]
   |  Bluetooth SPP (virtual COM port)  or  Wi-Fi TCP (:8888)
   v
[ ESP32 38-pin board ]  <==>  [ 3D Printer hardware ]
      Bluetooth / Wi-Fi           Stepper motors, Heater, Endstops
```

The ESP32 runs both a Bluetooth SPP server and a Wi-Fi TCP server. Pair it
(Bluetooth) or join its access point (Wi-Fi), then the EXE sends G-code over
either link just like a USB connection. The USB cable is only for flashing and
the Serial Monitor.

## Project Structure

```
Project 3D/
├── ESP32_Firmware/
│   ├── printer.ino          # ESP32 firmware: Bluetooth SPP + Wi-Fi TCP + USB
│   └── config.h             # Wi-Fi / AP / pins / LED configuration
├── EXE_Software/
│   ├── main.py              # GUI entry point
│   ├── connection.py        # Bluetooth serial + Wi-Fi TCP connection handler
│   ├── gcode_sender.py      # Streams G-code to the printer
│   ├── icon.ico / icon.png  # App icon
│   └── requirements.txt     # Python dependencies
├── build/                   # Compiled EXE output
├── docs/
│   ├── connection_guide.md  # Bluetooth pairing basics
│   └── wireless_setup.md    # ESP32 Bluetooth / Wi-Fi setup guide (start here)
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

> **Full wireless guide:** [docs/wireless_setup.md](docs/wireless_setup.md) — ESP32 flashing, Wi-Fi AP, router mode, Bluetooth pairing, troubleshooting.

### 1. Flash ESP32 Firmware
1. Copy `ESP32_Firmware/printer.ino` and `ESP32_Firmware/config.h` into one Arduino sketch folder.
2. Install the **esp32** board package in Arduino IDE.
3. Select board **ESP32 Dev Module** and the CP2102 COM port.
4. Upload. Open Serial Monitor at `115200`.
5. Default Wi-Fi AP: `3DPrinter-ESP32` / `print12345`, IP `192.168.4.1`, TCP `8888`.
   Bluetooth name: `3D_Printer_ESP32`.

### 2. Connect the app
1. Install dependencies: `pip install -r EXE_Software/requirements.txt`
2. Run: `python EXE_Software/main.py`
3. **Home → Connection Setup**.
4. Choose **Wi-Fi** (`192.168.4.1:8888`) or **Bluetooth** (paired COM port).
5. Click Connect. Status turns green and the ESP32 LED fast-blinks.
6. Upload an STL / OBJ / 3MF model (or `.gcode`), preview, slice and print.

> USB (CP2102) is only for flashing and Serial Monitor. Printing uses Bluetooth or Wi-Fi.

### 3. Build Standalone EXE
```bash
cd EXE_Software
pyinstaller --onefile --windowed --name "3DPrinterController" --icon icon.ico --version-file version_info.txt --add-data "icon.ico;." --add-data "icon.png;." --collect-all moderngl --collect-all glcontext --collect-all tkinterdnd2 main.py
```

## ⚠️ Safety Warnings

- **Never** connect a heated bed or nozzle heater directly to an ESP32 GPIO pin. Use a MOSFET, relay, or dedicated driver board.
- The ESP32 runs at 3.3V logic. Do not connect 5V logic directly to GPIO.
- Always test with the printer's power off before connecting motors/heaters.
- Bluetooth only replaces the data cable — power and heater circuits still need proper hardware.

## License

Personal / educational use.