// node tests/web/gif_check.mjs CASE.gif CASE.json -> exit 1 and a message on the first mismatch
import { readFileSync } from "node:fs";
import { decodeGif, gifFrameCount } from "../../pixowl/web/app/gif.js";

const [gifPath, expPath] = process.argv.slice(2);
const bytes = new Uint8Array(readFileSync(gifPath));
const exp = JSON.parse(readFileSync(expPath, "utf8"));
const got = decodeGif(bytes);
const fail = (m) => { console.log(m); process.exit(1); };
if (got.width !== exp.width || got.height !== exp.height) fail(`size ${got.width}x${got.height}`);
if (got.frames.length !== exp.frames.length || gifFrameCount(bytes) !== exp.frames.length)
  fail(`frames ${got.frames.length} (count ${gifFrameCount(bytes)}) want ${exp.frames.length}`);
got.frames.forEach((f, i) => {
  const want = Buffer.from(exp.frames[i].rgba, "base64");
  if (f.delay !== exp.frames[i].delay) fail(`frame ${i} delay ${f.delay} want ${exp.frames[i].delay}`);
  for (let p = 0; p < want.length; p += 4) {
    const a = f.rgba[p + 3] > 0, b = want[p + 3] > 0;
    if (a !== b || (a && (f.rgba[p] !== want[p] || f.rgba[p + 1] !== want[p + 1] || f.rgba[p + 2] !== want[p + 2])))
      fail(`frame ${i} pixel ${p / 4}: got ${[...f.rgba.slice(p, p + 4)]} want ${[...want.slice(p, p + 4)]}`);
  }
});
const sampled = decodeGif(bytes, (i) => i % 2 === 0);
if (sampled.frames.length !== Math.ceil(exp.frames.length / 2)) fail("keep() sampling");
console.log("ok");
