// PNG files for the page tests, written here byte by byte (node's zlib alone), in every kind the page is to read:
// pngFile(picture, options), and a bake's map as the hub sends it (mapAnswer).
import { createHash } from 'node:crypto';
import { crc32, deflateSync } from 'node:zlib';

const chunk = (name, data) => {
  const out = Buffer.alloc(12 + data.length);
  out.writeUInt32BE(data.length, 0);
  out.write(name, 4, 'latin1');
  Buffer.from(data).copy(out, 8);
  out.writeUInt32BE(crc32(out.subarray(4, 8 + data.length)), 8 + data.length);
  return out;
};
const paeth = (a, b, c) => {
  const p = a + b - c;
  const [pa, pb, pc] = [Math.abs(p - a), Math.abs(p - b), Math.abs(p - c)];
  return pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
};
const CHANNELS = { 0: 1, 2: 3, 3: 1, 4: 2, 6: 4 };
const ADAM7 = [[0, 0, 8, 8], [4, 0, 8, 8], [0, 4, 4, 8], [2, 0, 4, 4], [0, 2, 2, 4], [1, 0, 2, 2], [0, 1, 1, 2]];

/**
 * A PNG of `width` x `height` whose samples are `samples` (row by row, as many a pixel as the colour type `type` has).
 * depth: bits a sample; filter: 0-4, or null: another one in every row; interlaced; chunks: [[name, bytes]] before the
 * data (a palette, a profile); parts: how many IDAT chunks the data is cut in.
 */
export function pngFile({ width, height, samples, type = 6, depth = 8, filter = null, interlaced = false, chunks = [], parts = 3 }) {
  const n = CHANNELS[type];
  const bpp = Math.max(1, (n * depth) / 8);
  const rows = [];
  for (const [x0, y0, dx, dy] of interlaced ? ADAM7 : [[0, 0, 1, 1]]) {
    let above = null;
    for (let y = y0, r = 0; y < height; y += dy, r++) {
      const values = [];
      for (let x = x0; x < width; x += dx) for (let c = 0; c < n; c++) values.push(samples[(y * width + x) * n + c]);
      if (!values.length) break;
      const row = Buffer.alloc(Math.ceil((values.length * depth) / 8));
      values.forEach((v, i) => {
        if (depth === 16) row.writeUInt16BE(v, i * 2);
        else row[(i * depth) >> 3] |= v << (8 - depth - ((i * depth) & 7));
      });
      const f = filter ?? r % 5;
      const out = Buffer.alloc(row.length + 1);
      out[0] = f;
      for (let i = 0; i < row.length; i++) {
        const a = i >= bpp ? row[i - bpp] : 0;
        const b = above ? above[i] : 0;
        const c = above && i >= bpp ? above[i - bpp] : 0;
        out[i + 1] = row[i] - [0, a, b, (a + b) >> 1, paeth(a, b, c)][f];
      }
      rows.push(out);
      above = row;
    }
  }
  const head = Buffer.alloc(13);
  head.writeUInt32BE(width, 0);
  head.writeUInt32BE(height, 4);
  head.set([depth, type, 0, 0, interlaced ? 1 : 0], 8);
  const data = deflateSync(Buffer.concat(rows));
  const step = Math.ceil(data.length / parts);
  const cuts = Array.from({ length: parts }, (_, i) => chunk('IDAT', data.subarray(i * step, (i + 1) * step)));
  return new Uint8Array(Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', head),
    ...chunks.map(([name, bytes]) => chunk(name, bytes)), ...cuts, chunk('IEND', [])]));
}

/** The version the hub gives a map with these pixels (any name does that changes with them). */
export const versionOf = (rgba) => createHash('sha256').update(rgba).digest('hex').slice(0, 12);

/** What the hub answers GET .../projection/paint with for a square map of these RGBA bytes. */
export function mapAnswer(rgba) {
  const side = Math.sqrt(rgba.length / 4);
  const file = pngFile({ width: side, height: side, samples: rgba });
  return { status: 200, headers: new Headers({ 'X-Map-Version': versionOf(rgba) }), arrayBuffer: async () => file.slice().buffer };
}
