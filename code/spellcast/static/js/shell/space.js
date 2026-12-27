// "Deleted props and disk space…" (the project menu): what each prop uses on the disk, the deleted props - each with
// its picture, Restore and Remove for good -, what a removal could not delete, and at the bottom the two buttons that
// free space: every deleted prop at once, and the converted files a save keeps. The only place on the page where an artist's work is removed for good:
// each such button asks first, starting on Cancel, and nothing here happens by itself (the hub's space.py). While the
// hub works on the project it removes nothing, and its own sentence says why. What went wrong is said in the dialog:
// a toast would lie under it. The folder is measured again and again while the hub is busy, so what is on screen stays
// the same elements and only their words change: a list keeps its place, and a button the keyboard focus.

import { api, projectApi } from '../api.js';
import { h, formatBytes, plural, timeAgo } from '../dom.js';
import { icon } from '../icons.js';
import { ACTIVE_JOB, emit, on, projectId, store } from '../store.js';
import { restoreProp } from '../actions.js';
import { confirmDialog, modal } from '../ui.js';
import { croppedPicture } from '../cropped.js';
import { nameTaken } from '../stages/samenames.js';

const AGAIN_MS = 3000;    // an import or a save is no job: asked again so long after an answer, and after none came
const enc = encodeURIComponent;
const LEFT = 'Some files could not be deleted: they are open in another program, or protected. '
  + 'Once they are free, “Remove what is left” removes them.';
const LEFT_CACHE = 'Some files could not be deleted: they are open in another program, or protected. '
  + 'Try again once they are free.';

const sizeOf = (bytes) => (bytes > 0 ? formatBytes(bytes) : '0 KB');
const nameOf = (d) => d.prop_name || 'Prop without a name';

/** The deleted props "Remove all" removes: not one that is in the props list too (its files stay, the hub says so). */
export const removable = (space) => space.deleted.filter((d) => !d.listed);

/** The words of "Remove all": with what tools left of deleted props, which goes too; '' when no prop can go. */
export function removeAllLabel(space) {
  const props = removable(space);
  const bytes = props.reduce((sum, d) => sum + d.bytes, 0) + space.leftovers.bytes;
  return props.length ? `Remove all deleted props (${sizeOf(bytes)})` : '';
}

/** What a deleted prop's row says under its name. */
export function deletedNote(d) {
  const ago = timeAgo(d.deleted_at);
  const when = [ago ? `Deleted ${ago}` : 'Deleted', sizeOf(d.bytes)].join(' · ');
  if (d.listed) return `${when}. A prop in your list still counts on these files, so they stay.`;
  return d.restorable ? when : `${when}. It cannot be brought back: its folder has changed.`;
}

/** Makes `els` (null: none) the children of `host`, touching only what changed: one that stays is not taken out, which
 *  would cost it the keyboard focus, a list its place and a picture its loading. */
function put(host, els) {
  const wanted = els.filter(Boolean);
  for (const el of [...host.children]) if (!wanted.includes(el)) el.remove();
  wanted.forEach((el, i) => { if (host.children[i] !== el) host.insertBefore(el, host.children[i] ?? null); });
}

/** Turns a button on or off; `why`: its tooltip. */
function setButton(button, off, why) {
  button.disabled = off;
  if (why) button.setAttribute('title', why);
  else button.removeAttribute('title');
}

