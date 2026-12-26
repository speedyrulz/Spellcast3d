// "Back up as a zip…" and "Open a backup…" (static/js/shell/backup.js, the project menu): what was changed a moment ago
// is with the hub before it packs, and nothing is backed up when something cannot be saved; the dialog shows how far
// it is and how it ended; Escape and "x" cancel nothing; a hub that stops answering and a page loaded again are lived
// through. A stand-in page and hub.
//   node --test code/tests/web/backup.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { after, afterEach, beforeEach, test } from 'node:test';

// ---- a page, as far as the dialog uses one ----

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
const kept = new Map();      // the tab's sessionStorage
globalThis.sessionStorage = {
  getItem: (k) => kept.get(k) ?? null,
  setItem: (k, v) => kept.set(k, String(v)),
  removeItem: (k) => kept.delete(k),
};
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
const { store, emit } = await load('store.js');
const { flushSettings, hasUnsaved, placementsSaved, queueSettings, queueViews, saveHeight, savePlacement, startJob } = await load('actions.js');
const { pending } = await load('pending.js');
const { createSaver } = await load('stages/paintbar.js');

// ---- the hub ----

const GB = 1024 ** 3;
const CRATE = 'p_000001';
const BACKUP = 'POST /api/projects/Demo/backup';
const OPEN = 'POST /api/open-backup';
const transferOf = (extra = {}) => ({
  id: 't1', kind: 'backup', project: 'Demo', state: 'running', phase: 'checking', done: 0, total: 0, error: null, result: null, ...extra,
});
const made = { file: 'Demo 2026-12-26.zip', path: 'C:\\Spellcast3D\\exports\\Demo 2026-12-26.zip', bytes: 11.8 * GB };
let asked;       // the requests: "METHOD path", in the order they came
let sent;        // ... and what the PATCHes held
let transfer;    // what GET /api/transfer answers
let offline;     // the hub does not answer
let silent;      // GET /api/transfer waits for this, when set
let refuses;     // "METHOD path" -> [status, detail]
let picker;      // resolves the file window that is open: (body); (null): the browser gives the request up
globalThis.fetch = async (path, init = {}) => {
  const what = `${init.method} ${path.split('?')[0]}`;
  asked.push(what);
  if (init.method === 'PATCH') sent.push(JSON.parse(init.body));
  if (offline) throw new TypeError('no answer');
  const reply = (status, body) => ({ status, text: async () => JSON.stringify(body) });
  if (refuses[what]) return reply(refuses[what][0], { detail: refuses[what][1] });
  if (what === BACKUP) return reply(200, (transfer = transferOf()));
  if (what === OPEN) {
    return new Promise((resolve, reject) => {
      picker = (body) => (body ? resolve(reply(200, body)) : reject(new TypeError('given up')));
    });
  }
  if (what === 'GET /api/transfer') {
    if (silent) await silent;
    return reply(200, transfer);
  }
  if (what === 'POST /api/transfer/cancel') return reply(200, (transfer = { ...transfer, state: 'cancelled' }));
  if (what === 'GET /api/projects') return reply(200, [{ id: 'Demo', name: 'Demo' }]);
  if (what === 'GET /api/projects/Tavern%20(2)') return reply(200, { id: 'Tavern (2)', name: 'Tavern (2)', props: [], ui: {} });
  if (what === 'GET /api/jobs') return reply(200, []);
  return reply(200, { id: CRATE, name: 'Crate', images: { settings: {} } });
};

// The waits, a hundred times shorter.
const realSet = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms = 0, ...rest) => realSet(fn, ms / 100, ...rest);
const wait = (ms) => new Promise((resolve) => realSet(resolve, ms));
const until = async (seen) => {
  for (let i = 0; i < 400 && !seen(); i++) await wait(5);
  assert.ok(seen(), String(seen));
};

