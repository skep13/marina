import PhotosUI
import SwiftUI
import UIKit

// MARK: switching between them

/// Marina and Narwhal side by side: swipe between them, or use the toggle.
struct RootView: View {
    @AppStorage("section") private var page = 0

    var body: some View {
        TabView(selection: $page) {
            ContentView().tag(0)
            NarwhalView().tag(1)
        }
        .tabViewStyle(.page(indexDisplayMode: .never))
        .ignoresSafeArea(.container, edges: [.top, .bottom])
        // The switch floats over the pages, which draw their own
        // background right up to the top of the screen.
        .overlay(alignment: .top) { SectionToggle(page: $page) }
        .background(page == 0 ? Color.night : Ops.ink)
        .animation(.easeInOut(duration: 0.3), value: page)
    }
}

struct SectionToggle: View {
    @Binding var page: Int
    @Namespace private var ns

    var body: some View {
        let ops = page == 1
        HStack(spacing: 2) {
            item("Marina", 0, colour: Color.accent,
                 font: .system(size: 14, weight: .semibold, design: .serif), icon: "moon.stars.fill")
            item("NARWHAL", 1, colour: Ops.tusk,
                 font: .system(size: 11.5, weight: .bold, design: .monospaced), icon: nil)
        }
        .padding(3)
        .background(ops ? AnyShapeStyle(Ops.panel) : AnyShapeStyle(.ultraThinMaterial),
                    in: RoundedRectangle(cornerRadius: 18, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous)
            .strokeBorder(ops ? Ops.line : .white.opacity(0.1), lineWidth: 0.5))
        .frame(maxWidth: .infinity)
        .padding(.top, 2).padding(.bottom, 4)
    }

    private func item(_ title: String, _ tag: Int, colour: Color, font: Font, icon: String?) -> some View {
        let on = page == tag
        return Button {
            withAnimation(.spring(duration: 0.35)) { page = tag }
        } label: {
            HStack(spacing: 5) {
                if let icon { Image(systemName: icon).font(.system(size: 10, weight: .semibold)) }
                else { NarwhalMark(colour: on ? .black : Ops.tusk.opacity(0.8)).frame(width: 18, height: 10) }
                Text(title).font(font).tracking(tag == 1 ? 1.2 : 0)
            }
                .foregroundStyle(on ? Color.black : .white.opacity(0.65))
                .frame(height: 18)
                .padding(.horizontal, 14).padding(.vertical, 6)
                .background {
                    if on {
                        RoundedRectangle(cornerRadius: 15, style: .continuous)
                            .fill(colour)
                            .matchedGeometryEffect(id: "pill", in: ns)
                    }
                }
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}
