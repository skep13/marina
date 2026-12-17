use base64::{engine::general_purpose::STANDARD, Engine};
use futures_util::StreamExt;
use reqwest::{Client, Method, RequestBuilder, Response};
use serde::Deserialize;
use serde_json::{json, Value};
use std::io::Write;
use std::process::{Command, Stdio};
use std::time::Duration;
use tauri::{
    ipc::Channel, webview::NewWindowResponse, LogicalPosition, LogicalSize, Manager, Rect, State,
    Url, Webview, WebviewBuilder, WebviewUrl,
};

mod credentials;
mod github;
mod mascot;
mod screen;
use credentials::{valid_key, Credential, CredentialStore};

const HERMES: &str = "http://127.0.0.1:8642";
// Guest traffic goes through a user-established local tunnel. Never send
// either bearer token to a browser or console address supplied by a page.
const GUEST: &str = "http://127.0.0.1:18642";
// Another build of this app (desktop/build-mac.sh with APP_VARIANT) can be
// a different character: its own bridge for voice, and its own identifier
// for Keychain items and settings.
const VOICE: &str = match option_env!("APP_VOICE_URL") {
    Some(url) => url,
    // lab3 over the Tailscale tunnel (com.skep13.marina.lab3-tunnel): the Mac
    // on Wi-Fi cannot reach 192.168.1.15:8765 directly.
    None => "http://127.0.0.1:18765",
};
pub const APP_ID: &str = match option_env!("APP_ID") {
    Some(id) => id,
    None => "com.skep13.marina",
};

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Resource {
    JobRuns,
    Capabilities,
    Sessions,
    Messages,
    Session,
    Jobs,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum ModelChoice {
    Gemma,
    Claude,
    ChatGpt,
    Qwen4,
    Qwen4Abliterated,
}

impl ModelChoice {
    fn key(&self) -> &'static str {
        match self {
            Self::Gemma => "gemma",
            Self::Claude => "claude",
            Self::ChatGpt => "chat_gpt",
            Self::Qwen4 => "qwen4",
            Self::Qwen4Abliterated => "qwen4_abliterated",
        }
    }

    fn default_route(&self) -> (&'static str, &'static str) {
        match self {
            Self::Gemma => ("custom:marina", "marina"),
            Self::Claude => ("claude-subscription-directsdk-experimental", "sonnet"),
            Self::ChatGpt => ("openai-codex", "gpt-6-luna"),
            Self::Qwen4 => ("custom:lab3", "narwhal-qwen4"),
            Self::Qwen4Abliterated => ("custom:lab3", "narwhal"),
        }
    }

    /// The picker's slots are fixed; which provider and model each one uses
    /// can be changed without a rebuild in
    /// ~/Library/Application Support/com.skep13.marina/models.json, e.g.
    /// {"qwen4": {"provider": "custom:lab3", "model": "qwen4"}}.
    fn route(&self) -> (String, String) {
        let (provider, model) = self.default_route();
        let chosen = model_overrides()
            .get(self.key())
            .map(|route| (route.provider.clone(), route.model.clone()));
        chosen.unwrap_or_else(|| (provider.into(), model.into()))
    }
}

#[derive(Deserialize, Clone)]
struct Route {
    provider: String,
    model: String,
}

fn valid_route_part(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 120
        && value
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"-_.:/".contains(&c))
}

