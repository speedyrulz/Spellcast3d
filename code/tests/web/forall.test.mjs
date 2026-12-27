// One prop's settings for all the others (stages/forall.js) and "Include all | Skip all" (3D-Refine, Omni-Texture), on a
// fake page. First what must never happen: something painted, brushed or refined replaced without a yes, a seed, method
// or prompt taken over, empty sizes spread, a prop at work changed, a prop the question did not name touched. Then the
// question's words and the jobs it asks for. The fake hub has a project of its own, as after a change in another tab.
//   node --test code/tests/web/forall.test.mjs
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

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
  get lastChild() { return this.children.at(-1) ?? null; }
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
  focus() { document.activeElement = this; }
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
globalThis.Node = FakeNode;
globalThis.addEventListener ??= () => {};
globalThis.document = {
  addEventListener() {}, removeEventListener() {},
  hidden: false, activeElement: null, documentElement: { dataset: {} }, body: new FakeEl('body'),
  querySelector: () => null,
  getElementById: (id) => (id === 'toasts' && hub.toasts) || new FakeEl('div'),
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
const { viewer } = await import(VIEWER);
const load = (path) => import(new URL(`../../spellcast/static/js/${path}`, import.meta.url));
const { store } = await load('store.js');
const { flushSettings } = await load('actions.js');
const { SHARED, nameList, planForAll, takenOver } = await load('stages/forall.js');
const { default: PROJECTION } = await load('stages/projection.js');
const { default: MESH } = await load('stages/mesh.js');
const { default: RETOPO } = await load('stages/retopo.js');
const { default: REFINE } = await load('stages/refine.js');
const { default: OMNI } = await load('stages/omnitexture.js');
const { createColumn } = await load('shell/column.js');
const { hubJob } = await import('./hub_job.mjs');

/** A prop with its 3D model, a clean mesh of 2k and a fresh bake; each block takes more in `extra`. */
function prop(id, extra = {}) {
  const block = (name, base) => ({ ...base, ...extra[name], settings: { ...base.settings, ...extra[name]?.settings } });
  return {
    id, name: extra.name || id,
    images: block('images', { chosen: 'images/0001.png', candidates: ['images/0001.png'], views: [], settings: { prompt: id } }),
    mesh: block('mesh', { glb: 'mesh/mesh.glb', source: 'images/0001.png', settings: { seed: 7 } }),
    omnitexture: block('omnitexture', { settings: {} }),
    retopo: block('retopo', {
      obj: 'retopo/2k/triflow.obj', source: 'mesh/mesh.glb', method: 'triflow', accepted: true, stats: { has_uv: true },
      variants: [{ size: 2, obj: 'retopo/2k/triflow.obj', stats: { has_uv: true } }], settings: { method: 'triflow', sizes: [2] },
    }),
    projection: block('projection', {
      glb: 'projection/bake_001/projection.glb', source_mesh: 'mesh/mesh.glb', source_retopo: 'retopo/2k/triflow.obj',
      stale: false, maps: [], stats: {}, settings: {},
    }),
  };
}

// The hub: its own copy of the project's props and its jobs; refuse(prop id): the status a PATCH of it fails with, or 0.
// noJobs: its list of jobs cannot be read.
const hub = { patches: [], jobs: [], props: [], running: [], noJobs: false, refuse: () => 0, toasts: null };
const answer = (body, status = 200) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) });
globalThis.fetch = async (path, init = {}) => {
  const method = init.method || 'GET';
  const body = typeof init.body === 'string' ? JSON.parse(init.body) : null;
  if (path.startsWith('/api/jobs')) {
    if (method !== 'POST') return hub.noJobs ? answer({ error: 'No.' }, 500) : answer(hub.running);
    hub.jobs.push([body.stage, body.prop_ids, body.tool, body.params ?? null]);
    return answer(hubJob({ id: `j_${hub.jobs.length}`, status: 'queued', progress: {}, errors: {}, ...body }));
  }
  const patched = /\/props\/([^/]+)$/.exec(path);
  if (method === 'PATCH' && patched) {
    const status = hub.refuse(patched[1]);
    if (status) return answer({ error: 'No.' }, status);
    hub.patches.push([patched[1], body]);
    const its = onHub(patched[1]);
    for (const [stage, { settings }] of Object.entries(body)) Object.assign(its[stage].settings, settings);
    return answer(its);
  }
  if (method === 'GET' && path === `/api/projects/${store.project.id}`) return answer({ ...store.project, props: hub.props });
  return answer({});
};
const onHub = (id) => hub.props.find((p) => p.id === id);
const toasts = () => hub.toasts.children.map((c) => c.textContent);
const settle = async () => { for (let i = 0; i < 40; i++) await new Promise((resolve) => realTimeout(resolve, 0)); };

