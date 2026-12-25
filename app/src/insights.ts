// Insights tab. Overview: stat tiles over the panels (client vs internal, by client, issues, pull requests,
// slipped due dates, approval rate), for one list and a range of weeks. Weekly digest: one week written
// out (backend digest.py). Time, with Hours on: your hours by client for a week or a month (backend hours.py).
import { api, ApiError } from "./api";
import type { ApprovalStats, ByList, Digest, HoursReport, Issue, IssueStats, IssueWeeks, PullWeeks, RangeCost, Run, Slips, WeekCost } from "./api";
import { copyText, h, link, loadPref, modal, pageHead, savePref, svg } from "./dom";
import { savedName } from "./display";
import { hoursStep } from "./hours";
import type { HoursCtx } from "./hours";
import { INTERNAL, itemSource, NO_TICKET, reportByClient, reportLead, tenths } from "./hours-rows";
import { addDays, monday, periodOf, weeksBetween, weeksOf } from "./insights-range";
import { linesByRepo, scaleTop } from "./insights-lines";
import { signalLabel, summarizeSignals, topReasonSummary } from "./insights-signals";
import type { Period, Range, Weeks } from "./insights-range";
import { localToday } from "./issues";
import { clock, num, usd } from "./locale";
import { currentSides } from "./settings";

type GoTab = (tab: "inbox" | "client" | "internal", highlight?: string[]) => void;
/** How Insights redraws and opens the rest of the app, your open issues, and what the hours step needs. */
export type InsightsCtx = { rerender: (opts?: { ifChanged: boolean }) => void; go: GoTab; pickClient: (name: string) => void; pickProject: (name: string) => void; issues: Issue[];
  hours: HoursCtx };
type Side = "all" | "client" | "internal";

const SIDES: [Side, string][] = [["all", "All"], ["client", "Client"], ["internal", "Internal"]];
const LENGTHS = [4, 8, 13];                  // "Last N weeks" in the range menu
const DIGEST_WEEKS = 26;                     // how far back /api/digest goes

let ctx: InsightsCtx;
const MODES = ["overview", "digest", "time"] as const;
let mode = MODES.find((id) => id === loadPref("todohub.insightsView")) ?? "overview";
/** Time shows only with Hours on (Settings → You). */
const shownMode = () => (mode === "time" && !currentSides().hours ? "overview" : mode);
let side: Side = SIDES.find(([id]) => id === savedName(loadPref("todohub.insightsSide")))?.[0] ?? "all";
let range: Range = { kind: "last", weeks: LENGTHS.find((n) => String(n) === loadPref("todohub.insightsWeeks")) ?? 8, back: 0 };
const ISSUE_VIEWS = ["opened", "still_open", "close_days"] as const;
let issuesView = ISSUE_VIEWS.find((id) => id === loadPref("todohub.insightsIssues")) ?? "opened";
let digestWeek = 0;                          // 0 = this week, 1 = last week, …
const digests = new Map<number, { at: number; data?: Digest; error?: string }>();
let showAllWins = false;
let showAllProjects = false;                // By client: every project under Internal, not the first six

const REASONS: Record<string, string> = {
  not_mine: "Not mine", already_done: "Already done", noise: "Not a task", duplicate: "Duplicate",
  other: "Other",
};
const SOURCES: Record<string, string> = {
  slack: "Slack", gmail: "Email", grain: "Grain", calendar: "Calendar", linear: "Linear", github: "GitHub",
  hubspot: "HubSpot", all: "All sources",
};

interface Loaded {
  issues: IssueStats;                        // twice the range: the weeks before it, then its weeks
  approval: ByList<ApprovalStats>;
  approvalBefore: ByList<ApprovalStats>;     // the same number of weeks before the range
  cost: RangeCost;
  weekCost?: WeekCost;
  slips: Slips | null;
  pulls: PullWeeks | null;
}
const loads = new Map<string, { at: number; data?: Loaded; error?: string }>();      // by the range's first week and length

function weekLabel(iso: string): string {
  return new Date(iso + "T12:00:00").toLocaleDateString([], { month: "short", day: "numeric" });
}

