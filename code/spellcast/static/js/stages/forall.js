// One prop's settings for all the others: "Use these settings for all props" under the 3D and the bake settings, "Use
// these sizes for all props" in Retopo. One question comes first (question): what is set, which props lose settings of
// their own, which are left as they are and why, and - since a changed setting alone makes nothing again - whether to
// make these props again now. What the artist made by hand is left out of that unless they say so there, and a prop the
// question did not name is not touched. Seeds, prompts, the retopo method, the refine passes and the example pictures
// are each prop's own: never taken over.
// Also "Include all | Skip all" over the props (allChoice), for the stages with a choice on each tile.

import { h, plural } from '../dom.js';
import { icon } from '../icons.js';
import { boxesOf, emit, getProp, projectId } from '../store.js';
import { flushSettings, hasUnsaved, pollJobs, queueSettings, reloadProject, startForAll } from '../actions.js';
import { isSwapping } from './otherbake.js';
import { pending as savesOnTheirWay } from '../pending.js';
import { toggle } from '../controls.js';
import { attempt, modal, toast } from '../ui.js';
import { liveDeps, modelHeld, texturesOn } from './common.js';
import { agreeToHi3d } from './hi3d.js';
import {
  bakeBefore, DEFAULT_DETAIL, effectiveViews, meshPlan, otherPainted, paintingLost, planCount, refinedModels, retopoBoxes,
  retopoFresh, retopoPlan, retopoSizeName, retopoSizes, retopoSkipped, retopoUnpicked, SHAPED_OBJ, tileable,
} from './rules.js';

/**
 * The settings taken over, with what a prop that has none saved is made with (projects.STAGE_DEFAULTS; tests/test_web.py
 * compares them). Retopo's are its sizes (takenOver). "Keep my painting" is not one: it is about what was painted on that
 * prop.
 */
export const SHARED = {
  mesh: { geometry: 'pixal3d', resolution: 1536, decimation_target: DEFAULT_DETAIL, texture_size: 4096 },
  projection: {
    texture_size: 4096, quality: 2, ray_distance: null, ao: true, normal_y: 'opengl', tangent_basis: 'mikk',
    hard_edge_angle: 60, repack_uvs: true, height: false, export_fbx: true, export_obj: true, lods: false,
  },
};

const K = { 512: '512', 1024: '1K', 2048: '2K', 4096: '4K' };
const onOff = (on) => (on ? 'on' : 'off');