let opened = 0;
let onScreen = null;
async function mount(view, props) {
  onScreen?.unmount();
  hub.refuse = () => 0;
  await flushSettings();
  for (const d of document.body.all((e) => e.tagName === 'DIALOG')) d.remove();
  const tool = { state: 'stopped', installed: true, supported: true };
  Object.assign(store, {
    connected: true, jobs: [], jobErrors: {}, completed: {}, bust: {}, openStamp: ++opened,
    status: {
      tools: Object.fromEntries(['qwen', 'pixal3d', 'imesh', 'lato2', 'triflow'].map((t) => [t, { ...tool }])),
      stage_tools: { mesh: ['pixal3d'], omnitexture: ['qwen'] }, install: { running: false, components: {} },
      hi3d: { available: true, code: true },
    },
    project: { id: 'Props', name: 'Props', props, ui: {} },
  });
  Object.assign(hub, { patches: [], jobs: [], props: structuredClone(props), running: [], noJobs: false, refuse: () => 0, toasts: new FakeEl('div') });
  const host = new FakeEl('div');
  const ctx = { selectedId: props[0].id, stageId: view.id, project: store.project, select() {}, goto() {}, moving: false };
  onScreen = view;
  view.mount(host, ctx);
  await settle();
  return { host, ctx, button: () => host.byClass('forall-btn')[0] };
}
const dialog = () => document.body.all((e) => e.tagName === 'DIALOG' && e.open)[0];
const buttons = () => dialog().byClass('btn').filter((b) => !b.hidden).map((b) => b.textContent);
const words = () => dialog().textContent;
async function press(label) {
  dialog().byClass('btn').find((b) => !b.hidden && b.textContent === label).click();
  await settle();
}
const flip = async () => {
  const [input] = dialog().all((e) => e.tagName === 'INPUT');
  input.checked = !input.checked;
  input.fire('change');
  await settle();
};
const get = (id) => store.project.props.find((p) => p.id === id);
const jobOn = (id, stage) => hubJob({ id: 'x', project: 'Props', stage, status: 'running', prop_ids: [id], progress: {}, errors: {} });
const deps = { pending: () => false, open: () => true, multiview: false };
const plan = (stage, props, more = {}) => planForAll(stage, props[0], props, { deps, held: () => false, ...more });
const idsOf = (p) => p.plan.flatMap(([, ids]) => ids);

test('what is taken over: no seed, prompt, method, refine pass or example; only what differs is sent', () => {
  const from = prop('a', { mesh: { settings: { resolution: 1024, refine_chosen: true, refine_passes: [1024] } } });
  assert.deepEqual(takenOver('mesh', from), { ...SHARED.mesh, resolution: 1024 });
  assert.deepEqual(plan('mesh', [from, prop('b')]).set.map((s) => s.patch), [{ resolution: 1024 }]);
  assert.deepEqual(Object.keys(takenOver('retopo', from)), ['sizes', 'size_boxes']);
  const auto = plan('projection', [prop('a'), prop('b', { projection: { settings: { ray_distance: 1.5 } } })]);
  assert.deepEqual(auto.set.map((s) => s.patch), [{ ray_distance: null }], 'Automatic is a setting too');
});

test('empty sizes never spread, neither from a prop nor onto one that is skipped', async () => {
  const skipped = prop('b', { retopo: { settings: { sizes: [] } } });
  assert.equal(plan('retopo', [skipped, prop('a')]), null);
  const to = plan('retopo', [prop('a', { retopo: { settings: { sizes: [4] } } }), skipped, prop('c')]);
  assert.deepEqual([to.set.map((s) => s.prop.id), to.left.map((l) => l.prop.id), idsOf(to)], [['c'], ['b'], ['a', 'c']]);
  const { button } = await mount(RETOPO, [skipped, prop('a')]);
  assert.deepEqual([button().disabled, button().title], [true, 'Type a size into a box on this prop’s tile first']);
});

