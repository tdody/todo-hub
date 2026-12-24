import { test } from "node:test";
import assert from "node:assert/strict";
import { blockerText, rememberBlocked } from "../src/blockers.ts";

const by = (...ids: string[]) => ids.map((identifier) => ({ identifier, title: `About ${identifier}` }));

test("the chip names the first open blocker and counts the others", () => {
  assert.equal(blockerText(by("ENG-123"), true), "Blocked by ENG-123");
  assert.equal(blockerText(by("ENG-123", "OPS-4", "OPS-5"), true), "Blocked by ENG-123 +2");
  assert.equal(blockerText(undefined, true), "Unblocked");
  assert.equal(blockerText(undefined, false), "");
});

test("a blocked issue is remembered after its last blocker closes, until it leaves your open issues", () => {
  const mine = [{ id: "a" }, { id: "b" }, { id: "c" }];
  const first = rememberBlocked(new Set(), { a: by("ENG-1"), b: by("ENG-2"), gone: by("ENG-3") }, mine);
  assert.deepEqual([...first], ["a", "b"]);
  assert.deepEqual([...rememberBlocked(first, { b: by("ENG-2") }, mine)], ["a", "b"]);
  assert.deepEqual([...rememberBlocked(first, {}, [{ id: "b" }])], ["b"]);
});
