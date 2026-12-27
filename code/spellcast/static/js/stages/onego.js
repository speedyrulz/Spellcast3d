// "Night run", beside "Generate All 3D": the 3D models, clean meshes and bakes of every prop, queued at once, so the PC
// works through them on its own. Never by itself, and one question first: what will be made, and which props are left
// out, and why. Only what is missing or out of date is made. Nothing the artist worked on by hand is replaced (what
// counts is forall.js'), and a prop is baked only if its clean mesh needs no pick (it has one size, or a picked mesh that
// stays). 3D-Refine and Omni-Texture are no part of it. Each job names the ones before it, and the hub leaves out of it
// the props those did not make (chain.py): never a clean mesh or a bake of an older 3D model.

import { h, plural } from '../dom.js';
import { icon } from '../icons.js';
import { ACTIVE_JOB, boxesOf, projectId, store, toolName } from '../store.js';
import { startForAll } from '../actions.js';
import { makes } from '../chain.js';
import { attempt, confirmDialog, modal, toast } from '../ui.js';
import { skippedStages } from '../shell/stages.js';
import { liveDeps, texturesOn } from './common.js';
import { handShaped, nameList, painted, readAnew, STAGES } from './forall.js';
import { handWorkSaved, only } from './handmade.js';
import { agreeToHi3d } from './hi3d.js';
import {
  bakeFresh, carryPlan, lodsMissing, meshFresh, meshGeometry, meshPlan, omniChosen, omniTextured, planCount, planSummary,
  retopoMethod, retopoMissing, retopoPlan, retopoReady, retopoSizes, retopoSkipped, retopoUsed, tileable,
} from './rules.js';

const STEPS = ['mesh', 'retopo', 'projection'];
const SEVERAL = 'several sizes: pick one in Retopo first';

/**
 * How far one prop goes: {mesh, retopo, projection: whether that step makes something of it, stop: null or {at: the step
 * it does not get to, why}, busy: a job of the prop is on its way, keeps: it goes on using the clean mesh it has, remade:
 * its bake is out of date once the run gets there}. deps: common.liveDeps, and skipped: the stages the header's "Skip"
 * passes over.
 */
function wayOf(p, deps) {
  const way = { mesh: false, retopo: false, projection: false, stop: null, busy: false, keeps: false, remade: false };
  const stop = (at, why) => ({ ...way, stop: { at, why } });
  const coming = (stage) => deps.pending(stage, p);
  way.busy = [...STEPS, 'omnitexture'].some(coming);
  if (tileable(p)) return stop('mesh', 'a tileable texture');
  if (!coming('mesh') && !meshFresh(p, deps)) {
    if (!p.images?.chosen) return stop('mesh', 'no picture yet');
    if (STAGES.mesh.hand(p)) return stop('mesh', `out of date, but ${STAGES.mesh.handWords} by you`);
    if (!deps.open('mesh')) return stop('mesh', 'the 3D generator can’t work now');
    way.mesh = true;
  }
  const anew = way.mesh || coming('mesh');
  if (retopoSkipped(p)) return stop('retopo', 'its size boxes in Retopo are empty');
  const sizes = retopoSizes(p);
  const byHand = STAGES.retopo.hand(p);
  // Its picked clean mesh stays - one of a size it still asks for, or shaped by hand: it can be baked as it is.
  const stays = !anew && !coming('retopo') && retopoReady(p) && (handShaped(p) || sizes.includes(retopoUsed(p)));
  if (!coming('retopo') && (anew || retopoMissing(p).length)) {
    if (deps.skipped.includes('retopo')) { if (!stays) return stop('retopo', 'Retopo is skipped in the header'); }
    else if (byHand) { if (!stays) return stop('retopo', STAGES.retopo.handWords); }
    else if (!deps.open('retopo', retopoMethod(p)) || !deps.open('retopo', 'imesh')) {
      if (!stays) return stop('retopo', 'its retopology tool can’t work now');
    } else way.retopo = true;
  }
  way.keeps = !anew && !coming('retopo') && (stays || !way.retopo);
  way.remade = !way.keeps || coming('omnitexture');
  if (coming('projection') || (!way.remade && bakeFresh(p) && !lodsMissing(p).length)) return way;
  if (deps.skipped.includes('projection')) return stop('projection', 'Projection is skipped in the header');
  if (sizes.length !== 1 && !stays) return stop('projection', SEVERAL);
  if (painted(p) && (way.remade || !bakeFresh(p))) return stop('projection', 'its bake is painted');
  if (way.keeps && p.retopo?.stats?.has_uv === false) return stop('projection', 'its clean mesh has no UVs');
  if (!deps.open('projection', 'imesh')) return stop('projection', 'the baking tool can’t work now');
  way.projection = true;
  return way;
}

