// Snake for the web app: the rules, the drawing, and keeping the panel in step with the game.
// No DOM here, so Node can test it (tests/web/snake.test.mjs). The screen itself is play.js.
// Same rules as the terminal game in addons/snake, but the field is the whole panel: the scores are
// on the page, because drawing them on the panel held up the snake.

export const FIELD_W = 32, FIELD_H = 32;
export const START_SPEED = 6, SPEED_STEP = 0.25, MAX_SPEED = 8;    // moves/s; the panel takes ≈ 33 pixels/s
const DIRS = { up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0] };
const same = (a, b) => !!a && !!b && a[0] === b[0] && a[1] === b[1];

export class Snake {
  constructor(random = Math.random) {
    const mid = Math.floor(FIELD_H / 2);
    this.random = random;
    this.body = [[4, mid], [5, mid], [6, mid]];                // tail … head
    this.dir = "right";
    this.turns = [];
    this.score = 0;
    this.alive = true;
    this.food = this.placeFood();
  }
  get head() { return this.body[this.body.length - 1]; }
  get speed() { return Math.min(MAX_SPEED, START_SPEED + SPEED_STEP * this.score); }

  // Queue a turn (up to two, so a quick U-turn works). Reversing is ignored.
  turn(d) {
    if (!DIRS[d] || this.turns.length >= 2) return;
    const last = this.turns.length ? this.turns[this.turns.length - 1] : this.dir;
    const [dx, dy] = DIRS[d], [lx, ly] = DIRS[last];
    if (d !== last && !(dx === -lx && dy === -ly)) this.turns.push(d);
  }
  // What the next step runs into, without taking it.
  ahead() {
    const [dx, dy] = DIRS[this.turns.length ? this.turns[0] : this.dir];
    const next = [this.head[0] + dx, this.head[1] + dy], grow = same(next, this.food);
    const blocking = grow ? this.body : this.body.slice(1);    // the tail moves out of the way
    const crash = next[0] < 0 || next[1] < 0 || next[0] >= FIELD_W || next[1] >= FIELD_H
      || blocking.some((p) => same(p, next));
    return { next, grow, crash };
  }
  wouldDie() { return this.ahead().crash; }
  // A last-moment turn instead of the queued ones, if it avoids the crash.
  save(d) {
    const was = this.turns;
    this.turns = [];
    this.turn(d);
    if (!this.wouldDie()) return true;
    this.turns = was;
    return false;
  }
  step() {
    if (!this.alive) return;
    const { next, grow, crash } = this.ahead();
    if (this.turns.length) this.dir = this.turns.shift();
    if (crash) { this.alive = false; return; }
    this.body.push(next);
    if (grow) { this.score++; this.food = this.placeFood(); } else this.body.shift();
  }
  placeFood() {
    const taken = new Set(this.body.map(([x, y]) => y * FIELD_W + x)), free = [];
    for (let i = 0; i < FIELD_W * FIELD_H; i++) if (!taken.has(i)) free.push(i);
    if (!free.length) return null;
    const i = free[Math.floor(this.random() * free.length)];
    return [i % FIELD_W, Math.floor(i / FIELD_W)];
  }
}

// ------------------------------------------------------------------ drawing
// The snake is one colour, head included: a move is then two dots (new head on, tail off), not three.
const BODY = "28e678", FOOD = "ff3030", DEAD = "c02020", OFF = "000000";

// Every lit panel pixel (y * 32 + x) → its colour, the head first so it's drawn first.
export function renderGame(game) {
  const px = new Map(), at = ([x, y]) => y * 32 + x;
  for (let i = game.body.length - 1; i >= 0; i--) px.set(at(game.body[i]), game.alive ? BODY : DEAD);
  if (game.food) px.set(at(game.food), FOOD);
  return px;
}

// Remembers what the panel shows and hands out the differences: dots to light, then dots to turn off.
export class Painter {
  constructor() { this.sent = new Map(); }
  batch(want, max) {
    const changes = [];
    for (const [k, c] of want) if (this.sent.get(k) !== c) changes.push([k, c]);
    for (const k of this.sent.keys()) if (!want.has(k)) changes.push([k, OFF]);
    return changes.slice(0, max).map(([k, c]) => [k % 32, Math.floor(k / 32), c]);
  }
  sentOk(batch) { for (const [x, y, c] of batch) c === OFF ? this.sent.delete(y * 32 + x) : this.sent.set(y * 32 + x, c); }
  unsure(batch) { for (const [x, y] of batch) this.sent.set(y * 32 + x, "?"); }     // send these again
}

