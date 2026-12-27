// The LODs in the page (stages/lods.js, rules.js lodsMissing / lodsBaked, the Projection stage) on a fake page, with a
// stand-in viewer and graphics card. First what would cost the artist work: a stroke goes into the prop's own bake, so
// nothing can be painted while a LOD is on screen, and baking the LODs loses no stroke and never names that bake as one
// to replace. Then the buttons' words, the switch and the toggle in every state, and what the buttons for every prop ask
// the hub for. (code/tests/test_web.py compares lodsMissing and lodsBaked with the hub's.)
//   node --test code/tests/web/lods.test.mjs
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';
import { mapAnswer } from './png_file.mjs';
import { standInModel, strokeAt } from './standin_card.mjs';

// ---- a page, as far as these modules use one: elements with a parent, attributes, children, classes, text ----

class FakeNode {}
class FakeEl extends FakeNode {
  constructor(tag) {
    super();
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attrs = {};
    this.className = '';
    this.style = { setProperty(k, v) { this[k] = v; } };
    this.dataset = {};
    this.listeners = {};
    this.hidden = false;
    this.disabled = false;
    this.parentNode = null;
    this.offsetWidth = this.offsetHeight = 0;
  }

  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  removeEventListener(type, fn) { this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn); }
  fire(type, event = {}) { for (const fn of this.listeners[type] || []) fn({ preventDefault() {}, stopPropagation() {}, target: this, ...event }); }
  click() { this.fire('click'); }
  showModal() { this.open = true; }   // (a <dialog>, as far as the page's windows use one)
  close() { this.open = false; this.fire('close'); }
  remove() {
    const siblings = this.parentNode?.children;
    if (siblings) siblings.splice(siblings.indexOf(this), 1);
    this.parentNode = null;
  }

  adopt(node) {
    if (node instanceof FakeEl) {
      node.remove();
      node.parentNode = this;
    }
    return node;
  }

  append(...nodes) { for (const n of nodes) this.children.push(this.adopt(n)); }
  prepend(...nodes) { this.children.unshift(...nodes.map((n) => this.adopt(n))); }
  replaceChildren(...nodes) {
    for (const c of [...this.children]) if (c instanceof FakeEl) c.remove();
    this.children = [];
    this.append(...nodes);
  }

  replaceWith(node) {
    const parent = this.parentNode;
    if (!parent) return;
    parent.children.splice(parent.children.indexOf(this), 1, parent.adopt(node));
    this.parentNode = null;
  }

  get firstChild() { return this.children[0] ?? null; }
  get isConnected() { return true; }
  get textContent() { return this.children.map((c) => (typeof c === 'string' ? c : c.textContent)).join(''); }
  set textContent(v) { this.replaceChildren(String(v)); }
  get title() { return this.attrs.title ?? ''; }
  set title(v) { this.attrs.title = String(v); }
  get classList() {
    const el = this;
    const list = () => el.className.split(/\s+/).filter(Boolean);
    return {
      contains: (c) => list().includes(c),
      add: (c) => { if (!list().includes(c)) el.className = [...list(), c].join(' '); },
      remove: (c) => { el.className = list().filter((x) => x !== c).join(' '); },
      toggle: (c, on = !list().includes(c)) => {
        el.className = on ? [...new Set([...list(), c])].join(' ') : list().filter((x) => x !== c).join(' ');
        return on;
      },
    };
  }

  animate() { return { finished: Promise.resolve(), playState: 'finished', cancel() {}, finish() {} }; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; }
  focus() {}
  blur() {}
  matches() { return false; }

  /** Every element in it (itself first) that `pick` accepts. */
  all(pick) {
    const out = pick(this) ? [this] : [];
    for (const c of this.children) if (c instanceof FakeEl) out.push(...c.all(pick));
    return out;
  }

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
const toastsOn = new FakeEl('div');
const toasts = () => toastsOn.children.map((c) => c.textContent).join('\n');
globalThis.Node = FakeNode;
globalThis.addEventListener ??= () => {};
globalThis.document = {
  addEventListener() {}, removeEventListener() {},
  hidden: false, activeElement: null, documentElement: { dataset: {} }, body: new FakeEl('body'),
  querySelector: () => null,
  getElementById: (id) => (id === 'toasts' ? toastsOn : new FakeEl('div')),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (ns, tag) => new FakeEl(tag),
};
// The page's polls and toasts wait a second or more: here they never come.
const realTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...rest) => (ms >= 1000 ? 0 : realTimeout(fn, ms, ...rest));


// viewer3d.js is the stand-in viewer here.
const VIEWER = new URL('./standin_viewer3d.mjs', import.meta.url).href;
registerHooks({
  resolve: (specifier, context, next) => {
    const found = next(specifier, context);
    return found.url.endsWith('/static/js/viewer3d.js') ? { url: VIEWER, shortCircuit: true } : found;
  },
});
const { TEX, viewer } = await import(VIEWER);
const load = (path) => import(new URL(`../../spellcast/static/js/${path}`, import.meta.url));
const { bump, store } = await load('store.js');
const { default: PROJECTION } = await load('stages/projection.js');
const { bakedSize, carryPlan, lodsBaked, lodsMissing, planSummary, rowPlan } = await load('stages/rules.js');
const { lodsHint } = await load('stages/lods.js');
const { hubJob } = await import('./hub_job.mjs');

// ---- a prop with three clean meshes, its bake and its LODs, and a hub that holds the painting's saves --------------

