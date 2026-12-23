import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { AgendaEvent, TodayItem } from "../src/api.ts";
import {
  DEFAULT_WORKDAY,
  blockLength,
  blockedIssueIds,
  blocksFromToday,
  clock12,
  fitFor,
  freeMinutesToday,
  freeWindows,
  hm12,
  nextFreeSlot,
  planBlocks,
  planFit,
  slotConflict,
} from "../src/workday.ts";

function localAt(hh: number, mm: number): Date {
  return new Date(2026, 10, 5, hh, mm, 0, 0);
}

const SAMPLE_AGENDA: AgendaEvent[] = [
  { start: "09:30", end: "10:00", title: "Standup", link: null, external: false },
  { start: "11:00", end: "12:00", title: "Globex review", link: null, external: true },
  { start: "14:00", end: "15:00", title: "Design sync", link: null, external: false },
];

describe("time formatting & blockLength", () => {
  it("formats compact 12-hour times without AM/PM and full 12-hour clock strings", () => {
    assert.equal(hm12("00:05"), "12:05");
    assert.equal(hm12("16:00"), "4:00");
    assert.equal(clock12("08:30"), "8:30 AM");
    assert.equal(clock12("16:00"), "4:00 PM");
  });

  it("rounds and clamps blockLength to 15..180 min with a 60 min default", () => {
    assert.equal(blockLength(null), 60);
    assert.equal(blockLength(0), 60);
    assert.equal(blockLength(5), 15);
    assert.equal(blockLength(20), 30);
    assert.equal(blockLength(45), 45);
    assert.equal(blockLength(240), 180);
  });
});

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

  it("handles mid-day cutoffs, before-start clamping, after-hours zeroing, disjoint meetings, and existing blocks", () => {
    // Before workday start clamps to 08:30: 570m - Standup(30) - Globex(60) - Lunch(60) - Design(60) = 360m
    assert.equal(freeMinutesToday(SAMPLE_AGENDA, DEFAULT_WORKDAY, localAt(7, 45)), 360);
    // At 09:00: 540m - Standup(30) - Globex(60) - Lunch(60) - Design(60) = 330m (disjoint intervals)
    assert.equal(freeMinutesToday(SAMPLE_AGENDA, DEFAULT_WORKDAY, localAt(9, 0)), 330);
    // At 12:15 (mid-lunch): 345m left - remaining lunch(45) - Design(60) = 240m
    assert.equal(freeMinutesToday(SAMPLE_AGENDA, DEFAULT_WORKDAY, localAt(12, 15)), 240);
    // After workday end: 0m
    assert.equal(freeMinutesToday(SAMPLE_AGENDA, DEFAULT_WORKDAY, localAt(18, 5)), 0);
    // Subtracting existing focus blocks alongside meetings
    const blocks = [{ from: 15 * 60, to: 16 * 60, title: "focus block" }];
    assert.equal(freeMinutesToday(SAMPLE_AGENDA, DEFAULT_WORKDAY, localAt(12, 15), blocks), 180);
  });

  it("excludes already-blocked Today items on the same day", () => {
    const now = localAt(9, 0);
    const todayIso = "2026-11-05";
    const items: TodayItem[] = [
      { issue_id: "i1", position: 0, event_start: localAt(10, 0).toISOString(), event_minutes: 60, event_link: null },
      { issue_id: "i2", position: 1, event_start: new Date(2026, 10, 4, 10, 0).toISOString(), event_minutes: 60, event_link: null },
    ];
    assert.deepEqual([...blockedIssueIds(items)], ["i1", "i2"]);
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
    const now = localAt(9, 35);
    assert.deepEqual(nextFreeSlot(60, SAMPLE_AGENDA, DEFAULT_WORKDAY, now), { start: "10:00", fits: true });
    assert.deepEqual(nextFreeSlot(90, SAMPLE_AGENDA, DEFAULT_WORKDAY, now), { start: "15:00", fits: true });
  });

  it("respects working hours, lunch, and existing blocks even when agenda is null", () => {
    // At 12:05 during lunch with no agenda yet, skips lunch to 13:00.
    assert.deepEqual(nextFreeSlot(60, null, DEFAULT_WORKDAY, localAt(12, 5)), { start: "13:00", fits: true });
    // If 13:00-14:00 is already blocked, skips to 14:00.
    assert.deepEqual(
      nextFreeSlot(60, null, DEFAULT_WORKDAY, localAt(12, 5), [{ from: 13 * 60, to: 14 * 60 }]),
      { start: "14:00", fits: true },
    );
    // Past workday end, falls back to nextHalfHour with fits=false.
    assert.deepEqual(nextFreeSlot(60, null, DEFAULT_WORKDAY, localAt(18, 10)), { start: "18:30", fits: false });
  });

  it("reports fits=false and falls back to nextHalfHour when no stretch is long enough", () => {
    const early = { start: "07:00", end: "15:00", lunch_start: "12:00", lunch_minutes: 60 };
    assert.deepEqual(nextFreeSlot(120, SAMPLE_AGENDA, early, localAt(13, 10)), { start: "13:30", fits: false });

    const fit = fitFor(120, SAMPLE_AGENDA, early, localAt(13, 10));
    assert.ok(fit);
    assert.equal(fit.over, true);
    assert.match(fit.text, /no free stretch that long today/);
  });

  it("uses compact hm12 format without AM/PM and respects custom workday end in fitFor", () => {
    const early = { start: "07:00", end: "15:00", lunch_start: "11:30", lunch_minutes: 30 };
    const nowFit = fitFor(45, [], early, localAt(14, 0));
    assert.ok(nowFit);
    assert.equal(nowFit.over, false);
    assert.equal(nowFit.start, "14:00");
    assert.match(nowFit.text, /fits the 1 h before the end of the day/);

    const laterFit = fitFor(90, SAMPLE_AGENDA, DEFAULT_WORKDAY, localAt(10, 0));
    assert.ok(laterFit);
    assert.equal(laterFit.over, true);
    assert.match(laterFit.text, /fits 3:00–6:00, before the end of the day/);
  });
});

