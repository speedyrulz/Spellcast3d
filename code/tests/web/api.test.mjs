// The page's HTTP API (static/js/api.js) as far as it needs no browser.
//   node --test code/tests/web/api.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { test } from 'node:test';

const { api } = await import(new URL('../../spellcast/static/js/api.js', import.meta.url));

test('keepalive is asked for by the body\'s size in bytes, the browser\'s limit, not by its length in characters', async () => {
  const sent = [];
  const fetchWas = globalThis.fetch;
  globalThis.fetch = async (path, init) => {
    sent.push(init.keepalive);
    return { status: 200, text: async () => '{}' };
  };
  try {
    for (const text of ['a'.repeat(34000), '\u0436'.repeat(34000), '\u9f8d'.repeat(22000)]) await api('PUT', '/api/x', { text });
  } finally {
    globalThis.fetch = fetchWas;
  }
  assert.deepEqual(sent, [true, false, false], 'over 64 KiB with keepalive, fetch() throws');
});
