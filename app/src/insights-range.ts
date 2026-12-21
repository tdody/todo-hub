// The range that Insights shows: whole weeks, Monday to Sunday. A day is YYYY-MM-DD.

/** ``back``: how many steps earlier than the range that ends in this week. */
export type Range = { kind: "last"; weeks: number; back: number } | { kind: "quarter"; back: number };

export interface Weeks {
  start: string;        // the Monday of the first week
  end: string;          // the Monday of the last week
  weeks: number;
  current: boolean;     // the last week is this week
  name: string;         // "Last 8 weeks", "Q3 2026"
  when: string;         // for a sentence: "in the last 8 weeks", "in Q3 2026"
}

const at = (day: string) => Date.parse(`${day}T00:00:00Z`);
export const addDays = (day: string, n: number) => new Date(at(day) + n * 864e5).toISOString().slice(0, 10);
export const monday = (day: string) => addDays(day, -((new Date(at(day)).getUTCDay() + 6) % 7));
export const weeksBetween = (from: string, to: string) => Math.round((at(to) - at(from)) / (7 * 864e5));

/** A week (Monday to Sunday) or a calendar month, and the first day of the same period before it. */
export interface Period { start: string; end: string; before: string }

/** The period ``back`` steps before the one of ``today``. */
export function periodOf(span: "week" | "month", back: number, today: string): Period {
  if (span === "week") {
    const start = addDays(monday(today), -7 * back);
    return { start, end: addDays(start, 6), before: addDays(start, -7) };
  }
  const d = new Date(at(today));
  const first = (n: number) => new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() - back + n, 1)).toISOString().slice(0, 10);
  return { start: first(0), end: addDays(first(1), -1), before: first(-1) };
}

/** The weeks of ``range``. A quarter is the weeks that start in it; this quarter is the one this week started in. */
export function weeksOf(range: Range, today: string): Weeks {
  const thisWeek = monday(today), current = range.back === 0;
  if (range.kind === "last") {
    const n = range.weeks, end = addDays(thisWeek, -7 * n * range.back);
    return { start: addDays(end, -7 * (n - 1)), end, weeks: n, current,
      name: current ? `Last ${n} weeks` : `${n} weeks`, when: current ? `in the last ${n} weeks` : `in these ${n} weeks` };
  }
  const d = new Date(at(thisWeek));
  const q = d.getUTCFullYear() * 4 + Math.floor(d.getUTCMonth() / 3) - range.back;
  const firstDay = (quarter: number) => new Date(Date.UTC(Math.floor(quarter / 4), (quarter % 4) * 3, 1)).toISOString().slice(0, 10);
  const start = monday(addDays(firstDay(q), 6));                              // the first Monday in the quarter
  const end = current ? thisWeek : monday(addDays(firstDay(q + 1), -1));      // the last Monday in it
  const name = `Q${(q % 4) + 1} ${Math.floor(q / 4)}`;
  return { start, end, weeks: weeksBetween(start, end) + 1, current,
    name: current ? `${name} so far` : name, when: current ? "this quarter so far" : `in ${name}` };
}
