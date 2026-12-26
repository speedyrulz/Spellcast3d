// The warning mark of a doubtful bake (stages/bakedoubt.js, projection.js status, shell/proplist.js): which saved
// numbers mark a prop's tile, what it says, and that the prop stays done. A stand-in page.
//   node --test code/tests/web/bakedoubt.test.mjs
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
    this.offsetWidth = this.offsetHeight = 0;
  }

  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  removeEventListener() {}
  fire(type) { for (const fn of this.listeners[type] || []) fn({ target: this }); }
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
  all(pick) { return [...(pick(this) ? [this] : []), ...this.children.flatMap((c) => (c instanceof FakeEl ? c.all(pick) : []))]; }
  byClass(name) { return this.all((e) => e.classList.contains(name)); }
}
class FakeTemplate extends FakeEl {
  set innerHTML(html) { this.html = html; }
  get content() { return { firstChild: Object.assign(new FakeEl('svg'), { drawing: this.html }) }; }
}
globalThis.Node = FakeNode;
globalThis.addEventListener = () => {};
globalThis.MutationObserver = class { observe() {} };     // (the tooltips' switch watches the page's titles)
globalThis.innerWidth = 1280;
globalThis.innerHeight = 800;
const body = new FakeEl('body');
globalThis.document = {
  addEventListener() {}, removeEventListener() {}, hidden: false, activeElement: null, documentElement: { dataset: {} },
  body,
  querySelector: () => null,
  getElementById: () => new FakeEl('div'),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (ns, tag) => new FakeEl(tag),
};

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { bakeDoubt, MISS_WARNING } = await load('stages/bakedoubt.js');
const { default: PROJECTION } = await load('stages/projection.js');
const { store } = await load('store.js');
const { icon } = await load('icons.js');
const { createPropList } = await load('shell/proplist.js');
const { setTooltips } = await load('shell/tooltips.js');

// ---- a prop with its bake, and LODs when asked for ----

const BAKE = 'projection/bake_001/projection.glb';
const obj = (size) => `retopo/${size}k/retopo.obj`;
const GOOD = { miss_fraction: 0.001, untextured_triangles: 0, warnings: [] };

/** A baked prop; stats: its bake's; lods: {size: stats} of the LODs baked beside it (none: LODs off). */
function prop(stats = GOOD, lods = null, id = 'p_1') {
  const sizes = [22, 4, 2];
  return {
    id, name: 'Barrel', images: { chosen: 'images/0001.png', candidates: ['images/0001.png'], views: [] },
    mesh: { glb: 'mesh/mesh.glb', settings: {} }, omnitexture: { settings: {} },
    retopo: {
      obj: obj(22), source: 'mesh/mesh.glb', method: 'triflow', accepted: true, stats: { has_uv: true },
      variants: sizes.map((size) => ({ size, obj: obj(size), stats: { has_uv: true } })), settings: { method: 'triflow', sizes },
    },
    projection: {
      settings: { lods: !!lods }, glb: BAKE, source_mesh: 'mesh/mesh.glb', source_retopo: obj(22), stale: false, maps: [],
      stats,
      lods: Object.entries(lods || {}).map(([size, s]) => ({
        size: Number(size), of: BAKE, source_retopo: obj(Number(size)), glb: `projection/lods/${size}k/bake_001/projection.glb`,
        fbx: null, obj: null, maps: [], stats: s,
      })),
    },
  };
}

// ---- which bakes are doubtful ----

test('the limit is the baker\'s own', async () => {
  const bake = await readFile(new URL('../../spellcast/launchers/spellbake/bake.py', import.meta.url), 'utf8');
  assert.equal(MISS_WARNING, Number(/^MISS_WARNING = ([\d.]+)/m.exec(bake)[1]));
});

test('missed spots above the limit and triangles without UVs are doubtful; nothing else is', () => {
  assert.equal(bakeDoubt(prop()), '');
  assert.equal(bakeDoubt(prop({ ...GOOD, miss_fraction: MISS_WARNING })), '', 'at the limit the baker says nothing either');
  assert.equal(bakeDoubt(prop({ ...GOOD, warnings: ['The height map was left out.'], dropped_triangles: 3, uv_degenerate_triangles: 2 })), '',
    'the baker\'s other notes mark nothing');
  for (const old of [{}, null, undefined, { seconds: 3 }]) assert.equal(bakeDoubt(prop(old)), '', 'saved without the numbers');
  assert.equal(bakeDoubt({ ...prop(), projection: { glb: null, stats: { miss_fraction: 0.5 } } }), '', 'not baked');
  assert.equal(bakeDoubt(prop({ ...GOOD, miss_fraction: 0.023 })),
    'Baked, but check it. 2.3 % of the texture was missed. If the spots show, raise Ray distance and bake again.');
  assert.equal(bakeDoubt(prop({ ...GOOD, untextured_triangles: 12 })),
    'Baked, but check it. 12 triangles have no UVs and got no texture. To fix the UVs, run Retopo again, then bake.');
  assert.match(bakeDoubt(prop({ ...GOOD, untextured_triangles: 1 })), / 1 triangle has no UVs /);
});

