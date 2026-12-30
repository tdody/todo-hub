// Small things the pages ask about an issue or a day: is it open, what's today, and how a due
// date or a time reads.
import type { Issue, State } from "./api";
import { clock } from "./locale.ts";

/** Done, canceled or duplicate: off the open lists. */
export function closedType(type: string): boolean {
  return type === "completed" || type === "canceled" || type === "duplicate";
}

export function isOpen(i: Issue): boolean {
  return !closedType(i.state.type);
}

/** The status a start moves ``i`` to: the first started one of ``states``, which are in Linear's order. None when
 *  ``i`` is already started or closed. */
export function startedStatus(i: Issue, states: State[]): State | undefined {
  return isOpen(i) && i.state.type !== "started" ? states.find((s) => s.type === "started") : undefined;
}

/** The issue's project has its client label's name: the client's own project. */
export function isInOwnProject(i: Issue): boolean {
  return !!i.project && i.project === i.client;
}

/** ``d``'s day in local time, as YYYY-MM-DD. */
export function isoDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function localToday(): string {
  return isoDay(new Date());
}

export function dueLabel(due: string, today: string): string {
  if (due === today) return "due today";
  const days = Math.round((Date.parse(today) - Date.parse(due)) / 864e5);
  return days > 0 ? `${days} day${days === 1 ? "" : "s"} overdue` : `due ${due}`;
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const today = new Date();
  const time = clock(d);
  if (d.toDateString() === today.toDateString()) return `Today ${time}`;
  const y = new Date(today);
  y.setDate(today.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return `Yesterday ${time}`;
  return d.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) + ` ${time}`;
}
