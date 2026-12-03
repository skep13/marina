import PhotosUI
import SwiftUI
import UIKit

/// A Narwhal conversation: the backdrop, the empty state, the log of
/// questions and answers (rich text, code), and the composer.

struct LiveDot: View {
    @State private var on = false
    var body: some View {
        Circle().fill(Ops.tusk).frame(width: 7, height: 7)
            .opacity(on ? 0.3 : 1)
            .animation(.easeInOut(duration: 0.7).repeatForever(), value: on)
            .onAppear { on = true }
            .accessibilityLabel("Answering")
    }
}

struct NarwhalEmpty: View {
    @EnvironmentObject var narwhal: NarwhalChat
    @Binding var draft: String
    var focused: FocusState<Bool>.Binding
    @State private var float = false

    var body: some View {
        VStack(spacing: 18) {
            Spacer()
            ZStack {
                // A faint glow, a few bubbles drifting up, and the narwhal
                // swimming gently in place.
                Ellipse()
                    .fill(RadialGradient(colors: [Ops.tusk.opacity(0.12), .clear],
                                         center: .center, startRadius: 0, endRadius: 140))
                    .frame(width: 320, height: 200)
                    .blur(radius: 10)
                    .opacity(float ? 1 : 0.7)
                Ellipse().fill(Color.black.opacity(0.45))
                    .frame(width: float ? 120 : 150, height: 14).blur(radius: 9)
                    .offset(y: 104)
                NarwhalBubbles().frame(width: 260, height: 240)
                NarwhalMark()
                    .frame(width: 196, height: 96)
                    .shadow(color: Ops.tusk.opacity(0.3), radius: 20, y: 6)
                    .rotationEffect(.degrees(float ? -2.5 : 2), anchor: .center)
                    .offset(x: float ? 3 : -3, y: float ? -6 : 6)
            }
            .frame(height: 240)
            .accessibilityHidden(true)
            VStack(spacing: 6) {
                Text(greeting.uppercased())
                    .font(.system(size: 11, weight: .semibold, design: .monospaced)).tracking(1.6)
                    .foregroundStyle(Ops.faint)
                VStack(spacing: 0) {
                    Text("What are we")
                        .foregroundStyle(Ops.text)
                    Text("working on?")
                        .foregroundStyle(LinearGradient(colors: [Ops.tusk, Color(hex: 0x8FF3E8)],
                                                        startPoint: .leading, endPoint: .trailing))
                        .shadow(color: Ops.tusk.opacity(0.35), radius: 12)
                }
                .font(.system(size: 27, weight: .bold)).fontWidth(.expanded)
                .multilineTextAlignment(.center)
            }
            .padding(.horizontal, 24)
            Spacer()
        }
        .frame(maxWidth: .infinity)
        .contentShape(Rectangle())
        .onTapGesture { focused.wrappedValue = false }
        .onAppear {
            withAnimation(.easeInOut(duration: 3.6).repeatForever(autoreverses: true)) { float = true }
        }
    }

    private var greeting: String {
        let h = Calendar.current.component(.hour, from: .now)
        let part = h < 5 ? "Up late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"
        let name = narwhal.profileName.trimmingCharacters(in: .whitespaces)
        return name.isEmpty ? part : "\(part), \(name.split(separator: " ").first.map(String.init) ?? name)"
    }
}

/// Small bubbles rising slowly behind the logo, each wobbling a little and
/// fading out as it nears the top.
/// Faint light falling through water from above, swaying slowly.
struct NarwhalShafts: View {
    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 20)) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            Canvas { ctx, size in
                ctx.blendMode = .plusLighter
                for i in 0..<5 {
                    let k = Double(i)
                    let sway = sin(t * 0.25 + k * 1.7) * 18
                    let top = size.width * (0.18 + 0.17 * k) + sway
                    let w = 14 + 10 * (0.5 + 0.5 * sin(k * 2.3))
                    let lean = 60 + 20 * sin(k)
                    var path = Path()
                    path.move(to: CGPoint(x: top - w / 2, y: 0))
                    path.addLine(to: CGPoint(x: top + w / 2, y: 0))
                    path.addLine(to: CGPoint(x: top + w * 1.8 - lean, y: size.height))
                    path.addLine(to: CGPoint(x: top - w * 1.8 - lean, y: size.height))
                    path.closeSubpath()
                    let pulse = 0.5 + 0.5 * sin(t * 0.4 + k * 2.1)
                    ctx.opacity = 0.06 + 0.06 * pulse
                    ctx.fill(path, with: .linearGradient(Gradient(colors: [Ops.tusk, Ops.tusk.opacity(0)]),
                                                         startPoint: .zero, endPoint: CGPoint(x: 0, y: size.height)))
                }
            }
            .blur(radius: 6)
        }
        // Brightest at the surface, gone by the time it reaches the words.
        .mask(LinearGradient(stops: [.init(color: .black, location: 0), .init(color: .black.opacity(0.7), location: 0.35),
                                     .init(color: .clear, location: 0.62)],
                             startPoint: .top, endPoint: .bottom))
        .allowsHitTesting(false)
    }
}

