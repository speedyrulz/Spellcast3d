// The stylesheets' rules for narrow windows (no browser here: what is written, not how it lays out).
//   node --test code/tests/web/narrow.test.mjs
// (code/tests/test_web.py runs every code/tests/web/*.test.mjs when Node.js is installed)
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const css = (name) => readFileSync(new URL(`../../spellcast/static/${name}`, import.meta.url), 'utf8');
/** What the @media (max-width: <width>px) blocks of a stylesheet hold. */
const under = (name, width) => [...css(name).matchAll(new RegExp(`@media \\(max-width: ${width}px\\) \\{([\\s\\S]*?)\\r?\\n\\}`, 'g'))]
  .map((m) => m[1]).join('\n');

test('a narrow window: the 3D and 3D-Refine toolbar stands above the corner buttons, not under them', () => {
  const rules = under('stages-models.css', 1359);
  assert.match(rules, /\n  \.sv-stagebox:has\(> \.ms-go-row:not\(\[hidden\]\)\) > \.pt-layer > \.pt-dock,/);
  assert.match(rules, /\n  \.sv-refine \.sv-stagebox:has\(> \.ms-go-row:not\(\[hidden\]\)\) > \.pt-layer > \.pt-dock \{ bottom: 62px;/);
});

test('a narrow window: the header drops the wordmark and the install pill\'s words so the stages are not cut off', () => {
  assert.match(under('shell.css', 1359), /\.ic-title \{ position: absolute;/, 'out of sight but still the pill\'s name');
  const rules = under('shell.css', 1199);
  assert.match(rules, /\.brand > span \{ display: none; \}/);
  assert.match(rules, /\.stage-trail \{ margin-left: 12px; \}/);
});
