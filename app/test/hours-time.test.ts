import assert from "node:assert/strict";
import test from "node:test";
import type { HoursReport, HoursReportRow } from "../src/api.ts";
import { INTERNAL, NO_TICKET } from "../src/hours-rows.ts";
import {
  aggregateTime, copyReportText, createTimeStore, hrs1, itemSource, timeLead, timePeriod, weekDays,
} from "../src/hours-time.ts";

const row = (over: Partial<HoursReportRow>): HoursReportRow => ({
  identifier: "ENG-1", folder: "~/dev/app", title: "Ship feature", client: "Globex", project: "Core",
  kind: "measured", hours: 1, prompts: 4, day: "2026-12-14", confirmed: false, ...over,
});

test("timePeriod computes current and past weeks (Monday to Sunday)", () => {
  const cur = timePeriod("week", 0, "2026-12-16"); // Wed
  assert.equal(cur.start, "2026-12-14");
  assert.equal(cur.end, "2026-12-20");
  assert.equal(cur.fetchEnd, "2026-12-16");
  assert.equal(cur.prevStart, "2026-12-07");
  assert.equal(cur.prevEnd, "2026-12-13");
  assert.equal(cur.name, "This week");
  assert.equal(cur.when, "this week");

  const prev = timePeriod("week", 1, "2026-12-16");
  assert.equal(prev.start, "2026-12-07");
  assert.equal(prev.end, "2026-12-13");
  assert.equal(prev.fetchEnd, "2026-12-13");
  assert.equal(prev.name, "Week of Dec 7");
  assert.equal(prev.when, "in the week of Dec 7");
});

test("timePeriod computes current and past calendar months, including year rollovers and leap years", () => {
  const jan = timePeriod("month", 0, "2027-01-10");
  assert.equal(jan.start, "2027-01-01");
  assert.equal(jan.end, "2027-01-31");
  assert.equal(jan.fetchEnd, "2027-01-10");
  assert.equal(jan.prevStart, "2026-12-01");
  assert.equal(jan.prevEnd, "2026-12-31");
  assert.equal(jan.name, "January 2027");
  assert.equal(jan.when, "in January");

  const dec = timePeriod("month", 1, "2027-01-10");
  assert.equal(dec.start, "2026-12-01");
  assert.equal(dec.end, "2026-12-31");
  assert.equal(dec.prevStart, "2026-11-01");
  assert.equal(dec.prevEnd, "2026-11-30");
  assert.equal(dec.name, "December 2026");
  assert.equal(dec.when, "in December 2026");

  const febLeap = timePeriod("month", 1, "2028-03-05");
  assert.equal(febLeap.start, "2028-02-01");
  assert.equal(febLeap.end, "2028-02-29");
  assert.equal(febLeap.fetchEnd, "2028-02-29");
});

test("weekDays lists elapsed weekdays plus weekend days with rows or answers independently", () => {
  const p = timePeriod("week", 0, "2026-12-20"); // Sun
  const days = weekDays(
    p,
    "2026-12-20",
    [row({ day: "2026-12-19" })],             // Sat only in rows (not answered)
    ["2026-12-14", "2026-12-20"],             // Sun only in answered (no rows)
  );
  assert.deepEqual(days.map((d) => [d.label, d.answered]), [
    ["Mon", true], ["Tue", false], ["Wed", false], ["Thu", false], ["Fri", false], ["Sat", false], ["Sun", true],
  ]);

  const quietPast = timePeriod("week", 1, "2026-12-20");
  assert.deepEqual(weekDays(quietPast, "2026-12-20", [], []).map((d) => d.label), ["Mon", "Tue", "Wed", "Thu", "Fri"]);

  const month = timePeriod("month", 0, "2026-12-20");
  assert.deepEqual(weekDays(month, "2026-12-20", [], []), []);
});

