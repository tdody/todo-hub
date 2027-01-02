// Talks to the local Python backend. The Rust shell started it and knows its port and token.
import { invoke } from "@tauri-apps/api/core";
import type { Category } from "./avatars";
import { DEMO, demoUrl } from "./demo";
import type { UsageEvent } from "./usage";

export type Source = "slack" | "gmail" | "grain" | "calendar" | "linear" | "github" | "hubspot" | "manual";
export type Signal =
  | "ask" | "commitment" | "action_item" | "deadline" | "manual" | "waiting_on" | "done" | "update" | "followup"
  | "meeting_prep" | "review_request" | "mention" | "marked"
  | "stale_close" | "stale_redate" | "stale_lower" | "stale_ping";
export type Kind = "task" | "waiting" | "close" | "comment" | "stale" | "followup";

export type DropReason = "not_mine" | "already_done" | "noise" | "duplicate" | "delegated" | "other";

/** The draft recap of a call, until you copy or dismiss it. */
export interface Recap {
  meeting_id: string;
  title: string;
  who: string | null;
  source_url: string;
  text: string;
  created_at: string;
}

export interface MuteKey {
  kind: "sender" | "channel" | "repo";
  source: Source;
  value: string;
  label: string;
}

export interface MuteRule extends MuteKey {
  id: number;
  created_at: string;
  blocked: number;
  last_blocked_at: string | null;
}

export interface Link {
  url: string;
  title: string;
}

export interface Subtask {
  title: string;
  due_date: string | null;
}

export interface Teammate {
  id: string;
  name: string;
}

/** A card approved or dropped recently (the Inbox's "Recently decided"). */
export interface DecidedItem {
  id: number;
  title: string;
  status: "approved" | "dropped";
  kind: Kind | null;
  drop_reason: DropReason | null;
  drop_note?: string | null;
  decided_at: string;
  source: Source;
  source_url: string | null;
  who: string | null;
  client_label: string | null;
  linear_identifier: string | null;
  linear_url: string | null;
  replied: 0 | 1;                 // 1: Replied, approved with no Linear issue
  delegate: string | null;        // the teammate the issue was delegated to
  target_issue: string | null;
  why: string | null;
}

export interface Candidate {
  id: number;
  run_id?: number | null;      // the sweep or capture that proposed it
  source: Source;
  source_id: string;
  source_url: string | null;
  title: string;
  signal: Signal;
  why: string | null;
  excerpt: string | null;
  who: string | null;
  client_label: string | null;
  /** A client label to create on approve: a customer with no label yet. Never set with client_label. */
  new_client_label: string | null;
  due_date: string | null;
  priority: number;
  possible_duplicate: string | null;
  /** For a possible duplicate: what to do about it, and why. */
  duplicate_advice: "drop" | "merge" | "new" | null;
  duplicate_reason: string | null;
  /** For a Slack or email ask: a reply the user could send, drafted by the sweep. */
  reply_draft: string | null;
  /** For a meeting prep card: what to know before the meeting, by part ("Last call", "You owe"…). Empty until it is written. */
  prep_brief: Record<string, string>;
  sender: string | null;
  channel: string | null;
  /** What seems to have handled this already: a Linear issue (closed, canceled, or opened by hand), or with "done" a
   *  message that the sweep found: "why" says what it shows. Only "kept" (issues the user said do not cover it) when nothing matches now. */
  handled: Handled | null;
  team_key: string | null;        // the team the sweep recommends for the issue; null: your team
  team_reason: string | null;     // why, in one sentence
  /** What this card could be muted by: its sender, Slack channel or GitHub repo. */
  mute_keys: MuteKey[];
  links: Link[];
  /** The parts of one deliverable: a checklist in the issue's description. */
  steps: string[];
  /** The parts with their own deliverable or due date: sub-issues. */
  subtasks: Subtask[];
  status: "pending" | "approved" | "dropped";
  drop_reason: DropReason | null;
  drop_note?: string | null;
  kind: Kind;
  target_issue: string | null;
  comment: string | null;
  project: string | null;
  milestone: string | null;       // a milestone of the project, by name
  category: string | null;
  linear_identifier: string | null;
  linear_url: string | null;
  replied: 0 | 1;                 // 1: Replied, approved with no Linear issue
  delegate: string | null;        // the teammate the issue was delegated to
  created_at: string;
}

export interface State {
  id: string;
  name: string;
  type: string;
}

export interface IssueLabel {
  name: string;
  color: string | null;
}

export interface Issue {
  id: string;
  identifier: string;
  title: string;
  url: string;
  priority: number;
  estimate?: number | null;
  due_date: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  state: State;
  project: string | null;
  milestone: string | null;
  parent: { id: string; identifier: string; title: string } | null;
  client: string | null;
  labels?: IssueLabel[];
  list: "client" | "internal";
  category: string;
}

export interface Handled {
  identifier?: string;
  title?: string;
  url?: string | null;
  how?: "closed" | "canceled" | "opened" | "updated" | "done";
  at?: string | null;
  why?: string;
  kept?: string[];
}

export interface IssuePreview extends Issue {
  assignee: string | null;
  description: string;
  description_truncated: boolean;
  comment_count: number;
  comments: { author: string; created_at: string | null; body: string }[];
  sub_issues: SubIssue[];
}

export interface AgendaEvent {
  start: string;          // HH:MM, the Mac's time zone
  end: string | null;
  title: string;
  link: string | null;
  external: boolean;
}

export interface Brief {
  day: string;
  next_day: string;
  /** Saved by the first sweep of the day; null until then. */
  agenda: AgendaEvent[] | null;
  agenda_run: RunState | null;
  /** False with the Calendar source off. */
  reads_calendar: boolean;
  /** From the out-of-office events in the calendar: the days that wait for an answer on Today. */
  suggested_days_off: DayOff[];
  /** The next working day's calendar, also saved by the first sweep of the day; null until then. */
  next_agenda: AgendaEvent[] | null;
  /** The working days left in this week, today first, each with its calendar (null until the sweep reads it). */
  week: { day: string; agenda: AgendaEvent[] | null }[];
  /** Claude's estimate of the work left on an issue, in minutes, by identifier. */
  estimates: Record<string, number>;
  completed_today: Issue[];
  waiting_state: string;
  error: string | null;
  /** Claude's plan for today (saved by the first morning sweep or by Re-plan); null until then. */
  plan: DayPlan | null;
  /** Today's latest Re-plan run: running, or how it ended. */
  plan_run: RunState | null;
  /** Claude's wrap-up of today (written by the 4 PM sweep or by Redo); null until then. */
  wrapup: Wrapup | null;
  /** Today's latest wrap-up Redo run: running, or how it ended. */
  wrapup_run: RunState | null;
  /** Claude's note for the rest of the day (written by the first sweep from noon, or by Redo); null until then. */
  note: DayNote | null;
  /** Today's latest note Redo run: running, or how it ended. */
  note_run: RunState | null;
  /** The next working day's Today list (issue ids, in order): what the wrap-up moved there. */
  next_today: string[];
  /** This week's weekly check-in draft, rebuilt by each wrap-up when enabled; null otherwise. */
  checkin: Checkin | null;
  /** In the last 2 weeks of a quarter, with Weekly check-in on. */
  mission_wrapup: MissionWrapup | null;
}

