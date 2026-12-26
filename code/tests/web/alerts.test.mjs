// The queue alerts (static/js/shell/alerts.js): the progress of all projects' jobs in the tab's title, the mark left
// after it ends, the system notifications, and the switch in Settings. A stand-in page, hub and Notification.
//   node --test code/tests/web/alerts.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

// ---- a page, as far as these modules and the Settings dialog use one ----

class FakeNode {}
class FakeEl extends FakeNode {
  constructor(tag) {
    super();
    Object.assign(this, { tagName: tag.toUpperCase(), children: [], attrs: {}, className: '', dataset: {}, listeners: {}, hidden: false, parentNode: null });
    this.style = { setProperty() {} };
  }

  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  removeEventListener() {}
  fire(type) { for (const fn of this.listeners[type] || []) fn({ preventDefault() {}, stopPropagation() {}, target: this }); }
  append(...nodes) {
    for (const n of nodes) {
      if (n instanceof FakeEl) n.parentNode = this;
      this.children.push(n);
    }
  }

  replaceChildren(...nodes) {
    for (const old of this.children) if (old instanceof FakeEl) old.parentNode = null;    // or its late remove() takes a newer one
    this.children = [];
    this.append(...nodes);
  }
  remove() { const s = this.parentNode?.children; if (s) s.splice(s.indexOf(this), 1); }
  get textContent() { return this.children.map((c) => (typeof c === 'string' ? c : c.textContent)).join(''); }
  set textContent(v) { this.replaceChildren(String(v)); }
  get classList() {
    const list = () => this.className.split(/\s+/).filter(Boolean);
    const set = (names) => { this.className = [...new Set(names)].join(' '); };
    return {
      contains: (c) => list().includes(c),
      add: (c) => set([...list(), c]),
      remove: (c) => set(list().filter((x) => x !== c)),
      toggle: (c, on = !list().includes(c)) => set(on ? [...list(), c] : list().filter((x) => x !== c)),
    };
  }

  animate() { return { finished: Promise.resolve(), cancel() {}, finish() {} }; }
  focus() {}
  matches() { return false; }
  showModal() { this.open = true; }
  close() { this.open = false; this.fire('close'); }
  all(pick) { return [...(pick(this) ? [this] : []), ...this.children.flatMap((c) => (c instanceof FakeEl ? c.all(pick) : []))]; }
  byClass(name) { return this.all((e) => e.classList.contains(name)); }
  querySelectorAll(sel) {
    const classes = sel.trim().split(/\s+/).at(-1).split('.').filter(Boolean);
    return this.all((e) => e !== this && classes.every((c) => e.classList.contains(c)));
  }

  querySelector(sel) { return this.querySelectorAll(sel)[0] ?? null; }
}
class FakeTemplate extends FakeEl {
  set innerHTML(html) { this.html = html; }
  get content() { return { firstChild: new FakeEl('svg') }; }
}

const windowOn = {};
const pageOn = {};
const toasts = new FakeEl('div');
let focused = true;
globalThis.Node = FakeNode;
globalThis.addEventListener = (type, fn) => { (windowOn[type] ||= new Set()).add(fn); };
globalThis.removeEventListener = (type, fn) => { windowOn[type]?.delete(fn); };
globalThis.document = {
  addEventListener: (type, fn) => { (pageOn[type] ||= new Set()).add(fn); },
  removeEventListener: (type, fn) => { pageOn[type]?.delete(fn); },
  hasFocus: () => focused, hidden: false, title: 'Spellcast3D', activeElement: null, documentElement: { dataset: {} },
  body: new FakeEl('body'),
  querySelector: () => null,
  getElementById: (id) => (id === 'toasts' ? toasts : null),
  createElement: (tag) => (tag === 'template' ? new FakeTemplate(tag) : new FakeEl(tag)),
  createElementNS: (ns, tag) => new FakeEl(tag),
};

const kept = new Map();
Object.defineProperty(globalThis, 'localStorage', {
  configurable: true,
  value: { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, String(v)), removeItem: (k) => kept.delete(k) },
});

const shown = [];
class FakeNotification {
  static permission = 'granted';
  static answer = 'granted';
  static async requestPermission() { FakeNotification.permission = FakeNotification.answer; return FakeNotification.answer; }
  constructor(title, options) { Object.assign(this, { title, ...options, closed: false }); shown.push(this); }
  close() { this.closed = true; }
}
globalThis.Notification = FakeNotification;

