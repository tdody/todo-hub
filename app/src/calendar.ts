// Calendar: your open issues with a due date, Client and Internal together, over the next three working
// weeks. Two views of the same dates, with a List / Month toggle (v) between them. List: a strip of
// working days with a dot for each issue, over the issues grouped by due day beside the reading pane.
// Month: a grid of chips, the late pile in a tray, and the pane in a popover by the chip. Drag an
// issue onto a day, or press [ ] { }, to move its due date in Linear (⌘Z undoes it): it travels to
// its new day and keeps an outline until you point at it.
import { api } from "./api";
import type { Issue } from "./api";
import { taskAvatar } from "./avatars";
import { h, loadPref, pageHead, savePref, svg } from "./dom";
import { isoDay, localToday } from "./issues";
import { focusSelectedRow, isSubOpen } from "./pane";
import { currentSides, isDayOff, isWorkday } from "./settings";
import { weekText } from "./week";
import type { WeekAhead } from "./week";

export interface CalendarCtx {
  render: () => void;
  toast: (message: string) => void;
  /** Open issues with a due date; null until Linear is read. */
  issues: () => Issue[] | null;
  /** The work due this week against the free time; null when no working day is left. */
  week: () => WeekAhead | null;
  /** What the page shows until then. */
  loading: () => HTMLElement;
  /** The filter box. */
  matches: (i: Issue) => boolean;
  /** A Client or Internal row; ``due`` shows the due date in its meta line. */
  row: (i: Issue, due: boolean) => HTMLElement;
  pane: (i: Issue) => HTMLElement;
  /** "pushed 2×" when the due date was moved later. */
  slip: (i: Issue) => HTMLElement | "";
  selected: () => string | null;
  /** ``byYou``: false when the page picks it. */
  select: (id: string | null, byYou?: boolean) => void;
  /** Set the due date in Linear, with Undo; the page shows the new day at once. */
  move: (i: Issue, due: string) => void;
}

let ctx: CalendarCtx;
export function setupCalendar(c: CalendarCtx) { ctx = c; }

type Side = "all" | "client" | "internal";
const VIEW = "todohub.calendarView";     // "list" or "month", remembered on this Mac
const WEEKS = 3;
const st = {
  month: loadPref(VIEW) === "month",
  side: "all" as Side,
  start: null as string | null,          // Month: the Monday the grid starts on; null is the first week
  pop: null as { kind: "issue" | "day"; key: string; fromDay?: string } | null,   // Month: the open popover
  lit: new Set<string>(),                // moved issues, outlined until you point at them
  jump: null as string | null,           // List: the group to scroll to after the render
  reveal: false,                         // a new view: bring the moved and the selected issue into view
};

// ---- dates: local days as YYYY-MM-DD ---------------------------------------------------------
const parse = (s: string) => new Date(s + "T12:00:00");
const addDays = (s: string, n: number) => { const d = parse(s); d.setDate(d.getDate() + n); return isoDay(d); };
const isWeekend = (s: string) => [0, 6].includes(parse(s).getDay());
function addWorkdays(s: string, n: number): string {
  let d = s;
  for (let k = Math.abs(n); k > 0;) { d = addDays(d, Math.sign(n)); if (isWorkday(d)) k--; }
  return d;
}
const monday = (s: string) => addDays(s, -((parse(s).getDay() + 6) % 7));
const fmt = (s: string, o: Intl.DateTimeFormatOptions) => parse(s).toLocaleDateString([], o);
const wd = (s: string) => fmt(s, { weekday: "short" });
const short = (s: string) => fmt(s, { month: "short", day: "numeric" });
const full = (s: string) => fmt(s, { weekday: "short", month: "short", day: "numeric" });
/** "Today", "Tomorrow", "Thursday". */
function dayName(s: string): string {
  const today = localToday();
  return s === today ? "Today" : s === addDays(today, 1) ? "Tomorrow" : fmt(s, { weekday: "long" });
}
/** The first week shown: this one, or next week on a weekend. */
const firstMonday = () => { const t = localToday(); return isWeekend(t) ? addDays(monday(t), 7) : monday(t); };
function workdays(): string[] {
  const out: string[] = [];
  for (let d = firstMonday(), n = 0; n < WEEKS * 7; n++, d = addDays(d, 1)) if (!isWeekend(d)) out.push(d);
  return out;
}
const lastDay = () => workdays().at(-1)!;

