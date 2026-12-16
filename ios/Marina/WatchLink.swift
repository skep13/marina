import CoreBluetooth
import Foundation
import Network
import UIKit

/// Feeds the Moonwake Watch (ESP32-S3 AMOLED, `~/amoled-watch`) over
/// Bluetooth, so the watch needs no Wi-Fi of its own. The watch already has
/// this phone's notifications (ANCS) and time (CTS) over the same link; this
/// adds what only the bridge knows: Narwhal sessions, Claude usage, Marina's
/// latest message, and whether the labs are up.
///
/// The watch drives it: when this app subscribes, and every two minutes after,
/// it notifies `{"req":"refresh"}` and the app answers with one JSON snapshot.
/// iOS wakes the app in the background for those notifications
/// (bluetooth-central), so it works with Moonwake closed.
final class WatchLink: NSObject, ObservableObject {
    static let shared = WatchLink()

    enum State: Equatable { case off, searching, connecting, linked, unauthorized }
    @Published private(set) var state: State = .off
    @Published private(set) var lastSent: Date?
    @Published private(set) var watchName: String?

    static let service = CBUUID(string: "6d6f6f6e-7761-6b65-7761-746368000001")
    static let dataChar = CBUUID(string: "6d6f6f6e-7761-6b65-7761-746368000002")
    static let controlChar = CBUUID(string: "6d6f6f6e-7761-6b65-7761-746368000003")
    private static let watchNameValue = "Moonwake Watch"
    private static let savedKey = "watchPeripheral"

    /// Machines the watch's Labs app shows. Checked by opening a TCP
    /// connection to SSH (iOS apps can't ping).
    static let labs: [(name: String, host: String)] = [
        ("lab1", "192.168.1.10"),
        ("lab3", "192.168.1.13"),
        ("lab4", "192.168.1.66"),
        ("desktop", "192.168.1.131"),
    ]

    private var central: CBCentralManager!
    private var watch: CBPeripheral?
    private var data: CBCharacteristic?
    private var control: CBCharacteristic?
    private var pushing = false
    private var pushAgain = false

    private var bridge: Bridge { Bridge(baseURL: URL(string: Settings.bridgeURL), token: Settings.token) }

    /// Call once at launch. Uses state restoration, so iOS can relaunch the
    /// app in the background when the watch asks for something.
    func start() {
        guard central == nil else { return }
        central = CBCentralManager(delegate: self, queue: .main, options: [
            CBCentralManagerOptionRestoreIdentifierKey: "moonwake.watch",
            CBCentralManagerOptionShowPowerAlertKey: false,
        ])
    }

    /// Forget the watch (it'll be found again on the next start).
    func forget() {
        UserDefaults.standard.removeObject(forKey: Self.savedKey)
        if let watch { central.cancelPeripheralConnection(watch) }
        watch = nil
        find()
    }

    // MARK: finding the watch

    private func find() {
        guard central.state == .poweredOn else { return }
        // 1. The watch we used before: a pending connect never times out,
        //    so iOS links us whenever it's in range, even in the background.
        if let s = UserDefaults.standard.string(forKey: Self.savedKey), let id = UUID(uuidString: s),
           let p = central.retrievePeripherals(withIdentifiers: [id]).first {
            return use(p)
        }
        // 2. Already connected to iOS for notifications (paired in Settings).
        let connected = central.retrieveConnectedPeripherals(withServices: [Self.service])
            + central.retrieveConnectedPeripherals(withServices: [CBUUID(string: "1800")])
                .filter { $0.name == Self.watchNameValue }
        if let p = connected.first { return use(p) }
        // 3. Scan for it by name (works while the app is open).
        state = .searching
        central.scanForPeripherals(withServices: nil, options: nil)
    }

    private func use(_ p: CBPeripheral) {
        central.stopScan()
        watch = p
        p.delegate = self
        watchName = p.name
        UserDefaults.standard.set(p.identifier.uuidString, forKey: Self.savedKey)
        state = .connecting
        if p.state != .connected { central.connect(p, options: nil) } else { p.discoverServices([Self.service]) }
    }

    // MARK: answering the watch

    private func handle(_ request: [String: Any]) {
        switch request["req"] as? String {
        case "stop":
            guard let id = request["id"] as? String else { return }
            let b = bridge
            background { [self] in
                _ = try? await b.narwhalCall("narwhal/sessions/\(id)/stop", method: "POST")
                await MainActor.run { self.push() }
            }
        case "refresh":
            push()
        default:
            break
        }
    }