struct NarwhalBubbles: View {
    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30)) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            Canvas { ctx, size in
                for i in 0..<14 {
                    func r(_ k: Double) -> Double { let x = sin(Double(i) * 12.9898 + k * 78.233) * 43758.5453; return x - x.rounded(.down) }
                    let period = 6 + r(1) * 6
                    let p = ((t / period) + r(2)).truncatingRemainder(dividingBy: 1)   // 0 bottom → 1 top
                    let x = size.width * (0.12 + r(3) * 0.76) + sin(t * (0.8 + r(4)) + r(5) * 6) * 6
                    let y = size.height * (1 - p)
                    let d = 2.5 + r(6) * 4.5
                    let fade = min(1, p * 4) * (1 - p)
                    ctx.opacity = 0.55 * fade
                    let rect = CGRect(x: x - d / 2, y: y - d / 2, width: d, height: d)
                    ctx.stroke(Path(ellipseIn: rect), with: .color(Ops.tusk.opacity(0.8)), lineWidth: 0.8)
                    ctx.fill(Path(ellipseIn: rect.insetBy(dx: d * 0.2, dy: d * 0.2).offsetBy(dx: -d * 0.12, dy: -d * 0.12)),
                             with: .color(Ops.tusk.opacity(0.18)))
                }
            }
        }
        .allowsHitTesting(false)
    }
}

/// Graphite, a shade lighter where the logo sits, darker towards the bottom.
struct NarwhalBackdrop: View {
    var body: some View {
        ZStack {
            LinearGradient(colors: [Ops.ink, Color(hex: 0x131418)], startPoint: .top, endPoint: .bottom)
            RadialGradient(colors: [Ops.tusk.opacity(0.05), .clear], center: .init(x: 0.5, y: 0.38),
                           startRadius: 0, endRadius: 420)
            Canvas { ctx, size in
                let step: CGFloat = 22
                var y: CGFloat = step / 2
                while y < size.height {
                    var x: CGFloat = step / 2
                    let fade = max(0, 1 - y / (size.height * 0.85))
                    while x < size.width {
                        let major = Int(x / step) % 4 == 0 && Int(y / step) % 4 == 0
                        let d: CGFloat = major ? 1.6 : 1
                        ctx.opacity = (major ? 0.16 : 0.07) * fade
                        ctx.fill(Path(ellipseIn: CGRect(x: x - d / 2, y: y - d / 2, width: d, height: d)),
                                 with: .color(major ? Ops.tusk : .white))
                        x += step
                    }
                    y += step
                }
            }
            .allowsHitTesting(false)
        }
    }
}

struct NarwhalLog: View {
    @EnvironmentObject var narwhal: NarwhalChat

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                // A plain VStack: a lazy one guesses the height of rows it
                // hasn't drawn, so scrolling to the end overshot into blank.
                VStack(alignment: .leading, spacing: 18) {
                    ForEach(narwhal.turns) { t in
                        if t.role == "user" { UserBubble(turn: t) }
                        else { AnswerBlock(turn: t, live: t.id == narwhal.liveID) }
                    }
                    Color.clear.frame(height: 1).id("end")
                }
                .padding(.horizontal, 16).padding(.vertical, 12)
            }
            .defaultScrollAnchor(.bottom)
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: narwhal.turns) { _, _ in proxy.scrollTo("end", anchor: .bottom) }
            .onAppear { proxy.scrollTo("end", anchor: .bottom) }
        }
    }
}

