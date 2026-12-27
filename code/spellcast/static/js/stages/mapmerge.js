// Two states of a painted map put together, texel by texel, without the graphics card (paint3d.js reads and writes the
// map there): what another window painted since under this one's own strokes (takeTheirs), and a picture edited in
// another program over the map (pictureOnto). Every map is RGBA8 of one size, as its file holds it. Colour alone is
// compared and changed: painting never touches alpha.

const same = (a, b, i) => a[i] === b[i] && a[i + 1] === b[i + 1] && a[i + 2] === b[i + 2];

/** How many texels of `a` and `b` differ in colour. */
export function differing(a, b) {
  let n = 0;
  for (let i = 0; i < a.length; i += 4) if (!same(a, b, i)) n++;
  return n;
}

/** The one of `maps` that `theirs` was painted on, the one it differs least from - or all that fit as well -> a list. */
export function paintedOn(theirs, maps) {
  if (maps.length === 1) return maps;
  const counts = maps.map((map) => differing(theirs, map));
  return maps.filter((_, i) => counts[i] === Math.min(...counts));
}

/**
 * What another window painted goes under this one's own strokes, in `now` itself: `now`, the map on this page, and
 * `theirs`, the one in the file, were both painted on `from` (paintedOn's list: where it names several, a texel
 * counts as changed here when one of them says so, there when all do). A texel changed in one alone is taken from that
 * one; one changed in both stays as it is here - or as it is there, where a stroke was taken back here (`back`: 1 for
 * such a texel, a byte per texel; the old colour there is no painting). -> {theirs: texels they changed, both: texels
 * both painted (in different colours), back: texels theirs because of `back`, mine: texels of `now` that the file lacks
 * still}.
 */
export function takeTheirs(now, from, theirs, back = null) {
  const count = { theirs: 0, both: 0, back: 0, mine: 0 };
  for (let i = 0; i < now.length; i += 4) {
    now[i + 3] = theirs[i + 3];
    const here = from.some((map) => !same(now, map, i));
    if (from.every((map) => !same(theirs, map, i))) {
      count.theirs++;
      const yields = here && back?.[i / 4];
      if (here && !same(now, theirs, i)) count[yields ? 'back' : 'both']++;
      if (!here || yields) {
        now[i] = theirs[i];
        now[i + 1] = theirs[i + 1];
        now[i + 2] = theirs[i + 2];
        continue;
      }
    }
    if (here && !same(now, theirs, i)) count.mine++;
  }
  return count;
}

/** What the colours of a map's `channels` (1: counts) are, in a short word: the same for the same colours. */
export function stateOf(data, channels) {
  let a = 0x811c9dc5;
  let b = 0x1b873593;
  for (let i = 0; i < data.length; i += 4) {
    let v = 0;
    for (let c = 0; c < 3; c++) v = (v << 8) | (channels[c] ? data[i + c] : 0);
    a = Math.imul(a ^ v, 0x01000193);
    a ^= a >>> 15;
    b = Math.imul(b + v, 0x85ebca6b);
    b ^= b >>> 13;
  }
  return `${(a >>> 0).toString(16)}-${(b >>> 0).toString(16)}`;
}

/** A pixel is left empty in a picture: transparent, in the black or white a program fills such pixels with. */
const empty = (p, i) => p[i + 3] === 0 && (p[i] === 0 || p[i] === 255) && p[i] === p[i + 1] && p[i] === p[i + 2];

const CLEAR = 4;        // a normal map's green this far from 128 says which way up it is ...
const ENOUGH = 256;     // ... on this many texels at least

/**
 * The picture `picture` in place of the map `map` (paintstroke.js paintedMap's answer) whose texture is `now`: its
 * colours, or for a map that is one channel of the texture its grey in that channel. The alpha stays the map's: a pixel
 * more transparent than that is laid over the map as faintly, a fully transparent one not at all (where the map is
 * transparent too, its colour counts, unless it is just empty). A normal map saved for DirectX has its green the other
 * way round: it is turned over when it clearly fits the map only that way. `islands` (RGBA8): the texels the model uses
 * have red set; the others are written too, but not counted (none set: all are). -> {data, changed: texels that differ,
 * used and usedChanged: of those the model uses, turned, unsure (a normal map that may be either way up), alpha: its
 * transparency is not the map's}, or {refused: 'coloured' (a grey map's picture is not grey) | 'grey' (a normal map's
 * is)}.
 */
export function pictureOnto(now, picture, map, islands) {
  let grey = true;
  let seen = false;
  for (let i = 0; i < picture.length && grey; i += 4) {
    if (!picture[i + 3]) continue;
    seen = true;
    grey = picture[i] === picture[i + 1] && picture[i] === picture[i + 2];
  }
  if (map.ink === 'grey' && !grey) return { refused: 'coloured' };
  if (map.ink === 'normal' && grey && seen) return { refused: 'grey' };
  let all = true;
  for (let i = 0; i < islands.length && all; i += 4) all = !islands[i];
  let turned = false;
  let unsure = false;
  if (map.ink === 'normal') {
    let clear = 0;
    let asIs = 0;
    let over = 0;
    for (let i = 0; i < now.length; i += 4) {
      if ((!all && !islands[i]) || !picture[i + 3] || Math.abs(now[i + 1] - 128) < CLEAR) continue;
      clear++;
      asIs += Math.abs(picture[i + 1] - now[i + 1]);
      over += Math.abs(255 - picture[i + 1] - now[i + 1]);
    }
    turned = clear >= ENOUGH && over * 2 < asIs;
    unsure = !turned && !(clear >= ENOUGH && asIs * 2 < over);
  }
  const data = now.slice();
  const made = { data, changed: 0, used: 0, usedChanged: 0, turned, unsure, alpha: false };
  for (let i = 0; i < now.length; i += 4) {
    const alpha = picture[i + 3];
    const own = now[i + 3];
    if (alpha !== own) made.alpha = true;
    if (alpha || (!own && map.ink !== 'grey' && !empty(picture, i))) {
      for (let c = 0; c < 3; c++) {
        if (!map.channels[c]) continue;
        const colour = turned && c === 1 ? 255 - picture[i + 1] : picture[i + c];
        data[i + c] = alpha >= own ? colour : Math.round(now[i + c] + ((colour - now[i + c]) * alpha) / own);
      }
    }
    const changed = !same(data, now, i);
    if (changed) made.changed++;
    if (all || islands[i]) {
      made.used++;
      if (changed) made.usedChanged++;
    }
  }
  return made;
}

/**
 * The tiles (`tiles` a side) of a `size` px texture that differ between the maps `a` and `b`, 1 = changed; `flip`: the
 * maps' rows run the other way than the texture's.
 */
export function changedTiles(a, b, size, tiles, flip = false) {
  const out = new Uint8Array(tiles * tiles);
  const tile = size / tiles;
  for (let y = 0, i = 0; y < size; y++) {
    const row = Math.floor((flip ? size - 1 - y : y) / tile) * tiles;
    for (let x = 0; x < size; x++, i += 4) if (!same(a, b, i)) out[row + Math.floor(x / tile)] = 1;
  }
  return out;
}

/** The part `rect` (texels of the texture) of the map `data`, its rows in the texture's order (`flip`: see changedTiles). */
export function cut(data, size, { x, y, w, h }, flip = false) {
  const out = new Uint8Array(w * h * 4);
  for (let row = 0; row < h; row++) {
    const from = ((flip ? size - 1 - y - row : y + row) * size + x) * 4;
    out.set(data.subarray(from, from + w * 4), row * w * 4);
  }
  return out;
}
