import SwiftUI
import PhotosUI
import SafariServices

extension Color {
    static let backdrop = Color(red: 0.078, green: 0.086, blue: 0.11)      // #14161c, the phone page's
    static let panel = Color(red: 0.13, green: 0.145, blue: 0.19)
    static let accent = Color(red: 0.98, green: 0.55, blue: 0.62)          // her pink
    static let dusk = Color(red: 0.55, green: 0.45, blue: 0.95)            // the violet in her sky
    static let night = Color(red: 0.06, green: 0.07, blue: 0.13)
}

struct ContentView: View {
    @EnvironmentObject var chat: Chat
    @EnvironmentObject var avatar: AvatarController
    @State private var showSettings = false
    @State private var showAvatar = true
    @State private var showHermes = false
    @AppStorage("hermesDashboardURL") private var hermesURL = ""

    var body: some View {
        ZStack {
            NightSky(lively: chat.busy).ignoresSafeArea()

            VStack(spacing: 0) {
                TopBar(showSettings: $showSettings, showAvatar: $showAvatar, openHermes: {
                    if Settings.validatedDashboardURL(hermesURL) == nil { showSettings = true }
                    else { showHermes = true }
                })
                if showAvatar {
                    ZStack(alignment: .bottom) {
                        Halo(bright: chat.busy)
                        AvatarView(controller: avatar)
                            .opacity(avatar.ready ? 1 : 0)
                            .scaleEffect(avatar.ready ? 1 : 0.96, anchor: .bottom)
                            .animation(.easeOut(duration: 0.8), value: avatar.ready)
                            // No box: she fades into the chat below.
                            .mask(LinearGradient(stops: [.init(color: .black, location: 0),
                                                         .init(color: .black, location: 0.8),
                                                         .init(color: .clear, location: 1)],
                                                 startPoint: .top, endPoint: .bottom))
                        if !avatar.ready {
                            Group {
                                if let problem = avatar.problem {
                                    Text(problem).font(.footnote).foregroundStyle(.secondary)
                                        .multilineTextAlignment(.center).padding(.horizontal, 40)
                                } else {
                                    ProgressView().tint(.secondary)
                                }
                            }
                            .frame(maxHeight: .infinity)
                        }
                    }
                    .containerRelativeFrame(.vertical) { h, _ in h * 0.46 }
                    .transition(.move(edge: .top).combined(with: .opacity))
                }
                Transcript()
                WorkPanel()
                Composer()
            }
            .padding(.top, 44)   // room for the Marina | Narwhal switch above
        }
        .sheet(isPresented: $showSettings) { SettingsView() }
        .sheet(isPresented: $showHermes) {
            if let url = Settings.validatedDashboardURL(hermesURL) {
                HermesBrowser(url: url).ignoresSafeArea()
            }
        }
        .alert(item: $chat.ask) { ask in
            Alert(title: Text(ask.where_ == "mac" ? "On your Mac" : "On \(chat.workspace ?? "her machine")"),
                  message: Text(ask.text),
                  primaryButton: .default(Text("Allow")) { chat.answer(true) },
                  secondaryButton: .cancel(Text("Deny")) { chat.answer(false) })
        }
    }
}

private struct HermesBrowser: UIViewControllerRepresentable {
    let url: URL

    func makeUIViewController(context: Context) -> SFSafariViewController {
        SFSafariViewController(url: url)
    }

    func updateUIViewController(_ controller: SFSafariViewController, context: Context) {}
}

struct TopBar: View {
    @EnvironmentObject var chat: Chat
    @EnvironmentObject var handsFree: HandsFree
    @Binding var showSettings: Bool
    @Binding var showAvatar: Bool
    let openHermes: () -> Void

