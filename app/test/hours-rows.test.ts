// npm test: Node runs this TypeScript file as it is (no build step, no test package).
import { test } from "node:test";
import assert from "node:assert/strict";
import type { HoursDay, HoursRow, ReportRow } from "../src/api.ts";
import {
  addGroup, byClient, clampHours, createStepLifecycle, formatHours, INTERNAL, itemSource, meetingMinutes, missingClients,
  reportByClient, reportLead, savePayload, source, sources, startHours, stepState, stepTotal,
} from "../src/hours-rows.ts";

const row = (client: string, hours: number, more: Partial<HoursRow> = {}): HoursRow =>
  ({ identifier: "ENG-1", folder: "", title: "", client, project: null, kind: "measured", hours, prompts: 4, ...more });

test("a day's rows by client: clients by hours, then Internal, then No ticket", () => {
  const groups = byClient([row("No ticket", 3, { identifier: "", folder: "~/dev/notes" }), row("Internal", 5), row("Hooli", 1),
    row("Globex", 1.5), row("Globex", 0.25, { kind: "assumed", prompts: 0 })]);
  assert.deepEqual(groups.map((g) => [g.client, g.hours, g.rows.length]),
    [["Globex", 1.75, 2], ["Hooli", 1, 1], ["Internal", 5, 1], ["No ticket", 3, 1]]);
  assert.deepEqual(byClient([]), []);
});

test("the sources of a client and of a row", () => {
  const [globex, loose] = byClient([row("Globex", 1.5, { prompts: 18 }), row("Globex", 0.25, { kind: "assumed", prompts: 0 }),
    row("No ticket", 1, { identifier: "", folder: "~/dev/notes", prompts: 1 })]);
  assert.equal(sources(globex), "2 tickets · 18 prompts · 1 with no trace");
  assert.equal(sources(loose), "1 prompt in ~/dev/notes");
  loose.rows.push(row("No ticket", 1, { identifier: "", folder: "~/dev/api", prompts: 2 }));
  assert.equal(sources(loose), "3 prompts in 2 folders");
  assert.equal(sources(byClient([row("Hooli", 0.25, { kind: "assumed", prompts: 0 })])[0]), "1 ticket · 1 with no trace");
  assert.equal(sources(byClient([row("Hooli", 1, { identifier: "", folder: "~/dev/notes", prompts: 5 })])[0]), "5 prompts");
  assert.equal(sources(byClient([row("Hooli", 1, { prompts: 4 })])[0]), "1 ticket · 4 prompts");
  assert.equal(source(globex.rows[0]), "18 prompts");
  assert.equal(source(globex.rows[1]), "No trace: the default, 15 min");
});

test("a field starts at the estimate to the quarter hour, clamped to [0.25, 24] when positive", () => {
  assert.deepEqual([0, 0.05, 0.3, 1.13, 1.9, 24, 24.25, 100].map(startHours), [0, 0.25, 0.25, 1.25, 2, 24, 24, 24]);
});

test("the minutes of the meetings that have an end", () => {
  assert.equal(meetingMinutes([{ start: "09:30", end: "10:15" }, { start: "13:00", end: null },
    { start: "15:00", end: "16:00" }]), 105);
  assert.equal(meetingMinutes([{ start: "23:30", end: "00:15" }]), 0);
  assert.equal(meetingMinutes([]), 0);
});

