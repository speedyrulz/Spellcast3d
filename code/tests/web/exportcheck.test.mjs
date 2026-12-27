// The Export page's check (stages/exportcheck.js): which props it names, under which reason and for which stage, and
// what their tiles say (export.js).
//   node --test code/tests/web/exportcheck.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';

globalThis.addEventListener ??= () => {};
globalThis.document ??= { addEventListener() {}, removeEventListener() {}, createElement: () => ({}) };
const js = new URL('../../spellcast/static/js/', import.meta.url);
const { exportCheck, bakeOld } = await import(new URL('stages/exportcheck.js', js));
const exportView = (await import(new URL('stages/export.js', js))).default;

/** A prop with a 3D model, a clean mesh and a fresh bake; `over` changes its blocks. */
const prop = (name, over = {}) => ({
  id: name, name, images: { settings: {} }, mesh: { glb: 'mesh/mesh.glb' },
  retopo: { obj: 'retopo/2k.obj', method: 'imesh', source: 'mesh/mesh.glb', stats: { has_uv: true }, settings: { method: 'imesh', sizes: [2] }, variants: [{ size: 2, obj: 'retopo/2k.obj', stats: { has_uv: true } }] },
  projection: { glb: 'projection/bake_001/projection.glb', source_mesh: 'mesh/mesh.glb', settings: {}, stats: {} },
  ...over,
});
const bake = (name, projection) => prop(name, { projection: { ...prop(name).projection, ...projection } });
const unbaked = (name, over = {}) => prop(name, { projection: { glb: null, settings: {} }, ...over });
const skipped = (p) => ({ ...p, retopo: { ...p.retopo, settings: { sizes: [] } } });
const withLods = (name, projection = {}) => {
  const p = bake(name, { settings: { lods: true }, ...projection });
  p.retopo.settings.sizes = [2, 1];
  p.retopo.variants.push({ size: 1, obj: 'retopo/1k.obj', stats: { has_uv: true } });
  return p;
};
const said = (groups) => groups.map((g) => [g.id, g.props.map((p) => `${p.name}>${p.stage}`)]);

test('nothing is listed while all is well', () => {
  assert.deepEqual(exportCheck([prop('Barrel'), prop('Lamp', { projection: { glb: 'a.glb', settings: {} } })]), []);
  assert.deepEqual(exportCheck([]), []);
});

test('the reasons come worst first, each prop with the stage that fixes it', () => {
  const boxes = [
    bake('Doubt', { stats: { miss_fraction: 0.02 } }),
    withLods('Lods'),
    unbaked('Plain'),
    bake('Old', { stale: true }),
    // A new 3D model: the clean mesh is out of date too, so Retopo comes first.
    prop('Newmodel', { mesh: { glb: 'mesh/mesh_2.glb' } }),
  ];
  assert.deepEqual(said(exportCheck(boxes)), [
    ['old', ['Old>projection', 'Newmodel>retopo']],
    ['unbaked', ['Plain>projection']],
    ['lods', ['Lods>projection']],
    ['doubt', ['Doubt>projection']],
  ]);
});

test('an out-of-date bake is named once, not for its LODs or its doubt too', () => {
  const p = withLods('Old', { stale: true, stats: { miss_fraction: 0.5 } });
  assert.deepEqual(said(exportCheck([p])), [['old', ['Old>projection']]]);
});

test('skipped retopology, tileable textures and props with nothing to save are not listed', () => {
  const tile = bake('Floor', { stale: true });
  tile.images.settings.tileable = true;
  const boxes = [
    skipped(bake('Skipped', { stale: true })), skipped(unbaked('Skipped2')), tile,
    { id: 'Picture', name: 'Picture', images: { settings: {} }, mesh: {}, retopo: {}, projection: {} },
  ];
  assert.deepEqual(exportCheck(boxes), []);
  assert.equal(bakeOld(boxes[0]), false);
});

test('a LOD the export\'s own warnings name is not said again', () => {
  const boxes = [withLods('My Barrel'), withLods('Crate')];
  const warnings = ['My Barrel: L_My_Barrel_LOD1 (1k vertices) was not saved. It is not baked yet: bake the LODs in the Projection stage.'];
  assert.deepEqual(said(exportCheck(boxes, warnings)), [['lods', ['Crate>projection']]]);
});

