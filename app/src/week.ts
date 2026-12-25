// The week ahead: the work due by the last working day of the week, against the free time until then.
// Free of DOM and Tauri APIs so node --test can test it (app/test/week.test.ts).
import type { Brief, Issue } from "./api";
import { addDays } from "./insights-range.ts";
import { formatDuration, freeMinutesToday } from "./workday.ts";
import type { WorkdayHours } from "./workday.ts";

export const DEFAULT_MINUTES = 30;        // for an issue with no estimate

export interface WeekAhead {
  last: string;                           // the last working day of the week
  due: { issue: Issue; minutes: number | null }[];      // late or due by then, by due date; null: no estimate
  work: number;                           // minutes
  free: number | null;                    // minutes; null while the calendar of a day is not known
  over: number;                           // minutes of work more than the free time
  toMove: Issue[];                        // what to move to next week so that the rest fits
}

/** Null when no working day is left. A sub-issue counts in its parent when that is due too, and a waiting issue does not count. */
export function weekAhead(issues: Issue[], brief: Pick<Brief, "day" | "week" | "estimates" | "waiting_state">, workday: WorkdayHours,
                          now = new Date()): WeekAhead | null {
  const last = brief.week.at(-1)?.day;
  if (!last) return null;
  const inWeek = issues.filter((i) => i.due_date && i.due_date <= last && i.state.name !== brief.waiting_state);
  const ids = new Set(inWeek.map((i) => i.id));
  const due = inWeek.filter((i) => !i.parent || !ids.has(i.parent.id)).sort((a, b) => a.due_date!.localeCompare(b.due_date!))
    .map((issue) => ({ issue, minutes: brief.estimates[issue.identifier] ?? null }));
  const time = (x: { minutes: number | null }) => x.minutes ?? DEFAULT_MINUTES;
  const work = due.reduce((n, x) => n + time(x), 0);
  const days = brief.week.map((d) => freeMinutesToday(d.agenda, workday, d.day === brief.day ? now : new Date(`${d.day}T00:00`)));
  const free = days.reduce<number | null>((n, d) => (n === null || d === null ? null : n + d), 0);
  const over = free === null ? 0 : Math.max(0, work - free);
  // The least important first, then the ones due last. Late issues and those due today have their next step in the day's plan.
  const toMove: Issue[] = [];
  let left = over;
  const movable = due.filter((x) => x.issue.due_date! > brief.day)
    .sort((a, b) => (b.issue.priority || 9) - (a.issue.priority || 9) || b.issue.due_date!.localeCompare(a.issue.due_date!));
  for (const x of movable) {
    if (left <= 0) break;
    toMove.push(x.issue);
    left -= time(x);
  }
  return { last, due, work, free, over, toMove };
}

/** The same day next week, or the first working day after it. */
export function nextWeek(due: string, isWorkday: (day: string) => boolean): string {
  let day = addDays(due, 7);
  while (!isWorkday(day)) day = addDays(day, 1);
  return day;
}

/** "14 h of work due by Friday · 9 h free". */
export function weekText(w: WeekAhead): string {
  const by = new Date(`${w.last}T12:00:00`).toLocaleDateString([], { weekday: "long" });
  return `${formatDuration(w.work)} of work due by ${by}${w.free === null ? "" : ` · ${formatDuration(w.free)} free`}`;
}
