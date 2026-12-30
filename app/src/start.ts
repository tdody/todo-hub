// Start an agent on an issue, from its ⋯ menu, or on a pull request, from Review in To review. Start in periscope
// and Start in Claude Code open a popover with the repo, Linear's branch and the code prompt; Start asks
// periscope, or todo-hub, to start the agent on that branch. In periscope, the Agent row picks the agent. For a
// review ticket, Start in periscope's popover selects one of its PRs, and periscope checks the PR out in place of
// the branch. Start in Cursor opens the same popover as Start in Claude Code: ↵ copies the prompt, then todo-hub
// opens the worktree in Cursor's Agent window with the prompt. Start in Antigravity CLI opens it too, and todo-hub
// starts agy in a terminal. Start in Claude Desktop opens a new chat with the chat prompt. Start in Antigravity
// Desktop copies that prompt and opens the app. Review's popover picks periscope or Claude Code, a repo of the PR and
// the review prompt, and Start checks the PR out there. Open in periscope, in Mine, opens the same popover on your PR's
// branch when no Claude is on it. Periscope's toast has Show, which brings periscope to the front with that pane
// selected.
import { explained } from "./explain-text";
import { api } from "./api";
import type { AgentRow, AgentProvider, DesktopTool, Issue, Meta, PeriscopePr, PeriscopeSession, PeriscopeStart, PullRequest, PullStartOptions, StartOptions, StartTarget, WorktreeStart } from "./api";
import { copyText, h } from "./dom";
import type { Child } from "./dom";
import type { UsageEvent } from "./usage";
import { when } from "./issues";

export interface StartCtx {
  render: () => void;
  toast: (message: string, action?: { label: string; run: () => void }) => void;
  fail: (e: unknown) => void;
  markStarted: (i: Issue) => void;
}

interface Fields {
  repo: string;
  prompt: string;
  agent: AgentProvider | null;          // the picked agent (periscope only)
  starting: boolean;
}

interface Popover extends Fields {
  issueId: string;
  target: StartTarget;
  options: StartOptions | null;         // null while they load
  pr: PeriscopePr | null;               // the selected PR (periscope only); null starts on the branch
  branch: string;
  promptEdited: boolean;                // you typed in the prompt: a PR change keeps it
  resume: boolean;                      // Resume is selected: open the issue's session again (periscope only)
}

interface Review extends Fields {
  pull: PullRequest;
  options: PullStartOptions | null;     // null while they load
  target: StartTarget | null;           // null: no target that is on has the PR's repo
  mineStart: MineStart | null;          // your PR, from Mine: start on its branch; null: a review, on pr-<N>
}

/** Your PR's branch, and what to do with the pid of the Claude that a start gives. */
interface MineStart { branch: string; started: (pid: string) => void }

const TARGET_NAME: Record<StartTarget, string> = { periscope: "periscope", "claude-code": "Claude Code", cursor: "Cursor", "antigravity-cli": "Antigravity CLI" };
const START_EVENT: Record<StartTarget | DesktopTool, UsageEvent> = {
  periscope: "start_in_periscope", "claude-code": "start_in_claude_code", cursor: "start_in_cursor",
  "antigravity-cli": "start_in_antigravity_cli", "claude-desktop": "start_in_claude_desktop",
  "antigravity-desktop": "start_in_antigravity_desktop",
};

let ctx: StartCtx;
let popover: Popover | null = null;         // an issue's
let review: Review | null = null;           // a pull request's; at most one of the two is open
// `${target}:${issueId}` or `${target}:${PR url}` while a start request runs, even if its popover is closed
const runningStarts = new Set<string>();

export function setupStart(c: StartCtx) {
  ctx = c;
}

const hasPopover = () => popover !== null || review !== null;

/** The popover is on the page. A refresh can take its issue or PR off the page; the keys then go back to it. */
export function isStartOpen(): boolean {
  return hasPopover() && document.querySelector(".start-pop") !== null;
}

/** A tab switch takes the popover off the page; the switch renders, so this does not. */
export function forgetStart() {
  popover = review = null;
}