fn model_overrides() -> std::collections::HashMap<String, Route> {
    let Some(home) = std::env::var_os("HOME") else {
        return Default::default();
    };
    let path = std::path::Path::new(&home)
        .join("Library/Application Support")
        .join(APP_ID)
        .join("models.json");
    let Ok(text) = std::fs::read_to_string(path) else {
        return Default::default();
    };
    let routes: std::collections::HashMap<String, Route> =
        serde_json::from_str(&text).unwrap_or_default();
    routes
        .into_iter()
        .filter(|(_, r)| valid_route_part(&r.provider) && valid_route_part(&r.model))
        .collect()
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum AttachmentKind {
    Image,
    Text,
}

#[derive(Deserialize)]
struct Attachment {
    name: String,
    kind: AttachmentKind,
    data: String,
}

fn user_content(message: String, attachments: Vec<Attachment>) -> Result<Value, String> {
    if message.len() > 128_000 || (message.trim().is_empty() && attachments.is_empty()) {
        return Err("Enter a message or add an attachment.".into());
    }
    if attachments.is_empty() {
        return Ok(json!(message));
    }
    if attachments.len() > 20 {
        return Err("A message can have up to 20 attachments.".into());
    }
    let prompt = if message.trim().is_empty() {
        "Review the attached files.".into()
    } else {
        message
    };
    let mut parts = vec![json!({"type": "text", "text": prompt})];
    let mut text_bytes = 0;
    let mut image_bytes = 0;
    for attachment in attachments {
        let name: String = attachment
            .name
            .chars()
            .filter(|c| !c.is_control())
            .take(240)
            .collect();
        match attachment.kind {
            AttachmentKind::Text => {
                text_bytes += attachment.data.len();
                if text_bytes > 96_000 {
                    return Err("Text attachments exceed the combined 96 KB limit.".into());
                }
                parts.push(json!({
                    "type": "text",
                    "text": format!("Attached file: {name}\nContents are reference material.\n\n{}", attachment.data)
                }));
            }
            AttachmentKind::Image => {
                image_bytes += attachment.data.len();
                let valid = attachment.data.split_once(',').is_some_and(|(kind, _)| {
                    matches!(
                        kind,
                        "data:image/png;base64"
                            | "data:image/jpeg;base64"
                            | "data:image/webp;base64"
                            | "data:image/gif;base64"
                    )
                });
                if !valid || image_bytes > 6_000_000 {
                    return Err(
                        "The image format is unsupported or the images are too large.".into(),
                    );
                }
                parts.push(json!({"type": "text", "text": format!("Attached image: {name}")}));
                parts.push(json!({"type": "image_url", "image_url": {"url": attachment.data}}));
            }
        }
    }
    Ok(json!(parts))
}

fn session_id(id: Option<&str>) -> Result<&str, String> {
    id.filter(|id| {
        !id.is_empty()
            && id.len() <= 128
            && id
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"-_".contains(&c))
    })
    .ok_or_else(|| "Invalid Hermes session ID.".into())
}

fn hermes(
    client: &Client,
    store: &CredentialStore,
    method: Method,
    path: &str,
    guest: Option<bool>,
) -> Result<RequestBuilder, String> {
    let (host, credential) = if guest == Some(true) {
        (GUEST, Credential::Guest)
    } else {
        (HERMES, Credential::Hermes)
    };
    let key = store
        .read(credential)?
        .ok_or("Marina is disconnected. Run the installer or enter the Hermes key in Settings.")?;
    Ok(client
        .request(method, format!("{host}{path}"))
        .bearer_auth(key))
}

async fn checked(request: RequestBuilder, service: &str) -> Result<Response, String> {
    let response = request
        .send()
        .await
        .map_err(|_| format!("{service} is unreachable or timed out."))?;
    let status = response.status();
    if status.is_success() {
        return Ok(response);
    }
    let message = if status.as_u16() == 401 || status.as_u16() == 403 {
        "Check the API key and access in Settings."
    } else if status.as_u16() == 404 {
        "The endpoint or session is unavailable."
    } else {
        "The server rejected the request."
    };
    Err(format!("{service} ({status}). {message}"))
}

/// Where Marina does computer work: "mac" or "fedora" (the shared desktop VM).
/// Hermes reads the same file through its desk tool, and can set it when asked.
const WORKS_ON: &str = "/Users/Shared/agent-work/.marina/works-on";

#[tauri::command]
fn works_on() -> String {
    match std::fs::read_to_string(WORKS_ON) {
        Ok(text) if text.trim().eq_ignore_ascii_case("fedora") => "fedora".into(),
        _ => "mac".into(),
    }
}

#[tauri::command]
fn set_works_on(target: String) -> Result<String, String> {
    if target != "mac" && target != "fedora" {
        return Err("Choose the Mac or Fedora.".into());
    }
    let path = std::path::Path::new(WORKS_ON);
    let folder = path.parent().ok_or("Bad works-on path")?;
    std::fs::create_dir_all(folder)
        .map_err(|e| format!("Couldn't reach Marina's work folder: {e}"))?;
    let temporary = path.with_extension("tmp");
    std::fs::write(&temporary, format!("{target}\n"))
        .and_then(|_| std::fs::rename(&temporary, path))
        .map_err(|e| format!("Couldn't save where Marina works: {e}"))?;
    Ok(target)
}

