// "Made for" in the page (stages/exportopts.js; project.export.engine) on a fake page: the choice of Projection, All
// Pivots and Export, what each engine's words say, what it sends, and that two picks in a row, a pick the hub does
// not take and a second tab all end with what the hub has. On Export a pick saves nothing, and none is possible while
// the props are being saved.
//   node --test code/tests/web/exportopts.test.mjs
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

// ---- a page, as far as these modules use one (as in lods.test.mjs) -------------------------------------------------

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
globalThis.Node = FakeNode;
const windowHeard = {};      // what the page listens to on the window and the document
const pageHeard = {};
globalThis.addEventListener = (type, fn) => (windowHeard[type] ||= []).push(fn);
const toasts = [];           // every message said, whether or not it is still on screen
const toastHost = new FakeEl('div');
const add = toastHost.append.bind(toastHost);
toastHost.append = (el) => { toasts.push(el.textContent); add(el); };
globalThis.document = {
  addEventListener: (type, fn) => (pageHeard[type] ||= []).push(fn), removeEventListener() {},
  hidden: false, activeElement: null, documentElement: { dataset: {} }, body: new FakeEl('body'),
  querySelector: () => null,
  getElementById: () => toastHost,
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
await import(VIEWER);      // (read here, so that no test waits for its file)
const load = (path) => import(new URL(`../../spellcast/static/js/${path}`, import.meta.url));
const { emit, on, store } = await load('store.js');
const { engineSaved, reloadProject, rereadEngine, saveEverything, setEngine } = await load('actions.js');
const { CHOICES, madeFor, normalNote, saveTitle } = await load('stages/exportopts.js');
const { default: PROJECTION } = await load('stages/projection.js');
const { default: PIVOTS } = await load('stages/pivots.js');
const { default: EXPORT, SAVES, savesWords } = await load('stages/export.js');

// ---- the hub -------------------------------------------------------------------------------------------------------

// engine: what project.json has. holding: its answers to PATCHes of the project and to saves wait for release().
// slowAsk: its answer to what it has waits for that. refuse: it takes no pick; down: it cannot be reached at all.
const hub = { engine: null, calls: [], holding: false, held: [], refuse: false, down: false, afterRead: null, slowAsk: null };
const reply = (body, status = 200) => ({ ok: status < 300, status, text: async () => JSON.stringify(body) });
const wait = () => (hub.holding ? new Promise((resolve) => hub.held.push(resolve)) : null);
const release = async (n = Infinity) => {
  for (const resolve of hub.held.splice(0, n)) resolve();
  await settle();
};
const BAKE = 'projection/bake_001/projection.glb';
const aProp = (id) => ({
  id, name: id, images: { chosen: 'images/0001.png', candidates: ['images/0001.png'], views: [] },
  mesh: { glb: 'mesh/mesh.glb', settings: {} }, omnitexture: { settings: {} },
  retopo: { obj: 'retopo/22k/retopo.obj', source: 'mesh/mesh.glb', method: 'triflow', accepted: true, stats: { has_uv: true }, variants: [], settings: {} },
  projection: { settings: {}, glb: BAKE, source_mesh: 'mesh/mesh.glb', source_retopo: 'retopo/22k/retopo.obj', stale: false, maps: [], stats: {}, lods: [] },
});
const project = () => ({ id: 'Props', name: 'Props', props: [aProp('p_1'), aProp('p_2')], ui: {}, export: { engine: hub.engine } });
globalThis.fetch = async (path, init = {}) => {
  const method = init.method || 'GET';
  const body = typeof init.body === 'string' ? JSON.parse(init.body) : null;
  if (hub.down) throw new TypeError('fetch failed');
  if (path === '/api/projects/Props' && method === 'PATCH') {
    if (!body.export) return reply(project());
    const picking = 'engine' in body.export;
    hub.calls.push(picking ? `pick ${body.export.engine}` : 'ask');
    if (picking) await wait();
    else await hub.slowAsk;
    if (picking && hub.refuse) return reply({ detail: 'Not now.' }, 400);
    if (picking) hub.engine = body.export.engine;
    return reply(project());
  }
  if (path === '/api/projects/Props') {
    const read = project();
    await hub.afterRead;
    return reply(read);
  }
  if (path.endsWith('/export') || path.endsWith('/export-all')) {
    hub.calls.push(`save as ${{ engine: hub.engine, ...body.export }.engine}`);
    await wait();
    return reply({ folder: 'exports\\Props', files: ['p_1\\L_p_1.fbx'], warnings: [] });
  }
  if (method !== 'GET' && !path.includes('/thumbs/')) hub.calls.push(`${method} ${path}`);
  return reply(path.startsWith('/api/jobs') ? [] : null);
};
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((resolve) => realTimeout(resolve, 0)); };

// ---- a stage on screen ----------------------------------------------------------------------------------------------

