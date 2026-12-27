// The warning marks of doubtful 3D models and clean meshes (stages/modeldoubt.js; mesh.js and retopo.js status;
// shell/proplist.js; the Export page's check is in exportcheck.test.mjs): what marks a prop's tile, what it says, and
// that the page's words and limits are the tools' own. A stand-in page.
//   node --test code/tests/web/modeldoubt.test.mjs
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

// ---- a page, as far as the props list uses one ----

class FakeNode {}
class FakeEl extends FakeNode {
  constructor(tag) {
    super();
    Object.assign(this, { tagName: tag.toUpperCase(), children: [], attrs: {}, className: '', dataset: {}, listeners: {}, hidden: false, parentNode: null });
    this.style = { setProperty() {} };
  }

  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  removeEventListener() {}
  remove() {
    const siblings = this.parentNode?.children;
    if (siblings) siblings.splice(siblings.indexOf(this), 1);
    this.parentNode = null;
  }

  replaceWith(node) {
    const parent = this.parentNode;
    if (!parent) return;
    node.remove?.();
    parent.children.splice(parent.children.indexOf(this), 1, node);
    node.parentNode = parent;
    this.parentNode = null;
  }

  append(...nodes) {
    for (const n of nodes) {
      if (n instanceof FakeEl) { n.remove(); n.parentNode = this; }
      this.children.push(n);
    }
  }

