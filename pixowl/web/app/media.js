// Turning a photo, GIF or emoji into the panel's 32x32 frames, in the browser.
// Only the finished frames (a small PNG strip) are sent to the Pi.
import { decodeGif, gifFrameCount } from "./gif.js";
import { knockout, boost, cropRect, sampleEvery } from "./pixels.js";

export const MAX_FRAMES = 120;     // same limit as pixowl/library.py
const STILL_SIDE = 1024;           // stills keep enough detail to zoom in
const GIF_SIDE = 320;              // animation frames are kept smaller (there can be 120 of them)
const WORK = 128;                  // knockout runs at this size, then it's shrunk to 32

function canvas(w, h) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  return c;
}

function scaledCopy(src, sw, sh, maxSide) {
  const k = Math.min(1, maxSide / Math.max(sw, sh));
  const c = canvas(Math.max(1, Math.round(sw * k)), Math.max(1, Math.round(sh * k)));
  const ctx = c.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(src, 0, 0, c.width, c.height);
  return c;
}

// A source is {frames: [canvas], delays: [ms], w, h, name, kind: "photo"|"gif"|"emoji"}.
export async function loadFile(file) {
  const name = file.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ").trim();
  const bytes = new Uint8Array(await file.arrayBuffer());
  const isGif = bytes[0] === 0x47 && bytes[1] === 0x49 && bytes[2] === 0x46;
  if (isGif) {
    const count = gifFrameCount(bytes);
    if (count > 1) {
      const every = sampleEvery(count, MAX_FRAMES);
      const gif = decodeGif(bytes, (i) => i % every === 0);
      const full = canvas(gif.width, gif.height), fctx = full.getContext("2d");
      const frames = gif.frames.map((f) => {
        fctx.putImageData(new ImageData(f.rgba, gif.width, gif.height), 0, 0);
        return scaledCopy(full, gif.width, gif.height, GIF_SIDE);
      });
      return { frames, delays: gif.frames.map((f) => f.delay * every), w: frames[0].width, h: frames[0].height,
               name, kind: "gif" };
    }
  }
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.decoding = "async";
    img.src = url;
    await img.decode();                        // <img> applies the photo's EXIF rotation
    const c = scaledCopy(img, img.naturalWidth, img.naturalHeight, STILL_SIDE);
    return { frames: [c], delays: [1000], w: c.width, h: c.height, name, kind: "photo" };
  } catch {
    throw new Error("That file isn't a picture this browser can open. Try a JPG, PNG or GIF.");
  } finally {
    URL.revokeObjectURL(url);
  }
}

// Draw an emoji big with this device's emoji font, centred on black.
export function emojiSource(emoji) {
  const S = 400, c = canvas(S, S), ctx = c.getContext("2d");
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, S, S);
  ctx.font = `330px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji","Twemoji Mozilla",sans-serif`;
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  const m = ctx.measureText(emoji);
  const l = m.actualBoundingBoxLeft || 0, r = m.actualBoundingBoxRight || m.width;
  const a = m.actualBoundingBoxAscent || 280, d = m.actualBoundingBoxDescent || 50;
  ctx.fillText(emoji, (S - (l + r)) / 2 + l, (S - (a + d)) / 2 + a);
  return { frames: [c], delays: [1000], w: S, h: S, name: emoji, kind: "emoji" };
}

// One source frame -> 32x32 ImageData, with the chosen crop and clean-up.
function frame32(src, crop, opts) {
  const r = cropRect(src.w, src.h, crop);
  const work = canvas(WORK, WORK), ctx = work.getContext("2d", { willReadFrequently: true });
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, WORK, WORK);
  ctx.imageSmoothingQuality = "high";
  // A source square that pokes outside the picture is clipped, with black left around it.
  const x0 = Math.max(0, r.x), y0 = Math.max(0, r.y);
  const x1 = Math.min(src.w, r.x + r.side), y1 = Math.min(src.h, r.y + r.side);
  const k = WORK / r.side;
  ctx.drawImage(src.frame, x0, y0, x1 - x0, y1 - y0, (x0 - r.x) * k, (y0 - r.y) * k, (x1 - x0) * k, (y1 - y0) * k);
  if (opts.knockout) {
    const d = ctx.getImageData(0, 0, WORK, WORK);
    knockout(d.data, WORK, WORK);
    ctx.putImageData(d, 0, 0);
  }
  const half = canvas(64, 64), hctx = half.getContext("2d");
  hctx.imageSmoothingQuality = "high";
  hctx.drawImage(work, 0, 0, 64, 64);
  const out = canvas(32, 32), octx = out.getContext("2d", { willReadFrequently: true });
  octx.imageSmoothingQuality = "high";
  octx.drawImage(half, 0, 0, 32, 32);
  const d = octx.getImageData(0, 0, 32, 32);
  if (opts.boost) boost(d.data);
  return d;
}

export function firstFrame32(src, crop, opts) {
  return frame32({ ...src, frame: src.frames[0] }, crop, opts);
}

export function allFrames32(src, crop, opts) {
  const speed = opts.speed || 1;
  return {
    frames: src.frames.map((f) => frame32({ ...src, frame: f }, crop, opts)),
    delays: src.delays.map((d) => Math.min(10000, Math.max(20, Math.round(d / speed)))),
  };
}

// Frames side by side as one PNG, base64 (what POST /v1/library/pictures takes).
export async function stripPngB64(frames) {
  const c = canvas(32 * frames.length, 32), ctx = c.getContext("2d");
  frames.forEach((f, i) => ctx.putImageData(f, i * 32, 0));
  const blob = await new Promise((ok) => c.toBlob(ok, "image/png"));
  const url = await new Promise((ok) => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(blob); });
  return String(url).split(",")[1];
}

export function drawFrame(canvasEl, frame) {
  if (canvasEl && frame) canvasEl.getContext("2d").putImageData(frame, 0, 0);
}