/** Opens the dialog for the open project -> resolves once it is closed. */
export async function openSpace() {
  const pid = projectId();
  if (!pid) return;
  const at = projectApi(pid);
  let space = null;       // the hub's answer (GET .../space)
  let working = false;    // a restore or a removal is on its way
  let closed = false;
  let loading = false;    // one measuring at a time: it reads the whole folder, which can take long
  let outdated = false;   // something changed since it began: its answer is not drawn, and it is measured again
  let again = 0;          // the timer of the next one, 0: none
  let said = '';          // what the last restore or removal had to say
  let unmeasured = '';    // why the last measuring failed, until one succeeds
  const note = h('p', { class: 'space-note', role: 'alert', hidden: true });
  const measuring = h('p', { class: 'hint' }, 'Measuring the project’s folder…');
  const main = h('div', { class: 'space-main' }, measuring);
  const m = modal({ title: 'Deleted props and disk space', wide: true, className: 'space-dialog', body: [note, main] });

  function drawNote() {
    const words = [said, unmeasured].filter(Boolean).join(' ');
    if (note.textContent !== words) note.textContent = words;     // (read aloud when it changes)
    note.hidden = !words;
  }

  const jobActive = () => store.jobs.some((j) => ACTIVE_JOB.has(j.status));

  async function load() {
    clearTimeout(again);
    again = 0;
    if (loading) {
      outdated = true;
      return;
    }
    loading = true;
    let fresh;
    do {
      outdated = false;
      fresh = null;
      unmeasured = '';
      try {
        fresh = await api('GET', `${at}/space`);
      } catch (e) {
        unmeasured = e.message;
      }
    } while (outdated && !closed);
    loading = false;
    if (closed) return;
    drawNote();
    if (fresh) {
      space = fresh;
      draw();
    } else if (!space) {
      measuring.textContent = 'The project’s folder could not be measured. Spellcast3D keeps trying.';
    }
    if (!fresh || (space.busy && !jobActive())) again = setTimeout(load, AGAIN_MS);
  }
  // Jobs say themselves when the last one has ended; without one the timer asks.
  const offJobs = on('jobs', () => { if (space?.busy && !working && !loading && !again && !jobActive()) load(); });

  /** Runs `fn` with the buttons off, says what went wrong, and measures again. */
  async function act(fn) {
    if (working) return;
    working = true;
    said = '';
    drawNote();
    draw();
    try {
      said = await fn() || '';
    } catch (e) {
      said = e.message;
    }
    working = false;
    if (closed) return;
    drawNote();
    draw();
    m.dialog.querySelector('.modal-head .icon-btn')?.focus();   // (the button pressed may be gone)
    await load();
  }

  /** What was restored or removed leaves the list at once (measuring again can take long), and the props column is
   *  told: its Ctrl+Z no longer asks for it. */
  function gone(names) {
    space.deleted = space.deleted.filter((d) => !names.includes(d.name));
    for (const name of names) emit('deleted-gone', name);
  }

  const restore = (d) => act(async () => {
    const prop = await restoreProp(d.name);
    gone([d.name]);
    return nameTaken(d.prop_name, prop?.name);
  });

  async function remove(d) {
    const ok = await confirmDialog({
      title: `Remove “${nameOf(d)}” for good?`,
      message: `This cannot be undone. Its pictures, 3D models and textures (${sizeOf(d.bytes)}) are deleted from your disk. `
        + 'What you saved into the exports folder stays.',
      ok: 'Remove for good', danger: true,
    });
    if (!ok) return;
    await act(async () => {
      const { removed, left } = await api('DELETE', `${at}/deleted/${enc(d.name)}`);
      gone(removed);
      return left ? LEFT : '';
    });
  }

  async function removeAll() {
    const props = removable(space);
    const ok = await confirmDialog({
      title: `Remove ${props.length === 1 ? 'the deleted prop' : `all ${props.length} deleted props`} for good?`,
      message: [`This cannot be undone. The pictures, 3D models and textures of ${plural(props.length, 'deleted prop')} are deleted `
        + 'from your disk. What you saved into the exports folder stays.', `${names(props)}.`,
      ...(space.leftovers.count ? ['The files left over from deleted props go too.'] : [])],
      ok: 'Remove for good', danger: true,
    });
    // By their names: a prop deleted in another window meanwhile is not one the artist was asked about.
    if (ok) await clearDeleted(props.map((d) => d.name));
  }

  /** What a removal could not delete, and what tools wrote for props that were deleted: no deleted prop goes with it. */
  async function removeLeft() {
    const ok = await confirmDialog({
      title: 'Remove what is left of deleted props for good?',
      message: 'This cannot be undone. No prop uses these files any more, and the deleted props you can restore stay.',
      ok: 'Remove for good', danger: true,
    });
    if (ok) await clearDeleted([]);
  }

  /** Removes the deleted props `which` (their folders' names) for good, and all leftovers. */
  const clearDeleted = (which) => act(async () => {
    const { removed, left } = await api('POST', `${at}/space/clear`, { deleted: which });
    gone(removed);
    return left ? LEFT : '';
  });

  const clearCache = () => act(async () => {
    const { left } = await api('POST', `${at}/space/clear`, { export_cache: true });
    return left ? LEFT_CACHE : '';
  });

  const bin = (onclick) => h('button', { type: 'button', class: 'icon-btn small', onclick }, icon('trash'));
  const button = (cls, onclick, label = '') => h('button', { type: 'button', class: cls, onclick }, label);

  /** A deleted prop's row -> {el, update(d)}. */
  function deletedRow() {
    let d = null;
    const picture = croppedPicture({ class: 'space-img', ratio: 4 / 3, lazy: true });
    const name = h('b');
    const about = h('small');
    const back = button('btn small', () => restore(d), 'Restore');
    const remover = bin(() => remove(d));
    const box = h('span', { class: 'space-pic' }, icon('cube'), picture.el);
    const words = h('span', { class: 'space-words' }, name, about);
    const el = h('li', { class: 'space-row deleted' }, box, words);
    function update(now) {
      d = now;
      picture.update(d.thumb ? `/files/${enc(pid)}/${d.thumb.split('/').map(enc).join('/')}` : null);
      name.textContent = nameOf(d);
      about.textContent = deletedNote(d);
      setButton(back, working);
      setButton(remover, working || !!space.busy, space.busy || 'Remove for good');
      remover.setAttribute('aria-label', `Remove ${nameOf(d)} for good`);
      put(el, [box, words, d.restorable && back, !d.listed && remover]);
    }
    return { el, update };
  }

  /** A line with a size -> {el, update({label, bytes})}. */
  function sizeRow() {
    const words = h('span', { class: 'space-words' });
    const size = h('span', { class: 'space-size' });
    return {
      el: h('li', { class: 'space-row' }, words, size),
      update({ label, bytes }) {
        words.textContent = label;
        size.textContent = sizeOf(bytes);
      },
    };
  }

  /** A list whose rows stay the same elements while it is drawn again -> {el, update([[key, what its row shows]])}. */
  function keptList(makeRow) {
    const el = h('ul', { class: 'space-list' });
    let rows = new Map();
    return {
      el,
      update(entries) {
        rows = new Map(entries.map(([key]) => [key, rows.get(key) || makeRow()]));
        for (const [key, shown] of entries) rows.get(key).update(shown);
        put(el, [...rows.values()].map((row) => row.el));
      },
    };
  }

  const total = h('b');
  const totalLine = h('p', { class: 'space-total' }, 'This project uses ', total, '.');
  const propsHead = h('h3', null, 'Props');
  const propsList = keptList(sizeRow);
  const deletedHead = h('h3', null, 'Deleted props');
  const deletedList = keptList(deletedRow);
  const linked = h('p', { class: 'hint' }, 'The project’s “deleted” folder is a link to another place. Spellcast3D does not look into it from here, and removes nothing from it.');
  const none = h('p', { class: 'hint' }, 'None. A prop you delete is kept here until you remove it for good.');
  const leftWords = h('p', { class: 'hint' });
  const leftButton = button('btn small', removeLeft, 'Remove what is left');
  const leftLine = h('div', { class: 'space-left' }, leftWords, leftButton);
  const busyLine = h('p', { class: 'space-busy' });
  const allButton = button('btn danger', removeAll);
  const cacheButton = button('btn', clearCache);
  const cacheHint = h('p', { class: 'hint' }, 'The export cache holds converted files, so that saving them again is quick. They are made again the next time you save.');
  const foot = h('div', { class: 'space-foot' });

  function draw() {
    if (!space) return;
    const all = removeAllLabel(space);
    const off = working || !!space.busy;
    total.textContent = sizeOf(space.total);
    const props = space.props.filter((p) => !p.draft || p.bytes > 0).map((p) => [p.id,
      { label: p.name || (p.draft ? 'The new prop in Images' : 'Prop without a name'), bytes: p.bytes }]);
    if (space.other > 0) props.push(['', { label: 'Everything else in the project’s folder', bytes: space.other }]);
    propsList.update(props);
    deletedList.update(space.deleted.map((d) => [d.name, d]));
    leftWords.textContent = `Files left over from deleted props: ${sizeOf(space.leftovers.bytes)}.`;
    setButton(leftButton, off, space.busy);
    busyLine.textContent = space.busy || '';
    allButton.textContent = all;
    setButton(allButton, off, space.busy);
    cacheButton.textContent = `Clear the export cache (${sizeOf(space.export_cache)})`;
    setButton(cacheButton, off || !space.export_cache, space.busy);
    put(foot, [all && allButton, cacheButton, cacheHint]);
    put(main, [totalLine, propsHead, propsList.el, deletedHead,
      space.linked ? linked : space.deleted.length ? deletedList.el : none,
      space.leftovers.count > 0 && leftLine, space.busy && busyLine, foot]);
  }

  load();
  await m.done;
  closed = true;
  clearTimeout(again);
  offJobs();
}

/** "Barrel, Crate and 3 more": what "Remove all" is about to remove. */
export function names(props, most = 8) {
  const shown = props.slice(0, most).map(nameOf);
  const more = props.length - shown.length;
  if (more) return `${shown.join(', ')} and ${more} more`;
  return shown.length > 1 ? `${shown.slice(0, -1).join(', ')} and ${shown.at(-1)}` : shown.join('');
}
