// A prop's real-world height on the page (no browser): the box of All Pivots and Export sets, clears and refuses, and a
// hub answer that comes late does not undo what was just typed.
//   node --test code/tests/web/realsize.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';

// ---- a page, as far as the box needs one ----
class FakeNode {}
class FakeEl extends FakeNode {
  constructor(tag) {
    super();
    Object.assign(this, { tagName: tag.toUpperCase(), children: [], attrs: {}, listeners: {}, className: '', value: '', style: {} });
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  removeEventListener() {}
  append(...nodes) { this.children.push(...nodes); }
  remove() {}
  get textContent() { return this.children.map((c) => (typeof c === 'string' ? c : c.textContent)).join(''); }
  set innerHTML(html) { this.html = html; }
  get content() { return { firstChild: new FakeEl('svg') }; }
}
const toasts = new FakeEl('div');
globalThis.Node = FakeNode;
globalThis.addEventListener ??= () => {};
globalThis.document = {
  addEventListener() {}, removeEventListener() {}, hidden: false, activeElement: null, getElementById: () => toasts,
  createElement: (tag) => new FakeEl(tag), createElementNS: (ns, tag) => new FakeEl(tag),
};
const realTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms, ...args) => (ms >= 1000 ? 0 : realTimeout(fn, ms, ...args));   // (toasts stay)

// The hub: each PATCH waits until the test answers it.
const sent = [];
globalThis.fetch = (path, init) => new Promise((resolve) => {
  const reply = (status) => resolve({ ok: status < 300, status, text: async () => '{}', json: async () => ({}) });
  sent.push({ path, body: JSON.parse(init.body), answer: (status = 200) => reply(status) });
});

const js = new URL('../../spellcast/static/js/', import.meta.url);
const { store } = await import(new URL('store.js', js));
const { placementsSaved, replaceProp, savePlacement } = await import(new URL('actions.js', js));
const { HEIGHT, heightField } = await import(new URL('stages/pivots.js', js));

const settle = () => new Promise((resolve) => realTimeout(resolve, 0));

/** The hub's next answer: waits for the request, answers it and lets the page take it in. */
async function answer(status) {
  await settle();
  sent.at(-1).answer(status);
  await settle();
}

function open(prop = {}) {
  toasts.children.length = 0;                        // (the page keeps few; this one cannot take one away)
  store.project = { id: 'demo', props: [{ id: 'p1', name: 'Crate', ...prop }] };
  const field = heightField('p1');
  field.sync();
  const type = (text, validity) => {
    field.input.value = text;
    field.input.validity = validity;
    for (const fn of field.input.listeners.change) fn();
  };
  return { field, type, prop: () => store.project.props[0] };
}

test('a height typed is kept on the prop and sent, and an emptied box clears it', async () => {
  const { field, type, prop } = open();
  assert.equal(field.input.value, '');
  type('1.8');
  assert.equal(prop().height_m, 1.8);
  await answer();
  assert.deepEqual(sent.at(-1).body, { height_m: 1.8 });
  assert.match(sent.at(-1).path, /demo\/props\/p1$/);
  type('');
  assert.equal(prop().height_m, null);
  await answer();
  assert.deepEqual(sent.at(-1).body, { height_m: null });
  await placementsSaved();
});

test('a bad value goes back to the last good one and is not sent', () => {
  const { field, type, prop } = open({ height_m: 2.5 });
  assert.equal(field.input.value, '2.5');
  const before = sent.length;
  for (const [text, validity] of [['0'], ['-3'], ['1001'], ['', { badInput: true }]]) {
    type(text, validity);
    assert.equal(field.input.value, '2.5', text);
    assert.equal(prop().height_m, 2.5);
  }
  assert.equal(sent.length, before);
  assert.match(toasts.textContent, /A height is a number of metres from 0\.001 to 1000\./);
});

test('a late hub answer undoes neither a typed height nor a placement', async () => {
  const { field, type, prop } = open();
  const placement = { move: [0, 1, 0], turn: [0, 0, 0, 1] };
  savePlacement('p1', placement);
  type('0.5');
  const before = () => ({ id: 'p1', name: 'Crate', placement: null, height_m: null });   // the hub's, from before both
  replaceProp(before());
  assert.equal(prop().height_m, 0.5);
  assert.deepEqual(prop().placement, placement);
  await answer();                                       // the placement is in; the height still on its way
  replaceProp(before());
  assert.equal(prop().height_m, 0.5);
  field.sync();
  assert.equal(field.input.value, '0.5');
  await answer();
  await placementsSaved();
  replaceProp({ id: 'p1', name: 'Crate', height_m: 3 });     // all answered: the hub's word counts again
  assert.equal(prop().height_m, 3);
});

test('a height the hub did not take goes back to the one the files are saved with', async () => {
  const { field, type, prop } = open({ height_m: 2.5 });
  type('4');
  await answer(500);
  await placementsSaved();
  assert.equal(prop().height_m, 2.5);
  assert.equal(field.input.value, '2.5');
  assert.match(toasts.textContent, /The height could not be saved/);
  replaceProp({ id: 'p1', name: 'Crate', height_m: 7 });       // nothing of the failed one is kept over the hub's word
  assert.equal(prop().height_m, 7);
});

test('a failed height leaves a newer one, and after two failures the last one taken is back', async () => {
  const { field, type, prop } = open({ height_m: 1 });
  type('2');
  type('3');
  await answer(500);                                    // 2 fails while 3 is on its way
  assert.equal(prop().height_m, 3);
  assert.equal(field.input.value, '3');
  await answer();
  await placementsSaved();
  assert.equal(prop().height_m, 3);
  type('4');
  type('5');
  await answer(500);
  await answer(500);
  await placementsSaved();
  assert.equal(prop().height_m, 3);
  assert.equal(field.input.value, '3');
});

test('the words by the box say what is scaled and that OBJ holds no unit', () => {
  assert.match(HEIGHT, /as it is turned/);
  assert.match(HEIGHT, /GLB, FBX and OBJ/);
  assert.match(HEIGHT, /OBJ holds no unit/);
});
