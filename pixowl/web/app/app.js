// The pixowl web app: what's showing, everything saved, write a message, add a picture or emoji.
// Preact + htm, no build step (docs/superpowers/specs/2026-12-07-web-app-design.md).
import { html, render, useState, useEffect, useRef, useCallback, useMemo } from "./vendor/preact-htm.js";
import * as api from "./api.js";
import { loadFile, emojiSource, firstFrame32, allFrames32, stripPngB64, drawFrame } from "./media.js";
import { MIN_ZOOM } from "./pixels.js";

const COLOURS = [["ffc800", "Yellow"], ["ffffff", "White"], ["3cc8ff", "Blue"], ["ff4040", "Red"],
                 ["28e678", "Green"], ["ff7ad9", "Pink"], ["rainbow", "Rainbow"]];
const EMOJI = ["🎉", "❤️", "😀", "😎", "👍", "👋", "🙏", "🔥", "⭐", "✨", "☀️", "🌈", "⚡", "🎂", "🎁", "🎄",
               "🎃", "🍀", "☕", "🍕", "🏠", "🛒", "🏷️", "💲", "📣", "🔔", "⏰", "✅", "🦉", "🐶", "🐱", "🌷"];

// ------------------------------------------------------------------ LED previews
function Led({ id, src, size = 96 }) {
  const [url, setUrl] = useState(src || null);
  useEffect(() => {
    let live = true;
    if (src) setUrl(src);
    else if (id) api.previewUrl(id).then((u) => live && setUrl(u)).catch(() => {});
    return () => { live = false; };
  }, [id, src]);
  return html`<div class="ledbox" style=${size ? { width: size, height: size } : {}}>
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
  const [lib, setLib] = useState(null);
  const route = () => (location.hash.match(/^#\/(library|message|add)$/) || [])[1] || "home";
  const [screen, setScreen] = useState({ name: route() });
  useEffect(() => {                                           // the phone's Back button walks back through screens
    const on = () => setScreen({ name: route() });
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
    if (name === "home") { history.pushState(null, "", location.pathname); setScreen({ name }); }
    else location.hash = `#/${name}`;
    window.scrollTo(0, 0);
  };

  if (needKey) return html`<${KeyScreen} done=${() => { setNeedKey(false); refresh(); }} />`;
  if (!lib) return html`<main><p class="muted center">${error || "Loading…"}</p></main>`;
  const props = { lib, go, act, say, refresh };
  return html`<main>
    ${error && html`<p class="banner">${error}</p>`}
    ${screen.name === "home" && html`<${Home} ...${props} />`}
    ${screen.name === "library" && html`<${Library} ...${props} />`}
    ${screen.name === "message" && html`<${Message} ...${props} />`}
    ${screen.name === "add" && html`<${Add} ...${props} />`}
    ${toast && html`<div class="toast">${toast}</div>`}
  </main>`;
}

