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
const { store } = await import(new URL('store.js', js));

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

/** A prop with its 3D model alone. */
const heavy = (name, over = {}) => unbaked(name, { retopo: { obj: null, variants: [], settings: { sizes: [2] } }, ...over });
/** `p` with what the tools said of its clean mesh, or (stretched) of its 3D model. */
const meshSaid = (p, stats) => ({ ...p, retopo: { ...p.retopo, accepted: true, stats: { ...p.retopo.stats, ...stats } } });
const stretched = (p) => ({ ...p, mesh: { ...p.mesh, stats: { warning: 'This model may be stretched: the hidden side was hard to guess.' } } });
const HOLES = { warning: 'The clean mesh has holes (12 open edges). Try another Seed.' };

test('only the heavy 3D model: named once others have a clean mesh, and where one is wanted', () => {
  assert.deepEqual(exportCheck([heavy('A'), heavy('B')]), [], 'no clean mesh in the project: nobody asked for one');
  const omni = heavy('Omni', { omnitexture: { glb: 'omnitexture/ot_001/textured.glb', source_mesh: 'mesh/mesh.glb', views: ['front'], settings: { chosen: true } } });
  const own = (name, faces) => heavy(name, { mesh: { glb: 'mesh/imported_001.glb', imported: { materials: [] }, stats: { faces } } });
  const tile = heavy('Floor');
  tile.images = { settings: { tileable: true } };
  const boxes = [prop('Fine'), heavy('A'), omni, skipped(heavy('Skipped')), tile, own('Light', 4_000), own('Scan', 2_000_000)];
  assert.deepEqual(said(exportCheck(boxes)), [['heavy', ['A>retopo', 'Omni>retopo', 'Scan>retopo']]]);
  assert.deepEqual(exportCheck([skipped(prop('Skipped')), heavy('A')]), [], 'a clean mesh that is not saved is none');
  store.settings = { skip_stages: ['retopo'] };
  try {
    assert.deepEqual(exportCheck(boxes), [], 'Retopo skipped in the header');
  } finally {
    store.settings = null;
  }
});

test('a doubtful clean mesh and a stretched 3D model are named, each cause once: a doubtful bake says nothing of the mesh under it', () => {
  const missed = { stats: { miss_fraction: 0.02 } };
  const boxes = [
    meshSaid(prop('Holes'), HOLES),
    meshSaid(prop('Notes'), { warning: 'TriFlow kept 9,000 vertices, more than the 2,000 asked for: fewer would lose too much of this shape.' }),
    meshSaid(bake('Bake', missed), HOLES),                       // two things to mend, in two stages
    meshSaid(bake('Bare', { stats: { untextured_triangles: 3 } }), { has_uv: false }),     // (one: the UVs)
    meshSaid(unbaked('NoUv'), { has_uv: false }),                // that is why it has no bake
    meshSaid(unbaked('Both'), { ...HOLES, has_uv: false }),
    skipped(meshSaid(prop('Skipped'), HOLES)),
    stretched(meshSaid(prop('Stretched'), HOLES)),
    stretched(heavy('Alone')),
    stretched({ ...prop('Older'), images: { chosen: 'images/0002.png', settings: {} }, mesh: { glb: 'mesh/mesh.glb', source: 'images/0001.png' } }),
  ];
  assert.deepEqual(said(exportCheck(boxes)), [
    ['heavy', ['Alone>retopo']],
    ['unbaked', ['NoUv>retopo', 'Both>retopo']],
    ['doubt', ['Bake>projection', 'Bare>projection']],
    ['cleaned', ['Holes>retopo', 'Bake>retopo', 'Both>retopo', 'Stretched>retopo']],
    ['model', ['Stretched>mesh', 'Alone>mesh']],
  ]);
});

test('the props the hub found off the floor go to All Pivots', () => {
  assert.deepEqual(said(exportCheck([prop('A'), prop('B')], [], new Set(['B', 'gone']))), [['floor', ['B>pivots']]]);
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

/** `run` on a page the box can be built on. */
async function onPage(run) {
  const before = { document: globalThis.document, Node: globalThis.Node };
  globalThis.Node = Node;
  // (icons.js reads its drawing out of a template.)
  globalThis.document = {
    createElement: (tag) => Object.assign(new Node(tag), tag === 'template' ? { content: { firstChild: new Node('svg') } } : {}),
  };
  try {
    await run();
  } finally {
    Object.assign(globalThis, before);
  }
}

test('the floor is measured by the hub once for each state of the models, however often the page is drawn', () => onPage(async () => {
  const { exportCheckBox } = await import(new URL('stages/exportcheck.js', js));
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
  const asked = [];
  let answer = { props: ['B'] };
  let status = 200;
  const { fetch } = globalThis;
  globalThis.fetch = async (path) => {
    asked.push(path);
    return { status, ok: status < 400, text: async () => JSON.stringify(answer) };
  };
  try {
    const at = { move: [0, 0.5, 0], turn: [0, 0, 0, 1] };
    const standing = (name) => ({ ...prop(name), placement: at });
    const props = [standing('A'), standing('B'), prop('C')];
    store.project = { id: 'Props', props };
    const box = exportCheckBox();
    const draw = async () => { box.sync(props); box.sync(props); await settle(); box.sync(props); };
    const lines = () => (box.hidden ? '' : box.find('ex-check-list')[0].textContent);

    await draw();
    assert.deepEqual([asked, lines()], [[], ''], 'no prop was placed by the button: nothing is asked');

    store.project.stood = { A: { before: null, after: at }, B: { before: null, after: at } };
    await draw();
    assert.deepEqual([asked, lines()], [['/api/projects/Props/floor/off'], 'No longer on the floor: B']);
    // The page built anew for another prop: it knows already.
    const other = exportCheckBox();
    other.sync(props);
    await settle();
    assert.deepEqual([asked.length, other.find('ex-check-list')[0].textContent], [1, 'No longer on the floor: B']);

    // A new bake: measured again. No answer: no line, and no storm of questions.
    props[0].projection = { ...props[0].projection, glb: 'projection/bake_002/projection.glb' };
    status = 500;
    answer = { detail: 'no' };
    await draw();
    await draw();
    assert.deepEqual([asked.length, lines()], [2, '']);

    // The brushes on a 3D model: another shape at the same address. Its stamp counts, once each, and gone too.
    status = 200;
    answer = { props: ['Brushed'] };
    const brushed = { ...heavy('Brushed'), placement: at };
    props.push(brushed);
    store.project.stood.Brushed = { before: null, after: at };
    await draw();
    assert.equal(asked.length, 3);
    brushed.mesh = { ...brushed.mesh, sculpted: 5 };
    answer = { props: [] };
    await draw();
    assert.deepEqual([asked.length, lines().includes('No longer on the floor')], [4, false]);
    brushed.mesh = { ...brushed.mesh, sculpted: 6 };
    answer = { props: ['Brushed'] };
    await draw();
    assert.deepEqual([asked.length, lines().includes('No longer on the floor: Brushed')], [5, true]);
    props.pop();

    // Placed by hand since: neither is the button's any more.
    props[0].placement = props[1].placement = { move: [0, 1, 0], turn: [0, 0, 0, 1] };
    await draw();
    assert.deepEqual([asked.length, lines()], [5, '']);
  } finally {
    globalThis.fetch = fetch;
    store.project = null;
  }
}));

test('the box hides while all is well, cuts a long line open on request, and a name goes to its stage', () => onPage(async () => {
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
}));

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
