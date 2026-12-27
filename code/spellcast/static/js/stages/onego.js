// "Night run", beside "Generate All 3D": the 3D models, clean meshes and bakes of every prop, queued at once, so the PC
// works through them on its own. Never by itself, and one question first: what will be made, and which props are left
// out, and why. Only what is missing or out of date is made. Nothing the artist worked on by hand is replaced (what
// counts is forall.js'): a painted bake is made again only where its painting goes with it (rules.paintingLost). A prop
// is baked if its clean mesh needs no pick (it has one size, or a picked mesh that stays); of the others the question
// asks whether the run is to pick for them (wantedSize; the hub does it as their bake's turn comes). 3D-Refine and
// Omni-Texture are no part of it. Each job names the ones before it, and the hub leaves out of it the props those did
// not make (chain.py): never a clean mesh or a bake of an older 3D model. A bake that is up to date but was made with
// another Texture size or Quality is made again only where the question's switch for it is on (off at first), and never
// where its painting can't be kept: the question names those.

import { h, plural } from '../dom.js';
import { icon } from '../icons.js';
import { ACTIVE_JOB, boxesOf, jobFor, projectId, store, toolName } from '../store.js';
import { startForAll } from '../actions.js';
import { makes } from '../chain.js';
import { toggle } from '../controls.js';
import { attempt, confirmDialog, modal, toast } from '../ui.js';
import { skippedStages } from '../shell/stages.js';
import { liveDeps, texturesOn } from './common.js';
import { handShaped, nameList, painted, readAnew, STAGES } from './forall.js';
import { handWorkSaved, only } from './handmade.js';
import { agreeToHi3d } from './hi3d.js';
import {
  bakedSize, bakeFresh, bakeSettingsChanged, carryPlan, lodsMissing, meshFresh, meshGeometry, meshPlan,
  omniChosen, omniTextured, otherPainted, paintingLost, planCount,
  planSummary, retopoMethod, retopoMissing, retopoPlan, retopoReady, retopoSizes, retopoSkipped, retopoUsed, retopoVariant,
  tileable,
} from './rules.js';

const STEPS = ['mesh', 'retopo', 'projection'];
const SEVERAL = 'several sizes: pick one in Retopo first';
const OTHER_LOST = 'its other bake has painting of its own, and would be deleted';
const LATER = 'being worked on: press Night run again when that is done';

/** The size to bake a prop with several sizes in: the one picked before, or else baked before, or else the largest. */
function wantedSize(p) {
  const before = [p.retopo?.accepted ? retopoUsed(p) : null, p.projection?.glb ? bakedSize(p) : null];
  return before.find((size) => retopoSizes(p).includes(size)) ?? Math.max(...retopoSizes(p));
}

/** The prop once the clean meshes it lacks are made beside those it has (their files have no names yet). */
const withMissing = (p) => ({ ...p, retopo: { ...p.retopo,
  variants: [...(p.retopo.variants || []), ...retopoMissing(p).map((size) => ({ size, obj: `${size}k, not made yet` }))] } });

/** The prop once its clean mesh of `size` is picked, where it has that one. */
function withPick(p, size) {
  const { obj, stats } = retopoVariant(p, size) || p.retopo;
  return { ...p, retopo: { ...p.retopo, obj, stats, accepted: true } };
}

/**
 * How far one prop goes: {mesh, retopo, projection: whether that step makes something of it, again: its up-to-date
 * bake is made again for its changed settings, refused: '' or why it is not though they changed, stop: null or {at:
 * the step it does not get to, why}, busy: a job of the prop is on its way, keeps: it goes on using the clean mesh it
 * has, remade: its bake is out of date once the run gets there, pick: the size the hub is to pick before that bake,
 * or null, then: the prop as its bake finds it}. deps: common.liveDeps, and skipped: the stages the header's "Skip"
 * passes over, early(prop): a clean mesh or bake of it is on its way that comes before the new 3D model it is getting
 * (tooEarly), anySize: props with several sizes are baked too, in their wantedSize, rebake: bakes made with another
 * Texture size or Quality are made again.
 */
