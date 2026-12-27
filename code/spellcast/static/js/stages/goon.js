// Going on without the props that are not ready: one prop whose 3D model or clean mesh failed must not keep all the
// others in the stage. The stage's gate (ctaEnabled of 3D and Retopo) says which props hold it back (heldBy), the shell
// asks once (goOnWithout, wayOn), and the yes counts in this page for exactly those props, until a project is opened:
// one more that is missing asks again. What the way on starts leaves them out (withoutLeft; a bake takes no clean mesh
// that nobody picked anyway: rules.js READY).

import { on, projectId } from '../store.js';
import { confirmDialog } from '../ui.js';
import { nameList } from './forall.js';
import { only } from './handmade.js';

const SHOWN = 4;            // the names a question shows ("A, B, C and 9 more")
const agreed = new Map();   // stage -> [Set of prop ids]: the sets the artist went on without
on('project', ({ opened } = {}) => { if (opened) agreed.clear(); });

const WORDS = {
  mesh: { lacks: '3D model yet', then: (it, they) => `The next stages leave ${it} out until ${they} one.` },
  retopo: { lacks: 'finished, picked clean mesh yet', then: (it, they) => `Projection leaves ${it} out until ${they} one.` },
};

const answered = (stage, props) => (agreed.get(stage) || []).some((ids) => ids.size === props.length && props.every((p) => ids.has(p.id)));

/**
 * The gate of `stage` while the props `missing` are not ready in it, and no job of it waits or runs: open when there
 * are none, or the artist went on without exactly these; else held, as `hint` says - with what the shell can ask
 * (`without`) when `ready` other props can go on.
 */
export function heldBy(stage, missing, ready, hint) {
  if (!missing.length || (ready && answered(stage, missing))) return { enabled: true };
  const held = { enabled: false, blocked: true, hint };
  return ready ? { ...held, hint: `${hint} Or press this button to go on without ${missing.length === 1 ? 'it' : 'them'}.`, without: { stage, missing, ready } } : held;
}

/** The artist went on without this prop in `stage`. */
export const leftOut = (stage, id) => (agreed.get(stage) || []).some((ids) => ids.has(id));

/** A plan without the props that lack their first 3D model and that the artist went on without. */
export const withoutLeft = (plan, boxes) => {
  const missing = new Set(boxes.filter((p) => !p.mesh?.glb && leftOut('mesh', p.id)).map((p) => p.id));
  return only(plan, (id) => !missing.has(id));
};

/**
 * Asks whether to go on without the props that hold the stage back (gate.without) -> true: yes, kept; false: no (or
 * another project was opened meanwhile); null: there is nothing to ask, the stage holds the way as before.
 */
export async function goOnWithout(gate) {
  if (!gate?.without) return null;
  const { stage, missing, ready } = gate.without;
  const project = projectId();
  const one = missing.length === 1;
  const yes = await confirmDialog({
    title: `Go on without ${one ? missing[0].name || 'one prop' : `${missing.length} props`}?`,
    message: [
      `${nameList(missing, SHOWN)} ${one ? 'has' : 'have'} no ${WORDS[stage].lacks}. Go on with the other ${ready > 1 ? ready : 'one'}?`,
      `${one ? WORDS[stage].then('it', 'it has') : WORDS[stage].then('them', 'they have')} You can come back to ${one ? 'it' : 'them'} at any time.`,
    ],
    ok: 'Go on',
    cancel: 'Stay here',
  });
  if (!yes || projectId() !== project) return false;
  agreed.set(stage, [...(agreed.get(stage) || []), new Set(missing.map((p) => p.id))]);
  return true;
}

/**
 * The way to a stage picked in the header: heldAt() gives the stage that stops it now (stages.heldOnTheWay), or null.
 * Asks at each that can be passed -> {held: the one that stops the artist, or null, asked: they chose to stay themselves}.
 */
export async function wayOn(heldAt) {
  for (let held = heldAt(); held; held = heldAt()) {
    const answer = await goOnWithout(held);
    if (!answer) return { held, asked: answer === false };
  }
  return { held: null, asked: false };
}
