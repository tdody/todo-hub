import { test } from "node:test";
import assert from "node:assert/strict";
import { monday, periodOf, weeksOf } from "../src/insights-range.ts";

const SAT = "2026-12-19";

test("a week starts on Monday, also for a Sunday", () => {
  assert.equal(monday("2026-12-20"), "2026-12-14");
  assert.equal(monday("2026-12-14"), "2026-12-14");
});

test("the last 8 weeks end in this week", () => {
  const w = weeksOf({ kind: "last", weeks: 8, back: 0 }, SAT);
  assert.deepEqual([w.start, w.end, w.weeks, w.current, w.name], ["2026-10-26", "2026-12-14", 8, true, "Last 8 weeks"]);
});

test("a step earlier moves the range by its length", () => {
  const w = weeksOf({ kind: "last", weeks: 8, back: 1 }, SAT);
  assert.deepEqual([w.start, w.end, w.current, w.name], ["2026-08-31", "2026-10-19", false, "8 weeks"]);
});

test("a quarter is the weeks that start in it", () => {
  const w = weeksOf({ kind: "quarter", back: 1 }, SAT);
  assert.deepEqual([w.start, w.end, w.weeks, w.name, w.when], ["2026-07-06", "2026-09-28", 13, "Q3 2026", "in Q3 2026"]);
});

test("this quarter ends in this week", () => {
  const w = weeksOf({ kind: "quarter", back: 0 }, SAT);
  assert.deepEqual([w.start, w.end, w.weeks, w.name], ["2026-10-05", "2026-12-14", 11, "Q4 2026 so far"]);
});

test("a week that started in the last quarter belongs to it", () => {
  const w = weeksOf({ kind: "quarter", back: 0 }, "2026-10-01");          // a Thursday; its week started on Sep 28
  assert.deepEqual([w.start, w.end, w.name], ["2026-07-06", "2026-09-28", "Q3 2026 so far"]);
});

test("the quarter before the first one of a year is in the year before", () => {
  const w = weeksOf({ kind: "quarter", back: 1 }, "2027-01-15");
  assert.deepEqual([w.start, w.end, w.name], ["2026-10-05", "2026-12-28", "Q4 2026"]);
});

test("a week is Monday to Sunday, a month is the calendar month, each with the period before", () => {
  assert.deepEqual(periodOf("week", 0, SAT), { start: "2026-12-14", end: "2026-12-20", before: "2026-12-07" });
  assert.deepEqual(periodOf("week", 2, SAT), { start: "2026-11-30", end: "2026-12-06", before: "2026-11-23" });
  assert.deepEqual(periodOf("month", 0, SAT), { start: "2026-12-01", end: "2026-12-31", before: "2026-11-01" });
  assert.deepEqual(periodOf("month", 12, "2027-01-31"), { start: "2026-01-01", end: "2026-01-31", before: "2025-12-01" });
});