export function closeStart() {
  if (!hasPopover()) return;
  const issueId = popover?.issueId;
  forgetStart();
  ctx.render();
  // The ⋯ that opened it gets the focus back: the menu item that was clicked left the page with the menu.
  if (issueId) document.querySelector<HTMLElement>(`[data-focus="more-${CSS.escape(issueId)}"]`)?.focus();
}

/** A pointer down outside the popover closes it in place, not by a re-render, so the click still
 *  lands on its target. */
export function dismissStart(target: Element) {
  if (!hasPopover() || target.closest?.(".start-pop")) return;
  forgetStart();
  document.querySelector(".start-pop")?.remove();
}

function closeMenu(e: Event) {
  (e.currentTarget as HTMLElement).closest("details")?.removeAttribute("open");
}

/** An agent tool, for the ⋯ menu and Settings → Agent tools: ``off`` says why it is off. */
export interface AgentTool {
  key: StartTarget | DesktopTool;
  name: string;
  on: boolean;
  off: string;
  shows: string;                        // where its start items are
  prompts: string;                      // the Settings prompts it uses
  note?: string;                        // what the ⋯ menu says before the click
}

export const isDesktopTool = (key: AgentTool["key"]) => key === "claude-desktop" || key === "antigravity-desktop";

/** The agent tools, A to Z, for the ⋯ menu and Settings. ``hasRepos``: Settings lists a repo. */
export function agentTools(meta: Meta | null, hasRepos: boolean): AgentTool[] {
  const addRepo = "Add a repo under Repos and prompts.";
  return [
    { key: "antigravity-cli", name: "Antigravity CLI", on: !!meta?.antigravity_cli && hasRepos,
      off: meta?.antigravity_cli ? `Installed. ${addRepo}` : "Not installed.", shows: "⋯ menu", prompts: "Code prompt" },
    { key: "antigravity-desktop", name: "Antigravity Desktop", on: !!meta?.antigravity_desktop, off: "Not installed.",
      shows: "⋯ menu", prompts: "Chat prompt", note: "copies the prompt" },
    { key: "claude-code", name: "Claude Code", on: hasRepos, off: addRepo, shows: "⋯ menu, Review",
      prompts: "Code and review prompts" },
    { key: "claude-desktop", name: "Claude Desktop", on: !!meta?.claude_desktop, off: "Not installed.", shows: "⋯ menu",
      prompts: "Chat prompt" },
    // Cursor opens a worktree of a Settings repo.
    { key: "cursor", name: "Cursor", on: !!meta?.cursor && hasRepos, off: meta?.cursor ? `Installed. ${addRepo}` : "Not installed.",
      shows: "⋯ menu", prompts: "Code prompt" },
    { key: "periscope", name: "periscope", on: !!meta?.periscope, off: "Off: set the Periscope URL below.",
      shows: "⋯ menu (p), Review, Open in periscope", prompts: "Code and review prompts" },
  ];
}

/** The ⋯ menu's start items that are on, under one heading. Each item's name for a screen reader is the whole action.
 *  p clicks Start in periscope through paneKey (data-pane="periscope"). */
export function startItems(i: Issue, meta: Meta | null): HTMLElement[] {
  const items = agentTools(meta, !!meta?.claude_code).filter((t) => t.on).map(({ key, name, note }) => h("button", {
    type: "button", "aria-label": `Start in ${name}${note ? `, ${note}` : ""}`, ...(key === "periscope" ? { "data-pane": "periscope" } : {}),
    onclick: (e: Event) => { closeMenu(e); void (isDesktopTool(key) ? openDesktop(i, key, name) : openFor(i, key)); },
  }, name, note ? h("span", { class: "muted small" }, note) : "", key === "periscope" ? h("kbd", {}, "p") : ""));
  return items.length ? [h("div", { class: "menu-head", "aria-hidden": "true", ...explained("start") }, "Start an agent in"), ...items] : [];
}

