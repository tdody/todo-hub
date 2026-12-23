// Working hours, free calendar stretches, plan fit, and multi-task slot packing.
// Free of DOM and Tauri APIs so node --test can test every branch (app/test/workday.test.ts).
// Uses type-only imports from ./api, which Node strips.
import type { AgendaEvent, TodayItem, WorkdaySettings } from "./api";

export const DEFAULT_WORKDAY: WorkdaySettings = {
  start: "08:30",
  end: "18:00",
  lunch_start: "12:00",
  lunch_minutes: 60,
  plan_start_hour: 6,
  plan_end_hour: 11,
  note_hour: 12,
  wrapup_hour: 15,
  dusk_hour: 17,
  morning_notice_hour: 8,
};

export const BLOCK_DURATIONS = [15, 30, 45, 60, 90, 120, 180] as const;

export type WorkdayHours = Pick<WorkdaySettings, "start" | "end" | "lunch_start" | "lunch_minutes">;

export interface BusySpan {
  from: number;           // minutes since midnight
  to: number;             // minutes since midnight
  title?: string;
}

export interface FreeWindow {
  from: number;           // minutes since midnight
  to: number;             // minutes since midnight
  before: string | null;  // next busy block's title, or null if end of workday
}

export interface SlotMatch {
  start: string;          // HH:MM
  fits: boolean;
}

export interface FitReadout {
  text: string;
  over: boolean;
  pct: number;
  start: string;
}

export interface PlanFitSummary {
  plannedMinutes: number;
  overBy: number;
  fits: boolean;
}

export interface BlockTaskInput {
  id: string;
  identifier: string;
  title: string;
  minutes: number | null;
}

export interface PlannedBlock {
  id: string;
  identifier: string;
  title: string;
  start: string;          // HH:MM
  minutes: number;
  fits: boolean;
  checked: boolean;
}

const MIN_WINDOW_MINUTES = 15;

