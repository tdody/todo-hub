// The first-run setup (layout A): the steps in a rail, one step in the pane. It shows when needsSetup (api.ts) says so;
// Open TodoHub waits for the Linear key, your team and a sweep agent. Nothing here sends a message.
import { api, ApiError, startDemo } from "./api";
import type { AgentSourceStatus, AppSettings, SettingsSource, SetupState, Sides, Team } from "./api";
import { h, link, listWords, svg } from "./dom";
import { hourLabel } from "./locale";
import { importPreset } from "./preset";
import { reportButton } from "./report";
import { badge, clientTargets, CONNECTORS_URL } from "./settings";
import { planTour } from "./tour";
import { KEYCHAIN_NOTE } from "./update";

type StepId = "key" | "team" | "you" | "agent" | "sources" | "desktop" | "gh" | "repos" | "schedule";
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
  save?: () => Promise<void>;     // saves the text typed in the step; Continue, Back and the rail call it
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
const drafts: { about?: string; groups?: string; repo?: string } = {};   // typed, not saved yet; a redraw keeps them
let imported = "";        // what the last preset import said, with Undo beside it
let opens: Record<string, AgentSourceStatus> | null = null;   // whether the sweep agent can open each source; null before the check
let checking = false;
let checkError = "";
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
  forgetCheck();
  [s, settings] = await Promise.all([api.setup(), api.settings()]);
  if (s.linear.state === "ok" && !teams.length) teams = await api.teams();
}

function forgetCheck() {
  opens = null;
  checkError = "";
}

/** Ask the sweep agent which sources it can open. A few seconds with Claude Code, so the step stays usable. */
async function checkSources() {
  const provider = settings.agent.provider;
  checking = true;
  checkError = "";
  const [found, failed] = await api.setupSources().then((r) => [r, ""] as const, (e) => [null, message(e)] as const);
  checking = false;
  if (provider === settings.agent.provider) [opens, checkError] = [found, failed];
  if (cur !== "sources" && cur !== "ready") return;      // a redraw would move the caret of a field in another step
  const at = (document.activeElement as HTMLElement | null)?.dataset.focus;
  if (at) focusTarget = `[data-focus="${at}"]`;
  else focusHead = true;
  render();
}

function agentName(): string {
  return settings.agent.provider === "antigravity" ? "Antigravity" : "Claude Code";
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
      id: "you", name: "You", short: "You", need: false, mark: settings.about_me ? "ok" : "later",
      why: "The sweep looks for your tasks, and the app shows the parts that fit your work.",
      status: `${linearOk ? `${s.linear.viewer_name}, from your Linear account. ` : ""}${sidesText()}`,
      body: youBody, save: saveYou,
    },
    {
      id: "agent", name: "Sweep agent", short: "Sweep agent", need: true, mark: agentMark(),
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
      id: "sources", name: "Sources", short: "Sources", need: false,
      mark: !sourcesOn().length || closed().length ? "fix" : unchecked() ? "later" : "ok",
      why: `What the sweep reads to find your tasks. TodoHub asks ${agentName()} which of them it can open, and reads no message.`,
      status: sourcesText(),
      body: sourcesBody,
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
      h("div", { class: "su-hint" }, "If you write no code, turn off Dev tools in the You step, and this step goes away.")],
  });
  if (settings.sides.dev_tools) list.push({
    id: "repos", name: "Repos", short: "Repos", need: false, mark: settings.start.repos.length ? "ok" : "later",
    why: "Start in Claude Code and Start in Cursor work in a new worktree next to a repo that you list here.",
    status: settings.start.repos.length ? `${settings.start.repos.length} ${settings.start.repos.length > 1 ? "repos" : "repo"} in the list.` : "No repo yet. Only the coding agents need one.",
    body: reposBody, save: saveRepo,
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
    h("div", { class: "su-hint" }, `After an update, ${KEYCHAIN_NOTE}`),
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

function agentMark(): Mark {
  const { claude_code: cc, antigravity: agy } = s;
  if (settings.agent.provider === "antigravity") return agy?.ready ? "ok" : agy?.installed ? "fix" : "todo";
  return !cc.path ? "todo" : cc.signed_in ? "ok" : "fix";
}

function sidesText(): string {
  const on = [settings.sides.client_side ? "Client" : "", settings.sides.dev_tools ? "Dev tools" : ""].filter(Boolean);
  return on.length ? `${listWords(on)} ${on.length > 1 ? "are" : "is"} on.` : "Client and Dev tools are off.";
}

/** A text field whose text the step saves when you leave it. ↵ continues, as in a form. */
function textRow(key: keyof typeof drafts, label: string, saved: string, placeholder: string, hint: string, cls = ""): HTMLElement {
  return h("label", { class: "su-text" }, h("b", {}, label),
    h("input", { type: "text", class: `set-input ${cls}`, value: drafts[key] ?? saved, placeholder, disabled: busy === "save", "data-focus": `su-${key}`,
      oninput: (e: Event) => { drafts[key] = (e.target as HTMLInputElement).value; },
      onkeydown: (e: KeyboardEvent) => {
        // keyCode 229: WebKit's Enter that commits an IME composition, with isComposing false.
        if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); root.querySelector<HTMLElement>(".su-nav .primary")?.click(); }
      } }),
    h("span", { class: "su-hint" }, hint));
}