test("aggregateTime sorts out-of-order inputs, handles assigned folders and 0-row answered days", () => {
  const period = timePeriod("week", 0, "2026-12-18");
  // Deliberately out of canonical and hours order so removing any sort key fails this test.
  const rows: HoursReportRow[] = [
    row({ client: "Globex", day: "2026-12-08", hours: 2.0 }),                                    // previous week
    row({ client: NO_TICKET, identifier: "", folder: "~/dev/notes", title: "", hours: 5.0, prompts: 10, day: "2026-12-15" }),
    row({ client: INTERNAL, identifier: "", folder: "", title: "", kind: "answer", hours: 1.0, prompts: 0, day: "2026-12-14", confirmed: true }),
    row({ client: "Hooli", identifier: "ENG-9", title: "Audit", hours: 1.5, prompts: 6, day: "2026-12-15", confirmed: false }),
    row({ client: "Globex", identifier: "ENG-2", title: "Small fix", kind: "assumed", hours: 0.25, prompts: 0, day: "2026-12-15", confirmed: false }),
    row({ client: "Globex", identifier: "", folder: "~/dev/globex-ops", title: "", hours: 1.0, prompts: 1, day: "2026-12-16", confirmed: false }),
    row({ client: "Globex", identifier: "ENG-1", title: "Pipeline", hours: 1.0, prompts: 4, day: "2026-12-14", confirmed: true }),
    row({ client: "Globex", identifier: "ENG-1", title: "Pipeline", hours: 2.0, prompts: 5, day: "2026-12-15", confirmed: false }),
  ];

  // Include "2026-12-17" as a 0-row answered day in this week.
  const agg = aggregateTime(rows, ["2026-12-14", "2026-12-17"], period);
  assert.equal(hrs1(agg.prevHours), "2.0");
  assert.equal(hrs1(agg.totalHours), "11.8");
  assert.equal(hrs1(agg.clientHours), "5.8");
  assert.equal(agg.clientCount, 2);
  assert.equal(hrs1(agg.confirmedHours), "2.0");
  assert.equal(hrs1(agg.estimateOnlyHours), "9.8");
  assert.equal(agg.ticketCount, 3);
  assert.equal(hrs1(agg.noTicketHours), "5.0");
  assert.deepEqual(agg.answeredDays, ["2026-12-14", "2026-12-17"]);
  assert.equal(agg.activeDays, 4); // Dec 14, 15, 16, 17
  assert.deepEqual(agg.groups.map((g) => g.client), ["Globex", "Hooli", INTERNAL, NO_TICKET]);

  const globex = agg.groups[0];
  assert.equal(globex.tickets, 2); // excludes assigned folder
  assert.deepEqual(globex.items.map((it) => it.identifier || it.folder), ["ENG-1", "~/dev/globex-ops", "ENG-2"]);
  assert.equal(itemSource(globex.items[0]), "9 prompts on 2 days");
  assert.equal(itemSource(globex.items[1]), "1 prompt on 1 day");
  assert.equal(itemSource(globex.items[2]), "No trace: the default, 15 min");
  assert.equal(itemSource(agg.groups[2].items[0]), "No trace: you gave these hours in Wrap my day");

  const leadClient = timeLead(agg, period, true);
  assert.match(leadClient, /About 11\.8 hours this week: 5\.8 for 2 clients\./);
  assert.match(leadClient, /Globex has the most: 4\.3\./);
  assert.match(leadClient, /You answered 2 of 4 days in Wrap my day\./);

  const leadNoClient = timeLead(agg, period, false);
  assert.doesNotMatch(leadNoClient, /for 2 clients/);
  assert.match(leadNoClient, /About 11\.8 hours this week\./);

  const report = copyReportText(agg, period);
  assert.equal(report.lines, 3);
  assert.equal(report.text, "This week (Dec 14 – Dec 20)\nGlobex: 4.3 h\nHooli: 1.5 h\nInternal: 1.0 h");
});

