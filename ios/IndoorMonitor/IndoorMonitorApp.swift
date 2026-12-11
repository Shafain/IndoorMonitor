import SwiftUI
import Charts
import Security

struct Metric: Decodable, Identifiable {
    let key: String
    let label: String
    let unit: String
    let value: Double?
    let state: String
    var id: String { key }
    var formatted: String {
        guard let value else { return "—" }
        return value.formatted(.number.precision(.fractionLength(key == "co2" ? 0 : 1)))
    }
    var target: String {
        switch key { case "co2": "≤ 1,000 ppm"; case "temperature": "20–26 °C"; default: "30–60 %" }
    }
    var status: String {
        switch state { case "good": "In range"; case "low": "Too low"; case "high": "Too high"; default: "No reading" }
    }
    var symbol: String {
        switch key { case "co2": "wind"; case "temperature": "thermometer.medium"; default: "humidity" }
    }
}
struct Assessment: Decodable {
    let state, title, summary: String
    let actions: [String]
    let metrics: [Metric]
    static let unknown = Assessment(state: "unknown", title: "Conditions unknown", summary: "Waiting for a fresh, valid reading.", actions: ["Check your monitor and the connection to your laptop."], metrics: [Metric(key: "co2", label: "Carbon dioxide", unit: "ppm", value: nil, state: "unknown"), Metric(key: "temperature", label: "Temperature", unit: "°C", value: nil, state: "unknown"), Metric(key: "humidity", label: "Relative humidity", unit: "%", value: nil, state: "unknown")])
}
struct Reading: Decodable {
    let timestamp: String
    let co2, temperature, humidity: Double?
    var date: Date? { ISO8601DateFormatter.fractional.date(from: timestamp) }
    func value(_ key: String) -> Double? { key == "co2" ? co2 : key == "temperature" ? temperature : humidity }
}
extension ISO8601DateFormatter {
    static var fractional: ISO8601DateFormatter {
        let formatter = ISO8601DateFormatter(); formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]; return formatter
    }
}
struct Recording: Decodable, Identifiable {
    let id, kind, room: String
    let startedAt: String
    let completed: Bool
    let durationS: Double
    var dateLabel: String {
        (ISO8601DateFormatter.fractional.date(from: startedAt) ?? ISO8601DateFormatter().date(from: startedAt))?.formatted(date: .abbreviated, time: .shortened) ?? startedAt
    }
}
struct Snapshot: Decodable {
    let source: String
    let connected, fresh: Bool
    let ageSeconds: Double?
    let message: String
    let assessment: Assessment
    let history: [Reading]
    let session: Recording?
}
enum BridgeError: LocalizedError {
    case message(String)
    var errorDescription: String? { if case let .message(text) = self { text } else { "Connection failed." } }
}
enum TokenVault {
    private static let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "IndoorMonitor.bridge", kSecAttrAccount as String: "access-token"]
    static func read() -> String {
        var q = query; q[kSecReturnData as String] = true; q[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &result) == errSecSuccess, let data = result as? Data else { return "" }
        return String(data: data, encoding: .utf8) ?? ""
    }
    static func save(_ token: String) throws {
        SecItemDelete(query as CFDictionary)
        guard !token.isEmpty else { return }
        var q = query; q[kSecValueData as String] = Data(token.utf8); q[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        guard SecItemAdd(q as CFDictionary, nil) == errSecSuccess else { throw BridgeError.message("The access token could not be saved securely.") }
    }
}
@MainActor final class MonitorStore: ObservableObject {
    @Published var snapshot: Snapshot?
    @Published var recordings: [Recording] = []
    @Published var connection = "Connect to your laptop in Settings."
    @Published var error: String?
    @Published var busy = false
    @Published var baseURL = UserDefaults.standard.string(forKey: "bridgeURL") ?? ""
    @Published var token = TokenVault.read()
    private var receivedAt = Date.distantPast
    private var loop: Task<Void, Never>?
    private var revision = 0
    private let decoder: JSONDecoder = { let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d }()
    func assessment(at now: Date) -> Assessment {
        guard let s = snapshot, s.fresh, let age = s.ageSeconds,
              now.timeIntervalSince(receivedAt) < 7, age + now.timeIntervalSince(receivedAt) <= 7 else { return .unknown }
        return s.assessment
    }
    func endpoint(_ path: String) throws -> URL {
        let raw = baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let parts = URLComponents(string: raw), ["http", "https"].contains(parts.scheme?.lowercased() ?? ""),
              let host = parts.host, !host.isEmpty, parts.user == nil, parts.password == nil,
              parts.query == nil, parts.fragment == nil, parts.path.isEmpty || parts.path == "/",
              let base = parts.url else { throw BridgeError.message("Enter the laptop address, for example http://192.168.1.20:8765.") }
        return base.appendingPathComponent("api/" + path)
    }
    func request(_ path: String, body: [String: String]? = nil) async throws -> Data {
        var req = URLRequest(url: try endpoint(path)); req.timeoutInterval = 5; req.cachePolicy = .reloadIgnoringLocalCacheData
        if !token.isEmpty { req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization") }
        if let body { req.httpMethod = "POST"; req.setValue("application/json", forHTTPHeaderField: "Content-Type"); req.httpBody = try JSONEncoder().encode(body) }
        let (data, response) = try await URLSession.shared.data(for: req)
        guard let response = response as? HTTPURLResponse, response.statusCode == 200 else {
            let message = (try? JSONSerialization.jsonObject(with: data) as? [String: String])?["error"]
            throw BridgeError.message(message ?? "The bridge could not complete this request.")
        }
        return data
    }
    func refresh() async {
        let version = revision
        do {
            let next = try decoder.decode(Snapshot.self, from: await request("status"))
            guard !Task.isCancelled, version == revision else { return }
            snapshot = next; receivedAt = Date(); connection = next.message
        } catch {
            guard !Task.isCancelled, version == revision else { return }
            snapshot = nil; connection = "Unable to connect. Check the laptop address, access token, and Wi-Fi."
        }
    }
    func start() {
        loop?.cancel()
        loop = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refresh()
                do { try await Task.sleep(for: .seconds(2)) } catch { break }
            }
        }
    }
    func pause() { loop?.cancel(); loop = nil; snapshot = nil }
    func connect() {
        do { _ = try endpoint("status"); try TokenVault.save(token); UserDefaults.standard.set(baseURL, forKey: "bridgeURL"); revision += 1; snapshot = nil; start() }
        catch { self.error = error.localizedDescription }
    }
    func loadRecordings() async {
        do { recordings = try decoder.decode([Recording].self, from: await request("sessions")) }
        catch { self.error = error.localizedDescription }
    }
    func record(room: String, kind: String) async {
        busy = true; defer { busy = false }
        do { _ = try await request("sessions/start", body: ["room":room,"kind":kind]); await refresh() }
        catch { self.error = error.localizedDescription }
    }
    func finish() async {
        busy = true; defer { busy = false }
        do { _ = try await request("sessions/finish", body: [:]); await refresh(); await loadRecordings() }
        catch { self.error = error.localizedDescription }
    }
    func export(_ recording: Recording) async -> URL? {
        do {
            guard recording.id.range(of: "^[A-Za-z0-9_-]+$", options: .regularExpression) != nil else { throw BridgeError.message("Invalid recording identifier.") }
            let data = try await request("sessions/\(recording.id)/csv")
            let file = FileManager.default.temporaryDirectory.appendingPathComponent(recording.id + ".csv")
            try data.write(to: file, options: .atomic); return file
        } catch { self.error = error.localizedDescription; return nil }
    }
}

