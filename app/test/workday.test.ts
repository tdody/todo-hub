import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { AgendaEvent, TodayItem } from "../src/api.ts";
import {
  DEFAULT_WORKDAY,
  blocksFromToday,
  fitFor,
  freeMinutesToday,
  freeWindows,
  nextFreeSlot,
  planBlocks,
  planFit,
} from "../src/workday.ts";

function localAt(hh: number, mm: number): Date {
  return new Date(2026, 10, 5, hh, mm, 0, 0);
}

const SAMPLE_AGENDA: AgendaEvent[] = [
  { start: "09:30", end: "10:00", title: "Standup", link: null, external: false },
  { start: "11:00", end: "12:00", title: "Globex review", link: null, external: true },
  { start: "14:00", end: "15:00", title: "Design sync", link: null, external: false },
];

describe("freeWindows & freeMinutesToday", () => {
  it("uses configured working hours and lunch without double-subtracting lunch meetings", () => {
    const now = localAt(8, 30);
    const lunchMeeting: AgendaEvent[] = [{ start: "12:00", end: "12:30", title: "Working lunch", link: null, external: false }];
    assert.equal(freeMinutesToday(lunchMeeting, DEFAULT_WORKDAY, now), 570 - 60);

    const early = { start: "07:00", end: "15:00", lunch_start: "11:30", lunch_minutes: 30 };
    assert.equal(freeMinutesToday([], early, localAt(7, 0)), 450);

    const noLunch = { start: "07:00", end: "15:00", lunch_start: "12:00", lunch_minutes: 0 };
    assert.equal(freeMinutesToday([], noLunch, localAt(7, 0)), 480);
  });

  it("excludes already-blocked Today items on the same day", () => {
    const now = localAt(9, 0);
    const todayIso = "2026-11-05";
    const items: TodayItem[] = [
      { issue_id: "i1", position: 0, event_start: localAt(10, 0).toISOString(), event_minutes: 60, event_link: null },
      { issue_id: "i2", position: 1, event_start: new Date(2026, 10, 4, 10, 0).toISOString(), event_minutes: 60, event_link: null },
    ];
    const blocks = blocksFromToday(items, todayIso);
    assert.equal(blocks.length, 1);
    const ws = freeWindows(SAMPLE_AGENDA, DEFAULT_WORKDAY, now, blocks);
    // 09:00-09:30 (30m before Standup), 13:00-14:00 (60m before Design sync), 15:00-18:00 (180m)
    assert.deepEqual(
      ws.map((w) => [w.from, w.to, w.before]),
      [
        [540, 570, "Standup"],
        [780, 840, "Design sync"],
        [900, 1080, null],
      ],
    );
  });

  it("returns null freeMinutesToday when agenda has not been read", () => {
    assert.equal(freeMinutesToday(null, DEFAULT_WORKDAY, localAt(9, 0)), null);
  });
});

describe("nextFreeSlot & fitFor", () => {
  it("skips a meeting in progress and picks the first gap long enough", () => {
    // At 09:35 inside 09:30-10:00 Standup, 60m fits 10:00-11:00; 90m skips 10:00-11:00 and 13:00-14:00 to land at 15:00.
    const now = localAt(9, 35);
    const slot60 = nextFreeSlot(60, SAMPLE_AGENDA, DEFAULT_WORKDAY, now);
    assert.equal(slot60.fits, true);
    assert.equal(slot60.start, "10:00");

    const slot90 = nextFreeSlot(90, SAMPLE_AGENDA, DEFAULT_WORKDAY, now);
    assert.equal(slot90.fits, true);
    assert.equal(slot90.start, "15:00");
  });

  it("reports fits=false and falls back to nextHalfHour when no stretch is long enough", () => {
    const early = { start: "07:00", end: "15:00", lunch_start: "12:00", lunch_minutes: 60 };
    const slot = nextFreeSlot(120, SAMPLE_AGENDA, early, localAt(13, 10));
    assert.equal(slot.fits, false);
    assert.equal(slot.start, "13:30");

    const fit = fitFor(120, SAMPLE_AGENDA, early, localAt(13, 10));
    assert.ok(fit);
    assert.equal(fit.over, true);
    assert.match(fit.text, /no free stretch that long today/);
  });

  it("respects custom workday end in fitFor", () => {
    const early = { start: "07:00", end: "15:00", lunch_start: "11:30", lunch_minutes: 30 };
    const fit = fitFor(45, [], early, localAt(14, 0));
    assert.ok(fit);
    assert.equal(fit.over, false);
    assert.equal(fit.start, "14:00");
    assert.match(fit.text, /fits the 1 h before the end of the day/);
  });
});

describe("planFit", () => {
  it("compares unblocked estimated minutes to remaining free time and flags overflow", () => {
    const summary = planFit(
      [
        { minutes: 90, blocked: false },
        { minutes: 120, blocked: false },
        { minutes: 60, blocked: true }, // already blocked: excluded from remaining unblocked load
        { minutes: null, blocked: false },
      ],
      180,
    );
    assert.equal(summary.plannedMinutes, 210);
    assert.equal(summary.overBy, 30);
    assert.equal(summary.fits, false);
    assert.equal(summary.estimatedCount, 2);
    assert.equal(summary.unestimatedCount, 1);
  });
});

describe("planBlocks", () => {
  it("packs multiple tasks into consecutive free gaps around meetings, lunch, and existing blocks", () => {
    const now = localAt(9, 0);
    const existing = [{ from: 13 * 60, to: 14 * 60, title: "focus block" }];
    const tasks = [
      { id: "1", identifier: "ENG-1", title: "Short fix", minutes: 30 },
      { id: "2", identifier: "ENG-2", title: "Deep dive", minutes: 120 },
      { id: "3", identifier: "ENG-3", title: "Review doc", minutes: 45 },
      { id: "4", identifier: "ENG-4", title: "Huge project", minutes: 180 },
    ];
    // Free stretches: 09:00-09:30 (30m), 10:00-11:00 (60m), 15:00-18:00 (180m)
    const placed = planBlocks(tasks, SAMPLE_AGENDA, DEFAULT_WORKDAY, now, existing);
    assert.deepEqual(
      placed.map((p) => ({ id: p.id, start: p.start, minutes: p.minutes, fits: p.fits, checked: p.checked })),
      [
        { id: "1", start: "09:00", minutes: 30, fits: true, checked: true },
        { id: "2", start: "15:00", minutes: 120, fits: true, checked: true },
        { id: "3", start: "10:00", minutes: 45, fits: true, checked: true },
        { id: "4", start: "09:30", minutes: 180, fits: false, checked: false },
      ],
    );
  });
});
