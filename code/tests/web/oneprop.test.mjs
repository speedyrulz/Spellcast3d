// Three helps for a long list of props. Settings' "Always show the buttons for one prop" (stages/common.js forOneShows);
// the bake made with another Texture size or Quality than the prop now has (stages/bakesettings.js), said on the
// Projection panel and by the Export page's check; "4 need a look" over the props and the N key (shell/needslook.js),
// and the check's line for a picture without a 3D model. A stand-in page and hub.
//   node --test code/tests/web/oneprop.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

// ---- a page, as far as the shell and the Settings dialog use one ----

class FakeNode {}
class FakeEl extends FakeNode {
  constructor(tag) {
    super();
    Object.assign(this, { tagName: tag.toUpperCase(), children: [], attrs: {}, className: '', dataset: {}, listeners: {}, hidden: false, disabled: false, parentNode: null });
    this.style = { setProperty() {}, removeProperty() {} };
  }

  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  hasAttribute(k) { return k in this.attrs; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  removeEventListener() {}
  fire(type, event = {}) { for (const fn of this.listeners[type] || []) fn({ preventDefault() {}, stopPropagation() {}, target: this, ...event }); }
  click() { if (!this.disabled) this.fire('click'); }
  remove() {
    const siblings = this.parentNode?.children;
    if (siblings) siblings.splice(siblings.indexOf(this), 1);
    this.parentNode = null;
  }

  append(...nodes) {
    for (const n of nodes) {
      if (n instanceof FakeEl) { n.remove(); n.parentNode = this; }
      this.children.push(n);
    }
  }

  replaceChildren(...nodes) {
    for (const old of this.children) if (old instanceof FakeEl) old.parentNode = null;
    this.children = [];
    this.append(...nodes);
  }

  insertBefore(node, before) {
    if (!before) { this.append(node); return; }
    node.remove();
    this.children.splice(this.children.indexOf(before), 0, node);
    node.parentNode = this;
  }

  replaceWith(node) {
    this.parentNode?.insertBefore(node, this);
    this.remove();
  }

  get firstChild() { return this.children[0] ?? null; }
  get lastChild() { return this.children.at(-1) ?? null; }
  get firstElementChild() { return this.children.find((c) => c instanceof FakeEl) ?? null; }
  get nextElementSibling() { return null; }
  get isConnected() { return true; }
  contains(node) { return node === this || this.children.some((c) => c instanceof FakeEl && c.contains(node)); }
  get textContent() { return this.children.map((c) => (typeof c === 'string' ? c : c.textContent)).join(''); }
  set textContent(v) { this.replaceChildren(String(v)); }
  get classList() {
    const list = () => String(this.className).split(/\s+/).filter(Boolean);
    const set = (names) => { this.className = [...new Set(names)].join(' '); };
    return {
      contains: (c) => list().includes(c),
      add: (...c) => set([...list(), ...c]),
      remove: (...c) => set(list().filter((x) => !c.includes(x))),
      toggle: (c, on = !list().includes(c)) => set(on ? [...list(), c] : list().filter((x) => x !== c)),
    };
  }

  animate() { return { finished: Promise.resolve(), playState: 'finished', cancel() {}, finish() {} }; }
  getAnimations() { return []; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; }
  cloneNode() { return new FakeEl(this.tagName); }
  scrollTo() {}
  scrollIntoView() {}
  focus() {}
  matches() { return false; }
  closest() { return null; }
  showModal() { this.open = true; }
  close() { this.open = false; this.fire('close'); }
  all(pick) { return [...(pick(this) ? [this] : []), ...this.children.flatMap((c) => (c instanceof FakeEl ? c.all(pick) : []))]; }
  byClass(name) { return this.all((e) => e.classList.contains(name)); }
  querySelectorAll(sel) {
    const classes = sel.trim().split(/\s+/).at(-1).split('.').filter(Boolean);
    return this.all((e) => e !== this && classes.every((c) => e.classList.contains(c)));
  }

  querySelector(sel) { return this.querySelectorAll(sel)[0] ?? null; }
}
class FakeTemplate extends FakeEl {
  set innerHTML(html) { this.html = html; }
  get content() { return { firstChild: new FakeEl('svg') }; }
}
const toasts = new FakeEl('div');
globalThis.Node = FakeNode;
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.innerWidth = 1280;
globalThis.innerHeight = 800;
globalThis.matchMedia = () => ({ matches: true, addEventListener() {} });
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
globalThis.IntersectionObserver = globalThis.ResizeObserver;
globalThis.MutationObserver = globalThis.ResizeObserver;
globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
globalThis.cancelAnimationFrame = (id) => clearTimeout(id);
globalThis.getComputedStyle = () => ({ getPropertyValue: () => '' });
const onPage = {};      // the page's own listeners, by their event (the keys: shell.js)
globalThis.document = {
  addEventListener(type, fn) { (onPage[type] ||= new Set()).add(fn); },
  removeEventListener(type, fn) { onPage[type]?.delete(fn); }, hidden: false, activeElement: null, documentElement: new FakeEl('html'),
  body: new FakeEl('body'),
  querySelector: (sel) => (sel === 'dialog[open]' ? document.body.all((e) => e.tagName === 'DIALOG' && e.open)[0] ?? null : null),
  querySelectorAll: () => [],
  getElementById: (id) => (id === 'toasts' ? toasts : null),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (ns, tag) => new FakeEl(tag),
};

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { store, emit } = await load('store.js');
const { forOneShows, rowAction } = await load('stages/common.js');
const { bakeSettingsChange } = await load('stages/bakesettings.js');
const { exportCheck } = await load('stages/exportcheck.js');
const { needsLook, nextToLook } = await load('shell/needslook.js');
const { openSettings } = await load('shell/settings.js');
const { mountShell } = await load('shell/shell.js');
const { hubJob } = await import('./hub_job.mjs');

// ---- the hub ----

let patched = [];
let sent = [];      // the bodies of the jobs asked for
const hubSettings = { skip_stages: [], one_prop_buttons: false };
globalThis.fetch = async (path, init = {}) => {
  const body = typeof init.body === 'string' ? JSON.parse(init.body) : null;
  let answer = {};
  if (path === '/api/settings') {
    if (init.method === 'PATCH') {
      patched.push(body);
      Object.assign(hubSettings, body);
    }
    answer = structuredClone(hubSettings);
  } else if (path === '/api/jobs' && init.method === 'POST') {
    sent.push(body);
    answer = { id: `j_${sent.length}`, stage: body.stage, status: 'queued', prop_ids: body.prop_ids, props: {}, progress: {} };
  } else if (path.startsWith('/api/jobs')) answer = [];
  else if (/^\/api\/projects\/[^/]+$/.test(path)) answer = structuredClone(store.project);
  return { status: 200, ok: true, text: async () => JSON.stringify(answer) };
};
const realSet = globalThis.setTimeout;
// (the page's own waits: the short ones at once, the polls never)
globalThis.setTimeout = (fn, ms = 0, ...rest) => (ms >= 1000 ? 0 : realSet(fn, 0, ...rest));
// Few of the rounds wait for a timer: on Windows each of those takes 16 ms.
const settle = async () => {
  for (let i = 0; i < 40; i++) await new Promise((resolve) => (i % 8 ? setImmediate(resolve) : realSet(resolve, 0)));
};

// ---- props ----

const TOOLS = ['qwen', 'forge', 'pixal3d', 'imesh', 'lato2', 'triflow'];
/** A prop with a picture, a 3D model, a picked clean mesh and no bake; `over` changes its blocks. */
const prop = (name, over = {}) => ({
  id: `p_${name}`, name, draft: false, thumbs: {},
  images: { chosen: 'images/0001.png', candidates: ['images/0001.png'], views: [], settings: {} },
  mesh: { glb: 'mesh/mesh.glb', source: 'images/0001.png', stats: {}, settings: {} },
  omnitexture: { glb: null, settings: {} },
  retopo: {
    obj: 'retopo/2k/mesh.obj', source: 'mesh/mesh.glb', method: 'imesh', accepted: true, stale: false, stats: { has_uv: true, vertices: 2000 },
    variants: [{ size: 2, obj: 'retopo/2k/mesh.obj', stats: { has_uv: true, vertices: 2000 } }], settings: { method: 'imesh', sizes: [2] },
  },
  projection: { glb: null, settings: {}, stats: {} },
  ...over,
});
const modelless = (name) => prop(name, { mesh: { glb: null, settings: {} }, retopo: { obj: null, variants: [], settings: { method: 'imesh', sizes: [2] } } });
const baked = (name, stats, settings = {}, over = {}) => prop(name, {
  projection: { glb: 'projection/bake_001/projection.glb', source_mesh: 'mesh/mesh.glb', stats, settings, maps: [], ...over },
});
/** Made from an older picture: out of date in 3D. */
const oldModel = (name) => prop(name, { mesh: { glb: 'mesh/mesh.glb', source: 'images/0000.png', stats: {}, settings: {} } });

function show(props, stage = 'mesh') {
  store.connected = true;
  store.jobs = [];
  store.jobErrors = {};
  store.completed = {};
  store.settings = structuredClone(hubSettings);
  store.status = {
    tools: Object.fromEntries(TOOLS.map((t) => [t, { state: 'ready', installed: true, supported: true, message: '' }])),
    install: { running: false, components: {} }, multiview: { available: true },
  };
  store.project = { id: 'Demo', name: 'Demo', props, ui: { stage } };
  emit('project', { hard: true, opened: true });
}

// ---- the page, mounted once ----

const host = new FakeEl('div');
show([prop('Barrel')]);
await mountShell(host);
await settle();

const buttons = (words) => host.all((e) => e.tagName === 'BUTTON' && e.textContent === words);
const tile = (name) => host.byClass('tile').find((e) => e.getAttribute('data-id') === `p_${name}`);
const selected = () => host.byClass('tile').filter((e) => e.classList.contains('selected')).map((e) => e.getAttribute('data-id'));
const line = () => host.byClass('props-look')[0];
const said = () => (line().hidden ? '' : line().children[0].textContent);
const next = async () => { line().children[1].click(); await settle(); };
const key = async (k, extra = {}) => {
  const e = { key: k, preventDefault() { this.defaultPrevented = true; }, stopPropagation() {}, ...extra };
  for (const fn of onPage.keydown) fn(e);
  await settle();
  return !!e.defaultPrevented;
};

// ---- try one prop first ----

beforeEach(() => { hubSettings.one_prop_buttons = false; });    // (the switch is off unless a test turns it on)

const makeButton = () => host.byClass('sv-mesh')[0].byClass('sv-wide')[0];

test('the switch shows the button for one prop before any batch ran, and every other rule still holds', async () => {
  show([modelless('Lantern'), modelless('Chair')]);
  emit('goto', { stage: 'mesh', select: 'p_Lantern' });
  await settle();
  assert.deepEqual([forOneShows('mesh'), makeButton().hidden], [false, true]);
  assert.equal(rowAction('mesh', 'p_Lantern', 'Make 3D for', 'cube').label, 'Make 3D for 2 props');

  // Turned on in Settings > Advanced, over the open stage: the button is there when the dialog is gone.
  patched = [];
  await openSettings();
  const dialog = document.body.all((e) => e.tagName === 'DIALOG').at(-1);
  const [sw] = dialog.all((e) => e.classList.contains('switch') && e.textContent.includes('Always show the buttons for one prop'));
  assert.equal(!!sw.input.checked, false);
  assert.match(sw.textContent, /load the AI models again each time/);
  const flip = (on) => { sw.input.checked = on; sw.input.fire('change'); };
  flip(true);
  dialog.querySelectorAll('.modal-actions .btn').at(-1).click();
  await settle();
  assert.deepEqual(patched, [{ one_prop_buttons: true }]);
  assert.deepEqual([makeButton().hidden, !!makeButton().disabled], [false, false]);
  for (const stage of ['mesh', 'refine', 'omnitexture', 'retopo', 'projection']) assert.equal(forOneShows(stage), true, stage);

  // Its job queued: it can't be pressed twice.
  store.jobs = [hubJob({ id: 'j', stage: 'mesh', tool: 'pixal3d', status: 'queued', prop_ids: ['p_Lantern'], progress: {} })];
  emit('jobs');
  await settle();
  assert.deepEqual([makeButton().hidden, makeButton().disabled], [false, true]);
  // A prop without a picture has nothing to make a model from.
  store.jobs = [];
  store.project.props[0].images = { chosen: null, candidates: [], views: [], settings: {} };
  emit('prop');
  await settle();
  assert.equal(makeButton().hidden, true);

  // Off again: as before.
  hubSettings.one_prop_buttons = store.settings.one_prop_buttons = false;
  store.project.props[0] = modelless('Lantern');
  emit('settings');
  await settle();
  assert.equal(makeButton().hidden, true);
});

// The switch on, two props each stage could do, nothing run yet: the panel of the one on screen has its button, and
// the job it asks for is that prop's alone.
const shownButton = (stage) => ({
  mesh: () => makeButton(),
  refine: () => host.byClass('sv-refine')[0].byClass('sv-wide').find((e) => e.tagName === 'BUTTON' && e.classList.contains('primary')),
  omnitexture: () => host.byClass('ot-again')[0].all((e) => e.tagName === 'BUTTON' && e.classList.contains('sv-wide'))[0],
  retopo: () => host.byClass('sv-retopo')[0].byClass('sv-foot')[0].all((e) => e.tagName === 'BUTTON')[0],
  projection: () => buttons('Bake textures')[0],
})[stage]();

const fresh = {
  mesh: modelless,
  refine: (name) => prop(name),
  omnitexture: (name) => prop(name, { omnitexture: { glb: null, settings: { chosen: true } } }),
  retopo: (name) => prop(name, { retopo: { obj: null, variants: [], settings: { method: 'imesh', sizes: [2] } } }),
  projection: (name) => prop(name),
};
const WANTED = {
  mesh: ['mesh', 'Make 3D model'], refine: ['mesh', 'Refine this model'], omnitexture: ['omnitexture', 'OmniTex it'],
  retopo: ['retopo', 'Make clean mesh'], projection: ['projection', 'Bake textures'],
};

async function open(stage, props, on) {
  hubSettings.one_prop_buttons = on;
  show(props, stage);
  emit('goto', { stage, select: 'p_Lantern' });
  await settle();
  sent = [];
}

for (const [stage, [job, words]] of Object.entries(WANTED)) {
  test(`${stage}: with the switch on, the panel’s button is there before any batch and starts this prop alone`, async () => {
    await open(stage, [fresh[stage]('Lantern'), fresh[stage]('Chair')], true);
    const button = shownButton(stage);
    assert.deepEqual([button.textContent, button.hidden, !!button.disabled], [words, false, false]);
    button.click();
    await settle();
    assert.deepEqual(sent.map((b) => [b.stage, b.prop_ids]), [[job, ['p_Lantern']]]);
  });
}

const otButtons = () => host.byClass('ot-again')[0].all((e) => e.tagName === 'BUTTON' && e.classList.contains('sv-wide') && !e.hidden)
  .map((e) => `${e.textContent}${e.disabled ? ' (off)' : ''}`);
const paintable = (name, over = {}) => prop(name, { omnitexture: { glb: null, settings: { chosen: true, detail: 'upscaled' } }, ...over });

test('Omni-Texture: a never painted prop’s button is the whole Omni-Texture, ahead of the one leaving Qwen-Image out', async () => {
  await open('omnitexture', [paintable('Lantern'), paintable('Chair')], true);
  assert.deepEqual(otButtons(), ['OmniTex it', 'Upscale its original (off)']);
  shownButton('omnitexture').click();
  await settle();
  assert.deepEqual(sent, [{ stage: 'omnitexture', project: 'Demo', prop_ids: ['p_Lantern'] }], 'no params: Qwen-Image paints');

  // Hand paint on the model's own texture is not a painting of the stage: the same button.
  await open('omnitexture', [paintable('Lantern', { omnitexture: { glb: 'omnitexture/own/model.glb', views: [], settings: { chosen: true } } })], true);
  assert.equal(otButtons()[0], 'OmniTex it');
  // Painted: the button it always was.
  await open('omnitexture', [paintable('Lantern', { omnitexture: { glb: 'omnitexture/1/model.glb', views: ['front'], source_mesh: 'mesh/mesh.glb', settings: { chosen: true } } })], true);
  assert.equal(otButtons()[0], 'OmniTex it again');

  // The other rules hold: not without Include, a 3D model or a Front picture, nor for a tileable texture.
  await open('omnitexture', [paintable('Lantern', { omnitexture: { glb: null, settings: {} } })], true);
  assert.equal(!!host.byClass('ot-again').length && otButtons().length > 0, false, 'skipped');
  await open('omnitexture', [paintable('Lantern', { mesh: { glb: null, settings: {} }, retopo: { obj: null, variants: [], settings: {} } })], true);
  assert.deepEqual(otButtons(), [], 'no 3D model');
  await open('omnitexture', [paintable('Lantern', { images: { chosen: null, candidates: [], views: [], settings: {} } })], true);
  assert.equal(otButtons()[0], 'OmniTex it (off)', 'no Front picture');
  await open('omnitexture', [paintable('Lantern', { images: { chosen: 'images/0001.png', views: [], settings: { tileable: true } } })], true);
  assert.deepEqual(otButtons(), [], 'tileable: nor the other button alone');

  // Off: it waits for “Omni-Texture the chosen”, as before.
  await open('omnitexture', [paintable('Lantern'), paintable('Chair')], false);
  assert.deepEqual(otButtons(), []);
});

// ---- a bake made with other settings ----

const made = (resolution, supersample) => ({ resolution, supersample });

test('a fresh bake says when Texture size or Quality is now set otherwise, and nothing when it cannot tell', () => {
  show([prop('Barrel')]);
  const said = (...args) => bakeSettingsChange(baked(...args));
  assert.equal(said('A', made(4096, 2), { texture_size: 1024, quality: 2 }), 'Baked at 4K, now set to 1K: bake again to use it');
  assert.equal(said('A', made(4096, 2), { texture_size: 4096, quality: 3 }), 'Baked at Good quality, now set to Best quality: bake again to use it');
  assert.equal(said('A', made(1024, 1), { texture_size: 4096, quality: 2 }),
    'Baked at 1K, Fast quality, now set to 4K, Good: bake again to use them');
  assert.equal(said('A', made(4096, 2), { texture_size: 4096, quality: 2 }), '', 'changed back: nothing to say');
  assert.equal(said('A', made(4096, 2)), '', 'no setting of its own: the panel’s 4K and Good');
  assert.equal(said('A', made(512, 2)), 'Baked at 512, now set to 4K: bake again to use it');
  // Opening an older project turns its 2K setting into 4K once: its good 2K bakes are not listed.
  assert.equal(said('A', made(2048, 2), { texture_size: 4096 }), '');
  assert.equal(said('A', made(2048, 2), { texture_size: 4096, quality: 1 }), 'Baked at Good quality, now set to Fast quality: bake again to use it');
  assert.equal(said('A', made(2048, 2), { texture_size: 1024 }), 'Baked at 2K, now set to 1K: bake again to use it');
  assert.equal(said('A', {}, { texture_size: 1024, quality: 3 }), '', 'a bake without the numbers');
  assert.equal(said('A', null, { texture_size: 1024 }), '');
  assert.equal(said('A', made(4096, 2), { texture_size: 1024 }, { stale: true }), '', 'out of date anyway');
  assert.equal(bakeSettingsChange(prop('A')), '', 'no bake');
  const skipped = baked('A', made(4096, 2), { texture_size: 1024 });
  skipped.retopo.settings.sizes = [];
  assert.equal(bakeSettingsChange(skipped), '', 'its bake is not saved');
  store.jobs = [hubJob({ id: 'j', stage: 'projection', tool: 'imesh', status: 'queued', prop_ids: ['p_A'], progress: {} })];
  assert.equal(said('A', made(4096, 2), { texture_size: 1024 }), '', 'being baked');
  store.jobs = [];
});

test('the Export page’s check names the props baked with other settings, for Projection', () => {
  show([prop('Barrel')]);
  const boxes = [baked('Other', made(4096, 2), { texture_size: 1024 }), baked('Same', made(4096, 2)), baked('Old', made(4096, 2), { texture_size: 1024 }, { stale: true })];
  const groups = Object.fromEntries(exportCheck(boxes).map((g) => [g.id, g.props.map((p) => `${p.name}>${p.stage}`)]));
  assert.deepEqual(groups, { old: ['Old>projection'], settings: ['Other>projection'] });
});

test('the Projection panel says it under the bake, and follows a click on Texture size at once', async () => {
  show([baked('Barrel', made(4096, 2), { texture_size: 4096, quality: 2 })], 'projection');
  await settle();
  const why = () => host.byClass('sv-why')[0];
  assert.equal(why().hidden, true);
  buttons('1K')[0].click();
  await settle();
  assert.deepEqual([why().hidden, why().textContent], [false, 'Baked at 4K, now set to 1K: bake again to use it']);
  buttons('4K')[0].click();
  await settle();
  assert.equal(why().hidden, true);
  buttons('Best')[0].click();
  await settle();
  assert.match(why().textContent, /^Baked at Good quality, now set to Best quality/);
});

test('where the panel says "bake again" its button is there, also while other props are not baked yet', async () => {
  const chosen = (size) => baked('Chest', made(4096, 2), { texture_size: size, quality: 2 });
  const bake = () => buttons('Bake again')[0];
  show([chosen(4096), prop('Crate')], 'projection');
  await settle();
  tile('Chest').click();      // (else the prop to bake is the one on screen)
  await settle();
  assert.deepEqual(selected(), ['p_Chest']);
  assert.equal(!bake() || bake().hidden, true, 'nothing to bake again: the button for all props leads');
  buttons('1K')[0].click();
  await settle();
  assert.equal(bake().hidden, false);
});

// ---- the next prop that needs a look ----

test('failed, out of date, doubtful and waiting for a pick need a look; the rest do not', () => {
  for (const state of ['error', 'stale', 'review']) assert.equal(needsLook({ state }), true, state);
  assert.equal(needsLook({ state: 'done', warning: true }), true);
  for (const state of ['done', 'idle', 'waiting', 'processing', 'resting', 'skipped', 'unreachable']) assert.equal(needsLook({ state }), false, state);
  assert.equal(needsLook(null), false);
  const order = ['a', 'b', 'c', 'd'];
  const looking = new Set(['b', 'd']);
  assert.deepEqual([null, 'a', 'b', 'c', 'd', 'gone'].map((after) => nextToLook(order, looking, after)), ['b', 'b', 'd', 'd', 'b', 'b']);
  assert.equal(nextToLook(order, new Set(['c']), 'c'), 'c', 'the only one, picked already');
  assert.equal(nextToLook(order, new Set(), 'a'), null);
});

test('the line over the props counts them, its button and N pick the next one, round to the top', async () => {
  show([oldModel('Anvil'), prop('Barrel'), modelless('Chest'), oldModel('Drum')]);
  await settle();
  assert.equal(said(), '2 need a look');
  assert.equal(line().children[1].getAttribute('aria-label'), 'Next prop that needs a look');
  await next();
  assert.deepEqual(selected(), ['p_Anvil']);
  await next();
  assert.deepEqual(selected(), ['p_Drum']);
  assert.equal(await key('n'), true);
  assert.deepEqual(selected(), ['p_Anvil'], 'wrapped round');
  assert.equal(await key('N'), true, 'with Caps Lock or Shift');
  assert.deepEqual(selected(), ['p_Drum']);

  // Not with Ctrl, Alt or Meta, not while typing, not over a dialog, not a key another part of the page took.
  for (const held of ['ctrlKey', 'altKey', 'metaKey', 'defaultPrevented']) await key('n', { [held]: true });
  document.activeElement = { tagName: 'INPUT', type: 'text' };
  assert.equal(await key('n'), false);
  document.activeElement = null;
  const dialog = new FakeEl('dialog');
  dialog.open = true;
  document.body.append(dialog);
  assert.equal(await key('n'), false);
  dialog.remove();
  assert.deepEqual(selected(), ['p_Drum']);

  // The count follows at once: one failed, one got fixed.
  store.jobErrors = { 'mesh:p_Barrel': 'No memory left' };
  emit('jobs');
  await settle();
  assert.equal(said(), '3 need a look');
  store.jobErrors = {};
  store.project.props[0] = prop('Anvil');
  emit('prop');
  await settle();
  assert.equal(said(), '1 needs a look');
  await next();
  assert.deepEqual(selected(), ['p_Drum'], 'the only one is picked already');
  store.project.props[3] = prop('Drum');
  emit('prop');
  await settle();
  assert.equal(line().hidden, true);
  assert.equal(await key('n'), false);
  assert.ok(tile('Drum'));
});

test('a tile with nothing to do in the stage is not counted nor gone to; its dot stays as it was', async () => {
  const tiled = (name, over = {}) => prop(name, { images: { chosen: 'images/0001.png', candidates: [], views: [], settings: { tileable: true } }, ...over });
  // 3D makes nothing of a tileable texture, nor of a prop without a picture.
  const floor = tiled('Floor', { mesh: { glb: 'mesh/mesh.glb', source: 'images/0000.png', stats: {}, settings: {} } });
  show([floor, oldModel('Drum'), modelless('Bare')]);
  store.project.props[2].images = { chosen: null, candidates: [], views: [], settings: {} };
  store.jobErrors = { 'mesh:p_Bare': 'No memory left' };
  emit('jobs');
  await settle();
  assert.equal(said(), '1 needs a look');
  await next();
  assert.deepEqual(selected(), ['p_Drum']);
  assert.equal(await key('n'), true);
  assert.deepEqual(selected(), ['p_Drum']);
  assert.equal(tile('Floor').classList.contains('st-stale'), true, 'its dot says out of date still');

  // 3D-Refine shows the 3D job's failure too: only where a model is there to refine.
  show([modelless('Chest'), tiled('Floor'), prop('Drum')], 'refine');
  store.jobErrors = { 'mesh:p_Chest': 'No memory left', 'mesh:p_Floor': 'No memory left', 'mesh:p_Drum': 'No memory left' };
  emit('jobs');
  await settle();
  assert.equal(said(), '1 needs a look');
  await next();
  assert.deepEqual(selected(), ['p_Drum']);
  store.jobErrors = {};

  // Projection can bake a tileable prop's old bake again from its panel: that one still counts.
  show([tiled('Floor', { projection: { glb: 'projection/bake_001/projection.glb', source_mesh: 'mesh/old.glb', stats: {}, settings: {}, maps: [] } })], 'projection');
  await settle();
  assert.equal(said(), '1 needs a look');
});

test('the Export page’s check names the props with a picture and no 3D model as not exported', () => {
  show([prop('Barrel')]);
  const blank = prop('Blank', { images: { chosen: null, candidates: [], settings: {} }, mesh: {}, retopo: {} });
  const floor = prop('Floor', { images: { chosen: 'images/0001.png', settings: { tileable: true } }, mesh: {}, retopo: {} });
  const groups = exportCheck([baked('Barrel', {}), modelless('Lantern'), blank, floor]);
  assert.deepEqual(groups.map((g) => [g.id, g.words, g.props.map((p) => `${p.name}>${p.stage}`)]),
    [['nomodel', 'No 3D model yet, so not exported', ['Lantern>mesh']]]);
});