async function openDesktop(i: Issue, tool: DesktopTool, name: string) {
  const key = `${tool}:${i.id}`;
  if (runningStarts.has(key)) return;
  runningStarts.add(key);
  try {
    await api.startInDesktop(i.id, tool);
    api.count(START_EVENT[tool]);
    ctx.toast(tool === "claude-desktop" ? `Opened a chat for ${i.identifier} in ${name}`
      : `Opened ${name}. The prompt for ${i.identifier} is copied: pick the project, then paste it.`);
    ctx.markStarted(i);
  } catch (e) {
    ctx.fail(e);
  } finally {
    runningStarts.delete(key);
  }
}

/** Select ``pr`` (null: Linear's branch): its repo with a worktree already on pr-<N>, else its first repo,
 *  and its prompt; or the remembered repo and the code prompt. A prompt you typed stays. */
function selectPr(p: Popover, o: StartOptions, pr: PeriscopePr | null) {
  p.pr = pr;
  p.repo = pr ? pr.branch_worktrees[0] ?? pr.repos[0] : o.repo ?? "";
  if (!p.promptEdited) p.prompt = pr ? pr.prompt : o.prompt;
}

async function openFor(i: Issue, target: StartTarget) {
  if (popover?.issueId === i.id && popover.target === target) return;
  review = null;
  const mine: Popover = popover = { issueId: i.id, target, options: null, pr: null, repo: "", branch: "", prompt: "", agent: null,
    promptEdited: false, resume: false, starting: runningStarts.has(`${target}:${i.id}`) };
  ctx.render();
  try {
    const o = await (target === "periscope" ? api.periscopeOptions(i.id) : api.claudeCodeOptions(i.id));
    if (popover !== mine) return;     // closed, or opened again, meanwhile
    popover = { ...mine, options: o, branch: o.branch, agent: o.agent ?? null };
    selectPr(popover, o, o.prs?.[0] ?? null);
    ctx.render();
    const pop = document.querySelector<HTMLElement>(".start-pop");
    pop?.scrollIntoView({ block: "nearest" });
    pop?.querySelector<HTMLElement>(popover.repo ? ".start-go" : ".start-repo")?.focus();
  } catch (e) {
    if (popover === mine) closeStart();
    ctx.fail(e);
  }
}

/** Start can run: no start already running, and for a new session a repo, a PR or a branch, and a prompt. */
function canStart(p: Popover): boolean {
  if (p.starting) return false;
  return p.resume || (!!p.repo && (p.pr !== null || !!p.branch.trim()) && !!p.prompt.trim());
}

type StartResult = PeriscopeStart | WorktreeStart;

/** Run ``request`` as ``p``'s start in ``target`` for ``subject`` (an issue's ID or a PR's URL). The popover can be
 *  closed, or opened again, while it runs: ``openNow`` gives the one that is open for this start, if any. ``what``
 *  names the start in the toast. */
async function runStart(p: Fields, target: StartTarget, subject: string, openNow: () => Fields | null, what: string,
                        request: () => Promise<StartResult>): Promise<StartResult | null> {
  const key = `${target}:${subject}`, prompt = p.prompt;
  runningStarts.add(key);
  p.starting = true;
  ctx.render();
  try {
    const r = await request();
    if (openNow()) closeStart();
    if ("pid" in r) {
      ctx.toast(r.mode === "existing" ? `${what} is already open in periscope`
        : r.mode === "resumed" ? `Resumed ${what} in periscope` : `Started ${what} in periscope`,
        { label: "Show", run: () => void api.showInPeriscope(r.pid).catch(ctx.fail) });
    } else if (target === "cursor") {
      ctx.toast(`Opened ${what} in Cursor's Agent window, with the prompt. It is also copied.`, { label: "Copy again",
        run: () => void copyText(prompt).then((ok) => (ok ? ctx.toast("Prompt copied") : ctx.fail("Couldn't copy the prompt"))) });
    } else ctx.toast(`Started ${what} in ${TARGET_NAME[target]}`);
    for (const w of r.warnings) ctx.fail(w);
    return r;
  } catch (e) {
    const open = openNow();
    if (open) { open.starting = false; ctx.render(); }
    ctx.fail(e);
    return null;
  } finally {
    runningStarts.delete(key);
  }
}

