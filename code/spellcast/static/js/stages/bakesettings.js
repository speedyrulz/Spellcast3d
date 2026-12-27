// A bake keeps the Texture size and Quality it was made with (projection.stats: resolution and supersample,
// launchers/spellbake/bake.py). When the prop's settings ask for others now, the Projection panel and the Export page's
// check say so. It is only said: the bake stays fresh (rules.bakeFresh), so no batch button or night run makes it again.

import { jobFor } from '../store.js';
import { bakeFresh, retopoSkipped } from './rules.js';

const SIZES = { 512: '512', 1024: '1K', 2048: '2K', 4096: '4K' };          // as the panel's buttons name them
const QUALITIES = { 1: 'Fast', 2: 'Good', 3: 'Best' };

/**
 * "Baked at 4K, now set to 1K: bake again to use it", or '': the settings are the bake's, or there is nothing to say
 * (no bake, one without these numbers, one that is out of date or being made, a skipped retopology).
 */
export function bakeSettingsChange(p) {
  const bake = p?.projection;
  if (!bake?.glb || !bakeFresh(p) || retopoSkipped(p) || jobFor('projection', p.id)) return '';
  const size = bake.settings?.texture_size ?? 4096;
  const quality = bake.settings?.quality ?? 2;
  const made = bake.stats?.resolution;
  const sampled = bake.stats?.supersample;
  const was = [];
  const now = [];
  // Never "2K bake, 4K setting": opening a project of before the 4K default sets its 2K to 4K once
  // (projects.py, _OLD_TEXTURE_SIZE), and the page can't tell that from a 4K the artist picked.
  if (SIZES[made] && SIZES[size] && made !== size && !(made === 2048 && size === 4096)) {
    was.push(SIZES[made]);
    now.push(SIZES[size]);
  }
  if (QUALITIES[sampled] && QUALITIES[quality] && sampled !== quality) {
    was.push(`${QUALITIES[sampled]} quality`);
    now.push(was.length > 1 ? QUALITIES[quality] : `${QUALITIES[quality]} quality`);
  }
  if (!was.length) return '';
  return `Baked at ${was.join(', ')}, now set to ${now.join(', ')}: bake again to use ${was.length > 1 ? 'them' : 'it'}`;
}
