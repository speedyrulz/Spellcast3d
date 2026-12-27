// The reasons why props failed, for a project the page has just read (after a reload, or another project and
// back): the hub still lists the jobs that ended, with their errors. Nothing is announced; the tiles show them.

import { ACTIVE_JOB, toldOf } from './store.js';

/**
 * Takes the errors of the ended jobs into `errors` ("stage:prop id" -> words). `jobs`: GET /api/jobs?outdated=1,
 * newest first. The newest job that covers a stage and prop decides, whether it failed or not. job.outdated: the
 * props whose error a newer result made untrue; a job without it could not be checked and shows nothing.
 */
export function takePastErrors(jobs, errors) {
  const decided = new Set();
  for (const job of jobs) {
    const failedAsAWhole = job.status === 'error' && !Object.keys(job.errors || {}).length;
    for (const id of toldOf(job)) {
      const key = `${job.stage}:${id}`;
      if (decided.has(key)) continue;
      decided.add(key);
      if (ACTIVE_JOB.has(job.status)) continue;   // what it has said so far is on the tiles already
      const words = job.errors?.[id]
        || (failedAsAWhole && job.props?.[id]?.state !== 'done' ? job.progress?.message : '');
      if (words && job.outdated && !job.outdated.includes(id)) errors[key] = words;
      else delete errors[key];
    }
  }
}