/**
 * The run for `boxes` -> {jobs: [[stage, ids, tool, params?], ...] in their order (rules.js' own plans), stops: [{prop, at,
 * why}], busy: [prop]: at work already, fresh: how many props lack nothing}.
 */
export function nightPlan(boxes, deps) {
  const ways = new Map(boxes.map((p) => [p.id, wayOf(p, deps)]));
  const goes = (stage) => boxes.filter((p) => ways.get(p.id)[stage]);
  // What each plan sees on its way: the steps before its own too - but no clean mesh of a prop that keeps the one it has.
  const then = (own) => ({ ...deps, pending: (stage, p) => {
    const way = ways.get(p.id);
    return deps.pending(stage, p) || (stage !== own && way[stage] && !(stage === 'retopo' && way.keeps));
  } });
  const jobs = [
    ...meshPlan(goes('mesh'), deps),
    ...retopoPlan(goes('retopo'), then('retopo')),
    ...carryPlan('projection', goes('projection').map((p) => (ways.get(p.id).remade && p.projection?.glb
      ? { ...p, projection: { ...p.projection, stale: true } } : p)), then('projection')),
  ];
  const works = (p) => STEPS.some((stage) => ways.get(p.id)[stage]);
  return {
    jobs,
    stops: boxes.filter((p) => ways.get(p.id).stop).map((prop) => ({ prop, ...ways.get(prop.id).stop })),
    busy: boxes.filter((p) => ways.get(p.id).busy && !works(p)),
    fresh: boxes.filter((p) => !works(p) && !ways.get(p.id).stop && !ways.get(p.id).busy).length,
  };
}

const nightDeps = () => ({ ...liveDeps(), skipped: skippedStages() });
const planNow = () => nightPlan(boxesOf(), nightDeps());
const countsOf = (jobs) => STEPS.map((stage) => [stage, planCount(jobs, stage)]);
const idsOf = (jobs, stage) => new Set(jobs.filter(([s]) => s === stage).flatMap(([, ids]) => ids));

/** "A and B (no picture yet); C (a tileable texture)": the props that stop at one of `at`, by reason; '' for none. */
function stopLine(stops, at) {
  const here = stops.filter((s) => at === s.at);
  return [...new Set(here.map((s) => s.why))].map((why) => `${nameList(here.filter((s) => s.why === why).map((s) => s.prop))} (${why})`).join('; ');
}

/** What the question says after the numbers, a paragraph each. */
function notes({ jobs, stops, busy, fresh }, textured) {
  const baked = idsOf(jobs, 'projection');
  const made = idsOf(jobs, 'mesh');
  const unpainted = boxesOf().filter((p) => baked.has(p.id) && omniChosen(p) && !liveDeps().pending('omnitexture', p)
    && (made.has(p.id) || !omniTextured(p)));
  const [none, noMesh, noBake] = STEPS.map((stage) => stopLine(stops, stage));
  return [
    jobs.length ? 'Only what is missing or out of date is made.' : '',
    made.size && !textured ? 'Textures now is NO: the new 3D models are plain grey, and so are their bakes.' : '',
    none && `Left out: ${none}.`,
    noMesh && `No clean mesh and no bake: ${noMesh}.`,
    noBake && `Not baked: ${noBake}.`,
    busy.length ? `Being worked on already: ${nameList(busy)}.` : '',
    fresh ? `Up to date already: ${plural(fresh, 'prop')}.` : '',
    jobs.length ? 'Omni-Texture and 3D-Refine are not part of this run.' : '',
    unpainted.length ? `Chosen for Omni-Texture, but not painted: ${nameList(unpainted)}. The 3D model’s own texture is baked.` : '',
  ].filter(Boolean);
}

const LINES = {
  mesh: (n) => `3D: models for ${plural(n, 'prop')}`,
  retopo: (n) => `Retopo: clean meshes for ${plural(n, 'prop')}`,
  projection: (n) => `Projection: textures baked for ${plural(n, 'prop')}`,
};

