import PhotosUI
import SwiftUI
import UIKit

/// Narwhal's screen: the top bar, the sessions drawer and its settings.

// MARK: screen

struct NarwhalView: View {
    @EnvironmentObject var narwhal: NarwhalChat
    @State private var draft = ""
    @State private var drawer = false
    @State private var notesOpen = false
    @FocusState private var focused: Bool

    var body: some View {
        ZStack(alignment: .leading) {
            NarwhalBackdrop().ignoresSafeArea()
            if narwhal.current == nil && narwhal.turns.isEmpty {
                NarwhalShafts().ignoresSafeArea().transition(.opacity)
            }
            VStack(spacing: 0) {
                NarwhalTopBar(drawer: $drawer)
                if narwhal.current == nil && narwhal.turns.isEmpty {
                    NarwhalEmpty(draft: $draft, focused: $focused)
                } else {
                    NarwhalLog()
                }
                NarwhalComposer(draft: $draft, focused: $focused)
            }
            if let p = narwhal.problem {
                HStack(spacing: 8) {
                    Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 11))
                        .foregroundStyle(Ops.alert)
                    Text(p).font(.system(size: 12.5, weight: .medium)).foregroundStyle(Ops.text)
                }
                    .padding(.horizontal, 14).padding(.vertical, 9)
                    .background(Ops.panel.opacity(0.95), in: Capsule())
                    .overlay(Capsule().strokeBorder(Ops.alert.opacity(0.4), lineWidth: 0.75))
                    .shadow(color: .black.opacity(0.4), radius: 12, y: 4)
                    .frame(maxWidth: .infinity).padding(.top, 52)
                    .frame(maxHeight: .infinity, alignment: .top)
                    .onTapGesture { narwhal.problem = nil }
                    .transition(.move(edge: .top).combined(with: .opacity))
                    .task(id: p) { try? await Task.sleep(for: .seconds(4)); narwhal.problem = nil }
            }
            if drawer {
                Color.black.opacity(0.45).ignoresSafeArea()
                    .onTapGesture { withAnimation(.easeOut(duration: 0.22)) { drawer = false } }
                    .transition(.opacity)
                NarwhalDrawer(drawer: $drawer, notesOpen: $notesOpen)
                    .transition(.move(edge: .leading))
            }
        }
        .animation(.easeOut(duration: 0.2), value: narwhal.problem)
        .sheet(isPresented: $notesOpen) {
            NarwhalNotesView().environmentObject(narwhal)
        }
        .gesture(DragGesture(minimumDistance: 24).onEnded { g in
            // Swipe right from the left edge opens the chats; left closes them.
            if !drawer, g.startLocation.x < 30, g.translation.width > 60 { withAnimation(.easeOut(duration: 0.22)) { drawer = true } }
            if drawer, g.translation.width < -60 { withAnimation(.easeOut(duration: 0.22)) { drawer = false } }
        })
        .preferredColorScheme(.dark)
    }
}

struct NarwhalTopBar: View {
    @EnvironmentObject var narwhal: NarwhalChat
    @Binding var drawer: Bool

    var body: some View {
        HStack(spacing: 6) {
            Button { withAnimation(.easeOut(duration: 0.22)) { drawer = true } } label: {
                Image(systemName: "line.3.horizontal").font(.system(size: 17, weight: .medium))
                    .frame(width: 40, height: 40)
            }
            .accessibilityLabel("Chats")
            Spacer(minLength: 4)
            if narwhal.current != nil {
                Text(narwhal.title).font(.system(size: 15, weight: .semibold)).lineLimit(1)
                    .foregroundStyle(Ops.text)
                    .transition(.opacity)
            }
            Spacer(minLength: 4)
            Color.clear.frame(width: 40, height: 40)   // keeps the title centred
        }
        .foregroundStyle(Ops.dim)
        .padding(.horizontal, 8)
        .frame(height: 46)
        .animation(.easeOut(duration: 0.2), value: narwhal.current)
    }
}

