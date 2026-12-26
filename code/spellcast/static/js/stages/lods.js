// Projection's part of the LODs (rules.lodsMissing, lodsBaked; the hub's lods.py): the toggle in the bake settings, and
// the switch over the viewport - High | Low, and High | LOD0 | LOD1 | LOD2 once LODs are baked. LOD0 is the prop's own
// bake, the one that is painted; a LOD is only looked at.

import { h } from '../dom.js';
import { segmented, toggle } from '../controls.js';
import { bakedSize, lodsBaked, retopoSizeName, retopoSizes, retopoUsed } from './rules.js';

const sideOf = (lod) => `lod${lod.number}`;

/** The LOD the switch's `side` stands for ({number, size, entry}: rules.lodsBaked) while the prop has it, else null. */
export const lodAt = (prop, side) => lodsBaked(prop).find((lod) => sideOf(lod) === side) || null;

/**
 * The switch of what the viewport shows: 'high', 'low' (the prop's own bake) or one of its LODs ('lod1', 'lod2').
 * onPick(side); sync(prop, side) draws the prop's buttons and marks the one shown: 'low' for a LOD it does not have.
 */
export function sideSwitch(onPick) {
  const el = h('div', { class: 'lod-sides' });
  let drawn = null;
  let seg = null;
  el.sync = (prop, side) => {
    const lods = lodsBaked(prop);
    const own = bakedSize(prop);
    const key = JSON.stringify([own, lods.map((lod) => [lod.number, lod.size])]);
    const at = side === 'high' || lodAt(prop, side) ? side : 'low';
    if (key !== drawn) {
      drawn = key;
      const label = (n, size) => `LOD${n}${size === null ? '' : ` ${retopoSizeName(size)}`}`;
      seg = segmented([
        { value: 'high', label: 'High', title: 'The detailed 3D model (or its Omni-Texture), which the bake reads' },
        { value: 'low', label: lods.length ? label(0, own) : 'Low',
          title: `The clean mesh with the baked textures${lods.length ? ': the one you paint on' : ''}` },
        ...lods.map((lod) => ({ value: sideOf(lod), label: label(lod.number, lod.size),
          title: `The LOD of ${retopoSizeName(lod.size)} vertices, with its own textures (saved as ${label(lod.number, null)})` })),
      ], at, onPick);
      el.classList.toggle('many', lods.length > 0);
      el.replaceChildren(seg);
    }
    seg.set(at);
  };
  return el;
}

const HINT = 'For showing the prop from further away in a game. Each LOD gets its own textures and takes as long as one bake.';
const PICK_LARGEST = 'Pick your largest size to get LODs: only sizes smaller than the one picked in Retopo become LODs.';
const ADD_SMALLER = 'Give this prop a smaller size too in Retopo to get LODs.';

/** What the toggle says of the prop: what it does, or what the prop needs first. */
export function lodsHint(prop) {
  const sizes = retopoSizes(prop);
  const picked = retopoUsed(prop);
  if (sizes.length < 2) return ADD_SMALLER;
  return picked === null || sizes.some((size) => size < picked) ? HINT : PICK_LARGEST;
}

/** The toggle of the bake settings. sync(prop): there for a prop with more than one size, and while it is on. */
export function lodsToggle(on, onChange) {
  const hint = h('span');
  const el = toggle(on, onChange, 'Also bake the smaller sizes as LODs', hint);
  el.sync = (prop) => {
    el.hidden = !el.input.checked && retopoSizes(prop).length < 2;
    hint.textContent = lodsHint(prop);
  };
  return el;
}