// Per stage: the words of its button and its question; says(values): the settings that count, in one line; hand(prop):
// something the artist made by hand that making the prop again replaces, or puts out of date; whose(names): the props it
// would make again; does(values, props): what that comes to; loses(set): what the new settings alone change at once.
export const painted = (p) => !!p.projection?.painted;
/** Baking the prop again would lose what was painted on its bake (rules.paintingLost). */
const losesPainting = (p) => paintingLost(p, liveDeps().pending) !== '';
const shapedIn = (made) => (made?.variants || []).some((v) => v.obj === SHAPED_OBJ);
export const handShaped = (p) => shapedIn(p.retopo);
// (one set aside while the prop is on another method: a new 3D model puts it out of date too)
const handShapedOnce = (p) => handShaped(p) || Object.values(p.retopo?.kept || {}).some(shapedIn);
/** The other views of a prop, which Hi3D does not read. */
const viewsUnused = (values, props) => {
  const several = values.geometry === 'hi3d' ? props.filter((p) => effectiveViews(p.images).length >= 2) : [];
  return several.length ? ` Hi3D works from the front picture alone: the other views of ${nameList(several)} are not used.` : '';
};
export const STAGES = {
  mesh: {
    button: 'Use these settings for all props',
    title: 'Gives every other prop this Shape, Quality, High-poly detail and Texture size. It asks first. Seeds stay as they are.',
    ask: (name) => `Use ${name}’s 3D settings for all props?`,
    says: (v) => `Shape ${v.geometry === 'hi3d' ? 'Hi3D' : 'Pixal3D'}, Quality ${v.resolution === 1024 ? 'Standard 1K' : 'High 1.5K'}, `
      + `High-poly detail ${v.decimation_target.toLocaleString('en-US')} tris, Texture size ${K[v.texture_size] || v.texture_size}. Each prop keeps its own seed.`,
    again: (n) => `make ${plural(n, '3D model')} again now`,
    whose: (names) => `Would be made again: ${names}.`,
    does: (values, props) => `Making a 3D model again replaces it${texturesOn('mesh') ? '' : ' with one without textures (Textures now: NO)'}. `
      + 'The old models cannot be brought back. Their clean meshes, Omni-Textures and bakes are then out of date.'
      + viewsUnused(values, props),
    hand: (p) => !!p.mesh?.sculpted || refinedModels(p).length > 0 || p.omnitexture?.painted === true
      || (p.omnitexture?.repaints || []).length > 0 || handShapedOnce(p) || painted(p),
    handWords: 'worked on or refined',
    handHint: 'What you brushed, refined or painted on them is replaced, or no longer fits.',
    what: 'settings',
    done: '3D settings',
  },
  retopo: {
    button: 'Use these sizes for all props',
    title: 'Gives every other prop the sizes on this prop’s tile. It asks first. Methods and seeds stay as they are.',
    none: 'Type a size into a box on this prop’s tile first',
    ask: (name) => `Use ${name}’s sizes for all props?`,
    says: (v) => `${v.sizes.map(retopoSizeName).join(', ')} vertices. Each prop keeps its own method and seed.`,
    again: (n) => `make the clean meshes ${plural(n, 'prop')} ${n === 1 ? 'lacks' : 'lack'} now`,
    whose: (names) => `Clean meshes would be made for ${names}.`,
    does: () => 'Up-to-date clean meshes in these sizes are not made again.',
    loses: () => 'Props may switch to another clean mesh. Their bakes are then out of date.',
    handOnly: (left) => `${left.length ? 'Of the props that can be changed, only those' : 'Only props'} you painted or shaped by hand `
      + 'have other sizes. Switch them on below.',
    hand: (p) => painted(p) || handShaped(p),
    handWords: 'painted or shaped by hand',
    handHint: 'With other sizes they may switch to another clean mesh. A painted bake is then out of date.',
    what: 'sizes',
    done: 'Sizes',
  },
  projection: {
    button: 'Use these settings for all props',
    title: 'Gives every other prop these bake settings, the ones under Advanced too. It asks first.',
    ask: (name) => `Use ${name}’s bake settings for all props?`,
    says: (v) => `Texture size ${K[v.texture_size] || v.texture_size}, Quality ${{ 1: 'Fast', 2: 'Good', 3: 'Best' }[v.quality] || v.quality}, `
      + `Ray distance ${v.ray_distance == null ? 'automatic' : `${v.ray_distance} %`}, Ambient occlusion ${onOff(v.ao)}, Normal map for `
      + `${v.normal_y === 'directx' ? 'DirectX' : 'OpenGL'}, LODs ${onOff(v.lods)}, and everything under Advanced.`,
    again: (n) => `bake ${plural(n, 'prop')} again now`,
    whose: (names) => `Would be baked again: ${names}.`,
    does: () => 'Props that are baked keep their old bake until they are baked again.',
    loses: (set) => {
      const n = set.filter(({ prop, patch }) => patch.lods === false && prop.projection?.lods?.length).length;
      return n ? `LODs you baked for ${plural(n, 'prop')} are no longer exported.` : '';
    },
    hand: (p) => losesPainting(p) || otherPainted(p),
    handWords: 'painted',
    handHint: 'Their painting doesn’t fit the new bake, or Keep my painting is off: it is replaced, all or in part. Or '
      + 'their other bake has painting of its own: that bake is deleted, with its painting.',
    what: 'settings',
    done: 'Bake settings',
  },
};

/** What the prop's stage gives the others: {key: value}; null when it has nothing to give (Retopo without a size). */
export function takenOver(stage, prop) {
  if (stage === 'retopo') {
    const sizes = retopoSizes(prop);
    return sizes.length ? { sizes: [...sizes], size_boxes: [...retopoBoxes(prop)] } : null;
  }
  const own = prop[stage]?.settings || {};
  return Object.fromEntries(Object.entries(SHARED[stage]).map(([key, unset]) => [key, own[key] ?? unset]));
}