function pct(v: number | null | undefined): string {
  return v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`;
}

const sum = <T>(rows: T[], f: (row: T) => number) => rows.reduce((n, row) => n + f(row), 0);
const count = (n: number, one: string) => `${num(n)} ${one}${n === 1 ? "" : "s"}`;
/** The middle value: half of the values are under it. null for no values. */
function median(values: number[]): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b), mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}
/** "0.4 days", "12 days", "1 day". */
const days = (n: number) => count(n < 10 ? Math.round(n * 10) / 10 : Math.round(n), "day");
/** "40 minutes", "5 hours", "3 days". */
const span = (hours: number) => (hours < 1 ? count(Math.round(hours * 60), "minute") : hours < 48 ? count(Math.round(hours), "hour") : days(hours / 24));

/** The list that the page shows. Without the Client side there is one list, so no filter. */
const shownSide = (): Side => (currentSides().client_side ? side : "all");
const inSide = (client: string | null) => shownSide() === "all" || (client ? "client" : "internal") === shownSide();
/** For a sentence: "your client issues". */
const sideWord = () => (shownSide() === "all" ? "" : `${shownSide()} `);

/** Count the view that shows: Overview, Weekly digest or Time. */
export const countInsightsView = () => api.count(`insights_${shownMode()}`);

function setMode(to: typeof mode) {
  mode = to;
  countInsightsView();
  savePref("todohub.insightsView", to);
  ctx.rerender();
}

// ---- charts -----------------------------------------------------------------------------------
/** One week of a chart: its tooltip, the look of the week that is not over, and the click or Enter that opens its digest. */
function weekColumn(week: string, x: number, width: number, height: number, tip: string, ...kids: (Node | string)[]): SVGElement {
  const back = weeksBetween(week, monday(localToday()));
  const hasDigest = back <= DIGEST_WEEKS;
  const name = back ? tip : `${tip} (so far)`;
  // One stop for Tab in each chart, its last week; insightsKey moves to the other weeks.
  const keys: Record<string, string | number> = hasDigest ? { role: "button", "aria-label": `${name}. Open the digest of this week.`,
    tabindex: week === weeksOf(range, localToday()).end ? 0 : -1 } : {};
  const g = svg("g", { class: `${back ? "" : "so-far "}${hasDigest ? "drill" : ""}`, ...keys },
    svg("title", {}, name), svg("rect", { x, y: 0, width, height, class: "hit" }), ...kids);
  if (hasDigest) g.addEventListener("click", () => { digestWeek = back; showAllWins = false; setMode("digest"); });
  return g;
}

const soFarKey = (weeks: { week: string }[]) =>
  (weeks.at(-1)?.week === monday(localToday()) ? [h("span", { class: "key key-sofar" }), "So far"] : []);

function balanceChart(b: { weeks: { week: string; client: number; internal: number }[]; target: number | null }): Node {
  const W = 860, H = 190, top = 22, bottom = 36, left = 38, right = 78;
  const plotH = H - top - bottom;
  const n = b.weeks.length;
  const band = (W - left - right) / n;
  const barW = Math.min(46, band * 0.6);
  const y = (share: number) => top + plotH * (1 - share);
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
    "aria-label": "Share of completed issues that were client work, per week" });
  for (const t of [0, 0.5, 1]) {
    g.append(svg("text", { x: left - 6, y: y(t) + 4, class: "axis", "text-anchor": "end" }, `${t * 100}%`));
  }
  b.weeks.forEach((w, i) => {
    const x = left + band * i + (band - barW) / 2;
    const total = w.client + w.internal;
    const share = total ? w.client / total : 0;
    g.append(weekColumn(w.week, left + band * i, band, H, `${weekLabel(w.week)}: ${w.client} client, ${w.internal} internal`,
      ...(total ? [
        svg("rect", { x, y: top, width: barW, height: plotH * (1 - share), class: "bar-internal", rx: 3 }),
        svg("rect", { x, y: y(share), width: barW, height: plotH * share, class: "bar-client", rx: 3 }),
        svg("text", { x: x + barW / 2, y: top - 7, class: "value", "text-anchor": "middle" }, pct(share)),
      ] : [svg("rect", { x, y: top, width: barW, height: plotH, class: "bar-empty", rx: 3 })]),
      svg("text", { x: x + barW / 2, y: H - bottom + 16, class: "axis", "text-anchor": "middle" }, weekLabel(w.week)),
      svg("text", { x: x + barW / 2, y: H - bottom + 29, class: "axis faint", "text-anchor": "middle" },
        total ? `${total} done` : "none")));
  });
  // target line drawn last so it sits on top of the bars
  if (b.target !== null) {
    g.append(svg("line", { x1: left, x2: W - right + 6, y1: y(b.target), y2: y(b.target), class: "target" }));
    g.append(svg("text", { x: W - right + 12, y: y(b.target) + 4, class: "axis" }, `target ${pct(b.target)}`));
  }
  return g;
}

/** Two bars a week, each with its number, under their legend: the pale bar on the left, the accent one on the right. ``names`` in that order.
 *  Without a first name, one accent bar a week; a null value has no bar and reads "–". */
function pairChart(label: string, names: [string | null, string], weeks: { week: string; pale: number; main: number | null }[]): Node {
  const W = 860, H = 190, top = 22, bottom = 24, left = 38, right = 78;   // the balance chart's sides: the weeks line up
  const plotH = H - top - bottom;
  const band = (W - left - right) / weeks.length;
  const barW = 22, gap = 2;
  const max = Math.max(1, ...weeks.flatMap((w) => [w.pale, w.main ?? 0]));
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": label });
  g.append(svg("line", { x1: left, x2: W - right + 6, y1: top + plotH, y2: top + plotH, class: "grid" }));
  weeks.forEach((w, i) => {
    const mid = left + band * (i + 0.5);
    const bar = (n: number | null, x: number, cls: string) => {
      const y = top + plotH * (1 - (n ?? 0) / max);
      return [n ? svg("rect", { x, y, width: barW, height: top + plotH - y, class: cls, rx: 3 }) : "",
        svg("text", { x: x + barW / 2, y: y - 7, class: "value", "text-anchor": "middle" }, n === null ? "–" : num(n))];
    };
    const one = `${w.main === null ? "no" : num(w.main)} ${names[1].toLowerCase()}`;
    g.append(weekColumn(w.week, mid - band / 2, band, H,
      `${weekLabel(w.week)}: ${names[0] === null ? one : `${w.pale} ${names[0].toLowerCase()}, ${one}`}`,
      ...(names[0] === null ? bar(w.main, mid - barW / 2, "bar-main")
        : [...bar(w.pale, mid - gap / 2 - barW, "bar-pale"), ...bar(w.main, mid + gap / 2, "bar-main")]),
      svg("text", { x: mid, y: H - bottom + 16, class: "axis", "text-anchor": "middle" }, weekLabel(w.week))));
  });
  return h("div", {},
    h("div", { class: "legend" }, ...(names[0] === null ? [] : [h("span", { class: "key key-pale" }), names[0]]), h("span", { class: "key key-main" }), names[1],
      ...soFarKey(weeks)), g);
}

/** A share per week, 0 to 100%, as a line; a week with a null rate has no point. */
function rateChart(label: string, weeks: { week: string; rate: number | null; tip: string }[]): Node {
  const W = 860, H = 170, top = 16, bottom = 24, left = 38, right = 78;
  const plotH = H - top - bottom;
  const band = (W - left - right) / weeks.length;
  const x = (i: number) => left + band * i + band / 2;   // same columns as the balance chart
  const y = (r: number) => top + plotH * (1 - r);
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": label });
  for (const t of [0, 0.5, 1]) {
    g.append(svg("line", { x1: left, x2: W - right + 6, y1: y(t), y2: y(t), class: "grid" }));
    g.append(svg("text", { x: left - 6, y: y(t) + 4, class: "axis", "text-anchor": "end" }, `${t * 100}%`));
  }
  let d = "";
  let pen = false;
  weeks.forEach((w, i) => {
    if (w.rate === null) { pen = false; return; }
    d += `${pen ? "L" : "M"}${x(i)},${y(w.rate)} `;
    pen = true;
  });
  if (d) g.append(svg("path", { d, class: "line" }));
  weeks.forEach((w, i) => g.append(weekColumn(w.week, x(i) - band / 2, band, H, `${weekLabel(w.week)}: ${w.tip}`,
    svg("text", { x: x(i), y: H - 6, class: "axis", "text-anchor": "middle" }, weekLabel(w.week)),
    w.rate === null ? "" : svg("circle", { cx: x(i), cy: y(w.rate), r: 4, class: "dot-pt" }))));
  return g;
}

function approvalTable(a: ApprovalStats): Node {
  const sources = Object.keys(a.weeks.at(-1)?.sources ?? {}).filter((s) => s !== "all");
  if (!sources.length) return h("p", { class: "muted small" }, "No decisions yet.");
  const recent = a.weeks.slice(-4);
  return h("div", { class: "tbl-wrap" }, h("table", { class: "stats" },
    h("thead", {}, h("tr", {}, h("th", {}, "Source"), ...recent.map((w) => h("th", {}, weekLabel(w.week))))),
    h("tbody", {}, ...[...sources, "all"].map((s) =>
      h("tr", { class: s === "all" ? "total" : "" }, h("td", {}, SOURCES[s] ?? s), ...recent.map((w) => {
        const c = w.sources[s];
        return h("td", { title: c ? `${c.approved} kept, ${c.dropped} dropped` : "" },
          pct(c?.rate), c && c.approved + c.dropped ? h("span", { class: "muted small" }, ` (${c.approved + c.dropped})`) : "",
          w.missed[s] ? h("div", { class: "muted small" }, `${w.missed[s]} missed`) : "");
      })))),
  ));
}

function reasonBars(a: ApprovalStats): Node {
  const entries = Object.entries(a.drop_reasons).sort((x, y) => y[1] - x[1]);
  if (!entries.length) return h("p", { class: "muted small" }, "Nothing dropped in this period.");
  const max = Math.max(...entries.map((e) => e[1]));
  return h("div", { class: "reasons" }, ...entries.map(([k, v]) =>
    h("div", { class: "reason" }, h("span", {}, REASONS[k] ?? k),
      h("span", { class: "reason-bar", style: `width:${Math.max(4, (v / max) * 100)}%` }),
      h("span", { class: "muted small" }, String(v)))));
}

function topReasonCell(dropped: number, reasons: Record<string, number>): HTMLElement {
  const top = topReasonSummary(dropped, reasons, REASONS);
  if (!top) return h("td", { class: "muted" }, "–");
  return h("td", { title: top.title },
    top.label, top.share ? h("span", { class: "muted small" }, ` ${top.share}`) : "");
}

function signalTable(a: ApprovalStats): Node {
  const rows = a.signals ?? [];
  if (!rows.length) return h("p", { class: "muted small" }, "No decisions yet.");
  const all = summarizeSignals(rows);
  return h("div", { class: "tbl-wrap" }, h("table", { class: "stats by-signal" },
    h("thead", {}, h("tr", {},
      h("th", {}, "Signal"),
      h("th", { class: "num" }, "Approved"),
      h("th", { class: "num" }, "Dropped"),
      h("th", { class: "num" }, "Rate"),
      h("th", {}, "Top drop reason"))),
    h("tbody", {},
      ...rows.map((r) => h("tr", {},
        h("td", {}, signalLabel(r.signal)),
        h("td", { class: "num" }, String(r.approved)),
        h("td", { class: "num" }, String(r.dropped)),
        h("td", { class: "num" }, pct(r.rate)),
        topReasonCell(r.dropped, r.drop_reasons))),
      h("tr", { class: "total" },
        h("td", {}, "All"),
        h("td", { class: "num" }, String(all.approved)),
        h("td", { class: "num" }, String(all.dropped)),
        h("td", { class: "num" }, pct(all.rate)),
        topReasonCell(all.dropped, all.drop_reasons))),
  ));
}

// ---- runs ---------------------------------------------------------------------------------------
/** A run's log, in a dialog, with why the run failed. A log can hold message text: it is only shown. */
export async function showLog(run: Pick<Run, "id" | "error">) {
  try {
    const log = await api.runLog(run.id!);
    api.count("run_log");
    modal(`Log of run ${run.id}`, h("div", {}, run.error ? h("p", {}, run.error) : "",
      log.missing ? h("p", { class: "muted" }, "There is no log file for this run. A run that stops early, or at its time limit, writes none.")
                  : h("pre", { class: "log" }, (log.truncated ? "…(start cut)\n" : "") + log.text)));
  } catch (e) {
    modal("Log", h("p", {}, e instanceof ApiError ? e.message : String(e)));
  }
}

function runsTable(runs: Run[]): Node {
  if (!runs.length) return h("p", { class: "muted small" }, "No runs yet.");
  return h("div", { class: "tbl-wrap" }, h("table", { class: "stats runs" },
    h("thead", {}, h("tr", {}, ...["When", "Kind", "Status", "Added", "Cost", "Turns", "Note", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, ...runs.map((r) => {
      const failed = (r.sources ?? []).filter((s) => !s.ok).map((s) => SOURCES[s.source] ?? s.source);
      const note = r.error ?? (failed.length ? `Problem: ${failed.join(", ")}` : "");
      return h("tr", {},
        h("td", {}, clock(r.started_at!, true)),
        h("td", {}, runKind(r)),
        h("td", { class: `run-${r.status}` }, r.status === "ok" ? "OK" : r.status === "running" ? "Running" : "Failed"),
        h("td", { class: "num" }, String(r.added ?? 0)),
        h("td", { class: "num", title: r.cost_usd == null && r.status === "ok" ? "No USD cost reported (e.g. Antigravity)" : "" },
          r.cost_usd != null ? usd(r.cost_usd) : "–"),
        h("td", { class: "num" }, r.num_turns != null ? String(r.num_turns) : "–"),
        h("td", { class: "note", title: note }, note),
        h("td", {}, h("button", { type: "button", class: "ghost small-btn", onclick: () => void showLog(r) }, "Log")),
      );
    })),
  ));
}

const TRIGGER_NAME: Record<string, string> = { schedule: "Scheduled", manual: "Run now", capture: "Capture", plan: "Re-plan",
  wrapup: "Wrap-up", note: "Midday note", prep: "Meeting briefs", block: "Block time", name: "Session name", mission_wrapup: "Mission wrap-up" };
const runKind = (r: Run) => r.scope ? "Check now" : TRIGGER_NAME[r.trigger ?? "manual"] ?? r.trigger;

/** Average cost of a sweep (not captures, re-plans or wrap-up redos) over the last 7 days against the 7 before. */
function sweepCostTrend(runs: Run[], ageDays: (r: Run) => number): string {
  const sweeps = runs.filter((r) => (r.trigger === "schedule" || r.trigger === "manual") && r.status === "ok" && r.cost_usd != null);
  const avg = (rs: Run[]) => rs.reduce((n, r) => n + r.cost_usd!, 0) / rs.length;
  const now = sweeps.filter((r) => ageDays(r) < 7);
  const before = sweeps.filter((r) => ageDays(r) >= 7 && ageDays(r) < 14);
  if (!now.length) return "";
  const text = ` Average per sweep: ${usd(avg(now))}`;
  if (!before.length) return `${text}.`;
  const change = avg(now) / avg(before) - 1;
  return `${text}, against ${usd(avg(before))} the week before (${change <= 0 ? "" : "+"}${Math.round(change * 100)}%).`;
}


// ---- panels -------------------------------------------------------------------------------------
const tag = (text: string, why: string, on = false) => h("span", { class: `panel-tag${on ? " on" : ""}`, title: why }, text);
/** The list a filtered panel shows, when the filter is on. */
const sideTag = () => (shownSide() === "all" ? "" : tag(shownSide() === "client" ? "Client" : "Internal", "This panel follows the filter.", true));

function panelHead(title: string, tags: (Node | "")[] = [], right: Node | "" = ""): HTMLElement {
  return h("div", { class: "panel-head" }, h("span", { class: "panel-title" }, h("h2", {}, title), ...tags), right);
}

/** Your open issues with a due date, in the list shown. */
const dueOpen = (s: Slips) => (shownSide() === "all" ? s.checked : ctx.issues.filter((i) => i.due_date && i.list === shownSide()).length);

function slipsPanel(s: Slips | null): Node | "" {
  if (!s) return "";
  const all = Object.values(s.slips).filter((x) => inSide(x.client));
  const repeat = all.filter((x) => x.count >= 2).sort((a, b) => b.count - a.count || b.days - a.days);
  const checked = dueOpen(s);
  return h("section", { class: "panel", id: "panel-slips" },
    panelHead("Slipped due dates", [sideTag(), tag("Open issues now", "This panel reads the issues open now. The range does not change it.")]),
    s.error ? h("p", { class: "muted small" }, `Couldn't read due-date history from Linear: ${s.error}`)
      : h("p", { class: "lead" }, checked
        ? `${all.length} of your ${checked} open ${sideWord()}issues with a due date have been pushed at least once; ${repeat.length} of them two or more times.`
        : `None of your open ${sideWord()}issues has a due date.`),
    repeat.length ? h("div", {}, h("h3", {}, "Pushed two or more times"),
      h("table", { class: "stats" },
        h("thead", {}, h("tr", {}, h("th", {}, "Issue"), h("th", {}, "Client"), h("th", { class: "num" }, "Pushed"),
          h("th", { class: "num" }, "Days"), h("th", {}, "Due now"))),
        h("tbody", {}, ...repeat.slice(0, 15).map((x) => h("tr", {},
          h("td", {}, h("span", { class: "muted small" }, x.identifier + " "), x.title),
          h("td", {}, x.client ?? "–"),
          h("td", { class: "num" }, `${x.count}×`),
          h("td", { class: "num" }, String(x.days)),
          h("td", {}, x.due_date ? day(x.due_date) : "–")))))) : "",
    h("p", { class: "muted small" },
      "A slip is a change that moved an open issue's due date later. Setting a first date, clearing it, or moving it earlier doesn't count. Days = total pushed."),
  );
}

