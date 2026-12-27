// A doubtful 3D model or clean mesh: what the tool that made it says is wrong with it, and is worth a look before the
// next stage builds on it. Its tile in 3D or Retopo then wears a warning mark (mesh.js and retopo.js status,
// shell/proplist.js), and the Export page names it (exportcheck.js). The panel on the right shows the tool's own words,
// with what to try. The tools' harmless notes (made slowly, from the front view alone, more or fewer vertices than
// asked, open only where the 3D model is open) mark nothing.

import { stamp, tickedOff } from './looksfine.js';
import { retopoFresh, retopoReady, retopoSizeName, retopoUsed } from './rules.js';

// The numbers LATO.2 saves with a clean mesh, and where it starts to warn (launchers/lato2_server.py HOLES_LIMIT,
// INWARD_LIMIT, MISSING_LIMIT; tests/web/modeldoubt.test.mjs compares them).
export const LIMITS = { boundary_edges: 0.02, outward: 0.9, missing: 0.05 };

const above = (key) => (stats) => stats[key] > LIMITS[key];
const below = (key) => (stats) => typeof stats[key] === 'number' && stats[key] < LIMITS[key];

// tool: a piece of the sentence the tools save in stats.warning, all that TriFlow and Pixal3D say of it (the same test
// compares it with the launchers' sentences); counted: the same by LATO.2's numbers; says: in words, after "it".
const STRETCHED = 'This model may be stretched';     // (launchers/pixal3d_guard.py STREAK_WARNING)
const FAULTS = [
  { id: 'offset', tool: 'The clean mesh does not line up with the 3D model', says: 'does not line up with the 3D model' },
  { id: 'missing', tool: 'Part of the model is missing from the clean mesh', counted: above('missing'),
    says: 'lacks a part of the model' },
  { id: 'holes', tool: 'The clean mesh has holes', counted: above('boundary_edges'), says: 'has holes' },
  { id: 'folded', tool: 'Parts of the clean mesh fold over', counted: below('outward'), says: 'folds over in places' },
  { id: 'inward', tool: 'Some faces of the clean mesh point inward', says: 'has faces that point inward' },
  { id: 'uv', counted: (stats) => stats.has_uv === false, says: 'has no UVs, so it can’t be baked' },
];

/** The tool said `words` of what it made. */
const said = (stats, words) => typeof stats?.warning === 'string' && stats.warning.includes(words);

/** What "Looks fine" ticks off of the prop's 3D model ([{id, of}], looksfine.js). */
export const meshTicks = (prop) => (prop.mesh?.glb && said(prop.mesh.stats, STRETCHED)
  ? [{ id: 'stretched', of: stamp(prop.mesh.glb, prop.mesh.stats) }] : []);

/** The prop's 3D model may be stretched, and the artist has not said it looks fine. */
export const mayBeStretched = (prop) => meshTicks(prop).length > 0 && !tickedOff(prop, 'mesh', meshTicks(prop));

/** The FAULTS of a clean mesh, by its stats. */
const faultsOf = (stats) => FAULTS.filter(({ tool, counted }) => counted?.(stats || {}) || (tool && said(stats, tool)));

/** "has holes and folds over in places": `faults` in words. */
const inWords = (faults) => {
  const words = faults.map((fault) => fault.says);
  return words.length > 1 ? `${words.slice(0, -1).join(', ')} and ${words.at(-1)}` : words.join('');
};

/** What is wrong with a clean mesh of these stats, ticked off or not; '' when nothing is. */
export const faultWords = (stats) => inWords(faultsOf(stats));

/**
 * What "Looks fine" ticks off of the prop's picked clean mesh: none while no pick is made, nor for one without UVs, which
 * can't be baked however it looks.
 */
export const cleanMeshTicks = (prop) => (retopoFresh(prop) && retopoReady(prop) && prop.retopo.stats?.has_uv !== false
  ? faultsOf(prop.retopo.stats).map(({ id }) => ({ id, of: stamp(prop.retopo.obj, prop.retopo.stats) })) : []);

/**
 * The doubtful ones of the prop's clean meshes: the one picked, else any of its sizes -> [{size, faults: the ids of
 * what is wrong, says: "has holes and folds over in places"}]. [] for one that is out of date: it is made again anyway.
 */
export function cleanMeshDoubts(prop) {
  if (!retopoFresh(prop) || tickedOff(prop, 'retopo', cleanMeshTicks(prop))) return [];
  const { stats, variants } = prop.retopo;
  const judged = retopoReady(prop) || !variants?.length ? [{ size: retopoUsed(prop), stats }] : variants;
  return judged.map(({ size, stats: numbers }) => {
    const faults = faultsOf(numbers);
    return { size, faults: faults.map((fault) => fault.id), says: inWords(faults) };
  }).filter(({ faults }) => faults.length);
}

/** `doubts` of a prop that has no pick yet, by size: "4k has holes; 22k has no UVs, so it can’t be baked". */
export const doubtsBySize = (doubts) => doubts.map(({ size, says }) => `${size === null ? 'it' : retopoSizeName(size)} ${says}`).join('; ');
