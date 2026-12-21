// The hours of a day, grouped and managed for the hours step without the DOM, so node --test can check it
// (app/test/hours-rows.test.ts). Uses type-only imports from ./api, which Node strips.
import type { AgendaEvent, HoursDay, HoursRow } from "./api";

export interface ClientHours { client: string; hours: number; rows: HoursRow[] }

export const INTERNAL = "Internal", NO_TICKET = "No ticket";
export const count = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export const groupRank = (client: string) => [INTERNAL, NO_TICKET].indexOf(client);
const sortGroups = (groups: ClientHours[]) =>
  groups.sort((a, b) => groupRank(a.client) - groupRank(b.client) || b.hours - a.hours);

/** A day's rows by client: the clients by hours, then Internal, then No ticket. */
export function byClient(rows: HoursRow[]): ClientHours[] {
  const groups = new Map<string, ClientHours>();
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
export const formatHours = (n: number) => String(Math.round(n * 100) / 100);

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
