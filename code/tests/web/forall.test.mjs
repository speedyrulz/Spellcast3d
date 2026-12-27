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
const { cancelJob, completeStages, flushSettings, pollJobs, startForAll } = await load('actions.js');
const { SHARED, nameList, planForAll, takenOver } = await load('stages/forall.js');
const { nightPlan } = await load('stages/onego.js');
const { pending } = await load('pending.js');
const { takePastErrors } = await load('pasterrors.js');
const { newTracker, track } = await load('shell/alerts.js');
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
// noJobs: its list of jobs cannot be read. after: what each job names as before it; refuseJob(body): why one is refused.
const hub = { patches: [], jobs: [], after: [], cancelled: [], props: [], running: [], noJobs: false, refuse: () => 0, refuseJob: () => '', toasts: null };
const answer = (body, status = 200) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) });
globalThis.fetch = async (path, init = {}) => {
  const method = init.method || 'GET';
  const body = typeof init.body === 'string' ? JSON.parse(init.body) : null;
  const stopped = /^\/api\/jobs\/([^/]+)\/cancel$/.exec(path);
  if (stopped) {
    hub.cancelled.push(stopped[1]);
    hub.running = hub.running.map((j) => (j.id === stopped[1] ? hubJob({ ...j, status: 'cancelled' }) : j));
    return answer(hub.running.find((j) => j.id === stopped[1]));
  }
  if (path.startsWith('/api/jobs')) {
    if (method !== 'POST') return hub.noJobs ? answer({ error: 'No.' }, 500) : answer(hub.running);
    if (hub.refuseJob(body)) return answer({ detail: hub.refuseJob(body) }, 409);
    hub.after.push(body.after ?? null);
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
// Lets the page finish what it does by itself. Few of the rounds wait for a timer: on Windows each of those takes 16 ms.
const settle = async () => {
  for (let i = 0; i < 40; i++) await new Promise((resolve) => (i % 8 ? setImmediate(resolve) : realTimeout(resolve, 0)));
};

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
  Object.assign(hub, { patches: [], jobs: [], after: [], cancelled: [], props: structuredClone(props), running: [], noJobs: false, refuse: () => 0, refuseJob: () => '', toasts: new FakeEl('div') });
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

test('a baked prop whose several clean meshes were made again is not baked by this until one is picked', () => {
  const several = (accepted) => prop('b', { retopo: { accepted, settings: { sizes: [1, 2] },
    variants: [1, 2].map((size) => ({ size, obj: `retopo/${size}k/triflow.obj`, stats: { has_uv: true } })) }, projection: { stale: true } });
  assert.deepEqual(idsOf(plan('projection', [prop('a'), several(false)])), ['a']);
  assert.deepEqual(idsOf(plan('projection', [prop('a'), several(true)])), ['a', 'b']);
});

test('the prop\'s own bake button waits too while its several clean meshes are made again', async () => {
  const several = prop('b', { retopo: { settings: { sizes: [1, 2] }, variants: [1, 2].map((size) => ({ size, obj: `retopo/${size}k/triflow.obj` })) } });
  const { host, ctx } = await mount(PROJECTION, [several]);
  const why = () => host.byClass('sv-why').filter((e) => !e.hidden).map((e) => e.textContent);
  assert.deepEqual(why(), []);
  store.jobs = [jobOn('b', 'retopo')];
  PROJECTION.update(ctx);
  assert.deepEqual(why(), ['Its clean meshes are being made: pick a size in Retopo when they are done, then bake.']);
  assert.equal(host.all((e) => e.classList.contains('sv-wide') && e.classList.contains('btn')).find((b) => /[Bb]ake/.test(b.textContent)).disabled, true);
  store.jobs = [];
  PROJECTION.update(ctx);
  assert.deepEqual(why(), []);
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
  assert.deepEqual(hub.jobs, [['projection', ['Barrel', 'Chest', 'Lamp'], 'imesh', { again: true, replace_painting: { Lamp: '1' } }]]);
});

/** A bake at 4K painted on its base colour, which the next bake keeps unless `more` says otherwise. */
const kept = (more = {}) => ({ painted: 5, painted_maps: { basecolor: 'kept' }, stats: { resolution: 4096, repacked: true }, ...more });

test('a painting that is kept needs no question: baked again with the others, and no yes is sent', async () => {
  const props = () => [prop('Barrel', { projection: { settings: { quality: 3 } } }), prop('Chest'), prop('Lamp', { projection: kept() })];
  const { button } = await mount(PROJECTION, props());
  button().click();
  await settle();
  assert.doesNotMatch(words(), /which you painted/);
  await press('Use them and bake 3 props again now');
  assert.deepEqual(hub.jobs, [['projection', ['Barrel', 'Chest', 'Lamp'], 'imesh', { again: true }]]);
  // "Bake N props" and the way on to Projection
  const old = () => [prop('New', { projection: { glb: null } }), prop('Lamp', { projection: kept({ stale: true }) }),
    prop('Off', { projection: kept({ stale: true, settings: { keep_painting: false } }) })];
  await mount(PROJECTION, old().slice(0, 2));
  await PROJECTION.enter.run();
  assert.equal(dialog(), undefined);
  assert.deepEqual(hub.jobs, [['projection', ['New', 'Lamp'], 'imesh', null]]);
  // Switched off for one of them: that one is named, and the yes says which painting it is about.
  for (const [run, jobs] of [[async () => {}, [['projection', ['New', 'Lamp'], 'imesh', null]]],
    [flip, [['projection', ['New', 'Lamp', 'Off'], 'imesh', { replace_painting: { Off: 5 } }]]]]) {
    await mount(PROJECTION, old());
    const done = PROJECTION.enter.run();
    await settle();
    assert.match(words(), /Also Off, which you painted/);
    await run();
    onHub('Off').projection.painted = 6;             // (another tab: the hub will refuse to replace that one)
    await press(jobs[0][1].length === 3 ? 'Bake 3 props' : 'Bake 2 props');
    await done;
    assert.deepEqual(hub.jobs, jobs);
  }
});

test('settings for all props: a painting is judged with the settings its prop is to get', async () => {
  const props = [prop('Barrel', { projection: { settings: { texture_size: 1024 } } }), prop('Lamp', { projection: kept() }),
    prop('Low', { projection: kept({ stats: { resolution: 1024, repacked: true } }) })];
  // At 1K the 4K painting has other UVs; the one of 1K, set to 4K until now, is kept.
  const got = plan('projection', props);
  assert.deepEqual([idsOf(got), got.hand.map((p) => p.id)], [['Barrel', 'Low'], ['Lamp']]);
  assert.deepEqual(idsOf(plan('projection', props, { withHand: true })), ['Barrel', 'Lamp', 'Low']);
  const { button } = await mount(PROJECTION, props);
  button().click();
  await settle();
  assert.match(words(), /Also Lamp, which you painted/);
  await flip();
  await press('Use them and bake 3 props again now');
  assert.deepEqual(hub.jobs, [['projection', ['Barrel', 'Lamp', 'Low'], 'imesh', { again: true, replace_painting: { Lamp: 5 } }]]);
  assert.ok(hub.patches.every(([, body]) => !('keep_painting' in body.projection.settings)), 'the switch is each prop\'s own');
});

test('night run: a painted bake is made again where its painting stays, and only there', () => {
  const props = [
    prop('omni', { projection: kept({ stale: true }) }), prop('off', { projection: kept({ stale: true, settings: { keep_painting: false } }) }),
    prop('unknown', { projection: kept({ stale: true, painted_maps: { basecolor: 'unknown' } }) }),
    prop('fresh', { projection: kept() }), prop('smaller', { projection: kept({ stale: true, settings: { texture_size: 1024 } }) }),
    prop('remade', { projection: kept({ stale: true, low_remade: 'projection/bake_001/projection.glb' }) }),
    // Two sizes, none picked: baked in the size it was baked in before
    prop('before', { retopo: twoSizes({ accepted: false }), projection: kept({ stale: true, source_retopo: 'retopo/1k/triflow.obj' }) }),
    prop('other', { retopo: twoSizes({ accepted: false }), projection: kept({ stale: true, source_retopo: 'retopo/9k/gone.obj' }) }),
  ];
  const made = nightPlan(props, { ...deps, skipped: [], early: () => false, anySize: true });
  const why = 'its painting can’t be kept';
  const bakes = made.jobs.filter(([stage]) => stage === 'projection').flatMap(([, ids]) => ids);
  assert.deepEqual(bakes, ['omni', 'before']);
  assert.deepEqual(made.stops.map(({ prop: p, at, why: said }) => [p.id, at, said]),
    ['off', 'unknown', 'smaller', 'remade', 'other'].map((id) => [id, 'projection', id === 'off' ? 'its bake is painted, and Keep my painting is off' : why]));
  // One on its way to another Omni-Texture is baked after it; one that gets a new 3D model is left to the artist.
  const coming = { ...deps, skipped: [], early: () => false, anySize: true, pending: (stage, p) => stage === 'omnitexture' && p.id === 'fresh' };
  assert.deepEqual(nightPlan([props[3]], coming).jobs, [['projection', ['fresh'], 'imesh']]);
  const anew = nightPlan([props[0]], { ...coming, pending: (stage) => stage === 'retopo' });
  assert.deepEqual([anew.jobs, anew.stops.map((s) => [s.at, s.why])], [[], [['projection', why]]], 'its only clean mesh is being made again');
  const old = nightPlan([prop('new', { images: { chosen: 'images/0002.png' }, projection: kept() })], { ...coming, pending: () => false });
  assert.deepEqual(old.jobs, []);
});

/** The bake before: painted, and that painting is nowhere else unless `more` says so. */
const before = (more = {}) => ({ glb: 'projection/bake_000/projection.glb', painted: 3, stale: true, ...more });

test('a bake before that is painted is deleted only with a yes: the buttons for every prop name it, a night run leaves the prop out', async () => {
  const props = () => [prop('Barrel', { projection: { stale: true } }), prop('Lamp', { projection: { stale: true, previous: before() } }),
    prop('Shared', { projection: { stale: true, previous: before({ painting_shared: { of: 'projection/bake_001/projection.glb', painted: 3 } }) } })];
  for (const yes of [false, true]) {
    await mount(PROJECTION, props());
    const done = PROJECTION.enter.run();
    await settle();
    assert.match(words(), /Also Lamp, which you painted/);
    if (yes) await flip();
    onHub('Lamp').projection.previous.painted = 4;          // (painted on in another tab: the hub will refuse)
    await press(yes ? 'Bake 3 props' : 'Bake 2 props');
    await done;
    assert.deepEqual(hub.jobs, [yes ? ['projection', ['Barrel', 'Lamp', 'Shared'], 'imesh', { replace_other: { Lamp: 3 } }]
      : ['projection', ['Barrel', 'Shared'], 'imesh', null]]);
  }
  const run = { ...deps, skipped: [], early: () => false, anySize: true };
  const made = nightPlan([...props(), prop('fresh', { projection: { previous: before() } })], run);
  assert.deepEqual(made.jobs, [['projection', ['Barrel', 'Shared'], 'imesh']]);
  assert.deepEqual(made.stops.map(({ prop: p, at, why }) => [p.id, at, why]),
    [['Lamp', 'projection', 'its other bake has painting of its own, and would be deleted']]);
  assert.equal(made.fresh, 1);
});

test('Night run says which paintings go along, and sends no yes', async () => {
  const { host } = await mount(MESH, [prop('a', { projection: kept({ stale: true }) })]);
  host.byClass('ms-night')[0].click();
  await settle();
  assert.match(words(), /Baked again with what you painted on the bake: a\./);
  await press('Start');
  assert.deepEqual(hub.jobs, [['projection', ['a'], 'imesh', null]]);
});

test('Omni-Texture: Include all asks nothing about a painting the next bake keeps', async () => {
  const omni = { glb: 'omnitexture/omni.glb', source_mesh: 'mesh/mesh.glb', views: [{}], settings: { chosen: true } };
  await mount(OMNI, [prop('a'), prop('b', { omnitexture: omni, projection: kept({ source_mesh: 'omnitexture/omni.glb' }) })]);
  await OMNI.chooseAll(false);
  assert.deepEqual([dialog(), get('b').omnitexture.settings.chosen], [undefined, false]);
});

test('the end of a bake says that the painting was kept, unless the bake said something of it itself', async () => {
  await mount(PROJECTION, [prop('a'), prop('b'), prop('c')]);
  const ended = async (id, ids, more) => {
    const job = { id, project: 'Props', stage: 'projection', prop_ids: ids, errors: {}, warnings: {}, painting_kept: [] };
    hub.running = [hubJob({ ...job, status: 'running', progress: { done: 0 } })];
    await pollJobs();
    hub.running = [hubJob({ ...job, ...more, status: 'done', progress: { done: ids.length } })];
    await pollJobs();
    await settle();
    return toasts().at(-1);
  };
  await ended('first', ['a'], {});
  assert.match(await ended('one', ['a'], { painting_kept: ['a'] }), /ready for a\. Your painting was kept\.$/);
  assert.match(await ended('many', ['a', 'b', 'c'], { painting_kept: ['a', 'c'] }), /ready for 3 props\. Your painting was kept on 2 props\.$/);
  assert.match(await ended('told', ['a'], { painting_kept: ['a'], warnings: { a: 'Not all of it was kept.' } }), /ready for a\.$/);
  assert.match(await ended('none', ['a'], {}), /ready for a\.$/);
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

test('"Retopo All" and the panel ask before a shaped mesh makes way for the new one of a prop\'s only size', async () => {
  // shaped in Instant Meshes' viewer: the mesh stands for 3k, the prop asks for 2k, so 2k is "missing"
  const byHand = () => prop('Chest', { retopo: { ...shaped, variants: [{ size: 3, obj: 'retopo/retopo.obj', stats: { has_uv: true } }],
    settings: { method: 'imesh', sizes: [2] } } });
  await go(RETOPO, [prop('New', { retopo: { obj: null, variants: [] } }), byHand()], 'rt-go');
  assert.match(words(), /Also Chest, which you shaped by hand/);
  assert.match(words(), /What you shaped is replaced, or the prop uses a new clean mesh instead\./);
  await press('Retopologize 1 prop');
  assert.deepEqual(sent(), [['retopo', ['New']]]);
  await goOne(RETOPO, [byHand()], 'Make clean mesh');
  assert.match(words(), /Make these clean meshes again\?.*Chest is a prop you shaped by hand\./);
  await press('Cancel');
  assert.deepEqual(hub.jobs, []);
});

test('"Retopo All again" does not name a shaped mesh that stays picked beside the sizes made again', async () => {
  const kept = prop('Chest', { retopo: { ...shaped, variants: [...shaped.variants, { size: 4, obj: 'retopo/4k/retopo.obj', stats: { has_uv: true } }],
    settings: { method: 'imesh', sizes: [2, 4] } } });
  // (its shaped one is of a size it no longer asks for)
  kept.retopo.settings.sizes = [1, 4];
  kept.retopo.variants.push({ size: 1, obj: 'retopo/1k/retopo.obj', stats: { has_uv: true } });
  await go(RETOPO, [kept], 'rt-go');
  assert.doesNotMatch(words(), /shaped by hand/);
  await press('Make them again');
  assert.deepEqual(sent(), [['retopo', ['Chest']]]);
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

/** Presses the panel's button of the prop shown, the first one. */
async function goOne(view, props, label) {
  const { host } = await mount(view, props);
  const [button] = host.byClass('sv-foot')[0].byClass('btn').filter((b) => b.textContent === label);
  assert.equal(button.hidden, false, 'there right away: the project was only just opened');
  button.click();
  await settle();
  return button;
}

test('the panel\'s button for one prop asks before it replaces what was made by hand, and does nothing on Cancel', async () => {
  const lamp = { name: 'Lamp' };
  const cases = [
    [MESH, 'Make 3D again', { mesh: { sculpted: 5 } }, 'worked on or refined'],
    [MESH, 'Make 3D again', { mesh: { refined: { passes: [1536] } } }, 'worked on or refined'],
    [RETOPO, 'Make it again', { retopo: shaped }, 'painted or shaped by hand'],
    [RETOPO, 'Make it again', { projection: { painted: '1' } }, 'painted or shaped by hand'],
    [RETOPO, 'Make clean mesh', { retopo: { ...shaped, stale: true } }, 'shaped by hand'],
  ];
  for (const [view, label, extra, by] of cases) {
    const button = await goOne(view, [prop('a', { ...lamp, ...extra }), prop('b')], label);
    assert.ok(words().includes(`Lamp is a prop you ${by}.`), `${label} ${JSON.stringify(extra)}: ${words()}`);
    assert.deepEqual(buttons(), ['Cancel', 'Make it again']);
    await press('Cancel');
    assert.deepEqual([hub.jobs, button.disabled], [[], false], 'nothing started, and it can be pressed again');
    button.click();
    await settle();
    await press('Make it again');
    assert.deepEqual(sent(), [[view.id, ['a']]]);
  }
});

test('the panel\'s button for one prop asks nothing where nothing made by hand is at stake; painted in another tab counts', async () => {
  for (const [view, label, extra] of [
    [MESH, 'Make 3D again', {}], [RETOPO, 'Make it again', {}],
    [RETOPO, 'Make 4k', { retopo: { ...shaped, settings: { method: 'imesh', sizes: [2, 4] } } }],     // (only a size is added)
  ]) {
    await goOne(view, [prop('a', extra), prop('b', { mesh: { sculpted: 5 } })], label);
    assert.equal(dialog(), undefined, label);
    assert.deepEqual(sent(), [[view.id, ['a']]]);
  }
  const { host } = await mount(MESH, [prop('a')]);
  onHub('a').projection.painted = '1';
  host.byClass('sv-foot')[0].byClass('btn').find((b) => b.textContent === 'Make 3D again').click();
  await settle();
  assert.deepEqual([buttons(), hub.jobs], [['Cancel', 'Make it again'], []]);
  await press('Cancel');
});

/** An imported model with a correction stored; `extra`: what was made by hand since. */
const imported = (extra = {}) => prop('a', { ...extra, name: 'Lamp', mesh: {
  source: 'mesh/import/lamp.obj', ...extra.mesh,
  imported: { overrides: { wood: { invert: true } }, materials: [{ name: 'm', maps: [{ key: 'wood', file: 'wood.png', role: 'roughness', confidence: 1 }] }] },
} });
/** The 3D stage on that model; again: the corrections the hub was asked to convert it with, in order. */
async function mountImported(extra) {
  const at = await mount(MESH, [imported(extra), prop('b')]);
  const again = [];
  const asHub = globalThis.fetch;
  globalThis.fetch = async (path, init = {}) => {
    if (!path.endsWith('/mesh/reimport')) return asHub(path, init);
    again.push(JSON.parse(init.body).overrides);
    return answer({ ...imported(), name: 'Lamp' });
  };
  const button = (label) => at.host.byClass('sv-maplist')[0].parentNode.parentNode.byClass('btn').find((b) => b.textContent === label);
  const correct = () => at.host.byClass('sv-maplist')[0].byClass('chip').find((b) => b.textContent === 'Invert').click();
  return { ...at, again, button, correct, done() { globalThis.fetch = asHub; } };
}

test('an imported model is converted again only after a yes where that loses what was made by hand; Cancel keeps the corrections too', async () => {
  for (const extra of [{ mesh: { sculpted: 5 } }, { mesh: { refined: { passes: [1536] } } }, { omnitexture: { painted: true } }, { projection: { painted: '1' } }]) {
    for (const [label, sends] of [['Apply changes', { wood: {} }], ['Back to the guesses', {}]]) {
      const s = await mountImported(extra);
      try {
        s.correct();
        s.button(label).click();
        await settle();
        assert.ok(words().includes('Lamp is a prop you worked on or refined.'), `${label} ${JSON.stringify(extra)}`);
        assert.match(words(), /^Convert this 3D model again\?.*Its clean meshes, Omni-Texture and bake are then out of date\./);
        assert.deepEqual(buttons(), ['Cancel', 'Convert it again']);
        s.button(label).click();         // (a second click asks nothing more)
        await settle();
        assert.equal(document.body.all((e) => e.tagName === 'DIALOG' && e.open).length, 1);
        await press('Cancel');
        assert.deepEqual([s.again, toasts(), s.button('Apply changes').hidden], [[], [], false]);
        s.button(label).click();
        await settle();
        await press('Convert it again');
        assert.equal(s.again.length, 1);
        assert.deepEqual(Object.keys(s.again[0]), Object.keys(sends));
        assert.match(toasts().join(), label === 'Back to the guesses' ? /Converted Lamp again with the first guesses\. Your corrections are gone\./
          : /Converted Lamp again with your corrections\./);
      } finally {
        s.done();
      }
    }
  }
});

test('an imported model nobody worked on is converted again without a question', async () => {
  const s = await mountImported();
  try {
    s.button('Back to the guesses').click();
    await settle();
    assert.equal(dialog(), undefined);
    assert.deepEqual(s.again, [{}]);
  } finally {
    s.done();
  }
});

test('an imported model sculpted a moment ago: the stroke is saved first, then asked about; unsaved, nothing is replaced', async () => {
  const s = await mountImported();
  let saves = false;
  const stroke = async () => {
    if (!saves) return;
    pending.delete(stroke);
    onHub('a').mesh.sculpted = 5;
  };
  pending.add(stroke);
  try {
    s.button('Back to the guesses').click();
    await settle();
    assert.equal(dialog(), undefined);
    assert.match(toasts().join(), /painted or sculpted is not saved yet, so nothing was started/);
    assert.deepEqual(s.again, []);
    saves = true;
    s.button('Back to the guesses').click();
    await settle();
    assert.match(words(), /Convert this 3D model again\?/);
    await press('Cancel');
    assert.deepEqual(s.again, []);

    // A stroke made while the page asked the hub is asked about as well.
    delete onHub('a').mesh.sculpted;
    const asHub = globalThis.fetch;
    globalThis.fetch = async (path, init = {}) => {
      const got = await asHub(path, init);
      if (path === '/api/projects/Props') { globalThis.fetch = asHub; pending.add(stroke); }
      return got;
    };
    s.button('Back to the guesses').click();
    await settle();
    assert.match(words(), /Convert this 3D model again\?/);
    await press('Cancel');
    assert.deepEqual(s.again, []);
  } finally {
    pending.delete(stroke);
    s.done();
  }
});

test('another project opened while the model is converted: nothing of it is shown there', async () => {
  const s = await mountImported();
  let go;
  const held = globalThis.fetch;
  globalThis.fetch = async (path, init) => {
    if (path.endsWith('/mesh/reimport')) await new Promise((resolve) => { go = resolve; });
    return held(path, init);
  };
  try {
    s.button('Back to the guesses').click();
    await settle();
    store.project = { id: 'Other', name: 'Other', props: [prop('a', { name: 'Rug' })], ui: {} };
    go();
    await settle();
    assert.equal(get('a').name, 'Rug');
    assert.deepEqual(toasts(), []);
  } finally {
    s.done();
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

// ---- "Night run" (stages/onego.js) and stopping one of its jobs (chain.js) ------------------------------------------------

const night = { pending: () => false, open: () => true, multiview: false, skipped: [], early: () => false };
const noMesh = { mesh: { glb: null, source: null }, retopo: { obj: null, accepted: false, variants: [] }, projection: { glb: null } };
const oldPicture = { ...stale, projection: {} };
const stopsOf = (made) => made.stops.map(({ prop: p, at, why }) => [p.id, at, why]);

test('night run: only what is missing or out of date, a step for every prop that lost the one before', () => {
  const made = nightPlan([
    prop('new', noMesh), prop('done'), prop('old', oldPicture),
    prop('lato', { ...noMesh, retopo: { ...noMesh.retopo, settings: { method: 'lato2' } } }),
    prop('clean', { retopo: { obj: null, accepted: false, variants: [] }, projection: { glb: null } }),
    prop('bake', { projection: { stale: true } }),
  ], night);
  assert.deepEqual(made.jobs, [
    ['mesh', ['new', 'old', 'lato'], 'pixal3d'],
    ['retopo', ['new', 'old', 'clean'], 'triflow'], ['retopo', ['lato'], 'lato2'],
    ['projection', ['new', 'old', 'lato', 'clean', 'bake'], 'imesh'],
  ]);
  assert.deepEqual([made.stops, made.busy, made.fresh], [[], [], 1]);
});

test('night run: who is left out of which step, and why', () => {
  const several = { settings: { sizes: [2, 4] } };
  const made = nightPlan([
    prop('nopic', { ...noMesh, images: { chosen: null, candidates: [] } }), prop('tiles', { ...noMesh, images: { settings: { tileable: true } } }),
    prop('sculpted', { ...oldPicture, mesh: { sculpted: 5 } }), prop('omni', { ...oldPicture, omnitexture: { glb: 'o.glb', painted: true } }),
    prop('several', { ...noMesh, retopo: { ...noMesh.retopo, ...several } }),
    prop('empty', { ...noMesh, retopo: { ...noMesh.retopo, settings: { sizes: [] } } }),
    prop('shaped', { retopo: { ...shaped, stale: true } }), prop('painted', { projection: { painted: '1', stale: true } }),
    prop('unpicked', { retopo: { accepted: false, settings: { sizes: [2, 4] }, variants: [2, 4].map((size) => ({ size, obj: `retopo/${size}k/triflow.obj` })) },
      projection: { glb: null } }),
    prop('newsize', { retopo: { settings: { sizes: [5] } }, projection: { painted: '1' } }),
  ], night);
  assert.deepEqual(made.jobs, [['mesh', ['several', 'empty'], 'pixal3d'], ['retopo', ['several'], 'triflow']]);
  assert.deepEqual(stopsOf(made), [
    ['nopic', 'mesh', 'no picture yet'], ['tiles', 'mesh', 'a tileable texture'],
    ['sculpted', 'mesh', 'out of date, but worked on or refined by you'], ['omni', 'mesh', 'out of date, but worked on or refined by you'],
    ['several', 'projection', 'several sizes: pick one in Retopo first'], ['empty', 'retopo', 'its size boxes in Retopo are empty'],
    ['shaped', 'retopo', 'painted or shaped by hand'], ['painted', 'projection', 'its painting can’t be kept'],
    ['unpicked', 'projection', 'several sizes: pick one in Retopo first'], ['newsize', 'retopo', 'painted or shaped by hand'],
  ]);
});

test('night run: a picked mesh stays and is baked, shaped by hand or beside a size that is added; LODs alone keep the painting', () => {
  const made = nightPlan([
    prop('shaped', { retopo: { ...shaped, variants: [{ size: 3.4, obj: 'retopo/retopo.obj' }] }, projection: { glb: null } }),
    prop('added', { retopo: { settings: { sizes: [2, 4] } }, projection: { glb: null } }),
    prop('lods', { retopo: { settings: { sizes: [2, 1] }, variants: [{ size: 2, obj: 'retopo/2k/triflow.obj' }, { size: 1, obj: 'retopo/1k/triflow.obj' }] },
      projection: { painted: '1', settings: { lods: true } } }),
    prop('other', { retopo: { settings: { sizes: [5] } } }),
  ], night);
  assert.deepEqual(made.jobs, [['retopo', ['added', 'other'], 'triflow'],
    ['projection', ['shaped', 'added', 'lods', 'other'], 'imesh', { only_lods: ['lods'] }]]);
  assert.deepEqual(made.stops, []);
});

test('night run: work on its way counts; a skipped stage or a tool that cannot work ends the run there', () => {
  const boxes = [prop('a', noMesh), prop('b', { retopo: { obj: null, accepted: false, variants: [] }, projection: { glb: null } })];
  const after = (more) => nightPlan(boxes, { ...night, ...more });
  assert.deepEqual(after({ pending: (stage, p) => stage === 'mesh' && p.id === 'a' }).jobs,
    [['retopo', ['a', 'b'], 'triflow'], ['projection', ['a', 'b'], 'imesh']]);
  const all = after({ pending: () => true });
  assert.deepEqual([all.jobs, all.busy.length, all.fresh], [[], 2, 0]);
  assert.deepEqual(after({ skipped: ['projection'] }).jobs.map(([s]) => s), ['mesh', 'retopo']);
  assert.deepEqual(after({ skipped: ['retopo'] }).jobs, [['mesh', ['a'], 'pixal3d']]);
  assert.deepEqual(stopsOf(after({ skipped: ['retopo'] }))[1], ['b', 'retopo', 'Retopo is skipped in the header']);
  for (const tool of ['triflow', 'imesh']) {    // (the clean meshes' UVs are Instant Meshes')
    assert.deepEqual(after({ open: (stage, t) => t !== tool }).jobs, [['mesh', ['a'], 'pixal3d']], tool);
  }
  assert.deepEqual(after({ open: (stage) => stage !== 'mesh' }).jobs, [['retopo', ['b'], 'triflow'], ['projection', ['b'], 'imesh']]);
});

test('night run: whatever a prop is like, it is made, told about or up to date, and nothing by hand is replaced', () => {
  const pick = (list, n) => [list[n % list.length], Math.floor(n / list.length)];
  const boxes = [];
  for (let n = 0; n < 4 * 5 * 5 * 4 * 6; n++) {
    let left = n;
    const take = (list) => { const [one, rest] = pick(list, left); left = rest; return one; };
    const base = take([{}, stale, { images: { chosen: null, candidates: [] } }, { images: { settings: { tileable: true } } }]);
    const mesh = take([{}, { glb: null }, { sculpted: 1 }, { imported: {} }, { refinements: [{ glb: 'x.glb' }] }]);
    const retopo = take([{}, { stale: true }, { obj: null, accepted: false, variants: [] }, shaped, { ...shaped, stale: true }]);
    const sizes = take([null, [], [2, 4], [5]]);
    const projection = take([{}, { stale: true }, { glb: null }, { painted: '1' }, { painted: '1', stale: true }, kept({ stale: true })]);
    boxes.push(prop(`p${n}`, { ...base, mesh, retopo: { ...retopo, settings: { ...retopo.settings, ...(sizes ? { sizes } : {}) } }, projection }));
  }
  const made = nightPlan(boxes, night);
  const goes = (stage) => new Set(made.jobs.filter(([s]) => s === stage).flatMap(([, ids]) => ids));
  const [mesh, retopo, bake] = ['mesh', 'retopo', 'projection'].map(goes);
  const told = new Set(made.stops.map((s) => s.prop.id));
  assert.equal(boxes.filter((p) => !mesh.has(p.id) && !retopo.has(p.id) && !bake.has(p.id) && !told.has(p.id)).length, made.fresh);
  assert.ok(mesh.size && retopo.size && bake.size && made.fresh && boxes.some((p) => bake.has(p.id) && p.projection.painted));
  for (const p of boxes) {
    const byHand = p.retopo.variants.some((v) => v.obj === 'retopo/retopo.obj');
    if (mesh.has(p.id)) assert.ok(!p.mesh.sculpted && !p.projection.painted && !byHand, p.id);
    if (retopo.has(p.id)) assert.ok(!p.projection.painted && !byHand, p.id);
    if (bake.has(p.id)) {
      assert.ok(!p.projection.painted || (p.projection.painted_maps && !mesh.has(p.id) && !retopo.has(p.id)), p.id);
      const { sizes } = p.retopo.settings;
      assert.ok(retopo.has(p.id) ? (sizes.length === 1 || !mesh.has(p.id)) : !mesh.has(p.id) && p.retopo.accepted && !p.retopo.stale, p.id);
    }
  }
});

test('night run: a smaller size added to a baked prop gets its LOD in the same run, and the bake stays', () => {
  const lods = { settings: { lods: true } };
  const added = { settings: { sizes: [2, 1] } };
  const byHand = (variants) => ({ ...shaped, variants, settings: { ...shaped.settings, sizes: [2, 1] } });
  const boxes = [
    prop('kept', { retopo: added, projection: lods }), prop('painted', { retopo: added, projection: { ...lods, painted: '1' } }),
    prop('shaped', { retopo: byHand(shaped.variants), projection: { ...lods, source_retopo: 'retopo/retopo.obj' } }),
    prop('larger', { retopo: { settings: { sizes: [2, 4] } }, projection: lods }), prop('off', { retopo: added }),
    prop('old', { retopo: added, projection: { ...lods, stale: true } }), prop('paintedold', { retopo: added, projection: { ...lods, painted: '1', stale: true } }),
    // Its one size would take the place of the mesh shaped by hand.
    prop('single', { retopo: { ...byHand([{ size: 3.4, obj: 'retopo/retopo.obj', stats: { has_uv: true } }]), settings: { method: 'imesh', sizes: [1] } }, projection: lods }),
  ];
  const made = nightPlan(boxes, night);
  assert.deepEqual(made.jobs, [['retopo', ['kept', 'painted', 'larger', 'off', 'old'], 'triflow'], ['retopo', ['shaped'], 'imesh'],
    ['projection', ['kept', 'painted', 'shaped', 'old'], 'imesh', { only_lods: ['kept', 'painted', 'shaped'] }]]);
  assert.deepEqual([stopsOf(made), made.picks], [[['paintedold', 'projection', 'its painting can’t be kept']], {}]);
});

test('night run: a prop with an older job waiting is left out whole where the run would lose a step, and named', () => {
  const why = 'being worked on: press Night run again when that is done';
  const plans = (box, stages, more = {}) => nightPlan([box], { ...night, pending: (stage) => stages.includes(stage), ...more });
  for (const stages of [['retopo'], ['projection'], ['retopo', 'projection']]) {
    const made = plans(prop('a', oldPicture), stages);
    assert.deepEqual([made.jobs, stopsOf(made), made.busy, made.fresh], [[], [['a', 'mesh', why]], [], 0], stages.join());
  }
  // The new 3D model is queued already, behind the older job...
  assert.deepEqual(stopsOf(plans(prop('a', oldPicture), ['mesh', 'projection'], { early: () => true })), [['a', 'mesh', why]]);
  // ...and new clean meshes that the waiting bake comes too early for: another one to bake, or a LOD.
  for (const box of [prop('a', { retopo: { settings: { sizes: [5] } } }),
    prop('a', { retopo: { settings: { sizes: [2, 1] } }, projection: { settings: { lods: true } } })]) {
    const made = plans(box, ['projection']);
    assert.deepEqual([made.jobs, stopsOf(made), made.busy], [[], [['a', 'mesh', why]], []]);
  }
  // Nothing is lost: only a size is added to it; or the older job is an Omni-Texture.
  assert.deepEqual(plans(prop('a', { retopo: { settings: { sizes: [2, 4] } } }), ['projection']).jobs, [['retopo', ['a'], 'triflow']]);
  assert.deepEqual(plans(prop('a', oldPicture), ['omnitexture']).jobs.map(([stage]) => stage), ['mesh', 'retopo', 'projection']);
});

test('night run: a Retopo job that waits already only adds a size: the picked mesh and its bake stay, its LOD follows', () => {
  const lods = { settings: { lods: true } };
  const added = { settings: { sizes: [2, 1] } };
  const boxes = [
    prop('kept', { retopo: added, projection: lods }), prop('painted', { retopo: added, projection: { ...lods, painted: '1' } }),
    prop('shaped', { retopo: { ...shaped, settings: { ...shaped.settings, sizes: [2, 1] } }, projection: lods }),
    // Nothing to bake: LODs are off, or the size that is added is no LOD.
    prop('off', { retopo: added }), prop('larger', { retopo: { settings: { sizes: [2, 4] } }, projection: lods }),
    prop('old', { retopo: added, projection: { stale: true } }), prop('paintedold', { retopo: added, projection: { painted: '1', stale: true } }),
  ];
  for (const anySize of [true, false]) {
    const made = nightPlan(boxes, { ...night, anySize, pending: (stage) => stage === 'retopo' });
    assert.deepEqual(made.jobs, [['projection', ['kept', 'painted', 'shaped', 'old'], 'imesh', { only_lods: ['kept', 'painted', 'shaped'] }]]);
    assert.deepEqual([made.picks, stopsOf(made), made.busy.map((p) => p.id)],
      [{}, [['paintedold', 'projection', 'its painting can’t be kept']], ['off', 'larger', 'paintedold']]);
  }
  // With no size missing that job makes them all again, the picked one too; the only size of a prop takes over by itself.
  const again = [prop('all', { retopo: twoSizes() }), prop('one', { retopo: { settings: { sizes: [5] } } })];
  const made = nightPlan(again, { ...night, anySize: true, pending: (stage) => stage === 'retopo' });
  assert.deepEqual([made.jobs, made.picks], [[['projection', ['all', 'one'], 'imesh']], { all: 1 }]);
});

const twoSizes = (more = {}) => ({ settings: { sizes: [1, 4] }, variants: [1, 4].map((size) => ({ size, obj: `retopo/${size}k/triflow.obj`, stats: { has_uv: true } })),
  obj: 'retopo/1k/triflow.obj', ...more });

test('night run: props with several sizes are baked in the size picked before, else the largest, when that is wanted', () => {
  const boxes = [
    prop('new', { ...noMesh, retopo: { ...noMesh.retopo, settings: { sizes: [1, 4, 0.5] } } }),
    prop('picked', { ...oldPicture, retopo: twoSizes() }), prop('unpicked', { retopo: twoSizes({ accepted: false }), projection: { glb: null } }),
    // Retopo made it anew since it was picked: its old bake tells.
    prop('baked', { retopo: twoSizes({ accepted: false, obj: 'retopo/4k/triflow.obj' }), projection: { stale: true, source_size: 1 } }),
    prop('stays', { retopo: twoSizes(), projection: { stale: true, settings: { lods: true } } }), prop('one', oldPicture),
    prop('painted', { retopo: twoSizes({ accepted: false }), projection: { painted: '1', stale: true } }),
    prop('nouvs', { retopo: twoSizes({ accepted: false, variants: [{ size: 1, obj: 'retopo/1k/triflow.obj' }, { size: 4, obj: 'x.obj', stats: { has_uv: false } }] }),
      projection: { glb: null } }),
    prop('cleared', { retopo: { settings: { sizes: [4, 5] } }, projection: { stale: true } }),    // (it uses a 2k that is picked)
  ];
  const on = nightPlan(boxes, { ...night, anySize: true });
  assert.deepEqual(on.picks, { new: 4, picked: 1, unpicked: 4, baked: 1 });
  assert.deepEqual(on.jobs, [['mesh', ['new', 'picked', 'one'], 'pixal3d'], ['retopo', ['new', 'picked', 'one', 'cleared'], 'triflow'],
    ['projection', ['new', 'picked', 'unpicked', 'baked', 'stays', 'one'], 'imesh']]);
  const several = 'several sizes: pick one in Retopo first';
  assert.deepEqual(stopsOf(on), [['painted', 'projection', 'its painting can’t be kept'], ['nouvs', 'projection', 'its clean mesh has no UVs'],
    ['cleared', 'projection', several]]);
  const off = nightPlan(boxes, night);
  assert.deepEqual([off.picks, off.jobs.at(-1)], [{}, ['projection', ['stays', 'one'], 'imesh']]);
  assert.deepEqual(stopsOf(off).map(([id, , why]) => [id, why === several]), ['new', 'picked', 'unpicked', 'baked', 'painted', 'nouvs', 'cleared'].map((id) => [id, true]));
});

test('night run: with every size baked and LODs on, nothing by hand is replaced either', () => {
  const boxes = [];
  for (const base of [{}, stale]) for (const variant of [twoSizes(), twoSizes({ accepted: false }), twoSizes({ stale: true }), { ...shaped }, { ...shaped, stale: true }]) {
    for (const sizes of [[1], [2], [1, 4], [2, 0.5], [2, 4], [8]]) for (const projection of [{}, { stale: true }, { glb: null }, { painted: '1' }, { painted: '1', stale: true },
      kept({ stale: true, source_retopo: (variant.variants || [])[0].obj })]) {
      boxes.push(prop(`p${boxes.length}`, { ...base, retopo: { ...variant, settings: { ...variant.settings, sizes } }, projection: { ...projection, settings: { lods: true } } }));
    }
  }
  const made = nightPlan(boxes, { ...night, anySize: true });
  const goes = (stage) => new Set(made.jobs.filter(([s]) => s === stage).flatMap(([, ids]) => ids));
  const onlyLods = new Set(made.jobs.flatMap(([, , , params]) => params?.only_lods || []));
  assert.ok(onlyLods.size && Object.keys(made.picks).length);
  for (const p of boxes) {
    const { sizes } = p.retopo.settings;
    const own = p.retopo.variants.find((v) => v.obj === p.retopo.obj);
    const byHand = own.obj === 'retopo/retopo.obj';
    // (its painting goes along: baked again onto the clean mesh it was painted on, and none other)
    const same = !!p.projection.painted_maps && !p.retopo.stale && p.projection.source_retopo
      === (p.id in made.picks ? p.retopo.variants.find((v) => v.size === made.picks[p.id])?.obj : own.obj);
    if (p.projection.painted) assert.ok(!goes('mesh').has(p.id) && (!goes('projection').has(p.id) || onlyLods.has(p.id) || same), p.id);
    if (goes('retopo').has(p.id) && (byHand || p.projection.painted)) {     // only a size beside the picked one, which stays
      assert.ok(!goes('mesh').has(p.id) && !p.retopo.stale && p.retopo.accepted && (byHand || sizes.includes(own.size)) && sizes.length > 1, p.id);
    }
    if (p.id in made.picks) assert.ok(!byHand && (!p.projection.painted || same) && sizes.includes(made.picks[p.id]) && !onlyLods.has(p.id), p.id);
  }
});

test('Night run: a switch for props with several sizes, on by default; the bake takes their sizes along', async () => {
  const props = () => [prop('One', noMesh), prop('Two', { retopo: twoSizes({ accepted: false }), projection: { glb: null } }),
    prop('Kept', { retopo: { settings: { sizes: [2, 1] } }, projection: { settings: { lods: true }, painted: '1' } })];
  const open = async (list = props()) => {
    const { host } = await mount(MESH, list);
    host.byClass('ms-night')[0].click();
    await settle();
  };
  const switches = () => dialog().all((e) => e.tagName === 'INPUT');
  const off = async () => {
    switches()[0].checked = false;
    switches()[0].fire('change');
    await settle();
  };
  await open();
  assert.match(words(), /Props with several sizes: use the size you picked before, else the largest/);
  assert.match(words(), /textures baked for 2 props; only the LODs baked for 1 prop, whose bake stays/);
  assert.ok(!/pick one in Retopo first/.test(words()));
  await press('Start');
  assert.deepEqual(hub.jobs.at(-1), ['projection', ['One', 'Two', 'Kept'], 'imesh', { only_lods: ['Kept'], pick: { Two: 4 } }]);
  assert.ok(hub.jobs.slice(0, -1).every(([, , , params]) => params === null));

  await open();
  await off();
  assert.match(words(), /textures baked for 1 prop; .*Not baked: Two \(several sizes: pick one in Retopo first\)\./);
  await press('Start');
  assert.deepEqual(hub.jobs.at(-1), ['projection', ['One', 'Kept'], 'imesh', { only_lods: ['Kept'] }]);

  // Without the switch there may be nothing to make; a prop that gets no bake either way needs none.
  await open([prop('Two', { retopo: twoSizes({ accepted: false }), projection: { glb: null } })]);
  const go = () => dialog().byClass('btn').find((b) => b.textContent === 'Start');
  assert.equal(go().disabled, false);
  await off();
  assert.equal(go().disabled, true);
  assert.match(words(), /Nothing to make while the switch below is off\./);
  await press('Cancel');
  await open([prop('One', noMesh), prop('Two', { retopo: twoSizes({ accepted: false }), projection: { painted: '1', stale: true } })]);
  assert.deepEqual(switches(), []);
  onHub('One').retopo.settings.sizes = [2, 4];       // (nobody was asked about its sizes)
  await press('Start');
  assert.deepEqual(sent(), [['mesh', ['One']], ['retopo', ['One']]]);

  await open([prop('One', noMesh), prop('Kept', { retopo: { settings: { sizes: [2, 1] } }, projection: { settings: { lods: true } } })]);
  onHub('Kept').projection.stale = true;             // (its bake was to stay)
  await press('Start');
  assert.deepEqual(sent(), [['mesh', ['One']], ['retopo', ['One']], ['projection', ['One']]]);
});

test('Night run: a prop whose bake waits in front of its new 3D model is named, not left without a bake', async () => {
  const { host } = await mount(MESH, [prop('a', oldPicture), prop('b', oldPicture)]);
  const [button] = host.byClass('ms-night');
  const job = (id, stage, ids) => hubJob({ id, project: 'Props', stage, status: 'queued', prop_ids: ids, progress: {}, errors: {} });
  hub.running = [job('j2', 'mesh', ['a', 'b']), job('j1', 'projection', ['a'])];      // (the newest first)
  button.click();
  await settle();
  assert.match(words(), /Left out: a \(being worked on: press Night run again when that is done\)\./);
  assert.ok(!/Being worked on already/.test(words()));
  await press('Start');
  assert.deepEqual([sent(), hub.after], [[['retopo', ['b']], ['projection', ['b']]], [['j2'], ['j2', 'j_1']]]);
  // A bake behind the new 3D model is part of the run that queued both.
  hub.running = [job('j2', 'projection', ['a', 'b']), job('j3', 'retopo', ['a', 'b']), job('j1', 'mesh', ['a', 'b'])];
  button.click();
  await settle();
  assert.match(words(), /Nothing to make.*Being worked on already: a and b\./);
  await press('OK');
});

test('Night run: a prop left out for its older bake job is not said to have no clean mesh and no bake', async () => {
  const { host } = await mount(MESH, [prop('a', { retopo: { settings: { sizes: [2, 1] } }, projection: { settings: { lods: true } } }), prop('b', noMesh)]);
  hub.running = [{ ...jobOn('a', 'projection'), id: 'theirs' }];
  host.byClass('ms-night')[0].click();
  await settle();
  assert.match(words(), /Left out: a \(being worked on: press Night run again when that is done\)\./);
  assert.ok(!/No clean mesh/.test(words()));
  await press('Cancel');
});

const made4k = (extra = {}) => ({ glb: 'projection/bake_001/projection.glb', stats: { resolution: 4096, supersample: 2 }, ...extra });

test('night run: bakes made with another Texture size or Quality are baked again only when that is switched on', () => {
  const boxes = [
    prop('size', { projection: made4k({ settings: { texture_size: 2048 } }) }),
    prop('quality', { projection: made4k({ settings: { quality: 3 } }) }),
    prop('same', { projection: made4k() }), prop('silent', { projection: { settings: { texture_size: 512, quality: 1 } } }),
    prop('painted', { projection: kept({ stats: { resolution: 4096, supersample: 2 }, settings: { texture_size: 512 } }) }),
    prop('lods', { retopo: twoSizes({ obj: 'retopo/4k/triflow.obj' }), projection: { settings: { lods: true } } }),
    prop('old', { projection: made4k({ stats: { resolution: 2048, supersample: 2 } }) }),
  ];
  const off = nightPlan(boxes, night);
  assert.deepEqual(off.jobs, [['projection', ['lods'], 'imesh', { only_lods: ['lods'] }]]);
  assert.deepEqual([off.stops, off.fresh], [[], 5]);
  // (one whose painting can't be kept is named with the switch on or off; a 2K bake set to 4K may be an old project's)
  const refusedOf = (plan) => plan.refused.map(({ prop: p, at, why }) => [p.id, at, why]);
  assert.deepEqual(refusedOf(off), [['painted', 'projection', 'its painting can’t be kept']]);
  const on = nightPlan(boxes, { ...night, rebake: true });
  assert.deepEqual(on.jobs, [['projection', ['lods'], 'imesh', { only_lods: ['lods'] }], ['projection', ['size', 'quality'], 'imesh', { again: true }]]);
  assert.deepEqual([stopsOf(on), refusedOf(on)], [[], [['painted', 'projection', 'its painting can’t be kept']]]);
});

test('night run: a painting that goes along is baked again; one that does not keeps its bake, its missing LODs still made', () => {
  const lods = (projection) => prop('p', { retopo: twoSizes({ obj: 'retopo/4k/triflow.obj' }),
    projection: { source_retopo: 'retopo/4k/triflow.obj', ...projection, settings: { ...projection.settings, lods: true } } });
  const stats = { resolution: 4096, supersample: 2, repacked: true };
  const goes = nightPlan([lods(kept({ stats, settings: { quality: 3 } }))], { ...night, rebake: true });
  assert.deepEqual(goes.jobs, [['projection', ['p'], 'imesh', { again: true }]]);
  const stays = nightPlan([lods(kept({ stats, settings: { texture_size: 512, keep_painting: false } }))], { ...night, rebake: true });
  assert.deepEqual(stays.jobs, [['projection', ['p'], 'imesh', { only_lods: ['p'] }]]);
  assert.deepEqual([stopsOf(stays), stays.refused.map((s) => s.why)], [[], ['its bake is painted, and Keep my painting is off']]);
});

test('night run: changed bake settings never cost the painted bake before the one shown', () => {
  const before = { glb: 'projection/bake_000/projection.glb', painted: 7 };
  const box = (previous) => prop('p', { projection: made4k({ previous, settings: { quality: 3 } }) });
  const plan = (previous) => nightPlan([box(previous)], { ...night, rebake: true });
  assert.deepEqual([plan(before).jobs, plan(before).refused.map((s) => s.why)],
    [[], ['its other bake has painting of its own, and would be deleted']]);
  assert.equal(plan({ ...before, painting_shared: { of: 'projection/bake_001/projection.glb', painted: 7 } }).jobs.length, 1);  // (on the bake shown too)
});

test('Night run: the switch for changed bake settings is off at first, names the props, and adds no other', async () => {
  const changed = (id) => prop(id, { projection: made4k({ settings: { texture_size: 2048 } }) });
  const open = async (list) => {
    const { host } = await mount(MESH, list);
    host.byClass('ms-night')[0].click();
    await settle();
  };
  const switches = () => dialog().all((e) => e.tagName === 'INPUT');
  const turn = async (i, on) => {
    switches()[i].checked = on;
    switches()[i].fire('change');
    await settle();
  };
  const start = () => dialog().byClass('btn').find((b) => b.textContent === 'Start');

  await open([changed('Barrel'), prop('Lamp', { projection: made4k() })]);
  assert.match(words(), /Also bake again the props whose Texture size or Quality you changed/);
  assert.match(words(), /Barrel\. Their bakes are up to date/);
  assert.equal(start().disabled, true);
  await turn(0, true);
  assert.match(words(), /textures baked for 1 prop/);
  onHub('Lamp').projection.settings.texture_size = 1024;      // (changed while the question was open: not named)
  await press('Start');
  assert.deepEqual(hub.jobs, [['projection', ['Barrel'], 'imesh', { again: true }]]);

  // Both switches, all four ways.
  const list = () => [changed('Barrel'), prop('Two', { retopo: twoSizes({ accepted: false }), projection: { glb: null } })];
  for (const [several, rebake, jobs] of [
    [true, false, [['projection', ['Two'], 'imesh', { pick: { Two: 4 } }]]],
    [true, true, [['projection', ['Two'], 'imesh', { pick: { Two: 4 } }], ['projection', ['Barrel'], 'imesh', { again: true }]]],
    [false, true, [['projection', ['Barrel'], 'imesh', { again: true }]]],
    [false, false, []],
  ]) {
    hub.jobs = [];
    await open(list());
    assert.equal(switches().length, 2);
    await turn(0, several);
    await turn(1, rebake);
    assert.equal(start().disabled, !jobs.length);
    await press(jobs.length ? 'Start' : 'Cancel');
    assert.deepEqual(hub.jobs, jobs);
  }
});

test('Night run asks once, says what is made and left out, and queues each step after the ones before it', async () => {
  const props = () => [prop('Barrel', noMesh), prop('Chest', { ...noMesh, retopo: { ...noMesh.retopo, settings: { method: 'lato2' } } }), prop('Lamp'),
    prop('Tiles', { ...noMesh, images: { settings: { tileable: true } } }), prop('Vase', { ...oldPicture, mesh: { sculpted: 5 } })];
  const { host } = await mount(MESH, props());
  const [button] = host.byClass('ms-night');
  assert.deepEqual([hub.jobs, button.disabled, host.byClass('ms-go')[0].classList.contains('primary'), button.classList.contains('primary')],
    [[], false, true, false]);
  button.click();
  button.click();
  await settle();
  assert.equal(document.body.all((e) => e.tagName === 'DIALOG' && e.open).length, 1);
  assert.equal(document.activeElement.textContent, 'Cancel');
  for (const said of [/3D: models for 2 props/, /Retopo: clean meshes for 2 props/, /Projection: textures baked for 2 props/,
    /Left out: Tiles \(a tileable texture\); Vase \(out of date, but worked on or refined by you\)\./, /Up to date already: 1 prop\./,
    /Omni-Texture and 3D-Refine are not part of this run\./]) assert.match(words(), said);
  await press('Cancel');
  assert.deepEqual(hub.jobs, []);
  button.click();
  await settle();
  await press('Start');
  assert.deepEqual(hub.jobs, [['mesh', ['Barrel', 'Chest'], 'pixal3d', null], ['retopo', ['Barrel'], 'triflow', null],
    ['retopo', ['Chest'], 'lato2', null], ['projection', ['Barrel', 'Chest'], 'imesh', null]]);
  assert.deepEqual(hub.after, [null, ['j_1'], ['j_1', 'j_2'], ['j_1', 'j_2', 'j_3']]);
});

test('Night run after a job that works already: its clean mesh and bake build on that job too', async () => {
  const { host } = await mount(MESH, [prop('a', noMesh)]);
  hub.running = [{ ...jobOn('a', 'mesh'), id: 'theirs' }];
  host.byClass('ms-night')[0].click();
  await settle();
  await press('Start');
  assert.deepEqual([sent(), hub.after], [[['retopo', ['a']], ['projection', ['a']]], [['theirs'], ['theirs', 'j_1']]]);
  // Not on an Omni-Texture: should that fail, the prop still gets its clean mesh and its bake.
  const again = await mount(MESH, [prop('b', { retopo: { obj: null, variants: [] } })]);
  hub.running = [{ ...jobOn('b', 'omnitexture'), id: 'omni' }];
  hub.after.length = 0;
  again.host.byClass('ms-night')[0].click();
  await settle();
  await press('Start');
  assert.ok(hub.after.length);
  assert.ok(!hub.after.flat().includes('omni'));
});

test('Night run: a prop painted or changed while the question is open gets nothing the question did not name', async () => {
  const { host } = await mount(MESH, [prop('a', noMesh), prop('b', { projection: { stale: true } }), prop('c', { projection: { stale: true } })]);
  host.byClass('ms-night')[0].click();
  await settle();
  onHub('b').projection.painted = '1';
  onHub('c').images.chosen = 'images/0002.png';      // (it would need a new 3D model now)
  hub.props.push(prop('new', noMesh));
  await press('Start');
  assert.deepEqual(sent(), [['mesh', ['a']], ['retopo', ['a']], ['projection', ['a']]]);
});

test('Night run: textures off and Omni-Texture not painted are said; Hi3D without its models asks for them', async () => {
  const { host } = await mount(MESH, [prop('a', { ...noMesh, mesh: { glb: null, settings: { geometry: 'hi3d' } }, omnitexture: { settings: { chosen: true } } })]);
  store.project.ui.textures = { mesh: false };
  store.status.hi3d = { available: false, code: true };
  const [button] = host.byClass('ms-night');
  button.click();
  await settle();
  assert.match(words(), /Textures now is NO: the new 3D models are plain grey, and so are their bakes\./);
  assert.match(words(), /Chosen for Omni-Texture, but not painted: a\./);
  await press('Start');
  assert.match(words(), /Use Hi3D for this prop\?/);
  await press('Cancel');
  assert.deepEqual(hub.jobs, []);
  store.status.hi3d = { available: true, code: true };
  button.click();
  await settle();
  await press('Start');
  assert.deepEqual(hub.jobs.map(([stage, , , params]) => [stage, params]), [['mesh', { textured: false }], ['retopo', null], ['projection', null]]);
});

test('Night run: nothing to make is said with the reasons; a step the hub refuses is told with what was started', async () => {
  const nothing = await mount(MESH, [prop('a'), prop('b', { ...noMesh, images: { chosen: null, candidates: [] } })]);
  nothing.host.byClass('ms-night')[0].click();
  await settle();
  assert.match(words(), /Nothing to make.*Left out: b \(no picture yet\)\..*Up to date already: 1 prop\./);
  assert.deepEqual(buttons(), ['OK']);
  await press('OK');
  const { host } = await mount(MESH, [prop('a', noMesh), prop('b', noMesh)]);
  hub.refuseJob = (body) => (body.stage === 'retopo' ? 'TriFlow is not installed.' : '');
  host.byClass('ms-night')[0].click();
  await settle();
  await press('Start');
  assert.deepEqual(sent(), [['mesh', ['a', 'b']]]);
  assert.match(words(), /Started: 3D models for 2 props\.Not started: clean meshes for 2 props, bakes for 2 props\.The reason: TriFlow is not installed\./);
  await press('OK');
});

test('Stop on one job of a run offers to stop them all, after a reload too: the last one first', async () => {
  const run = () => [['j3', 'projection', ['j1', 'j2']], ['j2', 'retopo', ['j1']], ['j1', 'mesh', []]].map(([id, stage, after]) => hubJob({
    id, stage, after, project: 'Props', status: id === 'j1' ? 'running' : 'queued', prop_ids: ['a', 'b'], progress: {}, errors: {}, skipped: [],
  }));
  for (const [label, cancelled] of [['Go on', []], ['Stop only this step', ['j1']], ['Stop the whole run', ['j3', 'j2', 'j1']]]) {
    await mount(MESH, [prop('a', noMesh), prop('b', noMesh)]);
    store.jobs = hub.running = run();
    const done = cancelJob(store.jobs[2]);
    await settle();
    assert.match(words(), /Not finished yet: 3D models for 2 props, clean meshes for 2 props, bakes for 2 props\./);
    assert.equal(document.activeElement.textContent, 'Go on');
    await press(label);
    await done;
    assert.deepEqual(hub.cancelled, cancelled, label);
  }
  // A later step stops with the ones before it as well; a job of its own asks what it always did.
  store.jobs = hub.running = run();
  hub.cancelled = [];
  const later = cancelJob(store.jobs[0]);
  await settle();
  await press('Stop the whole run');
  await later;
  assert.deepEqual(hub.cancelled, ['j3', 'j2', 'j1']);
  store.jobs = hub.running = run().slice(2);
  const alone = cancelJob(store.jobs[0]);
  await settle();
  assert.match(words(), /Stop this batch\?/);
  await press('Cancel');
  await alone;
});

test('a job the run left no props ends without a word, and does not hold its stage back', async () => {
  await mount(RETOPO, [prop('a', { retopo: { obj: null, variants: [] } }), prop('b')]);
  await startForAll('retopo', [['retopo', ['a'], 'triflow'], ['retopo', ['b'], 'lato2']], null, ['j0']);
  const list = (status) => [['j_2', ['b']], ['j_1', ['a']]].map(([id, ids]) => ({ ...hubJob({ id, stage: 'retopo', project: 'Props', status, prop_ids: ids,
    progress: { done: status === 'done' ? 1 : 0 }, errors: {} }), after: ['j0'], skipped: [] }));
  hub.running = list('queued');
  await pollJobs();
  hub.running = [{ ...list('done')[0], status: 'cancelled', prop_ids: [], props: {}, skipped: ['b'] }, list('done')[1]];
  await pollJobs();
  await settle();
  completeStages();
  assert.equal(store.completed.retopo, true);
  assert.deepEqual(toasts(), ['Clean mesh ready for a.']);
});

test('a prop left out because the size to bake is not there says so: a toast, and its tile, after a reload too', async () => {
  const why = 'Not baked: it was to be baked from its clean mesh of 4k vertices.';
  const list = (status, ids) => [{ ...hubJob({ id: `size_${ids.length}`, stage: 'projection', tool: 'imesh', project: 'Props', status, prop_ids: ids,
    progress: { done: status === 'queued' ? 0 : ids.length }, errors: {} }), skipped: [] }];
  const ended = (ids) => [{ ...list('done', ids)[0], status: 'error', errors: { a: why }, skipped: ['a', 'c'] }];
  for (const left of [[], ['b']]) {
    await mount(PROJECTION, [prop('a'), prop('b'), prop('c')]);
    hub.running = list('queued', ['a', ...left, 'c']).map((job) => ({ ...job, id: `size_${left.length}` }));
    await pollJobs();
    hub.running = ended(left);
    await pollJobs();
    await settle();
    assert.deepEqual([toasts(), store.jobErrors], [[`a: ${why}`], { 'projection:a': why }]);     // (c: the job before told)
  }
  const errors = {};
  takePastErrors(ended(['b']).map((job) => ({ ...job, outdated: [] })), errors);
  assert.deepEqual(errors, { 'projection:a': why });
  takePastErrors(ended(['b']).map((job) => ({ ...job, outdated: ['a'] })), errors);
  assert.deepEqual(errors, {});
  // The queue's notification counts it as well.
  const tracker = newTracker();
  track(tracker, list('queued', ['b']));
  const [failed, finished] = track(tracker, ended(['b']));
  assert.deepEqual([failed.type, failed.failed, failed.total, finished.made, finished.failed], ['failed', 1, 2, 1, 1]);
});