function wayOf(p, deps) {
  const way = { mesh: false, retopo: false, projection: false, stop: null, busy: false, keeps: false, remade: false,
    again: false, refused: '', pick: null, then: p };
  const stop = (at, why) => ({ ...way, stop: { at, why } });
  const coming = (stage) => deps.pending(stage, p);
  // An older job of the prop would do its step too early, on what this run is about to replace, and the plans queue no
  // second one beside it: nothing of the prop is made now.
  const later = () => ({ ...stop('mesh', LATER), mesh: false, retopo: false, busy: false });
  way.busy = [...STEPS, 'omnitexture'].some(coming);
  if (tileable(p)) return stop('mesh', 'a tileable texture');
  if (!coming('mesh') && !meshFresh(p, deps)) {
    if (!p.images?.chosen) return stop('mesh', 'no picture yet');
    if (STAGES.mesh.hand(p)) return stop('mesh', `out of date, but ${STAGES.mesh.handWords} by you`);
    if (!deps.open('mesh')) return stop('mesh', 'the 3D generator can’t work now');
    way.mesh = true;
  }
  if (way.mesh ? coming('retopo') || coming('projection') : deps.early(p)) return later();
  const anew = way.mesh || coming('mesh');
  if (retopoSkipped(p)) return stop('retopo', 'its size boxes in Retopo are empty');
  const sizes = retopoSizes(p);
  const byHand = STAGES.retopo.hand(p);
  // A Retopo job on its way only adds sizes while the prop lacks some (the hub's variants.to_make; with none lacking it
  // makes them all again, and the only size of a prop is picked by itself).
  const adds = coming('retopo') && sizes.length > 1 && retopoMissing(p).length > 0;
  // Its picked clean mesh stays - one of a size it still asks for, or shaped by hand: it can be baked as it is.
  const stays = !anew && (adds || !coming('retopo')) && retopoReady(p) && (handShaped(p) || sizes.includes(retopoUsed(p)));
  // LODs of sizes that are only added to it: they replace nothing, not even of a prop worked on by hand. (A mesh shaped by
  // hand makes way for the only size of a prop; and no LOD is baked beside a bake that stays though it is out of date.)
  const other = otherPainted(p);         // (baking again would delete that bake: otherbake.js)
  const lods = stays && sizes.length > 1 && (bakeFresh(p) || (!paintingLost(p) && !other))
    && lodsMissing(withMissing(p)).some((size) => !retopoVariant(p, size));
  if (!coming('retopo') && (anew || retopoMissing(p).length)) {
    if (deps.skipped.includes('retopo')) { if (!stays) return stop('retopo', 'Retopo is skipped in the header'); }
    else if (byHand && !lods) { if (!stays) return stop('retopo', STAGES.retopo.handWords); }
    else if (!deps.open('retopo', retopoMethod(p)) || !deps.open('retopo', 'imesh')) {
      if (!stays) return stop('retopo', 'its retopology tool can’t work now');
    } else way.retopo = true;
  }
  way.keeps = stays || (!anew && !coming('retopo') && !way.retopo);
  way.remade = !way.keeps || coming('omnitexture');
  if ((way.retopo || adds) && way.keeps) way.then = withMissing(p);
  if (coming('projection')) return way.retopo && (!way.keeps || lods) ? later() : way;
  // (a clean mesh being made anew gets the name of the one the painting is on)
  const loses = () => painted(p) && (!way.keeps || !!paintingLost(way.then));
  const lossWords = p.projection?.settings?.keep_painting === false ? 'its bake is painted, and Keep my painting is off'
    : 'its painting can’t be kept';
  const changed = !way.remade && !deps.skipped.includes('projection') && retopoReady(p) && bakeFresh(p) && bakeSettingsChanged(p);
  if (changed) way.refused = loses() ? lossWords : other ? OTHER_LOST : '';
  const again = !!deps.rebake && changed && !way.refused;
  if (!way.remade && !again && bakeFresh(p) && !lodsMissing(way.then).length) return way;
  if (deps.skipped.includes('projection')) return stop('projection', 'Projection is skipped in the header');
  if (!again && sizes.length !== 1 && !stays) {
    // (A picked mesh of a size it no longer asks for stays picked beside the new ones: only the artist replaces it.)
    const picked = !anew && retopoReady(p) && !sizes.includes(retopoUsed(p));
    if (!deps.anySize || picked || !sizes.length) return stop('projection', SEVERAL);
    way.pick = wantedSize(p);
    way.remade = true;
    if (way.keeps) way.then = withPick(p, way.pick);
  }
  if (loses() && (way.remade || !bakeFresh(p))) return stop('projection', lossWords);
  if (other && (way.remade || !bakeFresh(p))) return stop('projection', OTHER_LOST);
  if (way.keeps && way.then.retopo?.stats?.has_uv === false) return stop('projection', 'its clean mesh has no UVs');
  if (!deps.open('projection', 'imesh')) return stop('projection', 'the baking tool can’t work now');
  way.again = again;
  if ((way.remade || again) && p.projection?.glb) way.then = { ...way.then, projection: { ...p.projection, stale: true } };
  way.projection = true;
  return way;
}