/** GET /api/yesterday: the morning cover's moons, oldest touch first. */
export interface Yesterday {
  day: string;                                   // the last working day
  issues: { issue_id: string; touched_at: string | null; next: string | null }[];
  error: string | null;                          // Linear could not be read: no moons
}

export type RunState = { id: number; status: string; error: string | null; started_at: string; finished_at: string | null };

export interface Wrapup {
  day: string;
  made_at: string;
  summary: string;
  items: { identifier: string; action: "carry" | "move" | "ask" | "close"; why: string; move_to?: string; message?: string }[];
  start_with: { identifier: string; why: string } | null;
  notes: string[];
}

export interface Checkin {
  week: string;
  through: string;
  made_at: string;
  work: { mission: string; items: string[] }[];
  next_week: string[];
  review: string[];
  health: { mission: string; status: "on_track" | "at_risk" | "off_track"; why: string }[];
}

export interface MissionDraft {
  quarter: string;
  made_at: string;
  missions: { mission: string; items: string[] }[];
  /** The link of each closed issue that the draft names. */
  links: Record<string, string>;
}

export interface MissionWrapup {
  quarter: string;
  draft: MissionDraft | null;
}

/** Claude's text marks each issue it names as `[label](ENG-123)`; the app shows those as chips. */
export interface DayPlan {
  day: string;
  made_at: string;
  headline: string;
  summary: string;
  /** The last working day in a sentence or two; plans made before the recap existed have none. */
  recap?: string;
  picks: { identifier: string; why: string; minutes: number }[];
  set_aside: { identifier: string; action: "move" | "ask" | "clear_date"; why: string; move_to?: string; message?: string }[];
}

export interface DayNote {
  day: string;
  made_at: string;
  headline: string;
  summary: string;
}

/** A due date moved later: both dates set, the new one after the old. */
export interface Slip {
  identifier: string;
  title: string;
  url: string | null;
  due_date: string | null;
  client: string | null;
  count: number;        // times pushed
  days: number;         // total days pushed
  changes: { from: string; to: string; at: string | null; by: string | null }[];
}

export interface Slips {
  slips: Record<string, Slip>;    // by issue id; only issues pushed at least once
  checked: number;                // open issues with a due date that were looked at
  error: string | null;
}

/** Per week, Monday to Sunday: your pull requests merged, and others' you reviewed. Lines added
 *  and removed by the ones merged this week and last week. */
export interface PullWeeks {
  /** ``merge_hours``: the hours from creation to merge of each pull request merged that week. ``lines``: added and
   *  deleted by them, for each repository. */
  weeks: { week: string; merged: number; reviewed: number; merge_hours: number[]; lines: { repo: string; additions: number; deletions: number }[] }[];
  error: string | null;
}

/** A project milestone, from Linear. ``next`` is the first one that is not done. */
export interface Milestone {
  id: string;
  name: string;
  target_date: string | null;
  progress: number;               // 0-100, everyone's issues; Linear counts started ones in part
  done: boolean;
  next: boolean;
}

export interface Meta {
  team_key: string;
  teams: CardTeam[];                  // the teams a card can go to: yours first, then Settings → Linear's other teams
  viewer_name: string;            // the Linear key's owner: whose tasks the sweep looks for
  states: State[];
  client_labels: string[];
  projects: string[];
  milestones: Record<string, Milestone[]>;   // by project name, in Linear's order: the projects of your open issues
  priorities: { value: number; name: string }[];
  sources: Source[];
  todo_state: string | null;      // the status a new or reopened sub-issue gets; null if the team has none
  done_state: string | null;      // the completed status Mark done and a ticked sub-issue get; null if the team has none
  periscope: boolean;             // app.periscope_url is set: Start in periscope is on
  claude_code: boolean;           // Settings lists a repo: Start in Claude Code is on
  claude_desktop: boolean;        // Claude Desktop is installed: Start in Claude Desktop is on
  cursor: boolean;                // Cursor is installed: Start in Cursor is on when Settings also lists a repo
  antigravity_cli: boolean;       // agy is installed: Start in Antigravity CLI is on when Settings also lists a repo
  antigravity_desktop: boolean;   // the Antigravity app is installed: Start in Antigravity Desktop is on
  agent_short_name?: string;
}

export interface Team {
  id: string;
  key: string;
  name: string;
  private: boolean;
}

/** A team a card can go to. `other_members`: who else sees an issue in a private team other than yours. */
export interface CardTeam extends Team {
  other_members: string[];
}

/** Settings → Linear: where an approved task goes and what it shows. */
export interface LinearSettings {
  team_key: string;
  other_team_keys: string[];      // the teams a card can go to, after your team
  quote_excerpt: boolean;         // the issue quotes the card's excerpt; off, it only links to the source
  due_today: boolean;             // a task with no date is due the day it is approved; off, it has none
  todo_state: string;             // statuses by name, as saved: your team may not have them (see Meta.todo_state)
  waiting_state: string;
  done_state: string;
  followup_days: number;          // working days before a "waiting on" item is due
  default_priority: number;       // 0 none, 1 urgent … 4 low
  label_types: Record<string, Category>;   // your team's labels, in lower case, and the task type of each
}

/** What the first-run setup checks (GET /api/setup). */
export interface SetupState {
  linear: { state: "ok" | "missing" | "refused" | "unreachable"; viewer_name: string | null; error: string | null };
  team_key: string;                  // "" until a team is chosen
  claude_code: { path: string | null; signed_in: boolean; email: string | null; org: string | null };
  claude_desktop: boolean;
  gh: { needed: boolean; state: "ok" | "signed_out" | "missing" | null };   // null when Dev tools are off
  agent?: AgentProvider;
  antigravity?: { path: string | null; installed: boolean; ready: boolean; detail?: string };
}

/** The setup shows in place of the app: no working Linear key, or no team. Linear being down is not a reason. */
export function needsSetup(s: SetupState): boolean {
  return s.linear.state === "missing" || s.linear.state === "refused" || !s.team_key;
}

export interface SourceStatus {
  source: Source;
  ok: boolean;
  detail: string | null;
  items_scanned: number | null;
}