// ---- which issues -------------------------------------------------------------------------------
const due = (i: Issue) => i.due_date!;
const isLate = (i: Issue) => due(i) < localToday();
const bySide = (i: Issue) => st.side === "all" || !currentSides().client_side || i.list === st.side;
const shown = () => (ctx.issues() ?? []).filter((i) => bySide(i) && ctx.matches(i));
const byDay = (a: Issue, b: Issue) => due(a).localeCompare(due(b)) || (a.priority || 9) - (b.priority || 9)
  || b.updated_at.localeCompare(a.updated_at);
/** "4 Client · 2 Internal"; nothing with no Client side. */
function split(items: Issue[]): string {
  if (!currentSides().client_side) return "";
  const c = items.filter((i) => i.list === "client").length, d = items.length - c;
  return [c && `${c} Client`, d && `${d} Internal`].filter(Boolean).join(" · ");
}

type Group = { key: string; items: Issue[] };
/** List: Late, then each day with issues up to the strip's last day, then Later. */
function groups(): Group[] {
  const all = shown().sort(byDay);
  const end = lastDay();
  const out: Group[] = [];
  const late = all.filter(isLate);
  if (late.length) out.push({ key: "late", items: late });
  for (const d of [...new Set(all.filter((i) => !isLate(i) && due(i) <= end).map(due))]) {
    out.push({ key: d, items: all.filter((i) => due(i) === d) });
  }
  const later = all.filter((i) => due(i) > end);
  if (later.length) out.push({ key: "later", items: later });
  return out;
}

/** Month: the days on the grid, from its first Monday. */
const gridStart = () => st.start ?? firstMonday();
function gridDays(): string[] {
  return Array.from({ length: WEEKS * 7 }, (_, n) => addDays(gridStart(), n));
}
/** Month: the issues on a day of the grid; a late one is in the tray only. */
const onDay = (d: string) => d < localToday() ? [] : shown().filter((i) => due(i) === d).sort(byDay);
const tray = () => shown().filter(isLate).sort(byDay);

/** The issues in j/k order. */
function order(): Issue[] {
  return st.month ? [...tray(), ...gridDays().flatMap(onDay)] : groups().flatMap((g) => g.items);
}

// ---- moving a date ------------------------------------------------------------------------------
let travel: { id: string; from: DOMRect; copy: HTMLElement } | null = null;
const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const ITEM = ".cal :is(.ll-item, .cm-chip, .cm-li)";      // an issue you can select and drag
const elOf = (id: string) => document.querySelector<HTMLElement>(`${ITEM}[data-id="${CSS.escape(id)}"]`);

function moveTo(i: Issue, day: string) {
  if (day === i.due_date) return;
  const el = elOf(i.id);
  travel = el && !calm() ? { id: i.id, from: el.getBoundingClientRect(), copy: el.cloneNode(true) as HTMLElement } : null;
  st.lit.add(i.id);
  ctx.select(i.id);
  if (st.pop?.kind === "issue") st.pop = { kind: "issue", key: i.id };
  ctx.move(i, day);
}

/** You looked at it: the outline goes. */
function notice(id: string | null) {
  if (!id || !st.lit.delete(id)) return;
  document.querySelectorAll(`${ITEM}[data-id="${CSS.escape(id)}"]`).forEach((el) => el.classList.remove("cal-lit"));
  document.querySelectorAll(`.cal-dots [data-dot="${CSS.escape(id)}"]`).forEach((el) => el.classList.remove("lit"));
}

/** The moved issue goes from where it was to where it is now; off the page, to its new day. */
function fly() {
  const t = travel;
  travel = null;
  if (!t) return;
  const now = elOf(t.id);
  if (now) {
    now.scrollIntoView({ block: "nearest" });
    const r = now.getBoundingClientRect();
    now.animate([{ transform: `translate(${t.from.left - r.left}px, ${t.from.top - r.top}px)` }, { transform: "none" }],
      { duration: 420, easing: "cubic-bezier(.16, 1, .3, 1)" });
    return;
  }
  const i = ctx.issues()?.find((x) => x.id === t.id);
  const to = i && (document.querySelector(`.cm-cell[data-day="${due(i)}"]`) ?? document.querySelector(isLate(i) ? ".cm-tray" : ".cm-after"));
  if (!to) return;
  const r = to.getBoundingClientRect();
  t.copy.classList.add("cal-flyer");
  Object.assign(t.copy.style, { left: `${t.from.left}px`, top: `${t.from.top}px`, width: `${t.from.width}px`, height: `${t.from.height}px` });
  document.body.append(t.copy);
  const dx = r.left + r.width / 2 - (t.from.left + t.from.width / 2), dy = r.top + r.height / 2 - (t.from.top + t.from.height / 2);
  t.copy.animate([{ transform: "none", opacity: 1 }, { transform: `translate(${dx}px, ${dy}px) scale(.12)`, opacity: .2 }],
    { duration: 460, easing: "cubic-bezier(.5, 0, .2, 1)" }).onfinish = () => t.copy.remove();
}