/**
 * The run for `boxes` -> {jobs: [[stage, ids, tool, params?], ...] in their order (rules.js' own plans), picks: {prop id:
 * the size its bake is to pick}, stops: [{prop, at, why}], busy: [prop]: at work already, fresh: how many props lack
 * nothing, refused: like stops, the up-to-date bakes with other settings that are not made again for their painting}.
 */
export function nightPlan(boxes, deps) {
  const ways = new Map(boxes.map((p) => [p.id, wayOf(p, deps)]));
  const goes = (stage) => boxes.filter((p) => ways.get(p.id)[stage]);
  // What each plan sees on its way: the steps before its own too - but no clean mesh of a prop that keeps the one it has
  // (nor one that a job from before the run adds).
  const then = (own) => ({ ...deps, pending: (stage, p) => {
    const way = ways.get(p.id);
    if (stage === 'retopo' && own !== stage && way.keeps) return false;
    return deps.pending(stage, p) || (stage !== own && way[stage]);
  } });
  const bakes = (again) => carryPlan('projection', goes('projection').map((p) => ways.get(p.id)).filter((way) => way.again === again)
    .map((way) => way.then), { ...then('projection'), sizeSet: true });
  const jobs = [
    ...meshPlan(goes('mesh'), deps),
    ...retopoPlan(goes('retopo'), then('retopo')),
    ...bakes(false),
    // (in a job of their own: "again" bakes an up-to-date prop anew, and is said of all the props of a job)
    ...bakes(true).map(([stage, ids, tool]) => [stage, ids, tool, { again: true }]),
  ];
  const works = (p) => STEPS.some((stage) => ways.get(p.id)[stage]);
  return {
    jobs,
    picks: Object.fromEntries(goes('projection').filter((p) => ways.get(p.id).pick !== null).map((p) => [p.id, ways.get(p.id).pick])),
    stops: boxes.filter((p) => ways.get(p.id).stop).map((prop) => ({ prop, ...ways.get(prop.id).stop })),
    busy: boxes.filter((p) => ways.get(p.id).busy && !works(p)),
    refused: boxes.filter((p) => ways.get(p.id).refused && !ways.get(p.id).stop).map((prop) => ({ prop, at: 'projection', why: ways.get(prop.id).refused })),
    fresh: boxes.filter((p) => !works(p) && !ways.get(p.id).stop && !ways.get(p.id).busy && !ways.get(p.id).refused).length,
  };
}

/** A retopology or bake of the prop was queued before the 3D model it is getting, so it works on the one before that. */
function tooEarly(p) {
  const at = (stage) => store.jobs.indexOf(jobFor(stage, p.id)?.job);       // (the newest first; -1: none)
  return at('mesh') >= 0 && Math.max(at('retopo'), at('projection')) > at('mesh');
}

const nightDeps = () => ({ ...liveDeps(), skipped: skippedStages(), early: tooEarly });
const planNow = (anySize, rebake = false) => nightPlan(boxesOf(), { ...nightDeps(), anySize, rebake });
const countsOf = (jobs) => STEPS.map((stage) => [stage, planCount(jobs, stage)]);
const idsOf = (jobs, stage) => new Set(jobs.filter(([s]) => s === stage).flatMap(([, ids]) => ids));