  replaceChildren(...nodes) {
    for (const old of this.children) if (old instanceof FakeEl) old.parentNode = null;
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

  animate() { return { finished: Promise.resolve(), cancel() {} }; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; }
}
class FakeTemplate extends FakeEl {
  set innerHTML(html) { this.html = html; }
  get content() { return { firstChild: Object.assign(new FakeEl('svg'), { drawing: this.html }) }; }
}
globalThis.Node = FakeNode;
globalThis.addEventListener = () => {};
globalThis.document = {
  addEventListener() {}, removeEventListener() {}, hidden: false, activeElement: null, documentElement: { dataset: {} },
  body: new FakeEl('body'),
  querySelector: () => null,
  getElementById: () => new FakeEl('div'),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (ns, tag) => new FakeEl(tag),
};

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { LIMITS, cleanMeshDoubts, mayBeStretched } = await load('stages/modeldoubt.js');
const { default: MESH } = await load('stages/mesh.js');
const { default: RETOPO } = await load('stages/retopo.js');
const { store } = await load('store.js');
const { createPropList } = await load('shell/proplist.js');
store.jobs = [];
store.jobErrors = {};

// ---- the tools' own sentences, read from their Python files ----

const python = (path) => readFile(new URL(`../../spellcast/${path}`, import.meta.url), 'utf8');
const [guard, glb, pixal3d, lato2, triflow] = await Promise.all(['launchers/pixal3d_guard.py', 'launchers/pixal3d_glb.py',
  'adapters/pixal3d.py', 'launchers/lato2_server.py', 'launchers/triflow_server.py'].map(python));

/** The sentence `name` in a Python source (one string, or several in brackets), as the artist gets it. */
function sentence(source, name) {
  const [, strings] = new RegExp(`^${name} = \\(?((?:\\s*"[^"\\n]*")+)`, 'm').exec(source) || assert.fail(`${name} is gone`);
  return [...strings.matchAll(/"([^"]*)"/g)].map((m) => m[1]).join('')
    .replace(/\{\w+:\.0%\}/g, '7%').replace(/\{\w+:,\}/g, '1,234');
}
const number = (source, name) => Number(new RegExp(`^${name} = ([\\d.]+)`, 'm').exec(source)[1]);

/** A prop with a 3D model (its stats) and clean meshes: {size: stats}; picked: the size it uses, picked. */
function prop(model = {}, meshes = {}, picked = null, id = 'p_1') {
  const variants = Object.entries(meshes).map(([size, stats]) => ({
    size: Number(size), obj: `retopo/${size}k/retopo.obj`, stats: { has_uv: true, warning: null, ...stats },
  }));
  const used = variants.find((v) => v.size === picked) || variants[0];
  return {
    id, name: 'Barrel', images: { chosen: 'images/0001.png', candidates: ['images/0001.png'], views: [] },
    mesh: { glb: 'mesh/mesh.glb', source: 'images/0001.png', stats: { warning: null, ...model }, settings: {} },
    retopo: {
      obj: used?.obj ?? null, stats: used?.stats, source: 'mesh/mesh.glb', method: 'lato2', accepted: picked !== null, stale: false,
      variants, settings: { method: 'lato2', sizes: variants.map((v) => v.size) },
    },
    projection: { glb: null, settings: {} }, omnitexture: { settings: {} },
  };
}
const faults = (stats) => cleanMeshDoubts(prop({}, { 2: stats }, 2)).flatMap((doubt) => doubt.faults);

// ---- the words and the limits ----

test('every sentence the retopology tools warn with is known here: a fault marks the prop, a harmless one does not', () => {
  const marks = {
    LATO2: { HOLES: 'holes', INWARD: 'folded', MISSING: 'missing', SHORT: null },
    TRIFLOW: { HOLES: 'holes', OPEN_INPUT: 'holes', FLIPPED: 'inward', OFF_FRAME: 'offset', OVER: null },
  };
  const says = (body, pattern) => [...new Set([...body.matchAll(pattern)].map((m) => m[1]))].sort();
  // (one more in a launcher, or one less, is to be looked at here)
  assert.deepEqual(says(lato2, /warnings\.append\(([A-Z_]+)/g), Object.keys(marks.LATO2).sort());
  const warns = triflow.slice(triflow.indexOf('def warnings_for('), triflow.indexOf('def note_for('));
  assert.deepEqual(says(warns, /\b([A-Z][A-Z_]+)(?=\.format|\))/g), Object.keys(marks.TRIFLOW).sort());
  for (const [source, sentences] of [[lato2, marks.LATO2], [triflow, marks.TRIFLOW]]) {
    for (const [name, fault] of Object.entries(sentences)) {
      assert.deepEqual(faults({ warning: sentence(source, name) }), fault ? [fault] : [], name);
    }
    const all = Object.keys(sentences).map((name) => sentence(source, name)).join(' ');
    assert.deepEqual(faults({ warning: all }).sort(), [...new Set(Object.values(sentences).filter(Boolean))].sort(), 'all of them, as the hub joins them');
  }
  // Holes no more than the 3D model's own, and fewer vertices than asked, are a note: no warning at all.
  assert.deepEqual(faults({ note: `${sentence(triflow, 'OPEN_LIKE_INPUT')} ${sentence(triflow, 'UNDER')}`, watertight: false }), []);
});

test('LATO.2\'s saved numbers count from its own limits on; what is not a number counts for nothing', () => {
  assert.deepEqual(LIMITS, { boundary_edges: number(lato2, 'HOLES_LIMIT'), outward: number(lato2, 'INWARD_LIMIT'),
    missing: number(lato2, 'MISSING_LIMIT') });
  assert.deepEqual(faults({ ...LIMITS }), [], 'at its limits LATO.2 says nothing either');
  assert.deepEqual(faults({ boundary_edges: 0.021, outward: 0.89, missing: 0.051 }), ['missing', 'holes', 'folded']);
  assert.deepEqual(faults({ boundary_edges: 0.001, outward: 0.999, missing: 0, non_manifold_edges: 0.1 }), []);
  assert.deepEqual(faults({ boundary_edges: null, outward: null, missing: null, warning: 3 }), []);
  assert.deepEqual(faults({ has_uv: false }), ['uv']);
  assert.deepEqual(faults({ has_uv: undefined }), [], 'saved without it');
});

test('a 3D model is marked for being stretched alone, not for how it was made', () => {
  const stretched = sentence(guard, 'STREAK_WARNING');
  const harmless = [sentence(pixal3d, 'FRONT_ONLY'), sentence(pixal3d, 'MADE_SLOWLY'), sentence(glb, 'UNHELD_WARNING'), sentence(glb, 'DETAIL_MISSING')];
  assert.equal(mayBeStretched(prop({ warning: stretched })), true);
  assert.equal(mayBeStretched(prop({ warning: `${harmless[0]} ${stretched} ${harmless[1]}` })), true);
  assert.equal(mayBeStretched(prop({ warning: harmless.join(' ') })), false);
  for (const stats of [undefined, null, {}, { warning: null }]) assert.equal(mayBeStretched({ mesh: { glb: 'mesh/mesh.glb', stats } }), false);
  assert.equal(mayBeStretched({ mesh: { glb: null, stats: { warning: stretched } } }), false);
});

// ---- the stages ----

const STRETCHED = { warning: sentence(guard, 'STREAK_WARNING') };

test('3D: a stretched model stays done, with the reason; an out-of-date one says that alone', () => {
  assert.deepEqual(MESH.status(prop()), { state: 'done', message: 'Has its 3D model' });
  assert.deepEqual(MESH.status(prop(STRETCHED)),
    { state: 'done', message: 'Has its 3D model, but check its hidden side: it may be stretched', warning: true });
  const old = prop(STRETCHED);
  old.images.chosen = 'images/0002.png';
  assert.deepEqual([MESH.status(old).state, MESH.status(old).warning], ['stale', undefined]);
});

test('Retopo: the clean mesh picked is judged; with none picked, each of the sizes', () => {
  const holes = { boundary_edges: 0.09 };
  const bad = { boundary_edges: 0.09, outward: 0.5, has_uv: false };
  assert.deepEqual(RETOPO.status(prop({}, { 4: {} }, 4)), { state: 'done', message: 'Clean mesh of 4k picked' });
  assert.deepEqual(RETOPO.status(prop({}, { 4: holes }, 4)),
    { state: 'done', message: 'Clean mesh of 4k picked, but check it: it has holes', warning: true });
  assert.equal(RETOPO.status(prop({}, { 4: bad }, 4)).message,
    'Clean mesh of 4k picked, but check it: it has holes, folds over in places and has no UVs, so it can’t be baked');
  assert.equal(RETOPO.status(prop({}, { 4: {}, 1: holes }, 4)).warning, undefined, 'another size than the one picked');
  assert.deepEqual(RETOPO.status(prop({}, { 4: {}, 1: {} })), { state: 'review', message: 'Ready to pick: click a size under the model' });
  assert.deepEqual(RETOPO.status(prop({}, { 4: holes, 2: {}, 1: { has_uv: false } })), { state: 'review', warning: true,
    message: 'Ready to pick: click a size under the model. Check first: 1k has no UVs, so it can’t be baked; 4k has holes' });
  const old = prop({}, { 4: holes }, 4);
  old.retopo.stale = true;
  assert.deepEqual([RETOPO.status(old).state, RETOPO.status(old).warning], ['stale', undefined], 'made again anyway');
  // Saved before a prop had several clean meshes: its one mesh, whose size is not known.
  const before = prop({}, { 4: holes });
  before.retopo.variants = [];
  assert.match(RETOPO.status(before).message, /\. Check first: it has holes$/);
});

test('the tiles wear the warning triangle in place of the check, and of the dot of a prop to pick', () => {
  const holes = { boundary_edges: 0.09 };
  const boxes = [prop({}, { 4: {} }, 4, 'fine'), prop({}, { 4: holes }, 4, 'picked'), prop({}, { 4: holes, 1: {} }, null, 'open'),
    prop({}, { 4: {}, 1: {} }, null, 'choose')];
  const list = createPropList({ select() {} });
  list.render({ selectedId: null, stageId: 'retopo', project: { id: 'Props' }, boxes }, RETOPO);
  assert.deepEqual(boxes.map(({ id }) => list.tile(id).dataset.badge), ['done', 'doubt', 'doubt', 'review']);
  assert.equal(list.tile('open').classList.contains('st-review'), true, 'it still waits for its pick');
  assert.match(list.tile('picked').getAttribute('aria-label'), /it has holes$/);
});