export interface Run {
  id?: number;
  trigger?: string;
  added?: number;
  started_at?: string;
  finished_at?: string | null;
  status?: "running" | "ok" | "error";
  error?: string | null;
  cost_usd?: number | null;
  num_turns?: number | null;
  sources?: SourceStatus[];
  /** A one-source sweep ("Check now"): which source it read. Absent or null for a full sweep. */
  scope?: Source | null;
  /** Each enabled source's latest report across sweeps, and when it last worked. */
  source_overview?: SourceOverview[];
  /** This week's cost against the weekly cap. Only on the latest sweep. */
  week_cost?: WeekCost;
}

/** A source the sweep skipped on purpose reports ok, with a note that starts "Off:" (GitHub without gh). */
export const isOff = (s: { ok: boolean | null; detail: string | null }): boolean =>
  s.ok === true && !!s.detail?.startsWith("Off:");

export interface SourceOverview {
  source: Source;
  ok: boolean | null;          // null: never reported
  detail: string | null;
  at: string | null;           // start of the sweep that made the latest report
  last_ok_at: string | null;
  fail_streak?: number;        // how many of its latest reports failed in a row
  failing_since?: string | null;
  stopped?: boolean;           // the last sweep stopped at the card limit: the next one reads on (not an error)
}

export type SourceState = "on" | "paused" | "removed";

export interface SettingsSource {
  key: Exclude<Source, "manual">;
  name: string;
  reads: string;               // what it looks for, one line
  via: string;                 // "claude.ai connector", "gh command", ...
  state: SourceState;
  status: SourceOverview | null;
  prompt: SourcePrompt | null;   // its part of the sweep prompt; null for GitHub, which Claude never reads
}

/** A source's part of the sweep prompt: the text the sweep sends, the default, and what each {placeholder} is now. */
export interface SourcePrompt {
  text: string;
  default: string;
  values: Record<string, string>;
  after: string;             // what TodoHub adds after the prompt, which no prompt can leave out; "" for none
  custom: boolean;           // the text is yours, not the default
  default_changed: boolean;  // a release changed the default after this custom prompt was saved
  saved_for_agent?: AgentProvider | null;
}

export type AgentProvider = "claude" | "antigravity";

export interface AgentModelOption {
  value: string;
  label: string;
}

export interface AgentOption {
  key: AgentProvider;
  name: string;
  short_name: string;
  summary: string;
  models: AgentModelOption[];
}

export interface AgentSourceStatus {
  ready: boolean;
  via: string;
  detail: string | null;
  server?: string | null;
}

export interface AgentStatus {
  installed: boolean;
  ready: boolean;
  path?: string | null;
  email?: string | null;
  org?: string | null;
  detail: string;
  models?: AgentModelOption[];
  sources: Record<string, AgentSourceStatus>;
}

export interface AgentSettings {
  provider: AgentProvider;
  short_name: string;
  models: Record<AgentProvider, string>;
  options: AgentOption[];
  claude_path: string;            // "claude": the one on the PATH
}

export interface AgentStatusResponse {
  statuses: Record<AgentProvider, AgentStatus>;
}

/** Settings → Schedule → Days off: the first and the last day, as YYYY-MM-DD. */
export interface DayOff { start: string; end: string }

export interface Schedule {
  every: number;               // hours between sweeps
  start: number;               // first sweep (hour)
  end: number;                 // last possible sweep (hour)
  days: "weekdays" | "every day";
  hours: number[];             // the hours it runs at
  days_off: DayOff[];
  plan_hour: number | null;    // the run that writes the morning plan
  note_hour: number | null;    // the run that writes the midday note
  wrapup_hour: number | null;  // the run that writes the wrap-up
  installed: boolean;          // the Mac schedule is set up
  supported: boolean;
}

/** Settings → Schedule: working hours and lunch, plus derived plan/note/wrap-up/dusk hours. */
export interface WorkdaySettings {
  start: string;               // HH:MM, e.g. "08:30"
  end: string;                 // HH:MM, e.g. "18:00"
  lunch_start: string;         // HH:MM, e.g. "12:00"
  lunch_minutes: number;       // 0 = no lunch
  plan_start_hour: number;
  plan_end_hour: number;
  note_hour: number;
  wrapup_hour: number;
  dusk_hour: number;
  morning_notice_hour: number;
}

/** What every run cost this week (from Monday, local time) against the weekly cap (Settings → Schedule). */
export interface WeekCost {
  week_usd: number;
  weekly_cap: number | null;      // null = no cap
  paused: string | null;          // why sweeps don't run, once the cost reaches the cap
}

/** A row of the estimate (backend hours.py): a ticket, a folder with prompts on no ticket, or hours you gave. */
export interface HoursRow {
  identifier: string;             // "" for a folder
  folder: string;                 // "" for a ticket
  title: string;
  client: string;                 // a client label, "Internal" or "No ticket"
  project: string | null;
  kind: "measured" | "assumed" | "answer";
  hours: number;
  prompts: number;
}

/** For the hours step: a day's estimate, the hours you gave for it, and its meetings with people from outside. */
/** A row of the report: a day's row with your answer applied. */
export interface ReportRow extends HoursRow { day: string; confirmed: boolean }

/** For Insights → Time: the rows of a period with your answers applied. */
export interface ClientMeeting { day: string; start: string | null; end: string | null; url: string | null }
/** The dates in the header of a client, from the cards that TodoHub has. */
export interface ClientDates {
  next_meeting: ClientMeeting | null;
  last_meeting: ClientMeeting | null;
  notes: { day: string; url: string | null } | null;                    // the last call in Grain, and the day that the sweep read it
  deal: { day: string; title: string; url: string | null } | null;      // the first HubSpot deal of the client that closes or renews
  renewal: string | null;                                               // from the brief of its last prep card that has one
}

export interface HoursReport {
  rows: ReportRow[];
  answered: string[];                  // the days with an answer
  folders: Record<string, string>;     // folder -> the client you chose for it and the folders in it
  error: string | null;                // why the estimate could not be brought up to date; the rows are the stored ones
}

export interface HoursDay {
  rows: HoursRow[];
  answers: Record<string, number>;     // client -> hours
  meetings: AgendaEvent[];
  error: string | null;                // why the day could not be estimated now; the rows are the stored ones
}

export interface Initiative {
  id: string;
  name: string;
  status: string;
}

/** Settings → You → Your work. Internal (the issues with no client label) is always on. */
export interface Sides {
  client_side: boolean;           // the Client tab, the client balance and meeting prep; off, every issue is Internal
  dev_tools: boolean;             // Pull requests, GitHub review cards, and Start in periscope, Claude Code, Cursor and Antigravity CLI
  hours: boolean;                 // an estimate of your hours by client, and the hours step in Wrap my day
  weekly_checkin: boolean;        // draft a weekly check-in during the afternoon wrap-up (off by default)
  missions_initiative: string;    // Linear initiative name or id to group weekly check-in work by; "" = by project
  client_target: number;          // the % of closed issues that should be client work; 0 = no target
}

export type NotificationMode = "each" | "digest" | "off";

