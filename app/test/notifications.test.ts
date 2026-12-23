import assert from "node:assert/strict";
import test from "node:test";
import type { Candidate, NotificationSettings, Run } from "../src/api.ts";
import {
  briefNotice, dailyDigestNotice, DEFAULT_NOTIFICATIONS, isUrgentCandidate, sourceFailNotices, sweepNotice,
} from "../src/notifications.ts";

const cand = (over: Partial<Candidate>): Candidate => ({
  id: 1, run_id: 10, source: "slack", source_id: "C1:1", source_url: "https://example.com/1",
  title: "Send Q1 deck", signal: "ask", why: "Sam asked for it", excerpt: null, who: "Sam",
  client_label: "Globex", new_client_label: null, project: null, milestone: null, category: "writing",
  priority: 3, due_date: null, links: [], subtasks: [], steps: [], asked_on: null,
  possible_duplicate: null, duplicate_advice: null, duplicate_reason: null,
  reply_draft: null, sender: "Sam", channel: "#general", team_key: null, team_reason: null,
  kind: "task", status: "pending", created_at: "2026-12-22T14:00:00Z", handled: null,
  ...over,
});

const okRun = (over: Partial<Run> = {}): Run => ({
  id: 10, status: "ok", finished_at: "2026-12-22T14:00:00Z", source_overview: [], ...over,
});

const SOURCE_NAMES = { gmail: "Email", slack: "Slack", hubspot: "HubSpot" };

test("sweepNotice respects mode, sweep toggle, freshness cutoff, and urgent ordering", () => {
  const nowMs = Date.parse("2026-12-22T14:30:00Z");
  const items = [
    cand({ id: 1, title: "Normal task", priority: 3 }),
    cand({ id: 2, title: "Urgent task", priority: 1 }),
    cand({ id: 3, title: "Due tomorrow", priority: 4, due_date: "2026-12-23" }),
    cand({ id: 4, title: "Another normal", priority: 4 }),
  ];

  const n = sweepNotice(okRun(), items, nowMs, "2026-12-24", DEFAULT_NOTIFICATIONS);
  assert.ok(n);
  assert.equal(n.key, "sweep-new-10");
  assert.equal(n.title, "TodoHub: 4 new tasks to review (2 urgent)");
  assert.equal(n.body, "Urgent task\nDue tomorrow\nNormal task\nand 1 more");

  // Single urgent task uses its title and why
  const single = sweepNotice(okRun(), [items[1]], nowMs, "2026-12-24", DEFAULT_NOTIFICATIONS);
  assert.equal(single?.title, "TodoHub: urgent: Urgent task");
  assert.equal(single?.body, "Sam asked for it");

  // Suppressed when sweep toggle is off, mode is digest/off, or run is stale (>3h)
  assert.equal(sweepNotice(okRun(), items, nowMs, "2026-12-24", { ...DEFAULT_NOTIFICATIONS, sweep: false }), null);
  assert.equal(sweepNotice(okRun(), items, nowMs, "2026-12-24", { ...DEFAULT_NOTIFICATIONS, mode: "digest" }), null);
  assert.equal(sweepNotice(okRun(), items, nowMs, "2026-12-24", { ...DEFAULT_NOTIFICATIONS, mode: "off" }), null);
  assert.equal(sweepNotice(okRun(), items, nowMs + 4 * 3600_000, "2026-12-24", DEFAULT_NOTIFICATIONS), null);
  assert.equal(isUrgentCandidate({ priority: 4, due_date: "2026-12-25" }, "2026-12-24"), false);
});

test("briefNotice respects morning/evening toggles, mode, hours, and weekends", () => {
  const tueMorning = new Date("2026-12-22T09:15:00");
  const tueEvening = new Date("2026-12-22T17:30:00");
  const satMorning = new Date("2026-12-26T09:15:00");

  assert.equal(briefNotice(tueMorning, "2026-12-22", DEFAULT_NOTIFICATIONS)?.key, "brief-morning-2026-12-22");
  assert.equal(briefNotice(tueMorning, "2026-12-22", { ...DEFAULT_NOTIFICATIONS, morning: false }), null);
  assert.equal(briefNotice(tueEvening, "2026-12-22", DEFAULT_NOTIFICATIONS)?.key, "brief-evening-2026-12-22");
  assert.equal(briefNotice(tueEvening, "2026-12-22", { ...DEFAULT_NOTIFICATIONS, evening: false }), null);
  assert.equal(briefNotice(satMorning, "2026-12-26", DEFAULT_NOTIFICATIONS), null);
  assert.equal(briefNotice(tueMorning, "2026-12-22", { ...DEFAULT_NOTIFICATIONS, mode: "digest" }), null);
  assert.equal(briefNotice(tueMorning, "2026-12-22", { ...DEFAULT_NOTIFICATIONS, mode: "off" }), null);
});