/** Of `values`, those the prop has otherwise. */
function differing(stage, prop, values) {
  if (stage === 'retopo') {
    const asked = (sizes) => [...sizes].sort((a, b) => a - b).join();
    return asked(retopoSizes(prop)) === asked(values.sizes) ? {} : values;
  }
  const has = takenOver(stage, prop);
  return Object.fromEntries(Object.entries(values).filter(([key, value]) => has[key] !== value));
}

/** The prop as it is once `patch` is saved. */
const withSettings = (stage, prop, patch) => ({ ...prop, [stage]: { ...prop[stage], settings: { ...prop[stage]?.settings, ...patch } } });

/** The jobs that make `boxes` again (Retopo: make the sizes they lack), as startForAll takes them. */
function againPlan(stage, boxes, deps) {
  if (stage === 'mesh') return meshPlan(boxes.filter((b) => b.mesh?.glb), deps, { again: true });
  if (stage === 'retopo') return retopoPlan(boxes, deps);
  if (!deps.open('projection', 'imesh')) return [];
  const ids = boxes.filter((b) => b.projection?.glb && b.mesh?.glb && !retopoSkipped(b) && retopoFresh(b)
    && !retopoUnpicked(b) && b.retopo.stats?.has_uv !== false).map((b) => b.id);
  // (again: the bake itself anew, not only LODs it lacks; the hub's adapters/projection.py)
  return ids.length ? [['projection', ids, 'imesh', { again: true }]] : [];
}

/**
 * What using `source`'s settings of `stage` for `boxes` comes to, `withHand`: for what the artist made by hand too ->
 * {values, set: [{prop, patch}], left: [{prop, why}], others: how many props besides `source` can be changed, plan: the
 * jobs that make them again, hand: the props that only `withHand` adds}. held(id): a job has the prop.
 */
export function planForAll(stage, source, boxes, { deps, held, withHand = false }) {
  const values = takenOver(stage, source);
  if (!values) return null;
  const left = [];
  const may = [];
  for (const prop of boxes) {
    const why = tileable(prop) ? 'a tileable texture' : held(prop.id) ? 'being worked on'
      : stage === 'retopo' && retopoSkipped(prop) ? 'its boxes are empty: skipped' : '';
    if (!why) may.push(prop);
    else if (prop.id !== source.id) left.push({ prop, why });
  }
  const { hand } = STAGES[stage];
  const work = (props) => {
    const set = [];
    const then = props.map((prop) => {
      const patch = prop.id === source.id ? {} : differing(stage, prop, values);
      if (!Object.keys(patch).length) return prop;
      set.push({ prop, patch });
      return withSettings(stage, prop, patch);
    });
    return { set, then };
  };
  // Retopo: the sizes alone can change the clean mesh in use (projects._use_the_only_size), so they wait for the yes too.
  const { set, then } = work(stage === 'retopo' && !withHand ? may.filter((p) => !hand(p)) : may);
  const again = (props) => againPlan(stage, props, deps);
  const all = work(may);
  const touched = new Set([...again(all.then).flatMap(([, ids]) => ids), ...(stage === 'retopo' ? all.set.map((s) => s.prop.id) : [])]);
  return {
    values, set, left, others: may.filter((p) => p.id !== source.id).length,
    plan: again(withHand ? then : then.filter((p) => !hand(p))),
    // (with the settings it is to get: a painting that fits a 4K bake may not fit a 1K one)
    hand: all.then.filter((p) => hand(p) && touched.has(p.id)),
  };
}

/** "Barrel, Chest and 4 more": at most `most` names. */
export function nameList(props, most = 6) {
  const names = props.map((p) => p.name || 'Unnamed prop');
  if (names.length > most) return `${names.slice(0, most - 1).join(', ')} and ${names.length - most + 1} more`;
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names.join('');
}

let asking = false;    // one question at a time: a double click must not ask twice