let view = null;      // {STAGE, ctx}: the one on screen
on('project', () => view?.STAGE.update(view.ctx));
on('export', () => view?.STAGE.update(view.ctx));
let opened = 0;
/** The page on a project the hub has made for `engine`, `STAGE` on screen. */
async function open(STAGE, engine = null) {
  view?.STAGE.unmount();
  view = null;
  await engineSaved();
  Object.assign(hub, { engine, calls: [], holding: false, held: [], refuse: false, down: false, afterRead: null, slowAsk: null });
  toasts.length = 0;
  Object.assign(store, {
    connected: true, jobs: [], jobErrors: {}, completed: {}, bust: {}, openStamp: ++opened,
    status: { tools: { imesh: { state: 'stopped', installed: true, supported: true } }, install: { running: false, components: {} } },
    project: project(),
  });
  const host = new FakeEl('div');
  const ctx = { selectedId: 'p_1', stageId: STAGE.id, project: store.project, select() {}, goto() {}, moving: false };
  STAGE.mount(host, ctx);
  view = { STAGE, ctx };
  await settle();
  const select = () => host.all((e) => e.tagName === 'SELECT')[0];
  return {
    host,
    select,
    words: () => host.all((e) => e.tagName === 'SELECT')[0].parentNode.parentNode.byClass('hint')[0].textContent,
    pick: (value) => { select().value = value; select().fire('change'); },
    button: (words) => host.all((e) => e.tagName === 'BUTTON' && e.textContent === words)[0],
    format: (fmt) => host.all((e) => e.tagName === 'BUTTON' && e.dataset.format === fmt)[0],
  };
}
const engine = () => store.project.export.engine;

// ---- the words ------------------------------------------------------------------------------------------------------

