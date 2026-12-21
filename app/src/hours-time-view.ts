// Insights → Time tab: weekly and monthly hours by client, ticket breakdown, folder assignment,
// week day-strip editing, and plain-text report copy.
import { api, ApiError } from "./api";
import type { HoursReport } from "./api";
import { copyText, h, loadPref, savePref } from "./dom";
import { hoursStep } from "./hours";
import type { HoursCtx } from "./hours";
import {
  aggregateTime, copyReportText, hrs1, INTERNAL, itemSource, NO_TICKET, timeLead, timePeriod, weekDays,
} from "./hours-time";
import type { TimeGroup, TimeItem, TimePeriod, TimeSummary, TimeUnit } from "./hours-time";
import { localToday } from "./issues";
import { currentSides } from "./settings";

export interface TimeViewCtx {
  rerender: () => void;
  hoursCtx: () => HoursCtx;
  toast: (message: string) => void;
  fail: (e: unknown) => void;
}

const RULES: [string, string, string][] = [
  ["Estimate", "", "Prompts you typed in Claude Code (up to 15 min each), plus 15 min for a closed ticket with no trace."],
  ["Wrap my day", "", "Each evening, Wrap my day shows the day's estimate by client. Change the hours that are wrong and save."],
  ["Confirmed", "tm-measured", "Hours from a day you answered. Your hours replace the estimate, and each client's tickets keep their shares."],
  ["Estimate only", "tm-assumed", "Hours from a day you skipped or have not wrapped yet. The day stays in every report with its estimate."],
  ["No ticket", "", "Prompts in a folder with no ticket. Pick Belongs to… once to put that folder's hours on a client across all days."],
];

const SUB_LIMIT = 8;

let unit: TimeUnit = loadPref("todohub.timeUnit") === "month" ? "month" : "week";
let back = 0;
let gen = 0;
const openClients = new Set<string>();
const showAllClients = new Set<string>();
const reports = new Map<string, { at: number; data?: HoursReport; error?: string }>();

function setUnit(to: TimeUnit, rerender: () => void) {
  if (unit === to) return;
  unit = to;
  back = 0;
  savePref("todohub.timeUnit", to);
  rerender();
}

function stepPeriod(delta: -1 | 1, rerender: () => void) {
  if (back - delta < 0) return;
  back -= delta;
  rerender();
}

/** Period controls on the Insights tab line when Time is active. */
export function timeControls(rerender: () => void): HTMLElement {
  const period = timePeriod(unit, back, localToday());
  const seg = (id: TimeUnit, label: string, key: string) =>
    h("button", {
      type: "button", class: `seg${unit === id ? " on" : ""}`, "aria-pressed": String(unit === id),
      title: `${label} view (${key})`, "data-focus": `time-unit-${id}`,
      onclick: () => setUnit(id, rerender),
    }, label);
  const arrow = (d: -1 | 1) =>
    h("button", {
      type: "button", class: "ghost small-btn range-step", disabled: d > 0 && back === 0,
      "aria-label": d < 0 ? "Earlier" : "Later", title: d < 0 ? "Earlier ( [ )" : "Later ( ] )",
      "data-focus": `time-step-${d}`, onclick: () => stepPeriod(d, rerender),
    }, d < 0 ? "‹" : "›");
  return h("span", { class: "insights-controls tm-controls" },
    h("span", { class: "segmented", role: "group", "aria-label": "Report by" }, seg("week", "Week", "1"), seg("month", "Month", "2")),
    h("span", { class: "tm-step" },
      arrow(-1),
      h("span", { class: "tm-label" }, h("b", {}, period.name), h("span", {}, period.label)),
      arrow(1)));
}

/** Keyboard shortcuts on Insights → Time: 1/2 switch Week/Month, [ ] step earlier/later. */
export function timeKey(e: KeyboardEvent, rerender: () => void): boolean {
  if (e.metaKey || e.ctrlKey || e.altKey) return false;
  if (e.key === "1") setUnit("week", rerender);
  else if (e.key === "2") setUnit("month", rerender);
  else if (e.key === "[") stepPeriod(-1, rerender);
  else if (e.key === "]") stepPeriod(1, rerender);
  else return false;
  e.preventDefault();
  return true;
}

