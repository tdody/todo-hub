import { api, ApiError, backendUp, isOff, leaveDemo, needsSetup, startDemo, waitForBackend } from "./api";
import { demoUrl } from "./demo";
import { copyText, h, link, listWords, loadPref, modal, openUrl, pageHead, savePref, svg } from "./dom";
import type { Child } from "./dom";
import { closeDisconnectedPicker, closePicker, picker } from "./picker";
import type { Groups } from "./picker-filter";
import { isPaletteOpen, openPalette, PALETTE_LABEL, refreshPalette } from "./palette";
import type { PaletteItem } from "./palette";
import { emptyInboxText, runningText } from "./runs";
import { flatten, forest } from "./subtree";
import {
  cloneDisplay, compareIssues, displayDefaultKey, displayEquals, displayKey, DISPLAY_PROPS, displaySummary,
  groupIssues, groupOptionsFor, parseDisplay, PRIORITY_GROUPS, resolveGroup, resolveSubGroup, SORT_OPTIONS,
  savedName, sortDirTooltip,
} from "./display";
import type { DisplayConfig, DisplaySection, GroupBucket, GroupBy, SortBy, SubIssuesMode } from "./display";
import { countInsightsView, insightsKey, insightsView, invalidateInsights, showLog, showSweepHistory } from "./insights";
import { SIGNAL_NAME } from "./insights-signals";
import { clientPulls, copyBranch, countPullsView, listedPulls, loadPulls, pullsAwaitingReview, pullsCount, pullsKey, pullsView, selectedPull, setupPulls, showClientPulls, showPull } from "./pulls";
import { inTauri, macLocale, notifyOnce, onDesktopEvent, setTrayCount, startTab } from "./desktop";
import { applyTheme, currentTheme, nextTheme, onDaylightPhase, setTheme, themeIcon, themeLabel, themeOptions } from "./theme";
import { hideButton, setupSidebar, sidebarEdge, toggleSidebar } from "./sidebar";
import { daylightLocation, setDaylightLocation, sunTimes } from "./daylight";
import { activeAgentName, answerDaysOff, currentNotifications, currentSchedule, currentSides, currentWorkday, isDayOff, isWorkday, linearChoices, loadSettings, scrollToSection, SETTINGS_SECTIONS, settingsView } from "./settings";
import { briefNotice, dailyDigestNotice, sourceFailNotices, sweepNotice } from "./notifications";
import { openMultiBlockModal } from "./block-modal";
import { BLOCK_DURATIONS, blockLength, blockedIssueIds, blocksFromToday, fitFor as workdayFitFor, formatDuration, freeMinutesToday as workdayFreeMinutes, isBlocked, nextFreeSlot, nextHalfHour, planFit } from "./workday";
import { nudgeForTitle, recommendedStaleAction, STALE_ACTIONS, staleActionLabel, staleChipText, staleNudge, staleOutcomeText, stripIdentPrefix, suggestedLowerPriority } from "./stale";
import type { StaleAction } from "./stale";
import { byMeeting, inboxGroups, inboxRows, meetingId, meetingName } from "./meetings";
import type { InboxGroup } from "./meetings";
import type { SettingsCtx } from "./settings";
import { showMissionWrapup } from "./mission-wrapup";
import { showSetup } from "./setup";
import { isTourDue, openTour, planTour } from "./tour";
import { tourSteps } from "./tour-steps";
import { hoursStep } from "./hours";
import type { HoursCtx } from "./hours";
import { DEFAULT_MINUTES, nextWeek, weekAhead, weekText } from "./week";
import type { WeekAhead } from "./week";
import { reportButton } from "./report";
import { tenths } from "./hours-rows";
import { monday } from "./insights-range";
import { lockIcon, membersText } from "./teams";
import { byPerson, waitedDays, waitingRows } from "./waiting";
import type { WaitingRow } from "./waiting";
import { CATEGORIES, CATEGORY_NAME, categoryIcon, clientLogo, ensureLogos, groupMark, resetMissingLogos, taskAvatar } from "./avatars";
import type { Category } from "./avatars";
import { closedType, dueLabel, isInOwnProject, isoDay, isOpen, localToday, startMove, when } from "./issues";
import { clock, hourLabel, setLocale } from "./locale";
import { backFromSub, backLine, detailBody, details, focusSelectedRow, keepSub, loadDetail, PANE_KEYS, paneKey, paneView, postToUndoIn, rebuildKeepingPane,
  isSubOpen, setDescription, setupPane, titleField } from "./pane";
import { closeStart, dismissStart, forgetStart, isStartOpen, reviewTargets, setupStart, startItems, startPopover } from "./start";
import { renderMarkdown } from "./markdown";
import { installUpdate, KEYCHAIN_NOTE, RELEASES_URL, update, watchForUpdates } from "./update";
import { drawSky, icon as skyIcon } from "./sky";
import { blockerText, rememberBlocked } from "./blockers";
import { calendarHead, calendarKey, calendarView, countCalendarView, setupCalendar } from "./calendar";
import { drawMoons } from "./moons";
import type { Moon } from "./moons";
import type { Box as SkyBox, SkyDay } from "./sky";
import { explainMenu, makeRoom } from "./explain";
import { cardText, explained, ISSUE_TEXT } from "./explain-text";
import type { Action } from "./explain-text";
import { keyEvent } from "./usage";
import type { UsageEvent } from "./usage";

applyTheme();
import type { DayOff, ClientDates, ClientMeeting, AgendaEvent, ApproveIn, CardTeam, Teammate, BalanceStats, Blocker, Brief, Candidate, Checkin, DecidedItem, Handled, SourceOverview, Slip, Slips, CandidateEdit, DropReason, Issue, MuteKey, MuteRule, IssueEdit, IssuePreview, Meta, Milestone, Recap, Run, Source, Star, SubIssue, Subtask, Today, TodayItem, TodayStats, Yesterday, Waiting } from "./api";

type Tab = "inbox" | "today" | "client" | "internal" | "calendar" | "pulls" | "insights" | "settings";

const PRIORITIES = [
  { value: 1, name: "Urgent" },
  { value: 2, name: "High" },
  { value: 3, name: "Medium" },
  { value: 4, name: "Low" },
  { value: 0, name: "No priority" },
];
const SOURCE_NAME: Record<Source, string> = {
  slack: "Slack", gmail: "Email", grain: "Grain", calendar: "Calendar", linear: "Linear", github: "GitHub",
  hubspot: "HubSpot", manual: "Captured",
};
const DECIDED_PAGE = 50;                          // "Recently decided" rows shown at a time
const SCHEDULE_HOURS = [8, 10, 12, 14, 16];     // until the settings load
const KIND_NAME: Record<string, string | undefined> = {
  waiting: "Waiting on", close: "Looks done", comment: "Issue update", followup: "Follow up",
};

const FOLDED = "todohub.folded";        // the rows whose sub-issues are hidden in Client and Internal: "<id> <id>"

const BLOCKED = "todohub.blocked";      // your issues that had an open blocker, until you open them unblocked: "<id> <id>"

type TodaySort = "urgency" | "status" | "clientOrProject";
const TODAY_SORT = "todohub.todaySort";
const TODAY_SORTS: [TodaySort, string][] = [["urgency", "By urgency"], ["status", "By status"], ["clientOrProject", "By client or project"]];
function todaySortPref(): TodaySort {
  const v = loadPref(TODAY_SORT);
  return v === "status" || v === "clientOrProject" ? v : "urgency";
}

const state = {
  tab: "inbox" as Tab,
  filter: "",
  meta: null as Meta | null,
  candidates: [] as Candidate[],
  issues: [] as Issue[],
  issuesLoaded: false,
  doneThisWeek: [] as Issue[],        // yours, completed since Monday; the open ones are in issues
  doneWeekOpen: false,                // Client and Internal: the "done this week" fold
  blockers: null as Record<string, Blocker[]> | null,    // by issue id; null until Linear is read
  wasBlocked: new Set((loadPref(BLOCKED) ?? "").split(" ").filter(Boolean)),
  briefError: null as string | null,
  planReopen: false,
  weekOpen: false,         // the morning cover shows each issue of the Week ahead line
  inboxShowFields: new Set<number>(),
  today: [] as TodayItem[],
  showDecided: false,
  decided: null as { days: number; more: boolean; items: DecidedItem[] } | null,
  decidedShown: DECIDED_PAGE,
  recaps: [] as Recap[],
  recapOpen: null as string | null,   // the meeting whose recap the Inbox pane shows
  recapEdits: new Map<string, string>(),
  mutes: [] as MuteRule[],
  showMutes: false,
  selected: new Set<number>(),
  focus: null as number | null,
  run: {} as Run,
  drafts: new Map<number, ApproveIn>(),
  busy: new Set<string>(),
  error: null as string | null,
  brief: null as Brief | null,
  balance: null as BalanceStats | null,
  slips: null as Slips | null,
  slipsAt: 0,
  briefAt: 0,
  /** Per-section Display, Grouping, and Ordering settings, remembered on this Mac. */
  display: {      // Internal's can be saved under "dev"
    client: parseDisplay(loadPref(displayKey("client")), "client", loadPref("todohub.clientView")),
    internal: parseDisplay(loadPref(displayKey("internal")) ?? loadPref("todohub.display.dev"), "internal", loadPref("todohub.devView")),
    project: parseDisplay(loadPref(displayKey("project")), "project", loadPref("todohub.devView")),
  } as Record<DisplaySection, DisplayConfig>,
  displayDefault: {
    client: parseDisplay(loadPref(displayDefaultKey("client")), "client"),
    internal: parseDisplay(loadPref(displayDefaultKey("internal")) ?? loadPref("todohub.displayDefault.dev"), "internal"),
    project: parseDisplay(loadPref(displayDefaultKey("project")), "project"),
  } as Record<DisplaySection, DisplayConfig>,
  displayOpen: false,
  listSel: { client: null, internal: null, calendar: null } as Record<"client" | "internal" | "calendar", string | null>,   // the issue in the reading pane
  highlight: new Set<string>(),       // identifiers to pulse on the Client/Internal tab (goTab)
  highlightAt: 0,                     // when goTab set them (ms), so a re-render mid-way doesn't restart the pulse
  sourcesOpen: false,
  themeOpen: false,
  updateOpen: false,
  balanceOpen: false,                 // Today: the "behind this week" popover under a section's balance line
  planRiseAt: 0,                      // when the sunrise started (ms), so a re-render mid-way doesn't restart it
  wrapStats: null as TodayStats | null, // Wrap my day: today's issues opened, pull requests reviewed and merged
  wrapMoved: 0,                       // how many issues Wrap my day moved (⌘Z puts them back)
  nightAt: 0,                         // when Wrap my day opened the night cover (ms); 0 when it is closed
  nightFrom: 0,                       // the dusk's height then (px), which the cover opens from
  waiting: null as Waiting | null,    // Today's Waiting view: what Linear knows about it
  waitingOpen: false,
  waitingByPerson: false,
  waitingSel: null as string | null,
  todaySel: null as string | null,    // Today: the issue in the reading pane
  /** How Today orders the rows in each side, remembered on this Mac. */
  todaySort: todaySortPref(),
  todayOffOpen: false,                // Today: the "not on Today" fold (Claude's picks and late issues left out)
  todayDoneOpen: false,               // Today: the "done today" fold
  coverChecked: null as Set<string> | null, // the morning cover's checks, until Start my day
  coverApproved: new Set<string>(),   // the approved issues the cover has shown, so each gets its default check once
  yesterday: null as Yesterday | null, // the morning cover's moons (GET /api/yesterday)
  yesterdayFor: "",                   // the day they were read for: once a day
  yesterdayFailedAt: 0,               // when their last read failed (ms): the next one waits 5 minutes
  moonsAt: 0,                         // when the moons first showed that day (ms), so a redraw does not replay their entrance
  planRiseChecked: null as Set<string> | null, // what was checked at Start my day: the moons it lights during the sunrise
  allClients: false,                  // sidebar: list every client, not just the first few
  allProjects: false,                 // sidebar: list every Internal project, not just the first few
  pickedClient: null as string | null, // the client (Client tab) or project (Internal tab) the sidebar filtered to
  pickedProject: null as string | null, // a project from the sidebar: its Client and Internal issues together
  folded: new Set((loadPref(FOLDED) ?? "").split(" ").filter(Boolean)),   // rows whose sub-issues are hidden
};

const agentName = () => state.meta?.agent_short_name || activeAgentName();

// ---- formatting -----------------------------------------------------------------------------
function dueClass(due: string | null): string {
  if (!due) return "";
  const today = localToday();
  return due < today ? "overdue" : due === today ? "due-today" : "";
}

/** The next scheduled sweep, short enough for the sidebar: "4pm" today, else "Fri 8am". */
function nextSweep(): string {
  const d = nextSweepAt();
  if (!d) return "";
  const hour = hourLabel(d.getHours());
  return d.toDateString() === new Date().toDateString() ? hour
    : `${dayShort(isoDay(d))} ${hour}`;
}

function nextSweepAt(): Date | null {
  const now = new Date();
  const sched = currentSchedule();
  if ((sched && !sched.installed) || state.run.week_cost?.paused) return null;     // no schedule, or the weekly cap
  for (let add = 0; add < 400; add++) {        // days off can last a year
    const d = new Date(now);
    d.setDate(now.getDate() + add);
    if (((d.getDay() === 0 || d.getDay() === 6) && sched?.days !== "every day") || isDayOff(isoDay(d))) continue;
    for (const hour of sched?.hours ?? SCHEDULE_HOURS) {
      d.setHours(hour, 0, 0, 0);
      if (d > now) return d;
    }
  }
  return null;
}

// ---- toasts ---------------------------------------------------------------------------------
interface ToastAction { label: string; run: () => void; kbd?: string }

/** An error stays until you close it; the same error again takes its place. */
function toast(message: string, action?: ToastAction | ToastAction[], error = false, ms = 6000): HTMLElement {
  const box = document.querySelector(".toasts")!;
  const t = h("div", { class: `toast${error ? " error" : ""}`, role: error ? "alert" : null }, h("span", {}, message));
  const close = () => {
    const focused = t.contains(document.activeElement);
    t.remove();
    if (focused) focusSelectedRow();
  };
  for (const a of action ? [action].flat() : []) {
    t.append(h("button", { class: "ghost", onclick: () => { close(); a.run(); } },
      a.label, a.kbd ? h("kbd", {}, a.kbd) : ""));
  }
  if (error) {
    t.append(h("button", { type: "button", class: "icon", "aria-label": "Close", onclick: close }, "×"));
    [...box.children].find((x) => x.isEqualNode(t))?.remove();
  } else setTimeout(close, ms);
  box.append(t);
  return t;
}

// ---- undo -----------------------------------------------------------------------------------
// Every action that changes Linear or takes a card out of the Inbox offers Undo in its banner,
// and ⌘Z undoes the most recent ones, one at a time, for 10 minutes.
export interface UndoEntry { done: string; run: () => Promise<string | null | void>; at: number; banner?: HTMLElement }
const undoStack: UndoEntry[] = [];
const UNDO_FOR_MS = 10 * 60_000;
let undoing = false;

/** Show the banner for an action and remember how to reverse it. */
function offerUndo(message: string, done: string, run: () => Promise<string | null | void>, extra?: ToastAction): UndoEntry {
  const entry: UndoEntry = { done, run, at: Date.now() };
  undoStack.push(entry);
  if (undoStack.length > 20) undoStack.shift();
  entry.banner = toast(message, [...(extra ? [extra] : []), { label: "Undo", kbd: "⌘Z", run: () => void undo(entry) }],
    false, 9000);
  return entry;
}

/** ⌘Z or its banner can still undo ``entry``: it's on the stack and less than 10 minutes old. */
function canUndo(entry: UndoEntry): boolean {
  return undoStack.includes(entry) && Date.now() - entry.at < UNDO_FOR_MS;
}

async function undo(entry?: UndoEntry) {
  if (undoing) return;
  entry = entry ?? [...undoStack].reverse().find(canUndo);
  if (!entry || !canUndo(entry)) { toast("Nothing to undo"); return; }
  undoStack.splice(undoStack.indexOf(entry), 1);
  entry.banner?.remove();
  undoing = true;
  try {
    const note = await entry.run();
    api.count("undo");
    toast(`Undone: ${entry.done}`);
    if (note) toast(note);
  } catch (e) {
    undoStack.push(entry);        // keep it so ⌘Z can retry
    fail(e);
  } finally {
    undoing = false;
    render();
  }
}

/** Undo approvals and drops, the last one first: each candidate goes back to the Inbox, and each issue to its old
 *  status and its old place on Today. */
async function undoDecisions(ids: number[], reloadIssues: boolean): Promise<string | null> {
  const wasOnToday = state.today.map((t) => t.issue_id);
  const problems: string[] = [];
  const kept: string[] = [];
  for (const id of [...ids].reverse()) {
    try {
      const { warnings, kept_label } = await api.undo(id);
      problems.push(...warnings);
      if (kept_label) kept.push(kept_label);
    } catch (e) {
      problems.push(e instanceof ApiError ? e.message : String(e));
    }
  }
  await loadCandidates();
  if (reloadIssues && state.issuesLoaded) await loadIssues().catch(() => undefined);
  if (reloadIssues) {
    // Undo takes an issue off Today if For today put it there, and the morning cover unchecks it.
    await loadToday().catch(() => undefined);
    for (const id of wasOnToday) if (!state.today.some((t) => t.issue_id === id)) state.coverChecked?.delete(id);
  }
  for (const w of problems) toast(w, undefined, true);
  return kept.length ? `The client label${kept.length === 1 ? "" : "s"} ${kept.join(", ")} stay${kept.length === 1 ? "s" : ""} in Linear.` : null;
}

function fail(e: unknown) {
  toast(e instanceof ApiError ? e.message : String(e), undefined, true);
}

// ---- data -----------------------------------------------------------------------------------
async function loadCandidates() {
  const [pending, mutes, decided, recaps] = await Promise.all([api.candidates(),
    api.mutes().catch(() => state.mutes), api.decided().catch(() => state.decided), api.recaps().catch(() => state.recaps)]);
  state.recaps = recaps;
  state.decided = decided;
  state.candidates = byMeeting(pending).flat();
  state.mutes = mutes;
  const ids = new Set(pending.map((c) => c.id));
  for (const id of state.selected) if (!ids.has(id)) state.selected.delete(id);
  if (state.focus !== null && !ids.has(state.focus)) state.focus = null;
  setTrayCount(pending.length);
  const prefs = currentNotifications();
  const notice = prefs ? sweepNotice(state.run, pending, new Date(), prefs) : null;
  if (notice) void notifyOnce(notice);
}

async function loadIssues() {
  state.issues = await api.issues();
  state.issuesLoaded = true;
  void loadBlockers();
  void loadDoneThisWeek();
  if (state.tab === "today") void loadWaiting();
}

/** After the lists, which do not wait for it. A failed read keeps the last ones. */
async function loadDoneThisWeek() {
  const done = await api.doneThisWeek().catch(() => null);
  if (!done) return;
  const changed = JSON.stringify(done) !== JSON.stringify(state.doneThisWeek);
  state.doneThisWeek = done;
  if (changed && !editing()) render();
}

/** For the Waiting view, when Today shows. A failed read keeps the last one. */
async function loadWaiting() {
  const read = await api.waiting().catch(() => null);
  if (!read) return;
  const changed = JSON.stringify(read) !== JSON.stringify(state.waiting);
  state.waiting = read;
  if (changed && state.tab === "today" && !editing()) render();
}

const isYours = (id: string) => [...state.issues, ...state.doneThisWeek].some((i) => i.id === id);

/** Put an issue of yours in the list for its status: the open ones, or those done this week. */
function relist(i: Issue) {
  const type = state.meta?.states.find((s) => s.id === i.state.id)?.type ?? i.state.type;
  const put = (list: Issue[], fits: boolean) => !fits ? list.filter((x) => x.id !== i.id)
    : list.some((x) => x.id === i.id) ? list.map((x) => (x.id === i.id ? i : x)) : [i, ...list];
  state.issues = put(state.issues, !closedType(type));
  state.doneThisWeek = put(state.doneThisWeek, type === "completed");
}

/** The chips come after the lists, which do not wait for them. A failed read keeps the last ones. */
async function loadBlockers() {
  const blockers = await api.blockers().catch(() => null);
  if (!blockers) return;
  const changed = JSON.stringify(blockers) !== JSON.stringify(state.blockers);
  state.blockers = blockers;
  state.wasBlocked = rememberBlocked(state.wasBlocked, blockers, state.issues);
  savePref(BLOCKED, [...state.wasBlocked].join(" "));
  if (changed && !editing()) render();
}

async function loadToday() {
  state.today = (await api.today()).items;
}

/** Returns whether the issue is on Today (it is not when Today is full). It and its new subtasks on
 *  Today are checked on the cover. */
async function loadTodayAndCheckOnCover(issueId: string, subtasks: Issue[]): Promise<boolean> {
  await loadToday().catch(() => undefined);
  const on = (id: string) => state.today.some((t) => t.issue_id === id);
  for (const id of [issueId, ...subtasks.map((s) => s.id)]) if (on(id)) state.coverChecked?.add(id);
  return on(issueId);
}

const logAction = (run: Run): ToastAction => ({ label: "Show log", run: () => void showLog(run) });

async function loadRun() {
  const before = state.run.status;
  state.run = await api.latestRun();
  sourceAlerts();
  if (before === "running" && state.run.status !== "running") {
    invalidateInsights();
    await loadCandidates();
    briefReminders(true);
    const n = state.candidates.length;
    if (state.run.status === "ok") toast(`Sweep finished. ${n} task${n === 1 ? "" : "s"} to review.`);
    else toast(`Sweep failed: ${state.run.error ?? "unknown error"}`, logAction(state.run), true);
  }
}

/** A Mac notification when a source has failed in two sweeps in a row, at most once a day each, after the sweep finishes.
 *  (A sweep can finish "ok" with one source down, e.g. an expired sign-in; the red dot is easy to miss.) */
function sourceAlerts() {
  const prefs = currentNotifications();
  if (!prefs) return;
  for (const n of sourceFailNotices(state.run, new Date(), SOURCE_NAME, shortWhen, prefs)) {
    void notifyOnce(n);
  }
}

/** You type in the page or have one of its menus open: a refresh waits. */
function editing(): boolean {
  const a = document.activeElement;
  return !!a && a.closest("main, .pick-menu") !== null && ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName)
    || !!document.querySelector("main details.drop-menu[open]");
}

/** ``meta``: "keep" uses what's loaded; "reload" asks the backend again (its copy is at most
 *  10 minutes old); "force" re-reads labels, projects and statuses from Linear, and re-checks
 *  the Inbox against Linear for suggestions handled there by hand. */
async function refresh(all = false, meta: "keep" | "reload" | "force" = "keep") {
  if (meta === "force" && state.tab === "pulls") void loadPulls(true);     // GitHub too, alongside Linear
  if (currentNotifications() === null) await loadSettings();                // recover from a transient launch failure
  let freshData = false;
  try {
    // Linear may be unreachable (no key yet, offline); the queue still works without it.
    if (!state.meta || meta !== "keep") state.meta = await api.meta(meta === "force");
    if (!tabShown(state.tab)) state.tab = "today";       // a saved or open tab that Settings turned off
    if (meta === "force") await api.recheck().catch(() => undefined);
    await Promise.all([loadCandidates(), loadRun(), loadToday(), all || state.tab !== "inbox" ? loadIssues() : null]);
    state.error = null;
    freshData = true;
  } catch (e) {
    state.error = e instanceof ApiError ? e.message : String(e);
    const settled = await Promise.allSettled([loadCandidates(), loadRun()]);
    freshData = settled.every((r) => r.status === "fulfilled");
  }
  briefReminders(freshData);
  if (!editing()) render({ ifChanged: true });
}

/** "Try again" in an error banner: read everything again. */
function tryAgain(): HTMLElement {
  return h("button", { type: "button", class: "link-btn", style: "color:inherit;text-decoration:underline;margin-left:6px",
    onclick: () => {
      if (!backendUp) { location.reload(); return; }      // start() stopped: run all of it again
      state.briefAt = 0; state.briefError = null; state.error = null;
      void refresh(true);
      render();
    } }, "Try again");
}

/** A page before its data is there. After an error it is empty: the error banner above it says why. */
const loading = (text = "Loading from Linear…") =>
  h("div", { class: "empty" }, !state.error && h("p", { class: "muted" }, text));

let pollTimer: number | undefined;
function pollWhileRunning() {
  clearTimeout(pollTimer);
  if (state.run.status !== "running") return;
  pollTimer = window.setTimeout(async () => {
    try {
      await loadRun();
    } catch {
      /* keep polling */
    }
    renderHeader();
    if (state.run.status !== "running") {
      if (state.tab === "settings") await loadSettings();      // each source's new status
      render();
    }
    pollWhileRunning();
  }, 3000);
}

// ---- actions --------------------------------------------------------------------------------
function draft(c: Candidate): ApproveIn {
  if (!state.drafts.has(c.id)) state.drafts.set(c.id, {});
  return state.drafts.get(c.id)!;
}

/** Shared cleanup after approving, replying to, or dropping an Inbox candidate. */
async function finishCandidateDecision(
  c: Candidate,
  opts: { way?: "approve" | "drop"; quiet?: boolean; keepClearedDate?: boolean } = {},
) {
  if (opts.keepClearedDate) state.drafts.set(c.id, { due_date: null });
  else state.drafts.delete(c.id);
  staleChoices.delete(c.id);
  state.candidates = state.candidates.filter((x) => x.id !== c.id);
  if (!opts.quiet) await swipeAway(c.id, opts.way ?? "approve");
  if (!opts.quiet) void api.decided().then((d) => { state.decided = d; if (!editing()) render(); }, () => undefined);
}

async function approve(c: Candidate, opts: { quiet?: boolean; delegate?: Teammate } = {}): Promise<void> {
  const key = `c${c.id}`;
  if (state.busy.has(key)) return;
  state.busy.add(key);
  render();
  try {
    const edit = { ...(state.drafts.get(c.id) ?? {}) };
    edit.team_key = cardTeam(c, edit)?.key;
    if (opts.delegate) edit.delegate_id = opts.delegate.id;
    if (edit.steps) edit.steps = edit.steps.filter((s) => s.trim());
    if (edit.subtasks) edit.subtasks = edit.subtasks.filter((s) => s.title.trim());
    const { candidate, issue, subtasks, warnings, created_label } = await api.approve(c.id, edit);
    if (!opts.quiet) api.count(opts.delegate ? "delegate" : `approve_${c.kind}`);
    if (otherTeam(c, edit)) api.count("other_team");
    // Undo brings the card back with no date: keep a cleared date cleared, not today.
    await finishCandidateDecision(c, { quiet: opts.quiet, keepClearedDate: edit.due_date === null });
    // Other cards for this customer have the label now. If this reload fails, the next refresh catches up.
    if (c.new_client_label) {
      await Promise.all([api.meta().then((m) => { state.meta = m; }), loadCandidates()]).catch(() => undefined);
    }
    const added = new Set([issue.id, ...subtasks.map((s) => s.id)]);
    if (!opts.delegate) state.issues = [issue, ...subtasks, ...state.issues.filter((i) => !added.has(i.id))];
    const onToday = !!edit.for_today && !opts.delegate && await loadTodayAndCheckOnCover(issue.id, subtasks);
    if (onToday) api.count("for_today");
    const extra = (subtasks.length ? ` with ${subtasks.length} subtask${subtasks.length === 1 ? "" : "s"}` : "")
      + (created_label ? ` and the client label ${created_label}` : "") + (onToday ? ", on Today" : "");
    const verb = c.kind === "close" ? "Closed" : c.kind === "comment" ? "Updated" : c.kind === "followup" ? "Followed up"
      : opts.delegate ? "Delegated" : "Created";
    if (c.kind === "close") {
      state.issues = state.issues.filter((i) => i.id !== issue.id);
      void loadDoneThisWeek();
      await loadToday().catch(() => undefined);
    } else if (c.kind === "followup") {
      previews.delete(issue.identifier);
    }
    const ident = candidate.linear_identifier;
    const dueNote = c.kind === "followup" && issue.due_date ? ` (due ${dateText(issue.due_date)})` : "";
    const done = c.kind === "close" ? `${ident} reopened and back in the Inbox`
      : c.kind === "comment" ? `update removed from ${ident}, back in the Inbox`
      : c.kind === "followup" ? `${ident}'s due date restored, back in the Inbox`
      : `${ident} moved to Linear's trash, task back in the Inbox`;
    const to = opts.delegate ? ` to ${opts.delegate.name}` : "";
    if (!opts.quiet) offerUndo(`${verb} ${ident}${to}${dueNote}${extra}`, done, () => undoDecisions([c.id], true),
      { label: "Open", run: () => openUrl(candidate.linear_url!) });
    for (const w of warnings) toast(w, undefined, true);
  } catch (e) {
    // After a refused new client label, Linear can have labels that the select does not list yet.
    const meta = c.new_client_label ? api.meta().then((m) => { state.meta = m; }) : null;
    void Promise.allSettled([meta, loadCandidates()]).then(() => render());
    if (opts.delegate) teammates.clear();      // the next Delegate reads the list again: a teammate can be gone
    if (opts.quiet) throw e;
    fail(e);
  } finally {
    state.busy.delete(key);
    render();
  }
}

/** Merge a linked card into its open issue: the comment with the steps, the links, the subtasks as sub-issues,
 *  and the due date and priority when their boxes are ticked. */
async function merge(c: Candidate) {
  const key = `c${c.id}`;
  if (state.busy.has(key) || !isLinked(c)) return;
  state.busy.add(key);
  render();
  try {
    const d = state.drafts.get(c.id) ?? {};
    const edit = { ...d, comment: commentToPost(c, d) };
    if (!edit.title?.trim()) delete edit.title;     // an emptied title box keeps the card's title
    if (edit.steps) edit.steps = edit.steps.filter((s) => s.trim());
    if (edit.subtasks) edit.subtasks = edit.subtasks.filter((s) => s.title.trim());
    const ch = linkChoice(c);
    const before = linkedIssue(c.possible_duplicate!);
    const change = before ? mergeChanges(c, before) : { due: null, priority: null };
    const flags = { move_due_date: !!change.due && ch.moveDue, raise_priority: !!change.priority && ch.raisePriority };
    const { issue, subtasks, warnings } = await api.merge(c.id, edit, flags);
    api.count("merge");
    state.drafts.delete(c.id);
    state.candidates = state.candidates.filter((x) => x.id !== c.id);
    await swipeAway(c.id);
    const added = new Set(subtasks.map((s) => s.id));
    state.issues = [...subtasks, ...state.issues.filter((i) => !added.has(i.id)).map((i) => (i.id === issue.id ? issue : i))];
    previews.delete(issue.identifier);     // it has a new comment now
    const onToday = !!edit.for_today && await loadTodayAndCheckOnCover(issue.id, subtasks);
    if (onToday) api.count("for_today");
    const did = [
      "comment",
      subtasks.length ? `${subtasks.length} sub-issue${subtasks.length === 1 ? "" : "s"}` : "",
      flags.move_due_date && issue.due_date === change.due ? `due ${dateText(issue.due_date)}` : "",
      flags.raise_priority && issue.priority === change.priority ? `${priorityName(issue.priority)} priority` : "",
      onToday ? "on Today" : "",
    ].filter(Boolean).join(", ");
    offerUndo(`Merged into ${issue.identifier}: ${did}`,
      `merge into ${issue.identifier} removed, task back in the Inbox`, () => undoDecisions([c.id], true),
      { label: "Open", run: () => openUrl(issue.url) });
    for (const w of warnings) toast(w, undefined, true);
  } catch (e) {
    fail(e);
  } finally {
    state.busy.delete(key);
    render();
  }
}

/** The card swipes off with a slight tilt, then the list closes the gap: green and to the right
 *  when approved, red and to the left when dropped. */
async function swipeAway(id: number, way: "approve" | "drop" = "approve") {
  const card = document.querySelector<HTMLElement>(`.ib-pane .card[data-id="${id}"]`);
  if (!card) return;
  card.classList.remove("busy", "focused");
  card.classList.add(way === "approve" ? "approved" : "dropped");
  if (way === "approve") {
    const button = card.querySelector<HTMLElement>(".card-actions button.primary");
    if (button) button.textContent = "✓ Done";
  }
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  try {
    if (calm) {
      await card.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, fill: "forwards" }).finished;
    } else {
      await new Promise((r) => setTimeout(r, 140));   // let the green state register
      // Slide off the window's edge, tilting as it goes: right for approve, left for drop.
      const box = card.getBoundingClientRect();
      const sign = way === "approve" ? 1 : -1;
      const distance = sign * (way === "approve" ? window.innerWidth - box.left : box.right) + sign * 40;
      card.style.transformOrigin = "50% 100%";
      await card.animate(
        [
          { transform: "translateX(0) rotate(0deg)", opacity: 1 },
          { transform: `translateX(${Math.round(distance * 0.6)}px) rotate(${5 * sign}deg)`, opacity: 1, offset: 0.6 },
          { transform: `translateX(${Math.round(distance)}px) rotate(${9 * sign}deg)`, opacity: 0 },
        ],
        { duration: 420, easing: "cubic-bezier(0.5, 0, 0.85, 0.45)", fill: "forwards" },
      ).finished;
    }
    const height = card.offsetHeight;
    card.style.overflow = "hidden";
    await card.animate(
      [
        { height: `${height}px`, marginBottom: "0px", paddingTop: "12px", paddingBottom: "12px", borderWidth: "1px" },
        { height: "0px", marginBottom: "-10px", paddingTop: "0px", paddingBottom: "0px", borderWidth: "0px" },
      ],
      { duration: calm ? 1 : 200, easing: "ease-out", fill: "forwards" },
    ).finished;
  } catch {
    /* the list was redrawn mid-animation; nothing to finish */
  }
}

const DROP_REASONS: { value: DropReason; label: string; hint: string }[] = [
  { value: "not_mine", label: "Not mine", hint: "Someone else's task" },
  { value: "already_done", label: "Already done", hint: "Handled before it was proposed" },
  { value: "noise", label: "Not a task", hint: "FYI, thanks, notification" },
  { value: "duplicate", label: "Duplicate", hint: "Already in Linear or the Inbox" },
  { value: "other", label: "Other", hint: "" },
  { value: "delegated", label: "Delegated", hint: "You handed it to someone: the sweep keeps proposing tasks like it" },
];

/** Replied: you answered it, so the card is approved with no Linear issue. The sweep counts it as kept. */
async function replied(c: Candidate) {
  const key = `c${c.id}`;
  if (state.busy.has(key)) return;
  state.busy.add(key);
  try {
    await api.replied(c.id);
    api.count("replied");
    await finishCandidateDecision(c);
    offerUndo(`Marked "${c.title}" as replied`, `"${c.title}" is back in the Inbox`, () => undoDecisions([c.id], false));
  } catch (e) {
    fail(e);
  } finally {
    state.busy.delete(key);
    render();
  }
}

// By team key. Read from Linear when Delegate first opens for a team; a second click while it loads waits for
// the same read.
const teammates = new Map<string | undefined, Promise<Teammate[]>>();

/** Delegate to…: pick a teammate. Approve then makes the issue theirs, and you follow it in Linear. */
async function delegateDialog(c: Candidate) {
  const team = cardTeam(c, draft(c));
  let all: Teammate[];
  try {
    if (!teammates.has(team?.key)) teammates.set(team?.key, api.teammates(team?.key));
    all = await teammates.get(team?.key)!;
  } catch (e) {
    teammates.delete(team?.key);
    fail(e);
    return;
  }
  if (document.querySelector(".delegate")) return;       // a second click while Linear answered
  const list = h("select", { size: "8", class: "delegate-list", "aria-label": "Teammate",
    ondblclick: () => go(), onkeydown: (e: KeyboardEvent) => { if (e.key === "Enter") { e.preventDefault(); go(); } } }) as HTMLSelectElement;
  const none = h("p", { class: "muted small", hidden: true }, "No teammate matches.");
  const show = (q: string) => {
    const found = all.filter((u) => u.name.toLowerCase().includes(q.toLowerCase()));
    list.replaceChildren(...found.map((u) => h("option", { value: u.id }, u.name)));
    list.selectedIndex = 0;
    none.hidden = found.length > 0;
  };
  const filter = h("input", { type: "text", placeholder: "Type a name", "aria-label": "Filter teammates",
    oninput: () => show(filter.value),
    onkeydown: (e: KeyboardEvent) => {
      if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); go(); }
      if (e.key === "ArrowDown") { e.preventDefault(); list.focus(); }
    } }) as HTMLInputElement;
  show("");
  const close = modal(`Delegate "${c.title}"`, h("div", { class: "confirm-body delegate" }, filter, list, none,
    h("p", { class: "muted small" }, "TodoHub makes the issue in Linear, assigned to them, with you as a subscriber: Linear tells you about each change."),
    team?.private && h("p", { class: "muted small" }, `${team.name} is a private team: only its members can have its issues.`),
    draft(c).for_today && h("p", { class: "muted small" }, "For today does not apply: the issue is theirs.")),
    [h("button", { class: "ghost", onclick: () => close() }, "Cancel"), h("button", { class: "primary", onclick: () => go() }, "Delegate")]);
  filter.focus();

  function go() {
    const teammate = all.find((u) => u.id === list.value);
    if (!teammate) return;
    close();
    void approve(c, { delegate: teammate });
  }
}

async function drop(c: Candidate, reason: DropReason = "other", note?: string | null) {
  const key = `c${c.id}`;
  if (state.busy.has(key)) return;
  state.busy.add(key);
  try {
    const cleanNote = reason === "other" ? (note ?? "").trim() || null : null;
    await api.drop(c.id, reason, cleanNote);
    api.count(c.kind === "stale" ? "leave_stale" : reason === "delegated" ? "drop_delegated" : c.handled?.how ? "drop_handled" : "drop");
    await finishCandidateDecision(c, { way: "drop" });
    const label = c.kind === "stale" ? (c.target_issue ?? c.title) : `"${c.title}"`;
    const banner = c.kind === "stale" ? `Left ${label} as is` : `Dropped ${label}`;
    offerUndo(banner, `${label} is back in the Inbox`, () => undoDecisions([c.id], false));
    if (c.kind !== "stale") void suggestMute(c);
  } catch (e) {
    fail(e);
  } finally {
    state.busy.delete(key);
    render();
  }
}

const EDIT_EVENTS: Record<keyof IssueEdit, UsageEvent> = {
  state_id: "edit_status", priority: "edit_priority", due_date: "edit_due_date", title: "edit_title",
  description: "edit_description", client: "edit_client", project: "edit_project", milestone: "edit_milestone",
};

/** Change an issue in Linear, with Undo. For a description edit ``issue`` is the pane's preview:
 *  its text is what Undo puts back. Returns whether Linear took the change. ``rerender`` is false
 *  when the caller shows the result itself. ``event``: what it counts as; default, an edit of its first field. */
function editIssue(issue: IssuePreview, change: IssueEdit, rerender?: boolean): Promise<boolean>;
function editIssue(issue: Issue, change: Omit<IssueEdit, "description">, rerender?: boolean, event?: UsageEvent): Promise<boolean>;
async function editIssue(issue: Issue | IssuePreview, change: IssueEdit, rerender = true,
                         event = EDIT_EVENTS[Object.keys(change)[0] as keyof IssueEdit]): Promise<boolean> {
  try {
    const listed = isYours(issue.id);      // not a teammate's sub-issue
    const updated = await api.editIssue(issue.id, change);
    api.count(event);
    const status = state.meta?.states.find((s) => s.id === updated.state.id);
    if (listed) relist(updated);
    keepSub(updated);
    if (change.description !== undefined) setDescription(issue.id, change.description);
    // The reverse change: put back whatever this edit replaced.
    const before: IssueEdit = {};
    if ("state_id" in change) before.state_id = issue.state.id;
    if ("priority" in change) before.priority = issue.priority;
    if ("due_date" in change) before.due_date = issue.due_date;
    if ("title" in change) before.title = issue.title;
    if ("client" in change) before.client = issue.client;
    if ("project" in change) before.project = issue.project;
    if ("project" in change || "milestone" in change) before.milestone = issue.milestone;     // a project change clears it
    if ("description" in change && "description" in issue) before.description = issue.description;
    const what = "state_id" in change ? `moved to ${status?.name ?? updated.state.name}`
      : "priority" in change ? `priority set to ${priorityName(updated.priority)}`
      : "title" in change ? "renamed"
      : "description" in change ? "description saved"
      : "client" in change ? `moved to ${updated.client ?? "Internal"}`
        + ("project" in change ? `, project ${updated.project ? `set to ${updated.project}` : "cleared"}` : "")
      : "project" in change ? (updated.project ? `project set to ${updated.project}` : "project cleared")
      : "milestone" in change ? (updated.milestone ? `milestone set to ${updated.milestone}` : "milestone cleared")
      : updated.due_date ? `due ${dayAndDate(updated.due_date)}${issue.due_date ? ` · was ${dayAndDate(issue.due_date)}` : ""}` : "due date cleared";
    offerUndo(`${issue.identifier} ${what}`, `${issue.identifier} change reverted`, async () => {
      const restored = await api.editIssue(issue.id, before);
      if (listed) relist(restored);
      keepSub(restored);
      if (before.description !== undefined) setDescription(issue.id, before.description);
      if ("milestone" in before && restored.milestone !== before.milestone)
        return `${issue.identifier} has no milestone: ${before.milestone} is not in the list from Linear now`;
    });
    return true;
  } catch (e) {
    fail(e);
    return false;
  } finally {
    if (rerender) render();
  }
}

/** Delete an issue after a confirm: Linear moves it to its trash (restorable for 30 days there),
 *  it leaves the lists and Today here, and Undo / ⌘Z brings it back. */
function confirmDelete(i: Issue) {
  // The pane's list from Linear: every open sub-issue, not only yours.
  const preview = details.get(i.id)?.issue;
  const open = (list: SubIssue[]): number => list.reduce((n, s) => n + Number(isOpen(s)) + open(s.sub_issues), 0);
  const subs = preview ? open(preview.sub_issues) : 0;
  const note = !preview ? "Its sub-issues haven't loaded here; check them in Linear afterwards."
    : subs ? `It has ${subs} open sub-issue${subs === 1 ? "" : "s"}; check ${subs === 1 ? "it" : "them"} in Linear afterwards.` : "";
  const go = h("button", { class: "primary danger", onclick: () => { close(); void deleteIssue(i); } }, "Delete");
  const close = modal(`Delete ${i.identifier}?`, h("div", { class: "confirm-body" },
    h("p", {}, h("strong", {}, i.title)),
    h("p", { class: "muted small" }, "Linear moves it to its trash, where you can restore it for 30 days. "
      + "Undo here brings it back too."),
    note ? h("p", { class: "muted small" }, note) : ""),
    [h("button", { class: "ghost", onclick: () => close() }, "Cancel"), go]);
  go.focus();
}

async function deleteIssue(i: Issue) {
  try {
    const listed = isYours(i.id);      // not a teammate's sub-issue
    const { today_position } = await api.deleteIssue(i.id);
    api.count("delete_issue");
    state.issues = state.issues.filter((x) => x.id !== i.id);
    state.doneThisWeek = state.doneThisWeek.filter((x) => x.id !== i.id);
    state.today = state.today.filter((t) => t.issue_id !== i.id);
    details.delete(i.id);
    keepSub(null, i.id);
    if (i.parent) loadDetail(i.parent.id, true);       // its parent's pane lists it
    state.briefAt = 0;                 // the plan and wrap-up shouldn't count it any more
    offerUndo(`${i.identifier} deleted (in Linear's trash)`, `${i.identifier} restored`, async () => {
      const back = await api.restoreIssue(i.id, today_position);
      if (listed) relist(back);
      if (i.parent) loadDetail(i.parent.id, true);
      state.today = (await api.today()).items;
      state.briefAt = 0;
    });
  } catch (e) {
    fail(e);
  }
  render();
}

function priorityName(value: number): string {
  return state.meta?.priorities.find((p) => p.value === value)?.name ?? String(value);
}

async function runNow(source?: Source) {
  try {
    await api.runNow(source);
    api.count(source ? "check_source" : "run_now");
    const showRun = () => { if (state.tab === "inbox" && !editing()) render(); else renderHeader(); };
    state.run = { ...state.run, status: "running", started_at: new Date().toISOString(), scope: source ?? null };
    showRun();
    setTimeout(async () => {
      await loadRun().catch(() => undefined);
      showRun();
      pollWhileRunning();
    }, 1500);
  } catch (e) {
    fail(e);
  }
}

// ---- controls -------------------------------------------------------------------------------
// ---- status and priority pills --------------------------------------------------------------
const PRIO_CLASS: Record<number, string> = { 1: "p-urgent", 2: "p-high", 3: "p-med", 4: "p-low", 0: "p-none" };

/** Linear's order for statuses: by kind (backlog, not started, started, done, canceled,
 *  duplicate), then the team's own order within each kind. */
const STATE_ORDER: Record<string, number> = { triage: 0, backlog: 1, unstarted: 2, started: 3, completed: 4, canceled: 5, duplicate: 6 };

function statusClass(st: { name: string; type: string }): string {
  if (st.type === "backlog") return "s-backlog";
  if (st.type === "started") return "s-prog";
  if (st.type === "completed") return "s-done";
  if (st.type === "canceled" || st.type === "duplicate") return "s-cancel";
  const waiting = state.brief?.waiting_state ?? "Pending";
  return st.name === waiting || /^(pending|waiting|blocked)/i.test(st.name) ? "s-pend" : "s-todo";
}

type PillOption<T> = { value: T; label: string; cls: string };

/** A colored pill that opens a small menu (number keys pick). It updates itself on a choice, so
 *  it works inside cards that aren't re-rendered. */
function pillMenu<T>(title: string, options: PillOption<T>[], value: T, onChange: (v: T) => void, dot: boolean, focusKey?: string): HTMLElement {
  let cur = options.find((o) => o.value === value) ?? options[0];
  const face = (o: PillOption<T>) => [dot && o.cls !== "s-backlog" && o.cls !== "s-done" && o.cls !== "s-cancel" ? h("span", { class: "pdot" }) : "",
    o.cls === "s-done" ? "✓ " : "", o.label] as (Node | string)[];
  const summary = h("summary", { class: `pill ${cur.cls}`, title, "aria-label": `${title}: ${cur.label}`, "data-focus": focusKey });
  const paint = () => {
    summary.className = `pill ${cur.cls}`;
    summary.setAttribute("aria-label", `${title}: ${cur.label}`);
    summary.replaceChildren(...face(cur).filter((x) => x !== ""), h("span", { class: "caret" }, "▾"));
  };
  paint();
  const menu = h("details", { class: "drop-menu pill-menu" }, summary,
    h("div", { class: "menu", role: "menu" }, ...options.map((o, n) => h("button", {
      type: "button", role: "menuitemradio", "aria-checked": String(o.value === cur.value),
      class: o.value === cur.value ? "on" : "",
      onclick: (e: Event) => {
        e.preventDefault();
        (menu as HTMLDetailsElement).open = false;
        summary.focus({ preventScroll: true });
        if (o.value === cur.value) return;
        cur = o;
        paint();
        onChange(o.value);
      },
    }, h("span", { class: `pill ${o.cls}` }, ...face(o).filter((x) => x !== "")), n < 9 ? h("kbd", {}, String(n + 1)) : ""))));
  return menu;
}

/** No priority stays quiet: the pill shows on hover of its row or card, or on focus. */
function priorityPill(value: number, onChange: (v: number) => void, focusKey?: string): HTMLElement {
  const el: HTMLElement = pillMenu("Priority", PRIORITIES.map((p) => ({ value: p.value, label: p.value === 0 ? "No priority" : p.name, cls: PRIO_CLASS[p.value] })),
    value, (v) => { el.classList.toggle("quiet-empty", v === 0); onChange(v); }, false, focusKey);
  el.classList.toggle("quiet-empty", value === 0);
  return el;
}


function statusPill(i: Issue, onChange: (stateId: string) => void, focusKey?: string): HTMLElement {
  // Every status the team has, as in Linear's menu; Canceled and Duplicate take the issue off the
  // open lists (with undo).
  const states = (state.meta?.states ?? [i.state]).map((st, n) => ({ st, n }))
    .sort((a, b) => (STATE_ORDER[a.st.type] ?? 9) - (STATE_ORDER[b.st.type] ?? 9) || a.n - b.n).map((x) => x.st);
  if (!states.some((st) => st.id === i.state.id)) states.push(i.state);
  return pillMenu("Status", states.map((st) => ({ value: st.id, label: st.name, cls: statusClass(st) })), i.state.id, onChange, true, focusKey);
}

/** A small read-only pill: priority in a meta line, only for Urgent and High. */
function priorityTag(p: number): HTMLElement | "" {
  return p === 1 || p === 2 ? h("span", { class: `pill ${PRIO_CLASS[p]}` }, p === 1 ? "Urgent" : "High") : "";
}


/** The client field's value for a candidate's proposed new client label (no label name has this character). */
const NEW_CLIENT = "\u0001new";

/** A printable key on a closed milestone or team select does nothing, so a page key (j, k…) cannot
 *  pick a value and save it. Space and the arrow keys still open the list. */
function noTypeAhead(e: KeyboardEvent) {
  if (e.key.length === 1 && e.key !== " " && !e.metaKey && !e.ctrlKey) e.preventDefault();
}

/** Clients with open work first (the sidebar's order), then the other clients; "Internal" and
 *  "New client label…" are pinned under the list, away from the first client. ⇧L opens it. */
function clientPicker(value: string | null, onChange: (v: string | null) => void, newName: string | null = null, focusKey?: string) {
  return picker({
    name: "Client", key: "⇧L", focusKey, value, onPick: onChange,
    text: (v) => v === NEW_CLIENT ? `${newName} (new)` : v ?? "Internal",
    groups: () => {
      // A label newer than the loaded list (or none loaded) still shows as the issue's client.
      const known = state.meta?.client_labels ?? [];
      const labels = value && value !== NEW_CLIENT && !known.includes(value) ? [value, ...known] : known;
      const work = sidebarClients().map((c) => c.name).filter((n) => labels.includes(n));
      return [["New client label", newName ? [NEW_CLIENT] : []], ["Open work", work],
        [work.length ? "Other clients" : "Clients", labels.filter((l) => !work.includes(l))]];
    },
    pinned: (typed) => [
      null,
      { label: typed ? `New client label “${typed}”…` : "New client label…", run: (name, pick) => newClientLabelDialog(pick, name) },
    ],
  });
}

/** A candidate for a customer with no client label: approving creates the label first. */
function newClientBox(name: string, verb: string): HTMLElement {
  return h("div", { class: "link-box new-client" },
    h("div", { class: "link-head" }, "New client label"),
    h("div", { class: "link-issue" }, h("strong", {}, name), " has no client label in Linear yet."),
    h("div", { class: "link-facts" }, `${verb} creates it in the client label group, where everyone in the workspace sees it.`));
}

/** The client's own project, then projects with open work (the sidebar's order), then the other
 *  projects. A client issue never lists another client's own project; an Internal issue lists them last.
 *  "No project" and "New project…" are pinned under the list. ⇧P opens it. */
function projectPicker(value: string | null, client: string | null, onChange: (v: string | null) => void, focusKey?: string) {
  return picker({
    name: "Project", key: "⇧P", focusKey, value, onPick: onChange,
    text: (v) => v ?? "No project",
    groups: () => {
      // The list holds open projects only; an issue in a completed or canceled one still shows it.
      const open = state.meta?.projects ?? [];
      const clients = new Set(state.meta?.client_labels ?? []);
      const own = client && open.includes(client) ? client : null;
      const work = sidebarProjects().map((p) => p.name).filter((n) => open.includes(n) && n !== own && !(client && clients.has(n)));
      const rest = open.filter((p) => p !== own && !work.includes(p) && !clients.has(p));
      const clientProjects = client ? [] : open.filter((p) => clients.has(p) && !work.includes(p));
      const extra = value && ![own, ...work, ...rest, ...clientProjects].includes(value) ? [value] : [];
      return [["Current project", extra], ["Own project", own ? [own] : []], ["Open work", work],
        [own || work.length ? "Other projects" : "Projects", rest], ["Client projects", clientProjects]];
    },
    // The old pick stays until the new project exists.
    pinned: (typed) => [null, { label: typed ? `New project “${typed}”…` : "New project…", run: (name, pick) => newProjectDialog(pick, name) }],
  });
}

/** Shared dialog for creating a new Linear project or client label in place, then picking it. */
function createNamedDialog<T extends { name: string }>(o: {
  title: string;
  placeholder: string;
  note: string;
  initial: string;
  create: (name: string) => Promise<T>;
  onDone?: (created: T) => void;
  onPick: (name: string) => void;
}) {
  const input = h("input", {
    type: "text", placeholder: o.placeholder, "aria-label": o.placeholder, value: o.initial,
    onkeydown: (e: KeyboardEvent) => { if (e.key === "Enter" && !e.isComposing && !e.repeat) void create(); },     // a held ↵ from the menu must not create it
  }) as HTMLInputElement;
  const go = h("button", { class: "primary", onclick: () => void create() }, "Create") as HTMLButtonElement;
  const close = modal(o.title, h("div", { class: "confirm-body" },
    h("label", { class: "ck-field" }, h("span", {}, "Name"), input),
    h("p", { class: "muted small" }, o.note)),
    [h("button", { class: "ghost", onclick: () => close() }, "Cancel"), go]);
  input.focus();

  async function create() {
    const name = input.value.trim();
    if (!name || go.disabled) return;
    go.disabled = true;
    go.textContent = "Creating…";
    try {
      const created = await o.create(name);
      state.meta = await api.meta();
      if (input.isConnected) {       // Esc or Cancel during the wait keeps the old pick
        close();
        o.onDone?.(created);
        o.onPick(created.name);
      }
      render();
    } catch (e) {
      fail(e);
      // On 409 conflict the backend refreshed team_meta; reload meta so conflicting items show in the picker.
      void api.meta().then((m) => { state.meta = m; }).catch(() => undefined);
      go.disabled = false;
      go.textContent = "Create";
    }
  }
}

/** Create adds the project to the team in Linear now, then picks it. ``name`` fills the box. */
function newProjectDialog(onChange: (v: string) => void, name = "") {
  createNamedDialog({
    title: "New project",
    placeholder: "Project name",
    note: "Create adds the project to your team in Linear now. Everyone on the team sees it.",
    initial: name,
    create: (n) => api.createProject(n),
    onDone: () => api.count("create_project"),
    onPick: onChange,
  });
}

/** Create adds the label to Linear's client label group now, then picks it. ``name`` fills the box. */
function newClientLabelDialog(onChange: (v: string) => void, name = "") {
  createNamedDialog({
    title: "New client label",
    placeholder: "Client label name",
    note: "Create adds the label to Linear's client label group now. Everyone in the workspace sees it.",
    initial: name,
    create: (n) => api.createClientLabel(n),
    onDone: (label) => {
      api.count("create_client_label");
      if (!label.created) toast(`Using existing client label “${label.name}”`);
      void loadCandidates().then(() => { if (!editing()) render(); }).catch(() => undefined);
    },
    onPick: onChange,
  });
}

/** "Nov 9" ("Today" for today), the quiet face of a date field. */
function dateText(value: string | null): string {
  if (!value) return "";
  if (value === localToday()) return "Today";
  return new Date(value + "T12:00:00").toLocaleDateString([], { month: "short", day: "numeric" });
}

/** A due date that stays quiet: plain text ("Nov 9"; "Nov 9, late" in red) or nothing when empty. The
 *  date field shows on hover of its row or card, or on focus; the Today pane always shows it. */
function dateInput(value: string | null, onChange: (v: string | null) => void, cls = "", focusKey?: string) {
  const late = cls === "overdue";
  const name = late ? "Due date, late" : "Due date";
  const text = h("span", { class: "qdate-text", "aria-hidden": "true" }, `${dateText(value)}${late ? ", late" : ""}`);
  const wrap = h("span", { class: `qdate${value ? "" : " is-empty"} ${cls}`.trim() },
    text,
    h("input", {
      type: "date",
      class: `date ${cls}`,
      value: value ?? "",
      title: name,
      "aria-label": name,
      "data-focus": focusKey,
      onchange: (e: Event) => {
        const v = (e.target as HTMLInputElement).value || null;
        text.textContent = dateText(v);
        wrap.classList.toggle("is-empty", !v);
        onChange(v);
      },
    }),
    late && h("span", { class: "qdate-late", "aria-hidden": "true" }, "late"));
  return wrap;
}

// ---- views ----------------------------------------------------------------------------------
function host(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

function linksRow(c: Candidate): HTMLElement | null {
  if (!c.source_url && !c.links.length) return null;
  return h(
    "div",
    { class: "links" },
    c.source_url && link(c.source === "manual" ? "Open link ↗" : `Open in ${SOURCE_NAME[c.source]} ↗`,
      c.source_url, "link source-link"),
    c.signal === "meeting_prep" && c.client_label && currentSides().client_side
      ? h("button", { type: "button", class: "link-btn", onclick: () => pickClient(c.client_label!) }, `Show ${c.client_label}`) : "",
    ...c.links.map((l) =>
      h("span", { class: "res" }, link(l.title, l.url, "link"), h("span", { class: "muted small" }, host(l.url))),
    ),
  );
}

/** An editable list in the card's draft. Edits live in the draft until Approve. */
function listEditor<T>(o: {
  noun: string; head: (n: number) => string; bullet: string; list: () => T[]; items: () => T[];
  title: (t: T) => string; setTitle: (idx: number, v: string) => void; blank: () => T; extra?: (t: T, idx: number) => Child;
}): HTMLElement {
  const box = h("div", { class: "subtasks" });
  const draw = () => {
    const list = o.list();
    box.replaceChildren(
      list.length ? h("div", { class: "sub-head muted small" }, o.head(list.length)) : "",
      ...list.map((t, idx) =>
        h("div", { class: "sub-row" },
          h("span", { class: o.bullet }),
          h("input", {
            class: "sub-title", value: o.title(t), placeholder: o.noun, "aria-label": `${o.noun} ${idx + 1}`,
            oninput: (e: Event) => o.setTitle(idx, (e.target as HTMLInputElement).value),
          }),
          o.extra?.(t, idx),
          h("button", {
            class: "icon", title: `Remove ${o.noun.toLowerCase()}`, "aria-label": `Remove ${o.noun.toLowerCase()}`,
            onclick: () => { o.items().splice(idx, 1); draw(); box.querySelector<HTMLElement>(".add-sub")!.focus(); },
          }, "×"),
        ),
      ),
      h("button", {
        class: "add-sub", onclick: () => {
          o.items().push(o.blank());
          draw();
          (box.querySelectorAll<HTMLInputElement>(".sub-title")[o.items().length - 1])?.focus();
        },
      }, `+ Add ${o.noun.toLowerCase()}`),
    );
  };
  draw();
  return box;
}

/** Editable steps, a checklist in the new issue's description. */
function stepEditor(c: Candidate, d: CandidateEdit): HTMLElement {
  const items = (): string[] => (d.steps ??= [...c.steps]);
  return listEditor({
    noun: "Step", head: (n) => `Steps (${n}), a checklist in the issue`, bullet: "sub-bullet step",
    list: () => d.steps ?? c.steps, items, title: (s) => s, setTitle: (i, v) => { items()[i] = v; }, blank: () => "",
  });
}

/** Editable subtask list. */
function subtaskEditor(c: Candidate, d: CandidateEdit): HTMLElement {
  const items = (): Subtask[] => (d.subtasks ??= c.subtasks.map((s) => ({ ...s })));
  return listEditor({
    noun: "Subtask", head: (n) => `Subtasks (${n}), created as sub-issues`, bullet: "sub-bullet",
    list: () => d.subtasks ?? c.subtasks, items, title: (s) => s.title, setTitle: (i, v) => { items()[i].title = v; },
    blank: () => ({ title: "", due_date: null }), extra: (s, i) => dateInput(s.due_date, (v) => { items()[i].due_date = v; }),
  });
}

// ---- selection, bulk ---------------------------------------------------------------------------
let tickedLast: number | null = null;     // where a shift-click range starts

function toggleSelect(id: number) {
  if (state.selected.has(id)) state.selected.delete(id);
  else state.selected.add(id);
  tickedLast = id;
  render();
}

/** ⇧X, or Select all on a meeting: tick the cards of its group, or untick them when all are ticked. */
function toggleMeeting(id: number) {
  const ids = byMeeting(state.candidates.filter(matches)).find((g) => g.some((c) => c.id === id))?.map((c) => c.id) ?? [];
  const all = ids.every((x) => state.selected.has(x));
  for (const x of ids) if (all) state.selected.delete(x); else state.selected.add(x);
  tickedLast = id;
  render();
}

/** Shift-click: tick every card in the list from the last one ticked (else the open one) to this one. */
function tickRange(id: number) {
  const ids = state.candidates.filter(matches).map((c) => c.id), to = ids.indexOf(id);
  const from = ids.indexOf(tickedLast ?? state.focus ?? id);
  ids.slice(Math.min(from < 0 ? to : from, to), Math.max(from, to) + 1).forEach((x) => state.selected.add(x));
  tickedLast = id;
  render();
}

/** The ticked cards still in the Inbox. */
function selectedCandidates(): Candidate[] {
  return state.candidates.filter((c) => state.selected.has(c.id));
}

/** A card whose issue would go to your team with no team picked on it, because Settings → Linear does not list the
 *  team that Claude recommends. */
function hasUnlistedTeam(c: Candidate): boolean {
  return makesNewIssue(c) && !state.drafts.get(c.id)?.team_key && !!unlistedTeamKey(c);
}

/** A card bulk Approve leaves out: a linked card's merge plan, stale card, or follow-up draft needs a look,
 *  and a new client label or a team that is not listed needs its own click. */
function needsOwnApprove(c: Candidate): boolean {
  return c.kind === "stale" || c.kind === "followup" || isLinked(c) || !!newClientLabel(c, state.drafts.get(c.id) ?? {}) || hasUnlistedTeam(c);
}

/** Approve or drop the ticked cards, or approve the proposed closes in ``picked``. */
async function bulk(action: "approve" | "drop" | "close", reason: DropReason = "other", note?: string | null,
  picked = selectedCandidates().filter((c) => !(action === "approve" && needsOwnApprove(c)))) {
  if (state.busy.has("bulk")) return;
  state.busy.add("bulk");
  const cleanNote = reason === "other" ? (note ?? "").trim() || null : null;
  const done: number[] = [];
  for (const c of picked) {
    try {
      if (action === "drop") await api.drop(c.id, reason, cleanNote);
      else await approve(c, { quiet: true });
      done.push(c.id);
    } catch (e) {
      fail(e);
    }
  }
  state.busy.delete("bulk");
  if (action !== "close") state.selected.clear();
  await loadCandidates();
  render();
  const message = `${{ approve: "Approved", drop: "Dropped", close: "Closed" }[action]} ${done.length} of ${picked.length}`;
  if (!done.length) { toast(message); return; }
  api.count(`bulk_${action}`);
  offerUndo(message, action === "close" ? `${plural(done.length, "issue")} reopened and back in the Inbox`
    : `${plural(done.length, "task")} back in the Inbox`, () => undoDecisions(done, action !== "drop"));
}

/** Above the Inbox cards: the issues of 2 or more proposed closes, with one button that closes the ones it lists.
 *  An issue that is closed in Linear already is in the handled banner instead. */
function closeAllBanner(): HTMLElement | "" {
  const closes = state.candidates.filter((c) => c.kind === "close" && !c.handled?.identifier && matches(c));
  if (closes.length < 2) return "";
  const busy = state.busy.has("bulk");
  return h("div", { class: "banner close-all" },
    h("span", {}, `${closes.length} issues look done.`),
    h("ul", { tabindex: 0, "aria-label": "Issues that look done" },
      ...closes.map((c) => h("li", {}, c.title.replace(/^Close /, "")))),
    h("button", { class: "ghost small-btn", disabled: busy, tabindex: 0, "data-focus": "close-all",      // WebKit's Tab skips a button with no tabindex
      onclick: () => void bulk("close", undefined, undefined, closes) }, busy ? "Working…" : "Close all"));
}

/** Optional one-line note input + Drop button shared by single-card Drop ▾ and bulk Drop all ▾. */
function dropNoteControls(
  onSubmit: (note: string) => void,
  onEscape: () => void,
): { input: HTMLInputElement; row: HTMLElement } {
  const input = h("input", {
    type: "text", class: "drop-note-input", maxLength: 200,
    placeholder: "Other: why? (optional)", "aria-label": "Optional note for dropping as other",
    onkeydown: (e: KeyboardEvent) => {
      if (e.key === "Enter" && !e.isComposing && !e.repeat) {
        e.preventDefault();
        e.stopPropagation();
        onSubmit(input.value);
      } else if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onEscape();
      }
    },
  }) as HTMLInputElement;
  const row = h("div", { class: "menu-pick drop-note-pick" }, input,
    h("button", {
      type: "button", class: "ghost small-btn",
      onclick: () => onSubmit(input.value),
    }, "Drop"));
  return { input, row };
}

function bulkBar(): HTMLElement | "" {
  const picked = selectedCandidates();
  if (!picked.length) return "";
  const summary = h("summary", { class: "ghost-btn" }, "Drop all ▾");
  const { input: noteInput, row: noteRow } = dropNoteControls(
    (note) => { closeMenu(drop); void bulk("drop", "other", note); },
    () => { drop.open = false; summary.focus({ preventScroll: true }); },
  );
  const drop = h("details", { class: "drop-menu" },
    summary,
    h("div", { class: "menu" },
      ...DROP_REASONS.map((r) =>
        h("button", {
          onclick: () => { closeMenu(drop); void bulk("drop", r.value, r.value === "other" ? noteInput.value : undefined); },
        }, h("span", {}, r.label))),
      noteRow));
  const unlisted = picked.filter(hasUnlistedTeam).length;
  const left = picked.filter(needsOwnApprove).length - unlisted;
  const approvable = picked.length - left - unlisted;
  const teams = state.meta?.teams ?? [];
  const issueTeams = picked.filter((c) => !needsOwnApprove(c) && makesNewIssue(c))
    .map((c) => cardTeam(c, state.drafts.get(c.id) ?? {}));
  // Where Approve puts the issues, when one goes to a team other than yours.
  const where = issueTeams.some((t) => t !== teams[0])
    ? teams.map((t) => ({ name: t.name, count: issueTeams.filter((it) => it === t).length }))
        .filter((t) => t.count).map((t) => `${t.count} to ${t.name}`).join(" · ") : "";
  return h("div", { class: "bulk" },
    h("span", {}, `${picked.length} selected`),
    left ? h("span", { class: "muted small" }, approvable
      ? `${left} stale, follow-up, linked, or new-label card${left === 1 ? "" : "s"} left out`
      : "Decide stale, follow-up, linked, and new-label cards one at a time") : "",
    unlisted ? h("span", { class: "muted small" },
      `${unlisted} for a team that Settings no longer lists: decide ${unlisted === 1 ? "it" : "them"} one at a time`) : "",
    where && h("span", { class: "muted small" }, where),
    h("span", { class: "spacer" }),
    h("button", { class: "ghost", onclick: () => { state.selected.clear(); render(); } }, "Clear"),
    drop,
    approvable ? h("button", { class: "primary", onclick: () => void bulk("approve") }, `Approve ${approvable}`) : "",
  );
}

// ---- recently decided -------------------------------------------------------------------------------
// Approved and dropped cards of the last 30 days, after ⌘Z's 10 minutes are up: a dropped one can
// come back to the Inbox, an approved one links to what it became in Linear.
function decidedTag(i: DecidedItem): string {
  if (i.status === "dropped") {
    if (i.kind === "stale") return "Left as is";
    if (i.drop_reason === "other" && i.drop_note) return `Dropped · ${i.drop_note}`;
    return `Dropped · ${DROP_REASONS.find((r) => r.value === i.drop_reason)?.label ?? "Other"}`;
  }
  if (i.replied) return i.kind === "stale" ? "Pinged" : "Replied";
  if (i.delegate) return `Delegated to ${i.delegate}`;
  return i.kind === "close" ? "Closed" : i.kind === "comment" ? "Commented" : i.kind === "followup" ? "Followed up"
    : i.kind === "stale" ? "Reviewed" : "Approved";
}

function decidedMatches(i: DecidedItem): boolean {
  const q = state.filter.toLowerCase();
  return !q || [i.title, i.client_label, i.who, i.linear_identifier, i.target_issue, i.delegate, i.drop_note]
    .some((s) => s?.toLowerCase().includes(q));
}

/** A dropped or Replied card goes back to the Inbox. */
async function restoreDecided(i: DecidedItem) {
  try {
    await (i.replied ? api.undo(i.id) : api.restore(i.id));
    api.count("restore_candidate");
    await loadCandidates();
    goTab("inbox");
    state.focus = i.id;
    state.recapOpen = null;
    render();
    offerUndo(`"${i.title}" is back in the Inbox`, `"${i.title}" ${i.replied ? "marked as replied" : "dropped"} again`, async () => {
      await (i.replied ? api.replied(i.id) : api.drop(i.id, i.drop_reason ?? "other", i.drop_note));
      await loadCandidates();
    });
  } catch (e) {
    fail(e);
  }
}

function decidedList(): HTMLElement | "" {
  const d = state.decided;
  if (!d?.items.length) return "";
  const rows = d.items.filter(decidedMatches);
  const toggle = h("button", { type: "button", class: "link-btn", "aria-expanded": String(state.showDecided), onclick: () => {
    state.showDecided = !state.showDecided;
    state.decidedShown = DECIDED_PAGE;
    render();
  } }, state.showDecided ? "Hide" : "Show");
  const shown = rows.slice(0, state.decidedShown);
  return h("div", { class: "under-list decided" },
    h("div", { class: "muted small" },
      `${d.items.length}${d.more ? "+" : ""} decided in the last ${d.days} days`,
      state.filter && state.showDecided ? `, ${rows.length} matching` : "", " ", toggle),
    state.showDecided && h("div", { class: "under-list-rows" },
      ...shown.map((i) => {
        const ident = i.linear_identifier ?? i.target_issue;
        return h("div", { class: "decided-row" },
          h("span", { class: `dec-tag ${i.status}`, title: decidedTag(i) }, decidedTag(i)),
          h("span", { class: "dec-title", title: i.title }, i.title),
          h("span", { class: "muted small dec-from" }, [SOURCE_NAME[i.source] ?? i.source, i.who].filter(Boolean).join(" · ")),
          h("span", { class: "muted small dec-when" }, shortWhen(i.decided_at)),
          i.status === "dropped" || i.replied
            ? h("button", { class: "link-btn", title: "Put it back in the Inbox", onclick: () => void restoreDecided(i) }, "Restore")
            : i.linear_url ? link(`${ident} ↗`, i.linear_url, "link small")
            : h("span", { class: "muted small" }, ident ?? ""));
      }),
      !rows.length ? h("p", { class: "muted small" }, "None match the filter.") : "",
      rows.length > shown.length ? h("button", { class: "link-btn", onclick: () => {
        state.decidedShown += DECIDED_PAGE;
        render();
      } }, `Show ${Math.min(DECIDED_PAGE, rows.length - shown.length)} more`) : ""),
  );
}

// ---- mute rules ---------------------------------------------------------------------------------
const MUTE_KIND = { sender: "Sender", channel: "Slack channel", repo: "GitHub repo" } as const;

/** After a drop: if this sender, channel or repo keeps getting dropped, offer to mute it. */
async function suggestMute(c: Candidate) {
  try {
    const { suggestion: s } = await api.muteSuggestion(c.id);
    if (!s) return;
    toast(`You've dropped ${s.drops} from ${s.label} in the last 30 days. Stop proposing them?`, [
      { label: `Mute ${s.label}`, run: () => void mute(s) },
      { label: "Not now", run: () => void api.declineMute(s).catch(() => undefined) },
    ], false, 15000);
  } catch {
    /* a suggestion is a nicety; never get in the way of the drop */
  }
}

/** Mute a key, and drop what's already waiting from it. Undo brings both back. */
async function mute(key: MuteKey, alsoDrop: Candidate | null = null) {
  try {
    if (alsoDrop) {
      await api.drop(alsoDrop.id, "noise");
      state.candidates = state.candidates.filter((x) => x.id !== alsoDrop.id);
      await swipeAway(alsoDrop.id, "drop");
    }
    const { rule, dropped_ids } = await api.addMute(key);
    api.count("mute");
    await loadCandidates();
    render();
    const back = [...(alsoDrop ? [alsoDrop.id] : []), ...dropped_ids];
    const more = dropped_ids.length ? ` and dropped ${dropped_ids.length} more from it` : "";
    offerUndo(`${alsoDrop ? "Dropped and muted" : "Muted"} ${key.label}${more}`,
      `${key.label} unmuted${back.length ? `, ${back.length} card${back.length === 1 ? "" : "s"} back in the Inbox` : ""}`,
      async () => {
        await api.deleteMute(rule.id);
        if (back.length) return await undoDecisions(back, false);
        await loadCandidates();
      });
  } catch (e) {
    fail(e);
  }
}

async function unmute(rule: MuteRule) {
  try {
    await api.deleteMute(rule.id);
    api.count("unmute");
    state.mutes = state.mutes.filter((r) => r.id !== rule.id);
    render();
    offerUndo(`Unmuted ${rule.label}`, `${rule.label} muted again`, async () => {
      await api.addMute(rule, false);
      await loadCandidates();
    });
  } catch (e) {
    fail(e);
  }
}

function mutedList(): HTMLElement | "" {
  if (!state.mutes.length) return "";
  const toggle = h("button", { type: "button", class: "link-btn", "aria-expanded": String(state.showMutes),
    onclick: () => { state.showMutes = !state.showMutes; render(); } },
    state.showMutes ? "Hide" : "Show");
  return h("div", { class: "under-list" },
    h("div", { class: "muted small" }, `${state.mutes.length} muted `, toggle),
    state.showMutes && h("div", { class: "under-list-rows" }, ...state.mutes.map((r) =>
      h("div", { class: "under-list-row" },
        h("span", {}, r.label),
        h("span", { class: "muted small" }, `${MUTE_KIND[r.kind]}${r.kind === "sender" ? ` (${SOURCE_NAME[r.source]})` : ""}`),
        h("span", { class: "muted small" }, r.blocked ? `blocked ${r.blocked}` : "nothing blocked yet"),
        h("button", { class: "ghost small-btn", onclick: () => void unmute(r) }, "Unmute")))),
  );
}

/** Drop asks why, so the sweep can learn what to stop proposing. */
function dropMenu(c: Candidate, busy: boolean): HTMLElement {
  const summary = h("summary", { class: `ghost-btn${busy ? " disabled" : ""}`, title: "Drop, and say why",
    "data-focus": `drop-${c.id}`, ...explained("drop") }, "Drop ▾");
  const { input: noteInput, row: noteRow } = dropNoteControls(
    (note) => { closeMenu(menu); void drop(c, "other", note); },
    () => { menu.open = false; summary.focus({ preventScroll: true }); },
  );
  const menu = h("details", { class: "drop-menu reason-menu" },
    summary,
    h("div", { class: "menu", role: "menu" },
      ...DROP_REASONS.map((r, i) =>
        h("button", {
          role: "menuitem", title: r.hint,
          onclick: () => { closeMenu(menu); void drop(c, r.value, r.value === "other" ? noteInput.value : undefined); },
        }, h("span", {}, r.label), h("kbd", {}, String(i + 1)))),
      noteRow,
      ...(c.mute_keys ?? []).map((k, i) => h("button", {
        role: "menuitem", class: `mute-item${i === 0 ? " first" : ""}`,
        title: `Drop this and stop proposing anything from ${k.label} (${MUTE_KIND[k.kind].toLowerCase()})`,
        onclick: () => { closeMenu(menu); void mute(k, c); },
      }, h("span", {}, `Drop and mute ${k.label}`))),
    ),
  );
  return menu;
}

/** The card's icon doubles as a menu: pick the right task type when the sweep guessed wrong. */
function typeMenu(c: Candidate): HTMLElement {
  const current = (c.category && c.category in CATEGORY_NAME ? c.category : "admin") as Category;
  const menu = h("details", { class: "drop-menu type-menu" },
    h("summary", { title: `${CATEGORY_NAME[current]}. Click to change the type`, "aria-label": "Change the task type",
      "data-focus": `type-${c.id}` },
      taskAvatar(c.client_label, current, "lg")),
    h("div", { class: "menu", role: "menu" },
      h("div", { class: "menu-head muted small" }, "Task type"),
      ...CATEGORIES.map((cat) => h("button", {
        role: "menuitemradio", "aria-checked": String(cat === current), class: cat === current ? "on" : "",
        onclick: () => { closeMenu(menu); if (cat !== current) void setCategory(c, cat); },
      }, h("span", { class: `type-swatch cat-${cat}` }, categoryIcon(cat, 13)), h("span", {}, CATEGORY_NAME[cat]),
        cat === current ? h("span", { class: "check" }, "✓") : ""))));
  return menu;
}

async function setCategory(c: Candidate, category: Category) {
  const before = c.category;
  try {
    const updated = await api.editCandidate(c.id, { category });
    api.count("set_category");
    state.candidates = state.candidates.map((x) => (x.id === c.id ? { ...x, category: updated.category } : x));
    render();
    offerUndo(`Type set to ${CATEGORY_NAME[category]}`, "type change reverted", async () => {
      const back = await api.editCandidate(c.id, { category: (before as Category) ?? null });
      state.candidates = state.candidates.map((x) => (x.id === c.id ? { ...x, category: back.category } : x));
    });
  } catch (e) {
    fail(e);
  }
}

function candidateCard(c: Candidate): HTMLElement {
  const card = candidateCardBody(c);
  const body = h("div", { class: "card-body" });
  body.append(...Array.from(card.childNodes));
  card.append(typeMenu(c), body);
  return card;
}

// ---- reply drafts -------------------------------------------------------------------------------
const openReplies = new Set<number>();
const closedFollowupReplies = new Set<number>();

/** The reply or follow-up nudge the sweep drafted: edit it, then copy it. */
function replyBox(c: Candidate, d: CandidateEdit): HTMLElement {
  const isFollowup = c.kind === "followup";
  const text = () => (d.reply_draft ?? c.reply_draft ?? "").trim();
  const area = h("textarea", {
    class: "reply-input", rows: 3, value: d.reply_draft ?? c.reply_draft ?? "",
    "aria-label": isFollowup ? "Draft follow-up message" : "Draft reply",
    "data-edit": `inbox-reply-${c.id}`,
    oninput: (e: Event) => { d.reply_draft = (e.target as HTMLTextAreaElement).value; },
  });
  const copy = async (thenOpen: boolean) => {
    if (!text()) return;
    if (await copyText(text())) {
      api.count(thenOpen ? "copy_reply_open_slack" : "copy_reply");
      toast(thenOpen ? "Message copied. Paste it in Slack." : "Message copied");
    } else toast("Couldn't copy the message", undefined, true);
    if (thenOpen && c.source_url) openUrl(c.source_url);
  };
  const first = (c.reply_draft ?? "").split("\n")[0];
  const isOpen = isFollowup ? !closedFollowupReplies.has(c.id) : openReplies.has(c.id);
  return h("details", {
    class: "reply", open: isOpen,
    ontoggle: (e: Event) => {
      const opened = (e.target as HTMLDetailsElement).open;
      if (isFollowup) {
        if (opened) closedFollowupReplies.delete(c.id); else closedFollowupReplies.add(c.id);
      } else {
        if (opened) openReplies.add(c.id); else openReplies.delete(c.id);
      }
    },
  },
    h("summary", {}, h("span", { class: "reply-label" }, isFollowup ? "Follow-up message" : "Draft reply"),
      h("span", { class: "reply-snippet muted" }, first.length > 90 ? first.slice(0, 90) + "…" : first)),
    area,
    h("div", { class: "reply-actions" },
      h("button", { class: "ghost-btn", "data-copy": "reply", ...explained("copy"), onclick: (e: Event) => { e.stopPropagation(); void copy(false); } }, "Copy", h("kbd", {}, "n")),
      c.source === "slack" && h("button", { class: "ghost-btn", onclick: (e: Event) => { e.stopPropagation(); void copy(true); } },
        "Copy and open in Slack"),
      h("span", { class: "muted small" }, isFollowup
        ? "Send it yourself, then click Followed up to push the due date forward."
        : "Edits are kept when you approve.")));
}

// ---- issue previews ---------------------------------------------------------------------------
type PreviewState = { loading: true } | { error: string } | { issue: IssuePreview };
const previews = new Map<string, PreviewState>();      // by identifier, for this session
const openPreviews = new Set<number>();                // cards whose preview is expanded

function loadPreview(ident: string) {
  const known = previews.get(ident);
  if (known && !("error" in known)) return;
  previews.set(ident, { loading: true });
  api.issuePreview(ident)
    .then((issue) => previews.set(ident, { issue }))
    .catch((e) => previews.set(ident, { error: e instanceof ApiError ? e.message : String(e) }))
    .finally(() => {
      // Re-draw, for the linked issue's facts and the merge plan. While typing, swap only the
      // preview bodies in place, so the typing isn't interrupted.
      if (!editing()) { render(); return; }
      document.querySelectorAll(`.dup-preview[data-ident="${ident}"] > .dup-body`)
        .forEach((el) => el.replaceWith(previewBody(ident)));
    });
}

function previewBody(ident: string): HTMLElement {
  const p = previews.get(ident);
  if (!p || "loading" in p) return h("div", { class: "dup-body muted small" }, "Loading…");
  if ("error" in p) return h("div", { class: "dup-body muted small" }, `Couldn't load ${ident}: ${p.error}`);
  const i = p.issue;
  const facts = [
    i.priority ? `${priorityName(i.priority)} priority` : "",
    i.due_date ? `due ${i.due_date}` : "",
    i.assignee ?? "Unassigned",
    i.client ?? i.project ?? "",
    i.updated_at ? `updated ${when(i.updated_at).replace(/^(Today|Yesterday)/, (w) => w.toLowerCase())}` : "",
  ].filter(Boolean);
  return h("div", { class: "dup-body" },
    h("div", { class: "dup-facts" },
      h("span", { class: `chip st-${i.state.type}` }, i.state.name),
      h("span", { class: "muted small" }, facts.join(" · "))),
    i.description
      ? h("div", { class: "dup-desc" }, i.description + (i.description_truncated ? " …" : ""))
      : h("p", { class: "muted small" }, "No description."),
    i.comments.length > 0 && h("div", { class: "dup-comments" },
      h("div", { class: "muted small" },
        `${i.comment_count} comment${i.comment_count === 1 ? "" : "s"}${i.comment_count > 3 ? ", latest 3" : ""}`),
      ...i.comments.map((cm) => h("div", { class: "dup-comment" },
        h("div", { class: "muted small" }, `${cm.author} · ${when(cm.created_at)}`),
        h("div", {}, cm.body)))),
    link(`Open ${i.identifier} in Linear ↗`, i.url, "link small"));
}

// ---- suggestions that look handled already ----------------------------------------------------
function handledWhen(iso: string | null | undefined): string {
  if (!iso) return "";
  const days = Math.round((Date.parse(localToday() + "T12:00:00") - Date.parse(isoDay(new Date(iso)) + "T12:00:00")) / 864e5);
  return days <= 0 ? "today" : days === 1 ? "yesterday" : days < 7 ? `${days} days ago` : `on ${shortDay(isoDay(new Date(iso)))}`;
}

function handledLine(hd: Handled): string {
  const verb = hd.how === "opened" ? "was opened" : hd.how === "canceled" ? "was canceled"
    : hd.how === "updated" ? "was updated" : "was closed";
  return `${hd.identifier} ${verb} ${handledWhen(hd.at)}`.trim();
}

function handledReason(hd: Handled): DropReason {
  return hd.how === "opened" ? "duplicate" : "already_done";
}

async function keepCandidate(c: Candidate) {
  try {
    const updated = await api.keep(c.id);
    api.count("keep_handled");
    state.candidates = state.candidates.map((x) => (x.id === c.id ? updated : x));
  } catch (e) {
    fail(e);
  }
  render();
}

function handledPanel(c: Candidate, busy: boolean): HTMLElement {
  const hd = c.handled!;
  const done = hd.how === "done";
  return h("div", { class: "handled" },
    done
      ? h("div", { class: "handled-text" }, h("strong", {}, "Looks done already. "), `${hd.why} `, hd.url ? link("Open ↗", hd.url, "link") : "")
      : h("div", { class: "handled-text" },
        h("strong", {}, "Looks handled in Linear. "),
        `${handledLine(hd)}: `, link(hd.title ?? "", hd.url ?? null, "link"),
        hd.why && hd.why !== "similar title" ? h("span", { class: "muted small" }, ` (${hd.why})`) : ""),
    h("div", { class: "handled-actions" },
      h("button", { class: "ghost small-btn", disabled: busy, ...explained("dropHandled"), onclick: () => void drop(c, handledReason(hd)) },
        hd.how === "opened" ? "Drop as duplicate" : "Drop as already done"),
      h("button", { class: "ghost-btn small-btn", disabled: busy, ...explained("keep"), title: done ? "It is not done: remove this note" : `${hd.identifier} doesn't cover this; don't suggest it again`,
        onclick: () => void keepCandidate(c) }, "Keep")));
}

/** Above the Inbox cards: how many look handled in Linear, with one click to drop them all. */
function handledBanner(): HTMLElement | "" {
  const hits = state.candidates.filter((c) => c.handled?.identifier);
  if (!hits.length) return "";
  const dropAll = async () => {
    const done: number[] = [];
    for (const c of hits) {
      try { await api.drop(c.id, handledReason(c.handled!)); done.push(c.id); } catch (e) { fail(e); }
    }
    await loadCandidates();
    render();
    if (!done.length) return;
    api.count("drop_handled");
    offerUndo(`Dropped ${done.length} handled in Linear`, `${done.length} back in the Inbox`,
      () => undoDecisions(done, false));
  };
  return h("div", { class: "banner handled-banner" },
    h("span", {}, `${hits.length} suggestion${hits.length === 1 ? " looks" : "s look"} handled in Linear already: `,
      hits.slice(0, 3).map((c) => c.handled!.identifier).join(", "), hits.length > 3 ? "…" : ""),
    h("span", { class: "spacer" }),
    h("button", { class: "ghost small-btn", onclick: () => void dropAll() }, `Drop ${hits.length === 1 ? "it" : `all ${hits.length}`}`));
}

// ---- linked issues: Merge, Create new or Drop ---------------------------------------------------
type LinkPick = NonNullable<Candidate["duplicate_advice"]>;
const PICKS: { value: LinkPick; label: string; action: Action }[] = [
  { value: "merge", label: "Merge", action: "merge" }, { value: "new", label: "Create new", action: "create" },
  { value: "drop", label: "Drop", action: "dropPick" },
];
/** Claude's advice in words: the list chip ("Adds to ENG-123") and the box heading. */
const ADVICE_WORDS: Record<LinkPick, string> = { merge: "Adds to", drop: "Same as", new: "Related to" };

/** A linked card's pick, its 2 merge boxes and its drop reason, until the app restarts. */
type LinkChoice = { pick: LinkPick; moveDue: boolean; raisePriority: boolean; reason: DropReason; note: string };
const linkChoices = new Map<number, LinkChoice>();
const openComments = new Set<number>();        // linked cards whose merge comment is in a text box

/** A Task or Waiting card the sweep linked to one of your open issues. */
function isLinked(c: Candidate): boolean {
  return !!c.possible_duplicate && (c.kind === "task" || c.kind === "waiting");
}

function linkChoice(c: Candidate): LinkChoice {
  let ch = linkChoices.get(c.id);
  if (!ch) {
    ch = { pick: c.duplicate_advice ?? "merge", moveDue: true, raisePriority: true, reason: "duplicate", note: "" };
    linkChoices.set(c.id, ch);
  }
  return ch;
}

/** The linked issue: from the issue list, else from its preview, loaded on first use. A preview
 *  that failed is not loaded again here (opening "Show description and comments" retries). */
function linkedIssue(ident: string): Issue | undefined {
  const known = state.issues.find((i) => i.identifier === ident);
  if (known) return known;
  const p = previews.get(ident);
  if (!p) loadPreview(ident);
  return p && "issue" in p ? p.issue : undefined;
}

/** What a merge can change on the issue: the card's due date when it is sooner, and its priority
 *  when it is higher (a smaller number that is not 0). Null when it can't. */
function mergeChanges(c: Candidate, issue: Issue): { due: string | null; priority: number | null } {
  const d = state.drafts.get(c.id) ?? {};
  const due = "due_date" in d ? d.due_date ?? null : c.due_date;
  const priority = "priority" in d ? d.priority ?? 0 : c.priority;
  return {
    due: due && (!issue.due_date || due < issue.due_date) ? due : null,
    priority: priority > 0 && (issue.priority === 0 || priority < issue.priority) ? priority : null,
  };
}

/** The default merge comment, from what the card shows. The backend adds the source line. */
function mergeComment(c: Candidate, d: CandidateEdit): string {
  const title = ("title" in d ? d.title : c.title) || c.title;
  const due = "due_date" in d ? d.due_date : c.due_date;
  const steps = (d.steps ?? c.steps).filter((s) => s.trim());
  return [
    `**More from ${c.source === "manual" ? "a capture" : SOURCE_NAME[c.source]}${c.who ? ` · ${c.who}` : ""}:** ${title}`,
    c.why ?? "",
    c.excerpt && linearChoices().quote_excerpt ? c.excerpt.split("\n").map((line) => `> ${line}`).join("\n") : "",
    linearChoices().quote_excerpt ? Object.entries(c.prep_brief).map(([part, text]) => `- **${part}:** ${text.replace(ISSUE_REF, "$1 ($2)")}`).join("\n") : "",
    steps.length ? ["**Steps**", ...steps.map((s) => `- [ ] ${s}`)].join("\n") : "",
    due ? `**Due:** ${due}` : "",
  ].filter(Boolean).join("\n\n");
}

/** The comment a merge posts: the text edited in the draft, else the default. */
function commentToPost(c: Candidate, d: CandidateEdit): string {
  return (d.comment ?? "").trim() || mergeComment(c, d);
}

/** Expandable "Show description and comments" preview shared by linked and stale cards. */
function issuePreviewDetails(cid: number, ident: string): HTMLElement {
  if (openPreviews.has(cid) && !previews.has(ident)) loadPreview(ident);
  return h("details", {
    class: "dup-preview", "data-ident": ident, open: openPreviews.has(cid),
    ontoggle: (e: Event) => {
      const open = (e.currentTarget as HTMLDetailsElement).open;
      if (open === openPreviews.has(cid)) return;      // re-created open by a render, not a click
      if (open) { openPreviews.add(cid); loadPreview(ident); } else openPreviews.delete(cid);
    },
  }, h("summary", { "data-focus": `preview-${cid}` }, "Show description and comments"), previewBody(ident));
}

/** The open issue a card is linked to, and the switch: Merge, Create new or Drop. */
function linkBox(c: Candidate, busy: boolean): HTMLElement {
  const ident = c.possible_duplicate!;
  const advice = c.duplicate_advice ?? "merge";
  const ch = linkChoice(c);
  const issue = linkedIssue(ident);
  const loaded = previews.get(ident);
  const preview = issuePreviewDetails(c.id, ident);
  return h("div", { class: "link-box" },
    h("div", { class: "link-head" }, `${ADVICE_WORDS[advice]} an open issue`),
    h("div", { class: "link-issue" }, link(ident, issue?.url ?? null, "link"), issue ? ` ${issue.title}` : ""),
    issue
      ? h("div", { class: "link-facts" },
          h("span", { class: `pill ${statusClass(issue.state)}` }, issue.state.name),
          issue.priority ? h("span", { class: `pill ${PRIO_CLASS[issue.priority]}` }, priorityName(issue.priority)) : "",
          issue.due_date ? h("span", {}, `due ${dateText(issue.due_date)}`) : "")
      : h("div", { class: "link-facts" },
          loaded && "error" in loaded ? `Couldn't load ${ident}: ${loaded.error}` : "Loading…"),
    preview,
    h("div", { class: "segmented link-switch", role: "group", "aria-label": `What to do with ${ident}` },
      ...PICKS.map((p) => h("button", {
        class: `seg${ch.pick === p.value ? " on" : ""}`, "aria-pressed": String(ch.pick === p.value), disabled: busy,
        "data-focus": `link-${c.id}-${p.value}`, ...explained(p.action),
        onclick: () => { ch.pick = p.value; render(); },
      }, p.label, p.value === advice ? h("span", { class: "rec-dot", title: `${agentName()}'s recommendation` }) : ""))),
    h("div", { class: "link-reason" },
      h("strong", {}, `${agentName()} recommends ${PICKS.find((p) => p.value === advice)!.label}`),
      c.duplicate_reason ? `: ${c.duplicate_reason}` : "."));
}

/** Merge picked: each change the merge will make to the linked issue. */
function mergePlan(c: Candidate, d: CandidateEdit, busy: boolean): HTMLElement {
  const ident = c.possible_duplicate!;
  const ch = linkChoice(c);
  const issue = linkedIssue(ident);
  const change = issue ? mergeChanges(c, issue) : { due: null, priority: null };
  const links = (c.source_url ? 1 : 0) + c.links.length;
  const box = (field: string, checked: boolean, set: (v: boolean) => void, ...label: Child[]) => h("label", { class: "plan-step" },
    h("input", { type: "checkbox", checked, disabled: busy, "data-focus": `merge-${c.id}-${field}`,
      onchange: (e: Event) => { set((e.target as HTMLInputElement).checked); render(); } }),
    h("span", {}, ...label));
  const editComment = () => {
    openComments.add(c.id);
    render();
    document.querySelector<HTMLTextAreaElement>(`.card[data-id="${c.id}"] .merge-plan textarea`)?.focus();
  };
  return h("div", { class: "merge-plan" },
    h("div", { class: "plan-head" }, `Merge will change ${ident}`),
    h("div", { class: "plan-step" }, h("span", { class: "plan-ic" }, "✎"), h("span", {}, "Post this comment"),
      !openComments.has(c.id) && h("button", { class: "link-btn", onclick: editComment }, "Edit")),
    openComments.has(c.id)
      ? h("textarea", { class: "comment-input", rows: 6, value: commentToPost(c, d), "aria-label": `Comment to post on ${ident}`,
          maxLength: 4000,
          oninput: (e: Event) => {
            const text = (e.target as HTMLTextAreaElement).value;
            if (text.trim()) d.comment = text; else delete d.comment;
          } })
      : h("div", { class: "plan-comment md" }, ...renderMarkdown(commentToPost(c, d))),
    issue && change.due ? box("due", ch.moveDue, (v) => { ch.moveDue = v; }, "Move the due date ",
      h("s", {}, issue.due_date ? dateText(issue.due_date) : "none"), " → ",
      h("b", { class: "plan-new" }, dateText(change.due))) : "",
    issue && change.priority ? box("priority", ch.raisePriority, (v) => { ch.raisePriority = v; }, "Raise the priority ",
      h("s", {}, priorityName(issue.priority)), " → ",
      h("b", { class: "plan-new" }, priorityName(change.priority))) : "",
    c.subtasks.length || d.subtasks?.length ? subtaskEditor(c, d) : "",
    links ? h("div", { class: "plan-step" }, h("span", { class: "plan-ic" }, "+"),
      h("span", {}, `Attach ${links} link${links === 1 ? "" : "s"}`)) : "",
  );
}

/** Drop picked: the reasons, with Duplicate picked first; 1–6 pick one. */
function dropPlan(c: Candidate): HTMLElement {
  const ch = linkChoice(c);
  return h("div", { class: "drop-plan", role: "radiogroup", "aria-label": "Why drop it" },
    ...DROP_REASONS.map((r, i) => h("label", { class: "plan-step", title: r.hint },
      h("input", { type: "radio", name: `drop-${c.id}`, checked: ch.reason === r.value, "data-focus": `drop-${c.id}-${r.value}`,
        onchange: () => { ch.reason = r.value; render(); } }),
      h("span", {}, r.label), h("kbd", {}, String(i + 1)))),
    ch.reason === "other" && h("input", {
      type: "text", class: "drop-note-input drop-plan-note", maxLength: 200, value: ch.note,
      "data-edit": `drop-note-${c.id}`,
      placeholder: "Optional note for future sweeps (e.g. weekly standup, never a task)",
      "aria-label": "Optional note for dropping as other",
      oninput: (e: Event) => { ch.note = (e.target as HTMLInputElement).value; },
    }));
}

/** A task or a waiting card that would become a new issue: it shows the issue fields, and Replied can
 *  approve it with no issue instead. */
function makesNewIssue(c: Candidate): boolean {
  return (c.kind === "task" || c.kind === "waiting") && (!isLinked(c) || linkChoice(c).pick === "new");
}

// ---- weekly stale-issue cards -------------------------------------------------------------------
const staleChoices = new Map<number, StaleAction>();

function staleActionOf(c: Candidate): StaleAction {
  return staleChoices.get(c.id) ?? recommendedStaleAction(c.signal);
}

function stalePriorityVal(c: Candidate, d: ApproveIn, issue: Issue | undefined): number {
  if ("priority" in d && d.priority !== undefined) return d.priority;
  return suggestedLowerPriority(issue?.priority ?? c.priority);
}

function staleDueVal(c: Candidate, d: ApproveIn, issue: Issue | undefined): string | null {
  if ("due_date" in d) return d.due_date ?? null;
  return c.due_date ?? issue?.due_date ?? null;
}

/** Execute the chosen action on a stale-issue card (all Linear changes go through the Undo banner). */
async function actOnStale(c: Candidate): Promise<void> {
  const key = `c${c.id}`;
  if (state.busy.has(key)) return;
  const action = staleActionOf(c);
  const d = state.drafts.get(c.id) ?? {};
  const ident = c.target_issue ?? c.title;
  const issueRef = c.target_issue ? linkedIssue(c.target_issue) : undefined;

  if (action === "ping") {
    const text = (d.reply_draft ?? staleNudge(c.title, c.reply_draft)).trim();
    if (!text) return;
    if (!(await copyText(text))) {
      toast("Couldn't copy the message", undefined, true);
      return;
    }
  }

  state.busy.add(key);
  render();
  try {
    if (action === "ping") {
      await api.replied(c.id);
      api.count("approve_stale");
      await finishCandidateDecision(c);
      const outcome = staleOutcomeText("ping", ident);
      offerUndo(outcome.banner, outcome.undone, () => undoDecisions([c.id], false));
      return;
    }
    const edit: ApproveIn = { stale_action: action };
    if (action === "redate") edit.due_date = staleDueVal(c, d, issueRef);
    if (action === "lower_priority") edit.priority = stalePriorityVal(c, d, issueRef);
    const { candidate, issue, warnings } = await api.approve(c.id, edit);
    api.count("approve_stale");
    await finishCandidateDecision(c);
    if (action === "close" || action === "cancel") {
      state.issues = state.issues.filter((i) => i.id !== issue.id);
      void loadDoneThisWeek();
      await loadToday().catch(() => undefined);
    } else {
      state.issues = state.issues.map((i) => (i.id === issue.id ? issue : i));
      previews.delete(issue.identifier);
    }
    const outcome = staleOutcomeText(action, candidate.linear_identifier ?? ident, {
      dueText: issue.due_date ? dateText(issue.due_date) : undefined,
      priorityName: priorityName(issue.priority),
    });
    offerUndo(outcome.banner, outcome.undone, () => undoDecisions([c.id], true),
      candidate.linear_url ? { label: "Open", run: () => openUrl(candidate.linear_url!) } : undefined);
    for (const w of warnings) toast(w, undefined, true);
  } catch (e) {
    fail(e);
  } finally {
    state.busy.delete(key);
    render();
  }
}

function staleBox(c: Candidate, d: ApproveIn, busy: boolean): HTMLElement {
  const ident = c.target_issue!;
  const issue = linkedIssue(ident);
  const rec = recommendedStaleAction(c.signal);
  const action = staleActionOf(c);
  const preview = issuePreviewDetails(c.id, ident);

  const dueVal = staleDueVal(c, d, issue);
  const prioVal = stalePriorityVal(c, d, issue);
  const control = action === "redate"
    ? h("div", { class: "stale-control" },
        h("span", { class: "muted small" }, "Due date"),
        dateInput(dueVal, (v) => { d.due_date = v; render(); }, "", `due-${c.id}`),
        dueVal && h("button", {
          type: "button", class: "link-btn", disabled: busy,
          onclick: () => {
            d.due_date = null;
            render();
            document.querySelector<HTMLElement>(`[data-focus="due-${c.id}"]`)?.focus({ preventScroll: true });
          },
        }, "Clear date"))
    : action === "lower_priority"
      ? h("div", { class: "stale-control" },
          h("span", { class: "muted small" }, "New priority"),
          priorityPill(prioVal, (v) => { d.priority = v; render(); }, `priority-${c.id}`))
      : action === "ping"
        ? h("div", { class: "stale-ping" },
            h("textarea", {
              class: "reply-input", rows: 3, "aria-label": "Follow-up message",
              "data-edit": `inbox-ping-${c.id}`,
              value: d.reply_draft ?? staleNudge(c.title, c.reply_draft),
              oninput: (e: Event) => { d.reply_draft = (e.target as HTMLTextAreaElement).value; },
            }),
            h("div", { class: "muted small" }, "Copies the message to your clipboard. TodoHub never sends messages."))
        : h("div", { class: "stale-note muted small" },
            action === "close"
              ? `Marks ${ident} done in Linear. Undo brings it back.`
              : `Moves ${ident} to Canceled in Linear. Undo brings it back.`);

  return h("div", { class: "link-box stale-box" },
    h("div", { class: "link-head" }, c.signal === "stale_redate" ? "Repeatedly pushed" : "Weekly check-in"),
    issue ? h("div", { class: "link-facts" },
      h("span", { class: `pill ${statusClass(issue.state)}` }, issue.state.name),
      issue.priority ? h("span", { class: `pill ${PRIO_CLASS[issue.priority]}` }, priorityName(issue.priority)) : "",
      issue.due_date ? h("span", {}, `due ${dateText(issue.due_date)}`) : "",
      issue.client ? h("span", { class: "ib-chip client" }, issue.client) : "") : "",
    preview,
    h("div", { class: "stale-switch", role: "group", "aria-label": `What to do with ${ident}` },
      ...STALE_ACTIONS.map((a) => h("button", {
        type: "button",
        class: `stale-opt${action === a.value ? " on" : ""}`, "aria-pressed": String(action === a.value), disabled: busy,
        "data-focus": `stale-${c.id}-${a.value}`, ...explained(STALE_EXPLAINED[a.value]),
        onclick: () => { staleChoices.set(c.id, a.value); render(); },
      }, a.label, a.value === rec ? h("span", { class: "rec-dot", title: "Suggested action" }) : ""))),
    control);
}

const DECIDE: Record<Candidate["kind"], Action> = {
  task: "approve", waiting: "track", close: "closeIssue", comment: "comment", followup: "followup", stale: "pick",
};
const STALE_EXPLAINED: Record<StaleAction, Action> = {
  close: "staleClose", cancel: "staleCancel", redate: "staleDate", lower_priority: "stalePriority", ping: "stalePing",
};

/** Exhaustive primary button label for every Inbox card kind and linked-card pick. */
function primaryActionLabel(c: Candidate, d: ApproveIn, refIssue: Issue | undefined, pick: LinkPick | null): string {
  if (pick === "merge") return `Merge into ${c.possible_duplicate}`;
  if (pick === "drop") return "Drop";
  if (pick === "new" && c.kind === "task") return "Create issue";
  switch (c.kind) {
    case "task": return "Approve";
    case "waiting": return "Track";
    case "close": return `Close ${c.target_issue}`;
    case "comment": return "Post update";
    case "followup": return "Followed up";
    case "stale":
      return staleActionLabel(staleActionOf(c), c.target_issue, {
        due: staleDueVal(c, d, refIssue),
        priorityName: priorityName(stalePriorityVal(c, d, refIssue)),
      });
  }
}

/** The card's main button, a and ⌘↩: a stale or linked card does its pick; any other card is approved. */
function decide(c: Candidate) {
  if (c.kind === "stale") { void actOnStale(c); return; }
  if (!isLinked(c)) { void approve(c); return; }
  const ch = linkChoice(c);
  if (ch.pick === "merge") void merge(c);
  else if (ch.pick === "drop") void drop(c, ch.reason, ch.reason === "other" ? ch.note : undefined);
  else void approve(c);
}

/** A team of Settings → Linear other than yours. Null for your own team, and for a team that is no longer listed. */
function otherTeamByKey(key: string | null | undefined): CardTeam | null {
  return (state.meta?.teams ?? []).slice(1).find((t) => t.key === key) ?? null;
}

/** The other team this card's issue goes in: the one picked on the card, else the one the sweep recommends. */
function otherTeam(c: Candidate, d: ApproveIn): CardTeam | null {
  return otherTeamByKey(d.team_key ?? c.team_key);
}

/** The team the card shows, yours included. Undefined until the teams are read. */
function cardTeam(c: Candidate, d: ApproveIn): CardTeam | undefined {
  return otherTeam(c, d) ?? state.meta?.teams[0];
}

/** The key of the team the sweep recommends for this card, when Settings → Linear does not list it. */
function unlistedTeamKey(c: Candidate): string | null {
  const teams = state.meta?.teams;
  return c.team_key && teams && !teams.some((t) => t.key === c.team_key) ? c.team_key : null;
}

/** Pick the card's team. The control changes form when the Team box shows or goes, so the focus follows it. */
function pickTeam(c: Candidate, d: ApproveIn, key: string) {
  const focused = (document.activeElement as HTMLElement | null)?.dataset.focus ?? "";
  d.team_key = key;
  render();
  if (focused === `team-${c.id}` || focused.startsWith(`team-${c.id}-`)) {
    document.querySelector<HTMLElement>(`[data-focus="team-${c.id}-${key}"], [data-focus="team-${c.id}"]`)
      ?.focus({ preventScroll: true });
  }
}

/** The team field of a card, when Settings → Linear lists other teams. */
function teamSelect(teams: CardTeam[], value: string, onChange: (key: string) => void, focusKey: string): HTMLElement {
  return h("select", { class: "team", title: "The Linear team the issue goes in", "aria-label": "Team", "data-focus": focusKey,
      onkeydown: noTypeAhead, onchange: (e: Event) => onChange((e.target as HTMLSelectElement).value) },
    ...teams.map((t) => h("option", { value: t.key, selected: t.key === value }, t.private ? `${t.name} (private)` : t.name)));
}

/** Who sees an issue in this team. */
function seenBy(team: CardTeam): string {
  if (!team.private) return "The whole workspace sees its issues.";
  const members = membersText(team);
  return `${members[0].toUpperCase()}${members.slice(1)} see its issues.`;
}

/** A card that goes to another team, or that the sweep recommends for one: who sees the issue there, the switch
 *  (a select from 4 teams, where the names do not fit), and Claude's reason. A recommended team that Settings →
 *  Linear does not list gets a notice: the issue goes to the team the box shows. */
function teamBox(c: Candidate, d: ApproveIn, teams: CardTeam[], busy: boolean): HTMLElement {
  const team = otherTeam(c, d);
  const shown = team ?? teams[0];
  const recommended = otherTeamByKey(c.team_key);
  const unlisted = unlistedTeamKey(c);
  const reason = c.team_reason ? `: ${c.team_reason}` : ".";
  return h("div", { class: "link-box team-box" },
    h("div", { class: "link-head" }, "Team"),
    h("div", { class: "link-issue" }, team?.private ? lockIcon(12) : "", h("strong", {}, shown.name),
      team ? ` is a ${team.private ? "private" : "public"} team. ${seenBy(team)}` : ` is your team. ${seenBy(shown)}`),
    team ? h("div", { class: "link-facts" }, `The issue gets ${team.private ? "no excerpt and " : ""}no project.`) : "",
    teams.length < 2 ? "" : teams.length > 3 ? teamSelect(teams, shown.key, (key) => pickTeam(c, d, key), `team-${c.id}`)
      : h("div", { class: "segmented link-switch", role: "group", "aria-label": "Team" },
          ...teams.map((t) => h("button", {
            class: `seg${t.key === shown.key ? " on" : ""}`, "aria-pressed": String(t.key === shown.key), disabled: busy,
            "data-focus": `team-${c.id}-${t.key}`, title: t.name, onclick: () => pickTeam(c, d, t.key),
          }, h("span", { class: "seg-name" }, t.name), t.key === recommended?.key ? h("span", { class: "rec-dot", title: `${agentName()}'s recommendation` }) : ""))),
    recommended ? h("div", { class: "link-reason" }, h("strong", {}, `${agentName()} recommends ${recommended.name}`), reason) : "",
    unlisted ? h("div", { class: "link-reason" }, h("span", { class: "chip warn" }, "Not listed"),
      h("strong", {}, `${agentName()} recommended ${unlisted}`), `, a team that Settings → Linear does not list${reason}`) : "");
}

/** The client label that approving this card creates first: the proposed one, unless the card picked
 *  a client, goes to a private team, or its action creates no issue (close, update, a merge or drop plan). */
function newClientLabel(c: Candidate, d: ApproveIn): string | null {
  if ("client_label" in d || otherTeam(c, d)?.private || !makesNewIssue(c)) return null;
  return c.new_client_label;
}

function candidateCardBody(c: Candidate): HTMLElement {
  const d = draft(c);
  const val = <K extends keyof CandidateEdit>(k: K) => (k in d ? d[k] : (c as unknown as CandidateEdit)[k]);
  const busy = state.busy.has(`c${c.id}`);
  const isStale = c.kind === "stale";
  const isFollowup = c.kind === "followup";
  const acting = c.kind === "close" || c.kind === "comment";
  const refIssue = (isStale || isFollowup) && c.target_issue ? linkedIssue(c.target_issue)
    : acting ? state.issues.find((i) => i.identifier === c.target_issue) : undefined;
  const linked = isLinked(c);
  const pick = linked ? linkChoice(c).pick : null;
  const hasPlan = linked && pick !== "new";         // Merge or Drop picked: a plan in place of the title box and the fields
  const showFields = makesNewIssue(c);
  const label = primaryActionLabel(c, d, refIssue, pick);
  const newClient = newClientLabel(c, d);
  const teams = state.meta?.teams ?? [];
  const team = showFields ? otherTeam(c, d) : null;
  // The box stays when you switch back to your team.
  const teamBoxed = showFields && teams.length > 0 && !!(team || otherTeamByKey(c.team_key) || unlistedTeamKey(c));
  const inTeam = team ? `${label} in ${team.name}` : label;
  const action = newClient ? `${inTeam}, add label` : inTeam;

  const titleEl = isStale
    ? h("div", { class: "title-static" },
        link(c.target_issue ?? "", refIssue?.url ?? c.source_url, "link"),
        `: ${refIssue ? refIssue.title : stripIdentPrefix(c.title)}`)
    : isFollowup
    ? h("div", { class: "title-static" },
        "Follow up on ", link(c.target_issue ?? "", refIssue?.url ?? null, "link"),
        refIssue ? `: ${refIssue.title}` : c.title.replace(/^Follow up on [A-Z][A-Z0-9]*-\d+/, ""))
    : acting
    ? h("div", { class: "title-static" },
        c.kind === "close" ? "Close " : "Update ", link(c.target_issue ?? "", refIssue?.url ?? null, "link"),
        refIssue ? `: ${refIssue.title}` : c.title.replace(/^(Close|Update) [A-Z]+-\d+/, ""))
    : hasPlan
      ? h("div", { class: "title-static" }, val("title") || c.title)
      : h("input", {
          class: "title-input",
          value: val("title") ?? "",
          "aria-label": "Task title",
          "data-edit": `inbox-title-${c.id}`,
          oninput: (e: Event) => { d.title = (e.target as HTMLInputElement).value; },
        });

  const dueVal = "due_date" in d ? d.due_date ?? null
    : c.due_date ?? (c.kind === "task" && linearChoices().due_today ? localToday() : null);
  const hasEmptyOptional = showFields && (
    (!newClient && !val("client_label")) || (!team && !val("project")) || !(val("priority") ?? 0) || !dueVal
  );
  const fieldsExpanded = state.inboxShowFields.has(c.id);
  const extraActions = showFields ? h("details", { class: "drop-menu pane-menu" },
    h("summary", { class: `ghost-btn small-btn icon-more${busy ? " disabled" : ""}`, title: "More actions", "aria-label": "More actions",
      "data-focus": `more-${c.id}` }, "⋯"),
    h("div", { class: "menu", role: "menu" },
      h("button", { type: "button", role: "menuitem", disabled: busy, ...explained("replied"), onclick: () => void replied(c),
        title: "You answered it: approve the card with no Linear issue. ⇧R" }, h("span", {}, "Replied"), h("kbd", {}, "⇧R")),
      c.kind === "task" ? h("button", { type: "button", role: "menuitem", disabled: busy, "aria-haspopup": "dialog",
        "data-focus": `delegate-${c.id}`, ...explained("delegate"), onclick: () => void delegateDialog(c),
        title: "Make the issue for a teammate, and follow it in Linear" }, h("span", {}, "Delegate…")) : "")) : "";

  return h(
    "article",
    {
      class: `card kind-${c.kind}${busy ? " busy" : ""}${state.focus === c.id ? " focused" : ""}${fieldsExpanded ? " show-fields" : ""}${state.selected.has(c.id) ? " selected" : ""}`,
      "data-id": String(c.id),
      onclick: () => {
        state.focus = c.id;
        markFocus();
      },
    },
    h(
      "div",
      { class: "card-meta" },
      h("input", {
        type: "checkbox", class: "select", checked: state.selected.has(c.id), "aria-label": "Select for bulk actions",
        onclick: (e: Event) => { e.stopPropagation(); toggleSelect(c.id); },
      }),
      h("span", { class: `chip src-${c.source}` }, SOURCE_NAME[c.source]),
      h("span", { class: `chip${c.kind !== "task" ? " kind" : ""}` }, KIND_NAME[c.kind] ?? SIGNAL_NAME[c.signal]),
      c.who && h("span", { class: "muted" }, c.who),
      h("span", { class: "muted" }, when(c.created_at)),
      h("span", { class: "spacer" }),
      explainMenu({ title: KIND_NAME[c.kind] ?? SIGNAL_NAME[c.signal], box: ".card", id: c.id, onOpen: () => api.count("explain"),
        text: cardText({ signal: c.signal, kind: c.kind, linked, handled: !!c.handled?.how }) }),
    ),
    titleEl,
    c.why && h("p", { class: "why" }, c.why),
    c.excerpt && h("blockquote", {}, c.excerpt),
    prepBrief(c),
    !acting && c.handled?.how ? handledPanel(c, busy) : "",
    isStale && c.target_issue && staleBox(c, d, busy),
    linked && linkBox(c, busy),
    pick === "merge" && mergePlan(c, d, busy),
    pick === "drop" && dropPlan(c),
    !acting && !isStale && c.reply_draft && replyBox(c, d),
    c.kind === "comment" && h("textarea", {
      class: "comment-input", rows: 3, value: val("comment") ?? "", "aria-label": "Comment to post on the issue",
      "data-edit": `inbox-comment-${c.id}`,
      oninput: (e: Event) => { d.comment = (e.target as HTMLTextAreaElement).value; },
    }),
    linksRow(c),
    showFields && c.steps.length ? stepEditor(c, d) : "",
    showFields && subtaskEditor(c, d),
    newClient && newClientBox(newClient, label),
    teamBoxed && teamBox(c, d, teams, busy),
    h(
      "div",
      { class: "card-actions" },
      showFields && clientPicker(newClient ? NEW_CLIENT : val("client_label") ?? null, (v) => {
        if (v === NEW_CLIENT) delete d.client_label; else d.client_label = v;
        render();          // the box, the button and the list chip follow the pick
      }, team?.private ? null : c.new_client_label, `client-${c.id}`),
      showFields && !team && projectPicker(val("project") ?? null, newClient ?? val("client_label") ?? null, (v) => {
        d.project = v;
        d.milestone = null;      // a milestone belongs to one project
        render();                // the milestone select follows the pick
      }, `project-${c.id}`),
      showFields && !team && milestonesOf(val("project") ?? null).length > 0
        && milestoneSelect(val("project") ?? null, val("milestone") ?? null, (v) => { d.milestone = v; }, `milestone-${c.id}`),
      showFields && priorityPill(val("priority") ?? 0, (v) => { d.priority = v; }, `priority-${c.id}`),
      showFields && c.kind === "waiting" && h("span", { class: "muted small" }, "Follow up"),
      // A task with no date shows the date approve gives it (today, unless Settings says none). A cleared field stays empty.
      showFields && dateInput(dueVal, (v) => { d.due_date = v; }, "", `due-${c.id}`),
      !acting && !isStale && !isFollowup && pick !== "drop" && h("label", { class: "for-today", ...explained("forToday"), title: "Also put the issue on today's Today list" },
        h("input", { type: "checkbox", checked: !!d.for_today, disabled: busy, "data-focus": `today-${c.id}`,
          onchange: (e: Event) => { d.for_today = (e.target as HTMLInputElement).checked; } }),
        "For today"),
      showFields && teams.length > 1 && !teamBoxed && teamSelect(teams, teams[0].key, (key) => pickTeam(c, d, key), `team-${c.id}`),
      hasEmptyOptional && h("button", {
        type: "button", class: "link-btn card-extra-toggle", "aria-expanded": String(fieldsExpanded),
        "data-focus": `fields-${c.id}`,
        onclick: (e: Event) => {
          e.stopPropagation();
          if (state.inboxShowFields.has(c.id)) state.inboxShowFields.delete(c.id);
          else state.inboxShowFields.add(c.id);
          render();
        },
      }, fieldsExpanded ? "Hide empty fields" : "+ More fields"),
      h("span", { class: "spacer" }),
      h("span", { class: "card-decide" },
        extraActions,
        isStale
          ? h("button", {
              type: "button", class: "ghost-btn", disabled: busy, "data-focus": `drop-${c.id}`, ...explained("leave"),
              title: "Dismiss this check-in and leave the issue untouched in Linear (d)",
              onclick: () => void drop(c, "other"),
            }, "Leave as is")
          : pick !== "drop" && dropMenu(c, busy),
        h("button", {
          class: "primary", "aria-disabled": busy ? "true" : null, "data-focus": `decide-${c.id}`, ...explained(linked ? "pick" : DECIDE[c.kind]), onclick: () => decide(c),
          title: newClient ? `Creates the client label ${newClient} in Linear, then the issue. ⌘↩` : "⌘↩",
        }, busy ? "Working…" : action),
      ),
    ),
  );
}

/** The Inbox list: the cards that the filter shows, each meeting with its recap. */
function inboxList(): InboxGroup<Candidate>[] {
  const items = state.candidates.filter(matches);
  const has = (cards: Candidate[], r: Recap) => cards.some((c) => meetingId(c) === r.meeting_id);
  return inboxGroups(items, state.recaps.filter((r) => has(items, r) || (!has(state.candidates, r) && matches(r))));
}

/** The recap in the pane: the one you opened, or the first one when the list has no cards. */
function shownRecap(groups: InboxGroup<Candidate>[]): Recap | undefined {
  const recaps = groups.flatMap((g) => g.recap ?? []);
  return recaps.find((r) => r.meeting_id === state.recapOpen) ?? (groups.some((g) => g.cards.length) ? undefined : recaps[0]);
}

function inboxView(): HTMLElement {
  const groups = inboxList();
  const items = groups.flatMap((g) => g.cards);
  if (!groups.length) {
    if (!state.run.week_cost) return loading("Loading…");      // each reply about the latest sweep has it
    const next = nextSweep();
    return h("div", {},
      h("div", { class: "empty" },
        h("p", { tabindex: "-1" }, state.filter ? "No tasks match the filter." : emptyInboxText(state.run, SOURCE_NAME)),
        !state.filter && next && state.run.status !== "running" && h("p", { class: "muted" }, `Next sweep: ${next}.`)),
      mutedList(), decidedList());
  }
  // List on the left, the selected candidate in full on the right (like the Today list). After a
  // decision the next one in the list is selected.
  let at = items.findIndex((c) => c.id === state.focus);
  if (at < 0 && items.length) {
    at = Math.min(inboxLastIdx, items.length - 1);
    state.focus = items[at].id;
  }
  inboxLastIdx = Math.max(at, 0);
  const recap = shownRecap(groups);
  const sel = recap ? null : items[at].id;
  return h("div", {}, handledBanner(), closeAllBanner(), bulkBar(),
    h("div", { class: "ib" },
      h("div", { class: `ib-list${state.selected.size ? " selecting" : ""}`, role: "listbox", "aria-label": "Inbox" },
        ...groups.map((g) => g.recap && !g.cards.length ? recapItem(g.recap, g.recap === recap)
          : g.recap || g.cards.length > 1 ? inboxMeeting(g, sel, recap) : inboxItem(g.cards[0], g.cards[0].id === sel))),
      h("div", { class: "ib-pane" }, recap ? recapPane(recap) : candidateCard(items[at]))),
    mutedList(), decidedList());
}

let inboxLastIdx = 0;

/** A Grain meeting with two or more cards, or with a draft recap and a card: its name, Draft recap, Select all, then the cards. */
function inboxMeeting({ cards, recap }: InboxGroup<Candidate>, sel: number | null, shown: Recap | undefined): HTMLElement {
  const name = recap?.title ?? meetingName(cards);
  const count = cards.length === 1 ? "1 card" : `${cards.length} cards`;
  return h("div", { class: "ib-meeting", role: "group", "aria-label": `${name}: ${count}` },
    h("div", { class: "ib-meeting-h" },
      h("span", { class: "ib-meeting-name", title: name }, name),
      h("span", { class: "n" }, count),
      recap && h("button", { type: "button", class: "link-btn", "aria-pressed": String(recap === shown), "data-focus": `recap-${recap.meeting_id}`,
        title: "Read the draft recap, then copy it (⇧N)", onclick: () => openRecap(recap) }, "Draft recap"),
      cards.length > 1 && h("button", { type: "button", class: "link-btn", "data-focus": `meeting-${cards[0].id}`, onclick: () => toggleMeeting(cards[0].id) },
        cards.every((c) => state.selected.has(c.id)) ? "Unselect all" : "Select all", " ", h("kbd", {}, "⇧X"))),
    ...cards.map((c) => inboxItem(c, c.id === sel)));
}

/** A draft recap with no cards, as a row of the list: a click opens it in the pane. */
function recapItem(r: Recap, on: boolean): HTMLElement {
  return h("div", {
    class: `ib-item${on ? " sel" : ""}`, "data-focus": `recap-${r.meeting_id}`,
    role: "option", "aria-selected": String(on), tabindex: on ? "0" : "-1",
    onclick: () => openRecap(r),
    onkeydown: (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openRecap(r); } },
  },
    h("span", {}),      // the column of the checkbox
    taskAvatar(null, "email", "sm"),
    h("div", { class: "ib-body" },
      h("span", { class: "ib-title" }, `Send the recap of ${r.title}`),
      h("span", { class: "ib-meta" },
        h("span", { class: "src-grain" }, SOURCE_NAME.grain), r.who && ` · ${r.who}`, h("span", { class: "ib-chip" }, "Recap")),
      h("span", { class: "ib-why" }, "No open tasks from this call. The draft is ready to copy.")));
}

/** The draft recap of a call: edit it, then copy or dismiss it. */
function recapPane(r: Recap): HTMLElement {
  return h("article", { class: "card ib-recap", "aria-label": `Recap of ${r.title}` },
    h("div", { class: "card-meta" }, h("span", { class: "chip src-grain" }, SOURCE_NAME.grain), r.who && h("span", { class: "muted small" }, r.who)),
    h("h3", {}, `Recap of ${r.title}`),
    h("textarea", { class: "reply-input", rows: 16, value: recapText(r), "aria-label": "Draft recap", "data-edit": `recap-${r.meeting_id}`,
      oninput: (e: Event) => { state.recapEdits.set(r.meeting_id, (e.target as HTMLTextAreaElement).value); } }),
    h("div", { class: "reply-actions" },
      h("button", { class: "ghost-btn", "data-copy": "recap", onclick: () => void copyRecap(r) }, "Copy", h("kbd", {}, "n")),
      h("button", { class: "ghost-btn", onclick: () => void dismissRecap(r) }, "Dismiss"),
      link("Open in Grain ↗", r.source_url),
      h("span", { class: "muted small" }, "You send it yourself.")));
}

function recapText(r: Recap): string {
  return state.recapEdits.get(r.meeting_id) ?? r.text;
}

function openRecap(r: Recap) {
  state.recapOpen = r.meeting_id;
  render();
  document.querySelector<HTMLElement>(`[data-focus="recap-${r.meeting_id}"]`)?.focus();
  document.querySelector(".ib-recap")?.scrollIntoView({ block: "nearest" });      // on a narrow page, it is under the list
}

/** ⇧N: the recap of the selected card's meeting, else the next one in the list. */
function nextRecap(): boolean {
  const groups = inboxList(), recaps = groups.flatMap((g) => g.recap ?? []);
  if (!recaps.length) return false;
  const c = focusedCandidate(), at = recaps.findIndex((r) => r === shownRecap(groups));
  openRecap((at < 0 && c && recaps.find((r) => r.meeting_id === meetingId(c))) || recaps[(at + 1) % recaps.length]);
  return true;
}

async function copyRecap(r: Recap) {
  if (!await copyText(recapText(r).trim())) return void toast("Couldn't copy the recap", undefined, true);
  if (await finishRecap(r, `Copied the recap of ${r.title}`)) api.count("copy_recap");
}

async function dismissRecap(r: Recap) {
  if (await finishRecap(r, `Dismissed the recap of ${r.title}`)) api.count("dismiss_recap");
}

/** Take a recap off the Inbox, with Undo. The row after it is selected, as after a decision on a card. */
async function finishRecap(r: Recap, message: string): Promise<boolean> {
  const key = `r${r.meeting_id}`;
  if (state.busy.has(key)) return false;
  state.busy.add(key);
  const rows = inboxRows(inboxList()), at = rows.indexOf(r);
  const next = at < 0 ? undefined : rows[at + 1] ?? rows[at - 1];
  try {
    await api.setRecapDone(r.meeting_id, true);
    await loadCandidates();
    state.recapOpen = null;
    if (next) selectRow(next);
    offerUndo(message, `The recap of ${r.title} is back in the Inbox`, async () => {
      await api.setRecapDone(r.meeting_id, false);
      await loadCandidates();
    });
    return true;
  } catch (e) {
    fail(e);
    return false;
  } finally {
    state.busy.delete(key);
    render();
    focusSelectedRow();
  }
}

/** One candidate in the Inbox list: avatar, title, then source · who and chips for what's set. */
function inboxItem(c: Candidate, on: boolean): HTMLElement {
  const d = state.drafts.get(c.id) ?? {};
  const today = localToday();
  const client = "client_label" in d ? d.client_label : c.client_label;
  const newClient = newClientLabel(c, d);
  const priority = "priority" in d ? d.priority ?? 0 : c.priority;
  const due = "due_date" in d ? d.due_date ?? null : c.due_date;
  const team = makesNewIssue(c) ? otherTeam(c, d) : null;
  const chips: (HTMLElement | "")[] = [];
  if (c.handled?.how) chips.push(h("span", { class: "ib-chip ok" }, "Looks handled"));
  else if (c.kind === "stale") chips.push(h("span", { class: "ib-chip dup" }, staleChipText(c.signal)));
  else if (c.possible_duplicate) chips.push(h("span", { class: "ib-chip dup" },
    `${ADVICE_WORDS[c.duplicate_advice ?? "merge"]} ${c.possible_duplicate}`));
  if (team) chips.push(h("span", { class: "ib-chip team", title: team.private ? `${team.name}, private team` : team.name },
    team.private ? lockIcon(10, "Private team") : "", team.name));
  if (newClient) chips.push(h("span", { class: "ib-chip client new" }, `${newClient} (new)`));
  else if (client) chips.push(h("span", { class: "ib-chip client" }, client));
  if (priority === 1 || priority === 2) chips.push(priorityTag(priority));
  if (due) chips.push(h("span", { class: `ib-chip${due < today ? " late" : due === today ? " soon" : ""}` },
    `${c.kind === "waiting" || c.kind === "followup" ? "Follow up " : ""}${dateText(due)}${due < today ? ", late" : ""}`));
  return h("div", {
    class: `ib-item${on ? " sel" : ""}${state.selected.has(c.id) ? " picked" : ""}${state.busy.has(`c${c.id}`) ? " busy" : ""}`,
    "data-id": String(c.id), "data-focus": `ib-item-${c.id}`,
    role: "option", "aria-selected": String(on), "aria-checked": state.selected.size ? String(state.selected.has(c.id)) : null, tabindex: on ? "0" : "-1",
    onclick: (e: MouseEvent) => {
      if ((e.target as HTMLElement).closest("input")) return;
      if (e.shiftKey) return tickRange(c.id);
      state.focus = c.id;
      state.recapOpen = null;
      render();
    },
    onkeydown: (e: KeyboardEvent) => {
      if (e.target !== e.currentTarget) return;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); state.focus = c.id; state.recapOpen = null; render(); }
    },
  },
    h("input", { type: "checkbox", class: "select", tabindex: "-1", "aria-hidden": "true", checked: state.selected.has(c.id),
      onclick: (e: MouseEvent) => { e.stopPropagation(); if (e.shiftKey) tickRange(c.id); else toggleSelect(c.id); } }),
    taskAvatar(client ?? null, c.category, "sm"),
    h("div", { class: "ib-body" },
      h("span", { class: "ib-title" }, ("title" in d ? d.title : c.title) || c.title),
      h("span", { class: "ib-meta" },
        h("span", { class: `src-${c.source}` }, SOURCE_NAME[c.source]),
        c.who ? ` · ${c.who}` : ` · ${KIND_NAME[c.kind] ?? SIGNAL_NAME[c.signal]}`,
        ...chips),
      (c.why || c.excerpt) && h("span", { class: "ib-why", title: c.why || c.excerpt || "" }, c.why || c.excerpt)));
}

/** One issue in the Client or Internal list: star, avatar, the full title, then one quiet line with
 *  status, ID, the other field (project on Client, client on Internal), priority, due date and slips.
 *  Click to read it in the pane; the star adds it to Today. */
const HEX_COLOR = /^#[0-9a-fA-F]{3,8}$/;

function priorityBadge(p: number): HTMLElement | "" {
  if (p <= 0) return "";
  const label = p === 1 ? "Urgent" : p === 2 ? "High" : p === 3 ? "Medium" : "Low";
  return h("span", { class: `pill ${PRIO_CLASS[p]}` }, label);
}

/** A row in Client, Internal and Calendar. ``depth``: how far under its parent row a sub-issue sits.
 *  ``due``: show the due date (Calendar shows it in the group heading instead).
 *  ``display``: when set (Client, Internal, Project), row metadata obeys Display properties. */
function listItem(kind: "client" | "internal" | "calendar", i: Issue, showGroupField: "client" | "project" | null,
  depth = 0, due = true, withMilestone = false, display?: DisplayConfig): HTMLElement {
  const today = localToday();
  const on = state.listSel[kind] === i.id;
  const picked = state.today.some((t) => t.issue_id === i.id);
  const slip = state.slips?.slips[i.id];
  const bits: (string | Node)[] = [blockerTag(i)];
  let showAvatar = true;
  let showEdge = i.priority === 1 || i.priority === 2;

  if (display) {
    const p = display.props;
    showAvatar = p.avatar;
    showEdge = p.priority && (i.priority === 1 || i.priority === 2);
    const day = i.completed_at ? ` ${dayShort(isoDay(new Date(i.completed_at)))}` : "";
    if (p.status) bits.push(h("span", { class: "ll-status" }, h("span", { class: `sdot ${statusClass(i.state)}` }), i.state.name, day));
    if (p.id) bits.push(h("span", { class: "ds-time" }, i.identifier));
    if (p.client && i.client) bits.push(i.client);
    if (p.project && i.project) bits.push(i.project);
    if (p.milestone && i.milestone) {
      const m = milestonesOf(i.project).find((x) => x.name === i.milestone);
      bits.push(h("span", { class: "ms-bit" }, diamond(m ? milestoneKind(m) : "open", 10), i.milestone));
    }
    if (p.priority) {
      const tag = priorityBadge(i.priority);
      if (tag) bits.push(tag);
    }
    if (p.due && i.due_date && due) {
      bits.push(i.due_date < today ? h("span", { class: "late" }, dueLabel(i.due_date, today).replace("overdue", "late"))
        : i.due_date === today ? h("span", { class: "due-today" }, "due today") : `due ${shortDay(i.due_date)}`);
    }
    if (p.pushed && slip && slip.count) bits.push(slipTag(slip));
    if (p.labels && i.labels?.length) {
      for (const lbl of i.labels) {
        const dot = h("i");
        if (lbl.color && HEX_COLOR.test(lbl.color)) dot.style.backgroundColor = lbl.color;
        bits.push(h("span", { class: "ds-lbl" }, dot, lbl.name));
      }
    }
    if (p.updated && i.updated_at) bits.push(h("span", { class: "ds-time" }, `upd ${shortWhen(i.updated_at)}`));
    if (p.created && i.created_at) bits.push(h("span", { class: "ds-time" }, `cr ${shortDay(i.created_at.slice(0, 10))}`));
    if (i.parent && !depth) bits.push(`↳ ${i.parent.identifier} ${i.parent.title}`);
  } else {
    bits.push(h("span", { class: "ll-status" }, h("span", { class: `sdot ${statusClass(i.state)}` }), i.state.name), i.identifier);
    // The field the list isn't grouped by; none in a project's view (grouped by client, one project).
    // Calendar groups by day: the client, else the project.
    const other = showGroupField === "client" ? i.project : showGroupField === "project" ? i.client
      : kind === "calendar" ? i.client ?? i.project : null;
    if (other) bits.push(other);
    if (withMilestone && i.milestone) {
      const m = milestonesOf(i.project).find((x) => x.name === i.milestone);
      bits.push(h("span", { class: "ms-bit" }, diamond(m ? milestoneKind(m) : "open", 10), i.milestone));
    }
    const tag = priorityTag(i.priority);
    if (tag) bits.push(tag);
    if (i.due_date && due) bits.push(i.due_date < today ? h("span", { class: "late" }, dueLabel(i.due_date, today).replace("overdue", "late"))
      : i.due_date === today ? h("span", { class: "due-today" }, "due today") : `due ${shortDay(i.due_date)}`);
    if (slip && slip.count) bits.push(slipTag(slip));
    // A sub-issue whose parent isn't shown above it says which issue it belongs to.
    if (i.parent && !depth) bits.push(`↳ ${i.parent.identifier} ${i.parent.title}`);
  }

  const shownBits = bits.filter((x) => x !== "");
  const meta = h("span", { class: "tl-meta" });
  shownBits.forEach((b, n) => { if (n) meta.append(" · "); meta.append(b); });
  return h("div", {
    class: `tl-item ll-item${on ? " sel" : ""}${isOpen(i) ? "" : " done"}${depth ? " child" : ""}${showEdge ? ` prio-${i.priority}` : ""}${!showAvatar ? " ds-no-avatar" : ""}${state.highlight.has(i.identifier) ? " hl" : ""}`,
    style: [depth > 1 ? `--depth: ${depth}` : "", state.highlight.has(i.identifier) ? `--elapsed: ${Math.min(Date.now() - state.highlightAt, 1600)}ms` : ""]
      .filter(Boolean).join("; ") || undefined,
    tabindex: on ? "0" : "-1", "data-id": i.id,
    // Another name when done: the focus stays in the open list, and does not follow the issue that you close.
    "data-focus": `${isOpen(i) ? "ll" : "done"}-${kind}-${i.id}`,
    role: "option", "aria-selected": String(on),
    onclick: (e: Event) => {
      if ((e.target as HTMLElement).closest("a, button")) return;
      state.listSel[kind] = i.id; markOpened(i.id); render();
    },
    onkeydown: (e: KeyboardEvent) => {
      if (e.target !== e.currentTarget) return;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); state.listSel[kind] = i.id; markOpened(i.id); render(); }
    },
  },
    isOpen(i) ? h("button", {
      class: `star${picked ? " on" : ""}`, tabindex: "-1", "aria-hidden": "true", title: picked ? "Remove from Today" : "Add to Today",
      onclick: () => void toggleToday(i.id),
    }, picked ? "★" : "☆") : h("span", { class: "ll-check" }, checkIcon()),
    showAvatar ? taskAvatar(i.client, i.category, "sm") : "",
    h("div", { class: "tl-body" }, h("span", { class: "tl-title" }, i.title), shownBits.length ? meta : ""));
}

/** The list on the left and the selected issue in the reading pane, for Client and Internal (both
 *  groupings). ``order`` is the issues as shown, for j/k and for picking the first one. */
function listWithPane(kind: "client" | "internal", groups: (Node | string)[], order: Issue[], cfg?: DisplayConfig): HTMLElement {
  const view = `${kind}|${cfg ? JSON.stringify(cfg) : ""}|${state.pickedProject ?? ""}|${state.pickedClient ?? ""}|${state.filter}`;
  // The selected issue left this list (moved, closed, deleted) or went to "done this week": select the one after it.
  // In another view (a project, a client, a filter) start from the top.
  const at = listOrder.view === view ? listOrder.ids.indexOf(state.listSel[kind] ?? "") : -1;
  const now = order.find((i) => i.id === state.listSel[kind]);
  if (!now || (!isOpen(now) && at >= 0 && at < listOrder.open)) {
    const shown = new Set(order.filter((i) => isOpen(i) || at >= listOrder.open).map((i) => i.id));     // after an open one, an open one
    const next = at < 0 ? undefined
      : [...listOrder.ids.slice(at + 1), ...listOrder.ids.slice(0, at).reverse()].find((id) => shown.has(id));
    state.listSel[kind] = next ?? order[0]?.id ?? null;
  }
  listOrder = { view, ids: order.map((i) => i.id), open: order.filter(isOpen).length };
  const sel = order.find((i) => i.id === state.listSel[kind]);
  // The rows were built before the first one was picked: mark it now, so the list shows what the pane does.
  for (const g of groups) {
    if (!(g instanceof HTMLElement)) continue;
    g.querySelectorAll<HTMLElement>(".ll-item").forEach((el) => {
      const on = el.dataset.id === sel?.id;
      el.classList.toggle("sel", on);
      el.setAttribute("aria-selected", String(on));
      el.tabIndex = on ? 0 : -1;
    });
  }
  return h("div", { class: "tl-grid ll-grid" },
    h("div", { class: `tl-list ll-list${cfg?.compact ? " ds-compact" : ""}`, role: "listbox", "aria-label": kind === "client" ? "Client issues" : "Internal issues" }, ...groups),
    sel ? issuePane(sel) : h("section", { class: "tl-pane" }, h("p", { class: "muted" }, "Pick an issue to read it here.")));
}

let listOrder = { view: "", ids: [] as string[], open: 0 };   // the list as last shown (its open issues first), for j/k and the next row

/** A group's heading in Client, Internal and Today: the client's logo (a project initial, a status dot,
 *  or nothing on Today), the name in bold, a short summary ("8 open · 2 late · 1 due today"), then
 *  a rule running to the group's action (Weekly summary on a client, the balance meter on Today). */
function groupHead(name: string, lead: Node | "", issues: Issue[], action: Node | "" = ""): HTMLElement {
  return h("h2", {}, lead, h("span", { class: "ll-name" }, name), headSummary(issueCounts(issues)),
    h("span", { class: "ll-rule", "aria-hidden": "true" }), action);
}

/** "8 open", "2 late", "1 due today": a group's counts, the empty ones "". */
function issueCounts(issues: Issue[]): (string | Node)[] {
  const today = localToday();
  const late = issues.filter((i) => i.due_date && i.due_date < today).length;
  const dueToday = issues.filter((i) => i.due_date === today).length;
  return [`${issues.length} open`, late ? h("span", { class: "late" }, `${late} late`) : "", dueToday ? `${dueToday} due today` : ""];
}

/** A heading's summary: the bits that are not empty, with " · " between them. */
function headSummary(bits: (string | Node)[]): HTMLElement {
  const sum = h("span", { class: "ll-sum" });
  bits.filter((x) => x !== "").forEach((x, n) => { if (n) sum.append(" · "); sum.append(x); });
  return sum;
}

/** The count of your open sub-issues under a row; a click (or → and ←) shows or hides them. */
function foldButton(i: Issue, under: number): HTMLElement {
  const shown = !state.folded.has(i.id);
  return h("button", {
    class: "sub-fold", tabindex: "-1", "aria-expanded": String(shown), "aria-label": `${shown ? "Hide" : "Show"} ${under} sub-issue${under === 1 ? "" : "s"}`,
    title: `${under} of your open sub-issues. ${shown ? "Hide" : "Show"} them (${shown ? "←" : "→"})`,
    onclick: () => toggleFold(i.id),
  }, svg("svg", { width: 8, height: 8, viewBox: "0 0 8 8", "aria-hidden": "true" },
    svg("path", { d: "M2.5 1 5.5 4 2.5 7", fill: "none", stroke: "currentColor", "stroke-width": 1.5, "stroke-linecap": "round", "stroke-linejoin": "round" })),
  String(under));
}

/** Hide or show the rows under ``id``. A selected row that gets hidden hands the selection to ``id``. */
function toggleFold(id: string) {
  const kind = state.tab as "client" | "internal";
  if (!state.folded.delete(id)) {
    state.folded.add(id);
    if (parentsOf(state.listSel[kind] ?? "").includes(id)) state.listSel[kind] = id;
  }
  saveFolded();
  render();
}

/** Remember the folded rows that are still in your list. */
function saveFolded() {
  savePref(FOLDED, [...state.folded].filter((x) => state.issues.some((i) => i.id === x)).join(" "));
}

/** The ids of ``id``'s parent, its parent's parent and so on, as far as your list holds them. */
function parentsOf(id: string): string[] {
  const ids: string[] = [];
  for (let i = state.issues.find((x) => x.id === id); i?.parent; i = state.issues.find((x) => x.id === i!.parent!.id)) ids.push(i.parent.id);
  return ids;
}

/** → shows the selected row's sub-issues, ← hides them, or on a sub-issue selects its parent row. */
function foldKey(show: boolean): boolean {
  const kind = state.tab as "client" | "internal";
  const id = state.listSel[kind];
  const fold = document.querySelector(".ll-item.sel .sub-fold");
  if (id && fold && (fold.getAttribute("aria-expanded") === "true") !== show) { toggleFold(id); return true; }
  const parent = show ? null : state.issues.find((i) => i.id === id)?.parent?.id;
  if (!parent || !listOrder.ids.includes(parent)) return false;
  state.listSel[kind] = parent;
  markOpened(parent);
  render();
  focusSelectedRow();
  return true;
}

/** ↑/↓ (or j/k) in Client and Internal. */
function stepList(delta: number) {
  const kind = state.tab as "client" | "internal";
  if (!listOrder.ids.length) return;
  const cur = listOrder.ids.indexOf(state.listSel[kind] ?? "");
  const id = listOrder.ids[Math.max(0, Math.min(listOrder.ids.length - 1, cur < 0 ? 0 : cur + delta))];
  state.listSel[kind] = id;
  markOpened(id);
  render();
  focusSelectedRow();
}

// ---- today ----------------------------------------------------------------------------------
const TODAY_MAX = 30;      // the backend's limit

/** Your open sub-issues of an issue, every level. */
function subIssueIds(id: string): string[] {
  const { kids } = forest(state.issues.filter(isOpen));
  const walk = (x: string): string[] => (kids.get(x) ?? []).flatMap((k) => [k.id, ...walk(k.id)]);
  return walk(id);
}

/** ``ids``, plus your open sub-issues (every level) of each issue that ``ids`` newly puts on Today, as
 *  many as fit. One that you unchecked on the cover stays off. */
function withSubIssues(ids: string[], unchecked = new Set<string>()): string[] {
  const was = new Set(state.today.map((t) => t.issue_id));
  const out = new Set(ids);
  let left = 0;
  for (const id of ids.filter((x) => !was.has(x))) {
    for (const sub of subIssueIds(id)) {
      if (out.has(sub) || unchecked.has(sub)) continue;
      if (out.size < TODAY_MAX) out.add(sub); else left++;
    }
  }
  if (left) toast(`Today is full (${TODAY_MAX} issues), so ${plural(left, "sub-issue")} stayed off it`);
  return [...out];
}

/** ``event``: what the save counts as. */
async function saveToday(ids: string[], event: UsageEvent, unchecked?: Set<string>) {
  try {
    state.today = (await api.setToday(withSubIssues(ids, unchecked))).items;
    api.count(event);
  } catch (e) {
    fail(e);
  }
  render();
}

/** Star or un-star: an issue that comes off Today takes its sub-issues with it. */
function toggleToday(issueId: string) {
  const ids = state.today.map((t) => t.issue_id);
  const off = new Set([issueId, ...subIssueIds(issueId)]);
  if (ids.includes(issueId)) void saveToday(ids.filter((x) => !off.has(x)), "remove_from_today");
  else void saveToday([...ids, issueId], "add_to_today");
}

/** The cached brief only when it is for today, so overnight stale agendas never leak into Block time. */
function todayBrief(): Brief | null {
  return state.brief?.day === localToday() ? state.brief : null;
}

/** "Block time ▾" in the reading pane: start time defaults to the next free gap that fits the
 *  chosen length (using today's agenda, working hours, lunch, and existing blocks); once blocked,
 *  shows the event's time as a link to it. */
function blockControls(t: TodayItem, estimateMinutes: number | null = null): HTMLElement {
  if (isBlocked(t)) {
    const start = new Date(t.event_start!);
    const end = new Date(start.getTime() + t.event_minutes! * 60_000);
    return h("span", { class: "block done" }, link(`Blocked ${clock(start)}–${clock(end)} ↗`, t.event_link, "link small"));
  }
  const agenda = todayBrief()?.agenda ?? null;
  const workday = currentWorkday();
  const blocks = blocksFromToday(state.today, localToday());
  const defaultLen = blockLength(estimateMinutes);
  const slotFor = (mins: number) => nextFreeSlot(mins, agenda, workday, new Date(), blocks);
  const initial = slotFor(defaultLen);
  let manualTime = false;
  const note = h("span", { class: "block-note", role: "status", "aria-live": "polite" });
  const syncNote = (mins: number, fits: boolean) => {
    note.textContent = !fits ? `No ${formatDuration(mins)} gap left today` : "";
    note.hidden = !note.textContent;
  };
  syncNote(defaultLen, initial.fits);
  const time = h("input", {
    type: "time", class: "date", value: initial.start, "aria-label": "Start time",
    oninput: () => { manualTime = true; },
  }) as HTMLInputElement;
  const durationOptions = [...new Set([...BLOCK_DURATIONS, defaultLen])].sort((a, b) => a - b);
  const len = h("select", {
    "aria-label": "Duration",
    onchange: () => {
      const mins = Number(len.value);
      const slot = slotFor(mins);
      if (!manualTime) time.value = slot.start;
      syncNote(mins, slot.fits);
    },
  }, ...durationOptions.map((m) => h("option", { value: String(m), selected: m === defaultLen }, formatDuration(m)))) as HTMLSelectElement;
  const btn = h("button", {
    class: "primary small-btn",
    onclick: async (e: Event) => {
      e.preventDefault();
      btn.disabled = true;
      btn.textContent = "Blocking…";
      try {
        state.today = (await api.block(t.issue_id, time.value, Number(len.value))).items;
        api.count("block_time");
        toast("Time blocked on your calendar");
        render();
      } catch (err) {
        btn.disabled = false;
        btn.textContent = "Block";
        fail(err);
      }
    },
  }, "Block");
  return h("details", { class: "drop-menu pane-menu block-menu" },
    h("summary", { class: "ghost-btn small-btn", title: "Put a focus block on your calendar", ...explained("block"), "data-focus": `block-${t.issue_id}` }, "Block time ▾"),
    h("div", { class: "menu block-pop" },
      h("label", {}, h("span", { class: "muted small" }, "Start"), time),
      h("label", {}, h("span", { class: "muted small" }, "Length"), len),
      note,
      btn));
}

// ---- morning brief and wrap-up ----------------------------------------------------------------
function ensureBrief() {
  const staleDay = !!state.brief && state.brief.day !== localToday();
  if (!staleDay && Date.now() - state.briefAt < 5 * 60_000) return;
  state.briefAt = Date.now();
  state.briefError = null;
  const canRefreshBriefTab = () =>
    (state.tab === "today" || state.tab === "client" || state.tab === "internal" || state.tab === "calendar")
    && !editing();
  api.brief()
    .then((b) => { state.brief = b; state.briefError = null; wrapRead = null; renderHeader(); if (canRefreshBriefTab()) render({ ifChanged: true }); })
    .catch((e) => {
      state.briefError = e instanceof ApiError ? e.message : String(e);
      if (state.tab === "today" && !editing()) render();
    });
  api.balance(1)
    .then((bal) => { state.balance = bal; if (state.tab === "today" && !editing()) render(); })
    .catch(() => undefined);      // the nudge is optional; the brief works without it
}

function addDays(day: string, n: number): string {
  const d = new Date(day + "T12:00:00");
  d.setDate(d.getDate() + n);
  return isoDay(d);
}

function weekday(day: string): string {
  return new Date(day + "T12:00:00").toLocaleDateString([], { weekday: "long" });
}

/** A day's plan: overdue and due-soon work first, then urgent and high priority, up to six. */
function suggestPlan(today: string, waiting: string): Issue[] {
  const soon = addDays(today, 2);
  const score = (i: Issue) =>
    (i.due_date && i.due_date < today ? 100 : i.due_date === today ? 80 : i.due_date && i.due_date <= soon ? 40 : 0)
    + (i.priority === 1 ? 50 : i.priority === 2 ? 25 : 0)
    + (i.state.type === "started" ? 10 : 0);
  return state.issues
    .filter((i) => isOpen(i) && i.state.name !== waiting)
    .map((i) => [score(i), i] as const)
    .filter(([s]) => s >= 25)
    .sort((a, b) => b[0] - a[0] || (a[1].due_date ?? "9").localeCompare(b[1].due_date ?? "9"))
    .slice(0, 6)
    .map(([, i]) => i);
}

/** The balance rule (pill, popover, checklist): client share = client-labeled issues completed this
 *  week (Mon–Sun) ÷ all issues completed this week, as in Insights. It speaks up once at least
 *  NUDGE_MIN_DONE are done and the share is NUDGE_GAP or more away from the target. */
const NUDGE_MIN_DONE = 3;
const NUDGE_GAP = 0.15;

function pct(x: number): string {
  return `${Math.round(x * 100)}%`;
}

/** "Hi Jordan, just following up on the lead export with SignupChannel. Any update?" for a
 *  "Waiting on Jordan: lead export with SignupChannel" issue. Copied, never sent. */
function nudgeText(i: Issue): string {
  return nudgeForTitle(i.title);
}

/** Is client or internal work behind this week? NUDGE_MIN_DONE and NUDGE_GAP decide. */
function behindSide(): { side: "client" | "internal"; share: number; done: number; target: number } | null {
  const bal = state.balance;
  const w = bal?.weeks.at(-1);
  if (!bal || bal.target === null || !currentSides().client_side || !w || w.client_share === null || w.client + w.internal < NUDGE_MIN_DONE) return null;
  if (Math.abs(w.client_share - bal.target) < NUDGE_GAP) return null;
  const side = w.client_share < bal.target ? "client" : "internal";
  return { side, share: side === "client" ? w.client_share : 1 - w.client_share, done: w.client + w.internal,
           target: side === "client" ? bal.target : 1 - bal.target };
}

/** "Hide this week" on the popover: the pill stays away until next Monday. */
const BALANCE_HIDE = "todohub.balanceHidden";

/** Smallest n with (x + n) / (total + n) ≥ target: issues from the behind side still needed. */
function neededToTarget(x: number, total: number, target: number): number {
  if (target >= 1) return Infinity;
  return Math.max(0, Math.ceil((target * total - x) / (1 - target) - 1e-9));
}

/** Under Today's "Behind the target" line: how many issues from the side that's behind get you back
 *  to the target by Sunday, the math behind that number, and up to three open issues from that side
 *  to put on Today. Client share = client-labeled issues you completed Mon–Sun ÷ all you completed. */
function balancePopover(behind: NonNullable<ReturnType<typeof behindSide>>,
                        w: { week: string; client: number; internal: number }, waiting: string): HTMLElement {
  const side = behind.side;
  const other = side === "client" ? "internal" : "client";
  const sideLabel = sectionLabel(side);
  const x = w[side];
  const total = w.client + w.internal;
  const need = neededToTarget(x, total, behind.target);
  const targetWord = Math.abs(behind.target - 0.5) < 1e-9 ? "half" : pct(behind.target);
  const today = state.brief?.day ?? localToday();
  const sunday = addDays(w.week, 6);
  const friday = addDays(w.week, 4);
  const daysLeft = (end: string) => {
    let n = 0;
    for (let d = today; d <= end; d = addDays(d, 1)) if (!isDayOff(d)) n++;
    return n;
  };
  const [paceDays, paceEnd] = today <= friday ? [daysLeft(friday), "Friday"] : [daysLeft(sunday), "Sunday"];
  const perDay = paceDays ? Math.ceil(need / paceDays) : need;

  const picked = new Set(state.today.map((t) => t.issue_id));
  const pool = state.issues
    .filter((i) => isOpen(i) && i.list === side && i.state.name !== waiting)
    .sort((a, b) => (a.due_date ?? "9").localeCompare(b.due_date ?? "9") || (a.priority || 9) - (b.priority || 9));
  const picks = pool.slice(0, 3);
  const toAdd = picks.filter((i) => !picked.has(i.id));
  const close = () => { state.balanceOpen = false; render(); };
  const dueNote = (i: Issue) => {
    if (!i.due_date) return i.priority === 1 ? h("span", { class: "bal-due late" }, "urgent") : "";
    if (i.due_date < today) return h("span", { class: "bal-due late" }, `${daysBetween(i.due_date, today)}d late`);
    if (i.due_date === today) return h("span", { class: "bal-due soon" }, "due today");
    if (i.due_date <= sunday) return h("span", { class: "bal-due soon" }, `due ${new Date(i.due_date + "T12:00:00").toLocaleDateString([], { weekday: "short" })}`);
    return h("span", { class: "bal-due" }, `due ${shortDay(i.due_date)}`);
  };
  const after = x + need, afterTotal = total + need;

  return h("div", { class: "bal-pop", role: "dialog", "aria-label": `${sideLabel} work this week` },
    h("div", {},
      h("div", { class: "bal-big" }, need === 1 ? `1 ${side} issue by Sunday gets you to ${targetWord}`
        : `${need} ${side} issues by Sunday get you to ${targetWord}`),
      h("div", { class: "bal-sub" }, `${x} of the ${total} issues you closed this week ${x === 1 ? "was" : "were"} ${side} work. Target: ${targetWord}.`)),
    h("div", { class: "bal-bar", role: "img", "aria-label": `${pct(behind.share)} ${side} now, target ${pct(behind.target)}` },
      h("span", { class: "bal-fill", style: `width: ${Math.round(behind.share * 100)}%` }),
      h("span", { class: "bal-mark", style: `left: ${Math.round(behind.target * 100)}%` })),
    h("div", { class: "bal-math" },
      `So far: ${w.client} client, ${w.internal} internal. ${need} more ${side} and no more ${other} makes ${after} of ${afterTotal} = ${pct(after / afterTotal)}.`
      + (paceDays > 1 && need > 0 ? ` That's about ${perDay} a day through ${paceEnd}.` : "")
      + ` Each extra ${other} issue raises the number.`),
    h("div", {},
      h("div", { class: "bal-k" }, `${sideLabel} work to pick from`),
      picks.length ? h("ul", { class: "bal-list" }, ...picks.map((i) => h("li", {},
        taskAvatar(i.client, i.category, "sm"),
        link(i.identifier, i.url, "ident"),
        h("span", { class: "bal-title", title: i.title }, i.title),
        dueNote(i),
        picked.has(i.id) ? h("span", { class: "bal-in" }, "✓ Today")
          : h("button", { class: "ghost small-btn", onclick: () => void saveToday([...state.today.map((t) => t.issue_id), i.id], "add_to_today") }, "+ Today"))))
        : h("p", { class: "bal-sub" }, `No open ${side} issues assigned to you.`)),
    h("div", { class: "bal-foot" },
      toAdd.length > 1 ? h("button", { class: "primary small-btn",
        onclick: () => void saveToday([...state.today.map((t) => t.issue_id), ...toAdd.map((i) => i.id)], "add_to_today") }, `Add ${toAdd.length} to Today`) : "",
      h("button", { class: "link-btn", onclick: () => { state.balanceOpen = false; goTab(side); } }, `All ${side} work →`),
      h("span", { class: "spacer" }),
      h("button", { class: "link-btn bal-hide", title: "The pill comes back next Monday",
        onclick: () => { savePref(BALANCE_HIDE, w.week); toast("Hidden until Monday"); close(); } }, "Hide this week")),
    h("div", { class: "bal-def" }, `${sideLabel} share: ${side}-labeled issues you closed Mon–Sun ÷ all issues you closed that week. The pill shows once you've closed ${NUDGE_MIN_DONE}+ and you're ${Math.round(NUDGE_GAP * 100)}+ points off.`),
  );
}

async function blockFirst(i: Issue, btn: HTMLButtonElement, minutes: number, start = nextHalfHour()) {
  btn.disabled = true;
  btn.textContent = "Blocking…";
  try {
    if (!state.today.some((t) => t.issue_id === i.id)) {
      state.today = (await api.setToday(withSubIssues([...state.today.map((t) => t.issue_id), i.id]))).items;
    }
    state.today = (await api.block(i.id, start, minutes)).items;
    api.count("block_time");
    toast(`Blocked ${formatDuration(minutes)} at ${clock(start)} on your calendar`);
  } catch (e) {
    fail(e);
  }
  render();
}

/** "3 meetings, 3 things due and 1 to chase." The tile's headline when Claude's plan isn't in. */
function dayHeadline(b: Brief): string {
  const open = state.issues.filter(isOpen);
  const due = open.filter((i) => i.state.name !== b.waiting_state && i.due_date && i.due_date <= b.day);
  const chase = open.filter((i) => i.state.name === b.waiting_state && i.due_date && i.due_date <= b.day);
  const meetings = b.agenda ?? [];
  if (!meetings.length && !due.length && !chase.length) return "A clear day: nothing due, no meetings.";
  return `${listWords([b.agenda ? plural(meetings.length, "meeting") : "", `${due.length} ${due.length === 1 ? "thing" : "things"} due`,
    chase.length ? `${chase.length} to chase` : ""].filter(Boolean))}.`;
}

function minutesUntil(hm: string): number {
  const [hh, mm] = hm.split(":").map(Number);
  const d = new Date(); d.setHours(hh, mm, 0, 0);
  return Math.round((d.getTime() - Date.now()) / 60000);
}

function daysBetween(a: string, b: string): number {
  return Math.round((Date.parse(b + "T12:00:00") - Date.parse(a + "T12:00:00")) / 864e5);
}

async function rewrap(btn?: HTMLButtonElement) {
  if (btn) { btn.disabled = true; btn.textContent = `Asking ${agentName()}…`; }
  try {
    await api.rewrap();
    api.count("rewrap");
    toast(`${agentName()} is wrapping up your day. About a minute.`);
    if (state.brief) state.brief.wrapup_run = { id: 0, status: "running", error: null, started_at: new Date().toISOString(), finished_at: null };
    pollPlan();
  } catch (e) {
    fail(e);
  }
  render();
}

// ---- the weekly check-in -----------------------------------------------------------------------
// Each wrap-up rebuilds the week's check-in draft when Weekly check-in is on (Settings → You). The
// dialog shows it as text to edit, with four short fields only the user can answer (how the week
// went, help, highlights, shoutouts). Copy puts it all on the clipboard; empty fields are left out.
// Edits stay in this browser for the week, until a newer draft arrives (the four answers are kept).
const CHECKIN_PREF = "todohub.checkin";
const HEALTH_WORD = { on_track: "on track", at_risk: "at risk", off_track: "off track" } as const;
type CheckinDraft = { week: string; base: string; text: string; how: string; help: string; highlights: string; shoutouts: string };

function checkinText(c: Checkin): string {
  const list = (xs: string[]) => xs.map((x) => `- ${x}`).join("\n");
  return [
    c.work.length ? "Work this week:\n\n" + c.work.map((g) => `${g.mission}\n${list(g.items)}`).join("\n\n") : "",
    c.next_week.length ? `Plan for next week:\n${list(c.next_week)}` : "",
    c.review.length ? `Deliverables to review:\n${list(c.review)}` : "",
    c.health.length ? "Project health:\n" + c.health.map((x) => `- ${x.mission}: ${HEALTH_WORD[x.status]}. ${x.why}`.trim()).join("\n") : "",
  ].filter(Boolean).join("\n\n");
}

function showCheckin(c: Checkin) {
  api.count("weekly_checkin");
  let saved: Partial<CheckinDraft> = {};
  try { saved = JSON.parse(loadPref(CHECKIN_PREF) ?? "{}"); } catch { /* start fresh */ }
  if (saved.week !== c.week) saved = {};
  const draft: CheckinDraft = {
    week: c.week, base: c.made_at,
    text: saved.base === c.made_at && saved.text !== undefined ? saved.text : checkinText(c),
    how: saved.how ?? "", help: saved.help ?? "", highlights: saved.highlights ?? "", shoutouts: saved.shoutouts ?? "",
  };
  const save = () => savePref(CHECKIN_PREF, JSON.stringify(draft));
  const compose = () => [
    draft.how.trim() ? `How was my week: ${draft.how.trim()}` : "",
    draft.text.trim(),
    draft.help.trim() ? `Help needed: ${draft.help.trim()}` : "",
    draft.highlights.trim() ? `Highlights: ${draft.highlights.trim()}` : "",
    draft.shoutouts.trim() ? `Shoutouts: ${draft.shoutouts.trim()}` : "",
  ].filter(Boolean).join("\n\n");
  const missing = h("p", { class: "muted small ck-missing" });
  const showMissing = () => {
    const left = [["how", "how your week went"], ["help", "help needed"], ["highlights", "highlights"], ["shoutouts", "shoutouts"]]
      .filter(([k]) => !draft[k as keyof CheckinDraft].trim()).map(([, w]) => w);
    missing.textContent = left.length ? `Still yours to write: ${listWords(left)}. Empty ones are left out.` : "";
  };
  const field = (key: "how" | "help" | "highlights" | "shoutouts", label: string, hint: string) =>
    h("label", { class: "ck-field" }, h("span", {}, label),
      h("input", { type: "text", value: draft[key], placeholder: hint,
        oninput: (e: Event) => { draft[key] = (e.target as HTMLInputElement).value; save(); showMissing(); } }));
  const area = h("textarea", { class: "ck-text", rows: 16, spellcheck: true,
    oninput: (e: Event) => { draft.text = (e.target as HTMLTextAreaElement).value; save(); } }) as HTMLTextAreaElement;
  area.value = draft.text;
  showMissing();
  const through = weekday(c.through);
  const close = modal("Weekly check-in", h("div", { class: "checkin" },
    h("p", { class: "muted small" }, `Your weekly check-in, Monday to ${through}, drafted by ${agentName()} (${clock(c.made_at, true)}) from what you closed in Linear `
      + "and what the sweeps read. Edit it, then Copy to paste into your weekly update."),
    field("how", "How was your week?", "A sentence or two"),
    area,
    field("help", "Help needed", "From whom, and can you set up the meeting?"),
    field("highlights", "Highlights", "Anything you want recognized"),
    field("shoutouts", "Shoutouts", "Good collaborators this week"),
    missing),
    [h("button", { class: "link-btn", title: "Throw away your edits to the draft (your four answers stay)",
        onclick: () => { draft.text = checkinText(c); area.value = draft.text; save(); } }, `Back to ${agentName()}'s draft`),
     h("span", { class: "spacer" }),
     h("button", { class: "primary", onclick: async () => {
       if (await copyText(compose())) { api.count("copy_weekly_checkin"); toast("Weekly check-in copied."); close(); }
     } }, "Copy")],
    "wide");
}

/** Weekly check-in, and Mission wrap-up at the end of a quarter; none when the check-in is off. */
function checkinButtons(b: Brief, cls: string): HTMLElement[] {
  if (!currentSides().weekly_checkin) return [];
  const { checkin, mission_wrapup } = b;
  return [
    ...(checkin ? [h("button", { class: cls, title: `Your weekly check-in draft from ${agentName()}`, onclick: () => showCheckin(checkin) }, "Weekly check-in")] : []),
    ...(mission_wrapup ? [h("button", { class: cls, title: `What you delivered in ${mission_wrapup.quarter}, for each mission`,
      onclick: () => { api.count("mission_wrapup"); showMissionWrapup(mission_wrapup, agentName(), (m) => void toast(m)); } }, "Mission wrap-up")] : []),
  ];
}

/** Free minutes left in the configured workday not taken by meetings, lunch, or existing focus blocks. */
function freeMinutesToday(agenda: Brief["agenda"], day?: string): number | null {
  return workdayFreeMinutes(agenda, currentWorkday(), new Date(), blocksFromToday(state.today, day));
}

type PlanPick = { issue: Issue; why: string; minutes: number | null; done: boolean };

/** Claude's picks matched to open issues and to what you closed today (checked off), or the
 *  counted suggestions when there's no plan. */
function planPicks(b: Brief): { picks: PlanPick[]; fromClaude: boolean } {
  const byIdent = new Map(state.issues.filter(isOpen).map((i) => [i.identifier, i]));
  const doneByIdent = new Map(b.completed_today.map((i) => [i.identifier, i]));
  if (b.plan) {
    const picks = b.plan.picks.map((p) => {
      const done = doneByIdent.get(p.identifier);
      return { issue: done ?? byIdent.get(p.identifier), why: p.why, minutes: p.minutes as number | null, done: !!done };
    }).filter((p): p is PlanPick => !!p.issue);
    if (picks.length) return { picks, fromClaude: true };
  }
  const reason = (i: Issue) => {
    if (i.due_date && i.due_date < b.day) return `${plural(daysBetween(i.due_date, b.day), "day")} late.`;
    if (i.due_date === b.day) return "Due today.";
    if (i.priority === 1) return "Marked urgent.";
    if (i.priority === 2) return "High priority.";
    return i.state.type === "started" ? "Already in progress." : "Due soon.";
  };
  return { picks: suggestPlan(b.day, b.waiting_state).map((i) => ({ issue: i, why: reason(i), minutes: null, done: false })), fromClaude: false };
}

let planPoll: number | undefined;
function pollPlan() {
  window.clearTimeout(planPoll);
  planPoll = window.setTimeout(() => { state.briefAt = 0; ensureBrief(); }, 6000);
}

async function replan(btn?: HTMLButtonElement) {
  if (btn) { btn.disabled = true; btn.textContent = `Asking ${agentName()}…`; }
  try {
    await api.replan();
    api.count("replan");
    toast(`${agentName()} is planning your day. About a minute.`);
    if (state.brief) state.brief.plan_run = { id: 0, status: "running", error: null, started_at: new Date().toISOString(), finished_at: null };
    pollPlan();
  } catch (e) {
    fail(e);
  }
  render();
}

async function loadAgenda(btn: HTMLButtonElement) {
  btn.disabled = true;
  try {
    await api.loadAgenda();
    api.count("load_calendar");
    if (state.brief) state.brief.agenda_run = { id: 0, status: "running", error: null, started_at: new Date().toISOString(), finished_at: null };
  } catch (e) {
    fail(e);
  }
  render();
}

/** In place of the meetings, until today's calendar is saved: load it now, or wait for the first sweep. */
function missingAgenda(b: Brief): HTMLElement[] {
  if (b.agenda !== null || isDayOff(b.day)) return [];
  const run = b.agenda_run;
  if (run?.status === "running") {
    pollPlan();
    return [h("span", {}, h("span", { class: "spinner" }), ` ${agentName()} is reading your calendar…`)];
  }
  const failed = run?.status === "error";
  const beingRead = b.plan_run?.status === "running" || state.run.status === "running";
  return [
    failed ? h("span", { title: run.error }, "Your calendar didn't load. ",
      h("button", { type: "button", class: "link-btn", onclick: () => void showLog(run) }, "Show log"))
      : h("span", {}, "Your calendar comes in with the first sweep of the day."),
    ...(b.reads_calendar && !beingRead ? [h("button", { type: "button", class: "td-reopen td-load", "data-focus": "load-calendar",
      title: `${agentName()} reads today's meetings, without a new plan`,
      onclick: (e: Event) => void loadAgenda(e.currentTarget as HTMLButtonElement) }, failed ? "Try again" : "Load it now")] : []),
  ];
}

async function answerSuggestion(o: DayOff, text: string, add: boolean, btn: HTMLButtonElement) {
  btn.disabled = true;
  try {
    await answerDaysOff(o, add);
    api.count(add ? "add_days_off" : "refuse_days_off");
    if (state.brief) state.brief.suggested_days_off = state.brief.suggested_days_off.filter((x) => x.start !== o.start);
    state.briefAt = 0;                       // the next working day can change
    toast(add ? `Days off: ${text}. To remove them, use Settings → Schedule.` : `Not days off: ${text}.`);
  } catch (e) {
    fail(e);
  }
  render();
}

/** One line for each out-of-office time in your calendar that is not in your days off yet. */
function daysOffLines(b: Brief, buttonClass: string): HTMLElement[] {
  const day = (d: string) => new Date(d + "T12:00:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  return b.suggested_days_off.map((o) => {
    const text = o.start === o.end ? day(o.start) : `${day(o.start)} to ${day(o.end)}`;
    const answer = (label: string, add: boolean) => h("button", { type: "button", class: buttonClass, "data-focus": `days-off-${add}-${o.start}`,
      "aria-label": `${label}: ${text}`, onclick: (e: Event) => void answerSuggestion(o, text, add, e.currentTarget as HTMLButtonElement) }, label);
    return h("p", { class: "out-line" }, h("span", {}, `Your calendar says that you are out ${text}.`),
      answer("Add days off", true), answer("Not a day off", false));
  });
}

/** Scheduled Mac notifications: morning brief & evening wrap-up (following working hours), or one daily digest on fresh data. */
function briefReminders(freshData = false) {
  const prefs = currentNotifications();
  if (!prefs || isDayOff(localToday())) return;
  const now = new Date();
  const notice = briefNotice(now, prefs, currentWorkday())
    ?? (freshData ? dailyDigestNotice(now, state.candidates, state.run, SOURCE_NAME, currentSchedule()?.days, prefs) : null);
  if (notice) void notifyOnce(notice);
}

// ---- Today helpers -----------------------------------------------------------------------------
function nowHM(): string {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

/** The status Mark done and a ticked sub-issue use: Done, as the backend works it out. */
function doneStatus() {
  const m = state.meta;
  return m?.states.find((s) => s.name === m.done_state);
}

/** The status an unticked sub-issue goes back to, as a new one gets: Todo, as the backend works it out. */
function todoStatus() {
  const m = state.meta;
  return m?.states.find((s) => s.name === m.todo_state);
}

/** Check it off: moves the issue to Done (doneStatus) in Linear, with undo. */
async function completeIssue(i: Issue) {
  const done = doneStatus();
  if (!done) { toast("Couldn't find a done status for this team"); return; }
  state.briefAt = 0;                 // the wrap-up's "done today" should include it
  await editIssue(i, { state_id: done.id }, true, "mark_done");
}

/** An agent started on ``i``: move it to In Progress (startMove) in Linear, with undo. */
async function markStarted(i: Issue) {
  try {
    await loadIssues();              // the Inbox does not read them, so the status here can be old
  } catch (e) {
    fail(e);
    return;
  }
  const move = startMove(i.id, state.issues, state.meta?.states ?? [], linearChoices().waiting_state);
  if (move) await editIssue(move.issue, { state_id: move.to.id }, true, "start_sets_status");
  else if (!editing()) render({ ifChanged: true });
}

/** Split Today into open items and the rest. Only meaningful once the open issues have loaded. */
function todaySplit(): { open: TodayItem[]; gone: TodayItem[] } {
  const openIds = new Set(state.issues.filter(isOpen).map((i) => i.id));
  return {
    open: state.today.filter((t) => openIds.has(t.issue_id)),
    gone: state.today.filter((t) => !openIds.has(t.issue_id)),
  };
}

// ---- the reading pane's fields row (the rest of the pane is in pane.ts) --------------------------
/** Status, priority, due date, client and project: the fields both reading panes edit in place.
 *  Client and project have a label, because the client's own project has the client's name.
 *  In the client's own project, the project follows the client. */
function issueFields(i: Issue): HTMLElement[] {
  const own = isInOwnProject(i);
  return [
    statusPill(i, (id) => { details.delete(i.id); void editIssue(i, { state_id: id }); }, "pane-status"),
    priorityPill(i.priority, (v) => void editIssue(i, { priority: v }), "pane-priority"),
    dateInput(i.due_date, (v) => void editIssue(i, { due_date: v }), dueClass(i.due_date), "pane-due"),
    h("label", { class: "field-label" }, h("span", {}, "Client"),
      clientPicker(i.client, (v) => void editIssue(i, own
        ? { client: v, project: v && state.meta?.projects.includes(v) ? v : null }
        : { client: v }), null, "pane-client")),
    h("label", { class: "field-label" }, h("span", {}, "Project"),
      projectPicker(i.project, i.client, (v) => void editIssue(i, { project: v }), "pane-project")),
    ...(milestonesOf(i.project).length ? [h("label", { class: "field-label" }, h("span", {}, "Milestone"),
      milestoneSelect(i.project, i.milestone, (v) => void editIssue(i, { milestone: v }), "pane-milestone"))] : []),
  ];
}

// ---- Today: one list, read in three moments ----------------------------------------------------
// The morning, until you start the day: a night sky with yesterday's recap, Claude's suggestion and
// its picks to check, and the cards you approved today; "Start my day" puts what you checked on
// Today, and the sun rises. Through the day: a band with the time and the next meeting, Claude's
// note, and the Today list (Client and Internal) beside the selected issue. The wrap-up, once the 4 PM
// sweep writes it (or from 5 PM): a dusk sky with the score and tomorrow, and Claude's next step for
// each open item. Claude only suggests.
const PLAN_SEEN = "todohub.planSeen";     // the day Start my day was last pressed
const RISE_MS = 2400;                     // the sunrise, from night to the band
const WRAPPED = "todohub.wrapped";        // when Wrap my day was last pressed, local time: "2026-12-01T21:43"
const CLOSED_UNREAD = "Couldn't read today's closed issues from Linear.";   // when the brief could not read Linear (b.error)
const COPIED = "todohub.copied";          // the day, then the issues whose message was copied that day: "2026-12-01 <id> <id>"

type Moment = "cover" | "day" | "wrapup";

interface TodayCtx {
  b: Brief;
  moment: Moment;
  list: Issue[];                          // on Today: open, and at wrap-up also the ones done today
  off: Issue[];                           // through the day: Claude's picks and late issues not on Today
  sections: { side: "client" | "internal"; rows: Issue[]; depth: Map<string, number> }[];   // a sub-issue under its parent
  order: Issue[];                         // j / k order: the sections, then the open "not on Today" fold
  sel: Issue | null;
}

function todayMoment(b: Brief): Moment {
  if (state.planReopen) return "cover";
  const hour = new Date().getHours();
  const w = currentWorkday();
  if (b.wrapup || b.wrapup_run?.status === "running" || (isWorkday(b.day) && hour >= w.dusk_hour)) return "wrapup";
  if (isWorkday(b.day) && hour >= w.plan_start_hour && hour < w.note_hour && loadPref(PLAN_SEEN) !== b.day) return "cover";
  return "day";
}

function wrapupSweepLabel(): string {
  const hr = currentSchedule()?.wrapup_hour;
  return hr != null ? `the ${hourLabel(hr)} sweep` : "your afternoon sweep";
}

const planPick = (b: Brief, i: Issue) => b.plan?.picks.find((p) => p.identifier === i.identifier);
const planAside = (b: Brief, i: Issue) => b.plan?.set_aside.find((a) => a.identifier === i.identifier);
const wrapAdvice = (b: Brief, i: Issue) => b.wrapup?.items.find((a) => a.identifier === i.identifier);
/** "Monday", or "Jan 4" from a week ahead (the first day after days off). */
const dayName = (day: string) => daysBetween(localToday(), day) < 7 ? weekday(day) : shortDay(day);
const dayShort = (day: string) => daysBetween(localToday(), day) < 7 ? weekday(day).slice(0, 3) : shortDay(day);
const isWaiting = (i: Issue, b: Brief) => i.state.name === b.waiting_state;

/** Attention order: late, due today, a follow-up that's due, due later, no date. */
function urgency(i: Issue, b: Brief): number {
  if (isWaiting(i, b)) return i.due_date && i.due_date <= b.day ? 2 : 4;
  if (i.due_date && i.due_date < b.day) return 0;
  if (i.due_date === b.day) return 1;
  return i.due_date ? 3 : 4;
}

/** Client and Internal, each in the chosen sort (attention order by default, or by status, or by client or
 *  project, then attention order), with a sub-issue under its parent; the side holding the most urgent
 *  item comes first, then the side that's behind its balance target. */
/** What Today's "Client or project" sort uses: the client of a client issue, the project of an internal one. */
function clientOrProject(i: Issue): string | null {
  return i.list === "client" ? i.client : i.project;
}

function todaySections(list: Issue[], b: Brief): TodayCtx["sections"] {
  const pos = new Map(state.today.map((t) => [t.issue_id, t.position]));
  // By name: another team's "In Progress" sorts with yours.
  const statusAt = new Map<string, number>();
  statusOrder(list).forEach((s, n) => { if (!statusAt.has(s.name)) statusAt.set(s.name, n); });
  const sides = (["client", "internal"] as const).map((side) => {
    const { top, kids } = forest(list.filter((i) => i.list === side));
    // A parent sorts by its most urgent sub-issue, so a late sub-issue does not sink under it.
    const rank = (i: Issue): number => Math.min(urgency(i, b), ...(kids.get(i.id) ?? []).map(rank));
    const byName = (x: string | null, y: string | null) => x === y ? 0 : x === null ? 1 : y === null ? -1 : x.localeCompare(y);   // none last
    const key = (x: Issue, y: Issue) => state.todaySort === "status" ? statusAt.get(x.state.name)! - statusAt.get(y.state.name)!
      : state.todaySort === "clientOrProject" ? byName(clientOrProject(x), clientOrProject(y)) : 0;
    const rows = flatten(top, kids, (x, y) => key(x, y) || rank(x) - rank(y) || (pos.get(x.id) ?? 0) - (pos.get(y.id) ?? 0), new Set());
    return { side, rows: rows.map((r) => r.item), depth: new Map(rows.map((r) => [r.item.id, r.depth])) };
  });
  const top = (s: { rows: Issue[] }) => Math.min(9, ...s.rows.map((i) => urgency(i, b)));
  const behind = behindSide()?.side;
  return sides.sort((x, y) => top(x) - top(y) || (x.side === behind ? -1 : y.side === behind ? 1 : 0));
}

function todayCtx(b: Brief): TodayCtx {
  const moment = todayMoment(b);
  const openById = new Map(state.issues.filter(isOpen).map((i) => [i.id, i]));
  const doneById = new Map(b.completed_today.filter((i) => !openById.has(i.id)).map((i) => [i.id, i]));
  const list = state.today
    .map((t) => openById.get(t.issue_id) ?? (moment === "wrapup" ? doneById.get(t.issue_id) : undefined))
    .filter((i): i is Issue => !!i);
  const on = new Set(list.map((i) => i.id));
  const byIdent = new Map([...openById.values()].map((i) => [i.identifier, i]));
  const off = moment === "day"
    ? [...new Set([...(b.plan?.picks ?? []), ...(b.plan?.set_aside ?? [])].map((p) => byIdent.get(p.identifier)))]
        .filter((i): i is Issue => !!i && !on.has(i.id))
    : [];
  const sections = todaySections(list, b);
  const order = [...sections.flatMap((s) => s.rows), ...(state.todayOffOpen ? off : [])];
  let sel = order.find((i) => i.id === state.todaySel) ?? null;
  if (!sel) {
    sel = (moment === "wrapup" ? order.find((i) => !isDecided(i, b)) : order[0]) ?? null;
    state.todaySel = sel?.id ?? null;
  }
  return { b, moment, list, off, sections, order, sel };
}

/** What's been decided for an item, read back from Linear and tomorrow's list: done, moved to
 *  tomorrow, re-dated or cleared as Claude suggested, or its message copied. */
const isDecided = (i: Issue, b: Brief) => !!outcome(i, b, wrapAdvice(b, i));

function outcome(i: Issue, b: Brief, step?: { action: string; move_to?: string }): string | null {
  if (!isOpen(i)) return "Done";
  if (b.next_today.includes(i.id)) return `Moved to ${dayShort(b.next_day)}`;
  if (step?.action === "move" && step.move_to && i.due_date === step.move_to) return `Due ${dayShort(step.move_to)}`;
  if (step?.action === "clear_date" && !i.due_date) return "Date cleared";
  if (copiedIds(b).includes(i.id)) return "Message copied";
  return null;
}

/** The issues whose message was copied on the brief's day (a wrap-up or late-issue step). */
function copiedIds(b: Brief): string[] {
  const [day, ...ids] = (loadPref(COPIED) ?? "").split(" ");
  return day === b.day ? ids : [];
}

// ---- Claude's text: issues it names become chips -------------------------------------------------
const ISSUE_REF = /\[([^\]\n]+)\]\(([A-Za-z][A-Za-z0-9]*-\d+)\)/g;

/** Claude writes `[short label](ENG-123)` for each issue it names. An open issue becomes a chip that
 *  goes to it, one done today a struck chip, any other just its label. Text stays text. */
function claudeText(text: string, go: (i: Issue) => void): Node[] {
  const out: Node[] = [];
  let at = 0;
  for (const m of text.matchAll(ISSUE_REF)) {
    out.push(document.createTextNode(text.slice(at, m.index)));
    const [, label, ident] = m;
    const open = state.issues.find((i) => i.identifier === ident && isOpen(i));
    const done = !open && state.brief?.completed_today.some((i) => i.identifier === ident);
    out.push(open ? h("button", { class: "ref", title: `${ident} ${open.title}`, onclick: () => go(open) }, h("span", { class: "k" }, ident), label)
      : done ? h("span", { class: "ref struck", title: `${ident} is done` }, h("span", { class: "k" }, ident), label)
      : document.createTextNode(label));
    at = (m.index ?? 0) + m[0].length;
  }
  out.push(document.createTextNode(text.slice(at)));
  return out;
}

/** What to know before the meeting of a prep card: one row for each part. */
function prepBrief(c: Candidate): HTMLElement | "" {
  const parts = Object.entries(c.prep_brief);
  return parts.length ? h("dl", { class: "prep-brief" }, ...parts.flatMap(([part, text]) => [
    h("dt", {}, part), h("dd", {}, ...claudeText(text, (i) => goTab(i.list, [i.identifier])))])) : "";
}

function redoIcon(): SVGElement {
  return svg("svg", { width: 12, height: 12, viewBox: "0 0 16 16", fill: "none", stroke: "currentColor", "stroke-width": 1.8,
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, svg("path", { d: "M13 8a5 5 0 1 1-1.5-3.6M13 2.5v2.9h-2.9" }));
}
function checkIcon(): SVGElement {
  return svg("svg", { width: 12, height: 12, viewBox: "0 0 16 16", fill: "none", stroke: "currentColor", "stroke-width": 2,
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, svg("path", { d: "M3 8.5l3 3 7-7" }));
}

/** "Claude 2:58 PM · ↻ Redo · about 1 min", or the run in progress, or why it didn't finish. */
function claudeBy(madeAt: string | null, run: Brief["plan_run"], label: string, redo: (btn: HTMLButtonElement) => void): HTMLElement {
  const running = run?.status === "running";
  if (running) pollPlan();
  return h("div", { class: "td-by" },
    madeAt ? h("span", { class: "who" }, agentName()) : "",
    madeAt ? h("span", { class: "n" }, clock(madeAt)) : "",
    running ? h("span", { class: "td-running" }, h("span", { class: "spinner" }), ` ${agentName()} is on it…`)
      : h("button", { class: "td-redo", title: `${agentName()} reads your day again and writes this again (about a minute and a few cents)`,
          onclick: (e: Event) => redo(e.currentTarget as HTMLButtonElement) }, redoIcon(), label),
    running ? "" : h("span", {}, "about 1 min"),
    run?.status === "error" && !running ? h("span", { class: "td-err" }, `The last run didn't finish: ${run.error ?? "see its log"} `,
      h("button", { type: "button", class: "link-btn", onclick: () => void showLog(run) }, "Show log")) : "");
}

async function renote(btn?: HTMLButtonElement) {
  if (btn) { btn.disabled = true; btn.textContent = `Asking ${agentName()}…`; }
  try {
    await api.renote();
    api.count("renote");
    toast(`${agentName()} is writing a fresh note. About a minute.`);
    if (state.brief) state.brief.note_run = { id: 0, status: "running", error: null, started_at: new Date().toISOString(), finished_at: null };
    pollPlan();
  } catch (e) {
    fail(e);
  }
  render();
}

// ---- the sky ---------------------------------------------------------------------------------------
/** Where the sun is in the band now, from today's sunrise and sunset where you are (the Daylight
 *  theme's location): low on the left at sunrise, highest at solar noon, low on the right at sunset;
 *  the sky turns pale around midday and dark with stars from sunset, over 45 minutes. */
function sunState(now = new Date()): { vars: string; night: boolean; x: number } {
  const loc = daylightLocation();
  const st = sunTimes(now, loc.lat, loc.lon) ?? { rise: 6 * 60, set: 18 * 60 };
  const m = now.getHours() * 60 + now.getMinutes();
  const c = Math.min(1, Math.max(0, (m - st.rise) / (st.set - st.rise)));
  const lift = Math.sin(Math.PI * c);
  const outside = m < st.rise ? st.rise - m : m > st.set ? m - st.set : 0;
  const dark = Math.min(1, outside / 45);
  const x = 24 + 70 * c;
  return {
    vars: `--sun-x: ${x.toFixed(1)}%; --sun-b: ${(-4 + 22 * lift - 20 * dark).toFixed(1)}px; `
      + `--sky-noon: ${Math.max(0, (lift - 0.45) / 0.55).toFixed(2)}; --sky-night: ${dark.toFixed(2)}`,
    night: dark > 0.5,
    x,
  };
}

/** Move the sun in the band every minute, so it drifts without a re-render. */
function tickSun() {
  const s = sunState();
  for (const sky of document.querySelectorAll<HTMLElement>(".td-sky.band")) {
    sky.setAttribute("style", s.vars);
    sky.classList.toggle("night", s.night);
  }
}
window.setInterval(tickSun, 60_000);

function skyLayers(): Node[] {
  return [h("span", { class: "s-night" }), h("span", { class: "s-dawn" }), h("span", { class: "s-noon" }), h("span", { class: "s-stars" }),
    h("span", { class: "s-sun" }),
    svg("svg", { class: "s-hill", viewBox: "0 0 852 16", preserveAspectRatio: "none", "aria-hidden": "true" },
      svg("path", { d: "M-1 11C120 4 240 5 360 10S560 15 680 10S800 11 853 12V18H-1Z", fill: "#e9dcc4", stroke: "#dcc9a8",
        "vector-effect": "non-scaling-stroke" }))];
}

/** The band through the day: the time, the next meeting, the one after, and remaining free time. */
function bandText(b: Brief, sunLeft: boolean): HTMLElement {
  const now = nowHM();
  const ahead = (b.agenda ?? []).filter((m) => (m.end ?? m.start) > now);
  const next = ahead[0], then = ahead[1];
  const mins = next ? minutesUntil(next.start) : 0;
  const when = !next ? "" : mins <= 0 ? "now" : mins < 60 ? `in ${mins} min`
    : `in ${Math.floor(mins / 60)} h${mins % 60 ? ` ${mins % 60} min` : ""}`;
  const free = freeMinutesToday(b.agenda, b.day);
  const canReopen = isWorkday(b.day) && loadPref(PLAN_SEEN) === b.day;
  return h("div", { class: `td-bt${sunLeft ? " right" : ""}` },
    h("time", { class: "n" }, clock(new Date())),
    next ? h("span", {}, "Next ", h("b", {}, `${clock(next.start)} `, link(next.title, next.link, "td-mtg")), ` · ${when}${next.external ? " · external" : ""}`)
      : isDayOff(b.day) ? h("span", {}, "Today is a day off.") : b.agenda === null ? "" : h("span", {}, "No more meetings today."),
    ...missingAgenda(b),
    then ? h("span", { class: "td-then n" }, `then ${clock(then.start)} ${then.title}${ahead.length > 2 ? ` + ${ahead.length - 2} more` : ""}`) : "",
    free !== null ? h("span", { class: "td-free n", title: `Free time left before ${clock(currentWorkday().end)}` },
      free > 0 ? `${formatDuration(free)} free` : "No free time left") : "",
    canReopen ? h("button", { type: "button", class: "td-reopen", title: "Reopen the morning brief and moons",
      onclick: () => { state.planReopen = true; render(); } }, "Morning brief") : "");
}

// ---- the morning cover -------------------------------------------------------------------------
type CoverApproved = { issue: Issue; why: string };

/** The cover's checklist: Claude's picks (or, until its plan is in, suggestions counted from due dates
 *  and priority), none on Today until you check them; the issues from cards approved today, checked
 *  when due today or earlier; then what's on Today already, checked. */
function coverRows(b: Brief): { picks: PlanPick[]; fromClaude: boolean; approved: CoverApproved[]; already: Issue[] } {
  const { picks, fromClaude } = planPicks(b);
  const open = picks.filter((p) => !p.done);
  const picked = new Set(open.map((p) => p.issue.id));
  const onToday = new Set(state.today.map((t) => t.issue_id));
  const approved = (state.decided?.items ?? [])
    .filter((d) => d.status === "approved" && (d.kind === "task" || d.kind === "waiting") && isoDay(new Date(d.decided_at)) === b.day)
    .map((d) => ({ issue: state.issues.find((i) => i.identifier === d.linear_identifier && isOpen(i)), why: d.why ?? "" }))
    .filter((a): a is CoverApproved => !!a.issue && !picked.has(a.issue.id) && !onToday.has(a.issue.id))
    .filter((a, n, all) => all.findIndex((x) => x.issue.id === a.issue.id) === n)    // two cards merged into one issue
    .sort((x, y) => (x.issue.due_date ?? "9999").localeCompare(y.issue.due_date ?? "9999"));
  const already = state.today.map((t) => state.issues.find((i) => i.id === t.issue_id && isOpen(i)))
    .filter((i): i is Issue => !!i && !picked.has(i.id));
  if (!state.coverChecked) state.coverChecked = new Set(onToday);
  for (const { issue } of approved) {
    if (state.coverApproved.has(issue.id)) continue;
    state.coverApproved.add(issue.id);
    if (issue.due_date && issue.due_date <= b.day) state.coverChecked.add(issue.id);
  }
  return { picks: open, fromClaude, approved, already };
}

function coverDue(i: Issue, b: Brief): HTMLElement | "" {
  if (isWaiting(i, b)) return i.due_date && i.due_date <= b.day ? h("span", { class: "soon" }, "follow up today") : "";
  if (i.due_date && i.due_date < b.day) return h("span", { class: "late" }, `${daysBetween(i.due_date, b.day)}d late`);
  if (i.due_date === b.day) return h("span", { class: "soon" }, "due today");
  const slip = state.slips?.slips[i.id];
  if (i.due_date) return h("span", {}, `due ${dayShort(i.due_date)}`);
  return slip && slip.count >= 2 ? h("span", { class: "soon" }, `pushed ${slip.count}×`) : "";
}

/** The morning cover's moons, read the first time the cover shows each day. After an error the cover has no moons,
 *  and the next read waits 5 minutes. */
function ensureYesterday(day: string) {
  if (state.yesterdayFor === day || Date.now() - state.yesterdayFailedAt < 5 * 60_000) return;
  state.yesterdayFor = day;
  state.yesterday = null;
  state.moonsAt = 0;
  const failed = () => { state.yesterdayFor = ""; state.yesterdayFailedAt = Date.now(); };
  api.yesterday()
    .then((y) => {
      if (y.error) return failed();
      state.yesterday = y;
      if (state.tab === "today" && !editing()) render();
    })
    .catch(failed);
}

/** Yesterday's open issues as moons, with the issues the app has; one closed since then drops out. */
function yesterdayMoons(): Moon[] {
  return (state.yesterday?.issues ?? []).flatMap((m) => {
    const issue = state.issues.find((i) => i.id === m.issue_id && isOpen(i));
    return issue ? [{ issue, touched_at: m.touched_at, next: m.next }] : [];
  });
}

/** The work due this week against the free time, from the stored calendar and Claude's estimates; null on a weekend. */
const currentWeekAhead = () => state.brief && state.issuesLoaded ? weekAhead(state.issues.filter(isOpen), state.brief, currentWorkday()) : null;

const isFirstWorkday = (day: string) => {
  for (let d = monday(day); d < day; d = addDays(d, 1)) if (isWorkday(d)) return false;
  return isWorkday(day);
};

/** The Week ahead line of the morning cover, and the issues below it: all of them, or only the ones to move when the week is too full. */
function weekLines(w: WeekAhead, b: Brief): HTMLElement[] {
  const none = w.due.filter((x) => x.minutes === null).length;
  const rows = state.weekOpen ? w.due : w.due.filter((x) => w.toMove.includes(x.issue));
  const toggle = h("button", { type: "button", class: "td-reopen", "aria-expanded": String(state.weekOpen), "data-focus": "week-ahead",
    onclick: () => { state.weekOpen = !state.weekOpen; if (state.weekOpen) api.count("week_ahead"); render(); } },
    state.weekOpen ? "Hide" : `Show ${plural(w.due.length, "issue")}`);
  const line = h("p", { class: "wk-line" }, h("b", {}, "Week ahead"), " ", weekText(w), " ",
      w.over ? h("span", { class: "tally-over" }, `${formatDuration(w.over)} over`) : "",
      none ? ` · ${none} with no estimate, ${DEFAULT_MINUTES} min each` : "", " ", toggle);
  if (!rows.length) return [line];
  return [line, h("div", { class: "wk-list" },
      w.toMove.length && !state.weekOpen ? h("div", { class: "wk-row" }, "To make it fit, move:") : "",
      ...rows.map(({ issue, minutes }) => {
        const to = w.toMove.includes(issue) ? nextWeek(issue.due_date!, isWorkday) : null;
        return h("div", { class: "wk-row" },
          h("button", { type: "button", class: "wk-name", title: `${issue.identifier}: open in Linear`, onclick: () => openUrl(issue.url) }, issue.title),
          h("span", { class: "wk-due n" }, `${minutes ? `~${formatDuration(minutes)}` : "no estimate"} · `, coverDue(issue, b)),
          to ? h("button", { type: "button", class: "td-reopen", "data-focus": `week-${issue.id}`,
            onclick: () => void editIssue(issue, { due_date: to }, true, "set_claude_date") }, `Set due ${shortDay(to)}`) : "");
      }))];
}

function coverView(b: Brief, rising: boolean): HTMLElement {
  const { picks, fromClaude, approved, already } = coverRows(b);
  const checked = state.coverChecked!;
  const sun = sunState();
  const row = (i: Issue, why: string, minutes: number | null) => h("button", {
    class: "pk", role: "checkbox", "aria-checked": String(checked.has(i.id)), "data-id": i.id, "data-focus": `pk-${i.id}`,
    onclick: () => toggleCover(i.id),
  },
    h("span", { class: "box" }, checkIcon()),
    taskAvatar(i.client, i.category, "sm"),
    h("span", { class: "pt" }, h("span", { class: "pn", title: i.title }, i.title), why ? h("span", { class: "pw", title: why }, why) : ""),
    h("span", { class: "pd n" }, coverDue(i, b), minutes ? h("span", {}, `~${formatDuration(minutes)}`) : ""));
  const focusRow = (i: Issue) => {
    const el = document.querySelector<HTMLElement>(`.pk[data-id="${i.id}"]`);
    if (!el) return openUrl(i.url);
    el.scrollIntoView({ block: "nearest" });
    el.focus({ preventScroll: true });
  };
  const plan = b.plan;
  const brief = plan
    ? h("div", { class: "cv-brief" },
        plan.recap ? h("p", {}, h("b", {}, "Yesterday"), ...claudeText(plan.recap, focusRow)) : "",
        h("p", {}, h("b", {}, "Today"), ...claudeText(plan.summary || plan.headline, focusRow)))
    : h("div", { class: "cv-brief" }, h("p", {}, `${dayHeadline(b)} `,
        b.plan_run?.status === "running" ? `${agentName()} is planning your day…` : `${agentName()}'s plan comes in with the first sweep of the morning.`));
  const missing = missingAgenda(b);
  if (missing.length) brief.append(h("p", {}, ...missing));
  brief.append(...daysOffLines(b, "td-reopen"));
  const week = isFirstWorkday(b.day) && currentWeekAhead();
  if (week && week.due.length) brief.append(...weekLines(week, b));
  const group = (label: string, rows: Node[], extra: Node | "" = "") => rows.length
    ? h("div", { class: "pg" }, h("div", { class: "pl" }, h("span", { class: "n" }, `${label} · ${rows.length}`), extra), ...rows) : "";
  const by = h("span", { class: "plby" }, claudeBy(plan?.made_at ?? null, b.plan_run, fromClaude ? "Re-plan" : `Ask ${agentName()} to plan`, (btn) => void replan(btn)));
  const footer = h("div", { class: "cf" },
    h("button", { class: "start", "data-focus": "start-day", onclick: () => void startDay(b) }, ...coverFooter(b).label),
    state.planReopen ? h("button", { type: "button", class: "td-reopen", style: "margin-left:0",
      onclick: () => { state.planReopen = false; render(); } }, "Back to Today") : "",
    h("span", { class: "tally n" }, ...coverFooter(b).tally));
  const cv = h("div", { class: "cv" },
    h("h2", {}, "Good morning."),
    brief,
    picks.length || approved.length || already.length ? h("div", { class: "pks", role: "group", "aria-label": "What you'll take on today" },
      group(fromClaude ? `${agentName()} suggests` : "Suggested from due dates", picks.map((p) => row(p.issue, p.why, p.minutes)), by),
      group("Approved this morning", approved.map((a) => row(a.issue, a.why, null))),
      group("Already on Today", already.map((i) => row(i, planAside(b, i)?.why ?? "", null)))) : "",
    footer);
  const band = bandText(b, sun.x < 50);
  band.inert = true;                       // invisible until the sun rises
  const section = h("section", {
    class: `td-sky cover${rising ? " rising" : ""}`, "aria-label": "Plan your day",
    style: `${sun.vars}; --elapsed: ${rising ? Math.min(Date.now() - state.planRiseAt, RISE_MS) : 0}ms`,
  }, ...skyLayers(), cv, band);
  ensureYesterday(b.day);
  const moons = yesterdayMoons();
  if (moons.length) {
    state.moonsAt ||= Date.now();
    drawMoons(section, cv, moons, { day: state.yesterday!.day, riseChecked: rising ? state.planRiseChecked : null,
      since: Date.now() - state.moonsAt, go: focusRow, hill: section.querySelector<SVGPathElement>(".s-hill path")!, brief, footer });
  }
  return section;
}

/** "Start my day with 3" and "About 1 h 35 min of your 6 h free" (or an over-capacity warning), from what's checked. */
function coverFooter(b: Brief): { label: Child[]; tally: Child[] } {
  const checked = state.coverChecked ?? new Set<string>();
  const { picks, approved, already } = coverRows(b);
  const on = [...picks.map((p) => ({ id: p.issue.id, minutes: p.minutes })),
    ...[...approved.map((a) => a.issue), ...already].map((i) => ({ id: i.id, minutes: null }))]
    .filter((x) => checked.has(x.id));
  const free = freeMinutesToday(b.agenda, b.day);
  const blockedIds = blockedIssueIds(state.today);
  const fit = planFit(on.map((x) => ({ minutes: x.minutes, blocked: blockedIds.has(x.id) })), free);
  const rows = picks.length + approved.length + already.length;
  const fitChunks: Child[] = fit.plannedMinutes > 0 && free !== null
    ? !fit.fits
      ? [h("span", { class: "tally-over" }, `About ${formatDuration(fit.plannedMinutes)} for ${formatDuration(free)} free (${formatDuration(fit.overBy)} over)`), " · "]
      : [`About ${formatDuration(fit.plannedMinutes)} of your ${formatDuration(free)} free · `]
    : free !== null && on.length ? [`${formatDuration(free)} free today · `]
    : on.length ? [] : ["Nothing checked yet · "];
  return {
    label: [on.length ? `Start my day with ${on.length}` : "Start my day", h("kbd", {}, "↵")],
    tally: rows ? [...fitChunks, h("kbd", {}, "x"), " check · ", h("kbd", {}, "j"), " ", h("kbd", {}, "k"), " move"] : [],
  };
}

/** Update the cover after a check, without rebuilding it (which would lose the focused row). */
function updateCover(b: Brief) {
  const checked = state.coverChecked;
  if (!checked) return;
  document.querySelectorAll<HTMLElement>(".pk").forEach((el) => el.setAttribute("aria-checked", String(checked.has(el.dataset.id ?? ""))));
  const { label, tally } = coverFooter(b);
  document.querySelector(".td-sky.cover .start")?.replaceChildren(...label.filter((x): x is Node | string => !!x));
  document.querySelector(".td-sky.cover .tally")?.replaceChildren(...tally.filter((x): x is Node | string => !!x));
}

function toggleCover(id: string) {
  const checked = state.coverChecked;
  if (!checked || !state.brief) return;
  if (checked.has(id)) checked.delete(id); else checked.add(id);
  updateCover(state.brief);
}

function moveCoverFocus(delta: number) {
  const rows = [...document.querySelectorAll<HTMLElement>(".pk")];
  const at = rows.indexOf(document.activeElement as HTMLElement);
  rows[at < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, at + delta))]?.focus();
}

/** Start my day: what's checked becomes Today (what you unchecked comes off), and the sun rises. */
async function startDay(b: Brief) {
  const checked = state.coverChecked ?? new Set<string>();
  const { picks, approved, already } = coverRows(b);
  const ids = [...state.today.map((t) => t.issue_id).filter((id) => checked.has(id)),
    ...[...picks.map((p) => p.issue), ...approved.map((a) => a.issue)].map((i) => i.id)
      .filter((id) => checked.has(id) && !state.today.some((t) => t.issue_id === id))];
  savePref(PLAN_SEEN, b.day);
  state.planReopen = false;
  state.coverChecked = null;
  state.todaySel = null;
  const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  state.planRiseAt = reduce ? 0 : Date.now();
  state.planRiseChecked = reduce ? null : checked;    // the moons light these while the sun rises, across redraws
  if (!reduce) window.setTimeout(() => { state.planRiseChecked = null; if (state.tab === "today") render(); }, RISE_MS + 50);
  render();                             // the sun starts rising now; the list below follows the save
  state.todaySel = null;                // then the most urgent item of the new list
  const shown = [...picks.map((p) => p.issue), ...approved.map((a) => a.issue), ...already];
  await saveToday(ids, "start_day", new Set(shown.map((i) => i.id).filter((id) => !checked.has(id))));
}

// ---- the wrap-up's dusk ------------------------------------------------------------------------
function duskView(ctx: TodayCtx): HTMLElement {
  const { b } = ctx;
  const w = b.wrapup;
  const planned = b.plan?.picks.map((p) => p.identifier) ?? [];
  const doneIdents = new Set(b.completed_today.map((i) => i.identifier));
  const plannedDone = planned.filter((x) => doneIdents.has(x)).length;
  const doneN = b.completed_today.length;
  const left = ctx.list.filter((i) => isOpen(i)).length;
  const headline = b.error ? CLOSED_UNREAD
    : planned.length ? `${plannedDone} of ${planned.length} planned done${doneN > plannedDone ? `, plus ${doneN - plannedDone} more` : ""}.`
    : doneN || left ? `${doneN} done today, ${left} still open.` : "A quiet day: nothing planned, nothing closed.";
  const go = (i: Issue) => selectToday(i.id);
  const tomorrow = b.next_day;
  const firstMeeting = b.next_agenda?.[0];
  const dueTomorrow = state.issues.filter((i) => isOpen(i) && !isWaiting(i, b) && i.due_date === tomorrow).length;
  const startWith = w?.start_with ? state.issues.find((i) => i.identifier === w.start_with!.identifier && isOpen(i)) : undefined;
  const bits = [firstMeeting ? `${clock(firstMeeting.start)} ${firstMeeting.title}` : "", dueTomorrow ? `${dueTomorrow} due` : ""].filter(Boolean);
  const wrapped = wrapTime(b);
  const moving = wrapRows(ctx).length;
  const moved = movedRows(ctx).length;
  if (wrapped) readWrapStats();
  const [night, , , stars, sun, hill] = skyLayers();
  return h("section", { class: `td-sky dusk${wrapped ? " wrapped" : ""}`, "aria-label": "Wrap-up" },
    night, stars, wrapped ? h("span", { class: "s-stars wide" }) : "", sun, hill,
    h("div", { class: "dk" },
      h("div", { class: "l1" }, h("time", { class: "n" }, clock(new Date())),
        h("h2", {}, headline),
        wrapped ? h("span", { class: "wrap-go done" }, checkIcon(), `Wrapped at ${wrapped}`)
          : h("span", { class: "wrap-go" },
              h("span", { class: "tally n" }, moving ? `${moving} open move to ${dayShort(tomorrow)}` : "Nothing left to move"),
              h("button", { class: "start", "data-focus": "wrap-day", onclick: () => wrapMyDay(b),
                title: moving ? `Puts the ${plural(moving, "open issue")} on ${dayName(tomorrow)}'s Today list. Due dates do not change.`
                  : "Ends the day. Every open issue already has a step." }, "Wrap my day", h("kbd", {}, "w")))),
      ...(wrapped ? dayCounts(b, state.wrapStats) : b.error ? [linearErrorLine(b.error)] : []),
      w?.summary ? h("p", { class: "sum" }, ...claudeText(w.summary, go))
        : h("p", { class: "sum" }, b.wrapup_run?.status === "running" ? "" : `${agentName()}'s wrap-up comes in with ${wrapupSweepLabel()}.`),
      h("div", { class: "td-by-row" },
        claudeBy(w?.made_at ?? null, b.wrapup_run, w ? "Redo" : `Ask ${agentName()} to wrap up`, (btn) => void rewrap(btn)),
        h("span", { class: "spacer" }),
        wrapped && currentSides().hours ? h("button", { class: "td-redo", title: "The hours you gave for today, by client",
          onclick: () => hoursStep(b.day, hoursCtx()) }, "Hours") : "",
        ...checkinButtons(b, "td-redo")),
      h("div", { class: "tmr" }, h("b", {}, dayName(tomorrow)),
        startWith ? h("span", {}, "start with ", h("button", { class: "ref", onclick: () => openUrl(startWith.url), title: w!.start_with!.why },
          h("span", { class: "k" }, startWith.identifier), startWith.title)) : "",
        bits.length ? h("span", { class: "n" }, `${startWith ? "· " : ""}${bits.join(" · ")}`)
          : !startWith ? h("span", {}, b.next_agenda === null ? "Calendar comes in with the first sweep of the day." : "No meetings and nothing due.") : "",
        wrapped && moved ? h("span", { class: "n moved" }, `· ${moved} moved from today`) : "")));
}

/** The rows Wrap my day moves: open, with no step taken yet (moved, re-dated or cleared as Claude said, message copied). */
const wrapRows = (ctx: TodayCtx) => ctx.list.filter((i) => !isDecided(i, ctx.b));
/** The open rows already on the next working day's Today list: Wrap my day moved them, or m did. */
const movedRows = (ctx: TodayCtx) => ctx.list.filter((i) => isOpen(i) && ctx.b.next_today.includes(i.id));

/** "9:43 PM" when Wrap my day ran today, else null. */
function wrapTime(b: Brief): string | null {
  const at = loadPref(WRAPPED);
  return at?.startsWith(`${b.day}T`) ? clock(at) : null;
}

const hoursCtx = (): HoursCtx => ({ clients: currentSides().client_side ? state.meta?.client_labels ?? [] : [], toast, fail });

/** The Wrap my day button and w. With Hours on, the hours step comes first, and the day wraps when it closes. */
function wrapMyDay(b: Brief) {
  const duskHeight = document.querySelector<HTMLElement>(".td-sky.dusk")?.offsetHeight ?? 0;
  if (currentSides().hours) hoursStep(b.day, hoursCtx(), () => void wrapDay(b, duskHeight));
  else void wrapDay(b, duskHeight);
}

/** Wrap my day: the rows with no step taken go on the next working day's Today list (due dates do not change),
 *  and the sun sets on the day's numbers. ⌘Z puts it all back. */
async function wrapDay(b: Brief, duskHeight = 0) {
  if (wrapTime(b)) return;
  const ids = wrapRows(todayCtx(b)).map((i) => i.id);
  const unwrap = () => { savePref(WRAPPED, ""); state.nightAt = 0; };
  state.nightFrom = document.querySelector<HTMLElement>(".td-sky.dusk")?.offsetHeight ?? duskHeight;   // may be unmounted if tab switched while modal was open
  state.wrapMoved = ids.length;
  savePref(WRAPPED, `${b.day}T${nowHM()}`);
  state.nightAt = Date.now();           // the CSS skips the sunset when macOS's Reduce motion is on
  state.wrapStats = null;
  wrapRead = null;
  render();                             // the sun starts setting now; the rows follow the save
  try {
    if (ids.length) setNextToday(await api.carryOver(ids));
    api.count("wrap_day");
    offerUndo(ids.length ? `${plural(ids.length, "issue")} moved to ${dayName(b.next_day)}'s Today list` : "Day wrapped. Nothing left to move.",
      "Wrap my day", async () => {
        if (ids.length) setNextToday(await api.uncarry(ids));
        unwrap();
      });
  } catch (e) {
    unwrap();
    fail(e);
  }
  render();
}

let wrapRead: Promise<void> | null = null;   // ensureBrief clears it, so the numbers keep the brief's freshness
let wrapCountsAt = 0;                         // when the numbers came into an empty line (ms), so they rise once

/** Read today's numbers for the wrapped dusk; it renders again when they come. */
function readWrapStats() {
  wrapRead ??= api.todayStats()
    .catch((e): TodayStats => {
      const why = e instanceof ApiError ? e.message : String(e);
      return { opened: null, linear_error: why, reviewed: null, merged: null, github_error: why, stars: null };
    })
    .then((s) => {
      if (!state.wrapStats) wrapCountsAt = Date.now();
      state.wrapStats = s;
      if (state.tab === "today" && !editing()) render();
    });
}

/** The line under the score that says why Linear's numbers are missing. */
const linearErrorLine = (why: string) => h("p", { class: "counts-err" }, `Couldn't read issues from Linear: ${why}`);

/** A figure of the day: the number, a dash when its source can't be read, or a hidden 0 that keeps its place until the
 *  numbers come. */
function dayFig(s: TodayStats | null, count: number | null, word: string, mark: Child = ""): HTMLElement {
  return !s ? h("span", { class: "f wait" }, h("b", {}, "0"), h("small", {}, mark, word))
    : h("span", { class: count === null ? "f na" : "f" }, h("b", {}, count === null ? "–" : String(count)), h("small", {}, mark, word));
}

/** Why a figure of the day is a dash. */
function countErrors(b: Brief, s: TodayStats | null): Node[] {
  const linear = s?.linear_error ?? b.error;
  return [
    ...(s && linear ? [linearErrorLine(linear)] : []),
    ...(s?.github_error ? [h("p", { class: "counts-err" }, `Couldn't read pull requests from GitHub: ${s.github_error}`)] : []),
  ];
}

/** The day's numbers under the score, and why any of them is a dash. Until they come, the line keeps its place. */
function dayCounts(b: Brief, s: TodayStats | null): Node[] {
  const since = Date.now() - wrapCountsAt;
  return [
    h("p", { class: `counts${since < 420 ? " rise" : ""}`, style: since < 420 ? `--arrived: ${since}ms` : undefined },
      h("span", {}, h("em", {}, "Issues"), dayFig(s, b.error ? null : b.completed_today.length, "closed"), dayFig(s, s?.opened ?? null, "opened")),
      currentSides().dev_tools && h("span", {}, h("em", {}, "Pull requests"), dayFig(s, s?.reviewed ?? null, "reviewed"), dayFig(s, s?.merged ?? null, "merged"))),
    ...countErrors(b, s),
  ];
}

// ---- the night cover: Wrap my day opens it, Good night closes it to the wrapped dusk -------------------------------
const STARS_AT = 2000;                    // after the sunset: today's first star comes out (ms after the cover opens)
const HILL = 60;                          // the cover's hill (56px in styles.css) and some air: no star sits behind it

/** The night cover: the sun sets, then "Good evening.", the day's numbers, what moves to the next working day and
 *  Good night; this week's constellations fill the sky around them (sky.ts). Its animations pick up where they were
 *  after a re-render (--elapsed); Reduce motion shows the end state. */
function nightView(ctx: TodayCtx): HTMLElement {
  const { b } = ctx;
  readWrapStats();
  const s = state.wrapStats, elapsed = Date.now() - state.nightAt;
  const height = Math.max(420, document.querySelector(".sidebar")!.clientHeight - 92);      // the sidebar is as high as the page's space
  const moved = movedRows(ctx), back = state.wrapMoved;
  const group = (name: string, ...figs: HTMLElement[]) => h("div", { class: "nl-g" }, h("span", { class: "nl-l" }, name), h("div", { class: "nl-r" }, ...figs));
  const cv = h("div", { class: "cv" },
    h("h2", {}, "Good evening."),
    h("div", { class: "nl" },
      group("Issues", dayFig(s, b.error ? null : b.completed_today.length, "closed", skyIcon("closed")), dayFig(s, s?.opened ?? null, "opened")),
      currentSides().dev_tools && group("Pull requests", dayFig(s, s?.reviewed ?? null, "reviewed"), dayFig(s, s?.merged ?? null, "merged", skyIcon("merged")))),
    ...countErrors(b, s),
    moved.length ? h("div", { class: "pks", role: "list", "aria-label": "Moving to the next working day" }, h("div", { class: "pg" },
      h("div", { class: "pl" }, daysBetween(b.day, b.next_day) === 1 ? "Moving to tomorrow" : `Moving to ${dayName(b.next_day)}`),
      ...moved.map((i) => h("div", { class: "pk", role: "listitem" }, h("span", { class: "box" }, checkIcon()),
        h("span", { class: "pn", title: i.title }, h("span", { class: "k n" }, i.identifier), i.title))))) : "",
    h("div", { class: "cf" }, h("button", { class: "start", "data-focus": "good-night", onclick: goodNight }, "Good night", h("kbd", {}, "↵")),
      // With the list: the long line. When the sky needs the list's room (fillSky), the short one names the move.
      h("span", { class: "tally long" }, !moved.length ? "Nothing was left to move. ⌘Z undoes the wrap."
        : back ? `Due dates do not change. ⌘Z puts the ${back} back on today's list.` : "Due dates do not change."),
      moved.length ? h("span", { class: "tally short" }, `${plural(moved.length, "issue")} ${moved.length === 1 ? "moves" : "move"} to `
        + `${dayName(b.next_day)}. Due dates do not change${back ? `; ⌘Z puts the ${back} back` : ""}.`) : ""));
  const stage = h("div", { class: "sky-stage" });
  const section = h("section", { class: "td-sky cover nightfall", "aria-label": "Good night",
    style: `--elapsed: ${elapsed}ms; --from: ${state.nightFrom}px; --h: ${height}px` }, ...skyLayers(), cv, stage);
  const stars = s?.stars;
  if (stars) {                            // laid out once the cover is in the page, and again when its width changes
    let laidW = -1;
    const ro = new ResizeObserver(() => {
      if (!section.isConnected) return ro.disconnect();
      if (section.clientWidth === laidW) return;
      laidW = section.clientWidth;
      fillSky(section, cv, stage, stars, b, height, moved.length > 0);
    });
    ro.observe(section);
  }
  return section;
}

/** Draws the constellations in the room the cover's text leaves, at the cover's full height (it may still be opening).
 *  Too little room: the list goes first (the short tally shows); then one row of constellations. */
function fillSky(section: HTMLElement, cv: HTMLElement, stage: HTMLElement, stars: Star[], b: Brief, height: number, list: boolean) {
  const PAD = 20, TOP = 14, W = section.clientWidth - 2 * PAD, H = height - HILL - TOP;
  const textBox = (): SkyBox => {
    const kids = [...cv.children].filter((el): el is HTMLElement => el instanceof HTMLElement && el.offsetHeight > 0);
    return [cv.offsetLeft - PAD - 8, cv.offsetTop - TOP - 8, cv.offsetLeft - PAD + 8 + Math.max(...kids.map((el) => el.offsetLeft + el.offsetWidth)),
      cv.offsetTop - TOP + 8 + Math.max(...kids.map((el) => el.offsetTop + el.offsetHeight))];
  };
  const day: SkyDay = { isToday: (at) => isoDay(new Date(at)) === b.day, start: Math.max(STARS_AT, wrapCountsAt - state.nightAt + 300),
    priority: priorityName };
  Object.assign(stage.style, { left: `${PAD}px`, top: `${TOP}px`, width: `${W}px`, height: `${H}px` });
  stage.style.setProperty("--elapsed", `${Date.now() - state.nightAt}ms`);
  cv.classList.remove("nolist");
  if (drawSky(stage, W, H, textBox(), stars, day)) return;
  if (list) cv.classList.add("nolist");
  drawSky(stage, W, H, textBox(), stars, day, true);
}

/** The night cover is open until Good night, and only on the evening it was wrapped (the app stays open overnight). */
const nightOpen = (b: Brief) => !!state.nightAt && !!wrapTime(b) && todayMoment(b) === "wrapup";

/** Good night: the cover closes, and the wrapped dusk shows Claude's wrap-up and the numbers. */
function goodNight() {
  state.nightAt = 0;
  render();
}

// ---- the list ------------------------------------------------------------------------------------
function rowMeta(i: Issue, ctx: TodayCtx): Child[] {
  const { b } = ctx;
  const bits: Child[] = [];
  const done = ctx.moment === "wrapup" ? outcome(i, b, wrapAdvice(b, i)) : ctx.off.includes(i) ? outcome(i, b, planAside(b, i)) : null;
  if (done) return [h("span", { class: "ok" }, checkIcon(), done)];
  if (ctx.moment === "wrapup") bits.push(h("span", { class: "sg" }, stepLabel(i, b)));
  else if (ctx.off.includes(i)) {
    const a = planAside(b, i);
    bits.push(a ? h("span", {}, `${agentName()}: `, a.action === "move" ? `set due ${dayShort(a.move_to!)}` : a.action === "ask" ? "ask" : "clear the date")
      : h("span", { class: "sg" }, "Suggested"));
  }
  const blocker = blockerTag(i);
  if (blocker) bits.push(blocker);
  bits.push(h("span", { class: "ll-status" }, h("span", { class: `sdot ${statusClass(i.state)}` }), i.state.name));
  const tag = priorityTag(i.priority);
  if (tag) bits.push(tag);
  const name = state.todaySort === "clientOrProject" && !ctx.off.includes(i) ? clientOrProject(i) : null;
  if (name) bits.push(name);
  const due = coverDue(i, b);
  if (due) bits.push(due);
  const t = state.today.find((x) => x.issue_id === i.id);
  if (t?.event_start && t.event_minutes) {
    const s0 = new Date(t.event_start), s1 = new Date(s0.getTime() + t.event_minutes * 60_000);
    bits.push(h("span", { class: "blocked" }, `blocked ${clock(s0)}–${clock(s1)}`));
  } else if (ctx.moment !== "wrapup" && !isWaiting(i, b) && planPick(b, i)?.minutes) {
    bits.push(`~${formatDuration(planPick(b, i)!.minutes)}`);
  }
  return bits.flatMap((x, n) => (n ? [" · ", x] : [x]));
}

function todayRow(i: Issue, ctx: TodayCtx, depth = 0): HTMLElement {
  const decided = ctx.moment === "wrapup" && isDecided(i, ctx.b);
  const on = ctx.sel?.id === i.id;
  // Client's row (.tl-item); a decided row drops its priority edge.
  const edge = !decided && (i.priority === 1 || i.priority === 2) ? ` prio-${i.priority}` : "";
  return h("button", {
    class: `tl-item td-row${on ? " sel" : ""}${edge}${decided ? " dec" : ""}${depth ? " child" : ""}`,
    style: depth > 1 ? `--depth: ${depth}` : undefined,
    "aria-current": String(on), "data-id": i.id, "data-focus": `td-row-${i.id}`,
    onclick: () => selectToday(i.id),
  },
    taskAvatar(i.client, i.category, "sm"),
    h("span", { class: "tl-body" }, h("span", { class: "tl-title" }, i.title), h("span", { class: "tl-meta" }, ...rowMeta(i, ctx))));
}

function balanceMeter(share: number, target: number | null): HTMLElement {
  return h("span", { class: "td-meter", role: "img",
    "aria-label": `${pct(share)} of what you closed this week${target === null ? "" : `; target ${pct(target)}`}` },
    h("i", { style: `width: ${Math.round(share * 100)}%` }),
    target === null ? "" : h("b", { style: `left: calc(${Math.round(target * 100)}% - 1px)` }));
}

function todaySection(s: TodayCtx["sections"][number], ctx: TodayCtx): HTMLElement | "" {
  if (!s.rows.length) return "";
  const w = currentSides().client_side ? state.balance?.weeks.at(-1) : undefined;     // no Client side: no balance
  const share = w && w.client_share !== null ? (s.side === "client" ? w.client_share : 1 - w.client_share) : null;
  const t = state.balance?.target ?? null;
  const target = t === null ? null : s.side === "client" ? t : 1 - t;
  const behind = behindSide();
  const lean = behind?.side === s.side && w && loadPref(BALANCE_HIDE) !== w.week;
  return h("section", { class: "ll-group" },
    groupHead(s.side === "client" ? "Client" : "Internal", "", s.rows.filter(isOpen),
      share !== null ? h("span", { class: "group-action td-share" }, `${pct(share)} of done`, balanceMeter(share, target)) : ""),
    lean && behind && w ? h("span", { class: "bal-anchor td-behind" },
      h("button", { class: "link-btn", "aria-expanded": String(state.balanceOpen), "aria-haspopup": "dialog",
        onclick: () => { state.balanceOpen = !state.balanceOpen; if (state.balanceOpen) api.count("balance"); render(); } },
        `Behind the ${pct(behind.target)} target this week, so lean ${s.side === "client" ? "client" : "internal"}${ctx.moment === "wrapup" ? " tomorrow" : ""}.`),
      state.balanceOpen ? balancePopover(behind, w, ctx.b.waiting_state) : "") : "",
    ...s.rows.map((i) => todayRow(i, ctx, s.depth.get(i.id))));
}

function launchMultiBlock(ctx: TodayCtx) {
  const { b } = ctx;
  const blockedIds = blockedIssueIds(state.today);
  const unblocked = ctx.sections.flatMap((s) => s.rows).filter((i) => isOpen(i) && !blockedIds.has(i.id));
  if (!unblocked.length) { toast("Every open task on Today has a time block."); return; }
  openMultiBlockModal({
    tasks: unblocked.map((i) => ({
      id: i.id,
      identifier: i.identifier,
      title: i.title,
      minutes: planPick(b, i)?.minutes ?? null,
    })),
    agenda: b.agenda,
    workday: currentWorkday(),
    today: state.today,
    day: b.day,
    block: (issueId, start, minutes) => api.block(issueId, start, minutes),
    onTodayUpdated: (items) => { state.today = items; render(); },
    toast: (msg, err) => { toast(msg, undefined, err); },
  });
}

function todayQueue(ctx: TodayCtx): HTMLElement {
  const { b } = ctx;
  const done = b.completed_today.filter((i) => !state.issues.some((x) => x.id === i.id && isOpen(x)) && !ctx.list.some((x) => x.id === i.id));
  const doneClient = done.filter((i) => i.list === "client").length;
  const lateN = ctx.off.filter((i) => planAside(b, i)).length;
  const offLabel = lateN === ctx.off.length ? [h("span", { class: "late n" }, `${lateN} late`), ", not on Today"]
    : [h("span", { class: "n" }, String(ctx.off.length)), " not on Today", lateN ? " · " : "", lateN ? h("span", { class: "late n" }, `${lateN} late`) : ""];
  const anyRows = ctx.sections.some((s) => s.rows.length);

  // Daytime fit summary + one-click multi-task blocking.
  let fitBar: HTMLElement | "" = "";
  if (ctx.moment === "day" && anyRows) {
    const blockedIds = blockedIssueIds(state.today);
    const openToday = ctx.list.filter(isOpen);
    const unblockedN = openToday.filter((i) => !blockedIds.has(i.id)).length;
    const free = freeMinutesToday(b.agenda, b.day);
    const fit = planFit(openToday.map((i) => ({ minutes: planPick(b, i)?.minutes ?? null, blocked: blockedIds.has(i.id) })), free);
    const label = fit.plannedMinutes > 0 && free !== null
      ? !fit.fits
        ? `~${formatDuration(fit.plannedMinutes)} left · ${formatDuration(free)} free · doesn't fit`
        : `~${formatDuration(fit.plannedMinutes)} left · ${formatDuration(free)} free`
      : free !== null
        ? (free > 0 ? `${formatDuration(free)} free today` : "No free time left today")
        : unblockedN ? `${plural(unblockedN, "task")} with no time block` : "";
    if (label || unblockedN > 0) {
      fitBar = h("div", { class: `td-fitbar n${!fit.fits ? " over" : ""}` },
        h("span", { class: "td-fitbar-text" }, label),
        unblockedN > 0 ? h("button", { type: "button", class: "link-btn td-fitbar-btn", "data-focus": "td-multi-block",
          onclick: () => launchMultiBlock(ctx) }, unblockedN > 1 ? "Block free slots…" : "Block time…") : "");
    }
  }

  return h("div", { class: "td-q" },
    fitBar,
    h("div", { class: "td-qp", "aria-label": "Today" },
      ...ctx.sections.map((s) => todaySection(s, ctx)),
      anyRows ? "" : h("p", { class: "td-none" }, ctx.moment === "wrapup" ? "Nothing was on Today." : "Nothing open on Today."),
      ctx.off.length ? h("details", { class: "td-fold", open: state.todayOffOpen,
        ontoggle: (e: Event) => { const open = (e.currentTarget as HTMLDetailsElement).open; if (open !== state.todayOffOpen) { state.todayOffOpen = open; render(); } } },
        h("summary", {}, h("span", {}, ...offLabel)),
        h("p", { class: "td-foldnote" }, lateN === ctx.off.length ? `${agentName()} left these out of today's plan. Each has a next step.`
          : lateN ? `Suggestions you didn't take, and late issues ${agentName()} left out.` : "Suggestions you didn't take."),
        ...ctx.off.map((i) => todayRow(i, ctx))) : "",
      done.length ? h("details", { class: "td-fold done", open: state.todayDoneOpen,
        ontoggle: (e: Event) => { state.todayDoneOpen = (e.currentTarget as HTMLDetailsElement).open; } },
        h("summary", {}, h("span", { class: "ok" }, checkIcon()), h("span", { class: "n" }, `${done.length} ${ctx.moment === "wrapup" ? "more " : ""}done today${currentSides().client_side ? ` (${doneClient} client, ${done.length - doneClient} internal)` : ""}`)),
        h("div", { class: "td-dl" }, ...done.map((i) => h("div", {}, link(i.identifier, i.url, "ident"), h("span", {}, i.title))))) : ""),
    h("div", { class: "td-hint" }, h("kbd", {}, "j"), " / ", h("kbd", {}, "k"), " to move · ", h("kbd", {}, "⌘Z"), " undo"));
}

// ---- the stage: the selected issue ---------------------------------------------------------------
/** Where a task's estimate fits: in the stretch you're in now, or the next one long enough (respecting working hours, lunch, and existing blocks). */
function fitFor(minutes: number, agenda: AgendaEvent[] | null, day?: string) {
  return workdayFitFor(minutes, agenda, currentWorkday(), new Date(), blocksFromToday(state.today, day));
}

function actButton(label: string, key: string, action: Action, run: (btn: HTMLButtonElement) => void, primary = false): HTMLElement {
  return h("button", { class: primary ? "primary td-btn" : "td-btn", ...explained(action), "data-focus": `act-${state.waitingOpen ? state.waitingSel : state.todaySel}-${key}`,
    onclick: (e: Event) => run(e.currentTarget as HTMLButtonElement) },
    label, h("kbd", {}, key));
}

const issueExplainMenu = (i: Issue) => explainMenu({ title: state.today.some((t) => t.issue_id === i.id) ? "An issue on your Today list" : "A Linear issue",
  text: ISSUE_TEXT, box: ".td-st, .tl-pane", id: i.id, onOpen: () => api.count("explain") });

function stageTop(i: Issue, note: Node | string): HTMLElement {
  const where = i.client ?? i.project ?? (i.list === "internal" ? "Internal" : "");
  return h("div", { class: "td-top" }, link(i.identifier, i.url, "ident"),
    where ? h("span", {}, "· ", where) : "", note ? h("span", {}, "· ", note) : "",
    slipTag(state.slips?.slips[i.id]), blockerTag(i),
    issueExplainMenu(i),
    h("button", { class: "td-open", "data-focus": `open-${i.id}`, ...explained("open"), onclick: () => openUrl(i.url) }, "Open in Linear", h("kbd", {}, "o")));
}

function stageBody(i: Issue, onToday: boolean): Node[] {
  loadDetail(i.id);
  const more = h("details", { class: "drop-menu pane-menu", ontoggle: (e: Event) => makeRoom(e.currentTarget as HTMLDetailsElement) },
    h("summary", { class: "ghost-btn small-btn icon-more", title: "More", "aria-label": "More actions", "data-focus": `more-${i.id}` }, "⋯"),
    h("div", { class: "menu" },
      ...startItems(i, state.meta),
      onToday ? h("button", { type: "button", ...explained("removeToday"), onclick: () => void toggleToday(i.id) }, "Remove from Today") : "",
      h("button", { type: "button", class: "menu-danger", ...explained("delete"), onclick: (e: Event) => {
        (e.currentTarget as HTMLElement).closest("details")?.removeAttribute("open");
        confirmDelete(i);
      } }, "Delete…")));
  return [
    h("div", { class: "tl-fields" }, ...issueFields(i),
      h("span", { class: "tl-actions" }, more, startPopover(i))),
    detailBody(i.id),
  ];
}

function draftBox(text: string, by: string): HTMLElement {
  return h("blockquote", { class: "td-msg" }, h("span", {}, `${by} · copied, never sent`), text);
}

function upNext(i: Issue, ctx: TodayCtx): HTMLElement | "" {
  const at = ctx.order.indexOf(i);
  const n = ctx.order.slice(at + 1).find((x) => !ctx.off.includes(x) && (ctx.moment !== "wrapup" || !isDecided(x, ctx.b)));
  if (!n) return "";
  return h("button", { class: "td-upn", onclick: () => selectToday(n.id) },
    "Up next · ", h("span", { class: "ident" }, n.identifier), " · ", h("span", { class: "tt" }, n.title),
    ctx.moment === "wrapup" ? h("span", { class: "sg" }, ` · ${stepLabel(n, ctx.b)}`) : "", h("kbd", {}, "j"));
}

/** Through the day: what to do now, whether it fits before the next meeting, the keys. */
function focusStage(i: Issue, ctx: TodayCtx): Child[] {
  const { b } = ctx;
  const pick = planPick(b, i);
  const t = state.today.find((x) => x.issue_id === i.id);
  const fit = pick?.minutes ? fitFor(pick.minutes, b.agenda, b.day) : null;
  const waiting = isWaiting(i, b);
  const len = blockLength(pick?.minutes ?? null);
  // Always check slot fit against the rounded block length `len` so the event never overlaps the next meeting.
  const start = nextFreeSlot(len, b.agenda, currentWorkday(), new Date(), blocksFromToday(state.today, b.day)).start;
  const block = t && isBlocked(t) ? blockControls(t)
    : actButton(`Block ${formatDuration(len)} at ${clock(start)}`, "b", "block", (btn) => void blockFirst(i, btn, len, start));
  return [
    stageTop(i, pick ? `${agentName()}'s pick` : ""),
    titleField(i, "h2"),
    pick?.why ? h("p", { class: "td-why" }, pick.why) : "",
    waiting ? draftBox(nudgeText(i), "A nudge to send") : "",
    fit ? h("div", { class: `td-fit n${fit.over ? " over" : ""}` }, fit.text,
      h("span", { class: "bar", role: "img", "aria-label": `${pick!.minutes} of the free minutes` }, h("i", { style: `width: ${fit.pct}%` }))) : "",
    h("div", { class: "td-acts" },
      waiting ? actButton("Copy nudge", "n", "copy", () => void copyNudge(nudgeText(i)), true) : "",
      actButton("Mark done", "⌘↵", "done", () => void markDone(i, ctx), !waiting),
      block,
      actButton(`Move to ${dayShort(b.next_day)}`, "⇧M", "carry", () => void moveToTomorrow(i, false))),
    ...stageBody(i, true),
    upNext(i, ctx),
  ];
}

function stepLabel(i: Issue, b: Brief): string {
  const a = wrapAdvice(b, i);
  return !a || a.action === "carry" ? `Move to ${dayShort(b.next_day)}` : a.action === "close" ? "Close?"
    : a.action === "ask" ? "Copy message" : `Set due ${dayShort(a.move_to!)}`;
}

/** Wrap-up: Claude's next step is the main button; moving it to tomorrow and done stay a key away. */
function wrapStage(i: Issue, ctx: TodayCtx): Child[] {
  const { b } = ctx;
  const a = wrapAdvice(b, i);
  const step = a?.action ?? "carry";
  const decided = outcome(i, b, a);
  const buttons: Record<string, (primary: boolean) => HTMLElement> = {
    close: (p) => actButton("Mark done", "⌘↵", "done", () => void markDone(i, ctx), p),
    carry: (p) => actButton(`Move to ${dayShort(b.next_day)}`, "⇧M", "carry", () => void moveToTomorrow(i, true), p),
    move: (p) => actButton(`Set due ${shortDay(a!.move_to!)}`, "⇧D", "setDue", () => void setClaudeDate(i, a!.move_to!), p),
    ask: (p) => actButton("Copy message", "n", "copy", () => void copyMessage(i, a!.message ?? ""), p),
  };
  return [
    stageTop(i, ""),
    isOpen(i) ? titleField(i, "h2") : h("h2", {}, i.title),
    a?.why ? h("p", { class: "td-why" }, a.why) : "",
    a?.action === "ask" && a.message && !decided ? draftBox(a.message, `Drafted by ${agentName()}`) : "",
    decided ? h("p", { class: "td-okline" }, checkIcon(), decided)
      : h("div", { class: "td-acts" }, ...[step, ...["carry", "close"].filter((x) => x !== step)].map((x, n) => buttons[x](n === 0))),
    ...(isOpen(i) ? stageBody(i, true) : []),
    upNext(i, ctx),
  ];
}

/** Not on Today: a pick you didn't take (Add to Today), or a late issue with Claude's next step. */
function offStage(i: Issue, ctx: TodayCtx): Child[] {
  const { b } = ctx;
  const a = planAside(b, i);
  const pick = planPick(b, i);
  const decided = outcome(i, b, a);
  const step = !a || decided ? ""
    : a.action === "move" ? actButton(`Set due ${shortDay(a.move_to!)}`, "⇧D", "setDue", () => void setClaudeDate(i, a.move_to!), true)
    : a.action === "clear_date" ? actButton("Clear the date", "⇧D", "clearDue", () => void setClaudeDate(i, null), true)
    : actButton("Copy message", "n", "copy", () => void copyMessage(i, a.message ?? ""), true);
  const fit = pick?.minutes ? fitFor(pick.minutes, b.agenda, b.day) : null;
  return [
    stageTop(i, a ? h("span", { class: "late" }, "not on Today") : `${agentName()}'s pick, not on Today`),
    titleField(i, "h2"),
    (a ?? pick)?.why ? h("p", { class: "td-why" }, (a ?? pick)!.why) : "",
    a?.action === "ask" && a.message && !decided ? draftBox(a.message, `Drafted by ${agentName()}`) : "",
    fit ? h("div", { class: `td-fit n${fit.over ? " over" : ""}` }, fit.text) : "",
    decided ? h("p", { class: "td-okline" }, checkIcon(), decided) : "",
    h("div", { class: "td-acts" }, step, actButton("Add to Today", "a", "addToday", () => void addToToday(i), !step)),
    ...stageBody(i, false),
  ];
}

/** The sub-issue of ``i`` that is open in its place, if one is. */
function subStage(i: Issue): HTMLElement | null {
  const { issue: sub, back } = paneView(i);
  return back && h("article", { class: "td-st", "aria-label": sub.identifier },
    backLine(back), stageTop(sub, ""), titleField(sub, "h2"), ...stageBody(sub, state.today.some((t) => t.issue_id === sub.id)));
}

function todayStage(ctx: TodayCtx): HTMLElement {
  const i = ctx.sel;
  if (!i) {
    const decided = ctx.list.length;
    return h("article", { class: "td-st" }, h("div", { class: "td-clear" },
      ...(ctx.moment === "wrapup"
        ? [h("h2", {}, `All ${decided} decided.`), h("p", {}, `${dayName(ctx.b.next_day)}'s list is ready.`),
            h("div", { class: "td-acts" }, ...checkinButtons(ctx.b, "td-btn"))]
        : [h("h2", {}, "Nothing left on Today."), h("p", {}, `${ctx.b.error ? CLOSED_UNREAD : `${ctx.b.completed_today.length} done.`}${isWorkday(ctx.b.day) ? ` The wrap-up comes in with ${wrapupSweepLabel()}.` : ""}`)])));
  }
  const sub = subStage(i);
  if (sub) return sub;
  const body = ctx.off.includes(i) ? offStage(i, ctx) : ctx.moment === "wrapup" ? wrapStage(i, ctx) : focusStage(i, ctx);
  return h("article", { class: "td-st", "aria-label": i.identifier }, ...body);
}

// ---- actions ---------------------------------------------------------------------------------------
function selectToday(id: string) {
  state.todaySel = id;
  markOpened(id);
  render();
  focusSelectedRow();
}

function stepTodaySel(delta: number) {
  if (!state.brief) return;
  const { order, sel } = todayCtx(state.brief);
  if (!order.length) return;
  const at = sel ? order.indexOf(sel) : -1;
  selectToday(order[Math.max(0, Math.min(order.length - 1, at < 0 ? 0 : at + delta))].id);
}

/** After an item leaves the list or is decided: the next one still to do. */
function selectAfter(i: Issue, ctx: TodayCtx) {
  const at = ctx.order.indexOf(i);
  const rest = [...ctx.order.slice(at + 1), ...ctx.order.slice(0, Math.max(at, 0)).reverse()]
    .filter((x) => !ctx.off.includes(x) && (ctx.moment !== "wrapup" || !isDecided(x, ctx.b)));
  state.todaySel = rest[0]?.id ?? null;
}

async function markDone(i: Issue, ctx: TodayCtx) {
  selectAfter(i, ctx);
  await completeIssue(i);
  const b = state.brief;
  if (b && !state.issues.some((x) => x.id === i.id) && !b.completed_today.some((x) => x.id === i.id)) {
    const closed = doneStatus();
    b.completed_today = [{ ...i, state: { id: closed?.id ?? i.state.id, name: closed?.name ?? "Done", type: "completed" } }, ...b.completed_today];
    render();
  }
}

/** Keep the server's list for the next working day on the brief that is current now: a reload may have
 *  replaced the one that the click saw. */
function setNextToday(t: Today) {
  if (state.brief) state.brief.next_today = t.items.map((x) => x.issue_id);
}

/** On tomorrow's Today list; through the day it also comes off today's. ⌘Z puts it back. */
async function moveToTomorrow(i: Issue, keepOnToday: boolean) {
  const b = state.brief;
  if (!b) return;
  const before = state.today.map((t) => t.issue_id);
  const moving = [i.id, ...subIssueIds(i.id).filter((id) => before.includes(id))];     // its sub-issues on Today go with it
  const fresh = moving.filter((id) => !b.next_today.includes(id));
  selectAfter(i, todayCtx(b));
  try {
    setNextToday(await api.carryOver(moving));
    if (!keepOnToday) state.today = (await api.setToday(before.filter((x) => !moving.includes(x)))).items;
    api.count("move_to_tomorrow");
    const what = `${i.identifier}${moving.length > 1 ? ` and ${plural(moving.length - 1, "sub-issue")}` : ""}`;
    offerUndo(`${what} moved to ${dayName(b.next_day)}'s Today list`, `${what} ${moving.length > 1 ? "are" : "is"} back`, async () => {
      if (fresh.length) setNextToday(await api.uncarry(fresh));
      if (!keepOnToday) state.today = (await api.setToday(before)).items;
      state.todaySel = i.id;
    });
  } catch (e) {
    fail(e);
  }
  render();
}

async function setClaudeDate(i: Issue, due: string | null) {
  if (state.brief) selectAfter(i, todayCtx(state.brief));
  await editIssue(i, { due_date: due }, true, "set_claude_date");
}

async function copyNudge(text: string) {
  if (!(await copyText(text))) { toast("Couldn't copy the message", undefined, true); return; }
  api.count("copy_nudge");
  toast("Nudge copied. Paste it where you talk to them.");
}

/** The wrap-up's message: the copy is the issue's step, so the next issue shows. */
async function copyMessage(i: Issue, text: string) {
  if (!(await copyText(text))) { toast("Couldn't copy the message", undefined, true); return; }
  api.count("copy_message");
  if (state.brief) {
    savePref(COPIED, [state.brief.day, ...copiedIds(state.brief), i.id].join(" "));
    selectAfter(i, todayCtx(state.brief));
  }
  toast("Message copied. Paste it where you talk to them.");
  render();
}

async function addToToday(i: Issue) {
  const before = state.today.map((t) => t.issue_id);
  try {
    const ids = withSubIssues([...before, i.id]);
    state.today = (await api.setToday(ids)).items;
    api.count("add_to_today");
    state.todaySel = i.id;
    const subs = ids.length - before.length - 1;
    const what = `${i.identifier}${subs ? ` and ${plural(subs, "sub-issue")}` : ""}`;
    offerUndo(`${what} added to Today`, `${what} ${subs ? "are" : "is"} off Today again`, async () => {
      state.today = (await api.setToday(before)).items;
    });
  } catch (e) {
    fail(e);
  }
  render();
}

/** Today's keys: j / k (↑ ↓) select, ⌘↵ done, m move to tomorrow, b block time, n copy the nudge or
 *  message (Waiting has its own: waitingKey), d Claude's date, a add to Today, o open in Linear; on the cover, x checks and ↵ starts. */
function todayKey(e: KeyboardEvent): boolean {
  const b = state.brief;
  if (!b || !state.issuesLoaded) return false;
  if (state.waitingOpen) return waitingKey(e, b);
  if (todayMoment(b) === "cover") {
    const pk = (document.activeElement as HTMLElement | null)?.closest?.<HTMLElement>(".pk");
    const free = !document.activeElement || document.activeElement === document.body;
    if (e.key === "Enter" && !e.metaKey && (pk || free)) { e.preventDefault(); api.count("key_today_start"); void startDay(b); return true; }
    if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); moveCoverFocus(1); return true; }
    if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); moveCoverFocus(-1); return true; }
    if (e.key === "x" && pk?.dataset.id) { e.preventDefault(); toggleCover(pk.dataset.id); return true; }
    return false;
  }
  if (nightOpen(b)) {
    const plain = !e.metaKey && !e.ctrlKey && !e.altKey, el = document.activeElement;
    const ours = !el || el === document.body || !!el.closest(".td-sky.nightfall");    // ↵ on a sidebar button presses it
    if (plain && (e.key === "Escape" || (e.key === "Enter" && ours))) { e.preventDefault(); goodNight(); return true; }
    // ⌘↵ and j / k would act on the selected row, which is hidden under the cover; the pane's keys find no button.
    return (e.key === "Enter" && !plain) || (plain && ["j", "k", "ArrowDown", "ArrowUp"].includes(e.key));
  }
  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
    const ctx = todayCtx(b);
    if (ctx.sel && isOpen(ctx.sel) && !ctx.off.includes(ctx.sel) && !isSubOpen()) { e.preventDefault(); void markDone(ctx.sel, ctx); return true; }
    return false;
  }
  if (e.metaKey || e.ctrlKey || e.altKey) return false;
  if (e.key === "w" && todayMoment(b) === "wrapup" && !wrapTime(b)) { e.preventDefault(); wrapMyDay(b); return true; }
  if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); stepTodaySel(1); return true; }
  if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); stepTodaySel(-1); return true; }
  return stageKey(e);
}

/** A key that a button of the selected item shows. */
function stageKey(e: KeyboardEvent): boolean {
  const key = e.shiftKey ? `⇧${e.key.toUpperCase()}` : e.key.toLowerCase();      // as the buttons write it
  if (!["⇧M", "b", "n", "⇧D", "a", "o"].includes(key)) return false;
  const button = [...document.querySelectorAll<HTMLButtonElement>(".td-st .td-btn, .td-st .td-open")]
    .find((el) => el.querySelector("kbd")?.textContent === key);
  if (!button || button.disabled) return false;
  e.preventDefault();
  button.click();
  return true;
}

const countTodaySort = () => api.count(state.todaySort === "clientOrProject" ? "today_client_or_project" : `today_${state.todaySort}`);

function setTodaySort(sort: TodaySort) {
  state.waitingOpen = false;
  state.todaySort = sort;
  countTodaySort();
  savePref(TODAY_SORT, sort);
  render();
  document.querySelector(".td-row.sel")?.scrollIntoView({ block: "nearest" });    // the order changed
}

// ---- the Waiting view ------------------------------------------------------------------------------
function showWaiting() {
  state.waitingOpen = true;
  api.count("today_waiting");
  render();
}

function groupWaiting(byPerson: boolean) {
  state.waitingByPerson = byPerson;
  render();
  focusSelectedRow();
}

const waitingList = (b: Brief) =>
  waitingRows(state.issues.filter((i) => isOpen(i) && isWaiting(i, b)), state.waiting, tabShown("pulls") ? pullsAwaitingReview() : []);

/** The groups that show, their rows in order, and the selected one. */
function waitingCtx(b: Brief) {
  const rows = waitingList(b);
  const groups = state.waitingByPerson ? byPerson(rows) : [[null, rows] as [null, WaitingRow[]]];
  const order = groups.flatMap(([, rs]) => rs);
  return { groups, order, sel: order.find((r) => r.id === state.waitingSel) ?? order[0] };
}

function selectWaiting(r: WaitingRow) {
  state.waitingSel = r.id;
  if (r.issue) markOpened(r.id);
  render();
  focusSelectedRow();
}

async function markWaitingDone(r: WaitingRow, b: Brief) {
  const { order } = waitingCtx(b), at = order.findIndex((x) => x.id === r.id);
  state.waitingSel = (order[at + 1] ?? order[at - 1])?.id ?? null;
  await completeIssue(r.issue!);
  focusSelectedRow();
}

function waitingKey(e: KeyboardEvent, b: Brief): boolean {
  const { order, sel } = waitingCtx(b);
  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
    if (!sel?.issue || isSubOpen()) return false;
    e.preventDefault();
    void markWaitingDone(sel, b);
    return true;
  }
  if (e.metaKey || e.ctrlKey || e.altKey) return false;
  const by = ["j", "ArrowDown"].includes(e.key) ? 1 : ["k", "ArrowUp"].includes(e.key) ? -1 : 0;
  if (!by) return stageKey(e);
  e.preventDefault();
  if (sel) selectWaiting(order[Math.max(0, Math.min(order.length - 1, order.indexOf(sel) + by))]);
  return true;
}

function waitingRow(r: WaitingRow, on: boolean): HTMLElement {
  const days = waitedDays(r), today = localToday();
  const bits: Child[] = [
    state.waitingByPerson ? "" : r.person ?? "Nobody named",
    r.ref,
    days === null ? "" : h("span", { class: days >= 2 ? "soon" : "" }, days ? plural(days, "day") : "under a day"),
    !r.due ? "" : r.due > today ? `follow up ${dateText(r.due)}`
      : h("span", { class: "soon" }, r.due === today ? "follow up today" : `follow-up was ${dateText(r.due)}`),
  ].filter((x) => x !== "");
  return h("button", { class: `tl-item td-row${on ? " sel" : ""}`, "aria-current": String(on), "data-focus": `td-row-${r.id}`, onclick: () => selectWaiting(r) },
    taskAvatar(r.client, r.category, "sm"),
    h("span", { class: "tl-body" }, h("span", { class: "tl-title" }, r.title),
      h("span", { class: "tl-meta" }, ...bits.flatMap((x, n) => (n ? [" · ", x] : [x])))));
}

function waitingStage(r: WaitingRow, b: Brief): HTMLElement {
  const i = r.issue, days = waitedDays(r);
  const from = r.since && isoDay(new Date(r.since));
  const since = from ? ` since ${from === localToday() ? "today" : dateText(from)}${days ? ` (${plural(days, "day")})` : ""}` : "";
  return (i && subStage(i)) || h("article", { class: "td-st", "aria-label": r.ref },
    i ? stageTop(i, "") : h("div", { class: "td-top" }, link(r.ref, r.url, "ident"),
      h("button", { class: "td-open", "data-focus": `open-${r.id}`, onclick: () => openUrl(r.url) }, `Open in ${r.on}`, h("kbd", {}, "o"))),
    i ? titleField(i, "h2") : h("h2", {}, r.title),
    h("p", { class: "td-why" }, r.person ? `Waiting on ${r.person}${since}.` : `Waiting${since}. To name the person, start the title with "Waiting on Sam:".`),
    draftBox(r.nudge, "A nudge to send"),
    h("div", { class: "td-acts" },
      actButton("Copy nudge", "n", "copy", () => void copyNudge(r.nudge), true),
      i ? actButton("Mark done", "⌘↵", "done", () => void markWaitingDone(r, b)) : ""),
    ...(i ? stageBody(i, state.today.some((t) => t.issue_id === i.id)) : []));
}

/** The work that waits on another person: a view of Today, in place of the day's list. */
function waitingView(b: Brief): HTMLElement {
  const { groups, sel } = waitingCtx(b);
  if (!sel) {
    return h("div", { class: "td-empty" }, h("div", { class: "td-clear" }, h("h2", {}, "Nothing waits on another person."),
      h("p", {}, `Your issues in ${b.waiting_state}, the issues that you delegate${tabShown("pulls") ? " and your pull requests that wait on a review" : ""} show here.`)));
  }
  state.waitingSel = sel.id;
  return h("div", { class: "td-cols" },
    h("div", { class: "td-q" }, h("div", { class: "td-qp", "aria-label": "Waiting" }, ...groups.map(([person, rows]) =>
      h("section", { class: "ll-group" },
        state.waitingByPerson ? h("h2", {}, h("span", { class: "ll-name" }, person ?? "Nobody named"), headSummary([String(rows.length)]),
          h("span", { class: "ll-rule", "aria-hidden": "true" })) : "",
        ...rows.map((r) => waitingRow(r, r === sel)))))),
    waitingStage(sel, b));
}

/** "Group: None | Person"; v does the same. */
function waitingGroupControl(): HTMLElement {
  const seg = (on: boolean, label: string) => h("button", { type: "button", class: `seg${state.waitingByPerson === on ? " on" : ""}`,
    "data-focus": `waiting-group-${on}`, "aria-pressed": String(state.waitingByPerson === on), "aria-keyshortcuts": "v", onclick: () => groupWaiting(on) }, label);
  return h("span", { class: "pr-group" }, h("span", { class: "pr-group-l", "aria-hidden": "true" }, "Group"),
    h("span", { class: "segmented", role: "group", "aria-label": "Group by" }, seg(false, "None"), seg(true, "Person")));
}

function todayView(): HTMLElement {
  ensureBrief();
  const b = state.brief;
  const day = b?.day ?? localToday();
  const sub = new Date(day + "T12:00:00").toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
  const plainHead = pageHead("Today", { sub });
  if (!b || !state.issuesLoaded) {
    return h("div", { class: "td" }, plainHead, state.briefError && !state.error
      ? h("div", { class: "banner error", role: "alert" }, `Couldn't load Today: ${state.briefError} `, tryAgain())
      : loading());
  }
  const head = pageHead("Today", { sub, label: "Today view",
    tabs: [...TODAY_SORTS.map(([id, label]) => ({ id, label, on: !state.waitingOpen && state.todaySort === id, select: () => setTodaySort(id) })),
      { id: "waiting", label: "Waiting", on: state.waitingOpen, count: waitingList(b).length || undefined, select: showWaiting }],
    right: state.waitingOpen ? waitingGroupControl() : "" });
  if (state.waitingOpen) return h("div", { class: "td" }, head, waitingView(b));
  const ctx = todayCtx(b);
  if (ctx.moment === "cover") {
    return h("div", { class: "td" }, plainHead, coverView(b, false));
  }
  if (nightOpen(b)) return h("div", { class: "td" }, plainHead, nightView(ctx));
  const rising = !!state.planRiseAt && Date.now() - state.planRiseAt < RISE_MS;
  const sun = sunState();
  const sky = ctx.moment === "wrapup" ? duskView(ctx)
    : rising ? coverView(b, true)
    : h("section", { class: `td-sky band${sun.night ? " night" : ""}`, style: sun.vars, "aria-label": "Now and next" },
        ...skyLayers(), bandText(b, sun.x < 50));
  const go = (i: Issue) => {
    if (ctx.off.includes(i)) state.todayOffOpen = true;
    if (ctx.list.includes(i) || ctx.off.includes(i)) selectToday(i.id); else openUrl(i.url);
  };
  const note = b.note ?? (b.plan ? { made_at: b.plan.made_at, headline: b.plan.headline, summary: b.plan.summary } : null);
  const noteBlock = ctx.moment === "wrapup" ? "" : h("section", { class: "td-note", "aria-label": `${agentName()}'s note` },
    h("p", {}, h("span", { class: "lead" }, ...claudeText(note?.headline || dayHeadline(b), go), " "), ...(note?.summary ? claudeText(note.summary, go) : [])),
    b.note ? claudeBy(b.note.made_at, b.note_run, "Redo", (btn) => void renote(btn))
      : claudeBy(b.plan?.made_at ?? null, b.plan_run, b.plan ? "Re-plan" : `Ask ${agentName()} to plan`, (btn) => void replan(btn)));
  const empty = !ctx.list.length && !ctx.off.length && !b.completed_today.length;
  return h("div", { class: "td" }, head, sky, ...(rising ? [] : daysOffLines(b, "td-btn")), noteBlock,
    empty
      ? h("div", { class: "td-empty" }, h("div", { class: "td-clear" },
          ...(ctx.moment === "wrapup"
            ? [h("h2", {}, "Nothing to wrap up."), h("p", {}, b.next_agenda?.length ? `${dayName(b.next_day)} starts with ${clock(b.next_agenda[0].start)} ${b.next_agenda[0].title}.` : `${dayName(b.next_day)} starts clear.`)]
            : [h("h2", {}, "Nothing on Today."), h("p", {}, `Star an issue in ${currentSides().client_side ? "Client or Internal" : "Internal"} to put it here, or press `, h("kbd", {}, "c"), " to capture one."),
                h("div", { class: "td-acts" }, tabShown("client") && h("button", { class: "td-btn", onclick: () => goTab("client") }, "Open Client"),
                  h("button", { class: "td-btn", onclick: () => goTab("internal") }, "Open Internal"))])))
      : h("div", { class: "td-cols" }, todayQueue(ctx), todayStage(ctx)));
}

/** The reading pane for one issue (Today, Client, Internal and Calendar): its ID, client or project and
 *  slips, the title, one row with issueFields, then Block time (on Today) or Add to Today, and ⋯;
 *  below, the description, sub-issues and comments. */
function issuePane(root: Issue): HTMLElement {
  const { issue: i, back } = paneView(root);
  const t = state.today.find((x) => x.issue_id === i.id);
  const mine = state.issues.some((x) => x.id === i.id);       // Today holds your open issues only
  loadDetail(i.id);
  const more = h("details", { class: "drop-menu pane-menu", ontoggle: (e: Event) => makeRoom(e.currentTarget as HTMLDetailsElement) },
    h("summary", { class: "ghost-btn small-btn icon-more", title: "More", "aria-label": "More actions", "data-focus": `more-${i.id}` }, "⋯"),
    h("div", { class: "menu" },
      link("Open in Linear ↗", i.url, "menu-link"),
      ...startItems(i, state.meta),
      t ? h("button", { type: "button", ...explained("removeToday"), onclick: () => void toggleToday(i.id) }, "Remove from Today") : "",
      h("button", { type: "button", class: "menu-danger", ...explained("delete"), onclick: (e: Event) => {
        (e.currentTarget as HTMLElement).closest("details")?.removeAttribute("open");
        confirmDelete(i);
      } }, "Delete…")));
  return h("section", { class: "tl-pane", "aria-label": i.identifier },
    back ? backLine(back) : "",
    h("div", { class: "td-top tl-meta" }, link(`${i.identifier} ↗`, i.url, "ident"),
      [i.client ?? i.project].filter(Boolean).map((x) => ` · ${x}`).join(""),
      state.slips?.slips[i.id] ? " · " : "", slipTag(state.slips?.slips[i.id]), blockerTag(i),
      issueExplainMenu(i),
      h("button", { type: "button", class: "td-open", "data-pane": "linear", ...explained("open"), onclick: () => openUrl(i.url) }, "Open in Linear", h("kbd", {}, "o"))),
    titleField(i, "h3"),
    h("div", { class: "tl-pane-acts" },
      isOpen(i) ? h("button", { type: "button", class: "primary td-btn small-btn", ...explained("done"), onclick: () => void completeIssue(i) },
        "Mark done", h("kbd", {}, "⌘↵")) : "",
      t ? blockControls(t, todayBrief() ? planPick(todayBrief()!, i)?.minutes ?? null : null) : mine ? h("button", { type: "button", class: "ghost small-btn", ...explained("addToday"), title: "Star it for Today (then you can block time for it)",
        onclick: () => void toggleToday(i.id) }, "☆ Add to Today") : "",
      h("span", { class: "tl-actions" }, more, startPopover(i))),
    h("div", { class: "tl-fields" }, ...issueFields(i)),
    detailBody(i.id),
  );
}

async function showSummary(client: string) {
  try {
    const { text } = await api.clientSummary(client);
    api.count("weekly_summary");
    const area = h("textarea", { class: "summary-text", rows: 16, value: text, "aria-label": "Summary draft" });
    const copy = h("button", {
      class: "primary",
      onclick: async () => {
        try {
          await navigator.clipboard.writeText(area.value);
          copy.textContent = "Copied";
          api.count("copy_weekly_summary");
        } catch {
          area.select();
          copy.textContent = "Press ⌘C";
        }
      },
    }, "Copy");
    modal(`${client}: weekly summary (draft)`, h("div", {},
      h("p", { class: "muted small" }, "Edit it, copy it, and send it yourself. Nothing is sent from here."), area), [copy]);
  } catch (e) {
    fail(e);
  }
}

function saveDisplay(section: DisplaySection) {
  savePref(displayKey(section), JSON.stringify(state.display[section]));
}

function saveDisplayDefault(section: DisplaySection) {
  savePref(displayDefaultKey(section), JSON.stringify(state.displayDefault[section]));
}

function activeDisplaySection(): DisplaySection {
  return state.tab === "internal" && state.pickedProject ? "project" : state.tab === "client" ? "client" : "internal";
}

function sectionLabel(section: DisplaySection): string {
  return section === "project" ? "projects" : section === "client" ? "Client" : "Internal";
}

function displayIcon(paths: string[], size = 14): SVGElement {
  return svg("svg", {
    viewBox: "0 0 16 16", width: size, height: size, fill: "none", stroke: "currentColor",
    "stroke-width": 1.6, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
  }, ...paths.map((d) => svg("path", { d })));
}

function switchControl(checked: boolean, label: string, focusKey: string, onToggle: (next: boolean) => void): HTMLElement {
  return h("button", {
    type: "button", role: "switch", class: "ds-switch", "aria-checked": String(checked), "aria-label": label,
    "data-focus": focusKey,
    onclick: () => { onToggle(!checked); },
  });
}

function renderDisplayPopover(section: DisplaySection, hasMilestones: boolean, backlogCount: number): HTMLElement {
  const cfg = state.display[section];
  const def = state.displayDefault[section];
  const clientSide = currentSides().client_side;
  const gOpts = groupOptionsFor(section, hasMilestones, clientSide);
  const primary = resolveGroup(cfg.group, section, hasMilestones, clientSide);
  const sub = resolveSubGroup(cfg.subGroup, primary, section, hasMilestones, clientSide);
  const subOpts = gOpts.filter((o) => o.id === "none" || o.id !== primary);
  const customized = !displayEquals(cfg, def);

  const mutate = (fn: () => void) => { fn(); api.count("display_options"); saveDisplay(section); render(); };

  return h("div", { class: "ds-pop", role: "dialog", "aria-label": "Display options" },
    h("div", { class: "ds-pop-sec" },
      h("div", { class: "ds-row" },
        h("span", { class: "ds-row-label" }, "Grouping"),
        h("select", {
          class: "set-select", "aria-label": "Grouping", "data-focus": "ds-group", onkeydown: noTypeAhead,
          onchange: (e: Event) => mutate(() => {
            cfg.group = (e.target as HTMLSelectElement).value as GroupBy;
            if (cfg.group === "none" || cfg.subGroup === cfg.group) cfg.subGroup = "none";
          }),
        }, ...gOpts.map((o) => h("option", { value: o.id, selected: primary === o.id }, o.label)))),
      h("div", { class: "ds-row" },
        h("span", { class: "ds-row-label" }, "Sub-grouping"),
        h("select", {
          class: "set-select", "aria-label": "Sub-grouping", disabled: primary === "none", "data-focus": "ds-subgroup", onkeydown: noTypeAhead,
          onchange: (e: Event) => mutate(() => { cfg.subGroup = (e.target as HTMLSelectElement).value as GroupBy; }),
        }, ...subOpts.map((o) => h("option", { value: o.id, selected: sub === o.id }, o.label)))),
      h("div", { class: "ds-row" },
        h("span", { class: "ds-row-label" }, "Ordering"),
        h("div", { class: "ds-row-ctrl" },
          h("button", {
            type: "button", class: "ds-dir-btn", "data-dir": cfg.sortDir, "data-focus": "ds-dir",
            title: sortDirTooltip(cfg.sort, cfg.sortDir), "aria-label": sortDirTooltip(cfg.sort, cfg.sortDir),
            onclick: () => mutate(() => { cfg.sortDir = cfg.sortDir === "asc" ? "desc" : "asc"; }),
          }, displayIcon(["M8 12.5v-9", "M4.5 7 8 3.5 11.5 7"], 13)),
          h("select", {
            class: "set-select", "aria-label": "Ordering", "data-focus": "ds-sort", onkeydown: noTypeAhead,
            onchange: (e: Event) => mutate(() => { cfg.sort = (e.target as HTMLSelectElement).value as SortBy; cfg.sortDir = "asc"; }),
          }, ...SORT_OPTIONS.map((o) => h("option", { value: o.id, selected: cfg.sort === o.id }, o.label)))))),
    h("div", { class: "ds-pop-sec" },
      h("div", { class: "ds-row" },
        h("span", { class: "ds-row-label" }, `Show backlog${backlogCount ? ` (${backlogCount})` : ""}`),
        switchControl(cfg.showBacklog, "Show backlog", "ds-backlog", (v) => mutate(() => { cfg.showBacklog = v; }))),
      h("div", { class: "ds-row" },
        h("span", { class: "ds-row-label" }, "Sub-issues"),
        h("div", { class: "segmented", role: "group", "aria-label": "Sub-issues" },
          ...([["nested", "Nested"], ["flat", "Flat"], ["hidden", "Hide"]] as [SubIssuesMode, string][]).map(([v, lab]) =>
            h("button", {
              type: "button", class: `seg${cfg.subIssues === v ? " on" : ""}`, "aria-pressed": String(cfg.subIssues === v), "data-focus": `ds-sub-${v}`,
              onclick: () => mutate(() => { cfg.subIssues = v; }),
            }, lab)))),
      h("div", { class: "ds-row" },
        h("span", { class: "ds-row-label" }, "Show empty groups"),
        switchControl(cfg.showEmpty, "Show empty groups", "ds-empty", (v) => mutate(() => { cfg.showEmpty = v; }))),
      h("div", { class: "ds-row" },
        h("span", { class: "ds-row-label" }, "Compact rows"),
        switchControl(cfg.compact, "Compact rows", "ds-compact", (v) => mutate(() => { cfg.compact = v; })))),
    h("div", { class: "ds-pop-sec" },
      h("div", { class: "ds-pop-head" }, "Display properties"),
      h("div", { class: "ds-props", role: "group", "aria-label": "Display properties" },
        ...DISPLAY_PROPS.map((p) => h("button", {
          type: "button", class: "ds-prop", "aria-pressed": String(cfg.props[p.id]), "data-focus": `ds-prop-${p.id}`,
          onclick: () => mutate(() => { cfg.props[p.id] = !cfg.props[p.id]; }),
        }, p.label)))),
    h("div", { class: "ds-pop-foot" },
      h("button", {
        type: "button", class: "link-btn quiet", disabled: !customized, "data-focus": "ds-reset",
        onclick: () => {
          const prev = cloneDisplay(cfg);
          state.display[section] = cloneDisplay(def);
          api.count("display_options");
          saveDisplay(section);
          render();
          offerUndo("Display reset to default", "display restored", async () => {
            state.display[section] = prev;
            saveDisplay(section);
          });
        },
      }, "Reset"),
      h("button", {
        type: "button", class: "link-btn", disabled: !customized, "data-focus": "ds-save-default",
        onclick: () => {
          const prev = cloneDisplay(def);
          state.displayDefault[section] = cloneDisplay(cfg);
          api.count("display_options");
          saveDisplayDefault(section);
          render();
          offerUndo(`Saved as default for ${sectionLabel(section)}`, "previous default restored", async () => {
            state.displayDefault[section] = prev;
            saveDisplayDefault(section);
          });
        },
      }, "Save as default")));
}

function displayTriggerWithFilter(section: DisplaySection, hasMilestones: boolean, backlogCount: number, filter: HTMLElement): DocumentFragment {
  const cfg = state.display[section];
  const def = state.displayDefault[section];
  const customized = !displayEquals(cfg, def);
  const sum = displaySummary(cfg, def);
  const anchor = h("span", { class: "ds-anchor" },
    h("button", {
      type: "button", class: "ds-trigger", "aria-expanded": String(state.displayOpen), "aria-haspopup": "dialog",
      "data-focus": "ds-trigger", title: "Display and sort options (g)",
      onclick: () => { state.displayOpen = !state.displayOpen; render(); },
    },
      displayIcon(["M2.5 4.5h11", "M2.5 8h11", "M2.5 11.5h11", "M5.5 3v3", "M10.5 6.5v3", "M7 10v3"], 14),
      h("span", {}, "Display"),
      sum ? h("span", { class: "ds-sum" }, `· ${sum}`) : "",
      customized ? h("span", { class: "ds-dot", title: "Customized from default" }) : "",
      h("kbd", {}, "g")),
    state.displayOpen ? renderDisplayPopover(section, hasMilestones, backlogCount) : "");
  const frag = document.createDocumentFragment();
  frag.append(anchor, filter);
  return frag;
}

function buildRows(list: Issue[], cmp: (a: Issue, b: Issue) => number, subMode: SubIssuesMode): { item: Issue; depth: number; under: number }[] {
  if (subMode === "hidden") return list.filter((i) => !i.parent).sort(cmp).map((item) => ({ item, depth: 0, under: 0 }));
  if (subMode === "flat") return [...list].sort(cmp).map((item) => ({ item, depth: 0, under: 0 }));
  const { top, kids } = forest(list);
  return flatten(top, kids, cmp, state.folded);
}

function bucketHeading(group: GroupBy, b: GroupBucket, inBacklog: number): HTMLElement {
  if (group === "milestone") return milestoneHead(b.milestone ?? null, b.items, inBacklog);
  let lead: Node | "" = "";
  if (group === "status" && b.state) lead = h("span", { class: `sdot ll-dot ${statusClass(b.state)}` });
  else if (group === "priority" && b.priority !== undefined) {
    const dot = PRIORITY_GROUPS.find((p) => p.value === b.priority)?.dot ?? "p0";
    lead = h("span", { class: `ds-prio-dot ${dot}` });
  } else if (group === "client") {
    lead = groupMark(b.client ? { kind: "client", name: b.client } : null);
  } else if (group === "project") {
    lead = groupMark(b.project ? { kind: "project", name: b.project } : null);
  } else if (group === "due") {
    const cls = b.dueBucket === "Late" ? "late" : b.dueBucket === "Due today" ? "today" : b.dueBucket === "This week" ? "week" : "";
    lead = h("span", { class: `ds-due-lead ${cls}` },
      displayIcon(["M2.5 4h11v9.5h-11z", "M2.5 7h11", "M5.5 2.5v2.5", "M10.5 2.5v2.5"], 14));
  }
  const action = group === "client" && b.client
    ? h("button", { class: "link-btn group-action", onclick: () => void showSummary(b.client!) }, "Weekly summary")
    : "";
  return groupHead(b.label, lead, b.items, action);
}

function subGroupHead(subGroup: GroupBy, sb: GroupBucket): HTMLElement {
  let lead: Node | "" = "";
  if (subGroup === "status" && sb.state) lead = h("span", { class: `sdot ${statusClass(sb.state)}` });
  else if (subGroup === "priority" && sb.priority !== undefined) {
    const dot = PRIORITY_GROUPS.find((p) => p.value === sb.priority)?.dot ?? "p0";
    lead = h("span", { class: `ds-prio-dot ${dot}`, style: "margin:0" });
  } else if (subGroup === "milestone") {
    lead = diamond(milestoneKind(sb.milestone ?? null), 12);
  }
  return h("div", { class: "ll-subhead" },
    lead, h("span", {}, sb.label), h("span", { class: "ll-subcount" }, String(sb.items.length)),
    h("span", { class: "ll-subrule", "aria-hidden": "true" }));
}

function configuredListView(section: DisplaySection, kind: "client" | "internal", projectName?: string): HTMLElement {
  if (!state.issuesLoaded) return loading();
  const cfg = state.display[section];
  const client = kind === "client" ? state.pickedClient : null;
  const inView = (i: Issue) => (projectName ? i.project === projectName : i.list === kind && (!client || i.client === client)) && matches(i);
  const allMatching = state.issues.filter((i) => inView(i) && isOpen(i));
  const order: Issue[] = [];
  const done = state.doneThisWeek.filter((i) => inView(i) && !(i.parent && cfg.subIssues === "hidden"));
  const page = (open: HTMLElement[]) => listWithPane(kind, done.length ? [...open, doneWeekFold(kind, done, cfg)] : open,
    state.doneWeekOpen ? [...order, ...done] : order, cfg);
  const noneOpen = (text: HTMLElement) => (done.length ? page([text]) : text);
  if (!allMatching.length) {
    return noneOpen(h("div", { class: "empty" }, h("p", {}, state.filter ? "No open issues match the filter." : "No open issues.")));
  }
  const backlogCount = allMatching.filter((i) => i.state.type === "backlog").length;
  const shown = allMatching.filter((i) => cfg.showBacklog || i.state.type !== "backlog");
  const milestones = projectName ? milestonesOf(projectName) : [];
  const clientSide = currentSides().client_side;
  const group = resolveGroup(cfg.group, section, milestones.length > 0, clientSide);
  const subGroup = resolveSubGroup(cfg.subGroup, group, section, milestones.length > 0, clientSide);
  // With one client, a group for each client is only its name again, so the list starts at the sub-groups.
  const [primary, sub]: [GroupBy, GroupBy] = client && group === "client" ? [subGroup, "none"] : [group, client && subGroup === "client" ? "none" : subGroup];

  if (!shown.length && !(primary === "milestone" && cfg.showEmpty && !state.filter)) {
    return noneOpen(h("div", { class: "empty" },
      h("p", {}, "No open issues outside Backlog."),
      backlogCount > 0 ? h("button", {
        type: "button", class: "ghost small-btn",
        onclick: () => { cfg.showBacklog = true; api.count("display_options"); saveDisplay(section); render(); },
      }, `Show backlog (${backlogCount})`) : ""));
  }

  const states = statusOrder(allMatching);
  const rankMap = new Map(states.map((s, idx) => [s.id, idx]));
  const cmp = (a: Issue, b: Issue) => compareIssues(a, b, {
    sort: cfg.sort,
    dir: cfg.sortDir,
    stateRank: (s) => rankMap.get(s.id) ?? 99,
    slips: state.slips?.slips,
  });

  const groupCtx = {
    today: localToday(),
    states,
    milestones,
    showBacklog: cfg.showBacklog,
    showEmpty: cfg.showEmpty,
    filtered: !!state.filter,
  };
  const buckets = groupIssues(shown, primary, groupCtx);

  const renderRows = (list: Issue[]): HTMLElement[] => {
    const rows = buildRows(list, cmp, cfg.subIssues);
    order.push(...rows.map((r) => r.item));
    return rows.map((r) => {
      const row = listItem(kind, r.item, null, r.depth, true, false, cfg);
      if (r.under) { row.classList.add("has-fold"); row.append(foldButton(r.item, r.under)); }
      return row;
    });
  };

  const sections = buckets.map((b) => {
    if (primary === "none") {
      return h("section", { class: "ll-group" }, ...renderRows(b.items));
    }
    const isQuietMilestone = primary === "milestone" && b.items.length === 0;
    const isEmptyOther = primary !== "milestone" && b.items.length === 0;
    const inBacklog = primary === "milestone" && b.milestone
      ? allMatching.filter((i) => i.milestone === b.milestone!.name && i.state.type === "backlog").length : 0;
    const cls = `ll-group${primary === "milestone" ? " ms-group" : ""}${primary === "status" && b.state ? ` st-group st-${b.state.type}` : ""}${isQuietMilestone ? " ms-quiet" : ""}${isEmptyOther ? " ds-empty-group" : ""}`;
    const children: (Node | string)[] = [bucketHeading(primary, b, inBacklog)];
    if (b.items.length > 0) {
      if (sub !== "none") {
        const subBuckets = groupIssues(b.items, sub, { ...groupCtx, showEmpty: false });
        for (const sb of subBuckets) {
          children.push(h("div", { class: "ll-subgroup" }, subGroupHead(sub, sb), ...renderRows(sb.items)));
        }
      } else {
        children.push(...renderRows(b.items));
      }
    }
    return h("section", { class: cls }, ...children);
  });

  return page(sections);
}

/** Your issues completed this week (Monday to Sunday), folded under the open ones. No count of open issues has them. */
function doneWeekFold(kind: "client" | "internal", done: Issue[], cfg: DisplayConfig): HTMLElement {
  const quiet = { ...cfg, props: { ...cfg.props, priority: false, pushed: false } };
  return h("details", { class: "td-fold done", open: state.doneWeekOpen,
    ontoggle: (e: Event) => { const open = (e.currentTarget as HTMLDetailsElement).open; if (open !== state.doneWeekOpen) { state.doneWeekOpen = open; render(); } } },
    h("summary", { "data-focus": "done-week" }, h("span", { class: "ok" }, checkIcon()), h("span", { class: "n" }, `${done.length} done this week`)),
    ...(state.doneWeekOpen ? done.map((i) => listItem(kind, i, null, 0, false, false, quiet)) : []));
}

// ---- one project, from the sidebar ----------------------------------------------------------------
function quickGroupTabs(section: DisplaySection, hasMilestones: boolean): { id: string; label: string; on: boolean; select: () => void }[] {
  const cfg = state.display[section];
  const clientSide = currentSides().client_side;
  const primary = resolveGroup(cfg.group, section, hasMilestones, clientSide);
  const firstId: GroupBy = section === "project" ? (hasMilestones ? "milestone" : "status")
    : section === "client" ? "client" : "project";
  const firstLabel = firstId === "milestone" ? "By milestone" : firstId === "client" ? (state.pickedClient ? "List" : "By client")
    : firstId === "project" ? "By project" : "By status";
  const setGroup = (g: GroupBy) => () => {
    cfg.group = g;
    api.count(`group_${g}`);
    if (cfg.group === "none" || cfg.subGroup === cfg.group) cfg.subGroup = "none";
    saveDisplay(section);
    render();
  };
  const tabs: { id: string; label: string; on: boolean; select: () => void }[] = [
    { id: firstId, label: firstLabel, on: primary === firstId, select: setGroup(firstId) },
  ];
  if (firstId !== "status") {
    tabs.push({ id: "status", label: "By status", on: primary === "status", select: setGroup("status") });
  }
  if (!tabs.some((t) => t.id === primary)) {
    const label = primary === "none" ? "Flat list"
      : `By ${(groupOptionsFor(section, hasMilestones, clientSide).find((o) => o.id === primary)?.label ?? primary).toLowerCase()}`;
    tabs.push({ id: primary, label, on: true, select: setGroup(primary) });
  }
  return tabs;
}

/** A project's header: quick grouping tabs + Display popover button + Filter. */
function projectHead(name: string, filter: HTMLElement): HTMLElement {
  const issues = state.issues.filter((i) => i.project === name && isOpen(i));
  const client = issues.filter((i) => i.list === "client").length;
  const backlog = issues.filter((i) => i.state.type === "backlog" && matches(i)).length;
  const hasMilestones = milestonesOf(name).length > 0;
  return pageHead(name, {
    sub: state.issuesLoaded ? `${issues.length} open${client ? ` · ${client} client, ${issues.length - client} internal` : ""}` : "",
    label: "Group by",
    tabs: quickGroupTabs("project", hasMilestones),
    right: displayTriggerWithFilter("project", hasMilestones, backlog, filter),
  });
}

// ---- one client, from the sidebar -----------------------------------------------------------------
const clientFacts = new Map<string, { dates?: ClientDates; hours?: number }>();      // by client; kept while they are read again

/** Read the client's dates, and its hours this month when Hours is on. */
async function loadClientFacts(client: string) {
  const save = (more: { dates?: ClientDates; hours?: number }) => {
    clientFacts.set(client, { ...clientFacts.get(client), ...more });
    if (state.pickedClient === client) render({ ifChanged: true });
  };
  const today = localToday();
  await Promise.all([
    api.clientDates(client).then((dates) => save({ dates }), fail),
    currentSides().hours ? api.hours(`${today.slice(0, 8)}01`, today).then((r) =>
      save({ hours: r.error ? undefined : r.rows.reduce((n, row) => n + (row.client === client ? row.hours : 0), 0) }), fail) : null,
  ]);
}

/** "today 10:00 AM", "Tue 10:00 AM", "Dec 18". */
const meetingDay = (m: ClientMeeting) => `${m.day === localToday() ? "today" : m.day > localToday() ? dayName(m.day) : shortDay(m.day)}${m.start ? ` ${clock(m.start)}` : ""}`;

/** The header of the client that the sidebar picked: its counts, then what TodoHub knows about it. A part with no data is left out. */
function clientHead(client: string, filter: HTMLElement): HTMLElement {
  const issues = state.issues.filter((i) => i.list === "client" && i.client === client && isOpen(i));
  const backlog = issues.filter((i) => i.state.type === "backlog" && matches(i)).length;
  const today = localToday(), sunday = addDays(monday(today), 6);
  const late = issues.filter((i) => i.due_date && i.due_date < today).length;
  const week = issues.filter((i) => i.due_date && i.due_date >= today && i.due_date <= sunday).length;
  const { dates, hours } = clientFacts.get(client) ?? {};
  const soon = sidebarClients().find((c) => c.name === client)?.meeting;      // from today's agenda, also with no prep card
  const pulls = currentSides().dev_tools ? clientPulls(client).length : 0;
  const fact = (name: string, value: Child) => h("span", {}, `${name} `, value);
  const head = pageHead(client, {
    sub: state.issuesLoaded ? `${issues.length} open` : "",
    label: "Group by",
    tabs: quickGroupTabs("client", false),
    right: displayTriggerWithFilter("client", false, backlog, filter),
  });
  head.querySelector(".page-sub")?.append(...(late ? [" · ", h("span", { class: "late" }, `${late} late`)] : []), week ? ` · ${week} due this week` : "");
  head.firstElementChild!.after(h("div", { class: "client-facts" },
    dates?.next_meeting ? fact("Next meeting", link(`${meetingDay(dates.next_meeting)} ↗`, dates.next_meeting.url)) : soon ? fact("Next meeting", `today ${soon}`) : "",
    dates?.last_meeting ? fact("Last meeting", link(`${meetingDay(dates.last_meeting)} ↗`, dates.last_meeting.url)) : "",
    dates?.notes ? h("span", {}, link("Call notes ↗", dates.notes.url), `, read ${shortDay(dates.notes.day)}`) : "",
    dates?.deal ? h("span", { title: dates.deal.title }, "Deal closes ", link(`${shortDay(dates.deal.day)} ↗`, dates.deal.url)) : "",
    dates?.renewal ? fact("Renewal", dates.renewal.replace(/\.$/, "").replace(/\d{4}-\d\d-\d\d/g, (day) => shortDay(day))) : "",
    pulls ? h("button", { type: "button", class: "link-btn", onclick: () => showClientPulls(client) }, plural(pulls, "pull request")) : "",
    hours ? fact("This month", `${tenths(hours)} h`) : "",
    h("button", { type: "button", class: "link-btn", onclick: () => void showSummary(client) }, "Weekly summary")));
  return head;
}

// ---- milestones -----------------------------------------------------------------------------
type MilestoneKind = "done" | "late" | "next" | "open" | "none";

/** The project's milestones in Linear's order; Linear sends them for the projects of your open issues. */
function milestonesOf(project: string | null): Milestone[] {
  return (project && state.meta?.milestones[project]) || [];
}

function milestoneKind(m: Milestone | null): MilestoneKind {
  return !m ? "none" : m.done ? "done" : milestoneDue(m) === "late" ? "late" : m.next ? "next" : "open";
}

/** "late" once the target date is past, "soon" when it is 3 days away or closer; "" when done or undated. */
function milestoneDue(m: Milestone): "late" | "soon" | "" {
  if (m.done || !m.target_date) return "";
  const d = daysBetween(localToday(), m.target_date);
  return d < 0 ? "late" : d <= 3 ? "soon" : "";
}

const DIAMOND = "M8 1.6 14.4 8 8 14.4 1.6 8z";

/** Linear's milestone mark: filled with a tick when done, tinted when next, dashed for No milestone. */
function diamond(kind: MilestoneKind, px: number): HTMLElement {
  const line = { stroke: "currentColor", "stroke-width": 1.6, "stroke-linejoin": "round" };
  return h("span", { class: `ms-dia ms-${kind}` }, svg("svg", { viewBox: "0 0 16 16", width: px, height: px, "aria-hidden": "true" },
    kind === "done"
      ? svg("path", { d: DIAMOND, fill: "currentColor" })
      : svg("path", { d: DIAMOND, fill: "currentColor", "fill-opacity": kind === "next" ? 0.18 : 0, ...line,
        ...(kind === "none" ? { "stroke-dasharray": "2.2 2" } : {}) }),
    kind === "done" ? svg("path", { d: "M5.4 8.1 7.2 9.9 10.7 6.3", fill: "none", ...line, style: "stroke: var(--surface)", "stroke-linecap": "round" }) : ""));
}

/** "Dec 15"; red with how late once past, amber with the days left when soon (see milestoneDue). */
function milestoneDate(m: Milestone): Node | string {
  if (!m.target_date) return "";
  const day = shortDay(m.target_date);
  const due = milestoneDue(m);
  if (!due) return day;
  const d = daysBetween(localToday(), m.target_date);
  return h("span", { class: due }, d < 0 ? `${day}, ${-d} day${d === -1 ? "" : "s"} late`
    : d === 0 ? `${day}, today` : `${day}, in ${d} day${d === 1 ? "" : "s"}`);
}

/** A milestone's heading: the diamond, the name (and Next), the date and counts, then the rule
 *  to its progress from Linear (or Done). ``inBacklog``: your issues in it that Show backlog would add. */
function milestoneHead(m: Milestone | null, list: Issue[], inBacklog: number): HTMLElement {
  const sum = headSummary([m ? milestoneDate(m) : "", m && !m.done && !list.length ? (inBacklog ? `${inBacklog} in backlog` : "none of yours") : "",
    ...(list.length ? issueCounts(list) : [])]);
  sum.title = sum.textContent ?? "";        // a quiet line cuts it short
  return h("h2", {}, h("span", { class: "ms-lead" }, diamond(milestoneKind(m), list.length ? 16 : 13)),
    h("span", { class: "ll-name", title: m?.name ?? "" }, m?.name ?? "No milestone"),
    m?.next ? h("span", { class: "ms-next-chip", title: "The first milestone that is not done" }, "Next") : "",
    sum, h("span", { class: "ll-rule", "aria-hidden": "true" }),
    !m ? "" : m.done ? h("span", { class: "group-action ms-done-word" }, "Done")
      : h("span", { class: "group-action td-share ms-share", title: `${m.progress}% done in Linear: everyone's issues, started ones in part` },
        `${m.progress}%`, h("span", { class: "td-meter", "aria-hidden": "true" }, h("i", { style: `width: ${m.progress}%` }))));
}

/** The project's milestones that are not done, then No milestone. A done one is listed only as the value. */
function milestoneSelect(project: string | null, value: string | null, onChange: (v: string | null) => void, focusKey: string) {
  const listed = milestonesOf(project).filter((m) => !m.done || m.name === value);
  const extra = value && !listed.some((m) => m.name === value) ? value : null;
  const title = (v: string | null) => v ? `Milestone: ${v}` : "Milestone";
  // "No milestone" stays quiet until hover or focus, like an empty client or project.
  return h("select", {
    class: value ? "milestone" : "milestone quiet-empty", title: title(value), "data-focus": focusKey, onkeydown: noTypeAhead,
    onchange: (e: Event) => {
      const select = e.target as HTMLSelectElement;
      select.title = title(select.value || null);
      select.classList.toggle("quiet-empty", !select.value);
      onChange(select.value || null);
    },
  },
    extra ? h("option", { value: extra, selected: true }, extra) : "",
    ...listed.map((m) => h("option", { value: m.name, selected: m.name === value },
      [m.name, m.target_date ? shortDay(m.target_date) : "", m.next ? "next" : ""].filter(Boolean).join(" · "))),
    h("option", { value: "", selected: !value }, "No milestone"),
  );
}

// ---- by status ------------------------------------------------------------------------------
/** In progress first, then the not-started statuses in Linear's order, then backlog. */
const STATUS_RANK: Record<string, number> = { started: 0, unstarted: 1, backlog: 2 };

/** The statuses of ``items``: in progress, then not started in Linear's order, then backlog, then the
 *  rest (a status the team list doesn't have, from stale meta, still gets a place). */
function statusOrder(items: Issue[]): Issue["state"][] {
  const states = (state.meta?.states ?? []).filter((s) => s.type in STATUS_RANK);
  for (const i of items) if (!states.some((s) => s.id === i.state.id)) states.push(i.state);
  return states.map((s, n) => ({ s, n }))
    .sort((a, b) => (STATUS_RANK[a.s.type] ?? 3) - (STATUS_RANK[b.s.type] ?? 3) || a.n - b.n)
    .map((x) => x.s);
}

/** Client / Internal header: the title with its open count, quick grouping tabs (v switches),
 *  and the Display popover button + filter on the right. */
function listHead(kind: "client" | "internal", filter: HTMLElement): HTMLElement {
  const issues = state.issues.filter((i) => i.list === kind && isOpen(i));
  const backlog = issues.filter((i) => i.state.type === "backlog" && matches(i)).length;
  return pageHead(kind === "client" ? "Client" : "Internal", {
    sub: state.issuesLoaded ? `${issues.length} open` : "",
    label: "Group by",
    tabs: quickGroupTabs(kind, false),
    right: displayTriggerWithFilter(kind, false, backlog, filter),
  });
}

function matches(x: Candidate | Issue | Recap): boolean {
  if (!state.filter) return true;
  const q = state.filter.toLowerCase();
  const hay = "identifier" in x
    ? [x.identifier, x.title, x.client, x.project, x.milestone, ...(x.labels?.map((l) => l.name) ?? [])]
    : "meeting_id" in x ? [x.title, x.who]
    : [x.title, x.client_label, x.new_client_label, x.who, x.excerpt];
  return hay.some((s) => s?.toLowerCase().includes(q));
}

// ---- sidebar --------------------------------------------------------------------------------
const TAB_NAME: Record<Tab, string> = {
  inbox: "Inbox", today: "Today", client: "Client", internal: "Internal", calendar: "Calendar", pulls: "Pull requests",
  insights: "Insights", settings: "Settings",
};
const tabKey = (id: Tab) => `⌘${TAB_ORDER.indexOf(id) + 1}`;
const NAV_ICON: Record<Tab, string[]> = {
  inbox: ["M3 11.5 5.2 4.6A1.5 1.5 0 0 1 6.6 3.6h6.8a1.5 1.5 0 0 1 1.4 1L17 11.5V15a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 15z",
          "M3 11.5h4l1 2h4l1-2h4"],
  today: ["M10 6.4a3.6 3.6 0 1 0 0 7.2 3.6 3.6 0 0 0 0-7.2z",
          "M10 2.5v1.6M10 15.9v1.6M2.5 10h1.6M15.9 10h1.6M4.7 4.7l1.1 1.1M14.2 14.2l1.1 1.1M4.7 15.3l1.1-1.1M14.2 5.8l1.1-1.1"],
  client: ["M4.5 6.5h11A1.5 1.5 0 0 1 17 8v7a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 15V8a1.5 1.5 0 0 1 1.5-1.5z",
           "M7.5 6.5V5A1.5 1.5 0 0 1 9 3.5h2A1.5 1.5 0 0 1 12.5 5v1.5M3 11h14"],
  internal: ["M7 6 3 10l4 4M13 6l4 4-4 4M11.2 4.5 8.8 15.5"],
  calendar: ["M4.5 4.5h11A1.5 1.5 0 0 1 17 6v9.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 15.5V6a1.5 1.5 0 0 1 1.5-1.5z",
             "M3 8.5h14M7 2.75v3.5M13 2.75v3.5", "M6.5 11.5h1.5M9.25 11.5h1.5M12 11.5h1.5M6.5 14h1.5M9.25 14h1.5"],
  pulls: ["M3.7 4.8a1.8 1.8 0 1 0 3.6 0a1.8 1.8 0 1 0-3.6 0M3.7 15.2a1.8 1.8 0 1 0 3.6 0a1.8 1.8 0 1 0-3.6 0",
          "M12.7 15.2a1.8 1.8 0 1 0 3.6 0a1.8 1.8 0 1 0-3.6 0M5.5 6.6v6.8M14.5 13.4V8.3a2 2 0 0 0-2-2H9.2M10.8 4.6 9.1 6.3l1.7 1.7"],
  insights: ["M4.5 16.5v-5M8.5 16.5v-9M12.5 16.5v-6.5M16.5 16.5v-11"],
  settings: ["M15.33 7.99L17.42 8.34L17.42 11.66L15.33 12.01L15.19 12.35L16.42 14.07L14.07 16.42L12.35 15.19L12.01 15.33L11.66 17.42L8.34 17.42L7.99 15.33L7.65 15.19L5.93 16.42L3.58 14.07L4.81 12.35L4.67 12.01L2.58 11.66L2.58 8.34L4.67 7.99L4.81 7.65L3.58 5.93L5.93 3.58L7.65 4.81L7.99 4.67L8.34 2.58L11.66 2.58L12.01 4.67L12.35 4.81L14.07 3.58L16.42 5.93L15.19 7.65z",
             "M10 7.6a2.4 2.4 0 1 0 0 4.8 2.4 2.4 0 0 0 0-4.8z"],
};

function navIcon(tab: Tab): SVGElement {
  return svg("svg", { viewBox: "0 0 20 20", width: 18, height: 18, fill: "none", stroke: "currentColor",
    "stroke-width": 1.6, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" },
    ...NAV_ICON[tab].map((d) => svg("path", { d })));
}

/** Settings → You → Your work: Client off hides the Client tab (every issue is in Internal), Dev tools off hides
 *  Pull requests. */
function tabShown(id: Tab): boolean {
  return id === "client" ? currentSides().client_side : id === "pulls" ? currentSides().dev_tools : true;
}

/** Count the page that shows now, with the view that it opens on. */
function countPage() {
  api.count(`page_${state.tab}`);
  if (state.tab === "today") countTodaySort();
  else if (state.tab === "client" || state.tab === "internal")
    api.count(`group_${resolveGroup(state.display[state.tab].group, state.tab, false, currentSides().client_side)}`);
  else if (state.tab === "calendar") countCalendarView();
  else if (state.tab === "pulls") countPullsView();
  else if (state.tab === "insights") countInsightsView();
}

/** ``highlight``: issue identifiers to select, pulse once and scroll to ("Show ENG-123" in the digest and Pull requests). */
function goTab(id: Tab, highlight: string[] = []) {
  if (!tabShown(id)) return;
  const changed = state.tab !== id || !!state.pickedClient;
  // Leaving a client the sidebar picked drops that filter, so the next tab starts unfiltered.
  if (state.pickedClient) state.filter = "";
  state.pickedClient = null;
  state.pickedProject = null;
  state.displayOpen = false;
  forgetStart();
  state.tab = id;
  if (changed) state.waitingOpen = false;
  if (changed && id === "today") void loadWaiting();
  if (changed) countPage();
  state.highlight = new Set(highlight);
  state.highlightAt = Date.now();
  if (highlight.length) {
    state.filter = "";        // a filter could hide them
    if ((id === "client" || id === "internal") && state.issues.some((i) => state.highlight.has(i.identifier) && i.state.type === "backlog")) {
      state.display[id].showBacklog = true;
      saveDisplay(id);
    }
  }
  if ((id === "client" || id === "internal") && highlight.length) {
    const first = state.issues.find((i) => i.list === id && state.highlight.has(i.identifier));
    if (first) { state.listSel[id] = first.id; markOpened(first.id); }
    // A folded parent would hide them.
    for (const i of state.issues) if (state.highlight.has(i.identifier)) parentsOf(i.id).forEach((p) => state.folded.delete(p));
    saveFolded();
  }
  render();
  // Not smooth: the pane's load re-renders the page, and render() keeps the scroll it finds, which stops a smooth one.
  if (highlight.length) requestAnimationFrame(() => {
    // In one column the pane is under the whole list, so show the pane instead of the row.
    const grid = document.querySelector(".ll-grid");
    const oneColumn = grid !== null && getComputedStyle(grid).gridTemplateColumns.split(" ").length === 1;
    document.querySelector(oneColumn ? ".tl-pane" : ".ll-item.hl")?.scrollIntoView({ block: oneColumn ? "start" : "center" });
  });
  if (id !== "inbox" && !state.issuesLoaded) void refresh(true);
}

/** One client from the sidebar: its open issues, with its header. The filter then searches within it. */
function pickClient(name: string) {
  void loadClientFacts(name);
  api.count("pick_client");
  forgetStart();
  state.displayOpen = false;
  state.tab = "client";
  state.filter = "";
  state.pickedClient = name;
  state.pickedProject = null;
  render();
  if (!state.issuesLoaded) void refresh(true);
}

/** One project from the sidebar: every open issue in it, Client and Internal together (a client issue
 *  can belong to a project too). The filter then searches within it. */
function pickProject(name: string) {
  api.count("pick_project");
  forgetStart();
  state.displayOpen = false;
  state.tab = "internal";
  state.filter = "";
  state.pickedClient = name;
  state.pickedProject = name;
  render();
  if (!state.issuesLoaded) void refresh(true);
}

/** Projects of your open issues, Client and Internal, the ones that need you first: overdue, then the
 *  most open. Issues without a project aren't listed (they're under "No project" in Internal), and
 *  with the Client side on, neither are issues in their client's own project (that client is under Clients). */
function sidebarProjects(): { name: string; open: number; late: number }[] {
  const today = localToday();
  const by = new Map<string, { open: number; late: number }>();
  for (const i of state.issues) {
    if (!i.project || !isOpen(i) || (currentSides().client_side && isInOwnProject(i))) continue;
    const p = by.get(i.project) ?? { open: 0, late: 0 };
    p.open += 1;
    if (i.due_date && i.due_date < today) p.late += 1;
    by.set(i.project, p);
  }
  return [...by.entries()].map(([name, p]) => ({ name, ...p }))
    .sort((a, b) => (b.late - a.late) || (b.open - a.open) || a.name.localeCompare(b.name));
}

/** Clients with open client issues, the ones that need you first: overdue, then a meeting
 *  still ahead today, then the most open issues. */
function sidebarClients(): { name: string; open: number; late: number; meeting: string | null }[] {
  const today = localToday();
  const now = new Date();
  const nowHM = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  const meetings = state.brief?.day === today ? state.brief.agenda ?? [] : [];
  const by = new Map<string, { open: number; late: number }>();
  for (const i of state.issues) {
    if (i.list !== "client" || !i.client) continue;
    const c = by.get(i.client) ?? { open: 0, late: 0 };
    c.open += 1;
    if (i.due_date && i.due_date < today) c.late += 1;
    by.set(i.client, c);
  }
  return [...by.entries()].map(([name, c]) => {
    const words = name.toLowerCase().split(/[\s&]+/).filter((w) => w.length > 2);
    const next = meetings.find((m) => (m.end ?? m.start) >= nowHM &&
      (m.title.toLowerCase().includes(name.toLowerCase()) || (words[0] && m.title.toLowerCase().includes(words[0]))));
    return { name, ...c, meeting: next ? clock(next.start) : null };
  }).sort((a, b) => (b.late - a.late) || (Number(!!b.meeting) - Number(!!a.meeting)) || (b.open - a.open)
    || a.name.localeCompare(b.name));
}

/** "10:02 AM" today, "Wed 4:00 PM" this week, "Nov 3" before. */
function shortWhen(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const now = new Date();
  if (d.toDateString() === now.toDateString()) return clock(d);
  if (now.getTime() - d.getTime() < 6 * 864e5) return clock(d, true);
  return d.toLocaleDateString([], { month: "short", day: "numeric" });
}

/** Above the sweep status, when a newer release exists: "↑ Update to v0.3.0". It opens the release's
 *  notes and Update and restart. */
function updateLine(): HTMLElement | "" {
  const ready = update.ready;
  if (!ready) return "";
  const busy = update.progress !== null;
  const label = update.progress === 100 ? "Installing…" : busy ? `Downloading… ${update.progress}%` : "Update and restart";
  return h("div", { class: "update" },
    h("details", { class: "drop-menu update-menu", open: state.updateOpen,
      ontoggle: (e: Event) => { state.updateOpen = (e.currentTarget as HTMLDetailsElement).open; } },
      h("summary", { class: "update-line", title: `TodoHub v${ready.version} is ready`, "aria-label": `Update to v${ready.version}`,
        "data-focus": "update" },
        h("span", { "aria-hidden": "true" }, "↑"), h("span", { class: "update-line-text" }, `Update to v${ready.version}`)),
      h("div", { class: "menu update-pop", role: "dialog", "aria-label": `TodoHub v${ready.version}` },
        h("div", { class: "update-pop-head" }, h("b", {}, `TodoHub v${ready.version}`), link("All releases", RELEASES_URL)),
        ready.body?.trim() ? h("div", { class: "update-notes md" }, ...renderMarkdown(ready.body)) : "",
        update.error ? h("p", { class: "update-err" }, `The update failed: ${update.error}`) : "",
        h("div", { class: "update-pop-foot" },
          h("p", {}, `After the restart, ${KEYCHAIN_NOTE}`),
          h("button", { class: "primary small-btn", disabled: busy, "data-focus": "update-install",
            onclick: () => void installUpdate(ready, () => state.tab) }, label)))));
}

/** Bottom of the sidebar: one line for the sources (a green dot and "next 12pm", a red dot and
 *  "1 error", or "Sweeping…"), then theme and help. The line opens a popover with each source, when it last
 *  worked, ↻ to check just that one, Run now and the sweep history. */
function sweepStatus(): HTMLElement {
  const r = state.run;
  const running = r.status === "running";
  const paused = r.week_cost?.paused;     // the weekly cap is reached
  const overview: SourceOverview[] = r.source_overview?.length ? r.source_overview
    : (r.sources ?? []).map((s) => ({ source: s.source, ok: s.ok, detail: s.detail, at: r.started_at ?? null,
        last_ok_at: s.ok ? r.started_at ?? null : null }));
  const errors = overview.filter((o) => o.ok === false).length;
  const next = nextSweep();
  const nextTip = nextSweepAt() ? `Next scheduled sweep: ${when(nextSweepAt()!.toISOString())}` : "";

  const row = (o: SourceOverview) => {
    const name = SOURCE_NAME[o.source];
    const busy = running && (!r.scope || r.scope === o.source);
    const failed = o.ok === false;
    const off = isOff(o);
    const note = off || !!o.stopped;          // a grey note, not a problem
    const timeText = busy ? "checking…" : failed ? (o.detail ? "" : "failed") : off ? ""
      : o.last_ok_at ? shortWhen(o.last_ok_at) : "not yet";
    const tip = failed
      ? `${name}: ${o.detail ?? "problem"} (${shortWhen(o.at)}).${o.last_ok_at ? ` Last worked ${shortWhen(o.last_ok_at)}; the next check catches up from there.` : ""}`
      : note ? `${name}: ${o.detail}.${o.stopped && o.last_ok_at ? ` Last full read ${shortWhen(o.last_ok_at)}.` : ""}`
      : o.last_ok_at ? `${name}: last checked ${shortWhen(o.last_ok_at)}.` : `${name}: not checked yet.`;
    return h("div", { class: `src-row${failed ? " bad" : ""}${busy ? " busy" : ""}`, title: tip },
      h("span", { class: `src-dot${o.ok === null || note ? " none" : ""}` }),
      h("span", { class: "src-name" }, h("span", { class: "src-n" }, name),
        (failed || note) && o.detail ? h("span", { class: `src-why${note ? " off" : ""}` }, o.detail) : ""),
      h("span", { class: "src-time" }, timeText),
      busy ? h("span", { class: "src-act" }, h("span", { class: "spinner" }))
        : h("button", {
            class: "src-act", disabled: running || !!paused, "aria-label": `Check now: ${name}`, "data-focus": `source:${o.source}`,
            title: paused ?? `Check now: ${name}${o.last_ok_at && !off ? `, what's new since ${shortWhen(o.last_ok_at)}` : ""}${o.source === "github" ? ` (no ${agentName()} run)` : ""}`,
            onclick: () => void runNow(o.source),
          }, "↻"));
  };

  const line = running
    ? [h("span", { class: "spinner" }), h("span", { class: "src-line-text" }, runningText(r, SOURCE_NAME))]
    : paused ? [h("span", { class: "src-dot warn" }), h("span", { class: "src-line-text" }, "Sweeps paused")]
    : !overview.length
      ? [h("span", { class: "src-dot none" }), h("span", { class: "src-line-text" }, "No sweeps yet")]
      : [h("span", { class: `src-dot${errors ? " bad" : ""}` }),
         h("span", { class: "src-line-text" },
           errors ? h("span", { class: "src-err" }, plural(errors, "error")) : next ? `next ${next}` : "All OK")];
  const label = running ? "Sweep running" : paused ? "Sweeps paused by the weekly cap" : errors ? `${plural(errors, "source")} with an error` : "All sources OK";
  const menu = h("details", { class: "drop-menu src-menu", open: state.sourcesOpen,
    ontoggle: (e: Event) => {
      const { open } = e.currentTarget as HTMLDetailsElement;
      if (open && !state.sourcesOpen) api.count("sources");      // a redraw toggles it too
      state.sourcesOpen = open;
    } },
    h("summary", { class: "src-line", title: `${label}. Click for each source (r)`, "aria-label": `${label}: show sources`,
      "data-focus": "sources" }, ...line),
    h("div", { class: "menu src-pop", role: "dialog", "aria-label": "Sources" },
      h("div", { class: "src-pop-head" }, h("b", {}, "Sources"),
        h("span", { class: "muted small", title: nextTip },
          [r.started_at ? `last sweep ${shortWhen(r.started_at)}` : "", next ? `next ${next}` : ""].filter(Boolean).join(" · ")),
        paused ? h("span", { class: "src-paused" }, paused) : ""),
      overview.length ? h("div", { class: "src-list" }, ...overview.map(row))
        : h("p", { class: "muted small" }, "No sweeps yet."),
      h("div", { class: "src-pop-foot" },
        h("button", { class: "primary small-btn", disabled: running || !!paused, title: paused ?? "Sweep every source now",
          "data-focus": "run-now",
          onclick: () => void runNow() }, running && !r.scope ? "Sweeping…" : "Run now"),
        h("button", { class: "link-btn", "data-focus": "sweep-history", onclick: () => {
          state.sourcesOpen = false;
          renderHeader();
          void showSweepHistory();
        } }, "Sweep history →"), reportButton())));
  return h("div", { class: "sweep" },
    h("div", { class: "sweep-actions" },
      menu,
      themeButton(),
      h("button", { class: "icon help", title: "Keyboard shortcuts (?)", "aria-label": "Keyboard shortcuts", "data-focus": "help",
        onclick: showShortcuts }, "?")),
  );
}

let sourcesOpener: HTMLElement | null = null;      // what had the focus when r opened the Sources popover

/** Open the Sources popover with the focus on Run now, or close it and give the focus back. */
function toggleSources() {
  state.sourcesOpen = !state.sourcesOpen;
  if (state.sourcesOpen) {
    api.count("sources");
    sourcesOpener = document.activeElement as HTMLElement | null;
    renderHeader();
    // While a sweep runs, Run now is off: the focus goes to the sources line.
    (document.querySelector<HTMLElement>('[data-focus="run-now"]:enabled') ?? document.querySelector<HTMLElement>('[data-focus="sources"]'))?.focus();
    return;
  }
  renderHeader();
  const key = sourcesOpener?.dataset.focus;          // finds its copy after a re-render
  const back = sourcesOpener?.isConnected ? sourcesOpener
    : key ? document.querySelector<HTMLElement>(`[data-focus="${CSS.escape(key)}"]`) : null;
  (document.activeElement as HTMLElement | null)?.blur();      // the page itself had the focus: no control keeps it
  back?.focus({ preventScroll: true });
}

/** The theme button: opens a menu of System, Light, Dark and Daylight (t still cycles them). */
function themeButton(): HTMLElement {
  const { choice, label } = themeLabel();
  const menu = h("details", { class: "drop-menu theme-menu", open: state.themeOpen,
    ontoggle: (e: Event) => { state.themeOpen = (e.currentTarget as HTMLDetailsElement).open; } },
    h("summary", { class: `theme tm-face tm-${choice}`, title: `${label} (or press t to cycle)`, "aria-label": label,
      "data-focus": "theme" }, themeIcon(choice)),
    h("div", { class: "menu", role: "menu" }, ...themeOptions().map((o) => h("button", {
      type: "button", role: "menuitemradio", "aria-checked": String(o.choice === choice),
      class: o.choice === choice ? "on" : "", "data-focus": `theme:${o.choice}`,
      onclick: (e: Event) => {
        e.preventDefault();
        if (o.choice !== choice) setTheme(o.choice);
        state.themeOpen = false;
        renderHeader();
        settingsCtx.rerender();              // Settings shows the chosen style
      },
    }, h("span", { class: `tm-ico tm-${o.choice}` }, themeIcon(o.choice)),
      h("span", { class: "tm-text" }, h("span", { class: "tm-name" }, o.name),
        o.note ? h("span", { class: "tm-note" }, o.note) : "")))));
  return menu;
}

const SIDEBAR_CLIENTS = 6;

/** The left sidebar: sections, clients that need you, and the sweep. (Named for the top bar it
 *  replaced; everything that changes a count calls it.) A sidebar with no change stays as it is. Else a control
 *  with data-focus keeps the focus. When it is gone, disabled or in a closed menu, the button of its menu gets the
 *  focus; for a client or project that left its list, "+ N more", the list's last link or the list's page. */
function renderHeader() {
  const side = document.querySelector("aside.sidebar");
  if (!side) return;
  const a = document.activeElement as HTMLElement | null;
  const list = a?.dataset.focus?.match(/^(?:more-)?(client|project)s?(?::|$)/)?.[1];
  const focusOn = [a?.dataset.focus, a?.closest("details")?.querySelector<HTMLElement>("summary")?.dataset.focus]
    .filter((k) => k).map((k) => `[data-focus="${CSS.escape(k!)}"]`);
  if (list) focusOn.push(`[data-focus="more-${list}s"]`, `[data-focus^="${list}:"]:last-child`, `[data-focus="nav-${list === "client" ? "client" : "internal"}"]`);
  if (state.issuesLoaded) ensureBrief();     // for "meeting at 2:30" next to a client
  const counts: Record<Tab, number> = {
    inbox: state.candidates.length,
    today: state.issuesLoaded ? todaySplit().open.length : state.today.length,
    pulls: pullsCount() ?? 0,
    insights: 0,
    settings: 0,
    client: state.issues.filter((i) => i.list === "client").length,
    internal: state.issues.filter((i) => i.list === "internal").length,
    calendar: 0,
  };
  const item = (id: Tab) => {
    const showCount = id === "pulls" ? pullsCount() !== null
      : id !== "insights" && id !== "settings" && id !== "calendar" && (id === "inbox" || id === "today" || state.issuesLoaded);
    const on = state.tab === id && !((id === "client" || id === "internal") && state.pickedClient);
    return h("button", {
      class: `nav${on ? " active" : ""}`, title: `${TAB_NAME[id]} (${tabKey(id)})`, "aria-current": on ? "page" : undefined,
      "data-focus": `nav-${id}`, onclick: () => goTab(id),
    }, navIcon(id), h("span", { class: "nav-label" }, TAB_NAME[id]),
      showCount && h("span", { class: `count${id === "inbox" && counts.inbox > 0 ? " hot" : ""}` }, String(counts[id])));
  };
  const clients = state.issuesLoaded && currentSides().client_side ? sidebarClients() : [];
  const shown = state.allClients ? clients : clients.slice(0, SIDEBAR_CLIENTS);
  const projects = state.issuesLoaded ? sidebarProjects() : [];
  const shownProjects = state.allProjects ? projects : projects.slice(0, SIDEBAR_CLIENTS);
  const listsTop = side.querySelector(".side-lists")?.scrollTop ?? 0;
  const next = h("aside", {},
    h("div", { class: "side-brand" },
      h("img", { class: "brand-logo", src: "/logo.svg", alt: "" }),
      h("strong", { class: "nav-label" }, "TodoHub"),
      h("button", {
        class: "icon add", title: "Capture a task (c)", "aria-label": "Capture a task", "data-focus": "capture",
        onclick: capture,
      }, "+"),
      hideButton()),
    h("nav", { class: "side-nav", "aria-label": "Sections" },
      ...TAB_ORDER.filter((id) => id !== "settings" && tabShown(id)).map(item), h("div", { class: "nav-gap" }), item("settings")),
    h("div", { class: "side-lists" },
      clients.length > 0 ? h("div", { class: "side-group" }, "Clients") : "",
      clients.length > 0 ? h("div", { class: "side-clients" },
        ...shown.map((c) => h("button", {
          class: `client-link${state.tab === "client" && state.pickedClient === c.name ? " active" : ""}`,
          title: `${c.name}: ${c.open} open${c.late ? `, ${c.late} overdue` : ""}${c.meeting ? `, meeting at ${c.meeting}` : ""}`,
          "data-focus": `client:${c.name}`, onclick: () => pickClient(c.name),
        }, clientLogo(c.name), h("span", { class: "client-name" }, c.name),
          c.late ? h("span", { class: "client-hint late" }, `${c.late} late`)
            : c.meeting ? h("span", { class: "client-hint" }, c.meeting)
            : h("span", { class: "client-hint" }, String(c.open)))),
        clients.length > SIDEBAR_CLIENTS && h("button", {
          class: "client-link more", "data-focus": "more-clients", onclick: () => { state.allClients = !state.allClients; renderHeader(); },
        }, state.allClients ? "Show fewer" : `+ ${clients.length - SIDEBAR_CLIENTS} more`)) : "",
      projects.length > 0 ? h("div", { class: "side-group" }, "Projects") : "",
      projects.length > 0 ? h("div", { class: "side-clients" },
        ...shownProjects.map((p) => {
          const next = milestonesOf(p.name).find((m) => m.next);
          const nextDay = next?.target_date ? `${shortDay(next.target_date)}${milestoneDue(next) === "late" ? ", late" : ""}` : "";
          return h("button", {
          class: `client-link${state.tab === "internal" && state.pickedClient === p.name ? " active" : ""}`,
          title: `${p.name}: ${p.open} open${p.late ? `, ${p.late} overdue` : ""}${next ? `. Next milestone: ${next.name}${nextDay ? `, ${nextDay}` : ""}` : ""}`,
          "data-focus": `project:${p.name}`, onclick: () => pickProject(p.name),
        }, h("span", { class: "proj-mark", "aria-hidden": "true" }, p.name.slice(0, 1).toUpperCase()),
          // The next milestone under the name: the date first, so a long name doesn't hide it.
          next ? h("span", { class: "client-name ms-side" }, h("span", { class: "ms-side-name" }, p.name),
            h("span", { class: "ms-side-sub" }, ...(nextDay ? [h("span", { class: milestoneDue(next) }, nextDay), " · "] : []),
            next.name))
            : h("span", { class: "client-name" }, p.name),
          p.late ? h("span", { class: "client-hint late" }, `${p.late} late`)
            : h("span", { class: "client-hint" }, String(p.open)));
        }),
        projects.length > SIDEBAR_CLIENTS && h("button", {
          class: "client-link more", "data-focus": "more-projects", onclick: () => { state.allProjects = !state.allProjects; renderHeader(); },
        }, state.allProjects ? "Show fewer" : `+ ${projects.length - SIDEBAR_CLIENTS} more`)) : ""),
    updateLine(),
    sweepStatus(),
  );
  const sweep = state.run.status === "running" ? next.querySelector(".src-line-text")!.textContent : "";
  const live = document.querySelector(".sweep-live")!;
  if (live.textContent !== sweep) live.textContent = sweep;
  if (side.innerHTML === next.innerHTML) return;
  side.replaceChildren(...next.childNodes);
  side.querySelector(".side-lists")!.scrollTop = listsTop;    // the new lists start at the top
  for (const k of focusOn) {
    const el = side.querySelector<HTMLElement>(k);
    if (el && !el.matches(":disabled") && !el.closest("details:not([open]) > :not(summary)")) {
      el.focus({ preventScroll: true });
      break;
    }
  }
}

// ---- due-date slips -------------------------------------------------------------------------------
function ensureSlips() {
  if (Date.now() - state.slipsAt < 10 * 60_000) return;
  state.slipsAt = Date.now();
  api.slips()
    .then((s) => { state.slips = s; if ((state.tab === "client" || state.tab === "internal" || state.tab === "today" || state.tab === "calendar") && !editing()) render({ ifChanged: true }); })
    .catch(() => { state.slipsAt = 0; });
}

/** "Mon, Dec 7". */
function dayAndDate(day: string): string {
  return new Date(day + "T12:00:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
}

function shortDay(day: string): string {
  return new Date(day + "T12:00:00").toLocaleDateString([], { month: "short", day: "numeric" });
}

/** "pushed 2×" on an issue whose due date was moved later; the dates are in the tooltip. */
function slipTag(s: Slip | undefined): HTMLElement | "" {
  if (!s) return "";
  const steps = s.changes.map((c) => `${shortDay(c.from)} → ${shortDay(c.to)}${c.by ? ` (${c.by})` : ""}`).join("\n");
  return h("span", {
    class: `slip${s.count >= 2 ? " repeat" : ""}`,
    title: `Due date pushed ${s.count} time${s.count === 1 ? "" : "s"}, ${s.days} day${s.days === 1 ? "" : "s"} in all:\n${steps}`,
  }, `pushed ${s.count}×`);
}

// ---- blockers -----------------------------------------------------------------------------------
/** "Blocked by ENG-123 +1" on an issue with open blockers (all of them in the tooltip), and "Unblocked" once they
 *  are closed, until you open the issue. */
function blockerTag(i: Issue): HTMLElement | "" {
  if (!state.blockers || !isOpen(i)) return "";
  const blockers = state.blockers[i.id];
  const text = blockerText(blockers, state.wasBlocked.has(i.id));
  return text && h("span", {
    class: `chip blocker${blockers ? "" : " closed"}`,
    title: blockers?.map((x) => `${x.identifier} ${x.title}`).join("\n") ?? "No open issue blocks it now.",
  }, text);
}

/** You opened this issue: "Unblocked" goes. */
function markOpened(id: string) {
  if (!state.blockers || state.blockers[id] || !state.wasBlocked.delete(id)) return;
  savePref(BLOCKED, [...state.wasBlocked].join(" "));
}

setupPane({ render, markOpened, editIssue, offerUndo, canUndo, toast, fail, loadIssues, afterPointer, doneStatus, todoStatus, state });
setupStart({ render, toast: (m, a) => void toast(m, a, false, 9000), fail, markStarted });   // 9 s, like Undo: time to click Show
setupCalendar({
  render,
  toast: (m) => void toast(m),
  issues: () => state.issuesLoaded ? state.issues.filter((i) => i.due_date) : null,
  week: currentWeekAhead,
  loading,
  matches,
  row: (i, due) => listItem("calendar", i, null, 0, due),
  pane: issuePane,
  slip: (i) => slipTag(state.slips?.slips[i.id]),
  selected: () => state.listSel.calendar,
  select: (id, byYou = true) => { state.listSel.calendar = id; if (id && byYou) markOpened(id); },
  move: (i, due) => {
    // The page shows the new day now; if Linear says no, the issue goes back to its old day.
    state.issues = state.issues.map((x) => (x.id === i.id ? { ...x, due_date: due } : x));
    render();
    void editIssue(i, { due_date: due }, false, "move_due_date").then((ok) => {
      if (ok) return;
      state.issues = state.issues.map((x) => (x.id === i.id ? i : x));
      render();
    });
  },
});
setupPulls({
  rerender: () => { if ((state.tab === "pulls" || state.tab === "today") && !editing()) render(); else { renderHeader(); refreshPalette(); } },
  toast: (m) => void toast(m),
  offerUndo,
  issues: () => state.issues,
  meta: () => state.meta,
  goTab,
});

const settingsCtx: SettingsCtx = {
  rerender: () => { if (state.tab === "settings") render(); },
  themeChanged: () => renderHeader(),
  logosChanged: () => {
    resetMissingLogos();
    ensureLogos([...state.candidates.map((c) => c.client_label), ...state.issues.map((i) => i.client), ...state.doneThisWeek.map((i) => i.client)]);
  },
  runNow: (source) => void runNow(source).then(() => settingsCtx.rerender()),
  weeklyCapChanged: () => {
    invalidateInsights();
    void loadRun().then(renderHeader).catch(() => undefined);
  },
  running: () => state.run.status === "running",
  toast: (m) => void toast(m),
  offerUndo: (message, done, run) => void offerUndo(message, done, run),
  meta: () => state.meta,
  metaChanged: () => {
    state.briefAt = 0;             // the balance, target and weekly check-in flag, read again on the next Today
    if (state.brief && !currentSides().weekly_checkin) state.brief = { ...state.brief, checkin: null };
    return api.meta().then(async (m) => {
      state.meta = m;
      invalidateInsights();
      if (currentSides().dev_tools) void loadPulls();      // Dev tools turned on: the sidebar's count
      await loadIssues().catch(() => undefined);    // the Client side decides each issue's list
      // The Settings page keeps its drafts and focus when it draws again; elsewhere, a field being typed in waits.
      if (state.tab === "settings" || !editing()) render(); else renderHeader();
    }).catch(fail);
  },
  fail,
  when: (iso) => shortWhen(iso),
};

let renderedTab: Tab | null = null;      // the tab that render() drew last
let drawn = "";                          // what it drew (pageState)

/** All that a page shows, and the data that its controls act on. Without the pane's details: loadDetail() draws them. */
function pageState(page: Child[]): string {
  const el = h("div", {}, ...page);
  return el.innerHTML.replace(el.querySelector(".tl-detail")?.outerHTML ?? "", "")
    + JSON.stringify([[...el.querySelectorAll<HTMLInputElement>("input, select, textarea")].map((x) => x.value),
      state.candidates, state.issues, state.doneThisWeek, state.today, state.brief]);
}

/** ``ifChanged``, for a refresh that you did not ask for: a page with no change stays as it is, so the focus and a
 *  screen reader keep their place. The page is built each time: that starts its loads, and shows if a time changed.
 *  Today (its clock) and Pull requests (its build takes the live filter box) are always drawn. */
function render({ ifChanged = false } = {}) {
  if (isSetupShown()) return;
  if (state.tab !== renderedTab) closePicker();      // a re-render on the same tab keeps the menu and what is typed in it
  if (state.tab === "client" || state.tab === "internal" || state.tab === "today" || state.tab === "calendar") ensureSlips();
  ensureLogos([...state.candidates.map((c) => c.client_label), ...state.issues.map((i) => i.client), ...state.doneThisWeek.map((i) => i.client)]);
  renderHeader();
  const main = document.querySelector("main")!;
  main.classList.toggle("wide", state.tab !== "insights" && state.tab !== "settings");
  main.classList.toggle("fit", state.tab === "today" || state.tab === "calendar");      // these fit the window; their panes scroll
  main.classList.toggle("cal-main", state.tab === "calendar");
  const problems = (state.run.source_overview?.length ? state.run.source_overview : state.run.sources ?? [])
    .filter((s) => s.ok === false);
  const filter = h("input", {
    class: "filter", type: "search", placeholder: "Filter", value: state.filter, "aria-label": "Filter", "data-edit": "page-filter",
    oninput: (e: Event) => {
      if (!state.filter) api.count("filter");
      state.filter = (e.target as HTMLInputElement).value;
      const f = focusedCandidate();
      if (f && !matches(f)) state.focus = null;
      const content = document.querySelector(".content");
      rebuildKeepingPane(() => { content?.replaceChildren(view()); });
    },
  });
  // Inbox, Client and Internal headers (Today and Insights build their own with the same pageHead).
  const head = state.tab === "inbox"
    ? pageHead("Inbox", { sub: state.candidates.length ? `${state.candidates.length} to review` : "", right: filter })
    : state.tab === "internal" && state.pickedProject ? projectHead(state.pickedProject, filter)
    : state.tab === "client" && state.pickedClient ? clientHead(state.pickedClient, filter)
    : state.tab === "client" || state.tab === "internal" ? listHead(state.tab, filter)
    : state.tab === "calendar" ? calendarHead(filter) : "";
  const view = () =>
    state.tab === "inbox" ? inboxView()
      : state.tab === "today" ? todayView()
      : state.tab === "settings" ? settingsView(settingsCtx)
      : state.tab === "pulls" ? pullsView()
      : state.tab === "calendar" ? calendarView()
      : state.tab === "insights" ? insightsView({ rerender: (opts) => { if (state.tab === "insights") render(opts); }, go: goTab, pickClient, pickProject, issues: state.issues, hours: hoursCtx() })
      : state.tab === "internal" && state.pickedProject ? configuredListView("project", "internal", state.pickedProject)
      : configuredListView(state.tab as "client" | "internal", state.tab as "client" | "internal");
  const y = state.tab === renderedTab ? scrollY : 0;   // WebKit resets the window's scroll when main's children change
  rebuildKeepingPane(() => {
    const page = [
      head,
      state.error ? h("div", { class: "banner error", role: "alert" }, `${state.error} `, tryAgain(), reportButton(state.error)) : "",
      state.tab === "inbox" && state.run.status !== "running" && problems.length
        ? h("div", { class: "banner warn", role: "alert" },
            ...problems.map((p) => h("div", {}, `${SOURCE_NAME[p.source]}: ${p.detail ?? "problem during the last sweep"}`)))
        : "",
      "",                                 // the capture bar
      h("div", { class: "content" }, view()),
    ];
    const was = drawn;
    drawn = pageState(page);
    if (ifChanged && drawn === was && state.tab !== "today" && state.tab !== "pulls") return;
    if (state.tab === "inbox") page[3] = captureBar;
    while (main.childNodes.length < page.length) main.append("");
    page.forEach((x, n) => {
      const old = main.childNodes[n];
      // A screen reader reads an alert each time it goes in the page: a banner with no change stays there.
      if (x !== old && !(x instanceof HTMLElement && x.matches(".banner") && x.isEqualNode(old))) old.replaceWith(x);
    });
  });
  closeDisconnectedPicker();
  refreshPalette();
  scrollTo(0, y);
  renderedTab = state.tab;
}

// ---- on-demand capture ----------------------------------------------------------------------
// Built once and reused, so what you've typed survives re-renders.
const captureInput = h("input", {
  class: "capture-input",
  placeholder: "Capture a task (!1–!4, #client, fri), or paste a Slack, Gmail or Grain link",
  "aria-label": "Capture a task",
  "data-edit": "capture-input",
  onkeydown: (e: KeyboardEvent) => { if (e.key === "Enter") void submitCapture(); },
});
const captureStatus = h("span", { class: "muted small capture-status" });
const captureBtn = h("button", { class: "secondary", onclick: () => void submitCapture() }, "Add");
const captureBar = h("div", { class: "capture" }, captureInput, captureBtn, captureStatus);

function capture() { goTab("inbox"); captureInput.focus(); }

function setCapturing(on: boolean, message = "") {
  captureBtn.disabled = on;
  captureInput.disabled = on;
  captureStatus.replaceChildren(on ? h("span", { class: "spinner" }) : "", message);
}

async function submitCapture() {
  const text = captureInput.value.trim();
  if (!text) return;
  try {
    const r = await api.capture(text);
    api.count(r.mode === "note" ? "capture_note" : "capture_link");
    if (r.mode === "note") {
      captureInput.value = "";
      await loadCandidates();
      render();
      toast(r.status === "added" ? "Added to the Inbox" : "Already in the Inbox");
      return;
    }
    setCapturing(true, `Reading the link with ${agentName()}…`);
    const started = Date.now();
    await new Promise((r) => setTimeout(r, 1500));
    for (;;) {
      const run = await api.latestRun("capture");
      const fresh = run.started_at && Date.parse(run.started_at) >= started - 5000;
      if (fresh && run.status !== "running") {
        setCapturing(false);
        if (run.status === "ok") {
          captureInput.value = "";
          await loadCandidates();
          render();
          toast(`Added ${run.added} task${run.added === 1 ? "" : "s"} from the link`);
        } else {
          toast(`Capture failed: ${run.error ?? "unknown error"}`, logAction(run), true);
        }
        return;
      }
      if (Date.now() - started > 5 * 60_000) throw new ApiError("Capture is taking too long. When it ends, its log is in the sources popover → Sweep history.");
      await new Promise((r) => setTimeout(r, 2000));
    }
  } catch (e) {
    setCapturing(false);
    fail(e);
  }
}

// ---- keyboard -----------------------------------------------------------------------------------
// The third part says when the key is on; a key without one always is.
type ShortcutGroup = { id: Tab | "global"; title: string; items: [string, string | (() => string), (() => boolean)?][] };
const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    id: "global", title: "Global",
    items: [
      ["⌘1 – ⌘8", "Switch tabs (Settings: ⌘,)"],
      ["⌘K", PALETTE_LABEL],
      ["c / ⌥⌘T", "Capture a task (in app / from anywhere)"],
      ["/", "Filter the current list"],
      ["⌘Z", "Undo the last action (up to 10 min)"],
      ["⌘R", "Reload from Linear"],
      ["⌃⌘S", "Hide or show sidebar"],
      ["↑ / ↓ · ↵", "In an open menu: move · pick"],
      ["t", "Switch theme"],
      ["r, then ↵", "Sources popover, then Run now"],
      ["⌘+ · ⌘− · ⌘0", "Zoom in · out · 100%"],
      ["?", "This shortcuts sheet"],
    ],
  },
  {
    id: "inbox", title: "Inbox",
    items: [
      ["j / k / ↑ / ↓", "Next / previous card"],
      ["a or ⌘↩", "Approve (or execute linked-card pick)"],
      ["d, then 1–6", "Drop with a reason"],
      ["m", "Linked card: pick Merge, then merge"],
      ["⇧R", "Replied (close without Linear issue)"],
      ["n · ⇧N", "Copy the draft · open the next draft recap"],
      ["x / ⇧Click", "Select / range-select for bulk actions"],
      ["⇧X", "Select every card of the meeting"],
      ["e · ⇧L · ⇧P", "Edit title · pick client · pick project"],
    ],
  },
  {
    id: "today", title: "Today",
    items: [
      ["⌘↵ · ⇧M · b", "Mark done · move to tomorrow · block time"],
      ["n · ⇧D · a · o", () => `Copy message · ${agentName()}'s due date · add to Today · open in Linear`],
      ["x · ↵", "Morning cover: check suggestion · start day"],
      ["w", "Evening wrap-up: move open items to next day"],
      ["v", "Cycle sort (urgency → status → client/project) · in Waiting, group by person"],
    ],
  },
  {
    id: "client", title: "Client, Internal & Reading Pane",
    items: [
      ["j / k / ↑ / ↓", "Next / previous issue"],
      ["⌘↵ · o", "Mark done · open in Linear"],
      ["e · ⇧E · ⇧S · ⇧C", "Edit title · description · add sub-issue · comment"],
      ["⇧L · ⇧P", "Pick client · pick project"],
      ["↵ · esc", "Open focused sub-issue · back to parent"],
      ["→ / ←", "Expand / collapse sub-issues (← on sub-issue selects parent)"],
      ["g", "Display and sort options"],
      ["v", "Switch grouping (default ↔ status)"],
      ["p", "Start an agent on the issue in periscope", () => !!state.meta?.periscope],
    ],
  },
  {
    id: "calendar", title: "Calendar",
    items: [
      ["[ ] · { }", "Move due date ±1 working day · ±1 week"],
      ["1 – 3", "All · Client · Internal", () => currentSides().client_side],
      ["v", "Switch List ↔ Month"],
      ["↵ / esc", "Open Month chip · close popover"],
    ],
  },
  {
    id: "pulls", title: "Pull requests",
    items: [
      ["1 – 5", "Switch view segment", () => currentSides().dev_tools],
      ["Space · o · l", "Expand row · open in GitHub · open Linear issue", () => currentSides().dev_tools],
      ["g · h", "Group by client/project · hide PR locally", () => currentSides().dev_tools],
      ["p", "Open or start an agent in periscope", () => !!state.meta?.periscope || reviewTargets(state.meta).length > 0],
    ],
  },
  {
    id: "insights", title: "Insights",
    items: [
      ["1 – 3", "All · Client · Internal", () => currentSides().client_side],
      [", · .", "Earlier · later range"],
      ["← → · enter", "On a chart week: other weeks · its digest"],
    ],
  },
];
const TAB_ORDER: Tab[] = ["inbox", "today", "client", "internal", "calendar", "pulls", "insights", "settings"];

function markFocus() {
  document.querySelectorAll<HTMLElement>(".card").forEach((el) => {
    el.classList.toggle("focused", Number(el.dataset.id) === state.focus);
  });
}

function focusedCandidate(): Candidate | undefined {
  return state.candidates.find((c) => c.id === state.focus);
}

/** Close a menu. The focus goes from its items to its button. */
function closeMenu(menu: HTMLDetailsElement) {
  if (menu.contains(document.activeElement)) menu.querySelector("summary")!.focus({ preventScroll: true });
  menu.open = false;
}

function closeMenus() {
  state.sourcesOpen = state.themeOpen = state.updateOpen = false;      // toggle comes after the next redraw
  document.querySelectorAll<HTMLDetailsElement>("details.drop-menu[open]").forEach(closeMenu);
}

/** ↑ and ↓ in an open menu: to the item that is on, else the first or the last, then from item to item. ↵ picks the
 *  item, as on any button. True when it used the key. */
function menuKey(e: KeyboardEvent): boolean {
  const target = e.target as HTMLElement, open = "details.drop-menu[open]";
  const menu = target.closest(open) ?? document.querySelector(open);
  if (!menu || (e.key !== "ArrowUp" && e.key !== "ArrowDown") || target.matches("input, select, textarea") || document.querySelector(".overlay")) return false;
  const delta = e.key === "ArrowUp" ? -1 : 1;
  const items = [...menu.querySelectorAll<HTMLElement>(".menu > :is(button, a):not(:disabled)")];
  const at = items.indexOf(target), on = items.findIndex((x) => x.matches(".on"));
  items.at(at >= 0 ? (at + delta) % items.length : on >= 0 ? on : delta > 0 ? 0 : -1)?.focus();
  e.preventDefault();
  return true;
}

/** Show a row of the Inbox list in the pane, at the next redraw. */
function selectRow(row: Candidate | Recap) {
  if ("meeting_id" in row) state.recapOpen = row.meeting_id;
  else { state.focus = row.id; state.recapOpen = null; }
}

function moveFocus(delta: number) {
  closeMenus();
  const groups = inboxList(), rows = inboxRows(groups), recap = shownRecap(groups);
  if (!rows.length) return;
  const onRecap = recap ? rows.indexOf(recap) : -1;
  const at = onRecap >= 0 ? onRecap : rows.findIndex((x) => "id" in x && x.id === state.focus);
  selectRow(rows[Math.min(rows.length - 1, Math.max(0, at + delta))]);
  render();
  focusSelectedRow();
}

function focusedCard(): HTMLElement | null {
  return document.querySelector(`.card[data-id="${state.focus}"]`);
}

const DOCS_URL = "https://github.com/tdody/todo-hub/blob/main/docs";

function showTour() {
  api.count("tour");
  const from = state.tab, { client_side: client, dev_tools: dev } = currentSides();
  openTour(tourSteps({ client, dev, empty: !state.candidates.length }), goTab, () => goTab(from));
}

function showShortcuts() {
  api.count("shortcuts");
  const activeKey: Tab | "global" = state.tab === "internal" ? "client" : state.tab;
  const groups = [...SHORTCUT_GROUPS]
    .map((g) => ({ ...g, items: g.items.filter(([, , isOn]) => !isOn || isOn()) }))
    .filter((g) => g.items.length > 0)
    .sort((a, b) => (a.id === activeKey ? -1 : b.id === activeKey ? 1 : a.id === "global" ? -1 : b.id === "global" ? 1 : 0));
  const close = modal("Keyboard shortcuts", h("div", { class: "shortcuts" },
    h("div", { class: "sc-grid" }, ...groups.map((g) =>
      h("section", { class: `sc-sec${g.id === activeKey ? " sc-cur" : ""}` },
        h("h4", {}, g.id === activeKey ? `${g.title} · current view` : g.title),
        ...g.items.map(([k, v]) => h("div", { class: "sc-row" },
          h("span", {}, typeof v === "function" ? v() : v),
          h("span", { class: "sc-keys" }, h("kbd", {}, k)))))))),
    [h("button", { type: "button", class: "ghost small-btn", onclick: () => { close(); showTour(); } }, "Take the tour"),
     link("Guide ↗", `${DOCS_URL}/guide.md`, "ghost-btn small-btn"),
     link("Where your data goes ↗", `${DOCS_URL}/data-flow.md`, "ghost-btn small-btn")]);
}

// ---- the command palette ------------------------------------------------------------------------
/** The selected item's actions. An issue's are the buttons of its reading pane, so a pick is a click on the button. */
function selectedActions(): [string, PaletteItem[]] {
  const pull = selectedPull();
  if (pull) return [`Selected pull request: #${pull.number}`, [{ text: "Copy branch name", run: () => copyBranch(pull) }]];
  const pane = document.querySelector(":is(.td-st, .tl-pane)[aria-label]");
  const buttons = pane?.querySelectorAll<HTMLButtonElement>(":is(.td-acts, .tl-pane-acts) > button:enabled, .pane-menu button[aria-label]") ?? [];
  return [`Selected issue: ${pane?.getAttribute("aria-label")}`, [...buttons].map((b) => ({
    text: b.getAttribute("aria-label") ?? b.firstChild!.textContent!, key: b.querySelector("kbd")?.textContent, run: () => b.click() }))];
}

/** All that ⌘K finds, from what the app holds in memory. */
function paletteGroups(): Groups<PaletteItem> {
  const go = (show: () => void) => () => { show(); focusSelectedRow(); };
  const sweeps = state.run.status !== "running" && !state.run.week_cost?.paused;
  const clients = currentSides().client_side ? sidebarClients() : [];
  return [
    selectedActions(),
    ["Actions", [
      ...(sweeps ? [{ text: "Run now", note: "Sweep every source", run: () => void runNow() }] : []),
      ...(state.brief?.plan_run?.status !== "running" ? [{ text: "Re-plan", note: "Today", run: () => void replan() }] : []),
      { text: "Capture a task", key: "c", run: capture },
    ]],
    ["Pages", [
      ...TAB_ORDER.filter(tabShown).map((id) => ({ text: TAB_NAME[id], key: tabKey(id), run: go(() => goTab(id)) })),
      { text: "Waiting", note: "Today", run: go(() => { goTab("today"); showWaiting(); }) },
      ...SETTINGS_SECTIONS.map(([id, name]) => ({ text: `Settings → ${name}`, run: () => { goTab("settings"); scrollToSection(id, true, "auto"); } })),
    ]],
    ["Clients", clients.map((c) => ({ text: c.name, note: `${c.open} open`, run: go(() => pickClient(c.name)) }))],
    ["Projects", sidebarProjects().map((p) => ({ text: p.name, note: `${p.open} open`, run: go(() => pickProject(p.name)) }))],
    ["Issues", state.issues.filter(isOpen).map((i) => ({ text: `${i.identifier} ${i.title}`, note: i.client ?? i.project ?? "",
      run: go(() => goTab(i.list, [i.identifier])) }))],
    ["Pull requests", (tabShown("pulls") ? listedPulls() : []).map((p) => ({ text: `#${p.number} ${p.title}`, note: p.repo, run: () => showPull(p) }))],
    ["Inbox", state.candidates.map((c) => ({ text: state.drafts.get(c.id)?.title || c.title, note: SOURCE_NAME[c.source],
      run: go(() => { state.filter = ""; state.focus = c.id; state.recapOpen = null; goTab("inbox"); }) }))],
  ];
}

// Swapping what's under the pointer before it's released would lose the click.
let pointerIsDown = false;
document.addEventListener("pointerup", () => { pointerIsDown = false; }, true);
document.addEventListener("pointercancel", () => { pointerIsDown = false; }, true);
document.addEventListener("keydown", () => { pointerIsDown = false; }, true);
document.addEventListener("pointermove", (e) => { if (e.buttons === 0) pointerIsDown = false; }, true);

/** Run ``fn`` now, or once the pointer is released and its click has landed. */
function afterPointer(fn: () => void) {
  if (!pointerIsDown) fn();
  else document.addEventListener("pointerup", () => setTimeout(fn), { once: true });
}

// A click anywhere outside an open menu closes it (including opening another one).
// Same for the balance popover.
document.addEventListener("pointerdown", (e) => {
  pointerIsDown = true;
  dismissStart(e.target as Element);
  // (Removed in place, not re-rendered, so the click that closed it still lands on its target.)
  if (state.balanceOpen && !(e.target as Element).closest?.(".bal-anchor")) {
    state.balanceOpen = false;
    document.querySelector(".bal-pop")?.remove();
    document.querySelector(".bal-anchor > button")?.setAttribute("aria-expanded", "false");
  }
  if (state.displayOpen && !(e.target as Element).closest?.(".ds-anchor")) {
    state.displayOpen = false;
    document.querySelector(".ds-pop")?.remove();
    document.querySelector(".ds-anchor > button")?.setAttribute("aria-expanded", "false");
  }
  document.querySelectorAll<HTMLDetailsElement>("details.drop-menu[open]").forEach((d) => {
    if (!d.contains(e.target as Node)) d.open = false;
  });
}, true);

function isTextField(el: Element | null): boolean {
  return !!el && (el.tagName === "TEXTAREA"
    || (el.tagName === "INPUT" && ["text", "search", "url", "email", ""].includes((el as HTMLInputElement).type)));
}

const isSetupShown = () => !!document.querySelector("#app.setup-mode");

/** Called by the app's Edit → Undo (⌘Z): in the box a post just emptied, undo the post; in another
 *  text field, undo typing; else the last action. */
(window as unknown as { todohubUndo: () => void }).todohubUndo = () => {
  if (isSetupShown()) { document.execCommand("undo"); return; }     // the setup only undoes typing
  const post = postToUndoIn(document.activeElement);
  if (post) { api.count("key_undo"); void undo(post); return; }
  if (isTextField(document.activeElement)) {
    document.execCommand("undo");
    return;
  }
  if (!document.querySelector(".overlay")) { api.count("key_undo"); void undo(); }
};

/** The page's keys. A key that did something prevents its default action, or gives true. */
function pressKey(e: KeyboardEvent): true | void {
  if (isSetupShown() || isPaletteOpen()) return;       // they have their own keys
  const target = e.target as HTMLElement;
  const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
  if ((e.metaKey || e.ctrlKey) && e.key === ",") {          // the Mac's usual Settings shortcut
    e.preventDefault();
    goTab("settings");
    return;
  }
  // Not ⌃K: in a text field, it deletes to the end of the line.
  if (e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k" && !document.querySelector(".overlay, .pick-menu")) {
    e.preventDefault();
    openPalette(paletteGroups);
    return;
  }
  if (e.metaKey && e.ctrlKey && e.key.toLowerCase() === "s") {   // the Mac's usual Show/Hide Sidebar
    e.preventDefault();
    toggleSidebar();
    return;
  }
  if ((e.metaKey || e.ctrlKey) && /^[1-8]$/.test(e.key)) {
    e.preventDefault();
    goTab(TAB_ORDER[Number(e.key) - 1]);
    return;
  }
  // ⌘R reloads from Linear now: issues, labels, projects and statuses, and re-checks the Inbox.
  // (It reloads every minute and when the window comes back anyway.)
  if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "r") {
    e.preventDefault();
    toast("Reloading from Linear…");
    void refresh(true, "force");
    return;
  }
  // ⌘Z undoes the last action, except in a text field, where it undoes typing as usual (or the post
  // that just emptied it). In the app, Edit → Undo owns ⌘Z and calls todohubUndo(); this is for a plain browser.
  if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "z"
      && !inTauri() && !document.querySelector(".overlay")) {
    const post = postToUndoIn(target);
    if (post || !isTextField(target)) {
      e.preventDefault();
      void undo(post ?? undefined);
      return;
    }
  }
  // ⌘↩ presses the focused Inbox card's main button: from the page or a field in the card, but
  // not from its draft reply.
  if (state.tab === "inbox" && (e.metaKey || e.ctrlKey) && e.key === "Enter" && !document.querySelector(".overlay")
      && (!typing || target.closest(".ib-pane .card")) && !target.closest(".reply")) {
    e.preventDefault();
    const c = focusedCard() ? focusedCandidate() : undefined;
    if (c && !e.repeat) decide(c);           // holding ⌘↩ must not decide the next card too
    return;
  }
  // ⌘↩ marks the open issue done in Client, Internal and Calendar panes (matching Today).
  if ((state.tab === "client" || state.tab === "internal" || state.tab === "calendar")
      && (e.metaKey || e.ctrlKey) && e.key === "Enter" && !typing && !document.querySelector(".overlay")) {
    const selId = state.listSel[state.tab];
    const sel = selId ? state.issues.find((x) => x.id === selId) : undefined;
    if (sel && isOpen(sel) && !e.repeat) {
      e.preventDefault();
      void completeIssue(sel);
      return;
    }
  }
  if (e.key === "Escape" && state.balanceOpen) { state.balanceOpen = false; render(); return; }
  if (e.key === "Escape" && state.displayOpen) {
    state.displayOpen = false;
    render();
    document.querySelector<HTMLElement>('[data-focus="ds-trigger"]')?.focus({ preventScroll: true });
    return;
  }
  // The start popover takes the keys: Esc closes it, its own keydown handles ↵, and no key acts
  // on the issue behind it. The ⌘ keys above still work.
  if (isStartOpen()) {
    if (e.key === "Escape") closeStart();
    return;
  }
  if (typing) {
    if (e.key === "Escape") target.blur();
    return;
  }
  if (state.tab === "inbox" && !e.metaKey && !e.ctrlKey && !e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")
      && !document.querySelector(".overlay")) {
    e.preventDefault();
    moveFocus(e.key === "ArrowUp" ? -1 : 1);
    return;
  }
  if (state.tab === "today" && !document.querySelector(".overlay") && todayKey(e)) return;
  if (state.tab === "pulls" && !document.querySelector(".overlay") && pullsKey(e)) return true;
  if (state.tab === "calendar" && !document.querySelector(".overlay") && calendarKey(e)) return;
  if (state.tab === "insights" && !document.querySelector(".overlay") && insightsKey(e)) return;
  const issueList = (state.tab === "client" || state.tab === "internal") && !document.querySelector(".overlay");
  if (issueList && !e.metaKey && !e.ctrlKey && !e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
    e.preventDefault();
    stepList(e.key === "ArrowUp" ? -1 : 1);
    return;
  }
  if (issueList && !e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")
      && !target.closest(".tl-pane, [role='tablist']") && foldKey(e.key === "ArrowRight")) {
    e.preventDefault();
    return;
  }
  if (e.metaKey || e.ctrlKey || e.altKey || document.querySelector(".overlay")) return;
  const typed = e.shiftKey ? e.key : e.key.toLowerCase();      // Caps Lock alone gives "P" too
  if (typed === "p" && state.balanceOpen) return;      // one popover at a time
  // preventDefault: the key must not also type into the field it just focused.
  if ((state.tab === "today" || state.tab === "calendar" || issueList) && paneKey(typed)) { e.preventDefault(); return; }

  // An open status or priority menu takes the next digit.
  const pill = document.querySelector<HTMLDetailsElement>("details.pill-menu[open]");
  if (pill && /^[1-9]$/.test(e.key)) {
    pill.querySelectorAll<HTMLButtonElement>(".menu > button")[Number(e.key) - 1]?.click();
    e.preventDefault();
    return;
  }
  // A menu opened with d takes the next digit: only the focused card's menu.
  const open = focusedCard()?.querySelector<HTMLDetailsElement>("details.drop-menu[open]") ?? null;
  if (open && /^[1-9]$/.test(e.key)) {
    const items = open.querySelectorAll<HTMLButtonElement>(".menu > button");
    items[Number(e.key) - 1]?.click();
    e.preventDefault();
    return;
  }
  if (e.key === "Escape" && state.sourcesOpen) { toggleSources(); return; }
  if (e.key === "Escape" && document.querySelector("details.drop-menu[open]")) { closeMenus(); return; }
  if (e.key === "Escape" && state.tab === "inbox" && state.recapOpen) { state.recapOpen = null; render(); focusSelectedRow(); return; }
  if (e.key === "Escape" && backFromSub()) { e.preventDefault(); api.count("key_pane_back"); return; }

  // Only act on a card you can see (a filter may have hidden the focused one).
  const c = focusedCard() ? focusedCandidate() : undefined;
  // A linked card with Drop picked takes 1–6 as the reason.
  if (c && isLinked(c) && linkChoice(c).pick === "drop" && /^[1-6]$/.test(e.key)) {
    linkChoice(c).reason = DROP_REASONS[Number(e.key) - 1].value;
    render();
    return;
  }
  if (e.repeat && (e.key === "a" || e.key === "m" || e.key === "n" || e.key === "R" || (e.key === "d" && c?.kind === "stale"))) return;     // holding the key must not decide the next card too
  if (!c && state.tab === "inbox" && /^[adexXmRLP]$/.test(e.key)) return;      // these act on a card
  switch (e.key) {
    case "?": showShortcuts(); break;
    case "t": nextTheme(); renderHeader(); settingsCtx.rerender(); break;
    case "r": toggleSources(); break;
    case "v":
      if (state.tab === "client" || state.tab === "internal") {
        const sec = activeDisplaySection();
        const cfg = state.display[sec];
        const hasMs = sec === "project" && milestonesOf(state.pickedProject).length > 0;
        const primary = resolveGroup(cfg.group, sec, hasMs, currentSides().client_side);
        const first: GroupBy = sec === "project" ? (hasMs ? "milestone" : "status") : sec === "client" ? "client" : "project";
        cfg.group = primary === "status" ? first : "status";
        api.count(`group_${cfg.group}`);
        if (cfg.subGroup === cfg.group) cfg.subGroup = "none";
        saveDisplay(sec);
        render();
      } else if (state.tab === "today" && state.waitingOpen) {
        groupWaiting(!state.waitingByPerson);
      } else if (state.tab === "today") {
        const at = TODAY_SORTS.findIndex(([id]) => id === state.todaySort);
        setTodaySort(TODAY_SORTS[(at + 1) % TODAY_SORTS.length][0]);
      }
      break;
    case "/": e.preventDefault(); document.querySelector<HTMLInputElement>(".filter")?.focus(); break;
    case "c": e.preventDefault(); capture(); break;
    case "j": if (state.tab === "inbox") moveFocus(1); else if (issueList) stepList(1); break;
    case "k": if (state.tab === "inbox") moveFocus(-1); else if (issueList) stepList(-1); break;
    case "a": if (c) decide(c); break;
    case "m":     // shows the Merge plan first; with Merge selected, merges
      if (!c || !isLinked(c)) return;
      if (linkChoice(c).pick === "merge") void merge(c);
      else { linkChoice(c).pick = "merge"; render(); }
      break;
    case "x": if (c) toggleSelect(c.id); break;
    case "X": if (e.shiftKey && c) toggleMeeting(c.id); break;      // Caps Lock alone gives "X" too
    case "n": {
      const copy = document.querySelector<HTMLElement>(".ib-pane [data-copy]");
      if (!copy) return;
      copy.click();
      break;
    }
    case "N": if (!e.shiftKey || state.tab !== "inbox" || !nextRecap()) return; break;      // Caps Lock alone gives "N" too
    case "R": if (!e.shiftKey || !c || !makesNewIssue(c)) return; void replied(c); break;      // Caps Lock alone gives "R" too
    case "e": if (c) { e.preventDefault(); focusedCard()?.querySelector<HTMLInputElement>(".title-input")?.focus(); } break;
    case "g":
      if (issueList) {
        e.preventDefault();
        state.displayOpen = !state.displayOpen;
        render();
        if (state.displayOpen) document.querySelector<HTMLElement>('[data-focus="ds-group"]')?.focus({ preventScroll: true });
        else document.querySelector<HTMLElement>('[data-focus="ds-trigger"]')?.focus({ preventScroll: true });
      }
      break;
    case "d":
      if (c && c.kind === "stale") { void drop(c, "other"); }
      else if (c && isLinked(c)) { linkChoice(c).pick = "drop"; render(); }
      else if (c) { closeMenus(); const m = focusedCard()?.querySelector<HTMLDetailsElement>("details.reason-menu"); if (m) m.open = true; }
      break;
    case "L": case "P":         // Caps Lock alone gives "L" too; preventDefault: the key must not type into the filter
      if (e.shiftKey && c) { e.preventDefault(); focusedCard()?.querySelector<HTMLElement>(`[data-pane="${PANE_KEYS[e.key]}"]`)?.click(); }
      break;
    default: return;
  }
  return true;
}

document.addEventListener("keydown", (e) => {
  if (menuKey(e)) return;
  const page = state.tab, taken = e.defaultPrevented;      // an open menu or box took the key before the page
  const used = pressKey(e) || e.defaultPrevented;
  const event = keyEvent(page, e);
  // The window zooms on its own, so the page cannot see that its key worked.
  if (event && !taken && !e.repeat && (used || event === "key_zoom")) api.count(event);
});

// ---- start ----------------------------------------------------------------------------------
async function start() {
  setLocale(await macLocale());
  const given = await startTab(), tab = savedName(given);
  state.tab = TAB_ORDER.find((t) => t === tab) ?? state.tab;      // a tab this version still has
  document.querySelector("#app")!.replaceChildren(h("aside", { class: "sidebar" }), sidebarEdge(), h("main", {}),
    h("div", { class: "vh sweep-live", role: "status" }),       // the sidebar's sweep line, for a screen reader
    h("div", { class: "toasts", role: "status", "aria-atomic": "false" }));
  if (demoUrl) {
    document.documentElement.classList.add("demo");
    document.body.prepend(h("div", { class: "demo-strip", role: "region", "aria-label": "Demo" },
      h("strong", {}, "Demo data"), h("span", {}, "Every name and task here is fictional. Nothing goes to Linear."),
      h("button", { type: "button", class: "link-btn", onclick: () => void leaveDemo() }, "Leave demo")));
    addEventListener("demo-link", () => toast("Links do not open in the demo."));
    planTour();
  }
  setupSidebar({ rerender: renderHeader });
  render();
  try {
    await waitForBackend();
    if (given === "demo") return await startDemo();
  } catch (e) {
    state.error = e instanceof ApiError ? e.message : String(e);
    render();
    return;
  }
  // Before the slow reads below: a page picked during them has its own count.
  countPage();
  api.count(`theme_${currentTheme()}`);
  // A new user sets up first: no working Linear key, or no team. If the check fails, the app opens as usual.
  const setup = await api.setup().catch(() => null);
  if (setup && needsSetup(setup)) {
    const app = document.querySelector<HTMLElement>("#app")!;
    app.classList.add("setup-mode"); app.replaceChildren();
    void showSetup(app, setup);
    return;
  }
  // Daylight theme: a location from config.toml, if set; otherwise it stays on the time zone.
  onDaylightPhase(() => renderHeader());
  // The sweep's schedule (for "next 12pm"), and Settings → Linear for the Inbox cards.
  const settingsRead = loadSettings().then(() => { if (editing()) renderHeader(); else render(); });
  api.daylight().then(({ location }) => {
    setDaylightLocation(location);
    if (currentTheme() === "daylight") { applyTheme(); renderHeader(); }
  }).catch(() => undefined);
  onDesktopEvent("capture", () => {
    api.count("capture_from_anywhere");
    if (state.tab !== "inbox") api.count("page_inbox");
    forgetStart(); state.tab = "inbox"; render(); captureInput.focus();
  });
  onDesktopEvent("run-now", () => void runNow());
  onDesktopEvent("open-today", () => goTab("today"));
  watchForUpdates(() => { if (state.tab === "settings" && !editing()) settingsCtx.rerender(); else renderHeader(); });
  await settingsRead;            // the sides decide which tabs show
  await refresh(true);
  if (isTourDue()) showTour();
  if (currentSides().dev_tools) void loadPulls();          // for the sidebar's count
  pollWhileRunning();
  setInterval(() => void refresh(state.tab !== "inbox").then(pollWhileRunning), 60_000);
  window.addEventListener("focus", () => void refresh(state.tab !== "inbox", "reload").then(pollWhileRunning));
}

void start();