const BAKE = 'projection/bake_001/projection.glb';
const obj = (size) => `retopo/${size}k/retopo.obj`;
const lodGlb = (size) => `projection/lods/${size}k/bake_001/projection.glb`;
const lod = (size, more = {}) => ({
  size, of: BAKE, source_retopo: obj(size), glb: lodGlb(size), fbx: null, obj: null, maps: [], stats: { vertices: size * 1000 }, ...more,
});
/** A prop whose bake is of `picked`; on: LODs are asked for; have: the LODs baked. */
function prop(id = 'p_1', { sizes = [22, 4, 2], picked = 22, on = true, have = [4, 2], bake = {} } = {}) {
  return {
    id, name: 'Barrel', images: { chosen: 'images/0001.png', candidates: ['images/0001.png'], views: [] },
    mesh: { glb: 'mesh/mesh.glb', settings: {} }, omnitexture: { settings: {} },
    retopo: {
      obj: obj(picked), source: 'mesh/mesh.glb', method: 'triflow', accepted: true, stats: { has_uv: true },
      variants: sizes.map((size) => ({ size, obj: obj(size), stats: { has_uv: true } })), settings: { method: 'triflow', sizes },
    },
    projection: {
      settings: { lods: on }, glb: BAKE, source_mesh: 'mesh/mesh.glb', source_retopo: obj(picked), stale: false, maps: [],
      stats: { vertices: picked * 1000 }, lods: have.map((size) => lod(size)), ...bake,
    },
  };
}

// params: the newest job's; hold: what a save of the painting waits for
// saved: what an export answers; props: the project's, as it is read again
// other: the prop with its two bakes swapped, or null: refused
// refusePaint: the status a save of the painting fails with; busy: what the swap waits for (a backup, say)
// refuseSettings: the status a save of the settings fails with
const hub = { calls: [], params: undefined, hold: null, saved: null, props: null, other: null, refusePaint: 0, busy: null, refuseSettings: 0 };
const answer = (body) => ({ ok: true, status: 200, text: async () => JSON.stringify(body) });
globalThis.fetch = async (path, init = {}) => {
  const method = init.method || 'GET';
  const body = typeof init.body === 'string' ? JSON.parse(init.body) : null;
  if (method !== 'GET' && !path.includes('/thumbs/')) hub.calls.push(`${method} ${decodeURIComponent(path)}`);
  if (path.startsWith('/api/jobs')) {
    if (method !== 'POST') return answer(store.jobs);
    hub.params = body.params;
    return answer(hubJob({ id: 'j_1', stage: 'projection', project: 'Props', status: 'queued', prop_ids: body.prop_ids, progress: {}, errors: {} }));
  }
  if (path.includes('/projection/paint') && method === 'GET') return mapAnswer(standInModel(TEX).picture);   // (as baked)
  if (path.endsWith('/projection/other-bake')) {
    hub.params = body;
    await hub.busy;
    if (!hub.other) return { ok: false, status: 409, text: async () => JSON.stringify({ detail: 'The bakes of this prop changed meanwhile.' }) };
    return answer(hub.other);
  }
  if (path.includes('/projection/paint')) {
    await hub.hold;
    if (hub.refusePaint) return { ok: false, status: hub.refusePaint, text: async () => JSON.stringify({ detail: 'The disk is full.' }) };
    return answer({ ...store.project.props[0], projection: { ...store.project.props[0].projection, painted: '1' } });
  }
  if (method === 'PATCH' && hub.refuseSettings) {
    return { ok: false, status: hub.refuseSettings, text: async () => JSON.stringify({ detail: 'This project is being backed up. Wait until that is done.' }) };
  }
  if (path.endsWith('/export') || path.endsWith('/export-all')) return answer(hub.saved);
  if (path === '/api/projects/Props' && hub.props) return answer({ id: 'Props', name: 'Props', props: hub.props, ui: {} });
  return answer(null);
};
const paints = () => hub.calls.filter((call) => call.includes('/projection/paint'));
const settle = async () => { for (let i = 0; i < 40; i++) await new Promise((resolve) => realTimeout(resolve, 0)); };

