const { app, BrowserWindow, Menu, Notification, Tray, desktopCapturer, ipcMain, globalShortcut, nativeImage, screen, shell, systemPreferences, dialog } = require('electron');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

const BUNDLED_MODELS_DIR = path.join(__dirname, 'models');

function userModelsDir() {
  return path.join(app.getPath('userData'), 'models');
}

function findModel() {
  for (const dir of [userModelsDir(), BUNDLED_MODELS_DIR]) {
    let files = [];
    try {
      files = fs.readdirSync(dir).filter((f) => f.toLowerCase().endsWith('.vrm'));
    } catch {
      continue;
    }
    if (!files.length) continue;
    files.sort();
    const chosen = files.includes('model.vrm') ? 'model.vrm' : files[0];
    return { dir, name: chosen, file: path.join(dir, chosen) };
  }
  return null;
}

function readAsTransferable(file) {
  const buf = fs.readFileSync(file);
  return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
}

// Packaged, everything the backend needs ships inside the bundle and the
// files it writes go to Application Support. In a checkout both are the repo.
function backend() {
  if (app.isPackaged) {
    const root = path.join(process.resourcesPath, 'backend');
    return {
      root,
      data: app.getPath('userData'),
      python: path.join(root, 'python', 'bin', 'python3.12'),
      script: path.join(root, 'server', 'marina_server.py'),
    };
  }
  const root = path.join(__dirname, '..');
  return {
    root,
    data: root,
    python: path.join(root, '.venv', 'bin', 'python'),
    script: path.join(root, 'server', 'marina_server.py'),
  };
}

function configFile() {
  return path.join(backend().data, 'character_config.yaml');
}

const BRIDGE_URL = 'http://127.0.0.1:8765';

