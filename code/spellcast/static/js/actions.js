// Everything that talks to the hub and updates the store: projects, props (and the draft),
// settings autosave, jobs (with polling), tools and the status poll.

import { pending as savesOnTheirWay } from './pending.js';
import { takePastErrors } from './pasterrors.js';
import { api, projectApi, propApi, uploadFiles } from './api.js';
import { ACTIVE_JOB, PROP_ENDED, RUNNING, bump, emit, getProp, projectId, store, toolName, toolStatus } from './store.js';
import { confirmDialog, toast } from './ui.js';
import { plural } from './dom.js';
import { askWhatToStop, runOf } from './chain.js';
import { projectRef, renameDone, renaming } from './renames.js';
import { nameFromPrompt } from './stages/rules.js';
import { nameTaken } from './stages/samenames.js';

// ---- projects ---------------------------------------------------------------------------------

function setProject(project) {
  project.props ||= [];
  project.ui ||= {};
  store.project = project;
  store.jobs = [];
  store.jobErrors = {};
  jobPollHandled = jobPolls;      // an answer still on its way was asked for before this
  polledProject = null;   // the next poll reads the jobs that ended anew (takePastErrors)
  store.completed = {};
  runsForAll = [];
  keepEngine(project);
  // New file URLs after every open: a result replaced while another project was open is never shown
  // from the 3D viewer's cache or an old snapshot (the cache drops old entries by itself).
  store.bust = {};
  store.openStamp = Date.now();
}

async function refreshProjects() {
  store.projects = (await api('GET', '/api/projects')) || [];
  emit('projects');
}

const UNSAVED = 'Your latest changes are not saved yet. Make sure the black Spellcast3D console window is '
  + 'open, then try again.';
const UNSAVED_BACKUP = 'Your latest changes are not saved yet, because this project is being backed up. Wait until the '
  + 'backup is done, then try again.';
/** Whether the hub refused only because it backs the project up (ziproutes.BEING_BACKED_UP): it can be sent again. */
const backingUp = (e) => e.status === 409 && /^This project is being backed up/.test(e.message);
let heldByBackup = false;    // why there are unsaved changes: a backup (begun in another tab), not a hub that is away
const unsaved = () => (heldByBackup ? UNSAVED_BACKUP : UNSAVED);
let openSeq = 0;   // only the project picked last is opened, whatever order the answers come in

async function switchTo(seq) {
  await flushSettings();
  if (hasUnsaved()) throw new Error(unsaved());   // they belong to the project on screen
  return seq === openSeq;
}

function opened(project) {
  setProject(project);
  emit('project', { hard: true, opened: true });
  pollJobsNow();
  refreshProjects().catch(() => {});   // the menu's recent list follows what was opened last
}

/** Opens `load()`'s project unless another pick came after it (only the last pick wins). */
async function openWith(load) {
  const seq = ++openSeq;
  try {
    if (!await switchTo(seq)) return;
    const project = await load();
    if (seq === openSeq) opened(project);
  } catch (e) {
    if (seq !== openSeq) return;   // a newer pick won: no error for this one
    emit('projects');              // the project menu shows the open project again
    throw e;
  }
}

/** The project opened last, or a fresh untitled one: the workbench is ready without any question. */
export const openLastProject = () => openWith(() => api('POST', '/api/projects/open-last'));

export const openProject = (id) => openWith(() => api('GET', projectApi(id)));

/** A new project: untitled without a name (it gets one later with "Save as"). */
export const createProject = (name) => openWith(() => api('POST', '/api/projects', name ? { name } : {}));

let renameTurn = Promise.resolve();     // the renames asked for, one after the other

/**
 * Names the open project (also renames its folder). The hub refuses while one of its jobs runs. Everything changed a
 * moment ago is saved first, and what the page holds for the project stays with it (renames.js): throws, and nothing is
 * renamed, while something cannot be saved.
 */
export function renameProject(name) {
  const ref = projectRef();
  const done = renameTurn.then(() => renameNow(ref, name));
  renameTurn = done.catch(() => {});
  return done;
}

async function renameNow(ref, name) {
  await saveEverything('renamed');
  const was = ref.id;
  if (projectId() !== was) throw new Error('Another project was opened meanwhile, so nothing was renamed.');
  await renaming(ref, () => api('POST', `${projectApi(was)}/rename`, { name }), (fresh, open) => {
    // Its jobs have ended, or it would not be renamed. What became of them is still to be told: the hub lists them
    // under the new name.
    for (const job of store.jobs) if (job.project === was) job.project = fresh.id;
    if (polledProject === was) polledProject = fresh.id;
    if (!open) return;
    // Its name alone is new. The rest stays as the page has it: a change made meanwhile is not with the hub yet.
    const { id, name: called, untitled, updated } = fresh;
    Object.assign(store.project, { id, name: called, untitled, updated });
    emit('project', { hard: false });
    pollJobsNow();        // (the poll on its way asked for the old name)
  });
  refreshProjects().catch(() => {});
}

/** Re-reads the project after the hub changed it (job finished...), keeping local UI state and unsaved edits. */
export async function reloadProject() {
  if (!store.project) return;
  const ref = projectRef();
  const { id } = ref;
  const turn = engineTurns;
  const fresh = await api('GET', projectApi(id));
  if (projectId() !== ref.id) return;
  if (fresh.id !== ref.id) return reloadProject();     // (read just before it was renamed)
  fresh.props ||= [];
  fresh.ui = store.project.ui;
  keepEngine(fresh, turn);
  for (const prop of fresh.props) applyPending(prop);
  const sameProps = fresh.props.map((p) => p.id).join() === store.project.props.map((p) => p.id).join();
  store.project = fresh;
  emit('project', { hard: !sameProps });
}

let uiUnsaved = false;   // the view position could not be saved (hub unreachable): retried on reconnect
const saveUiSoon = (() => {
  let timer = null;
  return () => {
    clearTimeout(timer);
    const ref = projectRef();
    timer = setTimeout(async () => {
      await renameDone();
      if (projectId() !== ref.id) return;
      uiUnsaved = false;
      api('PATCH', projectApi(ref.id), { ui: store.project.ui }).catch((e) => {
        if (e.status === 0) uiUnsaved = true;
        console.warn('Could not save the view position:', e.message);
      });
    }, 400);
  };
})();

/** Merges into project.ui and persists it (debounced). */
export function updateUi(patch) {
  Object.assign(store.project.ui, patch);
  saveUiSoon();
}

// ---- props and the draft ----------------------------------------------------------------------

/** Replaces a prop in the store with the hub's version (keeping unsaved edits) and notifies views. */
export function replaceProp(prop) {
  const props = store.project?.props;
  const i = props ? props.findIndex((p) => p.id === prop.id) : -1;
  if (i < 0) return;
  applyPending(prop);
  props[i] = prop;
  emit('prop', prop);
}