// The hub's answers, and the page's timers by hand.
let answer = [];
let down = false;
const timers = new Map();
let nextTimer = 1;
const realTimeout = setTimeout;
globalThis.setTimeout = (fn, ms) => { timers.set(nextTimer, [fn, ms]); return nextTimer++; };
globalThis.clearTimeout = (id) => { timers.delete(id); };
let asked = 0;
const reply = (body) => ({ status: 200, text: async () => JSON.stringify(body) });
globalThis.fetch = async (path) => {
  if (path === '/api/jobs') {
    asked += 1;
    if (down) throw new Error('no hub');
    return reply(answer);
  }
  if (path === '/api/settings') return reply({ gpu_exclusive: true, forge: { ckpt_dirs: [] } });
  throw new Error(`no such route here: ${path}`);
};
const settle = () => new Promise((resolve) => realTimeout(resolve, 0));

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { emit, store } = await load('store.js');
const { alertsOn, askToAlert, duration, mountAlerts, newTracker, notices, setAlerts, setTitle, track } = await load('shell/alerts.js');

const T0 = Date.parse('2030-01-01T10:00:00+00:00');
const at = (s) => new Date(T0 + s * 1000).toISOString();

/** A job as GET /api/jobs lists it. states: one of 'waiting', 'done', 'failed', 'cancelled' for each prop. */
function job(id, status, states, { fraction = 0, project = 'Demo', stage = 'mesh', created = 0, finished = null, errors = {} } = {}) {
  const ids = states.map((_, i) => `${id}_p${i}`);
  return {
    id, status, project, stage, prop_ids: ids, progress: { fraction },
    props: Object.fromEntries(ids.map((p, i) => [p, { state: states[i] }])),
    errors, created: at(created), finished: finished === null ? null : at(finished),
  };
}
const running = (id, n, extra) => job(id, 'running', Array(n).fill('waiting'), extra);
const done = (id, n, finished, extra) => job(id, 'done', Array(n).fill('done'), { finished, ...extra });
const kinds = (events) => events.map((e) => e.type);

beforeEach(() => {
  answer = [];
  down = false;
  shown.length = 0;
  timers.clear();
  kept.clear();
  focused = true;
  document.hidden = false;
  FakeNotification.permission = 'granted';
  FakeNotification.answer = 'granted';
  delete globalThis.isSecureContext;
  store.jobs = [];
  store.projects = [];
});

// ---- what happened ------------------------------------------------------------------------------

test('the first answer tells nothing that had ended already', () => {
  const t = newTracker();
  assert.deepEqual(track(t, [done('a', 2, 4000), job('b', 'error', ['failed'], { finished: 10 })]), []);
  assert.equal(t.run, null);
});

test('a job that started and ended between two polls still counts', () => {
  const t = newTracker();
  track(t, []);
  const events = track(t, [done('a', 3, 90)]);
  assert.deepEqual(kinds(events), ['finished']);
  assert.deepEqual([events[0].made, events[0].ms], [3, 90000]);
  assert.deepEqual(notices(events), [{ tag: 'queue-a', title: 'Spellcast3D: the queue is finished', body: '3 props made in 1 min (Demo).' }]);
});

test('a job that fails mid-queue is told at once; the queue ends later with the count of props', () => {
  const t = newTracker();
  track(t, [running('b', 10), running('a', 2)]);
  const failed = job('a', 'error', ['failed', 'done'], { finished: 30, errors: { a_p0: 'x' } });
  const events = track(t, [running('b', 10), failed]);
  assert.deepEqual(kinds(events), ['failed']);
  assert.deepEqual(notices(events), [{ tag: 'job-a', title: 'Something went wrong in Spellcast3D', body: '1 of 2 props failed (Demo).' }]);
  const end = track(t, [done('b', 10, 3840), failed]);
  // Not the tag of the failure's notification: that one would be replaced, and without a sound.
  const body = '1 of 12 props failed (Demo), after 1 h 4 min.';
  assert.deepEqual(notices(end), [{ tag: 'queue-b', title: 'Spellcast3D: the queue is finished', body }]);
});

test('a failure in the last job of a long queue is one notification', () => {
  const t = newTracker();
  track(t, [running('a', 2)]);
  const events = track(t, [job('a', 'error', ['failed', 'done'], { finished: 120, errors: { a_p0: 'x' } })]);
  assert.deepEqual(kinds(events), ['failed', 'finished']);
  assert.equal(notices(events).length, 1);
});

test('a short queue says nothing when it went well, and only its failure when it did not', () => {
  const t = newTracker();
  track(t, [running('a', 1)]);
  assert.deepEqual(notices(track(t, [done('a', 1, 59)])), []);
  track(t, [running('b', 1)]);
  const events = track(t, [job('b', 'error', ['failed'], { finished: 5 })]);
  assert.deepEqual(notices(events).map((n) => n.body), ['1 prop failed (Demo).']);
});

