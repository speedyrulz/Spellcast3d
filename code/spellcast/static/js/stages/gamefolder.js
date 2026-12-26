// The "Game folder" of the Export page: a folder of the artist's game project, picked in the hub's folder window, into
// which Export all puts the files too (the hub's gamefolder.py). The page never sends a path: it asks for the window.

import { api, projectApi } from '../api.js';
import { h, plural } from '../dom.js';
import { icon } from '../icons.js';
import { emit, projectId } from '../store.js';
import { rowField } from '../controls.js';
import { attempt, confirmDialog, toast } from '../ui.js';
import { engineOf } from './exportopts.js';

let known = null;        // {project, local, folder, problem}: what the hub said last
let picking = false;     // the folder window is open
let turn = 0;            // the last question asked: an answer to an earlier one counts no more
let asked = null;        // the project asked about last

/** The game folder of the open project as the hub said last: {local, folder, problem}, or null (not known). */
export const gameFolder = () => (known?.project === projectId() ? known : null);

async function ask(method, project) {
  const mine = ++turn;
  const answer = await api(method, `${projectApi(project)}/game-folder`);
  if (mine === turn && projectId() === project) {
    known = typeof answer?.local === 'boolean' ? { project, ...answer } : null;
    emit('export');
  }
  return answer;
}

/** Asks the hub for the open project's game folder; once for each project, unless `again`. */
export function readGameFolder(again = false) {
  const project = projectId();
  if (picking || !project || (!again && asked === project)) return;
  asked = project;
  ask('GET', project).catch((e) => console.warn(e));
}

async function choose() {
  if (picking) return;
  const project = projectId();
  const before = gameFolder()?.folder;
  picking = true;
  emit('export');
  let answer;
  try {
    answer = await attempt(() => ask('POST', project));
  } finally {
    picking = false;
  }
  if (projectId() !== project) {
    readGameFolder(true);
    return;
  }
  emit('export');
  if (answer?.folder && answer.folder !== before) toast(`Export all now puts the files into ${answer.folder} too.`, 'success');
}

/** Nothing is asked first: the files stay, and the folder can be chosen again. */
const stop = () => attempt(() => ask('DELETE', projectId()));

/**
 * The line of the Export page: the folder with its buttons, or the button that chooses one. held(): a saving runs, and
 * it cannot change meanwhile. -> its element, with sync(); hidden until the hub has answered.
 */
export function gameFolderRow({ held }) {
  const pick = h('button', { class: 'btn small', onclick: choose });
  const drop = h('button', {
    class: 'btn small ghost', onclick: stop, title: 'Export all no longer puts files there. The files in it stay.',
  }, 'Stop using it');
  const buttons = h('div', { class: 'gf-buttons' }, pick, drop);
  const words = h('span');
  const el = rowField('Game folder', buttons, words);
  const path = h('div', { class: 'gf-path' });
  const why = h('span');
  const problem = h('div', { class: 'sv-warning', hidden: true }, icon('alert'), why);
  const [line, hint] = [...el.children];
  el.replaceChildren(line, path, problem, hint);
  el.sync = () => {
    const { local = false, folder = null, problem: wrong = null } = gameFolder() || {};
    el.hidden = !gameFolder();
    buttons.hidden = !local;
    pick.textContent = folder ? 'Change…' : 'Choose folder…';
    pick.disabled = drop.disabled = picking || !!held();
    drop.hidden = path.hidden = !folder;
    path.textContent = folder || '';
    problem.hidden = !wrong;
    why.textContent = wrong || '';
    words.textContent = !local ? 'It can only be chosen on the computer Spellcast3D runs on.'
      : !folder ? 'Pick a folder in your game project, and Export all puts the files there too.'
        : 'Each prop gets a folder of its own there. Nothing in it is ever deleted: files of renamed or deleted props stay.'
          + (engineOf() ? '' : ' Pick your engine under “Made for”, so that it gets each model only once.');
  };
  el.sync();
  return el;
}

/**
 * What the answers of one saving, prop by prop, say of the game folder ("game"), as one: {folder, pick, copied, same,
 * kept, problems}, or null (the project has none). A folder chosen again meanwhile (another tab): what went into the one
 * before is left out, as a yes to its files is none to the new one's.
 */
export function gameOf(games) {
  if (!games.length) return null;
  const { folder, pick } = games.filter((g) => g.pick).at(-1) || games.at(-1);
  const there = games.filter((g) => g.pick === pick);
  const sum = (key) => there.reduce((n, g) => n + (g[key] || 0), 0);
  return {
    folder, pick, copied: sum('copied'), same: sum('same'), kept: there.flatMap((g) => g.kept || []),
    problems: [...new Set(games.flatMap((g) => g.problems || []))],
  };
}

/** What was put into the game folder, in a line; '' for nothing (gameNotes say why). */
export function gameLine(game) {
  if (!game) return '';
  const { folder, copied, same } = game;
  if (copied) {
    return `Put ${plural(copied, 'file')} into ${folder}.`
      + (same ? ` ${same} ${same === 1 ? 'was' : 'were'} there already, unchanged.` : '');
  }
  if (!same) return '';
  const all = same > 1 && !game.kept.length && !game.problems.length;
  return `${all ? 'All ' : ''}${plural(same, 'file')} ${same === 1 ? 'is' : 'are'} in ${folder} already, unchanged.`;
}

/** What was not put there, and why: a list of sentences. */
export function gameNotes(game) {
  if (!game) return [];
  const { length } = game.kept;
  if (!length) return game.problems;
  const names = game.kept.slice(0, 3).join(', ') + (length > 3 ? ` and ${length - 3} more` : '');
  return [...game.problems, length === 1
    ? `1 file in the game folder has this name but is not what Spellcast3D last put there for this prop, so it was left as it is: ${names}.`
    : `${length} files in the game folder have these names but are not what Spellcast3D last put there for these props, so they were left as they are: ${names}.`];
}

/**
 * Asks whether the files left as they are in the game folder may be replaced, naming every one (gameNotes names three)
 * -> what "Export all" sends then: the files and the pick of the folder the yes counts for; null for no.
 */
export async function askReplace(game) {
  if (!game?.kept.length) return null;
  const one = game.kept.length === 1;
  const yes = await confirmDialog({
    title: `Replace ${plural(game.kept.length, 'file')} in the game folder?`,
    message: [`${one ? 'It is' : 'They are'} in ${game.folder}.`,
      `What is in ${one ? 'it' : 'them'} now cannot be brought back.`,
      h('span', { class: 'gf-names' }, game.kept.join('\n'))],
    ok: 'Replace', danger: true,
  });
  return yes ? { pick: game.pick, files: game.kept } : null;
}