describe("planFit & slotConflict", () => {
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
    assert.deepEqual(summary, { plannedMinutes: 210, overBy: 30, fits: false });
  });

  it("detects conflicts against meetings, lunch, and sibling blocks", () => {
    assert.equal(slotConflict("09:15", 30, SAMPLE_AGENDA, DEFAULT_WORKDAY), "Overlaps Standup");
    assert.equal(slotConflict("12:15", 30, SAMPLE_AGENDA, DEFAULT_WORKDAY), "Overlaps lunch");
    assert.equal(slotConflict("10:00", 60, SAMPLE_AGENDA, DEFAULT_WORKDAY), null);
    assert.equal(
      slotConflict("10:30", 30, SAMPLE_AGENDA, DEFAULT_WORKDAY, [{ from: 10 * 60, to: 10 * 60 + 45, title: "ENG-1" }]),
      "Overlaps ENG-1",
    );
  });
});

describe("planBlocks", () => {
  it("packs multiple tasks sequentially inside the same stretch, consumes 15m tails, and drops <15m remainders", () => {
    const now = localAt(9, 0);
    const existing = [{ from: 13 * 60, to: 14 * 60, title: "focus block" }];
    // Free stretches: 09:00-09:30 (30m), 10:00-11:00 (60m), 15:00-18:00 (180m)
    const tasks = [
      { id: "1", identifier: "ENG-1", title: "Short fix", minutes: 30 },     // 09:00-09:30 (exhausts 09:00 stretch)
      { id: "2", identifier: "ENG-2", title: "Deep dive", minutes: 90 },     // 15:00-16:30 (leaves 16:30-18:00 = 90m)
      { id: "3", identifier: "ENG-3", title: "Unestimated", minutes: null }, // default 60m -> 10:00-11:00
      { id: "4", identifier: "ENG-4", title: "Follow-up", minutes: 75 },     // packs into SAME 15:00 stretch -> 16:30-17:45 (leaves 15m)
      { id: "5", identifier: "ENG-5", title: "Quick nudge", minutes: 10 },   // rounds to 15m -> consumes 17:45-18:00 tail
      { id: "6", identifier: "ENG-6", title: "Overflow", minutes: 15 },      // no room left -> fits: false
    ];
    const placed = planBlocks(tasks, SAMPLE_AGENDA, DEFAULT_WORKDAY, now, existing);
    assert.deepEqual(
      placed.map((p) => ({ id: p.id, start: p.start, minutes: p.minutes, fits: p.fits, checked: p.checked })),
      [
        { id: "1", start: "09:00", minutes: 30, fits: true, checked: true },
        { id: "2", start: "15:00", minutes: 90, fits: true, checked: true },
        { id: "3", start: "10:00", minutes: 60, fits: true, checked: true },
        { id: "4", start: "16:30", minutes: 75, fits: true, checked: true },
        { id: "5", start: "17:45", minutes: 15, fits: true, checked: true },
        { id: "6", start: "09:30", minutes: 15, fits: false, checked: false },
      ],
    );
  });

  it("respects working hours and lunch consistently when agenda is null", () => {
    // At 11:30 with no agenda, 11:30-12:00 (30m) fits a 30m task; a 60m task skips 12:00-13:00 lunch to 13:00.
    const placed = planBlocks(
      [
        { id: "1", identifier: "ENG-1", title: "Quick", minutes: 30 },
        { id: "2", identifier: "ENG-2", title: "Hour", minutes: null },
      ],
      null,
      DEFAULT_WORKDAY,
      localAt(11, 30),
    );
    assert.deepEqual(
      placed.map((p) => ({ id: p.id, start: p.start, minutes: p.minutes, fits: p.fits })),
      [
        { id: "1", start: "11:30", minutes: 30, fits: true },
        { id: "2", start: "13:00", minutes: 60, fits: true },
      ],
    );
  });
});
