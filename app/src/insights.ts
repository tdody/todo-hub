// Insights tab. Overview: stat tiles over the charts (client vs dev, issues, pull requests, slipped
// due dates, approval rate, sweep history). Weekly digest: one week written out (backend digest.py).
import { api, ApiError } from "./api";
import type { ApprovalStats, BalanceStats, Digest, IssueWeeks, PullWeeks, Run, Slips, WeekCost } from "./api";
import { h, link, loadPref, modal, pageHead, savePref, svg } from "./dom";
import { currentSides } from "./settings";

type GoTab = (tab: "inbox" | "client" | "dev", highlight?: string[]) => void;

let mode: "overview" | "digest" = loadPref("todohub.insightsView") === "digest" ? "digest" : "overview";
let issuesView: "opened" | "still_open" = loadPref("todohub.insightsIssues") === "still_open" ? "still_open" : "opened";
let digestWeek = 0;                          // 0 = this week, 1 = last week, …
const digests = new Map<number, { at: number; data?: Digest; error?: string }>();
let showAllWins = false;

const REASONS: Record<string, string> = {
  not_mine: "Not mine", already_done: "Already done", noise: "Not a task", duplicate: "Duplicate",
  other: "Other",
};
const SOURCES: Record<string, string> = {
  slack: "Slack", gmail: "Email", grain: "Grain", calendar: "Calendar", linear: "Linear", github: "GitHub",
  hubspot: "HubSpot", all: "All sources",
};

let cache: { at: number; balance?: BalanceStats; approval?: ApprovalStats; runs?: Run[]; weekCost?: WeekCost; slips?: Slips | null; pulls?: PullWeeks | null;
  issues?: IssueWeeks | null; error?: string } = { at: 0 };

function weekLabel(iso: string): string {
  return new Date(iso + "T12:00:00").toLocaleDateString([], { month: "short", day: "numeric" });
}

