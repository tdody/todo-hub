// The Waiting view of Today: the work that waits on another person, the oldest first. It holds your issues in the
// waiting status, the open issues that you delegated, and your pull requests that wait on a review.
import type { Issue, PullRequest, Waiting } from "./api";
import { nudgeForTitle, waitingOn } from "./stale.ts";

export interface WaitingRow {
  id: string;
  /** Who it waits on. Null when an issue does not name the person. */
  person: string | null;
  title: string;
  ref: string;
  url: string;
  on: "Linear" | "GitHub";
  /** Since when it waits. Null until Linear gave the date. */
  since: string | null;
  due: string | null;
  client: string | null;
  category: string;
  nudge: string;
  /** Set for your own issue, which you can edit and close here. */
  issue?: Issue;
}

const asTime = (iso: string | null) => (iso ? Date.parse(iso) : Infinity);

export function waitingRows(mine: Issue[], read: Waiting | null, pulls: PullRequest[]): WaitingRow[] {
  const own = new Set(mine.map((i) => i.id));
  const rows: WaitingRow[] = [
    ...mine.map((i) => ({ id: i.id, person: waitingOn(i.title), title: i.title, ref: i.identifier, url: i.url, on: "Linear" as const,
      since: read?.since[i.id] ?? null, due: i.due_date, client: i.client, category: i.category, nudge: nudgeForTitle(i.title), issue: i })),
    ...(read?.delegated ?? []).filter((i) => !own.has(i.id)).map((i) => ({ id: i.id, person: i.delegate, title: i.title,
      ref: i.identifier, url: i.url, on: "Linear" as const, since: i.delegated_at, due: i.due_date,
      client: i.client, category: i.category,
      nudge: `Hi ${i.delegate.split(" ")[0]}, just following up on "${i.title}" (${i.identifier}). Any update?` })),
    ...pulls.map((p) => {
      const asked = p.reviewers.filter((r) => r.state === "waiting"), who = asked.map((r) => r.login).join(", ");
      return { id: `${p.repo}#${p.number}`, person: who, title: p.title, ref: `${p.repo}#${p.number}`, url: p.url, on: "GitHub" as const, due: null,
        client: null, category: "code",
        since: asked.map((r) => r.at).sort((x, y) => asTime(x) - asTime(y))[0],
        nudge: `Hi ${who}, can you review "${p.title}"? ${p.url}` };
    }),
  ];
  return rows.sort((x, y) => asTime(x.since) - asTime(y.since) || 0);
}

/** One group for each person, the one who waits longest first; the rows that name nobody come last. */
export function byPerson(rows: WaitingRow[]): [string | null, WaitingRow[]][] {
  const people = [...new Set(rows.map((r) => r.person))].sort((x, y) => Number(x === null) - Number(y === null));
  return people.map((person) => [person, rows.filter((r) => r.person === person)]);
}

export const waitedDays = (r: WaitingRow, now = Date.now()) => (r.since ? Math.floor((now - Date.parse(r.since)) / 864e5) : null);
