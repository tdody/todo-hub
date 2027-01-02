// The Settings page: the style TodoHub opens with, the sources the sweep reads (add, pause,
// remove, check now), when the sweep runs on its own, the agent tools that are on, and their repos and prompts.
// Choices are saved by the backend in settings.json in the TodoHub folder and apply at once; nothing
// here can send anything.
import { api, ApiError, isOff } from "./api";
import type { AgentModelOption, AgentOption, AgentProvider, AgentStatus, AppSettings, DayOff, Initiative, LinearSettings, Meta, NotificationMode, NotificationSettings, Schedule, SettingsSource, Sides, Source, SourcePrompt, SourceState, Team, WorkdaySettings } from "./api";
import { CATEGORIES, CATEGORY_NAME } from "./avatars";
import type { Category } from "./avatars";
import { clockText, daylightLocation, setDaylightLocation, sunTimes } from "./daylight";
import { h, link, listWords, modal, pageHead, svg } from "./dom";
import { localToday } from "./issues";
import { clock, hourLabel, num, usd } from "./locale";
import { agentTools, isDesktopTool } from "./start";
import { exportPreset, importPreset } from "./preset";
import { reportButton } from "./report";
import { lockIcon, membersText } from "./teams";
import { applyTheme, currentTheme, setTheme, themeIcon } from "./theme";
import type { ThemeChoice } from "./theme";
import type { UsageEvent } from "./usage";
import { checkForUpdate, RELEASES_URL, update, updatesOn } from "./update";
import { DEFAULT_WORKDAY, formatDuration, formatHM, parseHM } from "./workday";

export interface SettingsCtx {
  rerender: () => void;              // this page
  themeChanged: () => void;          // the sidebar's theme button
  logosChanged: () => void;          // client logo web lookup turned on: drop null cache and fetch again
  runNow: (source?: Source) => void;
  running: () => boolean;
  toast: (message: string) => void;
  offerUndo: (message: string, done: string, run: () => Promise<void>) => void;
  meta: () => Meta | null;
  metaChanged: () => Promise<void>;  // the sides, the teams or the repos changed: reread the meta, the issues and the caches
  weeklyCapChanged: () => void;      // the sidebar's "Sweeps paused" and the Insights cost tile read it again
  fail: (e: unknown) => void;
  when: (iso: string | null) => string;   // "10:02", "Fri 9:14"
}

let data: AppSettings | null = null;
let loadError = "";
let loading: Promise<void> | null = null;
let section = "you";
let busy = "";                       // the control waiting on the backend

/** Fetch the settings (on startup, so the sidebar knows the schedule, and on opening the page). */
export function loadSettings(): Promise<void> {
  loading ??= api.settings()
    .then((s) => { data = s; loadError = ""; })
    .catch((e) => { loadError = e instanceof ApiError ? e.message : String(e); })
    .finally(() => { loading = null; });
  return loading;
}

/** The sweep's schedule, once loaded: for "next 12pm" in the sidebar. */
export function currentSchedule(): Schedule | null {
  return data?.schedule ?? null;
}

/** ``day`` is in Settings → Schedule → Days off. */
export const isDayOff = (day: string) => !!data?.schedule.days_off.some((o) => o.start <= day && day <= o.end);

/** Add the days off that Today suggests, or refuse them for good. */
export async function answerDaysOff(o: DayOff, add: boolean) {
  data = await api.answerDaysOff(o, add);
}

/** Monday to Friday, and not a day off. */
export const isWorkday = (day: string) => ![0, 6].includes(new Date(day + "T12:00:00").getDay()) && !isDayOff(day);

/** Settings → Schedule → Working hours and lunch, once loaded; until then the defaults. */
export function currentWorkday(): WorkdaySettings {
  return data?.workday ?? DEFAULT_WORKDAY;
}

/** Settings → You → Your work, once loaded; until then both sides are on, Hours and Weekly check-in are off and there is no target. */
export function currentSides(): Sides {
  return data?.sides ?? { client_side: true, dev_tools: true, hours: false, weekly_checkin: false, missions_initiative: "", client_target: 0 };
}

/** Settings → Notifications, once loaded; null before the first load so muted users are not notified at launch. */
export function currentNotifications(): NotificationSettings | null {
  return data?.notifications ?? null;
}

/** Settings → Linear, once loaded; until then the defaults. */
export function linearChoices(): LinearSettings {
  return data?.linear ?? { team_key: "", other_team_keys: [], quote_excerpt: true, due_today: true, todo_state: "Todo",
    waiting_state: "Pending", done_state: "Done", followup_days: 3, default_priority: 4, label_types: {} };
}

let teams: Team[] | null = null;     // Settings → Linear's lists, read from Linear when the card first shows
let teamsError = "";
let teamsLoading = false;

function loadTeams(ctx: SettingsCtx) {
  teamsLoading = true;
  teamsError = "";
  api.teams()
    .then((t) => { teams = t; })
    .catch((e) => { teamsError = e instanceof ApiError ? e.message : String(e); })
    .finally(() => { teamsLoading = false; ctx.rerender(); });
}

let initiatives: Initiative[] | null = null;
let initiativesError = "";
let initiativesLoading = false;

function loadInitiatives(ctx: SettingsCtx, manual = false) {
  if (initiativesLoading) return;
  initiativesLoading = true;
  initiativesError = "";
  if (manual) ctx.rerender();
  api.initiatives()
    .then((list) => { initiatives = list; })
    .catch((e) => { initiativesError = e instanceof ApiError ? e.message : String(e); })
    .finally(() => { initiativesLoading = false; ctx.rerender(); });
}

let agentStatuses: Record<AgentProvider, AgentStatus> | null = null;
let agentStatusLoading = false;
let agentStatusError = "";
let agentStatusSeq = 0;

function loadAgentStatus(ctx: SettingsCtx, recheck = false) {
  const seq = ++agentStatusSeq;
  agentStatusLoading = true;
  agentStatusError = "";
  if (recheck) ctx.rerender();
  api.agentStatus(recheck)
    .then((res) => {
      if (seq !== agentStatusSeq) return;
      agentStatuses = res.statuses;
      if (recheck) ctx.toast("Agent status updated");
    })
    .catch((e) => {
      if (seq !== agentStatusSeq) return;
      agentStatusError = e instanceof ApiError ? e.message : String(e);
      if (recheck) ctx.fail(e);
    })
    .finally(() => {
      if (seq !== agentStatusSeq) return;
      agentStatusLoading = false;
      ctx.rerender();
    });
}

/** The active sweep agent's short display name ("Claude" or "Antigravity"). */
export function activeAgentName(): string {
  return data?.agent.short_name ?? "Claude";
}

/** A Settings select that saves through ``key``: it is disabled while that save runs (or when ``disabled`` is set). */
function setSelect(key: string, label: string, value: string | number, options: [string | number, string][],
                   onPick: (v: string) => void, disabled = false): HTMLElement {
  return h("select", { class: "set-select", "aria-label": label, disabled: busy === key || disabled, "data-focus": `select-${key}-${label}`,
    onchange: (e: Event) => onPick((e.target as HTMLSelectElement).value) },
    ...options.map(([v, text]) => h("option", { value: String(v), selected: String(v) === String(value) }, text)));
}

export const CONNECTORS_URL = "https://claude.ai/settings/connectors";

/** The section of a saved setting, by its ``save`` key. */
function sectionEvent(key: string): UsageEvent {
  if (/^(sides|about-me|slack-groups)$/.test(key)) return "settings_you";
  if (/^(client-logos|daylight)$/.test(key)) return "settings_appearance";
  if (/^agent/.test(key)) return "settings_agent";
  if (/^(linear|prompt-team)$/.test(key)) return "settings_linear";
  if (/^(schedule|days-off|workday|weekly-cap|install)$/.test(key)) return "settings_schedule";
  if (key === "notifications") return "settings_notifications";
  if (key === "periscope-url") return "settings_tools";
  if (/^(repo-|session-comment$|prompt-(code|review|chat)$)/.test(key)) return "settings_start";
  return "settings_sources";       // src-…, meeting-prep, and the prompt of a source or of every source
}

async function save(key: string, ctx: SettingsCtx, call: () => Promise<AppSettings>, done?: string) {
  busy = key;
  ctx.rerender();
  try {
    data = await call();
    api.count(sectionEvent(key));
    if (done) ctx.toast(done);
  } catch (e) {
    ctx.fail(e);
    await loadSettings();          // show what was saved, whatever failed after
  } finally {
    busy = "";
    ctx.rerender();
  }
}

/** The page's sections, in order: the id and the name. */
export const SETTINGS_SECTIONS = [["you", "You"], ["appearance", "Appearance"], ["agent", "Sweep agent"], ["sources", "Sources"],
  ["linear", "Linear"], ["schedule", "Schedule"], ["notifications", "Notifications"], ["tools", "Agent tools"],
  ["start", "Repos and prompts"], ["updates", "Updates"], ["preset", "Team preset"]] as const;
type SectionId = (typeof SETTINGS_SECTIONS)[number][0];

export function settingsView(ctx: SettingsCtx): HTMLElement {
  if (!data && !loading && !loadError) void loadSettings().then(ctx.rerender);
  const head = pageHead("Settings", { sub: "Saved as you change them. Nothing here can send anything." });
  if (!data) {
    return h("div", { class: "settings" }, head,
      loadError ? h("div", { class: "banner error", role: "alert" },
        `Couldn't load the settings: ${loadError} `,
        h("button", {
          type: "button", class: "link-btn", style: "color:inherit;text-decoration:underline;margin-left:6px",
          onclick: () => void loadSettings().then(ctx.rerender),
        }, "Try again"))
        : h("p", { class: "muted" }, "Loading…"));
  }
  const build: Record<SectionId, () => HTMLElement> = {
    you: () => youSection(ctx), appearance: () => appearance(ctx), agent: () => agentSection(ctx), sources: () => sources(data!, ctx),
    linear: () => linearSection(ctx), schedule: () => scheduleSection(data!.schedule, ctx), notifications: () => notificationsSection(ctx),
    tools: () => toolsSection(ctx), start: () => startSection(ctx), updates: () => updatesSection(ctx),
    preset: () => presetSection(ctx),
  };
  const toc = h("nav", { class: "set-toc", "aria-label": "Settings sections" },
    ...SETTINGS_SECTIONS.map(([id, label]) => h("button", {
      type: "button", class: section === id ? "on" : "", "data-section": id, "data-focus": `section-${id}`,
      "aria-current": section === id ? "location" : null,
      onclick: () => scrollToSection(id),
    }, sectionIcon(id), label)));
  return h("div", { class: "settings" }, head,
    h("div", { class: "set-wrap" }, toc,
      h("div", { class: "set-body" }, ...SETTINGS_SECTIONS.map(([id]) => build[id]()))));
}

function sectionIcon(id: string): Node {
  if (id === "appearance") return themeIcon("system");     // not the sun: that's Today
  if (id === "notifications") {
    return svg("svg", {
      viewBox: "0 0 16 16", width: 14, height: 14, fill: "none", stroke: "currentColor",
      "stroke-width": 1.5, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
    },
    svg("path", { d: "M12 6a4 4 0 0 0-8 0c0 4-1.5 5-2 5.5h12c-.5-.5-2-1.5-2-5.5" }),
    svg("path", { d: "M6.5 13.5a1.5 1.5 0 0 0 3 0" }));
  }
  return h("span", { class: "set-ico", "aria-hidden": "true" },
    id === "you" ? "☺" : id === "agent" ? "✦" : id === "sources" ? "⇄" : id === "linear" ? "▦" : id === "tools" ? "↗" : id === "start" ? "✎" : id === "updates" ? "↑" : id === "preset" ? "⧉" : "◷");
}