let opened = 0;
/** Projection on the first of `props`. `held`: the painting's saves wait until release(). */
async function mount(props = [prop()], { held = false } = {}) {
  PROJECTION.unmount();
  Object.assign(store, {
    connected: true, jobs: [], jobErrors: {}, completed: {}, bust: {}, openStamp: ++opened,
    status: { tools: { imesh: { state: 'stopped', installed: true, supported: true } }, install: { running: false, components: {} } },
    project: { id: 'Props', name: 'Props', props, ui: {} },
  });
  Object.assign(hub, { calls: [], params: undefined, hold: null, saved: null, props: null, other: null, busy: null, refuseSettings: 0 });
  let release = () => {};
  if (held) hub.hold = new Promise((resolve) => { release = resolve; });
  const host = new FakeEl('div');
  const ctx = { selectedId: props[0].id, stageId: 'projection', project: store.project, select() {}, goto() {}, moving: false };
  PROJECTION.mount(host, ctx);
  await settle();
  const foot = () => host.byClass('sv-foot')[0];
  const buttons = (root) => root.all((e) => e.tagName === 'BUTTON');
  const visible = (e) => { for (let at = e; at; at = at.parentNode) if (at.hidden) return false; return true; };
  const side = () => buttons(host.byClass('lod-sides')[0]);
  const update = async () => { PROJECTION.update(ctx); await settle(); };
  await pickSide('Low');
  async function pickSide(words) {
    (side().find((b) => b.textContent === words) || side()[1]).click();
    await settle();
  }
  return {
    host, release, update, pickSide,
    /** Another prop of the project is picked in the list. */
    pick: async (id) => { ctx.selectedId = id; await update(); },
    sides: () => side().map((b) => (b.classList.contains('on') ? `[${b.textContent}]` : b.textContent)),
    /** The panel's bake buttons on screen: their words, "-" before one that cannot be pressed. */
    bakes: () => buttons(foot()).filter((b) => visible(b) && !b.dataset.format).map((b) => `${b.disabled ? '-' : ''}${b.textContent}`),
    press: async (words) => { buttons(foot()).find((b) => visible(b) && b.textContent === words).click(); await settle(); },
    tool: (name) => host.byClass('pt-tools')[0].all((b) => b.getAttribute('aria-label') === name)[0],
    brushes: () => !host.byClass('pt-layer')[0].hidden,
    lods: () => host.byClass('switch').find((e) => /LODs/.test(e.textContent)),
    notes: () => host.byClass('sv-badges')[0].children.map((c) => c.textContent),
  };
}
/** The dialog on screen, if one asks something: its button `words` pressed. */
async function answerDialog(words) {
  const [dialog] = document.body.all((e) => e.tagName === 'DIALOG' && e.open);
  assert.ok(dialog, 'it asks first');
  dialog.all((e) => e.tagName === 'BUTTON' && e.textContent === words)[0].click();
  await settle();
}
const dialogs = () => document.body.all((e) => e.tagName === 'DIALOG' && e.open).length;
/** A stroke of the marker on the model on screen, its save due. */
function paint(stage) {
  stage.tool('Marker of any colour').click();
  strokeAt(viewer, { x: 8, y: 8, w: 4, h: 4 });
}
const shownFile = () => decodeURIComponent(viewer.shown.at(-1)).split('?')[0].replace('/files/Props/props/p_1/', '');

// ---- nothing the artist painted is lost -----------------------------------------------------------------------------

test('a LOD on screen is never painted: the brushes are gone, a press paints nothing and nothing is saved; back on LOD0 they are there', async () => {
  const stage = await mount();
  assert.deepEqual([shownFile(), stage.brushes()], [BAKE, true]);
  stage.tool('Marker of any colour').click();          // (up while the switch is used: it must not go along)
  for (const [words, size] of [['LOD1 4k', 4], ['LOD2 2k', 2]]) {
    await stage.pickSide(words);
    assert.deepEqual([shownFile(), stage.brushes()], [lodGlb(size), false], words);
    assert.ok(!viewer.paintHook, 'no painter listens to the viewport');
    assert.equal(viewer.current.userData.paint, undefined, 'and none was ever made for this model');
    await stage.update();                              // (a poll, a settings change: the same)
    assert.deepEqual([stage.brushes(), !!viewer.paintHook], [false, false]);
    assert.match(stage.notes()[0], new RegExp(`^LOD\\d, ${size}k vertices: only LOD0 can be painted$`));
  }
  await stage.pickSide('High');
  assert.equal(stage.brushes(), false);
  assert.deepEqual(paints(), []);
  await stage.pickSide('LOD0 22k');
  assert.deepEqual([shownFile(), stage.brushes(), stage.notes()], [BAKE, true, []]);
  paint(stage);
  await stage.pickSide('LOD1 4k');                     // what was painted is saved as the model goes, into the bake
  assert.equal(paints().length, 1);
  assert.ok(paints()[0].includes(`glb=${BAKE}&`), paints()[0]);
  PROJECTION.unmount();
});

test('a LOD\'s model that arrives late is not taken for the bake: switched to and fro while models load, only the bake on screen is painted', async () => {
  const stage = await mount();
  const show = viewer.show;
  const late = [];
  viewer.show = function slow(...args) { return new Promise((resolve) => { late.push(() => resolve(show.apply(viewer, args))); }); };
  try {
    await stage.pickSide('LOD1 4k');
    await stage.pickSide('LOD0 22k');
    await stage.pickSide('LOD2 2k');
    assert.equal(stage.brushes(), false, 'nothing is painted while a model loads');
    for (const arrive of late) { arrive(); await settle(); }
    assert.deepEqual([shownFile(), stage.brushes(), !!viewer.paintHook], [lodGlb(2), false, false]);
  } finally {
    viewer.show = show;
    PROJECTION.unmount();
  }
});

test('back on the bake while its painting is still being saved, its model gone from the viewer: it is read once the save is through', async () => {
  const stage = await mount(undefined, { held: true });
  const url = viewer.shown.at(-1);
  paint(stage);
  await stage.pickSide('LOD1 4k');
  await stage.pickSide('LOD2 2k');
  assert.equal(paints().length, 1, 'on its way');
  viewer.forget(url);                                  // (the viewer keeps two models)
  const shown = viewer.shown.length;
  await stage.pickSide('LOD0 22k');
  assert.deepEqual([viewer.shown.length, stage.brushes()], [shown, false], 'not the file from before the save');
  stage.release();
  await settle();
  assert.deepEqual([shownFile(), stage.brushes()], [BAKE, true]);
  PROJECTION.unmount();
});

