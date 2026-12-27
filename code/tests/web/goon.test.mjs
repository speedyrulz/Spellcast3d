// Going on without the props that are not ready (static/js/stages/goon.js): the gates of 3D and Retopo, the question,
// what the page remembers of the answer, what the way on leaves out - never a bake of a clean mesh nobody picked - and
// the shell that asks: its call to action and the stages in the header. A stand-in page and hub.
//   node --test code/tests/web/goon.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

// ---- a page, as far as the shell uses one ----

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
globalThis.document = {
  addEventListener() {}, removeEventListener() {}, hidden: false, activeElement: null, documentElement: new FakeEl('html'),
  body: new FakeEl('body'),
  querySelector: (sel) => (sel === 'dialog[open]' ? document.body.all((e) => e.tagName === 'DIALOG' && e.open)[0] ?? null : null),
  querySelectorAll: () => [],
  getElementById: (id) => (id === 'toasts' ? toasts : null),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (ns, tag) => new FakeEl(tag),
};

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { store, emit, on } = await load('store.js');
const { goOnWithout, heldBy, leftOut, wayOn, withoutLeft } = await load('stages/goon.js');
const { carryPlan, rowPlan } = await load('stages/rules.js');
const { heldOnTheWay } = await load('shell/stages.js');
const { default: MESH } = await load('stages/mesh.js');
const { default: RETOPO } = await load('stages/retopo.js');
const { default: PROJECTION } = await load('stages/projection.js');
const { hubJob } = await import('./hub_job.mjs');

// ---- the hub ----

let sent;         // the bodies of the jobs asked for
globalThis.fetch = async (path, init = {}) => {
  const body = typeof init.body === 'string' ? JSON.parse(init.body) : null;
  let answer = {};
  if (path === '/api/jobs' && init.method === 'POST') {
    sent.push([body.stage, body.prop_ids]);
    answer = { id: `j_${sent.length}`, stage: body.stage, status: 'queued', prop_ids: body.prop_ids, props: {} };
  } else if (path.startsWith('/api/jobs')) answer = [];
  else if (/^\/api\/projects\/[^/]+$/.test(path)) answer = structuredClone(store.project);
  return { status: 200, ok: true, text: async () => JSON.stringify(answer) };
};
const realSet = globalThis.setTimeout;
// (the page's own waits: the short ones at once, the polls never)
globalThis.setTimeout = (fn, ms = 0, ...rest) => (ms >= 1000 ? 0 : realSet(fn, 0, ...rest));
// Lets the page finish what it does by itself. Few of the rounds wait for a timer: on Windows each of those takes 16 ms.
const settle = async () => {
  for (let i = 0; i < 40; i++) await new Promise((resolve) => (i % 8 ? setImmediate(resolve) : realSet(resolve, 0)));
};

// ---- props ----

const TOOLS = ['qwen', 'forge', 'pixal3d', 'imesh', 'lato2', 'triflow'];
/** A prop with a picture and, unless `over` says otherwise, a 3D model and one picked clean mesh of 2k vertices. */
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
const uncleaned = (name) => prop(name, { retopo: { obj: null, variants: [], settings: { method: 'imesh', sizes: [2] } } });
/** Two sizes made, none picked: the hub names one as its clean mesh all the same (projects._variants_patch). */
const unpicked = (name) => {
  const p = prop(name);
  p.retopo.accepted = false;
  p.retopo.settings.sizes = [2, 1];
  p.retopo.variants.unshift({ size: 1, obj: 'retopo/1k/mesh.obj', stats: { has_uv: true, vertices: 1000 } });
  return p;
};
const skipped = (name) => prop(name, { retopo: { obj: null, variants: [], settings: { method: 'imesh', sizes: [] } } });

function show(props, stage = 'mesh', id = 'Demo') {
  store.connected = true;
  store.jobs = [];
  store.jobErrors = {};
  store.completed = {};
  store.settings = { skip_stages: [] };
  store.status = {
    tools: Object.fromEntries(TOOLS.map((t) => [t, { state: 'ready', installed: true, supported: true, message: '' }])),
    install: { running: false, components: {} }, multiview: { available: true },
  };
  store.project = { id, name: id, props, ui: { stage } };
  emit('project', { hard: true, opened: true });     // (what the page remembers goes with the project before)
}
const deps = { pending: () => false, open: () => true };
const dialogs = () => document.body.all((e) => e.tagName === 'DIALOG');
const question = () => dialogs().at(-1)?.byClass('modal-text')[0]?.textContent ?? null;
const press = async (label) => {
  dialogs().at(-1).all((e) => e.tagName === 'BUTTON' && e.textContent === label)[0].click();
  await settle();
};

beforeEach(() => {
  sent = [];
  document.body.replaceChildren();
  toasts.replaceChildren();
});

// ---- the gates ----