function pct(v: number | null | undefined): string {
  return v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`;
}

// ---- charts -----------------------------------------------------------------------------------
function balanceChart(b: BalanceStats): Node {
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
    const total = w.client + w.dev;
    if (!total) {
      g.append(svg("rect", { x, y: top, width: barW, height: plotH, class: "bar-empty", rx: 3 }));
    } else {
      const share = w.client / total;
      g.append(svg("rect", { x, y: top, width: barW, height: plotH * (1 - share), class: "bar-dev", rx: 3 },
        svg("title", {}, `${weekLabel(w.week)}: ${w.dev} internal`)));
      g.append(svg("rect", { x, y: y(share), width: barW, height: plotH * share, class: "bar-client", rx: 3 },
        svg("title", {}, `${weekLabel(w.week)}: ${w.client} client`)));
      g.append(svg("text", { x: x + barW / 2, y: top - 7, class: "value", "text-anchor": "middle" }, pct(share)));
    }
    g.append(svg("text", { x: x + barW / 2, y: H - bottom + 16, class: "axis", "text-anchor": "middle" }, weekLabel(w.week)));
    g.append(svg("text", { x: x + barW / 2, y: H - bottom + 29, class: "axis faint", "text-anchor": "middle" },
      total ? `${total} done` : "none"));
  });
  // target line drawn last so it sits on top of the bars
  if (b.target !== null) {
    g.append(svg("line", { x1: left, x2: W - right + 6, y1: y(b.target), y2: y(b.target), class: "target" }));
    g.append(svg("text", { x: W - right + 12, y: y(b.target) + 4, class: "axis" }, `target ${pct(b.target)}`));
  }
  return g;
}

/** Two bars a week, each with its number, under their legend: the pale bar on the left, the accent one on the right. ``names`` in that order. */
function pairChart(label: string, names: [string, string], weeks: { week: string; pale: number; main: number }[]): Node {
  const W = 860, H = 190, top = 22, bottom = 24, left = 38, right = 78;   // the balance chart's sides: the weeks line up
  const plotH = H - top - bottom;
  const band = (W - left - right) / weeks.length;
  const barW = 22, gap = 2;
  const max = Math.max(1, ...weeks.flatMap((w) => [w.pale, w.main]));
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": label });
  g.append(svg("line", { x1: left, x2: W - right + 6, y1: top + plotH, y2: top + plotH, class: "grid" }));
  weeks.forEach((w, i) => {
    const mid = left + band * (i + 0.5);
    const bar = (n: number, x: number, cls: string) => {
      const y = top + plotH * (1 - n / max);
      return [n ? svg("rect", { x, y, width: barW, height: top + plotH - y, class: cls, rx: 3 }) : "",
        svg("text", { x: x + barW / 2, y: y - 7, class: "value", "text-anchor": "middle" }, String(n))];
    };
    g.append(svg("g", {},
      svg("title", {}, `${weekLabel(w.week)}: ${w.pale} ${names[0].toLowerCase()}, ${w.main} ${names[1].toLowerCase()}`),
      svg("rect", { x: mid - band / 2, y: 0, width: band, height: H, fill: "transparent" }),   // the tooltip covers the whole week
      ...bar(w.pale, mid - gap / 2 - barW, "bar-pale"), ...bar(w.main, mid + gap / 2, "bar-main"),
      svg("text", { x: mid, y: H - bottom + 16, class: "axis", "text-anchor": "middle" }, weekLabel(w.week))));
  });
  return h("div", {},
    h("div", { class: "legend" }, h("span", { class: "key key-pale" }), names[0], h("span", { class: "key key-main" }), names[1]), g);
}

function approvalChart(a: ApprovalStats): Node {
  const W = 860, H = 170, top = 16, bottom = 24, left = 38, right = 78;
  const plotH = H - top - bottom;
  const n = a.weeks.length;
  const band = (W - left - right) / n;
  const x = (i: number) => left + band * i + band / 2;   // same columns as the balance chart
  const y = (r: number) => top + plotH * (1 - r);
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Weekly approval rate, all sources" });
  for (const t of [0, 0.5, 1]) {
    g.append(svg("line", { x1: left, x2: W - right + 6, y1: y(t), y2: y(t), class: "grid" }));
    g.append(svg("text", { x: left - 6, y: y(t) + 4, class: "axis", "text-anchor": "end" }, `${t * 100}%`));
  }
  const pts = a.weeks.map((w, i) => ({ i, r: w.sources.all?.rate ?? null, w }));
  let d = "";
  let pen = false;
  for (const p of pts) {
    if (p.r === null) { pen = false; continue; }
    d += `${pen ? "L" : "M"}${x(p.i)},${y(p.r)} `;
    pen = true;
  }
  if (d) g.append(svg("path", { d, class: "line" }));
  for (const p of pts) {
    g.append(svg("text", { x: x(p.i), y: H - 6, class: "axis", "text-anchor": "middle" }, weekLabel(p.w.week)));
    if (p.r === null) continue;
    const all = p.w.sources.all;
    g.append(svg("circle", { cx: x(p.i), cy: y(p.r), r: 4, class: "dot-pt" },
      svg("title", {}, `${weekLabel(p.w.week)}: ${pct(p.r)} (${all.approved} kept, ${all.dropped} dropped)`)));
  }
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
          pct(c?.rate), c && c.approved + c.dropped ? h("span", { class: "muted small" }, ` (${c.approved + c.dropped})`) : "");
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

// ---- runs ---------------------------------------------------------------------------------------
async function showLog(run: Run) {
  try {
    const log = await api.runLog(run.id!);
    modal(`Log: ${run.trigger} run ${run.id}`,
      log.missing ? h("p", { class: "muted" }, "The log file is gone.")
                  : h("pre", { class: "log" }, (log.truncated ? "…(start cut)\n" : "") + log.text));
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
        h("td", {}, new Date(r.started_at!).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" })),
        h("td", {}, TRIGGER_NAME[r.trigger ?? "manual"] ?? "Run now"),
        h("td", { class: `run-${r.status}` }, r.status === "ok" ? "OK" : r.status === "running" ? "Running" : "Failed"),
        h("td", { class: "num" }, String(r.added ?? 0)),
        h("td", { class: "num", title: r.cost_usd == null && r.status === "ok" ? "No USD cost reported (e.g. Antigravity)" : "" },
          r.cost_usd != null ? `$${r.cost_usd.toFixed(2)}` : "–"),
        h("td", { class: "num" }, r.num_turns != null ? String(r.num_turns) : "–"),
        h("td", { class: "note", title: note }, note),
        h("td", {}, h("button", { type: "button", class: "ghost small-btn", onclick: () => void showLog(r) }, "Log")),
      );
    })),
  ));
}

const TRIGGER_NAME: Record<string, string> = { schedule: "Scheduled", manual: "Run now", capture: "Capture", plan: "Re-plan",
  wrapup: "Wrap-up", note: "Midday note", draft: "Gmail draft", block: "Block time", name: "Session name" };

/** Average cost of a sweep (not captures, re-plans or wrap-up redos) over the last 7 days against the 7 before. */
function sweepCostTrend(runs: Run[], ageDays: (r: Run) => number): string {
  const sweeps = runs.filter((r) => (r.trigger === "schedule" || r.trigger === "manual") && r.status === "ok" && r.cost_usd != null);
  const avg = (rs: Run[]) => rs.reduce((n, r) => n + r.cost_usd!, 0) / rs.length;
  const now = sweeps.filter((r) => ageDays(r) < 7);
  const before = sweeps.filter((r) => ageDays(r) >= 7 && ageDays(r) < 14);
  if (!now.length) return "";
  const text = ` Average per sweep: $${avg(now).toFixed(2)}`;
  if (!before.length) return `${text}.`;
  const change = avg(now) / avg(before) - 1;
  return `${text}, against $${avg(before).toFixed(2)} the week before (${change <= 0 ? "" : "+"}${Math.round(change * 100)}%).`;
}

// ---- due-date slips -------------------------------------------------------------------------------
function slipsPanel(s: Slips | null): Node | "" {
  if (!s) return "";
  const all = Object.values(s.slips);
  const repeat = all.filter((x) => x.count >= 2).sort((a, b) => b.count - a.count || b.days - a.days);
  const byClient = new Map<string, { issues: number; times: number; days: number }>();
  for (const x of all) {
    const k = x.client ?? "Internal";
    const row = byClient.get(k) ?? { issues: 0, times: 0, days: 0 };
    byClient.set(k, { issues: row.issues + 1, times: row.times + x.count, days: row.days + x.days });
  }
  const clients = [...byClient.entries()].sort((a, b) => b[1].days - a[1].days);
  const day = (d: string | null) => (d ? new Date(d + "T12:00:00").toLocaleDateString([], { month: "short", day: "numeric" }) : "–");
  return h("section", { class: "panel", id: "panel-slips" },
    h("h2", {}, "Slipped due dates"),
    s.error ? h("p", { class: "muted small" }, `Couldn't read due-date history from Linear: ${s.error}`)
      : h("p", { class: "lead" }, s.checked
        ? `${all.length} of your ${s.checked} open issues with a due date have been pushed at least once; ${repeat.length} of them two or more times.`
        : "None of your open issues has a due date."),
    repeat.length ? h("div", {}, h("h3", {}, "Pushed two or more times"),
      h("table", { class: "stats" },
        h("thead", {}, h("tr", {}, h("th", {}, "Issue"), h("th", {}, "Client"), h("th", { class: "num" }, "Pushed"),
          h("th", { class: "num" }, "Days"), h("th", {}, "Due now"))),
        h("tbody", {}, ...repeat.slice(0, 15).map((x) => h("tr", {},
          h("td", {}, h("span", { class: "muted small" }, x.identifier + " "), x.title),
          h("td", {}, x.client ?? "–"),
          h("td", { class: "num" }, `${x.count}×`),
          h("td", { class: "num" }, String(x.days)),
          h("td", {}, day(x.due_date))))))) : "",
    clients.length ? more("slips-client", "By client",
      h("table", { class: "stats" },
        h("thead", {}, h("tr", {}, h("th", {}, "Client"), h("th", { class: "num" }, "Issues pushed"),
          h("th", { class: "num" }, "Times"), h("th", { class: "num" }, "Days"))),
        h("tbody", {}, ...clients.map(([k, v]) => h("tr", {},
          h("td", {}, k), h("td", { class: "num" }, String(v.issues)), h("td", { class: "num" }, String(v.times)),
          h("td", { class: "num" }, String(v.days))))))) : "",
    h("p", { class: "muted small" },
      "A slip is a change that moved an open issue's due date later. Setting a first date, clearing it, or moving it earlier doesn't count. Days = total pushed."),
  );
}

