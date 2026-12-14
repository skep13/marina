//! Her eyes and hands on the Mac, both off unless the person turns Screen on
//! in the chat window. Seeing: a silent screenshot of the main display, sent
//! with their message or for a glance while she sits on the desktop. Doing:
//! one click, typed text, key or scroll at a time, each one pressed "Do it"
//! on by the person first (desktop/ui/screen.js), at a point she gave on a
//! 0..1000 grid over the last screenshot. macOS asks for Screen Recording and
//! Accessibility the first time.
use base64::{engine::general_purpose::STANDARD, Engine};
use serde::Deserialize;
use serde_json::{json, Value};
use std::ffi::c_void;
use std::process::Command;
use std::sync::Mutex;
use std::time::Duration;
use tauri::State;

/// The longest side of what she's sent: enough to read a window, small
/// enough to keep each turn quick on lab3.
const SHOT_EDGE: u32 = 1280;

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct CGPoint {
    x: f64,
    y: f64,
}
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct CGSize {
    width: f64,
    height: f64,
}
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct CGRect {
    origin: CGPoint,
    size: CGSize,
}

type Ref = *mut c_void;

#[link(name = "CoreGraphics", kind = "framework")]
extern "C" {
    fn CGPreflightScreenCaptureAccess() -> bool;
    fn CGRequestScreenCaptureAccess() -> bool;
    fn CGMainDisplayID() -> u32;
    fn CGDisplayBounds(display: u32) -> CGRect;
    fn CGEventCreateMouseEvent(source: Ref, kind: u32, at: CGPoint, button: u32) -> Ref;
    fn CGEventCreateKeyboardEvent(source: Ref, key: u16, down: bool) -> Ref;
    fn CGEventCreateScrollWheelEvent2(source: Ref, units: u32, count: u32, w1: i32, w2: i32, w3: i32) -> Ref;
    fn CGEventKeyboardSetUnicodeString(event: Ref, length: usize, text: *const u16);
    fn CGEventSetIntegerValueField(event: Ref, field: u32, value: i64);
    fn CGEventSetFlags(event: Ref, flags: u64);
    fn CGEventPost(tap: u32, event: Ref);
}
#[link(name = "ApplicationServices", kind = "framework")]
extern "C" {
    fn AXIsProcessTrusted() -> bool;
    fn AXIsProcessTrustedWithOptions(options: *const c_void) -> bool;
    static kAXTrustedCheckOptionPrompt: *const c_void;
}
#[link(name = "CoreFoundation", kind = "framework")]
extern "C" {
    fn CFRelease(object: *const c_void);
    fn CFDictionaryCreate(
        allocator: *const c_void,
        keys: *const *const c_void,
        values: *const *const c_void,
        count: isize,
        key_callbacks: *const c_void,
        value_callbacks: *const c_void,
    ) -> *const c_void;
    static kCFBooleanTrue: *const c_void;
    static kCFTypeDictionaryKeyCallBacks: u8;
    static kCFTypeDictionaryValueCallBacks: u8;
}

/// Where the last screenshot was, in global points, so her 0..1000 grid
/// maps back onto the screen.
#[derive(Default)]
pub struct Eyes {
    last: Mutex<Option<CGRect>>,
}

/// What macOS lets her do: see (Screen Recording) and act (Accessibility).
/// `ask` "see" or "control" shows macOS's own request for that one.
#[tauri::command]
pub fn screen_access(ask: Option<String>) -> Value {
    // SAFETY: plain permission queries; the options dictionary is built from
    // CoreFoundation's own constants and released after use.
    unsafe {
        match ask.as_deref() {
            Some("see") if !CGPreflightScreenCaptureAccess() => {
                CGRequestScreenCaptureAccess();
            }
            Some("control") if !AXIsProcessTrusted() => {
                let keys = [kAXTrustedCheckOptionPrompt];
                let values = [kCFBooleanTrue];
                let options = CFDictionaryCreate(
                    std::ptr::null(),
                    keys.as_ptr(),
                    values.as_ptr(),
                    1,
                    &kCFTypeDictionaryKeyCallBacks as *const u8 as *const c_void,
                    &kCFTypeDictionaryValueCallBacks as *const u8 as *const c_void,
                );
                AXIsProcessTrustedWithOptions(options);
                if !options.is_null() {
                    CFRelease(options);
                }
            }
            _ => {}
        }
        json!({ "see": CGPreflightScreenCaptureAccess(), "control": AXIsProcessTrusted() })
    }
}