test('a prop at work and a tileable texture are left as they are, and named', () => {
  const texture = prop('t', { images: { settings: { tileable: true } } });
  const got = plan('projection', [prop('a', { projection: { settings: { quality: 3 } } }), prop('b'), prop('c'), texture], { held: (id) => id === 'b' });
  assert.deepEqual([got.set.map((s) => s.prop.id), got.left.map((l) => [l.prop.id, l.why]), idsOf(got)],
    [['c'], [['b', 'being worked on'], ['t', 'a tileable texture']], ['a', 'c']]);
});

test('hand work is made again only with a yes: a painting, brushes, a refinement, a mesh shaped in the viewer', () => {
  const change = { mesh: { settings: { resolution: 1024 } }, retopo: { settings: { sizes: [4] } }, projection: { settings: { quality: 3 } } };
  const cases = [
    ['mesh', { mesh: { sculpted: 5 } }], ['mesh', { mesh: { refined: { passes: [1536] } } }], ['mesh', { omnitexture: { painted: true } }],
    ['mesh', { projection: { painted: '1' } }], ['mesh', { omnitexture: { repaints: [{}] } }],
    ['mesh', { retopo: { kept: { imesh: { obj: 'retopo/retopo.obj', variants: [{ size: 2, obj: 'retopo/retopo.obj' }] } } } }], ['retopo', { projection: { painted: '1' } }],
    ['retopo', { retopo: { variants: [{ size: 2, obj: 'retopo/retopo.obj' }], obj: 'retopo/retopo.obj' } }],
    ['projection', { projection: { painted: '1' } }],
  ];
  for (const [stage, extra] of cases) {
    const props = [prop('a', change), prop('b', extra)];
    const no = plan(stage, props);
    assert.deepEqual([idsOf(no), no.hand.map((p) => p.id)], [['a'], ['b']], `${stage} ${JSON.stringify(extra)}`);
    // (sizes alone can put a painted bake out of date: they wait for the yes; other settings change nothing made)
    assert.equal(no.set.length, stage === 'retopo' ? 0 : 1);
    const yes = plan(stage, props, { withHand: true });
    assert.deepEqual([idsOf(yes), yes.set.length], [['a', 'b'], 1]);
  }
});

test('an imported model is never made again, and a prop without a bake is not baked by this', () => {
  assert.deepEqual(idsOf(plan('mesh', [prop('a'), prop('b', { mesh: { imported: {} } }), prop('c', { mesh: { glb: null } })])), ['a']);
  assert.deepEqual(idsOf(plan('projection', [prop('a'), prop('b', { projection: { glb: null } }), prop('c', { retopo: { stale: true } })])), ['a']);
});

test('Projection: the question names everything, "Use them" bakes nothing, the other button bakes the props themselves again', async () => {
  const props = () => [prop('Barrel', { projection: { settings: { quality: 3 } } }), prop('Chest'), prop('Lamp', { projection: { painted: '1' } })];
  const { button } = await mount(PROJECTION, props());
  button().click();
  await settle();
  assert.match(words(), /Use Barrel’s bake settings for all props\?/);
  assert.match(words(), /Replaces the settings of 2 props: Chest and Lamp\./);
  assert.match(words(), /Also Lamp, which you painted/);
  assert.deepEqual(buttons(), ['Cancel', 'Use them', 'Use them and bake 2 props again now']);
  await press('Cancel');
  assert.deepEqual([hub.patches, hub.jobs, get('Chest').projection.settings], [[], [], {}]);
  button().click();
  await settle();
  await press('Use them');
  assert.deepEqual(hub.jobs, []);
  assert.deepEqual(hub.patches.map(([id, b]) => [id, b]), ['Chest', 'Lamp'].map((id) => [id, { projection: { settings: { quality: 3 } } }]));
  button().click();
  await settle();
  assert.deepEqual(buttons(), ['Cancel', 'Bake 2 props again now'], 'all have them already: only the bake is offered');
  await flip();
  await press('Bake 3 props again now');
  assert.deepEqual(hub.jobs, [['projection', ['Barrel', 'Chest', 'Lamp'], 'imesh', { again: true }]]);
});

test('a job that begins, a prop deleted or another project opened while the question is open', async () => {
  const props = [prop('a', { projection: { settings: { quality: 3 } } }), prop('b'), prop('c'), prop('d')];
  const { button } = await mount(PROJECTION, props);
  button().click();
  await settle();
  hub.running = [jobOn('b', 'mesh')];
  hub.props = hub.props.filter((p) => p.id !== 'c');
  await press('Use them and bake 4 props again now');
  assert.deepEqual([hub.patches.map(([id]) => id), hub.jobs.map(([, ids]) => ids)], [['d'], [['a', 'd']]]);
  const again = await mount(PROJECTION, [prop('a', { projection: { settings: { quality: 3 } } }), prop('b')]);
  again.button().click();
  await settle();
  store.project = { id: 'Other', name: 'Other', props: [prop('b')], ui: {} };
  await press('Use them and bake 2 props again now');
  assert.deepEqual([hub.patches, hub.jobs], [[], []]);
});