function card(id: string, title: string, hint: string, right: Node | "", ...body: (Node | string)[]): HTMLElement {
  return h("section", { class: "set-card", id: `set-${id}` },
    h("div", { class: "set-card-head" },
      h("div", {}, h("h2", { tabindex: "-1", "data-focus": `section-head-${id}` }, sectionIcon(id), title),
        h("p", { class: "set-hint" }, hint)), right),
    ...body);
}

// ---- you ----------------------------------------------------------------------------------------
const textDrafts: Record<string, string> = {};    // a text field as typed, until it is saved

/** One line of text, saved with ↵ or Save. */
function textField(ctx: SettingsCtx, key: string, label: string, sub: Node, value: string, placeholder: string,
                   send: (text: string) => Promise<AppSettings>): HTMLElement {
  const submit = () => void save(key, ctx, async () => {
    const saved = await send(box.value);
    delete textDrafts[key];
    return saved;
  }, `${label} saved`);
  const box = h("input", {
    type: "text", class: "set-input set-about", value: textDrafts[key] ?? value, "aria-label": label, "data-edit": key,
    placeholder, readOnly: busy === key,
    oninput: () => { textDrafts[key] = box.value; },
    onkeydown: (e: KeyboardEvent) => {
      // keyCode 229: WebKit's Enter that commits an IME composition, with isComposing false.
      if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); submit(); }
    },
  });
  return h("div", { class: "set-start-part" },
    h("div", { class: "set-label" }, label),
    sub,
    h("div", { class: "set-row-inline" }, box, h("button", {
      type: "button", class: "ghost small-btn", disabled: busy === key, "aria-label": `Save ${label}`, onclick: submit,
      "data-focus": `save-${key}`,
    }, busy === key ? "Saving…" : "Save")));
}

/** The choices of Client target; a config.toml target joins them. */
export function clientTargets(current: number): [number, string][] {
  return [[0, "No target"], ...[...new Set([25, 33, 40, 50, 60, 67, 75, current])].filter(Boolean).sort((a, b) => a - b)
    .map((p): [number, string] => [p, `${p}% of what you close`])];
}

function youSection(ctx: SettingsCtx): HTMLElement {
  const name = ctx.meta()?.viewer_name;
  const slackPrompt = data!.sources.find((s) => s.key === "slack")?.prompt;
  const sides = data!.sides;
  const setSides = (change: Partial<Sides>, done: string) =>
    void save("sides", ctx, async () => { const s = await api.setSides(change); ctx.metaChanged(); return s; }, done);
  const side = (key: "client_side" | "dev_tools" | "hours" | "weekly_checkin", label: string, sub: string) =>
    h("label", { class: "set-side", title: sub },
      h("input", { type: "checkbox", class: "set-check", checked: sides[key], disabled: busy === "sides", "data-focus": `side-${key}`,
        onchange: () => {
          const next = !sides[key];
          if (key === "weekly_checkin" && next) { initiatives = null; initiativesError = ""; }
          setSides({ [key]: next }, `${label} ${next ? "on" : "off"}.`);
        } }),
      h("span", {}, h("b", {}, label), h("span", { class: "set-sub" }, ` · ${sub}`)));
  if (sides.weekly_checkin && !initiatives && !initiativesLoading && !initiativesError) loadInitiatives(ctx);
  const initiativeRow = (): HTMLElement | "" => {
    if (!sides.weekly_checkin) return "";
    const saved = sides.missions_initiative;
    if (initiatives) {
      const matched = saved ? initiatives.find((i) => i.id === saved || i.name.toLowerCase() === saved.toLowerCase()) : undefined;
      const selected = matched ? matched.id : saved;
      const opts: [string, string][] = [
        ["", "None (group by project)"],
        ...(selected && !matched ? [[selected, `${selected} (not found in Linear)`] as [string, string]] : []),
        ...initiatives.map((i): [string, string] => [
          i.id,
          i.status && i.status.toLowerCase() !== "active" ? `${i.name} (${i.status})` : i.name,
        ]),
      ];
      return h("div", { class: "set-row-inline set-target" },
        h("span", { class: "set-sub" }, "Initiative"),
        setSelect("sides", "Weekly check-in initiative", selected, opts,
          (v) => {
            const picked = initiatives?.find((i) => i.id === v);
            setSides({ missions_initiative: v }, v ? `Weekly check-in initiative: ${picked?.name ?? v}.` : "Weekly check-in will group by project.");
          }));
    }
    return h("div", { class: "set-row-inline set-target" },
      h("span", { class: "set-sub" }, initiativesLoading ? "Reading initiatives from Linear…"
        : `Linear has not answered, so initiatives can't be listed: ${initiativesError} `),
      initiativesError ? h("button", { type: "button", class: "link-btn", "data-focus": "initiatives-retry",
        onclick: () => loadInitiatives(ctx, true) }, "Try again") : "");
  };
  return card("you", "You", `Whose tasks the sweep looks for. Each ${activeAgentName()} run starts with your name, then what you do.`, "",
    h("div", { class: "set-start-part" },
      h("div", { class: "set-label" }, "Name"),
      h("p", { class: "set-sub" }, name ? `${name}, from the Linear account of your key.`
        : `Linear has not answered. ${activeAgentName()} uses the name it read last, or "the user".`)),
    h("div", { class: "set-start-part" },
      h("div", { class: "set-label" }, "Your work"),
      h("p", { class: "set-sub" }, "Internal, the issues with no client label, is always on."),
      side("client_side", "Client", "the Client tab, the client balance and meeting prep. Off: every issue is in Internal"),
      sides.client_side ? h("div", { class: "set-row-inline set-target" },
        h("span", { class: "set-sub" }, "Client target"),
        setSelect("sides", "Client target", sides.client_target, clientTargets(sides.client_target),
          (v) => setSides({ client_target: Number(v) }, Number(v) ? `Client target: ${v}%.` : "No client target."))) : "",
      side("dev_tools", "Dev tools", "Pull requests, GitHub review cards, and Start in periscope, Claude Code, Cursor and Antigravity CLI"),
      side("hours", "Hours", "an estimate of your hours by client, and a question in Wrap my day. TodoHub reads the prompts you typed "
        + "in Claude Code's session files on this Mac; only matched Linear issue IDs are sent to Linear to look up each ticket, and prompt text stays on the Mac"),
      side("weekly_checkin", "Weekly check-in", "a weekly summary drafted by each afternoon wrap-up, shaped by your sides and grouped by a Linear initiative or by project"),
      initiativeRow()),
    textField(ctx, "about-me", "About you", h("p", { class: "set-sub" }, "What you do, in a few words. ↵ saves."), data!.about_me,
      "a staff engineer (about half client work, half development)", api.setAboutMe),
    textField(ctx, "slack-groups", "Slack groups", data!.slack_groups.length && slackPrompt?.custom && !slackPrompt.text.includes("{slack_groups}")
      ? h("p", { class: "set-sub set-warn" }, "You changed the Slack prompt, and it leaves out this list. "
        + "The sweep does not read what is sent to these groups. To fix this, open Sources → Slack → Prompt.")
      : h("p", { class: "set-sub" }, "The Slack user groups that include you. The sweep also reads what is sent to them. "
        + "Leave out rotation groups such as on-call: each page would become a card. ↵ saves."),
      data!.slack_groups.join(", "), "@data-team, @analytics", api.setSlackGroups));
}

// ---- linear -------------------------------------------------------------------------------------
/** Settings → Linear → Team rule: when the sweep and the capture box recommend one of your other teams. */
function teamRuleRow(ctx: SettingsCtx): HTMLElement {
  const rule = data!.team_rule;
  return h("div", { class: "set-every" },
    h("div", { class: "set-every-main" },
      h("span", { class: "set-src-name" }, "Team rule",
        rule.default_changed ? h("span", { class: "set-custom set-stale" }, "default changed") : ""),
      h("span", { class: "set-sub set-every-text" }, `${rule.custom ? "" : "The default: "}${filled(rule.text, rule.values)}`)),
    h("button", { type: "button", class: "link-btn", "aria-haspopup": "dialog", "data-focus": "prompt-team",
      onclick: () => openPrompt("team", "Team rule", rule, ctx) }, "Edit rule"));
}

let newLabel = "";                   // the Label types field's text, kept across re-renders

