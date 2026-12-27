// "Made for": which files the project's models are saved as - All formats, Unreal, Unity, Godot or Blender - and under
// it "Add collision": whether an engine gets convex parts for its physics with them, and "Also save the high poly":
// whether Export all saves H_ files of baked props (project.export {engine, collision, high}; the hub's engines.py). The one choice of Projection, All Pivots and Export, and the words that say what
// each saves (the save buttons' tooltips too: preview.js). It is a choice of the saving alone: no prop changes and no
// new bake is needed. A new pick is shown at once (actions.js setEngine, setCollision).

import { h } from '../dom.js';
import { rowField, toggle } from '../controls.js';
import { store } from '../store.js';
import { setCollision, setEngine, setHigh } from '../actions.js';
import { retopoSkipped } from './rules.js';

// value: the hub's name of the engine (null: none); saves: what Export all saves of each model then; models: the same
// of a prop's files, after "each".
const GLB = { saves: 'GLB with its maps inside (a height map does not fit in a GLB)', models: 'as one .glb' };
const FBX = 'as .fbx with its maps as PNG beside it';
export const CHOICES = [
  {
    value: null, label: 'All formats', saves: 'GLB, FBX and OBJ, with all maps',
    models: 'as .glb, .fbx and .obj with their maps',
  },
  { value: 'unreal', label: 'Unreal', saves: 'FBX with DirectX normals and loose maps', models: FBX },
  { value: 'unity', label: 'Unity', saves: 'FBX with OpenGL normals and loose maps', models: FBX },
  { value: 'godot', label: 'Godot', ...GLB },
  { value: 'blender', label: 'Blender', ...GLB },
];
// The engines that read FBX: the direction of normal map their FBX and OBJ get, whatever a bake was made for.
const NORMALS = { unreal: 'DirectX', unity: 'OpenGL' };

// The engines that can be given collision, and the format that carries it (the hub's engines.COLLISION).
const COLLISION = { unreal: 'fbx', unity: 'fbx', godot: 'glb' };
// Where their parts go, as the switch says it (short: it stands in a small panel) and as the carrying format's save
// button does.
const PARTS = {
  unreal: ['Inside the .fbx, used by itself on import.', 'inside, as UCX_ parts'],
  unity: ['As <name>_collision.fbx, for Mesh Colliders with Convex on.', 'as a second file, <name>_collision.fbx'],
  godot: ['Inside the .glb, used by itself on import.', 'inside'],
};
// The switch's tooltip: what it is, and which file gets it.
const ABOUT = 'Simple shapes that a game engine uses for collision, up to 8 for each prop; small holes are closed. They '
  + 'go with the low poly, or with the high poly of a prop that has no bake.';

/** The engine the open project is made for, or null (all formats). */
export const engineOf = () => store.project?.export?.engine ?? null;
/** Whether the open project is saved with collision: switched on, and for an engine that takes it. */
export const collisionOf = () => store.project?.export?.collision === true && !!COLLISION[engineOf()];
/** Whether Export all saves the high poly of a baked prop too: on unless switched off. */
export const highOf = () => store.project?.export?.high !== false;
const HIGH_ABOUT = 'Off: Export all saves no H_ files (the high poly, the detailed 3D model) for a prop whose baked low '
  + 'poly it saves. A prop without a bake still gets them. Older H_ files are not deleted.';
/**
 * Whether a save button of `prop` (stage: "mesh", "high" or "projection") saves its model with collision: the low poly
 * does, the high poly only where Export all saves no bake of the prop (the hub's exports.Exporter._for_high).
 */
export const savedWithCollision = (stage, prop) => collisionOf() && !!prop
  && (stage === 'projection' || retopoSkipped(prop) || !prop.projection?.glb);
/** Its entry of CHOICES. */
export const choiceOf = (engine) => CHOICES.find((c) => c.value === engine) || CHOICES[0];

