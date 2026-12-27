// Queue alerts: while the hub works, the tab's title says how far all projects' jobs are; after it ends, a tick or a
// warning mark stays until the artist comes back; and, when switched on in Settings > Advanced, the system shows a
// notification for a queue of a minute or more that ends, or a job that fails, while the page is not in front.
// It asks the hub for the jobs itself: actions.js polls only the open project's, and another project's queue is
// worth knowing about too.

import { api } from '../api.js';
import { plural } from '../dom.js';
import { ACTIVE_JOB, PROP_ENDED, on, store, toldOf } from '../store.js';

const PREF_KEY = 'spellcast3d.alerts';   // 'on'; absent: off (only this browser's choice)
export const LONG_QUEUE_MS = 60000;      // a shorter queue ends without a notification (a failure still says)
const EVERY = { busy: 2000, idle: 6000, hiddenBusy: 5000, hiddenIdle: 30000 };
const MARKS = { ok: '✓', warn: '⚠' };

// ---- what happened between two answers ------------------------------------------------------------

/** What track() keeps: the job ids the hub has listed, and the run - every job seen at work since none was. */
export const newTracker = () => ({ primed: false, known: new Set(), run: null });

/** What is kept of a job, which may be gone from the hub's list before the run ends. */
function record(job) {
  const propIds = toldOf(job);
  return {
    id: job.id, project: job.project, stage: job.stage, status: job.status, active: ACTIVE_JOB.has(job.status),
    total: propIds.length, propIds,
    fraction: Math.min(1, Math.max(0, Number(job.progress?.fraction) || 0)),
    props: job.props || {}, errors: job.errors || {},
    created: Date.parse(job.created), finished: Date.parse(job.finished), lost: false,
  };
}

/** How far the run is (0..1) by its props, the stopped jobs left out; null without any. */
function progressOf(run) {
  let done = 0;
  let total = 0;
  for (const r of run?.jobs.values() || []) {
    if (r.status === 'cancelled') continue;
    total += r.total;
    done += r.total * (r.active ? r.fraction : 1);
  }
  return total ? done / total : null;
}

/**
 * The props of these records (oldest job first) that were made and that failed, each counted once however many jobs it
 * was in. A later job's result for the same prop and stage takes the earlier one's place: a retry that worked.
 */
export function countProps(records) {
  const results = new Map();    // project/prop -> stage -> did it fail
  for (const r of records) {
    for (const id of r.propIds) {
      const state = r.props[id]?.state;
      const failed = !!r.errors[id] || state === 'failed'
        || (r.status === 'error' && state !== 'done' && state !== 'cancelled');
      if (!failed && state !== 'done') continue;    // waiting or stopped: says nothing new
      const key = `${r.project}/${id}`;
      if (!results.has(key)) results.set(key, new Map());
      results.get(key).set(r.stage, failed);
    }
  }
  const failed = [...results.values()].filter((stages) => [...stages.values()].includes(true)).length;
  return { made: results.size - failed, failed };
}

/**
 * The id of the job that ended last (else the run's first): the notification's tag. Every open tab saw that job, though
 * not every one saw the queue begin, so their notifications replace each other.
 */
function lastEnded(run) {
  const ended = [...run.jobs.values()].filter((r) => Number.isFinite(r.finished));
  ended.sort((a, b) => a.finished - b.finished || a.id.localeCompare(b.id));
  return ended.at(-1)?.id ?? run.id;
}

/** The run that has ended, or null when the artist stopped all of it (nothing to tell them). */
function summary(run, now) {
  const jobs = [...run.jobs.values()];
  if (!jobs.some((r) => r.lost || r.status === 'done' || r.status === 'error')) return null;
  const starts = jobs.map((r) => r.created).filter(Number.isFinite);
  const ends = jobs.map((r) => r.finished).filter(Number.isFinite);
  // Both on the hub's clock; only when no job's end is known is this computer's taken.
  const ms = starts.length ? (ends.length ? Math.max(...ends) : now) - Math.min(...starts) : 0;
  const count = countProps(jobs);
  // A job's error is over when all it failed at was made by a later one.
  const errored = count.failed > 0 || jobs.some((r) => r.status === 'error' && !countProps([r]).failed);
  return {
    type: 'finished', id: run.id, last: lastEnded(run), ms: Math.max(0, ms), ...count,
    unknown: jobs.filter((r) => r.lost).length, errored,
    projects: [...new Set(jobs.map((r) => r.project))],
  };
}

/**
 * One answer of GET /api/jobs (all projects, newest first) taken into `tracker` -> the events since the last one:
 *   {type: 'failed', ...}    a job ended with an error (at once, even if the queue goes on)
 *   {type: 'restart', ...}   every job at work is gone, and every other one known: the hub keeps jobs in memory only
 *   {type: 'finished', ...}  nothing is left at work
 * A job gone while the hub still lists others ended without the page seeing how (`unknown`): never called failed.
 * What had ended before the first answer is not told; a job unknown later is, even if it has ended already.
 */