test('3D: the models without textures while Textures now is NO; Retopo: one job per method, only the sizes that lack', async () => {
  const { button } = await mount(MESH, [prop('a', { mesh: { settings: { resolution: 1024 } } }), prop('b')]);
  store.project.ui.textures = { mesh: false };
  button().click();
  await settle();
  assert.match(words(), /without textures \(Textures now: NO\)/);
  await press('Use them and make 2 3D models again now');
  assert.deepEqual(hub.jobs, [['mesh', ['a', 'b'], 'pixal3d', { textured: false }]]);
  assert.equal(get('b').mesh.settings.seed, 7);
  const retopo = await mount(RETOPO, [prop('a', { retopo: { settings: { sizes: [2, 4] } } }),
    prop('b', { retopo: { settings: { method: 'imesh' } } }), prop('c')]);
  retopo.button().click();
  await settle();
  await press('Use them and make the clean meshes 3 props lack now');
  assert.deepEqual(hub.jobs, [['retopo', ['a', 'c'], 'triflow', null], ['retopo', ['b'], 'imesh', null]]);
  assert.deepEqual([get('b').retopo.settings.method, get('b').retopo.settings.sizes], ['imesh', [2, 4]]);
});

test('the question starts on Cancel, and a double click asks once', async () => {
  for (const [view, stage, settings] of [[MESH, 'mesh', { resolution: 1024 }], [RETOPO, 'retopo', { sizes: [4] }], [PROJECTION, 'projection', { quality: 3 }]]) {
    const { button } = await mount(view, [prop('a', { [stage]: { settings } }), prop('b')]);
    button().click();
    button().click();
    await settle();
    assert.equal(document.body.all((e) => e.tagName === 'DIALOG' && e.open).length, 1);
    assert.equal(document.activeElement.textContent, 'Cancel', stage);
    await press('Cancel');
  }
});

test('Retopo: only props worked on by hand have other sizes - said so, and named at the end when they were left out', async () => {
  const props = () => [prop('a', { retopo: { settings: { sizes: [2, 4] } } }), prop('b', { projection: { painted: '1' } })];
  const { button } = await mount(RETOPO, props());
  button().click();
  await settle();
  assert.match(words(), /Only props you painted or shaped by hand have other sizes\. Switch them on below\./);
  assert.doesNotMatch(words(), /have these sizes already/);
  assert.match(words(), /Props may switch to another clean mesh\. Their bakes are then out of date\./);
  assert.match(words(), /Also b, which you painted or shaped by hand/);
  await press('Make the clean meshes 1 prop lacks now');
  assert.deepEqual([hub.patches, hub.jobs.map(([, ids]) => ids)], [[], [['a']]]);
  assert.match(toasts().at(-1), /Left as they are: b \(painted or shaped by hand\)/);
  const again = await mount(RETOPO, props());
  again.button().click();
  await settle();
  await flip();
  assert.match(words(), /Replaces the sizes of 1 prop: b\./);
  await press('Use them');
  assert.deepEqual(hub.patches.map(([id]) => id), ['b']);
});

test('props left out are never said to have the same settings', async () => {
  const other = { mesh: { settings: { resolution: 1024 } }, retopo: { settings: { sizes: [4] } }, projection: { settings: { quality: 3 } } };
  for (const [view, stage] of [[MESH, 'mesh'], [PROJECTION, 'projection']]) {
    const { button } = await mount(view, [prop('a', { [stage]: other[stage] }), prop('b')]);
    hub.running = [jobOn('b', 'mesh')];
    button().click();
    await settle();
    assert.match(words(), /None of the other props can be changed now\./, stage);
    assert.match(words(), /Left as they are: b \(being worked on\)\./);
    assert.doesNotMatch(words(), /already/);
    await press('Cancel');
    // One that has them, and one at work that has others.
    const some = await mount(view, [prop('a', { [stage]: other[stage] }), prop('b'), prop('c', { [stage]: other[stage] })]);
    hub.running = [jobOn('b', 'mesh')];
    some.button().click();
    await settle();
    assert.match(words(), /The other props that can be changed have these settings already\./, stage);
    await press('Cancel');
  }
  const skipped = prop('b', { retopo: { settings: { sizes: [] } } });
  const retopo = await mount(RETOPO, [prop('a'), skipped]);
  retopo.button().click();
  await settle();
  assert.equal(dialog(), undefined);
  assert.match(toasts().at(-1), /None of the other props can be changed now\. Left as they are: b \(its boxes are empty: skipped\)\./);
  const hand = await mount(RETOPO, [prop('a', { retopo: { settings: { sizes: [2, 4] } } }), skipped, prop('c', { projection: { painted: '1' } })]);
  hand.button().click();
  await settle();
  assert.match(words(), /Of the props that can be changed, only those you painted or shaped by hand have other sizes\./);
  await press('Cancel');
});