/** The pane's quick dates: the next working day, the lightest working day left this week, next Monday.
 *  On a weekend, "this week" is the one ahead. */
function picks(i: Issue): HTMLElement {
  const all = ctx.issues() ?? [];
  const load = (d: string) => all.filter((x) => x.due_date === d).length;
  const today = localToday();
  const next = addWorkdays(today, 1);
  const week = firstMonday();
  const nextWeek = addWorkdays(addDays(week, 6), 1);
  const out: [string, string][] = [[next, `${next < addDays(today, 7) ? wd(next) : short(next)} · ${load(next)} due`]];
  let light: string | null = null;
  for (let d = today > week ? today : week; monday(d) === week; d = addDays(d, 1)) {
    if (isWorkday(d) && d !== next && (!light || load(d) < load(light))) light = d;
  }
  if (light) out.push([light, `${wd(light)} · ${load(light)} due, lightest`]);
  out.push([nextWeek, `${nextWeek === addDays(week, 7) ? `Next ${wd(nextWeek)}` : short(nextWeek)} · ${load(nextWeek)} due`]);
  return h("div", { class: "cal-picks" }, h("span", { class: "muted small" }, "Move to"),
    ...out.filter(([d], k) => d !== i.due_date && out.findIndex(([x]) => x === d) === k).map(([d, label]) =>
      h("button", { class: "ghost small-btn", title: full(d), onclick: () => moveTo(i, d) }, label)),
    h("span", { class: "cal-keys muted small" }, h("kbd", {}, "["), " ", h("kbd", {}, "]"), " a day"));
}

function paneFor(i: Issue): HTMLElement {
  const pane = ctx.pane(i);
  if (!pane.querySelector(".pane-back")) pane.querySelector(".tl-fields")?.after(picks(i));      // the quick dates move the selected issue
  return pane;
}

function row(i: Issue, withDue: boolean): HTMLElement {
  const el = ctx.row(i, withDue);
  el.classList.toggle("cal-lit", st.lit.has(i.id));
  return el;
}

// ---- the page ---------------------------------------------------------------------------------
/** "Calendar" with "31 due · 12 late"; All, Client and Internal; then the List / Month toggle and the filter. */
export function calendarHead(filter: HTMLElement): HTMLElement {
  const all = ctx.issues();
  const late = (all ?? []).filter(isLate).length;
  const count = (s: Side) => all ? all.filter((i) => s === "all" || i.list === s).length : undefined;
  const tab = (id: Side, label: string) => ({ id, label, on: st.side === id, count: count(id), select: () => setSide(id) });
  const seg = (month: boolean, label: string) => h("button", {
    class: `seg${st.month === month ? " on" : ""}`, "aria-pressed": String(st.month === month), "aria-keyshortcuts": "v",
    onclick: () => setMonth(month) }, label);
  const right = document.createDocumentFragment();
  right.append(h("span", { class: "segmented", role: "group", "aria-label": "View" }, seg(false, "List"), seg(true, "Month")), filter);
  const head = pageHead("Calendar", { label: "Show", right,
    tabs: currentSides().client_side ? [tab("all", "All"), tab("client", "Client"), tab("internal", "Internal")] : undefined,
    sub: all ? `${all.length} due` : "" });
  if (late) head.querySelector(".page-sub")?.append(" · ", h("span", { class: "late" }, `${late} late`));
  const week = ctx.week();
  if (week?.due.length) {
    head.querySelector(".page-sub")?.append(h("span", { title: week.free === null ? "The free time comes in with the first sweep of the day" : null }, ` · ${weekText(week)}`));
  }
  return head;
}

let lastOrder: string[] = [];        // the order as last shown, to select the issue after one that left

