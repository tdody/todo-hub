// The hours of a day, grouped for the hours step, and of a period, for Insights → Time, without the DOM, so node --test can check it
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
export interface ClientHours<R extends HoursRow = HoursRow> { client: string; hours: number; rows: R[] }
/** A row of the report: a day's row with your answer applied. */
export interface ReportRow extends HoursRow { day: string; confirmed: boolean }
/** A ticket or a folder over a period. Hours you gave with no trace have neither. */
export interface WorkItem { identifier: string; folder: string; title: string; hours: number; prompts: number; days: number }
export interface ClientReport { client: string; hours: number; confirmed: number; tickets: number; items: WorkItem[] }

export const INTERNAL = "Internal", NO_TICKET = "No ticket";
const count = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Rows by client: the clients by hours, then Internal, then No ticket. */
export function byClient<R extends HoursRow>(rows: R[]): ClientHours<R>[] {
  const groups = new Map<string, ClientHours<R>>();
  for (const r of rows) {
    const g = groups.get(r.client) ?? groups.set(r.client, { client: r.client, hours: 0, rows: [] }).get(r.client)!;
    g.hours += r.hours;
    g.rows.push(r);
  }
  const last = (g: ClientHours<R>) => [INTERNAL, NO_TICKET].indexOf(g.client);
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
export const tenths = (hours: number) => String(Math.round(hours * 10) / 10);

/** "About 41.2 hours this week: 14.5 for 4 clients. Globex has the most: 8.6. You answered 4 of 5 days in Wrap my day."
 *  ``days``: the days with hours; ``answered``: how many of them have an answer. */
export function reportLead(groups: ClientReport[], when: string, answered: number, days: number): string {
  if (!groups.length) return `TodoHub found no trace of your work ${when}.`;
  const total = groups.reduce((n, g) => n + g.hours, 0), clients = groups.filter((g) => ![INTERNAL, NO_TICKET].includes(g.client));
  const forClients = clients.reduce((n, g) => n + g.hours, 0);
  return [`About ${tenths(total)} hours ${when}${!clients.length ? ", none for a client."
    : `: ${tenths(forClients)} for ${clients.length === 1 ? clients[0].client : `${clients.length} clients`}.`}`,
  clients.length > 1 ? `${clients[0].client} has the most: ${tenths(clients[0].hours)}.` : "",
  `You answered ${answered} of ${count(days, "day")} in Wrap my day.`].filter(Boolean).join(" ");
}