    /// Gather a snapshot and write it to the watch. One at a time; a request
    /// that arrives meanwhile gets one more round.
    func push() {
        guard state == .linked else { return }
        if pushing { pushAgain = true; return }
        pushing = true
        background { [self] in
            let snapshot = await self.snapshot()
            await MainActor.run {
                self.write(snapshot)
                self.pushing = false
                if self.pushAgain { self.pushAgain = false; self.push() }
            }
        }
    }

    /// Runs work with a little background time, so a refresh the watch asked
    /// for while the app is suspended still finishes.
    private func background(_ work: @escaping () async -> Void) {
        Task { @MainActor in
            var task = UIBackgroundTaskIdentifier.invalid
            task = UIApplication.shared.beginBackgroundTask(withName: "watch") {
                UIApplication.shared.endBackgroundTask(task)
            }
            await work()
            UIApplication.shared.endBackgroundTask(task)
        }
    }

    private func write(_ json: Data) {
        guard let watch, let data, watch.state == .connected else { return }
        // Frames: one flag byte (1 = first, 2 = last), then a slice of the JSON.
        let room = max(19, watch.maximumWriteValueLength(for: .withResponse) - 1)
        var offset = 0
        repeat {
            let end = min(offset + room, json.count)
            var flags: UInt8 = 0
            if offset == 0 { flags |= 1 }
            if end == json.count { flags |= 2 }
            var frame = Data([flags])
            frame.append(json.subdata(in: offset..<end))
            watch.writeValue(frame, for: data, type: .withResponse)
            offset = end
        } while offset < json.count
        lastSent = Date()
    }

    // MARK: the snapshot

    private func snapshot() async -> Data {
        let b = bridge
        async let usageCall = try? b.narwhalCall("narwhal/claude/usage") as? [String: Any]
        async let historyCall = try? b.history()
        async let labsCall = Self.checkLabs()

        var out: [String: Any] = [:]
        var bridgeError = ""
        var sessions: [String: Any]?
        do {
            sessions = try await b.narwhalCall("narwhal/sessions") as? [String: Any]
        } catch {
            bridgeError = Self.short(await MainActor.run { Chat.describe(error) })
        }
        out["bridge"] = bridgeError
        let usage = await usageCall
        let history = await historyCall

        if let list = sessions?["sessions"] as? [[String: Any]] {
            let sorted = list.sorted {
                let r0 = $0["running"] as? Bool ?? false, r1 = $1["running"] as? Bool ?? false
                if r0 != r1 { return r0 }
                return Self.number($0["updated"]) > Self.number($1["updated"])
            }
            out["sessions"] = sorted.prefix(8).map { s -> [String: Any] in
                [
                    "id": Self.clip(s["id"] as? String ?? "", 39),
                    "title": Self.clip(s["title"] as? String ?? "", 63),
                    "preview": Self.clip(s["preview"] as? String ?? "", 95),
                    "running": s["running"] as? Bool ?? false,
                    "turns": s["turns"] as? Int ?? 0,
                ]
            }
        }

        if let u = usage?["usage"] as? [String: Any], let windows = u["windows"] as? [String: Any] {
            let order = ["five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet"]
            let keys = windows.keys.sorted { (order.firstIndex(of: $0) ?? 99, $0) < (order.firstIndex(of: $1) ?? 99, $1) }
            out["usage"] = keys.prefix(4).compactMap { k -> [String: Any]? in
                guard let w = windows[k] as? [String: Any] else { return nil }
                return ["name": Self.clip(k, 23), "used": Self.number(w["used"]), "resets": Self.number(w["resets"])]
            }
        } else if bridgeError.isEmpty {
            out["usage"] = []
        }

        if let last = history?.last(where: { $0.role == "assistant" }) {
            out["marina"] = ["text": Self.clip(last.content, 399), "at": Self.unix(last.at)]
        }

        out["labs"] = await labsCall
        return (try? JSONSerialization.data(withJSONObject: out)) ?? Data("{}".utf8)
    }

    private static func checkLabs() async -> [[String: Any]] {
        await withTaskGroup(of: (Int, [String: Any]).self) { group in
            for (i, lab) in labs.enumerated() {
                group.addTask {
                    let ms = await reach(lab.host, port: 22)
                    var row: [String: Any] = ["name": lab.name, "host": lab.host,
                                              "state": ms == nil ? "down" : "up",
                                              "checked": Date().timeIntervalSince1970]
                    if let ms { row["ms"] = ms }
                    return (i, row)
                }
            }
            var rows = [(Int, [String: Any])]()
            for await r in group { rows.append(r) }
            return rows.sorted { $0.0 < $1.0 }.map(\.1)
        }
    }