test('the props that would be made again are named, the one shown first', async () => {
  const mesh = await mount(MESH, [prop('Barrel'), prop('Chest', { mesh: { glb: null } })]);
  mesh.button().click();
  await settle();
  assert.deepEqual(buttons(), ['Cancel', 'Make 1 3D model again now']);
  assert.match(words(), /Would be made again: Barrel itself\./);
  await press('Cancel');
  const bake = await mount(PROJECTION, [prop('Barrel'), prop('Chest'), prop('Lamp', { projection: { painted: '1' } })]);
  bake.button().click();
  await settle();
  assert.match(words(), /Would be baked again: Barrel itself and Chest\./);
  await flip();
  assert.match(words(), /Would be baked again: Barrel itself, Chest and Lamp\./, 'with those switched on');
  await press('Cancel');
  const retopo = await mount(RETOPO, [prop('Barrel', { retopo: { settings: { sizes: [2, 4] } } }), prop('Chest')]);
  retopo.button().click();
  await settle();
  assert.match(words(), /Clean meshes would be made for Barrel itself and Chest\./);
  await press('Cancel');
});

test('without the list of jobs nothing is asked and nothing is changed', async () => {
  const { button } = await mount(PROJECTION, [prop('a', { projection: { settings: { quality: 3 } } }), prop('b')]);
  hub.noJobs = true;
  button().click();
  await settle();
  assert.equal(dialog(), undefined);
  assert.match(toasts().at(-1), /Could not check which props are being worked on/);
  hub.noJobs = false;
  button().click();
  await settle();
  hub.noJobs = true;                         // (and once more at the answer)
  await press('Use them and bake 2 props again now');
  assert.deepEqual([hub.patches, hub.jobs], [[], []]);
  assert.match(toasts().at(-1), /so nothing was changed/);
});

test('what the new settings change at once is said: bakes of another clean mesh, LODs switched off, views Hi3D does not read', async () => {
  const retopo = await mount(RETOPO, [prop('a', { retopo: { settings: { sizes: [4] }, variants: [{ size: 4, obj: 'x.obj' }], obj: 'x.obj' } }),
    prop('b', { mesh: { glb: null } })]);
  retopo.button().click();
  await settle();
  assert.deepEqual(buttons(), ['Cancel', 'Use them']);
  assert.match(words(), /Props may switch to another clean mesh\. Their bakes are then out of date\./, 'with nothing to make too');
  await press('Cancel');
  const lods = [{ size: 1, of: 'projection/bake_001/projection.glb' }];
  const bake = await mount(PROJECTION, [prop('a'), prop('b', { projection: { lods, settings: { lods: true } } }), prop('c', { projection: { settings: { lods: true } } })]);
  bake.button().click();
  await settle();
  assert.match(words(), /LODs you baked for 1 prop are no longer exported\./);
  await press('Cancel');
  const views = ['front', 'back'].map((view) => ({ view, src: 'images/0001.png', rect: null }));
  const mesh = await mount(MESH, [prop('a', { mesh: { settings: { geometry: 'hi3d' } } }), prop('b', { images: { views } })]);
  mesh.button().click();
  await settle();
  assert.match(words(), /The old models cannot be brought back\./);
  assert.match(words(), /Hi3D works from the front picture alone: the other views of b are not used\./);
  await press('Cancel');
});

test('Hi3D without its models: their download is asked for after the answer, and a no changes nothing', async () => {
  const { button } = await mount(MESH, [prop('a', { mesh: { settings: { geometry: 'hi3d' } } }), prop('b')]);
  store.status.hi3d = { available: false, code: true };
  button().click();
  await settle();
  assert.match(words(), /3D settings for all props\?/, 'this question first');
  await press('Use them');
  assert.match(words(), /Use Hi3D for this prop\?/);
  await press('Cancel');
  assert.deepEqual([hub.patches, hub.jobs], [[], []]);
});

