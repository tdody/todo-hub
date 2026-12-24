// Times and numbers on screen, as the Mac writes them, without the DOM, so node --test can check it (app/test/locale.test.ts).
// The shell gives the Mac's region and clock, because the web view knows only the language. Outside the app, it is the
// browser's own locale.
let locale: string | undefined;

/** ``tag``: a language tag with the clock, for example "en-US-u-hc-h23". */
export function setLocale(tag: string | null) {
  locale = tag ?? undefined;
}

/** "4:05 PM" or "16:05", with ``weekday`` "Wed 4:05 PM". ``at``: a date, an ISO time or "HH:MM". */
export function clock(at: Date | string, weekday = false): string {
  const d = new Date(typeof at === "string" && at.length === 5 ? `2026-01-01T${at}` : at);
  return d.toLocaleString(locale, { weekday: weekday ? "short" : undefined, hour: "numeric", minute: "2-digit" });
}

/** A full hour of the day, 0 to 23: "4pm" or "16:00". */
export function hourLabel(hour: number): string {
  if (new Intl.DateTimeFormat(locale, { hour: "numeric" }).resolvedOptions().hour12) return `${hour % 12 || 12}${hour < 12 ? "am" : "pm"}`;
  return clock(`${String(hour).padStart(2, "0")}:00`);
}

/** "12,345.6" or "12.345,6". */
export function num(x: number, options?: Intl.NumberFormatOptions): string {
  return x.toLocaleString(locale, options);
}

/** A cost in US dollars: "$1,234.50" or "$1.234,50". */
export function usd(x: number): string {
  return `$${num(x, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
