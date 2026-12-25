import assert from "node:assert/strict";
import test from "node:test";
import { keyEvent } from "../src/usage.ts";

const press = (page: string, key: string, held: Partial<Record<"shiftKey" | "metaKey" | "ctrlKey", boolean>> = {}) =>
  keyEvent(page, { key, shiftKey: false, metaKey: false, ctrlKey: false, ...held });

test("a key counts for the page it acts on, else for every page", () => {
  assert.equal(press("inbox", "d"), "key_inbox_drop");
  assert.equal(press("today", "d"), "key_today_date");
  assert.equal(press("internal", "d"), "key_list_display");
  assert.equal(press("settings", "d"), undefined);
  assert.equal(press("settings", "t"), "key_theme");
});

test("o counts in each reading pane", () => {
  assert.equal(press("today", "o"), "key_today_open");
  for (const page of ["client", "internal", "calendar"]) assert.equal(press(page, "o"), "key_pane_open");
});

test("the modifiers, the digits and Caps Lock choose the event as the keys do", () => {
  assert.equal(press("pulls", "4"), "key_pulls_view");
  assert.equal(press("pulls", "4", { metaKey: true }), "key_tab");
  assert.equal(press("today", "0", { metaKey: true }), "key_zoom");
  assert.equal(press("inbox", "Enter", { ctrlKey: true }), "key_inbox_approve");
  assert.equal(press("client", "S", { shiftKey: true }), "key_pane_sub_issue");
  assert.equal(press("client", "S"), undefined);
  assert.equal(press("client", "ArrowUp"), "key_list_move");
});
