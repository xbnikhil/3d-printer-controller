/*
 * 3D Printer Firmware for ESP32 38-Pin Board
 * Connection: Bluetooth Serial (SPP) only
 * 
 * Pair with Windows PC -> appears as virtual COM port
 * EXE sends G-code -> ESP32 executes -> replies "ok"
 */

#include "BluetoothSerial.h"

#if !defined(CONFIG_BT_ENABLED) || !defined(CONFIG_BLUEDROID_ENABLED)
#error Bluetooth is not enabled! Please run `make menuconfig` to enable it
#endif

BluetoothSerial SerialBT;

// ==================== CONFIGURATION ====================
const char* BT_DEVICE_NAME = "3D_Printer_ESP32";
const unsigned long BAUD_RATE = 115200;

// Pin assignments (38-pin ESP32 Dev Kit)
// Adjust these to match your actual printer wiring
const int PIN_X_STEP = 18;
const int PIN_X_DIR = 19;
const int PIN_Y_STEP = 21;
const int PIN_Y_DIR = 22;
const int PIN_Z_STEP = 23;
const int PIN_Z_DIR = 5;
const int PIN_E_STEP = 13;   // Extruder step
const int PIN_E_DIR = 12;    // Extruder dir
const int PIN_X_ENDSTOP = 34;
const int PIN_Y_ENDSTOP = 35;
const int PIN_Z_ENDSTOP = 36;
const int PIN_HEATER = 25;   // MOSFET gate for nozzle heater (via middleman)
const int PIN_FAN = 26;      // Cooling fan
const int PIN_THERMISTOR = 33; // Analog input for temperature

// ==================== STATE ====================
String inputString = "";
bool stringComplete = false;
float currentTemp = 25.0;
float targetTemp = 0.0;
float currentX = 0.0;
float currentY = 0.0;
float currentZ = 0.0;
bool heating = false;
bool printing = false;

// ==================== SETUP ====================
void setup() {
  // Start Bluetooth Serial
  SerialBT.begin(BT_DEVICE_NAME);

  // Set pin modes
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

  // Default states
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_FAN, LOW);

  // Reserve buffer
  inputString.reserve(200);

  // Send ready message
  SerialBT.println("3D Printer Ready");
  SerialBT.println("BT Device: " + String(BT_DEVICE_NAME));
  SerialBT.println("ok");
}

// ==================== LOOP ====================
void loop() {
  // Read Bluetooth data
  while (SerialBT.available()) {
    char inChar = (char)SerialBT.read();
    if (inChar == '\n' || inChar == '\r') {
      if (inputString.length() > 0) {
        stringComplete = true;
      }
    } else {
      inputString += inChar;
    }

    if (stringComplete) {
      processCommand(inputString);
      inputString = "";
      stringComplete = false;
    }
  }

  // Simulate temperature reading (replace with real thermistor code)
  readTemperature();

  // Handle heater PWM
  controlHeater();

  // Small delay for stability
  delay(10);
}

// ==================== COMMAND PROCESSING ====================
void processCommand(String cmd) {
  cmd.trim();
  cmd.toUpperCase();

  // Echo received command (debug)
  SerialBT.print("Received: ");
  SerialBT.println(cmd);

  // Emergency stop
  if (cmd.startsWith("M112")) {
    emergencyStop();
    SerialBT.println("ok");
    return;
  }

  // Set temperature: M104 S200
  if (cmd.startsWith("M104")) {
    int sIndex = cmd.indexOf('S');
    if (sIndex >= 0) {
      targetTemp = cmd.substring(sIndex + 1).toFloat();
      heating = true;
      SerialBT.print("Heating to ");
      SerialBT.print(targetTemp);
      SerialBT.println(" C");
    }
    SerialBT.println("ok");
    return;
  }

  // Read temperature: M105
  if (cmd.startsWith("M105")) {
    SerialBT.print("ok T:");
    SerialBT.print(currentTemp);
    SerialBT.print(" /");
    SerialBT.print(targetTemp);
    SerialBT.println();
    return;
  }

  // Get position: M114
  if (cmd.startsWith("M114")) {
    SerialBT.print("ok X:");
    SerialBT.print(currentX);
    SerialBT.print(" Y:");
    SerialBT.print(currentY);
    SerialBT.print(" Z:");
    SerialBT.print(currentZ);
    SerialBT.println();
    return;
  }

  // Wait for temperature: M190 S200 (bed) or M109 S200 (nozzle)
  if (cmd.startsWith("M109") || cmd.startsWith("M190")) {
    int sIndex = cmd.indexOf('S');
    if (sIndex >= 0) {
      targetTemp = cmd.substring(sIndex + 1).toFloat();
      heating = true;
      // Wait until reached (simplified)
      while (currentTemp < targetTemp - 5) {
        readTemperature();
        controlHeater();
        delay(100);
      }
    }
    SerialBT.println("ok");
    return;
  }

  // Fan control: M106 S255
  if (cmd.startsWith("M106")) {
    int sIndex = cmd.indexOf('S');
    int fanSpeed = (sIndex >= 0) ? cmd.substring(sIndex + 1).toInt() : 255;
    analogWrite(PIN_FAN, fanSpeed);
    SerialBT.println("ok");
    return;
  }

  // Fan off: M107
  if (cmd.startsWith("M107")) {
    analogWrite(PIN_FAN, 0);
    SerialBT.println("ok");
    return;
  }

  // Movement: G1 X10 Y20 Z0 F3000
  if (cmd.startsWith("G1") || cmd.startsWith("G0")) {
    parseMovement(cmd);
    return;
  }

  // Home: G28
  if (cmd.startsWith("G28")) {
    doHome();
    SerialBT.println("ok");
    return;
  }

  // Extrude/retract: G1 E10 F300
  // Handled in parseMovement for E axis

  // Unknown command
  SerialBT.println("ok");
}

