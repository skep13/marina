import PhotosUI
import SwiftUI
import UIKit

// MARK: notes

/// The owner's notes for Narwhal: a list with the budget on top, each
/// opening an editor that saves as you type. Shared with the Mac.
struct NarwhalNotesView: View {
    @EnvironmentObject var narwhal: NarwhalChat
    @Environment(\.dismiss) private var dismiss
    @State private var path: [String] = []

    var body: some View {
        NavigationStack(path: $path) {
            Group {
                if narwhal.notes.isEmpty { empty } else { list }
            }
            .background(Ops.ink.ignoresSafeArea())
            .navigationTitle("Notes")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Done") { dismiss() }.foregroundStyle(Ops.tusk)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { add() } label: { Image(systemName: "plus") }
                        .foregroundStyle(Ops.tusk)
                        .accessibilityLabel("New note")
                }
            }
            .navigationDestination(for: String.self) { id in
                NarwhalNoteEditor(id: id).environmentObject(narwhal)
            }
            .toolbarBackground(Ops.ink, for: .navigationBar)
        }
        .preferredColorScheme(.dark)
        .task { await narwhal.loadNotes() }
    }

    private func add() {
        Task { if let n = await narwhal.addNote() { path.append(n.id) } }
    }

    private var list: some View {
        List {
            Section {
                ForEach(narwhal.notes) { n in
                    NavigationLink(value: n.id) { NoteRow(note: n) }
                        .listRowBackground(Ops.panel)
                }
                .onDelete { idx in idx.map { narwhal.notes[$0].id }.forEach(narwhal.deleteNote) }
            } header: {
                NotesBudget(used: narwhal.notesUsed, max: narwhal.notesMax)
                    .textCase(nil).padding(.bottom, 6)
            } footer: {
                Text("Every note that's on goes with each message, to both models. Swipe to delete.")
                    .font(.system(size: 12)).foregroundStyle(Ops.faint)
            }
        }
        .scrollContentBackground(.hidden)
        .refreshable { await narwhal.loadNotes() }
    }

    private var empty: some View {
        ScrollView {
            VStack(spacing: 14) {
                NarwhalMark().frame(width: 140, height: 68)
                    .shadow(color: Ops.tusk.opacity(0.3), radius: 18, y: 6)
                    .padding(.top, 50).padding(.bottom, 6)
                Text("Give Narwhal a memory").font(.system(size: 20, weight: .semibold)).foregroundStyle(Ops.text)
                Text("Notes go with every message, to both models. Write down what you'd otherwise explain again: your projects, how they're laid out, which box is where.")
                    .font(.system(size: 14)).foregroundStyle(Ops.dim).multilineTextAlignment(.center)
                    .padding(.horizontal, 30)
                Text("lab3  192.168.1.15   Proxmox\nlab2  192.168.1.131  Mint desktop\n~/narwhal  app/ songbird/ code/")
                    .font(Ops.mono(12)).foregroundStyle(Ops.dim)
                    .padding(.horizontal, 16).padding(.vertical, 12)
                    .background(Ops.code, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Ops.line))
                    .padding(.top, 6)
                Button { add() } label: {
                    Label("New note", systemImage: "plus").font(.system(size: 15, weight: .semibold))
                        .padding(.horizontal, 18).frame(height: 42)
                        .foregroundStyle(Ops.ink)
                        .background(Ops.tusk, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                }
                .padding(.top, 8)
            }
            .frame(maxWidth: .infinity)
        }
    }
}

struct NoteRow: View {
    let note: NarwhalNote
    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Circle()
                .fill(note.enabled ? Ops.tusk : .clear)
                .overlay(Circle().strokeBorder(note.enabled ? .clear : Ops.faint, lineWidth: 1.5))
                .frame(width: 8, height: 8).padding(.top, 6)
            VStack(alignment: .leading, spacing: 2) {
                Text(note.title).font(.system(size: 15)).foregroundStyle(Ops.text).lineLimit(1)
                Text(note.preview).font(Ops.mono(12)).foregroundStyle(Ops.faint).lineLimit(1)
                if note.enabled && !note.included && !note.body.isEmpty {
                    Text("Over the budget, not sent").font(.system(size: 11)).foregroundStyle(Ops.alert)
                }
            }
            .opacity(note.enabled ? 1 : 0.5)
        }
        .padding(.vertical, 3)
    }
}

struct NotesBudget: View {
    let used: Int, max: Int
    var body: some View {
        let pct = min(1, Double(used) / Double(Swift.max(max, 1)))
        VStack(alignment: .leading, spacing: 6) {
            Text("\(used.formatted()) / \(max.formatted()) characters sent with every message")
                .font(.system(size: 12).monospacedDigit()).foregroundStyle(Ops.faint)
            GeometryReader { g in
                ZStack(alignment: .leading) {
                    Capsule().fill(Ops.line)
                    Capsule().fill(pct >= 0.9 ? Ops.alert : pct >= 0.7 ? Ops.signal : Ops.tusk)
                        .frame(width: g.size.width * pct)
                }
            }
            .frame(height: 4)
        }
    }
}

struct NarwhalNoteEditor: View {
    @EnvironmentObject var narwhal: NarwhalChat
    @Environment(\.dismiss) private var dismiss
    let id: String
    @State private var title = ""
    @State private var text = ""
    @State private var loaded = false
    @State private var status = ""
    @State private var saveTask: Task<Void, Never>?
    @State private var dirty = false
    @State private var confirmDelete = false
    @State private var bodyFocused = false
    @FocusState private var titleFocused: Bool

