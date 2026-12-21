// Insights → Time tab: weekly and monthly hours by client, ticket breakdown, folder assignment,
// week day-strip editing, and plain-text report copy.
import { api, ApiError } from "./api";
import type { HoursReport } from "./api";
import { copyText, h, loadPref, savePref } from "./dom";
import { hoursStep } from "./hours";
import type { HoursCtx } from "./hours";
import { INTERNAL, NO_TICKET } from "./hours-rows";
import {
  aggregateTime, copyReportText, createTimeStore, hrs1, itemSource, timeLead, timePeriod, weekDays,
} from "./hours-time";
import type { TimeGroup, TimeItem, TimePeriod, TimeSummary, TimeUnit } from "./hours-time";
import { panelHead, rangeStepButton, scrollToEl, tile } from "./insights-ui";
import { localToday } from "./issues";
import { currentSides } from "./settings";

export interface TimeViewCtx {
  rerender: () => void;
  hoursCtx: () => HoursCtx;
}

const RULES: [string, string, string][] = [
  ["Estimate", "", "Prompts you typed in Claude Code (up to 15 min each), plus 15 min for a closed ticket with no trace."],
  ["Wrap my day", "", "Each evening, Wrap my day shows the day's estimate by client. Change the hours that are wrong and save."],
  ["Confirmed", "tm-confirmed", "Hours from a day you answered. Your hours replace the estimate, and each client's tickets keep their shares."],
  ["Estimate only", "tm-estimate", "Hours from a day you skipped or have not wrapped yet. The day stays in every report with its estimate."],
  ["No ticket", "", "Prompts in a folder with no ticket. Pick Belongs to… once to put that folder's hours on a client across all days."],
];

const SUB_LIMIT = 8;

const openClients = new Set<string>();
const showAllClients = new Set<string>();
let redraw: () => void = () => {};

const store = createTimeStore({
  fetchReport: (start, end) => api.hoursReport(start, end),
  onChange: () => redraw(),
  initialUnit: loadPref("todohub.timeUnit") === "month" ? "month" : "week",
  formatError: (e) => (e instanceof ApiError ? e.message : String(e)),
});

function setUnit(to: TimeUnit, rerender: () => void) {
  redraw = rerender;
  if (store.setUnit(to)) savePref("todohub.timeUnit", to);
}

function stepPeriod(delta: -1 | 1, rerender: () => void) {
  redraw = rerender;
  store.step(delta);
}

/** Period controls on the Insights tab line when Time is active. */
export function timeControls(rerender: () => void): HTMLElement {
  redraw = rerender;
  const unit = store.unit();
  const back = store.back();
  const period = timePeriod(unit, back, localToday());
  const seg = (id: TimeUnit, label: string, key: string) =>
    h("button", {
      type: "button", class: `seg${unit === id ? " on" : ""}`, "aria-pressed": String(unit === id),
      title: `${label} view (${key})`, "data-focus": `time-unit-${id}`,
      onclick: () => setUnit(id, rerender),
    }, label);
  return h("span", { class: "insights-controls tm-controls" },
    h("span", { class: "segmented", role: "group", "aria-label": "Report by" }, seg("week", "Week", "1"), seg("month", "Month", "2")),
    h("span", { class: "tm-step" },
      rangeStepButton(-1, false, "time-step--1", () => stepPeriod(-1, rerender)),
      h("span", { class: "tm-label" }, h("b", {}, period.name), h("span", {}, period.label)),
      rangeStepButton(1, back === 0, "time-step-1", () => stepPeriod(1, rerender))));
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
  store.invalidate();
}

function pct(part: number, total: number): string {
  return total > 0 ? `${Math.round((100 * part) / total)}% of the hours` : "";
}

function bar(g: TimeGroup, max: number): HTMLElement {
  const w = max > 0 ? g.hours / max : 0;
  // Normalize segment flex weights to sum to 100 so rows under 1.0 h still fill 100% of .tm-bar.
  const cf = g.hours > 0 ? (100 * g.confirmed) / g.hours : 0;
  const ef = g.hours > 0 ? (100 * g.estimateOnly) / g.hours : 0;
  return h("span", {
    class: "tm-bar",
    style: `--w:${w}`,
    title: `${hrs1(g.confirmed)} h confirmed, ${hrs1(g.estimateOnly)} h estimate only`,
  },
  cf > 0 ? h("i", { class: "tm-confirmed", style: `flex:${cf}` }) : "",
  ef > 0 ? h("i", { class: "tm-estimate", style: `flex:${ef}` }) : "");
}