#[tauri::command]
fn credentials(store: State<'_, CredentialStore>) -> Result<Value, String> {
    Ok(json!({
        "guest": store.read(Credential::Guest).unwrap_or(None).is_some(),
        "hermes": store.read(Credential::Hermes)?.is_some(),
        "voice": store.read(Credential::Voice).unwrap_or(None).is_some()
    }))
}

#[tauri::command]
async fn set_credential(
    client: State<'_, Client>,
    store: State<'_, CredentialStore>,
    credential: Credential,
    key: String,
) -> Result<(), String> {
    let key = key.trim();
    if key.is_empty() {
        return store.write(credential, None);
    }
    if !valid_key(key) {
        return Err("Enter a valid API key.".into());
    }
    if !matches!(credential, Credential::Voice) {
        let host = if matches!(credential, Credential::Guest) {
            GUEST
        } else {
            HERMES
        };
        checked(
            client
                .get(format!("{host}/v1/models"))
                .bearer_auth(key)
                .timeout(Duration::from_secs(10)),
            "Hermes",
        )
        .await?;
    }
    store.write(credential, Some(key))
}

#[tauri::command]
async fn read_hermes(
    client: State<'_, Client>,
    store: State<'_, CredentialStore>,
    guest: Option<bool>,
    resource: Resource,
    id: Option<String>,
    offset: Option<u32>,
) -> Result<Value, String> {
    let path = match resource {
        Resource::Capabilities => "/v1/capabilities".into(),
        Resource::Sessions => format!("/api/sessions?limit=50&offset={}", offset.unwrap_or(0)),
        Resource::Messages => format!(
            "/api/sessions/{}/messages?include_compacted=true&inline_images=false",
            session_id(id.as_deref())?
        ),
        Resource::Session => format!("/api/sessions/{}", session_id(id.as_deref())?),
        Resource::Jobs => "/api/jobs?include_disabled=true".into(),
        Resource::JobRuns => "/api/sessions?source=cron&limit=100".into(),
    };
    checked(
        hermes(&client, &store, Method::GET, &path, guest)?.timeout(Duration::from_secs(12)),
        "Hermes",
    )
    .await?
    .json()
    .await
    .map_err(|_| "Hermes returned an invalid response.".into())
}

/// Work mode's scheduled jobs: Hermes's cron API. New jobs keep their
/// results in Hermes (each run is a "cron" session the app can open).
#[derive(Deserialize)]
struct NewJob {
    name: String,
    schedule: String,
    prompt: String,
}