function youBody(): (Node | string)[] {
  const sides = settings.sides;
  const setSides = (change: Partial<Sides>, focus: string) =>
    void act("sides", async () => { settings = await api.setSides(change); if ("dev_tools" in change) s = await api.setup(); }, `[data-focus="${focus}"]`);
  const side = (key: "client_side" | "dev_tools", label: string, sub: string) => h("label", { class: "set-side" },
    h("input", { type: "checkbox", class: "set-check", checked: sides[key], disabled: !!busy, "data-focus": `su-${key}`,
      onchange: () => setSides({ [key]: !sides[key] }, `su-${key}`) }),
    h("span", {}, h("b", {}, label), h("span", { class: "su-hint" }, ` · ${sub}`)));
  return [
    h("div", { role: "group", "aria-label": "Your work" },
      side("client_side", "Client", "you do work for clients: a Client tab, and a card before each client meeting"),
      sides.client_side ? h("div", { class: "set-row-inline set-target" }, h("span", { class: "su-hint" }, "Client target"),
        h("select", { class: "set-select", "aria-label": "Client target", disabled: !!busy, "data-focus": "su-target",
          onchange: (e: Event) => setSides({ client_target: Number((e.target as HTMLSelectElement).value) }, "su-target") },
        ...clientTargets(sides.client_target).map(([v, text]) => h("option", { value: v, selected: v === sides.client_target }, text)))) : "",
      side("dev_tools", "Dev tools", "you write code: your pull requests, review cards, and coding agents that start on an issue")),
    textRow("about", "About you", settings.about_me, "an account manager for retail clients", "What you do, in a few words. Each run starts with it."),
    textRow("groups", "Slack groups", settings.slack_groups.join(", "), "@data-team, @analytics",
      "The Slack user groups that include you: the sweep reads what is sent to them. Leave out rotation groups such as on-call."),
  ];
}

async function saveYou() {
  if (drafts.about !== undefined && drafts.about !== settings.about_me) settings = await api.setAboutMe(drafts.about);
  delete drafts.about;
  if (drafts.groups !== undefined && drafts.groups !== settings.slack_groups.join(", ")) settings = await api.setSlackGroups(drafts.groups);
  delete drafts.groups;
}

function sourcesOn(): SettingsSource[] {
  return settings.sources.filter((x) => x.state === "on");
}

/** The sources that are on and that the sweep agent cannot open. */
function closed(): SettingsSource[] {
  return sourcesOn().filter((x) => opens?.[x.key]?.ready === false);
}

/** No answer yet, for a source that the agent opens. TodoHub reads Linear and GitHub itself. */
function unchecked(): boolean {
  return !opens && sourcesOn().some((x) => x.key !== "linear" && x.key !== "github");
}

function sourcesText(): string {
  const names = (list: SettingsSource[]) => listWords(list.map((x) => x.name));
  if (!sourcesOn().length) return "No source is on, so the sweep has nothing to read.";
  const shut = closed(), open = sourcesOn().filter((x) => !shut.includes(x));
  const reads = open.length ? `The sweep reads ${names(open)}.` : "";
  const more = shut.length ? `It cannot open ${names(shut)} yet.`
    : !unchecked() ? ""
    : checking ? `Checking what ${agentName()} can open…`
    : checkError ? `The check did not work: ${checkError}`
    : agentMark() !== "ok" ? "The check needs the Sweep agent step first." : "";
  return `${reads} ${more}`.trim();
}