function clientTable(agg: TimeSummary, ctx: TimeViewCtx): HTMLElement {
  const max = Math.max(0.01, ...agg.groups.map((g) => g.hours));
  const hctx = ctx.hoursCtx();
  const folderChoices = [...hctx.clients, INTERNAL];

  const assignFolder = async (folder: string, target: string, sel: HTMLSelectElement) => {
    if (!target) return;
    sel.disabled = true;
    try {
      await api.setWorkFolder(folder, target);
      invalidateTime();
      hctx.toast(`Hours in ${folder} now go to ${target}, across all days.`);
      ctx.rerender();
    } catch (e) {
      sel.disabled = false;
      hctx.fail(e);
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
              onclick: () => {
                showAllClients.add(g.client);
                ctx.rerender();
                document.querySelector<HTMLElement>(`[data-focus="time-client-${CSS.escape(g.client)}"]`)?.focus({ preventScroll: true });
              },
            }, `+ ${rest} more (${hrs1(restHrs)} h)`))));
      }
    }
    return out;
  };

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
          h("td", { class: "num" }, agg.confirmedHours >= 0.05 ? hrs1(agg.confirmedHours) : "–"),
          h("td", { class: "num" }, agg.estimateOnlyHours >= 0.05 ? hrs1(agg.estimateOnlyHours) : "–"),
          h("td", { class: "num" }, agg.ticketCount ? String(agg.ticketCount) : "–")))));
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
        "data-focus": `time-day-${d.day}`,
        "aria-label": `Edit hours for ${full} (${d.answered ? "answered" : "not answered yet"})`,
        title: `Edit hours for ${full}`,
        onclick: () => hoursStep(d.day, ctx.hoursCtx(), { onSaved: () => { invalidateTime(); ctx.rerender(); } }),
      }, d.label, " ", h("span", { "aria-hidden": "true" }, d.answered ? "✓" : "–"));
      return i ? [h("span", { class: "tm-dot", "aria-hidden": "true" }, "·"), btn] : [btn];
    }));
}

function errorBanner(prefix: string, message: string, onRetry: () => void): HTMLElement {
  return h("div", { class: "banner error", role: "alert" },
    `${prefix}: ${message} `,
    h("button", {
      type: "button", class: "link-btn", style: "color:inherit;text-decoration:underline;margin-left:6px",
      onclick: onRetry,
    }, "Try again"));
}

/** Insights → Time view. */
export function timeView(ctx: TimeViewCtx): HTMLElement {
  redraw = ctx.rerender;
  const today = localToday();
  const unit = store.unit();
  const period = timePeriod(unit, store.back(), today);
  const key = `${period.prevStart}:${period.fetchEnd}`;
  store.ensure(key, period.prevStart, period.fetchEnd);
  const entry = store.entry(key);
  const retry = () => store.retry(key, period.prevStart, period.fetchEnd);

  if (!entry?.data) {
    if (entry?.error) return errorBanner("Couldn't load hours", entry.error, retry);
    return h("div", { class: "empty" }, h("p", { class: "muted" }, "Estimating hours…"));
  }

  const data = entry.data;
  const agg = aggregateTime(data.rows, data.answered, period);
  const clientSide = currentSides().client_side;
  const hctx = ctx.hoursCtx();
  const openLoose = () => {
    if (agg.noTicketHours > 0) {
      openClients.add(NO_TICKET);
      ctx.rerender();
      const target = document.querySelector<HTMLElement>(`[data-focus="time-client-${CSS.escape(NO_TICKET)}"]`);
      scrollToEl(target?.closest("tr") ?? target ?? document.getElementById("panel-time"), "center");
      target?.focus({ preventScroll: true });
    } else {
      scrollToEl(document.getElementById("panel-time"), "start");
    }
  };

  return h("div", { class: "insights" },
    entry.error ? errorBanner("Couldn't refresh hours", entry.error, retry) : "",
    data.error ? h("div", { class: "banner error", role: "alert" }, `Couldn't refresh every day: ${data.error}`) : "",
    h("div", { class: "tiles" },
      tile("Hours", hrs1(agg.totalHours), `${hrs1(agg.prevHours)} in the ${unit} before`,
        `Estimated and confirmed hours ${period.when}.`, "panel-time", "", "", { focusId: "time-tile-hours" }),
      clientSide ? tile("Client work", hrs1(agg.clientHours), pct(agg.clientHours, agg.totalHours),
        "Hours on your client-labeled tickets and client answers.", "panel-time", "", "", { focusId: "time-tile-client" }) : "",
      tile("Confirmed", hrs1(agg.confirmedHours), pct(agg.confirmedHours, agg.totalHours),
        "Hours from days you answered in Wrap my day.", "panel-time", "", "", { focusId: "time-tile-confirmed" }),
      tile("No ticket", hrs1(agg.noTicketHours), agg.noTicketHours ? "open the row to place it" : agg.totalHours ? "all placed" : "none",
        "Prompts in folders that named no ticket.", openLoose, agg.noTicketHours ? "warn" : "", "", { focusId: "time-tile-no-ticket" })),

    h("section", { class: "panel", id: "panel-time" },
      panelHead("By client"),
      h("p", { class: "lead" }, timeLead(agg, period, clientSide)),
      dayStrip(period, today, data, ctx),
      agg.groups.length
        ? h("div", { class: "legend" },
            h("span", { class: "key tm-confirmed" }), "Confirmed in Wrap my day",
            h("span", { class: "key tm-estimate" }), "Estimate only")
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
              hctx.toast(`Copied ${lines} ${lines === 1 ? "line" : "lines"} (${period.name}).`);
            } else {
              hctx.fail("Couldn't copy to the clipboard.");
            }
          },
        }, "Copy for the report"),
        h("span", { class: "muted small" },
          period.unit === "week"
            ? "Click a client to see its tickets, or a day above to edit it."
            : "Click a client to see its tickets."))),

    h("section", { class: "panel" },
      panelHead("How the hours are estimated"),
      h("dl", { class: "tm-rules" },
        ...RULES.flatMap(([name, cls, text]) => [
          h("dt", {}, cls ? h("span", { class: `key ${cls}` }) : "", name),
          h("dd", {}, text),
        ]))));
}