function linearSection(ctx: SettingsCtx): HTMLElement {
  const l = data!.linear;
  if (!teams && !teamsLoading && !teamsError) loadTeams(ctx);
  const set = (change: Partial<LinearSettings>, done: string) => void save("linear", ctx, async () => {
    const saved = await api.setLinear(change);
    // The statuses, projects and client labels follow the team, the cards' team field follows the other teams, Mark done
    // and an unticked sub-issue follow the status pickers, and an issue's type follows the label types.
    if (Object.keys(change).some((k) => /_(keys?|state|types)$/.test(k))) await ctx.metaChanged();
    return saved;
  }, done);
  const name = (t: Team) => `${t.name} (${t.key})${t.private ? ", private" : ""}`;
  // A saved team that Linear no longer lists still shows, so that picking another one saves.
  const options = (key: string, list: Team[]): [string, string][] => [
    ...(key && !list.some((t) => t.key === key) ? [[key, `${key} (not found in Linear)`] as [string, string]] : []),
    ...list.map((t): [string, string] => [t.key, name(t)])];
  const part = (label: string, sub: Node | string, control: Node | "") =>
    h("div", { class: "set-start-part" }, h("div", { class: "set-label" }, label),
      typeof sub === "string" ? h("p", { class: "set-sub" }, sub) : sub, control);
  const others = l.other_team_keys;
  const addOther = (key: string) => {
    const team = teams?.find((t) => t.key === key);
    if (team) set({ other_team_keys: [...others, key] }, team.private ? `${team.name} added. Each card has a team field.`
      : `${team.name} added. It is not private in Linear: the whole workspace sees its issues.`);
  };
  const otherRow = (key: string) => {
    const team = teams?.find((t) => t.key === key);
    const cardTeam = ctx.meta()?.teams.find((t) => t.key === key);      // with who else sees a private team
    return h("div", { class: "set-team" },
      h("span", {}, team?.name ?? key, team && h("span", { class: "set-team-key" }, key)),
      h("span", { class: "set-team-who" }, team?.private && lockIcon(12),
        !team ? "Not found in Linear" : !team.private ? "Public · the whole workspace"
          : cardTeam ? `Private · ${membersText(cardTeam)}` : "Private"),
      h("button", { type: "button", class: "link-btn", disabled: busy === "linear", "aria-label": `Remove ${team?.name ?? key}`,
        onclick: () => set({ other_team_keys: others.filter((k) => k !== key) }, `${key} removed.`) }, "Remove"));
  };
  const meta = ctx.meta();
  // The types are STATUS_TYPES in api.py. ``inUse`` is the status TodoHub uses now: another one when the team does not
  // have the saved one. ``taken`` is the other picker's: with one status for both, each approved task would be a waiting item.
  const statusPart = (key: "todo_state" | "waiting_state" | "done_state", label: string, sub: string, types: string[],
                      inUse: string | null, taken?: string | null) => {
    const names = meta!.states.filter((s) => types.includes(s.type) && s.name !== taken).map((s) => s.name);
    const saved = l[key];
    if (!names.includes(saved)) names.unshift(saved);
    return part(label, sub, h("div", {},
      setSelect("linear", label, saved, names.map((n) => [n, n === saved && inUse !== saved ? `${n} (not in use)` : n]),
        (v) => set({ [key]: v }, key === "waiting_state" && inUse === saved ? `Waiting items go to ${v}. Open issues in ${saved} now count as tasks.` : "Saved.")),
      inUse === saved ? "" : h("p", { class: "set-sub set-warn" },
        `Your team cannot use ${saved} here, so TodoHub uses ${inUse ?? "no status"}. Pick one.`)));
  };
  const types = Object.entries(l.label_types).sort(([a], [b]) => a.localeCompare(b));
  const typeOptions = CATEGORIES.map((c): [string, string] => [c, CATEGORY_NAME[c]]);
  const setType = (label: string, type: string) =>
    set({ label_types: { ...l.label_types, [label]: type as Category } }, `${label}: ${CATEGORY_NAME[type as Category]}.`);
  const typeRow = ([label, type]: [string, Category]) => h("div", { class: "set-team" }, h("span", {}, label),
    h("span", {}, setSelect("linear", `Type of ${label}`, type, typeOptions, (v) => setType(label, v))),
    h("button", { type: "button", class: "link-btn", disabled: busy === "linear", "aria-label": `Remove ${label}`,
      onclick: () => set({ label_types: Object.fromEntries(types.filter(([other]) => other !== label)) }, `${label} removed.`) }, "Remove"));
  const addType = (type: string) => {
    const label = newLabel.trim().toLowerCase();
    if (!label) { ctx.toast("Type the label first."); ctx.rerender(); return; }
    newLabel = "";
    setType(label, type);
  };
  return card("linear", "Linear", "Where Approve puts a task, and what the issue shows.", "",
    teams ? part("Team", "Approve puts new issues here, assigned to you.",
      setSelect("linear", "Team", l.team_key, options(l.team_key, teams),
        (v) => set({ team_key: v }, "Team saved. New issues go there."))) : "",
    // Hidden while the list is empty, because most people cannot make a private team in Linear. A team in settings.json
    // (linear.other_team_keys) shows it.
    teams && others.length ? part("Other teams", "A card can also go to one of these teams, with no project. In a private "
      + "team, the issue also has no excerpt and no new client label. The sweep recommends a team by the Team rule.",
      h("div", {}, h("div", { class: "set-teams" }, ...others.map(otherRow)),
        setSelect("linear", "Add a team", "", [["", "Add a team…"],
          ...options("", teams.filter((t) => t.key !== l.team_key && !others.includes(t.key)))], addOther),
        teamRuleRow(ctx))) : "",
    teams ? "" : h("p", { class: "set-sub" }, teamsLoading ? "Reading the teams from Linear…"
      : `Linear has not answered, so the teams can't be listed: ${teamsError} `,
      teamsError ? h("button", { type: "button", class: "link-btn", onclick: () => loadTeams(ctx) }, "Try again") : ""),
    meta ? statusPart("todo_state", "Status of an approved task", "A new sub-issue gets it too.",
      ["backlog", "unstarted"], meta.todo_state, l.waiting_state) : "",
    meta ? statusPart("waiting_state", "Status of a waiting item",
      "Each issue in this status counts as waiting on someone. If you change it, move your open waiting issues to the new status.",
      ["backlog", "unstarted", "started"], meta.states.some((s) => s.name === l.waiting_state) ? l.waiting_state : meta.todo_state,
      meta.todo_state) : "",
    meta ? statusPart("done_state", "Status of a done issue", "Mark done, a ticked sub-issue and an approved close use it.",
      ["completed"], meta.done_state) : "",
    part("Follow-up of a waiting item", "Counted from the day you asked, then from the day you approve each follow-up.",
      setSelect("linear", "Follow-up of a waiting item", l.followup_days,         // a config.toml value joins the choices
        [...new Set([1, 2, 3, 4, 5, 10, l.followup_days])].sort((a, b) => a - b)
          .map((d): [number, string] => [d, `${d} working ${d === 1 ? "day" : "days"}`]),
        (v) => set({ followup_days: Number(v) }, "Saved. New waiting items use it."))),
    meta ? part("Priority of a card that has none", "A priority on the card wins.",
      setSelect("linear", "Priority of a card that has none", l.default_priority,
        meta.priorities.map((p): [number, string] => [p.value, p.name]),
        (v) => set({ default_priority: Number(v) }, "Saved."))) : "",
    part("What the issue shows", "The excerpt is the message text on the card. Off: the issue only links to the message, email or meeting.",
      h("label", { class: "set-row-inline" },
        h("input", { type: "checkbox", class: "set-check", checked: l.quote_excerpt, disabled: busy === "linear",
          onchange: () => set({ quote_excerpt: !l.quote_excerpt }, l.quote_excerpt ? "Issues link to the source only." : "Issues quote the excerpt.") }),
        "Quote the excerpt")),
    part("A task with no date", "Due today shows late in Linear the next day if it is not done.",
      setSelect("linear", "Due date of a task with no date", l.due_today ? "today" : "none",
        [["today", "Due the day you approve it"], ["none", "No due date"]],
        (v) => set({ due_today: v === "today" }, "Saved."))),
    part("Label types", "The type that a label gives an issue, before TodoHub looks at the title. Bug, Feature and Improvement are Code unless they are here.",
      h("div", {}, types.length ? h("div", { class: "set-teams" }, ...types.map(typeRow)) : "",
        h("div", { class: "set-row-inline" },
          h("input", { type: "text", class: "set-input", value: newLabel, placeholder: "data quality", maxLength: 80,
            "aria-label": "A Linear label", "data-edit": "new-label", oninput: (e: Event) => { newLabel = (e.target as HTMLInputElement).value; } }),
          setSelect("linear", "Type of the new label", "", [["", "Add with a type…"], ...typeOptions], addType)))));
}

// ---- appearance ---------------------------------------------------------------------------------
const STYLES: { choice: ThemeChoice; name: string }[] = [
  { choice: "system", name: "System" }, { choice: "light", name: "Light" },
  { choice: "dark", name: "Dark" }, { choice: "daylight", name: "Daylight" },
];

function appearance(ctx: SettingsCtx): HTMLElement {
  const now = currentTheme();
  const styles = h("div", { class: "set-styles", role: "radiogroup", "aria-label": "Style" },
    ...STYLES.map((s) => h("button", {
      type: "button", role: "radio", "aria-checked": String(s.choice === now),
      class: `set-style${s.choice === now ? " on" : ""}`,
      onclick: () => { setTheme(s.choice); ctx.themeChanged(); ctx.rerender(); },
    }, h("span", { class: `set-preview pv-${s.choice}`, "aria-hidden": "true" }, h("i"), h("b")), s.name)));
  return card("appearance", "Appearance",
    "The style TodoHub opens with. The theme button at the bottom of the sidebar, and the t key, change it too.", "",
    styles, daylightPlace(ctx), clientLogosRow(ctx));
}

function clientLogosRow(ctx: SettingsCtx): HTMLElement {
  const on = data!.client_logos;
  return h("div", { class: "set-start-part" },
    h("div", { class: "set-label" }, "Client logos"),
    h("label", { class: "set-side" },
      h("input", {
        type: "checkbox", class: "set-check", checked: on, disabled: busy === "client-logos",
        "data-focus": "client-logos",
        onchange: () => void save("client-logos", ctx, async () => {
          const next = !on;
          const saved = await api.setClientLogos(next);
          if (next) ctx.logosChanged();
          return saved;
        }, on ? "Client logo web lookup off. Cached icons stay on your Mac."
          : "Client logo web lookup on."),
      }),
      h("span", {}, h("b", {}, "Look up client logos on the web"),
        h("span", { class: "set-sub" }, " · Off by default: TodoHub only uses icons already cached in logos/ and shows a generic mark for the rest. "
          + "Turning this on sends each domain in client_domains.json to Google and DuckDuckGo's icon services."))));
}

function daylightPlace(ctx: SettingsCtx): HTMLElement {
  const d = data!.daylight;
  const loc = daylightLocation();
  const sun = sunTimes(new Date(), loc.lat, loc.lon);
  const typed = textDrafts.daylight;
  // A new place gets its own coordinates at Save, so the old ones go.
  const place = h("input", { type: "text", class: "set-input", value: typed ?? d.place, placeholder: "Springfield, IL", "aria-label": "Place name",
    "data-edit": "daylight", oninput: () => { textDrafts.daylight = place.value; lat.value = lon.value = ""; } });
  const lat = h("input", { type: "number", class: "set-input num", step: "0.01", min: "-90", max: "90",
    value: (typed === undefined ? d.latitude : null) ?? "", placeholder: "39.78", "aria-label": "Latitude" });
  const lon = h("input", { type: "number", class: "set-input num", step: "0.01", min: "-180", max: "180",
    value: (typed === undefined ? d.longitude : null) ?? "", placeholder: "-89.65", "aria-label": "Longitude" });
  const num = (el: HTMLInputElement) => (el.value.trim() === "" ? null : Number(el.value));
  const apply = (s: AppSettings) => {
    const { latitude: la, longitude: lo, place: p } = s.daylight;
    delete textDrafts.daylight;
    setDaylightLocation(la != null && lo != null ? { lat: la, lon: lo, place: p || `${la.toFixed(2)}, ${lo.toFixed(2)}` } : null);
    if (currentTheme() === "daylight") { applyTheme(); ctx.themeChanged(); }
  };
  const saveBtn = h("button", {
    type: "button", class: "ghost small-btn", disabled: busy === "daylight",
    onclick: () => {
      const la = num(lat), lo = num(lon);
      if ((la === null) !== (lo === null)) { ctx.toast("Give both latitude and longitude, or neither"); return; }
      void save("daylight", ctx, async () => {
        const s = await api.setDaylightPlace({ place: place.value.trim(), latitude: la, longitude: lo });
        apply(s);
        return s;
      }, "Daylight place saved");
    },
  }, busy === "daylight" ? "Saving…" : "Save");
  const clear = d.latitude != null ? h("button", {
    type: "button", class: "link-btn small",
    onclick: () => void save("daylight", ctx, async () => {
      const s = await api.setDaylightPlace({ place: "", latitude: null, longitude: null });
      apply(s);
      return s;
    }, "Daylight follows your Mac's time zone"),
  }, "Use my time zone") : "";
  return h("div", { class: "set-daylight" },
    h("label", { class: "set-label" }, "Daylight follows the sun at"),
    h("div", { class: "set-row-inline" }, place, lat, lon, saveBtn, clear),
    h("div", { class: "set-sub" },
      loc.fromTimeZone ? `Now: ${loc.place}, from your Mac's time zone. ` : `Now: ${loc.place}. `,
      sun ? `Sunrise ${clockText(sun.rise)} · sunset ${clockText(sun.set)} today.` : ""),
    h("div", { class: "set-sub" }, "Type a city and its state or country. For a smaller town, type its latitude and longitude too. "
      + "The city list is from GeoNames (CC BY 4.0)."));
}