    /// Milliseconds to open a TCP connection, or nil if it didn't within 3 s.
    private static func reach(_ host: String, port: UInt16) async -> Int? {
        await withCheckedContinuation { cont in
            let conn = NWConnection(host: NWEndpoint.Host(host), port: NWEndpoint.Port(rawValue: port)!, using: .tcp)
            let start = Date()
            var done = false
            let finish: (Int?) -> Void = { ms in
                guard !done else { return }
                done = true
                conn.cancel()
                cont.resume(returning: ms)
            }
            let q = DispatchQueue(label: "watch.reach")
            conn.stateUpdateHandler = { st in
                switch st {
                case .ready: finish(Int(Date().timeIntervalSince(start) * 1000))
                case .failed, .cancelled: finish(nil)
                default: break
                }
            }
            conn.start(queue: q)
            q.asyncAfter(deadline: .now() + 3) { finish(nil) }
        }
    }

    // MARK: helpers

    /// Cut to at most `bytes` of UTF-8 without splitting a character (the
    /// watch's buffers are fixed size).
    private static func clip(_ s: String, _ bytes: Int) -> String {
        var out = s.replacingOccurrences(of: "\n", with: " ")
        while out.utf8.count > bytes { out.removeLast() }
        return out
    }

    private static func short(_ s: String) -> String { clip(s, 47) }

    private static func number(_ v: Any?) -> Double {
        if let n = v as? NSNumber { return n.doubleValue }
        if let s = v as? String { return unix(s) }
        return 0
    }

    private static func unix(_ iso: String?) -> Double {
        guard let iso else { return 0 }
        let f = ISO8601DateFormatter()
        if let d = f.date(from: iso) { return d.timeIntervalSince1970 }
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.date(from: iso)?.timeIntervalSince1970 ?? 0
    }
}

extension WatchLink: CBCentralManagerDelegate {
    func centralManagerDidUpdateState(_ c: CBCentralManager) {
        switch c.state {
        case .poweredOn: find()
        case .unauthorized: state = .unauthorized
        default: state = .off
        }
    }

    func centralManager(_ c: CBCentralManager, willRestoreState dict: [String: Any]) {
        if let p = (dict[CBCentralManagerRestoredStatePeripheralsKey] as? [CBPeripheral])?.first {
            watch = p
            p.delegate = self
        }
    }

    func centralManager(_ c: CBCentralManager, didDiscover p: CBPeripheral,
                        advertisementData ad: [String: Any], rssi: NSNumber) {
        let name = ad[CBAdvertisementDataLocalNameKey] as? String ?? p.name
        if name == Self.watchNameValue { use(p) }
    }

    func centralManager(_ c: CBCentralManager, didConnect p: CBPeripheral) {
        p.discoverServices([Self.service])
    }

    func centralManager(_ c: CBCentralManager, didFailToConnect p: CBPeripheral, error: Error?) {
        state = .connecting
        c.connect(p, options: nil)
    }

    func centralManager(_ c: CBCentralManager, didDisconnectPeripheral p: CBPeripheral, error: Error?) {
        data = nil
        control = nil
        state = .connecting
        c.connect(p, options: nil)   // reconnects whenever the watch is back
    }
}

extension WatchLink: CBPeripheralDelegate {
    func peripheral(_ p: CBPeripheral, didDiscoverServices error: Error?) {
        guard let s = p.services?.first(where: { $0.uuid == Self.service }) else { return }
        p.discoverCharacteristics([Self.dataChar, Self.controlChar], for: s)
    }

    func peripheral(_ p: CBPeripheral, didDiscoverCharacteristicsFor s: CBService, error: Error?) {
        for ch in s.characteristics ?? [] {
            if ch.uuid == Self.dataChar { data = ch }
            if ch.uuid == Self.controlChar { control = ch; p.setNotifyValue(true, for: ch) }
        }
    }

    func peripheral(_ p: CBPeripheral, didUpdateNotificationStateFor ch: CBCharacteristic, error: Error?) {
        guard ch.uuid == Self.controlChar else { return }
        state = ch.isNotifying ? .linked : .connecting
        watchName = p.name
    }

    func peripheral(_ p: CBPeripheral, didUpdateValueFor ch: CBCharacteristic, error: Error?) {
        guard ch.uuid == Self.controlChar, let v = ch.value,
              let req = try? JSONSerialization.jsonObject(with: v) as? [String: Any] else { return }
        handle(req)
    }

    func peripheral(_ p: CBPeripheral, didModifyServices invalidated: [CBService]) {
        p.discoverServices([Self.service])
    }
}