test('painted in another tab: found as the button is pressed, and once more at the answer', async () => {
  const props = () => [prop('a', { projection: { settings: { quality: 3 } } }), prop('b'), prop('c'), prop('d', { projection: { painted: '1' } })];
  const { button } = await mount(PROJECTION, props());
  onHub('b').projection.painted = '1';
  button().click();
  await settle();
  assert.match(words(), /Also b and d, which you painted/);
  onHub('c').projection.painted = '1';
  await flip();                              // (yes to b and d: c was not in the question)
  await press('Use them and bake 4 props again now');
  assert.deepEqual(hub.jobs.map(([, ids]) => ids), [['a', 'b', 'd']]);
  assert.match(toasts().at(-1), /Not made again: c \(painted\)\./);
  const sizes = await mount(RETOPO, [prop('a', { retopo: { settings: { sizes: [4] } } }), prop('b'), prop('c', { projection: { painted: '1' } })]);
  sizes.button().click();
  await settle();
  onHub('b').projection.painted = '1';
  await flip();
  await press('Use them');
  assert.deepEqual(hub.patches.map(([id]) => id), ['c'], 'sizes alone can put its painted bake out of date');
});

test('a prop added while the question is open gets nothing; other settings of the prop itself by then: nothing is changed', async () => {
  const props = () => [prop('a', { projection: { settings: { quality: 3 } } }), prop('b')];
  const { button } = await mount(PROJECTION, props());
  button().click();
  await settle();
  hub.props.push(prop('new'));
  await press('Use them and bake 2 props again now');
  assert.deepEqual([hub.patches.map(([id]) => id), hub.jobs.map(([, ids]) => ids)], [['b'], [['a', 'b']]]);
  const again = await mount(PROJECTION, props());
  again.button().click();
  await settle();
  onHub('a').projection.settings.quality = 1;
  await press('Use them and bake 2 props again now');
  assert.deepEqual([hub.patches, hub.jobs], [[], []]);
  assert.match(toasts().at(-1), /are others by now, so nothing was changed/);
});

test('a save that is refused or fails is never called done, and its prop is not made again', async () => {
  const props = () => [prop('a', { projection: { settings: { quality: 3 } } }), prop('b')];
  for (const [status, jobs] of [[404, [['a']]], [500, []], [0, []]]) {
    const { button } = await mount(PROJECTION, props());
    button().click();
    await settle();
    const real = globalThis.fetch;
    if (status) hub.refuse = () => status;
    else globalThis.fetch = (path, init = {}) => (init.method === 'PATCH' ? Promise.reject(new TypeError('gone')) : real(path, init));
    await press('Use them and bake 2 props again now');
    assert.deepEqual(hub.jobs.map(([, ids]) => ids), jobs, `status ${status}`);
    assert.ok(!toasts().some((t) => /Bake settings set/.test(t)), toasts().join(' | '));
    globalThis.fetch = real;
  }
});

test('every prop worked on by hand is named, however many', async () => {
  const many = Array.from({ length: 9 }, (_, i) => prop(`P${i + 1}`, { projection: { painted: '1' } }));
  const { button } = await mount(PROJECTION, [prop('a', { projection: { settings: { quality: 3 } } }), ...many]);
  button().click();
  await settle();
  assert.match(words(), /Also P1, P2, P3, P4, P5, P6, P7, P8 and P9, which you painted/);
  await press('Cancel');
});

test('alone in its project, a prop has no such button', async () => {
  for (const view of [MESH, RETOPO, PROJECTION]) assert.equal((await mount(view, [prop('a')])).button().hidden, true, view.id);
});

test('3D-Refine: Include all keeps each prop\'s grid, leaves out what cannot be refined; Skip all takes the choice back', async () => {
  const old = prop('c', { mesh: { source: 'images/0009.png' } });
  await mount(REFINE, [prop('a'), prop('b', { mesh: { settings: { refine_passes: [1024] } } }), old]);
  assert.deepEqual(REFINE.allChoice(), { include: true, skip: false });
  REFINE.chooseAll(true);
  await flushSettings();
  assert.deepEqual(hub.patches, [['a', { mesh: { settings: { refine_chosen: true } } }], ['b', { mesh: { settings: { refine_chosen: true } } }]]);
  assert.deepEqual(REFINE.allChoice(), { include: false, skip: true });
  REFINE.chooseAll(false);
  assert.deepEqual(store.project.props.map((p) => p.mesh.settings.refine_chosen), [false, false, undefined]);
  assert.deepEqual(hub.jobs, []);
});