export function invalidateTime() {
  gen += 1;
  reports.clear();
}

async function loadReport(key: string, start: string, end: string, rerender: () => void) {
  const g = gen;
  try {
    const data = await api.hoursReport(start, end);
    if (g !== gen) return;
    reports.set(key, { at: Date.now(), data });
  } catch (e) {
    if (g !== gen) return;
    reports.set(key, { ...reports.get(key), at: Date.now(), error: e instanceof ApiError ? e.message : String(e) });
  }
  rerender();
}

function tile(label: string, value: string, sub: string, title: string, onClick?: () => void, tone = ""): HTMLElement {
  return h("button", { type: "button", class: `tile ${tone}`.trim(), title, onclick: onClick ?? undefined },
    h("span", { class: "tile-label" }, h("span", {}, label)),
    h("span", { class: "tile-value" }, value),
    sub ? h("span", { class: "tile-sub" }, sub) : "");
}

function pct(part: number, total: number): string {
  return total > 0 ? `${Math.round((100 * part) / total)}% of the hours` : "";
}

function bar(g: TimeGroup, max: number): HTMLElement {
  const w = max > 0 ? g.hours / max : 0;
  return h("span", {
    class: "tm-bar",
    style: `--w:${w}`,
    title: `${hrs1(g.confirmed)} h confirmed, ${hrs1(g.estimateOnly)} h estimate only`,
  },
  g.confirmed > 0 ? h("i", { class: "tm-measured", style: `flex:${g.confirmed}` }) : "",
  g.estimateOnly > 0 ? h("i", { class: "tm-assumed", style: `flex:${g.estimateOnly}` }) : "");
}