export function parseHM(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

export function formatHM(minutes: number): string {
  const clamped = Math.max(0, Math.min(23 * 60 + 59, Math.round(minutes)));
  return `${String(Math.floor(clamped / 60)).padStart(2, "0")}:${String(clamped % 60).padStart(2, "0")}`;
}

/** 12-hour time without AM/PM ("4:00") — Today's established compact clock format. */
export function hm12(hhmm: string): string {
  const [hh, mm] = hhmm.split(":").map(Number);
  return `${hh % 12 || 12}:${String(mm).padStart(2, "0")}`;
}

/** 12-hour time with AM/PM ("4:00 PM") — for Settings selects, tooltips, and toasts. */
export function clock12(hhmm: string): string {
  const [hh, mm] = hhmm.split(":").map(Number);
  return `${hh % 12 || 12}:${String(mm).padStart(2, "0")} ${hh < 12 ? "AM" : "PM"}`;
}

export function formatDuration(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const r = minutes % 60;
  return r === 0 ? `${h} h` : r === 30 ? `${h}½ h` : `${h} h ${r} min`;
}

export function nextHalfHour(now = new Date()): string {
  const d = new Date(now.getTime());
  d.setMinutes(d.getMinutes() < 30 ? 30 : 60, 0, 0);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** A focus block length for an estimate, rounded up to 15 minutes (15 min to 3 h); an hour without one. */
export function blockLength(minutes: number | null | undefined): number {
  return minutes && minutes > 0 ? Math.min(180, Math.max(15, Math.ceil(minutes / 15) * 15)) : 60;
}

/** Whether a Today row already has a calendar focus block recorded. */
export function isBlocked(item: Pick<TodayItem, "event_start" | "event_minutes">): boolean {
  return Boolean(item.event_start && item.event_minutes && item.event_minutes > 0);
}

/** Issue IDs on Today that already have a focus block recorded. */
export function blockedIssueIds(items: TodayItem[]): Set<string> {
  return new Set(items.filter(isBlocked).map((t) => t.issue_id));
}

function localDayOf(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Convert already-blocked Today items on ``todayIso`` into busy spans so new blocks never double-book them. */
export function blocksFromToday(items: TodayItem[], todayIso?: string): BusySpan[] {
  const out: BusySpan[] = [];
  for (const item of items) {
    if (!isBlocked(item)) continue;
    const start = new Date(item.event_start!);
    if (Number.isNaN(start.getTime())) continue;
    if (todayIso && localDayOf(start) !== todayIso) continue;
    const from = start.getHours() * 60 + start.getMinutes();
    out.push({ from, to: from + item.event_minutes!, title: "focus block" });
  }
  return out;
}

function busySpans(agenda: AgendaEvent[], workday: WorkdayHours, blocks: BusySpan[] = []): BusySpan[] {
  const out: BusySpan[] = [];
  for (const e of agenda) {
    const from = parseHM(e.start);
    const to = e.end ? parseHM(e.end) : from + 30;
    if (Number.isFinite(from) && Number.isFinite(to) && to > from) {
      out.push({ from, to, title: e.title });
    }
  }
  if (workday.lunch_minutes > 0) {
    const lunchFrom = parseHM(workday.lunch_start);
    if (Number.isFinite(lunchFrom)) {
      out.push({ from: lunchFrom, to: lunchFrom + workday.lunch_minutes, title: "lunch" });
    }
  }
  for (const b of blocks) {
    if (b.to > b.from) out.push({ from: b.from, to: b.to, title: b.title ?? "focus block" });
  }
  return out.sort((a, b) => a.from - b.from || a.to - b.to);
}

/** Free stretches of 15 minutes or more from now (rounded up to 5 min) until workday end. */
export function freeWindows(
  agenda: AgendaEvent[],
  workday: WorkdayHours = DEFAULT_WORKDAY,
  now = new Date(),
  blocks: BusySpan[] = [],
): FreeWindow[] {
  const lo = parseHM(workday.start);
  const hi = parseHM(workday.end);
  const nowRounded = Math.ceil((now.getHours() * 60 + now.getMinutes()) / 5) * 5;
  let at = Math.max(lo, nowRounded);
  if (at >= hi) return [];
  const busy = busySpans(agenda, workday, blocks);
  const out: FreeWindow[] = [];
  for (const m of busy) {
    if (at >= hi) break;
    if (m.to <= at) continue;
    const cap = Math.min(m.from, hi);
    if (cap - at >= MIN_WINDOW_MINUTES) {
      out.push({ from: at, to: cap, before: m.from < hi ? (m.title ?? null) : null });
    }
    at = Math.max(at, m.to);
  }
  if (hi - at >= MIN_WINDOW_MINUTES) out.push({ from: at, to: hi, before: null });
  return out;
}

/** Total free minutes left in the workday (exact merged union of meetings, lunch, and existing focus blocks). */
export function freeMinutesToday(
  agenda: AgendaEvent[] | null,
  workday: WorkdayHours = DEFAULT_WORKDAY,
  now = new Date(),
  blocks: BusySpan[] = [],
): number | null {
  if (!agenda) return null;
  const lo = Math.max(parseHM(workday.start), now.getHours() * 60 + now.getMinutes());
  const hi = parseHM(workday.end);
  if (lo >= hi) return 0;
  const clipped = busySpans(agenda, workday, blocks)
    .map((b) => [Math.max(lo, b.from), Math.min(hi, b.to)] as const)
    .filter(([a, b]) => b > a);
  let taken = 0;
  let cur: [number, number] | null = null;
  for (const [a, b] of clipped) {
    if (!cur || a > cur[1]) {
      if (cur) taken += cur[1] - cur[0];
      cur = [a, b];
    } else {
      cur[1] = Math.max(cur[1], b);
    }
  }
  if (cur) taken += cur[1] - cur[0];
  return Math.max(0, hi - lo - taken);
}

/** Next free stretch long enough for ``minutes``, respecting working hours, lunch, and existing blocks
 *  (even when ``agenda`` is null), falling back to the next half-hour when none fits. */
export function nextFreeSlot(
  minutes: number,
  agenda: AgendaEvent[] | null,
  workday: WorkdayHours = DEFAULT_WORKDAY,
  now = new Date(),
  blocks: BusySpan[] = [],
): SlotMatch {
  const ws = freeWindows(agenda ?? [], workday, now, blocks);
  const found = ws.find((w) => w.to - w.from >= minutes);
  if (!found) return { start: nextHalfHour(now), fits: false };
  return { start: formatHM(found.from), fits: true };
}

/** Where a task's estimate fits: in the stretch you're in now, or the next one long enough. */
export function fitFor(
  minutes: number,
  agenda: AgendaEvent[] | null,
  workday: WorkdayHours = DEFAULT_WORKDAY,
  now = new Date(),
  blocks: BusySpan[] = [],
): FitReadout | null {
  if (!agenda) return null;
  const ws = freeWindows(agenda, workday, now, blocks);
  const w = ws.find((x) => x.to - x.from >= minutes);
  const nowM = now.getHours() * 60 + now.getMinutes();
  const before = (x: FreeWindow) => (x.before ? `before ${x.before}` : "before the end of the day");
  if (!w) {
    return {
      text: `~${formatDuration(minutes)} · no free stretch that long today`,
      over: true,
      pct: 100,
      start: nextHalfHour(now),
    };
  }
  const rightNow = w === ws[0] && w.from <= nowM + 5;
  return {
    text: rightNow
      ? `~${formatDuration(minutes)} · fits the ${formatDuration(w.to - w.from)} ${before(w)}`
      : `~${formatDuration(minutes)} · ${ws[0] && ws[0].from <= nowM + 5 ? "too long for now; " : ""}fits ${hm12(formatHM(w.from))}–${hm12(formatHM(w.to))}, ${before(w)}`,
    over: !rightNow,
    pct: Math.min(100, Math.round((minutes / (w.to - w.from)) * 100)),
    start: formatHM(w.from),
  };
}

/** Compare open unblocked Today tasks' estimated minutes against remaining free calendar time. */
export function planFit(
  tasks: { minutes: number | null; blocked?: boolean }[],
  freeMinutes: number | null,
): PlanFitSummary {
  let plannedMinutes = 0;
  for (const t of tasks) {
    if (t.blocked) continue;
    if (t.minutes && t.minutes > 0) plannedMinutes += t.minutes;
  }
  const overBy = freeMinutes !== null && plannedMinutes > freeMinutes ? plannedMinutes - freeMinutes : 0;
  return { plannedMinutes, overBy, fits: overBy === 0 };
}

/** Check whether a proposed [start, start + minutes] interval conflicts with meetings, lunch, or other blocks. */
export function slotConflict(
  start: string,
  minutes: number,
  agenda: AgendaEvent[] | null,
  workday: WorkdayHours = DEFAULT_WORKDAY,
  blocks: BusySpan[] = [],
): string | null {
  if (!start || !/^\d{2}:\d{2}$/.test(start)) return "Pick a start time";
  const from = parseHM(start);
  const to = from + minutes;
  for (const span of busySpans(agenda ?? [], workday, blocks)) {
    if (from < span.to && to > span.from) {
      return `Overlaps ${span.title ?? "another event"}`;
    }
  }
  return null;
}

/** Greedily place several unblocked Today tasks into today's free stretches without overlapping meetings, lunch, or existing blocks. */
export function planBlocks(
  tasks: BlockTaskInput[],
  agenda: AgendaEvent[] | null,
  workday: WorkdayHours = DEFAULT_WORKDAY,
  now = new Date(),
  existingBlocks: BusySpan[] = [],
): PlannedBlock[] {
  const pool = freeWindows(agenda ?? [], workday, now, existingBlocks).map((w) => ({ from: w.from, to: w.to }));
  const fallback = nextHalfHour(now);
  return tasks.map((t) => {
    const duration = blockLength(t.minutes);
    const idx = pool.findIndex((w) => w.to - w.from >= duration);
    if (idx < 0) {
      return {
        id: t.id,
        identifier: t.identifier,
        title: t.title,
        start: fallback,
        minutes: duration,
        fits: false,
        checked: false,
      };
    }
    const slot = pool[idx];
    const start = formatHM(slot.from);
    slot.from += duration;
    if (slot.to - slot.from < MIN_WINDOW_MINUTES) pool.splice(idx, 1);
    return {
      id: t.id,
      identifier: t.identifier,
      title: t.title,
      start,
      minutes: duration,
      fits: true,
      checked: true,
    };
  });
}
