// ============================================================
// Relativty firmware for BNO055
// Drop-in replacement for FastIMU "Calibrated_relativty".
// Keeps Relativty's exact HID descriptor + report format, but
// sources the quaternion from the BNO055's onboard fusion.
//
// Board: Arduino Pro Micro / Leonardo (ATmega32U4)
// IMU:   GY-BNO055 over I2C  (VIN->VCC, GND->GND, SCL->3, SDA->2)
// Addr:  0x29 (set by IMU_ADDRESS below)
// ============================================================

#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BNO055.h>
#include "HID.h"

#define IMU_ADDRESS 0x29    // 0x29 on this board (0x28 if the ADD pin is floating)
#define SerialDebug true        // true = print quaternion so you can confirm it's alive

Adafruit_BNO055 bno = Adafruit_BNO055(55, IMU_ADDRESS, &Wire);

// ---- Relativty HID report descriptor (unchanged from original) ----
static const uint8_t _hidReportDescriptor[] PROGMEM = {
  0x06, 0x03, 0x00,   // USAGE_PAGE (vendor defined)
  0x09, 0x00,         // USAGE (Undefined)
  0xa1, 0x01,         // COLLECTION (Application)
  0x15, 0x00,         //   LOGICAL_MINIMUM (0)
  0x26, 0xff, 0x00,   //   LOGICAL_MAXIMUM (255)
  0x85, 0x01,         //   REPORT_ID (1)
  0x75, 0x08,         //   REPORT_SIZE (8)
  0x95, 0x3f,         //   REPORT_COUNT (63)
  0x09, 0x00,         //   USAGE (Undefined)
  0x81, 0x02,         //   INPUT (Data,Var,Abs)
  0xc0                // END_COLLECTION
};

float quat[4];
uint8_t report[63];
uint32_t lastPrint = 0;

void setup() {
  Serial.begin(115200);

  // Register the HID device (this is what SteamVR/Relativty talks to)
  static HIDSubDescriptor node(_hidReportDescriptor, sizeof(_hidReportDescriptor));
  HID().AppendDescriptor(&node);

  Wire.begin();

  if (!bno.begin()) {
    // If this fires: wrong address (try 0x28), wiring, or a solder bridge
    while (!Serial) { ; }
    Serial.println(F("e: BNO055 not found - check wiring / address (0x28 vs 0x29)"));
    while (true) { ; }
  }

  delay(1000);
  bno.setExtCrystalUse(false);   // GY module has NO external crystal - must be false
}

void loop() {
  // BNO055 does the fusion onboard - grab the ready-made quaternion
  imu::Quaternion q = bno.getQuat();

  // Same axis order Relativty's FastIMU sketch used: W, Y, Z, X
  // Shell v2 (Dec 2026): the IMU sits flat on the back cover, which measured as a
  // 180 deg turn about X (Diagnose-IMUMount: +Y points down, +Z forward). Negating
  // the last two slots rotates it back. Old version: Relativty_BNO055.ino.bak_20261211
  quat[0] = q.w();
  quat[1] = q.y();
  quat[2] = -q.z();
  quat[3] = -q.x();

  // Pack the 4 floats (16 bytes) into the 63-byte report and send over HID
  memset(report, 0, sizeof(report));
  memcpy(report, quat, sizeof(quat));
  HID().SendReport(1, report, sizeof(report));

  // Optional: watch the numbers move in Serial Monitor @115200 to confirm tracking
  if (SerialDebug && (millis() - lastPrint > 50)) {
    lastPrint = millis();
    Serial.print(quat[0], 4); Serial.print(",");
    Serial.print(quat[1], 4); Serial.print(",");
    Serial.print(quat[2], 4); Serial.print(",");
    Serial.println(quat[3], 4);
  }
}