/** Settings → Notifications: delivery mode, per-kind toggles, and daily digest hour (6..21). */
export interface NotificationSettings {
  mode: NotificationMode;
  sweep: boolean;
  morning: boolean;
  evening: boolean;
  source_fail: boolean;
  digest_hour: number;
}

export interface AppSettings {
  sources: SettingsSource[];
  every_source: SourcePrompt;     // rules Claude reads after the prompts of all sources; empty by default
  team_rule: SourcePrompt;        // Settings → Linear → Team rule: when a card goes to a team other than yours
  schedule: Schedule;
  workday: WorkdaySettings;
  cost: WeekCost;
  daylight: { place: string; latitude: number | null; longitude: number | null };
  about_me: string;               // Settings → You → About you, else sweep.about_me in config.toml
  slack_groups: string[];         // Settings → You → Slack groups: "@data-team", the groups that include you
  slack_saved: boolean;           // Settings → Sources → Slack: a card for each message you save for Later
  gmail_starred: boolean;         // Settings → Sources → Gmail: a card for each email you star
  meeting_prep: boolean;          // Settings → Sources → Calendar: a prep card for each meeting with people from outside
  client_logos: boolean;          // Settings → Appearance: look up client site icons on the web (off by default)
  sides: Sides;                   // Settings → You → Your work
  notifications: NotificationSettings;  // Settings → Notifications
  linear: LinearSettings;
  start: StartSettings;
  agent: AgentSettings;
}

/** A review ticket's PR whose GitHub repo is the origin of a periscope repo. */
export interface PeriscopePr {
  number: number;
  label: string;                                // "acme/api#812"
  url: string;
  repos: string[];                              // periscope's repos whose origin is the PR's repo
  branch_worktrees: string[];                   // the ones with a worktree already on pr-<N>
  prompt: string;                               // the review prompt, filled in for this PR
}

/** Settings → Repos and prompts. */
export interface StartSettings {
  repos: { repo: string; label: string }[];   // absolute top folders; the label shows ~
  code_prompt: string;                        // a start in periscope or in a worktree
  review_prompt: string;                      // Review in To review, and Start in periscope for a review ticket's PR
  chat_prompt: string;                        // a start in a desktop app
  periscope_url: string;                      // where periscope listens; "": off
  session_comment: boolean;                   // Start in periscope and Start in Claude Code add a comment to the issue
  default_code_prompt: string;
  default_review_prompt: string;
  default_chat_prompt: string;
}

/** An issue's newest Claude session, from its session comment, or from todohub.db when the comment is off. */
export interface PeriscopeSession {
  id: string;
  created: string;                              // the comment's createdAt, ISO
  email: string | null;                         // the Claude account; null when the comment says unknown
}

/** The Agent row: the agents that periscope can start on this Mac, A to Z, and the one to select. */
export interface AgentRow {
  agents: { key: AgentProvider; name: string }[];
  agent: AgentProvider;
}

/** A start in periscope or in a worktree: what the popover shows first. Only periscope sends the Agent row. */
export interface StartOptions extends Partial<AgentRow> {
  repos: { repo: string; label: string }[];   // periscope's repos, or the Settings repos
  repo: string | null;                          // the one to select first
  hint: string;                                 // why: "Remembered for Pipelines.", or ""
  branch: string;                               // Linear's branch name
  branch_worktrees: string[];                   // repos with a worktree already on that branch
  prompt: string;                               // the code prompt, filled in
  prs?: PeriscopePr[];                          // periscope only: a review ticket's PRs; empty for other tickets
  pr_hint?: string;                             // periscope only: "No periscope repo has acme/web as its origin. …", or ""
  session?: PeriscopeSession | null;            // periscope only: the issue's newest session, or null
}

/** Where a start popover sends the work: an agent in periscope, or the worktree in Claude Code, Cursor or Antigravity CLI. */
export type StartTarget = "periscope" | "claude-code" | "cursor" | "antigravity-cli";

/** An app that a start opens with no popover: Claude Desktop with the chat prompt in a new chat, Antigravity Desktop with it copied. */
export type DesktopTool = "claude-desktop" | "antigravity-desktop";

/** Review in To review: what its popover shows first. */
export interface PullStartOptions {
  issue: { identifier: string; title: string } | null;    // the one that the PR's row shows, as Linear gives it
  issue_hint: string;                           // why the prompt leaves the row's issue out, or ""
  prompt: string;                               // the review prompt, filled in; for your PR's branch, the code prompt or ""
  targets: Partial<Record<StartTarget, PullStartTarget>>;   // only the ones that are on; for your PR's branch, periscope
}

/** Only periscope's has the Agent row. */
export interface PullStartTarget extends Partial<AgentRow> {
  repos: { repo: string; label: string }[];     // the ones whose origin is the PR's repo
  branch_worktrees: string[];                   // the ones with a worktree already on pr-<N>, or on your PR's branch
  error: string;                                // periscope's, when its repos cannot be read; else ""
}

/** A Claude in periscope on a branch of a repo whose origin is on GitHub. */
export interface PeriscopeClaude {
  repo: string;                                 // "owner/name" of the origin, as git gives it
  branch: string;
  pid: string;
}

export interface PeriscopeStart {
  mode: "spawned" | "existing" | "resumed";     // existing: the agent was already on the branch; resumed: the issue's session
  pid: string;                                  // periscope always gives the pane's id
  agent?: "claude" | "antigravity";             // the pane's agent; an older periscope sends none, as it starts only Claude
  warnings: string[];                           // periscope's warning, and why the session comment was not added; usually empty
}

export interface ClaudeCodeStart {
  path: string;                                 // the worktree
  reused: boolean;                              // it was already on the branch
  session_id: string;
  warnings: string[];                           // a fetch that failed, no origin/HEAD, a comment Linear refused; usually empty
}

/** The worktree that a start opened. */
export type WorktreeStart = Omit<ClaudeCodeStart, "session_id">;

export interface RateCell {
  approved: number;
  dropped: number;
  rate: number | null;
}

export interface SignalRate {
  signal: string;
  approved: number;
  dropped: number;
  rate: number | null;
  top_drop_reason: string | null;
  drop_reasons: Record<string, number>;
}

export interface Waiting {
  since: Record<string, string>;                                      // your issues in the waiting status, by id
  delegated: (Issue & { delegate: string; delegated_at: string })[];  // the open issues you gave to a teammate
}

export interface ApprovalStats {
  weeks: { week: string; sources: Record<string, RateCell>; missed: Record<string, number> }[];
  drop_reasons: Record<string, number>;
  signals: SignalRate[];
}

export interface DigestIssue {
  identifier: string;
  title: string;
  client: string | null;
  url: string | null;
  list: "client" | "internal";
  due_date: string | null;
  completed_at: string | null;
}

export interface DigestRec {
  text: string;
  action: "open" | "tab";
  label: string;
  url?: string | null;
  tab?: "inbox" | "client" | "internal";
  issues?: string[];     // identifiers to highlight on that tab
}