test("timeLead handles empty periods and Internal-only weeks", () => {
  const period = timePeriod("month", 0, "2026-12-18");
  const empty = aggregateTime([], [], period);
  assert.equal(timeLead(empty, period, true), "No hours in December.");

  const internalOnly = aggregateTime(
    [row({ client: INTERNAL, identifier: "ENG-3", hours: 2.0, prompts: 3, day: "2026-12-14", confirmed: true })],
    ["2026-12-14"],
    period,
  );
  assert.equal(
    timeLead(internalOnly, period, true),
    "About 2.0 hours in December: 0.0 for 0 clients. You answered 1 of 1 day in Wrap my day.",
  );
});

test("createTimeStore handles generation invalidation, retries, stale-refresh errors, and period state", async () => {
  let clock = 100_000;
  let changes = 0;
  const pending: { resolve: (r: HoursReport) => void; reject: (e: unknown) => void }[] = [];
  const store = createTimeStore({
    fetchReport: () => new Promise<HoursReport>((resolve, reject) => { pending.push({ resolve, reject }); }),
    onChange: () => { changes += 1; },
    now: () => clock,
    ttlMs: 60_000,
  });

  // Period state transitions
  assert.equal(store.unit(), "week");
  assert.equal(store.step(1), false);
  assert.equal(store.step(-1), true);
  assert.equal(store.back(), 1);
  assert.equal(store.setUnit("month"), true);
  assert.equal(store.back(), 0);
  assert.equal(store.setUnit("month"), false);

  // 1. In-flight response settling after invalidate() is discarded
  assert.equal(store.ensure("k1", "2026-12-01", "2026-12-20"), true);
  assert.equal(store.ensure("k1", "2026-12-01", "2026-12-20"), false); // within TTL
  store.invalidate();
  pending.shift()!.resolve({ rows: [row({ hours: 9 })], answered: [], error: null });
  await Promise.resolve();
  assert.equal(store.entry("k1"), undefined);

  // 2. Initial load failure records error, and retry clears it and loads fresh data
  assert.equal(store.ensure("k1", "2026-12-01", "2026-12-20"), true);
  pending.shift()!.reject(new Error("network down"));
  await Promise.resolve();
  assert.equal(store.entry("k1")?.error, "network down");
  assert.equal(store.entry("k1")?.data, undefined);

  store.retry("k1", "2026-12-01", "2026-12-20");
  assert.equal(store.entry("k1")?.error, undefined);
  const firstData: HoursReport = { rows: [row({ hours: 2 })], answered: ["2026-12-14"], error: null };
  pending.shift()!.resolve(firstData);
  await Promise.resolve();
  assert.deepEqual(store.entry("k1")?.data, firstData);
  assert.equal(store.entry("k1")?.error, undefined);

  // 3. Background refresh failure after TTL preserves cached data alongside error
  clock += 61_000;
  assert.equal(store.ensure("k1", "2026-12-01", "2026-12-20"), true);
  pending.shift()!.reject(new Error("backend 500"));
  await Promise.resolve();
  assert.deepEqual(store.entry("k1")?.data, firstData);
  assert.equal(store.entry("k1")?.error, "backend 500");

  // Retry preserves data while clearing error, then updates on success
  store.retry("k1", "2026-12-01", "2026-12-20");
  assert.deepEqual(store.entry("k1")?.data, firstData);
  assert.equal(store.entry("k1")?.error, undefined);
  const freshData: HoursReport = { rows: [row({ hours: 3.5 })], answered: ["2026-12-14"], error: null };
  pending.shift()!.resolve(freshData);
  await Promise.resolve();
  assert.deepEqual(store.entry("k1")?.data, freshData);

  // 4. invalidate() keeps populated entries stale (at = 0) while dropping error-only entries
  assert.equal(store.ensure("k2", "2026-11-01", "2026-11-30"), true);
  pending.shift()!.reject(new Error("boom"));
  await Promise.resolve();
  assert.equal(store.entry("k2")?.error, "boom");
  store.invalidate();
  assert.deepEqual(store.entry("k1")?.data, freshData);
  assert.equal(store.entry("k1")?.at, 0);
  assert.equal(store.entry("k2"), undefined);
  assert.ok(changes > 0);
});
