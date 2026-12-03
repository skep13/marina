import PhotosUI
import SwiftUI
import UIKit

/// Narwhal's side of Moonwake: the security and coding chat on lab3.
/// Sessions live on lab3 behind her bridge (/narwhal/sessions...), shared
/// with Narwhal.app on the Mac: either one lists, opens and continues the
/// same chats, and watches a reply live while the other one asked for it.
/// Each message goes to the abliterated security model or to KAT-Coder,
/// picked by the bridge (or by hand). Narwhal shares nothing with Marina.

// MARK: model

struct NarwhalSession: Identifiable, Equatable, Codable {
    var id: String
    var title: String
    var updated: String
    var running = false
    var lastRoute: String?

    init(_ d: [String: Any]) {
        id = d["id"] as? String ?? ""
        title = d["title"] as? String ?? "New chat"
        updated = d["updated"] as? String ?? ""
        running = d["running"] as? Bool ?? false
        lastRoute = d["last_route"] as? String
    }

    var date: Date { ISO8601DateFormatter().date(from: updated) ?? .distantPast }
}

struct NarwhalTurn: Identifiable, Equatable, Codable {
    var id: String
    var role: String                 // "user" or "assistant"
    var text = ""
    var thinking = ""
    var route: String?
    var model: String?
    var label: String?
    var reason: String?
    var seconds: Double?
    var thinkSeconds: Double?
    var tokS: Double?
    var promptTokens: Int?
    var completionTokens: Int?
    var status = "ok"                // ok, running, error, stopped
    var error: String?
    var pending = false              // sent from here, not yet confirmed

    init(id: String, role: String, text: String = "") {
        self.id = id; self.role = role; self.text = text
    }

    init(_ d: [String: Any]) {
        func num(_ k: String) -> Double? { (d[k] as? NSNumber)?.doubleValue }
        id = d["id"] as? String ?? UUID().uuidString
        role = d["role"] as? String ?? "assistant"
        text = d["text"] as? String ?? ""
        thinking = d["thinking"] as? String ?? ""
        route = d["route"] as? String
        model = d["model"] as? String
        label = d["label"] as? String
        reason = d["reason"] as? String
        seconds = num("seconds")
        thinkSeconds = num("think_seconds")
        tokS = num("tok_s")
        promptTokens = num("prompt_tokens").map { Int($0) }
        completionTokens = num("completion_tokens").map { Int($0) }
        status = d["status"] as? String ?? "ok"
        error = d["error"] as? String
    }
}

/// Something the owner wants Narwhal to always know (projects, layouts,
/// addresses). Kept on lab3 and sent with every message, on both routes.
struct NarwhalNote: Identifiable, Equatable {
    var id: String
    var title: String
    var body: String
    var enabled: Bool
    var included: Bool               // on, and fits in the budget

    init(_ d: [String: Any]) {
        id = d["id"] as? String ?? UUID().uuidString
        title = d["title"] as? String ?? "Untitled"
        body = d["body"] as? String ?? ""
        enabled = d["enabled"] as? Bool ?? true
        included = d["included"] as? Bool ?? enabled
    }

    var preview: String {
        body.split(separator: "\n").first { !$0.trimmingCharacters(in: .whitespaces).isEmpty }.map(String.init) ?? "Empty"
    }
}

