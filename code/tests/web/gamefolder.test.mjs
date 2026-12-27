// The "Game folder" of the Export page (stages/gamefolder.js, stages/export.js) on a fake page: what its line says, that
// the page never sends a path, whose folder is shown when the project changes meanwhile, what "Export all" tells of the
// files put there, and that "Replace them…" asks first and names exactly the files that were left.
//   node --test code/tests/web/gamefolder.test.mjs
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

const load = (path) => import(new URL(`../../spellcast/static/js/${path}`, import.meta.url));
// viewer3d.js is the stand-in viewer here.
const VIEWER = new URL('./standin_viewer3d.mjs', import.meta.url).href;
registerHooks({
  resolve: (specifier, context, next) => {
    const found = next(specifier, context);
    return found.url.endsWith('/static/js/viewer3d.js') ? { url: VIEWER, shortCircuit: true } : found;
  },
});
await import(VIEWER);      // (read here, so that no test waits for its file)
const { on, store } = await load('store.js');
const { renameProject } = await load('actions.js');
const { gameLine, gameNotes, gameOf } = await load('stages/gamefolder.js');
const { default: EXPORT } = await load('stages/export.js');

// ---- the hub -------------------------------------------------------------------------------------------------------

const PROPS = 'D:\\Games\\Tavern\\Assets\\Props';
const NONE = { local: true, folder: null, problem: null };
const PICKED = { local: true, folder: PROPS, problem: null };
// state: {project: its answer about the game folder}; asked: every request about it; saves: the body of every save;
// games: what the answers of the coming saves say of it, prop by prop; window: what the folder window gives (a function,
// awaited), which opens for POST; holding: the answers of saves wait for release().
let hub;
const reply = (body, status = 200) => ({ ok: status < 300, status, text: async () => JSON.stringify(body) });
const aProp = (id) => ({
  id, name: id, images: { chosen: null, candidates: [], views: [] }, mesh: { glb: 'mesh/mesh.glb', settings: {} },
  omnitexture: { settings: {} }, retopo: { variants: [], settings: {} }, projection: { settings: {}, maps: [], lods: [] },
});
const project = (id) => ({ id, name: id, props: ['p_1', 'p_2', 'p_3'].map(aProp), ui: {}, export: { engine: hub.engine, collision: false } });
globalThis.fetch = async (path, init = {}) => {
  const method = init.method || 'GET';
  const [, of] = /^\/api\/projects\/([^/]+)/.exec(path) || [];
  if (path.endsWith('/game-folder')) {
    hub.asked.push(`${method} ${of}${init.body == null ? '' : ` ${init.body}`}`);
    if (method === 'GET' && hub.slow) await hub.slow;
    if (method === 'POST') {
      const picked = await hub.window();
      if (picked?.detail) return reply(picked, 409);
      if (picked) hub.state[of] = { local: true, folder: picked, problem: null };
    }
    if (method === 'DELETE') hub.state[of] = NONE;
    return reply(hub.state[of] ?? null);
  }
  if (path.endsWith('/rename')) {
    const { name } = JSON.parse(init.body);
    hub.state[name] = hub.state[of];                  // (its folder follows it: gamefolder.py renamed)
    delete hub.state[of];
    return reply({ ...project(name), ...hub.renamed });
  }
  if (path.endsWith('/export-all')) {
    const body = JSON.parse(init.body);
    hub.saves.push(body);
    if (hub.holding) await new Promise((resolve) => hub.held.push(resolve));
    const [id] = body.props;
    const game = hub.games.shift();
    return reply({ folder: `exports\\${of}`, files: [`${id}\\H_${id}.glb`], warnings: [], ...(game ? { game } : {}) });
  }
  if (path === `/api/projects/${of}`) return reply(project(of));
  return reply(path.startsWith('/api/jobs') ? [] : null);
};
// Few of the rounds wait for a timer: on Windows each of those takes 16 ms.
const settle = async () => { for (let i = 0; i < 25; i++) await new Promise((resolve) => (i % 8 ? setImmediate(resolve) : realTimeout(resolve, 0))); };
const later = () => {
  let done;
  const promise = new Promise((resolve) => { done = resolve; });
  return { promise, done };
};

// ---- the Export page on screen --------------------------------------------------------------------------------------