test('3D may be left without props that have no model, while others have one and no 3D job runs', () => {
  show([modelless('Lantern'), prop('Barrel'), prop('Chest')]);
  const gate = MESH.ctaEnabled();
  assert.deepEqual([gate.enabled, gate.blocked, gate.without.stage, gate.without.missing.map((p) => p.name), gate.without.ready],
    [false, true, 'mesh', ['Lantern'], 2]);
  assert.match(gate.hint, /has no 3D model yet.* Or press this button to go on without it\.$/);

  // A 3D job at work: wait for it, as before. No prop ready: nothing to go on with.
  store.jobs = [hubJob({ id: 'j', stage: 'mesh', tool: 'pixal3d', status: 'queued', prop_ids: ['p_Barrel'], progress: {} })];
  assert.deepEqual(MESH.ctaEnabled(), { enabled: false, blocked: true, hint: 'The 3D models are being made. Wait until they are done.' });
  store.jobs = [];
  store.project.props = [modelless('Lantern'), modelless('Chest')];
  assert.deepEqual(MESH.ctaEnabled(), { enabled: false, blocked: true,
    hint: '2 props have no 3D model yet: press “Generate All 3D” in the corner of the viewport first.' });
});

test('Retopo may be left without props that have no picked clean mesh; one whose retopology is skipped goes on', () => {
  show([uncleaned('Lantern'), unpicked('Chair'), prop('Barrel'), skipped('Rock'), modelless('Ghost')]);
  const { without } = RETOPO.ctaEnabled();
  assert.deepEqual([without.stage, without.missing.map((p) => p.name), without.ready], ['retopo', ['Lantern', 'Chair'], 2],
    'a prop without a 3D model was left behind before and is not asked about again');
  store.jobs = [hubJob({ id: 'j', stage: 'retopo', tool: 'imesh', status: 'running', prop_ids: ['p_Lantern'], progress: { done: 0 } })];
  assert.equal(RETOPO.ctaEnabled().without, undefined, 'a clean mesh is being made: wait for it');
  store.jobs = [hubJob({ id: 'j', stage: 'mesh', tool: 'pixal3d', status: 'running', prop_ids: ['p_Lantern'], progress: { done: 0 } })];
  assert.equal(RETOPO.ctaEnabled().without, undefined, 'its 3D model is being made: wait for that too');
  store.jobs = [];
  store.project.props = [uncleaned('Lantern'), unpicked('Chair')];
  assert.deepEqual([RETOPO.ctaEnabled().blocked, RETOPO.ctaEnabled().without], [true, undefined], 'none is ready');
});

// ---- the question and its answer ----

test('the question names a few props, and the answer counts for exactly these props until a project is opened', async () => {
  const names = ['A', 'B', 'C', 'D', 'E', 'F'];
  show([...names.map(modelless), prop('Barrel')]);
  let asked = goOnWithout(MESH.ctaEnabled());
  assert.equal(question(), 'A, B, C and 3 more have no 3D model yet. Go on with the other one?');
  await press('Stay here');
  assert.equal(await asked, false);
  assert.equal(MESH.ctaEnabled().enabled, false, '"Stay here" keeps nothing');

  show([modelless('Lantern'), prop('Barrel'), prop('Chest')]);
  asked = goOnWithout(MESH.ctaEnabled());
  assert.equal(question(), 'Lantern has no 3D model yet. Go on with the other 2?');
  assert.match(dialogs().at(-1).textContent, /The next stages leave it out until it has one\. You can come back to it at any time\./);
  await press('Go on');
  assert.equal(await asked, true);
  assert.deepEqual(MESH.ctaEnabled(), { enabled: true });
  assert.equal(leftOut('mesh', 'p_Lantern'), true);

  store.jobs = [hubJob({ id: 'j', stage: 'mesh', tool: 'pixal3d', status: 'queued', prop_ids: ['p_Lantern'], progress: {} })];
  assert.equal(MESH.ctaEnabled().blocked, true, 'a 3D job holds the way, whatever was answered');
  store.jobs = [];
  store.project.props.push(modelless('Chair'));
  assert.deepEqual(MESH.ctaEnabled().without.missing.map((p) => p.name), ['Lantern', 'Chair'], 'a new one asks again');
  store.project.props.pop();
  assert.equal(MESH.ctaEnabled().enabled, true);
  emit('project', { hard: false });
  assert.equal(MESH.ctaEnabled().enabled, true, 'the project read again is the same one');
  emit('project', { hard: true, opened: true });
  assert.equal(MESH.ctaEnabled().enabled, false, 'opened anew: asked again');
});

test('a gate without a way round is not asked about', async () => {
  assert.equal(await goOnWithout({ enabled: false, blocked: true, hint: 'Wait.' }), null);
  assert.deepEqual(heldBy('mesh', [], 3, ''), { enabled: true });
  assert.deepEqual(dialogs(), []);
});

test('a stage picked in the header: one question for each stage on the way that holds props back', async () => {
  show([modelless('Lantern'), uncleaned('Chair'), prop('Barrel')], 'images');
  const views = { mesh: MESH, retopo: RETOPO };
  const heldAt = () => heldOnTheWay('images', 'export', (stage) => views[stage]?.ctaEnabled() || { enabled: true });
  let way = wayOn(heldAt);
  assert.match(question(), /^Lantern has no 3D model yet/);
  await press('Go on');
  assert.match(question(), /^Chair has no finished, picked clean mesh yet\. Go on with the other one\?/);
  await press('Stay here');
  const { held, asked } = await way;
  assert.deepEqual([held.stage, asked], ['retopo', true], 'as far as the artist said yes');
  way = wayOn(heldAt);
  await press('Go on');
  assert.deepEqual(await way, { held: null, asked: false }, '3D is not asked about again');
});

