//! Marina on the desktop: a transparent, always-on-top window with only her
//! in it, dragged out of the chat window's Avatar panel. She sits on other
//! apps' windows (desktop/ui/avatar-shim.js decides where); this side moves
//! the window, reports where the pointer and the other windows are, lets
//! clicks through where she isn't, and passes messages between her and the
//! chat window.
use serde::Deserialize;
use serde_json::{json, Value};
use std::process::Command;
use std::sync::Mutex;
use tauri::{
    AppHandle, LogicalPosition, LogicalSize, Manager, State, WebviewUrl, WebviewWindowBuilder,
};

pub const LABEL: &str = "mascot";
/// Her window at size 1, in points (wide enough for her arms, tall enough
/// for her standing with a margin).
const BASE_W: f64 = 260.0;
const BASE_H: f64 = 470.0;

#[derive(Default)]
pub struct Dock {
    /// The Avatar panel's place inside the chat window, in points.
    panel: Mutex<Option<(f64, f64, f64, f64)>>,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct CGPoint {
    x: f64,
    y: f64,
}

#[link(name = "CoreGraphics", kind = "framework")]
extern "C" {
    fn CGEventCreate(source: *const std::ffi::c_void) -> *mut std::ffi::c_void;
    fn CGEventGetLocation(event: *mut std::ffi::c_void) -> CGPoint;
    fn CGEventSourceButtonState(state: i32, button: u32) -> bool;
}
#[link(name = "CoreFoundation", kind = "framework")]
extern "C" {
    fn CFRelease(object: *const std::ffi::c_void);
}

/// The pointer in global points (top-left origin) and whether the left
/// button is down, wherever it is on screen.
#[tauri::command]
pub fn pointer() -> Value {
    // SAFETY: CGEventCreate(NULL) makes a fresh event holding the current
    // pointer location; it is released straight after reading it.
    let (p, down) = unsafe {
        let event = CGEventCreate(std::ptr::null());
        let p = if event.is_null() {
            CGPoint { x: 0.0, y: 0.0 }
        } else {
            let p = CGEventGetLocation(event);
            CFRelease(event);
            p
        };
        // kCGEventSourceStateCombinedSessionState = 0, left button = 0.
        (p, CGEventSourceButtonState(0, 0))
    };
    json!({ "x": p.x, "y": p.y, "down": down })
}

/// The other apps' windows, front to back, and the screens.
#[tauri::command]
pub async fn screen_layout() -> Result<Value, String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let helper = exe
        .parent()
        .and_then(std::path::Path::parent)
        .ok_or("Missing Marina bundle.")?
        .join("Helpers/marina-windows");
    let pid = std::process::id().to_string();
    tauri::async_runtime::spawn_blocking(move || {
        let out = Command::new(helper)
            .arg(pid)
            .output()
            .map_err(|_| "The window helper is unavailable.".to_string())?;
        serde_json::from_slice(&out.stdout).map_err(|_| "The window helper failed.".to_string())
    })
    .await
    .map_err(|e| e.to_string())?
}

fn finite(values: &[f64]) -> Result<(), String> {
    if values.iter().all(|v| v.is_finite() && v.abs() < 100_000.0) {
        Ok(())
    } else {
        Err("Invalid position.".into())
    }
}

/// Bring her out onto the desktop, her grab point under the pointer.
#[tauri::command]
pub fn mascot_open(app: AppHandle, x: f64, y: f64, scale: f64, grab_x: f64, grab_y: f64) -> Result<(), String> {
    finite(&[x, y, scale, grab_x, grab_y])?;
    let scale = scale.clamp(0.35, 2.5);
    let (w, h) = (BASE_W * scale, BASE_H * scale);
    let (left, top) = (x - grab_x.clamp(0.0, 1.0) * w, y - grab_y.clamp(0.0, 1.0) * h);
    if let Some(window) = app.get_webview_window(LABEL) {
        window.set_size(LogicalSize::new(w, h)).map_err(|e| e.to_string())?;
        window.set_position(LogicalPosition::new(left, top)).map_err(|e| e.to_string())?;
        window.show().map_err(|e| e.to_string())?;
        return Ok(());
    }
    WebviewWindowBuilder::new(&app, LABEL, WebviewUrl::App("avatar/index.html?mascot=1".into()))
        .title("Marina")
        .inner_size(w, h)
        .position(left, top)
        .decorations(false)
        .transparent(true)
        .shadow(false)
        .resizable(false)
        .always_on_top(true)
        .visible_on_all_workspaces(true)
        .skip_taskbar(true)
        .accept_first_mouse(true)
        .focused(false)
        .build()
        .map_err(|e| e.to_string())?;
    Ok(())
}

fn window(app: &AppHandle) -> Result<tauri::WebviewWindow, String> {
    app.get_webview_window(LABEL).ok_or_else(|| "She isn't on the desktop.".into())
}

#[tauri::command]
pub fn mascot_move(app: AppHandle, x: f64, y: f64) -> Result<(), String> {
    finite(&[x, y])?;
    window(&app)?
        .set_position(LogicalPosition::new(x, y))
        .map_err(|e| e.to_string())
}

