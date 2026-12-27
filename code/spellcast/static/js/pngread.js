// A PNG read to the very bytes it holds. A browser's own decoder may turn a picture's colours by its profile or its
// gAMA chunk, and a 2D canvas loses the colour under transparent pixels; a texture must come back as it was saved. So
// the page reads the PNGs that become a model's map by itself: the same bytes in every browser. The browser unpacks
// them (DecompressionStream) and what is worked out here lets go of the page every few milliseconds.

const SIGNATURE = [137, 80, 78, 71, 13, 10, 26, 10];
const CHANNELS = { 0: 1, 2: 3, 3: 1, 4: 2, 6: 4 };      // by colour type: grey, RGB, palette, grey + alpha, RGBA
const DEPTHS = { 0: [1, 2, 4, 8, 16], 2: [8, 16], 3: [1, 2, 4, 8], 4: [8, 16], 6: [8, 16] };
const ADAM7 = [[0, 0, 8, 8], [4, 0, 8, 8], [0, 4, 4, 8], [2, 0, 4, 4], [0, 2, 2, 4], [1, 0, 2, 2], [0, 1, 1, 2]];
const TURN_MS = 12;         // worked at a stretch before the page gets a turn
const DAMAGED = 'the PNG is damaged or cut off';

const damaged = () => new Error(DAMAGED);
const u32 = (b, i) => ((b[i] << 24) | (b[i + 1] << 16) | (b[i + 2] << 8) | b[i + 3]) >>> 0;

/** A turn for the page (not a timeout: a tab in the background would wait a second for each). */
const pause = () => new Promise((resolve) => {
  const { port1, port2 } = new MessageChannel();
  port1.onmessage = () => {
    port1.close();
    resolve();
  };
  port2.postMessage(0);
});

/** What a PNG's first 33 bytes say -> {width, height, depth (bits a channel), type (of its colours), interlaced}, or null. */
export function pngHeader(bytes) {
  const IHDR = 0x49484452;
  if (bytes.length < 33 || SIGNATURE.some((b, i) => bytes[i] !== b) || u32(bytes, 12) !== IHDR) return null;
  const [depth, type, , , interlace] = bytes.subarray(24, 29);
  return { width: u32(bytes, 16), height: u32(bytes, 20), depth, type, interlaced: interlace === 1 };
}

/** The picture's data unpacked: exactly `size` bytes, or it is damaged. */
async function unpacked(parts, size) {
  const raw = new Uint8Array(size);
  const reader = new Blob(parts).stream().pipeThrough(new DecompressionStream('deflate')).getReader();
  let at = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (at + value.length > size) throw damaged();
      raw.set(value, at);
      at += value.length;
    }
  } catch {
    reader.cancel().catch(() => {});
    throw damaged();
  }
  if (at !== size) throw damaged();
  return raw;
}

/**
 * One row's filter taken off, in place: `at` its first byte, `n` its bytes, `bpp` back to the pixel before, `up` the
 * row above's first byte (-1: none).
 */
function unfilter(filter, raw, at, n, bpp, up) {
  const end = at + n;
  if (filter === 1) {
    for (let i = at + bpp; i < end; i++) raw[i] += raw[i - bpp];
  } else if (filter === 2) {
    if (up >= 0) for (let i = at, u = up; i < end; i++, u++) raw[i] += raw[u];
  } else if (filter === 3) {
    for (let i = at, u = up; i < end; i++, u++) {
      raw[i] += ((i - at >= bpp ? raw[i - bpp] : 0) + (up >= 0 ? raw[u] : 0)) >> 1;
    }
  } else if (filter === 4) {
    for (let i = at, u = up; i < end; i++, u++) {
      const a = i - at >= bpp ? raw[i - bpp] : 0;
      const b = up >= 0 ? raw[u] : 0;
      const c = i - at >= bpp && up >= 0 ? raw[u - bpp] : 0;
      const pa = Math.abs(b - c);
      const pb = Math.abs(a - c);
      const pc = Math.abs(a + b - 2 * c);
      raw[i] += pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
    }
  } else if (filter !== 0) {
    throw damaged();
  }
}

