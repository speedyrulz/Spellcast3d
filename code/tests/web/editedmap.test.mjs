// The same map painted in two windows, and a map edited in another program, on a stand-in graphics card and a stand-in
// hub that keeps each map's pixels and its version as the real one does. First that no stroke is lost: two windows'
// strokes both end up in the file, in every order, with undo between them and with answers that got lost. Then the
// PNG reader (every kind of PNG, byte for byte), what a picture does to a map, and the words the artist reads.
//   node --test code/tests/web/editedmap.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { mapAnswer, pngFile, versionOf } from './png_file.mjs';
import { standInViewer, strokeAt } from './standin_card.mjs';

// ---- a page, as far as the buttons, toasts and dialogs use one ----
class FakeNode {}
class FakeEl extends FakeNode {
  constructor(tag) {
    super();
    Object.assign(this, { tagName: tag.toUpperCase(), children: [], attrs: {}, listeners: {}, style: {}, dataset: {}, className: '', hidden: false });
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
  }
  setAttribute(k, v) { this.attrs[k] = v; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  removeEventListener() {}
  fire(type) { for (const fn of this.listeners[type] || []) fn({ type, target: this, preventDefault() {} }); }
  click() { clicks.push(this); this.fire('click'); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  remove() {}
  focus() { focused = this; }
  querySelector() { return null; }
  querySelectorAll(what) { return this.all((e) => e.tagName === 'BUTTON' && (!what.endsWith('.btn') || /(^| )btn( |$)/.test(e.className))); }
  showModal() { this.open = true; dialogs.push(this); }
  close() { this.open = false; this.fire('close'); }
  get firstChild() { return this.children[0]; }
  get textContent() { return this.children.map((c) => (typeof c === 'string' ? c : c.textContent)).join(''); }
  set textContent(v) { this.children = [String(v)]; }
  all(pick) { return [...(pick(this) ? [this] : []), ...this.children.flatMap((c) => (c instanceof FakeEl ? c.all(pick) : []))]; }
}
class FakeTemplate extends FakeEl {
  set innerHTML(html) { this.html = html; }
  get content() { return { firstChild: new FakeEl('svg') }; }
}
const clicks = [];
let focused = null;
const dialogs = [];
const toasts = [];
console.warn = () => {};            // (each refusal here is one asked for)
globalThis.Node = FakeNode;
globalThis.addEventListener ??= () => {};
globalThis.document = {
  addEventListener() {}, removeEventListener() {}, querySelector: () => null, body: new FakeEl('body'),
  getElementById: () => ({ children: [], append: (el) => toasts.push(el.children[1].textContent) }),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (_ns, tag) => new FakeEl(tag),
};

// The toasts' ends and the save a moment after a stroke wait a second or more: here they never come (save() asks).
const realTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...rest) => (ms >= 1000 ? 0 : realTimeout(fn, ms, ...rest));

const load = (path) => import(new URL(`../../spellcast/static/js/${path}`, import.meta.url));
const { createPainter } = await load('paint3d.js');
const { createSaver, mapOfBake } = await load('stages/paintbar.js');
const { saveHandPaint } = await load('stages/maskbar.js');
const { paintedMap } = await load('stages/paintstroke.js');
const { decodePng, pngHeader } = await load('pngread.js');
const { changedTiles, cut, paintedOn, pictureOnto, takeTheirs } = await load('stages/mapmerge.js');
const { editedMap, loadedWords, whyNot } = await load('stages/editedmap.js');
const TEX = 64;
const BAKE = { project: 'Demo', propId: 'p_1', glb: 'projection/bake_001/projection.glb' };

// ---- two windows and a hub ------------------------------------------------------------------------------------------

/** A hub with the maps of one bake, as standInModel's files hold them: GET and PUT .../projection/paint. */
function standInHub() {
  const { picture, orm, normal } = standInViewer(TEX);
  const hub = {
    maps: { basecolor: picture.slice(), orm: orm.slice(), normal: normal.slice() },
    puts: [], gets: 0,
    then: [],            // what becomes of the next saves: 'lost' (saved, no answer), 'dead' (never came), a status, null (well)
  };
  globalThis.fetch = async (path, init = {}) => {
    const query = new URL(path, 'http://hub').searchParams;
    const kind = query.get('map');
    if (init.method !== 'PUT') {
      hub.gets++;
      if (hub.unreadable) throw new TypeError('no network');
      return mapAnswer(hub.maps[kind]);
    }
    hub.puts.push(kind);
    hub.before?.();
    const fate = hub.then.shift();
    if (fate === 'dead') throw new TypeError('no network');
    const reply = (status, body, headers = {}) => ({ status, headers: new Headers(headers), text: async () => JSON.stringify(body) });
    if (typeof fate === 'number') return reply(fate, { detail: `refused with ${fate}` });
    if (query.get('version') !== versionOf(hub.maps[kind])) return reply(409, { detail: 'painted elsewhere', code: 'painted_elsewhere' });
    hub.maps[kind] = init.body.slice();
    if (fate === 'lost') throw new TypeError('no network');
    return reply(200, null, { 'X-Map-Version': versionOf(hub.maps[kind]) });
  };
  return hub;
}

/** One window showing the bake as loaded: {stroke(rect, colour), undo(), save(), rgb(x, y): on its model}. */
function openWindow() {
  const { viewer, renderer } = standInViewer(TEX);
  let colour = '#102030';
  const ui = {
    view: 'basecolor', tool: () => 'marker', target: () => paintedMap(ui.view), size: () => 20, colour: () => colour,
    bySize: () => false, byFade: () => false, pressure: () => null, strokeStart() {}, strokeEnd() {}, changed() {}, source() {},
    picked() {}, refused() {}, lost() {}, restored() {},
  };
  const painter = createPainter(viewer, ui);
  const s = painter.session();
  const saver = createSaver({ ...BAKE, session: s });
  return {
    s, saver, ui, renderer,
    stroke(rect, hex) {
      colour = hex;
      strokeAt(viewer, { w: 4, h: 4, ...rect });
      saver.schedule();
    },
    undo() {
      assert.ok(s.undo());
      saver.schedule();
    },
    redo() {
      assert.ok(s.redo());
      saver.schedule();
    },
    save: () => saver.flush(),
    shown: (layer = 'base') => renderer.bytes(s.layer(layer).texture),
  };
}
/** A window of Omni-Texture's, which saves patches, on the map view `view`: {s, saver, layer, stroke(rect)}. */
function openWindowOn(viewer, view) {
  const colour = { basecolor: RED, normal: '#30c0e0' }[view] || '#404040';
  const ui = {
    patches: true, view, tool: () => 'marker', target: () => paintedMap(view), size: () => 20, colour: () => colour,
    bySize: () => false, byFade: () => false, pressure: () => null, strokeStart() {}, strokeEnd() {}, changed() {}, source() {},
    picked() {}, refused() {}, lost() {}, restored() {},
  };
  const s = createPainter(viewer, ui).session();
  const saver = createSaver({ ...BAKE, glb: 'omnitexture/ot_001/omnitexture.glb', session: s, save: saveHandPaint });
  const stroke = (rect) => {
    strokeAt(viewer, { w: 4, h: 4, ...rect });
    saver.schedule();
  };
  return { s, saver, layer: paintedMap(view).layer, stroke };
}
const rgb = (map, x, y) => [...map.subarray((y * TEX + x) * 4, (y * TEX + x) * 4 + 3)];
const A = { x: 8, y: 8 };
const B = { x: 30, y: 30 };
const RED = '#ff0000';
const BLUE = '#0000ff';
const settled = (hub, one, layer = 'base', kind = 'basecolor') => {
  assert.deepEqual([...one.shown(layer)], [...hub.maps[kind]], 'the model shows what the file holds');
  assert.deepEqual(one.s.unsaved(), []);
};

test('painted in one window, then in an older one: both strokes are in the file and on the model, and it is said once', async () => {
  const hub = standInHub();
  const [a, b] = [openWindow(), openWindow()];
  a.stroke(A, RED);
  await a.save();
  toasts.length = 0;
  b.stroke(B, BLUE);
  await b.save();
  assert.deepEqual([rgb(hub.maps.basecolor, 9, 9), rgb(hub.maps.basecolor, 31, 31)], [[255, 0, 0], [0, 0, 255]]);
  settled(hub, b);
  assert.deepEqual(toasts, ['Another window painted on this map too: the model has both paintings now. Ctrl+Z starts afresh from here.']);
  assert.equal(b.s.history.canUndo, false, 'no step brings the older map back');
  // The first window is the older one now, and paints on: refused once, then saved with everything.
  hub.puts.length = 0;
  a.stroke({ x: 50, y: 50 }, RED);
  await a.save();
  assert.equal(hub.puts.length, 2);
  assert.deepEqual([rgb(hub.maps.basecolor, 31, 31), rgb(hub.maps.basecolor, 51, 51)], [[0, 0, 255], [255, 0, 0]]);
  settled(hub, a);
  // Nobody else painted since: no question, no toast, and Ctrl+Z works.
  toasts.length = hub.puts.length = 0;
  const { gets } = hub;
  a.stroke({ x: 20, y: 50 }, BLUE);
  await a.save();
  a.undo();
  await a.save();
  assert.deepEqual([hub.puts.length, hub.gets - gets, toasts.length], [2, 0, 0]);
  assert.notDeepEqual(rgb(hub.maps.basecolor, 21, 51), [0, 0, 255]);
  settled(hub, a);
});

test('where both painted the same spot the newer save shows, and the artist is told', async () => {
  const hub = standInHub();
  const [a, b] = [openWindow(), openWindow()];
  a.stroke({ x: 8, y: 8, w: 8 }, RED);
  await a.save();
  toasts.length = 0;
  b.stroke(A, BLUE);
  await b.save();
  assert.deepEqual([rgb(hub.maps.basecolor, 9, 9), rgb(hub.maps.basecolor, 14, 9)], [[0, 0, 255], [255, 0, 0]]);
  assert.match(toasts[0], /Where both painted the same spot, yours shows\./);
});

test('Ctrl+Z in one window after another one painted takes back its own stroke alone', async () => {
  const hub = standInHub();
  const b = openWindow();
  const own = hub.maps.basecolor.slice();
  b.stroke(B, BLUE);
  await b.save();
  const late = openWindow();          // (as loaded before that)
  late.stroke(A, RED);
  late.stroke({ x: 32, y: 30, w: 6 }, RED);       // over half of B's stroke
  await late.save();
  toasts.length = 0;
  b.undo();
  await b.save();
  assert.deepEqual(rgb(hub.maps.basecolor, 9, 9), [255, 0, 0], 'the other window\'s stroke stays');
  assert.deepEqual(rgb(hub.maps.basecolor, 30, 30), rgb(own, 30, 30), 'its own is gone');
  assert.deepEqual(rgb(hub.maps.basecolor, 33, 31), [255, 0, 0], 'where the other painted over it, that stays');
  assert.match(toasts[0], /Where you took back a stroke the other window had painted over, its painting stays\./);
  assert.doesNotMatch(toasts[0], /yours shows/);
  settled(hub, b);
});

test('only what an undo put back yields to the other window: a stroke painted after it, or brought back, stays', async () => {
  const GREEN = '#00ff00';
  const start = async () => {
    const hub = standInHub();
    const [a, b] = [openWindow(), openWindow()];
    a.stroke(A, RED);
    await a.save();
    toasts.length = 0;
    return { hub, a, b };
  };
  const greenStays = (hub, b) => {
    assert.deepEqual(rgb(hub.maps.basecolor, 9, 9), [0, 255, 0]);
    assert.match(toasts[0], /Where both painted the same spot, yours shows\./);
    assert.doesNotMatch(toasts[0], /took back/);
    settled(hub, b);
  };
  {                                    // a stroke elsewhere taken back before it was ever saved
    const { hub, b } = await start();
    b.stroke(B, BLUE);
    b.undo();
    b.stroke(A, GREEN);
    await b.save();
    greenStays(hub, b);
  }
  {                                    // ... and brought back again
    const { hub, b } = await start();
    b.stroke(B, BLUE);
    b.undo();
    assert.ok(b.s.redo());
    b.stroke(A, GREEN);
    await b.save();
    greenStays(hub, b);
    assert.deepEqual(rgb(hub.maps.basecolor, 31, 31), [0, 0, 255]);
  }
  {                                    // ... on the very spot the other one painted: no conflict, nothing was painted here
    const { hub, b } = await start();
    b.stroke({ x: 8, y: 8, w: 8 }, BLUE);
    b.undo();
    await b.save();
    assert.deepEqual(rgb(hub.maps.basecolor, 9, 9), [255, 0, 0]);
    assert.equal(toasts[0], 'Another window painted on this map too: the model has both paintings now. Ctrl+Z starts afresh from here.');
    settled(hub, b);
  }
  // Both at once: a saved stroke taken back under one half of the other window's, painted over under the other half.
  const hub = standInHub();
  const b = openWindow();
  const own = hub.maps.basecolor.slice();
  b.stroke({ x: 8, y: 8, w: 12 }, BLUE);
  await b.save();
  const late = openWindow();
  late.stroke({ x: 8, y: 8, w: 8 }, RED);
  await late.save();
  toasts.length = 0;
  b.undo();
  b.stroke({ x: 8, y: 8, w: 4 }, GREEN);
  await b.save();
  assert.deepEqual([9, 13, 17].map((x) => rgb(hub.maps.basecolor, x, 9)), [[0, 255, 0], [255, 0, 0], rgb(own, 17, 9)]);
  assert.match(toasts[0], /yours shows\. Where you took back a stroke/);
  settled(hub, b);
  // Taken back and brought back: the stroke is painting again.
  b.stroke(B, BLUE);
  await b.save();
  const later = openWindow();
  later.stroke(B, RED);
  await later.save();
  b.undo();
  assert.ok(b.s.redo());
  b.saver.schedule();
  await b.save();
  assert.deepEqual(rgb(hub.maps.basecolor, 31, 31), [255, 0, 0], 'the same as when it was saved: only the other one changed it since');
  settled(hub, b);
});

test('two windows on two different maps are no conflict: nobody is told, each map has its own version', async () => {
  const hub = standInHub();
  const [a, b] = [openWindow(), openWindow()];
  b.ui.view = 'roughness';
  a.stroke(A, RED);
  b.stroke(A, '#404040');
  toasts.length = 0;
  await a.save();
  await b.save();
  assert.deepEqual([hub.puts, toasts], [['basecolor', 'orm'], []]);
  assert.deepEqual([rgb(hub.maps.basecolor, 9, 9), hub.maps.orm[(9 * TEX + 9) * 4 + 1]], [[255, 0, 0], 0x40]);
  assert.equal(b.s.history.canUndo, true);
});

test('saved, but the answer got lost: the next save takes its own strokes for its own, not for another window\'s', async () => {
  const hub = standInHub();
  const a = openWindow();
  hub.then = ['lost'];
  a.stroke(A, RED);
  toasts.length = 0;
  await a.save();
  assert.match(toasts[0], /Can't reach Spellcast3D/);
  assert.deepEqual(a.s.unsaved(), ['base'], 'as far as it knows');
  toasts.length = 0;
  a.stroke(B, BLUE);
  await a.save();
  assert.deepEqual([rgb(hub.maps.basecolor, 9, 9), rgb(hub.maps.basecolor, 31, 31)], [[255, 0, 0], [0, 0, 255]]);
  assert.deepEqual(toasts, [], 'nobody else painted');
  assert.equal(a.s.history.canUndo, true, 'and Ctrl+Z is still there');
  settled(hub, a);
  // Lost again, and taken back before the next try: the stroke goes out of the file too.
  const was = hub.maps.basecolor.slice();
  hub.then = ['lost'];
  a.stroke({ x: 50, y: 8 }, RED);
  await a.save();
  a.undo();
  await a.save();
  assert.deepEqual([...hub.maps.basecolor], [...was]);
  settled(hub, a);
  // Lost, and another window painted before the next try: both are in.
  hub.then = ['lost'];
  a.stroke({ x: 50, y: 20 }, RED);
  await a.save();
  const b = openWindow();
  b.stroke({ x: 8, y: 50 }, BLUE);
  await b.save();
  toasts.length = 0;
  a.stroke({ x: 50, y: 40 }, RED);
  await a.save();
  for (const [x, y, colour] of [[51, 21, [255, 0, 0]], [9, 51, [0, 0, 255]], [51, 41, [255, 0, 0]]]) assert.deepEqual(rgb(hub.maps.basecolor, x, y), colour);
  assert.equal(toasts.length, 1);
  settled(hub, a);
});

test('a stroke brought back after the save that took it out got no answer is painted again, over another window\'s', async () => {
  const hub = standInHub();
  const [a, b] = [openWindow(), openWindow()];
  b.stroke(A, BLUE);
  await b.save();
  b.undo();
  hub.then = ['lost'];
  await b.save();
  a.stroke(A, RED);
  await a.save();
  assert.deepEqual(rgb(hub.maps.basecolor, 9, 9), [255, 0, 0]);
  b.redo();
  await b.save();
  assert.deepEqual(rgb(hub.maps.basecolor, 9, 9), [0, 0, 255]);
  settled(hub, b);
});

test('a stroke taken back, brought back and taken back again before the save yields to the other window\'s', async () => {
  const hub = standInHub();
  const [a, b] = [openWindow(), openWindow()];
  b.stroke(A, BLUE);
  await b.save();
  b.undo();
  b.redo();
  b.undo();
  a.stroke(A, RED);
  await a.save();
  await b.save();
  assert.deepEqual(rgb(hub.maps.basecolor, 9, 9), [255, 0, 0]);
  settled(hub, b);
});

test('a save refused before the other window\'s painting was taken in is not looked for in the file after it', async () => {
  const hub = standInHub();
  const own = hub.maps.basecolor.slice();
  const [a, b] = [openWindow(), openWindow()];
  const spot = { x: 10, y: 8 };
  a.stroke(spot, RED);
  const picture = b.shown().slice();
  for (let y = 30; y < 34; y++) for (let x = 30; x < 34; x++) picture.set([0, 0, 255], (y * TEX + x) * 4);
  await b.s.putPicture(paintedMap('basecolor'), picture, {});
  b.saver.schedule();
  hub.then = [500];
  await b.save();
  await a.save();
  b.stroke(spot, BLUE);
  b.undo();
  a.undo();
  hub.then = ['dead'];
  await b.save();
  hub.then = [];
  a.stroke(B, RED);
  await a.save();
  await b.save();
  assert.deepEqual(rgb(hub.maps.basecolor, 11, 9), rgb(own, 11, 9), 'the stroke taken back stays away');
  settled(hub, b);
});

test('while no save gets through, what undos put back is kept up to a limit', async () => {
  standInHub();
  const a = openWindow();
  a.stroke(A, RED);
  a.s.history.newest.bytes = 100 * 1024 * 1024;           // (as a big one at 4096 px)
  for (let i = 0; i < 6; i++) {
    a.undo();
    a.redo();
  }
  assert.equal(a.s.back.base.length, 0, 'brought back: nothing is taken back');
  a.stroke(B, RED);
  a.s.history.newest.bytes = 100 * 1024 * 1024;
  a.undo();
  a.undo();
  assert.equal(a.s.back.base.length, 1);
});

test('a save that never came to the hub is sent again whole, and a hub error is no other window', async () => {
  const hub = standInHub();
  const a = openWindow();
  for (const fate of ['dead', 500, 504]) {
    hub.then = [fate];
    a.stroke({ x: 8 + hub.puts.length * 6, y: 8 }, RED);
    await a.save();
    assert.deepEqual(a.s.unsaved(), ['base'], String(fate));
    toasts.length = 0;
    await a.save();
    assert.deepEqual(toasts, []);
    settled(hub, a);
  }
});

test('the map cannot be read, or another window is always faster: nothing is sent over it, the strokes stay, and it is said', async () => {
  const hub = standInHub();
  const a = openWindow();
  const file = hub.maps.basecolor.slice();
  hub.unreadable = true;
  a.stroke(A, RED);
  toasts.length = 0;
  await a.save();
  assert.deepEqual([hub.puts.length, a.s.unsaved(), toasts.length], [0, ['base'], 1]);
  assert.deepEqual([rgb(a.shown(), 9, 9), [...hub.maps.basecolor]], [[255, 0, 0], [...file]]);
  hub.unreadable = false;
  let n = 0;
  hub.before = () => { hub.maps.basecolor[0] = ++n; };
  toasts.length = 0;
  await a.save();
  assert.deepEqual(a.s.unsaved(), ['base']);
  assert.match(toasts.at(-1), /^Another window keeps painting on this map, so what you painted here is not saved yet/);
  assert.deepEqual([rgb(a.shown(), 9, 9), rgb(hub.maps.basecolor, 9, 9)], [[255, 0, 0], rgb(file, 9, 9)]);
  hub.before = null;
  await a.save();                     // (as with the next stroke)
  assert.deepEqual([hub.maps.basecolor[0], rgb(hub.maps.basecolor, 9, 9)], [n, [255, 0, 0]]);
  settled(hub, a);
});

test('a stroke made while the other window\'s painting is taken in stays, and is saved after it', async () => {
  const hub = standInHub();
  const [a, b] = [openWindow(), openWindow()];
  a.stroke(A, RED);
  await a.save();
  b.stroke(B, BLUE);
  let go;
  b.renderer.slowRead = new Promise((resolve) => { go = resolve; });
  const saving = b.save();
  await new Promise((resolve) => setTimeout(resolve, 20));
  b.stroke({ x: 50, y: 50 }, BLUE);
  b.renderer.slowRead = null;
  go();
  await saving;
  await b.save();
  for (const [x, y, colour] of [[9, 9, [255, 0, 0]], [31, 31, [0, 0, 255]], [51, 51, [0, 0, 255]]]) assert.deepEqual(rgb(hub.maps.basecolor, x, y), colour);
  settled(hub, b);
});

// ---- two states of a map put together ---------------------------------------------------------------------------------

const px = (...list) => Uint8Array.from(list.flatMap((v) => (Array.isArray(v) ? v : [v, v, v, 255])));

test('takeTheirs: a texel is of whoever changed it; both: here, or theirs where a stroke was taken back; alpha is the file\'s', () => {
  const from = px(1, 1, 1, 1, 1);
  const theirs = px(1, 2, 1, 2, 2);
  const now = () => px(1, 1, 3, 3, 2);
  const mine = now();
  assert.deepEqual(takeTheirs(mine, [from], theirs), { theirs: 3, both: 1, back: 0, mine: 2 });
  assert.deepEqual([...mine], [...px(1, 2, 3, 3, 2)]);
  const undone = now();
  assert.deepEqual(takeTheirs(undone, [from], theirs, Uint8Array.of(0, 0, 1, 1, 1)), { theirs: 3, both: 0, back: 1, mine: 1 });
  assert.deepEqual([...undone], [...px(1, 2, 3, 2, 2)]);
  const alpha = px(1);
  assert.deepEqual(takeTheirs(alpha, [px(1)], px([1, 1, 1, 7])), { theirs: 0, both: 0, back: 0, mine: 0 });
  assert.equal(alpha[3], 7);
  assert.deepEqual(paintedOn(theirs, [from, px(1, 2, 1, 2, 9)]).map((map) => map[16]), [9], 'the closest one');
});

test('tiles and cuts of a map whose rows run the other way than the texture\'s', () => {
  const a = new Uint8Array(4 * 4 * 4);
  const b = a.slice();
  b[4 * (0 * 4 + 3)] = 9;                              // the file's first row, last column
  assert.deepEqual([...changedTiles(a, b, 4, 2)], [0, 1, 0, 0]);
  assert.deepEqual([...changedTiles(a, b, 4, 2, true)], [0, 0, 0, 1]);
  assert.equal(cut(b, 4, { x: 2, y: 0, w: 2, h: 2 })[4], 9);
  assert.equal(cut(b, 4, { x: 2, y: 2, w: 2, h: 2 }, true)[8 + 4], 9, 'its last row there');
});

// ---- PNG files -----------------------------------------------------------------------------------------------------------

test('every kind of PNG up to 8 bits is read to its very bytes, whatever its filters, its parts or a profile in it', async () => {
  const [width, height] = [13, 11];
  const noise = (n, most) => Array.from({ length: width * height * n }, (_, i) => (i * 7919 + (i >> 3) * 31) % (most + 1));
  const palette = Array.from({ length: 256 * 3 }, (_, i) => (i * 37) % 256);
  const read = async (options) => [...(await decodePng(pngFile({ width, height, ...options }))).data];
  const from = (samples, n, texel) => {
    const out = [];
    for (let i = 0; i < width * height; i++) out.push(...texel(samples.slice(i * n, i * n + n)));
    return out;
  };
  // sRGB off, a gamma of 1.0 and a colour profile: a browser that minds them changes the picture.
  const chunks = [['gAMA', [0, 1, 0x86, 0xa0]], ['iCCP', [...Buffer.from('odd\0\0'), 1, 2, 3]]];
  for (const interlaced of [false, true]) {
    for (const filter of [0, 1, 2, 3, 4, null]) {
      const rgba = noise(4, 255);                      // (alpha 0 among them, with a colour under it)
      assert.deepEqual(await read({ samples: rgba, filter, interlaced, chunks }), rgba, `filter ${filter}, interlaced ${interlaced}`);
    }
    const rgb3 = noise(3, 255);
    assert.deepEqual(await read({ samples: rgb3, type: 2, interlaced, chunks }), from(rgb3, 3, (c) => [...c, 255]));
    const greyAlpha = noise(2, 255);
    assert.deepEqual(await read({ samples: greyAlpha, type: 4, interlaced }), from(greyAlpha, 2, ([g, a]) => [g, g, g, a]));
    for (const depth of [1, 2, 4, 8]) {
      const most = 2 ** depth - 1;
      const values = noise(1, most);
      assert.deepEqual(await read({ samples: values, type: 0, depth, interlaced }),
        from(values, 1, ([v]) => [...Array(3).fill((v * 255) / most), 255]), `grey, ${depth} bits`);
      assert.deepEqual(await read({ samples: values, type: 3, depth, interlaced, chunks: [['PLTE', palette], ['tRNS', [5]]] }),
        from(values, 1, ([v]) => [...palette.slice(v * 3, v * 3 + 3), v ? 255 : 5]), `palette, ${depth} bits`);
    }
  }
  const keyed = await read({ samples: from(noise(1, 255), 1, () => [1, 2, 3]), type: 2, chunks: [['tRNS', [0, 1, 0, 2, 0, 3]]] });
  assert.deepEqual(keyed.slice(0, 4), [1, 2, 3, 0], 'the one transparent colour keeps its colour');
});

test('a PNG cut off, damaged or lying about its size is refused, never read half', async () => {
  const good = pngFile({ width: 8, height: 8, samples: Array(256).fill(9) });
  assert.deepEqual(pngHeader(good), { width: 8, height: 8, depth: 8, type: 6, interlaced: false });
  const bigger = good.slice();
  bigger[19] = 9;
  for (const bad of [good.subarray(0, good.length - 30), good.subarray(0, 40), bigger]) await assert.rejects(decodePng(bad), /damaged or cut off/);
  await assert.rejects(decodePng(new Uint8Array(100)), /not a PNG/);
  await assert.rejects(decodePng(pngFile({ width: 2, height: 2, samples: Array(4).fill(9), type: 0, depth: 16 })), /16 bits/);
});

// ---- a picture onto a map ----------------------------------------------------------------------------------------------

test('a picture\'s refusal is read from its first bytes: format, both sizes, 16 bits', () => {
  const head = (options) => pngFile({ width: 64, height: 64, samples: Array(64 * 64 * 4).fill(0), ...options });
  assert.equal(whyNot(head(), 64), '');
  assert.equal(whyNot(head(), 128), 'it is 64 x 64 pixels, and this map is 128 x 128. Save it at 128 x 128, with nothing moved, and load it again.');
  assert.match(whyNot(head({ depth: 16 }), 64), /^it has 16 bits a channel\./);
  assert.match(whyNot(Uint8Array.from([0xff, 0xd8, 0xff, 0xe0]), 64), /^it is a JPG file\. Save it as a PNG/);
  assert.match(whyNot(new Uint8Array(3), 64), /^it is not a PNG picture\./);
});

test('a colour picture replaces the colours, never the alpha, nor what lies under spots it leaves empty', () => {
  const now = px([1, 2, 3, 200], [4, 5, 6, 0], [7, 8, 9, 255], [7, 8, 9, 255]);
  const picture = px([9, 9, 1, 255], [10, 11, 12, 0], [0, 0, 0, 0], [255, 255, 255, 0]);
  const made = pictureOnto(now, picture, paintedMap('all'), px(255, 255, 0, 0));
  assert.deepEqual([...made.data], [9, 9, 1, 200, 10, 11, 12, 0, 7, 8, 9, 255, 7, 8, 9, 255]);
  assert.deepEqual([made.changed, made.used, made.usedChanged, made.turned], [2, 2, 2, false]);
});

test('a half transparent pixel is laid over the map as faintly as it is; as opaque as the map or more, it counts whole', () => {
  const now = px([100, 100, 100, 255], [100, 100, 100, 255], [100, 100, 100, 100], [100, 100, 100, 100], [100, 100, 100, 255]);
  const picture = px([200, 0, 100, 51], [200, 0, 100, 255], [200, 0, 100, 50], [200, 0, 100, 180], [200, 0, 100, 0]);
  const made = pictureOnto(now, picture, paintedMap('all'), new Uint8Array(20));
  assert.deepEqual([...made.data], [120, 80, 100, 255, 200, 0, 100, 255, 150, 50, 100, 100, 200, 0, 100, 100, 100, 100, 100, 255]);
  assert.equal(made.alpha, true);
  const same = pictureOnto(now, now, paintedMap('all'), new Uint8Array(20));
  assert.deepEqual([same.changed, same.alpha], [0, false], 'the map itself changes nothing');
  // What an empty pixel is filled with says nothing about grey or coloured.
  const grey = pictureOnto(now, px(90, 90, 90, 90, [9, 200, 30, 0]), paintedMap('ao'), new Uint8Array(20));
  assert.deepEqual([grey.refused, grey.changed, grey.data[16]], [undefined, 4, 100]);
  assert.match(loadedWords('x.png', 'normal', { changed: 0, alpha: true }), /only where it is transparent, and a map’s transparency can’t be changed/);
});

test('a grey map takes a grey picture into its own channel, and refuses colours', () => {
  const now = px([1, 2, 3, 255], [4, 5, 6, 255]);
  const none = new Uint8Array(8);
  for (const [name, expected] of [['ao', [90, 2, 3]], ['roughness', [1, 90, 3]], ['metallic', [1, 2, 90]]]) {
    assert.deepEqual([...pictureOnto(now, px(90, 6), paintedMap(name), none).data.subarray(0, 3)], expected, name);
  }
  assert.deepEqual(pictureOnto(now, px(90, [6, 7, 6, 255]), paintedMap('ao'), none), { refused: 'coloured' });
  assert.deepEqual(pictureOnto(now, px(90, 6), paintedMap('normal'), none), { refused: 'grey' });
});

test('a normal map is turned over only when it clearly fits that way alone; where that can\'t be told it says what to do', () => {
  const SIDE = 32;
  const map = (green) => px(...Array.from({ length: SIDE * SIDE }, (_, i) => [120, green(i % SIDE, Math.floor(i / SIDE)), 240, 255]));
  const over = (data) => data.map((v, i) => (i % 4 === 1 ? 255 - v : v));
  const onto = (now, picture) => pictureOnto(now, picture, paintedMap('normal'), new Uint8Array(now.length));
  const bumpy = map((x) => 128 + Math.round(90 * Math.sin(x)));
  const edited = bumpy.map((v, i) => (i % 4 === 1 && i % 160 === 1 ? 60 : v));
  const turned = onto(bumpy, over(edited));
  assert.deepEqual([turned.turned, turned.unsure, [...turned.data]], [true, false, [...edited]]);
  const asIs = onto(bumpy, edited);
  assert.deepEqual([asIs.turned, asIs.unsure, [...asIs.data]], [false, false, [...edited]]);
  assert.equal(onto(bumpy, bumpy).changed, 0);
  // Flat, nearly flat, or another map altogether: nothing to go by, so it stays as it is.
  const other = map((x, y) => 128 + Math.round(70 * Math.cos(y * 1.7)));
  for (const now of [map(() => 128), map((x, y) => 126 + ((x + y) % 4)), bumpy]) {
    for (const picture of [other, over(other)]) {
      const made = onto(now, picture);
      assert.deepEqual([made.turned, made.unsure, [...made.data]], [false, true, [...picture]]);
    }
  }
  const words = { changed: 1, used: 10, usedChanged: 1 };
  assert.match(loadedWords('n.png', 'normal', { ...words, unsure: true }), /If bumps look like dents, turn over the picture’s green channel/);
  assert.doesNotMatch(loadedWords('n.png', 'normal', words), /dents/);
});

// ---- the buttons ---------------------------------------------------------------------------------------------------------

/** The two buttons on a window's model (the paint bar played by what they use of it). */
function buttons(one) {
  let bound = one.s;
  const paint = {
    el: { hidden: false }, target: () => paintedMap(one.ui.view), session: () => bound, unsaved: () => one.s.unsaved().length > 0,
    refresh: one.saver.refresh, changed: () => one.saver.schedule(), flush: one.save, painting: () => false, why: () => '',
    unsavedWhy: () => one.saver.why, filed: (layer) => mapOfBake(BAKE, layer === 'base' ? 'basecolor' : layer),
  };
  const prop = { name: 'Barrel: old', projection: { maps: [...['basecolor', 'roughness', 'ao'].map(
    (id) => ({ id, path: `projection/bake_001/maps/${id}.png` }))] } };
  const made = editedMap({ paint, prop: () => prop, url: (path) => `/files/Demo/${path}` });
  return { ...made, paint, gone: () => { bound = null; } };
}
const fileFrom = (name, bytes) => Object.assign(new Blob([bytes]), { name });
const pngOf = (data, more = {}) => pngFile({ width: TEX, height: TEX, samples: data, ...more });

test('an edited map goes on over both windows\' strokes, is saved like one, and Ctrl+Z and Ctrl+Y take it back and bring it again', async () => {
  const hub = standInHub();
  const [a, b] = [openWindow(), openWindow()];
  a.stroke(A, RED);
  await a.save();
  b.stroke(B, BLUE);                                   // not saved yet
  const bar = buttons(b);
  const edited = hub.maps.basecolor.map((v, i) => (i % 4 === 3 ? v : (v + 5) % 256));
  toasts.length = 0;
  await bar.load(fileFrom('barrel.png', pngOf(edited, { chunks: [['gAMA', [0, 1, 0x86, 0xa0]]] })));
  assert.deepEqual(toasts, ['Your edited base colour map is on the model. Ctrl+Z takes it back. Another window had painted on this '
    + 'map too: that is under your picture now, and Ctrl+Z shows it. Almost all of it differs from the map before, so the whole map '
    + 'now counts as painted: a new bake keeps it instead of making this map anew.'], 'never that both paintings show');
  await b.save();
  assert.deepEqual([...hub.maps.basecolor], [...edited]);
  b.undo();
  await b.save();
  assert.deepEqual([rgb(hub.maps.basecolor, 9, 9), rgb(hub.maps.basecolor, 31, 31)], [[255, 0, 0], [0, 0, 255]], 'both strokes are under it');
  assert.ok(b.s.redo());
  b.saver.schedule();
  await b.save();
  assert.deepEqual([...hub.maps.basecolor], [...edited]);
  settled(hub, b);
  toasts.length = hub.puts.length = 0;
  await bar.load(fileFrom('barrel.png', pngOf(edited)));
  await b.save();
  assert.deepEqual([toasts, hub.puts], [['“barrel.png” is the same as the map on the model: nothing changed.'], []]);
});

test('a refused picture, a map that cannot be read and a model gone meanwhile change nothing', async () => {
  const hub = standInHub();
  const a = openWindow();
  const bar = buttons(a);
  const before = a.shown().slice();
  const noise = hub.maps.basecolor.map((v, i) => (i % 4 === 3 ? v : 255 - v));
  toasts.length = 0;
  await bar.load(fileFrom('photo.jpg', Uint8Array.from([0xff, 0xd8, 0xff, 0xe0])));
  await bar.load(fileFrom('small.png', pngFile({ width: 32, height: 32, samples: Array(4096).fill(1) })));
  a.ui.view = 'roughness';
  await bar.load(fileFrom('rough.png', pngOf(noise)));
  a.ui.view = 'basecolor';
  hub.unreadable = true;
  await bar.load(fileFrom('ok.png', pngOf(noise)));
  hub.unreadable = false;
  assert.deepEqual(toasts.map((words) => words.slice(0, 62)), [
    '“photo.jpg” was not loaded: it is a JPG file. Save it as a PNG', '“small.png” was not loaded: it is 32 x 32 pixels, and this map',
    '“rough.png” was not loaded: the roughness map is grey, and thi', '“ok.png” was not loaded: Can\'t reach Spellcast3D. Make sure it']);
  toasts.length = 0;
  let go;
  a.renderer.slowRead = new Promise((resolve) => { go = resolve; });
  const loading = bar.load(fileFrom('ok.png', pngOf(noise)));
  await new Promise((resolve) => setTimeout(resolve, 60));
  assert.equal(bar.el[1].disabled, true, 'one at a time');
  bar.gone();                                          // a bake was started, or another prop picked
  go();
  await loading;
  assert.deepEqual([[...a.shown()], a.s.unsaved(), hub.puts], [[...before], [], []]);
  assert.deepEqual(toasts, ['“ok.png” was not loaded: another model came on the screen, or a new bake began, before it was done. Try '
    + 'it again on the model you want.']);
  toasts.length = 0;
  await bar.load(fileFrom('ok.png', pngOf(noise)));    // (picked while the model went)
  assert.match(toasts[0], /^“ok\.png” was not loaded: another model/);
});

/** Presses `words` in the question that `asking` comes to -> the question's title and text. */
async function answer(asking, words) {
  for (let n = 0; n < 200 && !dialogs.at(-1)?.open; n++) await new Promise((resolve) => setTimeout(resolve, 5));
  assert.ok(dialogs.at(-1)?.open, 'a question is asked');
  const dialog = dialogs.at(-1);
  assert.equal(focused?.textContent, 'Cancel', 'Enter alone loses nothing');
  dialog.all((e) => e.tagName === 'BUTTON' && e.textContent === words)[0].click();
  await asking;
  return dialog.textContent;
}

/** The button is through with a click: it is switched off while it works, however long that takes. */
async function through(button) {
  do await new Promise((resolve) => setTimeout(resolve, 5)); while (button.disabled);
}

test('painted on since "Save this map", here or in another window: it is asked before the picture takes that painting', async () => {
  const hub = standInHub();
  const [a, b] = [openWindow(), openWindow()];
  const bar = buttons(b);
  const [save] = bar.el;
  save.click();
  await through(save);
  let picture = hub.maps.basecolor.map((v, i) => (i % 4 === 3 ? v : (v + 5) % 256));
  const load = () => bar.load(fileFrom('x.png', pngOf(picture)));
  a.stroke(A, RED);
  await a.save();
  toasts.length = 0;
  assert.match(await answer(load(), 'Cancel'), /painted on after “Save this map”, here or in another window/);
  assert.deepEqual(rgb(b.shown(), 9, 9), [255, 0, 0]);
  assert.deepEqual(toasts, ['Another window painted on this map too: the model has both paintings now.'], 'and they stay');
  toasts.length = 0;
  await answer(load(), 'Load it anyway');
  assert.deepEqual([...b.shown()], [...picture]);
  assert.equal(toasts.length, 1);
  assert.doesNotMatch(toasts[0], /both paintings/);
  // The picture edited on, and loaded over itself or over the map as it was given out: nothing is lost, no question.
  const asked = dialogs.length;
  picture = picture.map((v, i) => (i % 4 === 3 ? v : (v + 5) % 256));
  await load();
  assert.deepEqual([...b.shown()], [...picture]);
  // A stroke of this page's own since: asked, until it is taken back.
  b.stroke(B, BLUE);
  const last = picture;
  picture = picture.map((v, i) => (i % 4 === 3 ? v : (v + 5) % 256));
  assert.equal(dialogs.length, asked);
  await answer(load(), 'Cancel');
  assert.deepEqual(rgb(b.shown(), 31, 31), [0, 0, 255]);
  b.undo();
  assert.deepEqual([...b.shown()], [...last]);
  await load();
  assert.deepEqual([dialogs.length, [...b.shown()]], [asked + 1, [...picture]]);
});

test('a stroke on roughness is no painting on AO: a picture of the AO map saved before it is loaded without a question', async () => {
  const hub = standInHub();
  const a = openWindow();
  const bar = buttons(a);
  a.ui.view = 'ao';
  bar.sync();
  bar.el[0].click();
  await through(bar.el[0]);
  a.ui.view = 'roughness';
  a.stroke(A, '#404040');
  a.ui.view = 'ao';
  const asked = dialogs.length;
  await bar.load(fileFrom('ao.png', pngOf(px(...Array(TEX * TEX).fill(77)))));
  await a.save();
  assert.deepEqual([dialogs.length, rgb(hub.maps.orm, 9, 9).slice(0, 2)], [asked, [77, 0x40]]);
});

test('no memory for the way back: it is asked first; no leaves the map, yes loads it without a step', async () => {
  const hub = standInHub();
  const a = openWindow();
  a.stroke(A, RED);
  await a.save();
  const bar = buttons(a);
  const before = a.shown().slice();
  const edited = hub.maps.basecolor.map((v, i) => (i % 4 === 3 ? v : 255 - v));
  const { putPicture } = a.s;
  a.s.putPicture = async function short(map, data, options) {
    return options.noWayBack ? putPicture.call(this, map, data, options) : { noRoom: true };
  };
  const load = () => bar.load(fileFrom('x.png', pngOf(edited)));
  assert.doesNotMatch(await answer(load(), 'Cancel'), /metallic/);
  assert.deepEqual([[...a.shown()], a.s.history.canUndo], [[...before], true]);
  toasts.length = 0;
  await answer(load(), 'Load it');
  assert.deepEqual([[...a.shown()], a.s.history.canUndo], [[...edited], false]);
  assert.doesNotMatch(toasts[0], /Ctrl\+Z/);
  a.ui.view = 'roughness';
  assert.match(await answer(bar.load(fileFrom('r.png', pngOf(px(...Array(TEX * TEX).fill(9))))), 'Cancel'),
    /Your strokes on roughness, metallic and AO go together/);
});

test('"Save this map" saves the strokes first, then the file under the prop\'s name; the buttons go with the brushes', async () => {
  const hub = standInHub();
  const a = openWindow();
  const bar = buttons(a);
  const [save, use] = bar.el;
  a.stroke(A, RED);
  clicks.length = 0;
  save.click();
  await through(save);
  assert.equal(hub.puts.length, 1);
  assert.deepEqual([clicks.at(-1).attrs.download, clicks.at(-1).attrs.href], ['Barrel_ old_basecolor.png', '/files/Demo/projection/bake_001/maps/basecolor.png']);
  hub.then = ['dead'];
  a.stroke(B, RED);
  clicks.length = 0;
  save.click();
  await through(save);
  assert.equal(clicks.length, 1, 'no file without the last strokes');
  assert.match(toasts.at(-1), /^The base colour map was not saved as a picture: your last strokes are not in it yet\. Can't reach/);
  // Refused for good: nothing is sent again, and it is still said why.
  hub.then = [422];
  a.stroke(B, BLUE);
  await a.save();
  toasts.length = hub.puts.length = 0;
  save.click();
  await through(save);
  assert.deepEqual([clicks.length, hub.puts.length, toasts], [2, 0,
    ['The base colour map was not saved as a picture: your last strokes are not in it yet. refused with 422']]);
  // A stroke made while the last ones are being saved is waited for.
  let more = 1;
  a.stroke({ x: 50, y: 8 }, RED);
  hub.before = () => { if (more-- > 0) a.stroke({ x: 50, y: 50 }, RED); };
  toasts.length = 0;
  save.click();
  await through(save);
  hub.before = null;
  assert.deepEqual([clicks.length, toasts, a.s.unsaved()], [4, [], []]);
  a.ui.view = 'normal';
  bar.sync();
  assert.deepEqual([save.disabled, save.title], [true, 'This bake has no normal map of its own to save.']);
  a.ui.view = 'none';
  bar.sync();
  assert.deepEqual([save.hidden, use.disabled], [false, true]);
  assert.equal(use.title, 'Pick the map first: Base colour, Roughness, Metallic, AO, Normal or Emissive.');
  bar.paint.el.hidden = true;
  bar.sync();
  assert.deepEqual([save.hidden, use.hidden], [true, true]);
  const words = { changed: 1, used: 10, usedChanged: 10 };
  assert.match(loadedWords('n.png', 'normal', { ...words, turned: true }), /made for DirectX, so its green was turned over/);
  assert.doesNotMatch(loadedWords('n.png', 'normal', words), /colour/);
});

// ---- Omni-Texture's patches ----------------------------------------------------------------------------------------------

test('a patch whose answer got lost: the next one covers its texels too, so a stroke taken back leaves the file', async () => {
  for (const [view, kind] of [['basecolor', null], ['roughness', 'orm'], ['normal', 'normal']]) {
    const { viewer, renderer } = standInViewer(TEX);
    const one = openWindowOn(viewer, view);
    const sent = [];
    const fates = ['lost', 502];
    globalThis.fetch = async (path, init) => {
      sent.push(init.body.slice());
      assert.equal(new URL(path, 'http://hub').searchParams.get('map'), kind);
      const fate = fates.shift();
      if (fate === 'lost') throw new TypeError('no network');
      return { status: fate || 200, headers: new Headers(), text: async () => (fate ? '{"detail": "broken"}' : '') };
    };
    const shown = () => renderer.bytes(one.s.layer(one.layer).texture);
    const covered = (patch) => Array.from({ length: TEX * TEX }, (_, i) => i).filter((i) => patch[i * 4 + 3]).length;
    one.stroke(A);
    const was = one.s.history.newest;
    await one.saver.flush();                                   // may be in the file
    one.stroke(B);
    await one.saver.flush();                                   // ... this one too
    assert.ok(was && one.s.undo() && one.s.undo());
    one.saver.schedule();
    await one.saver.flush();
    assert.deepEqual([sent.length, one.s.unsaved()], [3, []], view);
    assert.deepEqual([covered(sent[0]), covered(sent[1]), covered(sent[2])], [16, 32, 32], view);
    const now = shown();
    for (let i = 0; i < now.length; i += 4) {
      if (sent[2][i + 3]) assert.deepEqual([...sent[2].subarray(i, i + 3)], [...now.subarray(i, i + 3)], view);
    }
    one.stroke({ x: 50, y: 50 });
    await one.saver.flush();
    assert.equal(covered(sent[3]), 16, 'answered: no more than was painted');
  }
});
