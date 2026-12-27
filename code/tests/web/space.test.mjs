// "Deleted props and disk space" (static/js/shell/space.js): what the dialog lists, which buttons it has, that a
// removal asks first and names what it removes, that a busy project's buttons are off with the hub's own words, and
// that Ctrl+Z in the props column no longer asks for a prop restored or removed here. A stand-in page and hub.
//   node --test code/tests/web/space.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

// ---- a page, as far as the dialog and the props list use one ----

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
const keys = [];     // the window's keydown listeners (the props column's Ctrl+Z)
const toasts = new FakeEl('div');
globalThis.Node = FakeNode;
globalThis.addEventListener = (type, fn) => { if (type === 'keydown') keys.push(fn); };
globalThis.innerWidth = 1280;
globalThis.innerHeight = 800;
globalThis.document = {
  addEventListener() {}, removeEventListener() {}, hidden: false, activeElement: null, documentElement: { dataset: {} },
  body: new FakeEl('body'),
  querySelector: (sel) => (sel === 'dialog[open]' ? dialogs().at(-1) ?? null : null),
  getElementById: (id) => (id === 'toasts' ? toasts : null),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (ns, tag) => new FakeEl(tag),
};
const dialogs = () => document.body.all((e) => e.tagName === 'DIALOG' && e.open);

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { store, emit } = await load('store.js');
const { deletedNote, names, openSpace, removable, removeAllLabel } = await load('shell/space.js');
const { createPropList } = await load('shell/proplist.js');

// ---- the hub ----

const GB = 1024 ** 3;
const MB = 1024 ** 2;
const BARREL = 'p_00000a_20261201-101112';
const LAMP = 'p_00000b_20261202-101112';
const gone = (name, prop_name, extra = {}) => ({ name, prop_name, deleted_at: new Date().toISOString(), bytes: GB, thumb: null, restorable: true, listed: false, ...extra });
const answerOf = (extra = {}) => ({
  total: 5 * GB, props: [{ id: 'p_000001', name: 'Crate', draft: false, bytes: 2 * GB }], deleted: [], leftovers: { count: 0, bytes: 0 },
  export_cache: 0, other: 0, linked: false, busy: null, ...extra,
});
let hub;      // what GET .../space answers
let measured; // how often it was asked
let measure;  // null, or what it waits for first: () => a promise (one that fails: no answer)
let asked;    // the other requests: "METHOD path" and the body
let answers;  // "METHOD path" -> [status, body] of a request, else a removal that went well
globalThis.fetch = async (path, init = {}) => {
  const what = `${init.method} ${decodeURIComponent(path)}`;
  const reply = (status, body) => ({ status, text: async () => JSON.stringify(body) });
  if (what === 'GET /api/projects/My props/space') {
    measured += 1;
    const answer = hub;     // (as it was when the measuring began)
    await measure?.();
    return reply(200, answer);
  }
  if (what === 'GET /api/projects/My props') return reply(200, { id: 'My props', props: store.project.props });
  const body = init.body ? JSON.parse(init.body) : undefined;
  asked.push(body === undefined ? what : [what, body]);
  if (answers[what]) return reply(...answers[what]);
  if (init.method === 'DELETE' && what.includes('/props/')) return reply(200, { ok: true, deleted: BARREL });
  return reply(200, { removed: init.method === 'DELETE' ? [what.split('/').at(-1)] : body?.deleted || [], left: 0 });
};
// The dialog's own wait before it measures again: run by the tests, not by the clock.
const waits = new Map();
const [realSet, realClear] = [globalThis.setTimeout, globalThis.clearTimeout];
globalThis.setTimeout = (fn, ms, ...rest) => {
  if (ms > 4000) return { wait: true };      // (a toast that goes by itself: the run does not wait for it)
  if (ms !== 3000) return realSet(fn, ms, ...rest);
  const id = { wait: true };
  waits.set(id, fn);
  return id;
};
globalThis.clearTimeout = (id) => { if (!waits.delete(id) && !id?.wait) realClear(id); };
const threeSecondsLater = async () => {
  const due = [...waits.values()];
  waits.clear();
  for (const fn of due) fn();
  await settled();
};
const settled = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 0)); };