/**
 * A PNG of up to 8 bits a channel, whole -> {width, height, data: RGBA8, its first row first}: its bytes as they are,
 * with no colour profile applied and the colour under transparent pixels kept; grey in all three colours, fewer bits
 * spread over 0..255 (exact), a palette's colours looked up. Throws an Error that says why in a few words ("it is ...").
 */
export async function decodePng(bytes) {
  const header = pngHeader(bytes);
  if (!header) throw new Error('it is not a PNG picture');
  const { width, height, depth, type, interlaced } = header;
  if (!DEPTHS[type]?.includes(depth) || !width || !height || bytes[26] || bytes[27] || bytes[28] > 1) throw damaged();
  if (depth === 16) throw new Error('it has 16 bits a channel');
  const parts = [];
  let palette = null;
  let clear = null;           // tRNS: a palette's alphas, or the one colour that is transparent
  for (let i = 8; ;) {
    if (i + 12 > bytes.length) throw damaged();
    const n = u32(bytes, i);
    const name = u32(bytes, i + 4);
    const from = i + 8;
    i = from + n + 4;
    if (i > bytes.length) throw damaged();
    const chunk = bytes.subarray(from, from + n);
    if (name === 0x49444154) parts.push(chunk);               // IDAT
    else if (name === 0x504c5445) palette = chunk;            // PLTE
    else if (name === 0x74524e53) clear = chunk;              // tRNS
    else if (name === 0x49454e44) break;                      // IEND
  }
  if (type === 3 && !palette) throw damaged();
  const channels = CHANNELS[type];
  const rowBytes = (w) => Math.ceil((w * channels * depth) / 8);
  const passes = (interlaced ? ADAM7 : [[0, 0, 1, 1]]).map(([x, y, dx, dy]) => (
    { x, y, dx, dy, w: Math.ceil((width - x) / dx), h: Math.ceil((height - y) / dy) })).filter(({ w, h }) => w > 0 && h > 0);
  const raw = await unpacked(parts, passes.reduce((n, { w, h }) => n + h * (1 + rowBytes(w)), 0));
  const data = new Uint8Array(width * height * 4);
  const bpp = Math.max(1, (channels * depth) / 8);
  const most = 2 ** depth - 1;
  const spread = type === 3 ? 1 : 255 / most;
  const key = (k) => (clear?.length >= 2 * k + 2 ? (clear[2 * k] << 8) | clear[2 * k + 1] : -1);
  const keys = [key(0), key(1), key(2)];
  let at = 0;
  let since = performance.now();
  for (const { x, y, dx, dy, w, h } of passes) {
    const n = rowBytes(w);
    for (let row = 0; row < h; row++, at += n) {
      const filter = raw[at++];
      unfilter(filter, raw, at, n, bpp, row ? at - 1 - n : -1);
      for (let col = 0, o = ((y + row * dy) * width + x) * 4, i = at; col < w; col++, o += 4 * dx) {
        if (type === 6) {
          data[o] = raw[i];
          data[o + 1] = raw[i + 1];
          data[o + 2] = raw[i + 2];
          data[o + 3] = raw[i + 3];
          i += 4;
        } else if (type === 2) {
          data[o] = raw[i];
          data[o + 1] = raw[i + 1];
          data[o + 2] = raw[i + 2];
          data[o + 3] = raw[i] === keys[0] && raw[i + 1] === keys[1] && raw[i + 2] === keys[2] ? 0 : 255;
          i += 3;
        } else if (type === 4) {
          data[o] = data[o + 1] = data[o + 2] = raw[i];
          data[o + 3] = raw[i + 1];
          i += 2;
        } else {
          const v = depth === 8 ? raw[at + col]
            : (raw[at + ((col * depth) >> 3)] >> (8 - depth - ((col * depth) & 7))) & most;
          if (type === 3) {
            if (v * 3 + 2 >= palette.length) throw damaged();
            data[o] = palette[v * 3];
            data[o + 1] = palette[v * 3 + 1];
            data[o + 2] = palette[v * 3 + 2];
            data[o + 3] = v < (clear?.length || 0) ? clear[v] : 255;
          } else {
            data[o] = data[o + 1] = data[o + 2] = v * spread;
            data[o + 3] = v === keys[0] ? 0 : 255;
          }
        }
      }
      if (performance.now() - since > TURN_MS) {
        await pause();
        since = performance.now();
      }
    }
  }
  return { width, height, data };
}