/** The question -> whether to start. */
async function question(plan, textured) {
  const words = notes(plan, textured).map((text) => h('p', { class: 'modal-text' }, text));
  if (!plan.jobs.length) {
    await modal({ title: 'Nothing to make', wide: true, body: words.length ? words : [h('p', { class: 'modal-text' }, 'There are no props yet.')],
      actions: [{ label: 'OK', kind: 'primary', value: null }] }).done;
    return false;
  }
  const m = modal({
    title: 'Start a night run?',
    wide: true,
    body: [
      h('p', { class: 'modal-text' }, 'Spellcast3D makes these one after the other, without asking in between:'),
      h('ul', { class: 'modal-text' }, countsOf(plan.jobs).filter(([, n]) => n).map(([stage, n]) => h('li', null, LINES[stage](n)))),
      ...words,
      h('p', { class: 'hint' }, 'A prop that fails in one step is left out of the steps after it. You can close this page, but leave '
        + 'Spellcast3D’s black console window open. Stop on any of these jobs offers to stop them all.'),
    ],
    actions: [{ label: 'Cancel', value: false }, { label: 'Start', kind: 'primary', value: true }],
  });
  m.dialog.querySelectorAll('.modal-actions .btn')[0].focus();    // (an extra Enter must not start hours of work)
  return (await m.done) === true;
}

/** Queues the run, each job after the ones before it. A step the hub refuses ends it: what was queued goes on, and is told. */
async function queue(jobs, textured) {
  const ids = new Set(jobs.flatMap(([, list]) => list));
  // The models and clean meshes these props are getting already come first; the jobs after them build on them as well.
  // (Omni-Texture doesn't count: without it the model's own texture is baked.)
  const before = store.jobs.filter((j) => ACTIVE_JOB.has(j.status) && ['mesh', 'retopo'].includes(j.stage)
    && j.prop_ids.some((id) => ids.has(id))).map((j) => j.id);
  const made = [];
  let run = made;
  try {
    for (const stage of STEPS) {
      const plan = jobs.filter(([s]) => s === stage);
      if (stage === 'retopo') run = [...before, ...made];
      if (plan.length) await startForAll(stage, plan, stage === 'mesh' && !textured ? { textured: false } : null, run);
    }
  } catch (e) {
    const queued = run === made ? made.length : run.length - before.length;
    if (!queued) throw e;
    await confirmDialog({
      title: 'Only part of the run was started',
      message: [`Started: ${makes(countsOf(jobs.slice(0, queued))).join(', ')}.`,
        `Not started: ${makes(countsOf(jobs.slice(queued))).join(', ')}.`, `The reason: ${e.message || e}`],
      cancel: null,
    });
    return;
  }
  toast(`Started, one after the other: ${makes(countsOf(jobs)).join(', ')}.`, 'success', 9000);
}

async function start() {
  const project = projectId();
  /** Everything saved, and the jobs and props as the hub has them -> the plan; null when it can't be told. */
  const read = async () => {
    if (!(await handWorkSaved())) return null;
    await readAnew();
    return projectId() === project ? planNow() : null;
  };
  const asked = await read();
  const textured = texturesOn('mesh');
  if (!asked || !(await question(asked, textured))) return;
  const models = idsOf(asked.jobs, 'mesh');
  if (boxesOf().some((p) => models.has(p.id) && meshGeometry(p) === 'hi3d') && !(await agreeToHi3d())) return;
  // As things are now: a prop that would get a step the question did not name for it is left out.
  const now = await read();
  if (!now) return;
  const named = Object.fromEntries(STEPS.map((stage) => [stage, idsOf(asked.jobs, stage)]));
  const more = new Set(now.jobs.flatMap(([stage, ids]) => ids.filter((id) => !named[stage].has(id))));
  const jobs = only(now.jobs, (id) => !more.has(id));
  if (jobs.length) await queue(jobs, textured);
  else toast('Nothing was started: the props have changed meanwhile. Press Night run again.', 'warn');
}

let asking = false;    // one question at a time: a double click must not ask, or queue, twice

/** The button beside "Generate All 3D" (mesh.js). sync(): what it would do, in its tooltip. */
export function nightButton() {
  const el = h('button', {
    type: 'button', class: 'btn ghost ms-night',
    onclick: async () => {
      if (asking) return;
      asking = true;
      try {
        await attempt(start);
      } finally {
        asking = false;
      }
    },
  }, icon('clock'), 'Night run…');
  el.sync = () => {
    el.disabled = !boxesOf().length;
    const does = planSummary(planNow().jobs, toolName);
    el.title = 'Makes 3D models, clean meshes and bakes one after the other, without waiting for you. It asks first.'
      + `${does ? `\n${does}` : ''}`;
  };
  return el;
}
