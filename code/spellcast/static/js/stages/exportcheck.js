// The Export page's check (export.js): Export all saves what each prop has, an out-of-date bake too, so this names the
// props worth a look, and those it can't save for want of a 3D model, grouped by reason, the worst first. It only reads
// and never holds the saving back. A click on a name goes to that prop in the stage that fixes it. Nothing shows while all is well. The rules are the other stages'
// own (rules.js, bakedoubt.js, modeldoubt.js), and the floor is the hub's to measure (floorcheck.js).

import { h, plural } from '../dom.js';
import { icon } from '../icons.js';
import { skippedStages } from '../shell/stages.js';
import { emit, projectId } from '../store.js';
import { bakeDoubt } from './bakedoubt.js';
import { bakeSettingsChange } from './bakesettings.js';
import { offFloor } from './floorcheck.js';
import { cleanMeshDoubts, mayBeStretched } from './modeldoubt.js';
import { bakeFresh, finishedStage, lodsMissing, meshFresh, retopoFresh, retopoSkipped, tileable } from './rules.js';
import { sharedNames } from './samenames.js';

// The names a group shows before "and N more" (one more name than this is shown rather than cut).
const SHOWN = 3;

/** The prop's bake is out of date, and Export all saves it all the same. */
export const bakeOld = (p) => !tileable(p) && !retopoSkipped(p) && !!p.projection?.glb && !bakeFresh(p);