async function start(i: Issue) {
  const p = popover;
  if (!p || p.issueId !== i.id || !canStart(p)) return;
  const { target, repo, prompt, pr, agent } = p, body = { repo, branch: p.branch, prompt };
  const session = p.resume ? p.options?.session : null;
  // Cursor also gets a copy, as the app cannot see its prompt link fail. Copy before the request: WebKit can refuse
  // a copy after an await.
  if (target === "cursor" && !(await copyText(prompt))) {
    ctx.fail("Couldn't copy the prompt. Cursor did not open.");
    return;
  }
  const started = await runStart(p, target, i.id, () => (popover?.issueId === i.id && popover.target === target ? popover : null),
    i.identifier, () => (session ? api.resumeInPeriscope(i.id, { session_id: session.id })
      : target !== "periscope" ? api.startInWorktree(i.id, target, body)
      : api.startInPeriscope(i.id, { agent: agent!, picked: agent !== p.options?.agent, ...(pr ? { repo, prompt, pr: pr.number } : body) })));
  if (!started) return;
  api.count(session ? "resume_in_periscope" : START_EVENT[target]);
  ctx.markStarted(i);
}

/** A start popover: its title, its fields, and ↵ (⌘↵ in the prompt) for ``run``. */
function frame(label: string, run: () => void, ...fields: Child[]): HTMLElement {
  const pop = h("div", {
    class: "start-pop", role: "dialog", "aria-label": label, tabindex: "-1",
    onkeydown: (e: KeyboardEvent) => {
      // keyCode 229: WebKit's Enter that commits an IME composition, with isComposing false.
      if (e.key !== "Enter" || e.isComposing || e.keyCode === 229) return;
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "BUTTON" || (tag === "TEXTAREA" && !e.metaKey && !e.ctrlKey)) return;
      e.preventDefault();
      run();
    },
  }, h("div", { class: "start-title" }, label), ...fields);
  // A screen reader reads the notes with the name: a disabled control, which they explain, cannot take the focus.
  const notes = [...pop.querySelectorAll<HTMLElement>(".start-hint, .start-wait")];
  notes.forEach((n, i) => { n.id = `start-note-${i}`; });
  pop.setAttribute("aria-describedby", notes.map((n) => n.id).join(" "));
  return pop;
}

function repoField(p: Fields, repos: { repo: string; label: string }[]): HTMLElement {
  return h("label", { class: "start-field" }, h("span", {}, "Repo"), h("select", {
    class: "start-input start-repo", "aria-label": "Repo", "data-focus": "start-repo", disabled: p.starting,
    onchange: (e: Event) => { p.repo = (e.target as HTMLSelectElement).value; ctx.render(); },
  },
    !p.repo && h("option", { value: "", selected: true, disabled: true }, "Pick a repo"),
    ...repos.map((r) => h("option", { value: r.repo, selected: r.repo === p.repo }, r.label))));
}

/** Read-only, not disabled, while starting: the field keeps the focus and the cursor. */
function promptField(p: Fields, typed: () => void): HTMLElement {
  return h("label", { class: "start-field top" }, h("span", {}, "Prompt"), h("textarea", {
    class: "start-input", rows: 4, value: p.prompt, "aria-label": "Prompt", "data-edit": "start-prompt",
    readOnly: p.starting, oninput: (e: Event) => { p.prompt = (e.target as HTMLTextAreaElement).value; typed(); },
  }));
}

function startButton(p: Fields, run: () => void, [idle, busy] = ["Start", "Starting…"]): HTMLButtonElement {
  return h("button", { type: "button", class: "td-btn primary start-go", "data-focus": "start-go", onclick: run },
    p.starting ? busy : idle, h("kbd", {}, "↵"));
}

function actions(p: Fields, go: HTMLElement): HTMLElement {
  return h("div", { class: "start-acts" },
    h("button", { type: "button", class: "td-btn start-cancel", "data-focus": "start-cancel", disabled: p.starting,
      onclick: () => closeStart() }, "Cancel", h("kbd", {}, "esc")),
    go);
}