test("sourceFailNotices alerts only when mode is each, source_fail is on, and sweep is not running", () => {
  const run = okRun({
    source_overview: [
      { source: "gmail", ok: false, detail: "Sign-in expired.", fail_streak: 2, failing_since: "2026-12-22T08:00:00Z" },
      { source: "slack", ok: false, detail: "Transient error", fail_streak: 1, failing_since: "2026-12-22T10:00:00Z" },
    ],
  });
  const notices = sourceFailNotices(run, "2026-12-22", SOURCE_NAMES, () => "8:00am", DEFAULT_NOTIFICATIONS);
  assert.equal(notices.length, 1);
  assert.equal(notices[0].key, "source-fail-gmail-2026-12-22");
  assert.equal(notices[0].title, "TodoHub: Email keeps failing");
  assert.match(notices[0].body, /Sign-in expired\. Failed 2 sweeps in a row, since 8:00am/);

  assert.deepEqual(sourceFailNotices({ ...run, status: "running" }, "2026-12-22", SOURCE_NAMES, () => "8:00am", DEFAULT_NOTIFICATIONS), []);
  assert.deepEqual(sourceFailNotices(run, "2026-12-22", SOURCE_NAMES, () => "8:00am", { ...DEFAULT_NOTIFICATIONS, source_fail: false }), []);
  assert.deepEqual(sourceFailNotices(run, "2026-12-22", SOURCE_NAMES, () => "8:00am", { ...DEFAULT_NOTIFICATIONS, mode: "digest" }), []);
});

test("dailyDigestNotice fires once in the digest hour window and summarizes pending tasks and failing sources", () => {
  const prefs: NotificationSettings = { ...DEFAULT_NOTIFICATIONS, mode: "digest", digest_hour: 9 };
  const tue930 = new Date("2026-12-22T09:30:00");
  const tue830 = new Date("2026-12-22T08:30:00");
  const tue1300 = new Date("2026-12-22T13:00:00");
  const sat930 = new Date("2026-12-26T09:30:00");
  const run = okRun({
    source_overview: [{ source: "gmail", ok: false, detail: "Auth expired", fail_streak: 3 }],
  });
  const pending = [
    cand({ id: 1, title: "Regular follow-up", priority: 3 }),
    cand({ id: 2, title: "Fix urgent bug", priority: 2 }),
  ];

  // Outside window or wrong mode or running sweep -> null
  assert.equal(dailyDigestNotice(tue930, "2026-12-22", "2026-12-24", pending, run, SOURCE_NAMES, "weekdays", DEFAULT_NOTIFICATIONS), null);
  assert.equal(dailyDigestNotice(tue830, "2026-12-22", "2026-12-24", pending, run, SOURCE_NAMES, "weekdays", prefs), null);
  assert.equal(dailyDigestNotice(tue1300, "2026-12-22", "2026-12-24", pending, run, SOURCE_NAMES, "weekdays", prefs), null);
  assert.equal(dailyDigestNotice(tue930, "2026-12-22", "2026-12-24", pending, { ...run, status: "running" }, SOURCE_NAMES, "weekdays", prefs), null);

  // Weekend skipped for weekday schedule, included for "every day"
  assert.equal(dailyDigestNotice(sat930, "2026-12-26", "2026-12-28", pending, run, SOURCE_NAMES, "weekdays", prefs), null);
  assert.ok(dailyDigestNotice(sat930, "2026-12-26", "2026-12-28", pending, run, SOURCE_NAMES, "every day", prefs));

  // Combined tasks + failing sources
  const both = dailyDigestNotice(tue930, "2026-12-22", "2026-12-24", pending, run, SOURCE_NAMES, "weekdays", prefs);
  assert.equal(both?.key, "daily-digest-2026-12-22");
  assert.equal(both?.title, "TodoHub: 2 tasks to review (1 urgent)");
  assert.equal(both?.body, "Fix urgent bug\nRegular follow-up\nFailing: Email (check Settings → Sources)");

  // Failing sources only
  const failOnly = dailyDigestNotice(tue930, "2026-12-22", "2026-12-24", [], run, SOURCE_NAMES, "weekdays", prefs);
  assert.equal(failOnly?.title, "TodoHub: Email keeps failing");
  assert.equal(failOnly?.body, "Failing: Email (check Settings → Sources)");

  // Clear inbox + healthy sources
  const clear = dailyDigestNotice(tue930, "2026-12-22", "2026-12-24", [], okRun(), SOURCE_NAMES, "weekdays", prefs);
  assert.equal(clear?.title, "TodoHub: daily summary");
  assert.equal(clear?.body, "Your Inbox is clear. Open Today for your plan.");
});
