// "Record a clip" (menu bar > Record a clip…): she reads a script to camera
// in a 1080x1920 portrait frame, ready for TikTok, Reels or Shorts.
//
// app.js draws her into its WebGL canvas as usual; every frame this file
// paints that onto a 2D canvas over the chosen background, adds captions,
// and records the 2D canvas plus her voice (tapped from app.js's audio
// graph) with MediaRecorder. The script is voiced by the bridge's
// /clip/say before recording starts, so there are no gaps waiting on TTS.

const STORE = 'marina.record';
const saved = (() => { try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch { return {}; } })();
const settings = {
  script: '',
  topic: '',
  seconds: 30,
  background: 'night',
  colour: '#1d1b4a',
  captions: true,
  layout: 'full',      // or 'review': what she's reviewing fills the frame, she's in a corner
  corner: 'right',
  size: 55,            // her width, % of the frame's
  fit: 'fit',          // the thing reviewed: 'fit' all of it, or 'fill' the frame
  volume: 60,          // a reviewed video's own sound, %
  ...saved,
};
const persist = () => {
  const { image, media, ...rest } = settings;
  try { localStorage.setItem(STORE, JSON.stringify(rest)); } catch {}
};

// Buttons that put an *action* into the script at the cursor. Each phrase is
// one the bridge reads as an action (not words to say) and actions.js plays
// as a gesture, checked against both: "peace sign" alone would be spoken.
// Anything else in *stars* still plays, as a face or a small gesture.
export const ACTIONS = [
  ['☝️', 'points at it'], ['🫴', 'gestures at it'], ['👋', 'waves'], ['👏', 'claps'], ['👉', 'points at you'], ['✌️', 'gives a peace sign'],
  ['👍', 'gives a thumbs up'], ['🙌', 'cheers'], ['🙇', 'bows'], ['🫡', 'salutes'],
  ['😘', 'blows a kiss'], ['😆', 'laughs'], ['😉', 'winks'], ['😮', 'gasps'],
  ['🙂', 'nods'], ['🤷', 'shrugs'], ['🤔', 'thinks'], ['😊', 'tilts her head'],
  ['😳', 'covers her mouth'], ['🤦', 'facepalms'], ['😤', 'crosses her arms'], ['🫶', 'hugs herself'],
  ['☕', 'sips her tea'], ['💁', 'plays with her hair'], ['🙆', 'stretches'], ['😅', 'rubs her neck'],
  ['🔍', 'leans in'], ['🙄', 'rolls her eyes'],
];

const BACKGROUNDS = {
  night: 'Night',
  snow: 'Snowfall',
  colour: 'Plain colour',
  green: 'Green screen',
  image: 'Picture…',
};