// ------------------------------------------------------------------ the panel
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const BATCH = 8;      // ≈ 1/4 s of drawing at most, so a request never holds up the newest move for long

// Keeps the panel showing `want`, one small request at a time. The game never waits for it: if the
// Wi-Fi is slow, the panel skips to the newest picture. `api` has start(), pixels(batch), stop().
export class PanelLink {
  constructor(api, { retry = 700, keepalive = 2000, onLost = () => {} } = {}) {
    Object.assign(this, { api, retry, keepalive, onLost });
    this.picture = new Map();
    this.painter = new Painter();
    this.on = false;
    this.waiting = [];
  }
  get want() { return this.picture; }
  set want(px) { this.picture = px; this.nudge(); }            // goes out right away, no polling
  nudge() { if (this.wake) this.wake(); }
  rest(ms) {
    return new Promise((r) => {
      const t = setTimeout(r, ms);
      this.wake = () => { clearTimeout(t); r(); };
    });
  }
  // Takes the panel. False if stop() was called before it answered.
  async start() {
    await this.api.start();
    if (this.closed) { await this.release(); return false; }
    this.painter = new Painter();
    this.on = true;
    this.loop = this.run();
    return true;
  }
  // Resolves true once the panel shows `want` (false if the session ended first).
  caughtUp() {
    if (!this.on) return Promise.resolve(false);
    return new Promise((r) => { this.waiting.push(r); this.nudge(); });
  }
  settle(ok) { this.waiting.splice(0).forEach((r) => r(ok)); }
  async run() {
    let last = Date.now(), restart = false;
    while (this.on) {
      try {
        if (restart) {
          await this.api.start();
          this.painter = new Painter();
          restart = false;
        }
        const batch = this.painter.batch(this.want, BATCH);
        if (!batch.length) this.settle(true);
        if (batch.length || Date.now() - last >= this.keepalive) {
          try {
            await this.api.pixels(batch);
            this.painter.sentOk(batch);
          } catch (e) {
            this.painter.unsure(batch);
            throw e;
          }
          last = Date.now();
        } else await this.rest(this.keepalive - (Date.now() - last));
      } catch (e) {
        if (!this.on) break;
        if (e.status === 409) {                                // someone else has the panel, or pixowl is paused
          this.on = false;
          this.settle(false);
          this.onLost(e);
          return;
        }
        if (e.status) restart = true;                          // the session lapsed, or the panel dropped off
        await sleep(this.retry);
      }
    }
  }
  // Hand the panel back.
  async stop() {
    this.closed = true;
    if (!this.on) return;
    this.on = false;
    this.settle(false);
    this.nudge();
    await this.loop;
    await this.release();
  }
  // The page is closing: say so right away, there's no time to finish what's being sent.
  abandon() {
    this.closed = true;
    this.on = false;
    this.settle(false);
    this.nudge();
    return this.release();
  }
  async release() { try { await this.api.stop(); } catch {} }  // it ends by itself after 10 s anyway
}

// ------------------------------------------------------------------ controls
// Turns come as soon as the finger has moved far enough, without waiting for it to lift.
export class Swipe {
  constructor(min = 18) { this.min = min; this.from = null; }
  down(x, y) { this.from = [x, y]; }
  up() { this.from = null; }
  move(x, y) {
    if (!this.from) return null;
    const dx = x - this.from[0], dy = y - this.from[1];
    if (Math.max(Math.abs(dx), Math.abs(dy)) < this.min) return null;
    this.from = [x, y];
    return Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left") : (dy > 0 ? "down" : "up");
  }
}

const KEYS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right",
               KeyW: "up", KeyS: "down", KeyA: "left", KeyD: "right",
               Space: "pause", KeyP: "pause", Enter: "go", KeyR: "go" };
// By key position, so WASD works on any keyboard layout. Shortcuts like Cmd-R are left alone.
export const keyAction = (e) => (e.metaKey || e.ctrlKey || e.altKey ? null : KEYS[e.code] || null);
