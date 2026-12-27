// "Export All", the last stage: both versions of every prop that has a 3D model (rules.finishedStage) - its low poly
// (the bake, else the clean mesh) as L_ files and its high poly (its 3D model, or its Omni-Texture where used) as H_
// files, the hub's exports.Exporter.save_all - saved into its own folder of the project's exports folder, ready to drag
// into a game engine. The call to action that leads here ("Export all") moves the page
// at once and starts the saving (exportAll): the props are saved one after another (POST .../export-all
// {props: [one], export}), each tile saying where its prop is and the panel how many are done; a toast says what came of it.
// "Export this prop" saves the prop on screen alone, the same way; the other tiles keep what they said.
// The workbench shows the prop's finished model where it stands in its saved files (placed in All Pivots); the side
// panel has that page's height box, and "Made for" with its two switches (exportopts.js): which files are saved. A
// change there saves nothing by itself; the panel says to export again. The panel also names the props worth a look
// (exportcheck.js). Under it stands the game folder (gamefolder.js),
// a folder of the game project that gets the same files, once one is chosen.
// Rigging (skeletons for characters) is to come.

import { api, projectApi } from '../api.js';
import { h, plural } from '../dom.js';
import { icon } from '../icons.js';
import { boxesOf, emit, getProp, on, projectId, store } from '../store.js';
import { projectRef } from '../renames.js';
import { engineSaved, placementsSaved } from '../actions.js';
import { progressBar } from '../controls.js';
import { attempt, toast } from '../ui.js';
import {
  afterMove, boxFile, boxHeading, discordCorner, donateCorner, emptyState, fadeIn, finishedModel, focusBox, thumbUrl,
} from './common.js';
import { DEFAULT_VIEW, modelPane, rereadLods, toastSaved } from './preview.js';
import { choiceOf, collisionOf, engineOf, highOf, holdMadeFor, madeFor } from './exportopts.js';
import { askReplace, gameFolder, gameFolderRow, gameLine, gameNotes, gameOf, readGameFolder } from './gamefolder.js';
import { heightField } from './pivots.js';
import { bakeOld, exportCheckBox } from './exportcheck.js';
import { finishedStage } from './rules.js';

/** What Export all saves, under its buttons, for a project made for `engine`, with collision or without, and with
 * the high poly of baked props or without. */
export const savesWords = (engine, collision = false, high = true) => (high
  ? 'Each prop is saved in both versions, into its own folder '
  : 'Each prop is saved into its own folder ')
  + 'of the project’s exports folder: L_ files are the low poly (the clean mesh with its baked textures) and its LODs '
  + `(_LOD1, _LOD2 and so on), H_ files the high poly (the detailed 3D model), each ${choiceOf(engine).models}. `
  + (high ? '' : 'H_ files are saved only for a prop without a bake. Older H_ files stay. ')
  + (collision ? 'Collision comes with the L_ file, or with the H_ file of a prop that has no bake. ' : '')
  + 'A clean mesh that is not baked yet is saved as a plain .obj. Sorted by name, each version’s files stay together. '
  + 'Rigging (skeletons for characters) is coming later.';
export const SAVES = savesWords(null);
const NOTHING = 'Nothing to save yet: it has no 3D model';

/**
 * Which versions of a prop the saved `files` hold (the hub's answer: "Barrel\\H_Barrel.glb", ...), in words: 'high and
 * low poly', 'high poly' (a prop with no clean mesh, or whose retopology is skipped), 'low poly' or ''.
 */
export function savedVersions(files) {
  const has = (start) => (files || []).some((f) => String(f).split(/[\\/]/).pop().startsWith(start));
  const versions = [has('H_') && 'high', has('L_') && 'low'].filter(Boolean);
  return versions.length ? `${versions.join(' and ')} poly` : '';
}

/** Opens the project's exports folder in File Explorer (the saving never opens it). */
const openExports = () => attempt(() => api('POST', '/api/open-folder', { which: 'exports', project: projectId() }));

// The saving under way, or the one done last: {project (its ref, renames.js), engine, collision and high (what it saves for), only (the one
// prop asked for, or null), thenAll (Export all was asked for meanwhile), full (what the last saving of all props was for, when `only` is set), before (prop id ->
// result of earlier savings, for the tiles of the props this one leaves alone), ids (the props, in
// order), at (the one being saved; null once all are through), results (prop id -> {saved, words: the versions saved,
// or why not}), files (every file saved), warnings, answer (the hub's last: the folder), games (what each prop's answer
// says of the game folder: gamefolder.js gameOf)}.
let run = null;
const runHere = () => (run?.project.id === projectId() ? run : null);
const saving = () => !!runHere() && runHere().at !== null;
holdMadeFor(saving);
// {project (its ref), engine, collision, high}: what the choices of "Made for" were before the first pick of one on this page
// since the last saving.
let pickedFrom = null;
const savedFor = () => ({ engine: engineOf(), collision: collisionOf(), high: highOf() });
const otherThan = (was) => was.engine !== engineOf() || was.collision !== collisionOf() || was.high !== highOf();