    private var note: NarwhalNote? { narwhal.notes.first { $0.id == id } }

    var body: some View {
        VStack(spacing: 0) {
            TextField("Title", text: $title)
                .font(.system(size: 22, weight: .semibold)).foregroundStyle(Ops.text)
                .focused($titleFocused)
                .submitLabel(.next).onSubmit { bodyFocused = true }
                .padding(.horizontal, 18).padding(.top, 10).padding(.bottom, 6)
            Toggle(isOn: Binding(get: { note?.enabled ?? true },
                                 set: { on in Task { await save(); await narwhal.saveNote(id, enabled: on) } })) {
                Text("Narwhal reads this").font(.system(size: 14)).foregroundStyle(Ops.dim)
            }
            .tint(Ops.tusk)
            .padding(.horizontal, 18).padding(.bottom, 8)
            Rectangle().fill(Ops.line).frame(height: 0.5)
            PlainTextView(text: $text, focused: $bodyFocused)
                .padding(.horizontal, 13).padding(.top, 4)
                .overlay(alignment: .topLeading) {
                    if text.isEmpty {
                        Text("What the project is, how it's laid out, addresses, ports, which box runs what.")
                            .font(Ops.mono(14)).foregroundStyle(Ops.faint)
                            .padding(.horizontal, 18).padding(.top, 12).allowsHitTesting(false)
                    }
                }
            HStack {
                Text("\(text.count.formatted()) / \(NarwhalChat.noteMax.formatted())")
                    .foregroundStyle(text.count > NarwhalChat.noteMax ? Ops.alert : Ops.faint)
                Text(status).foregroundStyle(Ops.faint)
                Spacer()
            }
            .font(.system(size: 12).monospacedDigit())
            .padding(.horizontal, 18).padding(.vertical, 10)
            .overlay(alignment: .top) { Rectangle().fill(Ops.line).frame(height: 0.5) }
        }
        .background(Ops.ink.ignoresSafeArea())
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button(role: .destructive) { confirmDelete = true } label: { Image(systemName: "trash") }
                    .foregroundStyle(Ops.alert)
                    .accessibilityLabel("Delete note")
            }
        }
        .confirmationDialog("Delete this note? Narwhal will forget it.", isPresented: $confirmDelete, titleVisibility: .visible) {
            Button("Delete", role: .destructive) {
                saveTask?.cancel(); dirty = false
                narwhal.deleteNote(id); dismiss()
            }
        }
        .onAppear {
            guard !loaded, let n = note else { return }
            title = n.title == "Untitled" && n.body.isEmpty ? "" : n.title
            text = n.body
            loaded = true
            if n.body.isEmpty { if title.isEmpty { titleFocused = true } else { bodyFocused = true } }
        }
        .onChange(of: title) { _, _ in queue() }
        .onChange(of: text) { _, _ in queue() }
        .onDisappear { Task { await save() } }
    }

    private func queue() {
        guard loaded, let n = note else { return }
        // Filling the fields on open isn't an edit.
        if !dirty && text == n.body && (title == n.title || (title.isEmpty && n.title == "Untitled")) { return }
        dirty = true; status = "· editing"
        saveTask?.cancel()
        saveTask = Task {
            try? await Task.sleep(for: .milliseconds(700))
            if !Task.isCancelled { await save() }
        }
    }

    private func save() async {
        guard dirty, note != nil else { return }
        guard text.count <= NarwhalChat.noteMax else { status = "· too long to save"; return }
        dirty = false; status = "· saving"
        if await narwhal.saveNote(id, title: title, body: text) {
            if !dirty { status = "· saved" }
        } else {
            dirty = true; status = "· not saved"
        }
    }
}

/// A text view for notes full of commands, paths and addresses: monospaced,
/// with no smart quotes, dashes or autocorrect to mangle them.
struct PlainTextView: UIViewRepresentable {
    @Binding var text: String
    @Binding var focused: Bool

    func makeUIView(context: Context) -> UITextView {
        let v = UITextView()
        v.backgroundColor = .clear
        v.font = .monospacedSystemFont(ofSize: 14, weight: .regular)
        v.textColor = UIColor(Ops.text)
        v.tintColor = UIColor(Ops.tusk)
        v.autocorrectionType = .no
        v.autocapitalizationType = .none
        v.spellCheckingType = .no
        v.smartQuotesType = .no
        v.smartDashesType = .no
        v.smartInsertDeleteType = .no
        v.keyboardDismissMode = .interactive
        v.alwaysBounceVertical = true
        v.textContainerInset = UIEdgeInsets(top: 8, left: 0, bottom: 16, right: 0)
        v.delegate = context.coordinator
        return v
    }

    func updateUIView(_ v: UITextView, context: Context) {
        if v.text != text { v.text = text }
        if focused && !v.isFirstResponder { DispatchQueue.main.async { v.becomeFirstResponder() } }
    }

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    final class Coordinator: NSObject, UITextViewDelegate {
        let parent: PlainTextView
        init(_ p: PlainTextView) { parent = p }
        func textViewDidChange(_ v: UITextView) { parent.text = v.text }
        func textViewDidBeginEditing(_ v: UITextView) { parent.focused = true }
        func textViewDidEndEditing(_ v: UITextView) { parent.focused = false }
    }
}