/**
 * A new prop at the end of the list, named `name` (the hub's settings for it are the last prop's), with these pictures
 * as its own (uploadImages) -> the prop. `ref`: its project (renames.js), the open one unless told. When the hub does not
 * take the pictures, the prop does not stay behind empty: it is taken back, as long as it surely still is as it was
 * made. Otherwise the error says that it is left.
 */
export async function addPropWith(name, files, sides = null, ref = projectRef()) {
  await renameDone();
  const prop = await api('POST', `${projectApi(ref.id)}/props`, { name });
  const made = structuredClone(prop);
  if (projectId() === ref.id && !store.project.props.some((p) => p.id === prop.id)) {
    store.project.props.push(prop);
    emit('project', { hard: true });
  }
  try {
    await uploadImages(prop.id, files, null, sides, ref.id);
    return prop;
  } catch (e) {
    await renameDone();
    const mine = projectId() === ref.id;
    const touched = mine && (pending[prop.id] || pendingViews[prop.id] || placingNow[prop.id]);
    const now = touched ? null : await api('POST', `${propApi(ref.id, prop.id)}/discard`, { made }).catch(() => null);
    // The connection was lost after the hub had taken them.
    if (e.status === 0 && now?.prop?.images?.candidates?.length) {
      replaceProp(now.prop);
      return prop;
    }
    if (!now?.removed) throw new Error(`${e.message} An empty “${prop.name}” is left in the list.`);
    if (projectId() === ref.id) {
      store.project.props = store.project.props.filter((p) => p.id !== prop.id);
      emit('project', { hard: true });
    }
    throw e;
  }
}

/** Renames a prop -> it. The hub gives it a number where another prop has the name's export folder: that is said. */
export async function renameProp(propId, name) {
  const prop = await api('PATCH', propApi(projectId(), propId), { name });
  replaceProp(prop);
  if (nameTaken(name, prop.name)) toast(nameTaken(name, prop.name), 'warn', 9000);
  return prop;
}

/** Deletes a prop -> the name the hub keeps it under in the project's "deleted" folder, for restoreProp. */
export async function deleteProp(propId) {
  const { deleted } = await api('DELETE', propApi(projectId(), propId));
  delete pending[propId];
  delete pendingViews[propId];
  store.project.props = store.project.props.filter((p) => p.id !== propId);
  emit('project', { hard: true });
  return deleted;
}

/**
 * Sends everything changed a moment ago to the hub - settings and views, where the models stand and how tall they are,
 * sculpted shapes, paintings - and resolves once it is in the project's files: before the files are copied
 * (duplicateProp; shell/backup.js). Throws while something of it cannot be saved; `done` is what then did not happen
 * to it ("Nothing was duplicated.").
 */
export async function saveEverything(done) {
  const failed = placingFailed;
  await flushSettings();
  await placementsSaved();
  await engineSaved();
  await savesOnTheirWay.flushAll();
  const { paintingNow, savePaintings } = await import('./stages/paintbar.js');   // (it imports this module)
  await savePaintings();
  if (hasUnsaved()) throw new Error(`${unsaved()} Nothing was ${done}.`);
  if (placingFailed !== failed) {
    throw new Error(`Where a model stands, or its height, could not be saved, so nothing was ${done}. Set it again, then try again.`);
  }
  if (savesOnTheirWay.size || paintingNow()) {
    throw new Error(`Something you painted or sculpted is not saved yet, so nothing was ${done}. Close any program `
      + 'that has a file of this project open, and make sure the black Spellcast3D console window is open, then try again.');
  }
}

const duplicating = new Set();   // "project/propId" of the props being duplicated now

/** Whether the hub is duplicating the prop now: its button waits, so that a second click makes no second copy. */
export const isDuplicating = (propId) => duplicating.has(`${projectId()}/${propId}`);

/**
 * Duplicates a prop with all it has, what was changed a moment ago included -> the new prop, right after it in the
 * list; null when that is under way already, or another project was opened meanwhile (the copy is made all the same).
 */
export async function duplicateProp(propId) {
  const ref = projectRef();
  const key = `${ref.id}/${propId}`;
  if (duplicating.has(key)) return null;
  duplicating.add(key);
  try {
    await saveEverything('duplicated');
    const prop = await api('POST', `${propApi(ref.id, propId)}/duplicate`);
    if (projectId() === ref.id) await reloadProject();
    return projectId() === ref.id ? prop : null;
  } finally {
    duplicating.delete(key);
  }
}

/** Brings back a prop deleteProp took away (`deleted`: the name it gave) at its place in the list -> it. */
export async function restoreProp(deleted) {
  const prop = await api('POST', `${projectApi(projectId())}/deleted/${encodeURIComponent(deleted)}/restore`);
  await reloadProject();
  return prop;
}

/**
 * Imports pictures into a prop in one upload: each becomes one of its pictures. Two or more also become
 * its views: `sides` gives the side each one shows (null: none; slicer.importSides), else front, ← left,
 * back, right →, in the order given. The front one (else the first) becomes the chosen picture.
 */
export async function uploadImages(propId, files, onProgress, sides = null, pid = projectId()) {
  const path = `${propApi(pid, propId)}/images/upload`;
  bump('images', propId);
  replaceProp(await uploadFiles(path, files.map((file) => ({ file, path: file.name || 'image.png' })), {
    field: 'files', onProgress, fields: sides ? { sides: JSON.stringify(sides) } : {},
  }));
}

/**
 * Adds example pictures to a prop (Describe + example: images.references, in this order, after the ones it
 * has; the hub refuses more than 10 in all). onProgress follows the upload.
 */
export async function addReferences(propId, files, onProgress = null) {
  const path = `${propApi(projectId(), propId)}/images/references`;
  const prop = await uploadFiles(path, files.map((file) => ({ file, path: file.name || 'image.png' })), { field: 'files', onProgress });
  bump('refs', propId);   // a number freed by a removal may be used again
  replaceProp(prop);
}

/** Removes one example picture of a prop (`path`, as images.references has it), or all of them. */
export async function removeReferences(propId, path = null) {
  const query = path ? `?path=${encodeURIComponent(path)}` : '';
  replaceProp(await api('DELETE', `${propApi(projectId(), propId)}/images/references${query}`));
}

/**
 * The viewport's picture with the artist's marks painted over it (a PNG), for "Re-Render Viewport" -> its path in
 * the prop, the job's from_viewport. `mask` (Smart Mask: where the artist brushed, a PNG) goes up with it.
 */
export async function saveViewport(propId, png, mask = null) {
  const form = new FormData();
  form.append('file', png, 'viewport.png');
  if (mask) form.append('mask', mask, 'mask.png');
  return (await api('POST', `${propApi(projectId(), propId)}/images/viewport`, form)).path;
}

