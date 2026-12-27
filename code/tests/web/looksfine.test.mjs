// "Looks fine" (stages/looksfine.js): a doubt ticked off no longer marks its prop's tile or is listed before an export,
// by the same functions, until its result is another one or a doubt nobody ticked is there. The hub's side:
// tests/test_looks_fine.py.
//   node --test code/tests/web/looksfine.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';

globalThis.addEventListener ??= () => {};
globalThis.document ??= { addEventListener() {}, removeEventListener() {}, createElement: () => ({}) };
const js = new URL('../../spellcast/static/js/', import.meta.url);
const { bakeDoubt, bakeFound } = await import(new URL('stages/bakedoubt.js', js));
const { cleanMeshDoubts, cleanMeshTicks, mayBeStretched, meshTicks } = await import(new URL('stages/modeldoubt.js', js));
const { exportCheck } = await import(new URL('stages/exportcheck.js', js));

const prop = () => ({
  id: 'p', name: 'Barrel', images: { settings: {} },
  mesh: { glb: 'mesh/mesh.glb', stats: { seconds: 41.2, warning: 'This model may be stretched: check it.' } },
  retopo: { obj: 'retopo/2k.obj', method: 'imesh', accepted: true, source: 'mesh/mesh.glb', settings: { method: 'imesh', sizes: [2, 1] },
    stats: { has_uv: true, boundary_edges: 0.1 },
    variants: [{ size: 2, obj: 'retopo/2k.obj', stats: { has_uv: true, boundary_edges: 0.1 } }, { size: 1, obj: 'retopo/1k.obj', stats: { has_uv: true } }] },
  projection: { glb: 'projection/bake_001/projection.glb', source_mesh: 'mesh/mesh.glb', source_retopo: 'retopo/2k.obj', settings: {},
    stats: { miss_fraction: 0.02, seconds: 9.1 }, lods: [] },
});
const ticks = (found) => Object.fromEntries(found.map(({ id, of }) => [id, of]));
const tickAll = (p) => ({ ...p, looks_fine: { mesh: ticks(meshTicks(p)), retopo: ticks(cleanMeshTicks(p)), projection: ticks(bakeFound(p).ticks) } });
const marked = (p) => [mayBeStretched(p), cleanMeshDoubts(p).length > 0, !!bakeDoubt(p)];
const listed = (p) => exportCheck([p]).map((g) => g.id).filter((id) => ['doubt', 'cleaned', 'model'].includes(id));

test('a ticked doubt marks nothing and is not listed before an export; taken back, it is', () => {
  const p = prop();
  assert.deepEqual(marked(p), [true, true, true]);
  assert.deepEqual(listed(p), ['doubt', 'cleaned', 'model']);
  const fine = tickAll(p);
  assert.deepEqual(marked(fine), [false, false, false]);
  assert.deepEqual(listed(fine), []);
  assert.match(bakeFound(fine).words, /Baked, but check it/);      // (the panel still says it)
  assert.deepEqual(marked({ ...fine, looks_fine: {} }), [true, true, true]);
});

test('a tick is for the result as it was: another one with the same doubt counts again', () => {
  const fine = tickAll(prop());
  const again = { ...fine, mesh: { ...fine.mesh, stats: { ...fine.mesh.stats, seconds: 40.9 } } };
  assert.equal(mayBeStretched(again), true);
  const rebaked = { ...fine, projection: { ...fine.projection, glb: 'projection/bake_002/projection.glb' } };
  assert.ok(bakeDoubt(rebaked));
  const remade = { ...fine, retopo: { ...fine.retopo, stats: { has_uv: true, boundary_edges: 0.11 } } };
  assert.equal(cleanMeshDoubts(remade).length, 1);
});

test('a doubt nobody ticked counts, with the others', () => {
  const fine = tickAll(prop());
  const more = { ...fine, retopo: { ...fine.retopo, stats: { has_uv: false, boundary_edges: 0.1 } } };
  assert.deepEqual(cleanMeshDoubts(more)[0].faults, ['holes', 'uv']);
  // LODs with doubts of their own count again; LODs with none leave the tick alone.
  const lods = (stats) => ({ ...fine, projection: { ...fine.projection, settings: { lods: true },
    lods: [{ of: fine.projection.glb, size: 1, source_retopo: 'retopo/1k.obj', stats }] } });
  assert.equal(bakeDoubt(lods({ miss_fraction: 0 })), '');
  assert.match(bakeDoubt(lods({ untextured_triangles: 3 })), /LOD1: 3 triangles have no UVs/);
});

test('nothing can be ticked off while no clean mesh is picked', () => {
  const p = prop();
  p.retopo.accepted = false;
  assert.deepEqual(cleanMeshTicks(p), []);
  // A clean mesh without UVs can't be baked however it looks.
  assert.deepEqual(cleanMeshTicks({ ...prop(), retopo: { ...prop().retopo, stats: { has_uv: false, boundary_edges: 0.1 } } }), []);
  p.looks_fine = { retopo: {} };
  assert.equal(cleanMeshDoubts(p).length, 1);
});