const html = `
  <div id="rec-preview"><canvas id="rec-canvas"></canvas><div id="rec-badge" class="hidden">● REC</div></div>
  <div id="rec-panel">
    <div class="rec-head"><h1>Record mode</h1><button id="rec-exit" title="Back to her desktop window (⌘⇧R)">Exit record mode</button></div>

    <label class="rec-label" for="rec-script">Script</label>
    <textarea id="rec-script" spellcheck="true" placeholder="What she says, word for word. *actions* like *waves* play as gestures, and a blank line is a pause."></textarea>
    <div class="rec-row rec-hint"><span id="rec-length"></span></div>
    <div id="rec-actions" aria-label="Insert an action">${ACTIONS.map(([icon, a]) =>
      `<button type="button" data-action="${a}" title="*${a}*">${icon} ${a.replace(/^gives an? /, '')}</button>`).join('')}</div>

    <details id="rec-write">
      <summary>Or have her write it</summary>
      <div class="rec-row">
        <input id="rec-topic" type="text" placeholder="Topic, e.g. three cosy winter habits">
        <select id="rec-seconds">
          <option value="15">15 s</option><option value="30">30 s</option><option value="60">60 s</option>
        </select>
        <button id="rec-draft">Write</button>
      </div>
    </details>

    <label class="rec-label" for="rec-bg">Background</label>
    <div class="rec-row">
      <select id="rec-bg">${Object.entries(BACKGROUNDS).map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}</select>
      <input id="rec-colour" type="color">
      <input id="rec-file" type="file" accept="image/*" hidden>
    </div>

    <label class="rec-label">Framing</label>
    <div class="rec-row">
      <label class="rec-radio"><input type="radio" name="rec-frame" value="close"> Close-up</label>
      <label class="rec-radio"><input type="radio" name="rec-frame" value="full"> Full body</label>
    </div>

    <label class="rec-label">Layout</label>
    <div class="rec-row">
      <label class="rec-radio"><input type="radio" name="rec-layout" value="full"> Just her</label>
      <label class="rec-radio"><input type="radio" name="rec-layout" value="review"> Reviewing something</label>
    </div>
    <div id="rec-review" class="rec-box">
      <div class="rec-row">
        <button id="rec-pick-image">Picture…</button>
        <button id="rec-pick-video">Video…</button>
        <button id="rec-pick-screen">Window or screen…</button>
      </div>
      <div class="rec-hint" id="rec-media-name">Choose what she’s reviewing. It fills the frame and she sits in the corner; *points at it* points her at it.</div>
      <div class="rec-row"><span class="rec-sub">Show it</span>
        <label class="rec-radio"><input type="radio" name="rec-fit" value="fit"> Whole thing</label>
        <label class="rec-radio"><input type="radio" name="rec-fit" value="fill"> Fill the frame</label>
      </div>
      <div class="rec-row"><span class="rec-sub">She’s in the</span>
        <label class="rec-radio"><input type="radio" name="rec-corner" value="left"> Bottom left</label>
        <label class="rec-radio"><input type="radio" name="rec-corner" value="right"> Bottom right</label>
      </div>
      <div class="rec-row"><span class="rec-sub">Her size</span><input id="rec-size" type="range" min="30" max="75"></div>
      <div class="rec-row" id="rec-vol-row" hidden><span class="rec-sub">Video sound</span><input id="rec-volume" type="range" min="0" max="100"></div>
      <input id="rec-image-file" type="file" accept="image/*" hidden>
      <input id="rec-video-file" type="file" accept="video/*" hidden>
    </div>

    <label class="rec-check"><input id="rec-captions" type="checkbox"> Captions</label>

    <div class="rec-actions">
      <button id="rec-preview-btn">Preview</button>
      <button id="rec-go" class="rec-primary">Record</button>
    </div>
    <div id="rec-status" role="status" aria-live="polite"></div>
  </div>`;