let view = null;
on('export', () => view && EXPORT.update(view));
let opened = 0;
const shown = (e) => { for (let at = e; at; at = at.parentNode) if (at.hidden) return false; return true; };
const openProject = (id) => {
  Object.assign(store, { openStamp: ++opened, project: project(id) });
  if (view) EXPORT.update(Object.assign(view, { project: store.project }));
};
/** The Export page on a project of its own (it knows no saving of it yet), about which the hub says `state`. */
async function open(state, { engine = 'unreal' } = {}) {
  EXPORT.unmount();
  view = null;
  const id = `Tavern${opened}`;
  hub = { engine, state: { [id]: state }, asked: [], saves: [], games: [], held: [], holding: false, window: async () => null, slow: null };
  toasts.length = 0;
  document.body.replaceChildren();
  Object.assign(store, { connected: true, jobs: [], jobErrors: {}, completed: {}, bust: {}, status: { tools: {}, install: { running: false, components: {} } } });
  openProject(id);
  const host = new FakeEl('div');
  const ctx = { selectedId: 'p_1', stageId: 'export', project: store.project, select() {}, goto() {}, moving: false };
  EXPORT.mount(host, ctx);
  view = ctx;
  await settle();
  const button = (words) => host.all((e) => e.tagName === 'BUTTON' && e.textContent === words && shown(e))[0];
  return {
    id,
    host,
    button,
    row: () => host.byClass('gf-buttons')[0].parentNode.parentNode,
    words: () => host.byClass('gf-buttons')[0].parentNode.parentNode.all((e) => e.classList.contains('hint') && shown(e)).map((e) => e.textContent).join(' '),
    path: () => host.byClass('gf-path').filter(shown).map((e) => e.textContent).join(''),
    line: () => host.byClass('gf-line').filter(shown).map((e) => e.textContent).join(''),
    notes: () => host.byClass('ex-problems').filter(shown).flatMap((e) => e.children.map((li) => li.textContent)),
    warned: () => host.byClass('sv-warning').filter(shown).map((e) => e.textContent),
    save: async () => { (button('Export all') || button('Export all again')).click(); await settle(); },
  };
}
const release = async () => { hub.holding = false; for (const go of hub.held.splice(0)) go(); await settle(); };
const game = (over = {}) => ({ folder: PROPS, pick: 'a1', copied: 0, same: 0, kept: [], problems: [], ...over });
const dialog = () => document.body.all((e) => e.tagName === 'DIALOG' && e.open)[0];
const answer = async (words) => {
  dialog().all((e) => e.tagName === 'BUTTON' && e.textContent === words)[0].click();
  await settle();
};

// ---- the line -------------------------------------------------------------------------------------------------------

test('the line is hidden until the hub has said something of it', async () => {
  for (const nothing of [null, {}]) {
    const page = await open(nothing);
    assert.equal(page.row().hidden, true);
    assert.equal(page.button('Choose folder…'), undefined);
  }
  const page = await open(NONE);
  assert.equal(page.row().hidden, false);
  assert.match(page.words(), /^Pick a folder in your game project, and Export all puts the files there too\.$/);
  assert.ok(page.button('Choose folder…'));
  assert.deepEqual([page.button('Stop using it'), page.path(), page.warned()], [undefined, '', []]);
});

test('a chosen folder shows its path as the hub gives it, with what happens there', async () => {
  const page = await open(PICKED);
  assert.equal(page.path(), PROPS);
  assert.ok(page.button('Change…') && page.button('Stop using it'));
  assert.match(page.words(), /a folder of its own there\. Nothing in it is ever deleted/);
  assert.doesNotMatch(page.words(), /Made for/);
  const formats = await open(PICKED, { engine: null });
  assert.match(formats.words(), /Pick your engine under “Made for”/);
  const gone = await open({ ...PICKED, problem: 'The game folder is not there now.' });
  assert.deepEqual([gone.warned(), gone.path()], [['The game folder is not there now.'], PROPS]);
});

test('a page on another computer has no buttons for it and says why', async () => {
  const page = await open({ local: false, folder: null, problem: null });
  assert.equal(page.row().hidden, false);
  assert.match(page.words(), /only be chosen on the computer Spellcast3D runs on/);
  for (const words of ['Choose folder…', 'Change…', 'Stop using it']) assert.equal(page.button(words), undefined);
});