export function calendarView(): HTMLElement {
  const all = ctx.issues();
  if (!all) return ctx.loading();
  if (!all.length) {
    return h("div", { class: "empty cal-empty" }, h("p", {}, h("b", {}, "No open issue has a due date.")),
      h("p", { class: "muted" }, `Set one in the reading pane on ${currentSides().client_side ? "Client or Internal" : "Internal"}, or in Linear.`));
  }
  const ids = order().map((i) => i.id);
  const sel = ctx.selected();
  if (!ids.includes(sel ?? "")) {
    // The selected issue left (closed, filtered out): the one after it, as Client and Internal do. Month
    // selects nothing until you pick a chip.
    const at = lastOrder.indexOf(sel ?? "");
    const next = at < 0 ? undefined : [...lastOrder.slice(at + 1), ...lastOrder.slice(0, at).reverse()].find((id) => ids.includes(id));
    ctx.select(next ?? (st.month ? null : ids[0] ?? null), false);
  }
  lastOrder = ids;
  // Scroll areas keep their place through the re-render; the new page is attached when this runs.
  const kept = [...document.querySelectorAll<HTMLElement>(".cal [data-keep]")].map((el) => [el.dataset.keep, el.scrollTop] as const);
  queueMicrotask(() => {
    for (const [k, top] of kept) { const el = document.querySelector<HTMLElement>(`.cal [data-keep="${k}"]`); if (el) el.scrollTop = top; }
    if (st.month) { fold(); place(); } else scrollToJump();
    // The moved issues, oldest first, then the selected one: in one list the last wins.
    if (st.reveal) { st.reveal = false; for (const id of [...st.lit, ctx.selected()]) if (id) elOf(id)?.scrollIntoView({ block: "nearest" }); }
    fly();
  });
  return st.month ? monthView() : listView();
}

/** Count the view that shows: List or Month. */
export const countCalendarView = () => api.count(st.month ? "calendar_month" : "calendar_list");
function setSide(s: Side) { api.count("calendar_side"); st.side = s; st.pop = null; ctx.render(); }
function setMonth(on: boolean) {
  st.month = on;
  countCalendarView();
  st.pop = null;
  st.reveal = true;
  savePref(VIEW, on ? "month" : "list");
  ctx.render();
}

// ---- List: the strip, then the day groups beside the pane --------------------------------------
function dots(items: Issue[]): HTMLElement {
  const sel = ctx.selected();
  return h("span", { class: "cal-dots" }, ...items.map((i) =>
    h("i", { class: `${i.list}${i.id === sel ? " sel" : ""}${st.lit.has(i.id) ? " lit" : ""}`, "data-dot": i.id })));
}

function strip(): HTMLElement {
  const all = shown();
  const today = localToday(), end = lastDay();
  const late = all.filter(isLate), later = all.filter((i) => due(i) > end);
  const edge = (key: "late" | "later", items: Issue[]) => {
    const label = `${key === "late" ? "Late" : `After ${short(end)}`}: ${[`${items.length} due`, split(items).replace(" · ", ", ")].filter(Boolean).join(", ")}`;
    return h("button", {
      type: "button", class: `cal-cell ${key}`, disabled: !items.length, onclick: () => jumpTo(key),
      title: label, "aria-label": label,
    }, h("span", { class: "cal-d" }, h("b", {}, key === "late" ? "Late" : "Later")), h("span", { class: "cal-n" }, items.length ? String(items.length) : ""), dots(items));
  };
  const cells: Node[] = [edge("late", late)];
  let week = "";
  for (const d of workdays()) {
    const items = all.filter((i) => due(i) === d);
    if (monday(d) !== week) { cells.push(h("span", { class: "cal-week", "aria-hidden": "true" })); week = monday(d); }
    const off = isDayOff(d);
    const label = `${full(d)}${off ? ", day off" : ""}: ${[`${items.length} due`, split(items).replace(" · ", ", ")].filter(Boolean).join(", ")}`;
    cells.push(h("button", {
      type: "button", class: `cal-cell${d === today ? " today" : ""}${d < today ? " past" : ""}${off ? " off" : ""}`, "data-day": d,
      "aria-label": label, "aria-current": d === today ? "date" : null,
      title: items.length ? label : `${label}. Drag an issue here to move it.`,
      style: items.length ? undefined : "cursor:default",
      onclick: () => { if (items.length) jumpTo(d); },
    }, h("span", { class: "cal-d" }, h("span", { class: "cal-wd" }, wd(d).slice(0, 1)), h("span", { class: "cal-dn" }, String(parse(d).getDate()))),
      h("span", { class: "cal-n" }, items.length ? String(items.length) : ""), dots(items)));
  }
  cells.push(h("span", { class: "cal-week", "aria-hidden": "true" }), edge("later", later));
  return h("div", { class: "cal-strip", role: "group", "aria-label": `Due per working day, next ${WEEKS} weeks` }, ...cells);
}

function jumpTo(key: string) {
  const g = groups().find((x) => x.key === key);
  if (!g) { ctx.toast(`Nothing is due ${full(key)}. Drag an issue here to move it.`); return; }
  notice(g.items[0].id);
  ctx.select(g.items[0].id);
  st.jump = key;
  ctx.render();
}

