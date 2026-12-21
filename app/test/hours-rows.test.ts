// npm test: Node runs this TypeScript file as it is (no build step, no test package).
import { test } from "node:test";
import assert from "node:assert/strict";
import { byClient, meetingMinutes, source, sources, startHours } from "../src/hours-rows.ts";
import type { HoursRow } from "../src/hours-rows.ts";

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