test('"Bake the LODs" never replaces the bake: it saves the strokes made a moment ago first, asks nothing, and tells the hub that only the LODs are to do', async () => {
  const stage = await mount([prop('p_1', { have: [], bake: { painted: '1' } })], { held: true });
  assert.deepEqual(stage.bakes(), ['Bake the LODs', 'Bake again']);
  paint(stage);
  await stage.press('Bake the LODs');
  assert.equal(dialogs(), 0, 'no question: nothing is replaced');
  assert.deepEqual([paints().length, hub.calls.length], [1, 1], 'the strokes go first ...');
  assert.deepEqual(stage.bakes(), ['-Bake the LODs', '-Bake again'], '(one press, one job)');
  stage.release();
  await settle();
  assert.deepEqual([hub.calls.at(-1), hub.params], ['POST /api/jobs', { only_lods: ['p_1'] }], '... then the job');
  PROJECTION.unmount();
});

test('"Bake again" beside it asks about a painting that can\'t be kept, and then says that the bake itself is meant', async () => {
  const props = [prop('p_1', { have: [4], bake: { painted: '1' } })];
  const stage = await mount(props);
  hub.props = props;
  await stage.press('Bake again');
  await answerDialog('Cancel');
  assert.deepEqual(hub.calls, []);
  await stage.press('Bake again');
  await answerDialog('Bake again');
  assert.deepEqual([hub.calls, hub.params], [['POST /api/jobs'], { again: true, replace_painting: { p_1: '1' } }]);
  PROJECTION.unmount();
});

/** A bake painted on `kinds`, each with the bake's own map kept. */
const kept = (more = {}, kinds = ['basecolor']) => ({ painted: 7, painted_maps: Object.fromEntries(kinds.map((k) => [k, 'kept'])), ...more });

test('"Bake again" keeps the painting: no question and no yes sent, once the stroke made a moment ago is in the bake', async () => {
  const stage = await mount([prop('p_1')], { held: true });
  paint(stage);
  hub.props = [prop('p_1', { bake: kept() })];
  await stage.press('Bake again');
  assert.deepEqual([dialogs(), hub.params, paints().length], [0, undefined, 1], 'the bake waits for the stroke');
  assert.deepEqual(stage.bakes(), ['-Bake again'], '(one press, one job)');
  stage.release();
  await settle();
  assert.equal(dialogs(), 0);
  assert.deepEqual([hub.calls.at(-1), hub.params], ['POST /api/jobs', { again: true }]);
  PROJECTION.unmount();
});

test('a stroke that could not be saved stops "Bake again", and it is said', async () => {
  const stage = await mount([prop('p_1')]);
  paint(stage);
  hub.refusePaint = 500;
  await stage.press('Bake again');
  hub.refusePaint = 0;
  assert.deepEqual([dialogs(), hub.params, stage.bakes()], [0, undefined, ['Bake again']], 'no job; it can be pressed again');
  hub.props = [prop('p_1', { bake: kept() })];
  await stage.press('Bake again');
  assert.deepEqual([paints().length, hub.params], [2, { again: true }], 'the stroke is sent once more, then the job');
  PROJECTION.unmount();
});

test('strokes the hub refused, still on screen: "Bake again" asks about them, and the yes covers no other painting', async () => {
  const stage = await mount([prop('p_1', { bake: kept() })]);
  paint(stage);
  hub.refusePaint = 409;
  hub.props = [prop('p_1', { bake: kept() })];
  await stage.press('Bake again');
  hub.refusePaint = 0;
  assert.match(document.body.all((e) => e.tagName === 'DIALOG' && e.open)[0].textContent, /Your last strokes could not be saved\./);
  await answerDialog('Bake again');
  assert.deepEqual(hub.params, { again: true });
  PROJECTION.unmount();
});

test('"Bake again" asks where the painting can\'t be kept, says why, and the yes is for the painting there was', async () => {
  const cases = [
    [kept({ settings: { keep_painting: false } }), /Keep my painting is off/],
    [kept({ stats: { resolution: 4096, repacked: true }, settings: { texture_size: 1024 } }), /Texture size or Repack UVs/],
    [kept({ source_retopo: obj(4) }), /another clean mesh/],
    [kept({ painted_maps: { basecolor: 'unknown' } }), /older version/],
  ];
  for (const [bake, why] of cases) {
    const stage = await mount([prop('p_1', { bake })]);
    // Painted on in another tab a moment ago: the question is about that painting too.
    hub.props = [prop('p_1', { bake: { ...bake, painted: 8 } })];
    await stage.press('Bake again');
    const [dialog] = document.body.all((e) => e.tagName === 'DIALOG' && e.open);
    assert.match(dialog.textContent, why);
    assert.match(dialog.textContent, /what you painted on this prop (is replaced\.Keep|can’t be kept, or only in part\.)/);
    // ... and one painted while it is open is not covered: the hub gets the stamp the question was about.
    store.project.props = [prop('p_1', { bake: { ...bake, painted: 9 } })];
    await answerDialog('Bake again');
    assert.deepEqual(hub.params, { again: true, replace_painting: { p_1: 8 } });
  }
  // Another project was opened while the question was on screen: nothing is baked there.
  const stage = await mount([prop('p_1', { bake: cases[0][0] })]);
  hub.props = [prop('p_1', { bake: cases[0][0] })];
  await stage.press('Bake again');
  store.project = { ...store.project, id: 'Others' };
  await answerDialog('Bake again');
  assert.equal(hub.params, undefined);
  PROJECTION.unmount();
});