function sourcesBody(): (Node | string)[] {
  const connect = closed().filter((x) => x.via.includes("claude.ai") && !opens![x.key].detail).map((x) => x.name);
  const account = s.claude_code.email ? ` as ${s.claude_code.email}` : "";
  const state = (x: SettingsSource) => {
    const found = x.state === "on" ? opens?.[x.key] : undefined;
    return found ? h("span", { class: `su-open${found.ready ? "" : " no"}` },
      found.ready ? "connected" : found.detail ? "not ready" : "not connected") : "";
  };
  const reads = (x: SettingsSource) => (x.state === "on" && opens?.[x.key]?.detail) || x.reads;
  return [
    h("div", { role: "group", "aria-label": "Sources" }, ...settings.sources.map((x) => h("label", { class: "set-side su-src" },
      h("input", { type: "checkbox", class: "set-check", checked: x.state === "on", disabled: !!busy, "data-focus": `su-src-${x.key}`,
        onchange: () => void act("source", async () => { settings = await api.setSource(x.key, x.state === "on" ? "removed" : "on"); },
          `[data-focus="su-src-${x.key}"]`) }),
      badge(x), h("span", {}, h("b", {}, x.name), h("span", { class: "su-hint" }, ` · ${reads(x)}`)), state(x)))),
    h("div", { class: "su-hint" },
      connect.length ? `Connect ${listWords(connect)} in claude.ai${account}, then click Check again. ` : "",
      "Untick what you do not use. You can add it again in Settings → Sources."),
    agentMark() === "ok" ? h("div", { class: "su-field" },
      connect.length ? link("Manage connectors in claude.ai ↗", CONNECTORS_URL, "su-link") : "",
      h("button", { type: "button", class: "link-btn", "aria-disabled": String(checking), "data-focus": "su-check",
        onclick: () => { if (checking) return; forgetCheck(); focusTarget = '[data-focus="su-check"]'; render(); } }, checking ? "Checking…" : "Check again")) : "",
  ];
}

function reposBody(): (Node | string)[] {
  return [
    settings.start.repos.length ? h("div", { class: "set-repo-list" }, ...settings.start.repos.map((r) => h("div", { class: "set-repo" },
      h("span", { class: "set-repo-path" }, r.label),
      h("button", { type: "button", class: "link-btn danger-link", disabled: !!busy, "aria-label": `Remove ${r.label}`,
        onclick: () => void act("repo", async () => { settings = await api.removeRepo(r.repo); }, '[data-focus="su-repo"]') }, "Remove")))) : "",
    textRow("repo", "Path to a repo", "", "~/code/api", "A folder on this Mac that git tracks. Continue adds it.", "su-path"),
    h("div", { class: "su-field" }, h("button", { type: "button", class: "ghost small-btn", disabled: !!busy,
      onclick: () => { if (drafts.repo?.trim()) void act("repo", saveRepo, '[data-focus="su-repo"]'); } }, busy === "repo" ? "Adding…" : "Add")),
  ];
}

