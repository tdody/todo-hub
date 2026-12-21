// npm test: Node runs this TypeScript file as it is (no build step, no test package).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { HoursReportRow } from "../src/api.ts";
import {
  aggregateTime, copyReportText, hrs1, INTERNAL, itemSource, NO_TICKET, timeLead, timePeriod, weekDays,
} from "../src/hours-time.ts";

const rrow = (day: string, client: string, hours: number, more: Partial<HoursReportRow> = {}): HoursReportRow => ({
  day, identifier: "ENG-1", folder: "", title: "Fix export", client, project: null,
  kind: "measured", hours, prompts: 4, confirmed: false, ...more,
});

test("timePeriod computes current and past weeks (Monday to Sunday)", () => {
  const cur = timePeriod("week", 0, "2026-12-23");      // Wednesday
  assert.deepEqual(
    [cur.start, cur.end, cur.fetchEnd, cur.prevStart, cur.prevEnd, cur.current, cur.name, cur.label, cur.when],
    ["2026-12-21", "2026-12-27", "2026-12-23", "2026-12-14", "2026-12-20", true, "This week", "Dec 21 – Dec 27", "this week"],
  );
  const prev = timePeriod("week", 1, "2026-12-23");
  assert.deepEqual(
    [prev.start, prev.end, prev.fetchEnd, prev.prevStart, prev.prevEnd, prev.current, prev.name, prev.when],
    ["2026-12-14", "2026-12-20", "2026-12-20", "2026-12-07", "2026-12-13", false, "Week of Dec 14", "in the week of Dec 14"],
  );
  // Sunday belongs to the week that started Monday.
  assert.equal(timePeriod("week", 0, "2026-12-27").start, "2026-12-21");
});

test("timePeriod computes current and past calendar months, including year rollovers and leap years", () => {
  const dec = timePeriod("month", 0, "2026-12-21");
  assert.deepEqual(
    [dec.start, dec.end, dec.fetchEnd, dec.prevStart, dec.prevEnd, dec.name, dec.label, dec.when],
    ["2026-12-01", "2026-12-31", "2026-12-21", "2026-11-01", "2026-11-30", "December 2026", "Dec 1 – Dec 21", "in December"],
  );
  const nov = timePeriod("month", 1, "2026-12-21");
  assert.deepEqual([nov.start, nov.end, nov.fetchEnd, nov.name, nov.label],
    ["2026-11-01", "2026-11-30", "2026-11-30", "November 2026", "Nov 1 – Nov 30"]);
  // Cross-year step from Jan 2027 back 1 -> Dec 2026 (includes year in `when`).
  const prevYear = timePeriod("month", 1, "2027-01-10");
  assert.deepEqual([prevYear.start, prevYear.end, prevYear.name, prevYear.when],
    ["2026-12-01", "2026-12-31", "December 2026", "in December 2026"]);
  // Leap-year February.
  const febLeap = timePeriod("month", 0, "2028-02-10");
  assert.equal(febLeap.end, "2028-02-29");
});

test("weekDays lists elapsed weekdays plus weekend days that have data or answers", () => {
  const cur = timePeriod("week", 0, "2026-12-23");
  assert.deepEqual(weekDays(cur, "2026-12-23", [], ["2026-12-21"]), [
    { day: "2026-12-21", label: "Mon", answered: true },
    { day: "2026-12-22", label: "Tue", answered: false },
    { day: "2026-12-23", label: "Wed", answered: false },
  ]);
  const past = timePeriod("week", 1, "2026-12-23");
  const withSat = weekDays(past, "2026-12-23", [rrow("2026-12-19", "Globex", 1)], ["2026-12-14", "2026-12-19"]);
  assert.deepEqual(withSat.map((d) => [d.label, d.answered]),
    [["Mon", true], ["Tue", false], ["Wed", false], ["Thu", false], ["Fri", false], ["Sat", true]]);
  assert.deepEqual(weekDays(timePeriod("month", 0, "2026-12-23"), "2026-12-23", [], []), []);
});