test('a LOD with missed spots marks its prop and is named; one that does not count does not', () => {
  const bad = { miss_fraction: 0.012 };
  assert.equal(bakeDoubt(prop(GOOD, { 4: GOOD, 2: bad })),
    'Baked, but check it. LOD2: 1.2 % of the texture was missed. If the spots show, raise Ray distance and bake again.');
  assert.match(bakeDoubt(prop({ miss_fraction: 0.02 }, { 4: bad, 2: GOOD })),
    /LOD0: 2\.0 % of the texture was missed\. LOD1: 1\.2 % of the texture was missed\. If/);
  const off = prop(GOOD, { 4: bad, 2: GOOD });
  off.projection.settings.lods = false;
  assert.equal(bakeDoubt(off), '', 'LODs switched off: neither shown nor saved');
  const older = prop(GOOD, { 4: bad, 2: GOOD });
  older.projection.lods.find((lod) => lod.size === 4).of = 'projection/bake_000/projection.glb';
  assert.equal(bakeDoubt(older), '', 'a LOD of an earlier bake');
});

// ---- the stage and the tile ----

test('a doubtful prop stays done, with the reason; a stale or unfinished one says what it said before', () => {
  store.jobs = [];
  store.jobErrors = {};
  const bad = { miss_fraction: 0.023 };
  assert.deepEqual(PROJECTION.status(prop()), { state: 'done', message: 'Has its baked textures' });
  assert.deepEqual(PROJECTION.status(prop(bad)), { state: 'done', message: bakeDoubt(prop(bad)), warning: true });
  const stale = prop(bad);
  stale.projection.stale = true;
  assert.equal(PROJECTION.status(stale).state, 'stale');
  const lacking = prop(bad, { 4: GOOD });
  assert.deepEqual(PROJECTION.status(lacking), { state: 'idle', message: 'Its LODs are not baked yet' });
});

/** What the page's quick tip says while the pointer is on `tile`. */
function hover(tile) {
  tile.fire('mouseenter');
  const said = body.byClass('tip-pop').map((t) => t.textContent);
  tile.fire('mouseleave');
  return said;
}

test('the tile wears a warning triangle in the check\'s place, and says why on hover and to a screen reader', () => {
  const props = [prop(), prop({ miss_fraction: 0.023 }, null, 'p_2')];
  const list = createPropList({ select() {} });
  const render = () => list.render({ selectedId: null, stageId: 'projection', project: { id: 'Props' }, boxes: props }, PROJECTION);
  render();
  const [good, bad] = ['p_1', 'p_2'].map((id) => list.tile(id));
  const badge = (tile) => tile.byClass('tile-badge')[0].children[0].drawing;
  assert.deepEqual([good.dataset.badge, bad.dataset.badge], ['done', 'doubt']);
  assert.deepEqual([good, bad].map((t) => t.classList.contains('st-done')), [true, true], 'both are done');
  assert.equal(badge(good), icon('check').drawing);
  assert.equal(badge(bad), icon('alert').drawing);
  const why = 'Barrel · Baked, but check it. 2.3 % of the texture was missed. If the spots show, raise Ray distance and bake again.';
  assert.equal(bad.getAttribute('aria-label'), why);
  assert.deepEqual(hover(bad), [why]);
  assert.deepEqual(hover(good), [], 'a plain done tile has no tooltip, as before');

  // Baked again without missed spots: the check is back.
  props[1].projection.stats = GOOD;
  render();
  assert.deepEqual([bad.dataset.badge, bad.getAttribute('aria-label')], ['done', 'Barrel · Has its baked textures']);
  assert.deepEqual(hover(bad), []);
});

test('with tooltips turned off the warning still says why; a plain tip does not show', () => {
  const stale = prop(GOOD, null, 'p_2');
  stale.projection.stale = true;
  const list = createPropList({ select() {} });
  list.render({ selectedId: null, stageId: 'projection', project: { id: 'Props' }, boxes: [prop({ miss_fraction: 0.023 }), stale] }, PROJECTION);
  const [bad, plain] = ['p_1', 'p_2'].map((id) => list.tile(id));
  const why = bad.getAttribute('aria-label');
  assert.match(why, /2\.3 % of the texture was missed/);
  assert.deepEqual([hover(bad), hover(plain)], [[why], [plain.getAttribute('aria-label')]], 'both, with tooltips on');
  setTooltips(false);
  try {
    assert.deepEqual([hover(bad), hover(plain)], [[why], []]);
  } finally {
    setTooltips(true);
  }
});
