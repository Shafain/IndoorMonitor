# Indoor

Indoor shows live CO₂, temperature and relative humidity from the Arduino Uno R3 and SCD41. Each card and graph uses the USB sample produced when the firmware updates the OLED. CO₂ displays in whole ppm, and temperature and humidity display to one decimal. The serial packet contains two decimal places, so a value near a rounding boundary can differ from the OLED by one last digit. The browser polls every two seconds.

## Run on the laptop

Connect the Uno and close other apps using its serial port. In the repository folder run:

```powershell
python bridge.py --port COM7
```

Open http://localhost:8765. Use the port assigned to the Uno in Device Manager if it changes. Python 3.10+ and the bundled pyserial driver are sufficient. Close the bridge with Ctrl+C before using the [desktop study tools](README.txt).

## Read the dashboard

Good requires CO₂ at or below 1,000 ppm, temperature from 20 to 26 °C and humidity from 30 to 60%. Any reading outside these project ranges needs attention. Invalid packets, a disconnected sensor and readings older than seven seconds give an unknown assessment. The desktop's timed ventilation alert still uses a six-sample average.

The overview includes recent samples and a selectable 15-minute or one-hour chart. Recordings lists saved sessions and exports CSV. Hardware shows a scroll-controlled schematic of the enclosure, OLED, sensor, lens and Uno. The brand artwork is [Indoor.png](Indoor.png).

For access on trusted Wi-Fi, set the environment variable INDOOR_MONITOR_TOKEN to a private random token of at least 16 characters and start the bridge with --host 0.0.0.0. Open the laptop's local IP on port 8765 and enter the token in Settings. Use the loopback default for this laptop alone.

## Verify

Run python -m unittest discover -v with NumPy installed for the existing model tests, and node --check web/app.js for the dashboard. Recordings remain under data/.