    var body: some View {
        HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 0) {
                Text("Marina").font(.system(size: 24, weight: .semibold, design: .serif))
                Text(statusText).font(.system(size: 12.5, design: .serif).italic())
                    .foregroundStyle(.white.opacity(0.6)).lineLimit(1)
                    .contentTransition(.opacity)
                    .animation(.easeOut(duration: 0.3), value: statusText)
            }
            .shadow(color: .black.opacity(0.5), radius: 6)
            Spacer(minLength: 8)
            HStack(spacing: 16) {
            Button { chat.toggleHandsFree() } label: {
                Image(systemName: handsFree.on ? "ear.fill" : "ear")
                    .foregroundStyle(handsFree.on ? Color.accent : Color.primary)
                    .symbolEffect(.pulse, isActive: handsFree.state == .hearing)
            }
            .accessibilityLabel(handsFree.on ? "Turn hands-free off" : "Turn hands-free on")
            Button { withAnimation(.spring(duration: 0.35)) { showAvatar.toggle() } } label: {
                Image(systemName: showAvatar ? "person.crop.circle.fill" : "person.crop.circle")
            }
            .accessibilityLabel(showAvatar ? "Hide her" : "Show her")
            Button { chat.voiceOn.toggle() } label: {
                Image(systemName: chat.voiceOn ? "speaker.wave.2.fill" : "speaker.slash")
            }
            .accessibilityLabel(chat.voiceOn ? "Mute her voice" : "Turn her voice on")
            Menu {
                if chat.presets.count > 1 {
                    Picker(selection: Binding(get: { chat.preset }, set: { chat.setPreset($0) })) {
                        ForEach(chat.presets) { Text($0.label).tag($0.name) }
                    } label: { Label("Personality", systemImage: "theatermasks") }
                    .pickerStyle(.menu)
                }
                Button("Hermes workspace", systemImage: "rectangle.stack", action: openHermes)
                Button("Settings", systemImage: "gearshape") { showSettings = true }
                Button("Forget this conversation", systemImage: "arrow.counterclockwise", role: .destructive) { chat.forget() }
            } label: { Image(systemName: "ellipsis") }
            }
            .font(.system(size: 17, weight: .medium))
            .padding(.horizontal, 16).frame(height: 40)
            .background(.ultraThinMaterial.opacity(0.6), in: Capsule())
            .overlay(Capsule().strokeBorder(.white.opacity(0.1), lineWidth: 0.5))
        }
        .foregroundStyle(.primary)
        .padding(.horizontal, 18)
        .padding(.top, 6).padding(.bottom, 4)
        .zIndex(1)
    }

    private var dotColour: Color {
        switch chat.link {
        case .ok: return chat.busy ? .accent : .green
        case .down: return .red
        case .unknown: return .gray
        }
    }

    private var statusText: String {
        switch chat.link {
        case .ok(let model):
            if chat.busy { return "typing…" }
            switch handsFree.state {
            case .hearing: return "hearing you…"
            case .waiting: return "listening…"
            case .listening: return "say \u{201C}Marina\u{201D} · \(handsFree.input)"
            case .off: return model
            }
        case .down(let why): return why
        case .unknown: return "connecting…"
        }
    }
}

struct Transcript: View {
    @EnvironmentObject var chat: Chat

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(spacing: 8) {
                    if chat.messages.isEmpty {
                        VStack(spacing: 10) {
                            Image(systemName: "moon.stars")
                                .font(.system(size: 20, weight: .light))
                                .foregroundStyle(Color.accent.opacity(0.8))
                            Text(emptyText)
                                .font(.system(size: 16, design: .serif).italic())
                                .foregroundStyle(.white.opacity(0.55))
                                .multilineTextAlignment(.center)
                                .lineSpacing(3)
                        }
                        .padding(.top, 28).padding(.horizontal, 40)
                    }
                    ForEach(chat.messages) { m in
                        Bubble(message: m).id(m.id)
                    }
                    Color.clear.frame(height: 1).id("end")
                }
                .padding(.horizontal, 14)
                .padding(.top, 6)
            }
            .scrollDismissesKeyboard(.interactively)
            .mask(LinearGradient(stops: [.init(color: .clear, location: 0), .init(color: .black, location: 0.06),
                                         .init(color: .black, location: 1)],
                                 startPoint: .top, endPoint: .bottom))
            .onChange(of: chat.messages) { _, _ in
                withAnimation(.easeOut(duration: 0.2)) { proxy.scrollTo("end", anchor: .bottom) }
            }
            .onAppear { proxy.scrollTo("end", anchor: .bottom) }
        }
    }

    private var emptyText: String {
        if case .down(let why) = chat.link {
            if why.hasPrefix("Add the bridge") || why.contains("token") {
                return "\(why)\n\n⋯ › Settings."
            }
            return "She's not reachable right now. Check Tailscale is on, then open Settings from the ⋯ menu."
        }
        return "She's here. Say something."
    }
}

