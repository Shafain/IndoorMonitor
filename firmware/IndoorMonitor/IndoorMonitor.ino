// Arduino Uno R3 + Sensirion SCD41. Sensirion I2C SCD4x 1.1.0.
// SDA -> A4, SCL -> A5, VDD -> 5V, GND -> GND.
// Protocol: device_ms,co2_ppm,temp_c,rh_pct,valid,error
// Host Python application performs smoothing, rules and forecasting.
#include <Wire.h>
#include <SensirionI2cScd4x.h>
SensirionI2cScd4x sensor;
bool started = false;
unsigned long lastSample = 0, lastAttempt = 0;
void invalidSample(int code) {
  Serial.print(millis()); Serial.print(F(",,,,0,")); Serial.println(code);
}
void initializeSensor() {
  lastAttempt = millis();
  sensor.wakeUp();
  int16_t err = sensor.stopPeriodicMeasurement();
  if (!err) err = sensor.reinit();
  if (!err) err = sensor.startPeriodicMeasurement();
  started = (err == 0);
  if (err) invalidSample(err);
  lastSample = millis();
}
void setup() {
  Serial.begin(115200);
  Wire.begin(); Wire.setClock(100000);
  Wire.setWireTimeout(25000, true);
  sensor.begin(Wire, SCD41_I2C_ADDR_62);
  Serial.println(F("# IndoorMonitor real SCD41 firmware v1"));
  Serial.println(F("device_ms,co2_ppm,temp_c,rh_pct,valid,error"));
  delay(1000); initializeSensor();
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
  uint16_t co2 = 0; float temp = 0, rh = 0;
  err = sensor.readMeasurement(co2, temp, rh);
  if (err) { invalidSample(err); return; }
  if (!co2) { invalidSample(-101); return; }
  Serial.print(millis()); Serial.print(','); Serial.print(co2);
  Serial.print(','); Serial.print(temp, 2); Serial.print(','); Serial.print(rh, 2);
  Serial.println(F(",1,0"));
}
