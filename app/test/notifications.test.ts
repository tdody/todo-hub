import assert from "node:assert/strict";
import test from "node:test";
import type { Candidate, NotificationSettings, Run } from "../src/api.ts";
import {
  briefNotice, dailyDigestNotice, isUrgentCandidate, sourceFailNotices, sweepNotice,
} from "../src/notifications.ts";

const DEFAULTS: NotificationSettings = {
  mode: "each", sweep: true, morning: true, evening: true, source_fail: true, digest_hour: 9,
};

const cand = (over: Partial<Candidate>): Candidate => ({
  id: 1, run_id: 10, source: "slack", source_id: "C1:1", source_url: "https://example.com/1",
  title: "Send Q1 deck", signal: "ask", why: "Sam asked for it", excerpt: null, who: "Sam",
  client_label: "Globex", new_client_label: null, project: null, milestone: null, category: "writing",
  priority: 3, due_date: null, links: [], subtasks: [], steps: [], asked_on: null,
  possible_duplicate: null, duplicate_advice: null, duplicate_reason: null,
  reply_draft: null, prep_brief: {}, sender: "Sam", channel: "#general", team_key: null, team_reason: null,
  kind: "task", status: "pending", created_at: "2026-12-22T14:00:00Z", handled: null,
  ...over,
});

const okRun = (over: Partial<Run> = {}): Run => ({
  id: 10, status: "ok", finished_at: "2026-12-22T14:00:00Z", source_overview: [], ...over,
});

const SOURCE_NAMES = { gmail: "Email", slack: "Slack", hubspot: "HubSpot" };

test("sweepNotice filters run_id, skips non-ok/incomplete/stale runs, and orders urgent items first", () => {
  const now = new Date("2026-12-22T14:30:00Z");
  const items = [
    cand({ id: 1, title: "Normal task", priority: 3 }),
    cand({ id: 2, title: "Urgent task", priority: 1 }),
    cand({ id: 3, title: "Due tomorrow", priority: 4, due_date: "2026-12-23" }),
    cand({ id: 4, title: "Another normal", priority: 4 }),
    cand({ id: 5, run_id: 9, title: "Prior sweep task", priority: 1 }),
    cand({ id: 6, run_id: null, title: "Typed capture", priority: 1 }),
  ];

  // Only items from run_id 10 are counted; prior run and typed capture are excluded
  const n = sweepNotice(okRun(), items, now, DEFAULTS);
  assert.ok(n);
  assert.equal(n.key, "sweep-new-10");
  assert.equal(n.title, "TodoHub: 4 new tasks to review (2 urgent)");
  assert.equal(n.body, "Urgent task\nDue tomorrow\nNormal task\nand 1 more");

  // Single urgent task uses "urgent:" prefix and its why; single non-urgent with null why uses fallback
  const singleUrgent = sweepNotice(okRun(), [items[1]], now, DEFAULTS);
  assert.equal(singleUrgent?.title, "TodoHub: urgent: Urgent task");
  assert.equal(singleUrgent?.body, "Sam asked for it");
  const singlePlain = sweepNotice(okRun(), [cand({ id: 7, title: "Review notes", priority: 3, why: null })], now, DEFAULTS);
  assert.equal(singlePlain?.title, "TodoHub: Review notes");
  assert.equal(singlePlain?.body, "New task to review");

  // Unmatched run_id / typed-capture-only / empty list return null
  assert.equal(sweepNotice(okRun(), [items[4], items[5]], now, DEFAULTS), null);
  assert.equal(sweepNotice(okRun(), [], now, DEFAULTS), null);

  // Non-ok or incomplete runs return null
  assert.equal(sweepNotice(okRun({ status: "running" }), items, now, DEFAULTS), null);
  assert.equal(sweepNotice(okRun({ status: "error" }), items, now, DEFAULTS), null);
  assert.equal(sweepNotice(okRun({ finished_at: null }), items, now, DEFAULTS), null);
  assert.equal(sweepNotice({}, items, now, DEFAULTS), null);

  // Suppressed when sweep toggle is off, mode is digest/off, or run is stale (>3h)
  assert.equal(sweepNotice(okRun(), items, now, { ...DEFAULTS, sweep: false }), null);
  assert.equal(sweepNotice(okRun(), items, now, { ...DEFAULTS, mode: "digest" }), null);
  assert.equal(sweepNotice(okRun(), items, now, { ...DEFAULTS, mode: "off" }), null);
  assert.equal(sweepNotice(okRun(), items, new Date(now.getTime() + 4 * 3600_000), DEFAULTS), null);
  assert.equal(isUrgentCandidate({ priority: 4, due_date: "2026-12-25" }, now), false);
  assert.equal(isUrgentCandidate({ kind: "stale", priority: 1, due_date: "2026-12-22" }, now), false);
});