async function saveRepo() {
  if (drafts.repo?.trim()) settings = await api.addRepo(drafts.repo.trim());
  delete drafts.repo;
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
        void act("agent", async () => { settings = await api.setAgent({ provider: key }); forgetCheck(); s = await api.setup(); }, `[data-focus="su-agent-${key}"]`);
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
    h("div", { class: "su-field" }, h("button", { type: "button", class: "ghost small-btn", disabled: !!busy,
      onclick: () => void act("login", async () => { await api.claudeInstall(); }) }, "Install Claude Code…"), again,
      link("Other ways to install ↗", CLAUDE_CODE_URL, "su-link")),
    h("div", { class: "su-hint" },
      "Install opens Terminal with Anthropic's installer, ", h("code", {}, "curl -fsSL https://claude.ai/install.sh | bash"),
      ". It can show nothing for a few minutes. Then sign in with your work account, close Terminal, and click Check again."),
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
  if (cur === "sources" && agentMark() === "ok" && unchecked() && !checking && !checkError) void checkSources();
  const list = steps();
  const order: (StepId | "ready")[] = [...list.map((x) => x.id), "ready"];
  if (!order.includes(cur)) cur = "ready";
  const i = order.indexOf(cur);
  const needed = list.filter((x) => x.need);
  const ready = needed.every((x) => x.mark === "ok");
  const go = (to: StepId | "ready") => { cur = to; error = ""; focusHead = true; render(); };
  const leave = (to: StepId | "ready") => {
    const save = list.find((y) => y.id === cur)?.save;
    if (save && Object.keys(drafts).length) void act("save", async () => { await save(); cur = to; });
    else go(to);
  };
  const railItem = (id: StepId | "ready", mark: Mark, label: string, optional: boolean) => h("button", {
    type: "button", class: id === cur ? "on" : "", "aria-current": id === cur ? "step" : null, onclick: () => leave(id),
  }, icon(mark), label, optional ? h("span", { class: "su-opt" }, "optional") : "");
  const rail = h("nav", { class: "su-rail", "aria-label": "Setup steps" },
    ...list.map((x) => railItem(x.id, x.mark, x.short, !x.need)), railItem("ready", ready ? "ok" : "off", "Ready", false));
  const x = list.find((y) => y.id === cur);
  const back = i ? h("button", { type: "button", class: "ghost", onclick: () => leave(order[i - 1]) }, "Back") : "";
  const problem = error ? h("div", { class: "su-error", role: "alert" }, error) : "";
  const pane: (Node | string)[] = x ? [
    h("h2", { tabindex: -1 }, x.name),
    h("p", { class: "su-why" }, x.why),
    h("div", { class: `su-status ${x.mark}`, role: "status" }, icon(x.mark), h("span", {}, x.status)),
    h("div", { class: "su-body" }, ...x.body(), problem),
    h("div", { class: "su-nav" }, h("span", { class: "su-count" }, `Step ${i + 1} of ${list.length}`),
      h("span", {}, back,
        !x.need && x.mark !== "ok" ? h("button", { type: "button", class: "link-btn", onclick: () => go(order[i + 1]) }, "Skip for now") : "",
        h("button", {
          type: "button", class: "primary", disabled: x.need && x.mark !== "ok", "data-focus": "su-next",
          title: x.need && x.mark !== "ok" ? "Finish this step first" : null, onclick: () => leave(order[i + 1]),
        }, busy === "save" ? "Saving…" : "Continue"))),
  ] : [
    h("h2", { tabindex: -1 }, ready ? "TodoHub is ready" : "Not ready yet"),
    h("p", { class: "su-why" }, ready ? "You can change all of this later in Settings."
      : "Finish the needed steps first: the Linear key, your team and a sweep agent."),
    problem,
    h("div", { class: "su-list" }, ...list.map((y) => h("div", { class: "su-row" }, icon(y.mark), h("b", {}, y.name), h("span", {}, y.status)))),
    h("div", { class: "su-nav" },
      h("span", { class: "su-count" }, `${needed.filter((y) => y.mark === "ok").length} of ${needed.length} needed steps done`),
      h("span", {}, back, h("button", { type: "button", class: "primary", disabled: !ready, onclick: () => { planTour(); location.reload(); } }, "Open TodoHub"))),
  ];
  root.replaceChildren(h("div", { class: "su-page" },
    h("div", { class: "su-top" }, h("img", { src: "logo.svg", alt: "" }),
      h("div", {}, h("h1", {}, "Set up TodoHub"), h("p", {}, "About 5 minutes. TodoHub only reads your sources: it never sends a message. ", reportButton()),
        h("p", {}, "Want to look first? ", h("button", { type: "button", class: "link-btn", "data-focus": "su-demo", disabled: !!busy,
          onclick: () => void act("demo", startDemo, '[data-focus="su-demo"]') }, busy === "demo" ? "Starting…" : "Try with demo data")))),
    h("div", { class: "su-wiz" }, rail, h("section", { class: "su-pane", "aria-label": x?.name ?? "Ready" }, ...pane))));
  const focus = (focusTarget ? root.querySelector<HTMLElement>(focusTarget) : null)
    ?? root.querySelector<HTMLElement>("[data-autofocus]")
    ?? (focusHead ? root.querySelector<HTMLElement>(".su-pane h2") : null);
  focusHead = false;
  focusTarget = null;
  focus?.focus();
}