/**
 * Saves a prop's picture (`path`: one of its pictures, or the viewport's from saveViewport) into its export folder,
 * which the hub then shows in File Explorer -> the hub's answer (preview.toastSaved).
 */
export async function savePicture(propId, path) {
  return api('POST', `${propApi(projectId(), propId)}/images/save`, { path });
}

const choosing = {};   // propId -> the picture just chosen here, until the hub has answered

/**
 * Chooses one of a prop's pictures. The page shows it at once (the mark in the strip, the picture) and the
 * hub's answer confirms it; until then an answer to something asked earlier (a thumbnail, a save) cannot put
 * the picture from before back (applyPending). Refused: the page shows what the hub has again.
 */
export async function selectImage(propId, path) {
  const prop = getProp(propId);
  if (prop && prop.images?.chosen !== path && prop.images?.candidates?.includes(path)) {
    choosing[propId] = path;
    prop.images = { ...prop.images, chosen: path };
    emit('prop', prop);
  }
  try {
    const fresh = await api('POST', `${propApi(projectId(), propId)}/images/select`, { path });
    if (choosing[propId] === path) delete choosing[propId];
    replaceProp(fresh);
  } catch (e) {
    if (choosing[propId] === path) {
      delete choosing[propId];
      reloadProject().catch(() => {});
    }
    throw e;
  }
}

/**
 * Takes one of a prop's pictures (`path`, as images.candidates has it) out of the prop, with its views; its
 * file stays with the hub, for restoreImage. When it was the chosen one, the hub chooses its neighbour.
 */
export async function removeImage(propId, path) {
  await flushSettings();   // views drawn a moment ago are saved first: the hub then drops this picture's
  delete choosing[propId];
  replaceProp(await api('POST', `${propApi(projectId(), propId)}/images/remove`, { path }));
}

/**
 * Brings back a picture removeImage took out: at `index` of the prop's pictures, with the `views` it had,
 * and chosen again when `chosen`.
 */
export async function restoreImage(propId, path, { index = null, views = [], chosen = false } = {}) {
  await flushSettings();
  if (chosen) delete choosing[propId];
  replaceProp(await api('POST', `${propApi(projectId(), propId)}/images/restore`, { path, index, views, chosen }));
}

// ---- settings autosave (PATCH props, 500 ms debounce) and the views (PUT images/views, 300 ms) ----

const pending = {};   // propId -> {stage: {key: value}}
const pendingViews = {};   // propId -> the views of its pictures, not sent yet
const sendingViews = {};   // propId -> the views on their way to the hub
let saveTimer = null;
let viewsTimer = null;
let inflight = Promise.resolve();

function applyPending(prop) {
  for (const [stage, patch] of Object.entries(pending[prop.id] || {})) {
    prop[stage] ||= {};
    prop[stage].settings = { ...(prop[stage].settings || {}), ...patch };
  }
  const views = pendingViews[prop.id] || sendingViews[prop.id];
  if (views) prop.images = { ...(prop.images || {}), views };
  const chosen = choosing[prop.id];
  if (chosen && prop.images?.candidates?.includes(chosen)) prop.images = { ...prop.images, chosen };
  Object.assign(prop, placingNow[prop.id]);      // a placement or height typed here, not answered yet
}

/** Records a settings edit locally right away and saves it to the hub shortly after. */
export function queueSettings(propId, stage, patch) {
  const prop = getProp(propId);
  if (!prop) return;
  prop[stage] ||= {};
  prop[stage].settings = { ...(prop[stage].settings || {}), ...patch };
  const p = (pending[propId] ||= {});
  p[stage] = { ...(p[stage] || {}), ...patch };
  clearTimeout(saveTimer);
  saveTimer = setTimeout(flushSettings, 500);
}

const placingNow = {};   // propId -> {placement?, height_m?} just set here, until the hub has answered (applyPending)
let placing = Promise.resolve();   // the placements and heights on their way to the hub, one after the other
let placingFailed = 0;             // how many of them the hub did not take (saveEverything)
const BACKUP_RETRY = 3000;         // how soon a change is sent again while the project is being backed up

/** Resolves once every placement and height asked for so far is with the hub (before the props are saved with them). */
export const placementsSaved = () => placing;

/** PATCHes the prop. While its project is being backed up it is sent again every few seconds, until the hub takes it. */
async function patchOnceBackedUp(ref, propId, patch) {
  for (;;) {
    await renameDone();
    try {
      return await api('PATCH', propApi(ref.id, propId), patch);
    } catch (e) {
      if (!backingUp(e)) throw e;
      sayHeld();
      await new Promise((resolve) => setTimeout(resolve, BACKUP_RETRY));
    }
  }
}

/** `patch` ({placement} or {height_m}) kept on the prop at once and sent to the hub; `failed`: what the toast says. */
function savePlaced(propId, patch, failed) {
  const prop = getProp(propId);
  if (!prop) return placing;
  const ref = projectRef();
  const heights = (ref.heights ||= {});    // propId -> {taken: the height the hub has, latest: the newest save of one}
  const height = 'height_m' in patch ? (heights[propId] ||= { taken: prop.height_m ?? null }) : null;
  const mine = {};
  if (height) height.latest = mine;
  Object.assign(prop, patch);
  const now = { ...placingNow[propId], ...patch };    // (the one not answered yet stays kept too)
  placingNow[propId] = now;
  placing = placing.then(() => patchOnceBackedUp(ref, propId, patch)).then(() => {
    unsavedWarned = false;
    if (height) height.taken = patch.height_m;
  }, (e) => {
    placingFailed++;
    toast(`${failed}: ${e.message || e}`, 'error');
    if (height?.latest !== mine) return;
    // A height is a number the artist reads: the box goes back to what the files will be saved with.
    delete placingNow[propId]?.height_m;
    const shown = projectId() === ref.id ? getProp(propId) : null;
    if (shown) shown.height_m = height.taken;
  }).then(() => {
    if (height?.latest === mine) delete heights[propId];
  }).then(() => inflight.catch(() => {})).then(() => {   // (a settings answer from before it may still come)
    if (placingNow[propId] === now) delete placingNow[propId];
  });
  return placing;
}

/**
 * Where the prop's model stands in its saved files (the Move / Rotate handles of Retopo and All Pivots; null: as it was
 * made): kept on the prop at once and sent to the hub, which saves every file with it from then on.
 */
export const savePlacement = (propId, placement) => savePlaced(propId, { placement }, 'Where the model stands could not be saved');

/**
 * `change` (-> a promise: the hub's answer) once the placements on their way are with the hub, and before any later one:
 * it places many props at once (stages/floorall.js), and what waits for the placements waits for it too. -> its answer.
 */