/** A row of segments with one on. A click picks a segment and puts the focus on Start. */
function segmentRow(label: string,
                    segs: { text: string; on: boolean; focus: string; disabled: boolean; pick: () => void }[]): HTMLElement {
  return h("div", { class: "start-field" }, h("span", {}, label),
    h("span", { class: "segmented", role: "group", "aria-label": label }, ...segs.map((s) => h("button", {
      type: "button", class: `seg${s.on ? " on" : ""}`, "aria-pressed": String(s.on), "data-focus": s.focus, disabled: s.disabled,
      onclick: () => { s.pick(); ctx.render(); focusStart(); },
    }, s.text))));
}

/** The Agent row, when periscope can start more than one agent. */
function agentRow(p: Fields, agents: AgentRow["agents"] = []): HTMLElement | "" {
  return agents.length < 2 ? "" : segmentRow("Agent", agents.map(({ key, name }) => (
    { text: name, on: p.agent === key, focus: `start-agent-${key}`, disabled: p.starting, pick: () => { p.agent = key; } })));
}

/** The Session row and its hint: New, or Resume the issue's newest session. */
function sessionRows(p: Popover, s: PeriscopeSession, ident: string): HTMLElement[] {
  const day = new Date(s.created).toLocaleDateString([], { month: "short", day: "numeric" });
  return [
    segmentRow("Session", [false, true].map((resume) => ({ text: resume ? `Resume ${day}` : "New", on: p.resume === resume,
      focus: resume ? "start-resume" : "start-new", disabled: p.starting, pick: () => { p.resume = resume; } }))),
    h("p", { class: "start-hint" }, p.resume
      ? `Opens the ${day} conversation again, in the folder where it started. Periscope picks the Claude account.`
      : `${ident} has a session from ${when(s.created).replace(/^(Today|Yesterday)/, (w) => w.toLowerCase())}${s.email ? ` (${s.email})` : ""}.`),
  ];
}

/** The popover under the pane's ⋯, when it is open for ``i``. main.ts's keydown closes it on Esc and
 *  keeps the page's keys off the issue behind it. */
export function startPopover(i: Issue): HTMLElement | "" {
  const p = popover;
  if (!p || p.issueId !== i.id) return "";
  const label = `Start ${i.identifier} in ${TARGET_NAME[p.target]}`;
  const run = () => void start(i);
  const o = p.options;
  if (!o) return frame(label, run, h("p", { class: "start-wait" }, p.target === "periscope" ? "Asking periscope…" : "Loading…"));
  const pr = p.pr;
  const prs = o.prs ?? [];
  const prSelect = prs.length ? h("select", {
    class: "start-input", "aria-label": "PR", "data-focus": "start-pr", disabled: p.starting,
    onchange: (e: Event) => {
      const value = (e.target as HTMLSelectElement).value;
      selectPr(p, o, prs.find((x) => x.url === value) ?? null);
      ctx.render();
    },
  },
    ...prs.map((x) => h("option", { value: x.url, selected: x === pr }, x.label)),
    h("option", { value: "", selected: pr === null }, "None: start on the Linear branch")) : null;
  const worktreeHint = !pr ? ""
    : pr.branch_worktrees.includes(p.repo) ? `A worktree is already on pr-${pr.number}.`
    : "Periscope checks out the PR in a new worktree.";
  // A PR's repos are the ones whose origin is the PR's repo: another repo would fetch another PR.
  const repos = pr ? o.repos.filter((r) => pr.repos.includes(r.repo)) : o.repos;
  const go = startButton(p, run, p.resume ? ["Resume", "Resuming…"]
    : p.target === "cursor" ? ["Open in Cursor", "Opening…"] : undefined);
  // The session keeps its own folder and conversation: with Resume, the other rows do not apply.
  const session = o.session;
  const sessions = session ? sessionRows(p, session, i.identifier) : [];
  const branchHint = h("p", { class: "start-hint" });
  const newWorktreeHint = p.target === "periscope" ? "A new worktree, or the one already on this branch."
    : "A new worktree next to the repo, or the one already on this branch.";
  // Typing does not re-render: Start and the branch's hint follow the fields here.
  const update = () => {
    go.disabled = !canStart(p);
    const fromLinear = p.branch.trim() === o.branch;
    branchHint.textContent = fromLinear && o.branch_worktrees.includes(p.repo)
      ? "A worktree is already on this branch."
      : `${fromLinear ? "From Linear. " : ""}${newWorktreeHint}`;
  };
  update();
  // Read-only, not disabled, while starting: the field keeps the focus and the cursor.
  const branch = h("input", {
    type: "text", class: "start-input mono", value: p.branch, "aria-label": "Branch", "data-edit": "start-branch",
    readOnly: p.starting, oninput: (e: Event) => { p.branch = (e.target as HTMLInputElement).value; update(); },
  });
  if (p.resume) return frame(label, run, ...sessions, actions(p, go));
  const repoHint = !pr && p.repo && p.repo === o.repo ? o.hint : "";
  return frame(label, run,
    ...sessions,
    agentRow(p, o.agents),
    p.target === "cursor"
      ? h("p", { class: "start-hint lead" }, "Opens the worktree in Cursor's Agent window, with the prompt in a new chat. It also copies the prompt.") : "",
    o.pr_hint ? h("p", { class: "start-hint lead" }, o.pr_hint) : "",
    prSelect ? h("label", { class: "start-field" }, h("span", {}, "PR"), prSelect) : "",
    worktreeHint ? h("p", { class: "start-hint" }, worktreeHint) : "",
    repoField(p, repos),
    repoHint ? h("p", { class: "start-hint" }, repoHint) : "",
    pr ? "" : h("label", { class: "start-field" }, h("span", {}, "Branch"), branch),
    pr ? "" : branchHint,
    promptField(p, () => { p.promptEdited = true; update(); }),
    actions(p, go));
}

