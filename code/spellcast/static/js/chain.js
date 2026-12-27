// Jobs that build on each other: the "Night run" (stages/onego.js) queues several steps at once, and each job names the
// ones before it (job.after; the hub's chain.py leaves out what those did not make). Here: stopping one of them asks
// whether the others stop too. All of it is read from the hub's list of jobs, so it holds after a reload as well.

import { h, plural } from './dom.js';
import { ACTIVE_JOB, PROP_ENDED, store } from './store.js';
import { modal } from './ui.js';

/** `job` and the jobs of its run that wait or work, in the order they run; just `job` when it is not part of a run. */
export function runOf(job, jobs = store.jobs) {
  const inRun = (other) => other.id === job.id || other.after?.includes(job.id) || job.after?.includes(other.id);
  const run = jobs.filter((other) => ACTIVE_JOB.has(other.status) && inRun(other)).reverse();
  return run.some((other) => other.id === job.id) ? run : [job];
}

const MAKES = {
  images: ['pictures', 'pictures'], mesh: ['the 3D model', '3D models'], omnitexture: ['the Omni-Texture', 'Omni-Textures'],
  retopo: ['the clean meshes', 'clean meshes'], projection: ['the bake', 'bakes'],
};
/** [['mesh', 4], ['retopo', 3]] -> ["3D models for 4 props", "clean meshes for 3 props"]. */
export const makes = (counts) => counts.filter(([, n]) => n)
  .map(([stage, n]) => `${MAKES[stage]?.[n === 1 ? 0 : 1] || 'results'} for ${plural(n, 'prop')}`);

/** How many props the jobs of each stage are not through with: [[stage, n], ...], the first stage first. */
function leftToDo(run) {
  const counts = new Map();
  for (const job of run) {
    const open = job.prop_ids.filter((id) => !PROP_ENDED.has(job.props?.[id]?.state)).length;
    counts.set(job.stage, (counts.get(job.stage) || 0) + open);
  }
  return [...counts];
}

/** Stop on a job of a run with other jobs (runOf) -> the jobs to stop, the last one first; null: none. */
export async function askWhatToStop(job, run) {
  const m = modal({
    title: 'Stop the whole run?',
    className: 'forall-dialog',
    body: [
      h('p', { class: 'modal-text' }, 'This job is one of several that run one after the other. Not finished yet: '
        + `${makes(leftToDo(run)).join(', ')}.`),
      h('p', { class: 'modal-text' }, 'If you stop only this step, the others go on. Later steps leave out the props this '
        + 'step has not finished.'),
      h('p', { class: 'modal-text' }, 'Props that are already finished keep their results.'),
    ],
    actions: [{ label: 'Go on', value: null }, { label: 'Stop only this step', value: [job] },
      { label: 'Stop the whole run', kind: 'danger', value: [...run].reverse() }],
  });
  m.dialog.querySelectorAll('.modal-actions .btn')[0].focus();    // (an extra Enter must not stop anything)
  return (await m.done) || null;
}