// ---- sweep agent --------------------------------------------------------------------------------
/** ``behavior``: "auto" when the page just opened, as its loads draw it again and that stops a smooth scroll. */
export function scrollToSection(id: string, focusHeading = false, behavior: ScrollBehavior = "smooth") {
  section = id;
  const el = document.getElementById(`set-${id}`);
  el?.scrollIntoView({ behavior, block: "start" });
  document.querySelectorAll<HTMLElement>(".set-toc button").forEach((b) => {
    const on = b.dataset.section === id;
    b.classList.toggle("on", on);
    if (on) b.setAttribute("aria-current", "location");
    else b.removeAttribute("aria-current");
  });
  if (focusHeading) el?.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
}

const AGY_RECOMMENDED: [string, string][] = [
  ["gemini-4-neon-medium", "Balanced"],
  ["gemini-4-hydrogen-low", "Fast"],
  ["gemini-4-neon-high", "Deep"],
];

/** Build `<option>` or `<optgroup>` children for the sweep model select. Long Antigravity model
 *  lists are grouped so users can pick a recommended default without scanning 20+ rows. */
function buildModelChoices(provider: AgentProvider, rawModels: AgentModelOption[], curModel: string): HTMLElement[] {
  const models: AgentModelOption[] = curModel && !rawModels.some((m) => m.value === curModel)
    ? [...rawModels, { value: curModel, label: `${curModel} · saved` }]
    : rawModels;
  const optEl = (m: AgentModelOption, suffix = "") =>
    h("option", { value: m.value, selected: m.value === curModel }, suffix ? `${m.label} · ${suffix}` : m.label);

  if (provider !== "antigravity" || models.length <= 4) {
    return models.map((m) => optEl(m));
  }

  const byVal = new Map(models.map((m) => [m.value, m]));
  const used = new Set<string>();
  const recommended: HTMLElement[] = [];
  for (const [slug, tag] of AGY_RECOMMENDED) {
    const m = byVal.get(slug);
    if (m) { used.add(slug); recommended.push(optEl(m, tag)); }
  }
  const gemini: HTMLElement[] = [];
  const orchestrator: HTMLElement[] = [];
  const claude: HTMLElement[] = [];
  const other: HTMLElement[] = [];
  for (const m of models) {
    if (used.has(m.value)) continue;
    const v = m.value.toLowerCase();
    if (v.includes("orchestrator")) orchestrator.push(optEl(m));
    else if (v.startsWith("gemini")) gemini.push(optEl(m));
    else if (v.startsWith("claude")) claude.push(optEl(m));
    else other.push(optEl(m));
  }
  const groups: [string, HTMLElement[]][] = [
    ["Recommended", recommended],
    ["Gemini 4", gemini],
    ["Orchestrator", orchestrator],
    ["Claude via Antigravity", claude],
    ["Other", other],
  ].filter(([, items]) => items.length > 0) as [string, HTMLElement[]][];

  if (groups.length <= 1) return groups.flatMap(([, items]) => items);
  return groups.map(([label, items]) => h("optgroup", { label }, ...items));
}

