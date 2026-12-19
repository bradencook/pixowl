// The pixowl web app: what's showing, everything saved, write a message, add a picture or emoji.
// Preact + htm, styled with Tailwind CSS + daisyUI components (style.css is built by
// scripts/build-web-css.sh; docs/superpowers/specs/2026-12-14-web-app-ui-design.md).
// Phones: one screen at a time with a dock at the bottom. Desktop (lg): "Showing now" and the
// panel controls on the left, the screens as tabs on the right.
import { html, render, useState, useEffect, useRef, useCallback, useMemo } from "./vendor/preact-htm.js";
import * as api from "./api.js";
import { loadFile, emojiSource, firstFrame32, allFrames32, stripPngB64, drawFrame } from "./media.js";
import { MIN_ZOOM } from "./pixels.js";

const COLOURS = [["ffc800", "Yellow"], ["ffffff", "White"], ["3cc8ff", "Blue"], ["ff4040", "Red"],
                 ["28e678", "Green"], ["ff7ad9", "Pink"], ["rainbow", "Rainbow"]];
const EMOJI = ["🎉", "❤️", "😀", "😎", "👍", "👋", "🙏", "🔥", "⭐", "✨", "☀️", "🌈", "⚡", "🎂", "🎁", "🎄",
               "🎃", "🍀", "☕", "🍕", "🏠", "🛒", "🏷️", "💲", "📣", "🔔", "⏰", "✅", "🦉", "🐶", "🐱", "🌷"];

// Heroicons v2.2.0, 24px outline (MIT, Tailwind Labs; CREDITS.md)
const ICONS = {
  now: "M6 20.25h12m-7.5-3v3m3-3v3m-10.125-3h17.25c.621 0 1.125-.504 1.125-1.125V4.875c0-.621-.504-1.125-1.125-1.125H3.375c-.621 0-1.125.504-1.125 1.125v11.25c0 .621.504 1.125 1.125 1.125Z",
  library: "M3.75 6A2.25 2.25 0 0 1 6 3.75h2.25A2.25 2.25 0 0 1 10.5 6v2.25a2.25 2.25 0 0 1-2.25 2.25H6a2.25 2.25 0 0 1-2.25-2.25V6ZM3.75 15.75A2.25 2.25 0 0 1 6 13.5h2.25a2.25 2.25 0 0 1 2.25 2.25V18a2.25 2.25 0 0 1-2.25 2.25H6A2.25 2.25 0 0 1 3.75 18v-2.25ZM13.5 6a2.25 2.25 0 0 1 2.25-2.25H18A2.25 2.25 0 0 1 20.25 6v2.25A2.25 2.25 0 0 1 18 10.5h-2.25a2.25 2.25 0 0 1-2.25-2.25V6ZM13.5 15.75a2.25 2.25 0 0 1 2.25-2.25H18a2.25 2.25 0 0 1 2.25 2.25V18A2.25 2.25 0 0 1 18 20.25h-2.25A2.25 2.25 0 0 1 13.5 18v-2.25Z",
  message: "M7.5 8.25h9m-9 3H12m-9.75 1.51c0 1.6 1.123 2.994 2.707 3.227 1.129.166 2.27.293 3.423.379.35.026.67.21.865.501L12 21l2.755-4.133a1.14 1.14 0 0 1 .865-.501 48.172 48.172 0 0 0 3.423-.379c1.584-.233 2.707-1.626 2.707-3.228V6.741c0-1.602-1.123-2.995-2.707-3.228A48.394 48.394 0 0 0 12 3c-2.392 0-4.744.175-7.043.513C3.373 3.746 2.25 5.14 2.25 6.741v6.018Z",
  add: "M12 9v6m3-3H9m12 0a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z",
  sun: "M12 3v2.25m6.364.386-1.591 1.591M21 12h-2.25m-.386 6.364-1.591-1.591M12 18.75V21m-4.773-4.227-1.591 1.591M5.25 12H3m4.227-4.773L5.636 5.636M15.75 12a3.75 3.75 0 1 1-7.5 0 3.75 3.75 0 0 1 7.5 0Z",
  power: "M5.636 5.636a9 9 0 1 0 12.728 0M12 3v9",
  trash: "m14.74 9-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 0 1-2.244 2.077H8.084a2.25 2.25 0 0 1-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 0 0-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 0 1 3.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 0 0-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 0 0-7.5 0",
};
const Icon = ({ name, cls = "size-6" }) => html`<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"
  stroke-width="1.5" stroke="currentColor" class=${cls} aria-hidden="true"><path stroke-linecap="round"
  stroke-linejoin="round" d=${ICONS[name]} /></svg>`;