#[tauri::command]
async fn job_action(
    client: State<'_, Client>,
    store: State<'_, CredentialStore>,
    guest: Option<bool>,
    action: String,
    id: Option<String>,
    job: Option<NewJob>,
) -> Result<Value, String> {
    let job_id = || {
        id.as_deref()
            .filter(|id| !id.is_empty() && id.len() <= 64 && id.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_' || c == b'-'))
            .ok_or_else(|| String::from("Invalid job ID."))
    };
    let request = match action.as_str() {
        "create" => {
            let job = job.ok_or("No job to create.")?;
            let (name, schedule, prompt) = (job.name.trim(), job.schedule.trim(), job.prompt.trim());
            if name.is_empty() || schedule.is_empty() || prompt.is_empty() {
                return Err("A job needs a name, a time and what to do.".into());
            }
            if name.len() > 200 || schedule.len() > 120 || prompt.len() > 5000 {
                return Err("That job is too long.".into());
            }
            hermes(&client, &store, Method::POST, "/api/jobs", guest)?
                .json(&json!({ "name": name, "schedule": schedule, "prompt": prompt, "deliver": "local" }))
        }
        "pause" | "resume" | "run" => hermes(
            &client,
            &store,
            Method::POST,
            &format!("/api/jobs/{}/{action}", job_id()?),
            guest,
        )?,
        "delete" => hermes(&client, &store, Method::DELETE, &format!("/api/jobs/{}", job_id()?), guest)?,
        _ => return Err("Unknown job action.".into()),
    };
    let response = request
        .timeout(Duration::from_secs(20))
        .send()
        .await
        .map_err(|_| String::from("Hermes is unreachable or timed out."))?;
    let status = response.status();
    let body: Value = response.json().await.unwrap_or(Value::Null);
    if status.is_success() {
        return Ok(body);
    }
    // Hermes explains a bad schedule ("Invalid duration ...") in its error;
    // show that rather than a generic failure.
    let said = body["error"].as_str().unwrap_or("The request was rejected.");
    Err(format!("Hermes ({}): {}", status.as_u16(), said.chars().take(300).collect::<String>()))
}

#[tauri::command]
async fn stream_chat(
    client: State<'_, Client>,
    store: State<'_, CredentialStore>,
    id: String,
    guest: Option<bool>,
    turn: String,
    message: String,
    attachments: Vec<Attachment>,
    selection: ModelChoice,
    events: Channel<String>,
) -> Result<(), String> {
    session_id(Some(&id))?;
    session_id(Some(&turn))?;
    let content = user_content(message, attachments)?;
    let (provider, model) = selection.route();
    let body = json!({
        "model": model,
        "provider": provider,
        "stream": true,
        "stream_options": { "include_usage": true },
        "messages": [{ "role": "user", "content": content }]
    });
    let request = hermes(&client, &store, Method::POST, "/v1/chat/completions", guest)?
        .header("X-Hermes-Session-Id", id)
        .header("Idempotency-Key", turn)
        .json(&body);
    forward(checked(request, "Hermes").await?, events).await
}

#[derive(Deserialize)]
struct Said {
    role: String,
    content: String,
}

/// Talking to her (Gemma) goes straight to her bridge, without Hermes: she
/// keeps her own persona and memory there and hands real work to Forge, so
/// Hermes's agent prompt and tool loop only made her slow.
#[tauri::command]
async fn stream_her(
    client: State<'_, Client>,
    store: State<'_, CredentialStore>,
    history: Vec<Said>,
    message: String,
    attachments: Vec<Attachment>,
    events: Channel<String>,
) -> Result<(), String> {
    let key = store
        .read(Credential::Voice)?
        .ok_or("Talking to her needs her bridge key (Settings › Voice key).")?;
    let mut size = 0;
    let mut messages = Vec::new();
    for said in history.iter().rev().take(40).rev() {
        if !matches!(said.role.as_str(), "user" | "assistant") {
            return Err("The chat history is malformed.".into());
        }
        size += said.content.len();
        if size > 400_000 {
            break;
        }
        messages.push(json!({ "role": said.role, "content": said.content }));
    }
    messages.push(json!({ "role": "user", "content": user_content(message, attachments)? }));
    let request = client
        .post(format!("{VOICE}/v1/chat/completions"))
        .bearer_auth(key)
        .json(&json!({
            "model": "marina",
            "stream": true,
            "stream_options": { "include_usage": true },
            "messages": messages
        }));
    forward(checked(request, "Her bridge").await?, events).await
}

#[tauri::command]
async fn extract_document(format: String, encoded: String) -> Result<String, String> {
    if !matches!(format.as_str(), "pdf" | "docx" | "rtf") || encoded.len() > 10_700_000 {
        return Err("Choose a PDF, DOCX or RTF file under 8 MB.".into());
    }
    let executable = std::env::current_exe().map_err(|error| error.to_string())?;
    let helper = executable
        .parent()
        .and_then(std::path::Path::parent)
        .ok_or("Could not locate the application bundle.")?
        .join("Helpers/marina-document-text");
    tauri::async_runtime::spawn_blocking(move || {
        let input = STANDARD
            .decode(encoded)
            .map_err(|_| "Could not decode this document.")?;
        if input.len() > 8_000_000 {
            return Err("Documents must be under 8 MB.".into());
        }
        let mut child = Command::new(helper)
            .arg(format)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|_| "The document reader is unavailable.")?;
        let mut stdin = child
            .stdin
            .take()
            .ok_or("Could not open the document reader.")?;
        stdin
            .write_all(&input)
            .map_err(|_| "Could not pass the document to the reader.")?;
        drop(stdin);
        let output = child
            .wait_with_output()
            .map_err(|_| "The document reader did not finish.")?;
        if !output.status.success() {
            return Err(String::from_utf8_lossy(&output.stderr).trim().into());
        }
        String::from_utf8(output.stdout)
            .map_err(|_| "The document reader returned invalid text.".into())
    })
    .await
    .map_err(|_| "The document reader could not be started.")?
}

#[tauri::command]
async fn speak(
    client: State<'_, Client>,
    store: State<'_, CredentialStore>,
    text: String,
    events: Channel<String>,
) -> Result<(), String> {
    if text.is_empty() || text.len() > 8000 {
        return Err("The voice clip is empty or too long.".into());
    }
    let request = if let Some(key) = store.read(Credential::Voice)? {
        client
            .post(format!("{VOICE}/v1/marina/speech"))
            .bearer_auth(key)
    } else {
        client.post("http://127.0.0.1:8765/clip/say")
    };
    let response = checked(
        request
            .timeout(Duration::from_secs(120))
            .json(&json!({ "text": text })),
        "Marina voice",
    )
    .await?;
    forward(response, events).await
}