test("step state merges answers, preserves canonical order, drops 0h added clients, and computes totals", () => {
  const rows = [
    row("No ticket", 0.5, { identifier: "", folder: "~/dev/notes" }),
    row(INTERNAL, 1.1),
    row("Globex", 2.0),
  ];
  // 0-hour answer on estimated Globex is kept; 0-hour answer-only Stark is ignored; positive Hooli sorts before Internal/No ticket.
  const state = stepState(rows, { Globex: 0, Hooli: 1.5, Stark: 0 });
  assert.deepEqual(state.groups.map((g) => g.client), ["Globex", "Hooli", INTERNAL, "No ticket"]);
  assert.deepEqual(Object.fromEntries(state.fields), { Globex: 0, Hooli: 1.5, [INTERNAL]: 1, "No ticket": 0.5 });
  assert.equal(state.estimateTotal, 3.5);
  assert.equal(formatHours(stepTotal(state.fields.values())), "3");

  // Adding a new client puts it before Internal and No ticket; zeroing it removes it from savePayload while keeping estimated 0s.
  addGroup(state.groups, state.fields, "Initech", 0.5);
  assert.deepEqual(state.groups.map((g) => g.client), ["Globex", "Hooli", "Initech", INTERNAL, "No ticket"]);
  state.fields.set("Initech", 0);
  assert.deepEqual(savePayload(state.fields, state.estimated), { Globex: 0, Hooli: 1.5, [INTERNAL]: 1, "No ticket": 0.5 });

  // Adding Internal to a No-ticket-only day places Internal before No ticket.
  const onlyLoose = stepState([row("No ticket", 1, { identifier: "", folder: "~/dev/notes" })], {});
  assert.deepEqual(missingClients(["Globex"], onlyLoose.fields), ["Globex", INTERNAL]);
  addGroup(onlyLoose.groups, onlyLoose.fields, INTERNAL, 0.5);
  assert.deepEqual(onlyLoose.groups.map((g) => g.client), [INTERNAL, "No ticket"]);
  assert.deepEqual(missingClients(["Globex"], onlyLoose.fields), ["Globex"]);
});

test("clampHours and formatHours bound user input cleanly", () => {
  assert.deepEqual(["", "-3", "abc", "0", "1.25", "24", "30"].map(clampHours), [0, 0, 0, 0, 1.25, 24, 24]);
  assert.equal(formatHours(0.1 + 0.2), "0.3");
});

test("async step lifecycle closes once and handles mid-load/mid-save dismissal and save failure", async () => {
  const day: HoursDay = { rows: [], answers: {}, meetings: [], error: null };

  // 1. Dismissing while load is pending suppresses both double-close and stale error toast when load rejects.
  let rejectLoad!: (e: unknown) => void;
  let closes = 0, fails = 0;
  const loadPending = createStepLifecycle(
    () => new Promise((_, rej) => { rejectLoad = rej; }),
    async () => ({}),
    { onFill: () => {}, onSaving: () => {}, onSaved: () => {}, onFail: () => { fails++; }, onClose: () => { closes++; } },
  );
  loadPending.start();
  loadPending.close();
  loadPending.close();
  rejectLoad(new Error("network"));
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(closes, 1);
  assert.equal(fails, 0);

  // 2. Dismissing while save is pending closes once and skips onSaved when save resolves.
  let resolveSave!: () => void;
  let saved = 0;
  closes = 0;
  const savePending = createStepLifecycle(
    async () => day,
    () => new Promise<void>((res) => { resolveSave = res; }),
    { onFill: () => {}, onSaving: () => {}, onSaved: () => { saved++; }, onFail: () => {}, onClose: () => { closes++; } },
  );
  const sub = savePending.submit({ Globex: 1 });
  savePending.close();
  resolveSave();
  await sub;
  assert.equal(closes, 1);
  assert.equal(saved, 0);

  // 3. Rejected save keeps dialog open (no close), re-enables saving, and reports the error.
  const savingStates: boolean[] = [];
  closes = 0;
  fails = 0;
  const saveFailed = createStepLifecycle(
    async () => day,
    async () => { throw new Error("422"); },
    { onFill: () => {}, onSaving: (s) => savingStates.push(s), onSaved: () => {}, onFail: () => { fails++; }, onClose: () => { closes++; } },
  );
  await saveFailed.submit({ Globex: 1 });
  assert.equal(closes, 0);
  assert.equal(fails, 1);
  assert.deepEqual(savingStates, [true, false]);
  assert.equal(saveFailed.isClosed(), false);
});

test("a period's rows by client, with each ticket and folder over its days", () => {
  const on = (day: string, client: string, hours: number, more: Partial<ReportRow> = {}): ReportRow => ({ ...row(client, hours), day, confirmed: false, ...more });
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