export function placeInLine(change) {
  const done = placing.then(change);
  placing = done.catch(() => {});
  return done;
}

/** How tall the prop is in its saved files, in metres (All Pivots and Export; null: as it was made). */
export const saveHeight = (propId, height) => savePlaced(propId, { height_m: height }, 'The height could not be saved');

/**
 * Records the views sliced from a prop's pictures ([{view, src, rect}], see rules.VIEW_ORDER) locally
 * right away, so the page shows them, and saves them to the hub shortly after.
 */
export function queueViews(propId, views) {
  const prop = getProp(propId);
  if (!prop) return;
  prop.images = { ...(prop.images || {}), views };
  pendingViews[propId] = views;
  clearTimeout(viewsTimer);
  viewsTimer = setTimeout(flushSettings, 300);
  emit('prop', prop);
}

let unsavedWarned = false;   // one "not saved yet" toast per outage (the banner says the rest), or per backup

function sayHeld() {
  if (unsavedWarned) return;
  unsavedWarned = true;
  toast('Not saved yet: this project is being backed up. Your changes are kept and saved as soon as the backup is '
    + 'done. Leave this page open until then.', 'warn', 10000);
}

/** Edits the hub has not got yet (it could not be reached): a job must not start with the old values. */
export const hasUnsaved = () => Object.keys(pending).length > 0 || Object.keys(pendingViews).length > 0;

function take(map, key) {
  const value = map[key];
  delete map[key];
  return value;
}

/**
 * The hub's answer to a save replaces the prop quietly: the workbench already shows these values. Unless the
 * answer has other pictures, or another chosen one, than the page knew (the hub got them meanwhile), or another
 * clean mesh in use (the hub picks the one of a prop that now asks for a single size): then the views are told, so
 * the strip, the picture and the pick never lag behind the store.
 */
function saved(ref, prop) {
  unsavedWarned = false;
  if (projectId() !== ref.id) return;
  applyPending(prop);
  const props = store.project.props;
  const i = props.findIndex((p) => p.id === prop.id);
  if (i < 0) return;
  const pictures = (p) => `${p.images?.chosen}|${(p.images?.candidates || []).join()}|${p.retopo?.obj}|${p.retopo?.accepted}`;
  const changed = pictures(props[i]) !== pictures(prop);
  props[i] = prop;
  if (changed) emit('prop', prop);
}

/** A save failed: kept (under any newer edit) when the hub was unreachable or backs the project up, else said and dropped. */
function notSaved(ref, e, keep) {
  if (projectId() === ref.id && backingUp(e)) {
    keep();
    heldByBackup = true;
    sayHeld();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(flushSettings, BACKUP_RETRY);
    return false;
  }
  // A 4xx (prop deleted, bad value) would fail forever: dropped. Unreachable / 5xx: kept.
  if (projectId() === ref.id && (e.status === 0 || e.status >= 500)) {
    keep();
    heldByBackup = false;
    if (!unsavedWarned) {
      unsavedWarned = true;
      toast(`Not saved yet: ${e.message} Your changes are kept and saved as soon as Spellcast3D answers again.`, 'error');
    }
    return false;
  }
  toast(`Your last change was not saved: ${e.message}`, 'error');
  return true;
}

/**
 * Sends every queued edit now (the settings and the views). Resolves once the hub has them. An edit the
 * hub could not be reached for is kept (under any newer edit) and sent again when it answers; other
 * failures are shown as a toast.
 */
export function flushSettings() {
  clearTimeout(saveTimer);
  clearTimeout(viewsTimer);
  const named = renameDone();       // the project is being renamed: they are sent to its new name
  if (named) return named.then(flushSettings);
  const ids = [...new Set([...Object.keys(pending), ...Object.keys(pendingViews)])];
  if (!ids.length || !store.project) return inflight;
  // A prop's settings, then its views: one answer after the other, so the last one has both.
  const batch = ids.map((propId) => [propId, take(pending, propId), take(pendingViews, propId)]);
  for (const [propId, , views] of batch) if (views) sendingViews[propId] = views;
  const ref = projectRef();
  inflight = inflight.then(() => Promise.all(batch.map(async ([propId, stages, views]) => {
    if (stages) {
      const body = Object.fromEntries(Object.entries(stages).map(([stage, settings]) => [stage, { settings }]));
      try {
        saved(ref, await api('PATCH', propApi(ref.id, propId), body));
      } catch (e) {
        notSaved(ref, e, () => {
          const p = (pending[propId] ||= {});
          for (const [stage, settings] of Object.entries(stages)) p[stage] = { ...settings, ...(p[stage] || {}) };
        });
      }
    }
    if (views) {
      try {
        saved(ref, await api('PUT', `${propApi(ref.id, propId)}/images/views`, { views }));
      } catch (e) {
        // Refused: the page shows the views the hub has again.
        if (notSaved(ref, e, () => { pendingViews[propId] ||= views; }) && projectId() === ref.id) {
          reloadProject().catch(() => {});
        }
      } finally {
        if (sendingViews[propId] === views) delete sendingViews[propId];
      }
    }
  })));
  return inflight;
}

addEventListener('pagehide', () => flushSettings());

// ---- jobs -------------------------------------------------------------------------------------

// What a finished job made: [one prop, several props].
const MADE = {
  images: ['Pictures', 'Pictures'], mesh: ['3D model', '3D models'], omnitexture: ['Omni-Texture', 'Omni-Textures'],
  retopo: ['Clean mesh', 'Clean meshes'],
  projection: ['Baked textures', 'Baked textures'],
};
const HIDDEN_POLL = 30000;   // a tab nobody looks at checks only now and then
let jobTimer = null;
let jobPolls = 0;         // numbers the job polls: an answer older than one already handled is dropped
let jobPollHandled = 0;
// job id -> {status, states: prop id -> where it stood, polled} from the previous poll, and `shown`: the props
// whose result showed the moment they finished, while the job went on
let seen = new Map();
let polledProject = null;
const mine = new Set();   // jobs started from this page, so one that finishes between two polls still reports
const reported = new Set();   // jobs whose end was announced (toast, prop errors) - never twice
const stoppedAlong = new Set();   // jobs stopped with another one of their run: that one's toast says it for all

function pollJobsNow() {
  clearTimeout(jobTimer);
  pollJobs();
}