/// Resize around her feet, so she stays where she stands or sits.
#[tauri::command]
pub fn mascot_scale(app: AppHandle, scale: f64) -> Result<Value, String> {
    finite(&[scale])?;
    let scale = scale.clamp(0.35, 2.5);
    let win = window(&app)?;
    let factor = win.scale_factor().map_err(|e| e.to_string())?;
    let pos = win.outer_position().map_err(|e| e.to_string())?.to_logical::<f64>(factor);
    let size = win.inner_size().map_err(|e| e.to_string())?.to_logical::<f64>(factor);
    let (w, h) = (BASE_W * scale, BASE_H * scale);
    let (x, y) = (pos.x + (size.width - w) / 2.0, pos.y + size.height - h);
    win.set_size(LogicalSize::new(w, h)).map_err(|e| e.to_string())?;
    win.set_position(LogicalPosition::new(x, y)).map_err(|e| e.to_string())?;
    Ok(json!({ "x": x, "y": y, "w": w, "h": h, "scale": scale }))
}

/// Her window's place in global points.
#[tauri::command]
pub fn mascot_frame(app: AppHandle) -> Result<Value, String> {
    let win = window(&app)?;
    let factor = win.scale_factor().map_err(|e| e.to_string())?;
    let pos = win.outer_position().map_err(|e| e.to_string())?.to_logical::<f64>(factor);
    let size = win.inner_size().map_err(|e| e.to_string())?.to_logical::<f64>(factor);
    Ok(json!({ "x": pos.x, "y": pos.y, "w": size.width, "h": size.height }))
}

/// Clicks go through her window except where she is.
#[tauri::command]
pub fn mascot_ignore(app: AppHandle, ignore: bool) -> Result<(), String> {
    window(&app)?
        .set_ignore_cursor_events(ignore)
        .map_err(|e| e.to_string())
}

/// The chat window tells us where its Avatar panel is (points, inside it).
#[tauri::command]
pub fn mascot_panel(dock: State<'_, Dock>, x: f64, y: f64, w: f64, h: f64) -> Result<(), String> {
    finite(&[x, y, w, h])?;
    *dock.panel.lock().map_err(|_| "Busy.")? = if w > 20.0 && h > 20.0 { Some((x, y, w, h)) } else { None };
    Ok(())
}

/// Where to drop her to put her back in the app: the Avatar panel, in
/// global points, if the chat window is showing it.
#[tauri::command]
pub fn dock_target(app: AppHandle, dock: State<'_, Dock>) -> Result<Value, String> {
    let Some((x, y, w, h)) = *dock.panel.lock().map_err(|_| "Busy.")? else {
        return Ok(Value::Null);
    };
    let main = app.get_webview_window("main").ok_or("No chat window.")?;
    if !main.is_visible().unwrap_or(false) || main.is_minimized().unwrap_or(false) {
        return Ok(Value::Null);
    }
    let factor = main.scale_factor().map_err(|e| e.to_string())?;
    let pos = main.inner_position().map_err(|e| e.to_string())?.to_logical::<f64>(factor);
    Ok(json!({ "x": pos.x + x, "y": pos.y + y, "w": w, "h": h }))
}

fn eval_in(app: &AppHandle, label: &str, function: &str, payload: &Value) -> Result<(), String> {
    let target = app.get_webview_window(label).ok_or("Window closed.")?;
    // The payload is JSON, which is a JavaScript expression, so it can't
    // break out of the call.
    target
        .eval(format!("window.{function} && window.{function}({payload})"))
        .map_err(|e| e.to_string())
}

/// Chat window -> her: say this, stop, act this out (see avatar-shim.js).
#[derive(Deserialize)]
pub struct Call {
    method: String,
    args: Value,
}

#[tauri::command]
pub fn mascot_call(app: AppHandle, call: Call) -> Result<(), String> {
    if !matches!(call.method.as_str(), "begin" | "chunk" | "end" | "stop" | "actText" | "act" | "unlock" | "say") {
        return Err("Unknown call.".into());
    }
    eval_in(&app, LABEL, "__mascot.call", &json!({ "method": call.method, "args": call.args }))
}

/// Her -> chat window: audio state, docked back, a click on her, etc.
#[tauri::command]
pub fn mascot_report(app: AppHandle, report: Value) -> Result<(), String> {
    eval_in(&app, "main", "__mascotReport", &report)
}

/// Back into the app: close her window and tell the chat window.
#[tauri::command]
pub fn mascot_dock(app: AppHandle) -> Result<(), String> {
    if let Some(win) = app.get_webview_window(LABEL) {
        win.close().map_err(|e| e.to_string())?;
    }
    eval_in(&app, "main", "__mascotReport", &json!({ "type": "docked" }))
}

/// What she's doing, for ~/Library/Logs/marina-mascot.log.
#[tauri::command]
pub fn mascot_log(line: String) {
    use std::io::Write;
    let Some(home) = std::env::var_os("HOME") else { return };
    let path = std::path::Path::new(&home).join("Library/Logs/marina-mascot.log");
    if std::fs::metadata(&path).map(|m| m.len() > 1_000_000).unwrap_or(false) {
        let _ = std::fs::remove_file(&path);
    }
    if let Ok(mut file) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
        let line: String = line.chars().filter(|c| !c.is_control()).take(500).collect();
        let _ = writeln!(file, "{line}");
    }
}

pub const MASCOT_COMMANDS: &[&str] = &[
    "mascot_log",
    "pointer",
    "screen_layout",
    "mascot_move",
    "mascot_scale",
    "mascot_frame",
    "mascot_ignore",
    "dock_target",
    "mascot_report",
    "mascot_dock",
];
