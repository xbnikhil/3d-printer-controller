#pragma once

// ------------------------------------------------------------------
// 3D Printer Controller - ESP32 configuration
// ------------------------------------------------------------------

#define FW_VERSION        "2.1"
#define BT_DEVICE_NAME    "3D_Printer_ESP32"
#define BT_PIN            "1234"             // PIN if Windows asks while pairing

// Set to 0 for a Bluetooth-only test build (disables Wi-Fi/TCP).
#define ENABLE_WIFI       1

// Wi-Fi station mode. Leave WIFI_SSID empty to always start the access point.
// If filled, the ESP32 first tries to join your router; if that fails it
// falls back to the access point below.
#define WIFI_SSID         ""
#define WIFI_PASSWORD     ""

// Access-point fallback (also used when WIFI_SSID is empty).
#define AP_SSID           "3DPrinter-ESP32"
#define AP_PASSWORD       "print12345"      // at least 8 characters
#define TCP_PORT          8888
#define MDNS_HOSTNAME     "3dprinter"       // 3dprinter.local (mDNS)

// Onboard LED. GPIO 2 is the blue LED on most ESP32 DevKit boards.
// Change to another GPIO if your board uses a different LED.
#define STATUS_LED_PIN    2
#define STATUS_LED_ACTIVE_HIGH true

// ------------------------------------------------------------------
// Printer pins (38-pin ESP32 DevKit). Adjust to your real wiring.
// NEVER connect a heater directly to an ESP32 pin - use a MOSFET/relay.
// ------------------------------------------------------------------
#define PIN_X_STEP        18
#define PIN_X_DIR         19
#define PIN_Y_STEP        21
#define PIN_Y_DIR         22
#define PIN_Z_STEP        23
#define PIN_Z_DIR         5
#define PIN_E_STEP        13
#define PIN_E_DIR         12
#define PIN_X_ENDSTOP     34
#define PIN_Y_ENDSTOP     35
#define PIN_Z_ENDSTOP     36
#define PIN_HEATER        25
#define PIN_FAN           26
#define PIN_THERMISTOR    33
