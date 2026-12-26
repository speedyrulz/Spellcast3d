// "Back up as a zip…" and "Open a backup…" (the project menu): the hub packs the open project into one zip in the
// exports folder, or adds the project of such a zip to the projects. One of the two runs at a time, in the hub
// (GET /api/transfer), and the dialog here only follows it: how much is done, Cancel, and how it ended. What was
// changed a moment ago is saved first (actions.js saveEverything). While it runs the dialog stays, so that nothing
// is changed meanwhile: Escape and "x" cancel nothing and say so. It can be closed while the changes are saved
// (nothing starts then), while the file window is open (a zip chosen there is still opened) and while the hub does
// not answer (it goes on, and the dialog comes back). A page loaded again meanwhile shows it again (mountBackup).
// What went wrong is said in the dialog: a toast would lie under it.

import { api, projectApi } from '../api.js';
import { h, formatBytes } from '../dom.js';
import { icon } from '../icons.js';
import { on, projectId, store } from '../store.js';
import { openProject, saveEverything } from '../actions.js';
import { progressBar } from '../controls.js';

const AGAIN_MS = 700;          // asked again so long after an answer, and after none came
const SILENT_MS = 8000;        // no answer for so long: the hub does not answer, and the dialog can be closed
const PICKED_MS = 1500;        // after a page was loaded again with the file window open: asked so often ...
const PICKED_TRIES = 400;      // ... and so many times (10 minutes)
const KEPT = 'spellcast3d.transfer';     // sessionStorage: what this tab is following, for a page loaded again

const TITLES = { backup: 'Back up as a zip', open: 'Open a backup' };
const NOTHING = { backup: 'nothing is backed up', open: 'nothing is opened' };
const NOT_BEGUN = { backup: 'The backup did not start.', open: 'Nothing was opened.' };
const FAILED = { backup: 'The backup failed.', open: 'The backup could not be opened.' };
const CANCELLED = { backup: 'Cancelled: no zip file was made.', open: 'Cancelled: nothing was added to your projects.' };
const UNKNOWN = {
  backup: 'How the backup ended is not known: Spellcast3D was started again, or another one was begun meanwhile. A '
    + 'finished backup is in the exports folder. One that was not finished leaves no zip file.',
  open: 'How this ended is not known: Spellcast3D was started again, or another one was begun meanwhile. If the '
    + 'project is not in the project menu, open the backup again.',
};
// What the dialog says about the zip, all the time.
const ABOUT = {
  backup: [
    'The zip is saved in the exports folder. Left out: deleted props, AI models, your settings and saved exports.',
    'Copy the backup to another drive, so that it is still there if this one fails.',
    'It holds the project’s pictures and prompts: think of that before you share it.',
  ],
  open: ['The backup is added as a project of its own. None of your projects is replaced.'],
};
const NO_ANSWER = 'Spellcast3D does not answer. Make sure its black console window is still open. This window keeps '
  + 'asking.';

/** "3.2 of 11.8 GB" (the unit once when both have the same). */
export function amount(done, total) {
  const all = formatBytes(total);
  if (!(done > 0)) return `0 of ${all}`;
  const got = formatBytes(done);
  const unit = all.slice(all.indexOf(' '));
  return `${got.endsWith(unit) ? got.slice(0, -unit.length) : got} of ${all}`;
}

// ---- what a page loaded again needs to know -------------------------------------------------------

function keep(what) {
  try {
    if (what) sessionStorage.setItem(KEPT, JSON.stringify(what));
    else sessionStorage.removeItem(KEPT);
  } catch { /* a browser that keeps nothing: a transfer that runs is shown all the same */ }
}

function kept() {
  try {
    return JSON.parse(sessionStorage.getItem(KEPT)) || {};
  } catch {
    return {};
  }
}

// ---- one backup, or one opening, and its dialog ---------------------------------------------------

let current = null;      // the one under way, or the one whose end is on screen; null: none
let count = 0;           // for each dialog's ids