function clientTable(agg: TimeSummary, ctx: TimeViewCtx): HTMLElement {
  const max = Math.max(0.01, ...agg.groups.map((g) => g.hours));
  const folderChoices = [...ctx.hoursCtx().clients, INTERNAL];

  const assignFolder = async (folder: string, target: string, sel: HTMLSelectElement) => {
    if (!target) return;
    sel.disabled = true;
    try {
      await api.setWorkFolder(folder, target);
      invalidateTime();
      ctx.toast(`Hours in ${folder} now go to ${target}, across all days.`);
      ctx.rerender();
    } catch (e) {
      sel.disabled = false;
      ctx.fail(e);
    }
  };

  const subRow = (g: TimeGroup, it: TimeItem): HTMLElement => {
    const name = it.kind === "folder"
      ? [h("b", {}, it.folder), g.client !== NO_TICKET ? "Other work" : ""]
      : it.kind === "answer"
        ? [h("b", {}, "Other work")]
        : [h("b", {}, it.identifier), it.title];
    const assign = it.kind === "folder" && g.client === NO_TICKET
      ? h("select", {
          class: "tm-assign", "aria-label": `Where the folder ${it.folder} belongs`,
          onclick: (e: Event) => e.stopPropagation(),
          onchange: (e: Event) => {
            const sel = e.target as HTMLSelectElement;
            const chosen = sel.value;
            sel.value = "";
            void assignFolder(it.folder, chosen, sel);
          },
        },
        h("option", { value: "" }, "Belongs to…"),
        ...folderChoices.map((c) => h("option", { value: c }, c)))
      : "";
    return h("tr", { class: "tm-sub" },
      h("td", { title: it.title || it.folder || "Other work" }, ...name),
      h("td", { class: "num" }, hrs1(it.hours)),
      h("td", { class: "tm-why", colSpan: 4 },
        h("span", { class: "tm-why-row" }, h("span", { class: "tm-why-text", title: itemSource(it) }, itemSource(it)), assign)));
  };

  const groupRows = (g: TimeGroup): HTMLElement[] => {
    const isOpen = openClients.has(g.client);
    const showAll = showAllClients.has(g.client);
    const visible = showAll ? g.items : g.items.slice(0, SUB_LIMIT);
    const rest = g.items.length - visible.length;
    const toggle = () => {
      if (isOpen) openClients.delete(g.client); else openClients.add(g.client);
      ctx.rerender();
    };
    const out: HTMLElement[] = [
      h("tr", { class: `tm-group${g.client === NO_TICKET ? " tm-warn" : ""}`, onclick: toggle },
        h("td", {},
          h("button", {
            type: "button", class: "link-btn", "aria-expanded": String(isOpen),
            "data-focus": `time-client-${g.client}`,
            onclick: (e: Event) => { e.stopPropagation(); toggle(); },
          }, h("span", { class: "tm-caret", "aria-hidden": "true" }, isOpen ? "▾" : "▸"), g.client)),
        h("td", { class: "num" }, hrs1(g.hours)),
        h("td", {}, bar(g, max)),
        h("td", { class: "num" }, g.confirmed >= 0.05 ? hrs1(g.confirmed) : "–"),
        h("td", { class: "num" }, g.estimateOnly >= 0.05 ? hrs1(g.estimateOnly) : "–"),
        h("td", { class: "num" }, g.tickets ? String(g.tickets) : "–")),
    ];
    if (isOpen) {
      out.push(...visible.map((it) => subRow(g, it)));
      if (rest > 0) {
        const restHrs = g.items.slice(SUB_LIMIT).reduce((n, it) => n + it.hours, 0);
        out.push(h("tr", { class: "tm-sub" },
          h("td", { colSpan: 6 },
            h("button", {
              type: "button", class: "link-btn",
              onclick: () => { showAllClients.add(g.client); ctx.rerender(); },
            }, `+ ${rest} more (${hrs1(restHrs)} h)`))));
      }
    }
    return out;
  };

  const allConfirmed = agg.confirmedHours;
  const allEstimate = Math.max(0, agg.totalHours - allConfirmed);
  const allTickets = agg.groups.reduce((n, g) => n + g.tickets, 0);

  return h("div", { class: "tbl-wrap" },
    h("table", { class: "stats tm" },
      h("thead", {}, h("tr", {},
        h("th", {}, "Client"),
        h("th", { class: "num" }, "Hours"),
        h("th", { class: "tm-barcol", "aria-label": "Confirmed vs estimate bar" }, ""),
        h("th", { class: "num" }, "Confirmed"),
        h("th", { class: "num" }, "Estimate only"),
        h("th", { class: "num" }, "Tickets"))),
      h("tbody", {},
        ...agg.groups.flatMap(groupRows),
        h("tr", { class: "total" },
          h("td", {}, "All"),
          h("td", { class: "num" }, hrs1(agg.totalHours)),
          h("td", {}),
          h("td", { class: "num" }, allConfirmed >= 0.05 ? hrs1(allConfirmed) : "–"),
          h("td", { class: "num" }, allEstimate >= 0.05 ? hrs1(allEstimate) : "–"),
          h("td", { class: "num" }, allTickets ? String(allTickets) : "–")))));
}

function dayStrip(period: TimePeriod, today: string, data: HoursReport, ctx: TimeViewCtx): HTMLElement | "" {
  const days = weekDays(period, today, data.rows, data.answered);
  if (!days.length) return "";
  return h("div", { class: "tm-days", role: "group", "aria-label": "Days of this week" },
    ...days.flatMap((d, i) => {
      const full = new Date(`${d.day}T12:00:00`).toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
      const btn = h("button", {
        type: "button",
        class: `tm-day${d.answered ? " done" : ""}`,
        "aria-label": `Edit hours for ${full} (${d.answered ? "answered" : "not answered yet"})`,
        title: `Edit hours for ${full}`,
        onclick: () => hoursStep(d.day, ctx.hoursCtx(), undefined, () => { invalidateTime(); ctx.rerender(); }),
      }, d.label, " ", h("span", { "aria-hidden": "true" }, d.answered ? "✓" : "–"));
      return i ? [h("span", { class: "tm-dot", "aria-hidden": "true" }, "·"), btn] : [btn];
    }));
}