const total = (values: number[]) => sum(values, (n) => n);
const repoName = (repo: string) => (repo === "Other" ? "Other repos" : repo.split("/")[1]);

/** A bar a week: the lines added above the line in greens, the lines deleted below it in reds, a shade for each
 *  repository. A bar past the scale is cut, with a gap near its end; its number is exact. */
function linesChart(p: PullWeeks): Node {
  const { repos, weeks } = linesByRepo(p.weeks);
  const W = 860, H = 250, top = 22, bottom = 24, left = 38, right = 78;   // the other charts' sides: the weeks line up
  const band = (W - left - right) / weeks.length, barW = 30, label = 16;
  const up = scaleTop(weeks.map((w) => total(w.added))), down = scaleTop(weeks.map((w) => total(w.deleted)));
  const unit = (H - top - bottom - label) / (up + down);
  const zero = top + up * unit;
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Lines added and deleted by your merged pull requests, per week and repository" });
  weeks.forEach((w, i) => {
    const mid = left + band * (i + 0.5), x = mid - barW / 2;
    /** ``dir``: -1 draws up from the line, 1 down. */
    const stack = (values: number[], scale: number, dir: -1 | 1, cls: string, sign: string) => {
      const all = total(values);
      if (!all) return [];
      const fit = unit * Math.min(1, scale / all);
      let end = zero;
      const bars = values.map((n, r) => {
        const from = end;
        end += dir * n * fit;
        return n ? svg("rect", { x, y: Math.min(from, end), width: barW, height: Math.abs(end - from), class: `bar-lines ${cls} lines-${r}` }) : "";
      });
      return [...bars,
        all > scale ? svg("rect", { x: x - 2, y: end - dir * 9 - 1.5, width: barW + 4, height: 3, class: "cut" }) : "",
        svg("text", { x: mid, y: dir < 0 ? end - 7 : end + 14, class: "value", "text-anchor": "middle" }, sign + num(all, { notation: "compact", maximumFractionDigits: 1 }))];
    };
    const byRepo = repos.map((repo, r) => (w.added[r] || w.deleted[r] ? `\n${repoName(repo)}: ${lines(w.added[r], w.deleted[r])}` : "")).join("");
    g.append(weekColumn(w.week, mid - band / 2, band, H, `${weekLabel(w.week)}: ${lines(total(w.added), total(w.deleted))}${byRepo}`,
      ...stack(w.added, up, -1, "lines-added", "+"), ...stack(w.deleted, down, 1, "lines-deleted", "−"),
      svg("text", { x: mid, y: H - bottom + 16, class: "axis", "text-anchor": "middle" }, weekLabel(w.week))));
  });
  g.append(svg("line", { x1: left, x2: W - right + 6, y1: zero, y2: zero, class: "grid" }));
  return h("div", {},
    h("div", { class: "legend" },
      ...repos.flatMap((repo, r) => [h("span", { class: `key lines-added lines-${r}` }), h("span", { class: `key lines-deleted lines-${r}` }),
        h("span", { title: repo === "Other" ? "The repositories with the fewest lines" : repo }, repoName(repo))]),
      ...soFarKey(weeks)), g);
}

const lines = (added: number, deleted: number) => `+${num(added)} −${num(deleted)}`;

function pullsPanel(p: PullWeeks | null, w: Weeks): Node | "" {
  if (!p) return "";
  const now = w.current ? p.weeks.at(-1) : undefined;
  const toMerge = median(p.weeks.flatMap((x) => x.merge_hours));
  const added = (weeks: PullWeeks["weeks"]) => sum(weeks, (x) => sum(x.lines, (l) => l.additions));
  const deleted = (weeks: PullWeeks["weeks"]) => sum(weeks, (x) => sum(x.lines, (l) => l.deletions));
  return h("section", { class: "panel", id: "panel-pulls" },
    panelHead("Pull requests", [shownSide() === "all" ? "" : tag("All work", "GitHub knows no client, so the filter does not apply here.")]),
    ...(p.error ? [h("p", { class: "muted small" }, `Couldn't read pull requests from GitHub: ${p.error}`)] : [
      h("p", { class: "lead" },
        `You merged ${count(sum(p.weeks, (x) => x.merged), "pull request")} ${w.when} and reviewed ${sum(p.weeks, (x) => x.reviewed)} for others.`,
        now ? ` This week so far: ${now.merged} merged, ${now.reviewed} reviewed.` : "",
        toMerge === null ? "" : ` Half of yours merged within ${span(toMerge)} of their creation.`),
      pairChart("Pull requests reviewed for others and merged, per week", ["Reviewed", "Merged"],
        p.weeks.map((x) => ({ week: x.week, pale: x.reviewed, main: x.merged }))),
      h("p", { class: "lead" },
        `Your merged pull requests added ${num(added(p.weeks))} lines and deleted ${num(deleted(p.weeks))} ${w.when}.`,
        now ? ` This week so far: ${lines(added([now]), deleted([now]))}.` : ""),
      linesChart(p)]),
    h("p", { class: "muted small" },
      "Merged = your pull requests that GitHub merged that week, Monday to Sunday, into any branch. "
      + "Reviewed = other people's pull requests you reviewed that week (approved, asked for changes or commented); each counts once a week. "
      + "Lines = added (green, above the line) and deleted (red, below it) by the pull requests merged that week. "
      + "Each repository has its shade; the one with the most lines is the strongest. A bar with a gap is cut to fit; its number is exact."),
  );
}