// ==================== MOVEMENT ====================
void parseMovement(String cmd) {
  float newX = currentX;
  float newY = currentY;
  float newZ = currentZ;
  float newE = 0.0;

  // Parse X
  int xIndex = cmd.indexOf('X');
  if (xIndex >= 0) newX = getValueAfter(cmd, xIndex);

  // Parse Y
  int yIndex = cmd.indexOf('Y');
  if (yIndex >= 0) newY = getValueAfter(cmd, yIndex);

  // Parse Z
  int zIndex = cmd.indexOf('Z');
  if (zIndex >= 0) newZ = getValueAfter(cmd, zIndex);

  // Parse E (extruder)
  int eIndex = cmd.indexOf('E');
  if (eIndex >= 0) newE = getValueAfter(cmd, eIndex);

  // Move to position (simulated - replace with real stepper code)
  moveTo(newX, newY, newZ, newE);

  currentX = newX;
  currentY = newY;
  currentZ = newZ;

  SerialBT.println("ok");
}

float getValueAfter(String cmd, int index) {
  String value = "";
  for (int i = index + 1; i < cmd.length(); i++) {
    char c = cmd.charAt(i);
    if (c == ' ' || c == 'X' || c == 'Y' || c == 'Z' || c == 'E' || c == 'F') break;
    value += c;
  }
  return value.toFloat();
}

void moveTo(float x, float y, float z, float e) {
  // TODO: Replace with real stepper driver code (AccelStepper, etc.)
  // This is a simulation for testing Bluetooth communication
  SerialBT.print("Moving to X:");
  SerialBT.print(x);
  SerialBT.print(" Y:");
  SerialBT.print(y);
  SerialBT.print(" Z:");
  SerialBT.print(z);
  SerialBT.print(" E:");
  SerialBT.println(e);
  
  delay(100); // Simulate move time
}

void doHome() {
  // TODO: Replace with real homing using endstops
  SerialBT.println("Homing...");
  delay(500);
  currentX = 0;
  currentY = 0;
  currentZ = 0;
  SerialBT.println("Homed ok");
}

// ==================== TEMPERATURE ====================
void readTemperature() {
  // TODO: Replace with real thermistor reading (analogRead + lookup table)
  // For now, simulate temperature rising toward target
  if (heating && currentTemp < targetTemp) {
    currentTemp += 0.5;
    if (currentTemp > targetTemp) currentTemp = targetTemp;
  } else if (!heating && currentTemp > 25.0) {
    currentTemp -= 0.2;
    if (currentTemp < 25.0) currentTemp = 25.0;
  }
}

void controlHeater() {
  if (heating && currentTemp < targetTemp) {
    digitalWrite(PIN_HEATER, HIGH);
  } else {
    digitalWrite(PIN_HEATER, LOW);
  }
}

// ==================== EMERGENCY STOP ====================
void emergencyStop() {
  heating = false;
  printing = false;
  digitalWrite(PIN_HEATER, LOW);
  digitalWrite(PIN_FAN, LOW);
  digitalWrite(PIN_X_STEP, LOW);
  digitalWrite(PIN_Y_STEP, LOW);
  digitalWrite(PIN_Z_STEP, LOW);
  digitalWrite(PIN_E_STEP, LOW);
  SerialBT.println("EMERGENCY STOP ACTIVATED");
}