struct NarwhalDrawer: View {
    @EnvironmentObject var narwhal: NarwhalChat
    @Binding var drawer: Bool
    @Binding var notesOpen: Bool
    @State private var renaming: NarwhalSession?
    @State private var settingsOpen = false
    @State private var newTitle = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 10) {
                NarwhalMark().frame(width: 44, height: 22)
                Text("narwhal").font(.system(size: 19, weight: .heavy)).fontWidth(.expanded).foregroundStyle(Ops.text)
                Spacer()
            }
            .padding(.horizontal, 18).padding(.top, 14).padding(.bottom, 12)

            Button {
                narwhal.newChat()
                withAnimation(.easeOut(duration: 0.22)) { drawer = false }
            } label: {
                Label("New chat", systemImage: "plus").font(.system(size: 15, weight: .semibold))
                    .frame(maxWidth: .infinity).frame(height: 42)
                    .foregroundStyle(Ops.tusk)
                    .background(Ops.tuskSoft, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            }
            .padding(.horizontal, 14).padding(.bottom, 4)

            Button {
                withAnimation(.easeOut(duration: 0.22)) { drawer = false }
                notesOpen = true
            } label: {
                HStack(spacing: 10) {
                    Image(systemName: "doc.text").font(.system(size: 15)).foregroundStyle(Ops.dim).frame(width: 20)
                    Text("Notes").font(.system(size: 15)).foregroundStyle(Ops.text)
                    Spacer()
                    if !narwhal.notes.isEmpty {
                        let on = narwhal.notes.filter(\.enabled).count
                        Text(on == narwhal.notes.count ? "\(on)" : "\(on)/\(narwhal.notes.count)")
                            .font(.system(size: 12).monospacedDigit()).foregroundStyle(Ops.faint)
                    }
                }
                .padding(.horizontal, 12).padding(.vertical, 10)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .padding(.horizontal, 8).padding(.bottom, 4)

            List {
                ForEach(groups, id: \.0) { group, items in
                    Section {
                        ForEach(items) { s in row(s) }
                    } header: {
                        Text(group.uppercased())
                            .font(.system(size: 10.5, weight: .semibold, design: .monospaced))
                            .tracking(1.4).foregroundStyle(Ops.faint)
                            .textCase(nil)
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .refreshable { await narwhal.refresh() }

            Button { settingsOpen = true } label: {
                HStack(spacing: 10) {
                    ProfileAvatar(size: 34)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(narwhal.profileName.isEmpty ? "You" : narwhal.profileName)
                            .font(.custom("Avenir Next", size: 15).weight(.semibold)).foregroundStyle(Ops.text).lineLimit(1)
                        Text("Profile & settings").font(.system(size: 12)).foregroundStyle(Ops.faint)
                    }
                    Spacer()
                    if narwhal.online == false {
                        Circle().fill(Ops.alert).frame(width: 8, height: 8).accessibilityLabel("Can't reach lab3")
                    }
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .padding(.horizontal, 16).padding(.vertical, 12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .overlay(alignment: .top) { Rectangle().fill(Ops.line).frame(height: 0.5) }
        }
        .frame(width: 300)
        .frame(maxHeight: .infinity)
        .background(Ops.panel.ignoresSafeArea())
        .sheet(isPresented: $settingsOpen) { NarwhalSettings().environmentObject(narwhal) }
        .alert("Rename chat", isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } })) {
            TextField("Title", text: $newTitle)
            Button("Cancel", role: .cancel) {}
            Button("Rename") { if let s = renaming { narwhal.rename(s.id, newTitle) } }
        }
    }

    private func row(_ s: NarwhalSession) -> some View {
        Button {
            narwhal.open(s.id)
            withAnimation(.easeOut(duration: 0.22)) { drawer = false }
        } label: {
            HStack(spacing: 8) {
                let open = s.id == narwhal.current
                Capsule().fill(open ? Ops.tusk : .clear).frame(width: 3, height: 16)
                    .shadow(color: open ? Ops.tusk.opacity(0.6) : .clear, radius: 4)
                Text(s.title).font(.system(size: 15, weight: open ? .medium : .regular)).lineLimit(1)
                    .foregroundStyle(open ? Ops.text : Ops.text.opacity(0.82))
                Spacer(minLength: 4)
                if s.running { LiveDot() }
            }
            .padding(.leading, 4).padding(.trailing, 10).padding(.vertical, 9)
            .background(s.id == narwhal.current ? Ops.raised : .clear,
                        in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .listRowInsets(EdgeInsets(top: 1, leading: 8, bottom: 1, trailing: 8))
        .listRowBackground(Color.clear)
        .listRowSeparator(.hidden)
        .swipeActions {
            Button(role: .destructive) { narwhal.delete(s.id) } label: { Label("Delete", systemImage: "trash") }
        }
        .contextMenu {
            Button("Rename", systemImage: "pencil") { newTitle = s.title; renaming = s }
            Button("Delete", systemImage: "trash", role: .destructive) { narwhal.delete(s.id) }
        }
    }

    private var groups: [(String, [NarwhalSession])] {
        let cal = Calendar.current
        var out: [(String, [NarwhalSession])] = []
        for s in narwhal.sessions.sorted(by: { $0.date > $1.date }) {
            let days = cal.dateComponents([.day], from: cal.startOfDay(for: s.date), to: cal.startOfDay(for: Date())).day ?? 0
            let g = days < 1 ? "Today" : days < 2 ? "Yesterday" : days < 7 ? "Previous 7 days"
                : days < 30 ? "Previous 30 days" : s.date.formatted(.dateTime.month(.wide).year())
            if out.last?.0 == g { out[out.count - 1].1.append(s) } else { out.append((g, [s])) }
        }
        return out
    }
}

/// The owner's picture: their photo, or initials on their colour.
struct ProfileAvatar: View {
    @EnvironmentObject var narwhal: NarwhalChat
    var size: CGFloat = 32

    var body: some View {
        Group {
            if let p = narwhal.profilePhoto {
                Image(uiImage: p).resizable().scaledToFill()
            } else {
                ZStack {
                    Color(hex: UInt32(narwhal.profileColor.dropFirst(), radix: 16) ?? 0x3ED2D3)
                    Text(initials).font(.system(size: size * 0.38, weight: .bold)).foregroundStyle(Color.black.opacity(0.85))
                }
            }
        }
        .frame(width: size, height: size)
        .clipShape(Circle())
    }

    private var initials: String {
        let words = (narwhal.profileName.isEmpty ? "You" : narwhal.profileName).split(separator: " ")
        return words.prefix(2).compactMap { $0.first.map { String($0).uppercased() } }.joined()
    }
}

/// Narwhal's settings: Claude plan usage, Quick and web search for lab3's
/// models, and Claude's defaults. Same choices as the Mac's Settings panel.
struct NarwhalSettings: View {
    @EnvironmentObject var narwhal: NarwhalChat
    @Environment(\.dismiss) private var dismiss
    @State private var pick: PhotosPickerItem?
    @State private var name = ""

    var body: some View {
        NavigationStack {
            Form {
                Section("Profile") {
                    HStack(spacing: 14) {
                        PhotosPicker(selection: $pick, matching: .images) {
                            ProfileAvatar(size: 60)
                                .overlay(alignment: .bottomTrailing) {
                                    Image(systemName: "camera.circle.fill").font(.system(size: 20))
                                        .foregroundStyle(Ops.text, Ops.raised)
                                }
                        }
                        .buttonStyle(.plain)
                        VStack(alignment: .leading, spacing: 10) {
                            TextField("Your name", text: $name)
                                .onSubmit { Task { await narwhal.saveProfile(["name": name]) } }
                            HStack(spacing: 8) {
                                ForEach(NarwhalChat.profileColors, id: \.self) { c in
                                    let hex = String(format: "#%06x", c)
                                    Button { Task { await narwhal.saveProfile(["color": hex]) } } label: {
                                        Circle().fill(Color(hex: c)).frame(width: 20, height: 20)
                                            .overlay(Circle().strokeBorder(Ops.text, lineWidth: narwhal.profileColor == hex ? 2 : 0))
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                        }
                    }
                    if narwhal.profilePhoto != nil {
                        Button("Remove photo", role: .destructive) { Task { await narwhal.saveProfile(["avatar": ""]) } }
                    }
                }
                Section {
                    HStack(spacing: 8) {
                        Circle().fill(narwhal.online == true ? Ops.ok : narwhal.online == false ? Ops.alert : Ops.faint)
                            .frame(width: 8, height: 8)
                        Text(narwhal.online == true ? "Synced with lab3" : narwhal.online == false ? "Can't reach lab3" : "Connecting…")
                            .foregroundStyle(Ops.dim)
                    }
                }
                Section("Claude plan usage") {
                    if narwhal.claudeUsage.isEmpty {
                        Text("Shows after Claude's next reply").foregroundStyle(Ops.dim)
                    }
                    ForEach(narwhal.claudeUsage, id: \.name) { w in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(w.name)
                                Spacer()
                                Text("\(Int((w.used * 100).rounded()))%").bold()
                                Text(Self.resets(w.resets)).foregroundStyle(Ops.faint).font(.system(size: 13))
                            }
                            ProgressView(value: w.used)
                                .tint(w.used >= 0.9 ? .orange : w.used >= 0.7 ? Ops.signal : Ops.tusk)
                        }
                        .padding(.vertical, 2)
                    }
                    if let at = narwhal.claudeUsageAt {
                        Text("As of \(at.formatted(.relative(presentation: .named)))")
                            .font(.system(size: 12)).foregroundStyle(Ops.faint)
                    }
                }
                Section {
                    Toggle(isOn: $narwhal.quick) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Quick answers")
                            Text("Answers straight away instead of thinking first").font(.system(size: 12)).foregroundStyle(Ops.faint)
                        }
                    }
                    Toggle(isOn: $narwhal.web) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Web search")
                            Text("Searches the web (your SearXNG) when it doesn't know").font(.system(size: 12)).foregroundStyle(Ops.faint)
                        }
                    }
                } header: { Text("Narwhal on lab3") }
                Section("Claude") {
                    Picker("Model", selection: $narwhal.claudeModel) {
                        ForEach(NarwhalChat.claudeModels, id: \.0) { m in Text(m.1).tag(m.0) }
                    }
                    Picker("Effort", selection: $narwhal.claudeEffort) {
                        ForEach(NarwhalChat.claudeEfforts, id: \.0) { e in Text(e.1).tag(e.0) }
                    }
                    Picker("Claude may", selection: $narwhal.claudeMode) {
                        ForEach(NarwhalChat.claudeModes, id: \.0) { m in Text(m.1).tag(m.0) }
                    }
                }
            }
            .tint(Ops.tusk)
            .scrollContentBackground(.hidden)
            .background(Ops.ink)
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
            .task { name = narwhal.profileName; await narwhal.loadClaudeUsage(); await narwhal.loadProfile(); name = narwhal.profileName }
            .onChange(of: pick) { _, item in
                Task {
                    if let data = try? await item?.loadTransferable(type: Data.self), let img = UIImage(data: data) {
                        await narwhal.savePhoto(img)
                    }
                }
            }
            .onDisappear { if name != narwhal.profileName { Task { await narwhal.saveProfile(["name": name]) } } }
        }
        .preferredColorScheme(.dark)
    }

    static func resets(_ d: Date?) -> String {
        guard let d, d.timeIntervalSinceNow > 0 else { return "" }
        let s = d.timeIntervalSinceNow
        if s < 3600 { return "· \(max(1, Int(s / 60))) min" }
        if s < 86400 { return "· \(d.formatted(date: .omitted, time: .shortened))" }
        return "· \(d.formatted(.dateTime.weekday(.abbreviated).hour().minute()))"
    }
}