/**
 * A save button's tooltip (.glb, .fbx, .obj), which all save their own format whatever the engine is. collision: what
 * is saved gets it (savedWithCollision), in the one format that carries it for the engine.
 */
export function saveTitle(format, engine, collision = false) {
  const parts = collision && COLLISION[engine] === format ? ` With collision ${PARTS[engine][1]}.` : '';
  return formatTitle(format, engine) + parts;
}

function formatTitle(format, engine) {
  const normals = NORMALS[engine];
  if (format === 'glb') return 'One file with the textures inside, for Blender, Godot and the web.';
  if (format === 'fbx') {
    return normals
      ? `For ${choiceOf(engine).label}: ${normals} normals, the textures inside, and the maps as PNG next to it.`
      : 'For Unity, Unreal, 3ds Max and Maya, with the textures inside.';
  }
  return 'With its .mtl and the texture maps as PNG next to it, for any other program.'
    + (normals ? ` ${normals} normals, as the project is made for ${choiceOf(engine).label}.` : '');
}

/** What Projection says under "Normal map for" while an engine is picked, else ''. */
export function normalNote(engine) {
  if (!engine) return '';
  const { label } = choiceOf(engine);
  return NORMALS[engine]
    ? `The project is made for ${label}: the saved FBX and OBJ get ${NORMALS[engine]} normals, whatever is picked here.`
    : `The project is made for ${label}: Export all saves a GLB, whose normals are always OpenGL. What is picked here `
      + 'still counts for the .fbx and .obj buttons.';
}

// Whether the choice has to wait: while the props are being saved one after another (export.js), so that they do
// not end up with different files.
let held = () => false;
export const holdMadeFor = (fn) => { held = fn; };
/** Whether that is so now (floorall.js waits for it too). */
export const savingAll = () => !!held();

/**
 * The "Made for" line with what it saves under it, then "Add collision" with where the parts go, or why it cannot be
 * picked, then "Also save the high poly". onPick(): the artist picked another of the three, not taken yet. -> its
 * element, with sync() and .select.
 */
export function madeFor({ onPick } = {}) {
  const select = h('select', {
    class: 'input small', 'aria-label': 'Made for',
    title: 'Which files the models are saved as. No prop changes and no new bake is needed.',
  }, CHOICES.map((c) => h('option', { value: c.value ?? '' }, c.label)));
  select.addEventListener('change', () => {
    if (held()) return;
    onPick?.();
    setEngine(select.value || null);
  });
  const words = h('span');
  const where = h('span');
  const collision = toggle(false, (on) => {
    if (held()) return;
    onPick?.();
    setCollision(on);
  }, 'Add collision', where);
  collision.classList.add('sv-collision');
  collision.title = ABOUT;
  const highWords = h('span');
  const high = toggle(true, (on) => {
    if (held()) return;
    onPick?.();
    setHigh(on);
  }, 'Also save the high poly', highWords);
  high.classList.add('sv-high');
  high.title = HIGH_ABOUT;
  const el = rowField('Made for', select, words);
  el.append(collision, high);
  el.sync = () => {
    const engine = engineOf();
    const wait = !!held();
    select.value = engine ?? '';
    select.disabled = wait;
    words.textContent = `Export all saves ${choiceOf(engine).saves}${collisionOf() ? ', with collision' : ''}.`
      + (wait ? ' These can be changed once the saving is through.' : '');
    // (without such an engine it shows off and stays as it is in the project, for the next one that takes it)
    collision.input.checked = collisionOf();
    collision.input.disabled = wait || !COLLISION[engine];
    where.textContent = PARTS[engine]?.[0] ?? 'Only for Unreal, Unity and Godot.';
    high.input.checked = highOf();
    high.input.disabled = wait;
    highWords.textContent = highOf() ? 'The detailed 3D model, as H_ files.' : 'Only for props without a bake. Old H_ files stay.';
  };
  el.select = select;
  el.sync();
  return el;
}
