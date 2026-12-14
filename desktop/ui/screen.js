// Her eyes and hands on the Mac (src-tauri/src/screen.rs does the seeing and
// the input). With Screen on, a silent screenshot goes with each message,
// and she may answer with steps like [[click 412 230]]. Those are hidden from
// her reply and shown as a card: the screenshot with each click marked, and
// nothing happens until the person presses Do it.

export const screenMarker = '\n\n[Screen · v1]\n';

export function withScreen(message, name) {
  return (message || 'Have a look at my screen.') + screenMarker +
    `Their screen right now is attached (the main display). ${name} can act on it, but only when ` +
    'they ask for something to be done on it. Write each step on its own line, exactly like:\n' +
    '[[click X Y]]   [[double-click X Y]]   [[right-click X Y]]   [[type "text"]]   [[key cmd+t]]   [[scroll down 5]]\n' +
    'X and Y are where on the picture: 0 to 1000 across from the left, 0 to 1000 down from the top; aim at the ' +
    'middle of the thing. Give only the steps you can see to take now: they see each step and press Do it ' +
    'before it happens, then you see the screen again and can carry on. Never type passwords, card numbers ' +
    'or codes, and never delete, buy, send or post anything unless they clearly said to.';
}

export function withoutScreen(text) {
  const index = String(text).indexOf(screenMarker);
  return index === -1 ? text : text.slice(0, index);
}

const STEP = /\[\[\s*(double[- ]click|right[- ]click|click|type|key|scroll)\b\s*([^\]]*?)\s*\]\]/gi;