const lines = (x: { additions: number; deletions: number }) => [`+${x.additions.toLocaleString("en-US")}`, `−${x.deletions.toLocaleString("en-US")}`];
const prCount = (n: number) => `${n} pull request${n === 1 ? "" : "s"}`;

/** Lines added and removed by the pull requests merged this week; deletions in a smaller, quieter type. */
function linesTile(p: PullWeeks | null): HTMLElement {
  const ok = p && !p.error && p.lines ? p : null;
  const [add, del] = ok?.lines ? lines(ok.lines) : [];
  const last = ok?.last_lines ? ` · last week ${lines(ok.last_lines).join("\u00a0")}` : "";
  return tile("Lines merged this week", ok ? h("span", { class: "lines" }, add, h("span", { class: "del" }, del)) : "–",
    ok ? `in ${prCount(ok.weeks.at(-1)?.merged ?? 0)}${last}` : "GitHub unavailable",
    "Lines added and removed by your pull requests that GitHub merged this week, Monday to Sunday, in any repo and into any branch.",
    "panel-pulls");
}

function pullsPanel(p: PullWeeks | null): Node | "" {
  if (!p) return "";
  const merged = p.weeks.reduce((n, w) => n + w.merged, 0), reviewed = p.weeks.reduce((n, w) => n + w.reviewed, 0);
  const now = p.weeks.at(-1);
  return h("section", { class: "panel", id: "panel-pulls" },
    h("h2", {}, "Pull requests"),
    p.error ? h("p", { class: "muted small" }, `Couldn't read pull requests from GitHub: ${p.error}`)
      : h("p", { class: "lead" }, `You merged ${prCount(merged)} in the last 8 weeks and reviewed ${reviewed} for others.`,
        now ? ` This week so far: ${now.merged} merged, ${now.reviewed} reviewed.` : ""),
    p.error ? "" : pairChart("Pull requests reviewed for others and merged, per week", ["Reviewed", "Merged"],
      p.weeks.map((w) => ({ week: w.week, pale: w.reviewed, main: w.merged }))),
    h("p", { class: "muted small" },
      "Merged = your pull requests that GitHub merged that week, Monday to Sunday, into any branch. "
      + "Reviewed = other people's pull requests you reviewed that week (approved, asked for changes or commented); each counts once a week."),
  );
}