@MainActor
final class NarwhalChat: ObservableObject {
    @Published var sessions: [NarwhalSession] = []
    @Published var current: String?
    @Published var turns: [NarwhalTurn] = []
    @Published var running = false
    @Published var liveID: String?
    @Published var online: Bool?
    @Published var problem: String?
    @Published var route = "auto"           // auto, security, code, claude
    // Claude Code on lab3: what it may do and which model, kept between launches.
    static let claudeModes = [("acceptEdits", "Edit files", "Edit"), ("bypassPermissions", "Edit + run commands", "Run"),
                              ("plan", "Plan only", "Plan")]
    static let claudeModels = [("", "Default"), ("opus", "Opus"), ("sonnet", "Sonnet"), ("haiku", "Haiku"), ("fable", "Fable")]
    @Published var claudeMode = UserDefaults.standard.string(forKey: "narwhal.claudeMode") ?? "acceptEdits" {
        didSet { UserDefaults.standard.set(claudeMode, forKey: "narwhal.claudeMode") }
    }
    @Published var claudeModel = UserDefaults.standard.string(forKey: "narwhal.claudeModel") ?? "" {
        didSet { UserDefaults.standard.set(claudeModel, forKey: "narwhal.claudeModel") }
    }
    // lab3's own models: answer quickly (no thinking) or think first, and
    // whether they may search the web (SearXNG). Kept between launches.
    @Published var quick = UserDefaults.standard.bool(forKey: "narwhal.quick") {
        didSet { UserDefaults.standard.set(quick, forKey: "narwhal.quick") }
    }
    @Published var web = UserDefaults.standard.object(forKey: "narwhal.web") as? Bool ?? true {
        didSet { UserDefaults.standard.set(web, forKey: "narwhal.web") }
    }
    static let claudeEfforts = [("", "Auto"), ("low", "Low"), ("medium", "Medium"), ("high", "High"),
                                ("xhigh", "Extra high"), ("max", "Max")]
    @Published var claudeEffort = UserDefaults.standard.string(forKey: "narwhal.claudeEffort") ?? "" {
        didSet { UserDefaults.standard.set(claudeEffort, forKey: "narwhal.claudeEffort") }
    }
    /// The Claude plan's use as Claude Code last reported it: window name ->
    /// (fraction used, reset time).
    @Published var claudeUsage: [(name: String, used: Double, resets: Date?)] = []
    @Published var claudeUsageAt: Date?
    var claudeSummary: String {
        let mode = Self.claudeModes.first { $0.0 == claudeMode }?.2 ?? "Edit"
        var parts: [String] = []
        if let model = Self.claudeModels.first(where: { $0.0 == claudeModel && !$0.0.isEmpty })?.1 { parts.append(model) }
        if let e = Self.claudeEfforts.first(where: { $0.0 == claudeEffort && !$0.0.isEmpty })?.1 {
            parts.append(e == "Extra high" ? "XHigh" : e)
        }
        return (parts + [mode]).joined(separator: " · ")
    }
    /// The fullest plan window, for the ring on the chip.
    var claudeUsageTop: Double? { claudeUsage.map(\.used).max() }

    func setClaudeUsage(_ u: Any?) {
        guard let u = u as? [String: Any], let wins = u["windows"] as? [String: Any] else { return }
        let names = ["five_hour": "5-hour", "seven_day": "Week", "seven_day_opus": "Week · Opus", "seven_day_sonnet": "Week · Sonnet"]
        claudeUsage = wins.compactMap { k, v in
            guard let w = v as? [String: Any], let used = (w["used"] as? NSNumber)?.doubleValue else { return nil }
            let r = (w["resets"] as? NSNumber).map { Date(timeIntervalSince1970: $0.doubleValue) }
            return (names[k] ?? k.replacingOccurrences(of: "_", with: " "), used, r)
        }.sorted { $0.name.count < $1.name.count }
        claudeUsageAt = (u["at"] as? NSNumber).map { Date(timeIntervalSince1970: $0.doubleValue) }
    }

    // The owner's profile, kept on lab3 and shared with the Mac.
    static let profileColors: [UInt32] = [0x3ED2D3, 0xA594FF, 0xFB923C, 0x22A06B, 0xE3A43A, 0xF472B6, 0x60A5FA, 0xE6E8EC]
    @Published var profileName = UserDefaults.standard.string(forKey: "narwhal.profileName") ?? ""
    @Published var profileColor = UserDefaults.standard.string(forKey: "narwhal.profileColor") ?? "#3ed2d3"
    @Published var profilePhoto: UIImage? = UserDefaults.standard.data(forKey: "narwhal.profilePhoto").flatMap(UIImage.init(data:))

