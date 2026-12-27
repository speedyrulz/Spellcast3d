// Naming the open project (actions.js renameProject, renames.js) renames its folder, so its id changes: nothing the page
// holds under the old id may be lost. What was changed a moment ago is saved first, or nothing is renamed; what changes
// while the hub renames goes to the new name; Ctrl+Z still brings a deleted prop back; and another project that gets the
// old name later has none of it. (The Omni-Texture mask: omnitexture.test.mjs; the models on screen: viewer3d.test.mjs;
// the Smart Mask: images.test.mjs.) A stand-in page and hub.
//   node --test code/tests/web/rename.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

// ---- a page, as far as the props list uses one ----

class FakeNode {}
class FakeEl extends FakeNode {
  constructor(tag) {
    super();
    Object.assign(this, { tagName: tag.toUpperCase(), children: [], attrs: {}, className: '', dataset: {}, listeners: {}, hidden: false, disabled: false, parentNode: null });
    this.style = { setProperty() {} };
  }

  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  removeEventListener() {}
  fire(type, event = {}) { for (const fn of this.listeners[type] || []) fn({ preventDefault() {}, stopPropagation() {}, target: this, ...event }); }
  click() { if (!this.disabled) this.fire('click'); }
  remove() {
    if (this.all((e) => e === document.activeElement).length) document.activeElement = null;    // as in a browser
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
    for (const old of this.children) if (old instanceof FakeEl) old.parentNode = null;    // or its late remove() takes a newer one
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

  select() {}
  get firstElementChild() { return this.children.find((c) => c instanceof FakeEl) ?? null; }
  get nextElementSibling() { return null; }
  get isConnected() { return true; }
  contains(node) { return node === this || this.children.some((c) => c instanceof FakeEl && c.contains(node)); }
  get textContent() { return this.children.map((c) => (typeof c === 'string' ? c : c.textContent)).join(''); }
  set textContent(v) { this.replaceChildren(String(v)); }
  get classList() {
    const list = () => this.className.split(/\s+/).filter(Boolean);
    const set = (names) => { this.className = [...new Set(names)].join(' '); };
    return {
      contains: (c) => list().includes(c),
      add: (c) => set([...list(), c]),
      remove: (c) => set(list().filter((x) => x !== c)),
      toggle: (c, on = !list().includes(c)) => set(on ? [...list(), c] : list().filter((x) => x !== c)),
    };
  }

  animate() { return { finished: Promise.resolve(), playState: 'finished', cancel() {}, finish() {} }; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; }
  focus() { document.activeElement = this; }
  matches() { return false; }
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
const pageKeys = [];
globalThis.addEventListener = (type, fn) => { if (type === 'keydown') pageKeys.push(fn); };
globalThis.innerWidth = 1280;
globalThis.innerHeight = 800;
globalThis.document = {
  addEventListener() {}, removeEventListener() {}, hidden: false, activeElement: null, documentElement: { dataset: {} },
  body: new FakeEl('body'),
  querySelector: () => null,
  getElementById: (id) => (id === 'toasts' ? toasts : null),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (ns, tag) => new FakeEl(tag),
};

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { getProp, store } = await load('store.js');
const {
  addPropWith, flushSettings, hasUnsaved, openProject, pollJobs, reloadProject, savePlacement, queueSettings, renameProject, setEngine, updateUi,
} = await load('actions.js');
const { api } = await load('api.js');
const { pending } = await load('pending.js');
const { createSaver, paintingNow } = await load('stages/paintbar.js');
const { createShapeSaver } = await load('stages/sculptbar.js');
const { createPropList } = await load('shell/proplist.js');

// ---- the hub: its projects by name, each with its props; it knows no project by a name it has no more ----

const CRATE = 'p_000001';
const LAMP = 'p_000002';
const RENAME = 'POST /api/projects/Demo/rename';
const propOf = (id, name) => ({ id, name, images: { settings: {} }, mesh: { settings: {} }, placement: null, height_m: null });
let hub;          // project id -> {id, name, props, export}
let asked;        // what the page changed: "METHOD path", in the order it came
let lost;         // of these, the ones for a project the hub does not have
let hold;         // the rename under way waits for this
let offline;      // paths (a pattern) the hub does not answer
let deaf;         // the hub renames, but its answer gets lost
let jobs;         // the hub's jobs, each of a project; they follow it to its new name (jobs.py renamed)
let late;         // path -> a promise the hub's answer waits for, which it has read before
globalThis.fetch = async (path, init = {}) => {
  const what = `${init.method} ${path.split('?')[0]}`;
  const body = typeof init.body === 'string' ? JSON.parse(init.body) : null;
  if (offline?.test(what)) throw new TypeError('no answer');
  const reply = (status, data) => ({ status, text: async () => JSON.stringify(data) });
  if (path.startsWith('/api/jobs')) {
    polls.push(new URL(path, 'http://hub').searchParams.get('project'));
    return reply(200, jobs.filter((job) => job.project === polls.at(-1)));
  }
  if (path === '/api/projects') return reply(200, Object.values(hub).map(({ id, name, untitled, created }) => ({ id, name, untitled, created })));
  if (init.method !== 'GET') asked.push(what);
  const [, , , id, , propId] = path.split('?')[0].split('/').map(decodeURIComponent);
  if (what === RENAME) await hold;
  if (what.endsWith('/game-folder')) await until(() => !hub[id]);     // (the artist picks once it is renamed)
  const project = hub[id];
  if (!project) {
    lost.push(what);
    return reply(404, { detail: `There is no project “${id}”.` });
  }
  if (path.endsWith('/rename')) {
    if (refused) return reply(409, { detail: refused });
    delete hub[id];
    hub[body.name] = Object.assign(project, { id: body.name, name: body.name, untitled: false });
    for (const job of jobs) if (job.project === id) job.project = body.name;
    if (deaf) {
      throw new TypeError('no answer');
    }
    return reply(200, structuredClone(project));
  }
  if (path.includes('/deleted/')) return reply(200, propOf(CRATE, 'Crate'));
  const prop = project.props.find((p) => p.id === propId);
  if (prop && init.method === 'DELETE') {
    project.props = project.props.filter((p) => p !== prop);
    return reply(200, { deleted: `${propId}_20260101-000000` });
  }
  if (prop && init.method === 'PATCH') {
    for (const [stage, change] of Object.entries(body)) {
      if (change?.settings) Object.assign(prop[stage].settings, change.settings);
      else prop[stage] = change;
    }
  } else if (init.method === 'PATCH' && body.export) Object.assign(project.export, body.export);
  const answer = structuredClone(prop || project);
  if (init.method === 'GET') await late?.[path];
  return reply(200, answer);
};
/** Uploads: `uploads` has each one's path, and what the hub does with it once told to. */
const uploads = [];
globalThis.XMLHttpRequest = class {
  upload = {};
  open(method, path) { this.path = path; }
  send() {
    const [, , , id, , propId] = this.path.split('/').map(decodeURIComponent);
    uploads.push({ path: this.path, take: () => {
      const prop = hub[id]?.props.find((p) => p.id === propId);
      this.status = prop ? 200 : 404;
      this.responseText = JSON.stringify(prop || { detail: `There is no project “${id}”.` });
      this.onload();
    } });
  }
};
let refused;      // the hub does not rename: why
let polls;        // the projects whose jobs the page asked for

// The waits before something is saved, a hundred times shorter; the next poll and a toast's end never come.
const realSet = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms = 0, ...rest) => (ms >= 5000 ? 0 : realSet(fn, ms / 100, ...rest));
const wait = (ms) => new Promise((resolve) => realSet(resolve, ms));
const until = async (seen) => {
  for (let i = 0; i < 400 && !seen(); i++) await wait(5);
  assert.ok(seen(), String(seen));
};
/** The hub's rename held up -> what lets it go on. */
function held() {
  let go;
  hold = new Promise((resolve) => { go = resolve; });
  return go;
}
const renameAsked = () => until(() => asked.includes(RENAME));
const patches = (project, propId) => asked.filter((what) => what === `PATCH /api/projects/${project}/props/${propId}`).length;

/** A model with one stroke of paint not saved yet; `saved`: the projects its saves went to. */
function painted(project = 'Demo') {
  let left = [{}];
  const saved = [];
  const saver = createSaver({
    project, propId: CRATE, glb: 'a.glb',
    session: { unsaved: () => left, readAll: async () => ({ map: 'basecolor' }), savedAs: () => { left = []; }, hold: () => () => {} },
    save: async (binding) => { saved.push(binding.project); asked.push('the painting'); },
  });
  return { saved, stroke() { left = [{}]; saver.schedule(); } };
}
/** ... and with one of a sculpting brush. */
function sculpted(project = 'Demo') {
  const session = { version: 0, saved: 0, shape: () => ({}) };
  const saved = [];
  const saver = createShapeSaver({
    project, propId: CRATE, glb: 'a.glb', session,
    put: async (binding) => { saved.push(binding.project); asked.push('the shape'); },
  });
  return { saved, stroke() { session.version += 1; saver.schedule(); } };
}

const open = (id) => {
  store.project = { id, name: id, created: hub[id].created, ui: { stage: 'mesh' }, export: {}, props: structuredClone(hub[id].props) };
};

beforeEach(() => {
  [asked, lost, polls] = [[], [], []];
  hold = offline = refused = deaf = late = null;
  jobs = [];
  uploads.length = 0;
  hub = { Demo: { id: 'Demo', name: 'Demo', untitled: true, created: '2026-01-01T10:00:00+01:00', export: {}, props: [propOf(CRATE, 'Crate'), propOf(LAMP, 'Lamp')] } };
  store.jobs = [];
  open('Demo');
  toasts.replaceChildren();
});

test('what was changed a moment ago - settings, a place, a painting, a shape - is with the hub before it renames', async () => {
  const [paint, shape] = [painted(), sculpted()];
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  savePlacement(LAMP, { move: [1, 0, 0], turn: [0, 0, 0, 1] });
  paint.stroke();
  shape.stroke();
  await renameProject('Tavern');
  assert.equal(asked.at(-1), RENAME, asked.join('\n'));
  assert.deepEqual([paint.saved, shape.saved, patches('Demo', CRATE), patches('Demo', LAMP)], [['Demo'], ['Demo'], 1, 1]);
  assert.deepEqual([store.project.id, store.project.name, store.project.untitled], ['Tavern', 'Tavern', false]);
  assert.equal(getProp(CRATE).images.settings.prompt, 'an old crate');
  assert.deepEqual(lost, []);
});

test('something that cannot be saved: nothing is renamed, and the message says so', async () => {
  offline = /PATCH/;
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  await assert.rejects(renameProject('Tavern'), /not saved yet.*Nothing was renamed\.$/);
  offline = null;
  const refusedShape = async () => {};
  pending.add(refusedShape);
  await assert.rejects(renameProject('Tavern'), /painted or sculpted is not saved yet, so nothing was renamed\./);
  pending.delete(refusedShape);
  assert.equal(asked.includes(RENAME), false);
  assert.equal(store.project.id, 'Demo');
  await flushSettings();
  assert.equal(hub.Demo.props[0].images.settings.prompt, 'an old crate', 'still there to be saved');
});

test('painted, sculpted, set and moved while the hub renames: all of it is saved to the new name', async () => {
  const [paint, shape] = [painted(), sculpted()];
  const go = held();
  const done = renameProject('Tavern');
  await renameAsked();
  paint.stroke();
  shape.stroke();
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  savePlacement(LAMP, { move: [1, 0, 0], turn: [0, 0, 0, 1] });
  setEngine('godot');
  updateUi({ stage: 'images' });
  await wait(60);                    // every one of them is due by now
  assert.equal(asked.at(-1), RENAME, 'none is sent to a name that may be gone');
  go();
  await done;
  await flushSettings();
  await until(() => !pending.size && !paintingNow() && patches('Tavern', LAMP) && asked.includes('PATCH /api/projects/Tavern'));
  assert.deepEqual([paint.saved, shape.saved], [['Tavern'], ['Tavern']]);
  assert.equal(hub.Tavern.props[0].images.settings.prompt, 'an old crate');
  assert.deepEqual(hub.Tavern.props[1].placement.move, [1, 0, 0]);
  await until(() => hub.Tavern.export.engine === 'godot');
  assert.equal(getProp(CRATE).images.settings.prompt, 'an old crate', 'the hub\'s answer has none of it: the page keeps its own');
  assert.deepEqual([getProp(LAMP).placement.move, store.project.ui.stage], [[1, 0, 0], 'images']);
  assert.deepEqual([lost, toasts.textContent], [[], '']);
});

test('a painting begun before the rename goes on under the new name, and the jobs are asked for by it', async () => {
  const [paint, shape] = [painted(), sculpted()];
  await renameProject('Tavern');
  await until(() => polls.includes('Tavern'));
  paint.stroke();
  shape.stroke();
  await until(() => paint.saved.length && shape.saved.length);
  assert.deepEqual([paint.saved, shape.saved, lost], [['Tavern'], ['Tavern'], []]);
});

test('the hub refuses the name: what changed meanwhile is saved where it was, and it can be tried again', async () => {
  const paint = painted();
  const go = held();
  refused = 'Something is still being made in this project.';
  const done = renameProject('Tavern');
  await renameAsked();
  paint.stroke();
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  await wait(40);
  go();
  await assert.rejects(done, /still being made/);
  await flushSettings();
  await until(() => paint.saved.length);
  assert.deepEqual([paint.saved, store.project.id, hub.Demo.props[0].images.settings.prompt], [['Demo'], 'Demo', 'an old crate']);
  refused = null;
  await renameProject('Tavern');
  assert.equal(store.project.id, 'Tavern');
  assert.deepEqual(lost, []);
});

test('another project opened while everything is being saved: neither of them is renamed', async () => {
  hub.Other = { id: 'Other', name: 'Other', export: {}, props: [propOf(CRATE, 'Rug')] };
  let go;
  const slow = async () => { await new Promise((resolve) => { go = resolve; }); pending.delete(slow); };
  pending.add(slow);
  const done = renameProject('Tavern');
  await until(() => go);
  open('Other');
  go();
  await assert.rejects(done, /Another project was opened meanwhile, so nothing was renamed\./);
  assert.deepEqual([asked.some((what) => what.endsWith('/rename')), store.project.id, store.project.name], [false, 'Other', 'Other']);
});

test('another project opened while the hub renames: it keeps its own name and props, and the painting left finds its project', async () => {
  hub.Other = { id: 'Other', name: 'Other', export: {}, props: [propOf(CRATE, 'Rug')] };
  const paint = painted();
  const go = held();
  const done = renameProject('Tavern');
  await renameAsked();
  open('Other');
  paint.stroke();
  go();
  await done;
  await until(() => paint.saved.length);
  assert.deepEqual([store.project.id, store.project.name, getProp(CRATE).name], ['Other', 'Other', 'Rug']);
  assert.deepEqual([paint.saved, lost], [['Tavern'], []]);
});

test('a project opened with the old name later is another one: a painting of it is saved to it', async () => {
  const first = painted();
  await renameProject('Tavern');
  hub.Demo = { id: 'Demo', name: 'Demo', export: {}, props: [propOf(CRATE, 'Rug')] };
  await openProject('Demo');
  assert.equal(getProp(CRATE).name, 'Rug');
  const second = painted('Demo');
  first.stroke();
  second.stroke();
  await until(() => first.saved.length && second.saved.length);
  assert.deepEqual([first.saved, second.saved], [['Tavern'], ['Demo']]);
});

test('Ctrl+Z brings a prop deleted before the rename back - in its own project, not in a new one of the old name', async () => {
  const list = createPropList({ select() {} });
  const render = () => list.render({ project: store.project, stageId: 'mesh', boxes: store.project.props, selectedId: null },
    { status: () => ({ state: 'idle' }) });
  const undo = () => { for (const fn of [...pageKeys]) fn({ type: 'keydown', key: 'z', ctrlKey: true, preventDefault() {}, stopImmediatePropagation() {} }); };
  render();
  list.tile(CRATE).all((e) => e.getAttribute('aria-label') === 'Delete')[0].click();
  await until(() => document.body.byClass('btn').some((b) => b.textContent === 'Delete prop'));
  document.body.byClass('btn').find((b) => b.textContent === 'Delete prop').click();
  await until(() => store.project.props.length === 1);
  await wait(5);
  document.body.replaceChildren();
  render();
  await renameProject('Tavern');
  render();

  // a new project under the old name has no deleted prop to bring back
  hub.Demo = { id: 'Demo', name: 'Demo', export: {}, props: [propOf(LAMP, 'Rug')] };
  open('Demo');
  render();
  undo();
  await wait(5);
  assert.equal(asked.some((what) => what.includes('/deleted/')), false);

  open('Tavern');
  render();
  undo();
  await until(() => asked.some((what) => what.includes('/deleted/')));
  assert.equal(asked.find((what) => what.includes('/deleted/')), `POST /api/projects/Tavern/deleted/${CRATE}_20260101-000000/restore`);
  assert.deepEqual(lost, []);
});

// ---- what the hub was at, or answers too late, while it renames ----

const aJob = (id, status, more = {}) => ({ id, stage: 'mesh', tool: 'pixal3d', project: 'Demo', status, prop_ids: [CRATE],
  props: { [CRATE]: { state: status } }, errors: {}, progress: {}, ...more });

test('a job that ends between two polls as the project is renamed is told once, under the new name; a new project of the old name hears nothing', async () => {
  jobs = [aJob('j_1', 'running')];
  await pollJobs();
  jobs = [aJob('j_1', 'error', { props: { [CRATE]: { state: 'failed' } }, errors: { [CRATE]: 'The model broke.' } })];
  await renameProject('Tavern');
  await until(() => toasts.textContent);
  assert.match(toasts.textContent, /Crate: The model broke\./);
  assert.equal(store.jobErrors[`mesh:${CRATE}`], 'The model broke.');
  await pollJobs();
  assert.equal(toasts.textContent.split('The model broke.').length, 2, 'once');
  toasts.replaceChildren();
  hub.Demo = { id: 'Demo', name: 'Demo', export: {}, props: [propOf(CRATE, 'Rug')] };
  await openProject('Demo');
  await pollJobs();
  assert.deepEqual([toasts.textContent, store.jobs, store.jobErrors], ['', [], {}]);
});

test('jobs asked for while the hub has moved them already but has not answered the rename yet are not taken for lost', async () => {
  jobs = [aJob('j_3', 'running')];
  await pollJobs();
  const go = held();
  const renamed = renameProject('Tavern');
  await renameAsked();
  jobs = [aJob('j_3', 'done', { project: 'Tavern' })];
  const polled = pollJobs();
  await wait(20);
  go();
  await Promise.all([renamed, polled]);
  await wait(20);
  assert.doesNotMatch(toasts.textContent, /restarted/);
  assert.equal(store.jobErrors[`mesh:${CRATE}`], undefined);
  assert.equal(store.jobs[0].status, 'done');
});

test('a job the hub lost by a restart just before the rename is told too', async () => {
  jobs = [aJob('j_2', 'running')];
  await pollJobs();
  jobs = [];
  await renameProject('Tavern');
  await until(() => toasts.textContent);
  assert.match(toasts.textContent, /Spellcast3D was restarted, so 1 prop was not finished\./);
});

test('the project read just before the rename: its answer brings neither the old name back nor is it dropped', async () => {
  let go;
  late = { '/api/projects/Demo': new Promise((resolve) => { go = resolve; }) };
  hub.Demo.props[0].mesh.glb = 'mesh/mesh.glb';       // (made by a job)
  const read = reloadProject();
  await wait(5);
  await renameProject('Tavern');
  go();
  await read;
  assert.deepEqual([store.project.id, store.project.name, getProp(CRATE).mesh.glb], ['Tavern', 'Tavern', 'mesh/mesh.glb']);
});

const picture = () => new Blob(['x'], { type: 'image/png' });

test('pictures imported as a new prop while the hub renames arrive: those not sent yet, and those the rename overtook', async () => {
  const asHub = globalThis.fetch;
  globalThis.fetch = async (path, init) => {          // a new prop
    const [, id] = /^\/api\/projects\/([^/]+)\/props$/.exec(path) || [];
    if (!id || !hub[id]) return asHub(path, init);
    hub[id].props.push(propOf(`p_${uploads.length}${hub[id].props.length}`, 'New'));
    const made = JSON.stringify(hub[id].props.at(-1));
    await late?.props;
    return { status: 200, text: async () => made };
  };
  try {
    let made;
    late = { props: new Promise((resolve) => { made = resolve; }) };
    const first = addPropWith('New', [picture()]);
    await until(() => hub.Demo.props.length === 3);
    const go = held();
    const done = renameProject('Tavern');
    await renameAsked();
    made();                                           // (it is a prop, its pictures are next)
    await wait(20);
    assert.deepEqual(uploads, [], 'none to a name that may be gone');
    go();
    await done;
    await until(() => uploads.length);
    uploads[0].take();
    await first;

    const second = addPropWith('New', [picture()]);
    await until(() => uploads.length === 2);          // (on its way: the hub is still reading it)
    await renameProject('Inn');
    uploads[1].take();
    await until(() => uploads.length === 3);
    uploads[2].take();
    await second;
    const sentTo = uploads.map(({ path }) => path.split('/')[3]);
    assert.deepEqual([sentTo, hub.Inn.props.length, asked.some((what) => what.endsWith('/discard'))], [['Tavern', 'Tavern', 'Inn'], 4, false]);
  } finally {
    globalThis.fetch = asHub;
  }
});

test('two names typed one after the other: the second rename waits for the first', async () => {
  const go = held();
  const done = [renameProject('Tavern'), renameProject('Inn')];
  await renameAsked();
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  await wait(20);
  assert.equal(asked.at(-1), RENAME);
  go();
  await Promise.all(done);
  assert.deepEqual(asked.filter((what) => what.endsWith('/rename')), [RENAME, 'POST /api/projects/Tavern/rename']);
  await flushSettings();
  assert.deepEqual([store.project.id, hub.Inn.props[0].images.settings.prompt, lost], ['Inn', 'an old crate', []]);
});

// ---- the hub renamed, and the page never heard of it ----

test('the answer to the rename is lost: the message says so, and the page takes no other project for it', async () => {
  // (a copy of the project looks just like it: same props, made at the same time)
  hub['Tavern copy'] = structuredClone({ ...hub.Demo, id: 'Tavern copy', name: 'Tavern copy' });
  deaf = true;
  await assert.rejects(renameProject('Tavern'), /not known whether the project was renamed\. .*reload this page/);
  assert.equal(store.project.id, 'Demo');
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  await flushSettings();
  assert.equal(hub['Tavern copy'].props[0].images.settings.prompt, undefined);
  assert.equal(hasUnsaved(), false, 'the page is not stuck: another project can be opened');
  await openProject('Tavern');
  assert.equal(store.project.id, 'Tavern');
});

test('a window the hub opens is not opened a second time because the project was renamed meanwhile', async () => {
  const chosen = api('POST', '/api/projects/Demo/game-folder');
  await assert.rejects(renameProject('Tavern').then(() => chosen), { status: 404 });
  assert.equal(asked.filter((what) => what.includes('game-folder')).length, 1);
});