beforeEach(() => {
  hub = answerOf();
  asked = [];
  answers = {};
  measured = 0;
  measure = null;
  waits.clear();
  store.jobs = [];
  store.project = { id: 'My props', name: 'My props', ui: { stage: 'mesh' }, props: [{ id: 'p_000001', name: 'Crate', images: {}, mesh: {} }] };
  document.body.replaceChildren();
});

async function open() {
  const done = openSpace();
  await settled();
  const [dialog] = dialogs();
  const button = (words, within = dialog) => within.all((e) => e.tagName === 'BUTTON'
    && (e.textContent === words || e.getAttribute('aria-label') === words))[0];
  return { dialog, button, close: async () => { dialog.close(); await done; } };
}
/** The question on top of the dialog. */
const question = () => dialogs()[1];
const answerWith = async (words) => {
  question().all((e) => e.tagName === 'BUTTON' && e.textContent === words)[0].click();
  await settled();
};

// ---- the words ----

test('what a deleted prop says of itself, and what "Remove all" counts', () => {
  assert.equal(deletedNote(gone(BARREL, 'Barrel')), 'Deleted just now · 1.0 GB');
  assert.equal(deletedNote(gone(BARREL, '', { deleted_at: '', restorable: false, bytes: 0 })),
    'Deleted · 0 KB. It cannot be brought back: its folder has changed.');
  assert.match(deletedNote(gone(BARREL, 'Barrel', { listed: true, restorable: false })), /so they stay\.$/);
  const space = answerOf({ deleted: [gone(BARREL, 'Barrel'), gone(LAMP, 'Lamp', { listed: true })], leftovers: { count: 1, bytes: GB } });
  assert.deepEqual(removable(space).map((d) => d.name), [BARREL], 'not the files of a prop that is in the list');
  assert.equal(removeAllLabel(space), 'Remove all deleted props (2.0 GB)');
  assert.equal(removeAllLabel(answerOf({ leftovers: { count: 1, bytes: 3 * MB } })), '', 'they have a button of their own');
  assert.equal(removeAllLabel(answerOf()), '');
  assert.equal(names([gone(BARREL, 'Barrel')]), 'Barrel');
  assert.equal(names([gone(BARREL, 'Barrel'), gone(LAMP, '')]), 'Barrel and Prop without a name');
  assert.equal(names(['A', 'B', 'C', 'D'].map((n) => gone(n, n)), 2), 'A, B and 2 more');
});

test('the project menu has the line that opens the dialog', async () => {
  const { readFile } = await import('node:fs/promises');
  assert.match(await readFile(new URL('shell/header.js', STATIC), 'utf8'), /label: 'Deleted props and disk space…'.*openSpace\(\)/);
});

// ---- the dialog ----

test('the dialog lists the props, the deleted ones with their picture, and the space they use', async () => {
  hub = answerOf({
    deleted: [gone(BARREL, 'Barrel', { thumb: `deleted/${BARREL}/thumbs/a b.webp` }), gone(LAMP, 'Lamp', { restorable: false })],
    export_cache: 640 * MB, other: 7 * MB,
  });
  const { dialog, button, close } = await open();
  assert.match(dialog.textContent, /This project uses 5\.0 GB\./);
  const rows = dialog.byClass('space-row').map((r) => r.textContent);
  assert.deepEqual(rows.slice(0, 2), ['Crate2.0 GB', 'Everything else in the project’s folder7 MB']);
  assert.match(rows[2], /^BarrelDeleted just now · 1\.0 GBRestore$/);
  assert.match(rows[3], /^LampDeleted .*cannot be brought back/);
  assert.equal(rows[3].includes('Restore'), false);
  assert.deepEqual(dialog.all((e) => e.tagName === 'IMG').map((i) => i.src ?? i.getAttribute('src')),
    [`/files/My%20props/deleted/${BARREL}/thumbs/a%20b.webp`]);
  assert.ok(button('Remove all deleted props (2.0 GB)') && button('Clear the export cache (640 MB)'));
  assert.deepEqual(asked, [], 'looking changes nothing');
  await close();
});

test('nothing deleted: no button to remove anything, and an empty cache cannot be cleared', async () => {
  const { dialog, button, close } = await open();
  assert.match(dialog.textContent, /None\. A prop you delete is kept here until you remove it for good\./);
  assert.equal(dialog.byClass('danger').length, 0);
  assert.equal(button('Clear the export cache (0 KB)').disabled, true);
  await close();
});

