// White text on the purple and red buttons keeps 4.5:1 (WCAG 2), at rest, under the pointer and anywhere along a
// gradient, read from the style sheets themselves; the bright red --bad is for text and icons on the dark page.
//   node --test code/tests/web/contrast.test.mjs
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

const STATIC = new URL('../../spellcast/static/', import.meta.url);
const read = (name) => readFileSync(new URL(name, STATIC), 'utf8').replace(/\/\*[\s\S]*?\*\//g, ' ');
const FILES = readdirSync(STATIC).filter((name) => /^(shell|stages.*)\.css$/.test(name));
// [selector, declarations] of every rule (those in an @media too: only innermost braces hold declarations).
const RULES = FILES.flatMap((name) => [...read(name).matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => [m[1].trim().replace(/\s+/g, ' '), m[2]]));
const TOKENS = Object.fromEntries(RULES.filter(([selector]) => selector === ':root')
  .flatMap(([, body]) => [...body.matchAll(/(--[\w-]+)\s*:\s*([^;]+)/g)].map((m) => [m[1], m[2].trim()])));

const resolve = (value) => value.replace(/var\((--[\w-]+)\)/g, (_, token) => TOKENS[token] ?? assert.fail(`no ${token}`));
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
function light(colour) {
  const [r, g, b] = colour.map((c) => c / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function ratio(a, b) {
  const [low, high] = [light(a), light(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
}
const token = (name) => rgb(TOKENS[name]);
const WHITE = [255, 255, 255];

/** The colours of the background the one rule `selector` gives: one, or 101 along its gradient. */
function background(selector) {
  const bodies = RULES.filter(([s, body]) => s === selector && /background\s*:/.test(body)).map(([, body]) => body);
  assert.equal(bodies.length, 1, selector);
  const colours = resolve(/background\s*:\s*([^;]+)/.exec(bodies[0])[1]).match(/#[0-9a-f]{6}\b/gi).map(rgb);
  if (colours.length === 1) return colours;
  assert.equal(colours.length, 2, selector);
  return Array.from({ length: 101 }, (_, i) => colours[0].map((c, k) => c + ((colours[1][k] - c) * i) / 100));
}

test('white on the purple and red buttons is 4.5:1 or more, everywhere on them and under the pointer', () => {
  for (const selector of ['.btn.primary', '.btn.primary:hover:not(:disabled)', '.btn.danger',
    '.btn.danger:hover:not(:disabled)', '.sl-toggle.on', '.sl-toggle.on:hover', '.tile[data-badge="error"] .tile-badge',
    '.sv-cand-x:hover', '.sl-del:hover', '.mk-wipe:hover', '.ot-x:hover:not(:disabled)']) {
    const worst = Math.min(...background(selector).map((colour) => ratio(WHITE, colour)));
    assert.ok(worst >= 4.5, `${selector}: ${worst.toFixed(2)}`);
  }
  for (const name of ['--accent-deep', '--bad-deep']) assert.ok(ratio(WHITE, token(name)) >= 4.5, name);
});

test('the pointer still shows on them: their hover colours are nearly the same, so each has a light edge', () => {
  for (const selector of ['.btn.primary:hover:not(:disabled)', '.btn.danger:hover:not(:disabled)', '.sl-toggle.on:hover']) {
    const [, body] = RULES.find(([s]) => s === selector);
    assert.match(body, /box-shadow\s*:[^;]*inset 0 0 0 1px rgba\(255, 255, 255, 0\.4\)/, selector);
  }
});

test('the icons on red are 3:1 or more, and the bright red stays readable as text', () => {
  for (const selector of ['.sv-ref-x:hover', '.ip-x:hover:not(:disabled)']) {
    for (const colour of background(selector)) assert.ok(ratio(token('--text'), colour) >= 3, selector);
  }
  assert.ok(ratio(token('--bad'), token('--surface-2')) >= 4.5);
});

test('the bright red fills only what carries no text: the error dot and the full memory bar', () => {
  const filled = RULES.filter(([, body]) => /background(-color)?\s*:[^;]*var\(--bad\)/.test(body)).map(([selector]) => selector);
  assert.deepEqual(filled.sort(), ['.diag-vram[data-level="high"] .vram-fill', '[data-state="error"] > .dot']);
});
