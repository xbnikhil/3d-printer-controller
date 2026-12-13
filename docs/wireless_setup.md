# ESP32 Bluetooth / Wi-Fi Setup Guide

This guide is for the **ESP32 Development Board CP2102 WiFi + Bluetooth
Dual Core** (generic 38-pin ESP32 DevKit).

## 1. What the USB cable is really doing

The CP2102 chip on the board is a **USB-to-serial converter**. It is used for:

- flashing the ESP32,
- Arduino Serial Monitor,
- USB serial debugging.

It is **not** the Bluetooth or Wi-Fi link. For wireless printing you use:

- **Bluetooth Classic SPP** — pair the ESP32 with Windows, it appears as a COM port.
- **Wi-Fi TCP** — the ESP32 runs a TCP server on port `8888`.

Both wireless links can be active at the same time.

The red/blue LED blinking while connected is normal. In the new firmware the
status LED **fast-blinks when a client is connected** and slow-blinks when idle.

---

## 2. Files you need

From the repository:

```
ESP32_Firmware/
├── printer.ino   ← main firmware
└── config.h      ← Wi-Fi name/password, pins, LED
```

Copy **both** files into the same Arduino sketch folder.

---

## 3. Flash the ESP32

1. Install **Arduino IDE 2.x**.
2. Open **File → Preferences → Additional boards manager URLs** and add:

   ```
   https://espressif.github.io/arduino-esp32/package_esp32_index.json
   ```

3. Open **Tools → Board → Boards Manager**, search `esp32`, install
   **esp32 by Espressif Systems**.
4. Open `ESP32_Firmware/printer.ino`.
5. Select:

   - Board: **ESP32 Dev Module**
   - Port: the CP2102 COM port (e.g. `COM5`)
   - Upload speed: `115200`

6. Click **Upload**.
7. Open **Tools → Serial Monitor**, set baud **115200**.

You should see something like:

```
Bluetooth SPP started: 3D_Printer_ESP32
Access point: 3DPrinter-ESP32  IP: 192.168.4.1
mDNS: 3dprinter.local
```

If you see that, the board is working.

---

## 4. Connect over Wi-Fi (easiest, no pairing)

The default firmware starts a Wi-Fi access point:

- SSID: `3DPrinter-ESP32`
- Password: `print12345`
- IP: `192.168.4.1`
- TCP port: `8888`

Steps:

1. On the PC, join the Wi-Fi network **3DPrinter-ESP32** with password
   `print12345`.
2. Open the app.
3. Click **Home → Connection Setup → Wi-Fi**.
4. IP: `192.168.4.1`, Port: `8888`.
5. Click **Connect Wi-Fi**.

The status turns green and the ESP32 LED fast-blinks.

> The ESP32 access point has no internet. That is normal. You can keep using
> your normal network for internet through Ethernet or switch back after
> printing.

### Use your home router instead

Edit `ESP32_Firmware/config.h`:

```cpp
#define WIFI_SSID      "YourRouterName"
#define WIFI_PASSWORD  "YourRouterPassword"
```

Upload again. Open Serial Monitor at 115200 and note the printed IP, for example
`192.168.1.42`. In the app use that IP with port `8888`. The PC and ESP32 must
be on the same router.

You can also try the mDNS name `3dprinter.local` in the IP field.

---

## 4b. Connect over USB cable (wired)

1. Connect the ESP32 with a USB **data** cable.
2. Close Arduino Serial Monitor (it locks the port).
3. App → Connection Setup → **USB Cable**.
4. Pick the **CP210x / Silicon Labs** port, baud `115200`.
5. Connect USB.

USB is the slowest option but useful when Bluetooth pairing fails or Wi-Fi is
unavailable.

## 5. Connect over Bluetooth

1. Power the ESP32. It advertises as **3D_Printer_ESP32**.
2. Windows: **Settings → Bluetooth & devices → Add device → Bluetooth**.
3. Select **3D_Printer_ESP32** and pair.
4. If no COM port appears, open **More Bluetooth options → COM Ports** and add
   an **Outgoing** port for the device, or check Device Manager.
5. In the app: **Home → Connection Setup → Bluetooth**.
6. Select the new COM port, baud `115200`, click **Connect Bluetooth**.
7. Not sure which COM port? Click **Auto-detect printer**. The app probes
   the serial/Bluetooth ports with `M105` and selects the one that answers.
   Pairing PIN is `1234`.