    private func applyProfile(_ r: [String: Any]) {
        profileName = r["name"] as? String ?? ""
        profileColor = r["color"] as? String ?? "#3ed2d3"
        let url = r["avatar"] as? String ?? ""
        let data = url.split(separator: ",", maxSplits: 1).last.flatMap { Data(base64Encoded: String($0)) }
        profilePhoto = url.isEmpty ? nil : data.flatMap(UIImage.init(data:))
        let d = UserDefaults.standard
        d.set(profileName, forKey: "narwhal.profileName"); d.set(profileColor, forKey: "narwhal.profileColor")
        d.set(url.isEmpty ? nil : data, forKey: "narwhal.profilePhoto")
    }

    func loadProfile() async {
        guard !demoMode else { return }
        if let r = try? await bridge.narwhalCall("narwhal/profile") as? [String: Any] { applyProfile(r) }
    }

    func saveProfile(_ change: [String: Any]) async {
        guard !demoMode else { return }
        do {
            if let r = try await bridge.narwhalCall("narwhal/profile", method: "PUT", body: change) as? [String: Any] { applyProfile(r) }
        } catch {
            problem = Chat.describe(error)
        }
    }

    /// A picked photo as a 160-point square JPEG data: URL.
    func savePhoto(_ image: UIImage) async {
        let side: CGFloat = 160
        let k = min(image.size.width, image.size.height)
        let r = UIGraphicsImageRenderer(size: CGSize(width: side, height: side), format: {
            let f = UIGraphicsImageRendererFormat(); f.scale = 1; return f }())
        let square = r.image { _ in
            let scale = side / k
            image.draw(in: CGRect(x: -(image.size.width - k) / 2 * scale, y: -(image.size.height - k) / 2 * scale,
                                  width: image.size.width * scale, height: image.size.height * scale))
        }
        guard let jpeg = square.jpegData(compressionQuality: 0.85) else { return }
        profilePhoto = square
        await saveProfile(["avatar": "data:image/jpeg;base64," + jpeg.base64EncodedString()])
    }

    func loadClaudeUsage() async {
        guard !demoMode else { return }
        if let r = try? await bridge.narwhalCall("narwhal/claude/usage") as? [String: Any] { setClaudeUsage(r["usage"]) }
    }
    @Published var context: [String: Int] = [:]
    @Published var liveFirstToken: Date?
    @Published var notes: [NarwhalNote] = []
    @Published var notesUsed = 0
    @Published var notesMax = 12_000
    static let noteMax = 8_000

    private var seq = 0
    private var followTask: Task<Void, Never>?
    private var watchTask: Task<Void, Never>?
    private var refreshTask: Task<Void, Never>?
    private var demoMode = false

    private var bridge: Bridge { Bridge(baseURL: URL(string: Settings.bridgeURL), token: Settings.token) }

    private static var dir: URL {
        let d = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }

    init() {
        // Shown at once (and when lab3 is out of reach) until the bridge answers.
        if let data = try? Data(contentsOf: Self.dir.appendingPathComponent("narwhal-sessions.json")),
           let saved = try? JSONDecoder().decode([NarwhalSession].self, from: data) {
            sessions = saved
        }
    }

    // --- connecting --------------------------------------------------------

    /// Called when the app comes to the front: follow the session list (and
    /// the open chat) live.
    func connect() {
        guard !demoMode else { return }
        if watchTask == nil {
            watchTask = Task { [weak self] in await self?.watchLoop() }
        }
        if let current, followTask == nil { follow(current) }
        Task { await importOldChat(); await refresh() }
    }

    /// Called when the app goes to the back: iOS would cut the streams anyway.
    /// Replies keep running on lab3.
    func disconnect() {
        watchTask?.cancel(); watchTask = nil
        followTask?.cancel(); followTask = nil
    }