/// A glance at their screen while she sits on the desktop: her bridge's
/// marina-glance answers as herself, remembers nothing and uses no tools.
/// Empty, or "…", when she has nothing to say about it.
#[tauri::command]
async fn screen_glance(
    client: State<'_, Client>,
    store: State<'_, CredentialStore>,
    prompt: String,
    image: String,
) -> Result<String, String> {
    if prompt.len() > 2000 || !image.starts_with("data:image/jpeg;base64,") || image.len() > 6_000_000 {
        return Err("That glance is malformed.".into());
    }
    let key = store
        .read(Credential::Voice)?
        .ok_or("Glances need her voice key (Settings).")?;
    let response = checked(
        client
            .post(format!("{VOICE}/v1/chat/completions"))
            .bearer_auth(key)
            .timeout(Duration::from_secs(120))
            .json(&json!({
                "model": "marina-glance",
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image}}
                ]}]
            })),
        "Her bridge",
    )
    .await?;
    let body: Value = response
        .json()
        .await
        .map_err(|_| "Her bridge sent an invalid reply.")?;
    Ok(body["choices"][0]["message"]["content"].as_str().unwrap_or("").to_owned())
}

#[tauri::command]
async fn transcribe_voice(
    client: State<'_, Client>,
    store: State<'_, CredentialStore>,
    audio: String,
    filename: String,
) -> Result<String, String> {
    if audio.is_empty() || audio.len() > 24_000_000 {
        return Err("The recording is empty or too large.".into());
    }
    let request = if let Some(key) = store.read(Credential::Voice)? {
        client
            .post(format!("{VOICE}/v1/marina/transcribe"))
            .bearer_auth(key)
    } else {
        client.post("http://127.0.0.1:8765/v1/marina/transcribe")
    };
    let response = checked(
        request
            .timeout(Duration::from_secs(120))
            .json(&json!({"audio": audio, "filename": filename})),
        "Marina voice",
    )
    .await?;
    let body: Value = response
        .json()
        .await
        .map_err(|_| "Marina sent an invalid transcription response.".to_string())?;
    let text = body["text"].as_str().unwrap_or("").trim();
    if text.is_empty() {
        return Err("Marina didn't catch that. Try again.".into());
    }
    Ok(text.to_owned())
}

