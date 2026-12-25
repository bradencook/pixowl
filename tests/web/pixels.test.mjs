import { test } from "node:test";
import assert from "node:assert/strict";
import { knockout, boost, cropRect, sampleEvery } from "../../pixowl/web/app/pixels.js";

function img(w, h, bg, fn = () => null) {
  const a = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const c = fn(x, y) || bg, o = (y * w + x) * 4;
    a[o] = c[0]; a[o + 1] = c[1]; a[o + 2] = c[2]; a[o + 3] = 255;
  }
  return a;
}
const px = (a, w, x, y) => [...a.slice((y * w + x) * 4, (y * w + x) * 4 + 3)];

test("knockout blacks out a plain background and keeps the subject", () => {
  const a = img(20, 20, [230, 60, 60], (x, y) => (x > 5 && x < 14 && y > 5 && y < 14 ? [20, 40, 220] : null));
  knockout(a, 20, 20);
  assert.deepEqual(px(a, 20, 0, 0), [0, 0, 0]);
  assert.deepEqual(px(a, 20, 19, 10), [0, 0, 0]);
  assert.deepEqual(px(a, 20, 10, 10), [20, 40, 220]);
});

test("knockout also clears enclosed pockets of the background colour", () => {
  const a = img(20, 20, [230, 60, 60], (x, y) =>
    x > 3 && x < 16 && y > 3 && y < 16 ? (x > 7 && x < 12 && y > 7 && y < 12 ? [230, 60, 60] : [20, 40, 220]) : null);
  knockout(a, 20, 20);
  assert.deepEqual(px(a, 20, 9, 9), [0, 0, 0]);
});

test("knockout keeps white subjects inside a white background", () => {
  const a = img(20, 20, [250, 250, 250], (x, y) =>
    x > 3 && x < 16 && y > 3 && y < 16 ? (x > 7 && x < 12 && y > 7 && y < 12 ? [250, 250, 250] : [20, 40, 220]) : null);
  knockout(a, 20, 20);
  assert.deepEqual(px(a, 20, 0, 0), [0, 0, 0]);
  assert.deepEqual(px(a, 20, 9, 9), [250, 250, 250]);
});

test("knockout leaves dark or busy backgrounds alone", () => {
  const dark = img(10, 10, [5, 5, 5], (x, y) => (x === 5 ? [200, 0, 0] : null));
  const before = dark.slice();
  knockout(dark, 10, 10);
  assert.deepEqual([...dark], [...before]);
  const busy = img(10, 10, [0, 0, 0], (x, y) => [(x * 40) % 256, (y * 70) % 256, ((x + y) * 30) % 256]);
  const b2 = busy.slice();
  knockout(busy, 10, 10);
  assert.deepEqual([...busy], [...b2]);
});

test("boost makes muted colours bolder and keeps black and grey", () => {
  const a = img(1, 3, [0, 0, 0], (x, y) => [[150, 110, 100], [0, 0, 0], [128, 128, 128]][y]);
  boost(a);
  const [r, g, b] = px(a, 1, 0, 0);
  assert.ok(r - b > 50, `more saturated: ${r},${g},${b}`);
  assert.deepEqual(px(a, 1, 0, 1), [0, 0, 0]);
  const grey = px(a, 1, 0, 2);
  assert.ok(grey[0] === grey[1] && grey[1] === grey[2]);
});

test("cropRect: a square that covers the picture at zoom 1, clamped inside it", () => {
  assert.deepEqual(cropRect(400, 300, { zoom: 1, cx: 0, cy: 0 }), { x: 0, y: 0, side: 300 });
  assert.deepEqual(cropRect(400, 300, { zoom: 1, cx: 1000, cy: 150 }), { x: 100, y: 0, side: 300 });
  assert.deepEqual(cropRect(400, 300, { zoom: 2, cx: 200, cy: 150 }), { x: 125, y: 75, side: 150 });
});

test("cropRect: zooming out shows the whole picture with black around it", () => {
  const r = cropRect(400, 300, { zoom: 0.75, cx: 0, cy: 0 });
  assert.equal(r.side, 400);
  assert.deepEqual([r.x, r.y], [0, -50]);
});

test("sampleEvery keeps long GIFs to a frame budget", () => {
  assert.equal(sampleEvery(10, 120), 1);
  assert.equal(sampleEvery(121, 120), 2);
  assert.equal(sampleEvery(500, 120), 5);
});
