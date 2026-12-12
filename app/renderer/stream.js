// Stream mode: her window for OBS. Your voice, already turned into hers by
// the voice changer (Applio, out through BlackHole), moves her lips; she
// breathes, idles and glances around on her own; you play her actions
// from global hotkeys (⌃⌥1 … ⌃⌥0, see main.js). The settings panel shows
// only while the mouse is over the window, so it never ends up on stream.

const STORE = 'marina.stream';

// Keep in step with STREAM_ACTIONS in main.js (the hotkeys).
export const ACTIONS = [
  ['1', 'waves', 'Wave'],
  ['2', 'laughs', 'Laugh'],
  ['3', 'nods', 'Nod'],
  ['4', 'points at it', 'Point'],
  ['5', 'claps', 'Clap'],
  ['6', 'thinks', 'Think'],
  ['7', 'facepalms', 'Facepalm'],
  ['8', 'gasps in surprise', 'Gasp'],
  ['9', 'gives a peace sign', 'Peace'],
  ['0', 'shrugs', 'Shrug'],
];

const BACKDROPS = {
  green: '#00b140',
  blue: '#0047bb',
  magenta: '#ff00ff',
  dark: '#14161c',
};

const html = `
  <div id="st-panel" class="st-hidden">
    <div class="st-head"><strong>Stream mode</strong><button id="st-exit" title="Back to her desktop window (⌘⇧L)">Exit</button></div>
    <label class="st-row"><span>Her voice from</span><select id="st-input"></select></label>
    <div class="st-meter"><div id="st-level"></div></div>
    <label class="st-row"><span>Lip sensitivity</span><input id="st-gate" type="range" min="-64" max="-28" step="1"></label>
    <label class="st-check"><input id="st-track" type="checkbox"> Webcam tracking (face, arms, hands)</label>
    <label class="st-row" id="st-cam-row"><span>Camera</span><select id="st-cam"></select></label>
    <div id="st-seen" class="st-sub"></div>
    <label class="st-row"><span>Zoom (pull back to show her hands)</span><input id="st-zoom" type="range" min="50" max="160" step="5"></label>
    <label class="st-row"><span>Background</span>
      <select id="st-bg">
        <option value="green">Green (chroma key)</option>
        <option value="blue">Blue (chroma key)</option>
        <option value="magenta">Magenta (chroma key)</option>
        <option value="dark">Dark</option>
      </select>
    </label>
    <label class="st-row"><span>Points to her</span>
      <select id="st-side"><option value="R">Right</option><option value="L">Left</option></select>
    </label>
    <div class="st-sub">Actions (⌃⌥ + number, from any app)</div>
    <div id="st-actions"></div>
    <div id="st-status" class="st-sub" role="status" aria-live="polite"></div>
    <div class="st-sub st-hint">This panel hides when the mouse leaves the window, so it's never on stream.</div>
  </div>`;