// ---- what the way on starts ----

test('a clean mesh in several sizes that nobody picked is never baked by the buttons for every prop', () => {
  const boxes = [unpicked('Chair'), prop('Barrel')];
  for (const plan of [carryPlan, rowPlan]) assert.deepEqual(plan('projection', boxes, deps), [['projection', ['p_Barrel'], 'imesh']]);
  // Its tile and its panel say what it waits for; picked, it is baked like the others.
  show(boxes);
  assert.deepEqual(PROJECTION.status(boxes[0]), { state: 'unreachable', message: 'No clean mesh is picked for this prop yet: pick a size in Retopo first.' });
  boxes[0].retopo.accepted = true;
  assert.deepEqual(carryPlan('projection', boxes, deps), [['projection', ['p_Chair', 'p_Barrel'], 'imesh']]);
});

test('no bake waits behind a retopo job that leaves several clean meshes to pick from', () => {
  const working = (...stages) => ({ ...deps, pending: (stage, p) => stages.includes(stage) && p.id === 'p_Chair' });
  const baked = (chair, ...stages) => rowPlan('projection', [chair], working(...stages)).flatMap(([, ids]) => ids);
  const picked = (sizes) => {
    const p = unpicked('Chair');
    p.retopo.accepted = true;
    p.retopo.settings.sizes = sizes;
    return p;
  };
  const first = uncleaned('Chair');
  first.retopo.settings.sizes = [2, 1];
  assert.deepEqual(baked(first, 'retopo'), [], 'its first two sizes are being made');
  assert.deepEqual(baked(unpicked('Chair'), 'retopo'), []);
  assert.deepEqual(baked(picked([2, 1]), 'retopo'), [], 'both are made again, so its pick goes');
  assert.deepEqual(baked(picked([2, 1, 4]), 'retopo'), ['p_Chair'], 'only a third size is made: its pick stays');
  assert.deepEqual(baked(picked([2, 1, 4]), 'mesh', 'retopo'), [], 'of a new 3D model all three are made');
  assert.deepEqual(baked(uncleaned('Chair'), 'retopo'), ['p_Chair'], 'one size picks itself');
});

test('the way on to Retopo makes no 3D model of a prop left behind, but does of one that came after the answer', async () => {
  show([modelless('Lantern'), prop('Barrel')]);
  const asked = goOnWithout(MESH.ctaEnabled());
  await press('Go on');
  await asked;
  const boxes = [...store.project.props, modelless('New')];
  assert.deepEqual(withoutLeft(carryPlan('retopo', boxes, deps), boxes), [['mesh', ['p_New'], 'pixal3d']]);
  await RETOPO.enter.run();
  assert.deepEqual(sent, [], 'nothing is queued for Lantern');
  store.project.props = boxes;
  await RETOPO.enter.run();
  assert.deepEqual(sent, [['mesh', ['p_New']]]);
});

// ---- the shell ----

test('the call to action and the header ask, and a yes goes on with the props that are ready', async () => {
  const { mountShell } = await load('shell/shell.js');
  const host = new FakeEl('div');
  show([modelless('Lantern'), unpicked('Chair'), prop('Barrel')]);
  await mountShell(host);
  await settle();
  const cta = () => host.all((e) => e.tagName === 'BUTTON' && e.classList.contains('cta'))[0];
  const said = [];
  on('stage-held', (what) => said.push(what));

  cta().click();
  await settle();
  assert.match(question(), /^Lantern has no 3D model yet\. Go on with the other 2\?$/);
  await press('Stay here');
  assert.equal(store.project.ui.stage, 'mesh');
  cta().click();
  await settle();
  await press('Go on');
  assert.equal(store.project.ui.stage, 'refine');

  emit('goto-stage', 'export');
  await settle();
  assert.match(question(), /^Chair has no finished, picked clean mesh yet/);
  await press('Stay here');
  assert.deepEqual([store.project.ui.stage, said], ['refine', []], '"Stay here" stays; the artist knows why');
  emit('goto-stage', 'retopo');
  await settle();
  assert.equal(store.project.ui.stage, 'retopo');
  cta().click();
  await settle();
  await press('Go on');
  assert.deepEqual([store.project.ui.stage, sent], ['projection', [['projection', ['p_Barrel']]]],
    '"Project textures" bakes neither the prop without a model nor the clean mesh nobody picked');

  // Nothing ready: refused as ever, with no question.
  show([modelless('Lantern')]);
  await settle();
  document.body.replaceChildren();
  cta().click();
  emit('goto-stage', 'retopo');
  await settle();
  assert.deepEqual([store.project.ui.stage, dialogs().length, said.map((s) => s.stage)], ['mesh', 0, ['retopo']]);
});