/** One week written out; see backend digest.py for how each number is counted. */
export interface Digest {
  week: string;          // Monday, YYYY-MM-DD
  week_end: string;      // Sunday
  current: boolean;
  headline: string;
  closed: { total: number; client: number; internal: number; client_share: number | null; prev_total: number; target: number | null };
  wins: DigestIssue[];
  slipping: { identifier: string; title: string; client: string | null; url: string | null; count: number; days: number; due_date: string | null }[];
  slips_error: string | null;
  overdue: DigestIssue[];
  inbox: { approved: number; dropped: number; by_source: Record<string, { approved: number; dropped: number }>; noisy: string | null };
  sweeps: { runs: number; cost_usd: number };
  recommendations: DigestRec[];
}

export interface BalanceStats {
  weeks: { week: string; client: number; internal: number; client_share: number | null }[];
  target: number | null;      // the client share to aim for; null: none set, or no Client side
}

/** For Wrap my day. A source that cannot be read gives null counts and its error, and no stars. */
export interface TodayStats {
  opened: number | null;
  linear_error: string | null;
  reviewed: number | null;
  merged: number | null;
  github_error: string | null;
  stars: Star[] | null;           // this week's, for the night sky; null when neither source can be read
}

/** A star of the night sky: an issue closed or a pull request merged this week. Its group is a client, a project
 *  or a repo, or null (no project); its weight is the issue's priority or the pull request's lines changed. */
export interface Star {
  kind: "closed" | "merged";
  group: string | null;
  at: string;
  ref: string;
  title: string;
  weight: number;
}

export interface IssueWeeks {
  /** ``close_days``: the days from creation to completion of each issue completed that week. ``due_closed``: the ones
   *  completed that week that had a due date; ``on_time``: the ones of them completed on or before it. */
  weeks: { week: string; opened: number; closed: number; still_open: number; close_days: number[]; due_closed: number; on_time: number }[];
}

export type ByList<T> = { all: T; client: T; internal: T };

/** My issues per week: all of them, the ones of each list, the ones of each client (null: no client), and the
 *  Internal ones of each project (null: no project). */
export type IssueStats = ByList<IssueWeeks> & {
  clients: ({ client: string | null } & IssueWeeks)[];
  projects: ({ project: string | null } & IssueWeeks)[];
};

/** What every run in a range of weeks cost. ``first_run``: the day of the first recorded run. */
export interface RangeCost {
  usd: number;
  first_run: string | null;
}

export interface CandidateEdit {
  title?: string;
  client_label?: string | null;
  due_date?: string | null;
  priority?: number;
  steps?: string[];
  subtasks?: Subtask[];
  comment?: string;
  project?: string | null;
  milestone?: string | null;
  reply_draft?: string;
  category?: string | null;
}

export interface ApproveIn extends CandidateEdit {
  for_today?: boolean;     // also put the issue on today's Today list
  team_key?: string;       // the team the issue goes in; unset: the one the sweep recommends, else yours
  delegate_id?: string;    // a teammate's Linear user id: the issue is theirs, and you follow it
  stale_action?: "close" | "cancel" | "redate" | "lower_priority";
}

export interface ApproveResult {
  candidate: Candidate;
  issue: Issue;
  subtasks: Issue[];
  warnings: string[];
  /** The client label that approve created first, if any. */
  created_label: string | null;
}

export interface IssueEdit {
  state_id?: string;
  priority?: number;
  due_date?: string | null;
  title?: string;
  /** Markdown; empty clears it. */
  description?: string;
  /** A client label's name; null makes it an Internal issue. */
  client?: string | null;
  /** An open project's name; null takes it out of its project (and its milestone). */
  project?: string | null;
  /** A milestone of the issue's project, by name; null takes it out of its milestone. */
  milestone?: string | null;
}

/** A sub-issue in the reading pane, with its own sub-issues: two levels under the pane's issue. */
export interface SubIssue extends Issue {
  assignee: string | null;
  sub_issues: SubIssue[];
}

/** An open issue that blocks one of yours. */
export interface Blocker {
  identifier: string;
  title: string;
}

export interface TodayItem {
  issue_id: string;
  position: number;
  event_start: string | null;
  event_minutes: number | null;
  event_link: string | null;
}

export interface Today {
  day: string;
  items: TodayItem[];
}

/** An open pull request, from GitHub (backend pulls.py). Bots' comments and reviews are left out. */
export interface PullRequest {
  number: number;
  title: string;
  url: string;
  repo: string;                    // "owner/name"
  author: string;
  stage: "draft" | "in_review" | "changes_requested" | "approved";
  created_at: string;
  updated_at: string;
  additions: number;
  deletions: number;
  base: string;                    // branch names
  head: string;
  conflicts: boolean;
  ci: { state: "failing" | "running" | "passing" | "none"; total: number; done: number;
        failing: { name: string; seconds: number | null; url: string | null }[] };   // url: the run's log
  comments: number;
  /** Unresolved review threads whose last comment is not yours (of the newest 30). */
  open_threads: number;
  threads_unread: number;          // older threads than the newest 30
  threads: { author: string; path: string; line: number | null; at: string; text: string }[];
  reviewers: { login: string; state: "waiting" | "approved" | "changes_requested" | "commented"; at: string | null }[];
  /** Linear identifiers named in the branch or the title, e.g. "ENG-646". */
  refs: string[];
  /** Yours only: the pull request this one is built on (its base branch is that one's branch). */
  stacked_on?: number | null;
  asked_at: string;                // when your review was asked for
  reviewed_at: string | null;      // when you last reviewed it
}

export interface Pulls {
  login: string | null;
  mine: PullRequest[];
  review: PullRequest[];
  reviewed: PullRequest[];         // you reviewed them, and they do not ask for your review now
  hidden: Record<"mine" | "review", PullRequest[]>;   // the ones you hid from each list
  mine_total: number;              // GitHub's count; more than mine.length when some were not read
  review_total: number;
  reviewed_total: number;
  read_at: string | null;          // the last good read
  error: string | null;            // why the last read failed
  error_at: string | null;
}

interface BackendInfo {
  url: string;
  token: string;
  error: string | null;
}

let backend: BackendInfo | null = null;

export class ApiError extends Error {}