test('"Keep my painting" is one of the bake settings: on unless switched off, saved like the others', async () => {
  const stage = await mount([prop('p_1')]);
  const on = () => stage.host.byClass('switch').find((e) => /Keep my painting/.test(e.textContent));
  const [input] = on().all((e) => e.tagName === 'INPUT');
  assert.equal(input.checked, true, 'a prop of an older project has no such setting');
  input.checked = false;
  input.fire('change');
  assert.equal(store.project.props[0].projection.settings.keep_painting, false);
  PROJECTION.unmount();
});

test('a job for the LODs takes the brushes away, not the strokes: they are saved, and the model that was painted is the one shown after it', async () => {
  const stage = await mount([prop('p_1', { have: [] })]);
  const url = viewer.shown.at(-1);
  paint(stage);
  const session = viewer.current.userData.paint;
  store.jobs = [hubJob({ id: 'j_9', stage: 'projection', status: 'running', prop_ids: ['p_1'], progress: {}, errors: {} })];
  await stage.update();
  assert.deepEqual([stage.brushes(), paints().length], [false, 1]);
  // Done: the page counts every file of the stage as new (actions.js finishJob), the bake stays the same one.
  store.jobs = [];
  bump('projection', 'p_1');
  store.project.props = [prop('p_1', { bake: { painted: '1' } })];
  await stage.update();
  assert.equal(viewer.shown.at(-1), url, 'not loaded anew');
  assert.equal(viewer.current.userData.paint, session, 'with its strokes, and Ctrl+Z');
  assert.equal(stage.brushes(), true);
  PROJECTION.unmount();
});

test('a save that warned of a LOD whose files are gone: the project is read again, and the LOD can be baked without "Bake again"', async () => {
  const { exportAll } = await load('stages/export.js');
  const saves = [(stage) => stage.host.byClass('sv-export')[0].all((e) => e.dataset.format === 'glb')[0].click(), () => exportAll()];
  for (const save of saves) {
    const stage = await mount([prop('p_1', { bake: { painted: '1' } })]);
    assert.deepEqual(stage.bakes(), ['Bake again']);
    hub.saved = { folder: 'exports/Props', files: ['L_Barrel.glb'], warnings: ['L_Barrel_LOD2 was not saved.'] };
    hub.props = [prop('p_1', { have: [4], bake: { painted: '1' } })];       // (the hub forgot the LOD: projects.py)
    save(stage);
    await settle();
    await stage.update();
    assert.deepEqual([stage.bakes(), stage.sides()], [['Bake the LODs', 'Bake again'], ['High', '[LOD0 22k]', 'LOD1 4k']]);
    // Nothing to warn of: nothing is read again.
    hub.saved = { ...hub.saved, warnings: [] };
    hub.props = [prop('p_1')];
    save(stage);
    await settle();
    await stage.update();
    assert.deepEqual(stage.bakes(), ['Bake the LODs', 'Bake again']);
    PROJECTION.unmount();
  }
});

// ---- what the buttons for every prop ask for --------------------------------------------------------------------------

const deps = (...jobs) => ({ open: () => true, pending: (stage, b) => jobs.includes(`${stage}:${b.id}`) });

test('"Bake N props" and "Project textures" count the props that lack only LODs, and name them: their bakes stay', async () => {
  const props = [prop('p_1', { have: [4] }), prop('done'), prop('off', { on: false, have: [] }),
    prop('stale', { bake: { stale: true } }), prop('new', { bake: { glb: null, lods: [] } })];
  const plan = [['projection', ['p_1', 'stale', 'new'], 'imesh', { only_lods: ['p_1'] }]];
  assert.deepEqual(carryPlan('projection', props, deps()), plan);
  assert.deepEqual(rowPlan('projection', props, deps()), plan);
  assert.equal(planSummary(plan), 'Bakes 2 props and the LODs of 1 prop.');
  assert.equal(planSummary(carryPlan('projection', props.slice(0, 2), deps())), 'Bakes the LODs of 1 prop.');
  assert.deepEqual(carryPlan('projection', props.slice(3), deps()), [['projection', ['stale', 'new'], 'imesh']], 'as without LODs');
  // Not while a job makes what the bake was made from: it is out of date after that.
  for (const stage of ['mesh', 'omnitexture', 'retopo', 'projection']) {
    assert.deepEqual(carryPlan('projection', props.slice(0, 1), deps(`${stage}:p_1`)), [], stage);
  }
  const stage = await mount(props);
  const ctx = { selectedId: 'p_1' };
  assert.equal(PROJECTION.rowAction(ctx).label, 'Bake 3 props');
  await PROJECTION.rowAction(ctx).run();
  assert.deepEqual(hub.params, { only_lods: ['p_1'] });
  store.jobs = [];
  await PROJECTION.enter.run();
  assert.deepEqual(hub.params, { only_lods: ['p_1'] });
  // Only the LODs of the prop on the workbench are left: its own button makes them.
  store.jobs = [];
  store.project.props = props.slice(0, 2);
  await stage.update();
  assert.deepEqual([PROJECTION.rowAction(ctx), stage.bakes()], [null, ['Bake the LODs', 'Bake again']]);
  PROJECTION.unmount();
});

// ---- the buttons, the switch and the toggle ---------------------------------------------------------------------------

