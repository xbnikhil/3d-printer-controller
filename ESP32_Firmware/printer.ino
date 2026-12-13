/*
 * 3D Printer Controller - ESP32 firmware
 * ---------------------------------------
 * Works over three links at the same time:
 *   1. Bluetooth Classic SPP  (pair with Windows -> virtual COM port)
 *   2. Wi-Fi TCP server       (default port 8888)
 *   3. USB serial             (115200 baud, for Serial Monitor/debug)
 *
 * The ESP32 waits for G-code lines terminated by \n or \r\n and answers "ok",
 * just like a normal 3D printer. The status LED blinks while a client is
 * connected.
 *
 * Board: "ESP32 Dev Module" (generic ESP32 + CP2102 DevKit).
 * Required libraries: none beyond the ESP32 core (WiFi, BluetoothSerial,
 * ESPmDNS are bundled with the ESP32 board package).
 *
 * See docs/wireless_setup.md for step-by-step instructions.
 */

#include <WiFi.h>
#include <BluetoothSerial.h>
#include <ESPmDNS.h>
#include "config.h"

BluetoothSerial SerialBT;
WiFiServer tcpServer(TCP_PORT);
WiFiClient tcpClients[2];

String btBuffer = "";
String usbBuffer = "";
String tcpBuffer[2];

// ==================== PRINTER STATE ====================
float currentTemp = 25.0;
float targetTemp = 0.0;
float currentX = 0.0;
float currentY = 0.0;
float currentZ = 0.0;
bool heating = false;
bool printing = false;

unsigned long lastLedBlink = 0;
bool ledState = false;
bool wifiIsAP = false;
bool btWasConnected = false;
String wifiModeText = "off";

// ==================== OUTPUT HELPERS ====================
void sendLine(const String &line) {
  Serial.println(line);
  SerialBT.println(line);
#if ENABLE_WIFI
  for (int i = 0; i < 2; i++) {
    if (tcpClients[i] && tcpClients[i].connected()) {
      tcpClients[i].println(line);
    }
  }
#endif
}

int tcpClientCount() {
  int n = 0;
#if ENABLE_WIFI
  for (int i = 0; i < 2; i++) {
    if (tcpClients[i] && tcpClients[i].connected()) n++;
  }
#endif
  return n;
}

bool anyClientConnected() {
  return SerialBT.hasClient() || tcpClientCount() > 0;
}

// ==================== LED ====================
void setLed(bool on) {
#if STATUS_LED_ACTIVE_HIGH
  digitalWrite(STATUS_LED_PIN, on ? HIGH : LOW);
#else
  digitalWrite(STATUS_LED_PIN, on ? LOW : HIGH);
#endif
}

void updateLed() {
  // Fast blink while a client is connected, slow heartbeat otherwise.
  unsigned long interval = anyClientConnected() ? 250 : 1500;
  if (millis() - lastLedBlink >= interval) {
    lastLedBlink = millis();
    ledState = !ledState;
    setLed(ledState);
  }
}

// ==================== SETUP ====================
void setupPins() {
  pinMode(PIN_X_STEP, OUTPUT);
  pinMode(PIN_X_DIR, OUTPUT);
  pinMode(PIN_Y_STEP, OUTPUT);
  pinMode(PIN_Y_DIR, OUTPUT);
  pinMode(PIN_Z_STEP, OUTPUT);
  pinMode(PIN_Z_DIR, OUTPUT);
  pinMode(PIN_E_STEP, OUTPUT);
  pinMode(PIN_E_DIR, OUTPUT);
  pinMode(PIN_X_ENDSTOP, INPUT_PULLUP);
  pinMode(PIN_Y_ENDSTOP, INPUT_PULLUP);
  pinMode(PIN_Z_ENDSTOP, INPUT_PULLUP);
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_FAN, OUTPUT);
  pinMode(STATUS_LED_PIN, OUTPUT);

  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_FAN, LOW);
  setLed(false);
}

void setupWifi() {
#if !ENABLE_WIFI
  wifiModeText = "disabled";
  return;
#else
  if (strlen(WIFI_SSID) > 0) {
    Serial.printf("Joining Wi-Fi: %s\n", WIFI_SSID);
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    unsigned long started = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - started < 15000) {
      delay(250);
      Serial.print(".");
    }
    Serial.println();
    if (WiFi.status() == WL_CONNECTED) {
      wifiIsAP = false;
      wifiModeText = "STA " + WiFi.localIP().toString();
      Serial.print("Wi-Fi connected. IP: ");
      Serial.println(WiFi.localIP());
      return;
    }
    Serial.println("Router join failed, starting access point.");
  }

  wifiIsAP = true;
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASSWORD);
  wifiModeText = "AP " + WiFi.softAPIP().toString();
  Serial.print("Access point: ");
  Serial.print(AP_SSID);
  Serial.print("  IP: ");
  Serial.println(WiFi.softAPIP());