function KeyScreen({ done }) {
  const [k, setK] = useState("");
  return html`<main><h1>pixowl</h1>
    <p>This panel is protected. Open the link you were given (it has a key in it), or paste the key here.</p>
    <input class="input" placeholder="key" value=${k} onInput=${(e) => setK(e.target.value)} />
    <button class="btn" disabled=${!k.trim()} onClick=${() => { api.setKey(k); done(); }}>Continue</button></main>`;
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

function Home({ lib, go }) {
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
  return html`<section>
    <h1>${pending ? "Getting it ready…" : "Showing now"}</h1>
    ${lib.paused && html`<p class="banner">pixowl is paused (someone is using the phone app). Changes wait until it's resumed.</p>`}
    ${!pending && !lib.connected && !lib.paused && html`<p class="banner">The panel isn't connected right now. Changes are saved and go up when it's back.</p>`}
    ${lib.power === "off" && html`<p class="banner">The lights are off. Showing something turns them back on.</p>`}
    <div class=${"center" + (pending ? " waiting" : "")}>${current ? html`<${Led} id=${current} size=${240} />`
      : html`<div class="ledbox big-empty"></div>`}</div>
    ${pending ? html`<p class="caption"><span class="spinner"></span>${readyText(lib)}</p>
        ${showing.length > 1 && html`<p class="muted center">Things that take turns are saved on the panel first.
          After that, picking them again is quick.</p>`}`
      : html`<p class="caption">${caption}</p>`}
    ${showing.length > 1 && html`<div class="row">${showing.map((id, i) =>
      html`<div class=${"mini" + (i === turn % showing.length ? " on" : "")}><${Led} id=${id} size=${48} /></div>`)}</div>`}
    <button class="btn" onClick=${() => go("library")}>Change what's showing</button>
    <div class="two">
      <button class="btn ghost" onClick=${() => go("message")}>Write a message</button>
      <button class="btn ghost" onClick=${() => go("add")}>Add a picture or emoji</button>
    </div>
  </section>`;
}

// ------------------------------------------------------------------ ② everything saved
const TABS = [["all", "All"], ["picture", "Pictures"], ["message", "Messages"], ["builtin", "Built-in"]];

function Library({ lib, go, act, say }) {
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
    if (await act(() => api.show(picks))) go("home");
    setBusy(false);
  };
  return html`<section class="has-bar">
    <header class="top"><button class="link" onClick=${() => go("home")}>‹ Back</button>
      <h1>Everything saved</h1>
      <button class="link" onClick=${() => setEditing(!editing)}>${editing ? "Done" : "Edit"}</button></header>
    <div class="tabs">${TABS.map(([k, label]) =>
      html`<button class=${tab === k ? "sel" : ""} onClick=${() => setTab(k)}>${label}</button>`)}</div>
    <div class="grid">
      ${!editing && (tab === "all" || tab === "picture") && html`<button class="add" onClick=${() => go("add")}>+ Picture<br />or emoji</button>`}
      ${!editing && (tab === "all" || tab === "message") && html`<button class="add" onClick=${() => go("message")}>+ Message</button>`}
      ${items.map((item) => {
        const n = picks.indexOf(item.id);
        return html`<div class=${"tile" + (n >= 0 ? " on" : "")} key=${item.id} onClick=${() => toggle(item.id)}>
          <${Led} id=${item.id} size=${0} />
          ${n >= 0 && html`<span class="tick">${n + 1}</span>`}
          ${editing && !item.builtin && html`<button class="del" aria-label=${"Delete " + item.name}
             onClick=${(e) => { e.stopPropagation(); del(item); }}>×</button>`}
          <div class="nm">${item.name}</div></div>`;
      })}
    </div>
    ${editing ? html`<p class="muted center">Tap × to delete something you added. Built-in things stay.</p>`
              : html`<div class="bar">
        <span>${picks.length === 0 ? "Tap things to pick them" : picks.length === 1 ? "1 picked: it shows on its own"
                : `${picks.length} picked: they take turns`}</span>
        <button class="btn small" disabled=${!picks.length || busy} onClick=${showPicks}>${busy ? "…" : "Show"}</button></div>`}
  </section>`;
}

// ------------------------------------------------------------------ ③ write a message
function Message({ go, act, say }) {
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
    if (ok) { if (!andShow) say("Saved."); go(andShow ? "home" : "library"); }
  };
  return html`<section>
    <header class="top"><button class="link" onClick=${() => go("home")}>‹ Back</button><h1>Write a message</h1><span></span></header>
    <textarea class="input" rows="2" maxlength="40" placeholder="HALF OFF RUGS" value=${text}
      onInput=${(e) => setText(e.target.value)}></textarea>
    <p class="muted right">${text.length}/40</p>
    <div class="center">${prev ? html`<${Led} src=${prev.url} size=${240} />` : html`<div class="ledbox big-empty"></div>`}</div>
    <p class="caption">${!prev ? "Type to see exactly what the panel will show"
      : prev.style === "scroll" && style === "fit" ? "Too long to sit still, so it will scroll"
      : "Exactly what the panel will show"}</p>
    <div class="opts">
      <div class="seg">${[["fit", "Sit still"], ["scroll", "Scroll"]].map(([k, l]) =>
        html`<button class=${style === k ? "sel" : ""} onClick=${() => setStyle(k)}>${l}</button>`)}</div>
      <div class="swatches">${COLOURS.map(([c, name]) => html`<button aria-label=${name} title=${name}
        class=${"sw" + (color === c ? " sel" : "") + (c === "rainbow" ? " rainbow" : "")}
        style=${c === "rainbow" ? {} : { background: "#" + c }} onClick=${() => setColor(c)}></button>`)}</div>
    </div>
    <button class="btn" disabled=${!text.trim() || busy} onClick=${() => save(true)}>Show now</button>
    <button class="btn ghost" disabled=${!text.trim() || busy} onClick=${() => save(false)}>Save for later</button>
  </section>`;
}

// ------------------------------------------------------------------ ④ add a picture or emoji
function Add({ go, act, say }) {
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
    if (ok) { if (!andShow) say("Saved."); go(andShow ? "home" : "library"); }
  };
  const back = () => (step === 1 ? go("home") : setStep(step - 1));
  return html`<section>
    <header class="top"><button class="link" onClick=${back}>‹ Back</button>
      <h1>${["", "Add a picture", "Frame it", "Clean it up", "Save it"][step]}</h1><span class="muted">${step} of 4</span></header>

    ${step === 1 && html`
      <ul class="tips">
        <li><b>One thing, big.</b> A logo, an icon, a face. Busy photos turn to mush on 32×32 lights.</li>
        <li><b>Bright colours on a plain background.</b> You can black out the background in a moment.</li>
        <li><b>Short GIFs</b> loop nicely. Pixel art looks best of all.</li>
      </ul>
      <label class="btn">${busy ? "Opening…" : "Choose a photo or GIF"}
        <input type="file" accept="image/*" hidden onChange=${pickFile} /></label>
      <h2>…or an emoji</h2>
      <div class="emoji">${EMOJI.map((e) => html`<button onClick=${() => start(emojiSource(e))}>${e}</button>`)}</div>
      <div class="emoji-own">
        <input class="input" placeholder="or type any emoji" value=${custom} maxlength="16"
          onInput=${(e) => setCustom(e.target.value)} />
        <button class="btn small" disabled=${!custom.trim()} onClick=${() => start(emojiSource(custom.trim()))}>Use it</button>
      </div>`}

    ${step === 2 && src && html`
      <${Cropper} src=${src} crop=${crop} setCrop=${setCrop} />
      <p class="caption">Drag to move · pinch or slide to zoom</p>
      <input type="range" class="zoom" min=${Math.log(MIN_ZOOM(src.w, src.h))} max=${Math.log(6)} step="0.01"
        value=${Math.log(crop.zoom)} onInput=${(e) => setCrop({ ...crop, zoom: Math.exp(+e.target.value) })} />
      <p class="caption">On the lights:</p>
      <div class="center"><${LedFrames} frames=${[firstFrame32(src, crop, opts)]} delays=${[1000]} size=${120} /></div>
      <button class="btn" onClick=${() => setStep(3)}>Next</button>`}

    ${step === 3 && out && html`
      <div class="center"><${LedFrames} frames=${out.frames} delays=${out.delays} size=${200} /></div>
      <label class="toggle"><span>Black out the background</span>
        <input type="checkbox" checked=${opts.knockout} onChange=${(e) => setOpts({ ...opts, knockout: e.target.checked })} /></label>
      <label class="toggle"><span>Bolder colours</span>
        <input type="checkbox" checked=${opts.boost} onChange=${(e) => setOpts({ ...opts, boost: e.target.checked })} /></label>
      ${src.frames.length > 1 && html`<div class="toggle"><span>Speed</span><div class="seg">
        ${[[0.5, "Slower"], [1, "Normal"], [2, "Faster"]].map(([k, l]) =>
          html`<button class=${opts.speed === k ? "sel" : ""} onClick=${() => setOpts({ ...opts, speed: k })}>${l}</button>`)}</div></div>`}
      <button class="btn" onClick=${() => setStep(4)}>Next</button>`}

    ${step === 4 && out && html`
      <div class="center"><${LedFrames} frames=${out.frames} delays=${out.delays} size=${240} /></div>
      <input class="input" maxlength="40" placeholder="Name it" value=${name} onInput=${(e) => setName(e.target.value)} />
      <button class="btn" disabled=${busy} onClick=${() => save(true)}>${busy ? "Saving…" : "Save and show now"}</button>
      <button class="btn ghost" disabled=${busy} onClick=${() => save(false)}>Just save</button>`}
  </section>`;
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
  return html`<div class="center"><canvas class="cropper" width=${BOX * 2} height=${BOX * 2} ref=${ref}
    style=${{ width: BOX, height: BOX }} onPointerDown=${down} onPointerMove=${move} onPointerUp=${up}
    onPointerCancel=${up}></canvas></div>`;
}

api.takeKeyFromLink();
render(html`<${App} />`, document.getElementById("app"));