let backup;      // the module, fresh for each test
let loads = 0;
const dialog = () => document.body.all((e) => e.tagName === 'DIALOG' && e.open)[0] ?? null;
const part = (name) => dialog().byClass(name)[0];
const text = (name) => (part(name).hidden ? '' : part(name).textContent);
const bar = () => part('progress');
const press = (name) => { assert.equal(part(name).hidden, false, `${name} is shown`); part(name).click(); };
const escape = () => dialog().fire('keydown', { key: 'Escape' });
const posts = () => asked.filter((what) => what.startsWith('POST') || what.startsWith('PATCH'));

beforeEach(async () => {
  asked = [];
  sent = [];
  transfer = null;
  offline = false;
  silent = null;
  refuses = {};
  picker = null;
  kept.clear();
  document.body.replaceChildren();
  document.activeElement = null;
  store.jobs = [];
  store.projects = [{ id: 'Demo', name: 'Demo' }];
  store.project = { id: 'Demo', name: 'Demo', ui: {}, props: [{ id: CRATE, name: 'Crate', images: { settings: {} } }] };
  backup = await load(`shell/backup.js?${++loads}`);
});

afterEach(async () => {
  offline = false;
  silent = null;
  if (transfer?.state === 'running') transfer = { ...transfer, state: 'cancelled' };
  picker?.({ cancelled: true });
  await wait(30);
});

after(() => { store.project = null; });    // ends the job poll that opening a project starts

test('the amount done, the unit said once', () => {
  assert.equal(backup.amount(3.2 * GB, 11.8 * GB), '3.2 of 11.8 GB');
  assert.equal(backup.amount(0, 11.8 * GB), '0 of 11.8 GB');
  assert.equal(backup.amount(300 * 1024 ** 2, 2 * GB), '300 MB of 2.0 GB');
});