test('the hub is asked once for each project and each visit, not at every redraw', async () => {
  const page = await open(NONE);
  for (let i = 0; i < 5; i++) EXPORT.update(view);
  await settle();
  assert.deepEqual(hub.asked, [`GET ${page.id}`]);
  hub.state.Barn = PICKED;
  openProject('Barn');
  EXPORT.update(view);
  await settle();
  assert.deepEqual([hub.asked, page.path()], [[`GET ${page.id}`, 'GET Barn'], PROPS]);
});

// ---- choosing -------------------------------------------------------------------------------------------------------

test('choosing sends no path, and the buttons wait while the window is open', async () => {
  const page = await open(NONE);
  const picked = later();
  hub.window = () => picked.promise;
  const button = page.button('Choose folder…');
  button.click();
  button.click();                  // (a second press does nothing)
  await settle();
  assert.deepEqual([hub.asked, button.disabled], [[`GET ${page.id}`, `POST ${page.id}`], true]);
  picked.done(PROPS);
  await settle();
  assert.deepEqual([page.path(), page.button('Change…').disabled], [PROPS, false]);
  assert.deepEqual(toasts, [`Export all now puts the files into ${PROPS} too.`]);
});

test('Cancel changes nothing, and a refusal says why and changes nothing', async () => {
  const page = await open(PICKED);
  page.button('Change…').click();
  await settle();
  assert.deepEqual([page.path(), toasts], [PROPS, []]);
  hub.window = async () => ({ detail: 'That is a whole drive.' });
  page.button('Change…').click();
  await settle();
  assert.deepEqual([page.path(), toasts, page.button('Change…').disabled], [PROPS, ['That is a whole drive.'], false]);
});

test('"Stop using it" forgets the folder without a question', async () => {
  const page = await open(PICKED);
  page.button('Stop using it').click();
  await settle();
  assert.deepEqual([hub.asked.at(-1), page.path()], [`DELETE ${page.id}`, '']);
  assert.ok(page.button('Choose folder…') && !dialog());
});

test('another project opened while the window is open never shows the first one\'s folder', async () => {
  const page = await open(NONE);
  const picked = later();
  hub.window = () => picked.promise;
  page.button('Choose folder…').click();
  await settle();
  hub.state.Barn = NONE;
  openProject('Barn');
  await settle();
  assert.equal(page.row().hidden, true, 'hidden while the window is open');
  picked.done(PROPS);
  await settle();
  assert.deepEqual([page.row().hidden, page.path(), toasts], [false, '', []]);
  assert.ok(page.button('Choose folder…'));
});

test('an answer that comes after a later question counts no more', async () => {
  const page = await open(PICKED);
  const slow = later();
  hub.slow = slow.promise;
  EXPORT.unmount();
  const host = new FakeEl('div');
  EXPORT.mount(host, view);           // asks again ...
  await settle();
  host.all((e) => e.tagName === 'BUTTON' && e.textContent === 'Stop using it')[0].click();
  await settle();
  hub.state[page.id] = PICKED;         // ... and hears late what was so before
  slow.done();
  await settle();
  assert.equal(host.byClass('gf-path')[0].hidden, true);
});

// ---- saving ---------------------------------------------------------------------------------------------------------

test('"Export all" tells what was put there; it asks for no replacing by itself', async () => {
  const page = await open(PICKED);
  hub.games = [game({ copied: 5, same: 20 }), game({ copied: 7, same: 10 }), undefined];
  hub.holding = true;
  page.button('Export all').click();
  await settle();
  assert.deepEqual([page.button('Change…').disabled, page.button('Stop using it').disabled, page.line()], [true, true, '']);
  await release();
  assert.equal(page.button('Change…').disabled, false);
  assert.equal(page.line(), `Put 12 files into ${PROPS}. 30 were there already, unchanged.`);
  assert.deepEqual([page.notes(), page.button('Replace them…')], [[], undefined]);
  assert.equal(hub.saves.length, 3);
  for (const body of hub.saves) assert.deepEqual(Object.keys(body).sort(), ['export', 'props']);
  assert.equal(hub.asked.filter((a) => a.startsWith('GET')).length, 2, 'asked again once it is through');
});

test('without a game folder nothing is said of one', async () => {
  const page = await open(NONE);
  await page.save();
  assert.deepEqual([page.line(), page.notes(), toasts.length], ['', [], 1]);
});