/** Reads the project's jobs anew; resolves once the page knows them: false when they could not be read. */
export async function pollJobs() {
  const project = projectId();
  if (!project) return false;
  const seq = ++jobPolls;
  let jobs = null;
  try {
    // The first time: with what of the ended jobs' errors still holds.
    const past = polledProject === project ? '' : '&outdated=1';
    jobs = await api('GET', `/api/jobs?project=${encodeURIComponent(project)}${past}`);
  } catch { /* the status poll reports connection problems */ }
  const named = renameDone();
  if (named) {        // (its jobs may be listed under the new name already: gone from this answer, not lost)
    await named;
    return pollJobs();
  }
  if (projectId() !== project) return !!jobs;
  if (jobs && seq > jobPollHandled) {
    jobPollHandled = seq;
    handleJobs(project, jobs);
  }
  const busy = store.jobs.some((j) => ACTIVE_JOB.has(j.status));
  clearTimeout(jobTimer);
  jobTimer = setTimeout(pollJobs, document.hidden ? HIDDEN_POLL : busy ? 1000 : 6000);
  return !!jobs;
}

const statesOf = (job) => Object.fromEntries(Object.entries(job.props || {}).map(([id, p]) => [id, p?.state]));

function handleJobs(project, jobs) {
  const first = polledProject !== project;
  polledProject = project;
  if (first) seen = new Map();
  let reload = false;
  if (!first) reload = reportVanished(project, jobs);
  // "stage:prop id" of the props a newer job still has work on (the hub lists the newest job first): how it
  // goes there is what the tile says, not what an older job said of it (a prop made again after it failed).
  const taken = new Set();
  for (const job of jobs) {
    const before = seen.get(job.id);
    const states = statesOf(job);
    const shown = before?.shown || new Set();
    const finished = !ACTIVE_JOB.has(job.status);
    // On the first poll of a project only this page's own jobs are announced (they may have finished
    // while another project was open); older jobs were announced already, or long ago.
    if (finished && !reported.has(job.id)
        && (first ? mine.has(job.id) : before ? ACTIVE_JOB.has(before.status) : mine.has(job.id))) {
      finishJob(job, shown, taken);
      reload = true;
    } else if (!finished) {
      // A prop of a job that goes on with its other props: its result shows, and what went wrong with it is
      // said on its tile, the moment the hub says so - not when the whole job has ended. This holds for a
      // job seen for the first time too (one started in another window), but not on the first poll of a
      // project: it was just read, with everything its jobs have finished so far.
      for (const [id, state] of Object.entries(states)) {
        if (state === before?.states[id]) continue;
        const key = `${job.stage}:${id}`;
        if (state === 'done' && !first) {
          bump(job.stage, id);
          shown.add(id);
          reload = true;
        } else if (state === 'failed' && job.errors?.[id] && !taken.has(key)) {
          store.jobErrors[key] = job.errors[id];
        }
        if (state === 'failed' && !first && job.stage === 'projection') {
          // Its own bake may be a new one all the same (only a LOD failed): the brushes must not get the old one back.
          bump(job.stage, id);
          shown.add(id);
          reload = true;
        }
      }
    }
    if (!finished) for (const id of Object.keys(states)) taken.add(`${job.stage}:${id}`);
    seen.set(job.id, { status: job.status, states, shown, polled: true });
  }
  if (first) takePastErrors(jobs, store.jobErrors);
  store.jobs = jobs;
  completeStages();
  emit('jobs');
  if (reload) reloadProject().catch((e) => console.warn(e));
}

/**
 * Jobs the hub no longer lists although it listed them running: jobs live in the hub's memory, so it
 * was restarted (its console window closed and opened again) and they were stopped. The props they were
 * not through with (job.props: any state but done, failed, cancelled) get a note, and one toast says so.
 * Returns true when the project should be re-read.
 */
function reportVanished(project, jobs) {
  const ids = new Set(jobs.map((j) => j.id));
  const gone = store.jobs.filter((j) => j.project === project && ACTIVE_JOB.has(j.status) && !ids.has(j.id)
    && seen.get(j.id)?.polled);
  if (!gone.length) return false;
  let props = 0;
  for (const job of gone) {
    reported.add(job.id);
    seen.delete(job.id);
    mine.delete(job.id);
    for (const id of job.prop_ids) {
      if (PROP_ENDED.has(job.props?.[id]?.state)) continue;
      store.jobErrors[`${job.stage}:${id}`] = 'Spellcast3D was closed while this was being made, so it was not '
        + 'finished. Press the button again to make it.';
      props += 1;
    }
  }
  if (props) {
    toast(`Spellcast3D was restarted, so ${plural(props, 'prop')} ${props === 1 ? 'was' : 'were'} not finished. `
      + 'Their tiles say which; run them again.', 'warn');
  }
  return true;
}

/**
 * A job has ended: its results show, its props say what went wrong, and a toast sums it up. shown: the props
 * whose result showed already, when they finished (it is not loaded a second time); taken: the props a newer
 * job still has work on ("stage:prop id": handleJobs).
 */
function finishJob(job, shown = new Set(), taken = new Set()) {
  reported.add(job.id);
  // A new prop whose first pictures were being made may have no name yet: the one its prompt gives it.
  const names = (ids) => ids.map((id) => {
    const p = getProp(id);
    return p?.name?.trim() || nameFromPrompt(p?.images?.settings?.prompt) || 'The new prop';
  });
  for (const id of job.prop_ids) if (!shown.has(id)) bump(job.stage, id);
  const errors = Object.entries(job.errors || {});
  const note = (id, msg) => { if (!taken.has(`${job.stage}:${id}`)) store.jobErrors[`${job.stage}:${id}`] = msg; };
  for (const [id, msg] of errors) note(id, msg);
  if (job.status === 'error' && !errors.length && job.progress?.message) {
    for (const id of job.prop_ids) note(id, job.progress.message);
  }
  // What the tool said about a finished result (job.warnings: "this took longer: fewer example pictures are
  // faster", "Stopped after 2 of 4 pictures"): the job's own last words are only "Done.".
  const warnings = Object.entries(job.warnings || {}).filter(([, w]) => typeof w === 'string' && w);
  for (const [id, w] of warnings.slice(0, 3)) {
    toast(job.prop_ids.length > 1 ? `${names([id])[0]}: ${w}` : w, 'warn', 9000);
  }
  if (job.status === 'cancelled') {
    // Qwen-Image 2.1 finishes all the variations of a prop together at the end: what it was drawing is gone.
    // (nor is anything said of a job with no props left: the job that did not make them has told, chain.js)
    if (!warnings.length && job.prop_ids.length && !stoppedAlong.has(job.id)) {
      toast(job.stage === 'images' && job.tool === 'qwen' ? 'Stopped. Pictures Qwen-Image 2.1 had not finished are not kept.'
        : 'Stopped. Anything finished before that is kept.', 'info');
    }
  } else if (errors.length) {
    // One toast per distinct problem: a tool that failed to start fails every prop the same way.
    const byMessage = new Map();
    for (const [id, msg] of errors) byMessage.set(msg, [...(byMessage.get(msg) || []), id]);
    const groups = [...byMessage];
    for (const [msg, ids] of groups.slice(0, 3)) {
      toast(ids.length === 1 ? `${names(ids)[0]}: ${msg}` : `${msg} (${plural(ids.length, 'prop')})`, 'error');
    }
    if (groups.length > 3) toast('More props failed for other reasons. Hover them to see why.', 'error');
  } else if (job.status === 'error') {
    toast(job.progress?.message || 'The job failed. Settings > Debugging shows the tool log. Please try again.', 'error');
  } else if (job.status === 'done') {
    // The pictures made for the prop being prepared are right there on the workbench.
    if (job.prop_ids.every((id) => getProp(id)?.draft)) return;
    const one = job.prop_ids.length === 1;
    const who = one ? names(job.prop_ids)[0] : plural(job.prop_ids.length, 'prop');
    // (what a bake says of the painting itself, a warning, was shown above)
    const kept = (job.painting_kept || []).filter((id) => !job.warnings?.[id]);
    const painting = !kept.length ? '' : one ? ' Your painting was kept.' : ` Your painting was kept on ${plural(kept.length, 'prop')}.`;
    toast(`${MADE[job.stage]?.[one ? 0 : 1] || 'Results'} ready for ${who}.${painting}`, 'success');
  }
}