/** Insights → Time view. */
export function timeView(ctx: TimeViewCtx): HTMLElement {
  const today = localToday();
  const period = timePeriod(unit, back, today);
  const key = `${period.prevStart}:${period.fetchEnd}`;
  if (Date.now() - (reports.get(key)?.at ?? 0) > 60_000) {
    reports.set(key, { ...reports.get(key), at: Date.now() });
    void loadReport(key, period.prevStart, period.fetchEnd, ctx.rerender);
  }
  const entry = reports.get(key);
  if (!entry?.data) {
    if (entry?.error) {
      return h("div", { class: "banner error", role: "alert" },
        `Couldn't load hours: ${entry.error} `,
        h("button", {
          type: "button", class: "link-btn", style: "color:inherit;text-decoration:underline;margin-left:6px",
          onclick: () => { reports.delete(key); ctx.rerender(); },
        }, "Try again"));
    }
    return h("div", { class: "empty" }, h("p", { class: "muted" }, "Estimating hours…"));
  }

  const data = entry.data;
  const agg = aggregateTime(data.rows, data.answered, period);
  const clientSide = currentSides().client_side;
  const scrollToTable = () => document.getElementById("panel-time")?.scrollIntoView({ behavior: "smooth", block: "start" });
  const openLoose = () => {
    if (agg.noTicketHours > 0) { openClients.add(NO_TICKET); ctx.rerender(); }
    scrollToTable();
  };

  return h("div", { class: "insights" },
    data.error ? h("div", { class: "banner error", role: "alert" }, `Couldn't refresh every day: ${data.error}`) : "",
    h("div", { class: "tiles" },
      tile("Hours", hrs1(agg.totalHours), `${hrs1(agg.prevHours)} in the ${unit} before`,
        `Estimated and confirmed hours ${period.when}.`, scrollToTable),
      clientSide ? tile("Client work", hrs1(agg.clientHours), pct(agg.clientHours, agg.totalHours),
        "Hours on your client-labeled tickets and client answers.", scrollToTable) : "",
      tile("Confirmed", hrs1(agg.confirmedHours), pct(agg.confirmedHours, agg.totalHours),
        "Hours from days you answered in Wrap my day.", scrollToTable),
      tile("No ticket", hrs1(agg.noTicketHours), agg.noTicketHours ? "open the row to place it" : agg.totalHours ? "all placed" : "none",
        "Prompts in folders that named no ticket.", openLoose, agg.noTicketHours ? "warn" : "")),

    h("section", { class: "panel", id: "panel-time" },
      h("div", { class: "panel-head" }, h("span", { class: "panel-title" }, h("h2", {}, "By client"))),
      h("p", { class: "lead" }, timeLead(agg, period, clientSide)),
      dayStrip(period, today, data, ctx),
      agg.groups.length
        ? h("div", { class: "legend" },
            h("span", { class: "key tm-measured" }), "Confirmed in Wrap my day",
            h("span", { class: "key tm-assumed" }), "Estimate only")
        : "",
      agg.groups.length
        ? clientTable(agg, ctx)
        : h("p", { class: "muted small" }, "Turn on Claude Code prompts or answer a day above to see hours here."),
      h("div", { class: "tm-actions" },
        h("button", {
          type: "button", class: "primary small-btn", disabled: !agg.groups.some((g) => g.client !== NO_TICKET),
          onclick: async () => {
            const { text, lines } = copyReportText(agg, period);
            if (await copyText(text)) {
              ctx.toast(lines ? `Copied ${lines} ${lines === 1 ? "line" : "lines"} for ${period.name.toLowerCase()}.` : "Copied.");
            } else {
              ctx.fail("Couldn't copy to the clipboard.");
            }
          },
        }, "Copy for the report"),
        h("span", { class: "muted small" },
          period.unit === "week"
            ? "Click a client to see its tickets, or a day above to edit it."
            : "Click a client to see its tickets."))),

    h("section", { class: "panel" },
      h("div", { class: "panel-head" }, h("span", { class: "panel-title" }, h("h2", {}, "How the hours are estimated"))),
      h("dl", { class: "tm-rules" },
        ...RULES.flatMap(([name, cls, text]) => [
          h("dt", {}, cls ? h("span", { class: `key ${cls}` }) : "", name),
          h("dd", {}, text),
        ]))));
}