@main struct IndoorMonitorApp: App {
    @StateObject private var store = MonitorStore()
    @Environment(\.scenePhase) private var phase
    var body: some Scene {
        WindowGroup {
            TabView {
                OverviewView().tabItem { Label("Overview", systemImage: "square.grid.2x2") }
                RecordingsView().tabItem { Label("Recordings", systemImage: "clock") }
                SettingsView().tabItem { Label("Settings", systemImage: "gearshape") }
            }
            .environmentObject(store)
            .task { store.start() }
            .onChange(of: phase) { _, next in if next == .active { store.start() } else { store.pause() } }
            .alert("Indoor Monitor", isPresented: Binding(get: { store.error != nil }, set: { if !$0 { store.error = nil } })) { Button("OK") { store.error = nil } } message: { Text(store.error ?? "") }
        }
    }
}
struct Card<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View { VStack(alignment: .leading, spacing: 14) { content }.frame(maxWidth: .infinity, alignment: .leading).padding(20).background(Color(uiColor: .secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 22)) }
}
struct StatusColor: ViewModifier {
    let state: String
    @Environment(\.colorScheme) private var scheme
    func body(content: Content) -> some View {
        content.foregroundStyle(state == "good" ? (scheme == .dark ? Color(red:0.48,green:0.84,blue:0.63) : Color(red:0.09,green:0.42,blue:0.27)) : ["bad","high","low"].contains(state) ? (scheme == .dark ? Color(red:1,green:0.67,blue:0.63) : Color(red:0.65,green:0.17,blue:0.13)) : Color.secondary)
    }
}
struct OverviewView: View {
    @EnvironmentObject private var store: MonitorStore
    @State private var room = "My room"
    @State private var kind = "trial"
    @State private var metric = "co2"
    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 1)) { context in
                let a = store.assessment(at: context.date)
                ScrollView {
                    VStack(alignment: .leading, spacing: 16) {
                        Text("A little clarity about the air around you.").foregroundStyle(.secondary)
                        if store.snapshot?.source == "demo" { Label("DEMO · Simulated readings", systemImage: "testtube.2").font(.callout.bold()).padding().frame(maxWidth: .infinity).background(Color(uiColor: .tertiarySystemFill), in: RoundedRectangle(cornerRadius: 14)) }
                        Card {
                            HStack { Text("OVERALL CONDITIONS").font(.caption.weight(.semibold)); Spacer(); Image(systemName: a.state == "good" ? "checkmark.circle" : a.state == "bad" ? "exclamationmark.circle" : "questionmark.circle").font(.title) }
                            Text(a.title).font(.title.bold()).fixedSize(horizontal: false, vertical: true)
                            Text(a.summary).font(.subheadline)
                            Text(a.state == "unknown" ? "No current assessment" : "Based on all three measurements").font(.caption)
                        }.modifier(StatusColor(state: a.state))
                        ForEach(a.metrics) { m in
                            Card {
                                Label(m.label, systemImage: m.symbol).font(.headline)
                                ViewThatFits(in: .horizontal) {
                                    HStack(alignment: .firstTextBaseline) { metricValue(m); Spacer(); metricStatus(m) }
                                    VStack(alignment: .leading, spacing: 8) { metricValue(m); metricStatus(m) }
                                }
                                Text("Target " + m.target).font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        Card {
                            Text("Recent readings").font(.headline)
                            Picker("Measurement", selection: $metric) { Text("CO₂").tag("co2"); Text("Temperature").tag("temperature"); Text("Humidity").tag("humidity") }.pickerStyle(.segmented)
                            TrendView(readings: store.snapshot?.history ?? [], metric: metric)
                            Text("Last 15 minutes · Gaps indicate unavailable data.").font(.caption).foregroundStyle(.secondary)
                        }
                        Card {
                            Text("What you can do").font(.headline)
                            ForEach(a.actions, id: \.self) { action in Label(action, systemImage: "arrow.right.circle").font(.subheadline).fixedSize(horizontal: false, vertical: true) }
                            Divider()
                            Text("Project comfort targets, not a certification of air quality or health.").font(.caption).foregroundStyle(.secondary)
                        }
                        Card {
                            Text("Keep a record").font(.headline)
                            if let session = store.snapshot?.session {
                                Text("Recording \(session.room) · \(session.kind)").font(.subheadline)
                                Button("Finish recording") { Task { await store.finish() } }.buttonStyle(.borderedProminent).disabled(store.busy)
                            } else {
                                TextField("Room name", text: $room).textFieldStyle(.roundedBorder).accessibilityLabel("Room name")
                                Picker("Session type", selection: $kind) { Text("Trial").tag("trial"); Text("Study").tag("study") }.pickerStyle(.segmented)
                                Button("Start recording") { Task { await store.record(room: room, kind: kind) } }.buttonStyle(.borderedProminent).disabled(store.snapshot == nil || store.busy || room.trimmingCharacters(in: .whitespaces).isEmpty || room.count > 80)
                            }
                        }
                        Text(store.connection).font(.caption).foregroundStyle(.secondary)
                    }.padding()
                }.background(Color(uiColor: .systemGroupedBackground)).refreshable { await store.refresh() }
            }.navigationTitle("Room overview")
        }
    }
    private func metricValue(_ m: Metric) -> some View { (Text(m.formatted).font(.largeTitle.weight(.semibold)) + Text(" " + m.unit).font(.body)).monospacedDigit() }
    private func metricStatus(_ m: Metric) -> some View { Label(m.status, systemImage: m.state == "good" ? "checkmark.circle" : m.state == "unknown" ? "minus.circle" : "exclamationmark.circle").font(.subheadline).modifier(StatusColor(state: m.state)) }
}
struct TrendPoint: Identifiable { let id: Int; let date: Date; let value: Double; let segment: Int }
struct TrendView: View {
    let readings: [Reading]
    let metric: String
    private var points: [TrendPoint] {
        var result: [TrendPoint] = [], segment = 0
        var previous: Date?
        for (index, row) in readings.enumerated() {
            guard let date = row.date, date >= Date().addingTimeInterval(-900), let value = row.value(metric) else { segment += 1; previous = nil; continue }
            if let previous, date.timeIntervalSince(previous) > 7.5 { segment += 1 }
            result.append(TrendPoint(id: index, date: date, value: value, segment: segment)); previous = date
        }
        return result
    }
    var body: some View {
        if points.isEmpty { ContentUnavailableView("No recent readings", systemImage: "chart.xyaxis.line", description: Text("Your trend appears when data arrives.")).frame(height: 180) }
        else {
            Chart(points) { p in
                LineMark(x: .value("Time", p.date), y: .value(metric == "co2" ? "CO₂, ppm" : metric == "temperature" ? "Temperature, °C" : "Humidity, %", p.value), series: .value("Continuous readings", p.segment)).foregroundStyle(Color.accentColor)
                PointMark(x: .value("Time", p.date), y: .value("Reading", p.value)).symbolSize(8).foregroundStyle(Color.accentColor)
            }.chartXScale(domain: Date().addingTimeInterval(-900)...Date()).frame(height: 180).accessibilityLabel("Recent \(metric) measurements")
        }
    }
}
struct RecordingsView: View {
    @EnvironmentObject private var store: MonitorStore
    var body: some View {
        NavigationStack {
            List {
                if store.recordings.isEmpty { ContentUnavailableView("No recordings loaded", systemImage: "clock", description: Text("Connect to your laptop, then start a recording from Overview.")) }
                ForEach(store.recordings) { recording in RecordingRow(recording: recording) }
            }.navigationTitle("Recordings").task { if !store.baseURL.isEmpty { await store.loadRecordings() } }.refreshable { await store.loadRecordings() }
            .toolbar { Button("Refresh", systemImage: "arrow.clockwise") { Task { await store.loadRecordings() } } }
        }
    }
}
struct RecordingRow: View {
    @EnvironmentObject private var store: MonitorStore
    let recording: Recording
    @State private var file: URL?
    @State private var downloading = false
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(recording.room).font(.headline)
            Text(recording.dateLabel).font(.subheadline).foregroundStyle(.secondary)
            Text("\(recording.kind.uppercased()) · \(recording.completed ? "\(Int(recording.durationS / 60)) min" : "In progress / incomplete")").font(.caption).foregroundStyle(.secondary)
            if let file { ShareLink("Share CSV", item: file).padding(.vertical, 8) }
            else { Button(downloading ? "Preparing…" : "Prepare CSV export") { downloading = true; Task { file = await store.export(recording); downloading = false } }.disabled(downloading).padding(.vertical, 8) }
        }.padding(.vertical, 8)
    }
}
struct SettingsView: View {
    @EnvironmentObject private var store: MonitorStore
    @State private var address = ""
    @State private var accessToken = ""
    var body: some View {
        NavigationStack {
            Form {
                Section { TextField("http://192.168.1.20:8765", text: $address).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled().accessibilityLabel("Laptop bridge address")
                    SecureField("Bridge access token", text: $accessToken).textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button("Save and connect") { store.baseURL = address; store.token = accessToken; store.connect() }
                    Text(store.connection).font(.footnote).foregroundStyle(.secondary)
                } header: { Text("Your laptop") } footer: { Text("Keep the Arduino connected to your laptop and run the bridge with LAN access enabled. Use the same trusted Wi-Fi network. Your token is saved in the iPhone Keychain.") }
                Section("Project comfort targets") {
                    LabeledContent("Carbon dioxide", value: "≤ 1,000 ppm")
                    LabeledContent("Temperature", value: "20–26 °C")
                    LabeledContent("Relative humidity", value: "30–60 %")
                    Text("Good requires all three readings to be in range. Any reading outside its range needs attention. Missing, invalid, or older than 7 seconds means Unknown.").font(.footnote)
                }
                Section("About your data") {
                    Text("Recordings stay on your laptop unless you explicitly export them. Demo recordings are labelled and excluded from study data.")
                    Text("This immediate assessment is separate from the desktop app’s timed ventilation alert. The project ranges are not a health or safety certification.").font(.footnote).foregroundStyle(.secondary)
                }
            }.navigationTitle("Settings").onAppear { address = store.baseURL; accessToken = store.token }
        }
    }
}