function scrollToJump() {
  const key = st.jump;
  st.jump = null;
  const list = document.querySelector<HTMLElement>(".cal-scroll");
  const sec = key ? document.querySelector<HTMLElement>(`.cal-group[data-group="${key}"]`) : null;
  if (!list || !sec) return;
  const top = list.scrollTop + sec.getBoundingClientRect().top - list.getBoundingClientRect().top - 4;
  list.scrollTo({ top, behavior: calm() ? "auto" : "smooth" });
}

function group(g: Group): HTMLElement {
  const today = localToday();
  const late = g.key === "late", later = g.key === "later";
  const name = late ? "Late" : later ? "Later" : dayName(g.key);
  const when = late ? `since ${short(due(g.items[0]))}` : later ? `after ${short(lastDay())}`
    : g.key === today || g.key === addDays(today, 1) ? full(g.key) : short(g.key);
  return h("section", { class: "ll-group cal-group", "data-group": g.key, "data-day": late || later ? undefined : g.key },
    h("h2", {}, h("span", { class: `ll-name${late ? " late" : g.key === today ? " cal-today" : ""}` }, name),
      h("span", { class: "ll-sum" }, [when, `${g.items.length} due`, split(g.items)].filter(Boolean).join(" · ")),
      h("span", { class: "ll-rule", "aria-hidden": "true" })),
    ...g.items.map((i) => row(i, late || later)));
}

function listView(): HTMLElement {
  const gs = groups();
  const sel = shown().find((i) => i.id === ctx.selected());
  return h("div", { class: "cal" },
    strip(),
    h("div", { class: "cal-key muted small" },
      currentSides().client_side ? h("span", {}, h("i", { class: "cal-sw" }), "Client") : "",
      currentSides().client_side ? h("span", {}, h("i", { class: "cal-sw internal" }), "Internal") : "",
      h("span", {}, h("i", { class: "cal-sw ring" }), "Selected or just moved"),
      h("span", {}, "Drag rows onto a day above or press ", h("kbd", {}, "["), " ", h("kbd", {}, "]"))),
    h("div", { class: "tl-grid ll-grid cal-cols" },
      h("div", { class: "tl-list ll-list cal-scroll", role: "listbox", "aria-label": "Issues by due day", "data-keep": "list" },
        ...(gs.length ? gs.map(group) : [h("p", { class: "muted" }, "No issues match the filter.")])),
      sel ? paneFor(sel) : h("section", { class: "tl-pane" }, h("p", { class: "muted" }, "Pick an issue to read it here."))));
}

// ---- Month: the late tray, the grid, a popover ---------------------------------------------------
function chip(i: Issue): HTMLElement {
  return h("div", {
    class: `cm-chip${i.priority === 1 || i.priority === 2 ? ` prio-${i.priority}` : ""}${i.id === ctx.selected() ? " sel" : ""}${st.lit.has(i.id) ? " cal-lit" : ""}`,
    role: "button", tabindex: "0", "data-id": i.id, "data-focus": `cal-item-${i.id}`,
    title: `${i.identifier} ${i.title} · ${i.client ?? i.project ?? "No project"}`,
    onclick: () => openIssue(i.id),
  }, taskAvatar(i.client, i.category, "sm"), h("span", { class: "cm-t" }, i.title));
}

/** A late issue in the tray, or an issue in a day's popover: avatar, title, then when and whose. */
function shortRow(i: Issue, fromDay?: string): HTMLElement {
  const when = isLate(i) ? h("span", { class: "late" }, `${short(due(i))}, late`) : short(due(i));
  return h("div", {
    class: `cm-li${i.priority === 1 || i.priority === 2 ? ` prio-${i.priority}` : ""}${i.id === ctx.selected() ? " sel" : ""}${st.lit.has(i.id) ? " cal-lit" : ""}`,
    role: "button", tabindex: "0", "data-id": i.id, "data-focus": `cal-item-${i.id}`,
    onclick: () => openIssue(i.id, fromDay),
  }, taskAvatar(i.client, i.category, "sm"),
    h("span", { class: "cm-lb" }, h("span", { class: "cm-lt" }, i.title),
      h("span", { class: "tl-meta" }, when, ` · ${i.identifier}`, i.client ?? i.project ? ` · ${i.client ?? i.project}` : "",
        ...(ctx.slip(i) ? [" · ", ctx.slip(i)] : []))));
}

function openIssue(id: string, fromDay?: string) {
  notice(id);
  ctx.select(id);
  st.pop = { kind: "issue", key: id, fromDay };
  ctx.render();
}

