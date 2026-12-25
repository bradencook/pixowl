import { test } from "node:test";
import assert from "node:assert/strict";
import { Snake, FIELD_W, FIELD_H, MAX_SPEED, renderGame, Painter, PanelLink, Swipe, keyAction }
  from "../../pixowl/web/app/snake.js";

const game = () => new Snake(() => 0.37);

// ------------------------------------------------------------------ rules (as in addons/snake)
test("the snake moves and can't reverse into itself", () => {
  const g = game(), [x, y] = g.head;
  g.turn("left"); g.step();
  assert.deepEqual(g.head, [x + 1, y]);
  g.turn("up"); g.step();
  assert.deepEqual(g.head, [x + 1, y - 1]);
});

test("two quick turns both count", () => {
  const g = game(), [x, y] = g.head;
  g.turn("up"); g.turn("left"); g.step(); g.step();
  assert.deepEqual(g.head, [x - 1, y - 1]);
});

test("eating grows, scores and speeds up, to a limit the panel can follow", () => {
  const g = game(), n = g.body.length, was = g.speed;
  g.food = [g.head[0] + 1, g.head[1]];
  g.step();
  assert.equal(g.score, 1);
  assert.equal(g.body.length, n + 1);
  assert.ok(g.speed > was);
  assert.ok(!g.body.some(([x, y]) => x === g.food[0] && y === g.food[1]), "new food lands off the snake");
  g.score = 500;
  assert.equal(g.speed, MAX_SPEED);
});

test("walls and its own body end the game; following the tail doesn't", () => {
  const g = game();
  for (let i = 0; i < FIELD_W && g.alive; i++) g.step();
  assert.ok(!g.alive);
  assert.equal(g.head[0], FIELD_W - 1);
  const h = game(), y = h.head[1];
  h.food = [0, 0];
  h.body = [2, 3, 4, 5, 6, 7].map((x) => [x, y]);
  h.turn("down"); h.step(); h.turn("left"); h.step(); h.turn("up"); h.step();
  assert.ok(!h.alive);
  const t = game();
  t.food = [0, 0];
  t.body = [[5, 6], [5, 5], [6, 5], [6, 6]];                   // a 2x2 ring: the tail moves out of the way
  t.dir = "down";
  t.turn("left"); t.step();
  assert.ok(t.alive);
});

test("a move that would crash is known beforehand, and a late turn can still save it", () => {
  const g = game();
  g.food = [0, 0];
  while (g.head[0] < FIELD_W - 1) { assert.ok(!g.wouldDie()); g.step(); }
  const at = g.head;
  assert.ok(g.wouldDie());
  assert.deepEqual(g.head, at, "looking ahead moves nothing");
  assert.ok(!g.save("right") && !g.save("left"), "straight on and backwards don't help");
  assert.ok(g.save("up"));
  g.step();
  assert.ok(g.alive);
  assert.deepEqual(g.head, [at[0], at[1] - 1]);
});

test("a late turn replaces a queued one that would crash; a useless one changes nothing", () => {
  const g = game();
  g.food = [0, 31];
  g.body = [[3, 0], [4, 0], [5, 0]];
  g.turn("up");                                                // into the top wall
  assert.ok(g.wouldDie());
  assert.ok(!g.save("up"));
  assert.deepEqual(g.turns, ["up"]);
  assert.ok(g.save("down"));
  g.step();
  assert.deepEqual(g.head, [5, 1]);
});

// ------------------------------------------------------------------ drawing
test("the field is the whole panel, with only the snake and the food on it", () => {
  const g = game(), px = renderGame(g);
  assert.equal(FIELD_W * FIELD_H, 1024);
  assert.equal(px.size, g.body.length + 1);
  assert.ok(px.has(g.head[1] * 32 + g.head[0]) && px.has(g.food[1] * 32 + g.food[0]));
  for (const c of px.values()) assert.match(c, /^[0-9a-f]{6}$/);
});

test("a move costs the panel two dots, the head first; so does eating", () => {
  const g = game(), p = new Painter();
  g.food = [20, 20];
  p.sentOk(p.batch(renderGame(g), 99));
  const [tx, ty] = g.body[0];
  g.step();
  const b = p.batch(renderGame(g), 99);
  assert.deepEqual(b.map(([x, y]) => [x, y]), [g.head, [tx, ty]]);
  assert.equal(b[1][2], "000000");
  p.sentOk(b);
  g.food = [g.head[0] + 1, g.head[1]];
  p.sentOk(p.batch(renderGame(g), 99));
  g.step();
  assert.equal(g.score, 1);
  assert.equal(p.batch(renderGame(g), 99).length, 2);          // head over the food, new food
});

test("the painter sends only what changed, a few at a time", () => {
  const p = new Painter();
  const want = new Map([[645, "28e678"], [646, "28e678"], [0, "ff3030"]]);
  let b = p.batch(want, 2);
  assert.deepEqual(b, [[5, 20, "28e678"], [6, 20, "28e678"]]);
  p.sentOk(b);
  b = p.batch(want, 2);
  assert.deepEqual(b, [[0, 0, "ff3030"]]);
  p.sentOk(b);
  assert.deepEqual(p.batch(want, 2), []);
  want.delete(645);
  assert.deepEqual(p.batch(want, 9), [[5, 20, "000000"]]);
});

test("a batch that may not have arrived is sent again, including dots turned off", () => {
  const p = new Painter(), want = new Map([[645, "28e678"]]);
  p.sentOk(p.batch(want, 9));
  want.delete(645);
  p.unsure(p.batch(want, 9));
  assert.deepEqual(p.batch(want, 9), [[5, 20, "000000"]]);
});

