// Talking to the pixowl service. On a network the service wants its token: the link people
// open carries it once as #key=…, and it is kept in this browser afterwards.
const KEY = "pixowl-key";

export class NeedKey extends Error {}

export function takeKeyFromLink() {
  const m = location.hash.match(/key=([^&]+)/);
  if (m) {
    localStorage.setItem(KEY, decodeURIComponent(m[1]));
    history.replaceState(null, "", location.pathname);
  }
}

export function setKey(k) {
  localStorage.setItem(KEY, k.trim());
}

// The link to hand to someone else: this address with the key in it (opening it stores the key).
export function shareLink() {
  const key = localStorage.getItem(KEY) || "";
  return { key, link: `${location.origin}/${key ? `#key=${encodeURIComponent(key)}` : ""}` };
}

async function call(method, path, body) {
  const headers = {};
  const key = localStorage.getItem(KEY);
  if (key) headers.Authorization = `Bearer ${key}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let r;
  try {
    r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new Error("Can't reach the panel's computer. Is this phone on the store Wi-Fi?");
  }
  if (r.status === 401) throw new NeedKey("This link needs its key.");
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).error || msg; } catch {}
    throw new Error(msg);
  }
  return r;
}

export const getLibrary = async () => (await call("GET", "/v1/library")).json();
export const show = (items) => call("PUT", "/v1/showing", { items });
export const remove = (id) => call("DELETE", `/v1/library/${encodeURIComponent(id)}`);
export const saveMessage = async (m) => (await (await call("POST", "/v1/library/messages", m)).json()).item;
export const savePicture = async (p) => (await (await call("POST", "/v1/library/pictures", p)).json()).item;

const previews = new Map();
// fresh: fetch it again (the clock's preview shows the time now)
export function previewUrl(id, fresh = false) {
  if (fresh && previews.has(id)) {
    previews.get(id).then((u) => setTimeout(() => URL.revokeObjectURL(u), 5000)).catch(() => {});
    previews.delete(id);
  }
  if (!previews.has(id)) {
    // the clock's preview changes every minute: ask for this minute's, never a copy the browser kept
    const q = id === "b-clock" ? `?m=${Math.floor(Date.now() / 60000)}` : "";
    const p = call("GET", `/v1/library/${encodeURIComponent(id)}/preview${q}`)
      .then((r) => r.blob()).then((b) => URL.createObjectURL(b));
    p.catch(() => previews.delete(id));
    previews.set(id, p);
  }
  return previews.get(id);
}

export async function messagePreview(m) {
  const r = await call("POST", "/v1/message-preview", m);
  return { url: URL.createObjectURL(await r.blob()), style: r.headers.get("X-Pixowl-Style") };
}
export const setBrightness = (level) => call("PUT", "/v1/brightness", { level });
export const setPower = (on) => call("PUT", "/v1/power", { on });