function cell(d: string): HTMLElement {
  const today = localToday();
  const items = onDay(d);
  if (isWeekend(d)) {
    const openDay = () => { if (!items.length) return; st.pop = { kind: "day", key: d }; ctx.render(); };
    return h("div", {
      class: `cm-cell wk${items.length ? " clickable" : ""}`, role: "gridcell", "data-day": d,
      "aria-label": `${full(d)}: ${items.length} due`,
      onclick: items.length ? (e: MouseEvent) => { if (!(e.target as Element).closest("button")) openDay(); } : undefined,
    },
      items.length ? h("button", {
        type: "button", class: "cm-wkn-btn", "data-focus": `cal-wk-${d}`,
        title: `${full(d)}: ${items.length} due — click to open`, "aria-label": `Open ${full(d)} (${items.length} due)`,
        onclick: openDay,
      }, String(items.length)) : "");
  }
  const num = parse(d).getDate() === 1 ? short(d) : String(parse(d).getDate());
  const off = isDayOff(d);
  return h("div", {
    class: `cm-cell${d < today ? " past" : ""}${d === today ? " today" : ""}${off ? " off" : ""}`, role: "gridcell",
    "data-day": d, "aria-label": `${full(d)}: ${items.length} due`, "aria-current": d === today ? "date" : null,
  },
    h("div", { class: "cm-date" }, h("span", { class: `cm-num${d === today ? " today" : ""}` }, num),
      off ? h("span", { class: "cm-off" }, "Day off") : d === today ? h("span", { class: "cm-today" }, "Today") : "",
      items.length > 2 ? h("span", { class: "cm-load" }, String(items.length)) : ""),
    ...items.map(chip));
}

function monthView(): HTMLElement {
  const days = gridDays();
  const minStart = addDays(firstMonday(), -14);
  const atStart = gridStart() <= minStart;
  const isThisWeek = gridStart() === firstMonday();
  const end = addDays(gridStart(), WEEKS * 7 - 3);           // the last Friday
  const after = shown().filter((i) => due(i) > addDays(end, 2));
  const late = tray();
  const shift = (weeks: number) => { st.start = weeks ? addDays(gridStart(), 7 * weeks) : null; st.pop = null; ctx.render(); };
  const names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((n, k) => h("span", { class: k > 4 ? "wk" : "" }, k > 4 ? n.slice(0, 1) : n));
  const weekRows = Array.from({ length: WEEKS }, (_, w) =>
    h("div", { role: "row", style: "display:contents" }, ...days.slice(w * 7, (w + 1) * 7).map(cell)));
  return h("div", { class: "cal cm" },
    h("div", { class: "cm-wrap" },
      h("aside", { class: `cm-tray${late.length ? "" : " none"}`, "aria-label": "Late" },
        h("h2", { class: "cm-th" }, h("span", { class: late.length ? "late" : "" }, "Late"), h("span", { class: "cm-thn" }, String(late.length))),
        // Under the heading: the toasts sit over the bottom of the window.
        late.length ? h("p", { class: "cm-hint muted small" }, "Drag one onto a day, or select it and press ", h("kbd", {}, "]"), ".") : "",
        late.length ? h("div", { class: "cm-tl cal-scroll", "data-keep": "tray" }, ...late.map((i) => shortRow(i))) : h("p", { class: "muted small" }, "Nothing is late.")),
      h("div", { class: "cm-cal" },
        h("div", { class: "cm-nav" },
          h("button", { type: "button", class: "ghost small-btn cm-arrow", "aria-label": "Earlier week", disabled: atStart, onclick: () => shift(-1) }, chevron(-1)),
          h("span", { class: "cm-range" }, `${short(gridStart())} – ${short(end)}`),
          h("button", { type: "button", class: "ghost small-btn cm-arrow", "aria-label": "Later week", onclick: () => shift(1) }, chevron(1)),
          isThisWeek ? "" : h("button", { type: "button", class: "link-btn", onclick: () => shift(0) }, "This week"),
          // At the top, not under the grid: the toasts at the bottom would cover it.
          after.length ? h("span", { class: "cm-after muted small" }, `${after.length} due after ${short(addDays(end, 2))} · `,
            h("button", { type: "button", class: "link-btn", onclick: () => shift(WEEKS) }, `Next ${WEEKS} weeks ›`)) : ""),
        h("div", { class: "cm-names", "aria-hidden": "true" }, ...names),
        h("div", { class: "cm-grid", role: "grid", "aria-label": `${short(gridStart())} – ${short(end)}` }, ...weekRows))),
    popover());
}

