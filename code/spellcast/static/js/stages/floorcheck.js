// The Export page's look at the floor (exportcheck.js): which props that "Stand all props on the floor" placed would
// stand on it no more, because a new 3D model, clean mesh or bake has another height or middle. The hub measures them
// (floor.py off_floor), once for each state of their models: the page draws itself often and asks nothing then. It is
// a hint, so nothing waits for the answer, and nothing is said when there is none.

import { api, projectApi } from '../api.js';
import { projectId } from '../store.js';
import { boxFile } from './common.js';
import { stillStood } from './floorall.js';
import { finishedStage } from './rules.js';

const NONE = new Set();

let asked = '';         // the state of the models the hub was asked about last
let found = NONE;       // its answer for that state: the ids of the props
let tell = null;        // the page on screen, once there is an answer to show

/**
 * What the hub's answer hangs on: the props that stand where the button put them, each with its place and its model (the
 * brushes change the 3D model's file and not its address: mesh.sculpted is their stamp).
 */
function state() {
  const stood = stillStood().filter(finishedStage);
  return stood.length ? JSON.stringify([projectId(), stood.map((prop) => {
    const stage = finishedStage(prop);
    return [prop.id, prop.placement, boxFile(prop, prop[stage][stage === 'retopo' ? 'obj' : 'glb'], stage), prop[stage].sculpted];
  })]) : '';
}

/** The ids of the props no longer on the floor, as far as the hub has said; onFound() once it has named some. */
export function offFloor(onFound) {
  tell = onFound;
  const now = state();
  if (now !== asked) {
    asked = now;
    found = NONE;
    if (now) measure(now);
  }
  return found;
}

async function measure(what) {
  let props;
  try {
    ({ props } = await api('GET', `${projectApi(projectId())}/floor/off`));
  } catch {
    return;             // (asked again once a model changes, or the page is reloaded)
  }
  if (asked !== what || !props?.length) return;
  found = new Set(props);
  tell?.();
}