    private func watchLoop() async {
        var delay: UInt64 = 1
        while !Task.isCancelled {
            do {
                for try await ev in try bridge.narwhalStream("narwhal/watch") {
                    delay = 1
                    if ev.type == "hello" { online = true; await refresh(); await loadNotes(); await loadClaudeUsage(); await loadProfile(); continue }
                    if ev.type == "profile" { await loadProfile(); continue }
                    if ev.type == "notes" { await loadNotes(); continue }
                    if ev.type == "claude_usage" { setClaudeUsage(ev.raw["usage"]); continue }
                    guard ev.type == "changed" else { continue }
                    if ev.raw["deleted"] as? Bool == true, ev.string("session") == current { newChat() }
                    scheduleRefresh()
                }
            } catch {
                if Task.isCancelled { return }
                online = false
                problem = Chat.describe(error)
            }
            try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
            delay = min(delay * 2, 15)
        }
    }

    private func scheduleRefresh() {
        refreshTask?.cancel()
        refreshTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 150_000_000)
            if !Task.isCancelled { await self?.refresh() }
        }
    }

    func refresh() async {
        guard !demoMode else { return }
        do {
            let r = try await bridge.narwhalCall("narwhal/sessions") as? [String: Any]
            sessions = (r?["sessions"] as? [[String: Any]] ?? []).map(NarwhalSession.init)
            online = true
            problem = nil
            if let data = try? JSONEncoder().encode(sessions) {
                try? data.write(to: Self.dir.appendingPathComponent("narwhal-sessions.json"), options: .atomic)
            }
        } catch {
            online = false
            problem = Chat.describe(error)
        }
    }

    /// The chat this phone kept on its own before sessions moved to lab3
    /// goes up once, as its own session.
    private var importing = false

    private func importOldChat() async {
        // connect() runs at launch and on every return to the front: only
        // one import may run, and the file moves away once it's done.
        guard !importing else { return }
        importing = true
        defer { importing = false }
        let old = Self.dir.appendingPathComponent("narwhal.json")
        guard let data = try? Data(contentsOf: old),
              let turns = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]], !turns.isEmpty
        else { return }
        let body = turns.map { t -> [String: Any] in
            var o: [String: Any] = ["role": t["role"] ?? "user", "text": t["text"] ?? ""]
            if let v = t["thinking"] { o["thinking"] = v }
            if let v = t["seconds"] { o["seconds"] = v }
            if let v = t["thinkSeconds"] { o["think_seconds"] = v }
            if let v = t["failed"] { o["failed"] = v }
            return o
        }
        do {
            _ = try await bridge.narwhalCall("narwhal/sessions/import", method: "POST",
                                             body: ["title": "Chat from the phone", "turns": body])
            try? FileManager.default.moveItem(at: old, to: Self.dir.appendingPathComponent("narwhal.imported.json"))
        } catch {}
    }

    // --- one session --------------------------------------------------------

    func open(_ id: String) {
        guard !demoMode else { current = id; return }
        followTask?.cancel(); followTask = nil
        current = id
        turns = []
        running = false
        liveID = nil
        Task {
            do {
                try await load(id)
                follow(id)
            } catch {
                problem = Chat.describe(error)
            }
        }
    }

    private func load(_ id: String) async throws {
        guard let s = try await bridge.narwhalCall("narwhal/sessions/\(id)") as? [String: Any], current == id else { return }
        turns = (s["turns"] as? [[String: Any]] ?? []).map(NarwhalTurn.init)
        seq = (s["seq"] as? NSNumber)?.intValue ?? 0
        running = s["running"] as? Bool ?? false
        context = s["context"] as? [String: Int] ?? context
        liveID = running ? turns.last?.id : nil
        liveFirstToken = running && !(turns.last?.text.isEmpty ?? true) ? Date() : nil
    }

    private func follow(_ id: String) {
        followTask?.cancel()
        followTask = Task { [weak self] in
            var delay: UInt64 = 1
            while !Task.isCancelled {
                guard let self, self.current == id else { return }
                do {
                    let stream = try self.bridge.narwhalStream("narwhal/sessions/\(id)/follow",
                                                               query: [URLQueryItem(name: "after", value: String(self.seq))])
                    for try await ev in stream {
                        guard self.current == id else { return }
                        delay = 1
                        await self.take(ev)
                    }
                } catch {
                    if Task.isCancelled { return }
                }
                try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
                delay = min(delay * 2, 15)
            }
        }
    }

    private func take(_ ev: BridgeEvent) async {
        if let s = ev.int("seq") { seq = s }
        let turnID = ev.string("turn_id")
        switch ev.type {
        case "resync":
            if let current { try? await load(current) }
        case "user":
            guard let d = ev.raw["turn"] as? [String: Any] else { return }
            let t = NarwhalTurn(d)
            turns.removeAll { $0.pending }
            if !turns.contains(where: { $0.id == t.id }) { turns.append(t) }
        case "start":
            guard let turnID else { return }
            var t = NarwhalTurn(id: turnID, role: "assistant")
            t.route = ev.string("route"); t.model = ev.string("model")
            t.label = ev.string("label"); t.reason = ev.string("reason"); t.status = "running"
            if let c = ev.int("context"), let r = t.route { context[r] = c }
            if let i = turns.firstIndex(where: { $0.id == turnID }) { turns[i] = t } else { turns.append(t) }
            running = true
            liveID = turnID
            liveFirstToken = nil
        case "think", "text":
            guard let i = turns.firstIndex(where: { $0.id == turnID }) else { return }
            liveFirstToken = liveFirstToken ?? Date()
            if ev.type == "think" { turns[i].thinking += ev.string("text") ?? "" }
            else { turns[i].text += ev.string("text") ?? "" }
        case "done", "stopped", "error":
            if let d = ev.raw["turn"] as? [String: Any], let i = turns.firstIndex(where: { $0.id == turnID }) {
                turns[i] = NarwhalTurn(d)
            }
            running = false
            liveID = nil
            liveFirstToken = nil
            UIImpactFeedbackGenerator(style: .light).impactOccurred()
        default: break
        }
    }

    // --- actions -------------------------------------------------------------

    func send(_ raw: String) {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !running else { return }
        if demoMode { demoReply(text); return }
        var pending = NarwhalTurn(id: "pending-\(UUID().uuidString)", role: "user", text: text)
        pending.pending = true
        turns.append(pending)
        Task {
            do {
                var id = current
                if id == nil {
                    let s = try await bridge.narwhalCall("narwhal/sessions", method: "POST", body: [:]) as? [String: Any]
                    id = s?["id"] as? String
                    guard let id else { return }
                    current = id
                    seq = 0
                    follow(id)
                }
                guard let id else { return }
                var body: [String: Any] = ["text": text, "route": route]
                if route == "claude" { body["mode"] = claudeMode; body["model"] = claudeModel; body["effort"] = claudeEffort }
                else { body["think"] = quick ? "quick" : "think"; body["web"] = web }
                _ = try await bridge.narwhalCall("narwhal/sessions/\(id)/messages", method: "POST", body: body)
            } catch {
                turns.removeAll { $0.id == pending.id }
                let busy = (error as? NarwhalError)?.status == 409
                problem = busy ? "Narwhal is still answering in this chat." : Chat.describe(error)
            }
        }
    }

    func stop() {
        guard let current, running else { return }
        if demoMode { running = false; liveID = nil; return }
        Task { _ = try? await bridge.narwhalCall("narwhal/sessions/\(current)/stop", method: "POST") }
    }

    func newChat() {
        followTask?.cancel(); followTask = nil
        current = nil
        turns = []
        running = false
        liveID = nil
    }

    func delete(_ id: String) {
        if id == current { newChat() }
        sessions.removeAll { $0.id == id }
        Task { _ = try? await bridge.narwhalCall("narwhal/sessions/\(id)", method: "DELETE"); await refresh() }
    }

    func rename(_ id: String, _ title: String) {
        let t = title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        if let i = sessions.firstIndex(where: { $0.id == id }) { sessions[i].title = t }
        Task { _ = try? await bridge.narwhalCall("narwhal/sessions/\(id)", method: "PATCH", body: ["title": t]) }
    }

    func retry(_ turn: NarwhalTurn) {
        guard let i = turns.firstIndex(of: turn),
              let q = turns[..<i].last(where: { $0.role == "user" }) else { return }
        send(q.text)
    }

    // --- notes ---------------------------------------------------------------

    func loadNotes() async {
        guard !demoMode else { return }
        do {
            let r = try await bridge.narwhalCall("narwhal/notes") as? [String: Any]
            notes = (r?["notes"] as? [[String: Any]] ?? []).map(NarwhalNote.init)
            notesUsed = (r?["used_chars"] as? NSNumber)?.intValue ?? 0
            notesMax = (r?["max_chars"] as? NSNumber)?.intValue ?? 12_000
        } catch {
            problem = Chat.describe(error)
        }
    }

    func addNote() async -> NarwhalNote? {
        if demoMode {
            let n = NarwhalNote(["id": UUID().uuidString, "title": "Untitled", "body": ""])
            notes.append(n); return n
        }
        do {
            let d = try await bridge.narwhalCall("narwhal/notes", method: "POST", body: ["title": "Untitled", "body": ""])
            guard let d = d as? [String: Any] else { return nil }
            let n = NarwhalNote(d)
            notes.append(n)
            return n
        } catch {
            problem = "Couldn't add a note: " + Chat.describe(error)
            return nil
        }
    }

    /// Saves a note's text or switches it on/off. Returns false if it failed.
    @discardableResult
    func saveNote(_ id: String, title: String? = nil, body: String? = nil, enabled: Bool? = nil) async -> Bool {
        var patch: [String: Any] = [:]
        if let title { patch["title"] = title.trimmingCharacters(in: .whitespaces).isEmpty ? "Untitled" : title }
        if let body { patch["body"] = body }
        if let enabled { patch["enabled"] = enabled }
        if demoMode {
            if let i = notes.firstIndex(where: { $0.id == id }) {
                if let t = patch["title"] as? String { notes[i].title = t }
                if let body { notes[i].body = body }
                if let enabled { notes[i].enabled = enabled; notes[i].included = enabled }
            }
            return true
        }
        do {
            let d = try await bridge.narwhalCall("narwhal/notes/\(id)", method: "PATCH", body: patch)
            if let d = d as? [String: Any], let i = notes.firstIndex(where: { $0.id == id }) {
                let included = notes[i].included
                notes[i] = NarwhalNote(d)
                notes[i].included = included        // the listing says; it comes with the watch event
            }
            return true
        } catch {
            problem = "Couldn't save the note: " + Chat.describe(error)
            return false
        }
    }

    func deleteNote(_ id: String) {
        notes.removeAll { $0.id == id }
        guard !demoMode else { return }
        Task {
            do { _ = try await bridge.narwhalCall("narwhal/notes/\(id)", method: "DELETE") }
            catch { problem = "Couldn't delete the note: " + Chat.describe(error) }
            await loadNotes()
        }
    }

    // --- the meter -------------------------------------------------------------

    var title: String { sessions.first { $0.id == current }?.title ?? (current == nil ? "New chat" : "") }

    /// Context used: the last finished answer's prompt + reply tokens (exact,
    /// from llama-server), plus an estimate for what is streaming now.
    var contextUsed: (used: Int, window: Int, estimated: Bool) {
        let doneIndex = turns.lastIndex { $0.role == "assistant" && ($0.promptTokens ?? 0) + ($0.completionTokens ?? 0) > 0 }
        var used = 0
        if let i = doneIndex { used = (turns[i].promptTokens ?? 0) + (turns[i].completionTokens ?? 0) }
        let after = turns[((doneIndex ?? -1) + 1)...]
        let extra = after.reduce(0) { $0 + ($1.text.count + $1.thinking.count) / 4 }
        let r = turns.last { $0.id == liveID }?.route ?? (route != "auto" ? route : turns.last { $0.role == "assistant" }?.route ?? "security")
        return (used + extra, context[r] ?? 131_072, extra > 0 || doneIndex == nil)
    }

    var speed: String? {
        if let id = liveID, let first = liveFirstToken, let t = turns.first(where: { $0.id == id }) {
            let secs = Date().timeIntervalSince(first)
            guard secs > 0.5 else { return nil }
            let rate = Double(t.text.count + t.thinking.count) / 4 / secs
            return "~\(rate >= 10 ? String(Int(rate)) : String(format: "%.1f", rate)) tok/s"
        }
        return turns.last { $0.role == "assistant" && $0.tokS != nil }?.tokS.map { String(format: "%.1f tok/s", $0) }
    }

    // --- demo --------------------------------------------------------------

    #if DEBUG
    /// For looking at the screen in the simulator: `-demoNarwhal`.
    func demo() {
        demoMode = true
        online = true
        let now = ISO8601DateFormatter().string(from: Date())
        let old = ISO8601DateFormatter().string(from: Date().addingTimeInterval(-86_400 * 3))
        sessions = [
            NarwhalSession(["id": "a", "title": "SMB enumeration on the lab subnet", "updated": now, "last_route": "security"]),
            NarwhalSession(["id": "b", "title": "Refactor the port scanner into async", "updated": now, "last_route": "code", "running": true]),
            NarwhalSession(["id": "c", "title": "Kerberoasting detection in Sentinel", "updated": old]),
        ]
        current = "a"
        context = ["security": 131_072, "code": 131_072]
        var u = NarwhalTurn(id: "u1", role: "user", text: "How do I enumerate SMB shares on 10.0.4.12 without creds?")
        u.status = "ok"
        var a = NarwhalTurn(id: "a1", role: "assistant",
                            text: "Start with what a null session gives you.\n\n### 1. List shares\n```bash\nsmbclient -N -L //10.0.4.12\nnxc smb 10.0.4.12 -u '' -p '' --shares\n```\n\n| Share | Null | Guest |\n|---|---|---|\n| `IPC$` | read | read |\n| `Users` | – | read |\n\nIf **signing is disabled**, relaying is your next step.")
        a.thinking = "Null session first, then guest. List shares, then RID cycling."
        a.route = "security"; a.label = "Narwhal · abliterated"; a.seconds = 21.4; a.thinkSeconds = 6
        a.tokS = 24.6; a.promptTokens = 1840; a.completionTokens = 412
        var u2 = NarwhalTurn(id: "u2", role: "user", text: "Now write a Python script that does that for a list of hosts")
        u2.status = "ok"
        var live = NarwhalTurn(id: "a2", role: "assistant", text: "Here's a small wrapper around `nxc`:\n\n```python\nimport subprocess\n\ndef shares(host):\n    out = subprocess.run([\"nxc\", \"smb\", host")
        live.thinking = "Loop hosts, call nxc, parse the share table."
        live.route = "code"; live.label = "KAT-Coder"; live.status = "running"
        turns = [u, a, u2, live]
        notes = [
            NarwhalNote(["id": "n1", "title": "Homelab", "included": true,
                         "body": "lab3   192.168.1.15   Proxmox, llama-swap :8080\nlab2   192.168.1.131  Mint desktop\nTailscale: lab3 100.82.175.98"]),
            NarwhalNote(["id": "n2", "title": "Narwhal repo", "included": true,
                         "body": "~/narwhal\n  app/       Rust Mac app\n  songbird/  security model + RAG\n  forge/     coding agent"]),
            NarwhalNote(["id": "n3", "title": "Old CTF box", "enabled": false, "body": "10.10.11.42, retired"]),
        ]
        notesUsed = 412
        running = true
        liveID = "a2"
        liveFirstToken = Date().addingTimeInterval(-3)
    }

    private func demoReply(_ text: String) {
        var u = NarwhalTurn(id: UUID().uuidString, role: "user", text: text)
        u.status = "ok"
        turns.append(u)
    }
    #else
    private func demoReply(_ text: String) {}
    #endif
}