/// A silent screenshot of the main display (screencapture -x: no shutter
/// sound), as a JPEG data URL no wider or taller than SHOT_EDGE.
#[tauri::command]
pub async fn screen_shot(eyes: State<'_, Eyes>) -> Result<Value, String> {
    // SAFETY: plain display queries.
    let (allowed, bounds) = unsafe { (CGPreflightScreenCaptureAccess(), CGDisplayBounds(CGMainDisplayID())) };
    if !allowed {
        return Err("Allow Screen Recording for this app in System Settings, then reopen it.".into());
    }
    let shot = tauri::async_runtime::spawn_blocking(|| -> Result<(Vec<u8>, u32, u32), String> {
        let dir = std::env::temp_dir().join(format!("app-screen-{}", std::process::id()));
        std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
        let path = dir.join("shot.jpg");
        let _ = std::fs::remove_file(&path);
        let taken = Command::new("/usr/sbin/screencapture")
            .args(["-x", "-m", "-t", "jpg"])
            .arg(&path)
            .status()
            .map_err(|_| "Could not take a screenshot.".to_string())?;
        if !taken.success() || !path.exists() {
            return Err("Could not take a screenshot.".into());
        }
        let edge = SHOT_EDGE.to_string();
        let shrunk = Command::new("/usr/bin/sips")
            .args(["-Z", &edge, "-s", "formatOptions", "70"])
            .arg(&path)
            .output()
            .map_err(|_| "Could not resize the screenshot.".to_string())?;
        if !shrunk.status.success() {
            return Err("Could not resize the screenshot.".into());
        }
        let size = Command::new("/usr/bin/sips")
            .args(["-g", "pixelWidth", "-g", "pixelHeight"])
            .arg(&path)
            .output()
            .map_err(|_| "Could not read the screenshot.".to_string())?;
        let text = String::from_utf8_lossy(&size.stdout);
        let dim = |key: &str| {
            text.lines()
                .find_map(|l| l.trim().strip_prefix(key).map(|v| v.trim().parse::<u32>().unwrap_or(0)))
                .unwrap_or(0)
        };
        let bytes = std::fs::read(&path).map_err(|e| e.to_string())?;
        let _ = std::fs::remove_file(&path);
        Ok((bytes, dim("pixelWidth:"), dim("pixelHeight:")))
    })
    .await
    .map_err(|_| "Could not take a screenshot.".to_string())??;
    *eyes.last.lock().map_err(|_| "Screen state is unavailable.")? = Some(bounds);
    Ok(json!({
        "url": format!("data:image/jpeg;base64,{}", STANDARD.encode(&shot.0)),
        "width": shot.1,
        "height": shot.2,
    }))
}

/// One step she asked to take, the person having said yes to it.
#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Step {
    /// At (x, y) on a 0..1000 grid over the last screenshot.
    Click { x: f64, y: f64, #[serde(default)] count: u8, #[serde(default)] right: bool },
    Type { text: String },
    /// Like "cmd+t", "return" or "shift+tab".
    Key { combo: String },
    /// Lines; positive scrolls down.
    Scroll { amount: i32 },
}

fn post(event: Ref) -> Result<(), String> {
    if event.is_null() {
        return Err("macOS refused the input event.".into());
    }
    // SAFETY: a fresh event from CGEventCreate*, posted once and released.
    unsafe {
        CGEventPost(0, event);
        CFRelease(event);
    }
    Ok(())
}

fn key_code(name: &str) -> Option<u16> {
    const KEYS: &[(&str, u16)] = &[
        ("a", 0), ("s", 1), ("d", 2), ("f", 3), ("h", 4), ("g", 5), ("z", 6), ("x", 7), ("c", 8),
        ("v", 9), ("b", 11), ("q", 12), ("w", 13), ("e", 14), ("r", 15), ("y", 16), ("t", 17),
        ("1", 18), ("2", 19), ("3", 20), ("4", 21), ("6", 22), ("5", 23), ("=", 24), ("9", 25),
        ("7", 26), ("-", 27), ("8", 28), ("0", 29), ("]", 30), ("o", 31), ("u", 32), ("[", 33),
        ("i", 34), ("p", 35), ("return", 36), ("enter", 36), ("l", 37), ("j", 38), ("'", 39),
        ("k", 40), (";", 41), ("\\", 42), (",", 43), ("/", 44), ("n", 45), ("m", 46), (".", 47),
        ("tab", 48), ("space", 49), ("`", 50), ("delete", 51), ("backspace", 51), ("escape", 53),
        ("esc", 53), ("home", 115), ("pageup", 116), ("forwarddelete", 117), ("end", 119),
        ("pagedown", 121), ("left", 123), ("right", 124), ("down", 125), ("up", 126),
    ];
    KEYS.iter().find(|(k, _)| *k == name).map(|(_, c)| *c)
}

