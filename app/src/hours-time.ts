// Insights → Time: period arithmetic, aggregation by client/ticket/folder, report cache state,
// lead sentence, and report copy, without the DOM, so node --test can check it (app/test/hours-time.test.ts).
import type { HoursReport, HoursReportRow } from "./api";
import { count, groupRank, INTERNAL, NO_TICKET } from "./hours-rows.ts";
import { addDays, monday } from "./insights-range.ts";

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
  kind: "ticket" | "folder" | "answer";
  identifier: string;
  folder: string;
  title: string;
  hours: number;
  confirmed: number;
  measuredHours: number;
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
  estimateOnlyHours: number;
  ticketCount: number;
  noTicketHours: number;
  answeredDays: string[];
  activeDays: number;
}

export interface ReportCacheEntry {
  at: number;
  data?: HoursReport;
  error?: string;
}

const isoUTC = (year: number, month0: number, day: number) => new Date(Date.UTC(year, month0, day)).toISOString().slice(0, 10);
const shortDate = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const shortWeekday = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });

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

/** Aggregate report rows (which may span ``prevStart..fetchEnd``) into per-client totals and ticket/folder items. */
export function aggregateTime(rows: HoursReportRow[], answered: string[], period: TimePeriod): TimeSummary {
  const currentRows = rows.filter((r) => r.day >= period.start && r.day <= period.end);
  const prevRows = rows.filter((r) => r.day >= period.prevStart && r.day <= period.prevEnd);
  const answeredDays = [...new Set(answered.filter((d) => d >= period.start && d <= period.end))].sort();

  interface AccItem {
    kind: "ticket" | "folder" | "answer"; identifier: string; folder: string; title: string;
    hours: number; confirmed: number; measuredHours: number; prompts: number; days: Set<string>;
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
        kind, identifier: r.identifier, folder: r.folder, title: r.title,
        hours: 0, confirmed: 0, measuredHours: 0, prompts: 0, days: new Set(),
      };
      items.set(key, item);
    }
    if (!item.title && r.title) item.title = r.title;
    item.hours += r.hours;
    if (r.confirmed) item.confirmed += r.hours;
    if (r.kind === "measured") item.measuredHours += r.hours;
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
  const estimateOnlyHours = Math.max(0, totalHours - confirmedHours);
  const ticketCount = groups.reduce((n, g) => n + g.tickets, 0);
  const noTicketHours = groups.find((g) => g.client === NO_TICKET)?.hours ?? 0;

  return {
    groups,
    totalHours,
    prevHours,
    clientHours,
    clientCount: namedClients.length,
    confirmedHours,
    estimateOnlyHours,
    ticketCount,
    noTicketHours,
    answeredDays,
    activeDays: activeDaySet.size,
  };
}

/** Where a ticket, folder, or answer-only row's hours come from. */
export function itemSource(item: TimeItem): string {
  if (item.kind === "answer") return "No trace: you gave these hours in Wrap my day";
  if (item.kind === "ticket" && item.measuredHours <= 0) return "No trace: the default, 15 min";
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

/** DOM-free state store for the Time tab: period selection, 60 s TTL cache, stale-while-revalidate invalidation, and error retention. */
export function createTimeStore(opts: {
  fetchReport: (start: string, end: string) => Promise<HoursReport>;
  onChange: () => void;
  initialUnit?: TimeUnit;
  ttlMs?: number;
  now?: () => number;
  formatError?: (e: unknown) => string;
}) {
  const ttlMs = opts.ttlMs ?? 60_000;
  const now = opts.now ?? (() => Date.now());
  const formatError = opts.formatError ?? ((e: unknown) => (e instanceof Error ? e.message : String(e)));
  const reports = new Map<string, ReportCacheEntry>();
  let unit: TimeUnit = opts.initialUnit ?? "week";
  let back = 0;
  let gen = 0;

  const ensure = (key: string, start: string, end: string): boolean => {
    const t = now();
    if (t - (reports.get(key)?.at ?? 0) <= ttlMs) return false;
    reports.set(key, { ...reports.get(key), at: t });
    const g = gen;
    void opts.fetchReport(start, end).then(
      (data) => {
        if (g !== gen) return;
        reports.set(key, { at: now(), data });
        opts.onChange();
      },
      (e) => {
        if (g !== gen) return;
        reports.set(key, { ...reports.get(key), at: now(), error: formatError(e) });
        opts.onChange();
      },
    );
    return true;
  };

  return {
    unit: () => unit,
    back: () => back,
    entry: (key: string) => reports.get(key),
    setUnit: (to: TimeUnit): boolean => {
      if (unit === to) return false;
      unit = to;
      back = 0;
      opts.onChange();
      return true;
    },
    step: (delta: -1 | 1): boolean => {
      if (back - delta < 0) return false;
      back -= delta;
      opts.onChange();
      return true;
    },
    ensure,
    retry: (key: string, start: string, end: string) => {
      const prev = reports.get(key);
      if (prev?.data) reports.set(key, { at: 0, data: prev.data });
      else reports.delete(key);
      ensure(key, start, end);
      opts.onChange();
    },
    invalidate: () => {
      gen += 1;
      for (const [k, e] of reports) {
        if (e.data) e.at = 0;
        else reports.delete(k);
      }
    },
  };
}
