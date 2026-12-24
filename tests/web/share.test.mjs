import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.location = { origin: "http://pixowl.local", pathname: "/", hash: "" };
const { shareLink, previewUrl } = await import("../../pixowl/web/app/api.js");

test("the share link is just this address", () => {
  assert.equal(shareLink(), "http://pixowl.local/");
});

test("previews are plain addresses; only the clock's changes with the minute", () => {
  assert.equal(previewUrl("3f9a1c0b2d4e"), "/v1/library/3f9a1c0b2d4e/preview");
  assert.match(previewUrl("b-clock"), /^\/v1\/library\/b-clock\/preview\?m=\d+$/);
});