function agentSection(ctx: SettingsCtx): HTMLElement {
  if (!agentStatuses && !agentStatusLoading && !agentStatusError) loadAgentStatus(ctx);
  const agent = data!.agent;
  const provider = agent.provider;
  const activeOpt = agent.options.find((o) => o.key === provider) ?? agent.options[0];
  const activeStatus = agentStatuses?.[provider];

  const agentBusy = busy === "agent" || busy === "agent-model";

  const selectAgent = (opt: AgentOption) => {
    if (opt.key === provider || agentBusy) return;
    let ok = false;
    void save("agent", ctx, async () => {
      const saved = await api.setAgent({ provider: opt.key });
      ok = true;
      return saved;
    }, `${opt.name} selected for sweeps and background runs.`).then(() => {
      if (ok) void ctx.metaChanged();
    });
  };

  const enabledSources = data!.sources.filter((s) => s.state === "on");

  const cards = h("div", { class: "set-agents", role: "radiogroup", "aria-label": "Sweep agent" },
    ...agent.options.map((opt, idx) => {
      const active = opt.key === provider;
      const st = agentStatuses?.[opt.key];
      const dotCls = agentStatusLoading ? "" : st ? (st.ready ? "good" : st.installed ? "warn" : "bad") : "";
      const statusText = agentStatusLoading ? "Checking…"
        : st ? st.detail
        : agentStatusError ? "Couldn't check status"
        : "Not checked yet";
      const optSources = st?.sources ? enabledSources.filter((s) => Object.hasOwn(st.sources, s.key)) : [];
      const optReady = optSources.filter((s) => st!.sources[s.key]?.ready === true).length;
      const srcChip = optSources.length
        ? h("span", {
            class: `set-agent-chip${optReady === optSources.length ? " ok" : " warn"}`,
          }, `${optReady}/${optSources.length} ${optSources.length === 1 ? "source" : "sources"} ready`)
        : "";
      const billChip = h("span", { class: "set-agent-chip" }, opt.key === "claude" ? "Tracks USD" : "No USD cap");
      const nameId = `agent-name-${opt.key}`;
      const descId = `agent-desc-${opt.key}`;
      const statusId = `agent-status-${opt.key}`;
      return h("button", {
        type: "button",
        class: `set-agent${active ? " on" : ""}${st && !st.installed ? " missing" : ""}`,
        role: "radio",
        "aria-checked": String(active),
        "aria-labelledby": nameId,
        "aria-describedby": `${descId} ${statusId}`,
        "aria-busy": agentBusy ? "true" : null,
        tabIndex: opt === activeOpt ? 0 : -1,
        "data-focus": `agent-${opt.key}`,
        onclick: () => selectAgent(opt),
        onkeydown: (e: KeyboardEvent) => {
          if (e.key !== "ArrowLeft" && e.key !== "ArrowRight" && e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
          e.preventDefault();
          if (agentBusy || !agent.options.length) return;
          const delta = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1;
          const nextOpt = agent.options[(idx + delta + agent.options.length) % agent.options.length];
          const nextBtn = (e.currentTarget as HTMLElement).closest(".set-agents")
            ?.querySelector<HTMLElement>(`[data-focus="agent-${nextOpt.key}"]`);
          nextBtn?.focus();
          selectAgent(nextOpt);
        },
      },
      h("span", { class: "set-agent-top" },
        h("span", { class: "set-agent-id", id: nameId },
          h("span", { class: "set-agent-mark", "aria-hidden": "true" }, opt.key === "claude" ? "C" : "A"),
          opt.name),
        h("span", { class: "set-radio", "aria-hidden": "true" })),
      h("span", { class: "set-sub set-agent-desc", id: descId }, opt.summary),
      h("span", { class: "set-agent-chips" }, srcChip, billChip),
      h("span", { class: "set-agent-status", id: statusId },
        h("span", { class: `set-dot${dotCls ? ` ${dotCls}` : ""}`, "aria-hidden": "true" }),
        h("span", { class: "set-agent-status-txt" }, statusText)));
    }));

  const statusErrNote = agentStatusError
    ? h("p", { class: "set-sub bad set-note", role: "alert" },
        agentStatuses
          ? `Showing last check · couldn't refresh agent status: ${agentStatusError}`
          : `Couldn't check agent status: ${agentStatusError}`)
    : "";

  const curModel = agent.models[provider] ?? "";
  const rawModels = activeStatus?.models?.length ? activeStatus.models : activeOpt?.models ?? [];
  const modelSelect = h("select", {
    id: "set-agent-model",
    class: "set-select",
    disabled: agentBusy,
    "data-focus": "select-agent-model",
    onchange: (e: Event) =>
      void save("agent-model", ctx, () => api.setAgent({ model: (e.target as HTMLSelectElement).value }), "Model saved."),
  }, ...buildModelChoices(provider, rawModels, curModel));

  const checkedSources = activeStatus?.sources
    ? enabledSources.filter((s) => Object.hasOwn(activeStatus.sources, s.key))
    : [];
  let summary = "";
  if (checkedSources.length) {
    const readyCount = checkedSources.filter((s) => activeStatus!.sources[s.key]?.ready === true).length;
    const noun = checkedSources.length === 1 ? "source" : "sources";
    summary = readyCount === checkedSources.length
      ? `All ${checkedSources.length} enabled ${noun} ready`
      : `${readyCount} of ${checkedSources.length} enabled ${noun} ready`;
  }

  const bar = h("div", { class: "set-agent-bar" },
    h("div", { class: "set-agent-bar-left" },
      h("label", { for: "set-agent-model", class: "set-sub set-agent-bar-label" }, "Model"),
      modelSelect),
    summary ? h("span", { class: "set-sub set-agent-summary" }, summary) : "");

  const capNote = provider === "antigravity" && data!.cost.weekly_cap != null
    ? h("p", { class: "set-sub set-note" },
        `Your $${num(data!.cost.weekly_cap)}/week Claude cap doesn't apply to Antigravity (it doesn't report USD spend).`)
    : "";

  let banner: HTMLElement | "" = "";
  if (activeStatus && !activeStatus.ready) {
    const detail = activeStatus.detail.replace(/\.+$/, "");
    const otherOpt = agent.options.find((o) => o.key !== provider);
    const otherReady = otherOpt ? agentStatuses?.[otherOpt.key]?.ready === true : false;
    const signInBtn = activeStatus.installed ? h("button", {
      type: "button", class: "link-btn",
      onclick: () => {
        const call = provider === "antigravity" ? api.agyLogin : api.claudeLogin;
        void call()
          .then(() => ctx.toast("Sign in in the Terminal window, then click Recheck."))
          .catch((e) => ctx.fail(e));
      },
    }, "Sign in…") : "";
    const switchBtn = otherOpt && otherReady ? h("button", {
      type: "button", class: "link-btn",
      onclick: () => selectAgent(otherOpt),
    }, `Switch back to ${otherOpt.short_name}`) : "";
    const acts = signInBtn || switchBtn ? h("span", { class: "set-agent-banner-acts" }, signInBtn, switchBtn) : "";
    banner = h("div", { class: "banner error set-agent-banner", role: "alert" },
      h("span", {}, `${activeOpt?.name ?? activeAgentName()} isn't ready: ${detail}.`),
      acts);
  } else if (activeStatus && activeStatus.ready) {
    const unready = checkedSources.filter((s) => activeStatus.sources[s.key]?.ready === false);
    if (unready.length) {
      const singular = unready.length === 1;
      banner = h("div", { class: "banner warn set-agent-banner", role: "status" },
        h("span", {},
          `${listWords(unready.map((s) => s.name))} ${singular ? "isn't" : "aren't"} set up in ${activeOpt?.short_name ?? activeAgentName()} yet. `
          + `Sweeps will skip ${singular ? "it" : "them"} until configured, or pause ${singular ? "it" : "them"} below.`),
        h("button", {
          type: "button", class: "link-btn",
          onclick: () => scrollToSection("sources", true),
        }, "Jump to Sources ↓"));
    }
  }

  const recheckBtn = h("button", {
    type: "button", class: "link-btn", disabled: agentStatusLoading, "data-focus": "agent-recheck",
    onclick: () => loadAgentStatus(ctx, true),
  }, agentStatusLoading ? "Checking…" : "Recheck");

  return card("agent", "Sweep agent",
    "Runs sweeps, daily plans, midday notes, wrap-ups, capture and Block time. Sweeps are always read-only.",
    recheckBtn, cards, statusErrNote, bar, capNote, banner,
    textField(ctx, "agent-path", "Claude Code path", h("p", { class: "set-sub" }, "The full path that ", h("code", {}, "which claude"),
      " prints in Terminal. Empty: TodoHub finds Claude Code itself, also on the PATH of your login shell. ↵ saves."),
      agent.claude_path === "claude" ? "" : agent.claude_path, "claude", async (path) => {
        const saved = await api.setAgent({ claude_path: path });
        loadAgentStatus(ctx);
        return saved;
      }));
}

// ---- sources ------------------------------------------------------------------------------------
export function badge(s: SettingsSource): HTMLElement {
  return h("span", { class: `set-badge sb-${s.key}`, "aria-hidden": "true" }, s.name.slice(0, 1));
}

function setState(s: SettingsSource, state: SourceState, ctx: SettingsCtx) {
  const done = state === "on" ? (s.state === "removed" ? `${s.name} added. The next sweep reads it.` : `${s.name} is back on.`)
    : state === "paused" ? `${s.name} paused. Sweeps skip it until you tick it again.`
    : `${s.name} removed. Add it back from + Add a source.`;
  void save(`src-${s.key}`, ctx, () => api.setSource(s.key, state), done);
}

function statusLine(s: SettingsSource, ctx: SettingsCtx): HTMLElement {
  if (s.state === "paused") return h("div", { class: "set-sub" }, "Paused");
  const st = s.status;
  if (!st || st.ok === null) return h("div", { class: "set-sub" }, "Not checked yet");
  if (st.ok === false) {
    const streak = st.fail_streak ?? 0;
    return h("div", { class: "set-sub bad" }, st.detail ?? "Problem during the last sweep",
      h("span", { class: "muted" }, streak >= 2 ? ` · failed ${streak} sweeps in a row` : "",
        st.last_ok_at ? ` · last worked ${ctx.when(st.last_ok_at)}` : " · hasn't worked yet"));
  }
  if (isOff(st)) return h("div", { class: "set-sub" }, st.detail ?? "");
  if (st.stopped) return h("div", { class: "set-sub" }, st.detail ?? "",
    st.last_ok_at ? ` · last full read ${ctx.when(st.last_ok_at)}` : "");
  return h("div", { class: "set-sub" }, `OK · read ${ctx.when(st.last_ok_at ?? st.at)}`);
}

function sources(d: AppSettings, ctx: SettingsCtx): HTMLElement {
  const listed = d.sources.filter((s) => s.state !== "removed");
  const addable = d.sources.filter((s) => s.state === "removed");
  const running = ctx.running();
  const addMenu = h("details", { class: "drop-menu set-add" },
    h("summary", { class: "set-add-btn" }, "+ Add a source"),
    h("div", { class: "menu set-add-menu" },
      h("div", { class: "set-menu-head" }, "Add to the sweep"),
      ...(addable.length ? addable.map((s) => h("button", {
        type: "button", class: "set-add-item", disabled: busy === `src-${s.key}`,
        onclick: (e: Event) => { (e.currentTarget as HTMLElement).closest("details")?.removeAttribute("open"); setState(s, "on", ctx); },
      }, badge(s), h("span", {}, h("b", {}, s.name), h("span", { class: "set-sub" }, s.reads)), h("span", { class: "set-add-go" }, "Add")))
        : [h("p", { class: "set-sub set-menu-empty" }, "Every source TodoHub can read is already in your list.")]),
      h("p", { class: "set-menu-foot" },
        "Another app needs TodoHub support first: its read-only tools and what to look for.")));
  const rows = listed.map((s) => {
    const on = s.state === "on";
    const key = `src-${s.key}`;
    const srcSt = agentStatuses?.[d.agent.provider]?.sources?.[s.key];
    const unready = on && srcSt?.ready === false;
    const status = statusLine(s, ctx);
    if (s.prompt?.custom) status.append(h("span", { class: "set-custom" }, "custom prompt"));
    if (s.prompt?.custom && s.prompt.saved_for_agent && s.prompt.saved_for_agent !== d.agent.provider) {
      status.append(h("span", { class: "set-custom set-stale" },
        `saved for ${s.prompt.saved_for_agent === "antigravity" ? "Antigravity" : "Claude"}`));
    }
    if (s.prompt?.default_changed) status.append(h("span", { class: "set-custom set-stale" }, "default changed"));
    const sameDetail = s.status?.ok === false && s.status.detail === srcSt?.detail;
    const unreadyNote = unready && srcSt.detail && !sameDetail ? h("div", { class: "set-sub set-warn" }, srcSt.detail) : "";
    const option = (id: string, label: string, title: string, checked: boolean, put: () => Promise<AppSettings>, saved: string) =>
      h("label", { class: "set-sub set-option", title },
        h("input", { type: "checkbox", class: "set-check", checked, disabled: busy === id, "data-focus": id,
          onchange: () => void save(id, ctx, put, saved) }), label);
    const marked = (key: "slack_saved" | "gmail_starred", label: string, title: string) =>
      option(key, label, title, d[key], () => api.setMarked({ [key]: !d[key] }),
        d[key] ? `${s.name}: no more cards for what you mark.` : `${s.name}: the next sweep makes a card for each one, from the last 14 days.`);
    const extra = !on ? ""
      : s.key === "slack" ? marked("slack_saved", "A card for each message I save for Later",
        "Save a message for later in Slack, also on your phone. The next sweep makes its card, also when the channel is muted.")
      : s.key === "gmail" ? marked("gmail_starred", "A card for each email I star",
        "Star an email in Gmail, also on your phone. The next sweep makes its card, also when the sender is muted.")
      // The calendar also gives the agenda to the morning brief and the wrap-up: prep cards have their own box.
      : s.key === "calendar" && d.sides.client_side ? option("meeting-prep", "Meeting prep cards",
        "A card with a brief for each meeting with people from outside your company, the day before", d.meeting_prep,
        () => api.setMeetingPrep(!d.meeting_prep), d.meeting_prep ? "No more prep cards. The sweep still reads your agenda." : "Prep cards are on.")
      : "";
    return h("div", { class: `set-src${on ? "" : " paused"}` },
      badge(s),
      h("div", { class: "set-src-main" }, h("div", { class: "set-src-name" }, s.name, h("small", {}, s.via)), status, unreadyNote, extra),
      h("span", { class: "set-src-acts" },
        h("button", { type: "button", class: "link-btn danger-link set-remove", disabled: busy === key,
          "data-focus": `remove-${s.key}`,
          onclick: () => setState(s, "removed", ctx) }, "Remove"),
        s.prompt ? h("button", { type: "button", class: "link-btn set-prompt-btn", "aria-haspopup": "dialog",
          "data-focus": `prompt-${s.key}`, onclick: () => openPrompt(s.key, s.name, s.prompt!, ctx) }, "Prompt") : "",
        s.status?.ok === false && s.via.includes("claude.ai")
          ? link("Open claude.ai ↗", CONNECTORS_URL, "link-btn") : "",
        h("button", { type: "button", class: "link-btn", disabled: !on || running || !!d.cost.paused || unready,
          title: d.cost.paused ?? (unready ? (srcSt?.detail ?? `${s.name} isn't ready`) : on ? `Check now: ${s.name}` : "Paused"),
          onclick: () => ctx.runNow(s.key) }, "Check now")),
      h("input", { type: "checkbox", class: "set-check", checked: on, disabled: busy === key,
        "data-focus": `toggle-${s.key}`,
        "aria-label": `${on ? "Pause" : "Resume"} ${s.name}`, title: on ? "Untick to pause" : "Tick to resume",
        onchange: () => setState(s, on ? "paused" : "on", ctx) }));
  });
  return card("sources", "Sources",
    "What the sweep reads, each with its own read-only tools. Untick a source to pause it; Remove takes it off the list.",
    addMenu,
    rows.length ? h("div", { class: "set-src-list" }, ...rows)
      : h("p", { class: "set-sub" }, "No sources: the sweep has nothing to read. Use + Add a source."),
    listed.some((s) => s.prompt) ? h("div", { class: "set-every" },
      h("div", { class: "set-every-main" }, h("span", { class: "set-src-name" }, "Every source"),
        h("span", { class: "set-sub set-every-text" },
          d.every_source.text || `No rules. ${activeAgentName()} reads rules here after the prompts of all sources.`)),
      h("button", { type: "button", class: "link-btn", "aria-haspopup": "dialog", "data-focus": "prompt-every",
        onclick: () => openPrompt("every", "Every source", d.every_source, ctx) }, d.every_source.text ? "Edit rules" : "Add rules")) : "",
    h("div", { class: "set-btns" },
      h("button", { type: "button", class: "ghost small-btn", title: d.cost.paused ?? "Sweep every source now",
        disabled: running || !!d.cost.paused || !listed.some((s) => s.state === "on"),
        onclick: () => ctx.runNow() }, running ? "Sweeping…" : "Run now"),
      d.agent.provider === "claude"
        ? link("Manage connectors in claude.ai ↗", CONNECTORS_URL, "ghost-btn small-btn")
        : h("span", { class: "set-sub set-agy-hint" },
            "To connect your apps to Antigravity, open Terminal and run ", h("code", {}, "agy"), " then type ", h("code", {}, "/mcp"))));
}

// ---- sweep prompts ------------------------------------------------------------------------------
const PLACEHOLDER = /\{(\w+)\}/g;
// What the active agent misses when a prompt drops a placeholder that its default has.
const NEEDS: Record<string, string> = {
  since: "does not know where to start reading",
  since_utc: "does not know where to start reading",
  prep_day: "does not know which day to prepare",
  prep_date: "does not know which day to prepare",
  today: "does not know today's date",
  in_30_days: "does not know the 30-day window for HubSpot deals and tasks",
  hubspot_task_grain_rule: "may duplicate tasks that Grain already reads",
  time_zone: "reads the calendar in the wrong time zone",
  slack_groups: "does not read what is sent to your Slack groups",
};
const NAMES = ["first_name", "team"];      // placeholders that only name someone: a prompt without them still works
const sourcePromptDrafts: Record<string, string> = {};   // typed, not saved yet; kept when the dialog closes

function placeholders(text: string): string[] {
  return [...new Set([...text.matchAll(PLACEHOLDER)].map((m) => m[1]))];
}

/** Warnings for a prompt: placeholders of the default that it lacks, and braces that are not placeholders. */
function promptWarnings(text: string, p: SourcePrompt): HTMLElement[] {
  if (!text.trim()) return [];
  const agent = activeAgentName();
  const has = placeholders(text);
  const line = (...children: (string | Node)[]) => h("p", { class: "set-sub set-warn" }, ...children);
  return [
    ...placeholders(p.default).filter((n) => !NAMES.includes(n) && p.values[n] !== "" && !has.includes(n))
      .map((n) => line("Without ", h("code", {}, `{${n}}`), `, ${agent} ${NEEDS[n] ?? "does not get its value"}.`)),
    ...has.filter((n) => !Object.hasOwn(p.values, n))
      .map((n) => line(h("code", {}, `{${n}}`), ` is not a placeholder. ${agent} gets it as typed.`)),
  ];
}

/** The text with each placeholder that ``values`` has filled in. */
function filled(text: string, values: Record<string, string>): string {
  return text.replace(PLACEHOLDER, (m, n: string) => (Object.hasOwn(values, n) ? values[n] : m));
}

/** The prompt as the sweep sends it: each placeholder filled in and marked. */
function filledPrompt(text: string, values: Record<string, string>): Node[] {
  const out: Node[] = [];
  let at = 0;
  for (const m of text.matchAll(PLACEHOLDER)) {
    if (!Object.hasOwn(values, m[1])) continue;
    out.push(document.createTextNode(text.slice(at, m.index)));
    if (values[m[1]]) out.push(h("mark", { class: "set-fill", title: m[0] }, values[m[1]]));
    at = m.index! + m[0].length;
  }
  out.push(document.createTextNode(text.slice(at)));
  return out;
}

/** What the Prompt dialog says, and where it saves, for each kind of prompt: the rules for every source (``key``
 *  "every"), the team rule ("team"), or a source's part of the sweep prompt. */
function promptKind(key: string, name: string, p: SourcePrompt) {
  const agent = activeAgentName();
  if (key === "every") return {
    title: "Rules for every source", placeholder: "Anything about the board goes in the Exec project, whatever the source.",
    intro: `${agent} reads these rules after the prompts of all sources: for example, where a kind of task goes, or what never goes in an excerpt.`,
    preview: "The rules as the next sweep sends them, under a heading, after the prompts of all sources. The marked parts are their values now.",
    put: api.setEverySourceRules, reset: "Clear the rules",
    saved: "Rules saved. The next sweep follows them for every source.", back: "No rules for every source.",
  };
  if (key === "team") return {
    title: "Team rule", placeholder: "",
    intro: `When the sweep and the capture box recommend one of your other teams for a card. Before the rule, ${agent} `
      + "gets each team and who sees it, from Linear. Name a team as it is in Linear.",
    preview: "The rule as the next sweep sends it, after the list of your teams. The marked parts are its values now.",
    put: api.setTeamRule, reset: "Reset to default",
    saved: "Team rule saved. The next sweep uses it.", back: "Team rule back to the default.",
  };
  return {
    title: `${name} prompt`, placeholder: "",
    intro: `What ${agent} is told when it reads ${name}. The rest of the sweep prompt stays the same.${!p.after ? ""
      : key === "linear" ? " What TodoHub fetched comes after it, as data." : " What TodoHub adds comes after it."}`,
    preview: "The prompt as the next sweep sends it. The marked parts are its values now.",
    put: (text: string) => api.setSourcePrompt(key, text), reset: "Reset to default",
    saved: `${name} prompt saved. The next sweep uses it.`, back: `${name} prompt back to the default.`,
  };
}

/** The Prompt dialog: Edit a prompt (see promptKind), or see what the active agent gets now. Saving an empty box, or the default's text, goes back to the default. Esc, × and the
 *  backdrop keep what you typed for the next open; Cancel drops it. */
function openPrompt(key: string, name: string, p: SourcePrompt, ctx: SettingsCtx) {
  const agent = activeAgentName();
  const kind = promptKind(key, name, p);
  const draft = sourcePromptDrafts[key];
  const grow = () => { box.style.height = "auto"; box.style.height = `${Math.min(box.scrollHeight + 2, 440)}px`; };
  let shown = "";
  const warn = () => {
    const now = promptWarnings(box.value, p);
    const text = now.map((e) => e.textContent).join("\n");
    if (text !== shown) { shown = text; warnings.replaceChildren(...now); }   // a live region: change it only when it changes
  };
  const box = h("textarea", {
    class: "set-input set-prompt", rows: 3, value: draft ?? p.text, maxLength: 8000,
    "aria-label": kind.title, placeholder: kind.placeholder,
    oninput: () => { sourcePromptDrafts[key] = box.value; grow(); warn(); },
    onkeydown: (e: KeyboardEvent) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void submit(box.value); } },
  }) as HTMLTextAreaElement;
  box.spellcheck = false;          // not a prop: h() would set the string "false", which is true
  const warnings = h("div", { role: "status" });
  const tokens = Object.keys(p.values).map((t) => h("button", {
    type: "button", class: "set-token", title: `Put {${t}} at the cursor`,
    onclick: () => { box.setRangeText(`{${t}}`, box.selectionStart, box.selectionEnd, "end"); box.focus(); box.dispatchEvent(new Event("input")); },
  }, h("code", {}, `{${t}}`), h("span", {}, p.values[t].split("\n")[0] || "(none)")));
  const newDefault = h("pre", { class: "set-prompt-preview", hidden: true }, p.default);
  const showDefault = h("button", { type: "button", class: "link-btn", "aria-expanded": "false", onclick: () => {
    newDefault.hidden = !newDefault.hidden;
    showDefault.textContent = newDefault.hidden ? "Show the new default" : "Hide the new default";
    showDefault.setAttribute("aria-expanded", String(!newDefault.hidden));
  } }, "Show the new default");
  const savedForOther = Boolean(p.custom && p.saved_for_agent && p.saved_for_agent !== data!.agent.provider);
  const savedForName = p.saved_for_agent === "antigravity" ? "Antigravity" : "Claude";
  const staleMsg = savedForOther && p.default_changed
    ? `This custom prompt was saved for ${savedForName}, and the default changed for ${agent}. A new save removes this note. `
    : savedForOther
      ? `This custom prompt was saved for ${savedForName}. ${agent} may use different tools — compare with the default before keeping it. `
      : "The default changed after you saved this prompt. A new save removes this note. ";
  const edit = [
    h("p", { class: "set-sub" }, kind.intro),
    p.default_changed || savedForOther ? h("div", { class: "set-stale-note" }, h("p", { class: "set-sub set-warn" },
      staleMsg, showDefault), newDefault) : "",
    draft !== undefined && draft !== p.text ? h("p", { class: "set-sub" }, "These edits are not saved yet. Cancel drops them.") : "",
    box, tokens.length ? h("div", { class: "set-tokens" }, h("span", { class: "set-sub" }, "Placeholders"), ...tokens) : "", warnings,
  ];
  const body = h("div", { class: "set-prompt-body", role: "tabpanel", id: "prompt-panel" });
  let tab: "edit" | "see" = "edit";
  const tabButton = (id: "edit" | "see", label: string) => h("button", {
    type: "button", role: "tab", id: `prompt-tab-${id}`, "aria-controls": "prompt-panel", onclick: () => { tab = id; show(); },
  }, label);
  const tabs = [tabButton("edit", "Edit"), tabButton("see", `What ${agent} gets now`)];
  const show = () => {
    tabs.forEach((t, n) => {
      const on = (n === 0) === (tab === "edit");
      t.classList.toggle("on", on); t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1;
    });
    body.setAttribute("aria-labelledby", `prompt-tab-${tab}`);
    const text = box.value.trim() || p.default;
    body.replaceChildren(...(tab === "edit" ? edit : !text ? [h("p", { class: "set-sub" }, `No rules: ${agent} gets nothing more.`)] : [
      h("p", { class: "set-sub" }, kind.preview),
      h("pre", { class: "set-prompt-preview" }, ...filledPrompt(text, p.values),
        ...(p.after ? ["\n\n", h("mark", { class: "set-fill" }, p.after)] : [])),
    ]));
  };
  // The tabs are one Tab stop; the arrow keys move between them.
  const tablist = h("div", { class: "page-tabs", role: "tablist", "aria-label": "Prompt view", onkeydown: (e: KeyboardEvent) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    tab = tab === "edit" ? "see" : "edit";
    show();
    tabs[tab === "edit" ? 0 : 1].focus();
  } }, ...tabs);
  const saveBtn = h("button", { type: "button", class: "primary", onclick: () => void submit(box.value) }, "Save") as HTMLButtonElement;
  const submit = async (text: string) => {
    if (saveBtn.disabled) return;
    const back = !text.trim() || text.trim() === p.default;
    saveBtn.disabled = true;
    await save(`prompt-${key}`, ctx, async () => {
      const saved = await kind.put(text);
      delete sourcePromptDrafts[key];
      close();
      return saved;
    }, back ? kind.back : kind.saved);
    saveBtn.disabled = false;
    if (box.isConnected) box.focus();          // the save failed: the dialog is still open
    else document.querySelector<HTMLElement>(`[data-focus="prompt-${key}"]`)?.focus();
  };
  const close = modal(kind.title, h("div", { class: "set-prompt-wrap" }, tablist, body), [
    p.custom ? h("button", { type: "button", class: "link-btn small", onclick: () => void submit("") },
      kind.reset) : "",
    h("span", { class: "spacer" }),
    h("span", { class: "set-sub set-keys" }, h("kbd", {}, "⌘↵"), " saves"),
    h("button", { type: "button", class: "ghost", onclick: () => { delete sourcePromptDrafts[key]; close(); } }, "Cancel"),
    saveBtn,
  ].filter(Boolean) as Node[], "set-prompt-dialog");
  show();
  warn();
  grow();
  box.focus();
}