// ---- Review, in Pull requests → To review ------------------------------------------------------------
/** The targets that are on, in the order of Where. Review shows when there is one. */
export function reviewTargets(meta: Meta | null): StartTarget[] {
  return (["periscope", "claude-code"] as const).filter((t) => (t === "periscope" ? meta?.periscope : meta?.claude_code));
}

const targetsOf = (o: PullStartOptions) => Object.keys(o.targets) as StartTarget[];

/** Select ``target``, with its repo that has a worktree already on pr-<N>, else its first one. */
function selectTarget(r: Review, o: PullStartOptions, target: StartTarget) {
  const t = o.targets[target]!;
  r.target = target;
  r.repo = t.branch_worktrees[0] ?? t.repos[0].repo;
  r.starting = runningStarts.has(`${target}:${r.pull.url}`);
}

/** Focus Start, else Repo with no repo picked, else an empty prompt, else Cancel, else the popover. Called after a pick in a segment row re-renders it. */
function focusStart() {
  queueMicrotask(() => {
    const pop = document.querySelector<HTMLElement>(".start-pop");
    pop?.scrollIntoView({ block: "nearest" });
    const repo = pop?.querySelector<HTMLSelectElement>(".start-repo:not(:disabled)");
    const prompt = pop?.querySelector<HTMLTextAreaElement>("textarea:not([readonly])");
    (pop?.querySelector<HTMLElement>(".start-go:not(:disabled)") ?? (repo && !repo.value ? repo : null) ?? (prompt && !prompt.value.trim() ? prompt : null)
      ?? pop?.querySelector<HTMLElement>(".start-cancel:not(:disabled)") ?? pop)?.focus();
  });
}

/** ``ident`` is the Linear issue that the PR's row shows, or "". */
export async function openReview(pull: PullRequest, ident: string, mineStart: MineStart | null = null) {
  if (review?.pull.url === pull.url) return;
  popover = null;
  const mine: Review = review = { pull, options: null, target: null, repo: "", prompt: "", agent: null, starting: false, mineStart };
  ctx.render();
  focusStart();
  try {
    const o = await api.pullStartOptions(pull, ident, mineStart?.branch ?? "");
    if (review !== mine) return;      // closed, or opened for another PR, meanwhile
    mine.options = o;
    mine.prompt = o.prompt;
    mine.agent = o.targets.periscope?.agent ?? null;
    const usable = targetsOf(o).filter((t) => o.targets[t]!.repos.length);
    const target = usable.find((t) => runningStarts.has(`${t}:${pull.url}`)) ?? usable[0];
    if (target) selectTarget(mine, o, target);
    ctx.render();
    focusStart();
  } catch (e) {
    if (review === mine) closeStart();
    ctx.fail(e);
  }
}