/** Asks, then gives the settings of the prop `id` to the others and makes them again if the artist wants that. */
async function ask(stage, id) {
  if (asking) return;
  asking = true;
  try {
    await attempt(() => run(stage, id));
  } finally {
    asking = false;
  }
}

/** The jobs and the props as the hub has them: a job begun in another tab, or a bake painted there, counts too. */
export async function readAnew() {
  const known = await pollJobs();
  await reloadProject();
  if (!known) throw new Error('Could not check which props are being worked on, so nothing was changed. Try again in a moment.');
}

async function run(stage, id) {
  const words = STAGES[stage];
  const project = projectId();
  // A stroke made a moment ago counts as painting: it is in its file, and noted on its prop, before anything is asked.
  await flushSettings();
  await savesOnTheirWay.flushAll();
  const { paintingNow, savePaintings } = await import('./paintbar.js');
  await savePaintings();
  if (savesOnTheirWay.size || paintingNow()) {
    toast('Something you painted or sculpted is not saved yet, so nothing was changed. Try again in a moment.', 'warn');
    return;
  }
  await readAnew();
  const here = () => projectId() === project && !!getProp(id);
  const now = (hand) => planForAll(stage, getProp(id), boxesOf(), { deps: liveDeps(), held: modelHeld, withHand: hand });
  const first = here() ? now(false) : null;
  if (!first) return;
  if (!first.set.length && !first.plan.length && !first.hand.length) {
    toast(nothingToSet(words, first) + leftLine(first.left), 'info');
    return;
  }

  const asked = await question(words, stage, getProp(id), first, now(true));
  if (!asked) return;
  const { again, withHand, named } = asked;
  // As things are now: a job may have begun on a prop, or one was painted or deleted, while the question was open.
  await readAnew();
  let plan = here() ? answered(stage, id, now, asked, first) : null;
  if (!plan) return;
  if (stage === 'mesh' && first.values.geometry === 'hi3d'
    && ((again && plan.jobs.length) || plan.set.some(({ patch }) => patch.geometry))) {
    if (!(await agreeToHi3d())) return;    // (Hi3D's models are here, or on their way)
    await readAnew();
    plan = here() ? answered(stage, id, now, asked, first) : null;
    if (!plan) return;
  }
  if (stage === 'projection' && plan.set.some(({ prop }) => isSwapping(prop.id))) {
    toast('A prop is still going to its other bake, so nothing was changed. Try again in a moment.', 'warn');
    return;
  }
  for (const { prop, patch } of plan.set) queueSettings(prop.id, stage, patch);
  emit('project', { hard: false });
  await flushSettings();
  if (plan.set.length && !hasUnsaved()) await reloadProject();      // what the hub took of it
  if (projectId() !== project) return;
  const took = hasUnsaved() ? [] : plan.set.filter(({ prop }) => getProp(prop.id)
    && !Object.keys(differing(stage, getProp(prop.id), first.values)).length);
  const refused = new Set(plan.set.filter((s) => !took.includes(s)).map((s) => s.prop.id));
  const yes = withHand && stage === 'projection' ? stampsOf(first.hand) : {};
  const jobs = again ? withYes(only(plan.jobs, (x) => !refused.has(x)), yes) : [];
  const said = [];
  if (took.length) said.push(`${words.done} set for ${plural(took.length, 'prop')}.`);
  if (again && !jobs.length) said.push('Nothing was made again.');
  else if (!again && !plan.set.length) said.push('Nothing was changed.');
  if (!refused.size) {
    const byHand = plan.hand.filter((p) => !withHand || !named.hand.has(p.id));
    const left = [...plan.left, ...(stage === 'retopo' ? byHand.map((prop) => ({ prop, why: words.handWords })) : [])];
    if (said.length || (byHand.length && stage === 'retopo')) said.push(leftLine(left).trim());
    if (again && byHand.length && stage !== 'retopo') said.push(`Not made again: ${nameList(byHand)} (${words.handWords}).`);
  }
  const line = said.filter(Boolean).join(' ');
  if (line) toast(line, took.length ? 'success' : 'info', 9000);
  if (jobs.length) await startForAll(stage, jobs, stage === 'mesh' && !texturesOn('mesh') ? { textured: false } : null);
}

