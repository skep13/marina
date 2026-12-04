import SwiftUI

@main
struct MarinaApp: App {
    @StateObject private var chat = Chat(avatar: AvatarController())
    @StateObject private var narwhal = NarwhalChat()
    @Environment(\.scenePhase) private var phase

    init() {
        Audio.playback()
        Notifier.ask()
        WatchLink.shared.start()   // feeds the watch over Bluetooth, also in the background
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(chat)
                .environmentObject(narwhal)
                .environmentObject(chat.avatar)
                .environmentObject(chat.recorder)
                .environmentObject(chat.handsFree)
                .preferredColorScheme(.dark)
                .task {
                    #if DEBUG
                    if CommandLine.arguments.contains("-demoWork") { chat.demoWork(); return }
                    if CommandLine.arguments.contains("-demoNarwhal") { narwhal.demo(); return }
                    #endif
                    narwhal.connect()
                    await chat.connect()
                    if Settings.handsFree && !chat.handsFree.on { chat.toggleHandsFree() }
                }
                .onOpenURL { _ in }   // marinaapp:// from a push: opening the app is the point
        }
        .onChange(of: phase) { _, now in
            chat.foreground = now == .active
            // Hands-free keeps her able to speak with the screen locked, so
            // she can keep talking to you here instead of pushing.
            if now == .background { chat.presence(chat.handsFree.on); narwhal.disconnect() }
            if now == .active {
                UNUserNotificationCenter.current().setBadgeCount(0)
                WatchLink.shared.push()
                narwhal.connect()
                Task { await chat.connect() }
            }
        }
    }
}

import UserNotifications