/** Issues closed per week, next to the ones opened that week or still open at its end, or the days they took (the toggle). */
function issuesPanel(s: IssueStats, w: Weeks): HTMLElement {
  const all = s[shownSide()].weeks, weeks = all.slice(-w.weeks), before = all.slice(0, -w.weeks);
  const closed = sum(weeks, (x) => x.closed), opened = sum(weeks, (x) => x.opened);
  const openNow = weeks.at(-1)!.still_open, openBefore = before.at(-1)!.still_open;
  const daysToClose = (rows: typeof weeks) => median(rows.flatMap((x) => x.close_days));
  const views = [
    { id: "opened", name: "Opened",
      lead: `${opened} of your ${sideWord()}issues ${opened === 1 ? "was" : "were"} opened ${w.when}, and you closed ${closed}. `
        + `In the ${w.weeks} weeks before: ${sum(before, (x) => x.opened)} opened, ${sum(before, (x) => x.closed)} closed.`,
      definition: "Opened = issues assigned to you that were created that week, Monday to Sunday, except the ones that are now canceled or duplicates." },
    { id: "still_open", name: "Still open",
      lead: `${w.current ? "You have" : "You had"} ${count(openNow, `open ${sideWord()}issue`)}${w.current ? "" : " at the end of these weeks"}, `
        + `against ${openBefore} at the start. You closed ${closed} ${w.when}.`,
      definition: "Still open = issues assigned to you that were open when the week ended, Sunday night; for this week, now." },
    { id: "close_days", name: "Days to close",
      lead: closed
        ? `Half of the ${sideWord()}issues you closed ${w.when} took ${days(daysToClose(weeks)!)} or less.`
          + (daysToClose(before) === null ? "" : ` In the ${w.weeks} weeks before: ${days(daysToClose(before)!)}.`)
        : `You closed no ${sideWord()}issues ${w.when}.`,
      definition: "Days to close = for the issues completed that week, the median time from their creation to their completion: half took less." },
  ] as const;
  const body = h("div", {});
  const buttons = views.map((v) => h("button", { class: "seg", onclick: () => {
    api.count("insights_issues");
    issuesView = v.id;
    savePref("todohub.insightsIssues", v.id);
    show();
  } }, v.name));
  // Only the body is redrawn: the button keeps the focus and the page keeps its scroll.
  const show = () => {
    const v = views.find((x) => x.id === issuesView)!;
    buttons.forEach((el, i) => {
      el.classList.toggle("on", views[i] === v);
      el.setAttribute("aria-pressed", String(views[i] === v));
    });
    body.replaceChildren(h("p", { class: "lead" }, v.lead),
      v.id === "close_days"
        ? pairChart("Median days to close an issue, per week", [null, "Median days"], weeks.map((x) => {
          const mid = median(x.close_days);
          return { week: x.week, pale: 0, main: mid === null ? null : mid < 10 ? Math.round(mid * 10) / 10 : Math.round(mid) };
        }))
        : pairChart(`Issues ${v.name.toLowerCase()} and closed, per week`, [v.name, "Closed"],
          weeks.map((x) => ({ week: x.week, pale: x[v.id], main: x.closed }))),
      h("p", { class: "muted small" }, v.id === "close_days" ? v.definition : `${v.definition} Closed = your issues completed that week.`));
  };
  show();
  return h("section", { class: "panel", id: "panel-issues" },
    panelHead("Issues", [sideTag()], h("span", { class: "segmented", role: "group", "aria-label": "Compare closed issues with" }, ...buttons)),
    body);
}

function balancePanel(s: IssueStats, w: Weeks): HTMLElement {
  const closed = (x: { closed: number }) => x.closed;
  const share = (from: number, to?: number) => {
    const client = sum(s.client.weeks.slice(from, to), closed), done = client + sum(s.internal.weeks.slice(from, to), closed);
    return done ? client / done : null;
  };
  const internal = s.internal.weeks.slice(-w.weeks);
  const weeks = s.client.weeks.slice(-w.weeks).map((c, i) => ({ week: c.week, client: c.closed, internal: internal[i].closed }));
  const done = sum(weeks, (x) => x.client + x.internal);
  const target = currentSides().client_target ? currentSides().client_target / 100 : null;
  const shareBefore = share(0, -w.weeks);
  return h("section", { class: "panel", id: "panel-balance" },
    panelHead("Client vs internal"),
    h("p", { class: "lead" },
      done ? `${pct(share(-w.weeks))} of the ${done} issues you completed ${w.when} were client work${target === null ? "" : ` (target ${pct(target)})`}.`
           : `No completed issues ${w.when} yet.`,
      shareBefore === null ? "" : ` ${pct(shareBefore)} in the ${w.weeks} weeks before.`),
    h("div", { class: "legend" },
      h("span", { class: "key key-client" }), "Client", h("span", { class: "key key-internal" }), "Internal",
      target === null ? "" : h("span", { class: "key key-target" }), target === null ? "" : "Target", ...soFarKey(weeks)),
    balanceChart({ weeks, target }),
    h("p", { class: "muted small" }, "Share of your completed (not canceled) Linear issues each week, Monday to Sunday. Client = has a client label."),
  );
}

/** One row for each client, then Internal and its projects: what you closed and opened in the range, and your open
 *  issues now. A row opens that client or project. */
function clientsPanel(s: IssueStats, w: Weeks, slips: Slips | null): HTMLElement {
  const today = localToday();
  const pushed = slips && !slips.error ? new Set(Object.keys(slips.slips).filter((id) => slips.slips[id].count >= 2)) : null;
  const row = (weeks: IssueWeeks["weeks"] = [], open: Issue[]) => {
    const shown = weeks.slice(-w.weeks);
    return { closed: sum(shown, (x) => x.closed), opened: sum(shown, (x) => x.opened), open: open.length,
      late: open.filter((i) => i.due_date && i.due_date < today).length,
      pushed: pushed && open.filter((i) => pushed.has(i.id)).length,
      oldest: Math.max(0, ...open.map((i) => Math.floor((Date.now() - Date.parse(i.created_at)) / 86_400_000))) };
  };
  type Row = ReturnType<typeof row>;
  const busy = (r: Row) => r.closed || r.opened || r.open;
  const most = (a: Row, b: Row) => b.closed - a.closed || b.open - a.open;
  const internalOpen = ctx.issues.filter((i) => i.client === null);
  const clients = [...new Set([...s.clients.map((c) => c.client), ...ctx.issues.map((i) => i.client)])]
    .filter((name): name is string => name !== null)
    .map((name) => ({ name, ...row(s.clients.find((c) => c.client === name)?.weeks, ctx.issues.filter((i) => i.client === name)) }))
    .filter(busy).sort(most);
  const internal = row(s.clients.find((c) => c.client === null)?.weeks, internalOpen);
  const projects = [...new Set([...s.projects.map((p) => p.project), ...internalOpen.map((i) => i.project)])]
    .map((name) => ({ name, ...row(s.projects.find((p) => p.project === name)?.weeks, internalOpen.filter((i) => i.project === name)) }))
    .filter(busy).sort((a, b) => Number(a.name === null) - Number(b.name === null) || most(a, b));
  const cells = (r: Row) => [
    h("td", { class: "num" }, String(r.closed)), h("td", { class: "num" }, String(r.opened)), h("td", { class: "num" }, String(r.open)),
    h("td", { class: `num${r.late ? " late" : ""}` }, String(r.late)), h("td", { class: "num" }, r.pushed === null ? "–" : String(r.pushed)),
    h("td", { class: "num" }, r.open ? `${r.oldest} d` : "–")];
  /** ``list``: the rows of the list that the filter shows are tinted. */
  const line = (cls: string, list: Side, name: string, title: string, open: () => void, r: Row) =>
    h("tr", { class: `${cls}${shownSide() === list ? " on" : ""}`, onclick: open },
      h("td", {}, h("button", { type: "button", class: "link-btn", title }, name)), ...cells(r));
  // Without a project on any Internal issue, the one row "No project" would repeat Internal.
  const shown = projects.some((p) => p.name !== null) ? projects : [];
  const all = [...clients, internal];
  const closedFor = clients.filter((c) => c.closed);
  return h("section", { class: "panel", id: "panel-clients" },
    panelHead("By client"),
    h("p", { class: "lead" }, closedFor.length
      ? `You closed issues for ${count(closedFor.length, "client")} ${w.when}. ${closedFor[0].name} has the most: ${closedFor[0].closed}.`
      : `No client issues closed ${w.when}.`),
    h("div", { class: "tbl-wrap" }, h("table", { class: "stats by-client" },
      h("thead", {}, h("tr", {}, h("th", {}, "Client"), ...["Closed", "Opened", "Open now", "Late now", "Pushed 2+", "Oldest"].map((t) => h("th", { class: "num" }, t)))),
      h("tbody", {},
        ...clients.map((c) => line("", "client", c.name, `Open ${c.name} in the Client tab`, () => ctx.pickClient(c.name), c)),
        line("", "internal", "Internal", "Open the Internal tab", () => ctx.go("internal"), internal),
        ...(showAllProjects ? shown : shown.slice(0, 6)).map((p) => (p.name === null
          ? line("sub", "internal", "No project", "Open the Internal tab", () => ctx.go("internal"), p)
          : line("sub", "internal", p.name, `Open the project ${p.name}`, () => ctx.pickProject(p.name!), p))),
        shown.length > 6 ? h("tr", { class: "sub" }, h("td", { colSpan: 7 }, h("button", { type: "button", class: "link-btn",
          "data-focus": "insights-projects", onclick: () => { showAllProjects = !showAllProjects; ctx.rerender(); } },
          showAllProjects ? "Show fewer" : `+ ${shown.length - 6} more projects`))) : "",
        h("tr", { class: "total" }, h("td", {}, "All"),
          ...cells({ closed: sum(all, (r) => r.closed), opened: sum(all, (r) => r.opened), open: sum(all, (r) => r.open),
            late: sum(all, (r) => r.late), pushed: pushed && sum(all, (r) => r.pushed ?? 0), oldest: Math.max(...all.map((r) => r.oldest)) }))))),
    h("p", { class: "muted small" },
      "Click a row to open that client or project. Closed and Opened count the range. Open, Late and Pushed 2+ count your open issues now. Oldest = the age in days of the oldest open issue. "
      + "Internal = no client label; the rows under it are its projects."),
  );
}

