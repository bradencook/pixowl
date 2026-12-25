// A small GIF decoder, so animated GIFs work in every browser (original to pixowl).
// decodeGif(bytes, keep) -> {width, height, count, frames: [{rgba, delay}]}
// Frames come out fully composed (disposal handled), as RGBA the size of the GIF.
// keep(i) says which frames to copy out (all by default): composing still visits every frame,
// but only kept ones cost memory, so a 500-frame GIF can be sampled down cheaply.

export function gifFrameCount(bytes) {
  return walk(bytes, null).count;
}

export function decodeGif(bytes, keep = () => true) {
  return walk(bytes, keep);
}

function walk(b, keep) {
  if (b.length < 13 || String.fromCharCode(b[0], b[1], b[2]) !== "GIF") throw new Error("not a GIF");
  const width = b[6] | (b[7] << 8), height = b[8] | (b[9] << 8);
  if (!width || !height) throw new Error("GIF has no size");
  let p = 13;
  let gct = null;
  if (b[10] & 0x80) {
    const n = 2 << (b[10] & 7);
    gct = b.subarray(p, p + n * 3);
    p += n * 3;
  }
  const canvas = keep ? new Uint8ClampedArray(width * height * 4) : null;
  const frames = [];
  let count = 0, gce = { disposal: 0, delay: 0, transparent: -1 };
  while (p < b.length) {
    const block = b[p++];
    if (block === 0x3b) break;                                // trailer
    if (block === 0x21) {                                     // extension
      const label = b[p++];
      if (label === 0xf9 && b[p] >= 4) {
        const f = b[p + 1];
        gce = { disposal: (f >> 2) & 7, delay: b[p + 2] | (b[p + 3] << 8), transparent: f & 1 ? b[p + 4] : -1 };
      }
      p = skipSubBlocks(b, p);
      continue;
    }
    if (block !== 0x2c) break;                                // junk: stop with what we have
    const left = b[p] | (b[p + 1] << 8), top = b[p + 2] | (b[p + 3] << 8);
    const w = b[p + 4] | (b[p + 5] << 8), h = b[p + 6] | (b[p + 7] << 8), f = b[p + 8];
    p += 9;
    let table = gct;
    if (f & 0x80) {
      const n = 2 << (f & 7);
      table = b.subarray(p, p + n * 3);
      p += n * 3;
    }
    const minCode = b[p++];
    const start = p;
    p = skipSubBlocks(b, p);
    if (keep) {
      const data = joinSubBlocks(b, start, p);
      const idx = lzw(minCode, data, w * h);
      const saved = gce.disposal === 3 ? canvas.slice() : null;
      paint(canvas, width, height, idx, left, top, w, h, f & 0x40, table, gce.transparent);
      if (keep(count)) frames.push({ rgba: canvas.slice(), delay: gce.delay < 2 ? 100 : gce.delay * 10 });
      if (gce.disposal === 2) clearRect(canvas, width, height, left, top, w, h);
      else if (saved) canvas.set(saved);
    }
    count++;
    gce = { disposal: 0, delay: 0, transparent: -1 };
  }
  if (!count) throw new Error("GIF has no frames");
  return { width, height, count, frames };
}

function skipSubBlocks(b, p) {
  while (p < b.length) {
    const n = b[p++];
    if (!n) break;
    p += n;
  }
  return p;
}

function joinSubBlocks(b, start, end) {
  const out = new Uint8Array(end - start);
  let p = start, o = 0;
  while (p < end) {
    const n = b[p++];
    if (!n) break;
    out.set(b.subarray(p, p + n), o);
    o += n;
    p += n;
  }
  return out.subarray(0, o);
}

function lzw(minSize, data, pixels) {
  const clear = 1 << minSize, eoi = clear + 1;
  const prefix = new Int16Array(4096), suffix = new Uint8Array(4096), stack = new Uint8Array(4097);
  for (let i = 0; i < clear; i++) { prefix[i] = -1; suffix[i] = i; }
  const out = new Uint8Array(pixels);
  let size = minSize + 1, mask = (1 << size) - 1, next = eoi + 1;
  let op = 0, bits = 0, datum = 0, pos = 0, old = -1, first = 0;
  while (op < pixels) {
    while (bits < size) {
      if (pos >= data.length) return out;
      datum |= data[pos++] << bits;
      bits += 8;
    }
    let code = datum & mask;
    datum >>>= size;
    bits -= size;
    if (code === clear) { size = minSize + 1; mask = (1 << size) - 1; next = eoi + 1; old = -1; continue; }
    if (code === eoi) break;
    if (old === -1) {
      if (code >= clear) return out;                         // broken stream
      out[op++] = suffix[code];
      old = first = code;
      continue;
    }
    const inCode = code;
    let sp = 0;
    if (code >= next) { stack[sp++] = first; code = old; }
    while (code > eoi) { stack[sp++] = suffix[code]; code = prefix[code]; }
    first = suffix[code];
    stack[sp++] = first;
    if (next < 4096) {
      prefix[next] = old;
      suffix[next] = first;
      next++;
      if ((next & mask) === 0 && next < 4096) { size++; mask = (1 << size) - 1; }
    }
    old = inCode;
    while (sp > 0 && op < pixels) out[op++] = stack[--sp];
  }
  return out;
}

function rowOrder(h, interlaced) {
  if (!interlaced) return Array.from({ length: h }, (_, i) => i);
  const rows = [];
  for (const [start, step] of [[0, 8], [4, 8], [2, 4], [1, 2]])
    for (let y = start; y < h; y += step) rows.push(y);
  return rows;
}

function paint(canvas, W, H, idx, left, top, w, h, interlaced, table, transparent) {
  if (!table) return;
  const rows = rowOrder(h, interlaced);
  for (let r = 0; r < h; r++) {
    const y = top + rows[r];
    if (y >= H) continue;
    for (let x = 0; x < w; x++) {
      const c = idx[r * w + x];
      if (c === transparent || left + x >= W) continue;
      const o = (y * W + left + x) * 4, t = c * 3;
      canvas[o] = table[t]; canvas[o + 1] = table[t + 1]; canvas[o + 2] = table[t + 2]; canvas[o + 3] = 255;
    }
  }
}

function clearRect(canvas, W, H, left, top, w, h) {
  for (let y = top; y < Math.min(H, top + h); y++)
    canvas.fill(0, (y * W + left) * 4, (y * W + Math.min(W, left + w)) * 4);
}