// The project got another name, and so did its folder of saved files, unless the hub says that it stayed where it was
// (exports: false). When that is not known, no name is given.
on('renamed', ({ now, exports }) => {
  if (run?.project.id !== now || !run.answer || exports === false) return;
  const root = String(run.answer.folder).split(/[\\/]/).slice(0, -1);
  run.answer = { ...run.answer, folder: exports ? [...root, now].join('\\') : 'the exports folder', folder_path: '' };
});

/** The tiles and the panel follow the saving (the shell draws the page again). */
const changed = () => emit('export');

/**
 * Saves every prop that has a finished model, one after another, each where All Pivots placed it and at the height
 * typed for it (both reach the hub first). Nothing while a saving runs. replace: the artist's yes to replacing files in
 * the game folder (gamefolder.js askReplace). only: the one prop to save ("Export this prop"); the hub names its files
 * as in a saving of all.
 */
export async function exportAll({ replace = null, only = null } = {}) {
  if (saving()) {
    if (!only && runHere().only) runHere().thenAll = true;     // asked for while one prop is saved: right after it
    return;
  }
  const project = projectRef();
  const ids = boxesOf().filter((b) => finishedStage(b) && (!only || b.id === only)).map((b) => b.id);
  if (!ids.length) return;
  const last = only ? runHere() : null;
  const mine = {
    project, ...savedFor(), only, full: last && (last.only ? last.full : last),
    before: new Map(last ? [...last.before, ...last.results] : []),
    ids, at: ids[0], results: new Map(), files: [], warnings: [], answer: null, games: [],
  };
  run = mine;
  if (!only) pickedFrom = null;      // (the others' files are still what they were)
  changed();
  await placementsSaved();
  await engineSaved();
  // (A pick the hub did not take is gone again.) Every prop is saved for this one, whatever another tab picks meanwhile.
  const made = store.project?.export && { engine: engineOf(), collision: store.project.export.collision === true, high: highOf() };
  if (projectId() === project.id) Object.assign(mine, savedFor());
  for (const id of ids) {
    if (projectId() !== project.id) break;           // another project opened: this one's saving stops
    mine.at = id;
    changed();
    try {
      const answer = await api('POST', `${projectApi(project.id)}/export-all`, { props: [id], export: made, ...(replace ? { replace } : {}) });
      mine.answer = answer;
      mine.warnings.push(...(answer?.warnings || []));
      mine.files.push(...(answer?.files || []));
      if (answer?.game) mine.games.push(answer.game);
      mine.results.set(id, { saved: true, words: savedVersions(answer?.files) });
    } catch (e) {
      mine.results.set(id, { saved: false, words: e?.message || String(e) });
    }
  }
  mine.at = null;
  changed();
  if (projectId() !== project.id) return;
  tell(mine);
  readGameFolder(true);        // (its drive may be gone or back, or another tab chose one)
  if (mine.warnings.length) rereadLods();
  if (mine.thenAll) exportAll();
}

/** "3 props (high and low poly)", or the name of the one prop asked for: what a saving saved, for its result line
 * and its toast. */
function savedWhat(done, saved) {
  const versions = savedVersions(done.files);
  const what = done.only ? getProp(done.only)?.name || done.only : plural(saved, 'prop');
  return versions ? `${what} (${versions})` : what;
}

/** The toast once a saving is through: where the props went, what was warned of, which ones failed and why. */
function tell(done) {
  const failed = done.ids.filter((id) => done.results.get(id)?.saved === false);
  const saved = done.ids.filter((id) => done.results.get(id)?.saved);
  if (saved.length) toastSaved(savedWhat(done, saved.length), { ...done.answer, warnings: [...done.warnings, ...gameNotes(gameOf(done.games))] });
  if (failed.length) {
    toast(failed.map((id) => `${getProp(id)?.name || id}: ${done.results.get(id).words}`).join(' '), 'error', 12000);
  }
}

/** "Replace them…": asks, then exports again with the artist's yes to the files the last saving left in the game folder. */
async function replaceKept() {
  const mine = runHere();
  const replace = mine && !saving() ? await askReplace(gameOf(mine.games)) : null;
  if (replace && runHere() === mine) exportAll({ replace, only: mine.only });
}

