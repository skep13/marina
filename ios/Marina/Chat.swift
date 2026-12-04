import SwiftUI
import AudioToolbox
import UserNotifications

struct Message: Identifiable, Equatable {
    enum Role { case you, marina, note }
    let id = UUID()
    var role: Role
    var text: String
    var at = Date()
    var live = false        // still streaming in
    var unprompted = false  // she started it
    var photo: UIImage? = nil   // a photo you sent her, this session
    var sentPhoto = false       // you sent one (from history: the picture itself isn't kept)
}

/// How the bridge notes a photo in what you said.
let photoNote = "(sent you a photo)"

/// Text with the bridge's photo note taken off, and whether it had one. The
/// saved note can carry her description of the photo, "(sent you a photo: a
/// grey cat) look", which is for her memory, not your bubble.
func withoutPhotoNote(_ text: String) -> (String, Bool) {
    let open = String(photoNote.dropLast())   // "(sent you a photo"
    guard text.hasPrefix(open), let close = text.firstIndex(of: ")") else { return (text, false) }
    return (String(text[text.index(after: close)...]).trimmingCharacters(in: .whitespaces), true)
}

/// One thing she did while working: a command, a file, a look at the screen.
struct Step: Identifiable, Equatable {
    let id = UUID()
    let text: String
    let where_: String      // "vm" for the machine she works on, "mac" for theirs
    var done = false
    var at = Date()
}

struct Ask: Identifiable {
    let id: String
    let where_: String
    let text: String
}

/// The conversation: sends what you type or say to the bridge, shows her
/// reply as it streams, and hands each sentence to the avatar to speak.
@MainActor
final class Chat: ObservableObject {
    enum Link: Equatable { case unknown, ok(String), down(String) }

    @Published var messages: [Message] = []
    @Published var link: Link = .unknown
    @Published var busy = false { didSet { if busy { handsFree.paused = true } } }
    @Published var activity: String?
    @Published var steps: [Step] = []
    @Published var workspace: String?          // the machine she works on, e.g. "lab2"
    @Published var ask: Ask?
    @Published var preset = "default"
    @Published var presets: [Personality] = []
    /// She doesn't speak up on her own (timers and reminders still come).
    /// The bridge forgets it when it restarts, so it's read back on connect.
    @Published var quiet = false
    struct Personality: Identifiable { let name: String; let label: String; var id: String { name } }
    @Published var voiceOn = Settings.voiceOn { didSet { Settings.voiceOn = voiceOn } }

    let avatar: AvatarController
    let recorder = Recorder()
    let handsFree = HandsFree()
    private let voice = NativeVoice()
    /// How long after she answers you can carry on without saying her name.
    static let followSeconds: TimeInterval = 8
    private var bridge: Bridge
    private var current: Task<Void, Never>?
    private var idleTask: Task<Void, Never>?
    private var chunksPlayed = 0
    private var generation = 0      // so a cancelled reply can't tidy up after the next one
    var foreground = true

    init(avatar: AvatarController) {
        self.avatar = avatar
        bridge = Bridge(baseURL: URL(string: Settings.bridgeURL), token: Settings.token)
        handsFree.onPhrase = { [weak self] wav, follow in self?.hear(wav, follow: follow) }
        handsFree.onBarge = { [weak self] in self?.bargedIn() ?? false }
    }

    // MARK: hands-free

    func toggleHandsFree() {
        Task {
            if handsFree.on {
                handsFree.stop()
                note("Hands-free off.")
            } else {
                await handsFree.start()
                if let problem = handsFree.problem { note(problem); return }
                note("Hands-free on: say \"Marina, …\" any time, even with the screen locked.")
            }
            Settings.handsFree = handsFree.on
            presence(foreground || handsFree.on)
        }
    }

    /// One phrase the mic picked up. Most of it isn't for her, and nothing
    /// shows unless she answers.
    /// A phrase is on its way to the bridge and she hasn't started answering.
    private var hearing = false