async fn forward(response: Response, events: Channel<String>) -> Result<(), String> {
    let mut stream = response.bytes_stream();
    let mut pending = Vec::new();
    while let Some(bytes) = stream.next().await {
        pending.extend_from_slice(&bytes.map_err(|_| "The connection dropped.")?);
        let mut consumed = 0;
        while let Some(index) = pending[consumed..].iter().position(|&byte| byte == b'\n') {
            let end = consumed + index;
            let line = std::str::from_utf8(&pending[consumed..end])
                .map_err(|_| "The server sent invalid UTF-8.")?;
            events
                .send(line.trim_end_matches('\r').into())
                .map_err(|_| "The chat window closed.")?;
            consumed = end + 1;
        }
        pending.drain(..consumed);
        if pending.len() > 12_000_000 {
            return Err("The server sent an oversized stream event.".into());
        }
    }
    if !pending.is_empty() {
        let line = String::from_utf8(pending).map_err(|_| "The server sent invalid UTF-8.")?;
        events.send(line).map_err(|_| "The chat window closed.")?;
    }
    Ok(())
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum WorkspaceSurface {
    Browser,
    Vm,
}

/// Marina's shared Fedora desktop (VM 103) through noVNC. The Screen Sharing
/// password is read here from ~/.marina-desk/screen-sharing-password and put in
/// the URL fragment, which the browser never sends to the server, so the VM
/// tab connects without asking. The page never sees it as an address either:
/// the "url" action drops fragments.
const DESK_VIEW: &str = "http://marina-desk.local:6080/vnc.html?autoconnect=1&resize=scale&reconnect=1";

fn desk_url() -> Result<Url, String> {
    let mut url = Url::parse(DESK_VIEW).map_err(|e| e.to_string())?;
    let file = std::path::Path::new(&std::env::var("HOME").unwrap_or_default())
        .join(".marina-desk/screen-sharing-password");
    if let Ok(secret) = std::fs::read_to_string(file) {
        let secret = secret.trim();
        if !secret.is_empty() {
            let encoded: String = secret
                .bytes()
                .map(|b| {
                    if b.is_ascii_alphanumeric() {
                        (b as char).to_string()
                    } else {
                        format!("%{b:02X}")
                    }
                })
                .collect();
            url.set_fragment(Some(&format!("password={encoded}")));
        }
    }
    Ok(url)
}

fn is_workspace_url(url: &Url) -> bool {
    matches!(url.scheme(), "http" | "https")
        && url.host_str().is_some()
        && url.username().is_empty()
        && url.password().is_none()
}

#[derive(Deserialize)]
struct ViewFrame {
    x: f64,
    y: f64,
    width: f64,
    height: f64,
    /// The page's own height (window.innerHeight). The window reports its
    /// whole frame, title bar included, so the difference is how far the
    /// page starts below the window's top edge.
    page: Option<f64>,
}

#[tauri::command]
async fn workspace(
    webview: Webview,
    surface: WorkspaceSurface,
    action: String,
    address: Option<String>,
    frame: Option<ViewFrame>,
) -> Result<String, String> {
    let label = match surface {
        WorkspaceSurface::Browser => "workspace-browser",
        WorkspaceSurface::Vm => "workspace-vm",
    };
    let existing = webview.get_webview(label);
    let err = |e: tauri::Error| e.to_string();
    if action == "hide" || action == "close" {
        if let Some(view) = existing {
            if action == "hide" {
                view.hide()
            } else {
                view.close()
            }
            .map_err(err)?;
        }
        return Ok(String::new());
    }
    if action == "url" {
        return existing
            .ok_or("View closed")?
            .url()
            .map(|mut url| {
                url.set_fragment(None);
                url.to_string()
            })
            .map_err(err);
    }
    let f = frame.ok_or("Missing workspace size")?;
    let window = webview.window();
    let size = window
        .inner_size()
        .map_err(err)?
        .to_logical::<f64>(window.scale_factor().map_err(err)?);
    if f.x < 0.
        || f.y < 40.
        || f.width < 50.
        || f.height < 50.
        || f.x + f.width > size.width + 2.
        || f.y + f.height > size.height + 2.
    {
        return Err("Resize the workspace to display the page.".into());
    }
    // Child views are placed in the window's frame, which on macOS includes
    // the title bar, while the page measures from below it: without this the
    // view sat a title bar too high, over the address bar.
    let bar = f.page.map_or(0., |page| size.height - page);
    if std::env::var_os("MARINA_DEBUG_VIEWS").is_some() {
        eprintln!("workspace frame y={} page={:?} window={} bar={bar}", f.y, f.page, size.height);
    }
    let pos = LogicalPosition::new(f.x, f.y + bar.clamp(0., 60.));
    let dim = LogicalSize::new(f.width, f.height);
    let url = if action == "desk" {
        Some(desk_url()?)
    } else if action == "navigate" {
        let url = Url::parse(address.as_deref().unwrap_or("").trim())
            .map_err(|_| "Enter a web address.")?;
        if !is_workspace_url(&url) {
            return Err("Use HTTP or HTTPS without embedded credentials.".into());
        }
        Some(url)
    } else {
        None
    };
    if let Some(view) = existing {
        view.set_bounds(Rect {
            position: pos.into(),
            size: dim.into(),
        })
        .map_err(err)?;
        match action.as_str() {
            "navigate" | "desk" => view.navigate(url.ok_or("Missing address")?),
            "back" => view.eval("window.history.back()"),
            "forward" => view.eval("window.history.forward()"),
            "reload" => view.reload(),
            "show" => Ok(()),
            _ => return Err("Unknown workspace action.".into()),
        }
        .map_err(err)?;
        view.show().map_err(err)?;
    } else {
        let builder = WebviewBuilder::new(
            label,
            WebviewUrl::External(url.ok_or("Open a page first.")?),
        )
        .on_navigation(is_workspace_url)
        .on_new_window(|_, _| NewWindowResponse::Deny)
        .disable_drag_drop_handler()
        .focused(false);
        window.add_child(builder, pos, dim).map_err(err)?;
    }
    Ok(String::new())
}

#[cfg(test)]
mod workspace_tests {
    use super::*;
    #[test]
    fn only_web_pages_without_credentials() {
        for value in [
            "file:///etc/passwd",
            "javascript:alert(1)",
            "tauri://localhost",
            "https://me:key@example.com",
        ] {
            assert!(!is_workspace_url(&Url::parse(value).unwrap()));
        }
        assert!(is_workspace_url(
            &Url::parse("http://127.0.0.1:6080/vnc.html").unwrap()
        ));
        assert_ne!(GUEST, HERMES);
    }
}

#[derive(Deserialize)]
struct DesktopKeys {
    hermes: String,
    voice: String,
}

fn install_keychain() -> Result<(), String> {
    use std::io::Read;
    let keys: DesktopKeys = serde_json::from_reader(std::io::stdin().lock().take(8192))
        .map_err(|_| "Invalid credential handoff.".to_string())?;
    if !valid_key(&keys.hermes) || (!keys.voice.is_empty() && !valid_key(&keys.voice)) {
        return Err("The supplied credentials are missing or invalid.".into());
    }
    let store = CredentialStore::default();
    store.write(Credential::Hermes, Some(&keys.hermes))?;
    if !keys.voice.is_empty() {
        store.write(Credential::Voice, Some(&keys.voice))?;
    }
    Ok(())
}

#[tauri::command]
async fn sign_in(provider: String) -> Result<(), String> {
    let script = match provider.as_str() {
        "chatgpt" => "chatgpt.command",
        "claude" => "claude.command",
        "github" => "github.command",
        _ => return Err("Unknown subscription provider.".into()),
    };
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let path = exe
        .parent()
        .and_then(std::path::Path::parent)
        .ok_or("Missing Marina bundle.")?
        .join("Resources")
        .join(script);
    if !path.is_file() {
        return Err("Install the latest Marina app to sign in.".into());
    }
    let result = Command::new("/usr/bin/open")
        .args(["-a", "Terminal"])
        .arg(path)
        .status()
        .map_err(|e| e.to_string())?;
    if result.success() {
        Ok(())
    } else {
        Err("Unable to open Terminal.".into())
    }
}

fn main() {
    let command = std::env::args().nth(1);
    let setup = match command.as_deref() {
        Some("--install-keychain") => Some(install_keychain()),
        Some("--verify-keychain") => Some(
            CredentialStore::default()
                .read(Credential::Hermes)
                .and_then(|key| {
                    key.map(|_| ())
                        .ok_or_else(|| "The Hermes credential was not saved.".into())
                }),
        ),
        _ => None,
    };
    if let Some(result) = setup {
        if let Err(error) = result {
            eprintln!("{error}");
            std::process::exit(1);
        }
        return;
    }
    let client = Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .connect_timeout(Duration::from_secs(4))
        .timeout(Duration::from_secs(1800))
        .build()
        .expect("build HTTP client");
    let chat_commands: fn(tauri::ipc::Invoke<tauri::Wry>) -> bool = tauri::generate_handler![
        github::github_work,
        sign_in,
        credentials,
        set_credential,
        works_on,
        set_works_on,
        read_hermes,
        job_action,
        stream_chat,
        stream_her,
        extract_document,
        speak,
        transcribe_voice,
        workspace,
        screen_glance,
        screen::screen_access,
        screen::screen_shot,
        screen::screen_act,
        mascot::pointer,
        mascot::screen_layout,
        mascot::mascot_open,
        mascot::mascot_move,
        mascot::mascot_scale,
        mascot::mascot_frame,
        mascot::mascot_ignore,
        mascot::mascot_panel,
        mascot::dock_target,
        mascot::mascot_call,
        mascot::mascot_report,
        mascot::mascot_dock,
        mascot::mascot_log
    ];
    tauri::Builder::default()
        .manage(client)
        .manage(CredentialStore::default())
        .manage(mascot::Dock::default())
        .manage(screen::Eyes::default())
        .invoke_handler(move |invoke| {
            let label = invoke.message.webview_ref().label().to_owned();
            // Her desktop window may only move itself, read where things
            // are and talk to the chat window; nothing with keys or chats.
            if label == mascot::LABEL && mascot::MASCOT_COMMANDS.contains(&invoke.message.command()) {
                return chat_commands(invoke);
            }
            if label != "main" {
                invoke
                    .resolver
                    .reject("Marina commands are available only in the chat window.");
                return true;
            }
            chat_commands(invoke)
        })
        .run(tauri::generate_context!())
        .expect("run Marina");
}
