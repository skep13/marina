// Marina out on the desktop, in a transparent window of her own (made by
// mascot.rs when she's dragged out of the chat window's Avatar panel).
//
// held     she follows the pointer while the button is down;
// falling  let go, she drops until she lands: her seat on the top edge of
//          the first window under her (any app), or on the menu bar, or her
//          feet on the floor above the Dock;
// sitting  on a window's edge, legs over it, moving with that window (if
//          it closes she falls; if a window comes up in front of it, she
//          glitches out and reappears on the nearest edge still showing),
//          or on top of the Dock;
// standing on the floor, when the Dock isn't along the bottom.
// macOS won't put a window over the top of the screen, so when she sits on
// a window right under the menu bar her window stays at the top and she's
// drawn higher in it (`lift`), the rest of her off the top of the screen.
// `frame` is always where her window would be without that.
// Dropped back on the Avatar panel, she goes home into the chat window.
// The wheel over her, or the right-click menu, changes her size.
(() => {
  const { invoke } = window.__TAURI__.core;
  const SCALE_KEY = 'marina.mascotScale';
  const GRAVITY = 3200;           // pt/s²
  const MAX_FALL = 2600;          // pt/s
  const EDGE_IN = 14;             // pt from a window's corners she won't sit on
  let scale = Math.min(2.5, Math.max(0.35, Number(localStorage.getItem(SCALE_KEY)) || 1));
  let mode = 'held';
  let frame = { x: 0, y: 0, w: 0, h: 0 };
  let grab = null;                // pointer offset in the window while held
  let pressAt = null;             // a press that may become a drag or a click
  let seat = null;                // { kind: 'window'|'dock'|'floor', id, dx, x, top }
  let vy = 0;
  let layout = { screens: [], windows: [] };
  let ignoring = null;
  let busy = false;               // a glitch or a resize in progress
  const avatar = () => window.marinaAvatar;
  const report = (r) => invoke('mascot_report', { report: r }).catch(() => {});
  const log = (...parts) => invoke('mascot_log', { line: `${new Date().toISOString().slice(11, 23)} ${parts.join(' ')}` }).catch(() => {});
  // Any call to the app that doesn't come back in time is given up on, so
  // a stuck one can't freeze her.
  const call = (cmd, args) => Promise.race([
    invoke(cmd, args),
    new Promise((_, no) => setTimeout(() => no(new Error(`${cmd} timed out`)), 3000)),
  ]);

  // ---- the glitch -------------------------------------------------------

  // Its look (the glitch, the menu) is in avatar-shim.css: the app's CSP
  // allows no inline styles.
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function glitch(kind) {
    document.documentElement.classList.remove('glitch-in', 'glitch-out');
    void document.documentElement.offsetWidth;
    document.documentElement.classList.add(kind === 'out' ? 'glitch-out' : 'glitch-in');
    await sleep(kind === 'out' ? 430 : 510);
    if (kind === 'in') document.documentElement.classList.remove('glitch-in');
  }

  // ---- geometry ---------------------------------------------------------

  // Her seat and feet in global points.
  function anchors() {
    const a = avatar()?.anchors?.();
    if (!a) return null;
    return {
      seat: { x: frame.x + a.seat.x, y: frame.y + a.seat.y },
      feet: { x: frame.x + a.feet.x, y: frame.y + a.feet.y },
      local: a,
    };
  }

  let lift = 0;
  function setLift(next) {
    next = Math.max(0, Math.round(next));
    if (next === lift) return;
    lift = next;
    const stage = document.getElementById('stage');
    if (stage) stage.style.translate = lift ? `0 ${-lift}px` : '';
  }

  async function move(x, y) {
    frame.x = x; frame.y = y;
    const s = layout.screens.length ? screenAt(x + frame.w / 2, Math.max(y, 0) + 10) : null;
    setLift(s ? s.frame.y + s.menu - y : 0);
    await call('mascot_move', { x, y: y + lift });
  }

  // Put her seat (or feet) exactly on a line.
  async function placeOn(kind, x, y) {
    const a = avatar()?.anchors?.();
    if (!a) return;
    const p = kind === 'feet' ? a.feet : a.seat;
    await move(Math.round(x - p.x), Math.round(y - p.y));
  }

  const screenAt = (x, y) => layout.screens.find((s) => x >= s.frame.x && x <= s.frame.x + s.frame.w
    && y >= s.frame.y - 4 && y <= s.frame.y + s.frame.h) || layout.screens[0];

  // Is (x, y) covered by any window in front of window number `index`?
  const covered = (x, y, index) => layout.windows.slice(0, index).some((w) =>
    x >= w.x && x <= w.x + w.w && y >= w.y && y <= w.y + w.h);

  // A window's top edge she could sit on at x: on a screen, below the menu
  // bar, and showing there (no window in front of it).
  // How far above her seat her head is when sitting, in points.
  function edgeAt(index, x) {
    const w = layout.windows[index];
    if (x < w.x + EDGE_IN || x > w.x + w.w - EDGE_IN) return false;
    const s = screenAt(x, w.y + 2);
    if (!s || w.y < s.frame.y + s.menu - 1 || w.y > s.visible.y + s.visible.h - 30) return false;
    return !covered(x, w.y + 1, index);
  }

  async function refreshLayout() {
    try {
      const next = await call('screen_layout');
      // Her own window is in the list too (the app's windows are); leave it out.
      next.windows = next.windows.filter((w) => !(w.own && Math.abs(w.x - frame.x) < 4
        && Math.abs(w.y - frame.y) < 4 && Math.abs(w.w - frame.w) < 4 && Math.abs(w.h - frame.h) < 4));
      layout = next;
    } catch {}
  }

  // The first thing under her as she falls from `from` (her seat).
  function surfaceBelow(seatPt, feetPt) {
    let best = null;
    // Dropped with a window's edge anywhere across her (up to her head),
    // she sits on that edge, as you'd expect from where you let go.
    const a = avatar()?.anchors?.();
    const reach = a ? frame.y + a.seat.y - (a.feet.y - a.seat.y) * 1.05 : seatPt.y - frame.h * 0.4;
    layout.windows.forEach((w, i) => {
      if (w.y < reach || !edgeAt(i, seatPt.x)) return;
      if (!best || w.y < best.top) best = { kind: 'window', id: w.id, top: w.y, dx: seatPt.x - w.x };
    });
    const s = screenAt(seatPt.x, seatPt.y) || layout.screens[0];
    if (s) {
      const ground = bottom(s, seatPt.x);
      if (!best || best.top > ground.top) best = ground;
    }
    return best;
  }

  // The bottom of a screen: the top of the Dock to sit on, if it's along
  // the bottom; otherwise the floor to stand on.
  function bottom(s, x) {
    const floor = s.visible.y + s.visible.h;
    const dock = s.frame.y + s.frame.h - floor > 20;
    return dock ? { kind: 'dock', top: floor, x } : { kind: 'floor', top: floor };
  }

  // The nearest edge still showing, for when hers is covered.
  function nearestEdge(from) {
    let best = null;
    const consider = (cand, x, y) => {
      const d = Math.hypot(x - from.x, y - from.y);
      if (!best || d < best.d) best = { ...cand, d };
    };
    layout.windows.forEach((w, i) => {
      for (let x = w.x + EDGE_IN; x <= w.x + w.w - EDGE_IN; x += 24) {
        if (edgeAt(i, x)) consider({ kind: 'window', id: w.id, top: w.y, dx: x - w.x }, x, w.y);
      }
    });
    for (const s of layout.screens) {
      const x = Math.min(Math.max(from.x, s.frame.x + 80), s.frame.x + s.frame.w - 80);
      const ground = bottom(s, x);
      consider(ground, x, ground.top);
    }
    return best;
  }

  // ---- states -----------------------------------------------------------

  function setMode(next) {
    if (next !== mode) log('mode', mode, '->', next, seat ? `${seat.kind} ${Math.round(seat.top)}` : '');
    mode = next;
    avatar()?.setPosture?.(next === 'sitting' ? 'sit' : next === 'standing' ? 'stand' : 'held');
  }

  async function land(target) {
    seat = target;
    if (target.kind === 'floor') {
      setMode('standing');
      await sleep(30);
      const a = anchors();
      if (a) await placeOn('feet', a.feet.x, target.top);
      return;
    }
    setMode('sitting');
    await sleep(30);          // her legs swing up; the seat moves with them
    const x = target.kind === 'window'
      ? (layout.windows.find((w) => w.id === target.id)?.x ?? 0) + target.dx
      : target.x;
    await placeOn('seat', x, target.top);
  }

  async function teleport(target) {
    busy = true;
    try {
      await glitch('out');
      await land(target);
      await glitch('in');
    } finally {
      busy = false;
    }
  }

  async function release(p) {
    const dock = await call('dock_target').catch(() => null);
    if (dock && p.x >= dock.x && p.x <= dock.x + dock.w && p.y >= dock.y && p.y <= dock.y + dock.h) {
      await invoke('mascot_dock');
      return;
    }
    await refreshLayout();
    vy = 0;
    seat = null;
    setMode('falling');
  }

  // ---- the loops ----------------------------------------------------------

  let last = performance.now();
  async function tick(now) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    try {
      if (mode === 'held') {
        const p = await call('pointer');
        if (grab) await move(Math.round(p.x - grab.x), Math.round(p.y - grab.y));
        if (!p.down) await release(p);
      } else if (mode === 'falling' && !busy) {
        const a = anchors();
        if (a) {
          const target = surfaceBelow(a.seat, a.feet);
          vy = Math.min(MAX_FALL, vy + GRAVITY * dt);
          const step = vy * dt;
          const reach = target ? (target.kind === 'floor' ? target.top - a.feet.y : target.top - a.seat.y) : Infinity;
          if (step >= reach) await land(target);
          else await move(frame.x, frame.y + step);
        }
      }
    } catch (error) { log('tick', mode, String(error)); }
    requestAnimationFrame(tick);
  }

  // Sitting or standing: follow the window she's on, fall when it goes,
  // glitch away when it's covered. Four times a second.
  async function watch() {
    while (true) {
      await sleep(250);
      if (busy || (mode !== 'sitting' && mode !== 'standing') || !seat) continue;
      await refreshLayout();
      if (seat.kind !== 'window') continue;
      const index = layout.windows.findIndex((w) => w.id === seat.id);
      if (index < 0) { vy = 0; setMode('falling'); continue; }
      const w = layout.windows[index];
      const x = w.x + seat.dx;
      // A window come up in front of hers, over where she sits.
      if (covered(x, w.y + 1, index) || covered(x, w.y - 30, index)) {
        const next = nearestEdge({ x, y: w.y });
        if (next) await teleport(next);
        continue;
      }
      if (x < w.x + EDGE_IN || x > w.x + w.w - EDGE_IN) seat.dx = Math.min(Math.max(seat.dx, EDGE_IN), w.w - EDGE_IN);
      const a = anchors();
      if (a && (Math.abs(a.seat.x - (w.x + seat.dx)) > 1 || Math.abs(a.seat.y - w.y) > 1)) {
        await placeOn('seat', w.x + seat.dx, w.y);
      }
    }
  }

  // Clicks pass through her window except on her; a press on her picks her
  // up (or is a click, if the pointer hardly moves).
  async function hover() {
    while (true) {
      await sleep(40);
      if (mode === 'held' || busy) continue;
      let p;
      try { p = await call('pointer'); } catch { continue; }
      const lx = p.x - frame.x, ly = p.y - frame.y;
      const inside = lx >= 0 && ly >= 0 && lx < frame.w && ly < frame.h;
      const onHer = inside && !!window.__marina?.hitTest?.(lx, ly);
      const menuOpen = !!document.getElementById('mascot-menu');
      const ignore = !(onHer || (menuOpen && inside));
      if (ignore !== ignoring) {
        ignoring = ignore;
        invoke('mascot_ignore', { ignore }).catch(() => {});
      }
      if (p.down && onHer && !pressAt && !menuOpen) pressAt = { x: p.x, y: p.y, t: performance.now(), lx, ly };
      if (pressAt && p.down && Math.hypot(p.x - pressAt.x, p.y - pressAt.y) > 6) {
        log('picked up at', Math.round(p.x), Math.round(p.y));
        grab = { x: pressAt.lx, y: pressAt.ly };
        pressAt = null;
        seat = null;
        setMode('held');
      } else if (pressAt && !p.down) {
        pressAt = null;
        clicked();
      }
    }
  }

  async function clicked() {
    // A click lets her voice play here (WebKit wants one before sound).
    try {
      const state = await avatar()?.unlock?.();
      report({ type: 'audio', state });
    } catch {}
  }

  // ---- size -------------------------------------------------------------

  async function setScale(next) {
    next = Math.min(2.5, Math.max(0.35, Math.round(next * 100) / 100));
    log('scale', scale, '->', next, busy ? '(busy)' : '');
    // Mid-resize, the newest size waits its turn (a wheel sends many).
    if (busy) { pendingScale = next; return; }
    if (next === scale) return;
    busy = true;
    try {
      scale = next;
      localStorage.setItem(SCALE_KEY, String(scale));
      const f = await call('mascot_scale', { scale });
      setLift(0);
      frame = { x: f.x, y: f.y, w: f.w, h: f.h };
      await sleep(60);       // let the page lay out at the new size
      window.dispatchEvent(new Event('resize'));
      await sleep(40);
      if (seat && (mode === 'sitting' || mode === 'standing')) await land(seat);
    } catch (error) {
      log('scale failed', String(error));
    } finally {
      busy = false;
    }
    if (pendingScale !== null) { const n = pendingScale; pendingScale = null; setScale(n); }
  }
  let pendingScale = null;

  window.addEventListener('wheel', (event) => {
    if (mode === 'held') return;
    event.preventDefault();
    // As far as you scroll: a notch is about 6%, a trackpad flick more.
    const step = Math.max(-0.5, Math.min(0.5, -event.deltaY * (event.deltaMode === 1 ? 0.06 : 0.0015)));
    setScale((pendingScale ?? scale) * Math.exp(step));
  }, { passive: false });

  const SIZES = [['S', 0.6], ['M', 1], ['L', 1.4], ['XL', 2]];
  window.addEventListener('contextmenu', (event) => {
    event.preventDefault();
    document.getElementById('mascot-menu')?.remove();
    const menu = document.createElement('div');
    menu.id = 'mascot-menu';
    const sizes = document.createElement('div');
    sizes.className = 'sizes';
    for (const [label, value] of SIZES) {
      const b = document.createElement('button');
      b.textContent = label;
      b.setAttribute('aria-pressed', String(Math.abs(scale - value) < 0.05));
      b.onclick = () => { menu.remove(); setScale(value); };
      sizes.append(b);
    }
    const back = document.createElement('button');
    back.textContent = 'Back in the app';
    back.onclick = () => { menu.remove(); invoke('mascot_dock'); };
    menu.append(sizes, back);
    document.body.append(menu);
    const r = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(4, Math.min(event.clientX, innerWidth - r.width - 4))}px`;
    menu.style.top = `${Math.max(4, Math.min(event.clientY, innerHeight - r.height - 4))}px`;
    setTimeout(() => window.addEventListener('pointerdown', function close(e) {
      if (!menu.contains(e.target)) { menu.remove(); window.removeEventListener('pointerdown', close); }
    }), 0);
  });

  // ---- the chat window's calls ----------------------------------------------

  // Her voice and actions come from the chat window (mascot_call), one at a
  // time and in order.
  let chain = Promise.resolve();
  // A remark she makes about their screen while she sits here: a speech
  // bubble over her head for a few seconds (clicks go through it).
  let bubbleTimer = 0;
  function say(text) {
    const line = String(text || '').trim().slice(0, 280);
    let bubble = document.getElementById('mascot-bubble');
    if (!bubble) {
      bubble = document.createElement('div');
      bubble.id = 'mascot-bubble';
      bubble.setAttribute('role', 'status');
      document.body.append(bubble);
    }
    clearTimeout(bubbleTimer);
    bubble.textContent = line;
    bubble.classList.toggle('show', !!line);
    if (line) bubbleTimer = setTimeout(() => bubble.classList.remove('show'), Math.min(14000, 4000 + line.length * 60));
  }
  window.__mascot = {
    call({ method, args }) {
      if (method === 'say') { say(Array.isArray(args) ? args[0] : ''); return; }
      chain = chain.then(async () => {
        const fn = avatar()?.[method];
        if (typeof fn !== 'function') return;
        const result = await fn(...(Array.isArray(args) ? args : []));
        if (method === 'unlock') report({ type: 'audio', state: result });
      }).catch(() => {});
    },
  };

  // ---- start ----------------------------------------------------------------

  (async function start() {
    // Held from the start, by the same spot mascot.rs put under the
    // pointer, while her model is still loading.
    try {
      const f = await invoke('mascot_frame');
      frame = { x: f.x, y: f.y, w: f.w, h: f.h };
      grab = { x: frame.w * 0.5, y: frame.h * 0.3 };
    } catch {}
    refreshLayout();
    requestAnimationFrame(tick);
    while (!window.__marina?.vrm || !avatar()?.anchors) await sleep(100);
    setMode(mode);
    try {
      const state = await avatar().unlock();
      report({ type: 'audio', state });
    } catch {}
    report({ type: 'out' });
    watch();
    hover();
  })();
})();