/// "cmd+shift+t" as a key code and modifier flags.
pub fn parse_combo(combo: &str) -> Option<(u16, u64)> {
    let mut flags = 0u64;
    let mut key = None;
    for part in combo.to_lowercase().split('+').map(str::trim).filter(|p| !p.is_empty()) {
        match part {
            "cmd" | "command" | "⌘" => flags |= 0x10_0000,
            "shift" => flags |= 0x2_0000,
            "alt" | "option" | "opt" => flags |= 0x8_0000,
            "ctrl" | "control" => flags |= 0x4_0000,
            other if key.is_none() => key = Some(key_code(other)?),
            _ => return None,
        }
    }
    Some((key?, flags))
}

/// Takes one step on the screen. Only the chat window can call this, and
/// it does so only after the person pressed "Do it" for this step.
#[tauri::command]
pub async fn screen_act(eyes: State<'_, Eyes>, step: Step) -> Result<(), String> {
    // SAFETY: plain permission query.
    if !unsafe { AXIsProcessTrusted() } {
        return Err("Allow this app under Accessibility in System Settings first.".into());
    }
    match step {
        Step::Click { x, y, count, right } => {
            let frame = eyes.last.lock().map_err(|_| "Screen state is unavailable.")?
                .ok_or("She needs to look at the screen first.")?;
            if !(0.0..=1000.0).contains(&x) || !(0.0..=1000.0).contains(&y) {
                return Err("That point is off the screen.".into());
            }
            let at = CGPoint {
                x: frame.origin.x + x / 1000.0 * frame.size.width,
                y: frame.origin.y + y / 1000.0 * frame.size.height,
            };
            let (down, up, button) = if right { (3, 4, 1) } else { (1, 2, 0) };
            // SAFETY: fresh events, each posted once by `post`.
            unsafe { post(CGEventCreateMouseEvent(std::ptr::null_mut(), 5, at, 0))?; }
            tokio_sleep(60).await;
            for n in 1..=count.clamp(1, 3) {
                unsafe {
                    let d = CGEventCreateMouseEvent(std::ptr::null_mut(), down, at, button);
                    if !d.is_null() { CGEventSetIntegerValueField(d, 1, n as i64); }
                    post(d)?;
                    let u = CGEventCreateMouseEvent(std::ptr::null_mut(), up, at, button);
                    if !u.is_null() { CGEventSetIntegerValueField(u, 1, n as i64); }
                    post(u)?;
                }
                tokio_sleep(40).await;
            }
        }
        Step::Type { text } => {
            if text.is_empty() || text.chars().count() > 2000 {
                return Err("The text to type is empty or too long.".into());
            }
            let units: Vec<u16> = text.replace("\r\n", "\n").encode_utf16().collect();
            for chunk in units.chunks(16) {
                for down in [true, false] {
                    unsafe {
                        let e = CGEventCreateKeyboardEvent(std::ptr::null_mut(), 0, down);
                        if !e.is_null() { CGEventKeyboardSetUnicodeString(e, chunk.len(), chunk.as_ptr()); }
                        post(e)?;
                    }
                }
                tokio_sleep(12).await;
            }
        }
        Step::Key { combo } => {
            let (key, flags) = parse_combo(&combo).ok_or("She asked for a key this app doesn't know.")?;
            for down in [true, false] {
                unsafe {
                    let e = CGEventCreateKeyboardEvent(std::ptr::null_mut(), key, down);
                    if !e.is_null() { CGEventSetFlags(e, flags); }
                    post(e)?;
                }
            }
        }
        Step::Scroll { amount } => {
            let lines = amount.clamp(-30, 30);
            // Units 1: lines. Negative wheel values scroll the content down.
            unsafe { post(CGEventCreateScrollWheelEvent2(std::ptr::null_mut(), 1, 1, -lines, 0, 0))?; }
        }
    }
    Ok(())
}

async fn tokio_sleep(ms: u64) {
    let _ = tauri::async_runtime::spawn_blocking(move || std::thread::sleep(Duration::from_millis(ms))).await;
}

#[cfg(test)]
mod tests {
    use super::parse_combo;

    #[test]
    fn key_combos() {
        assert_eq!(parse_combo("cmd+t"), Some((17, 0x10_0000)));
        assert_eq!(parse_combo("Shift+Tab"), Some((48, 0x2_0000)));
        assert_eq!(parse_combo("return"), Some((36, 0)));
        assert_eq!(parse_combo("cmd+nope"), None);
        assert_eq!(parse_combo("cmd"), None);
    }
}