#endif
}

void setupMdns() {
  if (MDNS.begin(MDNS_HOSTNAME)) {
    MDNS.addService("3dprinter", "tcp", TCP_PORT);
    Serial.println("mDNS: " + String(MDNS_HOSTNAME) + ".local");
  }
}

void setup() {
  Serial.begin(115200);
  btBuffer.reserve(160);
  usbBuffer.reserve(160);
  setupPins();

  SerialBT.enableSSP();
  SerialBT.setPin(BT_PIN);
  SerialBT.begin(BT_DEVICE_NAME);
  Serial.println("Bluetooth SPP started: " + String(BT_DEVICE_NAME) +
                 "  PIN: " + String(BT_PIN));

  setupWifi();
#if ENABLE_WIFI
  setupMdns();
  tcpServer.begin();
#endif

  delay(300);
  sendLine(String("3D Printer Controller ESP32 v") + FW_VERSION);
  sendLine(String("BT: ") + BT_DEVICE_NAME);
#if ENABLE_WIFI
  sendLine(String("WiFi: ") + wifiModeText + " port " + TCP_PORT);
  if (wifiIsAP) {
    sendLine(String("Join Wi-Fi: ") + AP_SSID + " / " + AP_PASSWORD);
  }
#else
  sendLine("WiFi: disabled (Bluetooth-only test build)");
#endif
  sendLine("Ready");
  sendLine("ok");
}

// ==================== INPUT ====================
void handleLine(String line) {
  line.trim();
  if (line.length() == 0) return;
  processCommand(line);
}

void readBt() {
  while (SerialBT.available()) {
    char c = (char)SerialBT.read();
    if (c == '\n' || c == '\r') {
      handleLine(btBuffer);
      btBuffer = "";
    } else if (btBuffer.length() < 150) {
      btBuffer += c;
    }
  }
}

void readUsb() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      handleLine(usbBuffer);
      usbBuffer = "";
    } else if (usbBuffer.length() < 150) {
      usbBuffer += c;
    }
  }
}

void readTcp() {
#if !ENABLE_WIFI
  return;
#else
  WiFiClient incoming = tcpServer.available();
  if (incoming) {
    bool placed = false;
    for (int i = 0; i < 2; i++) {
      if (!tcpClients[i] || !tcpClients[i].connected()) {
        tcpClients[i] = incoming;
        tcpClients[i].setNoDelay(true);
        tcpBuffer[i] = "";
        placed = true;
        Serial.println("TCP client connected");
        break;
      }
    }
    if (!placed) incoming.stop();
  }

  for (int i = 0; i < 2; i++) {
    if (!tcpClients[i]) continue;
    while (tcpClients[i].available()) {
      char c = (char)tcpClients[i].read();
      if (c == '\n' || c == '\r') {
        handleLine(tcpBuffer[i]);
        tcpBuffer[i] = "";
      } else if (tcpBuffer[i].length() < 150) {
        tcpBuffer[i] += c;
      }
    }
    if (!tcpClients[i].connected()) {
      tcpClients[i].stop();
    }
  }
#endif
}

// ==================== COMMANDS ====================
float valueAfter(const String &cmd, char axis) {
  int index = cmd.indexOf(axis);
  if (index < 0) return NAN;
  String value = "";
  for (int i = index + 1; i < cmd.length(); i++) {
    char c = cmd.charAt(i);
    if (c == ' ' || isAlpha(c)) break;
    value += c;
  }
  return value.toFloat();
}