test('a queue the artist stopped altogether says nothing', () => {
  const t = newTracker();
  track(t, [running('a', 2), running('b', 1)]);
  assert.deepEqual(track(t, [
    job('a', 'cancelled', ['done', 'cancelled'], { finished: 500 }), job('b', 'cancelled', ['cancelled'], { finished: 500 }),
  ]), []);
  assert.equal(t.run, null);
});

test('the hub restarted: every job at work is gone, and every one known', () => {
  const t = newTracker();
  track(t, [running('b', 3), running('a', 1), done('old', 1, 1)]);
  const events = track(t, []);
  assert.deepEqual(kinds(events), ['restart']);
  assert.deepEqual(notices(events), [{ tag: 'restart-b', title: 'Spellcast3D was restarted', body: '4 props were not finished (Demo).' }]);
});

test('a prop with several jobs at work when the hub restarts is counted once', () => {
  const t = newTracker();
  const mesh = running('a', 2);
  track(t, [{ ...running('b', 2, { stage: 'retopo' }), prop_ids: mesh.prop_ids, props: mesh.props }, mesh]);
  assert.equal(notices(track(t, []))[0].body, '2 props were not finished (Demo).');
});

/** The job `id` again for the props of `of`, in these states. */
const again = (id, of, states, extra) => {
  const j = job(id, states.includes('failed') ? 'error' : 'done', states, extra);
  return { ...j, prop_ids: of.prop_ids, props: Object.fromEntries(of.prop_ids.map((p, i) => [p, { state: states[i] }])) };
};

test('a retry that works takes the failure back; another stage, or a stopped retry, does not', () => {
  const end = (retry) => {
    const t = newTracker();
    const first = running('a', 1);
    track(t, [running('b', 1), first]);
    const failed = job('a', 'error', ['failed'], { finished: 30, errors: { a_p0: 'x' } });
    track(t, [running('b', 1), failed]);
    return track(t, [retry(first), done('b', 1, 600), failed]).at(-1);
  };
  const made = end((first) => again('c', first, ['done'], { finished: 660 }));
  assert.deepEqual([made.made, made.failed, made.errored], [2, 0, false]);
  assert.equal(notices([made])[0].body, '2 props made in 11 min (Demo).');
  for (const retry of [
    (first) => again('c', first, ['done'], { finished: 660, stage: 'retopo' }),
    (first) => ({ ...again('c', first, ['cancelled'], { finished: 660 }), status: 'cancelled' }),
  ]) {
    const e = end(retry);
    assert.deepEqual([e.failed, e.errored], [1, true]);
  }
});

test('tabs that saw the queue begin at different jobs give it the same tag', () => {
  const early = newTracker();
  track(early, [running('b', 1), running('a', 1)]);
  track(early, [running('b', 1), done('a', 1, 70)]);
  const late = newTracker();
  track(late, [running('b', 1), done('a', 1, 70)]);
  const tag = (t) => notices(track(t, [done('b', 1, 200), done('a', 1, 70)]))[0].tag;
  assert.deepEqual([tag(early), tag(late)], ['queue-b', 'queue-b']);
});

test('a single job gone from the list ended with an unknown result, never a failure', () => {
  const t = newTracker();
  track(t, [running('b', 3), running('a', 1)]);
  assert.deepEqual(track(t, [running('b', 3)]), []);
  const events = track(t, [done('b', 3, 600)]);
  assert.deepEqual(kinds(events), ['finished']);
  assert.equal(events[0].errored, false);
  assert.equal(notices(events)[0].body, '3 props made in 10 min (Demo). The result of 1 job is not known: look at its props.');
  // The only one at work, gone while the hub still lists what ended before: no restart either.
  const u = newTracker();
  track(u, [running('c', 1), done('old', 1, 1)]);
  assert.deepEqual(kinds(track(u, [done('old', 1, 1)], T0 + 90000)), ['finished']);
});

test('how long it took, in words', () => {
  assert.deepEqual([45000, 12 * 60000, 3840000].map(duration), ['45 s', '12 min', '1 h 4 min']);
});

// ---- the page -----------------------------------------------------------------------------------

/** The next poll, as its timer would bring it; -> the wait it was set for. */
async function next(jobs) {
  answer = jobs;
  const [[id, [fn, ms]]] = [...timers];
  timers.delete(id);
  fn();
  await settle();
  return ms;
}