function createSession(kind) {
  let step = 'saving';     // 'saving' -> 'starting' or 'picking' -> 'following' -> ('opening' ->) 'over'
  let transfer = null;     // the hub's, once there is one
  let silent = false;      // the hub does not answer
  let cancelling = false;
  let problem = '';        // what went wrong, in words
  let ended = '';          // what the dialog says once it is over
  let first = false;       // another one runs, so this is not the one asked for
  let openable = false;    // the backup was opened by the hub, but the page could not show the project
  let nudged = false;      // the artist tried to close it while it stays
  let unheard = false;     // the browser gave up asking for the file window: what is chosen there is looked for
  let up = false;          // the dialog is on screen
  let timer = 0;

  const id = ++count;
  const title = h('h2', { id: `backup-title-${id}` });
  const status = h('p', { class: 'modal-text backup-status', id: `backup-status-${id}`, role: 'status' });
  const bar = progressBar(null);
  bar.setAttribute('role', 'progressbar');
  bar.setAttribute('aria-labelledby', `backup-status-${id}`);
  bar.setAttribute('aria-valuemin', '0');
  bar.setAttribute('aria-valuemax', '100');
  const much = h('p', { class: 'hint backup-amount' });
  const file = h('p', { class: 'modal-text backup-file' });
  const path = h('p', { class: 'hint backup-path' });
  const note = h('p', { class: 'backup-note', role: 'alert' });
  const about = h('div', { class: 'backup-about' });
  const closing = h('p', { class: 'hint backup-closing', role: 'status' });
  const button = (cls, label, onclick) => h('button', { type: 'button', class: `btn ${cls}`, onclick }, label);
  const x = h('button', { type: 'button', class: 'icon-btn backup-x', title: 'Close', 'aria-label': 'Close', onclick: () => dismiss() },
    icon('x'));
  const cancelButton = button('ghost backup-cancel', 'Cancel', () => cancel());
  const closeButton = button('ghost backup-close', 'Close', () => dismiss());
  const openButton = button('primary backup-open', 'Open it', () => openIt());
  const folderButton = button('primary backup-show', 'Show in folder', () => showInFolder());
  const dialog = h('dialog', { class: 'modal backup-dialog', 'aria-labelledby': `backup-title-${id}`, 'aria-describedby': `backup-status-${id}` },
    h('div', { class: 'modal-inner' },
      h('div', { class: 'modal-head' }, title, x),
      h('div', { class: 'modal-body' }, status, bar, much, file, path, note, about, closing),
      h('div', { class: 'modal-actions' }, cancelButton, closeButton, openButton, folderButton)));

  /** Whether the dialog may not be closed now. */
  const stays = () => step === 'opening' || (!silent && (step === 'starting' || step === 'following'));

  // Escape (the key, and whatever else the browser takes for it), the backdrop.
  dialog.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    e.preventDefault();
    dismiss();
  });
  dialog.addEventListener('cancel', (e) => { e.preventDefault(); dismiss(); });
  dialog.addEventListener('mousedown', (e) => {
    if (e.target !== dialog) return;
    e.preventDefault();    // (the focus stays on its button)
    dismiss();
  });
  // A browser closes a dialog on a second Escape whatever the page says: then it is put up again.
  dialog.addEventListener('close', () => {
    if (!up || dialog.open) return;
    up = false;
    if (stays()) show();
    else dismiss();
  });

  function show() {
    if (up) return;
    up = true;
    document.body.append(dialog);
    dialog.showModal();
    draw();
  }

  function hide() {
    up = false;
    dialog.close();
    dialog.remove();
  }

  function dismiss() {
    if (stays()) {
      nudged = true;
      draw();
      return;
    }
    hide();
    // Before anything began, and after the end, it is done with. Else it goes on, unseen until there is news.
    if ((step === 'saving' || step === 'over' || unheard) && current === session) current = null;
  }

  const projectName = () => {
    const pid = transfer?.project;
    if (!pid) return '';
    if (store.project?.id === pid) return store.project.name;
    return store.projects.find((p) => p.id === pid)?.name || pid;
  };

  function words() {
    if (step === 'over') return ended;
    if (step === 'saving') return 'Saving your latest changes first…';
    if (step === 'picking') {
      return 'Choose the backup’s zip file in the window that has opened. If you do not see it, look behind the browser.';
    }
    if (step === 'starting') return 'Starting…';
    if (step === 'opening') return `Opening “${transfer.result.name}”…`;
    if (cancelling) return 'Cancelling…';
    if (transfer.phase === 'packing') return `Packing “${projectName()}” into the zip…`;
    if (transfer.phase === 'unpacking') return 'Unpacking the backup…';
    return kind === 'backup' ? 'Checking the project…' : 'Checking the backup…';
  }

  function closingWords() {
    if (step === 'over') return '';
    if (silent) return 'Closing this window does not cancel: it may still be running. This window comes back when Spellcast3D answers.';
    if (step === 'saving') return `Closing this window stops it: ${NOTHING[kind]}.`;
    if (step === 'picking') {
      return 'To cancel, close the file window. Closing this window does not close that one: a zip chosen there is still opened.';
    }
    if (nudged) return 'Nothing was cancelled: this window stays until it is done. Only Cancel stops it.';
    return 'Only Cancel stops it. This window stays until it is done, so that nothing changes meanwhile.';
  }

  /** Words of an element: touched only when they change, so that a screen reader says them once. */
  function say(el, text) {
    if (el.textContent !== text) el.textContent = text;
    el.hidden = !text;
  }

  function draw() {
    if (!up) return;
    const over = step === 'over';
    const done = over && transfer?.state === 'done' && !problem;
    const result = transfer?.state === 'done' ? transfer.result : null;
    say(title, TITLES[kind]);
    say(status, words());

    bar.hidden = over || step === 'picking';
    const total = step === 'following' ? transfer.total : 0;
    bar.set(total > 0 ? transfer.done / total : null);
    const sized = total > 0 ? amount(transfer.done, total) : '';
    if (sized) {
      bar.setAttribute('aria-valuenow', String(Math.floor(Math.min(1, transfer.done / total) * 100)));
      bar.setAttribute('aria-valuetext', sized);
    } else {
      bar.removeAttribute('aria-valuenow');
      bar.removeAttribute('aria-valuetext');
    }
    say(much, over ? '' : sized);

    const zip = kind === 'backup' ? result : null;
    say(file, zip ? `${zip.file} (${formatBytes(zip.bytes)})` : '');
    say(path, zip ? zip.path : '');
    say(note, silent && !over ? NO_ANSWER : problem);
    if (about.dataset.kind !== kind) {
      about.dataset.kind = kind;
      about.replaceChildren(...ABOUT[kind].map((text) => h('p', { class: 'hint' }, text)));
    }
    say(closing, [first && !over ? 'One backup is made or opened at a time: this one is running.' : '', closingWords()]
      .filter(Boolean).join(' '));
    closing.classList.toggle('asked', nudged && stays());

    cancelButton.hidden = !(step === 'saving' || (!silent && (step === 'starting' || step === 'following')));
    // (A button disabled would lose the keyboard focus. While it starts there is nothing to cancel yet.)
    cancelButton.setAttribute('aria-disabled', String(cancelling || step === 'starting'));
    closeButton.hidden = !(over || silent || step === 'picking');
    openButton.hidden = !(over && openable);
    folderButton.hidden = !(done && zip);
    const main = over && openButton.hidden && folderButton.hidden;    // nothing else to do but close
    closeButton.classList.toggle('primary', main);
    closeButton.classList.toggle('ghost', !main);
    keepFocus();
  }

  /**
   * The keyboard stays in the dialog: a button that went hands the focus to "x", which does no harm while it runs
   * (an Enter too many must not cancel).
   */
  function keepFocus() {
    const at = document.activeElement;
    if (![x, cancelButton, closeButton, openButton, folderButton].includes(at) || at.hidden) x.focus();
  }

  /** The end: `said` in the dialog, with `wrong` when something is. */
  function finish(said, wrong = '') {
    clearTimeout(timer);
    keep(null);
    step = 'over';
    ended = said;
    problem = wrong;
    silent = false;
    show();
    draw();
    // The button the end is about takes the focus, wherever it was.
    [folderButton, openButton, closeButton].find((b) => !b.hidden)?.focus();
  }

  /** `request`, with the dialog told while no answer comes. */
  async function answered(request) {
    const waiting = setTimeout(() => { silent = true; draw(); }, SILENT_MS);
    try {
      return await request;
    } finally {
      clearTimeout(waiting);
    }
  }

  /** Takes the hub's word of the transfer, and asks again while it runs. */
  function follow(now) {
    if (step === 'over' || step === 'opening') return;    // (an answer to something asked before the end)
    transfer = now;
    kind = now.kind;
    keep({ id: now.id });
    step = 'following';
    silent = false;
    clearTimeout(timer);
    if (now.state === 'running') {
      timer = setTimeout(ask, AGAIN_MS);
      show();
      draw();
      return;
    }
    if (now.state === 'done' && kind === 'open') openIt();
    else if (now.state === 'done') finish('Backup saved.');
    else if (now.state === 'cancelled') finish(CANCELLED[kind]);
    else finish(FAILED[kind], now.error || 'The console window may show why. Please try again.');
  }

  async function ask() {
    let now;
    try {
      now = await answered(api('GET', '/api/transfer'));
    } catch (e) {
      if (step === 'over') return;
      if (!silent) console.warn(e);    // once, not at every try
      silent = true;
      draw();
      timer = setTimeout(ask, AGAIN_MS);
      return;
    }
    if (step === 'over') return;
    if (now?.id === transfer.id) {
      follow(now);
      return;
    }
    finish(UNKNOWN[kind]);
  }

  /** The hub added the backup's project: it is opened, and the dialog says under which name. */
  async function openIt() {
    const { project, name, wanted, renamed } = transfer.result;
    step = 'opening';
    openable = false;
    problem = '';
    show();
    draw();
    try {
      await openProject(project);
      finish(renamed ? `Opened as “${name}”: you already have a project called “${wanted}”.` : `“${name}” is open.`);
    } catch (e) {
      openable = true;    // to be tried again
      finish(`“${name}” was added to your projects, but it could not be opened here.`, e.message);
    }
  }

  async function cancel() {
    if (step === 'saving') {
      dismiss();
      return;
    }
    if (cancelling || step !== 'following') return;
    cancelling = true;
    problem = '';
    draw();
    try {
      const now = await answered(api('POST', '/api/transfer/cancel'));
      if (now?.id === transfer.id) follow(now);
    } catch (e) {
      cancelling = false;     // to be pressed again
      problem = e.message;
      draw();
    }
  }

  async function showInFolder() {
    problem = '';
    try {
      await api('POST', '/api/transfer/show');
    } catch (e) {
      problem = e.message;
    }
    draw();
  }

  /** Looks for what the hub begins with the zip chosen in its file window (`before`: the transfer there was). */
  function lookFor(before) {
    timer = setTimeout(async () => {
      const now = await api('GET', '/api/transfer').catch(() => null);
      if (current !== session) return;
      if (now && now.id !== before) follow(now);
      else lookFor(before);
    }, PICKED_MS);
  }

  /** Saves what waits, then has the hub begin. */
  async function begin() {
    const pid = projectId();
    let before = null;
    show();
    try {
      before = await answered(api('GET', '/api/transfer'));
      if (current !== session) return;    // closed: nothing begins
      silent = false;
      if (before?.state === 'running') {
        first = before.kind !== kind || (before.kind === 'backup' && before.project !== pid);
        follow(before);
        return;
      }
      await saveEverything(kind === 'backup' ? 'backed up' : 'opened');
      if (current !== session) return;
      if (kind === 'backup') {
        step = 'starting';
        draw();
        follow(await answered(api('POST', `${projectApi(pid)}/backup`)));
        return;
      }
      step = 'picking';
      draw();
      keep({ picking: true, before: before?.id ?? null });
      const answer = await api('POST', '/api/open-backup');    // (answers once the artist has chosen)
      if (!answer.cancelled) {
        follow(answer);
        return;
      }
      keep(null);
      step = 'over';
      hide();
      if (current === session) current = null;
    } catch (e) {
      if (current !== session) return;
      // A browser may give up on a request held for minutes, with the file window still open: the hub answers.
      if (step === 'picking' && e.status === 0 && await api('GET', '/api/transfer').then(() => true, () => false)) {
        unheard = true;
        lookFor(before?.id ?? null);
        return;
      }
      finish(NOT_BEGUN[kind], e.message);
    }
  }

  const session = {
    begin,
    follow,
    show,
    get over() { return step === 'over'; },
  };
  return session;
}