const SCREENS = [["home", "Now", "now"], ["library", "Saved", "library"], ["message", "Message", "message"],
                 ["add", "Add", "add"]];

function useDesktop() {
  const q = useMemo(() => matchMedia("(min-width: 1024px)"), []);
  const [on, setOn] = useState(q.matches);
  useEffect(() => {
    const f = () => setOn(q.matches);
    q.addEventListener("change", f);
    return () => q.removeEventListener("change", f);
  }, []);
  return on;
}

// ------------------------------------------------------------------ LED previews
function Led({ id, src, size = 96 }) {
  const [url, setUrl] = useState(src || null);
  useEffect(() => {
    let live = true, t;
    const load = (fresh) => api.previewUrl(id, fresh).then((u) => live && setUrl(u)).catch(() => {});
    if (src) setUrl(src);
    else if (id) {
      load(false);
      if (id === "b-clock") {                                 // the clock shows the time now: refresh each minute
        const tick = () => { t = setTimeout(() => { load(true); tick(); }, 60500 - Date.now() % 60000); };
        tick();
      }
    }
    return () => { live = false; clearTimeout(t); };
  }, [id, src]);
  return html`<div class=${"ledbox" + (size ? "" : " w-full")} style=${size ? { width: size, height: size } : {}}>
    ${url && html`<img class="led" src=${url} alt="" />`}</div>`;
}

// 32x32 frames (ImageData) playing on a canvas, for things not saved yet.
function LedFrames({ frames, delays, size = 192 }) {
  const ref = useRef();
  useEffect(() => {
    if (!frames || !frames.length) return;
    let i = 0, t;
    const tick = () => {
      drawFrame(ref.current, frames[i]);
      if (frames.length > 1) t = setTimeout(tick, delays[i] || 100);
      i = (i + 1) % frames.length;
    };
    tick();
    return () => clearTimeout(t);
  }, [frames, delays]);
  return html`<div class="ledbox" style=${{ width: size, height: size }}>
    <canvas class="led" width="32" height="32" ref=${ref}></canvas></div>`;
}

