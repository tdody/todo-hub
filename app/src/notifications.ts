// Notification rules and copy, free of DOM and Tauri APIs so node --test can test every branch
// (app/test/notifications.test.ts). Uses type-only imports from ./api, which Node strips.
import type { Candidate, NotificationSettings, Run, Schedule, WorkdaySettings } from "./api";

export interface Notice {
  key: string;
  title: string;
  body: string;
  tab?: "today";      // the tab that a click opens
}

const SWEEP_NOTICE_HOURS = 3;   // a sweep older than this isn't news any more (the app was closed)
const FAIL_STREAK_ALERT = 2;    // sweeps in a row a source must fail before alerting
const DIGEST_WINDOW_HOURS = 3;  // grace window after digest_hour in case the Mac woke up late
const URGENT_DUE_DAYS = 2;      // due today, tomorrow, or the day after

function localDay(now: Date, offsetDays = 0): string {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offsetDays);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Urgent = priority urgent or high, or due within two days (today, tomorrow, the day after).
 *  Weekly stale-issue housekeeping cards are never urgent alerts. */
export function isUrgentCandidate(c: Pick<Candidate, "priority" | "due_date"> & Partial<Pick<Candidate, "kind">>, now: Date): boolean {
  if (c.kind === "stale") return false;
  return c.priority === 1 || c.priority === 2 || (!!c.due_date && c.due_date <= localDay(now, URGENT_DUE_DAYS));
}

/** One notification per sweep that added tasks, when mode is "each" and sweep notices are on. */
export function sweepNotice(
  run: Run,
  pending: Candidate[],
  now: Date,
  prefs: NotificationSettings,
): Notice | null {
  if (prefs.mode !== "each" || !prefs.sweep) return null;
  if (run.status !== "ok" || !run.id || !run.finished_at) return null;
  if (now.getTime() - Date.parse(run.finished_at) > SWEEP_NOTICE_HOURS * 3600_000) return null;
  const fresh = pending.filter((c) => c.run_id === run.id);
  if (!fresh.length) return null;
  const urgent = fresh.filter((c) => isUrgentCandidate(c, now));
  const ordered = [...urgent, ...fresh.filter((c) => !isUrgentCandidate(c, now))];
  const title = fresh.length === 1
    ? `TodoHub: ${urgent.length ? "urgent: " : ""}${fresh[0].title}`
    : `TodoHub: ${fresh.length} new tasks to review${urgent.length ? ` (${urgent.length} urgent)` : ""}`;
  const body = fresh.length === 1
    ? fresh[0].why ?? "New task to review"
    : ordered.slice(0, 3).map((c) => c.title).join("\n") + (fresh.length > 3 ? `\nand ${fresh.length - 3} more` : "");
  return { key: `sweep-new-${run.id}`, title, body };
}

/** Weekday morning brief or evening wrap-up reminder (following working hours), when mode is "each" and that kind is on. */
export function briefNotice(
  now: Date,
  prefs: NotificationSettings,
  workday?: Pick<WorkdaySettings, "morning_notice_hour" | "plan_end_hour" | "dusk_hour">,
): Notice | null {
  if (prefs.mode !== "each") return null;
  if (now.getDay() === 0 || now.getDay() === 6) return null;
  const todayIso = localDay(now);
  const hour = now.getHours();
  const morningStart = workday?.morning_notice_hour ?? 8;
  const morningEnd = workday?.plan_end_hour ?? 11;
  const eveningStart = workday?.dusk_hour ?? 17;
  const eveningEnd = Math.min(24, eveningStart + 3);
  if (prefs.morning && hour >= morningStart && hour < morningEnd) {
    return {
      key: `brief-morning-${todayIso}`,
      title: "TodoHub: morning brief",
      body: "Today's meetings, what's due, and a suggested plan are in the Today tab.",
      tab: "today",
    };
  }
  if (prefs.evening && hour >= eveningStart && hour < eveningEnd) {
    return {
      key: `brief-evening-${todayIso}`,
      title: "TodoHub: wrap up your day",
      body: "See what got done and move the rest to tomorrow in the Today tab.",
      tab: "today",
    };
  }
  return null;
}

/** One notice per failing source (2+ sweeps in a row, once per day), when mode is "each" and source_fail is on. */
export function sourceFailNotices(
  run: Run,
  now: Date,
  sourceNames: Record<string, string>,
  formatWhen: (iso: string) => string,
  prefs: NotificationSettings,
): Notice[] {
  if (prefs.mode !== "each" || !prefs.source_fail) return [];
  if (run.status === "running") return [];
  const todayIso = localDay(now);
  const out: Notice[] = [];
  for (const o of run.source_overview ?? []) {
    if ((o.fail_streak ?? 0) < FAIL_STREAK_ALERT) continue;
    const name = sourceNames[o.source] ?? o.source;
    out.push({
      key: `source-fail-${o.source}-${todayIso}`,
      title: `TodoHub: ${name} keeps failing`,
      body: `${(o.detail ?? "It reported a problem").replace(/\.$/, "")}. Failed ${o.fail_streak} sweeps in a row`
        + `${o.failing_since ? `, since ${formatWhen(o.failing_since)}` : ""}. Check it in Settings → Sources.`,
    });
  }
  return out;
}

/** One daily digest notification at ``prefs.digest_hour`` (3-hour window), when mode is "digest". */
export function dailyDigestNotice(
  now: Date,
  pending: Candidate[],
  run: Run,
  sourceNames: Record<string, string>,
  scheduleDays: Schedule["days"] | undefined,
  prefs: NotificationSettings,
): Notice | null {
  if (prefs.mode !== "digest") return null;
  if (run.status === "running") return null;
  const isWeekend = now.getDay() === 0 || now.getDay() === 6;
  if (isWeekend && scheduleDays !== "every day") return null;
  const hour = now.getHours();
  if (hour < prefs.digest_hour || hour >= prefs.digest_hour + DIGEST_WINDOW_HOURS) return null;

  const urgent = pending.filter((c) => isUrgentCandidate(c, now));
  const ordered = [...urgent, ...pending.filter((c) => !isUrgentCandidate(c, now))];
  const failing = (run.source_overview ?? [])
    .filter((o) => (o.fail_streak ?? 0) >= FAIL_STREAK_ALERT)
    .map((o) => sourceNames[o.source] ?? o.source);

  const title = pending.length
    ? `TodoHub: ${pending.length} ${pending.length === 1 ? "task" : "tasks"} to review${urgent.length ? ` (${urgent.length} urgent)` : ""}`
    : failing.length
      ? `TodoHub: ${failing.length === 1 ? `${failing[0]} keeps failing` : `${failing.length} sources keep failing`}`
      : "TodoHub: daily summary";

  const lines: string[] = [];
  if (pending.length) {
    lines.push(...ordered.slice(0, 3).map((c) => c.title));
    if (pending.length > 3) lines.push(`and ${pending.length - 3} more`);
  }
  if (failing.length) {
    lines.push(`Failing: ${failing.join(", ")} (check Settings → Sources)`);
  }
  if (!lines.length) {
    lines.push("Your Inbox is clear. Open Today for your plan.");
  }

  return { key: `daily-digest-${localDay(now)}`, title, body: lines.join("\n") };
}
