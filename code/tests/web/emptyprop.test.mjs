// A prop made for pictures the hub then refuses (actions.js addPropWith: several props' pictures dropped at once, a
// picture carried onto the props column) does not stay behind empty. It is taken back only while it surely still is as
// it was made, and nothing else on the page changes. A stand-in hub; its own rules: code/tests/test_discard_prop.py.
//   node --test code/tests/web/emptyprop.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

// What a browser page has, as far as these modules touch it when they load.
globalThis.addEventListener ??= () => {};
globalThis.document ??= { addEventListener: () => {}, hidden: false };

const STATIC = new URL('../../spellcast/static/js/', import.meta.url);
const load = (path) => import(new URL(path, STATIC));
const { on, store } = await load('store.js');
const { addPropWith, queueSettings, renameProject } = await load('actions.js');
// (nothing saved by itself, and no poll, while a test runs)
const realTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, ms) => (ms ? 0 : realTimeout(fn));

const REFUSED = [415, { detail: 'That file is not a PNG, JPG or WebP picture.' }];
const LOST = [0];
const NEW = 'p_00000a';
const BASE = '/api/projects/Demo/props';
const file = new File(['GIF89a'], 'barrel.gif');
const propOf = (id, name) => ({ id, name, images: { settings: {}, candidates: [] }, mesh: { settings: {} } });
const filled = (name = 'Barrel') => ({ ...propOf(NEW, name), images: { settings: {}, candidates: ['images/upload_001.png'] } });
let calls;        // [method, path, body] in the order they came
let upload;       // the answer to the upload: [status (0: the connection is lost), body], or a function -> it
let discard;      // ... and to the page's asking for the prop to be taken back
let drawn;        // how often the page drew the project anew
on('project', () => { drawn += 1; });

const reply = ([status, body]) => {
  if (!status) throw new TypeError('no answer');
  return { status, text: async () => JSON.stringify(body) };
};
globalThis.fetch = async (path, init = {}) => {
  calls.push([init.method, path, init.body ? JSON.parse(init.body) : null]);
  if (path.endsWith('/discard')) return reply(typeof discard === 'function' ? await discard() : discard);
  if (init.method === 'POST' && path.endsWith('/props')) return reply([200, propOf(NEW, JSON.parse(init.body).name)]);
  if (path.endsWith('/rename')) return reply([200, { id: 'Tavern', name: 'Tavern', props: [] }]);
  return reply([200, []]);
};
globalThis.XMLHttpRequest = class {
  constructor() { this.upload = {}; }
  open(method, path) { this.path = path; }
  async send() {
    calls.push(['UPLOAD', this.path]);
    const [status, body] = typeof upload === 'function' ? await upload() : upload;
    if (!status) return this.onerror();
    Object.assign(this, { status, responseText: JSON.stringify(body) });
    return this.onload();
  }
};
const names = () => store.project.props.map((p) => p.name);
const asked = () => calls.filter(([, path]) => path.endsWith('/discard'));

beforeEach(() => {
  [calls, drawn] = [[], 0];
  upload = REFUSED;
  discard = [200, { removed: true, prop: null }];
  store.jobs = [];
  store.project = { id: 'Demo', name: 'Demo', ui: {}, props: [propOf('p_000001', 'Crate')] };
});

test('pictures the hub refuses: the prop made for them is taken back, and the hub\'s words are said as they are', async () => {
  await assert.rejects(addPropWith('Barrel', [file]), { message: REFUSED[1].detail });
  assert.deepEqual(asked(), [['POST', `${BASE}/${NEW}/discard`, { made: propOf(NEW, 'Barrel') }]]);
  assert.deepEqual([names(), drawn], [['Crate'], 2], 'its tile is gone again');
});

test('pictures the hub takes: the prop is there with them, and nothing is taken back', async () => {
  upload = [200, filled()];
  assert.equal((await addPropWith('Barrel', [file])).id, NEW);
  assert.deepEqual([names(), asked()], [['Crate', 'Barrel'], []]);
  assert.equal(store.project.props[1].images.candidates.length, 1);
});

test('the connection lost: the hub is asked; pictures it had taken by then count, a prop still empty is taken back', async () => {
  upload = LOST;
  discard = [200, { removed: false, prop: filled() }];
  assert.equal((await addPropWith('Barrel', [file])).id, NEW);
  assert.equal(store.project.props[1].images.candidates.length, 1);

  store.project.props.pop();
  discard = [200, { removed: true, prop: null }];
  await assert.rejects(addPropWith('Barrel', [file]), /Can't reach Spellcast3D/);
  assert.deepEqual(names(), ['Crate']);
});

test('in doubt it stays, and the message says so: no answer, changed at the hub, or changed here and not saved yet', async () => {
  const left = /not a PNG, JPG or WebP picture\. An empty “Barrel” is left in the list\.$/;
  for (const answer of [LOST, [409, { detail: 'This prop is being worked on, so it stays.' }], [200, { removed: false, prop: propOf(NEW, 'Keg') }]]) {
    discard = answer;
    await assert.rejects(addPropWith('Barrel', [file]), left);
    assert.deepEqual(names(), ['Crate', 'Barrel'], JSON.stringify(answer));
    store.project.props.pop();
  }
  discard = [200, { removed: true, prop: null }];
  calls = [];
  upload = () => { queueSettings(NEW, 'images', { prompt: 'a barrel' }); return REFUSED; };
  await assert.rejects(addPropWith('Barrel', [file]), left);
  assert.deepEqual([names(), asked()], [['Crate', 'Barrel'], []], 'words typed for it meanwhile are not thrown away');
});

test('another project opened meanwhile: the prop is taken back where it was made, and the open one is left alone', async () => {
  const other = { id: 'Other', name: 'Other', ui: {}, props: [propOf(NEW, 'Rug')] };
  upload = () => { store.project = other; return REFUSED; };
  await assert.rejects(addPropWith('Barrel', [file]), { message: REFUSED[1].detail });
  assert.equal(asked()[0][1], `${BASE}/${NEW}/discard`);
  assert.deepEqual([names(), drawn], [['Rug'], 1]);
});

test('the project renamed meanwhile: the prop is taken back under its new name', async () => {
  upload = async () => { await renameProject('Tavern'); return [404, { detail: 'There is no project “Demo”.' }]; };
  await assert.rejects(addPropWith('Barrel', [file]));
  assert.equal(asked()[0][1], `/api/projects/Tavern/props/${NEW}/discard`);
  assert.deepEqual(names(), ['Crate']);
});