test('the panel\'s button in every state', async () => {
  const words = async (p, jobs = [], completed = {}) => {
    const stage = await mount([p]);
    store.jobs = jobs;
    store.completed = completed;
    await stage.update();
    const [status, bakes] = [PROJECTION.status(p), stage.bakes()];
    PROJECTION.unmount();
    return [...bakes, status.state];
  };
  const job = (status) => [hubJob({ id: 'j_9', stage: 'projection', status, prop_ids: ['p_1'], progress: {}, errors: {} })];
  const together = { projection: true };           // the props were baked together before
  const unbaked = () => prop('p_1', { bake: { glb: null, lods: [] } });
  assert.deepEqual(await words(unbaked(), [], together), ['Bake textures', 'idle']);
  assert.deepEqual(await words(prop('p_1', { bake: { stale: true } }), [], together), ['Bake again', 'stale'], 'out of date: all of it anew');
  assert.deepEqual(await words(prop('p_1', { have: [] })), ['Bake the LODs', 'Bake again', 'idle']);
  assert.deepEqual(await words(prop('p_1', { have: [4] })), ['Bake the LODs', 'Bake again', 'idle']);
  assert.deepEqual(await words(prop()), ['Bake again', 'done']);
  assert.deepEqual(await words(prop('p_1', { on: false, have: [] })), ['Bake again', 'done']);
  assert.deepEqual(await words(prop('p_1', { picked: 2, have: [] })), ['Bake again', 'done'], 'nothing smaller');
  assert.deepEqual(await words(prop('p_1', { have: [] }), job('queued')), ['-Waiting…', 'waiting']);
  assert.deepEqual(await words(prop('p_1', { have: [] }), job('running')), ['-Baking…', 'processing']);
  // Out of date with LODs missing: the chip and the tile say the first, as without LODs.
  const stage = await mount([prop('p_1', { have: [], bake: { stale: true } })]);
  assert.match(stage.notes()[0], /bake again$/);
  assert.equal(PROJECTION.status(store.project.props[0]).state, 'stale');
  store.project.props = [prop('p_1', { have: [] })];
  await stage.update();
  assert.deepEqual([stage.notes(), PROJECTION.status(store.project.props[0]).message], [[], 'Its LODs are not baked yet']);
  // Not baked yet, and never baked, "Bake textures" says nothing of a bake to replace.
  store.project.props = [unbaked()];
  store.completed = together;
  await stage.update();
  await stage.press('Bake textures');
  assert.equal(hub.params, undefined);
  PROJECTION.unmount();
});

test('Low becomes a button per LOD once they are baked; the numbers of the one on screen are its own, and a prop without it shows its bake', async () => {
  const stage = await mount([prop('p_1', { have: [] }), prop('p_2')]);
  assert.deepEqual(stage.sides(), ['High', '[Low]']);
  store.project.props[0] = prop('p_1', { have: [2] });
  await stage.update();
  assert.deepEqual(stage.sides(), ['High', '[LOD0 22k]', 'LOD2 2k'], 'one that is missing leaves the other its number');
  store.project.props[0] = prop();
  await stage.update();
  assert.deepEqual(stage.sides(), ['High', '[LOD0 22k]', 'LOD1 4k', 'LOD2 2k']);
  const vertices = () => stage.host.byClass('sv-stats')[0].all((e) => e.tagName === 'DD')[0].textContent;
  assert.equal(vertices(), '22,000');
  await stage.pickSide('LOD2 2k');
  assert.deepEqual([stage.sides()[3], shownFile(), vertices()], ['[LOD2 2k]', lodGlb(2), '2,000']);
  // Switched off with a LOD on screen: the bake is shown, and can be painted.
  const { input } = stage.lods();
  input.checked = false;
  input.fire('change');
  await settle();
  assert.deepEqual([stage.sides(), shownFile(), stage.brushes()], [['High', '[Low]'], BAKE, true]);
  assert.deepEqual(stage.bakes(), ['Bake again']);
  PROJECTION.unmount();
});

test('the toggle is there for a prop with more than one size, and while it is on; its words say what is needed first', async () => {
  const look = async (p) => {
    const stage = await mount([p]);
    const { hidden, input, textContent } = stage.lods();
    PROJECTION.unmount();
    return [!hidden, !!input.checked, textContent.replace('Also bake the smaller sizes as LODs', '').slice(0, 22)];
  };
  const none = { have: [], on: false };
  assert.deepEqual(await look(prop('p_1', none)), [true, false, 'For showing the prop f']);
  assert.deepEqual(await look(prop('p_1', { ...none, sizes: [22] })), [false, false, 'Give this prop a small']);
  assert.deepEqual(await look(prop('p_1', { have: [], sizes: [22] })), [true, true, 'Give this prop a small']);
  assert.deepEqual(await look(prop('p_1', { ...none, picked: 2 })), [true, false, 'Pick your largest size']);
  assert.match(lodsHint(prop()), /its own textures and takes as long as one bake/);
  // Switched on: the button offers the LODs at once, and the setting goes to the hub (nothing else does).
  const stage = await mount([prop('p_1', none)]);
  assert.deepEqual(stage.bakes(), ['Bake again']);
  const { input } = stage.lods();
  input.checked = true;
  input.fire('change');
  await settle();
  assert.deepEqual(stage.bakes(), ['Bake the LODs', 'Bake again']);
  assert.equal(store.project.props[0].projection.settings.lods, true);
  PROJECTION.unmount();
});

