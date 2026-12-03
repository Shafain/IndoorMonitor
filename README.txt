INDOOR MONITOR — ARDUINO UNO R3 AND SCD41

START
Double-click Start Monitor.bat. The connected Uno is currently COM6.
Close Arduino Serial Monitor first: only one application can own the port.
The application opens a TRIAL recording automatically and stores everything
on this laptop. Close the dashboard to finish and save the trial session.
If Windows assigns a different port, choose it and click Connect.

HARDWARE
SCD41 SDA -> Uno A4; SCL -> A5; VDD -> 5V; GND -> GND.
This wiring describes the user's current breakout and already-working setup.
Do not remove the white sensor membrane. Keep away from direct breath,
sunlight, window drafts and heat from the Uno. Do not recalibrate to an
assumed indoor CO2 level. Verify measurement accuracy with a reference device.

DATA
data/<session>/readings.csv contains all received samples and missing-sample
markers. timestamp is the PC local time with UTC offset; elapsed_s is
monotonic session time; device_ms is the Uno time since boot. Raw values,
validity, errors, averages, alerts and predictions are separate columns.
serial_raw.txt preserves incoming text. events.csv records conditions and
alert-state changes. session.json records metadata and completion status.
Unknown occupancy/ventilation stays explicitly unknown until entered.
Files are flushed after each row. A crashed session remains incomplete and
is excluded from automatic training. No data is uploaded to an online service.

ALERTS
Cards show current raw measurements. Graphs show raw and six-sample averages.
Rules operate on six consecutive valid samples (a causal moving average):
CO2 >1000 ppm continuously 60 seconds activates the ventilation alert;
CO2 <900 ppm continuously 60 seconds clears it. Equality does not qualify.
Temperature outside 20–26 C or RH outside 30–60% activates comfort alerts.
These are project settings, not universal safety limits or ASHRAE compliance.
One invalid/missed packet marks data OUTDATED; two mark it UNAVAILABLE.
Alerts and forecasting are suspended on interruption, windows and timers
reset. A complete fresh six-sample window is needed to resume analysis.
Missing detection uses a 2-second transport allowance beyond each 5-second
interval; startup allows 9 seconds. A disconnected port becomes unavailable.
Rule timers use monotonic timestamps. Microcontroller restarts reset analysis.
The onboard LED is not controlled by this firmware; alerts are on the PC.

STUDY SESSIONS
Finish the initial trial. Select study, enter room/people/ventilation, then
Start session. Record 45–60 minutes. Update conditions and Save conditions /
note whenever occupancy or ventilation changes. Finish session when done.
Collect six distinct real sessions. Trial data is never treated as study data.
Record reference device model, calibration status, side-by-side measurements
and any deviations in the notes. Do not label unvalidated readings as accurate.

FORECASTING
Forecast stays NOT TRAINED until six completed study sessions of >=45 minutes
exist. Train + evaluate uses the earliest four for training and next two for
testing. It never mixes windows across sessions. Inputs: current smoothed CO2,
1/3/5-minute lagged smoothed CO2, and a five-minute trend. Target: measured raw
CO2 300 seconds later. Scaling is fitted only to training data. Models need
about 5.5 minutes of consecutive valid live data before a prediction appears.
A forecast warning means prediction >1000 while current smoothed CO2 <1000.
reports/evaluation.json reports model and persistence RMSE, precision, recall,
false warnings per valid hour, and lead time. test_predictions.csv preserves
individual held-out predictions. Null means a metric is undefined.
Warning episodes are grouped; repeat warnings for one event count once.
Events are raw CO2 >1000 for >=60 seconds. Rule latency/reference accuracy
remain separate experiments. No forecast performance is claimed in advance.

CODE AND ENVIRONMENT
desktop.py: tkinter desktop dashboard and CSV recording.
core.py: parsing, smoothing, alerts and forecast features.
model.py: chronological training and held-out evaluation.
firmware/IndoorMonitor/IndoorMonitor.ino: real sensor CSV firmware.
vendor/: pyserial 3.5 from PyPI with its license.
Existing Python: C:\Python315\python.exe, with numpy and matplotlib.
Tests: python -m unittest -v test_monitor.py (from this folder).
Firmware requires Arduino AVR core 1.8.8, Sensirion I2C SCD4x 1.1.0 and
Sensirion Core 0.7.3, already present on this laptop.
Firmware startup retries after failures. Error -100 means not ready; -101
means invalid zero CO2. Other numeric errors come from the Sensirion library.

NEXT EXPERIMENTS
1. Verify a continuous trial recording and missing-data behavior.
2. Arrange reference-device comparison and document warm-up/calibration.
3. Collect six 45–60 minute study sessions with condition notes.
4. Train, compare with persistence, and report real held-out results.
5. Measure alert latency separately and update the project report honestly.
