import assert from "node:assert/strict";
import { test } from "node:test";
import type { AgendaEvent, Issue } from "../src/api.ts";
import { nextWeek, weekAhead, weekText } from "../src/week.ts";

const workday = { start: "09:00", end: "17:00", lunch_start: "12:00", lunch_minutes: 60 };        // 7 h a day
const issue = (n: number, due: string | null, priority = 0, more = {}) => ({ id: `id-${n}`, identifier: `ENG-${n}`, title: `Task ${n}`, due_date: due, priority,
  parent: null, state: { name: "Todo" }, ...more }) as unknown as Issue;
const meeting = (start: string, end: string) => ({ start, end, title: "Call", link: null, external: false }) as AgendaEvent;
const brief = (estimates: Record<string, number>, week: { day: string; agenda: AgendaEvent[] | null }[]) => ({ day: "2026-12-28", waiting_state: "Pending", estimates, week });
const twoDays = [{ day: "2026-12-28", agenda: [meeting("10:00", "11:00")] }, { day: "2026-12-29", agenda: [] }];
const early = new Date("2026-12-28T07:00");

test("the week fits", () => {
  const w = weekAhead([issue(1, "2026-12-29"), issue(2, "2026-12-20"), issue(3, "2027-01-04"), issue(4, null), issue(5, "2026-12-29", 0, { state: { name: "Pending" } })],
    brief({ "ENG-1": 90 }, twoDays), workday, early)!;
  assert.deepEqual(w.due.map((x) => [x.issue.identifier, x.minutes]), [["ENG-2", null], ["ENG-1", 90]]);
  assert.deepEqual([w.work, w.free, w.over, w.toMove.length], [120, 13 * 60, 0, 0]);
  assert.equal(weekText(w), "2 h of work due by Tuesday · 13 h free");
});

test("a week that is too full names the least important issues due last", () => {
  const w = weekAhead([issue(1, "2026-12-28", 4), issue(2, "2026-12-29", 1), issue(3, "2026-12-29", 3), issue(4, "2026-12-29"), issue(5, "2026-12-01", 4)],
    brief({ "ENG-1": 300, "ENG-2": 300, "ENG-3": 240, "ENG-4": 60, "ENG-5": 60 }, twoDays), workday, early)!;
  assert.equal(w.over, 3 * 60);
  assert.deepEqual(w.toMove.map((i) => i.identifier), ["ENG-4", "ENG-3"]);       // not the late one, nor the one due today
});

test("today counts from now, and an unknown calendar gives no free time", () => {
  assert.equal(weekAhead([], brief({}, twoDays), workday, new Date("2026-12-28T13:00"))!.free, 4 * 60 + 7 * 60);
  const w = weekAhead([issue(1, "2026-12-29")], brief({}, [twoDays[0], { day: "2026-12-29", agenda: null }]), workday, early)!;
  assert.deepEqual([w.free, w.over, weekText(w)], [null, 0, "30 min of work due by Tuesday"]);
  assert.equal(weekAhead([issue(1, "2026-12-29")], brief({}, []), workday, early), null);
});

test("a sub-issue counts in its parent when both are due", () => {
  const sub = issue(2, "2026-12-29", 0, { parent: { id: "id-1" } }), alone = issue(3, "2026-12-29", 0, { parent: { id: "id-9" } });
  assert.deepEqual(weekAhead([issue(1, "2026-12-29"), sub, alone], brief({}, twoDays), workday, early)!.due.map((x) => x.issue.identifier), ["ENG-1", "ENG-3"]);
});

test("nextWeek skips the days off", () => {
  assert.equal(nextWeek("2026-12-25", (d) => d !== "2027-01-01" && ![0, 6].includes(new Date(`${d}T12:00`).getDay())), "2027-01-04");
});