test('Omni-Texture: Include all and Skip all start nothing; one that puts a painted bake out of date asks first', async () => {
  const bakedWith = (glb, more = {}) => prop('b', {
    omnitexture: { glb: 'omnitexture/omni.glb', source_mesh: 'mesh/mesh.glb', views: [{}], settings: { chosen: true } },
    projection: { source_mesh: glb, painted: '1', ...more },
  });
  await mount(OMNI, [prop('a'), bakedWith('omnitexture/omni.glb')]);
  await OMNI.chooseAll(true);
  assert.deepEqual([dialog(), get('a').omnitexture.settings.chosen], [undefined, true], 'nothing of b changes: no question');
  OMNI.chooseAll(false);
  await settle();
  assert.match(words(), /You painted on the bake of b\./);
  assert.equal(document.activeElement.textContent, 'Cancel');
  await press('Cancel');
  assert.deepEqual(store.project.props.map((p) => p.omnitexture.settings.chosen), [true, true]);
  OMNI.chooseAll(false);
  await settle();
  await press('Skip all');
  assert.deepEqual(store.project.props.map((p) => p.omnitexture.settings.chosen), [false, false]);
  assert.deepEqual(hub.jobs, []);
});

test('Omni-Texture: a prop another job works on is left as it is, and named', async () => {
  const chosen = { omnitexture: { settings: { chosen: true } } };
  await mount(OMNI, [prop('a', chosen), prop('b', chosen)]);
  store.jobs = [jobOn('b', 'projection')];
  await OMNI.chooseAll(false);
  assert.deepEqual(store.project.props.map((p) => p.omnitexture.settings.chosen), [false, true]);
  assert.match(toasts().at(-1), /Left as they are, being worked on: b\./);
  assert.deepEqual(OMNI.allChoice(), { include: true, skip: false });
});

test('the row over the props shows only in a stage that offers it; each button only while it would change a prop', () => {
  const pressed = [];
  const column = createColumn({ list: { el: new FakeEl('div'), tail: new FakeEl('div') }, statusLine: { el: new FakeEl('div') } },
    { go() {}, cta() {}, plus() {}, row() {}, all: (on) => pressed.push(on) });
  const [row] = column.el.byClass('col-all');
  const ctx = { stageId: 'refine', selectedId: null };
  column.render({ allChoice: () => ({ include: true, skip: false }) }, ctx);
  assert.deepEqual([row.hidden, row.children.map((b) => [b.textContent, b.disabled])], [false, [['Include all', false], ['Skip all', true]]]);
  row.children[0].click();
  assert.deepEqual(pressed, [true]);
  column.render({}, ctx);
  assert.equal(row.hidden, true);
});

test('a long list of names is cut', () => {
  const named = (n) => Array.from({ length: n }, (_, i) => ({ name: `P${i + 1}` }));
  assert.deepEqual([1, 2, 6, 8].map((n) => nameList(named(n))), ['P1', 'P1 and P2', 'P1, P2, P3, P4, P5 and P6', 'P1, P2, P3, P4, P5 and 3 more']);
});

// ---- the buttons for every prop and what was made by hand (stages/handmade.js) ---------------------------------------

/** Presses the stage's own button of the stage on screen, or what `press` runs. */
async function go(view, props, className) {
  const { host } = await mount(view, props);
  host.byClass(className)[0].click();
  await settle();
}
const sent = () => hub.jobs.map(([stage, ids]) => [stage, ids]);
const stale = { images: { chosen: 'images/0002.png', candidates: ['images/0001.png', 'images/0002.png'] } };
const shaped = { obj: 'retopo/retopo.obj', method: 'imesh', settings: { method: 'imesh' },
  variants: [{ size: 2, obj: 'retopo/retopo.obj', stats: { has_uv: true } }] };