/**
 * The panel's account of the saving: how far it is (the prop at work, a bar), or what came of the last one; with
 * "Export all" (again), "Export this prop" (`propId`) and the button that opens the exports folder. -> its element,
 * with sync().
 */
function savingBox(propId) {
  const title = h('div', { class: 'ex-title' });
  const now = h('div', { class: 'hint' });
  const placed = h('div', { class: 'hint gf-line', hidden: true });
  const bar = progressBar(0);
  const problems = h('ul', { class: 'ex-problems' });
  const againWords = h('span', null, 'Export all');
  const stale = h('span');
  const staleBox = h('div', { class: 'sv-warning', hidden: true }, icon('alert'), stale);
  const again = h('button', { class: 'btn primary', onclick: () => exportAll() }, icon('folder'), againWords);
  const one = h('button', {
    class: 'btn ghost', onclick: () => exportAll({ only: propId }),
    title: 'Saves only this prop, the same way Export all does. The other props’ files are not touched.',
  }, icon('folder'), 'Export this prop');
  const open = h('button', { class: 'btn ghost', onclick: openExports }, icon('folder'), 'Open the exports folder');
  const swap = h('button', { class: 'btn ghost', hidden: true, onclick: replaceKept });
  const saves = h('p', { class: 'hint' });
  const check = exportCheckBox();
  const el = h('div', { class: 'ex-box' }, title, now, placed, bar, problems, staleBox, check,
    h('div', { class: 'ex-buttons' }, again, one, open, swap), saves);
  el.sync = () => {
    const mine = runHere();
    const through = mine ? mine.results.size : 0;
    const failed = mine ? mine.ids.filter((id) => mine.results.get(id)?.saved === false) : [];
    const working = saving();
    bar.hidden = !working;
    bar.set(working ? through / mine.ids.length : 0);
    const saved = through - failed.length;
    title.textContent = working ? (mine.only ? 'Saving 1 prop…' : `Saving ${Math.min(through + 1, mine.ids.length)} of ${mine.ids.length} props…`)
      : !mine ? 'Not saved yet'
        : saved ? `Saved ${savedWhat(mine, saved)} into ${String(mine.answer?.folder || 'the exports folder').replace(/\//g, '\\')}`
          : 'Nothing was saved';
    now.textContent = working ? getProp(mine.at)?.name || '' : '';
    now.hidden = !working;
    const game = mine && !working ? gameOf(mine.games) : null;
    placed.textContent = gameLine(game);
    placed.hidden = !placed.textContent;
    check.sync(boxesOf(), mine?.warnings);
    const notes = mine && !working ? [...mine.warnings, ...gameNotes(game), ...failed.map((id) => `${getProp(id)?.name || id}: ${mine.results.get(id).words}`)] : [];
    problems.replaceChildren(...notes.map((words) => h('li', null, words)));
    problems.hidden = !notes.length;
    // (not for a folder chosen since: its files were not shown; the hub looks at that too)
    swap.hidden = !game?.kept.length || gameFolder()?.folder !== game.folder;
    swap.textContent = game?.kept.length === 1 ? 'Replace it…' : 'Replace them…';
    again.disabled = working || !boxesOf().some(finishedStage);
    againWords.textContent = mine && (!mine.only || mine.full) ? 'Export all again' : 'Export all';
    one.disabled = working || !boxesOf().some((b) => b.id === propId && finishedStage(b));
    saves.textContent = savesWords(engineOf(), collisionOf(), highOf());
    // "Made for" or one of its switches is not what the saving was for, or (none yet on this page) not what it was before a
    // pick here: a pick saves nothing.
    const before = pickedFrom?.project.id === projectId() ? pickedFrom : null;
    const changedSince = !working && [mine, mine?.full, before].some((was) => was && otherThan(was));
    staleBox.hidden = !changedSince;
    stale.textContent = changedSince ? `Press “${againWords.textContent}” to save the files this way.` : '';
  };
  return el;
}

let host = null;
let ctx = null;
let view = null;         // the prop view on screen: {key, el, update(prop), destroy()}
let shownId = null;      // the prop shown last, kept while nobody picks another
let lastView = DEFAULT_VIEW;   // the map view picked last, kept from prop to prop