function parseStep(verb, rest) {
  verb = verb.toLowerCase().replace(' ', '-');
  if (verb.endsWith('click')) {
    const [x, y] = (rest.match(/-?\d+(?:\.\d+)?/g) || []).map(Number);
    if (!(x >= 0 && x <= 1000 && y >= 0 && y <= 1000)) return null;
    return { kind: 'click', x, y, count: verb === 'double-click' ? 2 : 1, right: verb === 'right-click' };
  }
  if (verb === 'type') {
    const quoted = rest.match(/^["“'](.*)["”']$/s);
    const text = (quoted ? quoted[1] : rest).replace(/\\n/g, '\n');
    return text ? { kind: 'type', text } : null;
  }
  if (verb === 'key') {
    const combo = rest.replace(/["“”']/g, '').trim().toLowerCase();
    return /^[a-z0-9+\-=\[\];',./\\`⌘]+$/.test(combo) ? { kind: 'key', combo } : null;
  }
  const m = rest.match(/(up|down)?\s*(\d+)?/i);
  const lines = Math.min(30, Number(m?.[2] || 5));
  return { kind: 'scroll', amount: /up/i.test(m?.[1] || '') ? -lines : lines };
}

// Her reply without the steps, and the steps.
export function parseSteps(text) {
  const steps = [];
  const shown = String(text).replace(STEP, (_, verb, rest) => {
    const step = parseStep(verb, rest);
    if (step) steps.push(step);
    return '';
  }).replace(/[ \t]+$/gm, '').replace(/\n{3,}/g, '\n\n').trim();
  return { text: shown, steps };
}

const KEY_NAMES = { cmd: '⌘', command: '⌘', shift: '⇧', alt: '⌥', option: '⌥', ctrl: '⌃', control: '⌃',
  return: 'Return', enter: 'Return', tab: 'Tab', space: 'Space', escape: 'Esc', esc: 'Esc', delete: 'Delete' };

export function describe(step, index) {
  if (step.kind === 'click') return `${step.right ? 'Right-click' : step.count === 2 ? 'Double-click' : 'Click'} at ${index + 1}`;
  if (step.kind === 'type') return `Type “${step.text.length > 60 ? step.text.slice(0, 57) + '…' : step.text}”`;
  if (step.kind === 'key') return 'Press ' + step.combo.split('+').map((k) => KEY_NAMES[k] || k.toUpperCase()).join('');
  return `Scroll ${step.amount < 0 ? 'up' : 'down'} ${Math.abs(step.amount)}`;
}

// The card under her reply. run(step) takes one step and throws with a
// reason when it can't; done(labels) is called once every step has run.
export function offerSteps(container, shot, steps, { name, run, done }) {
  const card = document.createElement('div');
  card.className = 'screen-steps';
  const figure = document.createElement('div');
  figure.className = 'screen-shot';
  const image = document.createElement('img');
  image.src = shot.url;
  image.alt = 'Your screen when she looked';
  figure.append(image);
  steps.forEach((step, index) => {
    if (step.kind !== 'click') return;
    const dot = document.createElement('span');
    dot.className = 'screen-dot';
    dot.textContent = String(index + 1);
    dot.style.left = step.x / 10 + '%';
    dot.style.top = step.y / 10 + '%';
    figure.append(dot);
  });
  const list = document.createElement('ol');
  const items = steps.map((step, index) => {
    const item = document.createElement('li');
    item.textContent = describe(step, index);
    list.append(item);
    return item;
  });
  const note = document.createElement('p');
  note.className = 'screen-note';
  note.textContent = `${name} wants to do this on your screen. Nothing happens until you say so.`;
  const actions = document.createElement('div');
  actions.className = 'screen-actions';
  const one = Object.assign(document.createElement('button'), { type: 'button', className: 'primary', textContent: 'Do it' });
  const all = Object.assign(document.createElement('button'), { type: 'button', className: 'quiet', textContent: 'Do them all' });
  const stop = Object.assign(document.createElement('button'), { type: 'button', className: 'quiet', textContent: 'Stop' });
  actions.append(one, ...(steps.length > 1 ? [all] : []), stop);
  card.append(figure, list, note, actions);
  container.append(card);

  let next = 0, running = false;
  const finish = (text) => { note.textContent = text; actions.remove(); };
  async function go(count) {
    if (running) return;
    running = true;
    one.disabled = all.disabled = true;
    try {
      for (let i = 0; i < count && next < steps.length; i++, next++) {
        items[next].classList.add('running');
        await run(steps[next]);
        items[next].classList.replace('running', 'done');
        if (i + 1 < count) await new Promise((r) => setTimeout(r, 350));
      }
    } catch (error) {
      items[next]?.classList.remove('running');
      note.textContent = String(error?.message || error);
      running = false;
      one.disabled = all.disabled = false;
      return;
    }
    running = false;
    one.disabled = all.disabled = false;
    if (next >= steps.length) {
      finish('Done. She’s having another look.');
      done(steps.map(describe));
    }
  }
  one.onclick = () => go(1);
  all.onclick = () => go(steps.length);
  stop.onclick = () => finish('Stopped. Nothing else will happen.');
  return card;
}

// How different two screenshots look, 0..1, from 32×20 grey thumbnails:
// a glance is skipped when nothing much has changed since the last one.
export async function thumb(url) {
  const image = new Image();
  image.src = url;
  await image.decode();
  const canvas = document.createElement('canvas');
  canvas.width = 32; canvas.height = 20;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  context.drawImage(image, 0, 0, 32, 20);
  const pixels = context.getImageData(0, 0, 32, 20).data;
  const grey = new Float32Array(640);
  for (let i = 0; i < 640; i++) grey[i] = (pixels[i * 4] + pixels[i * 4 + 1] + pixels[i * 4 + 2]) / 765;
  return grey;
}

export function difference(a, b) {
  if (!a || !b) return 1;
  let sum = 0;
  for (let i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
  return sum / a.length;
}

// The words for a glance: hers to say something about, or nothing.
export const glancePrompt = '(You are sitting on top of one of their windows and glance at their screen; ' +
  'it is attached. If something there is worth a word to them — what they are up to, something funny, a ' +
  'gentle nudge — say one short line, as yourself. If not, reply with just "…".)';

// What to show and say from a glance reply: nothing for "…".
export function glanceLine(reply) {
  const line = String(reply || '').replace(/\*[^*]*\*/g, '').replace(/\s+/g, ' ').trim();
  return /^[.…\s]*$/.test(line) ? '' : line;
}
