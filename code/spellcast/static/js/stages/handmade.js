// The buttons for every prop ("Generate All 3D", "Retopo All", "Bake 3 props" and the calls to action that queue the
// same work) replace what was made by hand only after a question that names it: the props are left out of the work
// unless the artist switches them on there, and a prop the question did not name is never added. What counts as made
// by hand is what "Use these settings for all props" says (forall.js). With no such work a button does what it did:
// its own question where it has one ("... again"), else none. The panel's button for one prop asks the same way, about
// that prop (mayMakeOne).

import { h, plural } from '../dom.js';
import { api, projectApi } from '../api.js';
import { boxesOf, getProp, projectId } from '../store.js';
import { flushSettings } from '../actions.js';
import { pending as savesOnTheirWay } from '../pending.js';
import { toggle } from '../controls.js';
import { confirmDialog, modal, toast } from '../ui.js';
import { completeStage } from './common.js';
import { handShaped, nameList, STAGES } from './forall.js';
import { planCount, retopoFresh, retopoMissing } from './rules.js';

const painted = {
  words: STAGES.projection.handWords,
  hint: STAGES.projection.handHint,
  // (LODs baked alone leave the bake and its painting as they are)
  risk: (p, params) => !!p.projection?.glb && STAGES.projection.hand(p) && !params?.only_lods?.includes(p.id),
};

/** What `stage`'s jobs would replace of a prop. `again`: the button makes what is there anew. */
const handWork = (stage, again) => ({
  mesh: {
    words: STAGES.mesh.handWords,
    hint: STAGES.mesh.handHint,
    risk: (p) => !!p.mesh?.glb && STAGES.mesh.hand(p),
    title: (n) => (n === 1 ? 'Make the 3D model' : n ? `Make ${n} 3D models` : 'Make 3D models'),
    message: 'A new 3D model replaces the one the prop has. Its clean meshes, Omni-Texture and bake are then out of date.',
  },
  retopo: {
    words: again ? STAGES.retopo.handWords : 'shaped by hand',
    hint: again ? 'What you shaped is replaced. A painted bake is then out of date, and baking again replaces the painting.'
      : 'Their clean meshes are to be made again. What you shaped is replaced.',
    // (without "again", a mesh that is up to date stays: only sizes are added to it)
    risk: again ? STAGES.retopo.hand : (p) => handShaped(p) && !retopoFresh(p),
    title: (n) => (n ? `Retopologize ${plural(n, 'prop')}` : 'Retopologize'),
    message: 'New clean meshes replace the ones a prop has.',
  },
  projection: {
    ...painted,
    title: (n) => (n ? `Bake ${plural(n, 'prop')}` : 'Bake'),
    message: 'Baking makes new textures from the 3D model.',
  },
}[stage]);

/** `plan` for the props `keep(id, the job's own params)` accepts alone. */
export const only = (plan, keep) => plan.map(([stage, ids, tool, params]) => {
  const left = ids.filter((id) => keep(id, params));
  return [stage, left, tool, ...(params ? [{ ...params, ...(params.only_lods
    ? { only_lods: params.only_lods.filter((id) => left.includes(id)) } : {}) }] : [])];
}).filter(([, ids]) => ids.length);

let asking = false;    // one question at a time: a double click must not ask, or queue, twice

/**
 * The jobs a button for every prop is to queue, asked first where they would replace something made by hand ->
 * planForAll-like [[stage, ids, tool, params?]], or null when the artist says no. planOf(): the jobs as things are
 * now; again: the button's own question, asked with or without such work: {title(n), suffix, ok, message(withHand
 * work or not)}.
 */
export async function sparingHandWork(stage, planOf, again = null) {
  if (asking) return null;
  asking = true;
  try {
    return await spare(stage, planOf, again);
  } finally {
    asking = false;
  }
}

/** What was painted or sculpted a moment ago reaches its files -> whether all of it did; said when it did not. */
export async function handWorkSaved() {
  await flushSettings();
  await savesOnTheirWay.flushAll();
  const { paintingNow, savePaintings } = await import('./paintbar.js');
  await savePaintings();
  if (savesOnTheirWay.size || paintingNow()) {
    toast('Something you painted or sculpted is not saved yet, so nothing was started. Try again in a moment.', 'warn');
    return false;
  }
  return true;
}

/**
 * What was painted or sculpted a moment ago reaches its files, and the project is read: a bake painted in another tab
 * counts too. -> (prop id, params) => `work` would replace something of it, by what the page or the hub has; null,
 * and said, while something is not saved.
 */
async function riskNow(work) {
  if (!(await handWorkSaved())) return null;
  const theirs = (await api('GET', projectApi(projectId())))?.props || [];
  return (id, params) => [boxesOf(), theirs].some((props) => {
    const p = props.find((box) => box.id === id);
    return !!p && work.risk(p, params);
  });
}

