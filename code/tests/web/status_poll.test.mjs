// The status poll (actions.js pollStatus): an answer that arrives late never shows the tools as they were before a
// change the page made since (a tool started), nor before a newer answer; and a poll asked for soon (700 ms after a
// start) is never put off by the poll that was on its way.
//   node --test code/tests/web/status_poll.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { test } from 'node:test';

// What a browser page has, as far as these modules touch it when they load.
globalThis.addEventListener ??= () => {};
globalThis.document ??= { addEventListener: () => {}, hidden: false };

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { store } = await load('store.js');
const { downloadMultiview, pollStatusSoon, startTool } = await load('actions.js');

const reply = (body) => ({ status: 200, text: async () => JSON.stringify(body) });
const status = (state, multiview = { downloading: false }) => ({
  tools: { forge: { state, message: '', uses_gpu: true } }, multiview,
});
// Both hops of an answer (fetch, then its text) are promises: a turn of the event loop lets every one of them run.
const settle = () => new Promise((resolve) => setImmediate(resolve));

/** The page's timers and the hub, by hand: the timers wait until fire(ms); each status poll until answer(). */
function fakePage() {
  const real = { setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout, fetch: globalThis.fetch };
  const timers = new Map();
  let next = 1;
  const polls = [];       // the status polls on their way, oldest first: each a function that answers it
  globalThis.setTimeout = (fn, ms) => { timers.set(next, [fn, ms]); return next++; };
  globalThis.clearTimeout = (id) => { timers.delete(id); };
  globalThis.fetch = async (path) => {
    if (path === '/api/status') return new Promise((resolve) => polls.push((body) => resolve(reply(body))));
    if (path === '/api/tools/forge/start') return reply({ state: 'starting', message: '' });
    if (path === '/api/pixal3d/multiview/download') return reply({ downloading: true, done_bytes: 0 });
    throw new Error(`no such route here: ${path}`);
  };
  return {
    polls,
    waiting: () => [...timers.values()].map(([, ms]) => ms),
    fire(ms) {
      const found = [...timers].find(([, [, after]]) => after === ms);
      assert.ok(found, `a poll in ${ms} ms is waiting (${[...timers.values()].map(([, after]) => after)})`);
      timers.delete(found[0]);
      found[1][0]();
    },
    restore() {
      Object.assign(globalThis, real);
    },
  };
}

test('an answer from before a tool was started never shows it stopped again, and the poll soon after the start is kept', async () => {
  const page = fakePage();
  try {
    store.connected = true;
    store.status = status('stopped');
    pollStatusSoon(0);
    page.fire(0);                               // poll 1 is on its way...
    assert.equal(page.polls.length, 1);
    await startTool('forge');                   // ...when the artist starts Forge: the hub says it is starting
    assert.equal(store.status.tools.forge.state, 'starting');
    assert.deepEqual(page.waiting(), [700]);

    page.polls.shift()(status('stopped'));      // poll 1's answer, from before the start, arrives late
    await settle();
    assert.equal(store.status.tools.forge.state, 'starting', 'never shown stopped again');
    assert.deepEqual(page.waiting(), [700], 'the poll soon after the start is kept, not put off to 1.5 s');

    page.fire(700);                             // poll 2, sent after the start: shown
    page.polls.shift()(status('ready'));
    await settle();
    assert.equal(store.status.tools.forge.state, 'ready');
    assert.deepEqual(page.waiting(), [2500]);
  } finally {
    page.restore();
  }
});

test('two polls answered out of order: the newer answer stays; so does a download the page began meanwhile', async () => {
  const page = fakePage();
  try {
    store.connected = true;
    store.status = status('ready');
    pollStatusSoon(0);
    page.fire(0);                               // poll A
    pollStatusSoon(0);
    page.fire(0);                               // poll B, sent after it
    const [answerA, answerB] = page.polls.splice(0);
    answerB(status('stopping'));
    await settle();
    answerA(status('ready'));                   // A's answer is the older one, though it arrives last
    await settle();
    assert.equal(store.status.tools.forge.state, 'stopping');
    assert.deepEqual(page.waiting(), [1500], 'one poll waits, as soon as a stopping tool asks for');

    // A poll on its way when the multi-view download begins: its answer says nothing is downloading yet.
    page.fire(1500);
    await downloadMultiview();
    assert.equal(store.status.multiview.downloading, true);
    page.polls.shift()(status('stopped'));
    await settle();
    assert.equal(store.status.multiview.downloading, true, 'the download is not shown as stopped');
    assert.equal(store.status.tools.forge.state, 'stopping');
    assert.deepEqual(page.waiting(), [1500]);
  } finally {
    page.restore();
  }
});
