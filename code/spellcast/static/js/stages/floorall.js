// "Stand all props on the floor" of the All Pivots page: what the floor button beside the view does for the prop on
// screen, for every prop at once. The hub measures the props (floor.py), so no model is loaded for it; the page says
// how many would move and asks first. "Put 12 props back" (or Ctrl+Z after a press) puts them where they stood before
// the button first moved them: the project remembers that (project.stood), so it works after a reload and in another
// tab too.

import { api, projectApi } from '../api.js';
import { h, isTextField, plural } from '../dom.js';
import { icon } from '../icons.js';
import { boxesOf, getProp, projectId, store } from '../store.js';
import { projectRef } from '../renames.js';
import { placeInLine, reloadProject, saveEverything } from '../actions.js';
import { attempt, dialogOpen, modal, toast } from '../ui.js';
import { isNewest, isUndoKey, undoList, undoStamp } from '../undo.js';
import { savingAll } from './exportopts.js';
import { finishedStage } from './rules.js';

const STAND = 'Stand all props on the floor';
const ABOUT = 'Puts the origin of the saved files under the middle of every prop, as the floor button beside the view '
  + 'does for this one. It says first how many props will move.';
const BACK = 'Every prop goes back to where it stood before “Stand all props on the floor”. One you placed again since '
  + 'stays where it is. Ctrl+Z does the same until the page is reloaded.';
const WAIT = 'The props are being saved. Wait until that is done.';
const NAMED = 5;        // this many props are named, then "and 3 more"

let working = null;     // 'measure' | 'move' while the hub is at it: one at a time, whichever prop is on screen
let pressed = null;     // {project (its ref), stamp}: the last press on this page, for Ctrl+Z
let live = null;        // the buttons on screen

// (rounded as the hub keeps them: a placement made on this page still has all its digits)
const text = (placement) => JSON.stringify(placement ?? null, (_key, n) => (typeof n === 'number' ? Number(n.toFixed(6)) : n));
const same = (a, b) => text(a) === text(b);

/** The props that still stand where the button put them. */
export const stillStood = () => boxesOf().filter((box) => {
  const after = store.project?.stood?.[box.id]?.after;
  return after !== undefined && same(box.placement, after);
});

/** How many there are. */
export const canGoBack = () => stillStood().length;

/** "Lamp", "Lamp and Sign", "A, B, C, D, E and 3 more". */
export function listed(names) {
  const shown = names.length > NAMED + 1 ? [...names.slice(0, NAMED), `${names.length - NAMED} more`] : names;
  return shown.length < 2 ? shown.join('') : `${shown.slice(0, -1).join(', ')} and ${shown.at(-1)}`;
}

const nameOf = (id) => getProp(id)?.name || 'A prop';

/** What the hub found (GET .../floor) in words: the window's paragraphs. */
export function planWords({ moves, own, standing, problems }) {
  const all = moves.length + standing + problems.length;
  const one = own.length === 1;
  return [
    `${moves.length} of ${plural(all, 'prop')} will move, so that each stands on the floor of its saved files with `
      + 'the origin under its middle. How a prop is turned and how tall it is stay the same.',
    own.length && `${own.length} of them ${one ? 'was' : 'were'} moved before: ${listed(own.map(nameOf))}.`,
    problems.length && stays(problems),
    'A prop for a wall or a ceiling goes to the floor too. You can put all of them back with one press, or move a '
      + 'single one again with the handles beside the view.',
  ].filter(Boolean);
}

function stays(problems) {
  const names = listed(problems.map((p) => `${nameOf(p.id)} (${p.why.replace(/\.$/, '')})`));
  const where = problems.length === 1 ? 'stays where it is' : 'stay where they are';
  return `${problems.length} cannot be measured and ${where}: ${names}.`;
}

/** Asks which props move -> their ids, or null: none. */
async function ask(plan) {
  const { moves, own } = plan;
  const rest = moves.filter((id) => !own.includes(id));
  const picked = await modal({
    title: STAND,
    body: planWords(plan).map((words) => h('p', { class: 'modal-text' }, words)),
    actions: [
      { label: 'Cancel', value: null },
      own.length && rest.length && { label: `Only the other ${rest.length}`, value: rest },
      { label: `Move ${plural(moves.length, 'prop')}`, kind: 'primary', value: moves },
    ].filter(Boolean),
  }).done;
  return picked || null;
}