test('each choice says what Export all saves, and the texts under it follow and mention the LODs', () => {
  assert.deepEqual(CHOICES.map((c) => [c.value, c.label]),
    [[null, 'All formats'], ['unreal', 'Unreal'], ['unity', 'Unity'], ['godot', 'Godot'], ['blender', 'Blender']]);
  assert.deepEqual(CHOICES.map((c) => c.saves.split(' ')[0]), ['GLB,', 'FBX', 'FBX', 'GLB', 'GLB']);
  assert.match(CHOICES[1].saves, /DirectX normals and loose maps/);
  assert.match(CHOICES[2].saves, /OpenGL normals and loose maps/);
  assert.match(savesWords(null), /as \.glb, \.fbx and \.obj/);
  assert.match(savesWords('unreal'), /each as \.fbx with its maps as PNG/);
  assert.match(savesWords('godot'), /each as one \.glb/);
  for (const { value } of CHOICES) {
    assert.match(savesWords(value), /LODs \(_LOD1, _LOD2/);
    assert.match(EXPORT.enter.hover(), /LODs/);
  }
  assert.equal(SAVES, savesWords(null));
});

test('the save buttons\' tooltips name the engine\'s direction of normals where the hub gives the file one', () => {
  assert.match(saveTitle('fbx', 'unreal'), /Unreal: DirectX normals.*maps as PNG/);
  assert.match(saveTitle('obj', 'unreal'), /DirectX normals/);
  assert.match(saveTitle('fbx', 'unity'), /Unity: OpenGL normals/);
  for (const same of ['godot', 'blender']) {
    for (const format of ['glb', 'fbx', 'obj']) assert.equal(saveTitle(format, same), saveTitle(format, null));
  }
  assert.equal(saveTitle('glb', 'unreal'), saveTitle('glb', null));       // a GLB is the same for every engine
  assert.equal(normalNote(null), '');
  assert.match(normalNote('unreal'), /DirectX normals, whatever is picked here/);
  assert.match(normalNote('unity'), /OpenGL normals, whatever is picked here/);
  assert.match(normalNote('blender'), /GLB.*still counts for the \.fbx and \.obj buttons/);
});

// ---- the choice in the three places ---------------------------------------------------------------------------------

test('Projection has it above the save buttons, says by "Normal map for" that the files follow it, and sends a pick', async () => {
  const stage = await open(PROJECTION);
  const foot = stage.host.byClass('sv-foot')[0].children;
  const at = foot.findIndex((c) => c.all((e) => e.tagName === 'SELECT').length);
  assert.ok(at >= 0 && foot[at + 1].classList.contains('sv-export'), 'right above [.glb] [.fbx] [.obj]');
  const note = () => stage.host.byClass('sv-settings')[0].all((e) => e.classList.contains('hint') && /made for/.test(e.textContent));
  assert.deepEqual([stage.select().value, note().length], ['', 0]);
  assert.match(stage.words(), /^Export all saves GLB, FBX and OBJ, with all maps\.$/);
  const before = stage.format('fbx').title;

  stage.pick('unreal');
  assert.equal(engine(), 'unreal', 'shown at once');
  await engineSaved();
  await settle();
  assert.deepEqual([hub.calls, hub.engine, stage.select().value], [['pick unreal'], 'unreal', 'unreal']);
  assert.match(stage.words(), /FBX with DirectX normals and loose maps/);
  assert.match(note()[0].textContent, /DirectX normals, whatever is picked here/);
  assert.notEqual(stage.format('fbx').title, before);
  assert.match(stage.format('fbx').title, /DirectX/);

  stage.pick('');
  await engineSaved();
  await settle();
  assert.deepEqual([hub.engine, engine(), note().length], [null, null, 0]);
});

test('a pick shows on the other pages: All Pivots and Export have the same choice', async () => {
  for (const STAGE of [PIVOTS, EXPORT]) {
    const stage = await open(STAGE, 'godot');
    assert.equal(stage.select().value, 'godot', STAGE.id);
    assert.match(stage.words(), /GLB with its maps inside/);
    setEngine('unity');                        // (as picked on another page)
    await engineSaved();
    await settle();
    assert.equal(stage.select().value, 'unity', STAGE.id);
    assert.match(stage.words(), /OpenGL normals/);
  }
});

// ---- ending with what the hub has -----------------------------------------------------------------------------------

test('two picks in a row are sent one after the other, and the first answer does not put the page back', async () => {
  const stage = await open(PIVOTS);
  hub.holding = true;
  stage.pick('unreal');
  stage.pick('unity');
  await settle();
  assert.deepEqual(hub.calls, ['pick unreal'], 'the second waits for the first');
  await release(1);
  assert.deepEqual([hub.engine, engine(), stage.select().value], ['unreal', 'unity', 'unity']);
  await release();
  await engineSaved();
  assert.deepEqual([hub.calls, hub.engine, engine(), stage.select().value], [['pick unreal', 'pick unity'], 'unity', 'unity', 'unity']);
});

test('a pick the hub refuses goes back to what the hub has, also when another tab changed that meanwhile', async () => {
  const stage = await open(PIVOTS);
  Object.assign(hub, { engine: 'blender', refuse: true });       // (the page still shows "All formats")
  stage.pick('unreal');
  await engineSaved();
  await settle();
  assert.deepEqual([hub.engine, engine(), stage.select().value], ['blender', 'blender', 'blender']);
  assert.equal(toasts.length, 1);
  assert.match(toasts[0], /could not be saved: Not now\./);
});

test('with the hub away, a pick goes back to what it had when it was last heard', async () => {
  const stage = await open(PIVOTS, 'unity');
  hub.down = true;
  stage.pick('godot');
  stage.pick('unreal');
  await engineSaved();
  await settle();
  assert.deepEqual([engine(), stage.select().value], ['unity', 'unity']);
});

test('of two picks in a row, a refused one leaves the one the hub took', async () => {
  const stage = await open(PIVOTS);
  hub.holding = true;
  stage.pick('unreal');
  stage.pick('unity');
  await settle();
  await release(1);               // Unreal taken ...
  hub.refuse = true;
  await release();                // ... Unity not
  await engineSaved();
  assert.deepEqual([hub.engine, engine(), stage.select().value], ['unreal', 'unreal', 'unreal']);

  hub.refuse = true;
  stage.pick('godot');
  stage.pick('blender');
  await settle();
  await release(1);               // Godot not ...
  hub.refuse = false;
  await release();                // ... Blender taken
  await engineSaved();
  assert.deepEqual([hub.engine, engine(), stage.select().value], ['blender', 'blender', 'blender']);
});

test('the tab turned to takes what the other tab picked, asked without opening the project', async () => {
  const stage = await open(PIVOTS);
  hub.engine = 'unity';
  for (const heard of windowHeard.focus) heard();
  for (const heard of pageHeard.visibilitychange) heard();
  await settle();
  assert.deepEqual([engine(), stage.select().value], ['unity', 'unity']);
  assert.deepEqual(hub.calls.filter((c) => c === 'ask'), ['ask'], 'asked once for both');
});

test('neither an asking nor a reading of the project that began before a pick undoes it', async () => {
  const stage = await open(PIVOTS);
  let arrive;
  hub.afterRead = new Promise((resolve) => { arrive = resolve; });
  const reading = reloadProject();             // (the project as it is now: no engine)
  stage.pick('unreal');
  const asking = rereadEngine();              // (nothing to ask while a pick is on its way)
  await engineSaved();
  arrive();
  await Promise.all([reading, asking]);
  await settle();
  assert.deepEqual([hub.engine, engine(), stage.select().value], ['unreal', 'unreal', 'unreal']);
  assert.ok(!hub.calls.includes('ask'));
});

// ---- saving ---------------------------------------------------------------------------------------------------------

test('on Export a pick saves nothing and says to export again; none can be made while the props are saved', async () => {
  const stage = await open(EXPORT);
  const told = () => stage.host.byClass('sv-warning').filter((e) => !e.hidden).map((e) => e.textContent);
  assert.deepEqual(told(), []);
  stage.pick('unity');
  await engineSaved();
  await settle();
  assert.deepEqual(hub.calls, ['pick unity'], 'no save');
  assert.deepEqual(told(), ['Press “Export all” to save the files this way.']);
  hub.refuse = true;                          // (a pick the hub does not take leaves nothing new to save)
  stage.pick('blender');
  await engineSaved();
  await settle();
  assert.deepEqual([engine(), told()], ['unity', ['Press “Export all” to save the files this way.']]);
  hub.refuse = false;
  stage.pick('');                             // back to what it was before the first pick: nothing to say
  await engineSaved();
  await settle();
  assert.deepEqual([engine(), told()], [null, []]);
  stage.pick('unity');
  await engineSaved();
  await settle();
  hub.calls = ['pick unity'];

  hub.holding = true;
  stage.button('Export all').click();
  await settle();
  assert.deepEqual([stage.select().disabled, told()], [true, []]);
  assert.match(stage.words(), /once the saving is through/);
  stage.pick('unreal');                       // (a disabled list takes no pick; were one to come, it is not sent)
  await settle();
  hub.holding = false;
  await release();
  assert.deepEqual(hub.calls, ['pick unity', 'save as unity', 'save as unity']);
  assert.deepEqual([stage.select().disabled, hub.engine, stage.select().value, told()], [false, 'unity', 'unity', []]);

  stage.pick('godot');
  await engineSaved();
  await settle();
  assert.deepEqual(told(), ['Press “Export all again” to save the files this way.']);
  assert.match(stage.host.textContent, /each as one \.glb/);
  assert.equal(hub.calls.length, 4, 'still no save');
  stage.pick('unity');                       // back to what was saved: nothing to say
  await engineSaved();
  await settle();
  assert.deepEqual(told(), []);
});

test('a save button and "Export all" send the pick first, and so does what copies the project\'s files', async () => {
  const stage = await open(PROJECTION);
  hub.holding = true;
  stage.pick('unreal');
  stage.format('fbx').click();
  await settle();
  assert.deepEqual(hub.calls, ['pick unreal'], 'the save waits');
  hub.holding = false;
  await release();
  assert.deepEqual(hub.calls, ['pick unreal', 'save as unreal']);

  await open(PIVOTS);
  hub.holding = true;
  setEngine('unity');
  EXPORT.enter.run();                          // (the call to action of All Pivots)
  await settle();
  assert.deepEqual(hub.calls, ['pick unity'], 'the saving waits');
  hub.holding = false;
  await release();
  assert.deepEqual(hub.calls, ['pick unity', 'save as unity', 'save as unity']);

  await open(PIVOTS);
  hub.holding = true;
  setEngine('godot');
  let done = false;
  const copying = saveEverything('backed up').then(() => { done = true; });
  await settle();
  assert.equal(done, false, 'not yet in project.json');
  hub.holding = false;
  await release();
  await copying;
  assert.equal(hub.engine, 'godot');
});

// (once a saving is through, the button says "Export all again")
const exportButton = (stage) => stage.button('Export all') || stage.button('Export all again');

test('"Export all" clicked right after turning to the window waits for what another tab picked, and says nothing false', async () => {
  const stage = await open(EXPORT);
  let answered;
  hub.slowAsk = new Promise((resolve) => { answered = resolve; });
  hub.engine = 'godot';                        // (another window)
  for (const heard of windowHeard.focus) heard();
  exportButton(stage).click();
  await settle();
  assert.deepEqual(hub.calls, ['ask'], 'the saving waits');
  answered();
  await settle();
  assert.deepEqual(hub.calls, ['ask', 'save as godot', 'save as godot']);
  assert.equal(stage.select().value, 'godot');
  assert.deepEqual(stage.host.byClass('sv-warning').filter((e) => !e.hidden).map((e) => e.textContent), []);
});

test('a pick in another tab while the props are saved leaves this saving as it began, and the page says so', async () => {
  const stage = await open(EXPORT, 'unity');
  hub.holding = true;
  exportButton(stage).click();
  await settle();
  hub.engine = 'godot';
  await release(1);                            // the first prop is through, the second is asked for
  for (const heard of windowHeard.focus) heard();
  await settle();
  hub.holding = false;
  await release();
  assert.deepEqual(hub.calls.filter((c) => c !== 'ask'), ['save as unity', 'save as unity']);
  assert.equal(stage.select().value, 'godot');
  assert.deepEqual(stage.host.byClass('sv-warning').filter((e) => !e.hidden).map((e) => e.textContent),
    ['Press “Export all again” to save the files this way.']);
});