/**
 * Queues a job of `stage` for the props. tool: the tool that runs it (Retopo: the props' method, one job
 * per method; the hub refuses props set to another one); without it the hub uses the stage's own tool.
 * params: extra job parameters. after: ids of the jobs it builds on (chain.js).
 */
export async function startJob(stage, propIds, { tool = null, params = null, after = null } = {}) {
  await flushSettings();
  await savesOnTheirWay.flushAll();     // a shape sculpted a moment ago is in its file before the job reads it
  if (hasUnsaved()) throw new Error(`${unsaved()} Nothing was started.`);
  const body = { stage, project: projectId(), prop_ids: propIds };
  if (tool) body.tool = tool;
  if (params) body.params = params;
  if (after?.length) body.after = after;
  const job = await api('POST', '/api/jobs', body);
  mine.add(job.id);
  for (const id of propIds) delete store.jobErrors[`${stage}:${id}`];
  store.jobs = [job, ...store.jobs.filter((j) => j.id !== job.id)];
  seen.set(job.id, { status: job.status, states: statesOf(job) });
  emit('jobs');
  pollJobsNow();
  return job;
}

let runsForAll = [];   // [{stage, ids}]: the jobs of each press of a stage's own button, until they have ended

/**
 * The work of `stage`'s own button, the one for every prop: queues `plan` ([[the hub's stage, prop ids, tool, the job's
 * own params if it has any], ...]) and remembers its jobs, which complete the stage once they have run to their end
 * (completeStages). run: the ids of the jobs these build on; each new one joins them (stages/onego.js).
 */
export async function startForAll(stage, plan, params = null, run = null) {
  const ids = [];
  for (const [work, propIds, tool, own] of plan) {
    ids.push((await startJob(work, propIds, { tool, params: own ? { ...params, ...own } : params, after: run && [...run] })).id);
    run?.push(ids.at(-1));
  }
  if (ids.length) runsForAll.push({ stage, ids });
}

/**
 * Completes the stages whose own button's jobs have all ended (store.completed): none of them stopped, and something
 * made. A prop that failed does not hold its stage back: it is the one to make again by itself. (A job that was left no
 * props was not stopped.)
 */
export function completeStages() {
  runsForAll = runsForAll.filter(({ stage, ids }) => {
    const jobs = ids.map((id) => store.jobs.find((j) => j.id === id));
    if (jobs.some((j) => !j || ACTIVE_JOB.has(j.status))) return true;
    if (jobs.every((j) => j.status !== 'cancelled' || !j.prop_ids.length) && jobs.some((j) => Object.values(statesOf(j)).includes('done'))) {
      store.completed[stage] = true;
    }
    return false;
  });
}

export async function cancelJob(job) {
  const run = runOf(job);
  let stop = [job];
  if (run.length > 1) {
    stop = await askWhatToStop(job, run);
    if (!stop) return;
    for (const { id } of stop) if (id !== job.id) stoppedAlong.add(id);
  } else if (job.prop_ids.length > 1) {
    const ok = await confirmDialog({
      title: 'Stop this batch?',
      message: `This stops the whole batch of ${plural(job.prop_ids.length, 'prop')}. Props that are already finished keep their results.`,
      ok: 'Stop batch', danger: true,
    });
    if (!ok) return;
  }
  for (const { id } of stop) {      // (the last one first: none of them begins meanwhile)
    const updated = await api('POST', `/api/jobs/${encodeURIComponent(id)}/cancel`);
    store.jobs = store.jobs.map((j) => (j.id === updated.id ? updated : j));
  }
  emit('jobs');
  pollJobsNow();
}

// ---- tools ------------------------------------------------------------------------------------

function patchTool(tool, data) {
  if (!store.status?.tools || !data || typeof data !== 'object') return;
  store.status.tools[tool] = { ...store.status.tools[tool], ...data };
  statusPatched();
  emit('status');
}

export async function startTool(tool) {
  patchTool(tool, await api('POST', `/api/tools/${tool}/start`));
  pollStatusSoon(700);
}

/**
 * Asks the hub to have a tool ready before a job asks for it (`wish`: rules.js warmAsk). Nothing is shown, and a
 * request that fails is only logged.
 */
export function warmTool(tool, wish = {}) {
  api('POST', `/api/tools/${tool}/warm`, wish)
    .then(({ warmed, ...status }) => {
      if (!warmed) return;
      patchTool(tool, status);
      pollStatusSoon(700);
    })
    .catch((e) => console.warn(`Could not start ${tool} early:`, e));
}

async function stopTool(tool) {
  patchTool(tool, await api('POST', `/api/tools/${tool}/stop`));
  pollStatusSoon(700);
}

/**
 * Stop and start again (e.g. so new settings apply). The hub starts it once the stop has finished; with a `wish`
 * (rules.js warmAsk: e.g. the image generator's {stage}) it starts it for that, as an arrival at the stage would.
 */
export async function restartTool(tool, wish = null) {
  await stopTool(tool);
  if (!wish) {
    await startTool(tool);
    return;
  }
  const status = await api('POST', `/api/tools/${tool}/warm`, { ...wish, displace: true });
  delete status.warmed;
  patchTool(tool, status);
  pollStatusSoon(700);
}

