// Insights → Time: period arithmetic, aggregation by client/ticket/folder, lead sentence, and report copy,
// without the DOM, so node --test can check it (app/test/hours-time.test.ts).
import type { HoursReportRow } from "./api";

export type TimeUnit = "week" | "month";

export interface TimePeriod {
  unit: TimeUnit;
  back: number;
  start: string;        // YYYY-MM-DD (inclusive)
  end: string;          // YYYY-MM-DD (inclusive, end of calendar week/month)
  fetchEnd: string;     // YYYY-MM-DD (capped at today for the current period)
  prevStart: string;    // YYYY-MM-DD (previous week or calendar month)
  prevEnd: string;      // YYYY-MM-DD
  current: boolean;
  name: string;         // "This week", "Week of Dec 14", "December 2026"
  label: string;        // "Dec 14 – Dec 20", "Dec 1 – Dec 21"
  when: string;         // "this week", "in the week of Dec 14", "in December"
}

export interface WeekDay {
  day: string;
  label: string;        // "Mon", "Tue", …
  answered: boolean;
}

export interface TimeItem {
  key: string;
  kind: "ticket" | "folder" | "answer";
  identifier: string;
  folder: string;
  title: string;
  hours: number;
  confirmed: number;
  measuredHours: number;
  assumedHours: number;
  prompts: number;
  days: number;
}

export interface TimeGroup {
  client: string;
  hours: number;
  confirmed: number;
  estimateOnly: number;
  tickets: number;
  items: TimeItem[];
}

export interface TimeSummary {
  groups: TimeGroup[];
  totalHours: number;
  prevHours: number;
  clientHours: number;
  clientCount: number;
  confirmedHours: number;
  noTicketHours: number;
  answeredDays: string[];
  activeDays: number;
}

export const INTERNAL = "Internal", NO_TICKET = "No ticket";

const atUTC = (day: string) => Date.parse(`${day}T00:00:00Z`);
const addDays = (day: string, n: number) => new Date(atUTC(day) + n * 864e5).toISOString().slice(0, 10);
const monday = (day: string) => addDays(day, -((new Date(atUTC(day)).getUTCDay() + 6) % 7));
const isoUTC = (year: number, month0: number, day: number) => new Date(Date.UTC(year, month0, day)).toISOString().slice(0, 10);
const shortDate = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const shortWeekday = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });
const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** Format hours to one decimal place (e.g. "8.6", "0.0"). */
export const hrs1 = (n: number) => (Math.round(n * 10) / 10).toFixed(1);

/** Compute the date bounds and labels for Week or Month, ``back`` periods before ``today`` (YYYY-MM-DD). */
export function timePeriod(unit: TimeUnit, back: number, today: string): TimePeriod {
  const steps = Math.max(0, Math.floor(back));
  const current = steps === 0;
  if (unit === "week") {
    const start = addDays(monday(today), -7 * steps);
    const end = addDays(start, 6);
    const fetchEnd = current && today < end ? today : end;
    const prevStart = addDays(start, -7);
    const prevEnd = addDays(start, -1);
    const startLabel = shortDate(start);
    return {
      unit, back: steps, start, end, fetchEnd, prevStart, prevEnd, current,
      name: current ? "This week" : `Week of ${startLabel}`,
      label: `${startLabel} – ${shortDate(end)}`,
      when: current ? "this week" : `in the week of ${startLabel}`,
    };
  }
  const [y, m] = today.split("-").map(Number);
  const ym = y * 12 + (m - 1) - steps;
  const year = Math.floor(ym / 12);
  const month0 = ((ym % 12) + 12) % 12;
  const start = isoUTC(year, month0, 1);
  const end = isoUTC(year, month0 + 1, 0);
  const fetchEnd = current && today < end ? today : end;
  const prevStart = isoUTC(year, month0 - 1, 1);
  const prevEnd = isoUTC(year, month0, 0);
  const monthName = new Date(Date.UTC(year, month0, 15)).toLocaleDateString("en-US", { month: "long", timeZone: "UTC" });
  return {
    unit, back: steps, start, end, fetchEnd, prevStart, prevEnd, current,
    name: `${monthName} ${year}`,
    label: `${shortDate(start)} – ${shortDate(fetchEnd)}`,
    when: year === y ? `in ${monthName}` : `in ${monthName} ${year}`,
  };
}

/** Week-view day strip: Mon–Fri up to ``today``, plus any weekend day with rows or an answer. */
export function weekDays(period: TimePeriod, today: string, rows: HoursReportRow[], answered: string[]): WeekDay[] {
  if (period.unit !== "week") return [];
  const answeredSet = new Set(answered);
  const active = new Set(rows.map((r) => r.day));
  const out: WeekDay[] = [];
  for (let i = 0; i < 7; i++) {
    const day = addDays(period.start, i);
    if (day > today) break;
    if (i >= 5 && !active.has(day) && !answeredSet.has(day)) continue;
    out.push({ day, label: shortWeekday(day), answered: answeredSet.has(day) });
  }
  return out;
}

const groupRank = (client: string) => [INTERNAL, NO_TICKET].indexOf(client);