// ------------------------------------------------------------------ app shell
function App() {
  const desktop = useDesktop();
  const [lib, setLib] = useState(null);
  const route = () => (location.hash.match(/^#\/(library|message|add)$/) || [])[1] || "home";
  const [screen, setScreen] = useState(route());
  useEffect(() => {                                           // the phone's Back button walks back through screens
    const on = () => setScreen(route());
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  const [error, setError] = useState("");
  const [needKey, setNeedKey] = useState(false);
  const [toast, setToast] = useState("");

  const refresh = useCallback(async () => {
    try {
      setLib(await api.getLibrary());
      setError("");
    } catch (e) {
      if (e instanceof api.NeedKey) setNeedKey(true);
      else setError(e.message);
    }
  }, []);

  useEffect(() => { refresh(); }, []);
  useEffect(() => {                                           // keep "showing now" and uploads current
    const t = setInterval(refresh, lib && lib.pending ? 1000 : 10000);
    return () => clearInterval(t);
  }, [lib && !!lib.pending]);

  const say = (m) => { setToast(m); setTimeout(() => setToast(""), 3500); };
  const act = async (fn) => {
    try { await fn(); await refresh(); return true; } catch (e) {
      if (e instanceof api.NeedKey) setNeedKey(true); else say(e.message);
      return false;
    }
  };
  const go = (name) => {
    if (name === "home") { history.pushState(null, "", location.pathname); setScreen(name); }
    else location.hash = `#/${name}`;
    if (!desktop) window.scrollTo(0, 0);
  };
  // after showing something: phones go to "Showing now"; on desktop it's already in view
  const shown = () => (desktop ? go("library") : go("home"));

  if (needKey) return html`<${KeyScreen} done=${() => { setNeedKey(false); refresh(); }} />`;
  if (!lib) return html`<div class="min-h-dvh grid place-items-center text-base-content/60">
    ${error || html`<span class="loading loading-spinner loading-lg"></span>`}</div>`;
  const props = { lib, go, act, say, refresh, shown, desktop };
  // desktop has no separate "Now" screen: it's always on the left
  const main = desktop && screen === "home" ? "library" : screen;

  return html`<div class="min-h-dvh bg-base-200">
    <header class="navbar sticky top-0 z-30 border-b border-base-300 bg-base-100/95 px-4 backdrop-blur">
      <div class="flex-1 text-lg font-bold tracking-tight">pixowl</div>
      <${Connection} lib=${lib} />
    </header>
    <main class="mx-auto w-full max-w-6xl p-4 pb-40 lg:grid lg:grid-cols-[360px_minmax(0,1fr)] lg:items-start lg:gap-6 lg:p-6">
      ${desktop && html`<aside class="sticky top-22 space-y-4">
        <${NowCard} lib=${lib} /><${PanelCard} lib=${lib} act=${act} /><${ShareCard} say=${say} /></aside>`}
      <section class="min-w-0">
        ${error && html`<div role="alert" class="alert alert-warning alert-soft mb-4">${error}</div>`}
        ${desktop && html`<div role="tablist" class="tabs tabs-box mb-4 w-fit">
          ${SCREENS.slice(1).map(([k, label, icon]) => html`<button role="tab"
            class=${"tab gap-2" + (main === k ? " tab-active" : "")} onClick=${() => go(k)}>
            <${Icon} name=${icon} cls="size-5" />${label}</button>`)}</div>`}
        ${main === "home" && html`<${Home} ...${props} />`}
        ${main === "library" && html`<${Library} ...${props} />`}
        ${main === "message" && html`<${Message} ...${props} />`}
        ${main === "add" && html`<${Add} ...${props} />`}
      </section>
    </main>
    ${!desktop && html`<nav class="dock dock-md z-30 border-t border-base-300 bg-base-100">
      ${SCREENS.map(([k, label, icon]) => html`<button class=${screen === k ? "dock-active text-primary" : ""}
        onClick=${() => go(k)} aria-label=${label}><${Icon} name=${icon} /><span class="dock-label">${label}</span></button>`)}
    </nav>`}
    ${toast && html`<div class="toast toast-center z-40 mb-20 lg:mb-4"><div class="alert">${toast}</div></div>`}
  </div>`;
}

function Connection({ lib }) {
  if (lib.paused) return html`<span class="badge badge-warning badge-soft">Paused</span>`;
  if (lib.power === "off") return html`<span class="badge badge-soft">Lights off</span>`;
  return lib.connected ? html`<span class="badge badge-success badge-soft gap-1.5"><span class="status status-success"></span>Connected</span>`
    : html`<span class="badge badge-soft gap-1.5"><span class="status"></span>Not connected</span>`;
}

function KeyScreen({ done }) {
  const [k, setK] = useState("");
  return html`<div class="min-h-dvh grid place-items-center bg-base-200 p-4">
    <div class="card w-full max-w-sm bg-base-100 shadow-sm"><div class="card-body gap-4">
      <h1 class="card-title">pixowl</h1>
      <p>This panel is protected. Open the link you were given (it has a key in it), or paste the key here.</p>
      <input class="input w-full" placeholder="key" value=${k} onInput=${(e) => setK(e.target.value)} />
      <button class="btn btn-primary" disabled=${!k.trim()} onClick=${() => { api.setKey(k); done(); }}>Continue</button>
    </div></div></div>`;
}

const byId = (lib, id) => lib.items.find((i) => i.id === id);

// ------------------------------------------------------------------ ① showing now
const secs = (n) => (n < 60 ? `${Math.max(1, n)} s` : `${Math.round(n / 60)} min`);

function readyText(lib) {
  const s = lib.pending.sending;
  if (!lib.connected) return "Waiting for the panel to connect…";
  if (!s) return "Switching…";
  if (s.eta_s == null) return "Preparing…";
  const left = `about ${secs(s.eta_s)} left`;
  return s.total > 1 ? `Sending to the panel: ${s.done + 1} of ${s.total}, ${left}` : `Sending to the panel, ${left}`;
}

function NowCard({ lib }) {
  const pending = lib.pending ? lib.pending.items.filter((id) => byId(lib, id)) : null;
  const showing = (pending || lib.showing).filter((id) => byId(lib, id));
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (showing.length < 2) return;
    const t = setInterval(() => setTurn((n) => n + 1), 3000);
    return () => clearInterval(t);
  }, [showing.join()]);
  const current = showing.length ? showing[turn % showing.length] : null;
  let caption = lib.showing_text;
  if (showing.length === 1) caption = byId(lib, showing[0]).name;
  if (showing.length > 1) caption = `${showing.length} things taking turns, about 30 s each`;
  return html`<div class="card bg-base-100 shadow-sm"><div class="card-body items-center gap-3 text-center">
    <h2 class="card-title self-start">${pending ? "Getting it ready…" : "Showing now"}</h2>
    ${lib.paused && html`<div role="alert" class="alert alert-warning alert-soft text-left">pixowl is paused (someone is using the phone app). Changes wait until it's resumed.</div>`}
    ${!pending && !lib.connected && !lib.paused && html`<div role="alert" class="alert alert-warning alert-soft text-left">The panel isn't connected right now. Changes are saved and go up when it's back.</div>`}
    ${lib.power === "off" && html`<div role="alert" class="alert alert-info alert-soft text-left">The lights are off. Showing something turns them back on.</div>`}
    <div class=${pending ? "opacity-60" : ""}>${current ? html`<${Led} id=${current} size=${240} />`
      : html`<div class="ledbox" style=${{ width: 240, height: 240 }}></div>`}</div>
    ${pending ? html`<p class="flex items-center gap-2 text-base-content/70"><span class="loading loading-spinner loading-sm"></span>${readyText(lib)}</p>
        ${showing.length > 1 && html`<p class="text-sm text-base-content/60">Things that take turns are saved on the panel first.
          After that, picking them again is quick.</p>`}`
      : html`<p class="text-base-content/70">${caption}</p>`}
    ${showing.length > 1 && html`<div class="flex flex-wrap justify-center gap-2">${showing.map((id, i) =>
      html`<div class=${"rounded-lg outline-2 outline-offset-2 " + (i === turn % showing.length ? "outline-success" : "outline-transparent")}>
        <${Led} id=${id} size=${44} /></div>`)}</div>`}
  </div></div>`;
}

function PanelCard({ lib, act }) {
  const [level, setLevel] = useState(lib.brightness ?? 20);
  useEffect(() => setLevel(lib.brightness ?? 20), [lib.brightness]);
  const off = lib.power === "off";
  return html`<div class="card bg-base-100 shadow-sm"><div class="card-body gap-4">
    <h2 class="card-title">Panel</h2>
    <label class="flex items-center gap-3">
      <${Icon} name="sun" cls="size-5 shrink-0 text-base-content/60" />
      <span class="sr-only">Brightness</span>
      <input type="range" min="0" max="100" value=${level} class="range range-sm range-primary"
        disabled=${lib.brightness_mode === "auto"}
        onInput=${(e) => setLevel(+e.target.value)} onChange=${(e) => act(() => api.setBrightness(+e.target.value))} />
      <span class="w-9 text-right tabular-nums text-sm">${level}</span>
    </label>
    ${lib.brightness_mode === "auto" && html`<p class="-mt-2 text-sm text-base-content/60">Brightness follows the room.</p>`}
    <label class="flex items-center justify-between">
      <span class="flex items-center gap-3"><${Icon} name="power" cls="size-5 text-base-content/60" />Lights</span>
      <input type="checkbox" class="toggle toggle-primary" checked=${!off}
        onChange=${(e) => act(() => api.setPower(e.target.checked))} />
    </label>
  </div></div>`;
}

function Home({ lib, act, go, say }) {
  return html`<div class="space-y-4">
    <${NowCard} lib=${lib} />
    <div class="grid grid-cols-1 gap-2">
      <button class="btn btn-primary btn-lg" onClick=${() => go("library")}>Change what's showing</button>
      <div class="grid grid-cols-2 gap-2">
        <button class="btn" onClick=${() => go("message")}>Write a message</button>
        <button class="btn" onClick=${() => go("add")}>Add a picture</button>
      </div>
    </div>
    <${PanelCard} lib=${lib} act=${act} />
    <${ShareCard} say=${say} />
  </div>`;
}

// Hand the panel to someone else: the link (with its key) to copy or text, and the key itself.
function ShareCard({ say }) {
  const { link, key } = api.shareLink();
  const [showKey, setShowKey] = useState(false);
  const box = useRef();
  const copy = () => {
    if (window.isSecureContext && navigator.clipboard) {      // https or this computer
      navigator.clipboard.writeText(link).then(() => say("Link copied."), () => copyOld());
    } else copyOld();
  };
  // Plain http (the panel on Wi-Fi): Safari has no clipboard API there, and won't select text in a
  // read-only box, so copy from a throwaway editable one, selected the way iOS needs.
  const copyOld = () => {
    const t = document.createElement("textarea");
    t.value = link;
    t.setAttribute("style", "position:fixed;top:0;left:0;opacity:0;font-size:16px");  // 16px: no iOS zoom
    document.body.appendChild(t);
    t.focus();
    t.setSelectionRange(0, link.length);
    let ok = false;
    try { ok = document.execCommand("copy"); } catch {}
    t.remove();
    if (ok) say("Link copied.");
    else { box.current.focus(); box.current.setSelectionRange(0, link.length); say("Press and hold the link to copy it."); }
  };
  return html`<div class="card bg-base-100 shadow-sm"><div class="card-body gap-3">
    <h2 class="card-title">Share</h2>
    <p class="text-sm text-base-content/70">${key ? "Anyone with this link can change what the panel shows."
      : "Anyone on this Wi-Fi can open this."}</p>
    <input ref=${box} class="input input-sm w-full font-mono" value=${link} onInput=${(e) => { e.target.value = link; }}
      onFocus=${(e) => e.target.setSelectionRange(0, link.length)}
      aria-label="Link" />
    <div class="grid grid-cols-2 gap-2">
      <button class="btn btn-sm btn-primary" onClick=${copy}>Copy link</button>
      ${navigator.share ? html`<button class="btn btn-sm" onClick=${() => navigator.share({ title: "pixowl", url: link }).catch(() => {})}>Share…</button>`
        : html`<a class="btn btn-sm" href=${`sms:${/iP(hone|ad|od)|Mac/.test(navigator.userAgent) ? "&" : "?"}body=${encodeURIComponent(link)}`}>Text it</a>`}
    </div>
    ${key && html`<div class="flex items-center justify-between gap-2 text-sm">
      <span>Key: <span class="font-mono">${showKey ? key : "••••••••"}</span></span>
      <button class="btn btn-ghost btn-xs" onClick=${() => setShowKey(!showKey)}>${showKey ? "Hide" : "Show"}</button></div>`}
  </div></div>`;
}

// ------------------------------------------------------------------ ② everything saved
const TABS = [["all", "All"], ["picture", "Pictures"], ["message", "Messages"], ["builtin", "Built-in"]];

function Library({ lib, go, act, say, shown, desktop }) {
  const [tab, setTab] = useState("all");
  const [picks, setPicks] = useState(lib.showing.filter((id) => byId(lib, id)));
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const items = lib.items.filter((i) => tab === "all" || i.kind === tab);

  const toggle = (id) => {
    if (editing) return;
    if (picks.includes(id)) return setPicks(picks.filter((p) => p !== id));
    if (id === "b-clock") { if (picks.length) say("The clock shows on its own."); return setPicks([id]); }
    if (picks.includes("b-clock")) say("The clock shows on its own, so it was unpicked.");
    if (picks.filter((p) => p !== "b-owl" && p !== "b-clock").length >= 29) return say("That's the most that can take turns (29).");
    setPicks([...picks.filter((p) => p !== "b-clock"), id]);
  };
  const del = (item) => {
    if (!confirm(`Delete “${item.name}”? This can't be undone.`)) return;
    setPicks(picks.filter((p) => p !== item.id));
    act(() => api.remove(item.id));
  };
  const showPicks = async () => {
    setBusy(true);
    if (await act(() => api.show(picks))) shown();
    setBusy(false);
  };
  return html`<div>
    <div class="mb-3 flex items-center justify-between gap-2">
      <h1 class="text-xl font-bold">Everything saved</h1>
      <button class=${"btn btn-sm " + (editing ? "btn-primary" : "btn-ghost")} onClick=${() => setEditing(!editing)}>
        ${editing ? "Done" : "Edit"}</button>
    </div>
    <div role="tablist" class="tabs tabs-border mb-4 flex-nowrap overflow-x-auto">${TABS.map(([k, label]) =>
      html`<button role="tab" class=${"tab" + (tab === k ? " tab-active" : "")} onClick=${() => setTab(k)}>${label}</button>`)}</div>
    <div class="grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-5 xl:grid-cols-6">
      ${!editing && (tab === "all" || tab === "picture") && html`<button class="tile-add" onClick=${() => go("add")}>
        <${Icon} name="add" /><span>Picture<br />or emoji</span></button>`}
      ${!editing && (tab === "all" || tab === "message") && html`<button class="tile-add" onClick=${() => go("message")}>
        <${Icon} name="message" /><span>Message</span></button>`}
      ${items.map((item) => {
        const n = picks.indexOf(item.id);
        return html`<div key=${item.id} class="min-w-0">
          <button class=${"indicator w-full rounded-xl outline-3 outline-offset-2 transition " +
            (n >= 0 ? "outline-success" : "outline-transparent hover:outline-base-300")}
            onClick=${() => toggle(item.id)} aria-pressed=${n >= 0}>
            ${n >= 0 && html`<span class="indicator-item badge badge-success badge-sm font-bold">${n + 1}</span>`}
            ${editing && !item.builtin && html`<span role="button" tabindex="0"
              class="indicator-item indicator-start btn btn-circle btn-error btn-xs" aria-label=${"Delete " + item.name}
              onClick=${(e) => { e.stopPropagation(); del(item); }}><${Icon} name="trash" cls="size-3.5" /></span>`}
            <${Led} id=${item.id} size=${0} />
          </button>
          <div class="mt-1.5 truncate text-center text-xs text-base-content/70">${item.name}</div></div>`;
      })}
    </div>
    ${editing ? html`<p class="mt-4 text-center text-sm text-base-content/60">Tap the bin to delete something you added. Built-in things stay.</p>`
      : html`<div class=${"pick-bar flex items-center justify-between gap-3 border border-base-300 bg-base-100 px-4 py-3 shadow-lg " +
          (desktop ? "sticky bottom-4 mt-6 rounded-box" : "fixed inset-x-3 z-20 rounded-box")}>
        <span class="text-sm">${picks.length === 0 ? "Tap things to pick them" : picks.length === 1 ? "1 picked: it shows on its own"
                : `${picks.length} picked: they take turns`}</span>
        <button class="btn btn-primary" disabled=${!picks.length || busy} onClick=${showPicks}>
          ${busy ? html`<span class="loading loading-spinner loading-sm"></span>` : "Show"}</button></div>`}
  </div>`;
}

// ------------------------------------------------------------------ ③ write a message
function Message({ go, act, say, shown }) {
  const [text, setText] = useState("");
  const [style, setStyle] = useState("fit");
  const [color, setColor] = useState("ffc800");
  const [prev, setPrev] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!text.trim()) { setPrev(null); return; }
    let live = true;
    const t = setTimeout(() => api.messagePreview({ text, style, color })
      .then((p) => live && setPrev(p)).catch((e) => live && say(e.message)), 250);
    return () => { live = false; clearTimeout(t); };
  }, [text, style, color]);
  const save = async (andShow) => {
    setBusy(true);
    const ok = await act(async () => {
      const item = await api.saveMessage({ text, style, color });
      if (andShow) await api.show([item.id]);
    });
    setBusy(false);
    if (ok) { if (!andShow) say("Saved."); andShow ? shown() : go("library"); }
  };
  return html`<div class="card bg-base-100 shadow-sm"><div class="card-body gap-4">
    <h1 class="card-title">Write a message</h1>
    <div class="grid gap-6 md:grid-cols-[minmax(0,1fr)_auto] md:items-start">
      <div class="space-y-4">
        <fieldset class="fieldset">
          <textarea class="textarea w-full text-lg" rows="2" maxlength="40" placeholder="HALF OFF RUGS" value=${text}
            onInput=${(e) => setText(e.target.value)}></textarea>
          <p class="label justify-end">${text.length}/40</p>
        </fieldset>
        <div class="join">${[["fit", "Sit still"], ["scroll", "Scroll"]].map(([k, l]) =>
          html`<button class=${"btn join-item" + (style === k ? " btn-active btn-neutral" : "")} onClick=${() => setStyle(k)}>${l}</button>`)}</div>
        <div class="flex flex-wrap gap-2">${COLOURS.map(([c, name]) => html`<button aria-label=${name} title=${name}
          class=${"swatch" + (color === c ? " swatch-on" : "") + (c === "rainbow" ? " swatch-rainbow" : "")}
          style=${c === "rainbow" ? {} : { background: "#" + c }} onClick=${() => setColor(c)}></button>`)}</div>
      </div>
      <div class="flex flex-col items-center gap-2">
        ${prev ? html`<${Led} src=${prev.url} size=${220} />` : html`<div class="ledbox" style=${{ width: 220, height: 220 }}></div>`}
        <p class="max-w-56 text-center text-sm text-base-content/60">${!prev ? "Type to see exactly what the panel will show"
          : prev.style === "scroll" && style === "fit" ? "Too long to sit still, so it will scroll"
          : "Exactly what the panel will show"}</p>
      </div>
    </div>
    <div class="card-actions grid grid-cols-1 gap-2 sm:grid-cols-2">
      <button class="btn btn-primary" disabled=${!text.trim() || busy} onClick=${() => save(true)}>Show now</button>
      <button class="btn" disabled=${!text.trim() || busy} onClick=${() => save(false)}>Save for later</button>
    </div>
  </div></div>`;
}