const GONE = 'The game folder is not there now, so nothing was put into it.';
test('a folder that is gone is said once, on the page and in the message', async () => {
  const page = await open(PICKED);
  hub.games = [1, 2, 3].map(() => game({ problems: [GONE] }));
  hub.state[page.id] = { ...PICKED, problem: GONE };
  await page.save();
  assert.deepEqual([page.line(), page.notes(), page.warned()], ['', [GONE], [GONE]]);
  assert.equal(toasts.length, 1);
  assert.equal(toasts[0].split(GONE).length, 2);
});

test('"Replace them…" asks, and a yes sends the files that were left and the pick with every prop', async () => {
  const page = await open(PICKED);
  const kept = ['p_1/H_p_1.glb', 'p_1/L_p_1.glb', 'p_2/H_p_2.glb', 'p_2/L_p_2.glb', 'p_3/H_p_3.glb'];
  hub.games = [game({ kept: kept.slice(0, 2) }), game({ kept: kept.slice(2, 4), copied: 1 }), game({ kept: kept.slice(4) })];
  await page.save();
  assert.equal(page.notes().length, 1);
  assert.match(page.notes()[0], /^5 files in the game folder .* p_1\/H_p_1\.glb, p_1\/L_p_1\.glb, p_2\/H_p_2\.glb and 2 more\.$/);
  hub.saves = [];
  page.button('Replace them…').click();
  await settle();
  const asked = dialog().textContent;
  assert.match(asked, /Replace 5 files in the game folder\?/);
  assert.ok(asked.includes(`They are in ${PROPS}.`) && asked.includes('What is in them now cannot be brought back.'));
  for (const name of kept) assert.ok(asked.includes(name), `${name}: a yes would replace it unseen`);
  await answer('Cancel');
  assert.deepEqual([hub.saves, !!page.button('Replace them…')], [[], true]);

  hub.games = [game({ copied: 2 }), game({ copied: 2 }), game({ copied: 1 })];
  page.button('Replace them…').click();
  await settle();
  await answer('Replace');
  assert.deepEqual(hub.saves.map((s) => [s.props, s.replace]), ['p_1', 'p_2', 'p_3'].map((id) => [[id], { pick: 'a1', files: kept }]));
  assert.deepEqual([page.notes(), page.button('Replace them…'), page.line()], [[], undefined, `Put 5 files into ${PROPS}.`]);
  hub.saves = [];
  await page.save();
  assert.ok(hub.saves.length === 3 && hub.saves.every((s) => !('replace' in s)), 'the yes counts once');
});

test('the project renamed: what was saved is still told, with the name the files are under now, and "Replace it…" is still there', async () => {
  for (const [renamed, folder] of [[{ exports_followed: true }, (name) => `exports\\${name}`], [{ exports_followed: false }, (_name, was) => `exports\\${was}`],
    [{}, () => 'the exports folder']]) {
    const page = await open(PICKED);
    hub.games = [game({ kept: ['p_1/H_p_1.glb'] }), game({ copied: 2 }), game({ copied: 2 })];
    await page.save();
    const title = () => page.host.byClass('ex-title')[0].textContent;
    assert.equal(title(), `Saved 3 props (high poly) into exports\\${page.id}`);
    hub.renamed = renamed;                            // (another program may hold the old folder of saved files)
    const off = on('project', () => EXPORT.update(view));
    await renameProject(`Inn-${page.id}`);
    off();
    await settle();
    assert.equal(title(), `Saved 3 props (high poly) into ${folder(`Inn-${page.id}`, page.id)}`);
    assert.equal(EXPORT.status(store.project.props[0]).state, 'done');
    assert.ok(page.button('Replace it…'));
    assert.equal(page.line(), `Put 4 files into ${PROPS}.`);
    openProject(page.id);                             // a new one of the old name
    await settle();
    assert.equal(title(), 'Not saved yet');
  }
});

test('the project renamed between two props of a saving: the others are saved too, under the new name', async () => {
  const page = await open(NONE);
  hub.holding = true;
  page.button('Export all').click();
  await settle();
  const renamed = renameProject(`Inn-${page.id}`);    // (the hub takes it once the first prop is through)
  await settle();
  await release();
  await renamed;
  await settle();
  assert.deepEqual([hub.saves.map((s) => s.props[0]), store.project.id], [['p_1', 'p_2', 'p_3'], `Inn-${page.id}`]);
  assert.equal(page.host.byClass('ex-title')[0].textContent, `Saved 3 props (high poly) into exports\\Inn-${page.id}`);
});

