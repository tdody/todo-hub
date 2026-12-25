import assert from "node:assert/strict";
import test from "node:test";
import { keyEvent } from "../src/usage.ts";

const press = (page: string, key: string, held: Partial<Record<"shiftKey" | "metaKey" | "ctrlKey", boolean>> = {}) =>
  keyEvent(page, { key, shiftKey: false, metaKey: false, ctrlKey: false, ...held });

test("a key counts for the page it acts on, else for every page", () => {
  assert.equal(press("inbox", "d"), "key_inbox_drop");
  assert.equal(press("internal", "g"), "key_list_display");
  assert.equal(press("inbox", "n"), "key_inbox_copy");
  assert.equal(press("settings", "d"), undefined);
  assert.equal(press("settings", "t"), "key_theme");
});

test("a key that changes something has one meaning", () => {
  const pages = ["inbox", "today", "client", "internal", "calendar", "pulls", "insights"];
  const meanings = (key: string, shiftKey = false) => [...new Set(pages.map((p) => press(p, key, { shiftKey })).filter(Boolean))];
  assert.deepEqual(meanings("d"), ["key_inbox_drop"]);
  assert.deepEqual(meanings("m"), ["key_inbox_merge"]);
  assert.deepEqual(meanings("h"), ["key_pulls_hide"]);
  assert.deepEqual(meanings("["), ["key_calendar_date"]);
  assert.deepEqual(meanings("D", true), ["key_today_date"]);
  assert.deepEqual(meanings("M", true), ["key_today_tomorrow"]);
  assert.deepEqual(meanings("x"), ["key_inbox_select", "key_today_check"]);      // both tick a row
});

test("o counts in each reading pane", () => {
  assert.equal(press("today", "o"), "key_today_open");
  for (const page of ["client", "internal", "calendar"]) assert.equal(press(page, "o"), "key_pane_open");
});

test("the modifiers, the digits and Caps Lock choose the event as the keys do", () => {
  assert.equal(press("pulls", "4"), "key_pulls_view");
  assert.equal(press("pulls", "4", { metaKey: true }), "key_tab");
  assert.equal(press("today", "0", { metaKey: true }), "key_zoom");
  assert.equal(press("inbox", "k", { metaKey: true }), "key_palette");
  assert.equal(press("inbox", "Enter", { ctrlKey: true }), "key_inbox_approve");
  assert.equal(press("client", "S", { shiftKey: true }), "key_pane_sub_issue");
  assert.equal(press("client", "S"), undefined);
  assert.equal(press("client", "ArrowUp"), "key_list_move");
});
