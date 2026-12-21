import { test } from "node:test";
import assert from "node:assert/strict";
import { linesByRepo, scaleTop } from "../src/insights-lines.ts";

const week = (week: string, ...lines: [string, number, number][]) =>
  ({ week, merged: 0, reviewed: 0, lines: lines.map(([repo, additions, deletions]) => ({ repo, additions, deletions })) });

test("the repository with the most lines is first", () => {
  const found = linesByRepo([week("2026-12-07", ["acme/web", 10, 5]), week("2026-12-14", ["acme/api", 40, 2], ["acme/web", 1, 1])]);
  assert.deepEqual(found.repos, ["acme/api", "acme/web"]);
  assert.deepEqual(found.weeks, [{ week: "2026-12-07", added: [0, 10], deleted: [0, 5] }, { week: "2026-12-14", added: [40, 1], deleted: [2, 1] }]);
});

test("past five repositories, the smallest ones make Other", () => {
  const found = linesByRepo([week("2026-12-14", ...["a", "b", "c", "d", "e", "f"].map((r, i): [string, number, number] => [`acme/${r}`, 60 - 10 * i, 1]))]);
  assert.deepEqual(found.repos, ["acme/a", "acme/b", "acme/c", "acme/d", "Other"]);
  assert.deepEqual(found.weeks[0].added, [60, 50, 40, 30, 30]);
  assert.deepEqual(found.weeks[0].deleted, [1, 1, 1, 1, 2]);
});

test("one huge week does not set the scale", () => {
  assert.equal(scaleTop([10, 40, 30]), 40);
  assert.equal(scaleTop([10, 400, 30]), 36);          // a fifth over the second largest
  assert.equal(scaleTop([0, 400, 0]), 400);
  assert.equal(scaleTop([]), 1);
});
