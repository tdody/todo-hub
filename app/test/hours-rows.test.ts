// npm test: Node runs this TypeScript file as it is (no build step, no test package).
import { test } from "node:test";
import assert from "node:assert/strict";
import { byClient, itemSource, meetingMinutes, reportByClient, reportLead, source, sources, startHours } from "../src/hours-rows.ts";
import type { HoursRow, ReportRow } from "../src/hours-rows.ts";

const row = (client: string, hours: number, more: Partial<HoursRow> = {}): HoursRow =>
  ({ identifier: "ENG-1", folder: "", title: "", client, project: null, kind: "measured", hours, prompts: 4, ...more });

test("a day's rows by client: clients by hours, then Internal, then No ticket", () => {
  const groups = byClient([row("No ticket", 3, { identifier: "", folder: "~/dev/notes" }), row("Internal", 5), row("Hooli", 1),
    row("Globex", 1.5), row("Globex", 0.25, { kind: "assumed", prompts: 0 })]);
  assert.deepEqual(groups.map((g) => [g.client, g.hours, g.rows.length]),
    [["Globex", 1.75, 2], ["Hooli", 1, 1], ["Internal", 5, 1], ["No ticket", 3, 1]]);
});

test("the sources of a client and of a row", () => {
  const [globex, loose] = byClient([row("Globex", 1.5, { prompts: 18 }), row("Globex", 0.25, { kind: "assumed", prompts: 0 }),
    row("No ticket", 1, { identifier: "", folder: "~/dev/notes", prompts: 1 })]);
  assert.equal(sources(globex), "2 tickets · 18 prompts · 1 with no trace");
  assert.equal(sources(loose), "1 prompt in ~/dev/notes");
  loose.rows.push(row("No ticket", 1, { identifier: "", folder: "~/dev/api", prompts: 2 }));
  assert.equal(sources(loose), "3 prompts in 2 folders");
  assert.equal(sources(byClient([row("Hooli", 0.25, { kind: "assumed", prompts: 0 })])[0]), "1 ticket · 1 with no trace");
  assert.equal(source(globex.rows[0]), "18 prompts");
  assert.equal(source(globex.rows[1]), "No trace: the default, 15 min");
});

test("a field starts at the estimate to the quarter hour, and a small estimate is not 0", () => {
  assert.deepEqual([0, 0.05, 0.3, 1.13, 1.9].map(startHours), [0, 0.25, 0.25, 1.25, 2]);
});

test("the minutes of the meetings that have an end", () => {
  assert.equal(meetingMinutes([{ start: "09:30", end: "10:15", title: "a" }, { start: "13:00", end: null, title: "b" },
    { start: "15:00", end: "16:00", title: "c" }]), 105);
});

test("a period's rows by client, with each ticket and folder over its days", () => {
  const on = (day: string, client: string, hours: number, more: Partial<ReportRow> = {}): ReportRow => ({ ...row(client, hours, more), day, confirmed: false, ...more });
  const groups = reportByClient([on("2026-12-14", "Globex", 2, { prompts: 10 }), on("2026-12-15", "Globex", 1.5, { prompts: 5, confirmed: true }),
    on("2026-12-15", "Globex", 0.25, { identifier: "ENG-2", kind: "assumed", prompts: 0, confirmed: true }),
    on("2026-12-15", "Hooli", 1, { identifier: "", kind: "answer", prompts: 0, confirmed: true }),
    on("2026-12-14", "Internal", 4), on("2026-12-14", "No ticket", 0.5, { identifier: "", folder: "~/dev/notes", prompts: 2 })]);
  assert.deepEqual(groups.map((g) => [g.client, g.hours, g.confirmed, g.tickets]),
    [["Globex", 3.75, 1.75, 2], ["Hooli", 1, 1, 0], ["Internal", 4, 0, 1], ["No ticket", 0.5, 0, 0]]);
  assert.deepEqual(groups[0].items, [{ identifier: "ENG-1", folder: "", title: "", hours: 3.5, prompts: 15, days: 2 },
    { identifier: "ENG-2", folder: "", title: "", hours: 0.25, prompts: 0, days: 1 }]);
  assert.deepEqual([...groups[0].items, groups[1].items[0], groups[3].items[0]].map(itemSource),
    ["15 prompts on 2 days", "No trace: the default, 15 min", "No trace: hours you gave", "2 prompts on 1 day"]);
  assert.equal(reportLead(groups, "this week", 1, 2), "About 9.3 hours this week: 4.8 for 2 clients. Globex has the most: 3.8. You answered 1 of 2 days in Wrap my day.");
  assert.equal(reportLead(groups.slice(1, 3), "last week", 1, 1), "About 5 hours last week: 1 for Hooli. You answered 1 of 1 day in Wrap my day.");
  assert.equal(reportLead(groups.slice(2), "in October", 0, 1), "About 4.5 hours in October, none for a client. You answered 0 of 1 day in Wrap my day.");
  assert.equal(reportLead([], "this month", 0, 0), "TodoHub found no trace of your work this month.");
});

