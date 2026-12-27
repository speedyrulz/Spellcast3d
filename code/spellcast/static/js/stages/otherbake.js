// "Go back to the bake before" (the hub's otherbake.py): baked again, a prop keeps the bake it had, with its painting, its
// LODs and the settings it was made with. The button swaps the two, so nothing is asked and nothing is lost: pressed
// again it brings the newer one back. The next bake keeps the one on screen, and the other one goes (handmade.js
// mayBakeAgain asks first where that one has painting of its own: rules.otherPainted).

import { h } from '../dom.js';
import { icon } from '../icons.js';
import { api, propApi } from '../api.js';
import { emit, getProp, projectId } from '../store.js';
import { reloadProject, replaceProp, saveEverything } from '../actions.js';
import { projectRef } from '../renames.js';
import { bakeBefore, beforeOutOfDate } from './rules.js';

const SIZES = { 512: '512', 1024: '1K', 2048: '2K', 4096: '4K' };          // as the panel's buttons name them
const WAIT = 'Wait until the bake of this prop is done, or cancel it first.';
const SWAPPING = 'Swapping as soon as what is being saved or exported in this project is done.';
const numberOf = (glb) => Number(/bake_(\d+)\//.exec(glb || '')?.[1] ?? NaN);

/** What the button says of the prop's other bake -> {label, line}, or null: it has none. */
export function otherBakeWords(p) {
  const other = bakeBefore(p);
  if (!other) return null;
  const newer = numberOf(other.glb) > numberOf(p.projection.glb);
  const size = other.stats?.resolution;
  const at = typeof other.baked_at === 'number' && new Date(other.baked_at).toLocaleString(undefined,
    { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const says = [size && (SIZES[size] || `${size} px`), at && `baked ${at}`, other.painted ? 'painted' : 'not painted',
    beforeOutOfDate(p) && 'out of date'].filter(Boolean).join(' · ');
  return { label: newer ? 'Go to the newer bake' : 'Go back to the bake before', line: says };
}

/** The button with its line, under the bake buttons. go(): swaps. sync(prop, {baking, held}): there while the prop has two.
 * `baking`: a bake of the prop waits or runs; `held`: the button waits for the panel's own work. */
export function otherBakeButton(go) {
  const label = h('span');
  const line = h('div', { class: 'hint', id: 'sv-other-line' });
  const btn = h('button', { type: 'button', class: 'btn ghost sv-wide', 'aria-describedby': line.id,
    title: 'Shows the other bake of this prop, with its painting and its bake settings. The one you see now is kept, and this '
      + 'button brings it back.', onclick: go }, icon('reset'), label);
  const el = h('div', { class: 'sv-other', hidden: true }, btn, line);
  let had = false;          // a button that is switched off for a moment lets go of the keyboard
  el.sync = (p, { baking, held }) => {
    const words = otherBakeWords(p);
    el.hidden = !words;
    if (!words) return;
    label.textContent = words.label;
    const waits = isSwapping(p.id);
    line.textContent = waits ? SWAPPING : baking ? WAIT : words.line;
    had = (had && document.activeElement === document.body) || document.activeElement === btn;
    btn.disabled = baking || held || waits;
    if (had && !btn.disabled) {
      btn.focus();
      had = false;
    }
  };
  return el;
}

// The props whose swap is under way, by their project: kept here, as the view that started it may be gone by then. The
// hub lets a backup or an export of the project finish first, so it can take a while. Until then nothing is painted on
// either bake (its save would be refused), and no bake setting is changed (it could be the other bake's by then).
const underWay = new Map();
export const isSwapping = (id) => !!underWay.get(projectRef())?.has(id);

/** The hub shows the bake `want` of the prop in the place of `leave`, once all that was painted and set a moment ago is in
 * the project's files; while something is not, it does not, and says why. */
export async function swapBakes(id, leave, want) {
  const project = projectRef();
  const ids = underWay.get(project) || new Set();
  if (ids.has(id)) return;
  underWay.set(project, ids.add(id));
  try {
    await saveEverything('swapped');
    const prop = await api('POST', `${propApi(project.id, id)}/projection/other-bake`, { leave, want });
    if (projectId() === project.id) replaceProp(prop);
  } catch (e) {
    // What it has now: another bake, or the swap was made and only its answer got lost (0).
    if ((e.status === 409 || e.status === 0) && projectId() === project.id) await reloadProject().catch(() => {});
    throw e;
  } finally {
    ids.delete(id);
    if (projectId() === project.id && getProp(id)) emit('prop', getProp(id));     // (whichever view shows the prop now)
  }
}