// ------------------------------------------------------------------ ④ add a picture or emoji
const STEPS = ["Choose", "Frame", "Clean up", "Save"];

function Add({ go, act, say, shown }) {
  const [step, setStep] = useState(1);
  const [src, setSrc] = useState(null);
  const [crop, setCrop] = useState({ zoom: 1, cx: 0, cy: 0 });
  const [opts, setOpts] = useState({ knockout: false, boost: false, speed: 1 });
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [custom, setCustom] = useState("");

  const start = (s) => {
    setSrc(s);
    setName(s.name.slice(0, 40));
    setCrop({ zoom: 1, cx: s.w / 2, cy: s.h / 2 });
    setOpts({ knockout: false, boost: false, speed: 1 });
    setStep(2);
  };
  const pickFile = async (e) => {
    const f = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!f) return;
    setBusy(true);
    try { start(await loadFile(f)); } catch (err) { say(err.message); }
    setBusy(false);
  };
  const ready = step >= 3 && !!src;
  const out = useMemo(() => (ready ? allFrames32(src, crop, opts) : null), [ready, src, crop, opts]);
  const save = async (andShow) => {
    setBusy(true);
    const ok = await act(async () => {
      const item = await api.savePicture({ name, strip_png_b64: await stripPngB64(out.frames), delays: out.delays });
      if (andShow) await api.show([item.id]);
    });
    setBusy(false);
    if (ok) { if (!andShow) say("Saved."); andShow ? shown() : go("library"); }
  };
  const toggleRow = (label, key) => html`<label class="flex items-center justify-between border-b border-base-300 py-3">
    <span>${label}</span><input type="checkbox" class="toggle toggle-primary" checked=${opts[key]}
      onChange=${(e) => setOpts({ ...opts, [key]: e.target.checked })} /></label>`;
  return html`<div class="card bg-base-100 shadow-sm"><div class="card-body gap-4">
    <div class="flex items-center justify-between gap-2">
      <h1 class="card-title">Add a picture</h1>
      ${step > 1 && html`<button class="btn btn-ghost btn-sm" onClick=${() => setStep(step - 1)}>‹ Back</button>`}
    </div>
    <ul class="steps w-full text-xs">${STEPS.map((s, i) => html`<li class=${"step" + (i < step ? " step-primary" : "")}>${s}</li>`)}</ul>

    ${step === 1 && html`<div class="grid gap-6 md:grid-cols-2">
      <div class="space-y-3">
        <ul class="space-y-2 text-sm">
          <li class="rounded-box bg-base-200 p-3"><b>One thing, big.</b> A logo, an icon, a face. Busy photos turn to mush on 32×32 lights.</li>
          <li class="rounded-box bg-base-200 p-3"><b>Bright colours on a plain background.</b> You can black out the background in a moment.</li>
          <li class="rounded-box bg-base-200 p-3"><b>Short GIFs</b> loop nicely. Pixel art looks best of all.</li>
        </ul>
        <label class="btn btn-primary btn-block">${busy ? html`<span class="loading loading-spinner loading-sm"></span> Opening…` : "Choose a photo or GIF"}
          <input type="file" accept="image/*" hidden onChange=${pickFile} /></label>
      </div>
      <div class="space-y-3">
        <h2 class="font-semibold">…or an emoji</h2>
        <div class="grid grid-cols-8 gap-1">${EMOJI.map((e) => html`<button class="btn btn-ghost btn-square text-2xl"
          onClick=${() => start(emojiSource(e))}>${e}</button>`)}</div>
        <div class="join w-full">
          <input class="input join-item w-full" placeholder="or type any emoji" value=${custom} maxlength="16"
            onInput=${(e) => setCustom(e.target.value)} />
          <button class="btn join-item" disabled=${!custom.trim()} onClick=${() => start(emojiSource(custom.trim()))}>Use it</button>
        </div>
      </div></div>`}

    ${step === 2 && src && html`<div class="grid gap-6 md:grid-cols-[auto_minmax(0,1fr)] md:items-start">
      <div class="flex flex-col items-center gap-2">
        <${Cropper} src=${src} crop=${crop} setCrop=${setCrop} />
        <p class="text-sm text-base-content/60">Drag to move · pinch or slide to zoom</p>
        <input type="range" class="range range-sm w-full max-w-72" min=${Math.log(MIN_ZOOM(src.w, src.h))} max=${Math.log(6)} step="0.01"
          value=${Math.log(crop.zoom)} onInput=${(e) => setCrop({ ...crop, zoom: Math.exp(+e.target.value) })} />
      </div>
      <div class="flex flex-col items-center gap-2">
        <p class="text-sm text-base-content/60">On the lights:</p>
        <${LedFrames} frames=${[firstFrame32(src, crop, opts)]} delays=${[1000]} size=${140} />
        <button class="btn btn-primary btn-block mt-2" onClick=${() => setStep(3)}>Next</button>
      </div></div>`}

    ${step === 3 && out && html`<div class="grid gap-6 md:grid-cols-[auto_minmax(0,1fr)] md:items-start">
      <div class="flex justify-center"><${LedFrames} frames=${out.frames} delays=${out.delays} size=${220} /></div>
      <div>
        ${toggleRow("Black out the background", "knockout")}
        ${toggleRow("Bolder colours", "boost")}
        ${src.frames.length > 1 && html`<div class="flex items-center justify-between border-b border-base-300 py-3"><span>Speed</span>
          <div class="join">${[[0.5, "Slower"], [1, "Normal"], [2, "Faster"]].map(([k, l]) =>
            html`<button class=${"btn btn-sm join-item" + (opts.speed === k ? " btn-active btn-neutral" : "")}
              onClick=${() => setOpts({ ...opts, speed: k })}>${l}</button>`)}</div></div>`}
        <button class="btn btn-primary btn-block mt-4" onClick=${() => setStep(4)}>Next</button>
      </div></div>`}

    ${step === 4 && out && html`<div class="grid gap-6 md:grid-cols-[auto_minmax(0,1fr)] md:items-start">
      <div class="flex justify-center"><${LedFrames} frames=${out.frames} delays=${out.delays} size=${220} /></div>
      <div class="space-y-2">
        <input class="input w-full" maxlength="40" placeholder="Name it" value=${name} onInput=${(e) => setName(e.target.value)} />
        <button class="btn btn-primary btn-block" disabled=${busy} onClick=${() => save(true)}>
          ${busy ? html`<span class="loading loading-spinner loading-sm"></span> Saving…` : "Save and show now"}</button>
        <button class="btn btn-block" disabled=${busy} onClick=${() => save(false)}>Just save</button>
      </div></div>`}
  </div></div>`;
}