// A thumbs up or down on her last reply, kept with the exchange by the
// bridge (ratings.jsonl) for picking examples and training later.
async function rateReply(good) {
  try {
    await fetch(`${BRIDGE_URL}/rate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ good }),
      signal: AbortSignal.timeout(3000),
    });
  } catch { /* the bridge is down; nothing to rate */ }
}

async function bridgeAlive() {
  try {
    const res = await fetch(`${BRIDGE_URL}/health`, { signal: AbortSignal.timeout(1500) });
    return res.ok;
  } catch {
    return false;
  }
}

async function startBridge() {
  if (await bridgeAlive()) {
    console.log('Bridge already running; not starting another.');
    return;
  }

  const { root, data, python, script } = backend();

  if (!fs.existsSync(python) || !fs.existsSync(script)) {
    dialog.showErrorBox(
      'Marina cannot find her backend',
      `Expected:\n  ${python}\n  ${script}\n\n` +
      (app.isPackaged
        ? 'This copy of Marina.app looks incomplete. Download it again.'
        : 'Run ./setup-mac.sh in the project folder.'),
    );
    return;
  }

  try {
    fs.mkdirSync(data, { recursive: true });
  } catch {}

  const logPath = path.join(app.getPath('userData'), 'bridge.log');
  let out = 'ignore';
  try {
    fs.mkdirSync(path.dirname(logPath), { recursive: true });
    out = fs.openSync(logPath, 'a');
    fs.writeSync(out, `\n--- started ${new Date().toISOString()} ---\n`);
  } catch {
    out = 'ignore';
  }

  bridge = spawn(python, [script], {
    cwd: root,
    stdio: ['ignore', out, out],
    env: {
      ...process.env,
      PYTHONUNBUFFERED: '1',
      MARINA_ROOT: root,
      MARINA_DATA: data,
    },
  });
  bridge.on('exit', (code) => {
    console.log(`Bridge exited (${code})`);
    bridge = null;
    if (!quitting) scheduleRestart(code);
  });
}

let quitting = false;
const RESTART_DELAYS = [1000, 2000, 5000, 10000, 30000];
let restartCount = 0;
let restartTimer = null;
let lastHealthy = Date.now();

function scheduleRestart(code) {
  if (restartTimer) return;

  if (Date.now() - lastHealthy > 60000) restartCount = 0;

  if (restartCount >= RESTART_DELAYS.length) {
    notifyRenderer('bridge-down',
      'Marina\u2019s backend keeps failing to start. See the bridge log.');
    return;
  }

  const wait = RESTART_DELAYS[restartCount++];
  notifyRenderer('bridge-down', `Backend stopped (${code}). Restarting\u2026`);
  restartTimer = setTimeout(async () => {
    restartTimer = null;
    await startBridge();
  }, wait);
}

function notifyRenderer(channel, message) {
  if (win && !win.isDestroyed()) win.webContents.send(channel, message);
}

function watchBridge() {
  setInterval(async () => {
    if (quitting) return;
    if (await bridgeAlive()) {
      if (restartCount) notifyRenderer('bridge-up', '');
      restartCount = 0;
      lastHealthy = Date.now();
      return;
    }

    if (bridge && Date.now() - lastHealthy > 45000) {
      console.log('Bridge is up but not responding; restarting it.');
      lastHealthy = Date.now();
      try { bridge.kill('SIGKILL'); } catch {}
    }
  }, 5000);
}

function stopBridge() {
  if (!bridge) return;
  bridge.kill('SIGTERM');
  bridge = null;
}

const STATE_FILE = () => path.join(app.getPath('userData'), 'window-state.json');

let win = null;
let tray = null;
let bridge = null;

function readState() {
  try {
    return JSON.parse(fs.readFileSync(STATE_FILE(), 'utf8'));
  } catch {
    return null;
  }
}

function writeState() {
  if (!win || win.isDestroyed()) return;
  const [x, y] = win.getPosition();
  const [width, height] = win.getSize();
  try {
    fs.writeFileSync(STATE_FILE(), JSON.stringify({ x, y, width, height }));
  } catch {}
}

let ignoring = true;
ipcMain.on('click-through', (_e, ignore) => {
  if (!win || win.isDestroyed() || stage || ignore === ignoring) return;
  ignoring = ignore;
  win.setIgnoreMouseEvents(ignore, { forward: true });
});

// Stage view: full screen on a solid backdrop, for turning the laptop round
// to show her to people. The renderer paints the backdrop.
let stage = false;

// ---- Type to her screen: write here, she answers on another screen ---------
// (lab3's monitor kiosk). Talks to that machine's bridge, not this one's, so
// it's her there, with that bridge's memory. The requests go from here rather
// than the page so nothing depends on CORS or the page's CSP.
const SCREEN_CHAT_FILE = () => path.join(app.getPath('userData'), 'screen-chat.json');
const SCREEN_URL_DEFAULT = 'http://lab3/marina';

function screenUrl() {
  let url = process.env.MARINA_SCREEN_URL || '';
  if (!url) {
    try { url = JSON.parse(fs.readFileSync(SCREEN_CHAT_FILE(), 'utf8')).url || ''; } catch {}
  }
  return (url || SCREEN_URL_DEFAULT).trim().replace(/\/+$/, '');
}

let screenChat = null;

function openScreenChat() {
  if (screenChat && !screenChat.isDestroyed()) { screenChat.show(); screenChat.focus(); return; }
  screenChat = new BrowserWindow({
    width: 380,
    height: 560,
    minWidth: 300,
    minHeight: 360,
    title: 'Type to her screen',
    backgroundColor: '#14161c',
    webPreferences: {
      preload: path.join(__dirname, 'renderer', 'screen-chat', 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  screenChat.loadFile(path.join(__dirname, 'renderer', 'screen-chat', 'index.html'));
  screenChat.on('closed', () => { screenChat = null; });
}

ipcMain.handle('screen-chat:url', () => screenUrl());
ipcMain.handle('screen-chat:set-url', (_e, url) => {
  try { fs.writeFileSync(SCREEN_CHAT_FILE(), JSON.stringify({ url: String(url || '').trim() })); } catch {}
  return screenUrl();
});
ipcMain.handle('screen-chat:health', async () => {
  try {
    const r = await fetch(`${screenUrl()}/health`, { signal: AbortSignal.timeout(4000) });
    return r.ok ? { ok: true, ...(await r.json()) } : { ok: false, error: `the bridge answered ${r.status}` };
  } catch (e) {
    return { ok: false, error: String(e.cause?.code || e.message || e) };
  }
});
ipcMain.handle('screen-chat:say', async (e, { id, text }) => {
  const page = e.sender;
  const send = (ev) => { if (!page.isDestroyed()) page.send('screen-chat:event', { id, ...ev }); };
  try {
    const r = await fetch(`${screenUrl()}/stage/say`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
    if (!r.ok) throw new Error(`the bridge answered ${r.status}: ${(await r.text()).slice(0, 160)}`);
    const decoder = new TextDecoder();
    let buf = '';
    for await (const piece of r.body) {
      buf += decoder.decode(piece, { stream: true });
      let nl;
      while ((nl = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (line) { try { send(JSON.parse(line)); } catch {} }
      }
    }
    send({ type: 'closed' });
  } catch (err) {
    send({ type: 'failed', message: String(err.cause?.code || err.message || err) });
  }
  return true;
});
// When the screen runs (lab3: 17:00-22:00 by default, appliance/screen/screen-ctl.py).
// It lives on the screen machine's proxy, next to the bridge.
let screenPower = null;
function screenPowerUrl() {
  try { return `${new URL(screenUrl()).origin}/screen-power`; } catch { return null; }
}
async function fetchScreenPower(action, body) {
  const url = screenPowerUrl();
  if (!url) return (screenPower = null);
  try {
    const r = await fetch(action ? `${url}/${action}` : url, {
      method: action ? 'POST' : 'GET',
      headers: { 'Content-Type': 'application/json' },
      body: action ? JSON.stringify(body || {}) : undefined,
      signal: AbortSignal.timeout(4000),
    });
    screenPower = r.ok ? await r.json() : null;
  } catch {
    screenPower = null;
  }
  return screenPower;
}
function screenPowerLabel(p) {
  if (!p) return 'Her screen: can’t reach it';
  if (p.on) return `Her screen: on until ${p.until_text}`;
  return `Her screen: off (${p.reason})`;
}
ipcMain.handle('screen-chat:power', () => fetchScreenPower());
ipcMain.handle('screen-chat:extend', async (_e, minutes) => {
  const p = await fetchScreenPower('extend', { minutes });
  refreshTray();
  return p;
});
ipcMain.handle('screen-chat:off', async () => {
  const p = await fetchScreenPower('off');
  refreshTray();
  return p;
});

// Stopping goes through the bridge, so the screen stops too.
ipcMain.handle('screen-chat:stop', async (_e, chunks) => {
  try {
    await fetch(`${screenUrl()}/interrupt`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chunks: chunks || 0 }),
      signal: AbortSignal.timeout(4000),
    });
  } catch {}
  return true;
});

// Record mode: she reads a script in a portrait frame and the recorder
// window records it (renderer/record.js). While it's on, her desktop window
// is hidden and she keeps quiet there (no unprompted chatter, no listening
// for her name), so nothing talks over a take; switching out puts all of
// that back as it was.
let recorder = null;
let beforeRecord = null;   // { openers, wake, visible } to restore
const recordMode = () => !!recorder && !recorder.isDestroyed();

function setRecordMode(on) {
  if (on) {
    if (recordMode()) { recorder.show(); recorder.focus(); return; }
    if (streamMode()) streamer.close();
    if (stage) setStage(false);
    beforeRecord = { openers: openersOn, wake: wakeOn, visible: !!win?.isVisible() };
    win?.webContents.send('set-openers', false);
    win?.webContents.send('set-wake', false);
    win?.hide();
    openRecorder();
  } else if (recordMode()) {
    recorder.close();   // 'closed' restores the rest
  }
  refreshTray?.();
}

function leftRecordMode() {
  const was = beforeRecord;
  beforeRecord = null;
  if (!was || !win || win.isDestroyed()) return;
  openersOn = was.openers;
  wakeOn = was.wake;
  win.webContents.send('set-openers', was.openers);
  win.webContents.send('set-wake', was.wake);
  if (was.visible) win.show();
  refreshTray?.();
}

ipcMain.on('record-mode', (_e, on) => setRecordMode(on === undefined ? !recordMode() : !!on));

function openRecorder() {
  if (recorder && !recorder.isDestroyed()) { recorder.show(); recorder.focus(); return; }
  const { workArea } = screen.getPrimaryDisplay();
  const height = Math.min(860, workArea.height - 40);
  recorder = new BrowserWindow({
    width: Math.round((height - 48) * 9 / 16) + 48 + 420,
    height,
    minWidth: 760,
    minHeight: 560,
    title: 'Record mode',
    backgroundColor: '#14161c',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      // Keep drawing and recording while another window is in front.
      backgroundThrottling: false,
    },
  });
  // "Window or screen…": macOS's own picker where there is one, else the
  // main screen.
  recorder.webContents.session.setDisplayMediaRequestHandler((_req, callback) => {
    desktopCapturer.getSources({ types: ['screen'] })
      .then((sources) => callback(sources[0] ? { video: sources[0] } : {}))
      .catch(() => callback({}));
  }, { useSystemPicker: true });
  recorder.loadFile(path.join(__dirname, 'renderer', 'index.html'), { query: { record: '' } });
  recorder.on('page-title-updated', (e) => e.preventDefault());   // stays "Record mode"
  recorder.on('closed', () => { recorder = null; leftRecordMode(); });
}

// Stream mode: her window for OBS (renderer/stream.js). Your voice, already
// changed into hers, moves her lips; ⌃⌥1 … ⌃⌥0 play her actions from any app.
// Like record mode, her desktop window hides and keeps quiet meanwhile.
let streamer = null;
let beforeStream = null;   // { openers, wake, visible } to restore
const streamMode = () => !!streamer && !streamer.isDestroyed();

// Keep in step with ACTIONS in renderer/stream.js.
const STREAM_ACTIONS = [
  ['1', 'waves'], ['2', 'laughs'], ['3', 'nods'], ['4', 'points at it'], ['5', 'claps'],
  ['6', 'thinks'], ['7', 'facepalms'], ['8', 'gasps in surprise'], ['9', 'gives a peace sign'], ['0', 'shrugs'],
];

function setStreamMode(on) {
  if (on) {
    if (streamMode()) { streamer.show(); streamer.focus(); return; }
    if (recordMode()) recorder.close();
    if (stage) setStage(false);
    beforeStream = { openers: openersOn, wake: wakeOn, visible: !!win?.isVisible() };
    win?.webContents.send('set-openers', false);
    win?.webContents.send('set-wake', false);
    win?.hide();
    openStreamer();
    for (const [key, action] of STREAM_ACTIONS) {
      try {
        globalShortcut.register(`Control+Alt+${key}`, () => {
          if (streamMode()) streamer.webContents.send('stream-action', action);
        });
      } catch {}
    }
  } else if (streamMode()) {
    streamer.close();   // 'closed' restores the rest
  }
  refreshTray?.();
}

function leftStreamMode() {
  for (const [key] of STREAM_ACTIONS) {
    try { globalShortcut.unregister(`Control+Alt+${key}`); } catch {}
  }
  const was = beforeStream;
  beforeStream = null;
  if (!was || !win || win.isDestroyed()) return;
  openersOn = was.openers;
  wakeOn = was.wake;
  win.webContents.send('set-openers', was.openers);
  win.webContents.send('set-wake', was.wake);
  if (was.visible) win.show();
  refreshTray?.();
}

ipcMain.on('stream-mode', (_e, on) => setStreamMode(on === undefined ? !streamMode() : !!on));

function openStreamer() {
  if (streamMode()) { streamer.show(); streamer.focus(); return; }
  const { workArea } = screen.getPrimaryDisplay();
  const height = Math.min(900, workArea.height - 40);
  streamer = new BrowserWindow({
    width: Math.round(height * 0.75),
    height,
    minWidth: 320,
    minHeight: 400,
    title: 'Marina (stream)',
    backgroundColor: '#00b140',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      // OBS captures it while your editor is in front.
      backgroundThrottling: false,
    },
  });
  streamer.loadFile(path.join(__dirname, 'renderer', 'index.html'), { query: { stream: '' } });
  streamer.on('page-title-updated', (e) => e.preventDefault());   // OBS finds it by this title
  streamer.on('closed', () => { streamer = null; leftStreamMode(); });
}

ipcMain.handle('record:save', async (e, buffer, ext) => {
  const dir = path.join(app.getPath('videos'), 'Marina');
  try { fs.mkdirSync(dir, { recursive: true }); } catch {}
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  const name = `marina-${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}.${ext === 'webm' ? 'webm' : 'mp4'}`;
  const owner = BrowserWindow.fromWebContents(e.sender);
  const { canceled, filePath } = await dialog.showSaveDialog(owner, {
    title: 'Save clip',
    defaultPath: path.join(dir, name),
    filters: [{ name: 'Video', extensions: [ext === 'webm' ? 'webm' : 'mp4'] }],
  });
  if (canceled || !filePath) return null;
  fs.writeFileSync(filePath, Buffer.from(buffer));
  shell.showItemInFolder(filePath);
  return filePath;
});

function setStage(on) {
  if (!win) return;
  stage = !!on;
  win.setSimpleFullScreen(stage);
  win.setIgnoreMouseEvents(!stage, { forward: true });
  ignoring = !stage;
  win.webContents.send('set-stage', stage);
  if (stage) { win.show(); win.focus(); }
}

function createWindow() {
  const saved = readState();
  const { workArea } = screen.getPrimaryDisplay();
  const width = saved?.width ?? 420;
  const height = saved?.height ?? 680;

  win = new BrowserWindow({
    width,
    height,
    x: saved?.x ?? workArea.x + workArea.width - width - 24,
    y: saved?.y ?? workArea.y + workArea.height - height - 24,

    transparent: true,
    frame: false,
    hasShadow: false,
    backgroundColor: '#00000000',
    alwaysOnTop: true,
    resizable: true,
    skipTaskbar: true,
    fullscreenable: false,
    titleBarStyle: 'customButtonsOnHover',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
    },
  });

  win.setIgnoreMouseEvents(true, { forward: true });

  win.setAlwaysOnTop(true, 'floating');
  win.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });

  win.webContents.setBackgroundThrottling(false);
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));

  ignoring = true;

  win.on('moved', () => { if (!stage) writeState(); });
  win.on('resized', () => { if (!stage) writeState(); });
  win.on('closed', () => { win = null; });

  win.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: 'deny' };
  });
}

let openersOn = true;
let wakeOn = false;
let onCall = false;

// The personalities the bridge offers, for the menu bar. Fetched when the
// menu is about to show, since the bridge owns the current choice.
let presetState = { preset: null, presets: [] };

// Whether she may use this Mac, and what macOS lets her do.
let macState = { available: false, enabled: false, screen: false, control: false };

async function fetchMac() {
  try {
    const res = await fetch(`${BRIDGE_URL}/mac`, { signal: AbortSignal.timeout(1500) });
    if (res.ok) macState = await res.json();
  } catch {}
}

async function setMac(enabled) {
  try {
    const res = await fetch(`${BRIDGE_URL}/mac`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }), signal: AbortSignal.timeout(5000),
    });
    if (res.ok) macState = await res.json();
  } catch {}
}

async function fetchPresets() {
  try {
    const res = await fetch(`${BRIDGE_URL}/preset`, { signal: AbortSignal.timeout(1500) });
    if (res.ok) presetState = await res.json();
  } catch {}
}

// Checks GitHub for a newer release once a day. The app isn't signed, so
// macOS won't let it replace itself: this only says so and links the dmg.
const RELEASES = 'https://api.github.com/repos/skep13/marina/releases/latest';
let update = null;
let refreshTray = () => {};

function newerVersion(latest, current) {
  const parts = (v) => String(v).replace(/^v/, '').split(/[.-]/).slice(0, 3).map((n) => parseInt(n, 10) || 0);
  const a = parts(latest);
  const b = parts(current);
  for (let i = 0; i < 3; i++) if (a[i] !== b[i]) return a[i] > b[i];
  return false;
}

async function checkForUpdate() {
  if (!app.isPackaged) return;
  try {
    const res = await fetch(RELEASES, {
      headers: { Accept: 'application/vnd.github+json' }, signal: AbortSignal.timeout(10000),
    });
    if (!res.ok) return;
    const release = await res.json();
    if (release.draft || release.prerelease || !newerVersion(release.tag_name, app.getVersion())) return;
    const dmg = (release.assets || []).find((a) => a.name.endsWith('.dmg'));
    const first = !update;
    update = { version: String(release.tag_name).replace(/^v/, ''), url: release.html_url, dmg: dmg?.browser_download_url };
    refreshTray();
    if (first && Notification.isSupported()) {
      const note = new Notification({
        title: `Marina ${update.version} is out`,
        body: 'Click to download it. Your settings and memories stay as they are.',
      });
      note.on('click', () => shell.openExternal(update.dmg || update.url));
      note.show();
    }
  } catch {}
}

function buildTray() {
  const icon = nativeImage.createFromPath(path.join(__dirname, 'assets', 'trayTemplate.png'));
  icon.setTemplateImage(true);
  tray = new Tray(icon);
  tray.setToolTip('Marina');

  const refresh = () => {
    tray.setContextMenu(Menu.buildFromTemplate([
      ...(update ? [
        { label: `Download Marina ${update.version}…`, click: () => shell.openExternal(update.dmg || update.url) },
        { label: 'What\u2019s new', click: () => shell.openExternal(update.url) },
        { type: 'separator' },
      ] : []),
      {
        label: win && win.isVisible() ? 'Hide Marina' : 'Show Marina',
        click: () => {
          if (!win || win.isDestroyed()) return createWindow();
          win.isVisible() ? win.hide() : win.show();
        },
      },
      {
        label: onCall ? 'Hang up' : 'Call Marina',
        accelerator: 'Command+Shift+C',
        click: () => { win?.show(); win?.webContents.send('toggle-call'); },
      },
      { type: 'separator' },
      {
        label: 'Let her speak first',
        type: 'checkbox',
        checked: openersOn,
        click: (item) => {
          openersOn = item.checked;
          win?.webContents.send('set-openers', openersOn);
        },
      },
      ...(macState.available ? [{
        label: macState.enabled && !(macState.screen && macState.control)
          ? 'Let her use this Mac (needs permissions)'
          : 'Let her use this Mac',
        type: 'checkbox',
        checked: macState.enabled,
        click: (item) => { setMac(item.checked).then(refresh); },
      }] : []),
      {
        label: 'Listen for \u201cMarina\u201d',
        type: 'checkbox',
        checked: wakeOn,
        click: (item) => {
          wakeOn = item.checked;
          win?.webContents.send('set-wake', wakeOn);
        },
      },
      { type: 'separator' },
      ...presetState.presets.map((p) => ({
        label: `${p.label} mode`,
        type: 'radio',
        checked: p.name === presetState.preset,
        click: () => {
          presetState.preset = p.name;
          win?.webContents.send('set-preset', p.name);
        },
      })),
      ...(presetState.presets.length ? [{ type: 'separator' }] : []),
      {
        label: 'Stage view (full screen)',
        type: 'checkbox',
        checked: stage,
        accelerator: 'Command+Shift+F',
        click: (item) => setStage(item.checked),
      },
      {
        label: 'Record mode',
        type: 'checkbox',
        checked: recordMode(),
        accelerator: 'Command+Shift+R',
        click: (item) => setRecordMode(item.checked),
      },
      {
        label: 'Stream mode',
        type: 'checkbox',
        checked: streamMode(),
        accelerator: 'Command+Shift+L',
        click: (item) => setStreamMode(item.checked),
      },
      {
        label: screenPowerLabel(screenPower),
        submenu: [
          { label: 'Type to her screen…', click: () => openScreenChat() },
          { type: 'separator' },
          { label: 'Keep on 1 more hour', click: () => fetchScreenPower('extend', { minutes: 60 }).then(refreshTray) },
          { label: 'Keep on 3 more hours', click: () => fetchScreenPower('extend', { minutes: 180 }).then(refreshTray) },
          { label: 'Turn off now', enabled: !!screenPower?.on, click: () => fetchScreenPower('off').then(refreshTray) },
        ],
      },
      { type: 'separator' },
      { label: 'Change model…', click: () => { win?.show(); win?.webContents.send('pick-model'); } },
      { label: 'Reset position', click: () => { if (win) { win.setBounds({ x: 60, y: 60, width: 420, height: 680 }); win.show(); } } },
      { label: 'Reload', click: () => win?.reload() },
      { label: 'What she remembers…', click: () => shell.openExternal(`${BRIDGE_URL}/memory/view`) },
      {
        label: 'Rate her last reply',
        submenu: [
          { label: 'Sounded like her', click: () => rateReply(true) },
          { label: 'Didn\u2019t sound like her', click: () => rateReply(false) },
        ],
      },
      { label: 'Edit config…', click: () => shell.openPath(configFile()) },
      { label: 'Open bridge log', click: () => shell.openPath(path.join(app.getPath('userData'), 'bridge.log')) },
      { type: 'separator' },
      { label: 'Quit Marina', accelerator: 'Command+Shift+Q', click: () => app.quit() },
    ]));
  };

  refresh();
  tray.on('mouse-move', () => {
    refresh();
    Promise.all([fetchPresets(), fetchMac(), fetchScreenPower()]).then(refresh);
  });
  fetchPresets().then(refresh);
  // The bridge takes a while to start, so keep asking until it answers.
  const poll = setInterval(async () => {
    await fetchMac();
    if (macState.available) { clearInterval(poll); fetchPresets().then(refresh); }
  }, 2000);
  setTimeout(() => clearInterval(poll), 120000);
  refreshTray = refresh;
  return refresh;
}

app.whenReady().then(() => {
  startBridge();
  watchBridge();
  createWindow();
  buildTray();
  setTimeout(checkForUpdate, 30000);
  setInterval(checkForUpdate, 24 * 60 * 60 * 1000);

  globalShortcut.register('CommandOrControl+Shift+Q', () => app.quit());
  globalShortcut.register('CommandOrControl+Shift+H', () => {
    if (!win) return createWindow();
    win.isVisible() ? win.hide() : win.show();
  });

  globalShortcut.register('CommandOrControl+Shift+.', () => {
    win?.webContents.send('interrupt');
  });
  globalShortcut.register('CommandOrControl+Shift+F', () => setStage(!stage));
  globalShortcut.register('CommandOrControl+Shift+R', () => setRecordMode(!recordMode()));
  globalShortcut.register('CommandOrControl+Shift+L', () => setStreamMode(!streamMode()));
  globalShortcut.register('CommandOrControl+Shift+C', () => {
    win?.show();
    win?.webContents.send('toggle-call');
  });
  globalShortcut.register('CommandOrControl+Shift+Space', () => {
    win?.webContents.send('toggle-listen');
  });

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('before-quit', () => { quitting = true; });
app.on('will-quit', () => {
  globalShortcut.unregisterAll();
  if (restartTimer) clearTimeout(restartTimer);
  stopBridge();
});
app.on('window-all-closed', () => app.quit());

ipcMain.handle('load-vrm', async () => {
  const found = findModel();
  if (!found) {
    return { error: `No .vrm found in ${userModelsDir()} or ${BUNDLED_MODELS_DIR}` };
  }
  return { name: found.name, buffer: readAsTransferable(found.file) };
});

// Her mocap clips, packed by tools/mocap-build.mjs. Missing is fine: the
// renderer falls back to its procedural clips.
ipcMain.handle('load-mocap', async () => {
  const file = path.join(BUNDLED_MODELS_DIR, 'mocap.bin');
  return fs.existsSync(file) ? readAsTransferable(file) : null;
});

ipcMain.handle('pick-vrm', async () => {
  const res = await dialog.showOpenDialog(win, {
    title: 'Choose a VRM model',
    filters: [{ name: 'VRM', extensions: ['vrm'] }],
    properties: ['openFile'],
  });
  if (res.canceled || res.filePaths.length === 0) return { canceled: true };

  const src = res.filePaths[0];
  const dir = userModelsDir();
  try {
    fs.mkdirSync(dir, { recursive: true });

    for (const f of fs.readdirSync(dir)) {
      if (f.toLowerCase().endsWith('.vrm')) fs.rmSync(path.join(dir, f), { force: true });
    }
    const dest = path.join(dir, 'model.vrm');
    fs.copyFileSync(src, dest);
    return { name: path.basename(src), buffer: readAsTransferable(dest) };
  } catch (e) {
    dialog.showErrorBox('Could not save that model', `${dir}\n\n${e.message}`);
    return { canceled: true };
  }
});

// Asks macOS the first time; after that it answers from the saved choice.
ipcMain.handle('camera-access', async () => {
  if (process.platform !== 'darwin') return true;
  if (systemPreferences.getMediaAccessStatus('camera') === 'granted') return true;
  return systemPreferences.askForMediaAccess('camera');
});

ipcMain.handle('capture-screen', async () => {
  if (process.platform === 'darwin') {
    const status = systemPreferences.getMediaAccessStatus('screen');
    if (status !== 'granted') {
      return {
        error: 'macOS has not granted screen recording permission.\n\n'
             + 'System Settings > Privacy & Security > Screen & System Audio '
             + 'Recording > enable Marina, then restart her.',
      };
    }
  }

  const wasVisible = win && !win.isDestroyed() && win.isVisible();
  if (wasVisible) win.hide();

  try {
    await new Promise((r) => setTimeout(r, 220));

    const { width, height } = screen.getPrimaryDisplay().size;
    const scale = Math.min(1, 1400 / width);
    const sources = await desktopCapturer.getSources({
      types: ['screen'],
      thumbnailSize: {
        width: Math.round(width * scale),
        height: Math.round(height * scale),
      },
    });

    if (!sources.length) return { error: 'No screen source available.' };
    const shot = sources[0].thumbnail;
    if (shot.isEmpty()) return { error: 'Screen capture came back empty.' };

    return { image: shot.toJPEG(72).toString('base64'), mime: 'image/jpeg' };
  } catch (e) {
    return { error: `Screen capture failed: ${e.message}` };
  } finally {
    if (wasVisible) win.show();
  }
});

ipcMain.on('openers-changed', (_e, on) => { openersOn = !!on; });
ipcMain.on('wake-changed', (_e, on) => { wakeOn = !!on; });
ipcMain.on('call-changed', (_e, on) => { onCall = !!on; });
ipcMain.on('quit', () => app.quit());
ipcMain.on('minimize', () => win?.hide());