test('"Generate All 3D again" names the props worked on by hand and leaves them out unless switched on', async () => {
  const props = () => [prop('Barrel'), prop('Chest', { mesh: { sculpted: 5 } }), prop('Lamp', { omnitexture: { painted: true } })];
  await go(MESH, props(), 'ms-go');
  assert.match(words(), /Make the 3D model again\?/);
  assert.match(words(), /Also Chest and Lamp, which you worked on or refined/);
  assert.doesNotMatch(words(), /refined ones too/);
  await press('Make them again');
  assert.deepEqual(sent(), [['mesh', ['Barrel']]]);
  assert.match(toasts().join(), /Left as they are: Chest and Lamp \(worked on or refined\)\./);
  await go(MESH, props(), 'ms-go');
  await flip();
  assert.match(words(), /Make 3 3D models again\?/);
  await press('Make them again');
  assert.deepEqual(sent(), [['mesh', ['Barrel', 'Chest', 'Lamp']]]);
});

test('every prop made by hand: nothing to press until they are switched on', async () => {
  await go(MESH, [prop('a', { mesh: { sculpted: 5 } }), prop('b', { projection: { painted: '1' } })], 'ms-go');
  assert.match(words(), /Only props you worked on or refined are left\. Switch them on below\./);
  assert.deepEqual(buttons(), ['Cancel']);
  await flip();
  assert.deepEqual(buttons(), ['Cancel', 'Make them again']);
  await press('Cancel');
  assert.deepEqual(hub.jobs, []);
});

test('the plain "Generate All 3D" and the way on to Retopo ask before an out-of-date sculpted model is made anew', async () => {
  const props = () => [prop('New', { mesh: { glb: null } }), prop('Chest', { ...stale, mesh: { sculpted: 5 } })];
  await go(MESH, props(), 'ms-go');
  assert.match(words(), /Also Chest, which you worked on or refined/);
  await press('Make the 3D model');
  assert.deepEqual(sent(), [['mesh', ['New']]]);
  await mount(MESH, props());
  const carried = RETOPO.enter.run();
  await settle();
  assert.match(words(), /Also Chest,/);
  await press('Make the 3D model');
  await carried;
  assert.deepEqual(sent(), [['mesh', ['New']]]);
});

test('"Retopo All" names a shaped mesh whose 3D model is newer, not one it only adds a size to', async () => {
  const old = prop('Chest', { retopo: { ...shaped, stale: true } });
  await go(RETOPO, [prop('New', { retopo: { obj: null, variants: [] } }), old], 'rt-go');
  assert.match(words(), /Also Chest, which you shaped by hand/);
  await press('Retopologize 1 prop');
  assert.deepEqual(sent(), [['retopo', ['New']]]);
  await go(RETOPO, [prop('Chest', { retopo: { ...shaped, settings: { method: 'imesh', sizes: [2, 4] } } })], 'rt-go');
  assert.equal(dialog(), undefined);
  assert.deepEqual(sent(), [['retopo', ['Chest']]]);
});

test('"Retopo All again" names shaped meshes and painted bakes', async () => {
  await go(RETOPO, [prop('Barrel'), prop('Chest', { retopo: shaped }), prop('Lamp', { projection: { painted: '1' } })], 'rt-go');
  assert.match(words(), /Retopologize 1 prop again\?/);
  assert.match(words(), /Also Chest and Lamp, which you painted or shaped by hand/);
  await press('Make them again');
  assert.deepEqual(sent(), [['retopo', ['Barrel']]]);
});

test('the bakes of every prop name the painted ones; one painted elsewhere while the question is open is not baked', async () => {
  const unbaked = { projection: { glb: null } };
  const props = () => [prop('New', unbaked), prop('Other', unbaked), prop('Lamp', { projection: { painted: '1', stale: true } })];
  await mount(PROJECTION, props());
  for (const run of [() => PROJECTION.enter.run(), () => PROJECTION.rowAction().run()]) {
    hub.jobs = [];
    hub.props = structuredClone(props());
    const done = run();
    await settle();
    assert.match(words(), /Also Lamp, which you painted/);
    onHub('Other').projection = { ...onHub('New').projection, glb: 'projection/bake_001/projection.glb', stale: true, painted: '2' };
    await press('Bake 2 props');
    await done;
    assert.deepEqual(sent(), [['projection', ['New']]]);
  }
});

test('with nothing made by hand the buttons do what they did', async () => {
  await go(MESH, [prop('a', { mesh: { glb: null } })], 'ms-go');
  assert.equal(dialog(), undefined);
  assert.deepEqual(sent(), [['mesh', ['a']]]);
  await go(MESH, [prop('a')], 'ms-go');
  assert.match(words(), /replaces them, refined ones too/);
  assert.deepEqual(buttons(), ['Cancel', 'Make them again']);
  await press('Cancel');
});