async function mounted(jobs) {
  answer = jobs;
  const stop = mountAlerts();
  setTitle('Demo · Spellcast3D');
  await settle();
  return stop;
}
const fire = (on, type) => { for (const fn of [...(on[type] || [])]) fn({}); };

test('the title says how far the whole queue is: it does not start over, and a stopped job leaves the sum', async () => {
  const stop = await mounted([running('b', 1), running('a', 3, { fraction: 0.5, project: 'Other' })]);
  try {
    assert.equal(document.title, '37% · Demo · Spellcast3D');
    assert.equal(await next([running('b', 1), done('a', 3, 90)]), 2000);
    assert.equal(document.title, '75% · Demo · Spellcast3D');
    await next([running('c', 4), running('b', 1), done('a', 3, 90)]);
    assert.equal(document.title, '37% · Demo · Spellcast3D', 'more queued: it can drop');
    await next([running('c', 4), job('b', 'cancelled', ['cancelled'], { finished: 100 }), done('a', 3, 90)]);
    assert.equal(document.title, '42% · Demo · Spellcast3D');
    setTitle('Tavern · Spellcast3D');     // the header drawing itself again
    assert.equal(document.title, '42% · Tavern · Spellcast3D');
  } finally {
    stop();
  }
});

test('the mark after a queue ends while the artist is away stays until they come back', async () => {
  const stop = await mounted([running('a', 1)]);
  try {
    focused = false;
    await next([done('a', 1, 10)]);
    assert.equal(document.title, '✓ · Demo · Spellcast3D');
    assert.equal(await next([done('a', 1, 10)]), 6000);
    assert.equal(document.title, '✓ · Demo · Spellcast3D');
    focused = true;
    fire(windowOn, 'focus');
    assert.equal(document.title, 'Demo · Spellcast3D');
    // A failure leaves the warning, also over a later queue that went well.
    focused = false;
    document.hidden = true;
    await next([job('b', 'error', ['failed'], { finished: 20 }), done('a', 1, 10)]);
    await next([done('c', 1, 30), job('b', 'error', ['failed'], { finished: 20 })]);
    assert.equal(document.title, '⚠ · Demo · Spellcast3D');
    document.hidden = false;
    focused = true;
    fire(pageOn, 'visibilitychange');
    await settle();
    assert.equal(document.title, 'Demo · Spellcast3D');
    // Watching it end leaves no mark.
    await next([running('d', 1)]);
    await next([done('d', 1, 40)]);
    assert.equal(document.title, 'Demo · Spellcast3D');
  } finally {
    stop();
  }
});

test('a notification only when switched on, allowed, and the page not in front; a click brings it back', async () => {
  const stop = await mounted([]);
  try {
    const queue = async (id) => {
      await next([running(id, 1)]);
      await next([done(id, 1, 90)]);
    };
    focused = false;
    await queue('a');
    assert.equal(shown.length, 0, 'off until turned on');
    setAlerts(true);
    focused = true;
    await queue('b');
    assert.equal(shown.length, 0, 'in front');
    focused = false;
    FakeNotification.permission = 'denied';
    await queue('c');
    assert.equal(shown.length, 0, 'not allowed');
    FakeNotification.permission = 'granted';
    await queue('d');
    assert.deepEqual(shown.map((n) => [n.title, n.body, n.tag, n.icon]),
      [['Spellcast3D: the queue is finished', '1 prop made in 1 min (Demo).', 'spellcast3d-queue-d', '/static/favicon.png']]);
    shown[0].onclick();
    assert.ok(shown[0].closed);
  } finally {
    stop();
  }
});

test('the wait between polls, and a hub that stops answering is not said to be working', async () => {
  const stop = await mounted([running('a', 1, { fraction: 0.5 })]);
  try {
    document.hidden = true;
    await next([running('a', 1, { fraction: 0.5 })]);
    assert.equal(await next([running('a', 1, { fraction: 0.5 })]), 5000);
    down = true;
    await next([]);
    assert.equal(document.title, '50% · Demo · Spellcast3D', 'one missed answer');
    await next([]);
    assert.equal(document.title, 'Demo · Spellcast3D');
    down = false;
    await next([]);
    assert.equal(document.title, '⚠ · Demo · Spellcast3D', 'it came back without its jobs: restarted');
    assert.equal(await next([]), 30000);
  } finally {
    stop();
  }
});