export function start(h) {
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = 'record.css';
  document.head.appendChild(link);
  const root = document.createElement('div');
  root.id = 'rec';
  root.innerHTML = html;
  document.body.appendChild(root);

  const $ = (id) => document.getElementById(id);
  const out = $('rec-canvas');
  out.width = h.width;
  out.height = h.height;
  const g = out.getContext('2d');

  const ui = {
    script: $('rec-script'), length: $('rec-length'), topic: $('rec-topic'), seconds: $('rec-seconds'),
    draft: $('rec-draft'), bg: $('rec-bg'), colour: $('rec-colour'), file: $('rec-file'),
    captions: $('rec-captions'), preview: $('rec-preview-btn'), go: $('rec-go'),
    status: $('rec-status'), badge: $('rec-badge'),
  };
  ui.script.value = settings.script;
  ui.topic.value = settings.topic;
  ui.seconds.value = String(settings.seconds);
  ui.bg.value = settings.background === 'image' ? 'night' : settings.background;
  settings.background = ui.bg.value;
  ui.colour.value = settings.colour;
  ui.captions.checked = settings.captions;
  document.querySelector(`input[name="rec-frame"][value="${h.fullBody ? 'full' : 'close'}"]`).checked = true;

  const OUT_W = h.width, OUT_H = h.height;
  for (const [name, val] of [['rec-layout', settings.layout], ['rec-fit', settings.fit], ['rec-corner', settings.corner]]) {
    const r = document.querySelector(`input[name="${name}"][value="${val}"]`);
    if (r) r.checked = true;
  }
  $('rec-size').value = String(settings.size);
  $('rec-volume').value = String(settings.volume);

  // Reviewing: she's drawn from a square frame wide enough for a pointing
  // arm, small in a corner, and points towards the middle of the clip.
  const reviewing = () => settings.layout === 'review';
  function applyLayout() {
    $('rec-review').hidden = !reviewing();
    if (reviewing()) h.layout({ width: 1080, height: 1080, across: 0.9 });
    else h.layout({ width: OUT_W, height: OUT_H, across: null });
    h.setPointSide(reviewing() && settings.corner === 'left' ? 'L' : 'R');
  }
  applyLayout();
  const onRadio = (name, key, after) => document.querySelectorAll(`input[name="${name}"]`).forEach((r) =>
    r.addEventListener('change', () => { settings[key] = r.value; persist(); after?.(); }));
  onRadio('rec-layout', 'layout', applyLayout);
  onRadio('rec-corner', 'corner', applyLayout);
  onRadio('rec-fit', 'fit');
  $('rec-size').addEventListener('input', () => { settings.size = Number($('rec-size').value); persist(); });
  $('rec-volume').addEventListener('input', () => {
    settings.volume = Number($('rec-volume').value); persist();
    if (mediaGain) mediaGain.gain.value = settings.volume / 100;
  });

  // ── What she's reviewing ───────────────────────────────────────────────
  // settings.media: { kind: 'image' | 'video' | 'screen', el, name }
  let mediaGain = null;
  function setMedia(m) {
    const old = settings.media;
    if (old?.kind === 'screen') old.el.srcObject?.getTracks().forEach((t) => t.stop());
    if (old?.kind === 'video') old.el.pause();
    settings.media = m;
    $('rec-media-name').textContent = m ? `Reviewing: ${m.name}` : 'Nothing chosen.';
    $('rec-vol-row').hidden = m?.kind !== 'video';
  }
  $('rec-pick-image').addEventListener('click', () => $('rec-image-file').click());
  $('rec-pick-video').addEventListener('click', () => $('rec-video-file').click());
  $('rec-image-file').addEventListener('change', (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const img = new Image();
    img.onload = () => setMedia({ kind: 'image', el: img, name: f.name });
    img.src = URL.createObjectURL(f);
  });
  $('rec-video-file').addEventListener('change', (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const v = document.createElement('video');
    v.src = URL.createObjectURL(f);
    v.loop = true;
    v.playsInline = true;
    v.preload = 'auto';
    // Its sound goes to the speakers and into the recording, not to her lips.
    const ctx = h.ensureAudio();
    const src = ctx.createMediaElementSource(v);
    mediaGain = ctx.createGain();
    mediaGain.gain.value = settings.volume / 100;
    src.connect(mediaGain);
    mediaGain.connect(ctx.destination);
    mediaGain.connect(h.audioTap());
    v.addEventListener('loadeddata', () => { v.currentTime = 0; setMedia({ kind: 'video', el: v, name: f.name }); }, { once: true });
  });
  $('rec-pick-screen').addEventListener('click', async () => {
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 30 }, audio: false });
      const v = document.createElement('video');
      v.srcObject = stream;
      v.muted = true;
      await v.play();
      const track = stream.getVideoTracks()[0];
      track.addEventListener('ended', () => { if (settings.media?.el === v) setMedia(null); });
      setMedia({ kind: 'screen', el: v, name: track.label || 'your screen' });
    } catch (e) {
      if (e?.name !== 'NotAllowedError' && e?.name !== 'AbortError') status(`Couldn’t capture the screen: ${e.message}`, 'bad');
      else status('No window or screen chosen. If nothing appeared, allow Marina under Screen Recording in System Settings › Privacy & Security.', 'bad');
    }
  });

  const status = (text, kind = '') => { ui.status.textContent = text; ui.status.className = kind; };
  const showLength = () => {
    const words = ui.script.value.replace(/\*[^*]*\*/g, ' ').split(/\s+/).filter(Boolean).length;
    ui.length.textContent = words ? `${words} words · about ${Math.max(1, Math.round(words / 2.5))} s` : '';
  };
  const syncColour = () => { ui.colour.hidden = settings.background !== 'colour'; };
  showLength();
  syncColour();

  document.getElementById('rec-actions').addEventListener('click', (e) => {
    const b = e.target.closest('button[data-action]');
    if (!b) return;
    const t = ui.script;
    const at = t.selectionStart ?? t.value.length, end = t.selectionEnd ?? at;
    const before = t.value.slice(0, at), after = t.value.slice(end);
    const insert = `${before && !/\s$/.test(before) ? ' ' : ''}*${b.dataset.action}*${after && !/^\s/.test(after) ? ' ' : ''}`;
    t.value = before + insert + after;
    t.focus();
    t.selectionStart = t.selectionEnd = at + insert.length;
    t.dispatchEvent(new Event('input'));
  });

  ui.script.addEventListener('input', () => { settings.script = ui.script.value; persist(); showLength(); });
  ui.topic.addEventListener('input', () => { settings.topic = ui.topic.value; persist(); });
  ui.seconds.addEventListener('change', () => { settings.seconds = Number(ui.seconds.value); persist(); });
  ui.captions.addEventListener('change', () => { settings.captions = ui.captions.checked; persist(); });
  ui.colour.addEventListener('input', () => { settings.colour = ui.colour.value; persist(); });
  ui.bg.addEventListener('change', () => {
    if (ui.bg.value === 'image') { ui.file.click(); return; }
    settings.background = ui.bg.value;
    persist();
    syncColour();
  });
  ui.file.addEventListener('change', () => {
    const f = ui.file.files?.[0];
    if (!f) { ui.bg.value = settings.background; return; }
    const img = new Image();
    img.onload = () => { settings.image = img; settings.background = 'image'; syncColour(); };
    img.src = URL.createObjectURL(f);
  });
  // Framing is decided when her camera is set up, so switching reloads.
  document.querySelectorAll('input[name="rec-frame"]').forEach((r) => r.addEventListener('change', () => {
    const q = new URLSearchParams(location.search);
    if (r.value === 'full') q.set('full', ''); else q.delete('full');
    location.search = q.toString();
  }));

  ui.draft.addEventListener('click', async () => {
    const topic = ui.topic.value.trim();
    if (!topic) { status('Give her a topic first.', 'bad'); ui.topic.focus(); return; }
    setBusy(true);
    status('She’s writing…');
    try {
      const res = await fetch(`${h.BRIDGE}/clip/write`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic, seconds: settings.seconds }),
      });
      const data = await res.json();
      if (data.error) throw new Error(data.error);
      ui.script.value = settings.script = data.script;
      persist();
      showLength();
      status('Here’s her draft. Edit it as much as you like, then record.', 'ok');
    } catch (e) {
      status(bridgeError(e), 'bad');
    } finally {
      setBusy(false);
    }
  });

  // ── Captions ───────────────────────────────────────────────────────────
  // A few words at a time, timed against her voice on the audio clock.
  let lines = [];   // { start, end, text }
  function addCaptions(text, start, duration) {
    const words = text.replace(/\*[^*]*\*/g, ' ').split(/\s+/).filter(Boolean);
    const groups = [];
    for (const w of words) {
      const last = groups[groups.length - 1];
      if (last && last.length < 4 && (last.join(' ').length + w.length) < 20 && !/[.!?,;:]$/.test(last[last.length - 1])) last.push(w);
      else groups.push([w]);
    }
    const total = groups.reduce((n, gr) => n + gr.join(' ').length + 2, 0) || 1;
    let t = start;
    for (const gr of groups) {
      const s = gr.join(' ');
      const d = duration * (s.length + 2) / total;
      lines.push({ start: t, end: t + d, text: s });
      t += d;
    }
  }

  function drawCaption(now) {
    const line = lines.find((l) => now >= l.start && now < l.end);
    if (!line) return;
    const size = 76;
    g.font = `800 ${size}px -apple-system, "SF Pro Rounded", "Helvetica Neue", sans-serif`;
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.lineJoin = 'round';
    // Above TikTok's caption and buttons, below her face.
    const x = OUT_W / 2, y = OUT_H * 0.66;
    g.lineWidth = 14;
    g.strokeStyle = 'rgba(10, 10, 30, 0.9)';
    g.strokeText(line.text, x, y, OUT_W * 0.86);
    g.fillStyle = '#ffffff';
    g.fillText(line.text, x, y, OUT_W * 0.86);
  }

  // ── Backgrounds ────────────────────────────────────────────────────────
  const flakes = Array.from({ length: 90 }, () => ({
    x: Math.random(), y: Math.random(), r: 2 + Math.random() * 6, v: 0.02 + Math.random() * 0.05, p: Math.random() * 6.28,
  }));
  let lastT = performance.now();

  function drawBackground() {
    const now = performance.now();
    const dt = Math.min(0.1, (now - lastT) / 1000);
    lastT = now;
    const W = OUT_W, H = OUT_H;
    switch (settings.background) {
      case 'colour':
        g.fillStyle = settings.colour; g.fillRect(0, 0, W, H); break;
      case 'green':
        g.fillStyle = '#00b140'; g.fillRect(0, 0, W, H); break;
      case 'image': {
        const img = settings.image;
        const s = Math.max(W / img.width, H / img.height);
        g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
        g.drawImage(img, (W - img.width * s) / 2, (H - img.height * s) / 2, img.width * s, img.height * s);
        break;
      }
      default: {
        const grad = g.createLinearGradient(0, 0, 0, H);
        grad.addColorStop(0, '#1d1b4a');
        grad.addColorStop(1, '#7b7ff0');
        g.fillStyle = grad; g.fillRect(0, 0, W, H);
        if (settings.background === 'snow') {
          g.fillStyle = 'rgba(244, 243, 255, 0.85)';
          for (const f of flakes) {
            f.y += f.v * dt;
            f.p += dt;
            if (f.y > 1.02) { f.y = -0.02; f.x = Math.random(); }
            g.beginPath();
            g.arc((f.x + Math.sin(f.p) * 0.01) * W, f.y * H, f.r, 0, 6.283);
            g.fill();
          }
        }
      }
    }
  }

  function herBox() {
    const W = OUT_W, H = OUT_H;
    if (!reviewing()) return { x: 0, y: 0, w: W, h: H };
    const w = W * settings.size / 100, hh = w * h.canvas.height / h.canvas.width;
    return { x: settings.corner === 'left' ? 0 : W - w, y: H - hh, w, h: hh };
  }

  function drawMedia(her) {
    const m = settings.media;
    if (!m) return;
    const el = m.el;
    const mw = el.videoWidth || el.naturalWidth, mh = el.videoHeight || el.naturalHeight;
    if (!mw || !mh) return;
    const W = OUT_W, H = OUT_H;
    if (settings.fit === 'fill') {
      const s = Math.max(W / mw, H / mh);
      g.drawImage(el, (W - mw * s) / 2, (H - mh * s) / 2, mw * s, mh * s);
      return;
    }
    // All of it, as large as fits, in the space above her if it fits there.
    const s = Math.min(W / mw, H / mh);
    const dw = mw * s, dh = mh * s;
    const above = her.y;
    const y = dh <= above * 0.96 ? (above - dh) / 2 : (H - dh) / 2;
    g.save();
    g.shadowColor = 'rgba(0, 0, 0, 0.45)';
    g.shadowBlur = 30;
    g.drawImage(el, (W - dw) / 2, y, dw, dh);
    g.restore();
  }

  h.onFrame(() => {
    drawBackground();
    const her = herBox();
    if (reviewing()) drawMedia(her);
    g.drawImage(h.canvas, her.x, her.y, her.w, her.h);
    if (settings.captions) drawCaption(h.now());
  });

  // ── Performing and recording ───────────────────────────────────────────
  let running = false;
  let cancel = false;

  function setBusy(on) {
    for (const b of [ui.draft, ui.preview, ui.bg, ui.script, $('rec-exit'), ...document.querySelectorAll('#rec-actions button, #rec-review button, #rec-review input, input[name="rec-layout"], input[name="rec-frame"]')]) b.disabled = on;
    ui.go.disabled = on && !running;
  }

  async function voice(text) {
    const res = await fetch(`${h.BRIDGE}/clip/say`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
    if (!res.ok) throw new Error(`the bridge answered ${res.status}`);
    const parts = [];
    let total = 0, done = 0;
    for await (const ev of h.readEvents(res)) {
      if (cancel) throw new Error('Stopped.');
      if (ev.type === 'error') throw new Error(ev.message);
      if (ev.type === 'start') total = ev.total;
      if (ev.type === 'pause') parts.push(ev);
      if (ev.type === 'chunk') {
        if (ev.error) throw new Error(ev.error);
        parts.push(ev);
        done++;
        status(`Getting her voice ready… ${done} of ${total}`);
      }
    }
    if (!parts.some((p) => p.audio)) throw new Error('She had nothing to say: the script has no spoken words.');
    return parts;
  }

  async function perform(parts) {
    h.stop();
    lines = [];
    const video = reviewing() && settings.media?.kind === 'video' ? settings.media.el : null;
    if (video) { video.currentTime = 0; video.play().catch(() => {}); }
    try { await speakAll(parts); } finally { video?.pause(); }
  }

  async function speakAll(parts) {
    for (const p of parts) {
      if (p.type === 'pause') { h.pause(p.seconds); continue; }
      if (!p.audio) continue;
      const { start, duration } = await h.enqueue(p);
      addCaptions(p.reply || p.speech || '', start, duration);
    }
    await h.untilSpoken();
    h.finish();
  }

  const MIMES = [
    ['video/mp4;codecs=avc1.640028,mp4a.40.2', 'mp4'],
    ['video/mp4;codecs=avc1,mp4a.40.2', 'mp4'],
    ['video/mp4', 'mp4'],
    ['video/webm;codecs=vp9,opus', 'webm'],
    ['video/webm', 'webm'],
  ];

  async function run(record) {
    if (running) { cancel = true; h.stop(); return; }
    const text = ui.script.value.trim();
    if (!text) { status('Write a script first, or have her write one.', 'bad'); ui.script.focus(); return; }
    running = true;
    cancel = false;
    setBusy(true);
    ui.go.textContent = 'Stop';
    h.ensureAudio();   // inside the click, so audio may start
    let rec = null;
    try {
      const parts = await voice(text);
      if (cancel) throw new Error('Stopped.');

      if (record) {
        const [mime, ext] = MIMES.find(([m]) => MediaRecorder.isTypeSupported(m)) || [];
        if (!mime) throw new Error('This version of the app can’t record video.');
        const stream = new MediaStream([
          ...out.captureStream(60).getVideoTracks(),
          ...h.audioTap().stream.getAudioTracks(),
        ]);
        const chunks = [];
        rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 10_000_000, audioBitsPerSecond: 192_000 });
        rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
        const stopped = new Promise((r) => { rec.onstop = r; });
        rec.start(1000);
        ui.badge.classList.remove('hidden');
        status('Recording…', 'live');
        await wait(600);          // a beat of her idling before she speaks
        if (!cancel) await perform(parts);
        if (!cancel) await wait(900);
        rec.stop();
        await stopped;
        ui.badge.classList.add('hidden');
        if (cancel) throw new Error('Stopped. Nothing was saved.');
        status('Saving…');
        const blob = new Blob(chunks, { type: mime.split(';')[0] });
        const where = await window.marina.saveClip(await blob.arrayBuffer(), ext);
        status(where ? `Saved to ${where}` : 'Not saved.', where ? 'ok' : '');
      } else {
        status('Previewing…', 'live');
        await perform(parts);
        status(cancel ? 'Stopped.' : 'That’s how it will look. Press Record when you’re happy.', cancel ? '' : 'ok');
      }
    } catch (e) {
      if (rec && rec.state !== 'inactive') rec.stop();
      ui.badge.classList.add('hidden');
      h.stop();
      status(e.message === 'Stopped.' || e.message.startsWith('Stopped.') ? e.message : bridgeError(e), 'bad');
    } finally {
      running = false;
      cancel = false;
      ui.go.textContent = 'Record';
      setBusy(false);
    }
  }

  $('rec-exit').addEventListener('click', () => {
    if (window.marina?.recordMode) window.marina.recordMode(false); else window.close();
  });
  ui.preview.addEventListener('click', () => run(false));
  ui.go.addEventListener('click', () => run(true));

  fetch(`${h.BRIDGE}/health`, { signal: AbortSignal.timeout(3000) })
    .then((r) => status(r.ok ? '' : 'Her bridge isn’t answering yet.', r.ok ? '' : 'bad'))
    .catch(() => status('Her bridge isn’t running yet. It starts with the app; give it a moment.', 'bad'));
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function bridgeError(e) {
  const msg = String(e?.message || e);
  return /Failed to fetch|NetworkError|ECONNREFUSED/.test(msg)
    ? 'Can’t reach her bridge. Is the app’s backend running?' : msg;
}
