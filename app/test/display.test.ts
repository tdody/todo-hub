// npm test: Node runs this TypeScript file directly.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  compareIssues, defaultDisplay, displayEquals, dueBucket, groupIssues, groupOptionsFor,
  parseDisplay, resolveGroup, resolveSubGroup, savedName,
} from "../src/display.ts";
import type { Issue, Milestone, State } from "../src/api.ts";

const S_PROG: State = { id: "s-prog", name: "In Progress", type: "started" };
const S_TODO: State = { id: "s-todo", name: "Todo", type: "unstarted" };
const S_BACK: State = { id: "s-back", name: "Backlog", type: "backlog" };
const STATES = [S_PROG, S_TODO, S_BACK];
const rank = (s: State) => STATES.findIndex((x) => x.id === s.id);

function issue(id: string, over: Partial<Issue> = {}): Issue {
  return {
    id, identifier: id, title: `Task ${id}`, url: `https://linear.app/x/${id}`,
    priority: 0, due_date: null, created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-10T10:00:00Z",
    state: S_TODO, project: "Scoring API v2", milestone: null, parent: null, client: null,
    labels: [], list: "internal", category: "code", ...over,
  };
}

test("a saved dev tab or side is Internal, and other names do not change", () => {
  assert.equal(savedName("dev"), "internal");
  for (const saved of ["internal", "client", "all", null]) assert.equal(savedName(saved), saved);
});

test("parseDisplay migrates legacy status layout and rejects invalid values", () => {
  const fromLegacy = parseDisplay(null, "client", "status");
  assert.equal(fromLegacy.group, "status");
  assert.equal(fromLegacy.sort, "priority");

  const sanitized = parseDisplay(JSON.stringify({
    group: "priority", subGroup: "priority", sort: "bogus", sortDir: "desc", props: { labels: true },
  }), "project");
  assert.equal(sanitized.group, "priority");
  assert.equal(sanitized.subGroup, "none"); // subGroup cannot equal group
  assert.equal(sanitized.sort, "priority"); // invalid sort falls back to default
  assert.equal(sanitized.sortDir, "desc");
  assert.equal(sanitized.props.labels, true);
  assert.equal(sanitized.props.status, true); // unspecified props keep defaults
});

test("resolveGroup falls back from milestone to status on projects without milestones", () => {
  assert.equal(resolveGroup("milestone", "project", true, true), "milestone");
  assert.equal(resolveGroup("milestone", "project", false, true), "status");
  assert.equal(resolveSubGroup("status", "status", "project", true, true), "none");
  assert.equal(resolveSubGroup("priority", "none", "project", true, true), "none");
  assert.ok(!groupOptionsFor("project", false, true).some((o) => o.id === "milestone"));
});

test("compareIssues orders by priority, due date (undated last), updated, created, and pushed", () => {
  const a = issue("ENG-1", { priority: 1, due_date: "2026-12-25", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-15T00:00:00Z", title: "Bravo" });
  const b = issue("ENG-2", { priority: 3, due_date: "2026-12-20", created_at: "2026-12-10T00:00:00Z", updated_at: "2026-12-20T00:00:00Z", title: "Alpha" });
  const c = issue("ENG-3", { priority: 0, due_date: null, created_at: "2026-12-05T00:00:00Z", updated_at: "2026-12-18T00:00:00Z", title: "Charlie" });

  const sort = (s: Parameters<typeof compareIssues>[2]["sort"], dir: "asc" | "desc" = "asc") =>
    [a, b, c].sort((x, y) => compareIssues(x, y, {
      sort: s, dir, stateRank: rank,
      slips: { "ENG-1": { identifier: "ENG-1", title: "", url: null, due_date: null, client: null, count: 1, days: 2, changes: [] },
               "ENG-3": { identifier: "ENG-3", title: "", url: null, due_date: null, client: null, count: 4, days: 9, changes: [] } },
    })).map((x) => x.id);

  assert.deepEqual(sort("priority", "asc"), ["ENG-1", "ENG-2", "ENG-3"]);
  assert.deepEqual(sort("priority", "desc"), ["ENG-3", "ENG-2", "ENG-1"]);
  assert.deepEqual(sort("due", "asc"), ["ENG-2", "ENG-1", "ENG-3"]);
  assert.deepEqual(sort("due", "desc"), ["ENG-1", "ENG-2", "ENG-3"]); // undated still last
  assert.deepEqual(sort("title", "asc"), ["ENG-2", "ENG-1", "ENG-3"]);
  assert.deepEqual(sort("updated", "asc"), ["ENG-2", "ENG-3", "ENG-1"]);
  assert.deepEqual(sort("created", "desc"), ["ENG-1", "ENG-3", "ENG-2"]);
  assert.deepEqual(sort("pushed", "asc"), ["ENG-3", "ENG-1", "ENG-2"]);
});

test("dueBucket classifies dates relative to today", () => {
  assert.equal(dueBucket("2026-12-20", "2026-12-21"), "Late");
  assert.equal(dueBucket("2026-12-21", "2026-12-21"), "Due today");
  assert.equal(dueBucket("2026-12-25", "2026-12-21"), "This week");
  assert.equal(dueBucket("2027-01-05", "2026-12-21"), "Later");
  assert.equal(dueBucket(null, "2026-12-21"), "No date");
});

test("groupIssues respects showEmpty and quiet milestones", () => {
  const milestones: Milestone[] = [
    { id: "m1", name: "Done M", target_date: "2026-11-01", progress: 100, done: true, next: false },
    { id: "m2", name: "Next M", target_date: "2026-12-23", progress: 50, done: false, next: true },
  ];
  const items = [issue("ENG-1", { milestone: "Next M", priority: 2 })];
  const withEmpty = groupIssues(items, "milestone", {
    today: "2026-12-21", states: STATES, milestones, showBacklog: false, showEmpty: true, filtered: false,
  });
  assert.deepEqual(withEmpty.map((g) => g.label), ["Done M", "Next M"]);

  const withoutEmpty = groupIssues(items, "milestone", {
    today: "2026-12-21", states: STATES, milestones, showBacklog: false, showEmpty: false, filtered: false,
  });
  assert.deepEqual(withoutEmpty.map((g) => g.label), ["Next M"]);

  assert.equal(displayEquals(defaultDisplay("client"), defaultDisplay("client")), true);
});
