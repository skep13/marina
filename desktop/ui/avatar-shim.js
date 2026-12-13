// Runs the existing Marina renderer inside Avatar mode. The parent chat owns
// conversation and TTS; this page only draws her VRM and plays synchronized
// audio/action cues supplied through window.marinaAvatar.
(() => {
  const noop = () => {};
  // Out on the desktop in a window of her own (desktop/ui/mascot.js), not
  // in the chat window's panel.
  const MASCOT = new URLSearchParams(location.search).has('mascot');
  const notify = (type, message = '') => {
    try { window.parent.postMessage({ channel: 'marina-avatar', type, message }, location.origin); } catch {}
  };

  window.marina = {
    embedded: true,
    mascot: MASCOT,
    // Stand at a slight angle in the panel, not square to the camera; on
    // the desktop only a little, so her legs hang over the edge towards you.
    facing: MASCOT ? 0.12 : 0.25,
    loadMocap: async () => {
      const response = await fetch('mocap.bin');
      return response.ok ? response.arrayBuffer() : null;
    },
    loadVRM: async () => {
      const response = await fetch('model.vrm');
      if (!response.ok) {
        const message = 'Avatar model missing. Add app/models/model.vrm, then rebuild Marina.';
        notify('error', message);
        return { error: message };
      }
      return { name: 'model.vrm', buffer: await response.arrayBuffer() };
    },
    pickVRM: async () => ({ canceled: true }),
    quit: noop,
    minimize: noop,
    clickThrough: noop,
    captureScreen: async () => null,
    cameraAccess: async () => false,
    openersChanged: noop,
    onToggleListen: noop,
    onToggleCall: noop,
    callChanged: noop,
    onPickModel: noop,
    onLookAtScreen: noop,
    onBridgeDown: noop,
    onBridgeUp: noop,
    onSetOpeners: noop,
    onInterrupt: noop,
    onSetPreset: noop,
    onSetStage: noop,
  };

  document.documentElement.classList.add('embedded');
  if (MASCOT) document.documentElement.classList.add('mascot');
  // A stylesheet file, not a <style>: the app's CSP allows no inline styles.
  const style = document.createElement('link');
  style.rel = 'stylesheet';
  style.href = 'avatar-shim.css';
  document.head.append(style);

  window.addEventListener('error', event => notify('error', String(event.message || event)));
  window.addEventListener('unhandledrejection', event => notify('error', String(event.reason?.message || event.reason)));
  const started = Date.now();
  const ready = setInterval(() => {
    if (window.__marina?.vrm) {
      clearInterval(ready);
      notify('ready');
    } else if (Date.now() - started > 25000) {
      clearInterval(ready);
      notify('error', 'Marina’s avatar did not finish loading. Check the local VRM model and renderer bundle.');
    }
  }, 250);

  if (MASCOT) {
    const script = document.createElement('script');
    script.src = 'mascot.js';
    document.head.append(script);
  } else {
    // In the panel: a press on her tells the chat window, which then
    // watches the pointer and takes her out onto the desktop if it leaves
    // the panel with the button still down.
    window.addEventListener('pointerdown', (event) => {
      if (event.button === 0 && window.__marina?.hitTest?.(event.clientX, event.clientY)) notify('press');
    });
  }
})();