/** "A and B (no picture yet); C (a tileable texture)": the props that stop at one of `at`, by reason; '' for none. */
function stopLine(stops, at) {
  const here = stops.filter((s) => at === s.at);
  return [...new Set(here.map((s) => s.why))].map((why) => `${nameList(here.filter((s) => s.why === why).map((s) => s.prop))} (${why})`).join('; ');
}

/** What the question says after the numbers, a paragraph each. */
function notes({ jobs, stops, refused, busy, fresh }, textured) {
  const baked = idsOf(jobs, 'projection');
  const made = idsOf(jobs, 'mesh');
  const unpainted = boxesOf().filter((p) => baked.has(p.id) && omniChosen(p) && !liveDeps().pending('omnitexture', p)
    && (made.has(p.id) || !omniTextured(p)));
  const withPaint = boxesOf().filter((p) => baked.has(p.id) && !lodsAlone(jobs).has(p.id) && painted(p));
  const [none, noMesh, noBake] = STEPS.map((stage) => stopLine(stops, stage));
  return [
    jobs.length ? `Only what is missing or out of date is made${bakedAgain(jobs).size ? ', besides the bakes switched on below' : ''}.` : '',
    made.size && !textured ? 'Textures now is NO: the new 3D models are plain grey, and so are their bakes.' : '',
    none && `Left out: ${none}.`,
    noMesh && `No clean mesh and no bake: ${noMesh}.`,
    noBake && `Not baked: ${noBake}.`,
    refused.length ? `Texture size or Quality changed, but not baked again: ${stopLine(refused, 'projection')}.` : '',
    withPaint.length ? `Baked again with what you painted on the bake: ${nameList(withPaint)}.` : '',
    busy.length ? `Being worked on already: ${nameList(busy)}.` : '',
    fresh ? `Up to date already: ${plural(fresh, 'prop')}.` : '',
    jobs.length ? 'Omni-Texture and 3D-Refine are not part of this run.' : '',
    unpainted.length ? `Chosen for Omni-Texture, but not painted: ${nameList(unpainted)}. The 3D model’s own texture is baked.` : '',
  ].filter(Boolean);
}

const LINES = {
  mesh: (n) => `3D: models for ${plural(n, 'prop')}`,
  retopo: (n) => `Retopo: clean meshes for ${plural(n, 'prop')}`,
  projection: (n, lods) => `Projection: ${[n > lods && `textures baked for ${plural(n - lods, 'prop')}`,
    lods && `only the LODs baked for ${plural(lods, 'prop')}, whose bake stays`].filter(Boolean).join('; ')}`,
};
/** The props whose up-to-date bake the run makes again. */
const bakedAgain = (jobs) => new Set(jobs.flatMap(([, ids, , params]) => (params?.again ? ids : [])));
/** The props of the run that get LODs alone. */
const lodsAlone = (jobs) => new Set(jobs.flatMap(([, , , params]) => params?.only_lods || []));

/**
 * The question -> {anySize: props with several sizes are baked too, rebake: bakes with other settings are made again},
 * or null: not to start. planFor(anySize, rebake): the run so. Each switch is asked only where it changes the run.
 */