export function track(tracker, jobs, now = Date.now()) {
  const events = [];
  const listed = new Set(jobs.map((j) => j.id));
  const working = [...tracker.run?.jobs.values() || []].filter((r) => r.active);
  const gone = working.filter((r) => !listed.has(r.id));
  if (gone.length && gone.length === working.length && !jobs.some((j) => tracker.known.has(j.id))) {
    // Each prop once, however many of the jobs were to work on it.
    const unfinished = new Set(gone.flatMap((r) => r.propIds
      .filter((id) => !PROP_ENDED.has(r.props[id]?.state)).map((id) => `${r.project}/${id}`))).size;
    const projects = [...new Set(gone.map((r) => r.project))];
    events.push({ type: 'restart', id: gone.at(-1).id, unfinished, projects });
    tracker.run = null;
  } else {
    for (const r of gone) Object.assign(r, { active: false, lost: true });
  }
  for (const job of [...jobs].reverse()) {
    const fresh = !tracker.known.has(job.id);
    tracker.known.add(job.id);
    const before = tracker.run?.jobs.get(job.id);
    const active = ACTIVE_JOB.has(job.status);
    if (before ? !before.active : !(active || (fresh && tracker.primed))) continue;
    tracker.run ||= { id: job.id, jobs: new Map() };
    const r = record(job);
    tracker.run.jobs.set(job.id, r);
    if (job.status === 'error') {
      events.push({ type: 'failed', id: job.id, total: r.total, ...countProps([r]), projects: [r.project] });
    }
  }
  tracker.primed = true;
  if (tracker.run && ![...tracker.run.jobs.values()].some((r) => r.active)) {
    const ended = summary(tracker.run, now);
    if (ended) events.push(ended);
    tracker.run = null;
  }
  return events;
}

// ---- the words ------------------------------------------------------------------------------------

/** '45 s', '12 min', '1 h 4 min'. */
export function duration(ms) {
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s} s`;
  const min = Math.floor(s / 60);
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`;
}

/** ' (Name)' when it is all about one project. */
function where(projects) {
  if (projects.length !== 1) return '';
  return ` (${store.projects?.find((p) => p.id === projects[0])?.name || projects[0]})`;
}

/**
 * The notifications these events are worth, [{tag, title, body}]. A queue of LONG_QUEUE_MS or more says how it
 * ended, which covers a job that failed just then; a shorter one says only its failures. The kind is in the tag: a
 * notification with the tag of an earlier one replaces it without alerting again.
 */
export function notices(events) {
  const end = events.find((e) => e.type === 'finished' && e.ms >= LONG_QUEUE_MS);
  return events.flatMap((e) => {
    if (e.type === 'restart') {
      const what = !e.unfinished ? 'The queue was'
        : `${plural(e.unfinished, 'prop')} ${e.unfinished === 1 ? 'was' : 'were'}`;
      const body = `${what} not finished${where(e.projects)}.`;
      return [{ tag: `restart-${e.id}`, title: 'Spellcast3D was restarted', body }];
    }
    if (e.type === 'failed') {
      if (end) return [];
      const some = e.total > 1 ? `${e.failed} of ${e.total} props failed` : '1 prop failed';
      const what = e.failed ? some : 'A job failed';
      const body = `${what}${where(e.projects)}.`;
      return [{ tag: `job-${e.id}`, title: 'Something went wrong in Spellcast3D', body }];
    }
    if (e !== end) return [];
    const all = e.made + e.failed;
    const lines = [];
    const after = `${where(e.projects)}, after ${duration(e.ms)}.`;
    if (e.failed) lines.push(`${e.failed} of ${plural(all, 'prop')} failed${after}`);
    else if (e.errored) lines.push(`A job failed${after}`);
    else if (e.made) lines.push(`${plural(e.made, 'prop')} made in ${duration(e.ms)}${where(e.projects)}.`);
    if (e.unknown) {
      const its = e.unknown === 1 ? 'its' : 'their';
      lines.push(`The result of ${plural(e.unknown, 'job')} is not known: look at ${its} props.`);
    }
    if (!lines.length) lines.push(`Finished after ${duration(e.ms)}${where(e.projects)}.`);
    return [{ tag: `queue-${e.last}`, title: 'Spellcast3D: the queue is finished', body: lines.join(' ') }];
  });
}

// ---- the switch -----------------------------------------------------------------------------------

const permission = () => globalThis.Notification?.permission;