struct UserBubble: View {
    let turn: NarwhalTurn
    var body: some View {
        HStack {
            Spacer(minLength: 48)
            Text(turn.text).font(.system(size: 15.5)).foregroundStyle(Ops.text).textSelection(.enabled)
                .padding(.horizontal, 15).padding(.vertical, 10)
                .background {
                    let shape = UnevenRoundedRectangle(cornerRadii: .init(topLeading: 18, bottomLeading: 18,
                                                                           bottomTrailing: 5, topTrailing: 18),
                                                       style: .continuous)
                    shape.fill(LinearGradient(colors: [Ops.raised, Ops.tusk.opacity(0.10)],
                                              startPoint: .topLeading, endPoint: .bottomTrailing))
                        .overlay(shape.strokeBorder(Ops.tusk.opacity(0.18), lineWidth: 0.75))
                }
                .opacity(turn.pending ? 0.6 : 1)
        }
    }
}

struct AnswerBlock: View {
    @EnvironmentObject var narwhal: NarwhalChat
    let turn: NarwhalTurn
    let live: Bool
    @State private var showThinking: Bool?
    @State private var copied = false

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            NarwhalMark(colour: Ops.routeColour(turn.route)).frame(width: 26, height: 14)
                .frame(width: 30, height: 30)
                .overlay(Circle().strokeBorder(Ops.line, lineWidth: 1))
            VStack(alignment: .leading, spacing: 10) {
                if !turn.thinking.isEmpty {
                    let open = showThinking ?? (live && turn.text.isEmpty)
                    Button { withAnimation(.easeOut(duration: 0.2)) { showThinking = !open } } label: {
                        HStack(spacing: 6) {
                            Text(thoughtLabel)
                            Image(systemName: "chevron.down").font(.system(size: 10, weight: .semibold))
                                .rotationEffect(.degrees(open ? 180 : 0))
                        }
                        .font(.system(size: 11.5, weight: .medium, design: .monospaced)).foregroundStyle(Ops.dim)
                        .padding(.horizontal, 11).padding(.vertical, 6)
                        .background(Ops.panel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    }
                    if open {
                        Text(turn.thinking.trimmingCharacters(in: .whitespacesAndNewlines))
                            .font(.system(size: 13.5)).foregroundStyle(Ops.dim).textSelection(.enabled)
                            .padding(.leading, 12)
                            .overlay(alignment: .leading) { Rectangle().fill(Ops.line).frame(width: 2) }
                    }
                } else if live && turn.text.isEmpty {
                    HStack(spacing: 8) {
                        ProgressView().controlSize(.small).tint(Ops.tusk)
                        Text(turn.label.map { "Waking \($0)…" } ?? "Working…")
                    }
                    .font(.system(size: 13.5)).foregroundStyle(Ops.dim)
                }

                if !turn.text.isEmpty { RichAnswer(text: turn.text) }

                if turn.status == "error" {
                    Text(turn.error ?? "Something went wrong.").font(.system(size: 14)).foregroundStyle(Ops.alert)
                } else if turn.status == "stopped" && !live {
                    Text("Stopped").font(.system(size: 13)).foregroundStyle(Ops.faint)
                }
                meta
            }
        }
    }

    private var thoughtLabel: String {
        if live && turn.text.isEmpty { return "Thinking…" }
        guard let s = turn.thinkSeconds else { return "Thought for a moment" }
        let n = max(1, Int(s.rounded()))
        return n == 1 ? "Thought for 1 second" : "Thought for \(n) seconds"
    }

    @ViewBuilder private var meta: some View {
        HStack(spacing: 4) {
            if !live {
                Button {
                    UIPasteboard.general.string = turn.text
                    copied = true
                    Task { try? await Task.sleep(for: .seconds(1.5)); copied = false }
                } label: {
                    Image(systemName: copied ? "checkmark" : "doc.on.doc").frame(width: 30, height: 28)
                }
                .accessibilityLabel("Copy")
                Button { narwhal.retry(turn) } label: {
                    Image(systemName: "arrow.clockwise").frame(width: 30, height: 28)
                }
                .accessibilityLabel("Ask again")
            }
            if let label = turn.label ?? turn.model {
                HStack(spacing: 4) {
                    Image(systemName: turn.route == "code" ? "chevron.left.forwardslash.chevron.right" : turn.route == "claude" ? "sparkle" : "shield")
                        .font(.system(size: 9, weight: .semibold))
                    Text(label).lineLimit(1)
                }
                .fixedSize()
                .font(.system(size: 11.5, weight: .semibold))
                .foregroundStyle(Ops.routeColour(turn.route))
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(Ops.routeSoft(turn.route), in: Capsule())
            }
            if !live, !stats.isEmpty {
                ViewThatFits(in: .horizontal) {
                    Text(stats)
                    Text(shortStats)
                    Text("")
                }
                .font(.system(size: 10.5, design: .monospaced)).foregroundStyle(Ops.faint)
                .lineLimit(1).padding(.leading, 4)
            }
        }
        .font(.system(size: 13))
        .foregroundStyle(Ops.faint)
    }

    private var shortStats: String {
        turn.tokS.map { String(format: "%.1f t/s", $0) } ?? turn.seconds.map { String(format: "%.1fs", $0) } ?? ""
    }

    private var stats: String {
        var bits: [String] = []
        if let r = turn.tokS { bits.append(String(format: "%.1f tok/s", r)) }
        if let n = turn.completionTokens { bits.append("\(compact(n)) tokens") }
        if let s = turn.seconds { bits.append(String(format: "%.1fs", s)) }
        return bits.joined(separator: " · ")
    }
}