test('"Remove for good" asks first, starting on Cancel; only a yes removes, and only that prop', async () => {
  hub = answerOf({ deleted: [gone(BARREL, 'Barrel'), gone(LAMP, 'Lamp')] });
  const { button, close } = await open();
  button('Remove Barrel for good').click();
  await settled();
  assert.match(question().textContent, /Remove “Barrel” for good\?.*cannot be undone/);
  assert.equal(document.activeElement.textContent, 'Cancel', 'an extra Enter removes nothing');
  await answerWith('Cancel');
  assert.deepEqual(asked, []);
  button('Remove Barrel for good').click();
  await settled();
  hub = answerOf({ deleted: [gone(LAMP, 'Lamp')] });
  await answerWith('Remove for good');
  assert.deepEqual(asked, [`DELETE /api/projects/My props/deleted/${BARREL}`]);
  assert.equal(button('Remove Barrel for good'), undefined, 'the list is asked for again');
  assert.ok(button('Remove Lamp for good'));
  await close();
});

test('"Remove all" removes the props it showed by their names, and says when files were left', async () => {
  hub = answerOf({ deleted: [gone(BARREL, 'Barrel'), gone(LAMP, 'Lamp')], leftovers: { count: 1, bytes: MB } });
  const { dialog, button, close } = await open();
  button('Remove all deleted props (2.0 GB)').click();
  await settled();
  assert.match(question().textContent, /Remove all 2 deleted props for good\?.*Barrel and Lamp\.The files left over from deleted props go too\./);
  const path = 'POST /api/projects/My props/space/clear';
  answers[path] = [200, { removed: [BARREL, LAMP], left: 1 }];
  hub = answerOf({ leftovers: { count: 1, bytes: MB } });
  await answerWith('Remove for good');
  assert.deepEqual(asked, [[path, { deleted: [BARREL, LAMP] }]]);
  assert.match(dialog.byClass('space-note')[0].textContent, /^Some files could not be deleted/);
  assert.equal(dialog.byClass('space-note')[0].hidden, false);
  await close();
});

test('what a removal left can go without the deleted props the artist keeps', async () => {
  hub = answerOf({ deleted: [gone(BARREL, 'Barrel'), gone(LAMP, 'Lamp')] });
  const { dialog, button, close } = await open();
  assert.equal(button('Remove what is left'), undefined, 'nothing is left yet');
  answers[`DELETE /api/projects/My props/deleted/${BARREL}`] = [200, { removed: [BARREL], left: 1 }];
  button('Remove Barrel for good').click();
  await settled();
  hub = answerOf({ deleted: [gone(LAMP, 'Lamp')], leftovers: { count: 1, bytes: MB } });
  await answerWith('Remove for good');
  assert.match(dialog.byClass('space-note')[0].textContent, /“Remove what is left” removes them\.$/);
  assert.match(dialog.textContent, /Files left over from deleted props: 1 MB\./);
  asked = [];
  button('Remove what is left').click();
  await settled();
  assert.match(question().textContent, /cannot be undone.*the deleted props you can restore stay\./);
  assert.equal(document.activeElement.textContent, 'Cancel');
  await answerWith('Cancel');
  assert.deepEqual(asked, []);
  button('Remove what is left').click();
  await settled();
  hub = answerOf({ deleted: [gone(LAMP, 'Lamp')] });
  await answerWith('Remove for good');
  assert.deepEqual(asked, [['POST /api/projects/My props/space/clear', { deleted: [] }]], 'Lamp is not named');
  assert.equal(button('Remove what is left'), undefined);
  assert.ok(button('Remove Lamp for good') && dialog.byClass('space-note')[0].hidden);
  await close();
});

test('the export cache is cleared without a question: nothing is lost', async () => {
  hub = answerOf({ export_cache: MB });
  const { button, close } = await open();
  button('Clear the export cache (1 MB)').click();
  await settled();
  assert.deepEqual(asked, [['POST /api/projects/My props/space/clear', { export_cache: true }]]);
  await close();
});