/**
 * {prop id: {shown?, other?}}: which paintings a "yes, replace it" is about, by their stamps - the one on the bake shown,
 * the one on its other bake -, as far as baking the prop again loses them.
 */
export const stampsOf = (props) => Object.fromEntries(props.map((p) => [p.id, {
  ...(painted(p) && losesPainting(p) ? { shown: p.projection.painted } : {}),
  ...(otherPainted(p) ? { other: bakeBefore(p).painted } : {}),
}]).filter(([, stamps]) => Object.keys(stamps).length));

/** The hub's parameters for the yes to the paintings in `stamps` of the props `ids`. */
export function yesParams(ids, stamps) {
  const said = (which) => ids.filter((id) => stamps[id]?.[which]).map((id) => [id, stamps[id][which]]);
  return Object.fromEntries([['replace_painting', said('shown')], ['replace_other', said('other')]]
    .filter(([, yes]) => yes.length).map(([param, yes]) => [param, Object.fromEntries(yes)]));
}

/**
 * `plan` with the artist's yes to replacing the paintings in `stamps` (stampsOf, as the question was asked). The hub
 * replaces no other: not one that was painted on since (adapters/projection.py).
 */
export const withYes = (plan, stamps) => plan.map(([stage, ids, tool, params]) => {
  const yes = stage === 'projection' ? yesParams(ids.filter((id) => !params?.only_lods?.includes(id)), stamps) : {};
  const all = Object.keys(yes).length ? { ...params, ...yes } : params;
  return [stage, ids, tool, ...(all ? [all] : [])];
});

/** `plan` (planForAll's jobs) for the props `keep` accepts alone. */
const only = (plan, keep) => plan.map(([s, ids, ...rest]) => [s, ids.filter(keep), ...rest]).filter(([, ids]) => ids.length);

/**
 * What is to be done now that the question is answered (`asked`: question()): planForAll's plan as things are now, less
 * every prop the question did not name -> {set, jobs, left, hand}; null, and said, when the settings it was about are
 * others by now.
 */
function answered(stage, id, now, { withHand, named }, first) {
  if (JSON.stringify(takenOver(stage, getProp(id))) !== JSON.stringify(first.values)) {
    toast(`The ${STAGES[stage].what} of ${getProp(id).name || 'this prop'} are others by now, so nothing was changed. `
      + 'Press the button again.', 'warn');
    return null;
  }
  const plan = now(withHand);
  // Painted or shaped since: the switch did not name it.
  const unnamed = new Set(plan.hand.filter((p) => !named.hand.has(p.id)).map((p) => p.id));
  return {
    ...plan,
    set: plan.set.filter(({ prop }) => named.set.has(prop.id) && !(stage === 'retopo' && unnamed.has(prop.id))),
    jobs: only(plan.plan, (x) => named.jobs.has(x) && !unnamed.has(x)),
  };
}

/**
 * The question. `first`: what is done without the props worked on by hand, `all`: with them -> null, or {again: make
 * them again too, withHand, named: the ids of the props it was about: {set, jobs, hand}}.
 */