export function start(h) {
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = 'stream.css';
  document.head.appendChild(link);
  const root = document.createElement('div');
  root.id = 'st';
  root.innerHTML = html;
  document.body.appendChild(root);
  const $ = (id) => document.getElementById(id);

  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(STORE) || '{}'); } catch {}
  const settings = { input: '', inputLabel: '', gate: -48, bg: 'green', side: 'R', track: true, cam: '', camLabel: '', across: 75, ...saved };
  const save = () => { try { localStorage.setItem(STORE, JSON.stringify(settings)); } catch {} };
  const status = (text, kind = '') => { const s = $('st-status'); s.textContent = text; s.className = `st-sub ${kind}`; };

  // ── The panel: shown while the mouse is over the window ─────────────────
  const panel = $('st-panel');
  let hideTimer = null;
  document.addEventListener('mousemove', () => {
    panel.classList.remove('st-hidden');
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      if (!panel.matches(':hover') && document.activeElement?.tagName !== 'SELECT') panel.classList.add('st-hidden');
    }, 2500);
  });
  document.documentElement.addEventListener('mouseleave', () => {
    clearTimeout(hideTimer);
    panel.classList.add('st-hidden');
  });

  // ── Background ──────────────────────────────────────────────────────────
  const applyBg = () => { document.body.style.background = BACKDROPS[settings.bg] || BACKDROPS.green; };
  $('st-bg').value = settings.bg;
  $('st-bg').addEventListener('change', (e) => { settings.bg = e.target.value; save(); applyBg(); });
  applyBg();

  $('st-zoom').value = String(settings.across);
  h.setFraming(settings.across / 100);
  $('st-zoom').addEventListener('input', (e) => { settings.across = Number(e.target.value); save(); h.setFraming(settings.across / 100); });

  $('st-side').value = settings.side;
  h.setPointSide(settings.side);
  $('st-side').addEventListener('change', (e) => { settings.side = e.target.value; save(); h.setPointSide(settings.side); });

  // ── Lip sync from a voice input ─────────────────────────────────────────
  $('st-gate').value = String(settings.gate);
  h.setFloor(settings.gate);
  $('st-gate').addEventListener('input', (e) => { settings.gate = Number(e.target.value); save(); h.setFloor(settings.gate); });

  let stopListening = null;
  let current = null;

  async function useInput(deviceId) {
    stopListening?.();
    stopListening = null;
    current?.getTracks().forEach((t) => t.stop());
    current = null;
    try {
      // Raw: the voice changer's output is already clean, and the browser's
      // own processing would chop the quiet ends off her words.
      current = await navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: deviceId ? { exact: deviceId } : undefined,
          echoCancellation: false, noiseSuppression: false, autoGainControl: false,
        },
      });
      stopListening = h.listen(current);
      const label = current.getAudioTracks()[0]?.label || 'default input';
      status(`Lips follow: ${label}`, 'ok');
      return label;
    } catch (e) {
      status(`Couldn't open that input: ${e.message}`, 'bad');
      return '';
    }
  }

  async function fillInputs() {
    let devices = await navigator.mediaDevices.enumerateDevices();
    if (devices.some((d) => d.kind === 'audioinput' && !d.label)) {
      try {
        const s = await navigator.mediaDevices.getUserMedia({ audio: true });
        s.getTracks().forEach((t) => t.stop());
        devices = await navigator.mediaDevices.enumerateDevices();
      } catch {}
    }
    const ins = devices.filter((d) => d.kind === 'audioinput' && d.deviceId !== 'default' && d.deviceId !== 'communications');
    const sel = $('st-input');
    sel.innerHTML = '';
    for (const d of ins) {
      const o = document.createElement('option');
      o.value = d.deviceId;
      o.textContent = d.label || 'Input';
      sel.appendChild(o);
    }
    // The one used last, else the voice changer's cable (BlackHole), else the first.
    const pick = ins.find((d) => d.deviceId === settings.input)
      || ins.find((d) => settings.inputLabel && d.label === settings.inputLabel)
      || ins.find((d) => /blackhole/i.test(d.label))
      || ins[0];
    if (!pick) { status('No audio inputs found.', 'bad'); return; }
    sel.value = pick.deviceId;
    if (pick.deviceId !== current?.getAudioTracks()[0]?.getSettings().deviceId) {
      settings.input = pick.deviceId;
      settings.inputLabel = await useInput(pick.deviceId);
      save();
    }
  }

  $('st-input').addEventListener('change', async (e) => {
    settings.input = e.target.value;
    settings.inputLabel = await useInput(settings.input);
    save();
  });
  navigator.mediaDevices.addEventListener('devicechange', () => fillInputs());
  fillInputs();

  // A level meter, so you can set the sensitivity by eye.
  const bar = $('st-level');
  (function meter() {
    bar.style.width = `${Math.round(Math.min(1, h.level()) * 100)}%`;
    requestAnimationFrame(meter);
  })();

  // ── Actions ─────────────────────────────────────────────────────────────
  const list = $('st-actions');
  for (const [key, action, label] of ACTIONS) {
    const b = document.createElement('button');
    b.textContent = `${label} ${key}`;
    b.title = `⌃⌥${key}: *${action}*`;
    b.addEventListener('click', () => h.act(action));
    list.appendChild(b);
  }
  window.marina?.onStreamAction?.((action) => h.act(action));

  // ── Webcam tracking ─────────────────────────────────────────────────────
  // Loaded on first use: MediaPipe and its models are ~30 MB.
  let tracker = null;
  let trackerLoading = null;
  const loadTracker = () => trackerLoading ||= import('./tracking.js')
    .then((m) => m.createTracker({ THREE: h.THREE, onStatus: (t, k) => status(t, k) }))
    .then((t) => { tracker = t; h.setTracker(t); return t; });

  async function fillCams() {
    const devices = await navigator.mediaDevices.enumerateDevices();
    const cams = devices.filter((d) => d.kind === 'videoinput');
    const sel = $('st-cam');
    sel.innerHTML = '';
    for (const d of cams) {
      const o = document.createElement('option');
      o.value = d.deviceId;
      o.textContent = d.label || 'Camera';
      sel.appendChild(o);
    }
    // The one used last, else the Mac's own camera rather than the iPhone's.
    const pick = cams.find((d) => d.deviceId === settings.cam)
      || cams.find((d) => settings.camLabel && d.label === settings.camLabel)
      || cams.find((d) => /facetime|built-in|macbook/i.test(d.label))
      || cams[0];
    if (pick) sel.value = pick.deviceId;
    return pick?.deviceId || '';
  }

  async function setTracking(on) {
    settings.track = on;
    save();
    $('st-cam-row').hidden = !on;
    if (!on) { tracker?.stopCamera(); $('st-seen').textContent = ''; return; }
    try {
      const t = await loadTracker();
      const id = settings.cam || await fillCams();
      settings.camLabel = await t.startCamera(id || undefined);
      await fillCams();
      save();
    } catch (e) {
      status(`Webcam tracking didn't start: ${e.message}`, 'bad');
    }
  }

  $('st-track').checked = !!settings.track;
  $('st-track').addEventListener('change', (e) => setTracking(e.target.checked));
  $('st-cam').addEventListener('change', async (e) => {
    settings.cam = e.target.value;
    if (settings.track) await setTracking(true);
  });
  if (settings.track) setTracking(true); else $('st-cam-row').hidden = true;
  setInterval(() => {
    if (!tracker?.running) return;
    const s = tracker.seen();
    const parts = [s.face && 'face', s.left && 'left arm', s.right && 'right arm'].filter(Boolean);
    $('st-seen').textContent = parts.length ? `Sees your ${parts.join(', ')}` : 'Can’t see you right now';
  }, 500);

  // For app/test scripts: feed a voice or a picture in without real devices.
  if (new URLSearchParams(location.search).has('debug')) {
    window.marinaStream = {
      listen: (stream) => { stopListening?.(); stopListening = h.listen(stream); },
      act: h.act,
      track: async (stream) => { const t = await loadTracker(); await t.startStream(stream); return true; },
      seen: () => tracker?.seen(),
      rig: () => tracker?.rig,
    };
  }

  $('st-exit').addEventListener('click', () => {
    if (window.marina?.streamMode) window.marina.streamMode(false); else window.close();
  });
}