test("aggregateTime splits current vs previous period, rolls up tickets across days, and preserves canonical order", () => {
  const period = timePeriod("week", 0, "2026-12-23");
  const rows: HoursReportRow[] = [
    // Previous week: counts only toward prevHours.
    rrow("2026-12-15", "Globex", 3.5, { confirmed: true }),
    // Current week: Globex has ENG-1 across 2 days (one confirmed, one estimate), plus an assumed ticket.
    rrow("2026-12-21", "Globex", 2.0, { identifier: "ENG-1", prompts: 10, confirmed: true }),
    rrow("2026-12-22", "Globex", 1.0, { identifier: "ENG-1", prompts: 5, confirmed: false }),
    rrow("2026-12-22", "Globex", 0.25, { identifier: "ENG-2", title: "Quick reply", kind: "assumed", prompts: 0, confirmed: false }),
    // Internal has an answer-only day.
    rrow("2026-12-21", INTERNAL, 4.0, { identifier: "", title: "", kind: "answer", prompts: 0, confirmed: true }),
    // No ticket has a folder across 2 days.
    rrow("2026-12-21", NO_TICKET, 0.5, { identifier: "", folder: "~/dev/notes", title: "", prompts: 3, confirmed: false }),
    rrow("2026-12-22", NO_TICKET, 0.5, { identifier: "", folder: "~/dev/notes", title: "", prompts: 4, confirmed: false }),
    // Hooli is smaller than Globex.
    rrow("2026-12-21", "Hooli", 1.5, { identifier: "ENG-9", title: "Deck", confirmed: true }),
  ];

  const agg = aggregateTime(rows, ["2026-12-15", "2026-12-21"], period);
  assert.deepEqual(agg.groups.map((g) => g.client), ["Globex", "Hooli", INTERNAL, NO_TICKET]);
  assert.equal(hrs1(agg.totalHours), "9.8");
  assert.equal(hrs1(agg.prevHours), "3.5");
  assert.equal(hrs1(agg.clientHours), "4.8");
  assert.equal(agg.clientCount, 2);
  assert.equal(hrs1(agg.confirmedHours), "7.5");
  assert.equal(hrs1(agg.noTicketHours), "1.0");
  assert.deepEqual(agg.answeredDays, ["2026-12-21"]);
  assert.equal(agg.activeDays, 2);

  const globex = agg.groups[0];
  assert.equal(globex.tickets, 2);
  assert.equal(hrs1(globex.confirmed), "2.0");
  assert.equal(hrs1(globex.estimateOnly), "1.3");
  assert.equal(globex.items[0].prompts, 15);
  assert.equal(globex.items[0].days, 2);
  assert.equal(itemSource(globex.items[0]), "15 prompts on 2 days");
  assert.equal(itemSource(globex.items[1]), "No trace: the default, 15 min");
  assert.equal(itemSource(agg.groups[2].items[0]), "No trace: you gave these hours in Wrap my day");
  assert.equal(itemSource(agg.groups[3].items[0]), "7 prompts on 2 days");

  assert.equal(
    timeLead(agg, period, true),
    "About 9.8 hours this week: 4.8 for 2 clients. Globex has the most: 3.3. You answered 1 of 2 days in Wrap my day.",
  );
  assert.equal(
    timeLead(agg, period, false),
    "About 9.8 hours this week. You answered 1 of 2 days in Wrap my day.",
  );
  assert.deepEqual(copyReportText(agg, period), {
    text: "This week (Dec 21 – Dec 27)\nGlobex: 3.3 h\nHooli: 1.5 h\nInternal: 4.0 h",
    lines: 3,
  });
});

test("timeLead handles empty periods cleanly", () => {
  const period = timePeriod("week", 0, "2026-12-23");
  const agg = aggregateTime([], [], period);
  assert.equal(timeLead(agg, period, true), "No hours this week.");
  assert.deepEqual(copyReportText(agg, period), { text: "This week (Dec 21 – Dec 27)", lines: 0 });
});