func compact(_ n: Int) -> String {
    n >= 10_000 ? "\(n / 1000)k" : n >= 1000 ? String(format: "%.1fk", Double(n) / 1000) : "\(n)"
}

/// Markdown text with ``` code fences drawn as code panels (copyable).
struct RichAnswer: View {
    let text: String

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(Array(segments.enumerated()), id: \.offset) { _, seg in
                if seg.code {
                    CodePanel(lang: seg.lang, code: seg.body)
                } else {
                    ForEach(Array(blocks(seg.body).enumerated()), id: \.offset) { _, b in block(b) }
                }
            }
        }
    }

    private struct Segment { var code: Bool; var lang: String; var body: String }

    private var segments: [Segment] {
        var out: [Segment] = []
        let parts = text.components(separatedBy: "```")
        for (i, part) in parts.enumerated() {
            if i % 2 == 0 {
                out.append(Segment(code: false, lang: "", body: part))
            } else {
                var lines = part.components(separatedBy: "\n")
                let lang = lines.first?.trimmingCharacters(in: .whitespaces) ?? ""
                if !lines.isEmpty { lines.removeFirst() }
                out.append(Segment(code: true, lang: lang, body: lines.joined(separator: "\n").trimmingCharacters(in: .newlines)))
            }
        }
        return out
    }

    // Block-level markdown, line by line: headings, lists, tables, rules.
    private enum Block {
        case heading(Int, String), bullet(String), numbered(String, String)
        case table([[String]]), rule, paragraph(String)
    }

    private func blocks(_ body: String) -> [Block] {
        var out: [Block] = []
        var para: [String] = []
        var table: [[String]] = []
        func flushPara() { if !para.isEmpty { out.append(.paragraph(para.joined(separator: "\n"))); para = [] } }
        func flushTable() { if !table.isEmpty { out.append(.table(table)); table = [] } }
        for raw in body.components(separatedBy: "\n") {
            let line = raw.trimmingCharacters(in: .whitespaces)
            if line.hasPrefix("|") {
                flushPara()
                let cells = line.trimmingCharacters(in: CharacterSet(charactersIn: "|"))
                    .components(separatedBy: "|").map { $0.trimmingCharacters(in: .whitespaces) }
                if !cells.allSatisfy({ $0.allSatisfy { "-: ".contains($0) } }) { table.append(cells) }
                continue
            }
            flushTable()
            if line.isEmpty { flushPara(); continue }
            if let m = line.firstMatch(of: /^(#{1,6})\s+(.*)$/) {
                flushPara(); out.append(.heading(m.1.count, String(m.2)))
            } else if line.wholeMatch(of: /^(-{3,}|\*{3,}|_{3,})$/) != nil {
                flushPara(); out.append(.rule)
            } else if let m = line.firstMatch(of: /^[-*•+]\s+(.*)$/) {
                flushPara(); out.append(.bullet(String(m.1)))
            } else if let m = line.firstMatch(of: /^(\d+)[.)]\s+(.*)$/) {
                flushPara(); out.append(.numbered(String(m.1), String(m.2)))
            } else {
                para.append(line)
            }
        }
        flushPara(); flushTable()
        return out
    }

    @ViewBuilder private func block(_ b: Block) -> some View {
        switch b {
        case .heading(let level, let t):
            Text(markdown(t))
                .font(.system(size: level <= 1 ? 19 : level == 2 ? 17 : 15.5, weight: .semibold))
                .foregroundStyle(Ops.text)
                .padding(.top, 4)
                .frame(maxWidth: .infinity, alignment: .leading)
        case .bullet(let t):
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text("•").foregroundStyle(Ops.dim)
                body(t)
            }
        case .numbered(let n, let t):
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text("\(n).").foregroundStyle(Ops.dim).frame(minWidth: 18, alignment: .trailing)
                body(t)
            }
            .font(.system(size: 15.5))
        case .rule:
            Rectangle().fill(Ops.line).frame(height: 0.5).padding(.vertical, 4)
        case .table(let rows):
            // Too narrow for columns: each row is a small card, its first
            // cell as the title and the rest under their column names.
            let head = rows.first ?? []
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(rows.dropFirst().enumerated()), id: \.offset) { i, row in
                    VStack(alignment: .leading, spacing: 4) {
                        if let first = row.first {
                            Text(markdown(first)).font(.system(size: 14.5, weight: .semibold)).foregroundStyle(Ops.text)
                        }
                        ForEach(Array(row.dropFirst().enumerated()), id: \.offset) { j, cell in
                            HStack(alignment: .firstTextBaseline, spacing: 6) {
                                if j + 1 < head.count, !head[j + 1].isEmpty {
                                    Text(head[j + 1]).font(.system(size: 12.5)).foregroundStyle(Ops.faint)
                                }
                                Text(markdown(cell)).font(.system(size: 14)).foregroundStyle(Ops.text)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 12).padding(.vertical, 9)
                    .overlay(alignment: .top) { if i > 0 { Rectangle().fill(Ops.line).frame(height: 0.5) } }
                }
            }
            .background(Ops.panel, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Ops.line, lineWidth: 1))
        case .paragraph(let t):
            body(t).frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func body(_ t: String) -> some View {
        Text(markdown(t)).font(.system(size: 15.5)).foregroundStyle(Ops.text).lineSpacing(3)
            .tint(Ops.tusk).textSelection(.enabled)
    }

    private func markdown(_ s: String) -> AttributedString {
        var out = (try? AttributedString(markdown: s, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)))
            ?? AttributedString(s)
        for run in out.runs where run.inlinePresentationIntent?.contains(.code) == true {
            out[run.range].font = Ops.mono(13.5)
            out[run.range].backgroundColor = Ops.code
        }
        return out
    }
}