test('which LODs a prop has: beside the bake it has now, from the clean meshes it has now, numbered among the sizes it asks for', () => {
  const numbers = (p) => lodsBaked(p).map(({ number, size }) => `${number}:${size}`);
  assert.deepEqual(numbers(prop()), ['1:4', '2:2']);
  assert.deepEqual(numbers(prop('p_1', { on: false })), []);
  assert.deepEqual(numbers(prop('p_1', { bake: { glb: 'projection/bake_002/projection.glb' } })), [], 'of an older bake');
  const other = prop();
  other.projection.lods[0].source_retopo = 'retopo/lato2/4k/retopo.obj';
  assert.deepEqual([numbers(other), lodsMissing(other)], [['2:2'], [4]]);
  assert.deepEqual([bakedSize(prop()), bakedSize({}), lodsMissing({}), lodsBaked({})], [22, null, [], []]);
});

// ---- the bake before (stages/otherbake.js) -------------------------------------------------------------------------------

const SECOND = 'projection/bake_002/projection.glb';
const at = new Date(2026, 4, 3, 14, 5).getTime();
const other = (more = {}) => ({ glb: SECOND, source_mesh: 'mesh/mesh.glb', source_retopo: obj(22), stale: false, maps: [], lods: [],
  stats: { vertices: 22000, resolution: 1024 }, baked_at: at, ...more });
const otherRow = (stage) => stage.host.byClass('sv-other')[0];
const line = (stage) => (otherRow(stage).hidden ? null : otherRow(stage).byClass('hint')[0].textContent);
/** Two bakes, the older one (bake_001) on screen, and the same prop swapped. */
const two = (bake = {}, more = {}) => prop('p_1', { on: false, have: [], bake: { ...bake, previous: other(more) } });
function swapped(p) {
  const { previous, settings, ...shown } = p.projection;
  const { settings: own, ...back } = previous;
  return { ...p, projection: { ...back, settings: { ...settings, ...own }, previous: shown } };
}

