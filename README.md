# Indoor Monitor

A clear view of your room: CO₂, temperature, humidity, and one understandable overall result. Includes an Apple-inspired responsive **web dashboard**, a **native SwiftUI iPhone/iPad app**, and the original Python desktop study tools.

The Uno and SCD41 stay connected to your laptop. A local Python service supplies the same measurements and assessment to both new interfaces. No cloud account or ESP32 is required for this setup.

## Run the web version

Requires Python 3.10+; the repository includes pyserial in `vendor/`. No npm install or web build is needed.

```powershell
cd C:\Users\ishaf\Documents\Codex\IndoorMonitor
python bridge.py --port COM6
```

Open **http://localhost:8765**. Replace COM6 if Windows assigns a different port. Close Arduino Serial Monitor and the old desktop app first: only one application can read the USB serial port at a time. The bridge reconnects automatically after a disconnect.

To explore without hardware:

```powershell
python bridge.py --demo
```

Demo cycles through normal readings, high CO₂, high temperature, and high humidity. A persistent **DEMO** label distinguishes simulated values. Recordings created in demo mode are always marked `demo`, even if Study is selected, and cannot enter the existing study-training pipeline. Stop with Ctrl+C.

The dashboard provides:

- Overall conditions, individual statuses, target ranges, and suggested next steps.
- CO₂, temperature, and humidity trends over 15 or 60 minutes, with gaps for missing data.
- Trial/study recording controls and CSV exports of new and existing recordings.
- Light/dark appearance following the device, keyboard focus, text status labels, and responsive phone navigation.

## What the overall result means

| Measurement | Project target, inclusive |
| --- | --- |
| CO₂ | ≤ 1,000 ppm |
| Temperature | 20–26 °C |
| Relative humidity | 30–60% |

**Good** requires all three current readings to be in range. **Needs attention** means at least one is outside its range; the interface names the affected measurement and suggests an action. **Unknown** means data is missing, invalid, disconnected, or older than 7 seconds. A reading of 2,286 ppm therefore immediately needs attention even when temperature and humidity are normal.

These are the existing project's comfort targets, **not a health/safety certification or a measure of every indoor pollutant**. The immediate assessment is separate from the original desktop app's six-sample mean and 60-second ventilation alert. The new clients use the shared server assessment; both additionally expire stale displays locally if their network connection stops working.

## Native iOS app

The source and shared Xcode scheme are in `ios/IndoorMonitor.xcodeproj`. Requires **iOS 17+ and Xcode 15+ on a Mac**. Windows cannot build, sign, or run an iOS simulator.

1. On your Mac, open `ios/IndoorMonitor.xcodeproj` and select the IndoorMonitor scheme.
2. In Signing & Capabilities, choose your development team and a unique bundle identifier if needed.
3. Select an iPhone simulator or your connected iPhone, then Run.
4. On the laptop attached to the Uno, enable the bridge for your trusted local Wi-Fi network:

```powershell
$env:INDOOR_MONITOR_TOKEN = 'replace-with-a-long-random-private-token'
python bridge.py --port COM6 --host 0.0.0.0
```

Use a randomly generated token of at least 16 characters; don't reuse the example. To test with simulated readings, add `--demo`.

5. In the iPhone app's **Settings**, enter the laptop's local IPv4 address and port, for example `http://192.168.1.20:8765`, and the same token. Tap **Save and connect**. Allow local-network access when iOS asks. The token is stored in the device Keychain.
6. Keep the laptop running and both devices on the same trusted Wi-Fi. If Windows Firewall asks, permit the Python service only on your private network. The application does not change firewall rules automatically.

The native app includes overview, accessible measurement cards, native Charts, recording controls, a recordings list, CSV sharing, and connection settings. It pauses network polling in the background and waits for fresh data on return. In the simulator on the **same Mac as the bridge**, localhost works; on a physical phone, localhost refers to the phone, so use the laptop address.

The same LAN URL also opens the web version on a phone. Enter the token in web Settings; it stays in tab memory only. This development bridge uses HTTP on a **trusted LAN only**; don't expose port 8765 to the internet. Local-network ATS exceptions are restricted to local hostnames/private IPv4 ranges. For deployment outside the LAN, add HTTPS and a production authentication/service layer.

An App Store release still needs device testing, signing, app icons, privacy details, and App Store submission. This repository provides the native app project, not an already signed IPA or App Store listing.

## Data and compatibility

The serial format is unchanged: `device_ms,co2_ppm,temp_c,rh_pct,valid,error` at 115200 baud. Header/comment lines are skipped. No firmware upload or wiring change is required for the dashboard.

The bridge records in `data/<session>/readings.csv` plus `session.json`. Files are flushed on every sample. Cleanly finished sessions are marked completed; interrupted sessions remain incomplete. The CSV contains timestamp, elapsed time, device time, the three measurements, validity, and errors. It is compatible with the existing model's required input columns. The desktop recorder retains its additional event, occupancy, raw-serial, mean, and forecast data.

The original desktop app, training, forecasting, and study workflow remain available; see [README.txt](README.txt). The web/iOS release does not yet expose model training or forecasts. Start either the desktop reader or the bridge, never both on the same port. Existing recorded files are preserved; newly generated data, logs, and caches are ignored by Git.

## Development and validation

```powershell
python -m pip install numpy
python -m unittest discover -v
node --check web/app.js
```

On a Mac, build without signing for the simulator:

```sh
xcodebuild -project ios/IndoorMonitor.xcodeproj -scheme IndoorMonitor -sdk iphonesimulator -configuration Debug -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

GitHub Actions runs the service tests, JavaScript syntax check, and iOS simulator build. See [DESIGN.md](DESIGN.md) for design decisions and accessibility checks.

## Structure

| Path | Purpose |
| --- | --- |
| `conditions.py` | Shared assessment and project targets |
| `bridge.py` | USB reader, HTTP API, local recording, web serving |
| `web/` | Dependency-free responsive web interface |
| `ios/` | Native SwiftUI app, Charts, Keychain, Xcode project |
| `core.py`, `model.py`, `desktop.py` | Existing desktop analysis and study tools |
| `test_bridge.py`, `test_monitor.py` | Rule, data-integrity, service, and existing model tests |

Design direction follows [dickwu/apple-design-skill](https://github.com/dickwu/apple-design-skill), with original application code and layout. Native SF Symbols are used only in the native app; the web version uses its own mark and text/vector icons. This is an independent project, not an Apple product.