// ---- schedule -----------------------------------------------------------------------------------
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function halfHourOptions(fromHour: number, toHour: number, include?: string): [string, string][] {
  const vals = new Set<string>();
  for (let m = fromHour * 60; m <= toHour * 60; m += 30) vals.add(formatHM(m));
  if (include) vals.add(include);
  return [...vals].sort().map((hm) => [hm, clock(hm)]);
}

let newDayOff: DayOff = { start: "", end: "" };      // the dates picked, kept when the page renders again

function daysOffBlock(s: Schedule, ctx: SettingsCtx): HTMLElement {
  const day = (d: string) => new Date(d + "T12:00:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric", year: "numeric" });
  const text = (o: DayOff) => o.start === o.end ? day(o.start) : `${day(o.start)} to ${day(o.end)}`;
  const today = localToday();
  const saveDays = (days: DayOff[], done: string) => save("days-off", ctx, () => api.setDaysOff(days), done);
  const pick = (label: string, key: "start" | "end") => h("input", { type: "date", "aria-label": label, value: newDayOff[key], min: today,
    "data-focus": `days-off-${key}`, onchange: (e: Event) => {
      newDayOff = { ...newDayOff, [key]: (e.target as HTMLInputElement).value };
      ctx.rerender();
    } });
  const added = { start: newDayOff.start, end: newDayOff.end || newDayOff.start };
  return h("div", { class: "set-workday" },
    h("div", { class: "set-label" }, "Days off"),
    h("p", { class: "set-sub" }, "On these days there is no scheduled sweep, no morning plan and no reminder. Follow-up dates and Wrap my day skip them. Run now still works."),
    ...s.days_off.filter((o) => o.end >= today).map((o) => h("div", { class: "set-f" }, h("span", {}, text(o)),
      h("button", { type: "button", class: "link-btn", disabled: busy === "days-off", "aria-label": `Remove ${text(o)}`,
        onclick: () => void saveDays(s.days_off.filter((x) => x !== o), `${text(o)}: not a day off now.`) }, "Remove"))),
    h("div", { class: "set-f" }, pick("First day off", "start"), h("span", {}, "to"), pick("Last day off", "end"),
      h("button", { type: "button", class: "ghost small-btn", disabled: busy === "days-off" || !added.start || added.end < added.start,
        onclick: () => {
          newDayOff = { start: "", end: "" };
          void saveDays([...s.days_off, added], `Day${added.start === added.end ? "" : "s"} off: ${text(added)}.`);
        } }, "Add")));
}