async function spare(stage, planOf, again) {
  const project = projectId();
  const work = handWork(stage, !!again);
  let risk = await riskNow(work);
  if (!risk || projectId() !== project) return null;
  const asked = planOf();
  const ids = new Set(asked.flatMap(([, list]) => list));
  if (!ids.size) return null;
  const hand = new Set(asked.flatMap(([, list, , params]) => list.filter((id) => risk(id, params))));
  const handProps = boxesOf().filter((p) => hand.has(p.id));

  let withHand = false;
  if (hand.size) {
    if (hand.size === ids.size) completeStage(stage);    // (the button can do nothing else: one prop's button shows)
    const answer = await question(work, stage, again, asked, hand, handProps);
    if (!answer) return null;
    withHand = answer.withHand;
  } else if (again) {
    const n = planCount(asked, stage);
    if (!(await confirmDialog({ title: `${again.title(n)} again${again.suffix || ''}?`, ok: again.ok, message: again.message(false) }))) return null;
  } else return asked;

  // As things are now: a job may have begun on a prop, or one was painted or deleted, while the question was open.
  risk = await riskNow(work);
  if (!risk || projectId() !== project) return null;
  const jobs = only(planOf(), (id, params) => ids.has(id) && (hand.has(id) ? withHand : !risk(id, params)));
  const left = withHand ? [] : handProps;
  if (left.length) toast(`Left as they are: ${nameList(left)} (${work.words}).`, 'info', 9000);
  return jobs;
}

// The question before one prop's own button replaces what was made by hand.
const ONE = {
  mesh: { title: 'Make this 3D model again?',
    message: 'What you brushed, refined or painted on it is replaced, or no longer fits. Its clean meshes, Omni-Texture '
      + 'and bake are then out of date.' },
  retopo: { title: 'Make these clean meshes again?',
    message: 'What you shaped is replaced. A painted bake is then out of date, and baking again replaces the painting.' },
};
// ... and before an imported model is converted again (modelimport.js), which loses the same as making a 3D model again.
const CONVERT = { ...ONE.mesh, title: 'Convert this 3D model again?', ok: 'Convert it again' };

/**
 * Whether the panel's button for one prop ("Make 3D again", "Make it again") may do its work: asked first where that
 * would replace something made by hand, by the same rules as above; else it does what it did.
 */
export async function mayMakeOne(stage, id, words = ONE[stage]) {
  if (asking) return false;
  asking = true;
  try {
    const project = projectId();
    const prop = getProp(id);
    // (Retopo makes only the sizes the prop lacks; every one anew once it lacks none)
    const work = handWork(stage, stage === 'retopo' && !retopoMissing(prop).length);
    const risk = await riskNow(work);
    if (!risk || projectId() !== project) return false;
    if (!risk(id)) return true;
    const { title, message, ok = 'Make it again' } = words;
    return await confirmDialog({ title, ok, danger: true,
      message: [`${prop.name} is a prop you ${work.words}.`, message] }) && projectId() === project;
  } finally {
    asking = false;
  }
}

/** The same for "Apply changes" and "Back to the guesses" of an imported model, which replace it at once. */
export async function mayConvert(id) {
  do if (!(await mayMakeOne('mesh', id, CONVERT))) return false;
  while (savesOnTheirWay.size);      // (sculpted while the page asked the hub: asked about that too)
  return true;
}

/** The question where hand-made work is at stake -> {withHand}, or null. */
async function question(work, stage, again, plan, hand, handProps) {
  let withHand = false;
  const count = () => planCount(withHand ? plan : only(plan, (id) => !hand.has(id)), stage);
  const text = h('p', { class: 'modal-text' });
  const m = modal({
    title: '',
    wide: true,
    className: 'forall-dialog',
    body: [
      h('p', { class: 'modal-text' }, again ? again.message(true) : work.message),
      text,
      toggle(false, (on) => { withHand = on; sync(); },
        `Also ${nameList(handProps, Infinity)}, which you ${work.words}`, work.hint),
    ],
    actions: [{ label: 'Cancel', value: null }, { label: 'OK', kind: 'primary', value: true }],
  });
  const title = m.dialog.querySelector('.modal-head').firstChild;    // its heading
  const [cancelBtn, okBtn] = m.dialog.querySelectorAll('.modal-actions .btn');
  function sync() {
    const n = count();
    title.textContent = again ? `${again.title(n || planCount(plan, stage))} again${again.suffix || ''}?` : `${work.title(n)}?`;
    text.textContent = n ? '' : `Only props you ${work.words} are left. Switch them on below.`;
    text.hidden = !!n;
    okBtn.hidden = !n;
    okBtn.textContent = again ? again.ok : work.title(n);
  }
  sync();
  cancelBtn.focus();       // (an extra Enter must not replace anything)
  return (await m.done) ? { withHand } : null;
}