/** The week arrows' chevron, drawn like the sidebar's icons. */
function chevron(dir: -1 | 1): SVGElement {
  return svg("svg", { viewBox: "0 0 20 20", width: 14, height: 14, fill: "none", stroke: "currentColor", "stroke-width": 1.8,
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, svg("path", { d: dir < 0 ? "M12 5 7 10l5 5" : "M8 5l5 5-5 5" }));
}

function popover(): HTMLElement | "" {
  const p = st.pop;
  if (!p) return "";
  if (p.kind === "issue") {
    const i = shown().find((x) => x.id === p.key);
    if (!i) return "";
    const pane = paneFor(i);
    if (p.fromDay) {
      const back = h("div", { class: "pane-back" },
        h("button", { type: "button", class: "link-btn",
          onclick: () => { st.pop = { kind: "day", key: p.fromDay! }; ctx.render(); } },
          `← ${dayName(p.fromDay)}, ${short(p.fromDay)}`),
        h("kbd", {}, "esc"));
      pane.prepend(back);
    }
    return h("div", { class: "cm-pop", role: "dialog", "aria-label": i.identifier }, pane);
  }
  const items = onDay(p.key);
  return h("div", { class: "cm-pop day", role: "dialog", "aria-label": full(p.key) },
    h("section", { class: "tl-pane" }, h("h3", { class: "cm-ph" }, `${dayName(p.key)}, ${short(p.key)}`, h("span", { class: "muted" }, ` · ${items.length} due`)),
      h("div", { class: "cm-day" }, ...items.map((i) => shortRow(i, p.key)))));
}

/** A day holds the chips that fit; the rest fold into "+N more", never the selected or a moved one. */
function fold() {
  const keep = (id?: string) => id === ctx.selected() || st.lit.has(id ?? "");
  for (const c of document.querySelectorAll<HTMLElement>(".cm-cell:not(.wk)")) {
    if (c.scrollHeight <= c.clientHeight + 1) continue;
    const d = c.dataset.day!;
    const more = h("button", { class: "link-btn cm-more", onclick: () => { st.pop = { kind: "day", key: d }; ctx.render(); } });
    c.append(more);
    const chips = [...c.querySelectorAll<HTMLElement>(".cm-chip")].filter((x) => !keep(x.dataset.id));
    let n = 0;
    while (chips.length && c.scrollHeight > c.clientHeight + 1) { chips.pop()!.remove(); more.textContent = `+${++n} more`; }
    if (!n) more.remove();
  }
}

/** The popover goes beside its chip's day (or its tray row), on whichever side has room. */
function place() {
  const el = document.querySelector<HTMLElement>(".cm-pop");
  const p = st.pop;
  if (!el || !p) return;
  const i = p.kind === "issue" ? shown().find((x) => x.id === p.key) : undefined;
  const at = p.kind === "day" ? document.querySelector(`.cm-cell[data-day="${p.key}"]`)
    : elOf(p.key)?.closest(".cm-cell, .cm-li") ?? (i && document.querySelector(`.cm-cell[data-day="${due(i)}"]`));
  if (!at) { st.pop = null; el.remove(); return; }       // moved off the grid
  const r = at.getBoundingClientRect();
  const w = el.offsetWidth, ht = el.offsetHeight;
  el.style.left = `${r.right + 8 + w < innerWidth - 8 ? r.right + 8 : Math.max(8, r.left - 8 - w)}px`;
  el.style.top = `${Math.max(8, Math.min(r.top, innerHeight - ht - 8))}px`;
}

// A click outside the popover closes it, removed in place so the click still lands on its target.
document.addEventListener("pointerdown", (e) => {
  const t = e.target as Element;
  if (!st.pop || t.closest?.(".cm-pop, .cm-chip, .cm-li, .cm-more, .cm-wkn-btn, .cm-cell.wk.clickable, .toasts, .overlay, .pick-menu")) return;
  st.pop = null;
  document.querySelector(".cm-pop")?.remove();
}, true);

// The grid's rows follow the window's height: fold the days again.
let resizing = 0;
addEventListener("resize", () => {
  cancelAnimationFrame(resizing);
  resizing = requestAnimationFrame(() => { if (document.querySelector(".cm-grid")) ctx.render(); });
});

// ---- drag an issue onto a day -----------------------------------------------------------------------
let drag: { id: string; el: HTMLElement; x: number; y: number; ghost: HTMLElement | null; over: HTMLElement | null } | null = null;
let dragged = false;

document.addEventListener("pointerdown", (e) => {
  const t = e.target as Element;
  const el = t.closest?.<HTMLElement>(ITEM);
  if (!el || e.button !== 0 || t.closest("button, input, a, select, details")) return;
  drag = { id: el.dataset.id!, el, x: e.clientX, y: e.clientY, ghost: null, over: null };
});
document.addEventListener("pointermove", (e) => {
  if (!drag) return;
  if (!drag.ghost) {
    if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 5) return;
    drag.ghost = drag.el.cloneNode(true) as HTMLElement;
    drag.ghost.classList.add("cal-ghost");
    drag.ghost.style.width = `${Math.min(drag.el.getBoundingClientRect().width, 280)}px`;
    document.body.append(drag.ghost);
    document.body.classList.add("cal-dragging");
    drag.el.classList.add("cal-source");
  }
  drag.ghost.style.transform = `translate(${e.clientX + 10}px, ${e.clientY + 8}px)`;
  const over = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>(".cal [data-day]") ?? null;
  if (over !== drag.over) { drag.over?.classList.remove("cal-over"); over?.classList.add("cal-over"); drag.over = over; }
});
function endDrag(drop: boolean) {
  const d = drag;
  drag = null;
  if (!d?.ghost) return;
  dragged = true;                   // the click that ends the drag selects nothing
  setTimeout(() => { dragged = false; });
  d.ghost.remove();
  d.over?.classList.remove("cal-over");
  d.el.classList.remove("cal-source");
  document.body.classList.remove("cal-dragging");
  const i = ctx.issues()?.find((x) => x.id === d.id);
  if (drop && d.over && i) moveTo(i, d.over.dataset.day!);
}
document.addEventListener("pointerup", () => endDrag(true));
document.addEventListener("pointercancel", () => endDrag(false));
document.addEventListener("click", (e) => { if (dragged) { e.preventDefault(); e.stopPropagation(); } }, true);

