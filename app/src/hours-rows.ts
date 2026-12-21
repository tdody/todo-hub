// The hours of a day, grouped for the hours step, without the DOM, so node --test can check it
// (app/test/hours-rows.test.ts). It imports nothing: Node runs it as it is.

/** A row of the estimate (backend hours.py): a ticket, a folder with prompts on no ticket, or hours you gave. */
export interface HoursRow {
  identifier: string;             // "" for a folder
  folder: string;                 // "" for a ticket
  title: string;
  client: string;                 // a client label, "Internal" or "No ticket"
  project: string | null;
  kind: "measured" | "assumed" | "answer";
  hours: number;
  prompts: number;
}
export interface Meeting { start: string; end: string | null; title: string }     // "HH:MM", local time
export interface ClientHours { client: string; hours: number; rows: HoursRow[] }

export const INTERNAL = "Internal", NO_TICKET = "No ticket";
const count = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** A day's rows by client: the clients by hours, then Internal, then No ticket. */
export function byClient(rows: HoursRow[]): ClientHours[] {
  const groups = new Map<string, ClientHours>();
  for (const r of rows) {
    const g = groups.get(r.client) ?? groups.set(r.client, { client: r.client, hours: 0, rows: [] }).get(r.client)!;
    g.hours += r.hours;
    g.rows.push(r);
  }
  const last = (g: ClientHours) => [INTERNAL, NO_TICKET].indexOf(g.client);
  return [...groups.values()].sort((a, b) => last(a) - last(b) || b.hours - a.hours);
}

/** What a field starts with: the estimate to the quarter hour. A small estimate is not 0, because 0 removes the client. */
export const startHours = (estimate: number) => (estimate > 0 ? Math.max(0.25, Math.round(estimate * 4) / 4) : 0);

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
export function meetingMinutes(meetings: Meeting[]): number {
  const minutes = (hm: string) => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3));
  return meetings.reduce((n, m) => n + (m.end ? Math.max(0, minutes(m.end) - minutes(m.start)) : 0), 0);
}