test('while the project is busy the removals are off and the hub says why; Restore stays; jobs that ended free them', async () => {
  const busy = 'Spellcast3D is still working on this project.';
  store.jobs = [{ id: 'j1', status: 'running', stage: 'mesh', prop_ids: [] }];
  hub = answerOf({ deleted: [gone(BARREL, 'Barrel')], export_cache: MB, busy });
  const { dialog, button, close } = await open();
  assert.equal(dialog.byClass('space-busy')[0].textContent, busy);
  for (const words of ['Remove Barrel for good', 'Remove all deleted props (1.0 GB)', 'Clear the export cache (1 MB)']) {
    assert.deepEqual([button(words).disabled, button(words).getAttribute('title')], [true, busy], words);
  }
  assert.equal(button('Restore').disabled, false);
  hub = { ...hub, busy: null };
  store.jobs = [{ ...store.jobs[0], status: 'done' }];
  emit('jobs');
  await settled();
  assert.equal(button('Remove Barrel for good').disabled, false);
  // A job begun since: the hub refuses, and its words show in the dialog.
  answers[`DELETE /api/projects/My props/deleted/${BARREL}`] = [409, { detail: busy }];
  button('Remove Barrel for good').click();
  await settled();
  await answerWith('Remove for good');
  assert.equal(dialog.byClass('space-note')[0].textContent, busy);
  await close();
});

test('the folder is measured once at a time, however long it takes, and the end of the work is seen', async () => {
  const busy = 'Spellcast3D is still working on this project.';
  hub = answerOf({ deleted: [gone(BARREL, 'Barrel')], busy });       // an import: no job
  const { button, close } = await open();
  assert.equal(measured, 1);
  let finish;
  measure = () => new Promise((resolve) => { finish = resolve; });
  hub = { ...hub, busy: null };
  await threeSecondsLater();
  for (let i = 0; i < 20; i++) emit('jobs');
  await settled();
  assert.equal(measured, 2, 'not once more for each time the page asks for the jobs');
  assert.equal(button('Remove Barrel for good').disabled, true);
  finish();
  await settled();
  assert.equal(button('Remove Barrel for good').disabled, false);
  await threeSecondsLater();
  assert.equal(measured, 2, 'and no more once nothing is at work');
  await close();
});

test('a measuring that began before a restore is not drawn: the folder is measured again', async () => {
  hub = answerOf({ deleted: [gone(BARREL, 'Barrel'), gone(LAMP, 'Lamp')], busy: 'Busy.' });
  const { button, close } = await open();
  const finish = [];
  measure = () => new Promise((resolve) => { finish.push(resolve); });
  await threeSecondsLater();
  button('Restore').click();
  await settled();
  assert.equal(button('Remove Barrel for good'), undefined, 'gone from the list at once');
  hub = answerOf({ deleted: [gone(LAMP, 'Lamp')] });
  finish[0]();
  await settled();
  assert.equal(button('Remove Barrel for good'), undefined, 'the old answer still had it');
  assert.equal(finish.length, 2);
  finish[1]();
  await settled();
  assert.equal(measured, 3);
  assert.equal(button('Remove Lamp for good').disabled, false);
  await close();
});

test('drawn again, the dialog keeps its lists, rows, pictures and the keyboard focus', async () => {
  const thumb = `deleted/${LAMP}/thumbs/a.webp`;
  hub = answerOf({ deleted: [gone(BARREL, 'Barrel'), gone(LAMP, 'Lamp', { thumb })], export_cache: MB, busy: 'Busy.' });
  const { dialog, button, close } = await open();
  const parts = () => [...dialog.byClass('space-list'), dialog.byClass('deleted').at(-1),
    ...dialog.all((e) => e.tagName === 'IMG'), button('Remove Lamp for good')];
  const before = parts();
  assert.equal(before.length, 5);
  const restore = dialog.byClass('deleted').at(-1).all((e) => e.textContent === 'Restore')[0];
  restore.focus();
  const crate = { id: 'p_000001', name: 'Crate', draft: false, bytes: 2 * GB };
  hub = { ...hub, total: 9 * GB, props: [{ id: 'p_000002', name: 'Chest', draft: false, bytes: 3 * GB }, crate], leftovers: { count: 1, bytes: MB } };
  await threeSecondsLater();
  assert.match(dialog.textContent, /This project uses 9\.0 GB\.PropsChest3\.0 GBCrate2\.0 GB/);
  assert.equal(document.activeElement, restore);
  // Another prop goes: the rest stays where it is.
  hub = { ...hub, deleted: [hub.deleted[1]], busy: null };
  await threeSecondsLater();
  assert.equal(document.activeElement, restore);
  parts().forEach((el, i) => assert.equal(el, before[i], `part ${i}`));
  assert.deepEqual(dialog.byClass('deleted').map((r) => r.all((e) => e.tagName === 'B')[0].textContent), ['Lamp']);
  await close();
});