/** Asks before stopping a tool, or before a start that stops another GPU tool. Returns true if acted. */
export async function toggleTool(tool) {
  const st = toolStatus(tool);
  if (!st) return false;
  const name = toolName(tool);
  if (RUNNING.has(st.state)) {
    const ok = await confirmDialog({
      title: `Stop ${name}?`,
      message: `This frees the memory ${name} uses. Anything it is generating right now will be stopped.`
        // Instant Meshes keeps the viewers' guide strokes only in memory.
        + (tool === 'imesh' ? ' Retopo guide strokes you have not saved are lost.' : '')
        + ' It starts again automatically when you need it.',
      ok: `Stop ${name}`, danger: true,
    });
    if (ok) await stopTool(tool);
    return ok;
  }
  if (st.state === 'stopping') return false;
  if (st.state === 'installing') {
    await confirmDialog({
      title: `${name} is still being installed`,
      message: 'It starts by itself as soon as its installation is finished. Anything that needs it waits until then.',
      ok: 'OK', cancel: null,
    });
    return false;
  }
  if (st.state === 'not_installed' || st.state === 'unsupported' || st.supported === false || st.installed === false) {
    await confirmDialog({
      title: `${name} can't start`,
      message: st.reason || st.message || `${name} is not installed. Close Spellcast3D and start it again to finish the installation.`,
      ok: 'OK', cancel: null,
    });
    return false;
  }
  const others = gpuToolsToStop(tool);
  if (others.length) {
    const ok = await confirmDialog({
      title: `Start ${name}?`,
      message: `Only one GPU tool runs at a time, so ${others.join(' and ')} will be stopped to free video memory.`,
      ok: `Start ${name}`,
    });
    if (!ok) return false;
  }
  await startTool(tool);
  return true;
}

/**
 * The GPU tools a start of `tool` stops: those on the graphics card (holds_gpu), when `tool` takes the card as it
 * starts (gpu_at_start). One that takes it only at its first job (Pixal3D) starts beside them, and a tool running
 * without the card is not stopped (a status without holds_gpu counts every running GPU tool).
 */
function gpuToolsToStop(tool) {
  const tools = store.status?.tools || {};
  if (!tools[tool]?.uses_gpu || tools[tool].gpu_at_start === false) return [];
  if (store.settings?.gpu_exclusive === false) return [];
  return Object.entries(tools)
    .filter(([id, t]) => id !== tool && t.uses_gpu && RUNNING.has(t.state) && t.holds_gpu !== false)
    .map(([id]) => toolName(id));
}

// ---- status poll ------------------------------------------------------------------------------

let statusTimer = null;   // the next poll, while it waits (null once it has begun)
let statusDue = 0;        // when it begins (Date.now())
let statusPolls = 0;      // numbers the status polls as they are sent
// The newest poll whose answer the page shows - or that a change the page made itself since (statusPatched) is newer
// than: an answer to an older one, arriving late, would show the tools as they were before.
let statusShown = 0;

export function pollStatusSoon(ms = 0) {
  clearTimeout(statusTimer);
  statusDue = Date.now() + ms;
  statusTimer = setTimeout(pollStatus, ms);
}

/**
 * The page has changed store.status itself, with what the hub answered (a tool started, stopped or warmed; a download
 * begun): every poll sent before is older than that, and its answer is dropped. A tool just started would otherwise
 * show as stopped again until the next poll.
 */
function statusPatched() {
  statusShown = statusPolls;
}

async function pollStatus() {
  statusTimer = null;
  const seq = ++statusPolls;
  try {
    const status = await api('GET', '/api/status');
    if (seq > statusShown) {
      statusShown = seq;
      const before = store.status;
      const wasOffline = !store.connected;
      store.status = status;
      store.connected = true;
      emit('status', before);
      if (wasOffline) {   // back: send what could not be saved meanwhile
        flushSettings();
        if (uiUnsaved) saveUiSoon();
      }
    }
  } catch (e) {
    if (e.status === 0 && seq > statusShown) {
      statusShown = seq;
      store.connected = false;
      emit('status', store.status);
    }
  }
  const starting = Object.values(store.status?.tools || {}).some((t) => t.state === 'starting' || t.state === 'stopping')
    || !!store.status?.multiview?.downloading || !!store.status?.qwen_full?.downloading
    || !!store.status?.flux3?.downloading || !!store.status?.hi3d?.downloading || !!store.status?.hi3d?.finishing
    || !!store.status?.direct3d?.downloading || !!store.status?.direct3d_bold?.downloading;
  const next = document.hidden ? HIDDEN_POLL : starting || !store.connected ? 1500 : 2500;
  // A poll asked for sooner while this one was on its way (a tool started: in 700 ms) is kept, never put off.
  if (statusTimer === null || statusDue > Date.now() + next) pollStatusSoon(next);
}

/**
 * Starts the one-time download of Pixal3D's multi-view models (about 22 GB): the hub fetches them in the
 * background, and the status poll follows it (status.multiview: {available, downloading, done_bytes,
 * total_bytes, error}).
 */
export async function downloadMultiview() {
  const multiview = await api('POST', '/api/pixal3d/multiview/download');
  if (store.status && multiview) {
    store.status.multiview = multiview;
    statusPatched();
    emit('status');
  }
  pollStatusSoon(1500);
}

/**
 * Starts the one-time download of Hi3D's AI models (about 11.4 GB, into models\hi3d): the hub fetches them in the
 * background and then measures Hi3D's convolutions on the graphics card; the status poll follows it (status.hi3d:
 * {available, code, downloading, waiting, finishing, done_bytes, total_bytes, error}).
 */
export async function downloadHi3d() {
  const hi3d = await api('POST', '/api/hi3d/download');
  if (store.status && hi3d) {
    store.status.hi3d = hi3d;
    statusPatched();
    emit('status');
  }
  pollStatusSoon(1500);
}

/**
 * Starts the one-time download of Direct3D-V3's AI models (bold false) or of the stage its Bold way starts from (true),
 * into models\direct3d; the status poll follows it (status.direct3d / status.direct3d_bold: {available, code,
 * downloading, waiting, done_bytes, total_bytes, error}).
 */
export async function downloadDirect3d(bold) {
  const [route, key] = bold ? ['/api/direct3d/bold/download', 'direct3d_bold'] : ['/api/direct3d/download', 'direct3d'];
  const state = await api('POST', route);
  if (store.status && state) {
    store.status[key] = state;
    statusPatched();
    emit('status');
  }
  pollStatusSoon(1500);
}

/**
 * Changes what holds for the open project's whole 3D-Refine stage (project.refine: {refiner, way}; projects.py
 * refine_settings), saved in the project at once: every refine job of the project sends it.
 */
export async function setRefine(patch) {
  const ref = projectRef();
  Object.assign(store.project.refine, patch);
  emit('project', { hard: false });
  await renameDone();
  const saved = await api('PATCH', projectApi(ref.id), { refine: patch });
  if (projectId() === ref.id) store.project.refine = saved.refine;
}

