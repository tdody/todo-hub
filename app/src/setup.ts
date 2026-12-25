// The first-run setup (layout A): the steps in a rail, one step in the pane. It shows when needsSetup (api.ts) says so;
// Open TodoHub waits for the Linear key, your team and a sweep agent. Nothing here sends a message.
import { api, ApiError } from "./api";
import type { AppSettings, SetupState, Team } from "./api";
import { h, link, listWords, svg } from "./dom";
import { hourLabel } from "./locale";
import { importPreset } from "./preset";
import { reportButton } from "./report";

type StepId = "key" | "team" | "agent" | "desktop" | "gh" | "schedule";
type Mark = "ok" | "todo" | "off" | "later" | "fix" | "bad";
interface Step {
  id: StepId;
  name: string;
  short: string;         // the rail's label
  need: boolean;         // needed before the app opens
  mark: Mark;
  why: string;           // the pane's first line
  status: string;        // what is true now
  body: () => (Node | string)[];
}

const KEY_HELP_URL = "https://linear.app/docs/security-and-access";
const CLAUDE_CODE_URL = "https://code.claude.com/docs/en/setup";
const CLAUDE_DESKTOP_URL = "https://claude.ai/download";
const GH_URL = "https://cli.github.com";

let root: HTMLElement;
let s: SetupState;
let settings: AppSettings;
let teams: Team[] = [];
let cur: StepId | "ready" = "key";
let busy = "";            // the action that runs: its control is off until it ends
let error = "";           // the last action's error, shown in the step
let keyDraft = "";        // the key as typed: a redraw keeps it
let changingKey = false;
let imported = "";        // what the last preset import said, with Undo beside it
let focusHead = false;    // the next render puts the focus on the step's heading
let focusTarget: string | null = null;

/** Draw the setup in ``into``. */
export async function showSetup(into: HTMLElement, state: SetupState): Promise<void> {
  root = into;
  s = state;
  try {
    settings = await api.settings();
  } catch (e) {
    root.replaceChildren(h("div", { class: "banner error" }, message(e)));
    return;
  }
  if (s.linear.state === "ok") teams = await api.teams().catch((e) => { error = message(e); return []; });
  cur = steps().find((x) => x.need && x.mark !== "ok")?.id ?? "ready";
  focusHead = true;
  render();
}

function message(e: unknown): string {
  return e instanceof ApiError ? e.message : String(e);
}

async function act(key: string, call: () => Promise<void>, focusSelector?: string) {
  if (busy) return;
  busy = key;
  error = "";
  render();
  try {
    await call();
  } catch (e) {
    error = message(e);
  } finally {
    busy = "";
    if (focusSelector) focusTarget = focusSelector;
    else focusHead = true;
    render();
  }
}

async function reload() {
  [s, settings] = await Promise.all([api.setup(), api.settings()]);
  if (s.linear.state === "ok" && !teams.length) teams = await api.teams();
}

function scheduleText(): string {
  return `${settings.schedule.days === "weekdays" ? "Weekdays" : "Every day"} at ${listWords(settings.schedule.hours.map(hourLabel))}`;
}

