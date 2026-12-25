import assert from "node:assert/strict";
import test from "node:test";
import type { Issue, PullRequest, Waiting } from "../src/api.ts";
import { byPerson, waitedDays, waitingRows } from "../src/waiting.ts";

const issue = (identifier: string, title: string, more = {}) =>
  ({ id: `id-${identifier}`, identifier, title, url: `https://linear.app/x/issue/${identifier}`, due_date: null, ...more }) as Issue;
const pull = (number: number, reviewers: [string, string, string | null][]) =>
  ({ repo: "acme/api", number, title: "Add the export", url: `https://github.com/acme/api/pull/${number}`,
    reviewers: reviewers.map(([login, state, at]) => ({ login, state, at })) }) as PullRequest;

const mine = [issue("ENG-1", "Waiting on Jordan: lead export", { due_date: "2026-11-06" }), issue("ENG-2", "Get the sample file")];
const read = {
  since: { "id-ENG-1": "2026-11-02T09:00:00Z" },
  delegated: [
    { ...issue("ENG-3", "Pull the list"), delegate: "Sam Rivera", delegated_at: "2026-11-01T09:00:00Z" },
    { ...mine[1], delegate: "Sam Rivera", delegated_at: "2026-10-01T09:00:00Z" },        // it came back to you
  ],
} as Waiting;
const pulls = [pull(7, [["kim", "approved", "2026-10-30T09:00:00Z"], ["sam", "waiting", "2026-11-04T09:00:00Z"], ["jo", "waiting", "2026-11-03T09:00:00Z"]])];

test("the list has the three kinds, the oldest first, and a date that is not known goes last", () => {
  const rows = waitingRows(mine, read, pulls);
  assert.deepEqual(rows.map((r) => [r.ref, r.person, r.since?.slice(0, 10)]), [
    ["ENG-3", "Sam Rivera", "2026-11-01"], ["ENG-1", "Jordan", "2026-11-02"], ["acme/api#7", "sam, jo", "2026-11-03"], ["ENG-2", null, undefined]]);
  assert.deepEqual(rows.map((r) => !!r.issue), [false, true, false, true]);
  assert.equal(waitedDays(rows[0], Date.parse("2026-11-03T08:00:00Z")), 1);
  assert.equal(waitedDays(rows[3]), null);
});

test("each nudge names the person and the work", () => {
  assert.deepEqual(waitingRows(mine, read, pulls).map((r) => r.nudge), [
    'Hi Sam, just following up on "Pull the list" (ENG-3). Any update?',
    "Hi Jordan, just following up on the lead export. Any update?",
    'Hi sam, jo, can you review "Add the export"? https://github.com/acme/api/pull/7',
    "Hi, just following up on Get the sample file. Any update?",
  ]);
});

test("the list works before Linear and GitHub answer, and groups by person with nobody last", () => {
  assert.deepEqual(waitingRows(mine, null, []).map((r) => r.ref), ["ENG-1", "ENG-2"]);
  const rows = waitingRows([mine[1], mine[0]], { since: { "id-ENG-2": "2026-10-01T09:00:00Z" }, delegated: read.delegated.slice(0, 1) }, []);
  assert.deepEqual(byPerson(rows).map(([person, rs]) => [person, rs.length]), [["Sam Rivera", 1], ["Jordan", 1], [null, 1]]);
});