// Point at a moved issue for a moment and its outline goes.
document.addEventListener("pointerover", (e) => {
  const el = (e.target as Element).closest?.<HTMLElement>(".cal .cal-lit[data-id]");
  if (el && !drag) setTimeout(() => notice(el.dataset.id!), 700);
});

// ---- keys ---------------------------------------------------------------------------------------------
/** The page's keys; true when it used the key. */
export function calendarKey(e: KeyboardEvent): boolean {
  if (e.metaKey || e.ctrlKey || e.altKey) return false;
  const list = order();
  const i = list.find((x) => x.id === ctx.selected());
  const step = (n: number) => {
    if (!list.length) return;
    const at = i ? list.indexOf(i) : -1;
    const id = list[Math.max(0, Math.min(list.length - 1, at < 0 ? 0 : at + n))].id;
    notice(id);
    ctx.select(id);
    if (st.pop) st.pop = { kind: "issue", key: id };
    st.reveal = true;
    ctx.render();
    focusSelectedRow();
  };
  // An open status or priority menu in the pane takes the digits.
  const menu = !!document.querySelector("details.pill-menu[open]");
  // They move the selected issue's date: not while one of its sub-issues is open in the pane.
  if (["[", "]", "{", "}"].includes(e.key) && isSubOpen()) return false;
  switch (e.key) {
    case "j": case "ArrowDown": step(1); break;
    case "k": case "ArrowUp": step(-1); break;
    case "]": if (i) moveTo(i, addWorkdays(isLate(i) ? addDays(localToday(), -1) : due(i), 1)); break;
    case "[": if (i) moveTo(i, addWorkdays(due(i), -1)); break;
    case "}": if (i) moveTo(i, addDays(due(i), 7)); break;
    case "{": if (i) moveTo(i, addDays(due(i), -7)); break;
    case "v": setMonth(!st.month); break;
    case "1": case "2": case "3":
      if (menu || !currentSides().client_side) return false;
      api.count("key_calendar_side");
      setSide((["all", "client", "internal"] as const)[Number(e.key) - 1]);
      break;
    case "Enter":
    case " ": {      // Month: the focused chip, else the selected one (Enter/Space on another control is the control's own)
      const at = e.target as Element;
      const chipEl = at.closest?.<HTMLElement>(".cm-chip, .cm-li");
      const id = chipEl?.dataset.id
        ?? (e.key === "Enter" && st.month && !at.closest?.("button, a, input, select, textarea") ? i?.id : undefined);
      if (!id) return false;
      openIssue(id);
      break;
    }
    case "Escape": {
      if (!st.pop || document.querySelector("details[open]") || isSubOpen()) return false;
      const prev = st.pop;
      st.pop = null;
      ctx.render();
      requestAnimationFrame(() => {
        const back = prev.kind === "issue"
          ? document.querySelector<HTMLElement>(`[data-focus="cal-item-${CSS.escape(prev.key)}"]`)
          : document.querySelector<HTMLElement>(`[data-focus="cal-wk-${CSS.escape(prev.key)}"]`)
            ?? document.querySelector<HTMLElement>(`.cm-cell[data-day="${CSS.escape(prev.key)}"] .cm-more`);
        back?.focus({ preventScroll: true });
      });
      break;
    }
    default: return false;
  }
  e.preventDefault();
  return true;
}