/** The share of the issues closed with a due date that met it, per week. */
function onTimePanel(s: IssueStats, w: Weeks): HTMLElement {
  const all = s[shownSide()].weeks, weeks = all.slice(-w.weeks), before = all.slice(0, -w.weeks);
  const due = sum(weeks, (x) => x.due_closed), met = sum(weeks, (x) => x.on_time);
  const dueBefore = sum(before, (x) => x.due_closed);
  return h("section", { class: "panel", id: "panel-ontime" },
    panelHead("On time", [sideTag()]),
    h("p", { class: "lead" }, due
      ? `${pct(met / due)} of the ${sideWord()}issues with a due date that you closed ${w.when} met it (${met} of ${due}).`
      : `You closed no ${sideWord()}issues with a due date ${w.when}.`,
      dueBefore ? ` ${pct(sum(before, (x) => x.on_time) / dueBefore)} in the ${w.weeks} weeks before.` : ""),
    rateChart("Share of issues closed on or before their due date, per week", weeks.map((x) => ({ week: x.week,
      rate: x.due_closed ? x.on_time / x.due_closed : null,
      tip: x.due_closed ? `${pct(x.on_time / x.due_closed)} (${x.on_time} of ${x.due_closed} on time)` : "no issue with a due date closed" }))),
    h("p", { class: "muted small" }, "On time = completed on or before its due date. It counts the issues completed that week that had a due date: "
      + `${due} of the ${sum(weeks, (x) => x.closed)} closed ${w.when}. A due date that you moved later counts as its last date; see Slipped due dates.`),
  );
}

function approvalPanel(a: ApprovalStats, before: ApprovalStats, w: Weeks): HTMLElement {
  const decided = (x: ApprovalStats) => {
    const kept = sum(x.weeks, (wk) => wk.sources.all.approved), all = kept + sum(x.weeks, (wk) => wk.sources.all.dropped);
    return { kept, all, rate: all ? kept / all : null };
  };
  const now = decided(a), then = decided(before), missed = sum(a.weeks, (wk) => wk.missed.all ?? 0);
  return h("section", { class: "panel", id: "panel-approval" },
    panelHead("Approval rate", [sideTag()]),
    h("p", { class: "lead" }, now.all
      ? `${pct(now.rate)} of the ${sideWord()}cards you decided ${w.when} were kept (${now.kept} of ${now.all}).`
      : `No ${sideWord()}decisions ${w.when}.`,
      then.all ? ` ${pct(then.rate)} in the ${w.weeks} weeks before.` : "",
      missed ? ` The sweep missed ${count(missed, "task")} that you captured.` : ""),
    rateChart("Weekly approval rate, all sources", a.weeks.map((wk) => ({ week: wk.week, rate: wk.sources.all.rate,
      tip: wk.sources.all.rate === null ? "no decisions" : `${pct(wk.sources.all.rate)} (${wk.sources.all.approved} kept, ${wk.sources.all.dropped} dropped)` }))),
    more("approval", "By source, signal, and why you dropped",
      h("div", { class: "two-col" },
        h("div", {}, h("h3", {}, "By source, the last 4 weeks shown"), approvalTable(a)),
        h("div", {}, h("h3", {}, "Why you dropped"), reasonBars(a)),
      ),
      h("div", { class: "signal-breakdown" },
        h("h3", {}, w.weeks === 1 ? "By signal, 1 week shown" : `By signal, all ${w.weeks} weeks shown`),
        signalTable(a),
      )),
    h("p", { class: "muted small" }, "Approved ÷ (approved + dropped), for cards decided that week. Captured notes aren't counted. "
      + "Missed: a sweep had read the message or the meeting, and you captured it later. "
      + "A card is client work when it has a client label."),
  );
}

// ---- view ---------------------------------------------------------------------------------------
async function load(key: string, w: Weeks) {
  try {
    const [issues, approval, approvalBefore, cost, latest, slips, pulls] = await Promise.all([
      api.issueWeeks(2 * w.weeks, w.end), api.approval(w.weeks, w.end), api.approval(w.weeks, addDays(w.start, -7)),
      api.rangeCost(w.weeks, w.end), api.latestRun(),
      // slips and pulls are optional: Insights works without them
      api.slips().catch(() => null), currentSides().dev_tools ? api.pullWeeks(w.weeks, w.end).catch(() => null) : null]);
    loads.set(key, { at: Date.now(), data: { issues, approval, approvalBefore, cost, weekCost: latest.week_cost, slips, pulls } });
  } catch (e) {
    loads.set(key, { ...loads.get(key), at: Date.now(), error: e instanceof ApiError ? e.message : String(e) });
  }
  ctx.rerender({ ifChanged: true });
}

function overview(): HTMLElement {
  const w = weeksOf(range, localToday());
  const key = `${w.start}:${w.weeks}`;
  if (Date.now() - (loads.get(key)?.at ?? 0) > 60_000) {
    loads.set(key, { ...loads.get(key), at: Date.now() });   // avoid a burst of loads while this one runs
    void load(key, w);
  }
  const { data, error } = loads.get(key)!;
  if (!data) {
    if (error) {
      return h("div", { class: "banner error", role: "alert" },
        `Couldn't load insights: ${error} `,
        h("button", { type: "button", class: "link-btn", style: "color:inherit;text-decoration:underline;margin-left:6px",
          onclick: () => { loads.delete(key); ctx.rerender(); } }, "Try again"));
    }
    return h("div", { class: "empty" }, h("p", { class: "muted" }, "Loading…"));
  }
  const s = shownSide(), a = data.approval[s];
  const weeks = data.issues[s].weeks.slice(-w.weeks), before = data.issues[s].weeks.slice(0, -w.weeks);
  const slips = data.slips && !data.slips.error ? data.slips : null;
  const repeat = slips ? Object.values(slips.slips).filter((x) => x.count >= 2 && inSide(x.client)).length : null;
  const wc = data.weekCost, cost = data.cost;
  const thisWeek = wc ? `this week ${usd(wc.week_usd)}${wc.weekly_cap ? ` of $${num(wc.weekly_cap)}` : ""}${wc.paused ? ": sweeps paused" : ""}` : "";
  const recorded = cost.first_run === null ? "no runs yet"
    : cost.first_run > w.start ? `since ${day(cost.first_run)}` : `${usd(cost.usd / w.weeks)} a week`;
  const approved = sum(data.approval.all.weeks, (wk) => wk.sources.all.approved);
  const perCard = approved ? `${usd(cost.usd / approved)} per approved card` : "";
  const closedTile = (label: string, f: (x: (typeof weeks)[number]) => number, definition: string) =>
    tile(label, String(sum(weeks, f)), `${sum(before, f)} in the ${w.weeks} weeks before`, definition, "panel-issues");

  return h("div", { class: "insights" },
    error ? h("div", { class: "banner error" }, error) : "",
    h("div", { class: "tiles" },
      closedTile("Closed", (x) => x.closed,
        `Your ${sideWord()}Linear issues moved to a completed status ${w.when}. A week is Monday to Sunday. Canceled issues don't count.`),
      closedTile("Opened", (x) => x.opened,
        `The ${sideWord()}issues assigned to you that were created ${w.when}, except the ones that are now canceled or duplicates.`),
      tile("Pushed 2+ times", repeat === null ? "–" : String(repeat),
        slips ? `of ${dueOpen(slips)} open with a due date` : "history unavailable",
        "Open issues whose due date was moved later at least twice. Setting a first date, clearing it, or moving it earlier doesn't count. "
          + "It counts your open issues now, for any range.",
        "panel-slips", repeat ? "warn" : ""),
      tile("Cost", usd(cost.usd), [recorded, perCard, thisWeek].filter(Boolean).join(" · "),
        `What every TodoHub run cost ${w.when}: sweeps, captures, plans, notes, wrap-ups, Block time and `
          + "session names. The cost is Claude Code's figure at Anthropic's public prices: what you pay depends on your Claude plan. "
          + "Antigravity reports no cost. The filter does not change this tile. "
          + "Per approved card = this cost ÷ the cards you approved in these weeks. "
          + "Set a weekly cap in Settings → Schedule. Click for the sweep history.",
        () => void showSweepHistory(), wc?.paused ? "warn" : "", "History ↗"),
    ),
    currentSides().client_side ? balancePanel(data.issues, w) : "",
    currentSides().client_side ? clientsPanel(data.issues, w, data.slips) : "",
    issuesPanel(data.issues, w),
    currentSides().dev_tools ? pullsPanel(data.pulls, w) : "",
    onTimePanel(data.issues, w),
    slipsPanel(data.slips),
    approvalPanel(a, data.approvalBefore[s], w),
  );
}