// A fixed square over the picture: drag to move it, pinch (or the slider) to zoom.
function Cropper({ src, crop, setCrop }) {
  const ref = useRef();
  const pts = useRef(new Map());
  const start = useRef(null);
  const BOX = 280;
  useEffect(() => {                                           // draw what's inside the square
    const c = ref.current, ctx = c.getContext("2d");
    const side = Math.min(src.w, src.h) / crop.zoom;
    const x = Math.min(Math.max(crop.cx, side / 2), src.w - side / 2) - side / 2;
    const y = Math.min(Math.max(crop.cy, side / 2), src.h - side / 2) - side / 2;
    const fx = side <= src.w ? x : (src.w - side) / 2, fy = side <= src.h ? y : (src.h - side) / 2;
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.imageSmoothingQuality = "high";
    const k = c.width / side;
    ctx.drawImage(src.frames[0], -fx * k, -fy * k, src.w * k, src.h * k);
  }, [src, crop]);
  const clamp = (z) => Math.min(6, Math.max(MIN_ZOOM(src.w, src.h), z));
  const down = (e) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    pts.current.set(e.pointerId, [e.clientX, e.clientY]);
    start.current = { crop, pts: new Map(pts.current) };
  };
  const move = (e) => {
    if (!pts.current.has(e.pointerId) || !start.current) return;
    pts.current.set(e.pointerId, [e.clientX, e.clientY]);
    const s = start.current, side = Math.min(src.w, src.h) / s.crop.zoom, perPx = side / BOX;
    const now = [...pts.current.values()], was = [...s.pts.values()];
    if (now.length >= 2 && was.length >= 2) {
      const dist = (p) => Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]) || 1;
      setCrop({ ...s.crop, zoom: clamp(s.crop.zoom * dist(now) / dist(was)) });
    } else if (now.length === 1 && was.length === 1) {
      const cx = s.crop.cx - (now[0][0] - was[0][0]) * perPx, cy = s.crop.cy - (now[0][1] - was[0][1]) * perPx;
      const half = side / 2;                                  // keep the centre where it still moves the picture
      setCrop({ ...s.crop, cx: Math.min(Math.max(cx, half), src.w - half), cy: Math.min(Math.max(cy, half), src.h - half) });
    }
  };
  const up = (e) => {
    pts.current.delete(e.pointerId);
    start.current = { crop, pts: new Map(pts.current) };
  };
  return html`<canvas class="cropper" width=${BOX * 2} height=${BOX * 2} ref=${ref}
    style=${{ width: BOX, height: BOX }} onPointerDown=${down} onPointerMove=${move} onPointerUp=${up}
    onPointerCancel=${up}></canvas>`;
}

api.takeKeyFromLink();
render(html`<${App} />`, document.getElementById("app"));