function buildProp(prop) {
  const pane = modelPane({ discord: true, onView: (mode) => { lastView = mode; }, groundLights: true });
  const heading = boxHeading();
  const box = savingBox(prop.id);
  const height = heightField(prop.id);     // All Pivots' box: that stage may be skipped
  const made = madeFor({
    onPick: () => {
      if (pickedFrom?.project.id !== projectId()) pickedFrom = { project: projectRef(), ...savedFor() };
    },
  });
  const folder = gameFolderRow({ held: saving });
  const el = h('div', { class: 'sv sv-exporting' }, h('div', { class: 'sv-media' }, pane.el),
    h('div', { class: 'sv-side' }, h('div', { class: 'sv-side-scroll' }, heading, height, made, folder, box)));

  let shown = null;
  const update = (p) => {
    heading.set(p, '', thumbUrl(p, 'projection') || thumbUrl(p, 'mesh')
      || (p.images?.chosen ? thumbUrl(p, 'images') || boxFile(p, p.images.chosen, 'images') : null));
    box.sync();
    height.sync();
    made.sync();
    folder.sync();
    const model = finishedModel(p);
    const key = model ? `${model.url}|${JSON.stringify(p.placement || null)}` : 'none';
    if (key === shown) return;
    shown = key;
    if (!model) {
      pane.message(emptyState('cube', 'No 3D model yet', 'This prop becomes 3D in the 3D stage first.'));
      return;
    }
    pane.show(model.url, model.kind, { view: lastView, placement: p.placement || null, ...afterMove(ctx, model.snapshot) });
  };
  return { key: prop.id, el, update, destroy: () => pane.destroy() };
}

function buildEmpty() {
  const el = h('div', { class: 'sv sv-exporting sv-single' },
    h('div', { class: 'sv-stagebox' }, emptyState('folder', 'Nothing to export yet', 'Make some 3D models in the 3D stage first.'),
      donateCorner(), discordCorner()));
  return { key: 'empty', el, update() {}, destroy() {} };
}

function render() {
  if (!host) return;
  const { box: prop } = focusBox(ctx, 'export', { previousId: shownId });
  shownId = prop?.id ?? null;
  if (view?.key !== (prop ? prop.id : 'empty')) {
    view?.destroy();
    view = prop ? buildProp(prop) : buildEmpty();
    host.replaceChildren(view.el);
    fadeIn(view.el);
  }
  if (prop) view.update(prop);
}

export default {
  id: 'export',
  title: 'Export',
  // The call to action that leads here starts the saving and moves on at once: the page shows how far it is.
  enter: {
    label: 'Export all',
    hover: () => (highOf() ? 'Saves every prop’s high poly (H_ files) and low poly (L_ files, its LODs with them), '
      : 'Saves every prop’s low poly (L_ files, its LODs with them), and the high poly (H_ files) of a prop without a '
        + 'bake, ')
      + 'each prop in its own folder of the project’s exports folder, ready to drag into your game engine. Made for '
      + `${choiceOf(engineOf()).label}: ${choiceOf(engineOf()).saves}${collisionOf() ? ', with collision' : ''}.`,
    gate: () => (boxesOf().some(finishedStage) ? { enabled: true }
      : { enabled: false, hint: 'Nothing to export yet: make a 3D model first.' }),
    run() {
      exportAll();
    },
  },
  plus: null,

  mount(el, c) {
    host = el;
    ctx = c;
    readGameFolder(true);
    render();
  },

  update(c) {
    ctx = c;
    readGameFolder();       // (another project was opened)
    render();
  },

  unmount() {
    view?.destroy();
    view = null;
    host = null;
  },

  /** A prop's tile: waiting, being saved, saved or why not, while a saving runs and after it. */
  status(prop) {
    const mine = runHere();
    // (a saving of one prop leaves the other tiles as they were)
    const result = mine?.results.get(prop.id) ?? (mine?.ids.includes(prop.id) ? undefined : mine?.before.get(prop.id));
    const old = bakeOld(prop);
    if (result) {
      if (!result.saved) return { state: 'error', message: result.words };
      const message = `Saved into the exports folder: ${result.words}`;
      return old ? { state: 'stale', message: `${message}. Its bake is out of date.` } : { state: 'done', message };
    }
    if (mine && mine.at !== null && mine.ids.includes(prop.id)) {
      return mine.at === prop.id ? { state: 'processing', message: 'Being saved…' } : { state: 'waiting', message: 'Waits to be saved' };
    }
    if (old) return { state: 'stale', message: 'Its bake is out of date' };
    return finishedStage(prop) ? null : { state: 'unreachable', message: NOTHING };
  },

  /** The prop the workbench shows. */
  shownId: () => shownId,

  ctaEnabled: () => ({ enabled: false, hint: 'This is the last stage.' }),
};