/** A stat tile; clicking it scrolls to the panel with the detail. The tooltip says how it's counted. */
function tile(label: string, value: string | Node, sub: string, definition: string, target: string | (() => void), tone = "", actionHint = ""): HTMLElement {
  const calm = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  return h("button", {
    type: "button", class: `tile ${tone}`, title: definition,
    "aria-haspopup": typeof target === "function" ? "dialog" : null,
    onclick: typeof target === "function" ? target
      : () => document.getElementById(target)?.scrollIntoView({ behavior: calm() ? "auto" : "smooth", block: "start" }),
  }, h("span", { class: "tile-label" }, h("span", {}, label), actionHint ? h("span", { class: "tile-act" }, actionHint) : ""),
    h("b", { class: "tile-value" }, value),
    sub ? h("span", { class: "tile-sub" }, sub) : "");
}


// ---- weekly digest --------------------------------------------------------------------------------
function day(iso: string, opts: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" }): string {
  return new Date(iso + "T12:00:00").toLocaleDateString([], opts);
}

async function loadDigest(week: number) {
  digests.set(week, { ...digests.get(week), at: Date.now() });
  try {
    digests.set(week, { at: Date.now(), data: await api.digest(week) });
  } catch (e) {
    digests.set(week, { at: Date.now(), error: e instanceof ApiError ? e.message : String(e) });
  }
  ctx.rerender({ ifChanged: true });
}

function digestText(d: Digest): string {
  const c = d.closed;
  const lines = [`Week of ${day(d.week)}${d.current ? " (so far)" : ""}: ${d.headline}`];
  if (c.total && currentSides().client_side) lines.push(`${c.client} client, ${c.internal} internal (${c.client_share !== null ? Math.round(c.client_share * 100) : 0}% client).`);
  if (d.wins.length) {
    lines.push("", "Closed:");
    for (const w of d.wins) lines.push(`• ${w.identifier} ${w.title}${w.client ? ` (${w.client})` : ""}`);
  }
  if (d.slipping.length || d.overdue.length) {
    lines.push("", "Slipping:");
    for (const x of d.slipping) lines.push(`• ${x.identifier} ${x.title}: pushed ${x.count}×`);
    for (const x of d.overdue) if (!d.slipping.some((s) => s.identifier === x.identifier))
      lines.push(`• ${x.identifier} ${x.title}: due ${day(x.due_date!)}`);
  }
  if (d.recommendations.length) {
    lines.push("", "Next:");
    for (const r of d.recommendations) lines.push(`• ${r.text}`);
  }
  return lines.join("\n");
}

function digestView(): HTMLElement {
  const entry = digests.get(digestWeek);
  if (!entry || Date.now() - entry.at > 5 * 60_000) void loadDigest(digestWeek);
  const nav = h("div", { class: "digest-nav" },
    h("button", { class: "ghost small-btn", disabled: digestWeek >= DIGEST_WEEKS,
      onclick: () => { api.count("digest_week"); digestWeek += 1; showAllWins = false; ctx.rerender(); } }, "← Previous week"),
    h("button", { class: "ghost small-btn", disabled: digestWeek === 0,
      onclick: () => { api.count("digest_week"); digestWeek -= 1; showAllWins = false; ctx.rerender(); } }, "Next week →"));
  if (!entry?.data) {
    return h("div", { class: "digest" }, nav,
      h("p", { class: "muted" }, entry?.error ?? "Writing the digest…"));
  }
  const d = entry.data;
  const c = d.closed;
  const wins = showAllWins ? d.wins : d.wins.slice(0, 6);
  const overdueOnly = d.overdue.filter((x) => !d.slipping.some((s) => s.identifier === x.identifier));
  const sources = Object.entries(d.inbox.by_source);
  const decided = d.inbox.approved + d.inbox.dropped;

  return h("article", { class: "digest" },
    h("div", { class: "digest-meta" },
      h("span", {}, `Week of ${day(d.week)} – ${day(d.week_end)}${d.current ? " · so far" : ""}`), nav),
    h("h1", {}, d.headline),
    h("p", { class: "digest-lead" },
      c.total
        ? `You closed ${c.total} issue${c.total === 1 ? "" : "s"}, against ${c.prev_total} the week before.` +
          (currentSides().client_side ? ` ${c.client} ${c.client === 1 ? "was" : "were"} client work (${Math.round((c.client_share ?? 0) * 100)}%)` +
            (c.target === null ? "." : `, against your ${Math.round(c.target * 100)}% target.`) : "")
        : `No issues closed${d.current ? " yet" : ""}; ${c.prev_total} the week before.`,
      d.slipping.length ? ` ${d.slipping.length} open issue${d.slipping.length === 1 ? " keeps" : "s keep"} slipping.` : ""),

    h("section", {},
      h("h2", {}, "Closed"),
      d.wins.length ? h("ul", { class: "digest-list" }, ...wins.map((w) => h("li", {},
        h("span", { class: "dmark good" }, "✓"), link(w.identifier, w.url, "ident"),
        h("span", { class: "dtitle" }, w.title), w.client ? h("span", { class: "dclient" }, w.client) : ""))) :
        h("p", { class: "muted" }, "Nothing yet."),
      d.wins.length > 6 ? h("button", { class: "ghost small-btn", onclick: () => { showAllWins = !showAllWins; ctx.rerender(); } },
        showAllWins ? "Show fewer" : `+ ${d.wins.length - 6} more`) : ""),

    d.slipping.length || overdueOnly.length || d.slips_error ? h("section", {},
      h("h2", {}, "Slipping"),
      d.slips_error ? h("p", { class: "muted small" }, `Couldn't read due-date history: ${d.slips_error}`) : "",
      h("ul", { class: "digest-list" },
        ...d.slipping.map((x) => h("li", {}, h("span", { class: "dmark warn" }, "↻"), link(x.identifier, x.url, "ident"),
          h("span", { class: "dtitle" }, x.title),
          h("span", { class: "dclient" }, `pushed ${x.count}× · ${x.days} day${x.days === 1 ? "" : "s"}`))),
        ...overdueOnly.map((x) => h("li", {}, h("span", { class: "dmark bad" }, "!"), link(x.identifier, x.url, "ident"),
          h("span", { class: "dtitle" }, x.title), h("span", { class: "dclient bad" }, `due ${day(x.due_date!)}, late`))))) : "",

    h("section", {},
      h("h2", {}, "Inbox and sweeps"),
      h("p", {}, decided
        ? `${decided} suggestion${decided === 1 ? "" : "s"} decided, ${d.inbox.approved} approved (${Math.round(d.inbox.approved / decided * 100)}%). ` +
          sources.map(([s, r]) => `${s}: ${r.approved} of ${r.approved + r.dropped} kept`).join(" · ") + "."
        : "No suggestions decided.",
        ` ${d.sweeps.runs} sweep${d.sweeps.runs === 1 ? "" : "s"}, ${usd(d.sweeps.cost_usd)}.`)),

    d.recommendations.length ? h("section", {},
      h("h2", {}, d.current ? "For next week" : "Suggested then"),
      ...d.recommendations.map((r) => h("div", { class: "rec" }, h("span", {}, r.text),
        r.action === "open"
          ? link(r.label, r.url ?? null, "ghost-link")
          : h("button", { class: "ghost small-btn", onclick: () => ctx.go(r.tab!, r.issues) }, r.label)))) : "",

    h("div", { class: "digest-foot" },
      h("button", { class: "ghost", onclick: () => setMode("overview") },
        "Open charts"),
      h("span", { class: "spacer" }),
      h("button", { class: "primary", onclick: async (e: Event) => {
        const btn = e.currentTarget as HTMLButtonElement;
        try { await navigator.clipboard.writeText(digestText(d)); btn.textContent = "Copied"; api.count("copy_digest"); }
        catch { btn.textContent = "Couldn't copy"; }
        setTimeout(() => { btn.textContent = "Copy digest"; }, 1500);
      } }, "Copy digest")),
    h("p", { class: "muted small digest-def" },
      "Closed: your Linear issues completed that week, Monday to Sunday; canceled ones don't count. " +
      "Client share: closed client-labeled issues ÷ all closed. Inbox: suggestions approved or dropped that week, not captured notes. " +
      "Slipping: open issues whose due date was moved later two or more times (all-time history), and open issues past due."),
  );
}


/** The sweep history, in a dialog: opened from "Sweep history →" in the sources popover and from
 *  the Cost tile. Runs of the last 7 days with their cost, then the latest 30 runs. */