async function question(words, stage, source, first, all) {
  let withHand = false;
  const shown = () => (withHand ? all : first);
  const setLine = h('p', { class: 'modal-text' });
  const losesLine = h('p', { class: 'modal-text' });
  const doesLine = h('p', { class: 'modal-text' });
  const handSwitch = first.hand.length ? toggle(false, (on) => { withHand = on; sync(); },
    `Also ${nameList(first.hand, Infinity)}, which you ${words.handWords}`, words.handHint) : null;
  const left = leftLine(first.left).trim();
  const m = modal({
    title: words.ask(source.name || 'this prop'),
    wide: true,
    className: 'forall-dialog',
    body: [
      h('p', { class: 'modal-text' }, words.says(first.values)),
      setLine,
      losesLine,
      left ? h('p', { class: 'modal-text' }, left) : null,
      doesLine,
      handSwitch,
      h('p', { class: 'hint' }, 'Ctrl+Z does not bring the old settings back.'),
    ].filter(Boolean),
    actions: [{ label: 'Cancel', value: null }, { label: 'Use them', value: 'use' }, { label: 'Again', kind: 'primary', value: 'again' }],
  });
  const [cancelBtn, useBtn, againBtn] = m.dialog.querySelectorAll('.modal-actions .btn');
  function sync() {
    const { set, plan, values } = shown();
    const n = planCount(plan, stage);
    const props = set.map((s) => s.prop);
    setLine.textContent = props.length ? `Replaces the ${words.what} of ${plural(props.length, 'prop')}: ${nameList(props)}.`
      : words.handOnly && all.set.length ? words.handOnly(first.left) : nothingToSet(words, first);
    losesLine.textContent = words.loses?.(set) || '';
    losesLine.hidden = !losesLine.textContent;
    useBtn.hidden = !props.length;
    againBtn.hidden = !n;
    doesLine.hidden = !n;
    const made = idsOf(shown());
    const anew = boxesOf().filter((p) => made.has(p.id));
    // (the prop shown is one of "all": named first, so the yes is for it too)
    const names = nameList([...anew.filter((p) => p.id === source.id).map((p) => ({ name: `${p.name || 'this prop'} itself` })),
      ...anew.filter((p) => p.id !== source.id)]);
    doesLine.textContent = `${words.whose(names)} ${words.does(values, anew)}`;
    const act = words.again(n);
    againBtn.textContent = props.length ? `Use them and ${act}` : `${act[0].toUpperCase()}${act.slice(1)}`;
  }
  sync();
  cancelBtn.focus();       // (an extra Enter must not replace anything)
  const answer = await m.done;
  if (!answer) return null;
  const { set } = shown();
  return {
    again: answer === 'again', withHand,
    named: { set: new Set(set.map((s) => s.prop.id)), jobs: idsOf(shown()), hand: new Set(first.hand.map((p) => p.id)) },
  };
}

const idsOf = (plan) => new Set((plan?.plan || []).flatMap(([, ids]) => ids));

/** Why no prop's settings are replaced. Those left as they are may well have others: nothing is said of them. */
function nothingToSet(words, { others, left }) {
  if (!others) return 'None of the other props can be changed now.';
  return `The other props${left.length ? ' that can be changed' : ''} have these ${words.what} already.`;
}

/** " Left as they are: Crate (being worked on), Tiles (a tileable texture)." or ''. */
function leftLine(left) {
  if (!left.length) return '';
  const whys = [...new Set(left.map((l) => l.why))];
  return ` Left as they are: ${whys.map((why) => `${nameList(left.filter((l) => l.why === why).map((l) => l.prop))} (${why})`).join('; ')}.`;
}

/**
 * The button under the settings of the prop `id`. sync(prop): hidden while there is no other prop, and unpressable while
 * the prop has nothing to give.
 */
export function forAllButton(stage, id) {
  const words = STAGES[stage];
  const el = h('button', { type: 'button', class: 'btn ghost small forall-btn', onclick: () => ask(stage, id) },
    icon('copy'), words.button);
  el.sync = (prop) => {
    el.hidden = tileable(prop) || !boxesOf().some((b) => b.id !== id && !tileable(b));
    const none = !takenOver(stage, prop);
    el.disabled = none;
    el.title = none ? words.none : words.title;
  };
  return el;
}

// ---- "Include all | Skip all" ---------------------------------------------------------------------------------------

/**
 * The two buttons over the props of a stage with a choice on each tile (view.allChoice; shell/column.js): {include, skip:
 * whether each would change a prop}, null with fewer than two props to choose from. offers(prop): its tile has the
 * choice; can(prop): it can be included; held(prop): a job keeps it as it is; chosen(prop).
 */
export function allChoice(boxes, { offers, can = () => true, held = () => false, chosen }) {
  const open = boxes.filter(offers);
  const free = open.filter((p) => !held(p));
  return open.length < 2 ? null : { include: free.some((p) => !chosen(p) && can(p)), skip: free.some(chosen) };
}