/** Start can run: a target with a repo, and a prompt, and no start already running there. */
function canReview(r: Review): boolean {
  return !r.starting && r.target !== null && !!r.prompt.trim();
}

async function startReview() {
  const r = review;
  if (!r?.options || !r.target || !canReview(r)) return;
  const { pull, target, agent, mineStart } = r, { issue, targets } = r.options, body = { repo: r.repo, prompt: r.prompt, title: pull.title };
  const started = await runStart(r, target, pull.url,
    () => (review?.pull.url === pull.url && review.target === target ? review : null),
    `#${pull.number}`, () => (target === "claude-code" ? api.reviewInClaudeCode(pull, body)
      : api.reviewInPeriscope(pull, { ...body, agent: agent!, picked: agent !== targets.periscope?.agent, ticket: issue?.identifier ?? "", ticket_title: issue?.title ?? "",
          branch: mineStart?.branch ?? "" })));
  if (started) api.count(mineStart ? "start_pull_in_periscope" : target === "claude-code" ? "review_in_claude_code" : "review_in_periscope");
  // Mine's chip opens a Claude: an Antigravity pane does not go into it.
  if (mineStart && started && "pid" in started && (started.agent ?? "claude") === "claude") {
    mineStart.started(started.pid);
  }
}

/** The PR that Review's popover is open for. */
export const popoverPull = (): PullRequest | null => review?.pull ?? null;

/** Review's popover. The tab puts it under its PR's row. */
export function reviewPopover(): HTMLElement | "" {
  const r = review;
  if (!r) return "";
  const n = r.pull.number, o = r.options, mineStart = r.mineStart;
  const run = () => void startReview();
  if (!o) return frame(mineStart ? `Start #${n} in periscope` : `Review #${n}`, run, h("p", { class: "start-wait" }, "Loading…"));
  const targets = targetsOf(o), only = targets.length === 1;
  const go = startButton(r, run);
  const update = () => { go.disabled = !canReview(r); };
  update();
  const where = only ? "" : segmentRow("Where", targets.map((t) => ({ text: TARGET_NAME[t], on: r.target === t,
    focus: `start-${t}`, disabled: !o.targets[t]!.repos.length, pick: () => { if (t !== r.target) selectTarget(r, o, t); } })));
  const hintClass = only ? "start-hint lead" : "start-hint";      // under the title when there is no Where
  const selected = r.target && o.targets[r.target];
  const branch = mineStart?.branch ?? `pr-${n}`;
  const hint = !selected ? ""
    : selected.branch_worktrees.includes(r.repo) ? `A worktree is already on ${branch}.`
    : mineStart ? `Periscope makes a worktree on ${branch}, with its latest commits from GitHub.`
    : r.target === "periscope" ? "Periscope checks out the PR in a new worktree."
    : `A new worktree next to the repo, on pr-${n}.`;
  const reasons = targets.filter((t) => !o.targets[t]!.repos.length).map((t) => h("p", { class: `${hintClass} off` },
    o.targets[t]!.error || `No repo in ${t === "periscope" ? "periscope" : "Settings"} has ${r.pull.repo} as its origin.`));
  return frame(`${mineStart ? "Start" : "Review"} #${n}${only ? ` in ${TARGET_NAME[targets[0]]}` : ""}`, run,
    o.issue_hint ? h("p", { class: "start-hint lead" }, o.issue_hint) : "",
    where,
    hint ? h("p", { class: hintClass }, hint) : "",
    ...reasons,
    selected ? agentRow(r, selected.agents) : "",
    selected ? repoField(r, selected.repos) : "",
    selected ? promptField(r, update) : "",
    actions(r, go));
}
