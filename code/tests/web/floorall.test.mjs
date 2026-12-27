// "Stand all props on the floor" (stages/floorall.js) on a fake page, on All Pivots with a stand-in viewer: what the
// window says and offers, what is sent, that the model on screen goes along, that every press can be put back - with its
// button, and with Ctrl+Z in the order things were done - and that nothing moves while the props are being saved. The hub
// here answers as told; what it works out itself: test_floor.py.
//   node --test code/tests/web/floorall.test.mjs
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

// ---- a page, as far as these modules use one (as in exportopts.test.mjs) ------------------------------------------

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
const pageKeys = new Set();  // the page's key listeners (press)
globalThis.addEventListener = () => {};
const toasts = [];           // every message said, whether or not it is still on screen
const toastHost = new FakeEl('div');
const add = toastHost.append.bind(toastHost);
toastHost.append = (el) => { toasts.push(el.textContent); add(el); };
const body = new FakeEl('body');
const dialog = () => body.all((e) => e.tagName === 'DIALOG' && e.open).at(-1) ?? null;
globalThis.document = {
  addEventListener: (type, fn) => { if (type === 'keydown') pageKeys.add(fn); },
  removeEventListener: (type, fn) => { if (type === 'keydown') pageKeys.delete(fn); },
  hidden: false, activeElement: null, documentElement: { dataset: {} }, body,
  querySelector: (sel) => (sel === 'dialog[open]' ? dialog() : null),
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
const { viewer } = await import(VIEWER);
const load = (path) => import(new URL(`../../spellcast/static/js/${path}`, import.meta.url));
const { on, store } = await load('store.js');
const { placementsSaved, renameProject } = await load('actions.js');
const { holdMadeFor } = await load('stages/exportopts.js');
const { canGoBack, listed } = await load('stages/floorall.js');
const { default: PIVOTS } = await load('stages/pivots.js');

// ---- the hub ------------------------------------------------------------------------------------------------------

const at = (...move) => ({ move, turn: [0, 0, 0, 1] });
const FLOOR = at(0, 0.5, 0);
/** A prop with a 3D model (glb: null for none) that stands at `placement`. */
const aProp = (id, name, placement = null, glb = 'mesh/mesh.glb') => ({
  id, name, placement, images: { chosen: 'images/0001.png', candidates: ['images/0001.png'], views: [] },
  mesh: { glb, settings: {} }, omnitexture: { settings: {} }, retopo: { obj: null, variants: [], settings: { sizes: [2] } },
  projection: { settings: {}, glb: null, maps: [], lods: [] },
});
// data: the project as the hub has it; plan: what GET .../floor answers; gone: ids whose model cannot be measured any
// more at the move; refuseUndo: another tab put them back already. sent: every change asked for. holding: the answers to
// what is asked of .../floor wait for release().
const hub = {};
const copy = (x) => JSON.parse(JSON.stringify(x));
const reply = (answer, status = 200) => ({ ok: status < 300, status, text: async () => JSON.stringify(answer) });
const propOf = (id) => hub.data.props.find((p) => p.id === id);
function stand(ids) {
  const moved = ids.filter((id) => !hub.gone.includes(id));
  hub.data.stood ||= {};
  for (const id of moved) {
    hub.data.stood[id] = { before: hub.data.stood[id]?.before ?? propOf(id).placement, after: FLOOR };
    propOf(id).placement = FLOOR;
  }
  return { moved, problems: hub.gone.map((id) => ({ id, why: 'Its model file is missing.' })) };
}
function putBack() {
  const kept = Object.entries(hub.data.stood || {});
  const moved = kept.filter(([id, { after }]) => JSON.stringify(propOf(id).placement) === JSON.stringify(after));
  for (const [id, { before }] of moved) {
    propOf(id).placement = before;
    delete hub.data.stood[id];
  }
  return { moved: moved.map(([id]) => id), left: kept.length - moved.length };
}
globalThis.fetch = async (path, init = {}) => {
  const method = init.method || 'GET';
  const sent = typeof init.body === 'string' ? JSON.parse(init.body) : null;
  const url = `/api/projects/${hub.data.id}`;
  if (path.startsWith(`${url}/floor`)) {
    hub.sent.push(sent ? [`${method} floor`, sent.props] : [`${method} ${path.slice(url.length + 1)}`]);
    if (hub.holding) await new Promise((resolve) => hub.held.push(resolve));
    if (method === 'GET') return reply(hub.plan);
    if (!path.endsWith('/undo')) return reply(stand(sent.props));
    if (hub.refuseUndo) {
      putBack();                       // (the other tab's)
      return reply({ detail: 'There is nothing to put back.' }, 409);
    }
    return reply(putBack());
  }
  if (path === `${url}/rename`) {
    Object.assign(hub.data, { id: sent.name, name: sent.name });
    return reply(hub.data);
  }
  if (path === url) {
    hub.reads += method === 'GET' ? 1 : 0;
    return reply(hub.data);
  }
  const prop = new RegExp(`^${url}/props/([^/]+)$`).exec(path);
  if (prop && method === 'PATCH') {
    hub.sent.push([`PATCH ${prop[1]}`, sent.placement]);
    Object.assign(propOf(prop[1]), sent);
    return reply(propOf(prop[1]));
  }
  return reply(path.startsWith('/api/jobs') ? [] : null);
};
const turns = async (n) => { for (let i = 0; i < n; i++) await new Promise((resolve) => realTimeout(resolve, 0)); };
/** Waits until `done()` says so: as long as it takes, in turns of the page. */
async function until(done, what) {
  for (let i = 0; i < 5000; i++) {
    if (done()) return;
    await turns(1);
  }
  assert.fail(`never came: ${what}`);
}
const settle = () => turns(30);
const release = async () => {
  hub.holding = false;
  for (const resolve of hub.held.splice(0)) resolve();
  await settle();
};

// ---- All Pivots on screen -----------------------------------------------------------------------------------------

let view = null;
on('project', () => view && PIVOTS.update(view));
on('prop', () => view && PIVOTS.update(view));
let opened = 0;
/** All Pivots on a project of its own with `props`, the first selected. plan: what the hub finds. more: of the project. */
async function open(props, plan = {}, more = {}) {
  PIVOTS.unmount();
  view = null;
  opened += 1;
  Object.assign(hub, {
    data: { id: `P${opened}`, name: 'Props', ui: {}, export: { engine: null, collision: false }, props: copy(props), ...copy(more) },
    plan: { moves: [], own: [], standing: 0, problems: [], ...plan },
    gone: [], refuseUndo: false, sent: [], reads: 0, holding: false, held: [],
  });
  toasts.length = 0;
  Object.assign(store, {
    connected: true, jobs: [], jobErrors: {}, completed: {}, bust: {}, openStamp: opened,
    status: { tools: {}, install: { running: false, components: {} } }, project: copy(hub.data),
  });
  const host = new FakeEl('div');
  const ctx = { selectedId: props[0].id, stageId: 'pivots', project: store.project, select() {}, goto() {}, moving: false };
  PIVOTS.mount(host, ctx);
  view = ctx;
  await until(() => viewer.onPlaced || !props[0].mesh.glb, 'the model on screen');
  const buttons = () => host.byClass('sv-floor-all')[0].children;
  return {
    host,
    go: () => buttons()[0],
    back: () => buttons()[1],
    /** What the second button says, null while there is none. */
    offers: () => (buttons()[1].hidden ? null : buttons()[1].textContent),
    select: (id) => { view.selectedId = id; PIVOTS.update(view); },
    /** The button pressed -> the window it opens. */
    async press() {
      await idle(this);
      buttons()[0].click();
      await until(dialog, 'the window');
      return dialog();
    },
  };
}
/** The page is through with what was pressed: the hub has answered, and both buttons can be pressed. */
const idle = async (stage) => {
  await turns(1);                      // (what was chosen in the window is heard a moment later)
  await until(() => !stage.go().disabled, 'the end of it');
};
const choices = (dlg) => dlg.byClass('modal-actions')[0].children.map((b) => b.textContent);
const choose = (dlg, words) => dlg.byClass('modal-actions')[0].children.find((b) => b.textContent === words).click();
const said = (dlg) => dlg.byClass('modal-text').map((p) => p.textContent);
const changes = () => hub.sent.filter(([what]) => !what.startsWith('GET'));
/** Ctrl+Z on the page -> whether a listener took it; those after it are not told then. */
function undo(repeat = false) {
  let taken = false;
  let stopped = false;
  const event = { key: 'z', type: 'keydown', repeat, ctrlKey: true, metaKey: false, altKey: false, shiftKey: false,
    preventDefault() { taken = true; }, stopImmediatePropagation() { stopped = true; }, stopPropagation() {} };
  for (const fn of [...pageKeys]) if (!stopped) fn(event);
  return taken;
}
const three = () => [aProp('p_1', 'Lamp'), aProp('p_2', 'Shelf', at(0, 3, 0)), aProp('p_3', 'Crate', FLOOR)];
const PLAN = { moves: ['p_1', 'p_2'], own: ['p_2'], standing: 1 };

// ---- the press ----------------------------------------------------------------------------------------------------

test('it says what will move, moves it in one request, and the model on screen goes along', async () => {
  const stage = await open(three(), PLAN);
  assert.deepEqual([stage.go().textContent, stage.go().disabled, stage.offers()], ['Stand all props on the floor', false, null]);
  const dlg = await stage.press();
  assert.deepEqual(hub.sent, [['GET floor']], 'nothing moved yet');
  const words = said(dlg);
  assert.equal(words.length, 3);
  assert.match(words[0], /^2 of 3 props will move, so that each stands on the floor of its saved files with the origin under its middle\./);
  assert.equal(words[1], '1 of them was moved before: Shelf.');
  assert.match(words[2], /^A prop for a wall or a ceiling goes to the floor too\./);
  assert.doesNotMatch(words[2], /Back as it was made/, 'that takes its turn away too, and puts it back nowhere');
  assert.deepEqual(choices(dlg), ['Cancel', 'Only the other 1', 'Move 2 props']);
  const shown = viewer.shown.length;
  choose(dlg, 'Move 2 props');
  await idle(stage);
  assert.deepEqual(changes(), [['POST floor', ['p_1', 'p_2']]]);
  assert.deepEqual([viewer.placed, viewer.shown.length], [FLOOR, shown], 'moved where it is, not loaded again');
  assert.deepEqual(store.project.props.map((p) => p.placement), [FLOOR, FLOOR, FLOOR]);
  assert.deepEqual([stage.offers(), toasts], ['Put 2 props back', ['2 props moved to the floor.']]);
});

test('only those not moved before, when the artist says so; Cancel and closing move none', async () => {
  const stage = await open(three(), PLAN);
  choose(await stage.press(), 'Cancel');
  await settle();
  (await stage.press()).close();
  await settle();
  assert.deepEqual([changes(), stage.offers(), toasts], [[], null, []]);
  choose(await stage.press(), 'Only the other 1');
  await idle(stage);
  assert.deepEqual(changes(), [['POST floor', ['p_1']]]);
  assert.deepEqual(store.project.props[1].placement, at(0, 3, 0));
  assert.equal(stage.offers(), 'Put 1 prop back');
});

test('no such choice when all of them were moved before, or none was', async () => {
  for (const own of [[], ['p_1', 'p_2']]) {
    const stage = await open(three(), { ...PLAN, own });
    const dlg = await stage.press();
    assert.deepEqual(choices(dlg), ['Cancel', 'Move 2 props']);
    assert.equal(said(dlg)[1].startsWith('2 of them were moved before: Lamp and Shelf.'), own.length === 2);
    choose(dlg, 'Cancel');
    await settle();
  }
});

test('nothing to move: it says so and asks nothing; what cannot be measured is named with the reason', async () => {
  let stage = await open(three(), { standing: 3 });
  stage.go().click();
  await until(() => toasts.length, 'the words');
  assert.deepEqual([dialog(), changes(), toasts], [null, [], ['Every prop stands on the floor already.']]);

  const problems = [{ id: 'p_2', why: 'The model file is cut short.' }];
  stage = await open(three(), { standing: 2, problems });
  stage.go().click();
  await until(() => toasts.length, 'the words');
  assert.equal(dialog(), null);
  assert.deepEqual(toasts, ['No prop has to move. 1 cannot be measured and stays where it is: Shelf (The model file is cut short).']);

  stage = await open(three(), { moves: ['p_1'], problems: [...problems, { id: 'p_3', why: 'Its model file is missing.' }] });
  const dlg = await stage.press();
  assert.match(said(dlg)[0], /^1 of 3 props will move/);
  assert.equal(said(dlg)[1], '2 cannot be measured and stay where they are: Shelf (The model file is cut short) and '
    + 'Crate (Its model file is missing).');
  choose(dlg, 'Cancel');
  await settle();
});

test('a model that is gone by the time of the move is said, never left out silently', async () => {
  let stage = await open(three(), PLAN);
  let dlg = await stage.press();
  hub.gone = ['p_2'];
  choose(dlg, 'Move 2 props');
  await idle(stage);
  const gone = '1 cannot be measured and stays where it is: Shelf (Its model file is missing).';
  assert.deepEqual(toasts, ['1 prop moved to the floor.', gone]);

  stage = await open(three(), PLAN);
  dlg = await stage.press();
  hub.gone = ['p_1', 'p_2'];
  choose(dlg, 'Move 2 props');
  await idle(stage);
  assert.deepEqual(toasts, ['2 cannot be measured and stay where they are: Lamp (Its model file is missing) and '
    + 'Shelf (Its model file is missing).']);
  assert.equal(stage.offers(), null);
});

test('a prop picked while the hub is at it: its model goes along, and the button knows it is not through', async () => {
  const stage = await open(three(), PLAN);
  hub.holding = true;
  stage.go().click();
  await until(() => hub.held.length, 'the question');
  assert.deepEqual([stage.go().textContent, stage.go().disabled], ['Measuring the props…', true]);
  stage.select('p_2');
  assert.deepEqual([stage.go().textContent, stage.go().disabled], ['Measuring the props…', true]);
  await release();
  await until(dialog, 'the window');
  hub.holding = true;
  choose(dialog(), 'Move 2 props');
  await until(() => hub.held.length, 'the move');
  assert.equal(stage.go().disabled, true);
  await release();
  await idle(stage);
  await until(() => JSON.stringify(viewer.placed) === JSON.stringify(FLOOR), 'the model on the floor');
});

test('the page left while the props are measured: no window opens there', async () => {
  const stage = await open(three(), PLAN);
  hub.holding = true;
  stage.go().click();
  await until(() => hub.held.length, 'the question');
  PIVOTS.unmount();
  view = null;
  await release();
  assert.deepEqual([dialog(), changes()], [null, []]);
});

// ---- putting them back --------------------------------------------------------------------------------------------

test('the second button puts them back, and says which stay because they were placed again since', async () => {
  const stage = await open(three(), PLAN);
  choose(await stage.press(), 'Move 2 props');
  await idle(stage);
  viewer.drag(at(1, 1, 1));
  await placementsSaved();
  await settle();
  assert.equal(stage.offers(), 'Put 1 prop back', 'the one placed since is not counted');
  stage.back().click();
  await until(() => stage.offers() === null && !stage.go().disabled, 'the end of it');
  assert.deepEqual(store.project.props.map((p) => p.placement), [at(1, 1, 1), at(0, 3, 0), FLOOR]);
  assert.equal(toasts.at(-1), '1 prop put back. 1 placed again since stays.');
});

test('Ctrl+Z takes back what was done last: the drag after the press first, then the press', async () => {
  const stage = await open(three(), PLAN);
  choose(await stage.press(), 'Move 2 props');
  await idle(stage);
  viewer.drag(at(1, 1, 1));
  await placementsSaved();
  await settle();
  hub.sent = [];

  assert.ok(undo());
  await placementsSaved();
  await settle();
  assert.deepEqual(hub.sent, [['PATCH p_1', FLOOR]], 'the drag');
  assert.equal(stage.offers(), 'Put 2 props back');

  hub.holding = true;
  assert.ok(undo());
  await until(() => hub.held.length, 'the press');
  assert.ok(undo() && undo(true), 'held while the hub is at it');
  await release();
  await idle(stage);
  assert.deepEqual(hub.sent, [['PATCH p_1', FLOOR], ['POST floor/undo']], 'once');
  assert.deepEqual(store.project.props.map((p) => p.placement), [null, at(0, 3, 0), FLOOR]);
  assert.deepEqual(viewer.placed, at(0, 0, 0));
  assert.equal(stage.offers(), null);
  assert.equal(undo(), false, 'nothing more to take back');
});

test('the project renamed after the press: Ctrl+Z still takes it back, and not in a new project of the old name', async () => {
  const stage = await open(three(), PLAN);
  choose(await stage.press(), 'Move 2 props');
  await idle(stage);
  const was = hub.data.id;
  const now = `Tavern-${was}`;
  await renameProject(now);
  await settle();
  const [mine, theirs] = [store.project, { ...copy(store.project), id: was, name: was }];
  store.project = theirs;
  assert.equal(undo(), false);
  store.project = mine;
  hub.sent = [];
  assert.ok(undo());
  await idle(stage);
  assert.deepEqual([hub.sent, store.project.id, store.project.props.map((p) => p.placement)],
    [[['POST floor/undo']], now, [null, at(0, 3, 0), FLOOR]]);
});

test('a drag of a prop no longer on screen: the press goes back first, and that prop still can after it', async () => {
  const lamp = at(1, 2, 3);
  const stage = await open([aProp('p_1', 'Lamp', lamp), ...three().slice(1)], PLAN);
  choose(await stage.press(), 'Move 2 props');
  await idle(stage);
  viewer.drag(at(4, 4, 4));
  await placementsSaved();
  stage.select('p_2');
  await until(() => viewer.onPlaced, 'the other model on screen');
  assert.ok(undo());
  await until(() => stage.offers() === null && !stage.go().disabled, 'the end of it');
  assert.deepEqual(store.project.props.map((p) => p.placement), [at(4, 4, 4), at(0, 3, 0), FLOOR]);

  stage.select('p_1');
  await until(() => viewer.onPlaced && viewer.placed.move[0] === 4, 'the lamp on screen');
  assert.ok(undo());
  await placementsSaved();
  await settle();
  assert.deepEqual([store.project.props[0].placement, stage.offers()], [FLOOR, 'Put 1 prop back'], 'its drag');
  assert.ok(undo());
  await until(() => stage.offers() === null && !stage.go().disabled, 'the end of it');
  assert.deepEqual([store.project.props[0].placement, viewer.placed], [lamp, lamp], 'then the press');
  assert.equal(undo(), false, 'nothing more to take back');
});

test('Ctrl+Z while the props are being moved takes back nothing older', async () => {
  const stage = await open(three(), PLAN);
  viewer.drag(at(1, 1, 1));
  await placementsSaved();
  await settle();
  const dlg = await stage.press();
  hub.holding = true;
  choose(dlg, 'Move 2 props');
  await until(() => hub.held.length, 'the move');
  hub.sent = [];
  assert.ok(undo());
  await settle();
  assert.deepEqual(viewer.placed, at(1, 1, 1));
  await release();
  await idle(stage);
  assert.deepEqual([hub.sent, stage.offers()], [[], 'Put 2 props back']);
});

test('a project opened with something to put back offers it; Ctrl+Z is for a press on this page', async () => {
  const stood = { p_1: { before: null, after: FLOOR }, p_2: { before: null, after: FLOOR }, p_3: { before: at(1, 0, 0), after: FLOOR },
    p_9: { before: null, after: FLOOR } };
  let stage = await open(three(), {}, { stood });
  assert.equal(canGoBack(), 1, 'neither those placed since nor one that is deleted');
  assert.equal(stage.offers(), 'Put 1 prop back');
  assert.equal(undo(), false);
  assert.deepEqual(changes(), []);
  delete stood.p_3;
  stage = await open(three(), {}, { stood });
  assert.equal(stage.offers(), null);
});

test('put back in another tab already: that is said, and the page reads the project again', async () => {
  const stage = await open(three(), PLAN);
  choose(await stage.press(), 'Move 2 props');
  await idle(stage);
  hub.refuseUndo = true;
  const { reads } = hub;
  stage.back().click();
  await until(() => stage.offers() === null && !stage.go().disabled, 'the end of it');
  assert.equal(toasts.at(-1), 'There is nothing to put back.');
  assert.ok(hub.reads > reads);
  assert.deepEqual(viewer.placed, at(0, 0, 0), 'the model on screen too');
});

test('the floor button beside the view on a prop that stands there already: it still counts as standing there', async () => {
  const stage = await open(three(), PLAN);
  choose(await stage.press(), 'Move 2 props');
  await idle(stage);
  viewer.drag(at(-1e-9, 0.50000004, 0));      // (what the viewer works out has more digits than the hub keeps)
  await settle();
  assert.equal(stage.offers(), 'Put 2 props back');
  viewer.drag(at(0, 0.5001, 0));
  await settle();
  assert.equal(stage.offers(), 'Put 1 prop back');
});

// ---- while other things happen ------------------------------------------------------------------------------------

test('off without a 3D model, and while the props are being saved', async () => {
  let stage = await open([aProp('p_1', 'Lamp', null, null)]);
  assert.deepEqual([stage.go().disabled, stage.go().title], [true, 'Make some 3D models in the 3D stage first.']);
  let saving = true;
  holdMadeFor(() => saving);
  try {
    stage = await open(three(), PLAN, { stood: { p_3: { before: null, after: FLOOR } } });
    assert.deepEqual([stage.go().disabled, stage.back().disabled], [true, true]);
    assert.match(stage.go().title, /being saved/);
    saving = false;
    PIVOTS.update(view);
    assert.deepEqual([stage.go().disabled, stage.back().disabled], [false, false]);
  } finally {
    holdMadeFor(() => false);
  }
});

test('nothing moves once the props are being saved, however far the press has come', async () => {
  let saving = false;
  holdMadeFor(() => saving);
  try {
    let stage = await open(three(), PLAN);
    hub.holding = true;
    stage.go().click();
    await until(() => hub.held.length, 'the question');
    saving = true;                              // (started on Export while the props are measured)
    await release();
    assert.deepEqual([dialog(), changes()], [null, []]);

    saving = false;
    stage = await open(three(), PLAN);
    const dlg = await stage.press();
    saving = true;
    choose(dlg, 'Move 2 props');
    await until(() => toasts.length, 'the words');
    await settle();
    assert.deepEqual([changes(), toasts], [[], ['The props are being saved. Wait until that is done.']]);
  } finally {
    holdMadeFor(() => false);
  }
});

test('what waits for the placements waits for the move', async () => {
  const stage = await open(three(), PLAN);
  const dlg = await stage.press();
  hub.holding = true;
  choose(dlg, 'Move 2 props');
  await until(() => hub.held.length, 'the move');
  let through = false;
  const saved = placementsSaved().then(() => { through = true; });
  await settle();
  assert.equal(through, false);
  await release();
  await saved;
  assert.ok(hub.data.stood, 'the hub has moved them by then');
  await idle(stage);
});

test('names in a row: five at most, then how many more', () => {
  const names = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'];
  assert.deepEqual([1, 2, 6, 8].map((n) => listed(names.slice(0, n))),
    ['A', 'A and B', 'A, B, C, D, E and F', 'A, B, C, D, E and 3 more']);
});
