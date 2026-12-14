import { test } from "node:test";
import assert from "node:assert/strict";

const store = new Map();
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
globalThis.location = { origin: "http://pixowl.local", pathname: "/", hash: "" };
const { shareLink, setKey } = await import("../../pixowl/web/app/api.js");

test("the share link is this address with the key in it", () => {
  setKey("abc 123");
  assert.deepEqual(shareLink(), { key: "abc 123", link: "http://pixowl.local/#key=abc%20123" });
});

test("with no key the link is just the address", () => {
  store.clear();
  assert.deepEqual(shareLink(), { key: "", link: "http://pixowl.local/" });
});
