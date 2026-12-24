// The hours of a day, grouped and managed for the hours step, and of a period, for Insights → Time, without the DOM, so node --test can check it
// (app/test/hours-rows.test.ts). Uses type-only imports from ./api, which Node strips.
import type { AgendaEvent, HoursDay, HoursRow, ReportRow } from "./api";
import { num } from "./locale.ts";

export interface ClientHours<R extends HoursRow = HoursRow> { client: string; hours: number; rows: R[] }
/** A ticket or a folder over a period. Hours you gave with no trace have neither. */
export interface WorkItem { identifier: string; folder: string; title: string; hours: number; prompts: number; days: number }
export interface ClientReport { client: string; hours: number; confirmed: number; tickets: number; items: WorkItem[] }

export const INTERNAL = "Internal", NO_TICKET = "No ticket";
const count = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

const groupRank = (client: string) => [INTERNAL, NO_TICKET].indexOf(client);
const sortGroups = <G extends { client: string; hours: number }>(groups: G[]) =>
  groups.sort((a, b) => groupRank(a.client) - groupRank(b.client) || b.hours - a.hours);

/** Rows by client: the clients by hours, then Internal, then No ticket. */
export function byClient<R extends HoursRow>(rows: R[]): ClientHours<R>[] {
  const groups = new Map<string, ClientHours<R>>();
  for (const r of rows) {
    const g = groups.get(r.client) ?? groups.set(r.client, { client: r.client, hours: 0, rows: [] }).get(r.client)!;
    g.hours += r.hours;
    g.rows.push(r);
  }
  return sortGroups([...groups.values()]);
}

/** What a field starts with: the estimate to the quarter hour, clamped to [0.25, 24] for positive estimates. */
export const startHours = (estimate: number) =>
  (estimate > 0 ? Math.min(24, Math.max(0.25, Math.round(estimate * 4) / 4)) : 0);

/** Clamp a typed hours value to the backend's [0, 24] range. */
export const clampHours = (value: number | string) => Math.min(24, Math.max(0, Number(value) || 0));

/** Format hours with at most two decimal places. */
export const formatHours = (n: number) => num(n, { maximumFractionDigits: 2 });

/** Sum the current field values in the step. */
export const stepTotal = (values: Iterable<number>) => {
  let sum = 0;
  for (const v of values) sum += v;
  return sum;
};

/** Initialize the step's client groups, field values, estimated set, and total estimate from rows and saved answers.
 *  Zero-hour answer-only clients are ignored; positive answer-only clients sort before Internal and No ticket. */
export function stepState(rows: HoursRow[], answers: Record<string, number>) {
  const groups = byClient(rows);
  const estimated = new Set(groups.map((g) => g.client));
  const fields = new Map<string, number>();
  for (const g of groups) fields.set(g.client, answers[g.client] ?? startHours(g.hours));
  for (const [client, hours] of Object.entries(answers)) {
    if (hours > 0 && !estimated.has(client)) addGroup(groups, fields, client, hours);
  }
  const estimateTotal = groups.reduce((n, g) => n + startHours(g.hours), 0);
  return { groups, fields, estimated, estimateTotal };
}

/** Add a client with no estimate to the step in canonical order (named clients before Internal, Internal before No ticket). */
export function addGroup(groups: ClientHours[], fields: Map<string, number>, client: string, hours = 0.5) {
  const rank = groupRank(client);
  const at = groups.findIndex((g) => groupRank(g.client) > rank);
  const entry: ClientHours = { client, hours: 0, rows: [] };
  if (at === -1) groups.push(entry);
  else groups.splice(at, 0, entry);
  fields.set(client, clampHours(hours));
}

/** Build the PUT /api/hours/day payload: drop 0-hour clients that have no estimate so they leave the day on reopen. */
export function savePayload(fields: Map<string, number>, estimated: Set<string>): Record<string, number> {
  return Object.fromEntries([...fields].filter(([client, hours]) => hours > 0 || estimated.has(client)));
}

/** Clients that can still be added from the Add a client… menu. */
export const missingClients = (clients: string[], fields: Map<string, number>) =>
  [...clients, INTERNAL].filter((c) => !fields.has(c));

