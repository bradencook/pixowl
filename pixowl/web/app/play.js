// The Play screen: snake on the panel, steered from this page. Arrow keys or WASD on a computer,
// swipes on a phone. The game runs here, but it's only shown on the panel (snake.js PanelLink): this
// page keeps the score and stays out of the way, so everyone looks at the panel.
import { html, useState, useEffect, useRef } from "./vendor/preact-htm.js";
import * as api from "./api.js";
import { Snake, renderGame, PanelLink, Swipe, keyAction } from "./snake.js";

const BEST_KEY = "pixowl-snake-best";
const IDLE_MS = 60_000;                // nobody moving for this long: give the panel back
// Players steer by the panel, which runs ≈ 40 ms behind the game. So just before a crash the snake
// waits this long for a turn: one that was in time by what the player saw still counts.
const GRACE_MS = 100;
const owner = `snake-${Math.random().toString(36).slice(2, 8)}`;      // one per open page
const touch = () => matchMedia("(pointer: coarse)").matches;

const loadBest = () => { try { return +localStorage.getItem(BEST_KEY) || 0; } catch { return 0; } };
const saveBest = (n) => { try { localStorage.setItem(BEST_KEY, n); } catch {} };

function busyText(e) {
  if (/being drawn by/.test(e.message)) return "Someone else is playing right now. Try again when they're done.";
  if (e.message === "paused") return "pixowl is paused, so the panel can't be used right now.";
  return e.message;
}