    private func hear(_ wav: Data, follow: Bool) {
        guard !busy, !hearing else { handsFree.ready(); return }
        // Stop listening until this one is answered or dropped: each new
        // phrase cancels the reply before it, so talking on while she was
        // still thinking left you with no answer at all.
        hearing = true
        handsFree.paused = true
        Task {
            defer {
                hearing = false
                if !busy { handsFree.paused = false }
            }
            do {
                let stream = try bridge.hear(wav, follow: follow, any: Settings.noNameNeeded)
                var events = stream.makeAsyncIterator()
                guard let first = try await events.next() else { handsFree.ready(); return }
                switch first.type {
                case "ignored":
                    handsFree.ready()
                case "wake":
                    // Her name on its own: she's listening for the rest.
                    handsFree.followUntil = Date().addingTimeInterval(Self.followSeconds)
                    Chime.play()
                    handsFree.ready()
                case "error":
                    handsFree.ready()
                default:
                    interruptIfSpeaking()
                    // It was for her: an "mm-hm" now, so there's no dead air
                    // while she thinks.
                    if voiceOn, let clip = backchannelClips.randomElement() {
                        backchannel = Task { await self.voice.play(clip) }
                    }
                    let rest = AsyncThrowingStream<BridgeEvent, Error> { c in
                        c.yield(first)
                        Task { @MainActor in
                            do { while let e = try await events.next() { c.yield(e) }; c.finish() }
                            catch { c.finish(throwing: error) }
                        }
                    }
                    run { rest }
                }
            } catch {
                handsFree.ready()
                if case .ok = link { link = .down(Self.describe(error)) }
            }
        }
    }

    // MARK: connection

    func reconfigure() {
        bridge.baseURL = URL(string: Settings.bridgeURL)
        bridge.token = Settings.token
        link = .unknown
        Task { await connect() }
    }

    private var backchannelClips: [String] = []
    /// The "mm-hm" playing natively; her reply waits for it, because starting
    /// the page's audio over our own player left the page silent.
    private var backchannel: Task<Void, Never>?
    /// False when the page's audio wouldn't start: her sentences play natively.
    private var avatarAudio = true

    func loadPresets() async {
        guard let p = try? await bridge.presets() else { return }
        presets = p.all.map { Personality(name: $0.name, label: $0.label) }
        preset = p.current
        backchannelClips = (try? await bridge.backchannel()) ?? []
    }

    /// For screens that talk to the bridge themselves, like her memory.
    var api: Bridge { bridge }

    func setQuiet(_ on: Bool) {
        quiet = on
        Task {
            do {
                try await bridge.post("idle/mute", json: ["muted": on])
                note(on ? "Quiet: she won't start conversations until you turn this off."
                        : "She can start conversations again.")
            } catch {
                quiet = !on
                note("Couldn't change that: \(Self.describe(error))")
            }
        }
    }

    func setPreset(_ name: String) {
        Task {
            try? await bridge.post("preset", json: ["name": name])
            await loadPresets()
        }
    }

    func connect() async {
        do {
            let h = try await bridge.health()
            let model = h["model"] as? String ?? "ready"
            workspace = h["workspace"] as? String
            quiet = (h["idle"] as? [String: Any])?["muted"] as? Bool ?? false
            link = .ok(model)
            if foreground || handsFree.on { presence(true) }
            if messages.isEmpty { await loadHistory() }
            startIdle()
            Task { try? await bridge.post("warmup") }
            Task { await loadPresets() }
        } catch {
            link = .down(Self.describe(error))
        }
    }

    private func loadHistory() async {
        guard let past = try? await bridge.history() else { return }
        let iso = ISO8601DateFormatter()
        messages = past.suffix(40).map { m in
            let (text, photo) = m.role == "user" ? withoutPhotoNote(m.content) : (m.content, false)
            return Message(role: m.role == "user" ? .you : .marina,
                           text: text,
                           at: m.at.flatMap { iso.date(from: $0) } ?? Date(),
                           sentPhoto: photo)
        }
    }

