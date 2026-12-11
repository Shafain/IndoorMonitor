// Arduino Uno R3 + SCD41 + SSD1306 128x64 I2C OLED.
// OLED: SDA=A2, SCL=A3 (software I2C), GND=GND.
// SCD41: SDA=A4, SCL=A5 (hardware I2C), GND=GND.
// Green: D8 -> 330 ohm -> anode; cathode -> GND.
// Red:   D9 -> 330 ohm -> anode; cathode -> GND.
// LEDs reflect each fresh sample, not the desktop's timed/averaged alerts.
// Power each breakout according to its specified supply/logic voltage.
// Libraries: U8g2, Sensirion I2C SCD4x, Sensirion Core.
// Keeps the existing desktop dashboard's 115200-baud CSV protocol.
#include <Wire.h>
#include <U8x8lib.h>
#include <SensirionI2cScd4x.h>

// Constructor order is CLOCK first, then DATA.
U8X8_SSD1306_128X64_NONAME_SW_I2C oled(A3, A2, U8X8_PIN_NONE);
SensirionI2cScd4x sensor;
const uint8_t OLED_ADDRESS = 0x3C; // Change to 0x3D if required by your OLED.
const uint8_t GREEN_LED = 8, RED_LED = 9;
// Project indicator settings, not universal safety limits.
const uint16_t CO2_MAX = 1000;
const float TEMP_MIN = 20.0f, TEMP_MAX = 26.0f;
const float RH_MIN = 30.0f, RH_MAX = 60.0f;
bool started = false;
unsigned long lastSample = 0, lastAttempt = 0;

void showMessage(const char* message) {
  digitalWrite(GREEN_LED, LOW);
  digitalWrite(RED_LED, LOW);
  oled.clearDisplay();
  oled.drawString(0, 0, "INDOOR MONITOR");
  oled.drawString(0, 3, message);
}

void showReadings(uint16_t co2, float temperature, float humidity) {
  // 16 characters per row. Clear only data rows to remove old digits.
  oled.clearLine(2);
  oled.setCursor(0, 2); oled.print(F("CO2: ")); oled.print(co2); oled.print(F(" ppm"));
  oled.clearLine(4);
  oled.setCursor(0, 4); oled.print(F("Temp: ")); oled.print(temperature, 1); oled.print(F(" C"));
  oled.clearLine(6);
  oled.setCursor(0, 6); oled.print(F("RH: ")); oled.print(humidity, 1); oled.print(F(" %"));
  bool withinRange = co2 <= CO2_MAX &&
      temperature >= TEMP_MIN && temperature <= TEMP_MAX &&
      humidity >= RH_MIN && humidity <= RH_MAX;
  // Turn the other LED off before turning the selected one on.
  digitalWrite(GREEN_LED, LOW);
  digitalWrite(RED_LED, LOW);
  digitalWrite(withinRange ? GREEN_LED : RED_LED, HIGH);
  oled.clearLine(7);
  oled.drawString(0, 7, withinRange ? "IN RANGE" : "OUT OF RANGE");
}

void invalidSample(int code) {
  Serial.print(millis()); Serial.print(F(",,,,0,")); Serial.println(code);
  showMessage(code == -100 ? "Waiting for data" : "Sensor error");
  oled.setCursor(0, 5); oled.print(F("Code: ")); oled.print(code);
}

void initializeSensor() {
  lastAttempt = millis();
  sensor.wakeUp(); // An already-awake sensor can NACK this command.
  int16_t err = sensor.stopPeriodicMeasurement();
  if (!err) err = sensor.reinit();
  if (!err) err = sensor.startPeriodicMeasurement();
  started = (err == 0);
  if (err) invalidSample(err);
  else showMessage("Starting sensor");
  lastSample = millis();
}

void setup() {
  pinMode(GREEN_LED, OUTPUT);
  pinMode(RED_LED, OUTPUT);
  digitalWrite(GREEN_LED, LOW);
  digitalWrite(RED_LED, LOW);
  Serial.begin(115200);
  oled.setI2CAddress(OLED_ADDRESS << 1); // U8x8 expects the shifted address.
  oled.begin();
  oled.setPowerSave(0);
  oled.setFont(u8x8_font_chroma48medium8_r);
  showMessage("Starting...");
  Wire.begin();
  Wire.setClock(100000);
  Wire.setWireTimeout(25000, true);
  sensor.begin(Wire, SCD41_I2C_ADDR_62);
  Serial.println(F("# SCD41 + OLED A2/A3"));
  Serial.println(F("device_ms,co2_ppm,temp_c,rh_pct,valid,error"));
  delay(1000);
  initializeSensor();
}

void loop() {
  if (!started) {
    if (millis() - lastAttempt >= 10000UL) initializeSensor();
    return;
  }
  if (millis() - lastSample < 5000UL) return;
  lastSample = millis();
  bool ready = false;
  int16_t err = sensor.getDataReadyStatus(ready);
  if (err) { invalidSample(err); return; }
  if (!ready) { invalidSample(-100); return; }
  uint16_t co2 = 0;
  float temperature = 0, humidity = 0;
  err = sensor.readMeasurement(co2, temperature, humidity);
  if (err) { invalidSample(err); return; }
  if (!co2) { invalidSample(-101); return; }

  // Remove any startup/error message before showing fresh measurements.
  oled.clearLine(3); oled.clearLine(5);
  showReadings(co2, temperature, humidity);
  Serial.print(millis()); Serial.print(','); Serial.print(co2);
  Serial.print(','); Serial.print(temperature, 2);
  Serial.print(','); Serial.print(humidity, 2);
  Serial.println(F(",1,0"));
}