export async function showSweepHistory() {
  let runs: Run[];
  try {
    runs = await api.runs(150);
  } catch (e) {
    modal("Sweep history", h("p", {}, e instanceof ApiError ? e.message : String(e)));
    return;
  }
  api.count("sweep_history");
  const ageDays = (r: Run) => (Date.now() - Date.parse(r.started_at!)) / 864e5;
  const lastWeek = runs.filter((r) => ageDays(r) < 7);
  const cost = lastWeek.reduce((n, r) => n + (r.cost_usd ?? 0), 0);
  modal("Sweep history", h("div", { class: "history" },
    h("p", { class: "lead" }, `Last 7 days: ${lastWeek.length} runs, ${usd(cost)} at public prices.`, sweepCostTrend(runs, ageDays)),
    runsTable(runs.slice(0, 30))), [], "wide");
}

/** Details under a panel, folded by default; stays open across refreshes once opened. */
const opened = new Set<string>();
// ---- time -----------------------------------------------------------------------------------------
let timeSpan: "week" | "month" = loadPref("todohub.insightsTime") === "month" ? "month" : "week";
let timeBack = 0;                            // 0 = this week or month
const timeOpen = new Set<string>();          // the clients whose tickets and folders show
const timeAll = new Set<string>();           // the clients that show every ticket and folder, not the first eight
const reports = new Map<string, { at: number; data?: HoursReport; error?: string }>();      // by the first and last day read

async function loadReport(key: string, first: string, last: string) {
  try {
    reports.set(key, { at: Date.now(), data: await api.hours(first, last) });
  } catch (e) {
    reports.set(key, { ...reports.get(key), at: Date.now(), error: e instanceof ApiError ? e.message : String(e) });
  }
  ctx.rerender({ ifChanged: true });
}

/** Reads the report again; the page keeps what it shows until the answer comes. */
function reloadTime() {
  for (const r of reports.values()) r.at = 0;
  ctx.rerender();
}

function setSpan(to: typeof timeSpan) {
  api.count("time_period");
  timeSpan = to;
  timeBack = 0;
  savePref("todohub.insightsTime", to);
  ctx.rerender();
}

/** One week or month earlier (-1) or later (1). */
function stepTime(d: -1 | 1) {
  if (timeBack - d < 0) return;
  api.count("time_period");
  timeBack -= d;
  ctx.rerender();
}

const periodName = (p: Period) => (timeSpan === "week" ? `${day(p.start)} – ${day(p.end)}` : day(p.start, { month: "long", year: "numeric" }));

/** Week or month, and the arrows, on the tab line of Time. */
function timeControls(): HTMLElement {
  const step = (d: -1 | 1) => h("button", { type: "button", class: "ghost small-btn range-step", disabled: d > 0 && timeBack === 0,
    "aria-label": d < 0 ? "Earlier" : "Later", title: d < 0 ? "Earlier ( [ )" : "Later ( ] )", "data-focus": `time-step-${d}`,
    onclick: () => stepTime(d) }, d < 0 ? "‹" : "›");
  return h("span", { class: "insights-controls" },
    h("span", { class: "segmented", role: "group", "aria-label": "Period" },
      ...(["week", "month"] as const).map((id) => h("button", { type: "button", class: `seg${timeSpan === id ? " on" : ""}`, "aria-pressed": String(timeSpan === id),
        "data-focus": `time-span-${id}`, onclick: () => setSpan(id) }, id === "week" ? "Week" : "Month"))),
    h("span", { class: "range-pick" }, step(-1), h("b", { class: "time-period" }, periodName(periodOf(timeSpan, timeBack, localToday()))), step(1)));
}

function timeView(): HTMLElement {
  const today = localToday(), p = periodOf(timeSpan, timeBack, today), last = p.end < today ? p.end : today;
  const key = `${p.before}:${last}`;
  if (Date.now() - (reports.get(key)?.at ?? 0) > 60_000) {
    reports.set(key, { ...reports.get(key), at: Date.now() });   // avoid a burst of loads while this one runs
    void loadReport(key, p.before, last);                        // with the period before, for the Hours tile
  }
  const { data, error } = reports.get(key)!;
  const errorBanner = (prefix: string, onRetry: () => void) =>
    h("div", { class: "banner error", role: "alert" }, `${prefix}: ${error} `,
      h("button", { type: "button", class: "link-btn", style: "color:inherit;text-decoration:underline;margin-left:6px",
        onclick: onRetry }, "Try again"));
  if (!data) {
    if (error) return errorBanner("Couldn't load your hours", () => { reports.delete(key); ctx.rerender(); });
    return h("div", { class: "empty" }, h("p", { class: "muted" }, "Reading your prompts and your closed tickets…"),
      h("p", { class: "muted small" }, `The first read of a ${timeSpan} can take some seconds.`));
  }
  const rows = data.rows.filter((r) => r.day >= p.start), groups = reportByClient(rows);
  const total = sum(groups, (g) => g.hours), confirmed = sum(groups, (g) => g.confirmed), most = Math.max(0, ...groups.map((g) => g.hours));
  const clients = groups.filter((g) => g.client !== INTERNAL && g.client !== NO_TICKET), loose = groups.find((g) => g.client === NO_TICKET);
  const answered = data.answered.filter((d) => d >= p.start), worked = new Set([...rows.map((r) => r.day), ...answered]);
  const share = (hours: number) => (total ? `${Math.round((100 * hours) / total)}% of the hours` : "");
  const when = timeBack > 1 ? `in ${timeSpan === "week" ? `the week of ${day(p.start)}` : periodName(p)}` : `${timeBack ? "last" : "this"} ${timeSpan}`;
  const up = (folder: string) => folder.slice(0, Math.max(0, folder.lastIndexOf("/")));
  /** The client of a folder's prompts: for the folder, or for the nearest folder around it that has a choice, else the one above. */
  const belongs = (folder: string) => {
    let around = up(folder);
    while (around && !(around in data.folders)) around = up(around);
    const outer = around || up(folder), names = [INTERNAL, ...ctx.hours.clients];
    const now = folder in data.folders ? ["folder", data.folders[folder]] : around ? ["outer", data.folders[around]] : ["folder", ""];
    const option = (scope: string, client: string, label = client) =>
      h("option", { value: JSON.stringify([scope, client]), selected: scope === now[0] && client === now[1] }, label);
    return h("select", { class: "hours-add time-belongs", "aria-label": `The client of the prompts in ${folder}`, title: "Belongs to…", "data-focus": `time-folder-${folder}`,
      onchange: (e: Event) => {
        const [scope, client] = JSON.parse((e.target as HTMLSelectElement).value) as [string, string];
        api.setWorkFolder(scope === "folder" ? folder : outer, client || null).then(() => { api.count("set_work_folder"); reloadTime(); }, (err) => { ctx.hours.fail(err); ctx.rerender(); });
      } },
      h("optgroup", { label: "This folder belongs to" }, around ? "" : option("folder", "", NO_TICKET), ...names.map((n) => option("folder", n))),
      outer && outer !== "~" ? h("optgroup", { label: `Every folder in ${outer} belongs to` },
        around ? option("outer", "", NO_TICKET) : "", ...names.map((n) => option("outer", n))) : "");
  };
  const toggle = (set: Set<string>, client: string) => { if (!set.delete(client)) set.add(client); ctx.rerender(); };
  const copy = [periodName(p), ...groups.map((g) => `${g.client}: ${tenths(g.hours)} h`), `Total: ${tenths(total)} h`].join("\n");
  return h("div", { class: "insights" },
    error ? errorBanner("Couldn't refresh your hours", () => { reports.set(key, { at: 0, data }); ctx.rerender(); }) : "",
    data.error ? h("div", { class: "banner warn" }, `Couldn't bring the estimate up to date: ${data.error} The hours below are the stored ones.`) : "",
    h("div", { class: "tiles" },
      tile("Hours", tenths(total), `${tenths(sum(data.rows.filter((r) => r.day < p.start), (r) => r.hours))} the ${timeSpan} before`,
        "Your hours in the period: your answers in Wrap my day, and the estimate for the rest.", "panel-time"),
      tile("Client work", tenths(sum(clients, (g) => g.hours)), share(sum(clients, (g) => g.hours)), "The hours on the tickets and the folders of a client.", "panel-time"),
      tile("Confirmed", tenths(confirmed), share(confirmed),
        "The hours of the clients and days that you answered in Wrap my day. The rest is the estimate only.", "panel-time"),
      tile("No ticket", tenths(loose?.hours ?? 0), loose ? `in ${count(loose.items.length, "folder")}` : "",
        "Prompts typed on no ticket, in a folder with no client. Belongs to… gives a folder to a client.", "panel-time")),
    h("section", { class: "panel", id: "panel-time" },
      panelHead("By client", [], h("button", { type: "button", class: "ghost small-btn", disabled: !groups.length, "data-focus": "time-copy",
        title: "Copies one line for each client: \"Globex: 8.6 h\"",
        onclick: async () => {
          const copied = await copyText(copy);
          if (copied) api.count("copy_time_report");
          ctx.hours.toast(copied ? "Copied." : "Couldn't copy.");
        } }, "Copy for the report")),
      h("p", { class: "lead" }, reportLead(groups, when, answered.length, worked.size)),
      timeSpan === "week" ? h("p", { class: "time-days" }, ...[0, 1, 2, 3, 4, 5, 6].map((n) => {
        const d = addDays(p.start, n), done = answered.includes(d), name = day(d, { weekday: "long", month: "short", day: "numeric" });
        return h("button", { type: "button", class: `link-btn${done ? " on" : ""}`, disabled: d > today, "data-focus": `time-day-${d}`,
          "aria-label": `${name}: ${done ? "answered" : "no answer"}`, title: d > today ? "This day has not come yet" : `Open the hours step for ${name}`,
          onclick: () => hoursStep(d, { ...ctx.hours, saved: reloadTime }) }, `${day(d, { weekday: "short" })} ${done ? "✓" : "–"}`);
      })) : "",
      groups.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "stats time" },
        h("thead", {}, h("tr", {}, h("th", {}, "Client"), h("th", { class: "num" }, "Hours"), h("th", { "aria-label": "Confirmed and estimate only" }),
          ...["Confirmed", "Estimate only", "Tickets"].map((t) => h("th", { class: "num" }, t)))),
        h("tbody", {},
          ...groups.flatMap((g) => {
            const open = timeOpen.has(g.client), rest = g.hours - g.confirmed;
            return [h("tr", { class: "time-client", onclick: () => toggle(timeOpen, g.client) },
              h("td", {}, h("button", { type: "button", class: "link-btn", "aria-expanded": String(open), "data-focus": `time-client-${g.client}` },
                h("span", { class: "hours-caret", "aria-hidden": "true" }, open ? "▾" : "▸"), g.client)),
              h("td", { class: "num" }, tenths(g.hours)),
              h("td", {}, h("span", { class: "time-bar", style: `width:${most ? (100 * g.hours) / most : 0}%`,
                title: `${tenths(g.confirmed)} confirmed, ${tenths(rest)} estimate only` }, h("i", { style: `width:${g.hours ? (100 * g.confirmed) / g.hours : 0}%` }))),
              h("td", { class: "num" }, g.confirmed ? tenths(g.confirmed) : "–"), h("td", { class: "num" }, rest > 0.049 ? tenths(rest) : "–"),
              h("td", { class: "num" }, String(g.tickets))),
            ...(open ? [...(timeAll.has(g.client) ? g.items : g.items.slice(0, 8)).map((i) => h("tr", { class: "sub" },
              h("td", { title: i.identifier ? i.title : i.folder }, i.identifier ? h("b", {}, i.identifier) : "", i.identifier ? i.title : i.folder || "Hours you gave"),
              h("td", { class: "num" }, tenths(i.hours)),
              h("td", { colSpan: 4 }, itemSource(i), i.folder ? belongs(i.folder) : ""))),
            g.items.length > 8 ? h("tr", { class: "sub" }, h("td", { colSpan: 6 }, h("button", { type: "button", class: "link-btn",
              "data-focus": `time-all-${g.client}`, onclick: () => toggle(timeAll, g.client) },
              timeAll.has(g.client) ? "Show fewer" : `+ ${g.items.length - 8} more`))) : ""] : [])];
          }),
          h("tr", { class: "total" }, h("td", {}, "All"), h("td", { class: "num" }, tenths(total)), h("td", {}),
            h("td", { class: "num" }, tenths(confirmed)), h("td", { class: "num" }, tenths(total - confirmed)),
            h("td", { class: "num" }, String(sum(groups, (g) => g.tickets))))))) : "",
      h("p", { class: "muted small" }, "Click a client to see its tickets and folders. Confirmed = the days that you answered in Wrap my day. "
        + "Estimate only = the other days. In a folder's menu, Belongs to… gives its prompts on no ticket to a client.")),
    h("section", { class: "panel" },
      panelHead("How the hours are estimated"),
      h("ol", { class: "time-rules" },
        h("li", {}, "A prompt that you typed in Claude Code counts until your next prompt, 15 minutes at most."),
        h("li", {}, "Its ticket is the issue ID in the branch name, else the last ID named in the session."),
        h("li", {}, "A ticket that you closed with no prompt counts 15 minutes."),
        h("li", {}, "Prompts on no ticket count for their folder, and for the client that the folder belongs to."),
        h("li", {}, "Your answer in Wrap my day replaces the estimate of that client for that day. Its tickets keep their shares."))));
}