struct Bubble: View {
    let message: Message

    var body: some View {
        switch message.role {
        case .note:
            Text(message.text)
                .font(.system(size: 12.5, design: .serif).italic()).foregroundStyle(.white.opacity(0.5))
                .frame(maxWidth: .infinity)
                .multilineTextAlignment(.center)
                .padding(.vertical, 2)
        case .you, .marina:
            let mine = message.role == .you
            // Her *actions* are played on the avatar, never shown as text;
            // a reply that is only an action leaves no bubble.
            if !mine && spoken.isEmpty && !message.live { EmptyView() } else {
            HStack {
                if mine { Spacer(minLength: 48) }
                VStack(alignment: mine ? .trailing : .leading, spacing: 4) {
                if let photo = message.photo {
                    Image(uiImage: photo).resizable().scaledToFit()
                        .frame(maxWidth: 220, maxHeight: 280)
                        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(.white.opacity(0.1)))
                } else if message.sentPhoto {
                    Label("Photo", systemImage: "photo").font(.caption).foregroundStyle(.white.opacity(0.55))
                }
                if !(mine && shown.isEmpty) {
                Text(shown)
                    .font(mine ? .body : .system(.body, design: .serif))
                    .lineSpacing(mine ? 0 : 2)
                    .padding(.horizontal, 14).padding(.vertical, 9)
                    .background {
                        let shape = UnevenRoundedRectangle(cornerRadii: .init(topLeading: 18, bottomLeading: mine ? 18 : 5,
                                                                               bottomTrailing: mine ? 5 : 18, topTrailing: 18),
                                                           style: .continuous)
                        if mine {
                            shape.fill(LinearGradient(colors: [Color.accent, Color(red: 0.93, green: 0.5, blue: 0.75)],
                                                      startPoint: .topLeading, endPoint: .bottomTrailing))
                        } else {
                            shape.fill(.ultraThinMaterial).overlay(shape.fill(Color.panel.opacity(0.55)))
                                .overlay(shape.strokeBorder(.white.opacity(0.07)))
                        }
                    }
                    .foregroundStyle(mine ? Color.black : Color.primary)
                    .overlay(alignment: .bottomTrailing) {
                        if message.live && shown.isEmpty { TypingDots().padding(10) }
                    }
                    .frame(minWidth: message.live && shown.isEmpty ? 54 : 0,
                           minHeight: 38, alignment: .leading)
                    .textSelection(.enabled)
                }
                }
                if !mine { Spacer(minLength: 48) }
            }
            }
        }
    }

    private var shown: String { message.role == .you ? message.text : spoken }

    /// Her words with every *action* taken out (an unclosed one still
    /// streaming in is dropped too), spaces tidied.
    private var spoken: String {
        let parts = message.text.split(separator: "*", omittingEmptySubsequences: false)
        let words = parts.enumerated().filter { $0.offset % 2 == 0 }.map { String($0.element) }.joined(separator: " ")
        return words.replacingOccurrences(of: "[ \\t]{2,}", with: " ", options: .regularExpression)
            .replacingOccurrences(of: " +([,.!?…])", with: "$1", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

struct TypingDots: View {
    @State private var on = false
    var body: some View {
        HStack(spacing: 4) {
            ForEach(0..<3) { i in
                Circle().frame(width: 6, height: 6)
                    .opacity(on ? 1 : 0.3)
                    .animation(.easeInOut(duration: 0.6).repeatForever().delay(Double(i) * 0.2), value: on)
            }
        }
        .foregroundStyle(.secondary)
        .onAppear { on = true }
    }
}

struct Composer: View {
    @EnvironmentObject var chat: Chat
    @EnvironmentObject var recorder: Recorder
    @State private var text = ""
    @FocusState private var focused: Bool
    @State private var pressing = false
    @State private var pick: PhotosPickerItem?
    @State private var photo: UIImage?

    private var canSend: Bool { photo != nil || !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
        if let photo {
            // The photo waiting to go with your next message.
            ZStack(alignment: .topTrailing) {
                Image(uiImage: photo).resizable().scaledToFill()
                    .frame(width: 72, height: 72)
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                Button { self.photo = nil; pick = nil } label: {
                    Image(systemName: "xmark.circle.fill").font(.title3)
                        .symbolRenderingMode(.palette).foregroundStyle(.white, .black.opacity(0.6))
                }
                .offset(x: 6, y: -6)
                .accessibilityLabel("Remove photo")
            }
            .padding(.leading, 16)
            .transition(.scale.combined(with: .opacity))
        }
        HStack(alignment: .bottom, spacing: 8) {
            if !recorder.recording {
                PhotosPicker(selection: $pick, matching: .images) {
                    Image(systemName: "photo").font(.headline)
                        .frame(width: 44, height: 44)
                        .background(.ultraThinMaterial, in: Circle())
                        .overlay(Circle().strokeBorder(.white.opacity(0.08)))
                }
                .foregroundStyle(.primary)
                .accessibilityLabel("Send her a photo")
            }
            if recorder.recording {
                HStack(spacing: 8) {
                    Circle().fill(.red).frame(width: 10, height: 10)
                    Text("Recording… let go to send").font(.callout)
                    Spacer()
                    Capsule().fill(Color.accent)
                        .frame(width: 8 + CGFloat(recorder.level) * 60, height: 6)
                        .animation(.linear(duration: 0.08), value: recorder.level)
                }
                .padding(.horizontal, 14).frame(height: 44)
                .background(Color.panel, in: Capsule())
            } else {
                TextField("", text: $text,
                          prompt: Text("Say something to her…").font(.system(.body, design: .serif).italic())
                            .foregroundStyle(.white.opacity(0.4)),
                          axis: .vertical)
                    .lineLimit(1...5)
                    .focused($focused)
                    .submitLabel(.send)
                    .onSubmit(send)
                    .padding(.horizontal, 16).padding(.vertical, 11)
                    .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 22, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: 22, style: .continuous)
                        .strokeBorder(focused ? Color.accent.opacity(0.6) : .white.opacity(0.08)))
                    .animation(.easeOut(duration: 0.2), value: focused)
            }

            if !canSend {
                micButton
            } else {
                Button(action: send) {
                    Image(systemName: "arrow.up").font(.headline)
                        .frame(width: 44, height: 44)
                        .background(Color.accent, in: Circle())
                        .foregroundStyle(.black)
                        .shadow(color: Color.accent.opacity(0.5), radius: 8)
                }
                .transition(.scale.combined(with: .opacity))
                .accessibilityLabel("Send")
            }
        }
        }
        .padding(.horizontal, 12)
        .padding(.top, 6)
        .padding(.bottom, 8)
        .animation(.spring(duration: 0.3), value: canSend)
        .animation(.spring(duration: 0.3), value: photo == nil)
        .onChange(of: pick) { _, item in
            guard let item else { return }
            Task {
                if let data = try? await item.loadTransferable(type: Data.self), let image = UIImage(data: data) {
                    photo = image
                }
            }
        }
    }

    private var micButton: some View {
        Image(systemName: recorder.recording ? "mic.fill" : "mic")
            .font(.headline)
            .frame(width: 44, height: 44)
            .background(recorder.recording ? AnyShapeStyle(Color.red) : AnyShapeStyle(.ultraThinMaterial), in: Circle())
            .overlay(Circle().strokeBorder(.white.opacity(recorder.recording ? 0 : 0.08)))
            .scaleEffect(recorder.recording ? 1.15 : 1)
            .animation(.spring(duration: 0.25), value: recorder.recording)
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { _ in
                        guard !pressing else { return }
                        pressing = true
                        Task { _ = await recorder.start() }
                    }
                    .onEnded { value in
                        pressing = false
                        // Slide away to cancel, like a voice note.
                        if abs(value.translation.width) > 80 || abs(value.translation.height) > 80 {
                            recorder.cancel()
                        } else if let clip = recorder.stop() {
                            chat.sendVoice(clip)
                        }
                    }
            )
            .accessibilityLabel("Hold to record a voice note")
    }

    private func send() {
        let t = text, p = photo
        text = ""; photo = nil; pick = nil
        chat.send(t, photo: p)
    }
}


