// The open project gets another name (actions.js renameProject): its folder is renamed too, so its id changes, and the
// hub knows nothing under the old one any more. What the page holds for the project goes along:
//  - Whoever saves something later (a brush stroke, a setting) keeps projectRef() instead of the id, reads `id` as it
//    sends, and waits for a rename under way first (renameDone).
//  - A request asked for as the project is renamed goes to the name it has then, whoever asked (inProject, by api.js).
//  - Whoever keeps something under the id listens to 'renamed' ({was, now}) and moves it. That comes at once with the
//    hub's answer, before the page is drawn again.
// Another project that gets the old name later has nothing of this one: it gets a ref of its own.

import { ApiError } from './api.js';
import { emit, projectId } from './store.js';

const refs = new Map();     // a project's id as it is now -> its ref
let underWay = null;        // the rename the hub is asked for now
const OF_PROJECT = /^\/api\/projects\/([^/?]+)(.*)$/;      // (api.js projectApi)
// (The hub may have renamed it all the same. The page does not look for it: a copy of the project looks just like it.)
const UNKNOWN = 'Spellcast3D did not answer, so it is not known whether the project was renamed. Make sure its black '
  + 'console window is open, then reload this page and look which name the project has.';

/** The project called `id` now -> {id}: the same object for as long as the page is open, its id always the current one. */
export function projectRef(id = projectId()) {
  if (!refs.has(id)) refs.set(id, { id });
  return refs.get(id);
}

/** Null, or while a project is being renamed a promise: resolved once its ref has the id to send to, renamed or refused. */
export const renameDone = () => underWay && underWay.then(() => {}, () => {});

/**
 * Renames the project of `ref` by `ask()` (-> the project as the hub has it then): its ref and what is kept under its id
 * go to the new one, then `shown(it, whether it is the open project)`, all at once. A refusal is thrown on, and nothing
 * has moved. One at a time (actions.js renameProject).
 */
export async function renaming(ref, ask, shown) {
  const mine = (async () => {
    const fresh = await ask().catch((e) => { throw e.status === 0 ? new ApiError(0, UNKNOWN) : e; });
    const [was, now] = [ref.id, fresh.id];
    const open = projectId() === was;
    if (now !== was) {
      refs.delete(was);
      ref.id = now;
      refs.set(now, ref);
      emit('renamed', { was, now, exports: fresh.exports_followed });
    }
    shown(fresh, open);
  })();
  underWay = mine;
  try {
    await mine;
  } finally {
    if (underWay === mine) underWay = null;
  }
}

/**
 * `send(path)`, a request to the hub, for the project as it is called now: while that is being renamed it waits, and one
 * that the rename overtook (404: the hub did nothing) is sent again to the new name.
 */
export function inProject(path, send) {
  const [, name, rest] = OF_PROJECT.exec(path) || [];
  const of = name && decodeURIComponent(name);
  const ref = refs.get(of) || (of && of === projectId() ? projectRef(of) : null);
  return ref ? toRef(ref, rest, send) : send(path);
}

async function toRef(ref, rest, send) {
  const wait = rest !== '/rename';       // (the rename itself waits for none)
  const again = rest !== '/game-folder'; // (choosing one opens a window: never a second time by itself)
  for (;;) {
    if (wait && underWay) await renameDone();
    const { id } = ref;
    try {
      return await send(`/api/projects/${encodeURIComponent(id)}${rest}`);
    } catch (e) {
      if (e.status !== 404 || !again) throw e;
      if (wait && underWay) await renameDone();
      if (ref.id === id) throw e;
    }
  }
}

/** Moves the entries of `map` whose keys start with a project's id ("project/...") from `was` to `now`. */
export function moveKeys(map, { was, now }) {
  for (const key of [...map.keys()]) if (key.startsWith(`${now}/`)) map.delete(key);   // (of a project gone since)
  for (const [key, value] of [...map]) {
    if (!key.startsWith(`${was}/`)) continue;
    map.delete(key);
    map.set(now + key.slice(was.length), value);
  }
}
