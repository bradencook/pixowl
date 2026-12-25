// Talking to the pixowl service this page was served from.

async function call(method, path, body, options = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let r;
  try {
    r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), ...options });
  } catch {
    throw new Error("Can't reach pixowl. Is this device on the same Wi-Fi as the panel's computer?");
  }
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).error || msg; } catch {}
    throw Object.assign(new Error(msg), { status: r.status });
  }
  return r;
}

export const getLibrary = async () => (await call("GET", "/v1/library")).json();
export const show = (items) => call("PUT", "/v1/showing", { items });
export const remove = (id) => call("DELETE", `/v1/library/${encodeURIComponent(id)}`);
export const saveMessage = async (m) => (await (await call("POST", "/v1/library/messages", m)).json()).item;
export const savePicture = async (p) => (await (await call("POST", "/v1/library/pictures", p)).json()).item;

// A saved thing's 32x32 GIF, as a plain address the browser loads and keeps. Saved pictures and
// messages never change; the clock's shows the time now, so its address changes every minute.
export function previewUrl(id) {
  const q = id === "b-clock" ? `?m=${Math.floor(Date.now() / 60000)}` : "";
  return `/v1/library/${encodeURIComponent(id)}/preview${q}`;
}

// The link to hand to someone else on the same network.
export const shareLink = () => `${location.origin}/`;

export async function messagePreview(m) {
  const r = await call("POST", "/v1/message-preview", m);
  return { url: URL.createObjectURL(await r.blob()), style: r.headers.get("X-Pixowl-Style") };
}
export const setBrightness = (level) => call("PUT", "/v1/brightness", { level });
export const setPower = (on) => call("PUT", "/v1/power", { on });

// The panel as a live canvas (docs/api.md "Live drawing"), held under this owner's name.
export const livePanel = (owner) => ({
  start: () => call("POST", "/v1/live", { owner }),
  // a phone waking up can leave a request hanging: give up on it and send again
  pixels: (pixels) => call("POST", "/v1/live/pixels", { owner, pixels },
    AbortSignal.timeout ? { signal: AbortSignal.timeout(8000) } : {}),
  stop: () => call("POST", "/v1/live/stop", { owner }, { keepalive: true }),      // sent even if the page is closing
});