function scheduleSection(s: Schedule, ctx: SettingsCtx): HTMLElement {
  const cost = data!.cost;
  const w = data!.workday;
  const change = (patch: Partial<Schedule>) => {
    const next = { every: s.every, start: s.start, end: s.end, days: s.days, ...patch };
    if (next.end < next.start) next.end = next.start;
    void save("schedule", ctx, () => api.setSchedule(next),
      s.installed ? "Schedule saved. The Mac uses the new hours from now on." : "Schedule saved.");
  };
  const changeWorkday = (patch: Partial<Pick<WorkdaySettings, "start" | "end" | "lunch_start" | "lunch_minutes">>, done: string) => {
    const next = { ...patch };
    const startM = parseHM(next.start ?? w.start);
    const endM = parseHM(next.end ?? w.end);
    if (endM - startM < 120) {
      next.end = formatHM(Math.min(23 * 60, startM + 120));
    }
    void save("workday", ctx, () => api.setWorkday(next), done);
  };
  const select = (label: string, value: string | number, options: [string | number, string][], onPick: (v: string) => void) =>
    setSelect("schedule", label, value, options, onPick);
  const hours: [number, string][] = Array.from({ length: 18 }, (_, n) => n + 5).map((x) => [x, hourLabel(x)]);
  const controls = h("div", { class: "set-sched-form" },
    h("div", { class: "set-f" }, h("label", {}, "Sweep"),
      select("How often", s.every, [[1, "Every hour"], [2, "Every 2 hours"], [3, "Every 3 hours"], [4, "Every 4 hours"]],
        (v) => change({ every: Number(v) }))),
    h("div", { class: "set-f" }, h("label", {}, "From"),
      select("First sweep", s.start, hours.filter(([x]) => x <= 20), (v) => change({ start: Number(v) })),
      h("span", {}, "to"),
      select("Last sweep", s.end, hours.filter(([x]) => x >= s.start), (v) => change({ end: Number(v) }))),
    h("div", { class: "set-f" }, h("label", {}, "On"),
      select("Days", s.days, [["weekdays", "Weekdays"], ["every day", "Every day"]], (v) => change({ days: v as Schedule["days"] }))),
    h("div", { class: "set-f" }, h("label", {}, "Cap"),
      setSelect("weekly-cap", "Weekly cap", cost.weekly_cap ?? 0,      // a cap set another way joins the choices
        [[0, "No weekly cap"], ...[...new Set([10, 20, 30, 50, 75, 100, cost.weekly_cap ?? 0])].filter(Boolean)
          .sort((a, b) => a - b).map((v): [number, string] => [v, `$${num(v)} a week`])],
        (v) => void save("weekly-cap", ctx, () => api.setWeeklyCap(Number(v) || null),
          Number(v) ? `Weekly cap: $${num(Number(v))}. Sweeps pause when this week's runs cost that much.` : "No weekly cap.")
          .then(ctx.weeklyCapChanged))),
    h("div", { class: "set-sub" }, `${s.hours.length * (s.days === "weekdays" ? 5 : 7)} runs a week.`),
    h("div", { class: "set-sub", title: "Every TodoHub run since Monday: sweeps, captures, plans, notes, wrap-ups, "
      + "Block time and session names. The cost is Claude Code's figure at Anthropic's public prices: what you pay depends on your Claude plan. "
      + "Antigravity reports no cost." },
      `This week: ${usd(cost.week_usd)}${cost.weekly_cap ? ` of $${num(cost.weekly_cap)}` : ""}.`));

  const cols = Array.from({ length: s.end - s.start + 1 }, (_, n) => s.start + n);
  const grid = h("div", { class: "set-week", style: `grid-template-columns: 30px repeat(${cols.length}, minmax(0, 1fr))` },
    h("span"), ...cols.map((c) => h("span", { class: "set-week-h" }, String(parseInt(hourLabel(c))))),
    ...DAYS.flatMap((day, n) => {
      const weekday = n < 5;
      const runs = weekday || s.days === "every day";
      return [h("span", { class: "set-week-d" }, day), ...cols.map((c) => {
        const run = runs && s.hours.includes(c);
        const kind = !run ? "" : weekday && c === s.plan_hour ? " plan"
          : weekday && c === s.note_hour ? " note"
          : weekday && c === s.wrapup_hour ? " wrap" : " on";
        return h("i", { class: `set-cell${kind}`, title: run ? `${day} ${hourLabel(c)}${kind === " plan" ? ": sweep and morning plan"
          : kind === " note" ? ": sweep and midday note"
          : kind === " wrap" ? ": sweep and wrap-up" : ": sweep"}` : "" });
      })];
    }));
  const notes: string[] = [];
  if (s.plan_hour === null) {
    notes.push(`No sweep between ${hourLabel(w.plan_start_hour)} and ${hourLabel(w.plan_end_hour)}, so the morning plan won't come on its own: use ↻ Re-plan on Today.`);
  }
  if (s.note_hour === null) {
    notes.push(`No sweep between ${hourLabel(w.note_hour)} and ${hourLabel(w.wrapup_hour)}, so the midday note won't come on its own: use ↻ Redo on Today.`);
  }
  if (s.wrapup_hour === null) {
    notes.push(`No sweep at ${hourLabel(w.wrapup_hour)} or later, so the wrap-up won't come on its own: use Ask ${activeAgentName()} to wrap up on Today.`);
  }
  if (data!.agent.provider === "antigravity") {
    notes.push("Antigravity runs don't report USD cost; the weekly cap only counts runs with a reported cost.");
  }

  const startOptions = halfHourOptions(5, 13, w.start);
  const minEndM = parseHM(w.start) + 120;
  const endOptions = halfHourOptions(10, 23, w.end).filter(([hm]) => parseHM(hm) >= minEndM);
  const lunchLengths: [number, string][] = [
    [0, "No lunch"],
    ...[...new Set([30, 45, 60, 90, w.lunch_minutes])].filter((m) => m > 0).sort((a, b) => a - b)
      .map((m): [number, string] => [m, formatDuration(m)]),
  ];
  const lunchStartOptions = halfHourOptions(10, 15, w.lunch_start);
  const workdayBlock = h("div", { class: "set-workday" },
    h("div", { class: "set-label" }, "Working hours and lunch"),
    h("p", { class: "set-sub" }, "Your morning plan, midday note, wrap-up, Today's free time, and Block time all follow these hours."),
    h("div", { class: "set-workday-rows" },
      h("div", { class: "set-f" }, h("label", {}, "Workday"),
        setSelect("workday", "Workday start", w.start, startOptions,
          (v) => changeWorkday({ start: v }, "Working hours saved.")),
        h("span", {}, "to"),
        setSelect("workday", "Workday end", w.end, endOptions,
          (v) => changeWorkday({ end: v }, "Working hours saved."))),
      h("div", { class: "set-f" }, h("label", {}, "Lunch"),
        setSelect("workday", "Lunch length", w.lunch_minutes, lunchLengths,
          (v) => changeWorkday({ lunch_minutes: Number(v) }, Number(v) ? "Lunch saved." : "Lunch turned off.")),
        w.lunch_minutes > 0 ? h("span", {}, "at") : "",
        w.lunch_minutes > 0 ? setSelect("workday", "Lunch start", w.lunch_start, lunchStartOptions,
          (v) => changeWorkday({ lunch_start: v }, "Lunch saved.")) : "")),
    h("p", { class: "set-sub set-workday-windows" },
      `Plan ${hourLabel(w.plan_start_hour)}–${hourLabel(w.plan_end_hour)} · midday note ${hourLabel(w.note_hour)}–${hourLabel(w.wrapup_hour)} · wrap-up from ${hourLabel(w.wrapup_hour)}.`));

  const install = !s.supported ? h("div", { class: "banner warn" }, "The schedule needs macOS; sweeps here run only when you click Run now.")
    : !s.installed ? h("div", { class: "banner warn set-install" },
        h("span", {}, "The schedule isn't set up on this Mac, so sweeps only run when you start one."),
        h("button", { type: "button", class: "primary small-btn", disabled: busy === "install",
          onclick: () => void save("install", ctx, () => api.installSchedule(), "Schedule set up on this Mac") },
          busy === "install" ? "Setting up…" : "Set it up"))
    : "";
  return card("schedule", "Schedule", "When the sweep runs on its own. If the Mac is asleep, the run happens when it wakes.", "",
    install,
    cost.paused ? h("div", { class: "banner warn" }, `${cost.paused} To sweep before then, raise the cap.`) : "",
    h("div", { class: "set-sched" }, controls,
      h("div", {}, grid,
        h("div", { class: "set-legend" },
          s.plan_hour !== null ? h("span", {}, h("i", { class: "set-cell plan" }), "with morning plan") : "",
          s.note_hour !== null ? h("span", {}, h("i", { class: "set-cell note" }), "with midday note") : "",
          h("span", {}, h("i", { class: "set-cell on" }), "sweep"),
          s.wrapup_hour !== null ? h("span", {}, h("i", { class: "set-cell wrap" }), "with wrap-up") : ""))),
    ...notes.map((n) => h("p", { class: "set-sub set-note" }, n)),
    workdayBlock, daysOffBlock(s, ctx));
}

// ---- agent tools --------------------------------------------------------------------------------
function toolIcon(on: boolean): SVGElement {
  return svg("svg", { class: `set-tool-ico${on ? " on" : ""}`, viewBox: "0 0 18 18", width: 18, height: 18, "aria-hidden": "true" },
    svg("circle", { cx: 9, cy: 9, r: on ? 9 : 8.25 }), ...(on ? [svg("path", { d: "M5.3 9.3l2.5 2.5 5-5.2" })] : []));
}

function toolsSection(ctx: SettingsCtx): HTMLElement {
  const meta = ctx.meta();
  const hint = "The apps that start an AI agent on an issue or a pull request.";
  if (!meta) return card("tools", "Agent tools", hint, "", h("p", { class: "set-sub" }, "Loading…"));
  return card("tools", "Agent tools", hint, "",
    h("div", { class: "set-tool-list" }, ...agentTools(meta, data!.start.repos.length > 0)
      .filter((t) => data!.sides.dev_tools || isDesktopTool(t.key)).map((t) =>       // You → Dev tools
      h("div", { class: `set-tool${t.on ? "" : " off"}` }, toolIcon(t.on),
        h("div", {}, h("div", { class: "set-src-name" }, t.name), h("div", { class: "set-sub" }, t.on ? `On · ${t.shows}` : t.off)),
        h("span", { class: "set-sub" }, t.on ? t.prompts : "")))),
    data!.sides.dev_tools ? textField(ctx, "periscope-url", "Periscope URL",
      h("p", { class: "set-sub" }, "Where periscope listens on this Mac. It turns on Start in periscope. Empty: off. ↵ saves."),
      data!.start.periscope_url, "http://127.0.0.1:17374", async (url) => {
        const saved = await api.setPeriscope(url);
        void ctx.metaChanged();
        return saved;
      }) : "");
}

// ---- repos and prompts --------------------------------------------------------------------------
let repoPath = "";                   // the + Add field's text, kept across re-renders
let repoError = "";                  // why the last + Add failed, shown under the field
const promptDrafts: Partial<Record<"code" | "review" | "chat", string>> = {};   // typed, not saved yet; kept across re-renders