const paint = () => live?.sync();

/** `job` with the buttons held; its failure is said. */
async function during(what, job) {
  working = what;
  paint();
  try {
    return await attempt(job);
  } finally {
    working = null;
    paint();
  }
}

/** The page after a move: every prop's place read from the hub, the model on screen where its prop stands now. */
async function follow(project) {
  if (projectId() !== project.id) return;
  await reloadProject();
  live?.moved();
}

async function stand() {
  if (working || savingAll()) return;
  const project = projectRef();
  const plan = await during('measure', async () => {
    await saveEverything('moved');          // (a shape or a pick of a moment ago counts)
    return api('GET', `${projectApi(project.id)}/floor`);
  });
  // (Another page meanwhile: it asks nothing there. Nor once the props are being saved: half of them would move.)
  if (!plan || projectId() !== project.id || !live || savingAll()) return;
  if (!plan.moves.length) {
    if (plan.problems.length) toast(`No prop has to move. ${stays(plan.problems)}`, 'warn', 12000);
    else toast('Every prop stands on the floor already.');
    return;
  }
  const ids = await ask(plan);
  if (!ids || projectId() !== project.id) return;
  if (savingAll()) {
    toast(WAIT, 'warn');
    return;
  }
  await during('move', async () => {
    const { moved, problems } = await placeInLine(() => api('POST', `${projectApi(project.id)}/floor`, { props: ids }));
    if (moved.length) pressed = { project, stamp: undoStamp() };
    if (moved.length) toast(`${plural(moved.length, 'prop')} moved to the floor.`, 'success');
    else if (!problems.length) toast('No prop had to move.');
    if (problems.length) toast(stays(problems), 'warn', 12000);     // (a model gone since it was measured)
    await follow(project);
  });
}

async function putBack() {
  if (working || savingAll()) return;
  const project = projectRef();
  await during('move', async () => {
    try {
      const { moved, left } = await placeInLine(() => api('POST', `${projectApi(project.id)}/floor/undo`));
      if (!left) pressed = null;            // (one that stays: its own Ctrl+Z, then the press's)
      const since = left ? ` ${left} placed again since ${left === 1 ? 'stays' : 'stay'}.` : '';
      toast(`${plural(moved.length, 'prop')} put back.${since}`, 'success');
    } finally {
      await follow(project);                // (refused: another tab did it, and this page shows that now)
    }
  });
}

/** The newest press this page can take back, for the page's Ctrl+Z. */
const newest = () => (pressed?.project.id === projectId() && canGoBack() ? pressed.stamp : 0);

function onKey(e) {
  if (!isUndoKey(e) || dialogOpen() || isTextField()) return;
  if (working !== 'move' && !isNewest(newest())) return;
  e.preventDefault();
  e.stopImmediatePropagation();             // (held while the hub is at it: nothing older goes back meanwhile)
  if (!e.repeat) putBack();
}

/**
 * The two buttons under the page's words. onMoved(): the props were placed, the model on screen too. -> their element,
 * with sync() and destroy().
 */
export function floorAll({ onMoved }) {
  const words = h('span');
  const backWords = h('span');
  const go = h('button', { type: 'button', class: 'btn', onclick: stand }, icon('floor'), words);
  const back = h('button', { type: 'button', class: 'btn ghost', title: BACK, onclick: putBack },
    icon('reset'), backWords);
  const el = h('div', { class: 'sv-floor-all' }, go, back);
  el.sync = () => {
    const count = canGoBack();
    const none = !boxesOf().some(finishedStage);
    words.textContent = working === 'measure' ? 'Measuring the props…' : STAND;
    go.disabled = !!working || none || savingAll();
    go.title = savingAll() ? WAIT : none ? 'Make some 3D models in the 3D stage first.' : ABOUT;
    back.hidden = !count;
    back.disabled = !!working || savingAll();
    backWords.textContent = `Put ${plural(count, 'prop')} back`;
  };
  el.moved = onMoved;
  const dropUndo = undoList(newest);
  document.addEventListener('keydown', onKey, true);
  el.destroy = () => {
    dropUndo();
    document.removeEventListener('keydown', onKey, true);
    if (live === el) live = null;
  };
  live = el;
  el.sync();
  return el;
}