test('it asks at once when a job was started or stopped, not at every one of the page\'s own polls', async () => {
  const stop = await mounted([]);
  try {
    const before = asked;
    emit('jobs');
    assert.equal(asked, before);
    store.jobs = [running('a', 1)];
    answer = store.jobs;
    emit('jobs');
    await settle();
    assert.equal(asked, before + 1);
    emit('jobs');
    assert.equal(asked, before + 1);
    store.jobs = [job('a', 'cancelled', ['cancelled'], { finished: 1 })];
    answer = store.jobs;
    emit('jobs');
    await settle();
    assert.equal(asked, before + 2);
    assert.equal(timers.size, 1, 'one poll waits, not one per question');
  } finally {
    stop();
  }
});

// ---- the switch ---------------------------------------------------------------------------------

test('asking to be told: why not, when the browser will not', async () => {
  globalThis.isSecureContext = false;
  FakeNotification.permission = 'default';
  assert.match(await askToAlert(), /https/);
  assert.equal(FakeNotification.permission, 'default', 'not asked');
  delete globalThis.isSecureContext;
  FakeNotification.answer = 'default';
  assert.match(await askToAlert(), /choose Allow/);
  FakeNotification.answer = 'denied';
  assert.match(await askToAlert(), /blocks notifications/);
  FakeNotification.permission = 'granted';
  assert.equal(await askToAlert(), null);
  delete globalThis.Notification;
  assert.match(await askToAlert(), /cannot show/);
  globalThis.Notification = FakeNotification;
});

test('Settings > Advanced: off until turned on; refused, it stays off and says why; kept once saved', async () => {
  const { openSettings } = await load('shell/settings.js');
  store.status = { tools: {}, install: {} };
  const open = async () => {
    document.body.replaceChildren();
    await openSettings();
    const [dialog] = document.body.children;
    const label = 'Tell me when the queue is finished';
    const [el] = dialog.all((e) => e.classList.contains('switch') && e.textContent.includes(label));
    const [why] = el.parentNode.byClass('banner');
    const flip = async (on) => { el.input.checked = on; el.input.fire('change'); await settle(); };
    const save = async () => { dialog.querySelectorAll('.modal-actions .btn').at(-1).fire('click'); await settle(); };
    return { input: el.input, why, flip, save };
  };
  let s = await open();
  assert.deepEqual([!!s.input.checked, s.why.hidden], [false, true]);
  globalThis.isSecureContext = false;
  await s.flip(true);
  assert.deepEqual([s.input.checked, s.why.hidden], [false, false]);
  assert.match(s.why.textContent, /https/);
  delete globalThis.isSecureContext;
  FakeNotification.permission = 'denied';
  await s.flip(true);
  assert.equal(s.input.checked, false);
  assert.match(s.why.textContent, /blocks notifications/);
  await s.save();
  assert.deepEqual([alertsOn(), kept.size], [false, 0]);

  FakeNotification.permission = 'default';
  s = await open();
  await s.flip(true);
  assert.deepEqual([s.input.checked, s.why.hidden, kept.size], [true, true, 0], 'kept only on Save');
  await s.save();
  assert.deepEqual([alertsOn(), kept.get('spellcast3d.alerts')], [true, 'on']);
  // Taken back in the browser: the switch shows what happens.
  FakeNotification.permission = 'denied';
  assert.equal(!!(await open()).input.checked, false);
  FakeNotification.permission = 'granted';
  s = await open();
  assert.equal(s.input.checked, true);
  await s.flip(false);
  await s.save();
  assert.deepEqual([alertsOn(), kept.size], [false, 0]);
});

test('Settings: Save waits for the answer to the browser\'s question, and says so', async () => {
  const { openSettings } = await load('shell/settings.js');
  store.status = { tools: {}, install: {} };
  let allow;
  const ask = FakeNotification.requestPermission;
  FakeNotification.permission = 'default';
  FakeNotification.requestPermission = () => new Promise((resolve) => {
    allow = () => { FakeNotification.permission = 'granted'; resolve('granted'); };
  });
  try {
    document.body.replaceChildren();
    await openSettings();
    const [dialog] = document.body.children;
    const label = 'Tell me when the queue is finished';
    const [el] = dialog.all((e) => e.classList.contains('switch') && e.textContent.includes(label));
    const [why] = el.parentNode.byClass('banner');
    const save = async () => { dialog.querySelectorAll('.modal-actions .btn').at(-1).fire('click'); await settle(); };
    el.input.checked = true;
    el.input.fire('change');
    await save();
    assert.equal(dialog.open, true);
    assert.match(why.textContent, /still asking/);
    allow();
    await settle();
    assert.equal(why.hidden, true);
    await save();
    assert.deepEqual([alertsOn(), kept.get('spellcast3d.alerts')], [true, 'on']);
  } finally {
    FakeNotification.requestPermission = ask;
  }
});