async function addRepo(ctx: SettingsCtx) {
  if (!repoPath.trim() || busy) return;
  busy = "repo-add";
  repoError = "";
  ctx.rerender();
  try {
    data = await api.addRepo(repoPath.trim());
    api.count("settings_start");
    repoPath = "";
    ctx.metaChanged();
  } catch (e) {
    repoError = e instanceof ApiError ? e.message : String(e);
  } finally {
    busy = "";
    ctx.rerender();
  }
}

function removeRepo(r: { repo: string; label: string }, ctx: SettingsCtx) {
  void save(`repo-${r.repo}`, ctx, async () => {
    const s = await api.removeRepo(r.repo);
    ctx.metaChanged();
    return s;
  }, `${r.label} removed`);
}

function promptField(kind: "code" | "review" | "chat", title: string, hint: string, ctx: SettingsCtx): HTMLElement {
  const s = data!.start;
  const [value, fallback] = {
    code: [s.code_prompt, s.default_code_prompt],
    review: [s.review_prompt, s.default_review_prompt],
    chat: [s.chat_prompt, s.default_chat_prompt],
  }[kind];
  const key = `prompt-${kind}`;
  const box = h("textarea", {
    class: "set-input set-prompt", rows: 4, value: promptDrafts[kind] ?? value, "aria-label": title, "data-edit": key, readOnly: busy === key,
    oninput: () => { promptDrafts[kind] = box.value; },
  });
  const saveBtn = h("button", {
    type: "button", class: "ghost small-btn", disabled: busy === key, "aria-label": `Save the ${title.toLowerCase()}`,
    onclick: () => void save(key, ctx, async () => {
      const saved = await api.setPrompt(kind, box.value);
      delete promptDrafts[kind];
      return saved;
    }, `${title} saved`),
  }, busy === key ? "Saving…" : "Save");
  const reset = value !== fallback ? h("button", {
    type: "button", class: "link-btn small", "aria-label": `Reset the ${title.toLowerCase()} to default`,
    onclick: () => void save(key, ctx, async () => {
      const saved = await api.setPrompt(kind, "");
      delete promptDrafts[kind];
      return saved;
    }, `${title} back to the default`),
  }, "Reset to default") : "";
  return h("div", { class: "set-start-part" },
    h("div", { class: "set-label" }, title), h("p", { class: "set-sub" }, hint),
    box, h("div", { class: "set-row-inline" }, saveBtn, reset));
}

function startSection(ctx: SettingsCtx): HTMLElement {
  const s = data!.start;
  const field = h("input", {
    type: "text", class: "set-input set-repo-field", value: repoPath, placeholder: "~/code/api",
    "aria-label": "Path to a repo", "data-edit": "repo-path",
    oninput: (e: Event) => {
      repoPath = (e.target as HTMLInputElement).value;
      if (repoError) { repoError = ""; ctx.rerender(); }
    },
    onkeydown: (e: KeyboardEvent) => {
      // keyCode 229: WebKit's Enter that commits an IME composition, with isComposing false.
      if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); void addRepo(ctx); }
    },
  });
  const rows = s.repos.map((r) => h("div", { class: "set-repo" },
    h("span", { class: "set-repo-path" }, r.label),
    h("button", { type: "button", class: "link-btn danger-link set-remove", disabled: busy === `repo-${r.repo}`,
      "aria-label": `Remove ${r.label}`, onclick: () => removeRepo(r, ctx) },
      busy === `repo-${r.repo}` ? "Removing…" : "Remove")));
  const dev = data!.sides.dev_tools;      // Settings → You → Dev tools: repos and code prompts
  return card("start", "Repos and prompts",
    "Where an agent works, and what it gets. In the prompts, {identifier}, {title} and {url} become the issue's.",
    "",
    dev ? h("div", { class: "set-start-part" },
      h("div", { class: "set-label" }, "Repos"),
      h("p", { class: "set-sub" }, s.repos.length ? "An agent works in a new worktree next to the repo you pick."
        : "Add a repo to turn on the agent tools that need one."),
      rows.length ? h("div", { class: "set-repo-list" }, ...rows) : "",
      h("div", { class: "set-row-inline" }, field,
        h("button", { type: "button", class: "ghost small-btn", "data-focus": "repo-add", disabled: busy === "repo-add", onclick: () => void addRepo(ctx) },
          busy === "repo-add" ? "Adding…" : "+ Add")),
      repoError ? h("p", { class: "set-sub bad", role: "alert" }, repoError) : "") : "",
    dev ? promptField("code", "Code prompt", "What an agent gets when you start it on an issue.", ctx) : "",
    dev ? promptField("review", "Review prompt",
      "What an agent gets when you start it on a pull request. {pr} becomes the PR's link. For a PR with no Linear issue, each sentence that names {identifier}, {title} or {url} is left out.", ctx) : "",
    dev ? h("div", { class: "set-start-part" },
      h("div", { class: "set-label" }, "Session comment"),
      h("p", { class: "set-sub" }, "Start in periscope and Start in Claude Code add a comment to the Linear issue: the start time, the email of the "
        + "Claude account and the session ID. Off: only this Mac keeps the session, and Resume in periscope still offers it."),
      h("label", { class: "set-row-inline" },
        h("input", { type: "checkbox", class: "set-check", checked: s.session_comment, disabled: busy === "session-comment",
          onchange: () => void save("session-comment", ctx, () => api.setSessionComment(!s.session_comment),
            s.session_comment ? "A start adds no comment." : "A start adds a comment to the issue.") }),
        "Add a comment to the issue")) : "",
    promptField("chat", "Chat prompt", "What a new chat gets, for an agent tool that opens a chat. It cannot start with /.", ctx));
}

// ---- notifications ------------------------------------------------------------------------------
const NOTIFY_MODES: [NotificationMode, string][] = [
  ["each", "As they happen"],
  ["digest", "One daily digest"],
  ["off", "Off"],
];
const DIGEST_HOURS = Array.from({ length: 16 }, (_, i) => i + 6);

function notificationsSection(ctx: SettingsCtx): HTMLElement {
  const n = data!.notifications;
  const set = (change: Partial<NotificationSettings>, done: string) =>
    void save("notifications", ctx, () => api.setNotifications(change), done);
  const toggle = (key: "sweep" | "morning" | "evening" | "source_fail", label: string, sub: string) =>
    h("label", { class: "set-side", title: sub },
      h("input", {
        type: "checkbox", class: "set-check", checked: n[key], disabled: busy === "notifications",
        "data-focus": `notify-${key}`,
        onchange: () => set({ [key]: !n[key] }, `${label} ${n[key] ? "off" : "on"}.`),
      }),
      h("span", {}, h("b", {}, label), h("span", { class: "set-sub" }, ` · ${sub}`)));
  const modeBar = h("span", { class: "segmented", role: "group", "aria-label": "Notification delivery" },
    ...NOTIFY_MODES.map(([id, label]) => h("button", {
      type: "button", class: `seg${n.mode === id ? " on" : ""}`, "aria-pressed": String(n.mode === id),
      disabled: busy === "notifications", "data-focus": `notify-mode-${id}`,
      onclick: () => { if (n.mode !== id) set({ mode: id }, `Notifications: ${label.toLowerCase()}.`); },
    }, label)));

  const w = data!.workday;
  const details = n.mode === "each"
    ? h("div", { class: "set-notify-body" },
        toggle("sweep", "New tasks after a sweep", "after a sweep adds tasks to the Inbox"),
        toggle("morning", "Morning brief", `weekdays at ${hourLabel(w.morning_notice_hour)}, pointing to your morning plan`),
        toggle("evening", "Evening wrap-up", `weekdays at ${hourLabel(w.dusk_hour)}, to wrap up the day`),
        toggle("source_fail", "Failing sources", "when a source fails two sweeps in a row, at most once a day"))
    : n.mode === "digest"
      ? h("div", { class: "set-notify-body" },
          h("div", { class: "set-row-inline" },
            h("label", { for: "set-notify-digest-hour", class: "set-sub" }, "Send at"),
            h("select", {
              id: "set-notify-digest-hour", class: "set-select", disabled: busy === "notifications",
              "data-focus": "select-notifications-digest-hour",
              onchange: (e: Event) => {
                const hr = Number((e.target as HTMLSelectElement).value);
                set({ digest_hour: hr }, `Daily digest at ${hourLabel(hr)}.`);
              },
            }, ...DIGEST_HOURS.map((v) => h("option", { value: String(v), selected: v === n.digest_hour }, hourLabel(v))))),
          h("p", { class: "set-sub set-notify-note" }, "One Mac notification a day with your Inbox count, urgent tasks, and any failing sources."))
      : h("p", { class: "set-sub set-notify-body" }, "No Mac notifications. The menu bar still shows your Inbox count.");

  return card("notifications", "Notifications",
    "Mac notifications from TodoHub. The menu bar always shows your Inbox count.", "",
    modeBar,
    details);
}

// ---- updates ------------------------------------------------------------------------------------
let upToDate = false;                // the last Check for updates found no newer release
let checkError = "";                 // or why it failed

async function checkForUpdatesNow(ctx: SettingsCtx) {
  busy = "updates";
  upToDate = false;
  checkError = "";
  ctx.rerender();
  try {
    upToDate = !(await checkForUpdate());
  } catch (e) {
    checkError = `Couldn't check: ${e instanceof Error ? e.message : String(e)}`;
  } finally {
    busy = "";
    ctx.rerender();
  }
}

function updatesSection(ctx: SettingsCtx): HTMLElement {
  const version = h("span", {}, update.version ? `TodoHub ${update.version}` : "TodoHub");
  if (!updatesOn) {
    return card("updates", "Updates", "Updates are off outside the installed app.", "", h("div", { class: "set-row-inline" }, version, reportButton()));
  }
  const result = update.ready ? `v${update.ready.version} is ready: see the bottom of the sidebar.`
    : checkError || (upToDate ? "You have the latest version." : "");
  return card("updates", "Updates",
    "TodoHub checks for a new release at launch and every hour, and shows it at the bottom of the sidebar.", "",
    h("div", { class: "set-row-inline" },
      version,
      h("button", { type: "button", class: "ghost small-btn", disabled: busy === "updates", onclick: () => void checkForUpdatesNow(ctx) },
        busy === "updates" ? "Checking…" : "Check for updates"),
      link("All releases", RELEASES_URL), reportButton()),
    result ? h("p", { class: "set-hint" }, result) : "");
}

// ---- team preset --------------------------------------------------------------------------------
function presetSection(ctx: SettingsCtx): HTMLElement {
  return card("preset", "Team preset",
    "One file with what a team shares: the team, its statuses and label types, the Team rule, the schedule and the prompts. "
      + "It has no keys and nothing about you. An import changes the sections above, and you see each change first.", "",
    h("div", { class: "set-row-inline" },
      h("button", { type: "button", class: "ghost small-btn", "data-focus": "export-preset", onclick: () => void exportPreset().catch(ctx.fail) }, "Export…"),
      h("button", { type: "button", class: "ghost small-btn", "data-focus": "import-preset", onclick: () => importPreset(async (done) => {
        await presetChanged(ctx);
        ctx.offerUndo(done, "your settings are as before the import", async () => { await api.undoPreset(); await presetChanged(ctx); });
      }) }, "Import…")));
}

async function presetChanged(ctx: SettingsCtx) {
  await loadSettings();
  await ctx.metaChanged();
  ctx.rerender();
}