/** Aggregate report rows (which may span ``prevStart..fetchEnd``) into per-client totals and ticket/folder items. */
export function aggregateTime(rows: HoursReportRow[], answered: string[], period: TimePeriod): TimeSummary {
  const currentRows = rows.filter((r) => r.day >= period.start && r.day <= period.end);
  const prevRows = rows.filter((r) => r.day >= period.prevStart && r.day <= period.prevEnd);
  const answeredDays = [...new Set(answered.filter((d) => d >= period.start && d <= period.end))].sort();

  interface AccItem {
    key: string; kind: "ticket" | "folder" | "answer"; identifier: string; folder: string; title: string;
    hours: number; confirmed: number; measuredHours: number; assumedHours: number; prompts: number; days: Set<string>;
  }
  const byClient = new Map<string, Map<string, AccItem>>();
  const activeDaySet = new Set<string>(answeredDays);

  for (const r of currentRows) {
    activeDaySet.add(r.day);
    let items = byClient.get(r.client);
    if (!items) { items = new Map(); byClient.set(r.client, items); }
    const kind: AccItem["kind"] = r.identifier ? "ticket" : r.folder ? "folder" : "answer";
    const key = kind === "ticket" ? `id:${r.identifier}` : kind === "folder" ? `folder:${r.folder}` : "answer";
    let item = items.get(key);
    if (!item) {
      item = {
        key, kind, identifier: r.identifier, folder: r.folder, title: r.title,
        hours: 0, confirmed: 0, measuredHours: 0, assumedHours: 0, prompts: 0, days: new Set(),
      };
      items.set(key, item);
    }
    if (!item.title && r.title) item.title = r.title;
    item.hours += r.hours;
    if (r.confirmed) item.confirmed += r.hours;
    if (r.kind === "measured") item.measuredHours += r.hours;
    else if (r.kind === "assumed") item.assumedHours += r.hours;
    item.prompts += r.prompts;
    item.days.add(r.day);
  }

  const groups: TimeGroup[] = [...byClient.entries()]
    .map(([client, map]) => {
      const items: TimeItem[] = [...map.values()]
        .map((it) => ({ ...it, days: it.days.size }))
        .filter((it) => it.hours > 0)
        .sort((a, b) => b.hours - a.hours);
      const hours = items.reduce((n, it) => n + it.hours, 0);
      const confirmed = items.reduce((n, it) => n + it.confirmed, 0);
      return {
        client,
        hours,
        confirmed,
        estimateOnly: Math.max(0, hours - confirmed),
        tickets: items.filter((it) => it.kind === "ticket").length,
        items,
      };
    })
    .filter((g) => g.hours > 0)
    .sort((a, b) => groupRank(a.client) - groupRank(b.client) || b.hours - a.hours);

  const totalHours = groups.reduce((n, g) => n + g.hours, 0);
  const prevHours = prevRows.reduce((n, r) => n + r.hours, 0);
  const namedClients = groups.filter((g) => g.client !== INTERNAL && g.client !== NO_TICKET);
  const clientHours = namedClients.reduce((n, g) => n + g.hours, 0);
  const confirmedHours = groups.reduce((n, g) => n + g.confirmed, 0);
  const noTicketHours = groups.find((g) => g.client === NO_TICKET)?.hours ?? 0;

  return {
    groups,
    totalHours,
    prevHours,
    clientHours,
    clientCount: namedClients.length,
    confirmedHours,
    noTicketHours,
    answeredDays,
    activeDays: activeDaySet.size,
  };
}

/** Where a ticket, folder, or answer-only row's hours come from. */
export function itemSource(item: TimeItem): string {
  if (item.kind === "answer") return "No trace: you gave these hours in Wrap my day";
  if (item.kind === "folder") return `${count(item.prompts, "prompt")} on ${count(item.days, "day")}`;
  if (item.measuredHours <= 0) return "No trace: the default, 15 min";
  return `${count(item.prompts, "prompt")} on ${count(item.days, "day")}`;
}

/** Lead sentence above the By client table on the Time tab. */
export function timeLead(agg: TimeSummary, period: TimePeriod, clientSide: boolean): string {
  if (!agg.totalHours) return `No hours ${period.when}.`;
  const parts: string[] = [];
  if (clientSide) {
    parts.push(`About ${hrs1(agg.totalHours)} hours ${period.when}: ${hrs1(agg.clientHours)} for ${count(agg.clientCount, "client")}.`);
    const top = agg.groups.find((g) => g.client !== INTERNAL && g.client !== NO_TICKET);
    if (top) parts.push(`${top.client} has the most: ${hrs1(top.hours)}.`);
  } else {
    parts.push(`About ${hrs1(agg.totalHours)} hours ${period.when}.`);
  }
  if (agg.activeDays > 0) {
    parts.push(`You answered ${agg.answeredDays.length} of ${count(agg.activeDays, "day")} in Wrap my day.`);
  }
  return parts.join(" ");
}

/** Plain-text report copied by "Copy for the report" (one line per client, omitting No ticket). */
export function copyReportText(agg: TimeSummary, period: TimePeriod): { text: string; lines: number } {
  const rows = agg.groups
    .filter((g) => g.client !== NO_TICKET)
    .map((g) => `${g.client}: ${hrs1(g.hours)} h`);
  return { text: [`${period.name} (${period.label})`, ...rows].join("\n"), lines: rows.length };
}
