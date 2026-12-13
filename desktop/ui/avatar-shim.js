// Runs the existing Marina renderer inside Avatar mode. The parent chat owns
// conversation and TTS; this page only draws her VRM and plays synchronized
// audio/action cues supplied through window.marinaAvatar.
(() => {
  const noop = () => {};
  const notify = (type, message = '') => {
    try { window.parent.postMessage({ channel: 'marina-avatar', type, message }, location.origin); } catch {}
  };

  window.marina = {
    embedded: true,
    // Stand at a slight angle in the panel, not square to the camera.
    facing: 0.25,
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
  const style = document.createElement('style');
  style.textContent = `
    html.embedded, .embedded body { background: transparent; overflow: hidden; }
    .embedded #drag-strip, .embedded #chrome, .embedded #picker,
    .embedded #bubble, .embedded #heard, .embedded #ask, .embedded #notice,
    .embedded #bar, .embedded #call, .embedded #status { display: none !important; }
  `;
  document.addEventListener('DOMContentLoaded', () => document.head.append(style));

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
})();
