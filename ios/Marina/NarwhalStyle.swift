import PhotosUI
import SwiftUI
import UIKit

/// Narwhal's look: the palette and its mark, shared by every Narwhal screen.

// MARK: palette

enum Ops {
    static let ink = Color(hex: 0x17181C)       // page
    static let panel = Color(hex: 0x1E2025)     // sidebar, cards
    static let raised = Color(hex: 0x262A31)    // user bubble, chips
    static let code = Color(hex: 0x1F2227)
    static let line = Color(hex: 0x2C3038)
    static let text = Color(hex: 0xE6E8EC)
    static let dim = Color(hex: 0xA3A9B4)
    static let faint = Color(hex: 0x6F7682)
    static let tusk = Color(hex: 0x3ED2D3)      // accent, the security model
    static let tuskSoft = Color(hex: 0x173638)
    static let coder = Color(hex: 0xA594FF)     // KAT-Coder
    static let coderSoft = Color(hex: 0x2A2645)
    static let signal = Color(hex: 0xE3A43A)
    static let ok = Color(hex: 0x22A06B)
    static let alert = Color(hex: 0xFB923C)
    static func mono(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font {
        .system(size: size, weight: weight, design: .monospaced)
    }
    static func routeColour(_ route: String?) -> Color { route == "code" ? coder : tusk }
    static func routeSoft(_ route: String?) -> Color { route == "code" ? coderSoft : tuskSoft }
}

extension Color {
    init(hex: UInt32) {
        self.init(red: Double((hex >> 16) & 0xFF) / 255, green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255)
    }
}

/// The owner's narwhal logo (Assets: NarwhalLogo, a template image).
struct NarwhalMark: View {
    var colour: Color = Ops.tusk
    var body: some View {
        Image("NarwhalLogo").renderingMode(.template).resizable().scaledToFit().foregroundStyle(colour)
    }
}