// ------------------------------------------------------------------ the panel link
class FakePanel {
  constructor() { this.log = []; this.canvas = new Map(); this.live = false; this.fail = []; }
  async start() { this.log.push("start"); this.maybeFail(); this.live = true; this.canvas.clear(); }
  async pixels(b) {
    this.log.push("pixels");
    this.maybeFail();
    if (!this.live) throw Object.assign(new Error("no live session; start one first"), { status: 400 });
    for (const [x, y, c] of b) c === "000000" ? this.canvas.delete(y * 32 + x) : this.canvas.set(y * 32 + x, c);
  }
  async stop() { this.log.push("stop"); this.live = false; }
  maybeFail() { const e = this.fail.shift(); if (e) throw e; }
}
const sameAs = (panel, want) => assert.deepEqual([...panel.canvas].sort(), [...want].sort());
const until = async (ok) => { for (let i = 0; i < 500 && !ok(); i++) await new Promise((r) => setTimeout(r, 2)); assert.ok(ok()); };

test("the panel ends up matching the game, and is handed back once", async () => {
  const panel = new FakePanel(), link = new PanelLink(panel), g = game();
  link.want = renderGame(g);
  await link.start();
  await link.caughtUp();
  sameAs(panel, link.want);
  g.step(); link.want = renderGame(g);
  await link.caughtUp();
  sameAs(panel, link.want);
  await link.stop(); await link.stop();
  assert.equal(panel.log.filter((x) => x === "stop").length, 1);
  assert.equal(panel.log.at(-1), "stop");
});

test("if the session lapsed (phone locked), it starts again and redraws everything", async () => {
  const panel = new FakePanel(), link = new PanelLink(panel), g = game();
  link.want = renderGame(g);
  await link.start();
  await link.caughtUp();
  panel.live = false; panel.canvas.clear();
  g.step(); link.want = renderGame(g);
  await until(() => panel.canvas.size === link.want.size);
  sameAs(panel, link.want);
  await link.stop();
});

test("a dropped request is retried; losing the panel to someone else ends it", async () => {
  const panel = new FakePanel(), ended = [];
  const link = new PanelLink(panel, { retry: 1, onLost: (e) => ended.push(e.status) }), g = game();
  link.want = renderGame(g);
  await link.start();
  await link.caughtUp();
  panel.fail = [new Error("Wi-Fi hiccup")];
  g.step(); link.want = renderGame(g);
  await until(() => link.painter.batch(link.want, 1).length === 0);
  sameAs(panel, link.want);
  panel.fail = [Object.assign(new Error("busy"), { status: 409 })];
  g.step(); link.want = renderGame(g);
  await until(() => ended.length === 1);
  assert.deepEqual(ended, [409]);
  await link.stop();
  assert.ok(!panel.log.includes("stop"), "the panel isn't ours to hand back any more");
});

test("leaving before the panel answered still hands it back", async () => {
  const panel = new FakePanel(), link = new PanelLink(panel);
  const starting = link.start();
  await link.stop();
  assert.equal(await starting, false);
  assert.equal(panel.live, false);
  assert.deepEqual(panel.log, ["start", "stop"]);
});

test("closing the page hands the panel back at once, even with a request on its way", async () => {
  const panel = new FakePanel(), link = new PanelLink(panel);
  link.want = new Map([[5, "ff0000"]]);
  await link.start();
  panel.pixels = () => new Promise(() => {});                  // never answers
  link.want = new Map([[6, "ff0000"]]);
  await new Promise((r) => setTimeout(r, 5));
  link.abandon();
  assert.equal(panel.log.at(-1), "stop");
});

test("a new picture goes out at once, not at the next poll", async () => {
  const panel = new FakePanel(), link = new PanelLink(panel, { keepalive: 60_000 });
  await link.start();
  await link.caughtUp();
  link.want = new Map([[5, "ff0000"]]);
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(panel.canvas.get(5), "ff0000");
  await link.stop();                                            // and stopping doesn't wait either
  assert.equal(panel.log.at(-1), "stop");
});

test("quiet games keep the session alive", async () => {
  const panel = new FakePanel(), link = new PanelLink(panel, { keepalive: 5 });
  link.want = new Map();
  await link.start();
  await until(() => panel.log.filter((x) => x === "pixels").length >= 2);
  await link.stop();
});

// ------------------------------------------------------------------ controls
test("a swipe turns as soon as it's long enough, and can keep turning without lifting", () => {
  const s = new Swipe(20);
  s.down(100, 100);
  assert.equal(s.move(110, 104), null);
  assert.equal(s.move(125, 106), "right");
  assert.equal(s.move(127, 90), null);
  assert.equal(s.move(128, 80), "up");
  s.up();
  assert.equal(s.move(300, 300), null);
});

test("keys: arrows and WASD steer, in either case and any layout; others are left alone", () => {
  assert.equal(keyAction({ key: "ArrowUp", code: "ArrowUp" }), "up");
  assert.equal(keyAction({ key: "A", code: "KeyA" }), "left");
  assert.equal(keyAction({ key: "ы", code: "KeyS" }), "down");
  assert.equal(keyAction({ key: " ", code: "Space" }), "pause");
  assert.equal(keyAction({ key: "p", code: "KeyP" }), "pause");
  assert.equal(keyAction({ key: "Enter", code: "Enter" }), "go");
  assert.equal(keyAction({ key: "x", code: "KeyX" }), null);
  assert.equal(keyAction({ key: "r", code: "KeyR", metaKey: true }), null, "Cmd-R still reloads");
});