async function info(): Promise<BackendInfo> {
  if (!backend) backend = await invoke<BackendInfo>("backend_info");
  if (backend.error) throw new ApiError(backend.error);
  return demoUrl ? { ...backend, url: demoUrl } : backend;
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  await waitForBackend().catch(() => undefined);      // the first page asks while the backend starts: it loads, it did not fail
  const b = await info();
  const resp = await fetch(b.url + path, {
    method,
    headers: { "X-TodoHub-Token": b.token, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await resp.text();
  const data = text ? JSON.parse(text) : null;
  if (!resp.ok) throw new ApiError(data?.error ?? data?.detail?.[0]?.msg ?? `HTTP ${resp.status}`);
  return data as T;
}

/** Show the demo in this window. The backend starts another one for it, with the same token. */
export async function startDemo(): Promise<void> {
  api.count("demo");
  const { url } = await call<{ url: string }>("POST", "/api/demo");
  sessionStorage.setItem(DEMO, url);
  location.reload();
}

/** Stop the demo, forget what you did in it, and show your own data. */
export async function leaveDemo(): Promise<void> {
  await fetch(`${backend!.url}/api/demo`, { method: "DELETE", headers: { "X-TodoHub-Token": backend!.token } }).catch(() => undefined);
  sessionStorage.clear();
  location.reload();
}

/** An image pasted into Linear, fetched by the backend with the Linear key, as a data: URL (the
 *  app's content policy allows data: images, and the bytes never touch the page as markup). */
export async function linearImage(url: string): Promise<string> {
  const b = await info();
  const resp = await fetch(`${b.url}/api/linear-image?url=${encodeURIComponent(url)}`, { headers: { "X-TodoHub-Token": b.token } });
  if (!resp.ok) {
    const text = await resp.text();
    let msg = `HTTP ${resp.status}`;
    try { msg = JSON.parse(text)?.error ?? msg; } catch { /* not JSON */ }
    throw new ApiError(msg);
  }
  const blob = await resp.blob();
  if (!blob.type.startsWith("image/")) throw new ApiError("That link isn't an image.");
  return new Promise((ok, no) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => no(new ApiError("Couldn't read the image."));
    r.readAsDataURL(blob);
  });
}

/** The backend answered after launch. */
export let backendUp = false;
let started: Promise<void> | null = null;

/** Wait for the backend to answer, for up to ~15 seconds after launch. Everyone waits for the same start. */
export const waitForBackend = (): Promise<void> => started ??= untilUp();

async function untilUp(): Promise<void> {
  const b = await info();
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(b.url + "/api/health");
      if (r.ok) { backendUp = true; return; }
    } catch {
      if (demoUrl) return leaveDemo();        // it answered before this page used it, so it has stopped
      /* else not up yet */
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new ApiError("The backend didn't start. See logs/api.log in the TodoHub settings folder.");
}

/** A setting of a team preset; ``old`` is your value now. */
export interface PresetValue {
  name: string;
  new: string | string[] | Record<string, string> | Pick<Schedule, "every" | "start" | "end" | "days">;
  old?: PresetValue["new"];
}

export const api = {
  /** The deliverables of the quarter, from one run of under a minute. */
  draftMissionWrapup: () => call<MissionDraft>("POST", "/api/mission-wrapup"),
  exportPreset: () => call<{ path: string; values: PresetValue[] }>("POST", "/api/settings/preset/export"),
  /** What the preset changes; ``apply`` saves the changes. */
  importPreset: (preset: unknown, apply: boolean) =>
    call<{ changes: PresetValue[]; same: number; notes: string[] }>("POST", "/api/settings/preset", { preset, apply }),
  undoPreset: () => call<{ ok: boolean }>("POST", "/api/settings/preset/undo"),
  problemReport: () => call<{ text: string; names: string[] }>("GET", "/api/problem-report"),
  /** Count one use of a page, an action or a key, on this Mac only. Nothing waits for it, and its error is ignored.
   *  Before the backend is up it counts nothing: start() then counts the page that shows. */
  count: (event: UsageEvent) => { if (backendUp) void call("POST", "/api/usage", { event }).catch(() => undefined); },
  meta: (refresh = false) => call<Meta>("GET", `/api/meta${refresh ? "?refresh=true" : ""}`),
  /** The open project with this name, added to the team in Linear when there is none. */
  createProject: (name: string) => call<{ id: string; name: string }>("POST", "/api/projects", { name }),
  /** The client label with this name, added to Linear's client label group when there is none. */
  createClientLabel: (name: string) =>
    call<{ id: string; name: string; created: boolean }>("POST", "/api/client-labels", { name }),
  candidates: () => call<Candidate[]>("GET", "/api/candidates"),
  editCandidate: (id: number, edit: CandidateEdit) => call<Candidate>("PATCH", `/api/candidates/${id}`, edit),
  approve: (id: number, edit: ApproveIn) =>
    call<ApproveResult>("POST", `/api/candidates/${id}/approve`, edit),
  /** Merge a linked card into its open issue. ``edit.comment`` is the text to post; the flags set
   *  the issue's due date and priority to the card's. */
  merge: (id: number, edit: ApproveIn, fields: { move_due_date: boolean; raise_priority: boolean }) =>
    call<ApproveResult>("POST", `/api/candidates/${id}/merge`, { ...edit, ...fields }),
  issuePreview: (ident: string) => call<IssuePreview>("GET", `/api/issues/${encodeURIComponent(ident)}/preview`),
  periscopeOptions: (issueId: string) =>
    call<StartOptions>("GET", `/api/issues/${encodeURIComponent(issueId)}/periscope`),
  startInPeriscope: (issueId: string, body: { repo: string; prompt: string; agent: AgentProvider; picked: boolean } & ({ branch: string } | { pr: number })) =>
    call<PeriscopeStart>("POST", `/api/issues/${encodeURIComponent(issueId)}/periscope`, body),
  resumeInPeriscope: (issueId: string, body: { session_id: string }) =>
    call<PeriscopeStart>("POST", `/api/issues/${encodeURIComponent(issueId)}/periscope/resume`, body),
  showInPeriscope: (pid: string) => call<{ ok: boolean }>("POST", "/api/periscope/show", { pid }),
  periscopeClaudes: () => call<PeriscopeClaude[]>("GET", "/api/periscope/claudes"),
  claudeCodeOptions: (issueId: string) =>
    call<StartOptions>("GET", `/api/issues/${encodeURIComponent(issueId)}/claude-code`),
  startInWorktree: (issueId: string, target: Exclude<StartTarget, "periscope">, body: { repo: string; branch: string; prompt: string }) =>
    call<WorktreeStart>("POST", `/api/issues/${encodeURIComponent(issueId)}/${target}`, body),
  startInDesktop: (issueId: string, tool: DesktopTool) =>
    call<{ ok: boolean }>("POST", `/api/issues/${encodeURIComponent(issueId)}/${tool}`),
  recaps: () => call<Recap[]>("GET", "/api/recaps"),
  setRecapDone: (meetingId: string, done: boolean) =>
    call<{ done: boolean }>("PUT", `/api/recaps/${encodeURIComponent(meetingId)}`, { done }),
  mutes: () => call<MuteRule[]>("GET", "/api/mutes"),
  /** Mute a sender, channel or repo; with dropPending, cards already waiting from it are dropped too. */
  addMute: (key: MuteKey, dropPending = true) =>
    call<{ rule: MuteRule; dropped_ids: number[] }>("POST", "/api/mutes", { ...key, drop_pending: dropPending }),
  deleteMute: (id: number) => call<{ deleted: number }>("DELETE", `/api/mutes/${id}`),
  declineMute: (key: MuteKey) => call<{ declined: boolean }>("POST", "/api/mutes/decline", key),
  muteSuggestion: (id: number) =>
    call<{ suggestion: (MuteKey & { drops: number }) | null }>("GET", `/api/candidates/${id}/mute-suggestion`),
  settings: () => call<AppSettings>("GET", "/api/settings"),
  agentStatus: (recheck = false) =>
    call<AgentStatusResponse>("GET", `/api/settings/agent/status${recheck ? "?recheck=true" : ""}`),
  setAgent: (patch: { provider?: AgentProvider; model?: string; claude_path?: string }) =>
    call<AppSettings>("PUT", "/api/settings/agent", patch),
  setSource: (key: string, state: SourceState) =>
    call<AppSettings>("PUT", `/api/settings/sources/${encodeURIComponent(key)}`, { state }),
  setSchedule: (s: Pick<Schedule, "every" | "start" | "end" | "days">) => call<AppSettings>("PUT", "/api/settings/schedule", s),
  setDaysOff: (days_off: DayOff[]) => call<AppSettings>("PUT", "/api/settings/days-off", { days_off }),
  answerDaysOff: (o: DayOff, add: boolean) => call<AppSettings>("POST", "/api/settings/days-off/answer", { ...o, add }),
  setWorkday: (change: Partial<Pick<WorkdaySettings, "start" | "end" | "lunch_start" | "lunch_minutes">>) =>
    call<AppSettings>("PUT", "/api/settings/workday", change),
  setWeeklyCap: (weekly_cap: number | null) => call<AppSettings>("PUT", "/api/settings/weekly-cap", { weekly_cap }),
  installSchedule: () => call<AppSettings>("POST", "/api/settings/schedule/install"),
  setDaylightPlace: (d: AppSettings["daylight"]) => call<AppSettings>("PUT", "/api/settings/daylight", d),
  setAboutMe: (about_me: string) => call<AppSettings>("PUT", "/api/settings/about-me", { about_me }),
  setSlackGroups: (slack_groups: string) => call<AppSettings>("PUT", "/api/settings/slack-groups", { slack_groups }),
  setMarked: (marked: Partial<Pick<AppSettings, "slack_saved" | "gmail_starred">>) => call<AppSettings>("PUT", "/api/settings/marked", marked),
  setMeetingPrep: (meeting_prep: boolean) => call<AppSettings>("PUT", "/api/settings/meeting-prep", { meeting_prep }),
  setClientLogos: (client_logos: boolean) => call<AppSettings>("PUT", "/api/settings/client-logos", { client_logos }),
  setSides: (change: Partial<Sides>) => call<AppSettings>("PUT", "/api/settings/sides", change),
  setNotifications: (change: Partial<NotificationSettings>) =>
    call<AppSettings>("PUT", "/api/settings/notifications", change),
  setLinear: (change: Partial<LinearSettings>) => call<AppSettings>("PUT", "/api/settings/linear", change),
  /** The Linear teams you can see; it works when the saved team is gone. */
  teams: () => call<Team[]>("GET", "/api/teams"),
  /** Active and planned Linear initiatives, for Settings → You → Weekly check-in. */
  initiatives: () => call<Initiative[]>("GET", "/api/initiatives"),
  setup: () => call<SetupState>("GET", "/api/setup"),
  setupSources: () => call<Record<string, AgentSourceStatus>>("GET", "/api/setup/sources"),
  saveLinearKey: (key: string) => call<SetupState>("PUT", "/api/setup/linear-key", { key }),
  claudeInstall: () => call<{ ok: boolean }>("POST", "/api/setup/claude-install"),
  claudeLogin: () => call<{ ok: boolean }>("POST", "/api/setup/claude-login"),
  agyLogin: () => call<{ ok: boolean }>("POST", "/api/setup/agy-login"),
  setPrompt: (kind: "code" | "review" | "chat", prompt: string) =>
    call<AppSettings>("PUT", `/api/settings/prompts/${kind}`, { prompt }),
  setSourcePrompt: (key: string, prompt: string) =>
    call<AppSettings>("PUT", `/api/settings/source-prompts/${key}`, { prompt }),
  setEverySourceRules: (prompt: string) => call<AppSettings>("PUT", "/api/settings/every-source", { prompt }),
  setTeamRule: (prompt: string) => call<AppSettings>("PUT", "/api/settings/team-rule", { prompt }),
  setPeriscope: (url: string) => call<AppSettings>("PUT", "/api/settings/periscope", { periscope_url: url }),
  setSessionComment: (on: boolean) => call<AppSettings>("PUT", "/api/settings/session-comment", { session_comment: on }),
  addRepo: (path: string) => call<AppSettings>("POST", "/api/settings/repos", { path }),
  removeRepo: (repo: string) => call<AppSettings>("DELETE", `/api/settings/repos?repo=${encodeURIComponent(repo)}`),
  daylight: () => call<{ location: { lat: number; lon: number; place: string } | null }>("GET", "/api/daylight"),
  recheck: () => call<{ flagged: number }>("POST", "/api/candidates/recheck"),
  keep: (id: number) => call<Candidate>("POST", `/api/candidates/${id}/keep`),
  drop: (id: number, reason: DropReason, note?: string | null) =>
    call<Candidate>("POST", `/api/candidates/${id}/drop`, note ? { reason, note } : { reason }),
  /** You answered it: Replied approves the card with no Linear issue, and it counts as kept. */
  replied: (id: number) => call<Candidate>("POST", `/api/candidates/${id}/replied`),
  /** Who Delegate to… can give an issue to: your teammates in Linear, or only the members of a private team. */
  teammates: (teamKey?: string) =>
    call<Teammate[]>("GET", `/api/teammates${teamKey ? `?team_key=${encodeURIComponent(teamKey)}` : ""}`),
  restore: (id: number) => call<Candidate>("POST", `/api/candidates/${id}/restore`),
  decided: (days = 30) => call<{ days: number; more: boolean; items: DecidedItem[] }>("GET", `/api/decided?days=${days}`),
  /** Back to the Inbox, reversing what an approval did in Linear. */
  undo: (id: number) =>
    call<{ candidate: Candidate; warnings: string[]; kept_label: string | null }>("POST", `/api/candidates/${id}/undo`),
  issues: () => call<Issue[]>("GET", "/api/issues"),
  waiting: () => call<Waiting>("GET", "/api/waiting"),
  doneThisWeek: () => call<Issue[]>("GET", "/api/issues/done-this-week"),
  /** By the id of your issue; one with no open blocker is not in it. */
  blockers: () => call<Record<string, Blocker[]>>("GET", "/api/blockers"),
  slips: (refresh = false) => call<Slips>("GET", `/api/slips${refresh ? "?refresh=true" : ""}`),
  pulls: (refresh = false) => call<Pulls>("GET", `/api/pulls${refresh ? "?refresh=true" : ""}`),
  pull: (repo: string, number: number) => call<Pulls>("POST", `/api/pulls/${repo}/${number}`),
  hidePull: (p: PullRequest) => call<Pulls>("POST", `/api/pulls/${p.repo}/${p.number}/hidden`),
  restorePull: (p: PullRequest) => call<Pulls>("DELETE", `/api/pulls/${p.repo}/${p.number}/hidden`),
  /** ``branch``: your PR's, to start on it; "": a review. */
  pullStartOptions: (p: PullRequest, ident: string, branch: string) =>
    call<PullStartOptions>("GET", `/api/pulls/${p.repo}/${p.number}/start?ident=${encodeURIComponent(ident)}&branch=${encodeURIComponent(branch)}`),
  reviewInPeriscope: (p: PullRequest, body: { repo: string; prompt: string; title: string; ticket: string; ticket_title: string;
                                              branch: string; agent: AgentProvider; picked: boolean }) =>
    call<PeriscopeStart>("POST", `/api/pulls/${p.repo}/${p.number}/periscope`, body),
  reviewInClaudeCode: (p: PullRequest, body: { repo: string; prompt: string; title: string }) =>
    call<ClaudeCodeStart>("POST", `/api/pulls/${p.repo}/${p.number}/claude-code`, body),
  pullWeeks: (weeks: number, end: string) => call<PullWeeks>("GET", `/api/pulls/weekly?weeks=${weeks}&end=${end}`),
  editIssue: (id: string, edit: IssueEdit) => call<Issue>("PATCH", `/api/issues/${encodeURIComponent(id)}`, edit),
  /** Move an issue to Linear's trash (restorable there for 30 days); it also leaves Today. */
  deleteIssue: (id: string) =>
    call<{ deleted: string; today_position: number | null }>("DELETE", `/api/issues/${encodeURIComponent(id)}`),
  /** Undo a delete: back from Linear's trash, and onto Today at ``todayPosition`` if given. */
  restoreIssue: (id: string, todayPosition: number | null) =>
    call<Issue>("POST", `/api/issues/${encodeURIComponent(id)}/restore`, { today_position: todayPosition }),
  /** Post a comment as you; the id lets Undo delete it. */
  addComment: (issueId: string, body: string) =>
    call<{ id: string }>("POST", `/api/issues/${encodeURIComponent(issueId)}/comments`, { body }),
  deleteComment: (id: string) => call<{ deleted: string }>("DELETE", `/api/comments/${encodeURIComponent(id)}`),
  /** A sub-issue with the parent's client, project, milestone and priority, assigned to you, in Todo. */
  addSubIssue: (parentId: string, title: string) =>
    call<Issue>("POST", `/api/issues/${encodeURIComponent(parentId)}/sub-issues`, { title }),
  today: () => call<Today>("GET", "/api/today"),
  logos: (clients: string[]) =>
    call<Record<string, string | null>>("GET", `/api/logos?clients=${encodeURIComponent(clients.join("|"))}`),
  balance: (weeks: number) => call<BalanceStats>("GET", `/api/stats/balance?weeks=${weeks}`),
  issueWeeks: (weeks: number, end: string) => call<IssueStats>("GET", `/api/stats/issues?weeks=${weeks}&end=${end}`),
  rangeCost: (weeks: number, end: string) => call<RangeCost>("GET", `/api/stats/cost?weeks=${weeks}&end=${end}`),
  todayStats: () => call<TodayStats>("GET", "/api/stats/today"),
  hoursDay: (day: string) => call<HoursDay>("GET", `/api/hours/day?day=${day}`),
  hours: (start: string, end: string) => call<HoursReport>("GET", `/api/hours?start=${start}&end=${end}`),
  /** The client of the prompts typed on no ticket in a folder and the folders in it; null removes the choice. */
  setWorkFolder: (folder: string, client: string | null) => call<{ folders: Record<string, string> }>("PUT", "/api/hours/folder", { folder, client }),
  /** Your hours for a day, by client; they replace the day's earlier answers. */
  setHoursDay: (day: string, hours: Record<string, number>) => call<{ answers: Record<string, number> }>("PUT", "/api/hours/day", { day, hours }),
  approval: (weeks: number, end: string) => call<ByList<ApprovalStats>>("GET", `/api/stats/approval?weeks=${weeks}&end=${end}`),
  digest: (week = 0) => call<Digest>("GET", `/api/digest?week=${week}`),
  runs: (limit: number) => call<Run[]>("GET", `/api/runs?limit=${limit}`),
  runLog: (id: number) => call<{ text: string; truncated?: boolean; missing: boolean }>("GET", `/api/runs/${id}/log`),
  clientDates: (client: string) => call<ClientDates>("GET", `/api/clients/${encodeURIComponent(client)}/dates`),
  clientSummary: (client: string) =>
    call<{ client: string; text: string }>("GET", `/api/clients/${encodeURIComponent(client)}/summary`),
  brief: () => call<Brief>("GET", "/api/brief"),
  yesterday: () => call<Yesterday>("GET", "/api/yesterday"),
  /** Ask Claude for a fresh plan for today; it runs in the background (about a minute). */
  loadAgenda: () => call<{ started: boolean }>("POST", "/api/agenda"),
  replan: () => call<{ started: boolean }>("POST", "/api/plan"),
  /** Ask Claude to write today's wrap-up again; it runs in the background (about a minute). */
  rewrap: () => call<{ started: boolean }>("POST", "/api/wrapup"),
  /** Ask Claude to write today's midday note again; it runs in the background (about a minute). */
  renote: () => call<{ started: boolean }>("POST", "/api/note"),
  /** Put unfinished Today items on the next working day's list. */
  carryOver: (issueIds: string[]) => call<Today>("POST", "/api/today/carry", { issue_ids: issueIds }),
  /** Take items back off the next working day's list (undoes carryOver). */
  uncarry: (issueIds: string[]) => call<Today>("DELETE", "/api/today/carry", { issue_ids: issueIds }),
  setToday: (issueIds: string[]) => call<Today>("PUT", "/api/today", { issue_ids: issueIds }),
  block: (issueId: string, start: string, minutes: number) =>
    call<Today>("POST", `/api/today/${encodeURIComponent(issueId)}/block`, { start, minutes }),
  latestRun: (kind: "sweep" | "capture" = "sweep") => call<Run>("GET", `/api/runs/latest?kind=${kind}`),
  capture: (text: string) =>
    call<{ mode: "note" | "claude"; candidate?: Candidate; status?: string }>("POST", "/api/capture", { text }),
  runNow: (source?: Source) => call<{ started: boolean }>("POST", "/api/sweep", source ? { source } : {}),
};
