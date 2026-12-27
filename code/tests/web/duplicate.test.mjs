// Duplicating a prop (actions.js duplicateProp, the copy button of static/js/shell/proplist.js): what was changed a
// moment ago is with the hub before it copies, a second click makes no second copy, the copy is selected, and a refusal
// is said in the hub's own words. And renaming one on its tile: a name the hub gave a number is shown, and said. A
// stand-in page and hub.
//   node --test code/tests/web/duplicate.test.mjs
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
globalThis.addEventListener = () => {};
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
const { store } = await load('store.js');
const { duplicateProp, isDuplicating, queueSettings } = await load('actions.js');
const { pending } = await load('pending.js');
const { createSaver } = await load('stages/paintbar.js');
const { createPropList } = await load('shell/proplist.js');

// ---- the hub ----

const CRATE = 'p_000001';
const LAMP = 'p_000002';
const TWIN = 'p_00000a';
const DUPLICATE = `POST /api/projects/Demo/props/${CRATE}/duplicate`;
const propOf = (id, name) => ({ id, name, images: { settings: {} }, mesh: { settings: {} } });
let asked;        // the requests: "METHOD path", in the order they came
let copied;       // resolves the duplicate under way: (status, body)
let offline;      // the hub does not answer
globalThis.fetch = (path, init = {}) => {
  const what = `${init.method} ${path.split('?')[0]}`;
  asked.push(what);
  if (offline) return Promise.reject(new TypeError('no answer'));
  const reply = (status, body) => ({ status, text: async () => JSON.stringify(body) });
  if (what === DUPLICATE) {
    return new Promise((resolve) => {
      copied = (status = 200, body = propOf(TWIN, 'Crate 2')) => {
        if (status === 200) hub.splice(1, 0, body);
        resolve(reply(status, body));
      };
    });
  }
  if (what === 'GET /api/projects/Demo') return Promise.resolve(reply(200, { id: 'Demo', props: structuredClone(hub) }));
  const prop = hub.find((p) => path.includes(p.id));
  if (prop && init.method === 'PATCH' && 'name' in JSON.parse(init.body)) prop.name = named(JSON.parse(init.body).name);
  return Promise.resolve(reply(200, structuredClone(prop || {})));
};
let hub;          // the props it has
let named;        // the name it gives a prop that is to be called so
// The waits before something is saved, a hundred times shorter.
const realSet = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms = 0, ...rest) => realSet(fn, ms / 100, ...rest);
const wait = (ms) => new Promise((resolve) => realSet(resolve, ms));
const until = async (seen) => {
  for (let i = 0; i < 400 && !seen(); i++) await wait(5);
  assert.ok(seen(), String(seen));
};
const flush = () => wait(10);

let list;
let selected;
const button = (id) => list.tile(id).byClass('tile-copy')[0];
const render = () => list.render({ project: store.project, stageId: 'mesh', boxes: store.project.props, selectedId: null },
  { status: () => ({ state: 'idle' }) });

beforeEach(() => {
  asked = [];
  selected = [];
  copied = null;
  offline = false;
  named = (name) => name;
  hub = [propOf(CRATE, 'Crate'), propOf(LAMP, 'Lamp')];
  store.jobs = [];
  store.project = { id: 'Demo', name: 'Demo', ui: { stage: 'mesh' }, props: structuredClone(hub) };
  toasts.replaceChildren();
  list = createPropList({ select: (id) => selected.push(id) });
  render();
});

test('the copy comes right after its original, selected, and a second click makes no second one', async () => {
  const twin = button(CRATE);
  assert.match(twin.title, /^Duplicate this prop/);
  assert.equal(twin.getAttribute('aria-label'), 'Duplicate');
  twin.click();
  assert.equal(twin.disabled, true);
  assert.equal(twin.byClass('spinner').length, 1, 'a spinner while it copies');
  assert.match(twin.title, /^Duplicating/);
  twin.click();
  twin.fire('click');               // (as a click the browser had already on its way)
  await until(() => copied);
  render();                         // the page is drawn again meanwhile: a job, the status
  assert.equal(button(CRATE).disabled, true);
  assert.equal(button(LAMP).disabled, false, 'the other props are not held up');
  assert.deepEqual(selected, []);
  copied();
  await until(() => selected.length);
  assert.deepEqual(selected, [TWIN]);
  assert.deepEqual(store.project.props.map((p) => p.id), [CRATE, TWIN, LAMP]);
  assert.equal(asked.filter((what) => what === DUPLICATE).length, 1);
  assert.equal(twin.disabled, false);
  assert.equal(twin.byClass('spinner').length, 0);
  assert.equal(isDuplicating(CRATE), false);
});

