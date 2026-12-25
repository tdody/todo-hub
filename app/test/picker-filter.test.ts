// npm test: Node runs this TypeScript file as it is (no build step, no test package).
import { test } from "node:test";
import assert from "node:assert/strict";
import { digitLeads, filterGroups } from "../src/picker-filter.ts";
import type { Groups } from "../src/picker-filter.ts";

const same = (v: string) => v;
const groups: Groups = [["Open work", ["Uplift", "Lift v2", "Shoplift ops", "Air lift"]], ["Other projects", ["Globex rollout"]]];

test("a name that starts with the text comes first, then a word that does, then the rest", () => {
  assert.deepEqual(filterGroups(groups, "lift", same), [["Open work", ["Lift v2", "Air lift", "Uplift", "Shoplift ops"]]]);
});

test("an ID typed in full comes before the longer IDs that start with it", () => {
  const issues = [{ text: "ENG-10 Load the file" }, { text: "ENG-1 Rebin the grades" }, { text: "ENG-2 Follow up on ENG-1" }];
  const found = (typed: string) => filterGroups([["Issues", issues]], typed, (i) => i.text).flatMap(([, items]) => items.map((i) => i.text.split(" ")[0]));
  assert.deepEqual(found("eng-1"), ["ENG-1", "ENG-10", "ENG-2"]);
  assert.deepEqual(found("rebin the"), ["ENG-1"]);
});

test("case and outer spaces do not count", () => {
  assert.deepEqual(filterGroups(groups, "  LIFT ", same), filterGroups(groups, "lift", same));
});

test("no match leaves no group", () => {
  assert.deepEqual(filterGroups(groups, "zzq", same), []);
});

test("empty text keeps the order and drops an empty group", () => {
  assert.deepEqual(filterGroups([...groups, ["Client projects", []]], " ", same), groups);
});

test("the filter matches the text a value shows, not the value", () => {
  const text = (v: string) => (v === "\u0001new" ? "Hooli (new)" : v);
  assert.deepEqual(filterGroups([["New client label", ["\u0001new"]]], "hoo", text), [["New client label", ["\u0001new"]]]);
});

test("a digit that starts a name is a lead; other digits are not", () => {
  assert.deepEqual(digitLeads([["Clients", ["3D Works", "Globex", "7 Seas", ""]]], same), new Set(["3", "7"]));
});