function more(id: string, label: string, ...children: (Node | "")[]): HTMLElement {
  return h("details", { class: "more", open: opened.has(id),
    ontoggle: (e: Event) => { if ((e.currentTarget as HTMLDetailsElement).open) opened.add(id); else opened.delete(id); } },
    h("summary", {}, label), ...children);
}

function setSide(to: Side) {
  api.count("insights_side");
  side = to;
  savePref("todohub.insightsSide", to);
  ctx.rerender();
}

/** A range from the menu. The app remembers the length of a "Last N weeks" range. */
function setRange(to: Range) {
  api.count("insights_range");
  range = to;
  if (to.kind === "last") savePref("todohub.insightsWeeks", String(to.weeks));
  ctx.rerender();
}

/** One step earlier (-1) or later (1): the range's own length, or one quarter. */
function stepRange(d: -1 | 1) {
  if (range.back - d < 0) return;
  api.count("insights_range");
  range = { ...range, back: range.back - d };
  ctx.rerender();
}

/** The filter and the range, on the tab line of Overview. */
function controls(): HTMLElement {
  const w = weeksOf(range, localToday());
  const step = (d: -1 | 1) => h("button", { type: "button", class: "ghost small-btn range-step", disabled: d > 0 && range.back === 0,
    "aria-label": d < 0 ? "Earlier" : "Later", title: d < 0 ? "Earlier ( [ )" : "Later ( ] )", "data-focus": `insights-step-${d}`,
    onclick: () => stepRange(d) }, d < 0 ? "‹" : "›");
  const pick = (name: string, to: Range) => {
    const on = JSON.stringify(to) === JSON.stringify(range);
    return h("button", { type: "button", role: "menuitemradio", class: on ? "on" : "", "aria-checked": String(on), onclick: () => setRange(to) }, name);
  };
  return h("span", { class: "insights-controls" },
    currentSides().client_side ? h("span", { class: "segmented", role: "group", "aria-label": "Side of your work" },
      ...SIDES.map(([id, name], i) => h("button", { type: "button", class: `seg${side === id ? " on" : ""}`, "aria-pressed": String(side === id),
        title: `${id === "all" ? "All your work" : `Only ${name.toLowerCase()} work`} (${i + 1})`, "data-focus": `insights-side-${id}`,
        onclick: () => setSide(id) }, name))) : "",
    h("span", { class: "range-pick" }, step(-1),
      h("details", { class: "drop-menu range-menu" },
        h("summary", { class: "range-face", "data-focus": "insights-range" }, h("b", {}, w.name),
          h("span", {}, `${day(w.start)} – ${day(addDays(w.end, 6))}`), h("span", { class: "caret", "aria-hidden": "true" }, "▾")),
        h("div", { class: "menu", role: "menu" },
          ...LENGTHS.map((n) => pick(`Last ${n} weeks`, { kind: "last", weeks: n, back: 0 })), h("hr", {}),
          pick("This quarter", { kind: "quarter", back: 0 }), pick("Last quarter", { kind: "quarter", back: 1 }))),
      step(1)));
}

/** Overview's keys: 1 2 3 set the filter, "," and "." step the range. On a chart week: ← → move, Enter opens its digest.
 *  Time's keys: "," and "." step the week or month. */
export function insightsKey(e: KeyboardEvent): boolean {
  if (shownMode() === "digest" || e.metaKey || e.ctrlKey || e.altKey) return false;
  if (shownMode() === "time") {
    if (e.key !== "," && e.key !== ".") return false;
    stepTime(e.key === "," ? -1 : 1);
    e.preventDefault();
    return true;
  }
  const at = ["1", "2", "3"].indexOf(e.key);
  const week = document.activeElement?.closest(".chart .drill");
  const next = e.key === "ArrowLeft" ? week?.previousElementSibling : e.key === "ArrowRight" ? week?.nextElementSibling : null;
  if (week && (e.key === "Enter" || e.key === " ")) week.dispatchEvent(new MouseEvent("click"));
  else if (next?.classList.contains("drill")) (next as SVGElement).focus();
  else if (at >= 0 && currentSides().client_side) setSide(SIDES[at][0]);
  else if (e.key === ",") stepRange(-1);
  else if (e.key === ".") stepRange(1);
  else return false;
  e.preventDefault();
  return true;
}

export function insightsView(c: InsightsCtx): HTMLElement {
  ctx = c;
  const shown = shownMode();
  const tab = (id: typeof mode, label: string) => ({ id, label, on: shown === id, select: () => setMode(id) });
  return h("div", { class: "insights-wrap" },
    pageHead("Insights", { tabs: [tab("overview", "Overview"), tab("digest", "Weekly digest"), ...(currentSides().hours ? [tab("time", "Time")] : [])],
      right: shown === "overview" ? controls() : shown === "time" ? timeControls() : "" }),
    shown === "digest" ? digestView() : shown === "time" ? timeView() : overview());
}

export function invalidateInsights() {
  for (const loaded of [...loads.values(), ...reports.values()]) loaded.at = 0;
  digests.clear();
}