test('the settings, a shape and a painting of a moment ago are with the hub before it copies', async () => {
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  const shape = async () => { await flush(); pending.delete(shape); asked.push('the shape'); };
  pending.add(shape);
  let left = [{}];
  const saver = createSaver({
    project: 'Demo', propId: CRATE, glb: 'a.glb',
    session: { unsaved: () => left, readAll: async () => ({ map: 'basecolor' }), savedAs: () => { left = []; }, hold: () => () => {} },
    save: async () => { await wait(30); asked.push('the painting'); },
  });
  saver.schedule();
  const done = duplicateProp(CRATE);
  await until(() => copied);
  assert.deepEqual(asked, [`PATCH /api/projects/Demo/props/${CRATE}`, 'the shape', 'the painting', DUPLICATE]);
  copied();
  assert.equal((await done).id, TWIN);
});

test('what is not saved yet is not left out of a copy: nothing is duplicated', async () => {
  offline = true;
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  await assert.rejects(duplicateProp(CRATE), /not saved yet.*Nothing was duplicated\.$/);
  offline = false;
  const refused = async () => {};   // a shape the hub does not take now: it stays to be saved
  pending.add(refused);
  await assert.rejects(duplicateProp(CRATE), /painted or sculpted is not saved yet, so nothing was duplicated\./);
  pending.delete(refused);
  assert.equal(asked.includes(DUPLICATE), false);
  assert.equal(isDuplicating(CRATE), false, 'it can be tried again');
});

test('a painting whose save failed once is saved now: it does not keep the props from being duplicated', async () => {
  let left = [{}];
  let tries = 0;
  const saver = createSaver({
    project: 'Demo', propId: LAMP, glb: 'a.glb',
    session: { unsaved: () => left, readAll: async () => ({ map: 'basecolor' }), savedAs: () => { left = []; }, hold: () => () => {} },
    save: async () => { if (++tries < 2) throw new Error('The hub answered 500.'); },
  });
  saver.schedule();
  await until(() => tries === 1);
  await flush();
  assert.equal(tries, 1, 'by itself it is not tried again');
  const done = duplicateProp(CRATE);
  await until(() => copied);
  assert.equal(tries, 2);
  copied();
  assert.equal((await done).id, TWIN);
});

test('the keyboard focus goes from the button to the copy, or back to the button when there is none', async () => {
  button(CRATE).focus();
  button(CRATE).click();
  assert.equal(document.activeElement, list.tile(CRATE), 'the tile keeps the place: a disabled button has no focus');
  await until(() => copied);
  copied(409, { detail: 'No.' });
  await until(() => !button(CRATE).disabled);
  assert.equal(document.activeElement, button(CRATE));

  copied = null;
  button(CRATE).click();
  await until(() => copied);
  copied();
  await until(() => selected.length);
  render();
  assert.equal(document.activeElement, list.tile(TWIN));

  // the artist went elsewhere meanwhile: the focus stays there
  copied = null;
  hub.splice(1, 1);
  button(CRATE).focus();
  button(CRATE).click();
  await until(() => copied);
  const field = new FakeEl('input');
  field.focus();
  copied();
  await until(() => selected.length === 2);
  render();
  assert.equal(document.activeElement, field);
});

test('a refusal is said in the words of the hub, and the button is back', async () => {
  const words = 'There is not enough disk space to duplicate this prop.';
  button(CRATE).click();
  await until(() => copied);
  copied(507, { detail: words });
  await until(() => !button(CRATE).disabled);
  assert.ok(toasts.textContent.includes(words), toasts.textContent);
  assert.deepEqual(selected, []);
  assert.deepEqual(store.project.props.map((p) => p.id), [CRATE, LAMP]);
});

test('another project opened meanwhile: nothing is selected or read into it', async () => {
  button(CRATE).click();
  await until(() => copied);
  store.project = { id: 'Other', name: 'Other', ui: {}, props: [propOf('p_00000f', 'Rug')] };
  copied();
  await flush();
  assert.deepEqual(selected, []);
  assert.deepEqual(store.project.props.map((p) => p.id), ['p_00000f']);
  assert.equal(asked.at(-1), DUPLICATE);
});

test('a typed name another prop has gets a number: the tile shows the name given, and the artist is told', async () => {
  const nameOn = (id) => list.tile(id).byClass('tile-name')[0].textContent;
  const type = async (id, text) => {
    list.tile(id).byClass('tile-name')[0].fire('dblclick');
    const input = list.tile(id).byClass('tile-rename')[0];
    input.value = text;
    input.fire('keydown', { key: 'Enter' });
    await flush();
  };
  await type(LAMP, 'Old lamp');
  assert.deepEqual([nameOn(LAMP), toasts.textContent], ['Old lamp', ''], 'a free name: nothing to say');
  render();

  named = (name) => `${name} 2`;
  await type(LAMP, 'Crate');
  assert.equal(nameOn(LAMP), 'Crate 2');
  assert.match(toasts.textContent, /Another prop already has the export folder of “Crate”, so this prop is now called “Crate 2”\./);
  render();
  assert.equal(nameOn(LAMP), 'Crate 2');
  await type(LAMP, 'Crate');
  assert.equal(nameOn(LAMP), 'Crate 2', 'the name it had already: the tile does not keep the typed one');
});