function steps(): Step[] {
  const linearOk = s.linear.state === "ok";
  const team = teams.find((t) => t.key === s.team_key);
  const cc = s.claude_code;
  const provider = settings.agent.provider;
  const agy = s.antigravity;
  const list: Step[] = [
    {
      id: "key", name: "Linear API key", short: "Linear key", need: true,
      mark: linearOk ? "ok" : s.linear.state === "refused" ? "bad" : s.linear.state === "unreachable" ? "fix" : "todo",
      why: "TodoHub reads your Linear issues with this key, and creates an issue when you approve a task.",
      status: linearOk ? `Signed in to Linear as ${s.linear.viewer_name}.`
        : s.linear.state === "refused" ? "Linear did not accept the saved key. Paste a new one."
        : s.linear.state === "unreachable" ? s.linear.error ?? "Could not reach Linear."
        : "Paste a personal API key from Linear.",
      body: keyBody,
    },
    {
      id: "team", name: "Your team", short: "Your team", need: true,
      mark: !linearOk ? "off" : s.team_key ? "ok" : "todo",
      why: "An approved task becomes an issue in this team. You can add other teams later in Settings → Linear.",
      status: !linearOk ? "Pick it after the Linear key."
        : s.team_key ? `${team?.name ?? s.team_key} (${s.team_key}). Approved tasks go to this team.`
        : "Pick the team where approved tasks go.",
      body: teamBody,
    },
    {
      id: "agent", name: "Sweep agent", short: "Sweep agent", need: true,
      mark: provider === "antigravity" ? (agy?.ready ? "ok" : agy?.installed ? "fix" : "todo")
        : !cc.path ? "todo" : cc.signed_in ? "ok" : "fix",
      why: provider === "antigravity"
        ? "The sweep, the morning plan and capture run in Antigravity (agy)."
        : "The sweep, the morning plan and capture run in Claude Code, signed in with your Claude account.",
      status: provider === "antigravity"
        ? (agy?.ready ? "Ready." : agy?.installed ? (agy.detail || "Installed, but not signed in.") : "Antigravity (agy) not found on this Mac.")
        : !cc.path ? "Not found on this Mac."
        : cc.signed_in ? `Signed in as ${cc.email ?? "your Claude account"}${cc.org ? ` (${cc.org})` : ""}.`
        : "Installed, but not signed in.",
      body: agentBody,
    },
    {
      id: "desktop", name: "Claude Desktop", short: "Claude Desktop", need: false, mark: s.claude_desktop ? "ok" : "later",
      why: "Start in Claude Desktop opens an issue as a chat in the Claude app. Everything else works without it.",
      status: s.claude_desktop ? "Installed." : "Not installed. Only Start in Claude Desktop needs it.",
      body: () => s.claude_desktop ? [] : [h("div", { class: "su-field" }, link("Download Claude Desktop ↗", CLAUDE_DESKTOP_URL, "su-link"))],
    },
  ];
  if (s.gh.needed) list.push({
    id: "gh", name: "GitHub CLI", short: "GitHub CLI", need: false, mark: s.gh.state === "ok" ? "ok" : "later",
    why: "The Pull requests page and the review cards read GitHub with the gh command.",
    status: s.gh.state === "ok" ? "Signed in to GitHub."
      : s.gh.state === "signed_out" ? "Installed, but not signed in. In Terminal, run gh auth login."
      : "Not installed. The Pull requests page and review cards need it.",
    body: () => s.gh.state === "ok" ? [] : [
      s.gh.state === "missing" ? h("div", { class: "su-field" }, link("How to install gh ↗", GH_URL, "su-link")) : "",
      h("div", { class: "su-hint" }, "If you write no code, turn off Dev tools in Settings → You, and this step goes away.")],
  });
  list.push({
    id: "schedule", name: "Schedule", short: "Schedule", need: false, mark: settings.schedule.installed ? "ok" : "later",
    why: "The sweep runs by itself at these times. Without a schedule, it runs only when you click Run now.",
    status: settings.schedule.installed ? `${scheduleText()}.` : "Not set up. Without it, sweeps run only when you click Run now.",
    body: () => settings.schedule.installed ? [] : [
      h("div", { class: "su-field" }, h("button", {
        type: "button", class: "ghost small-btn", disabled: busy === "schedule",
        onclick: () => void act("schedule", async () => { settings = await api.installSchedule(); }),
      }, busy === "schedule" ? "Setting up…" : "Set it up")),
      h("div", { class: "su-hint" }, `${scheduleText()}. Change it later in Settings → Schedule.`)],
  });
  return list;
}

function keyBody(): (Node | string)[] {
  if (s.linear.state === "ok" && !changingKey) {
    return [h("div", { class: "su-field" }, h("button", {
      type: "button", class: "link-btn", onclick: () => { changingKey = true; render(); } }, "Change key"))];
  }
  const save = () => {
    if (!keyDraft.trim()) return;
    void act("key", async () => {
      s = await api.saveLinearKey(keyDraft);
      keyDraft = "";
      changingKey = false;
      teams = await api.teams();
    });
  };
  return [
    h("div", { class: "su-field" },
      h("input", {
        type: "password", class: `set-input${error ? " bad" : ""}`, value: keyDraft, placeholder: "lin_api_…",
        "aria-label": "Linear API key", autocomplete: "off", disabled: busy === "key", "data-autofocus": "",
        oninput: (e: Event) => { keyDraft = (e.target as HTMLInputElement).value; },
        onkeydown: (e: KeyboardEvent) => { if (e.key === "Enter") save(); },
      }),
      h("button", { type: "button", class: "ghost small-btn", disabled: busy === "key", onclick: save },
        busy === "key" ? "Checking…" : "Check and save"),
      link("How to make a key ↗", KEY_HELP_URL, "su-link")),
    h("div", { class: "su-hint" }, "In Linear: Settings → Account → Security & Access. TodoHub keeps the key in your Mac's Keychain."),
  ];
}