struct CodePanel: View {
    let lang: String, code: String
    @State private var copied = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Circle().fill(Ops.tusk).frame(width: 6, height: 6).shadow(color: Ops.tusk, radius: 3)
                Text((lang.isEmpty ? "code" : lang).uppercased())
                    .font(.system(size: 10.5, weight: .semibold, design: .monospaced)).tracking(1.4)
                Spacer()
                Button {
                    UIPasteboard.general.string = code
                    copied = true
                    Task { try? await Task.sleep(for: .seconds(1.5)); copied = false }
                } label: {
                    Label(copied ? "COPIED" : "COPY", systemImage: copied ? "checkmark" : "doc.on.doc")
                        .font(.system(size: 10.5, weight: .semibold, design: .monospaced))
                        .foregroundStyle(copied ? Ops.tusk : Ops.dim)
                }
            }
            .foregroundStyle(Ops.dim)
            .padding(.horizontal, 12).padding(.vertical, 7)
            .background(Ops.raised)
            ScrollView(.horizontal, showsIndicators: false) {
                Text(code).font(Ops.mono(12.5)).foregroundStyle(Ops.text)
                    .textSelection(.enabled).fixedSize().padding(12)
            }
        }
        .background(Ops.code)
        .overlay(alignment: .leading) { Rectangle().fill(Ops.tusk.opacity(0.5)).frame(width: 2) }
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Ops.line, lineWidth: 1))
    }
}

struct NarwhalComposer: View {
    @EnvironmentObject var narwhal: NarwhalChat
    @Binding var draft: String
    var focused: FocusState<Bool>.Binding