void processCommand(String cmd) {
  cmd.trim();
  String up = cmd;
  up.toUpperCase();

  if (up.startsWith("M112")) {
    emergencyStop();
    sendLine("ok");
    return;
  }

  if (up.startsWith("M104") || up.startsWith("M140")) {
    int s = up.indexOf('S');
    if (s >= 0) {
      targetTemp = up.substring(s + 1).toFloat();
      heating = targetTemp > 0;
      sendLine(String("Target temperature: ") + targetTemp);
    }
    sendLine("ok");
    return;
  }

  if (up.startsWith("M105")) {
    sendLine("ok T:" + String(currentTemp, 1) + " /" +
             String(targetTemp, 1) + " B:25.0 /0.0");
    return;
  }

  if (up.startsWith("M109") || up.startsWith("M190")) {
    int s = up.indexOf('S');
    if (s >= 0) {
      targetTemp = up.substring(s + 1).toFloat();
      heating = targetTemp > 0;
    }
    // Do not block the G-code stream: the host only needs flow control.
    sendLine("ok");
    return;
  }

  if (up.startsWith("M106")) {
    int s = up.indexOf('S');
    int fanSpeed = (s >= 0) ? up.substring(s + 1).toInt() : 255;
    analogWrite(PIN_FAN, constrain(fanSpeed, 0, 255));
    sendLine("ok");
    return;
  }
  if (up.startsWith("M107")) {
    analogWrite(PIN_FAN, 0);
    sendLine("ok");
    return;
  }

  if (up.startsWith("M114")) {
    sendLine("ok X:" + String(currentX, 2) + " Y:" + String(currentY, 2) +
             " Z:" + String(currentZ, 2));
    return;
  }

  if (up.startsWith("M115")) {
    sendLine(String("FIRMWARE_NAME:3DPrinterController ESP32:") + FW_VERSION);
    sendLine(String("WIFI:") + wifiModeText);
    sendLine("ok");
    return;
  }

  if (up.startsWith("M84")) {
    digitalWrite(PIN_X_STEP, LOW);
    digitalWrite(PIN_Y_STEP, LOW);
    digitalWrite(PIN_Z_STEP, LOW);
    digitalWrite(PIN_E_STEP, LOW);
    sendLine("ok");
    return;
  }

  if (up.startsWith("G28")) {
    doHome();
    sendLine("ok");
    return;
  }

  if (up.startsWith("G0") || up.startsWith("G1")) {
    parseMovement(up);
    sendLine("ok");
    return;
  }

  // G21 / G90 / M82 / M83 / comments and unknown commands are accepted.
  sendLine("ok");
}

// ==================== MOVEMENT ====================
void parseMovement(const String &cmd) {
  float v;
  v = valueAfter(cmd, 'X'); if (!isnan(v)) currentX = v;
  v = valueAfter(cmd, 'Y'); if (!isnan(v)) currentY = v;
  v = valueAfter(cmd, 'Z'); if (!isnan(v)) currentZ = v;
  // E is accepted but this firmware only simulates extrusion.
  // Replace moveTo() with real stepper driver code for a real printer.
  moveTo(currentX, currentY, currentZ);
}

void moveTo(float x, float y, float z) {
  // Simulation. Real hardware: pulse STEP pins with AccelStepper/FastAccelStepper.
  (void)x; (void)y; (void)z;
}

void doHome() {
  currentX = 0;
  currentY = 0;
  currentZ = 0;
}

// ==================== TEMPERATURE ====================
void readTemperature() {
  if (heating && currentTemp < targetTemp) {
    currentTemp += 0.5;
    if (currentTemp > targetTemp) currentTemp = targetTemp;
  } else if (!heating && currentTemp > 25.0) {
    currentTemp -= 0.2;
    if (currentTemp < 25.0) currentTemp = 25.0;
  }
}

void controlHeater() {
  // Simulation only. Real hardware must use PID + thermistor safety checks.
  digitalWrite(PIN_HEATER, (heating && currentTemp < targetTemp) ? HIGH : LOW);
}

void emergencyStop() {
  heating = false;
  printing = false;
  targetTemp = 0;
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_FAN, LOW);
  digitalWrite(PIN_X_STEP, LOW);
  digitalWrite(PIN_Y_STEP, LOW);
  digitalWrite(PIN_Z_STEP, LOW);
  digitalWrite(PIN_E_STEP, LOW);
  sendLine("EMERGENCY STOP ACTIVATED");
}

// ==================== LOOP ====================
void loop() {
  readBt();
  readUsb();
#if ENABLE_WIFI
  readTcp();
#endif

  bool btNow = SerialBT.hasClient();
  if (btNow && !btWasConnected) {
    sendLine("Bluetooth connected");
    sendLine("ok");
  }
  if (!btNow && btWasConnected) {
    Serial.println("Bluetooth client disconnected");
  }
  btWasConnected = btNow;

  readTemperature();
  controlHeater();
  updateLed();

  delay(2);
}
