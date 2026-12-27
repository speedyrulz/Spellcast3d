// A doubtful bake: what the numbers saved with a prop's bake, and with its LODs', say needs a look. Its tile in
// Projection then wears a warning mark in the check's place (projection.js status, shell/proplist.js). The baker's
// other notes (stats.warnings: a map left out, say) mark nothing, and neither does a bake saved without the numbers.

import { stamp, tickedOff } from './looksfine.js';
import { lodsBaked } from './rules.js';

// The share of missed samples above which the baker says so itself (launchers/spellbake/bake.py MISS_WARNING).
export const MISS_WARNING = 0.005;

/** What is doubtful of the prop's bake and what to try, for its tile; '' when nothing is, or it was ticked off. */
export function bakeDoubt(prop) {
  const { words, ticks } = bakeFound(prop);
  return tickedOff(prop, 'projection', ticks) ? '' : words;
}

/** The same whether ticked off or not: {words, ticks: what "Looks fine" ticks off ([{id, of}], looksfine.js)}. */
export function bakeFound(prop) {
  const none = { words: '', ticks: [] };
  if (!prop.projection?.glb) return none;
  const lods = lodsBaked(prop);
  const baked = [
    [lods.length ? 'LOD0: ' : '', prop.projection.stats, '', prop.projection.stats],   // (LOD0: the prop's own bake, as the switch calls it)
    ...lods.map((lod) => [`LOD${lod.number}: `, lod.entry.stats, `@${lod.size}`, lod.entry]),
  ];
  const ticks = [];
  const found = [];
  let missed = false;
  let bare = false;
  for (const [which, stats, size, result] of baked) {
    const tick = (id) => ticks.push({ id: id + size, of: stamp(prop.projection.glb, result) });
    if (stats?.miss_fraction > MISS_WARNING) {
      tick('miss');
      missed = true;
      found.push(`${which}${(stats.miss_fraction * 100).toFixed(1)} % of the texture was missed.`);
    }
    const n = stats?.untextured_triangles;
    if (n > 0) {
      tick('bare');
      bare = true;
      found.push(`${which}${n.toLocaleString('en-US')} ${n === 1 ? 'triangle has' : 'triangles have'} no UVs and got no texture.`);
    }
  }
  if (!found.length) return none;
  const words = ['Baked, but check it.', ...found,
    missed ? 'If the spots show, raise Ray distance and bake again.' : '',
    bare ? 'To fix the UVs, run Retopo again, then bake.' : '',
  ].filter(Boolean).join(' ');
  return { words, ticks };
}