test("briefNotice respects morning/evening windows, off-window hours, toggles, mode, and weekends", () => {
  const tueMorning = new Date("2026-12-22T09:15:00");
  const tueEvening = new Date("2026-12-22T17:30:00");

  assert.equal(briefNotice(tueMorning, DEFAULTS)?.key, "brief-morning-2026-12-22");
  assert.equal(briefNotice(tueMorning, DEFAULTS)?.tab, "today");
  assert.equal(briefNotice(tueMorning, { ...DEFAULTS, morning: false }), null);
  assert.equal(briefNotice(tueEvening, DEFAULTS)?.key, "brief-evening-2026-12-22");
  assert.equal(briefNotice(tueEvening, DEFAULTS)?.tab, "today");
  assert.equal(briefNotice(tueEvening, { ...DEFAULTS, evening: false }), null);

  // Exact weekday off-window boundaries and both weekend days
  assert.equal(briefNotice(new Date("2026-12-22T07:59:00"), DEFAULTS), null);
  assert.equal(briefNotice(new Date("2026-12-22T11:00:00"), DEFAULTS), null);
  assert.equal(briefNotice(new Date("2026-12-22T14:00:00"), DEFAULTS), null);
  assert.equal(briefNotice(new Date("2026-12-22T20:00:00"), DEFAULTS), null);
  assert.equal(briefNotice(new Date("2026-12-26T09:15:00"), DEFAULTS), null); // Sat
  assert.equal(briefNotice(new Date("2026-12-27T09:15:00"), DEFAULTS), null); // Sun

  assert.equal(briefNotice(tueMorning, { ...DEFAULTS, mode: "digest" }), null);
  assert.equal(briefNotice(tueMorning, { ...DEFAULTS, mode: "off" }), null);

  // Follows custom working hours (7am-3pm -> morning 7..10, evening 14..17)
  const early = { morning_notice_hour: 7, plan_end_hour: 10, dusk_hour: 14 };
  assert.equal(briefNotice(new Date("2026-12-22T07:15:00"), DEFAULTS, early)?.key, "brief-morning-2026-12-22");
  assert.equal(briefNotice(new Date("2026-12-22T10:00:00"), DEFAULTS, early), null);
  assert.equal(briefNotice(new Date("2026-12-22T14:15:00"), DEFAULTS, early)?.key, "brief-evening-2026-12-22");
  assert.equal(briefNotice(new Date("2026-12-22T17:15:00"), DEFAULTS, early), null);
});

test("sourceFailNotices alerts only when mode is each, source_fail is on, and sweep is not running", () => {
  const now = new Date("2026-12-22T10:00:00");
  const run = okRun({
    source_overview: [
      { source: "gmail", ok: false, detail: "Sign-in expired.", fail_streak: 2, failing_since: "2026-12-22T08:00:00Z" },
      { source: "slack", ok: false, detail: "Transient error", fail_streak: 1, failing_since: "2026-12-22T10:00:00Z" },
    ],
  });
  const notices = sourceFailNotices(run, now, SOURCE_NAMES, () => "8:00am", DEFAULTS);
  assert.equal(notices.length, 1);
  assert.equal(notices[0].key, "source-fail-gmail-2026-12-22");
  assert.equal(notices[0].title, "TodoHub: Email keeps failing");
  assert.match(notices[0].body, /Sign-in expired\. Failed 2 sweeps in a row, since 8:00am/);

  assert.deepEqual(sourceFailNotices({ ...run, status: "running" }, now, SOURCE_NAMES, () => "8:00am", DEFAULTS), []);
  assert.deepEqual(sourceFailNotices(run, now, SOURCE_NAMES, () => "8:00am", { ...DEFAULTS, source_fail: false }), []);
  assert.deepEqual(sourceFailNotices(run, now, SOURCE_NAMES, () => "8:00am", { ...DEFAULTS, mode: "digest" }), []);
});