/** DOM-free async lifecycle for the hours dialog: guarantees close runs once and ignores settled promises after close. */
export function createStepLifecycle(
  load: () => Promise<HoursDay>,
  save: (payload: Record<string, number>) => Promise<unknown>,
  cb: { onFill: (d: HoursDay) => void; onSaving: (saving: boolean) => void; onSaved: () => void; onFail: (e: unknown) => void; onClose: () => void },
) {
  let closed = false, saving = false;
  const close = () => {
    if (closed) return;
    closed = true;
    cb.onClose();
  };
  const start = () => {
    load().then(
      (d) => { if (!closed) cb.onFill(d); },
      (e) => { if (!closed) { close(); cb.onFail(e); } },
    );
  };
  const submit = async (payload: Record<string, number>) => {
    if (closed || saving) return;
    saving = true;
    cb.onSaving(true);
    try {
      await save(payload);
      if (!closed) { cb.onSaved(); close(); }
    } catch (e) {
      saving = false;
      if (!closed) { cb.onSaving(false); cb.onFail(e); }
    }
  };
  return { start, submit, close, isClosed: () => closed };
}

/** "2 tickets · 18 prompts · 1 with no trace"; for No ticket, where the prompts were typed. */
export function sources(g: ClientHours): string {
  const prompts = g.rows.reduce((n, r) => n + r.prompts, 0), folders = g.rows.filter((r) => r.folder);
  if (g.client === NO_TICKET) return `${count(prompts, "prompt")} in ${folders.length === 1 ? folders[0].folder : count(folders.length, "folder")}`;
  const tickets = g.rows.filter((r) => r.identifier).length, quiet = g.rows.filter((r) => r.kind === "assumed").length;
  return [tickets && count(tickets, "ticket"), prompts && count(prompts, "prompt"), quiet && `${quiet} with no trace`].filter(Boolean).join(" · ");
}

/** Where a row's hours come from. */
export const source = (r: HoursRow) => (r.kind === "assumed" ? "No trace: the default, 15 min" : count(r.prompts, "prompt"));

/** The minutes of the meetings that have an end. */
export function meetingMinutes(meetings: Pick<AgendaEvent, "start" | "end">[]): number {
  const minutes = (hm: string) => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3));
  return meetings.reduce((n, m) => n + (m.end ? Math.max(0, minutes(m.end) - minutes(m.start)) : 0), 0);
}

/** A period's rows by client, each with its tickets and folders, the most hours first. */
export function reportByClient(rows: ReportRow[]): ClientReport[] {
  return byClient(rows).map((g) => {
    const items = new Map<string, WorkItem & { on: Set<string> }>();
    for (const r of g.rows) {
      const key = r.identifier || r.folder;
      const item = items.get(key) ?? items.set(key, { identifier: r.identifier, folder: r.folder, title: r.title, hours: 0, prompts: 0, days: 0, on: new Set() }).get(key)!;
      item.hours += r.hours;
      item.prompts += r.prompts;
      item.days = item.on.add(r.day).size;
    }
    return { client: g.client, hours: g.hours, confirmed: g.rows.reduce((n, r) => n + (r.confirmed ? r.hours : 0), 0),
      tickets: [...items.values()].filter((i) => i.identifier).length,
      items: [...items.values()].map(({ on, ...item }) => item).sort((a, b) => b.hours - a.hours) };
  });
}

/** Where the hours of a ticket or a folder come from. */
export const itemSource = (i: WorkItem) => (i.prompts ? `${count(i.prompts, "prompt")} on ${count(i.days, "day")}`
  : i.identifier ? "No trace: the default, 15 min" : "No trace: hours you gave");

/** Hours to one decimal, as the report shows them. */
export const tenths = (hours: number) => num(hours, { maximumFractionDigits: 1 });

/** "About 41.2 hours this week: 14.5 for 4 clients. Globex has the most: 8.6. You answered 4 of 5 days in Wrap my day."
 *  ``days``: the days with hours; ``answered``: how many of them have an answer. */
export function reportLead(groups: ClientReport[], when: string, answered: number, days: number): string {
  if (!groups.length) return `TodoHub found no trace of your work ${when}.`;
  const total = groups.reduce((n, g) => n + g.hours, 0), clients = groups.filter((g) => groupRank(g.client) < 0);
  const forClients = clients.reduce((n, g) => n + g.hours, 0);
  return [`About ${tenths(total)} hours ${when}${!clients.length ? ", none for a client."
    : `: ${tenths(forClients)} for ${clients.length === 1 ? clients[0].client : `${clients.length} clients`}.`}`,
  clients.length > 1 ? `${clients[0].client} has the most: ${tenths(clients[0].hours)}.` : "",
  `You answered ${answered} of ${count(days, "day")} in Wrap my day.`].filter(Boolean).join(" ");
}
