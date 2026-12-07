// Pixel work for uploads, all in the browser (no canvas here, so Node can test it).
// RGBA arrays are changed in place.

// Black out a plain background: the colour that dominates the border, flood-filled from the
// border, plus enclosed pockets of exactly that colour unless it is near-white (a white
// subject would vanish). Dark and busy backgrounds are left alone.
// Same rules as pixowl/render/knockout.py.
export function knockout(a, w, h, thresh = 48) {
  const border = [];
  for (let x = 0; x < w; x++) border.push(x, (h - 1) * w + x);
  for (let y = 0; y < h; y++) border.push(y * w, y * w + w - 1);
  const bucket = (i) => ((a[i * 4] >> 4) << 8) | ((a[i * 4 + 1] >> 4) << 4) | (a[i * 4 + 2] >> 4);
  const counts = new Map();
  for (const i of border) counts.set(bucket(i), (counts.get(bucket(i)) || 0) + 1);
  let dom = -1, n = 0;
  for (const [k, v] of counts) if (v > n) { dom = k; n = v; }
  const domSum = ((dom >> 8) + ((dom >> 4) & 15) + (dom & 15)) * 16;
  if (n < 0.4 * border.length || domSum < 60) return a;
  const exact = new Map();
  for (const i of border) if (bucket(i) === dom) {
    const k = (a[i * 4] << 16) | (a[i * 4 + 1] << 8) | a[i * 4 + 2];
    exact.set(k, (exact.get(k) || 0) + 1);
  }
  let bgKey = 0, best = -1;
  for (const [k, v] of exact) if (v > best) { bgKey = k; best = v; }
  const bg = [bgKey >> 16, (bgKey >> 8) & 255, bgKey & 255];
  const done = new Uint8Array(w * h);
  const step = Math.max(1, Math.floor(border.length / 64));
  for (let s = 0; s < border.length; s += step) {
    const seed = border[s];
    if (bucket(seed) !== dom || done[seed]) continue;
    const sc = [a[seed * 4], a[seed * 4 + 1], a[seed * 4 + 2]];
    const stack = [seed];
    done[seed] = 1;
    while (stack.length) {
      const i = stack.pop(), x = i % w, y = (i - x) / w;
      for (const j of [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, y > 0 ? i - w : -1, y < h - 1 ? i + w : -1]) {
        if (j < 0 || done[j]) continue;
        const d = Math.abs(a[j * 4] - sc[0]) + Math.abs(a[j * 4 + 1] - sc[1]) + Math.abs(a[j * 4 + 2] - sc[2]);
        if (d <= thresh) { done[j] = 1; stack.push(j); }
      }
    }
  }
  const pockets = Math.min(...bg) < 230;
  for (let i = 0; i < w * h; i++) {
    const near = Math.abs(a[i * 4] - bg[0]) + Math.abs(a[i * 4 + 1] - bg[1]) + Math.abs(a[i * 4 + 2] - bg[2]) <= 24;
    if (done[i] || (pockets && near)) { a[i * 4] = a[i * 4 + 1] = a[i * 4 + 2] = 0; }
  }
  return a;
}

// Bolder colours for LEDs: more saturation, a little contrast. Greys stay grey.
export function boost(a, sat = 1.6, contrast = 1.12) {
  for (let i = 0; i < a.length; i += 4) {
    const r = a[i], g = a[i + 1], b = a[i + 2];
    const grey = 0.299 * r + 0.587 * g + 0.114 * b;
    for (let k = 0; k < 3; k++) {
      const v = grey + (a[i + k] - grey) * sat;
      a[i + k] = (v - 128) * contrast + 128;            // Uint8ClampedArray clamps and rounds
    }
    if (r === 0 && g === 0 && b === 0) a[i] = a[i + 1] = a[i + 2] = 0;
  }
  return a;
}

// The square of the source picture to show. zoom 1 = the square just covers the short side;
// above 1 zooms in; below 1 zooms out (black around). cx, cy = the square's centre, clamped
// so a zoomed-in square never leaves the picture.
export function cropRect(w, h, { zoom, cx, cy }) {
  const side = Math.round(Math.min(w, h) / zoom);
  const place = (c, len) => (side <= len ? Math.round(Math.min(Math.max(c, side / 2), len - side / 2) - side / 2)
                                         : Math.round((len - side) / 2));
  return { x: place(cx, w), y: place(cy, h), side };
}

export const MIN_ZOOM = (w, h) => Math.min(w, h) / Math.max(w, h);

// Keep every n-th frame so a long GIF stays within the frame budget.
export function sampleEvery(count, max) {
  return Math.max(1, Math.ceil(count / max));
}