/**
 * The project's samplers' steps for `model` in `stage` ('mesh' or 'refine'): `count`, or null for the model's own;
 * used by the jobs started from now on (projects.steps_settings).
 */
export async function setSteps(stage, model, count) {
  const ref = projectRef();
  const steps = store.project.steps ?? {};
  store.project.steps = { ...steps, [stage]: { ...steps[stage], [model]: count ?? undefined } };
  emit('project', { hard: false });
  await renameDone();
  const saved = await api('PATCH', projectApi(ref.id), { steps: { [stage]: { [model]: count } } });
  if (projectId() === ref.id) store.project.steps = saved.steps;
}

// The Images stage's models that are a download of their own: its route and its key in /api/status.
const MODEL_DOWNLOADS = {
  full: ['/api/qwen/full/download', 'qwen_full'],
  flux3: ['/api/flux3/download', 'flux3'],
};

/**
 * Starts the download of an optional image model - 'full', the full Qwen-Image 2.1 (about 4 GB at the default size;
 * the installer brings only the Turbo), into models\qwen-image, or 'flux3', FLUX.3 Image Klein (about 7 GB), into
 * models\flux3-klein: the hub fetches it in the background and opens its folder in File Explorer, where it arrives;
 * the status poll follows it (status.qwen_full / status.flux3: {available, downloading, waiting, done_bytes,
 * total_bytes, error}; flux3 also says "engine").
 */
export async function downloadModel(model) {
  const [path, key] = MODEL_DOWNLOADS[model];
  const { opened, ...state } = await api('POST', path) || {};   // "opened" (File Explorer) is no part of the status
  if (store.status && state.total_bytes) {
    store.status[key] = state;
    statusPatched();
    emit('status');
  }
  pollStatusSoon(1500);
}

// ---- "Made for", "Add collision", "Also save the high poly" (project.export; stages/exportopts.js) ----------

// projectRef().engineAsked, until the hub has answered: {had: its choice, latest: the keys picked since, each as picked
// last}.
let engineSent = Promise.resolve();   // the picks on their way to the hub, one after the other
let engineTurns = 0;      // picks made here: what was asked of the hub before the newest one says nothing
let rereading = null;
// What the artist reads when the hub does not take a pick of a key.
const UNSAVED_PICK = {
  engine: 'What the models are made for', collision: 'Whether the models get collision', high: 'Whether the high poly is saved too',
};

/**
 * Resolves once every pick of "Made for" and "Add collision" is with the hub and what the hub was asked for is here
 * (before the props are saved as it says: the click that saves may be the one that turned to this window).
 */
export const engineSaved = () => Promise.all([engineSent, rereading]);

/** A project's choice, every key of it. */
const exportOf = (project) => ({
  engine: project?.export?.engine ?? null, collision: project?.export?.collision === true,
  high: project?.export?.high !== false,
});

/** Shows `choice` (the keys it holds) on the page, when project `id` is the open one. */
function showExport(id, choice) {
  if (projectId() !== id) return;
  const shown = exportOf(store.project);
  if (Object.entries(choice).every(([key, value]) => shown[key] === value)) return;
  store.project.export = { ...store.project.export, ...choice };
  emit('project', { hard: false });
}

/** Keeps on a project just read what was picked here and the read cannot know (`turn`: engineTurns when asked for). */
function keepEngine(project, turn = engineTurns) {
  const asked = projectRef(project.id).engineAsked;
  if (asked) project.export = { ...project.export, ...asked.latest };
  else if (turn !== engineTurns) project.export = store.project.export;
}

/**
 * The hub's choice of a project, asked by a change of nothing, which writes nothing: reading the project would count as
 * opening it.
 */
const hubExport = async (id) => exportOf(await api('PATCH', projectApi(id), { export: {} }));

/**
 * Changes one key of the open project's choice: shown at once, saved in the project, the picks one after the other.
 * Only that key is sent, so that the other stays what the hub has. A pick the hub does not take goes back to that.
 */
function pickExport(key, value) {
  const ref = projectRef();
  const asked = (ref.engineAsked ||= { had: exportOf(store.project), latest: {} });
  const mine = (asked.latest = { ...asked.latest, [key]: value });
  engineTurns++;
  showExport(ref.id, { [key]: value });
  engineSent = engineSent.then(async () => {
    let now;
    await renameDone();
    try {
      now = asked.had = exportOf(await api('PATCH', projectApi(ref.id), { export: { [key]: value } }));
    } catch (e) {
      toast(`${UNSAVED_PICK[key]} could not be saved: ${e.message || e}`, 'error');
      now = await hubExport(ref.id).catch(() => asked.had);
    }
    if (asked.latest !== mine) return;     // a later pick follows: it says how this ends
    delete ref.engineAsked;
    showExport(ref.id, now);
  });
  return engineSent;
}

/** Makes the open project's models for `engine` (null: all formats). */
export const setEngine = (engine) => pickExport('engine', engine);

/** Whether the open project's models get collision, where their engine takes it. */
export const setCollision = (on) => pickExport('collision', on);

/** Whether Export all saves the high poly of the open project's baked props too. */
export const setHigh = (on) => pickExport('high', on);

/** Takes what the hub has, which another tab may have changed. */
export function rereadEngine() {
  const ref = projectRef();
  if (!ref.id || ref.engineAsked || rereading) return rereading || Promise.resolve();
  const turn = engineTurns;
  rereading = hubExport(ref.id)
    .then((choice) => { if (turn === engineTurns) showExport(ref.id, choice); })
    .catch((e) => console.warn('Could not read what the models are made for:', e.message))
    .finally(() => { rereading = null; });
  return rereading;
}

// A hidden tab polls every 30 s (enough to notice a finished job); coming back catches up at once.
document.addEventListener('visibilitychange', () => {
  if (document.hidden) return;
  pollStatusSoon(0);
  if (store.project) {
    pollJobsNow();
    rereadEngine();
  }
});
// (two windows side by side are both visible: the one the artist turns to has the focus)
globalThis.addEventListener?.('focus', () => { rereadEngine(); });

// ---- Forge model list (Forge Neo only: spellcast3d-config.ini picks the image generator) -------

let modelsReq = null;

export function loadModels(refresh = false) {
  if (modelsReq && !refresh) return modelsReq;
  store.models = { ...store.models, state: 'loading' };
  emit('models');
  modelsReq = api(refresh ? 'POST' : 'GET', refresh ? '/api/forge/refresh' : '/api/forge/models')
    .then((data) => { store.models = { state: 'ready', data, message: '' }; })
    .catch((e) => { store.models = { state: e.status === 409 ? 'offline' : 'error', data: null, message: e.message }; })
    .finally(() => { modelsReq = null; emit('models'); });
  return modelsReq;
}