/// Her sky: dusk-to-night with slow-twinkling stars drifting upwards, a nod
/// to the moon on her shirt. Livelier while she's answering.
struct NightSky: View {
    var lively = false

    var body: some View {
        ZStack {
            LinearGradient(colors: [Color(red: 0.13, green: 0.11, blue: 0.24), .night, Color(red: 0.04, green: 0.05, blue: 0.08)],
                           startPoint: .top, endPoint: .bottom)
            TimelineView(.animation(minimumInterval: 1.0 / 30)) { tl in
                let t = tl.date.timeIntervalSinceReferenceDate
                Canvas { ctx, size in
                    for i in 0..<70 {
                        // Fixed pseudo-random place, size and rhythm per star.
                        func r(_ k: Double) -> Double { let x = sin(Double(i) * 12.9898 + k * 78.233) * 43758.5453; return x - x.rounded(.down) }
                        let speed = 4 + r(1) * 8
                        let y = (r(2) * size.height - t * speed).truncatingRemainder(dividingBy: size.height)
                        let p = CGPoint(x: r(3) * size.width + sin(t * 0.2 + r(4) * 6) * 6,
                                        y: y < 0 ? y + size.height : y)
                        let twinkle = 0.5 + 0.5 * sin(t * (0.6 + r(5) * 1.6) + r(6) * 6.28)
                        let d = 1 + r(7) * 2.2
                        let warm = r(8) > 0.8
                        ctx.opacity = (0.15 + 0.6 * twinkle) * (1 - p.y / size.height * 0.6)
                        ctx.fill(Path(ellipseIn: CGRect(x: p.x - d / 2, y: p.y - d / 2, width: d, height: d)),
                                 with: .color(warm ? Color.accent : .white))
                        if d > 2.6 {
                            ctx.opacity *= 0.25
                            ctx.fill(Path(ellipseIn: CGRect(x: p.x - d * 2, y: p.y - d * 2, width: d * 4, height: d * 4)),
                                     with: .color(warm ? Color.accent : Color.dusk))
                        }
                    }
                }
            }
            .opacity(lively ? 1 : 0.8)
            .animation(.easeInOut(duration: 1.2), value: lively)
        }
    }
}

/// A soft glow behind her that breathes, and brightens while she answers.
struct Halo: View {
    var bright = false
    @State private var breathe = false

    var body: some View {
        ZStack {
            Ellipse()
                .fill(RadialGradient(colors: [Color.dusk.opacity(0.45), Color.dusk.opacity(0.12), .clear],
                                     center: .center, startRadius: 10, endRadius: 210))
                .frame(width: 420, height: 420)
                .offset(y: -40)
            Ellipse()
                .fill(RadialGradient(colors: [Color.accent.opacity(bright ? 0.4 : 0.22), .clear],
                                     center: .center, startRadius: 0, endRadius: 150))
                .frame(width: 300, height: 260)
                .offset(y: -70)
        }
        .scaleEffect(breathe ? 1.06 : 0.96)
        .opacity(breathe ? 1 : 0.8)
        .animation(.easeInOut(duration: 4).repeatForever(autoreverses: true), value: breathe)
        .animation(.easeInOut(duration: 0.8), value: bright)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .allowsHitTesting(false)
        .onAppear { breathe = true }
    }
}