test("dailyDigestNotice enforces exact 3-hour window and formats single/multi task and failing-source summaries", () => {
  const prefs: NotificationSettings = { ...DEFAULTS, mode: "digest", digest_hour: 9 };
  const tue930 = new Date("2026-12-22T09:30:00");
  const sat930 = new Date("2026-12-26T09:30:00");
  const oneFailRun = okRun({
    source_overview: [{ source: "gmail", ok: false, detail: "Auth expired", fail_streak: 3 }],
  });
  const twoFailRun = okRun({
    source_overview: [
      { source: "gmail", ok: false, detail: "Auth expired", fail_streak: 3 },
      { source: "slack", ok: false, detail: "Token revoked", fail_streak: 2 },
    ],
  });
  const pending = [
    cand({ id: 1, title: "Regular follow-up", priority: 3 }),
    cand({ id: 2, title: "Fix urgent bug", priority: 2 }),
  ];

  // Mode, exact 3-hour cutoff (11:59 fires, 12:00 does not), 21:00 late-evening window, and running sweep guard
  assert.equal(dailyDigestNotice(tue930, pending, oneFailRun, SOURCE_NAMES, "weekdays", DEFAULTS), null);
  assert.equal(dailyDigestNotice(new Date("2026-12-22T08:59:00"), pending, oneFailRun, SOURCE_NAMES, "weekdays", prefs), null);
  assert.ok(dailyDigestNotice(new Date("2026-12-22T11:59:00"), pending, oneFailRun, SOURCE_NAMES, "weekdays", prefs));
  assert.equal(dailyDigestNotice(new Date("2026-12-22T12:00:00"), pending, oneFailRun, SOURCE_NAMES, "weekdays", prefs), null);
  assert.ok(dailyDigestNotice(new Date("2026-12-22T23:30:00"), pending, oneFailRun, SOURCE_NAMES, "weekdays", { ...prefs, digest_hour: 21 }));
  assert.equal(dailyDigestNotice(tue930, pending, { ...oneFailRun, status: "running" }, SOURCE_NAMES, "weekdays", prefs), null);

  // Weekend skipped for weekday/undefined schedule, included for "every day"
  assert.equal(dailyDigestNotice(sat930, pending, oneFailRun, SOURCE_NAMES, "weekdays", prefs), null);
  assert.equal(dailyDigestNotice(sat930, pending, oneFailRun, SOURCE_NAMES, undefined, prefs), null);
  assert.ok(dailyDigestNotice(sat930, pending, oneFailRun, SOURCE_NAMES, "every day", prefs));

  // Combined tasks + failing sources
  const both = dailyDigestNotice(tue930, pending, oneFailRun, SOURCE_NAMES, "weekdays", prefs);
  assert.equal(both?.key, "daily-digest-2026-12-22");
  assert.equal(both?.title, "TodoHub: 2 tasks to review (1 urgent)");
  assert.equal(both?.body, "Fix urgent bug\nRegular follow-up\nFailing: Email (check Settings → Sources)");

  // Singular task & >3 pending tasks ("and 1 more")
  const single = dailyDigestNotice(tue930, [pending[0]], okRun(), SOURCE_NAMES, "weekdays", prefs);
  assert.equal(single?.title, "TodoHub: 1 task to review");
  const many = dailyDigestNotice(tue930, [
    pending[0], pending[1], cand({ id: 3, title: "Third task" }), cand({ id: 4, title: "Fourth task" }),
  ], okRun(), SOURCE_NAMES, "weekdays", prefs);
  assert.equal(many?.body, "Fix urgent bug\nRegular follow-up\nThird task\nand 1 more");

  // Failing sources only (single and multiple)
  const failOne = dailyDigestNotice(tue930, [], oneFailRun, SOURCE_NAMES, "weekdays", prefs);
  assert.equal(failOne?.title, "TodoHub: Email keeps failing");
  assert.equal(failOne?.body, "Failing: Email (check Settings → Sources)");
  const failTwo = dailyDigestNotice(tue930, [], twoFailRun, SOURCE_NAMES, "weekdays", prefs);
  assert.equal(failTwo?.title, "TodoHub: 2 sources keep failing");
  assert.equal(failTwo?.body, "Failing: Email, Slack (check Settings → Sources)");

  // Clear inbox + healthy sources
  const clear = dailyDigestNotice(tue930, [], okRun(), SOURCE_NAMES, "weekdays", prefs);
  assert.equal(clear?.title, "TodoHub: daily summary");
  assert.equal(clear?.body, "Your Inbox is clear. Open Today for your plan.");
});