function teamBody(): (Node | string)[] {
  if (s.linear.state !== "ok") return [];
  return [h("div", { class: "su-field" }, h("select", {
    class: "set-select", "aria-label": "Your team", disabled: busy === "team",
    onchange: (e: Event) => {
      const key = (e.target as HTMLSelectElement).value;
      void act("team", async () => { settings = await api.setLinear({ team_key: key }); s.team_key = key; });
    },
  }, s.team_key ? "" : h("option", { value: "", selected: true, disabled: true }, "Pick a team"),
  ...teams.map((t) => h("option", { value: t.key, selected: t.key === s.team_key }, `${t.name} (${t.key})`)))),
  h("div", { class: "su-hint" }, imported || "Did a teammate send you a preset? It has the team, the schedule and the prompts. ",
    imported ? " " : "",
    imported ? h("button", { type: "button", class: "link-btn", disabled: !!busy,
      onclick: () => void act("preset", async () => { await api.undoPreset(); imported = ""; await reload(); }) }, "Undo")
      : h("button", { type: "button", class: "link-btn", disabled: !!busy, "data-focus": "import-preset",
        onclick: () => importPreset((done) => void act("preset", async () => { imported = done; await reload(); })) }, busy === "preset" ? "Importing…" : "Import a preset…"))];
}

function agentBody(): (Node | string)[] {
  const provider = settings.agent.provider;
  const toggle = h("div", { class: "su-field", role: "group", "aria-label": "Sweep agent" },
    ...([["claude", "Claude Code"], ["antigravity", "Antigravity"]] as const).map(([key, label]) => h("button", {
      type: "button",
      class: `ghost small-btn su-agent-btn${provider === key ? " on" : ""}`,
      "aria-pressed": String(provider === key),
      "data-focus": `su-agent-${key}`,
      disabled: !!busy,
      onclick: () => {
        if (provider === key) return;
        void act("agent", async () => { settings = await api.setAgent({ provider: key }); s = await api.setup(); }, `[data-focus="su-agent-${key}"]`);
      },
    }, label)));
  const again = h("button", { type: "button", class: "link-btn", disabled: !!busy,
    onclick: () => void act("check", reload) }, busy === "check" ? "Checking…" : "Check again");
  if (provider === "antigravity") {
    const agy = s.antigravity;
    if (agy?.ready) return [toggle, h("div", { class: "su-hint" }, agy.path ?? "")];
    if (agy?.installed) return [
      toggle,
      h("div", { class: "su-field" },
        h("button", { type: "button", class: "ghost small-btn", disabled: !!busy,
          onclick: () => void act("login", async () => { await api.agyLogin(); }) }, "Sign in…"),
        again),
      h("div", { class: "su-hint" },
        "Sign in opens Terminal with ", h("code", {}, "agy login"), ". Sign in with your Google account, close Terminal, then click Check again."),
    ];
    return [
      toggle,
      h("div", { class: "su-field" }, again),
      h("div", { class: "su-hint" },
        "Install the Antigravity CLI (", h("code", {}, "agy"), ") and sign in, then click Check again. Or set ",
        h("code", {}, "agy_path"), " in ", h("code", {}, "config.toml"), "."),
    ];
  }
  const cc = s.claude_code;
  if (cc.path && cc.signed_in) return [toggle, h("div", { class: "su-hint" }, cc.path)];
  if (!cc.path) return [
    toggle,
    h("div", { class: "su-field" }, link("How to install Claude Code ↗", CLAUDE_CODE_URL, "su-link"), again),
    h("div", { class: "su-hint" }, "Install it and sign in, then click Check again."),
    h("div", { class: "su-hint" },
      "Installed with nvm or another version manager? Set ", h("code", {}, "claude_path"), " in ",
      h("code", {}, "config.toml"), " to the full path that ", h("code", {}, "which claude"), " prints in Terminal."),
  ];
  return [
    toggle,
    h("div", { class: "su-field" }, h("button", { type: "button", class: "ghost small-btn", disabled: !!busy,
      onclick: () => void act("login", async () => { await api.claudeLogin(); }) }, "Sign in…"), again),
    h("div", { class: "su-hint" },
      "Sign in opens Terminal with Claude Code's sign-in. Sign in with your work account, close Terminal, then click Check again."),
  ];
}