/** A project menu item: starts it, or shows the one that is under way. */
function start(kind) {
  if (current && !current.over) {
    current.show();
    return Promise.resolve();
  }
  current = createSession(kind);
  return current.begin();
}

/** "Back up as a zip…": the open project. */
export const backUp = () => start('backup');

/** "Open a backup…": the hub asks for the zip in a file window of this computer. */
export const openBackup = () => start('open');

/** Takes up what the hub is doing, as a page loaded again finds it. */
function takeUp(transfer) {
  current = createSession(transfer.kind);
  current.follow(transfer);
}

/** The page was loaded again while the file window was open: what is chosen there is shown once it begins. */
function awaitPicked(before, tries = PICKED_TRIES) {
  setTimeout(async () => {
    const now = await api('GET', '/api/transfer').catch(() => null);
    if (current) return;
    if (now && now.id !== before) takeUp(now);
    else if (tries > 1) awaitPicked(before, tries - 1);
    else keep(null);
  }, PICKED_MS);
}

async function resume() {
  const mine = kept();
  let now;
  try {
    now = await api('GET', '/api/transfer');
  } catch {
    return;
  }
  if (current) return;
  // One that runs, and one this tab followed whose end it has not shown yet.
  if (now && (now.state === 'running' || now.id === mine.id || (mine.picking && now.id !== mine.before))) takeUp(now);
  else if (mine.picking) awaitPicked(mine.before);
  else keep(null);
}

/** Once the page has its first project: a backup that runs, or ended while the page was loaded again, is shown. */
export function mountBackup() {
  const off = on('project', () => {
    if (!store.project) return;
    off();
    resume();
  });
}