    /// While the app is open she can speak first: timers, follow-ups, openers.
    func startIdle() {
        guard idleTask == nil else { return }
        idleTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                if self.busy { try? await Task.sleep(for: .seconds(2)); continue }
                do {
                    var started = false
                    for try await ev in try self.bridge.idle() {
                        if ev.type == "disabled" { try? await Task.sleep(for: .seconds(60)); break }
                        guard ev.type == "chunk" else { continue }
                        if self.busy && !started { break }   // you got there first
                        if !started {
                            started = true
                            self.busy = true
                            self.messages.append(Message(role: .marina, text: "", live: true, unprompted: true))
                            if self.voiceOn && self.foreground { await self.avatar.begin() }
                        }
                        await self.take(ev)
                    }
                    if started { await self.finish(notify: true) }
                    try? await Task.sleep(for: .seconds(1.5))
                } catch {
                    if Task.isCancelled { return }
                    if case .ok = self.link { self.link = .down(Self.describe(error)) }
                    try? await Task.sleep(for: .seconds(8))
                    await self.connect()
                }
            }
        }
    }

    func stopIdle() { idleTask?.cancel(); idleTask = nil }

    /// Tells the bridge whether you can hear her here. In the background her
    /// reminders and messages go to the phone as ntfy pushes instead.
    func presence(_ front: Bool) {
        let bridge = self.bridge
        let id = UIApplication.shared.beginBackgroundTask(withName: "presence")
        Task.detached {
            try? await bridge.post("presence", json: ["front": front])
            await MainActor.run { UIApplication.shared.endBackgroundTask(id) }
        }
    }

    // MARK: sending

    func send(_ text: String, photo: UIImage? = nil) {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty || photo != nil else { return }
        interruptIfSpeaking()
        let jpeg = photo.flatMap { Self.jpeg($0) }
        messages.append(Message(role: .you, text: text, live: jpeg != nil, photo: photo, sentPhoto: photo != nil))
        run { try self.bridge.chat(text, speak: self.voiceOn, photo: jpeg) }
    }

    /// A photo at most 1280 points on its long side, as JPEG: the bridge
    /// shrinks it again for the model, this just keeps the upload small.
    static func jpeg(_ image: UIImage, edge: CGFloat = 1280) -> Data? {
        let k = min(1, edge / max(image.size.width, image.size.height))
        let size = CGSize(width: (image.size.width * k).rounded(), height: (image.size.height * k).rounded())
        let format = UIGraphicsImageRendererFormat(); format.scale = 1
        let small = UIGraphicsImageRenderer(size: size, format: format).image { _ in
            image.draw(in: CGRect(origin: .zero, size: size))
        }
        return small.jpegData(compressionQuality: 0.8)
    }

    func sendVoice(_ file: URL) {
        interruptIfSpeaking()
        messages.append(Message(role: .you, text: "…", live: true))
        run { try self.bridge.voice(file) }
    }

    private func run(_ open: @escaping () throws -> AsyncThrowingStream<BridgeEvent, Error>) {
        current?.cancel()
        busy = true
        steps = []
        chunksPlayed = 0
        generation += 1
        let gen = generation
        // Keeps the app running to the end of her reply if the phone locks
        // part-way, so iOS doesn't suspend it and cut the bridge off.
        let bg = UIApplication.shared.beginBackgroundTask(withName: "reply")
        current = Task {
            defer { UIApplication.shared.endBackgroundTask(bg) }
            await backchannel?.value
            backchannel = nil
            avatarAudio = await avatar.unlockAudio()
            if voiceOn { await avatar.begin() }
            var started = false
            do {
                for try await ev in try open() {
                    if Task.isCancelled || gen != generation { break }
                    switch ev.type {
                    case "transcript", "start":
                        // What you said: a voice note's bubble gets its words, and
                        // something heard hands-free gets a bubble of its own.
                        let (said, _) = withoutPhotoNote(ev.string(ev.type == "start" ? "transcript" : "text") ?? "")
                        if let i = messages.lastIndex(where: { $0.role == .you && $0.live }) {
                            if !said.isEmpty || messages[i].photo == nil { messages[i].text = said }
                            messages[i].live = false
                        } else if said.isEmpty {
                            break
                        } else if messages.last?.role != .you || messages.last?.text != said {
                            messages.append(Message(role: .you, text: said))
                        }
                    case "cancelled":
                        if let i = messages.lastIndex(where: { $0.role == .you && $0.live }) { messages.remove(at: i) }
                        note(ev.string("message") ?? "Didn't catch that.")
                    case "chunk":
                        if !started {
                            started = true
                            messages.append(Message(role: .marina, text: "", live: true))
                        }
                        await take(ev)
                    case "activity":
                        activity = ev.string("text")
                        addStep(ev.string("text") ?? "working", ev.string("where") ?? "")
                    case "confirm":
                        ask = Ask(id: ev.string("id") ?? "", where_: ev.string("where") ?? "", text: ev.string("text") ?? "")
                        addStep("asked you: " + (ev.string("text") ?? ""), ev.string("where") ?? "")
                    case "error":
                        note(ev.string("message") ?? "Something went wrong.")
                    default: break
                    }
                }
                if case .down = link { link = .unknown; Task { await connect() } }
            } catch {
                if !Task.isCancelled { note(Self.describe(error)); link = .down(Self.describe(error)) }
            }
            guard gen == generation else { return }
            if let i = messages.lastIndex(where: { $0.role == .you && $0.live }) { messages.remove(at: i) }
            await finish(notify: false)
        }
    }

    /// One sentence: add it to her bubble and give it to the avatar.
    private func take(_ ev: BridgeEvent) async {
        // Only what she says goes in the bubble. A sentence that is nothing
        // but an *action* has its action as "reply", with the asterisks gone,
        // so the bubble couldn't tell it apart from words; it has no speech.
        let said = ev.string("speech") ?? ""
        let text = said.isEmpty ? "" : (ev.string("reply") ?? said)
        if !voiceOn && !text.isEmpty {
            await texted(text)
        } else if !text.isEmpty, let i = messages.lastIndex(where: { $0.role == .marina && $0.live }) {
            messages[i].text = messages[i].text.isEmpty ? text : messages[i].text + " " + text
        }
        if let err = ev.string("error") { note(err) }
        chunksPlayed += 1
        // Her *actions* animate her even when she isn't speaking them.
        guard voiceOn else { if foreground { await avatar.act(ev) }; return }
        if foreground, avatarAudio, await avatarChunkUnlessLocked(ev) { return }
        if foreground { await avatar.act(ev) }
        await voice.play(ev.string("audio"))   // locked, backgrounded, or the page audio is stuck
    }

    /// With her voice off she texts: each line its own bubble, after the
    /// "typing" dots for about as long as a person takes to type it.
    private func texted(_ text: String) async {
        for line in text.split(separator: "\n").map({ $0.trimmingCharacters(in: .whitespaces) }) where !line.isEmpty {
            if let i = messages.lastIndex(where: { $0.role == .marina && $0.live }), !messages[i].text.isEmpty {
                messages[i].live = false
                messages.append(Message(role: .marina, text: "", live: true))
            } else if !messages.contains(where: { $0.role == .marina && $0.live }) {
                messages.append(Message(role: .marina, text: "", live: true))
            }
            let typing = min(2.5, 0.4 + Double(line.count) * 0.035)
            try? await Task.sleep(for: .seconds(typing))
            if let i = messages.lastIndex(where: { $0.role == .marina && $0.live }) {
                messages[i].text = line
            }
        }
    }

    /// Plays one sentence on the avatar, unless the phone locks first. A locked
    /// phone pauses the web view, so its audio never finishes: that left the
    /// reply stuck, and with nothing of ours playing iOS suspended the app and
    /// hung up on the bridge. False means it locked: play it here instead.
    private func avatarChunkUnlessLocked(_ ev: BridgeEvent) async -> Bool {
        let avatar = self.avatar
        final class Flag { var on = false }
        let done = Flag()
        Task { @MainActor in await avatar.chunk(ev); done.on = true }
        while !done.on {
            if !foreground { return false }
            try? await Task.sleep(for: .milliseconds(150))
        }
        return true
    }

    private func addStep(_ text: String, _ where_: String) {
        for i in steps.indices { steps[i].done = true }
        steps.append(Step(text: text, where_: where_))
    }

    #if DEBUG
    /// For looking at the work panel in the simulator: `-demoWork`.
    func demoWork() {
        workspace = "lab2"
        link = .ok("marina")
        messages = [Message(role: .you, text: "Can you update everything on lab2 and tell me what changed?")]
        steps = [Step(text: "running `sudo apt update`", where_: "vm", done: true),
                 Step(text: "running `apt list --upgradable`", where_: "vm", done: true),
                 Step(text: "running `sudo apt upgrade -y`", where_: "vm")]
        busy = true
    }
    #endif

    /// Is she in the middle of a job, rather than just talking?
    var working: Bool { busy && !steps.isEmpty }

    func screen(full: Bool = false) async -> UIImage? {
        guard let data = try? await bridge.screen(full: full) else { return nil }
        return UIImage(data: data)
    }

    private func finish(notify: Bool) async {
        activity = nil
        for i in steps.indices { steps[i].done = true }
        if let i = messages.lastIndex(where: { $0.role == .marina && $0.live }) {
            messages[i].live = false
            if messages[i].text.isEmpty { messages.remove(at: i) }
            else if notify && !foreground && Settings.notifyOn { Notifier.post(messages[i].text) }
        }
        busy = false
        if voiceOn && foreground { await avatar.end() }
        if handsFree.on {
            // A moment for the last of her voice to fade, then listen again,
            // taking whatever you say next as said to her.
            try? await Task.sleep(for: .milliseconds(500))
            if !busy {
                handsFree.followUntil = Date().addingTimeInterval(Self.followSeconds)
                handsFree.paused = false
                handsFree.ready()
            }
        }
    }

    /// Typing over her cuts her off; only what she'd said gets saved.
    private func interruptIfSpeaking() {
        guard busy else { return }
        let said = chunksPlayed
        let stopWork = !steps.isEmpty
        generation += 1
        current?.cancel()
        for i in messages.indices where messages[i].live {
            messages[i].live = false
            if messages[i].role == .marina, !messages[i].text.isEmpty { messages[i].text += " —" }
        }
        messages.removeAll { ($0.text.isEmpty && !$0.sentPhoto) || ($0.role == .you && $0.text == "…") }
        voice.stop()
        Task {
            await avatar.stop()
            try? await bridge.post("interrupt", json: ["chunks": said, "stop_work": stopWork])
        }
    }

    /// Hands-free heard you start talking over her: she stops mid-sentence
    /// (only what she got out is kept), and listens. Work she's doing on a
    /// computer carries on; that needs Stop.
    private func bargedIn() -> Bool {
        guard busy, !working else { return false }
        interruptIfSpeaking()
        busy = false
        activity = nil
        return true
    }

    func stop() {
        let working = self.working
        interruptIfSpeaking()
        busy = false
        activity = nil
        handsFree.paused = false
        for i in steps.indices { steps[i].done = true }
        if working { note("Stopped her.") }
    }

    func answer(_ ok: Bool) {
        guard let ask else { return }
        self.ask = nil
        Task { try? await bridge.post("confirm", json: ["id": ask.id, "ok": ok]) }
    }

    func forget() {
        stop()
        Task {
            try? await bridge.post("reset")
            messages = []
            note("Conversation cleared. Her memories stay.")
        }
    }

    private func note(_ text: String) {
        messages.append(Message(role: .note, text: text))
    }

    static func describe(_ error: Error) -> String {
        if let e = error as? BridgeError { return e.localizedDescription }
        let ns = error as NSError
        if ns.domain == NSURLErrorDomain {
            switch ns.code {
            case NSURLErrorTimedOut, NSURLErrorCannotConnectToHost, NSURLErrorCannotFindHost,
                 NSURLErrorNetworkConnectionLost, NSURLErrorNotConnectedToInternet:
                return "Can't reach lab3. Is Tailscale on?"
            default: break
            }
        }
        return error.localizedDescription
    }
}

/// The little sound for "I'm listening" after her name on its own.
enum Chime {
    static func play() {
        AudioServicesPlaySystemSound(1113)
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
    }
}

enum Notifier {
    static func ask() {
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge]) { _, _ in }
    }

    static func post(_ text: String) {
        let content = UNMutableNotificationContent()
        content.title = "Marina"
        content.body = text
        content.sound = .default
        let req = UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)
        UNUserNotificationCenter.current().add(req)
    }
}