function icon(mark: Mark): SVGElement {
  const circle = (style: string, r = 10, extra: Record<string, string | number> = {}) =>
    svg("circle", { cx: 11, cy: 11, r, style, ...extra });
  const line = (d: string, color: string, width: number) => svg("path", {
    d, fill: "none", style: `stroke:${color}`, "stroke-width": width, "stroke-linecap": "round", "stroke-linejoin": "round" });
  const ring = (color: string, extra: Record<string, string | number> = {}) =>
    circle(`fill:none;stroke:${color}`, 9.25, { "stroke-width": 1.5, ...extra });
  const parts: Record<Mark, () => SVGElement[]> = {
    ok: () => [circle("fill:var(--good)"), line("M6.5 11.3l3 3 6-6.3", "var(--surface)", 2)],
    todo: () => [ring("var(--muted)")],
    off: () => [ring("var(--muted)", { opacity: 0.5 })],
    later: () => [ring("var(--muted)", { "stroke-dasharray": "2.4 2.6" })],
    fix: () => [circle("fill:var(--warn-bg);stroke:var(--warn-ink)"), line("M11 6.2v6", "var(--warn-ink)", 2),
      circle("fill:var(--warn-ink)", 1.2, { cy: 15.6 })],
    bad: () => [circle("fill:var(--bad-bg);stroke:var(--bad)"), line("M7.6 7.6l6.8 6.8M14.4 7.6l-6.8 6.8", "var(--bad)", 1.8)],
  };
  return svg("svg", { viewBox: "0 0 22 22", class: "su-ico", "aria-hidden": "true" }, ...parts[mark]());
}

function render() {
  const list = steps();
  const order: (StepId | "ready")[] = [...list.map((x) => x.id), "ready"];
  if (!order.includes(cur)) cur = "ready";
  const i = order.indexOf(cur);
  const needed = list.filter((x) => x.need);
  const ready = needed.every((x) => x.mark === "ok");
  const go = (to: StepId | "ready") => { cur = to; error = ""; focusHead = true; render(); };
  const railItem = (id: StepId | "ready", mark: Mark, label: string, optional: boolean) => h("button", {
    type: "button", class: id === cur ? "on" : "", "aria-current": id === cur ? "step" : null, onclick: () => go(id),
  }, icon(mark), label, optional ? h("span", { class: "su-opt" }, "optional") : "");
  const rail = h("nav", { class: "su-rail", "aria-label": "Setup steps" },
    ...list.map((x) => railItem(x.id, x.mark, x.short, !x.need)), railItem("ready", ready ? "ok" : "off", "Ready", false));
  const x = list.find((y) => y.id === cur);
  const back = i ? h("button", { type: "button", class: "ghost", onclick: () => go(order[i - 1]) }, "Back") : "";
  const pane: Node[] = x ? [
    h("h2", { tabindex: -1 }, x.name),
    h("p", { class: "su-why" }, x.why),
    h("div", { class: `su-status ${x.mark}`, role: "status" }, icon(x.mark), h("span", {}, x.status)),
    h("div", { class: "su-body" }, ...x.body(), error ? h("div", { class: "su-error", role: "alert" }, error) : ""),
    h("div", { class: "su-nav" }, h("span", { class: "su-count" }, `Step ${i + 1} of ${list.length}`),
      h("span", {}, back,
        !x.need && x.mark !== "ok" ? h("button", { type: "button", class: "link-btn", onclick: () => go(order[i + 1]) }, "Skip for now") : "",
        h("button", {
          type: "button", class: "primary", disabled: x.need && x.mark !== "ok",
          title: x.need && x.mark !== "ok" ? "Finish this step first" : null, onclick: () => go(order[i + 1]),
        }, "Continue"))),
  ] : [
    h("h2", { tabindex: -1 }, ready ? "TodoHub is ready" : "Not ready yet"),
    h("p", { class: "su-why" }, ready ? "You can change your team and the schedule later in Settings."
      : "Finish the needed steps first: the Linear key, your team and a sweep agent."),
    h("div", { class: "su-list" }, ...list.map((y) => h("div", { class: "su-row" }, icon(y.mark), h("b", {}, y.name), h("span", {}, y.status)))),
    h("div", { class: "su-nav" },
      h("span", { class: "su-count" }, `${needed.filter((y) => y.mark === "ok").length} of ${needed.length} needed steps done`),
      h("span", {}, back, h("button", { type: "button", class: "primary", disabled: !ready, onclick: () => location.reload() }, "Open TodoHub"))),
  ];
  root.replaceChildren(h("div", { class: "su-page" },
    h("div", { class: "su-top" }, h("img", { src: "logo.svg", alt: "" }),
      h("div", {}, h("h1", {}, "Set up TodoHub"), h("p", {}, "About 5 minutes. TodoHub only reads your sources: it never sends a message. ", reportButton()))),
    h("div", { class: "su-wiz" }, rail, h("section", { class: "su-pane", "aria-label": x?.name ?? "Ready" }, ...pane))));
  const focus = (focusTarget ? root.querySelector<HTMLElement>(focusTarget) : null)
    ?? root.querySelector<HTMLElement>("[data-autofocus]")
    ?? (focusHead ? root.querySelector<HTMLElement>(".su-pane h2") : null);
  focusHead = false;
  focusTarget = null;
  focus?.focus();
}