test('one quiet button swaps the two bakes: it says which one it brings, and what that one is', async () => {
  const stage = await mount([prop('p_1', { on: false })]);
  assert.deepEqual([stage.bakes(), line(stage)], [['Bake again'], null], 'a prop baked once has none');
  const when = new Date(at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const props = [two({}, { settings: { texture_size: 1024 } })];
  const two1 = await mount(props);
  assert.deepEqual([two1.bakes(), line(two1)], [['Bake again', 'Go to the newer bake'], `1K · baked ${when} · not painted`]);
  hub.other = swapped(props[0]);
  hub.other.projection.previous.painted = 5;
  const pressed = two1.press('Go to the newer bake');
  assert.deepEqual(two1.bakes().map((b) => b[0]), ['-', '-'], 'one press, one swap');
  await pressed;
  await two1.update();
  assert.deepEqual([hub.calls.filter((call) => call.startsWith('POST')), hub.params], [['POST /api/projects/Props/props/p_1/projection/other-bake'], { leave: BAKE, want: SECOND }]);
  assert.deepEqual([dialogs(), shownFile(), two1.brushes()], [0, SECOND, true], 'nothing is asked, and the other one is on screen');
  assert.deepEqual([two1.bakes(), line(two1)], [['Bake again', 'Go back to the bake before'], 'painted']);
  // The panel shows the settings that came with it.
  const size = two1.host.byClass('seg-btn').filter((b) => b.classList.contains('on')).map((b) => b.textContent);
  assert.ok(size.includes('1K') && !size.includes('4K'), size.join());
  PROJECTION.unmount();
});

test('out of date is said, and while a bake of the prop waits or runs the button cannot be pressed and says why', async () => {
  const stage = await mount([two({}, { stale: true, stats: {}, baked_at: null, painted: 3 })]);
  assert.equal(line(stage), 'painted · out of date');
  store.jobs = [hubJob({ id: 'j_1', stage: 'projection', project: 'Props', status: 'queued', prop_ids: ['p_1'], progress: {}, errors: {} })];
  await stage.update();
  assert.ok(stage.bakes().includes('-Go to the newer bake'), stage.bakes().join());
  assert.equal(line(stage), 'Wait until the bake of this prop is done, or cancel it first.');
  store.jobs = [];
  await stage.update();
  assert.ok(stage.bakes().includes('Go to the newer bake'));
  PROJECTION.unmount();
});

test('a stroke made a moment ago is in its bake before the swap; one that cannot be saved stops it', async () => {
  const stage = await mount([two()], { held: true });
  hub.other = swapped(two());
  paint(stage);
  await stage.press('Go to the newer bake');
  assert.deepEqual([hub.calls.length, paints().length], [1, 1], 'it waits for the stroke');
  assert.ok(paints()[0].includes(`glb=${BAKE}&`), paints()[0]);
  stage.release();
  await settle();
  await stage.update();
  assert.deepEqual([hub.calls.length, shownFile()], [2, SECOND]);
  for (const status of [500, 409]) {
    const refused = await mount([two()]);
    hub.other = swapped(two());
    paint(refused);
    hub.refusePaint = status;
    await refused.press('Go to the newer bake');
    hub.refusePaint = 0;
    assert.ok(!hub.calls.some((call) => call.includes('other-bake')), `${status}: this bake stays`);
    assert.deepEqual([shownFile(), refused.brushes()], [BAKE, true]);
  }
  PROJECTION.unmount();
});

const SWAPPING = 'Swapping as soon as what is being saved or exported in this project is done.';
const settingsOf = (stage) => stage.host.byClass('sv-settings')[0];
const sizeButton = (stage, words) => settingsOf(stage).byClass('seg-btn').find((b) => b.textContent === words);

test('while a swap waits for a backup or an export the bake cannot be painted, also not from another prop and back', async () => {
  for (const goes of [true, false]) {
    const props = [two(), prop('p_2', { on: false })];
    const stage = await mount(props);
    hub.other = goes ? swapped(props[0]) : null;
    let done;
    hub.busy = new Promise((resolve) => { done = resolve; });
    await stage.press('Go to the newer bake');
    const waits = () => {
      assert.deepEqual([shownFile(), stage.brushes(), line(stage)], [BAKE, false, SWAPPING]);
      assert.deepEqual(stage.bakes(), ['-Bake again', '-Go to the newer bake']);
      assert.equal(settingsOf(stage).inert, true, 'nor are its settings changed');
    };
    waits();
    await stage.pick('p_2');
    assert.deepEqual([stage.brushes(), stage.bakes(), settingsOf(stage).inert], [true, ['Bake again'], false], 'the other prop is free');
    await stage.pick('p_1');
    waits();
    done();
    await settle();
    await stage.update();
    assert.deepEqual([shownFile(), stage.brushes(), settingsOf(stage).inert, stage.bakes()],
      [goes ? SECOND : BAKE, true, false, ['Bake again', goes ? 'Go back to the bake before' : 'Go to the newer bake']]);
    assert.equal(hub.calls.filter((call) => call.includes('other-bake')).length, 1);
  }
  PROJECTION.unmount();
});

test('a bake setting changed a moment ago is saved before the swap, and one that cannot be saved stops it', async () => {
  const stage = await mount([two()]);
  hub.other = swapped(two());
  sizeButton(stage, '2K').click();
  await stage.press('Go to the newer bake');
  assert.deepEqual(hub.calls.map((call) => call.split(' ')[0]), ['PATCH', 'POST'], 'the setting is of the bake it was made on');
  await stage.update();
  assert.equal(shownFile(), SECOND);

  const held = await mount([two()]);
  hub.other = swapped(two());
  hub.refuseSettings = 409;
  sizeButton(held, '2K').click();
  await held.press('Go to the newer bake');
  assert.ok(!hub.calls.some((call) => call.includes('other-bake')), hub.calls.join());
  assert.deepEqual([shownFile(), held.brushes(), held.bakes()], [BAKE, true, ['Bake again', 'Go to the newer bake']]);
  assert.match(toasts(), /not saved yet, because this project is being backed up.*Nothing was swapped/);
  hub.refuseSettings = 0;
  await held.press('Go to the newer bake');           // (once it can be saved)
  assert.match(hub.calls.at(-1), /other-bake$/);
  PROJECTION.unmount();
});

test('another project opened while the strokes before a swap are saved: nothing is swapped there', async () => {
  const stage = await mount([two()], { held: true });
  paint(stage);
  await stage.press('Go to the newer bake');
  const { project } = store;
  store.project = { ...project, id: 'Copy' };
  stage.release();
  await settle();
  assert.ok(!hub.calls.some((call) => call.includes('other-bake')), hub.calls.join());
  store.project = project;
  PROJECTION.unmount();
});

test('a refused swap leaves the bake on screen, with its brushes', async () => {
  const stage = await mount([two()]);
  await stage.press('Go to the newer bake');
  assert.deepEqual([shownFile(), stage.brushes(), stage.bakes()], [BAKE, true, ['Bake again', 'Go to the newer bake']]);
  PROJECTION.unmount();
});

test('"Bake again" asks before it deletes a bake with painting of its own, and the yes is for that painting', async () => {
  const cases = [
    [{ painted: 8 }, { again: true, replace_other: { p_1: 8 } }],                       // never on this bake
    [{ painted: 8, painting_shared: { of: BAKE, painted: 5 } }, { again: true, replace_other: { p_1: 8 } }],   // painted on since
    [{ painted: 8, painting_shared: { of: BAKE, painted: 8 } }, null],                                         // all of it is on this one too
    [{}, null],
  ];
  for (const [more, yes] of cases) {
    const stage = await mount([two({}, more)]);
    hub.props = [two({}, more)];
    await stage.press('Bake again');
    assert.equal(dialogs(), yes ? 1 : 0, JSON.stringify(more));
    if (yes) {
      assert.match(document.body.all((e) => e.tagName === 'DIALOG' && e.open)[0].textContent, /deletes that other bake for good, with its painting/);
      await answerDialog('Cancel');
      assert.deepEqual(hub.calls, []);
      await stage.press('Bake again');
      store.project.props = [two({}, { painted: 9 })];          // (painted on while it is asked: not covered)
      await answerDialog('Bake again');
    }
    assert.deepEqual(hub.params, yes || { again: true });
  }
  // Both at once: each painting has a yes of its own.
  const both = two({ ...kept(), settings: { keep_painting: false } }, { painted: 8 });
  const stage = await mount([both]);
  hub.props = [both];
  await stage.press('Bake again');
  await answerDialog('Bake again');
  assert.deepEqual(hub.params, { again: true, replace_painting: { p_1: 7 }, replace_other: { p_1: 8 } });
  PROJECTION.unmount();
});