export function Play({ say, refresh }) {
  // idle → drawing (the panel catches up) → ready → playing ⇄ paused → over → drawing …
  const [phase, setPhaseState] = useState("idle");
  const [score, setScore] = useState(0);
  const [best, setBest] = useState(loadBest);
  const [record, setRecord] = useState(false);               // this game beat the best one
  const s = useRef(null);
  if (!s.current) s.current = { phase: "idle", game: new Snake(), best: loadBest(), link: null, timer: 0, due: 0, saving: false, swipe: new Swipe() };
  const g = s.current;
  const setPhase = (p) => { g.phase = p; setPhaseState(p); };

  const draw = () => {
    if (g.link) g.link.want = renderGame(g.game);
    setScore(g.game.score);
  };

  // ---------------------------------------------------------------- the session
  const quit = async (why) => {
    clearTimeout(g.timer);
    const link = g.link;
    g.link = null;
    setPhase("idle");
    if (why) say(why);
    if (link) { await link.stop(); refresh(); }
  };
  const board = async (link) => {                              // a fresh board, once the panel shows it
    g.game = new Snake();
    setRecord(false);
    setPhase("drawing");
    draw();
    if (await link.caughtUp() && g.link === link) setPhase("ready");
  };
  const start = async () => {
    if (g.link) return;
    if (document.activeElement) document.activeElement.blur(); // keys steer; they don't press the button again
    const link = g.link = new PanelLink(api.livePanel(owner), { onLost: (e) => { if (g.link === link) quit(busyText(e)); } });
    setPhase("drawing");
    try {
      if (!await link.start() || g.link !== link) return;
    } catch (e) {
      if (g.link === link) { g.link = null; setPhase("idle"); say(busyText(e)); }
      return;
    }
    refresh();
    board(link);
  };

  // ---------------------------------------------------------------- the game
  const tick = () => {
    if (!g.saving && g.game.wouldDie()) {
      g.saving = true;
      g.timer = setTimeout(tick, GRACE_MS);
      return;
    }
    if (g.saving) { g.saving = false; g.due = performance.now(); }        // the next move keeps its full time
    g.game.step();
    if (g.game.score > g.best) { g.best = g.game.score; setBest(g.best); saveBest(g.best); setRecord(true); }
    draw();
    if (!g.game.alive) return setPhase("over");
    g.due = Math.max(g.due + 1000 / g.game.speed, performance.now());     // steady, but never a burst after a stall
    g.timer = setTimeout(tick, g.due - performance.now());
  };
  const run = () => {
    setPhase("playing");
    g.saving = false;
    g.due = performance.now() + 1000 / g.game.speed;
    clearTimeout(g.timer);
    g.timer = setTimeout(tick, 1000 / g.game.speed);
  };
  const pause = () => { if (g.phase === "playing") { clearTimeout(g.timer); setPhase("paused"); } };
  const act = (a) => {
    if (a === "pause") return g.phase === "playing" ? pause() : g.phase === "paused" ? run() : undefined;
    if (a === "go") {
      if (g.phase === "over") return board(g.link);
      if (g.phase === "ready" || g.phase === "paused") return run();
      return;
    }
    if (!["ready", "playing", "paused"].includes(g.phase)) return;
    if (g.saving && g.phase === "playing") {
      if (g.game.save(a)) { clearTimeout(g.timer); tick(); }
      return;
    }
    g.game.turn(a);
    if (g.phase !== "playing") run();                          // the first move starts it, or carries on
  };

  useEffect(() => {
    const key = (e) => {
      if (g.phase === "idle" || e.target.closest?.("textarea, input:not([type=range]):not([type=checkbox])")) return;
      const a = keyAction(e);
      if (!a) return;
      e.preventDefault();                                      // no page scrolling, no slider moving
      if (!e.repeat) act(a);
    };
    const hidden = () => { if (document.hidden) pause(); };
    const leaving = () => {
      const link = g.link;
      g.link = null;
      if (link) link.abandon();
      quit();
    };
    addEventListener("keydown", key);
    document.addEventListener("visibilitychange", hidden);
    addEventListener("pagehide", leaving);
    return () => {
      removeEventListener("keydown", key);
      document.removeEventListener("visibilitychange", hidden);
      removeEventListener("pagehide", leaving);
      quit();
    };
  }, []);
  useEffect(() => {
    if (!["ready", "paused", "over"].includes(phase)) return;
    const t = setTimeout(() => quit("Nobody was playing, so the panel went back to normal."), IDLE_MS);
    return () => clearTimeout(t);
  }, [phase]);

  // ---------------------------------------------------------------- the screen
  const down = (e) => {
    if (g.phase === "idle" || e.target.closest("button")) return;
    e.currentTarget.setPointerCapture(e.pointerId);            // keep steering if the finger leaves the card
    g.swipe.down(e.clientX, e.clientY);
  };
  const move = (e) => { const d = g.swipe.move(e.clientX, e.clientY); if (d) act(d); };
  const up = () => g.swipe.up();
  // iPhones go "back" on a swipe from the screen's edge: not in the middle of a game
  const keepTouch = (e) => { if (g.phase !== "idle" && e.cancelable && !e.target.closest("button")) e.preventDefault(); };
  const finger = touch();
  if (phase === "idle") return html`<div class="card bg-base-100 shadow-sm"><div class="card-body items-center gap-5 py-10 text-center">
    <h1 class="text-3xl font-bold">Snake</h1>
    <p class="max-w-sm text-base-content/70">The game is on the panel. ${finger ? "Your phone is the controller: swipe to steer."
      : "Steer from here with the arrow keys or WASD."}</p>
    <button class="btn btn-primary btn-lg w-full max-w-sm" onClick=${start}>Play</button>
    <p class="text-base-content/70">Best score <b class="text-base-content">${best}</b></p></div></div>`;

  const [title, hint] = {
    drawing: ["Getting ready…", "Look at the panel"],
    ready: [finger ? "Swipe to start" : "Press an arrow key to start", "Look at the panel"],
    playing: ["", finger ? "Swipe anywhere to steer" : "Arrow keys or WASD steer, Space pauses"],
    paused: ["Paused", finger ? "Swipe to carry on" : "Press an arrow key to carry on"],
    over: [record ? "New best score!" : "Game over", finger ? "" : "Press Enter to play again"],
  }[phase];
  // phones: the whole screen is the controller. Computers: a card, since the keys do the steering.
  return html`<div class=${"game-on flex flex-col items-center justify-between gap-6 bg-base-100 p-6 text-center " +
      (finger ? "game-full fixed inset-0 z-50" : "card min-h-112 shadow-sm")}
    onPointerDown=${down} onPointerMove=${move} onPointerUp=${up} onPointerCancel=${up} onTouchStart=${keepTouch}>
    <p class="text-base-content/60">Best <b class="tabular-nums">${best}</b></p>
    <div class="space-y-3">
      <p class="text-9xl font-bold tabular-nums" aria-label=${"Score " + score}>${score}</p>
      <div aria-live="polite"><p class="min-h-8 text-2xl font-bold">${title}</p>
        <p class="min-h-6 text-base-content/60">${hint}</p></div>
    </div>
    <div class="grid w-full max-w-md grid-cols-2 gap-3">
      ${phase === "over" ? html`<button class="btn btn-primary btn-lg" onClick=${() => act("go")}>Play again</button>`
        : html`<button class="btn btn-lg" disabled=${phase !== "playing" && phase !== "paused"} onClick=${() => act("pause")}>
          ${phase === "paused" ? "Carry on" : "Pause"}</button>`}
      <button class="btn btn-lg" onClick=${() => quit()}>Stop</button></div>
  </div>`;
}