test('heights are named only when some props have one and others do not', () => {
  const tall = (name) => ({ ...prop(name), height_m: 1.5 });
  assert.deepEqual(exportCheck([tall('A'), tall('B')]), []);
  assert.deepEqual(said(exportCheck([tall('A'), prop('B'), skipped(prop('C'))])), [['height', ['B>export', 'C>export']]]);
});

test('the tile of an out-of-date bake says so', () => {
  assert.deepEqual(exportView.status(bake('Old', { stale: true })), { state: 'stale', message: 'Its bake is out of date' });
  assert.equal(exportView.status(prop('Fine')), null);
});

// Just enough of the DOM for the box: dom.js builds with createElement, append and addEventListener.
class Node {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.on = {};
    this.dataset = {};
    this.style = {};
  }

  setAttribute(key, value) { this[key] = value; }

  addEventListener(type, fn) { this.on[type] = fn; }

  append(...nodes) { this.children.push(...nodes); }

  replaceChildren(...nodes) { this.children = nodes; }

  get textContent() { return this.children.map((c) => (typeof c === 'string' ? c : c.textContent)).join(''); }

  find(cls) {
    const own = String(this.className || '').split(' ').includes(cls) ? [this] : [];
    return own.concat(this.children.filter((c) => typeof c !== 'string').flatMap((c) => c.find(cls)));
  }
}

test('the box hides while all is well, cuts a long line open on request, and a name goes to its stage', async () => {
  const before = { document: globalThis.document, Node: globalThis.Node };
  globalThis.Node = Node;
  // (icons.js reads its drawing out of a template.)
  globalThis.document = {
    createElement: (tag) => Object.assign(new Node(tag), tag === 'template' ? { content: { firstChild: new Node('svg') } } : {}),
  };
  try {
    const { exportCheckBox } = await import(new URL('stages/exportcheck.js', js));
    const { on } = await import(new URL('store.js', js));
    const box = exportCheckBox();
    box.sync([prop('Fine')]);
    assert.equal(box.hidden, true);

    const four = ['A', 'B', 'C', 'D'].map((n) => unbaked(n));
    box.sync(four);                                  // one more than is shown: no cut for that
    assert.equal(box.hidden, false);
    assert.equal(box.find('ex-check-more').length, 0);

    const many = ['A', 'B', 'C', 'D', 'E'].map((n) => unbaked(n));
    box.sync(many);
    assert.equal(box.find('ex-check-list')[0].textContent, 'Clean mesh, but no bake: A, B, C and 2 more');
    box.find('ex-check-more')[0].on.click();
    assert.equal(box.find('ex-check-list')[0].textContent, 'Clean mesh, but no bake: A, B, C, D, E');

    const went = [];
    const off = on('goto', (to) => went.push(to));
    box.find('ex-check-name')[4].on.click();
    off();
    assert.deepEqual(went, [{ stage: 'projection', select: 'E' }]);
  } finally {
    Object.assign(globalThis, before);
  }
});

test('props that share a name are listed, the ones in a numbered folder with it, for a rename on the tile', () => {
  const named = (id, name, over = {}) => ({ ...prop(name, over), id });
  const listed = (boxes) => exportCheck(boxes).find((g) => g.id === 'names')?.props;
  assert.deepEqual(listed([named('a', 'Crate'), named('b', 'Lamp'), named('c', 'crate')]), [
    { id: 'a', name: 'Crate', stage: 'export' }, { id: 'c', name: 'crate (crate_2)', stage: 'export' }]);
  assert.equal(listed([named('a', 'Crate'), named('b', 'Crate 2')]), undefined);
  // "Crate 2" has lost its folder to the second "Crate".
  assert.deepEqual(listed([named('a', 'Crate'), named('b', 'Crate'), named('c', 'Crate 2')]).map((p) => p.name),
    ['Crate', 'Crate (Crate_2)', 'Crate 2 (Crate_2_2)']);
  // A prop with nothing to save has a folder's name too; with nothing at all to save there is nothing to check.
  const empty = { id: 'e', name: 'Crate', images: { settings: {} }, mesh: {}, retopo: {}, projection: {} };
  assert.deepEqual(listed([empty, named('a', 'Crate')]).map((p) => p.id), ['e', 'a']);
  assert.equal(listed([empty, { ...empty, id: 'f' }]), undefined);
});

test('a clean mesh nobody picked is to be picked first: its missing bake leads to Retopo', () => {
  const p = unbaked('Chair');
  p.retopo.accepted = false;
  assert.deepEqual(said(exportCheck([p])), [['unbaked', ['Chair>retopo']]]);
});
