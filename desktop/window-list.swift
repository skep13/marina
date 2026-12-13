// Where things are on screen, for Marina sitting on windows: the ordinary
// app windows front to back, the menu bar and each screen's usable area.
// Coordinates are global points, top-left origin (the same as Tauri's).
// Window bounds need no Screen Recording permission; titles do, and aren't
// read. Usage: marina-windows <own pid>  (its own windows are marked "own":
// she can sit on the chat window, but not on her own window)
import AppKit
import CoreGraphics

let own = Int(CommandLine.arguments.dropFirst().first ?? "") ?? -1
let primaryHeight = NSScreen.screens.first?.frame.height ?? 0

func flip(_ r: NSRect) -> [String: Double] {
    // AppKit's origin is the primary screen's bottom-left; CG's its top-left.
    ["x": r.minX, "y": primaryHeight - r.maxY, "w": r.width, "h": r.height]
}

var screens: [[String: Any]] = []
for s in NSScreen.screens {
    // The menu bar is what's above the visible frame at the top.
    let menu = s.frame.maxY - s.visibleFrame.maxY
    screens.append(["frame": flip(s.frame), "visible": flip(s.visibleFrame), "menu": menu])
}

var windows: [[String: Any]] = []
let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
if let list = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] {
    for w in list {
        guard (w[kCGWindowLayer as String] as? Int) == 0,
              let pid = w[kCGWindowOwnerPID as String] as? Int,
              (w[kCGWindowAlpha as String] as? Double ?? 1) > 0.05,
              let b = w[kCGWindowBounds as String] as? [String: Double],
              let id = w[kCGWindowNumber as String] as? Int,
              (b["Width"] ?? 0) >= 120, (b["Height"] ?? 0) >= 60 else { continue }
        windows.append(["id": id, "pid": pid, "own": pid == own,
                        "app": w[kCGWindowOwnerName as String] as? String ?? "",
                        "x": b["X"] ?? 0, "y": b["Y"] ?? 0, "w": b["Width"] ?? 0, "h": b["Height"] ?? 0])
    }
}

let out: [String: Any] = ["screens": screens, "windows": windows]
let data = try JSONSerialization.data(withJSONObject: out)
FileHandle.standardOutput.write(data)
