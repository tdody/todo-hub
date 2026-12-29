import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { ACTION_TEXT, cardText } from "../src/explain-text.ts";

test("a card says why it is here, and what the sweep noticed", () => {
  const card = { signal: "ask", kind: "task", linked: false, handled: false } as const;
  assert.equal(cardText(card), "Somebody asks you to do this. It is not in Linear until you approve it.");
  assert.match(cardText({ ...card, linked: true }), /looks like an issue that you have/);
  assert.match(cardText({ ...card, handled: true }), /looks done already/);
  assert.match(cardText({ ...card, signal: "stale_close", kind: "stale" }), /14 days or more\.$/);
});

test("each explained action is on a button", () => {
  const code = readFileSync(new URL("../src/main.ts", import.meta.url), "utf8") + readFileSync(new URL("../src/start.ts", import.meta.url), "utf8");
  for (const action of Object.keys(ACTION_TEXT)) assert.ok(code.includes(`"${action}"`), action);
});