The app console should show the ESP32 banner and `ok`.

> Bluetooth Classic SPP is different from Bluetooth LE. Windows usually exposes
> SPP as a normal `COMx` port.

---

## 6. Which should I use?

| | Bluetooth | Wi-Fi |
|---|---|---|
| Setup | Pair once | Join AP or use router |
| Range | ~10 m | Router coverage |
| Speed | Good for G-code | Faster, more reliable for big files |
| Extra software | None | None |

For large G-code files, Wi-Fi is usually smoother.

---

## 7. Test without printing

Open the app console, or use Arduino Serial Monitor:

```
M115        -> firmware / Wi-Fi info
M105        -> temperature
M114        -> position
G28         -> home
G1 X10 Y10 F3000
```

The response should contain `ok`.

---

## 8. Safety

The firmware currently **simulates** stepper motion, temperature, and heater
output. It is a communication test, not a production printer controller.

- Never connect a heater directly to an ESP32 GPIO. Use a MOSFET/relay and a
  proper power supply.
- Keep the heater off by default.
- Add thermistor/PID/safety checks before driving a real heater.
- Test with the printer power off first.

---

## 9. Troubleshooting

**Upload fails at random percent / `No more data to read`**
- **Close the app first.** If it is connected to the CP2102 COM port it keeps
  the port busy.
- Arduino IDE → Tools:
  - Upload Speed: **115200** (not 921600)
  - Flash Size: **4MB**
  - Partition Scheme: **Huge APP (3MB No OTA/1MB SPIFFS)**
  - Erase All Flash Before Sketch Upload: **Enabled**
- Hold the **BOOT** button, click Upload, release BOOT when `Connecting...`
  changes to `Chip is ESP32`.
- If it still fails: hold BOOT, tap EN/RST, release BOOT, then upload.
- Try a different USB cable/port, directly on the PC (no hub).

The boot log `invalid segment` / `No bootable app partition` means the upload
was incomplete. The board has no valid firmware until a full upload succeeds.

**No COM port after pairing**
- Remove the device in Windows Bluetooth settings and pair again.
- Open `More Bluetooth options → COM Ports`.
- Try another USB cable (some cables are power-only).

**Connected to COM17 but no response**
- `COM17` is usually the **CP2102 USB flashing port**, not Bluetooth.
- The app now shows port descriptions and warns when you pick CP210x.
- Pair the ESP32, then choose **Standard Serial over Bluetooth link (COMx)**.
- Better: disconnect USB and use Wi-Fi.

**Bluetooth pairs but the app says `did not reply` / `Connection lost`**
1. Remove `3D_Printer_ESP32` in Windows Bluetooth settings.
2. Pair again. If Windows asks for a PIN, use **1234**.
3. Open **Control Panel → Devices and Printers → right-click ESP32 →
   Properties → Services** and enable **Serial Port (SPP)**.
4. Open **More Bluetooth options → COM Ports**. Use an **Outgoing** port,
   and make sure it belongs to the ESP32 (not another headset/phone).
5. In the app pick **COMx — Standard Serial over Bluetooth link**.
6. If it still fails, set `ENABLE_WIFI 0` in `config.h`, re-upload, and test
   Bluetooth alone. This isolates ESP32 Bluetooth/Wi-Fi radio coexistence.
   If Bluetooth then works, use Wi-Fi for printing or keep Wi-Fi disabled.

The app now opens the port and waits up to 2.5 s for an `ok` from `M105`.
A dead SPP port is reported as a failure instead of a false "Connected".

**`Wi-Fi connection failed`**
- Confirm the PC is on `3DPrinter-ESP32` or the same router.
- Confirm IP and port `8888`.
- Windows Firewall usually does not block outgoing TCP; check VPNs.
- Read the IP from Serial Monitor.

**Connected but no `ok`**
- Check baud `115200` for Bluetooth.
- Confirm the ESP32 firmware is the new one (banner shows v2.0).
- Try sending `M115` from the app console.

**LED does not blink**
- Change `STATUS_LED_PIN` in `config.h` to the LED pin used by your board.
- Some boards use GPIO2, others use a separate power LED that cannot be
  controlled.