    private var empty: Bool { draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            TextField("", text: $draft, prompt: Text("› ").font(.system(size: 16, weight: .bold, design: .monospaced)).foregroundStyle(Ops.tusk.opacity(0.7))
                        + Text("Message Narwhal").foregroundStyle(Ops.faint), axis: .vertical)
                .lineLimit(1...7)
                .font(.system(size: 16))
                .foregroundStyle(Ops.text)
                .tint(Ops.tusk)
                .focused(focused)
            HStack(spacing: 6) {
                chip("auto", "Auto", "arrow.triangle.branch")
                chip("security", "Security", "shield")
                chip("code", "Code", "chevron.left.forwardslash.chevron.right")
                chip("claude", "Claude", "sparkle")   // Claude Code on lab3, picked by hand
                Spacer(minLength: 4)
                TimelineView(.periodic(from: .now, by: 0.5)) { _ in
                    HStack(spacing: 8) {
                        if let s = narwhal.speed {
                            Text(s).foregroundStyle(narwhal.liveID != nil ? Ops.tusk : Ops.faint).lineLimit(1).fixedSize()
                        }
                        if narwhal.current != nil { ContextRing() }
                    }
                    .font(.system(size: 11.5).monospacedDigit())
                    .foregroundStyle(Ops.faint)
                }
                Button {
                    if narwhal.running { narwhal.stop() } else { narwhal.send(draft); draft = "" }
                } label: {
                    Image(systemName: narwhal.running ? "stop.fill" : "arrow.up")
                        .font(.system(size: narwhal.running ? 12 : 15, weight: .bold))
                        .frame(width: 34, height: 34)
                        .foregroundStyle(narwhal.running ? Ops.ink : (empty ? Ops.faint : Ops.ink))
                        .background(narwhal.running ? Ops.text : (empty ? Ops.line : Ops.tusk), in: Circle())
                        .shadow(color: Ops.tusk.opacity(!narwhal.running && !empty ? 0.5 : 0), radius: 8)
                        .animation(.easeOut(duration: 0.15), value: empty)
                }
                .disabled(!narwhal.running && empty)
                .accessibilityLabel(narwhal.running ? "Stop" : "Send")
            }
        }
        .padding(.horizontal, 16).padding(.top, 13).padding(.bottom, 10)
        .background(LinearGradient(colors: [Color(hex: 0x23262D), Ops.panel], startPoint: .top, endPoint: .bottom),
                    in: RoundedRectangle(cornerRadius: 26, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 26, style: .continuous)
            .strokeBorder(focused.wrappedValue ? Ops.tusk.opacity(0.45) : Color.white.opacity(0.07), lineWidth: 1))
        .shadow(color: .black.opacity(0.35), radius: 18, y: 6)
        .padding(.horizontal, 12).padding(.bottom, 8).padding(.top, 4)
        .animation(.easeOut(duration: 0.15), value: focused.wrappedValue)
    }

    private func chip(_ route: String, _ title: String, _ icon: String) -> some View {
        let on = narwhal.route == route
        let colour = route == "code" ? Ops.coder : Ops.tusk
        return Button { withAnimation(.easeOut(duration: 0.15)) { narwhal.route = route } } label: {
            HStack(spacing: 4) {
                Image(systemName: icon).font(.system(size: 11, weight: .semibold))
                if on { Text(title).fixedSize() }
            }
            .font(.system(size: 12.5, weight: .medium))
            .foregroundStyle(on ? colour : Ops.dim)
            .padding(.horizontal, on ? 10 : 0).frame(minWidth: 30).frame(height: 30)
            .background(on ? (route == "code" ? Ops.coderSoft : Ops.tuskSoft) : .clear, in: Capsule())
            .overlay(Capsule().strokeBorder(on ? .clear : Ops.line, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .layoutPriority(on ? 1 : 0)
        .accessibilityLabel(title)
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

/// How much of the model's context window the chat uses now.
struct ContextRing: View {
    @EnvironmentObject var narwhal: NarwhalChat
    var body: some View {
        let c = narwhal.contextUsed
        let pct = min(1, Double(c.used) / Double(max(1, c.window)))
        let colour = pct >= 0.9 ? Ops.alert : pct >= 0.7 ? Ops.signal : Ops.tusk
        HStack(spacing: 5) {
            ZStack {
                Circle().stroke(Ops.line, lineWidth: 2.5)
                Circle().trim(from: 0, to: pct).stroke(colour, style: StrokeStyle(lineWidth: 2.5, lineCap: .round))
                    .rotationEffect(.degrees(-90))
            }
            .frame(width: 14, height: 14)
            Text(compact(c.used)).lineLimit(1).fixedSize()
        }
        .accessibilityLabel("\(Int(pct * 100)) percent of the context window used, \(compact(c.used)) of \(compact(c.window)) tokens")
    }
}