/** Are notifications on: chosen in this browser, and still allowed by it. Off unless the artist turned them on. */
export function alertsOn() {
  try {
    return localStorage.getItem(PREF_KEY) === 'on' && permission() === 'granted';
  } catch {
    return false;
  }
}

export function setAlerts(on) {
  try {
    if (on) localStorage.setItem(PREF_KEY, 'on');
    else localStorage.removeItem(PREF_KEY);
  } catch { /* a browser that keeps nothing: they stay off */ }
}

/**
 * Asks the browser to allow notifications -> null when it does, else why not, in the artist's words. Call it straight
 * from the click: browsers only ask the artist then.
 */
export async function askToAlert() {
  if (globalThis.isSecureContext === false) {
    return 'Browsers only allow notifications over https, or on the computer Spellcast3D runs on (at its usual '
      + 'address, http://127.0.0.1). This page is neither. The tab’s title shows the progress all the same.';
  }
  if (!globalThis.Notification) return 'This browser cannot show notifications.';
  let answer = permission();
  if (answer === 'default') {
    try { answer = await Notification.requestPermission(); } catch { /* not asked: as before */ }
  }
  if (answer === 'granted') return null;
  if (answer === 'denied') {
    return 'This browser blocks notifications from Spellcast3D. Allow them in the browser’s settings for this page, '
      + 'then turn this on again.';
  }
  return 'The browser has not allowed notifications yet. Turn this on again and choose Allow.';
}

// ---- the page -------------------------------------------------------------------------------------

let base = null;      // the title without the progress: the header's
let prefix = '';

const paint = () => {
  if (base !== null) document.title = prefix ? `${prefix} · ${base}` : base;
};

/** The header's title for the tab; the progress or the mark stays in front of it. */
export function setTitle(title) {
  base = title;
  paint();
}

const inFront = () => !document.hidden && (document.hasFocus?.() ?? true);

function show({ tag, title, body }) {
  try {
    const n = new Notification(title, { body, tag: `spellcast3d-${tag}`, icon: '/static/favicon.png' });
    n.onclick = () => {
      globalThis.focus?.();
      n.close();
    };
  } catch (e) {
    console.warn(e);    // some browsers allow notifications but not from a page
  }
}

/** Starts watching the queue -> a function that stops it. */
export function mountAlerts() {
  const tracker = newTracker();
  let timer = 0;
  let asking = false;
  let again = false;      // a change was heard of while the hub was being asked: ask once more
  let stopped = false;
  let mark = '';          // what is left of a run that ended while the artist was away
  let misses = 0;         // polls in a row the hub did not answer
  base ??= document.title || 'Spellcast3D';

  const update = () => {
    const fraction = progressOf(tracker.run);
    // A hub that does not answer is not said to be working.
    const percent = misses < 2 && fraction !== null ? `${Math.min(99, Math.floor(fraction * 100))}%` : '';
    prefix = tracker.run ? percent : mark;
    paint();
  };

  async function poll() {
    if (asking) {
      again = true;
      return;
    }
    clearTimeout(timer);
    asking = true;
    let jobs = null;
    try {
      jobs = await api('GET', '/api/jobs');
    } catch { /* the status poll reports connection problems */ }
    asking = false;
    if (stopped) return;
    misses = jobs ? 0 : misses + 1;
    if (jobs) {
      const events = track(tracker, jobs);
      const over = events.filter((e) => e.type !== 'failed');
      if (over.length && !inFront()) {
        const bad = mark === MARKS.warn || over.some((e) => e.type === 'restart' || e.errored);
        mark = bad ? MARKS.warn : MARKS.ok;
      }
      if (!inFront() && alertsOn()) notices(events).forEach(show);
    }
    update();
    const busy = !!tracker.run;
    const wait = document.hidden ? (busy ? EVERY.hiddenBusy : EVERY.hiddenIdle) : busy ? EVERY.busy : EVERY.idle;
    timer = setTimeout(poll, again ? 0 : wait);
    again = false;
  }

  const back = () => {
    if (document.hidden) return;
    mark = '';
    update();
  };
  const seen = () => {
    back();
    if (!document.hidden) poll();
  };
  // The page's own job poll says 'jobs' every time; ask at once only when it has news (a job started or stopped).
  const off = on('jobs', () => {
    const news = (store.jobs || []).some((j) => (ACTIVE_JOB.has(j.status)
      ? !tracker.known.has(j.id) : !!tracker.run?.jobs.get(j.id)?.active));
    if (news) poll();
  });
  addEventListener('focus', back);
  document.addEventListener('visibilitychange', seen);
  poll();

  return () => {
    stopped = true;
    clearTimeout(timer);
    off();
    removeEventListener('focus', back);
    document.removeEventListener('visibilitychange', seen);
    prefix = '';
    paint();
    base = null;
  };
}
