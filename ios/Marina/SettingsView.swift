import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var chat: Chat
    @ObservedObject private var watch = WatchLink.shared
    @Environment(\.dismiss) private var dismiss
    @State private var url = Settings.bridgeURL
    @State private var hermesURL = Settings.hermesDashboardURL
    @State private var token = Settings.token
    @State private var notify = Settings.notifyOn
    @State private var noName = Settings.noNameNeeded
    @State private var result: String?
    @State private var testing = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("https://lab3.tail35b6c6.ts.net", text: $url)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    SecureField("Token", text: $token)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                } header: {
                    Text("Her bridge on lab3")
                } footer: {
                    Text("The token is the bridge's web token (/etc/appliance/phone.token on lab3). It's kept in this phone's Keychain. Away from home, turn Tailscale on.")
                }

                Section {
                    Button {
                        test()
                    } label: {
                        HStack {
                            Text("Test connection")
                            Spacer()
                            if testing { ProgressView() }
                        }
                    }
                    if let result { Text(result).font(.footnote).foregroundStyle(.secondary) }
                }

                Section {
                    TextField("https://your-mac.tailnet.ts.net", text: $hermesURL)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    if !hermesURL.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                       Settings.validatedDashboardURL(hermesURL) == nil {
                        Text("Enter the HTTPS address of the Hermes dashboard.")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                } header: {
                    Text("Hermes workspace")
                } footer: {
                    Text("Open Hermes from Marina’s menu. Sign in on the dashboard over Tailscale.")
                }

                Section {
                    Toggle("Hands-free: no need to say her name", isOn: $noName)
                } footer: {
                    Text("On: she answers everything the mic hears. Off: only what starts or ends with \"Marina\".")
                }

                Section {
                    HStack {
                        Text(watch.watchName ?? "Moonwake Watch")
                        Spacer()
                        Text(watchStatus).foregroundStyle(.secondary)
                    }
                    if watch.state == .linked {
                        Button("Send to the watch now") { watch.push() }
                    }
                    Button("Find the watch again", role: .destructive) { watch.forget() }
                } header: {
                    Text("Watch")
                } footer: {
                    Text("Pair the watch once in iPhone Settings › Bluetooth. Moonwake then sends it Narwhal, Marina and the labs over Bluetooth, also while the app is closed.")
                }

                Section {
                    Toggle("Notify me when she messages first", isOn: $notify)
                } footer: {
                    Text("Works while the app is open or recently closed. iPhone stops apps installed with a free Apple ID from getting push notifications.")
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { save(); dismiss() }
                        .disabled(!hermesURL.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                                  && Settings.validatedDashboardURL(hermesURL) == nil)
                }
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
            }
        }
    }

    private var watchStatus: String {
        switch watch.state {
        case .linked:
            if let t = watch.lastSent { return "Linked · sent \(t.formatted(date: .omitted, time: .shortened))" }
            return "Linked"
        case .connecting: return "Not in range"
        case .searching: return "Looking…"
        case .unauthorized: return "Bluetooth not allowed"
        case .off: return "Bluetooth off"
        }
    }

    private func save() {
        Settings.bridgeURL = url
        Settings.hermesDashboardURL = hermesURL
        Settings.token = token
        Settings.notifyOn = notify
        Settings.noNameNeeded = noName
        chat.reconfigure()
    }

    private func test() {
        testing = true
        result = nil
        let bridge = Bridge(baseURL: URL(string: url.trimmingCharacters(in: .whitespaces)),
                            token: token.trimmingCharacters(in: .whitespacesAndNewlines))
        Task {
            do {
                let h = try await bridge.health()
                result = "Connected · \(h["model"] as? String ?? "ok") · \(h["memories"] as? Int ?? 0) memories"
            } catch {
                result = Chat.describe(error)
            }
            testing = false
        }
    }
}