test('the project menu has the two items after "Open project folder"', async () => {
  const header = (await readFile(new URL('shell/header.js', STATIC), 'utf8')).replaceAll('\r', '');    // (git's, on Windows)
  assert.match(header, /label: 'Open project folder'.*\n\s*\{ label: 'Back up as a zip…'.*backUp\(\).*\n\s*\{ label: 'Open a backup…'.*openBackup\(\)/);
});

test('what was changed a moment ago is with the hub before it packs; how far it is, and the file at the end', async () => {
  queueSettings(CRATE, 'images', { prompt: 'an old crate' });
  savePlacement(CRATE, { position: [0, 0, 0] });
  const shape = async () => { await wait(10); pending.delete(shape); asked.push('the shape'); };
  pending.add(shape);
  let left = [{}];
  createSaver({
    project: 'Demo', propId: CRATE, glb: 'a.glb',
    session: { unsaved: () => left, readAll: async () => ({ map: 'basecolor' }), savedAs: () => { left = []; }, hold: () => () => {} },
    save: async () => { await wait(30); asked.push('the painting'); },
  }).schedule();
  const done = backup.backUp();
  assert.match(text('backup-status'), /^Saving your latest changes/, 'the dialog is there at once');
  await done;
  assert.deepEqual(posts(), [`PATCH /api/projects/Demo/props/${CRATE}`, `PATCH /api/projects/Demo/props/${CRATE}`, BACKUP]);
  assert.ok(asked.indexOf('the shape') < asked.indexOf(BACKUP) && asked.indexOf('the painting') < asked.indexOf(BACKUP), asked.join());
  assert.equal(text('backup-status'), 'Checking the project…');
  assert.equal(bar().classList.contains('indeterminate'), true);
  assert.equal(bar().getAttribute('role'), 'progressbar');
  assert.equal(bar().getAttribute('aria-valuenow'), null);
  assert.match(text('backup-about'), /Left out: deleted props, AI models, your settings and saved exports\./);
  assert.match(text('backup-about'), /to another drive/);
  assert.match(text('backup-about'), /pictures and prompts/);

  transfer = transferOf({ phase: 'packing', done: 3.2 * GB, total: 11.8 * GB });
  await until(() => text('backup-amount') === '3.2 of 11.8 GB');
  assert.equal(text('backup-status'), 'Packing “Demo” into the zip…');
  assert.equal(bar().getAttribute('aria-valuenow'), '27');
  assert.equal(bar().getAttribute('aria-valuetext'), '3.2 of 11.8 GB');
  assert.equal(part('backup-show').hidden, true);
  assert.equal(part('backup-close').hidden, true);
  assert.equal(document.activeElement, part('backup-x'), 'where an Enter too many cancels nothing');
  part('backup-cancel').focus();

  transfer = transferOf({ state: 'done', phase: 'packing', done: 11.8 * GB, total: 11.8 * GB, result: made });
  await until(() => !part('backup-show').hidden);
  assert.equal(text('backup-status'), 'Backup saved.');
  assert.equal(text('backup-file'), 'Demo 2026-12-26.zip (11.8 GB)');
  assert.equal(text('backup-path'), made.path);
  assert.equal(bar().hidden, true);
  assert.equal(part('backup-cancel').hidden, true);
  assert.equal(document.activeElement, part('backup-show'));
  assert.equal(kept.size, 0, 'nothing left to show after a reload');
  press('backup-show');
  await until(() => asked.includes('POST /api/transfer/show'));
  refuses['POST /api/transfer/show'] = [404, 'The backup file is not there any more.'];
  press('backup-show');
  await until(() => text('backup-note') === 'The backup file is not there any more.');
  press('backup-close');
  assert.equal(dialog(), null);
});

for (const [what, break_, words] of [
  ['a shape the hub does not take', () => { const no = async () => {}; pending.add(no); return () => pending.delete(no); },
    /painted or sculpted is not saved yet, so nothing was backed up\./],
  ['settings the hub cannot take now', () => { refuses[`PATCH /api/projects/Demo/props/${CRATE}`] = [500, 'No.']; queueSettings(CRATE, 'images', { prompt: 'x' }); return () => {}; },
    /not saved yet.*Nothing was backed up\./],
  ['a placement the hub refuses', () => { refuses[`PATCH /api/projects/Demo/props/${CRATE}`] = [500, 'No.']; savePlacement(CRATE, null); return () => {}; },
    /could not be saved, so nothing was backed up\./],
]) {
  test(`nothing is backed up when something cannot be saved: ${what}`, async () => {
    const mend = break_();
    try {
      await backup.backUp();
      assert.equal(text('backup-status'), 'The backup did not start.');
      assert.match(text('backup-note'), words);
      assert.equal(asked.includes(BACKUP), false);
      press('backup-close');
      assert.equal(dialog(), null);
    } finally {
      mend();
      refuses = {};
      await flushSettings();
    }
  });
}

test('a refusal is said in the words of the hub', async () => {
  const words = 'There is not enough disk space for a backup of this project.';
  refuses[BACKUP] = [507, words];
  await backup.backUp();
  assert.equal(text('backup-note'), words);
  assert.equal(text('backup-status'), 'The backup did not start.');
});

test('Escape, "x" and the backdrop cancel nothing and say so; only Cancel does', async () => {
  await backup.backUp();
  assert.match(text('backup-closing'), /^Only Cancel stops it\./);
  escape();
  dialog().byClass('backup-x')[0].click();
  dialog().fire('mousedown');
  dialog().fire('cancel');
  assert.ok(dialog(), 'still there');
  assert.match(text('backup-closing'), /^Nothing was cancelled/);
  assert.equal(asked.includes('POST /api/transfer/cancel'), false);
  // A browser that closes it all the same (a second Escape): it comes back.
  const shown = dialog();
  shown.close();
  assert.equal(dialog(), shown);

  press('backup-cancel');
  await until(() => text('backup-status') === 'Cancelled: no zip file was made.');
  assert.equal(asked.filter((what) => what === 'POST /api/transfer/cancel').length, 1);
  assert.equal(document.activeElement, part('backup-close'));
  escape();
  assert.equal(dialog(), null, 'now it closes');
});

test('a backup that failed says why', async () => {
  await backup.backUp();
  transfer = transferOf({ state: 'failed', error: 'The disk is full. No zip file was made.' });
  await until(() => text('backup-status') === 'The backup failed.');
  assert.equal(text('backup-note'), 'The disk is full. No zip file was made.');
});

test('a hub that stops answering: the dialog can be closed, and comes back with the news', async () => {
  await backup.backUp();
  offline = true;
  await until(() => text('backup-note').startsWith('Spellcast3D does not answer.'));
  assert.equal(part('backup-cancel').hidden, true);
  assert.match(text('backup-closing'), /does not cancel/);
  press('backup-close');
  assert.equal(dialog(), null);
  offline = false;
  await until(() => dialog());
  assert.equal(part('backup-note').hidden, true);
  transfer = null;     // started again
  await until(() => !part('backup-close').hidden);
  assert.match(text('backup-status'), /^How the backup ended is not known/);
});

test('an answer that does not come is a hub that does not answer', async () => {
  await backup.backUp();
  let free;
  silent = new Promise((resolve) => { free = resolve; });
  await until(() => text('backup-note').startsWith('Spellcast3D does not answer.'));
  assert.equal(part('backup-close').hidden, false);
  transfer = transferOf({ state: 'done', result: made });
  silent = null;
  free();
  await until(() => text('backup-status') === 'Backup saved.');
});

test('one at a time: a backup under way is shown, not begun again', async () => {
  transfer = transferOf({ phase: 'packing', project: 'Demo' });
  await backup.openBackup();
  assert.equal(asked.includes(OPEN), false);
  assert.equal(text('backup-status'), 'Packing “Demo” into the zip…');
  assert.match(text('backup-closing'), /this one is running/);
});

const opened = transferOf({
  id: 't2', kind: 'open', project: '', state: 'done', phase: 'unpacking',
  result: { project: 'Tavern (2)', name: 'Tavern (2)', wanted: 'Tavern', renamed: true },
});

test('opening a backup: the file window, then the project, and the name it got instead', async () => {
  const done = backup.openBackup();
  await until(() => picker);
  assert.match(text('backup-status'), /zip file in the window that has opened/);
  assert.equal(bar().hidden, true);
  assert.equal(part('backup-cancel').hidden, true);
  assert.match(text('backup-closing'), /close the file window/);
  picker(transferOf({ id: 't2', kind: 'open', project: '', phase: 'unpacking', done: GB, total: 2 * GB }));
  await done;
  assert.equal(text('backup-status'), 'Unpacking the backup…');
  assert.equal(text('backup-amount'), '1.0 of 2.0 GB');
  transfer = opened;
  await until(() => !part('backup-close').hidden);
  assert.equal(text('backup-status'), 'Opened as “Tavern (2)”: you already have a project called “Tavern”.');
  assert.equal(store.project.id, 'Tavern (2)');
  assert.equal(part('backup-show').hidden, true);
  assert.equal(part('backup-open').hidden, true);
});

test('the file window closed without a choice: nothing is left of the dialog', async () => {
  const done = backup.openBackup();
  await until(() => picker);
  picker({ cancelled: true });
  await done;
  assert.equal(dialog(), null);
  assert.equal(kept.size, 0);
  picker = null;
});

test('closed while the file window is open: the menu shows it again, and a choice is shown', async () => {
  const done = backup.openBackup();
  await until(() => picker);
  escape();
  assert.equal(dialog(), null);
  await backup.openBackup();
  assert.ok(dialog());
  assert.equal(asked.filter((what) => what === OPEN).length, 1);
  dialog().byClass('backup-x')[0].click();
  picker((transfer = transferOf({ id: 't2', kind: 'open', project: '' })));
  await done;
  assert.ok(dialog(), 'what it does is shown');
  assert.equal(text('backup-status'), 'Checking the backup…');
});

test('a browser that gives up on the open file window: the choice is looked for, and shown', async () => {
  const done = backup.openBackup();
  await until(() => picker);
  picker(null);
  await done;
  assert.match(text('backup-status'), /zip file in the window that has opened/);
  assert.equal(part('backup-note').hidden, true);
  transfer = transferOf({ id: 't2', kind: 'open', project: '' });
  await until(() => text('backup-status') === 'Checking the backup…');
});

test('no file window here: the hub says what to do instead', async () => {
  const words = 'No window can be opened here. Unpack the zip into the projects folder yourself.';
  refuses[OPEN] = [409, words];
  await backup.openBackup();
  assert.equal(text('backup-status'), 'Nothing was opened.');
  assert.equal(text('backup-note'), words);
});

// ---- another tab, while the project is backed up ----

test('what is typed while the project is backed up is kept, and saved once that is done', async (t) => {
  const PATCH = `PATCH /api/projects/Demo/props/${CRATE}`;
  const VIEWS = `PUT /api/projects/Demo/props/${CRATE}/images/views`;
  const busy = [409, 'This project is being backed up, and nothing in it can change meanwhile.'];
  refuses = { [PATCH]: busy, [VIEWS]: busy };
  const said = [];    // every toast there was: one goes by itself after a while, which can be before the test ends
  toasts.append = (el) => { said.push(el.textContent); FakeEl.prototype.append.call(toasts, el); };
  t.after(() => { delete toasts.append; });
  queueSettings(CRATE, 'images', { prompt: 'a barrel', seed: 1 });
  await flushSettings();
  queueSettings(CRATE, 'images', { prompt: 'an old barrel' });
  queueViews(CRATE, [{ view: 'front' }]);
  saveHeight(CRATE, 1.5);
  await until(() => asked.filter((what) => what === PATCH).length > 5 && asked.includes(VIEWS));
  assert.equal(hasUnsaved(), true);
  assert.equal(said.length, 1, 'said once');
  assert.match(said[0], /^Not saved yet: this project is being backed up\. Your changes are kept/);
  assert.equal(store.project.props[0].images.settings.prompt, 'an old barrel');
  assert.equal(store.project.props[0].height_m, 1.5);
  await assert.rejects(startJob('images', [CRATE]), /because this project is being backed up\..*Nothing was started\./);

  refuses = {};
  sent = [];
  await until(() => !hasUnsaved());
  await flushSettings();
  await placementsSaved();
  assert.deepEqual(sent.filter((body) => body.images), [{ images: { settings: { prompt: 'an old barrel', seed: 1 } } }]);
  assert.deepEqual(sent.filter((body) => !body.images), [{ height_m: 1.5 }]);
  assert.equal(said.length, 1);
});

test('what the hub refuses for another reason is not sent again', async () => {
  refuses[`PATCH /api/projects/Demo/props/${CRATE}`] = [409, 'No.'];
  toasts.replaceChildren();
  queueSettings(CRATE, 'images', { prompt: 'x' });
  await flushSettings();
  assert.equal(hasUnsaved(), false);
  assert.match(toasts.textContent, /Your last change was not saved: No\./);
});

// ---- a page loaded again ----

const loaded = async () => {
  backup.mountBackup();
  emit('project', { hard: true, opened: true });
  await wait(20);
};

test('a page loaded again shows the backup that runs', async () => {
  transfer = transferOf({ phase: 'packing', done: GB, total: 2 * GB });
  await loaded();
  assert.equal(text('backup-status'), 'Packing “Demo” into the zip…');
});

test('a page loaded again shows how the one it followed ended, and no older one', async () => {
  transfer = transferOf({ state: 'done', result: made });
  await loaded();
  assert.equal(dialog(), null, 'not followed by this tab: old news');
  kept.set('spellcast3d.transfer', JSON.stringify({ id: 't1' }));
  backup = await load(`shell/backup.js?${++loads}`);
  await loaded();
  assert.equal(text('backup-status'), 'Backup saved.');
  assert.equal(kept.size, 0);
});

test('a page loaded again while the file window was open shows what is chosen there', async () => {
  kept.set('spellcast3d.transfer', JSON.stringify({ picking: true, before: null }));
  await loaded();
  assert.equal(dialog(), null);
  transfer = transferOf({ id: 't2', kind: 'open', project: '' });
  await until(() => dialog());
  assert.equal(text('backup-status'), 'Checking the backup…');
});