async function question(planFor, textured) {
  const several = boxesOf().filter((p) => p.id in planFor(true, false).picks);
  const changed = bakedAgain(planFor(true, true).jobs);
  const renewable = boxesOf().filter((p) => changed.has(p.id));
  let anySize = several.length > 0;
  let rebake = false;
  const plan = () => planFor(anySize, rebake);
  const wordsNow = () => notes(plan(), textured).map((text) => h('p', { class: 'modal-text' }, text));
  if (!plan().jobs.length && !renewable.length) {
    const words = wordsNow();
    await modal({ title: 'Nothing to make', wide: true, body: words.length ? words : [h('p', { class: 'modal-text' }, 'There are no props yet.')],
      actions: [{ label: 'OK', kind: 'primary', value: null }] }).done;
    return null;
  }
  const makesNow = h('div');
  const m = modal({
    title: 'Start a night run?',
    wide: true,
    className: 'forall-dialog',
    body: [
      makesNow,
      several.length ? toggle(true, (on) => { anySize = on; sync(); },
        'Props with several sizes: use the size you picked before, else the largest',
        `${nameList(several)}. The size is picked in Retopo for you and baked. If it can’t be made, the prop is not baked. `
          + 'Off: these props wait until you pick a size.') : null,
      renewable.length ? toggle(false, (on) => { rebake = on; sync(); },
        'Also bake again the props whose Texture size or Quality you changed',
        `${nameList(renewable)}. Their bakes are up to date, but were made with other settings. What you painted on a bake `
          + 'goes onto the new one. Off: these bakes stay as they are.') : null,
      h('p', { class: 'hint' }, 'A prop that fails in one step is left out of the steps after it. You can close this page, but leave '
        + 'Spellcast3D’s black console window open. Stop on any of these jobs offers to stop them all.'),
    ],
    actions: [{ label: 'Cancel', value: false }, { label: 'Start', kind: 'primary', value: true }],
  });
  const [cancelBtn, startBtn] = m.dialog.querySelectorAll('.modal-actions .btn');
  function sync() {
    const { jobs } = plan();
    makesNow.replaceChildren(
      h('p', { class: 'modal-text' }, jobs.length ? 'Spellcast3D makes these one after the other, without asking in between:'
        : `Nothing to make while the ${several.length && renewable.length ? 'switches below are' : 'switch below is'} off.`),
      h('ul', { class: 'modal-text' }, countsOf(jobs).filter(([, n]) => n).map(([stage, n]) => h('li', null, LINES[stage](n, lodsAlone(jobs).size)))),
      ...wordsNow(),
    );
    startBtn.disabled = !jobs.length;
  }
  sync();
  cancelBtn.focus();       // (an extra Enter must not start hours of work)
  return (await m.done) === true ? { anySize, rebake } : null;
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

/** `jobs`, the bakes with the sizes the hub is to pick for their props. */
const withPicks = (jobs, picks) => jobs.map(([stage, ids, tool, params]) => {
  const own = stage === 'projection' ? ids.filter((id) => id in picks).map((id) => [id, picks[id]]) : [];
  return [stage, ids, tool, own.length ? { ...params, pick: Object.fromEntries(own) } : params];
});

async function start() {
  const project = projectId();
  /** Everything saved, and the jobs and props as the hub has them -> whether they could be read. */
  const read = async () => {
    if (!(await handWorkSaved())) return false;
    await readAnew();
    return projectId() === project;
  };
  if (!(await read())) return;
  const plans = new Map();
  const planFor = (anySize, rebake) => {
    const key = `${anySize} ${rebake}`;
    if (!plans.has(key)) plans.set(key, planNow(anySize, rebake));
    return plans.get(key);
  };
  for (const anySize of [true, false]) for (const rebake of [true, false]) planFor(anySize, rebake);   // (as things are now)
  const textured = texturesOn('mesh');
  const answer = await question(planFor, textured);
  if (!answer) return;
  const asked = planFor(answer.anySize, answer.rebake);
  const models = idsOf(asked.jobs, 'mesh');
  if (boxesOf().some((p) => models.has(p.id) && meshGeometry(p) === 'hi3d') && !(await agreeToHi3d())) return;
  // As things are now: a prop that would get a step the question did not name for it is left out, and so is one whose bake
  // would be replaced after the question said that it stays.
  if (!(await read())) return;
  const now = planNow(answer.anySize, answer.rebake);
  const named = Object.fromEntries(STEPS.map((stage) => [stage, idsOf(asked.jobs, stage)]));
  const stays = lodsAlone(asked.jobs);
  const more = new Set(now.jobs.flatMap(([stage, ids]) => ids.filter((id) => !named[stage].has(id)
    || (stage === 'projection' && stays.has(id) && !lodsAlone(now.jobs).has(id)))));
  const jobs = withPicks(only(now.jobs, (id) => !more.has(id)), now.picks);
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
    const does = planSummary(planNow(true).jobs, toolName);
    el.title = 'Makes 3D models, clean meshes and bakes one after the other, without waiting for you. It asks first.'
      + `${does ? `\n${does}` : ''}`;
  };
  return el;
}
