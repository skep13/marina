import SwiftUI

/// What she remembers, from the bridge on lab3: read it, keep what she
/// picked up herself, forget things, or tell her something to remember.
/// The same memory the Mac's "What she remembers…" page edits.
struct MemoryView: View {
    @EnvironmentObject var chat: Chat
    @Environment(\.dismiss) private var dismiss
    @State private var facts: [Fact] = []
    @State private var loading = true
    @State private var problem: String?
    @State private var search = ""
    @State private var newFact = ""
    @State private var adding = false

    private var shown: [Fact] {
        let q = search.trimmingCharacters(in: .whitespaces)
        return q.isEmpty ? facts : facts.filter { $0.text.localizedCaseInsensitiveContains(q) }
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    HStack {
                        TextField("Tell her something to remember", text: $newFact, axis: .vertical)
                            .lineLimit(1...4)
                            .submitLabel(.done)
                            .onSubmit(add)
                        if adding {
                            ProgressView()
                        } else {
                            Button(action: add) { Image(systemName: "plus.circle.fill") }
                                .disabled(newFact.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                                .accessibilityLabel("Remember this")
                        }
                    }
                } footer: {
                    Text("Swipe left to forget something. Things she picked up herself can be pushed out when she runs out of room; swipe right to keep one for good.")
                }

                if let problem {
                    Section { Text(problem).foregroundStyle(.secondary) }
                }

                ForEach(Fact.Kind.allCases, id: \.self) { kind in
                    let group = shown.filter { $0.kind == kind }
                    if !group.isEmpty {
                        Section(kind.title) {
                            ForEach(group) { fact in
                                FactRow(fact: fact)
                                    .swipeActions(edge: .trailing) {
                                        Button(role: .destructive) { forget(fact) } label: {
                                            Label("Forget", systemImage: "trash")
                                        }
                                    }
                                    .swipeActions(edge: .leading) {
                                        if fact.loose {
                                            Button { keep(fact) } label: { Label("Keep", systemImage: "pin") }
                                                .tint(.accent)
                                        }
                                    }
                            }
                        }
                    }
                }
            }
            .overlay {
                if loading && facts.isEmpty { ProgressView() }
                else if !loading && facts.isEmpty && problem == nil {
                    ContentUnavailableView("Nothing yet", systemImage: "brain",
                                           description: Text("She hasn't kept anything about you yet."))
                }
            }
            .searchable(text: $search, prompt: "Search her memory")
            .refreshable { await load() }
            .navigationTitle(facts.isEmpty ? "Her memory" : "Her memory (\(facts.count))")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
            .task { await load() }
        }
    }

    private func load() async {
        loading = true
        defer { loading = false }
        do {
            facts = try await chat.api.memories()
            problem = nil
        } catch {
            problem = Chat.describe(error)
        }
    }

    private func add() {
        let text = newFact.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !adding else { return }
        adding = true
        Task {
            defer { adding = false }
            do {
                try await chat.api.addMemory(text)
                newFact = ""
                await load()
            } catch {
                problem = Chat.describe(error)
            }
        }
    }

    private func forget(_ fact: Fact) {
        let before = facts
        facts.removeAll { $0.id == fact.id }
        Task {
            do { try await chat.api.forgetMemory(fact.id) }
            catch { facts = before; problem = Chat.describe(error) }
        }
    }

    private func keep(_ fact: Fact) {
        Task {
            do { try await chat.api.keepMemory(fact.id); await load() }
            catch { problem = Chat.describe(error) }
        }
    }
}

private struct FactRow: View {
    let fact: Fact

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(fact.text)
            HStack(spacing: 6) {
                if let due = fact.due { Label(Self.day(due), systemImage: "calendar") }
                if fact.loose { Text("picked up from a chat") }
                if let when = fact.updated ?? fact.created, fact.due == nil { Text(Self.ago(when)) }
            }
            .font(.caption)
            .foregroundStyle(.secondary)
        }
        .padding(.vertical, 2)
    }

    private static let iso: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }()

    static func ago(_ stamp: String) -> String {
        guard let d = iso.date(from: stamp) else { return "" }
        return d.formatted(.relative(presentation: .named))
    }

    /// `due` is a date ("2026-12-04") or a full timestamp.
    static func day(_ due: String) -> String {
        if let d = iso.date(from: due) { return d.formatted(date: .abbreviated, time: .omitted) }
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        if let d = f.date(from: String(due.prefix(10))) { return d.formatted(date: .abbreviated, time: .omitted) }
        return due
    }
}