/** The saving's warnings already name a LOD of the prop that was not saved (the hub's exports.py words it). */
const lodsSaid = (p, warnings) => warnings.some((w) => w.startsWith(`${p.name}: L_`) && /_LOD\d+ \(.*was not saved/.test(w));

/** Where a clean mesh gets baked: Projection, or first Retopo while the clean mesh can't be baked. */
const bakeStage = (p) => (retopoFresh(p) && p.retopo.accepted !== false && p.retopo.stats?.has_uv !== false ? 'projection' : 'retopo');

const baked = (p) => !retopoSkipped(p) && !!p.projection?.glb;
const cleaned = (p) => !retopoSkipped(p) && !!p.retopo?.obj;

// A model of the artist's own with fewer triangles than this is no heavy one: Pixal3D's have more (mesh.js DETAIL_MIN).
const HEAVY_FACES = 50_000;
/** The prop is saved as its 3D model alone, and its size boxes on Retopo ask for a clean mesh. */
const heavyOnly = (p) => ['mesh', 'omnitexture'].includes(finishedStage(p)) && !retopoSkipped(p)
  && !(p.mesh?.imported && p.mesh.stats?.faces < HEAVY_FACES);

// has(prop, {warnings: the saving's own, clean: clean meshes are made here, off: the ids no longer on the floor})
const REASONS = [
  { id: 'old', words: 'Bake out of date', has: bakeOld, stage: bakeStage },
  { id: 'heavy', words: 'Only the heavy 3D model', stage: () => 'retopo', has: (p, { clean }) => clean && heavyOnly(p) },
  {
    id: 'unbaked', words: 'Clean mesh, but no bake', stage: bakeStage,
    has: (p) => !retopoSkipped(p) && !p.projection?.glb && !!p.retopo?.obj,
  },
  {
    id: 'settings', words: 'Texture size or Quality changed since the bake', stage: () => 'projection',
    has: (p) => !!bakeSettingsChange(p),
  },
  {
    id: 'lods', words: 'LODs missing', stage: () => 'projection',
    has: (p, { warnings }) => baked(p) && bakeFresh(p) && lodsMissing(p).length > 0 && !lodsSaid(p, warnings),
  },
  { id: 'doubt', words: 'Baked, but check it', stage: () => 'projection', has: (p) => baked(p) && bakeFresh(p) && !!bakeDoubt(p) },
  {
    // Not for its UVs (without them there is no bake, or an old one: said above). A doubtful bake says nothing of the
    // clean mesh's shape, and more Ray distance mends no hole: such a prop is in both lines.
    id: 'cleaned', words: 'Clean mesh, but check it', stage: () => 'retopo',
    has: (p) => cleaned(p) && cleanMeshDoubts(p).some(({ faults }) => faults.some((id) => id !== 'uv')),
  },
  // (nothing said above mends it, so it is said beside any of them)
  { id: 'model', words: '3D model may be stretched', stage: () => 'mesh', has: (p) => meshFresh(p) && mayBeStretched(p) },
  { id: 'floor', words: 'No longer on the floor', stage: () => 'pivots', has: (p, { off }) => off.has(p.id) },
];

// "project/reason": the lists the artist opened (kept while the page is built anew for another prop)
const open = new Set();

const STAGE_WORDS = { mesh: '3D', retopo: 'Retopo', projection: 'Projection', pivots: 'All Pivots', export: 'Export' };

/**
 * What is worth a look among `boxes` (props) before their saved files are used: [{id, words, props: [{id, name,
 * stage: the one that fixes it}]}], the worst reason first, empty groups left out. No tileable textures, and only props
 * Export all saves, but for the first group: a picture and no 3D model, so nothing to save. warnings: the saving's own,
 * which are not said again. off: the ids of the props no longer on the floor (floorcheck.js). The last groups: props without a real-world height while others have one (its box is on the
 * Export page), and props that share a name (samenames.js).
 */
export function exportCheck(boxes, warnings = [], off = new Set()) {
  const saved = boxes.filter((p) => !tileable(p) && finishedStage(p));
  const about = { warnings, off, clean: !skippedStages().includes('retopo') && saved.some(cleaned) };
  const entry = (stageOf) => (p) => ({ id: p.id, name: p.name, stage: stageOf(p) });
  const groups = REASONS.map(({ id, words, has, stage }) => ({
    id, words, props: saved.filter((p) => has(p, about)).map(entry(stage)),
  }));
  const bare = saved.filter((p) => p.height_m == null);
  // (these have nothing to save, so they are not among `saved`; a picture without a model is easily taken for done)
  groups.unshift({
    id: 'nomodel', words: 'No 3D model yet, so not exported',
    props: boxes.filter((p) => !tileable(p) && !!p.images?.chosen && !finishedStage(p)).map(entry(() => 'mesh')),
  });
  groups.push({
    id: 'height', words: 'No real-world height, unlike the others',
    props: bare.length < saved.length ? bare.map(entry(() => 'export')) : [],
  });
  // (every prop counts, saved or not: the hub numbers the folders over all of them)
  groups.push({
    id: 'names', words: 'Same name, so rename the ones in numbered folders on their tiles',
    props: !saved.length ? [] : sharedNames(boxes).map(({ prop, folder }) => (
      { id: prop.id, name: folder ? `${prop.name} (${folder})` : prop.name, stage: 'export' })),
  });
  return groups.filter((group) => group.props.length);
}

/** The check's box for the Export page's panel: its element, with sync(boxes, warnings). Hidden while all is well. */
export function exportCheckBox() {
  const list = h('ul', { class: 'ex-check-list' });
  const el = h('div', { class: 'ex-check', hidden: true },
    h('div', { class: 'ex-check-title' }, icon('alert'), 'Check these props'), list);
  let last = [[], []];
  let drawn = '';

  function line({ id, words, props }) {
    const key = `${projectId()}/${id}`;
    const all = open.has(key) || props.length <= SHOWN + 1;
    const names = (all ? props : props.slice(0, SHOWN)).flatMap((p, i) => [i ? ', ' : '', h('button', {
      type: 'button', class: 'ex-check-name', title: `Show it in ${STAGE_WORDS[p.stage]}`,
      onclick: () => emit('goto', { stage: p.stage, select: p.id }),
    }, p.name)]);
    const more = all ? null : h('button', {
      type: 'button', class: 'ex-check-more', title: `Show all ${plural(props.length, 'prop')}`,
      onclick: () => {
        open.add(key);
        el.sync(...last);
      },
    }, `and ${props.length - SHOWN} more`);
    return h('li', null, h('b', null, `${words}: `), ...names, more ? ' ' : '', more);
  }

  el.sync = (boxes, warnings = []) => {
    last = [boxes, warnings];
    const groups = exportCheck(boxes, warnings, offFloor(() => el.sync(...last)));
    // Drawn again only when something changed: the page draws itself often, and a redraw loses the keyboard's place.
    const key = JSON.stringify([projectId(), groups, [...open]]);
    if (key === drawn) return;
    drawn = key;
    el.hidden = !groups.length;
    list.replaceChildren(...groups.map(line));
  };
  return el;
}
