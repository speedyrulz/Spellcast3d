// A doubtful bake: what the numbers saved with a prop's bake, and with its LODs', say needs a look. Its tile in
// Projection then wears a warning mark in the check's place (projection.js status, shell/proplist.js). The baker's
// other notes (stats.warnings: a map left out, say) mark nothing, and neither does a bake saved without the numbers.

import { lodsBaked } from './rules.js';

// The share of missed samples above which the baker says so itself (launchers/spellbake/bake.py MISS_WARNING).
export const MISS_WARNING = 0.005;

/** What is doubtful of the prop's bake and what to try, for its tile; '' when nothing is. */
export function bakeDoubt(prop) {
  if (!prop.projection?.glb) return '';
  const lods = lodsBaked(prop);
  const baked = [
    [lods.length ? 'LOD0: ' : '', prop.projection.stats],     // (LOD0: the prop's own bake, as the switch calls it)
    ...lods.map((lod) => [`LOD${lod.number}: `, lod.entry.stats]),
  ];
  const found = [];
  let missed = false;
  let bare = false;
  for (const [which, stats] of baked) {
    if (stats?.miss_fraction > MISS_WARNING) {
      missed = true;
      found.push(`${which}${(stats.miss_fraction * 100).toFixed(1)} % of the texture was missed.`);
    }
    const n = stats?.untextured_triangles;
    if (n > 0) {
      bare = true;
      found.push(`${which}${n.toLocaleString('en-US')} ${n === 1 ? 'triangle has' : 'triangles have'} no UVs and got no texture.`);
    }
  }
  if (!found.length) return '';
  return ['Baked, but check it.', ...found,
    missed ? 'If the spots show, raise Ray distance and bake again.' : '',
    bare ? 'To fix the UVs, run Retopo again, then bake.' : '',
  ].filter(Boolean).join(' ');
}