test('one file left has its own words', async () => {
  const page = await open(PICKED);
  hub.games = [game({ kept: ['p_1/L_p_1.glb'] })];
  await page.save();
  page.button('Replace it…').click();
  await settle();
  assert.match(dialog().textContent, /Replace 1 file in the game folder\?.*It is in .*What is in it now cannot.*p_1\/L_p_1\.glb/);
  await answer('Cancel');
});

test('"Replace them…" is gone once another folder is chosen, or none', async () => {
  for (const change of ['Change…', 'Stop using it']) {
    const page = await open(PICKED);
    hub.games = [game({ kept: ['p_1/L_p_1.glb', 'p_1/H_p_1.glb'] })];
    await page.save();
    assert.ok(page.button('Replace them…'));
    hub.window = async () => 'E:\\Other';
    page.button(change).click();
    await settle();
    assert.equal(page.button('Replace them…'), undefined);
  }
});

test('a yes given after another project was opened saves nothing', async () => {
  const page = await open(PICKED);
  hub.games = [game({ kept: ['p_1/L_p_1.glb', 'p_1/H_p_1.glb'] })];
  await page.save();
  hub.saves = [];
  page.button('Replace them…').click();
  await settle();
  openProject('Barn');
  await answer('Replace');
  assert.deepEqual(hub.saves, []);
});

// ---- the words ------------------------------------------------------------------------------------------------------

test('the answers of one saving are told as one', () => {
  assert.equal(gameOf([]), null);
  assert.deepEqual(gameOf([game({ copied: 1, same: 2, kept: ['a/L_a.glb'], problems: [GONE] }), game({ copied: 3, problems: [GONE, 'x'] })]),
    { folder: PROPS, pick: 'a1', copied: 4, same: 2, kept: ['a/L_a.glb'], problems: [GONE, 'x'] });
  // Chosen again meanwhile: a yes must not reach the new folder with files that were left in the one before.
  assert.deepEqual(gameOf([game({ copied: 1, kept: ['a/L_a.glb'], problems: ['x'] }), game({ folder: 'E:\\Other', pick: 'b2', copied: 3, kept: ['b/L_b.glb'] })]),
    { folder: 'E:\\Other', pick: 'b2', copied: 3, same: 0, kept: ['b/L_b.glb'], problems: ['x'] });
  // An answer that knows of no folder (its list could not be read) hides nothing of the others.
  assert.deepEqual(gameOf([game({ copied: 1 }), game({ folder: null, pick: null, problems: ['x'] })]), game({ copied: 1, problems: ['x'] }));
});

test('the line counts files in plain words', () => {
  const line = (over) => gameLine(game(over));
  assert.equal(gameLine(null), '');
  assert.equal(line({}), '');
  assert.equal(line({ copied: 1 }), `Put 1 file into ${PROPS}.`);
  assert.equal(line({ copied: 12, same: 1 }), `Put 12 files into ${PROPS}. 1 was there already, unchanged.`);
  assert.equal(line({ same: 42 }), `All 42 files are in ${PROPS} already, unchanged.`);
  assert.equal(line({ same: 1 }), `1 file is in ${PROPS} already, unchanged.`);
  assert.equal(line({ same: 41, kept: ['a/L_a.glb'] }), `41 files are in ${PROPS} already, unchanged.`);
  assert.equal(line({ kept: ['a/L_a.glb'] }), '');
});

test('the note names three of the files that were left', () => {
  const names = ['a/1', 'a/2', 'a/3', 'a/4', 'a/5'];
  const note = (n) => gameNotes(game({ kept: names.slice(0, n) }));
  assert.deepEqual([gameNotes(null), note(0)], [[], []]);
  assert.match(note(1)[0], /^1 file .*has this name but is not what .* for this prop, so it was left as it is: a\/1\.$/);
  assert.match(note(3)[0], /^3 files .*have these names but are not what .* for these props, so they were left as they are: a\/1, a\/2, a\/3\.$/);
  assert.match(note(5)[0], /: a\/1, a\/2, a\/3 and 2 more\.$/);
  assert.deepEqual(gameNotes(game({ problems: ['x'], kept: ['a/1'] }))[0], 'x');
});