test('a folder that could not be measured: the dialog says so, and keeps trying', async () => {
  const fail = async () => { throw new Error('No answer from the hub'); };
  measure = fail;
  const { dialog, button, close } = await open();
  const note = dialog.byClass('space-note')[0];
  const words = note.textContent;
  assert.ok(words && !note.hidden);
  assert.match(dialog.textContent, /could not be measured\. Spellcast3D keeps trying\./);
  assert.doesNotMatch(dialog.textContent, /Measuring/);
  measure = null;
  hub = answerOf({ deleted: [gone(BARREL, 'Barrel')], busy: 'Busy.' });
  await threeSecondsLater();
  assert.equal(note.hidden, true, 'the error goes once there is an answer');
  assert.match(dialog.textContent, /This project uses/);
  // The same while it waits for an import to end.
  measure = fail;
  await threeSecondsLater();
  assert.equal(note.textContent, words);
  measure = null;
  hub = { ...hub, busy: null };
  await threeSecondsLater();
  assert.equal(note.hidden, true);
  assert.equal(button('Remove Barrel for good').disabled, false);
  // What a removal had to say stays when the measuring after it goes well.
  answers[`DELETE /api/projects/My props/deleted/${BARREL}`] = [409, { detail: 'A file is open.' }];
  button('Remove Barrel for good').click();
  await settled();
  await answerWith('Remove for good');
  assert.equal(note.textContent, 'A file is open.');
  await close();
  assert.equal(waits.size, 0, 'closed: nothing is asked any more');
});

// ---- Ctrl+Z in the props column ----

test('Ctrl+Z does not ask for a prop the dialog restored or removed, and still brings back any other', async () => {
  const list = createPropList({ select() {} });
  const view = { status: () => ({ state: 'idle' }) };
  const render = () => list.render({ project: store.project, stageId: 'mesh', boxes: store.project.props, selectedId: null }, view);
  render();
  const undo = async () => {
    let taken = false;
    for (const fn of keys) fn({ key: 'z', ctrlKey: true, preventDefault() { taken = true; }, stopImmediatePropagation() {} });
    await settled();
    return taken;
  };
  const deleteCrate = async () => {
    store.project.props = [{ id: 'p_000001', name: 'Crate', images: {}, mesh: {} }];
    render();
    list.el.all((e) => e.tagName === 'BUTTON' && /delete/i.test(`${e.getAttribute('aria-label')} ${e.getAttribute('title')}`))[0].click();
    await settled();
    assert.match(dialogs()[0].textContent, /Ctrl\+Z brings it back, or restore it later from the project menu\./);
    dialogs()[0].all((e) => e.tagName === 'BUTTON' && e.textContent === 'Delete prop')[0].click();
    await settled();
    asked = [];
  };
  const restored = `POST /api/projects/My props/deleted/${BARREL}/restore`;

  await deleteCrate();
  assert.equal(await undo(), true);
  assert.deepEqual(asked, [restored], 'without the dialog Ctrl+Z restores it, as before');
  assert.equal(toasts.textContent, '');

  // Another prop took its name meanwhile: it comes back with a number, and both ways to restore it say so.
  answers[restored] = [200, { id: 'p_000001', name: 'Crate 2' }];
  const renamed = 'Another prop already has the export folder of “Crate”, so this prop is now called “Crate 2”.';
  await deleteCrate();
  assert.equal(await undo(), true);
  assert.ok(toasts.textContent.includes(renamed), toasts.textContent);
  await deleteCrate();
  hub = answerOf({ deleted: [gone(BARREL, 'Crate')] });
  const told = await open();
  told.button('Restore').click();
  await settled();
  assert.ok(told.dialog.textContent.includes(renamed), told.dialog.textContent);
  await told.close();
  answers = {};

  await deleteCrate();
  let space = await open();
  space.button('Restore').click();
  await settled();
  assert.deepEqual(asked, [restored]);
  await space.close();
  assert.equal(await undo(), false, 'restored in the dialog: nothing left to undo');
  assert.deepEqual(asked, [restored]);

  await deleteCrate();
  space = await open();
  space.button('Remove Crate for good').click();
  await settled();
  await answerWith('Remove for good');
  await space.close();
  assert.equal(await undo(), false, 'removed for good');
  assert.equal(asked.length, 1);
});