/** Issues closed per week, next to the ones opened that week or still open at its end (the toggle). */
function issuesPanel(p: IssueWeeks | null, b: BalanceStats): HTMLElement {
  if (!p) {
    return h("section", { class: "panel", id: "panel-issues" }, h("h2", {}, "Issues"),
      h("p", { class: "muted small" }, "Couldn't read the issues opened and still open from Linear."));
  }
  const weeks = p.weeks.map((w, i) => ({ ...w, closed: b.weeks[i].client + b.weeks[i].dev }));
  const now = weeks.at(-1)!, last = weeks.at(-2)!;
  const opened = weeks.reduce((n, w) => n + w.opened, 0), closed = weeks.reduce((n, w) => n + w.closed, 0);
  const views = [
    { id: "opened", name: "Opened",
      lead: `${opened} of your issues ${opened === 1 ? "was" : "were"} opened in the last 8 weeks, and you closed ${closed}. `
        + `This week so far: ${now.opened} opened, ${now.closed} closed.`,
      definition: "Opened = issues assigned to you that were created that week, Monday to Sunday, except the ones that are now canceled or duplicates." },
    { id: "still_open", name: "Still open",
      lead: `You have ${now.still_open} open issue${now.still_open === 1 ? "" : "s"}, against ${last.still_open} at the end of last week. `
        + `You closed ${closed} in the last 8 weeks, ${now.closed} of them this week.`,
      definition: "Still open = issues assigned to you that were open when the week ended, Sunday night; for this week, now." },
  ] as const;
  const body = h("div", {});
  const buttons = views.map((v) => h("button", { class: "seg", onclick: () => {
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
      pairChart(`Issues ${v.name.toLowerCase()} and closed, per week`, [v.name, "Closed"],
        weeks.map((w) => ({ week: w.week, pale: w[v.id], main: w.closed }))),
      h("p", { class: "muted small" }, `${v.definition} Closed = your issues completed that week.`));
  };
  show();
  return h("section", { class: "panel", id: "panel-issues" },
    h("div", { class: "panel-head" }, h("h2", {}, "Issues"),
      h("span", { class: "segmented", role: "group", "aria-label": "Compare closed issues with" }, ...buttons)),
    body);
}

// ---- view ---------------------------------------------------------------------------------------
async function load(rerender: () => void) {
  try {
    const [balance, approval, runs, latest, slips, pulls, issues] = await Promise.all([api.balance(8), api.approval(8), api.runs(150),
      api.latestRun(),
      // slips, pulls and issues are optional: Insights works without them
      api.slips().catch(() => null), currentSides().dev_tools ? api.pullWeeks().catch(() => null) : null,
      api.issueWeeks(8).catch(() => null)]);
    cache = { at: Date.now(), balance, approval, runs, weekCost: latest.week_cost, slips, pulls, issues };
  } catch (e) {
    cache = { ...cache, at: Date.now(), error: e instanceof ApiError ? e.message : String(e) };
  }
  rerender();
}

function overview(rerender: () => void): HTMLElement {
  if (Date.now() - cache.at > 60_000) {
    if (!cache.balance) cache.at = Date.now();   // avoid a burst of loads while the first one runs
    void load(rerender);
  }
  if (!cache.balance || !cache.approval || !cache.runs) {
    if (cache.error) {
      return h("div", { class: "banner error", role: "alert" },
        `Couldn't load insights: ${cache.error} `,
        h("button", { type: "button", class: "link-btn", style: "color:inherit;text-decoration:underline;margin-left:6px",
          onclick: () => { cache = { ...cache, at: 0, error: undefined }; void load(rerender); rerender(); } }, "Try again"));
    }
    return h("div", { class: "empty" }, h("p", { class: "muted" }, "Loading…"));
  }
  const b = cache.balance;
  const thisWeek = b.weeks.at(-1)!;
  const done8 = b.weeks.reduce((n, w) => n + w.client + w.dev, 0);
  const client8 = b.weeks.reduce((n, w) => n + w.client, 0);
  const a = cache.approval;
  const allNow = a.weeks.at(-1)?.sources.all;

  const lastWeekDone = b.weeks.at(-2);
  const doneNow = thisWeek.client + thisWeek.dev;
  const slipped = cache.slips && !cache.slips.error ? Object.values(cache.slips.slips) : null;
  const repeat = slipped?.filter((x) => x.count >= 2).length ?? null;
  const w = cache.weekCost;

  return h("div", { class: "insights" },
    cache.error ? h("div", { class: "banner error" }, cache.error) : "",
    h("div", { class: "tiles" },
      tile("Closed this week", String(doneNow),
        lastWeekDone ? `${lastWeekDone.client + lastWeekDone.dev} last week` : "",
        "Your Linear issues moved to a completed status this week, Monday to Sunday. Canceled issues don't count.",
        "panel-issues"),
      currentSides().dev_tools ? linesTile(cache.pulls ?? null) : "",
      tile("Pushed 2+ times", repeat === null ? "–" : String(repeat),
        cache.slips && !cache.slips.error ? `of ${cache.slips.checked} open with a due date` : "history unavailable",
        "Open issues whose due date was moved later at least twice. Setting a first date, clearing it, or moving it earlier doesn't count.",
        "panel-slips", repeat ? "warn" : ""),
      tile("Cost this week", w ? `$${w.week_usd.toFixed(2)}` : "–",
        !w ? "" : w.weekly_cap ? `of your $${w.weekly_cap} weekly cap${w.paused ? ": sweeps paused" : ""}` : "No weekly cap",
        "What every TodoHub run cost since Monday: sweeps, captures, plans, notes, wrap-ups, Gmail drafts, Block time and "
          + "session names. Reported run cost (Claude Code at list price; Antigravity does not report USD cost). Set a weekly cap in Settings → Schedule. Click for the sweep history.",
        () => void showSweepHistory(), w?.paused ? "warn" : "", "History ↗"),
    ),
    currentSides().client_side ? h("section", { class: "panel", id: "panel-balance" },
      h("h2", {}, "Client vs internal"),
      h("p", { class: "lead" },
        done8 ? `${pct(client8 / done8)} of the ${done8} issues you completed in the last 8 weeks were client work${b.target === null ? "" : ` (target ${pct(b.target)})`}.`
              : "No completed issues in the last 8 weeks yet.",
        thisWeek.client + thisWeek.dev ? ` This week so far: ${pct(thisWeek.client_share)}.` : ""),
      h("div", { class: "legend" },
        h("span", { class: "key key-client" }), "Client", h("span", { class: "key key-dev" }), "Internal",
        b.target === null ? "" : h("span", { class: "key key-target" }), b.target === null ? "" : "Target"),
      balanceChart(b),
      h("p", { class: "muted small" }, "Share of your completed (not canceled) Linear issues each week, Monday to Sunday. Client = has a client label."),
    ) : "",
    issuesPanel(cache.issues ?? null, b),
    currentSides().dev_tools ? pullsPanel(cache.pulls ?? null) : "",
    slipsPanel(cache.slips ?? null),
    h("section", { class: "panel", id: "panel-approval" },
      h("h2", {}, "Approval rate"),
      h("p", { class: "lead" }, allNow && allNow.rate !== null
        ? `${pct(allNow.rate)} of the candidates you decided this week were kept (${allNow.approved} of ${allNow.approved + allNow.dropped}).`
        : "No decisions this week yet."),
      approvalChart(a),
      more("approval", "By source and why you dropped",
        h("div", { class: "two-col" },
          h("div", {}, h("h3", {}, "By source, last 4 weeks"), approvalTable(a)),
          h("div", {}, h("h3", {}, "Why you dropped, 8 weeks"), reasonBars(a)),
        )),
      h("p", { class: "muted small" }, "Approved ÷ (approved + dropped), for candidates decided that week. Captured notes aren't counted."),
    ),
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

async function loadDigest(week: number, rerender: () => void) {
  digests.set(week, { ...digests.get(week), at: Date.now() });
  try {
    digests.set(week, { at: Date.now(), data: await api.digest(week) });
  } catch (e) {
    digests.set(week, { at: Date.now(), error: e instanceof ApiError ? e.message : String(e) });
  }
  rerender();
}

function digestText(d: Digest): string {
  const c = d.closed;
  const lines = [`Week of ${day(d.week)}${d.current ? " (so far)" : ""}: ${d.headline}`];
  if (c.total && currentSides().client_side) lines.push(`${c.client} client, ${c.dev} internal (${c.client_share !== null ? Math.round(c.client_share * 100) : 0}% client).`);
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

function digestView(rerender: () => void, go: GoTab): HTMLElement {
  const entry = digests.get(digestWeek);
  if (!entry || Date.now() - entry.at > 5 * 60_000) void loadDigest(digestWeek, rerender);
  const nav = h("div", { class: "digest-nav" },
    h("button", { class: "ghost small-btn", disabled: digestWeek >= 8,
      onclick: () => { digestWeek += 1; showAllWins = false; rerender(); } }, "← Previous week"),
    h("button", { class: "ghost small-btn", disabled: digestWeek === 0,
      onclick: () => { digestWeek -= 1; showAllWins = false; rerender(); } }, "Next week →"));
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
      d.wins.length > 6 ? h("button", { class: "ghost small-btn", onclick: () => { showAllWins = !showAllWins; rerender(); } },
        showAllWins ? "Show fewer" : `+ ${d.wins.length - 6} more`) : ""),

    d.slipping.length || overdueOnly.length || d.slips_error ? h("section", {},
      h("h2", {}, "Slipping"),
      d.slips_error ? h("p", { class: "muted small" }, `Couldn't read due-date history: ${d.slips_error}`) : "",
      h("ul", { class: "digest-list" },
        ...d.slipping.map((x) => h("li", {}, h("span", { class: "dmark warn" }, "↻"), link(x.identifier, x.url, "ident"),
          h("span", { class: "dtitle" }, x.title),
          h("span", { class: "dclient" }, `pushed ${x.count}× · ${x.days} day${x.days === 1 ? "" : "s"}`))),
        ...overdueOnly.map((x) => h("li", {}, h("span", { class: "dmark bad" }, "!"), link(x.identifier, x.url, "ident"),
          h("span", { class: "dtitle" }, x.title), h("span", { class: "dclient bad" }, `due ${day(x.due_date!)}`))))) : "",

    h("section", {},
      h("h2", {}, "Inbox and sweeps"),
      h("p", {}, decided
        ? `${decided} suggestion${decided === 1 ? "" : "s"} decided, ${d.inbox.approved} approved (${Math.round(d.inbox.approved / decided * 100)}%). ` +
          sources.map(([s, r]) => `${s}: ${r.approved} of ${r.approved + r.dropped} kept`).join(" · ") + "."
        : "No suggestions decided.",
        ` ${d.sweeps.runs} sweep${d.sweeps.runs === 1 ? "" : "s"}, $${d.sweeps.cost_usd.toFixed(2)}.`)),

    d.recommendations.length ? h("section", {},
      h("h2", {}, d.current ? "For next week" : "Suggested then"),
      ...d.recommendations.map((r) => h("div", { class: "rec" }, h("span", {}, r.text),
        r.action === "open"
          ? link(r.label, r.url ?? null, "ghost-link")
          : h("button", { class: "ghost small-btn", onclick: () => go(r.tab!, r.issues) }, r.label)))) : "",

    h("div", { class: "digest-foot" },
      h("button", { class: "ghost", onclick: () => { mode = "overview"; savePref("todohub.insightsView", mode); rerender(); } },
        "Open charts"),
      h("span", { class: "spacer" }),
      h("button", { class: "primary", onclick: async (e: Event) => {
        const btn = e.currentTarget as HTMLButtonElement;
        try { await navigator.clipboard.writeText(digestText(d)); btn.textContent = "Copied"; }
        catch { btn.textContent = "Couldn't copy"; }
        setTimeout(() => { btn.textContent = "Copy as Slack update"; }, 1500);
      } }, "Copy as Slack update")),
    h("p", { class: "muted small digest-def" },
      "Closed: your Linear issues completed that week, Monday to Sunday; canceled ones don't count. " +
      "Client share: closed client-labeled issues ÷ all closed. Inbox: suggestions approved or dropped that week, not captured notes. " +
      "Slipping: open issues whose due date was moved later two or more times (all-time history), and open issues past due."),
  );
}

/** The sweep history, in a dialog: opened from "Sweep history →" in the sources popover and from
 *  the sweep-cost tile. Runs of the last 7 days with their cost, then the latest 30 runs. */
export async function showSweepHistory() {
  let runs = cache.runs;
  if (!runs || Date.now() - cache.at > 60_000) {
    try {
      runs = await api.runs(150);
    } catch (e) {
      modal("Sweep history", h("p", {}, e instanceof ApiError ? e.message : String(e)));
      return;
    }
  }
  const ageDays = (r: Run) => (Date.now() - Date.parse(r.started_at!)) / 864e5;
  const lastWeek = runs.filter((r) => ageDays(r) < 7);
  const cost = lastWeek.reduce((n, r) => n + (r.cost_usd ?? 0), 0);
  modal("Sweep history", h("div", { class: "history" },
    h("p", { class: "lead" }, `Last 7 days: ${lastWeek.length} runs, $${cost.toFixed(2)} at list price.`, sweepCostTrend(runs, ageDays)),
    runsTable(runs.slice(0, 30))), [], "wide");
}

/** Details under a panel, folded by default; stays open across refreshes once opened. */
const opened = new Set<string>();
function more(id: string, label: string, ...children: (Node | "")[]): HTMLElement {
  return h("details", { class: "more", open: opened.has(id),
    ontoggle: (e: Event) => { if ((e.currentTarget as HTMLDetailsElement).open) opened.add(id); else opened.delete(id); } },
    h("summary", {}, label), ...children);
}

export function insightsView(rerender: () => void, go: GoTab): HTMLElement {
  const tab = (id: "overview" | "digest", label: string) => ({
    id, label, on: mode === id, select: () => { mode = id; savePref("todohub.insightsView", id); rerender(); },
  });
  return h("div", { class: "insights-wrap" },
    pageHead("Insights", { tabs: [tab("overview", "Overview"), tab("digest", "Weekly digest")] }),
    mode === "digest" ? digestView(rerender, go) : overview(rerender));
}

export function invalidateInsights() {
  cache = { ...cache, at: 0 };
  digests.clear();
}
