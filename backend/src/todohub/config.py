"""Settings, file locations and the Linear API key.

Everything lives in one folder, ``~/Library/Application Support/TodoHub`` on macOS
(override with the ``TODOHUB_HOME`` environment variable, which the tests use):

    config.toml      settings you can edit
    settings.json    what the app's Settings page changed (sources, schedule, Daylight place,
                     the repos and prompts, the session comment, the label types, the Claude Code
                     path, the periscope URL);
                     it wins over config.toml for those keys
    todohub.db       SQLite: candidate queue, runs, source status
    sweep/           the folder Claude Code runs in (so no repo .mcp.json is picked up)
    logs/            one log file per sweep run
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .categories import CATEGORIES

KEYRING_SERVICE = "todohub"
KEYRING_LINEAR = "linear-api-key"

VALID_AGENTS = ("claude", "antigravity")
DEFAULT_AGY_MODEL = "gemini-4-neon-medium"

# Read-only tools the sweep may call. Anything not listed here is unavailable to the
# headless run, so a message that says "reply to this" cannot make it send anything.
DEFAULT_SLACK_TOOLS = [
    "mcp__claude_ai_Slack__slack_search_public_and_private",
    "mcp__claude_ai_Slack__slack_read_thread",
    "mcp__claude_ai_Slack__slack_read_channel",
    "mcp__claude_ai_Slack__slack_read_user_profile",
    "mcp__claude_ai_Slack__slack_read_canvas",
]
DEFAULT_GRAIN_TOOLS = [
    "mcp__claude_ai_Grain__list_attended_meetings",
    "mcp__claude_ai_Grain__fetch_meeting",
    "mcp__claude_ai_Grain__fetch_meeting_action_items",
    "mcp__claude_ai_Grain__fetch_meeting_notes",
    "mcp__claude_ai_Grain__search_in_transcripts",
    "mcp__claude_ai_Grain__resolve_urls",
]

DEFAULT_GMAIL_TOOLS = [
    "mcp__claude_ai_Gmail__search_threads",
    "mcp__claude_ai_Gmail__get_thread",
    "mcp__claude_ai_Gmail__get_message",
    "mcp__claude_ai_Gmail__list_labels",
]
DEFAULT_CALENDAR_TOOLS = [
    "mcp__claude_ai_Google_Calendar__list_events",
    "mcp__claude_ai_Google_Calendar__get_event",
    "mcp__claude_ai_Google_Calendar__search_events",
    "mcp__claude_ai_Google_Calendar__list_calendars",
]

# HubSpot: your owner id, pipelines/stages, searches over tickets, notes, deals and tasks, and owners.
DEFAULT_HUBSPOT_TOOLS = [
    "mcp__claude_ai_HubSpot__get_user_details",
    "mcp__claude_ai_HubSpot__search_crm_objects",
    "mcp__claude_ai_HubSpot__get_crm_objects",
    "mcp__claude_ai_HubSpot__discover_hubspot_schema",
    "mcp__claude_ai_HubSpot__search_owners",
]

DEFAULT_CONFIG = """\
# TodoHub settings. Edit, then restart the app. Missing keys fall back to defaults.

[linear]
team_key = ""              # key of the team new issues are created in, e.g. "ENG"
client_label_group = "client"
todo_state = "Todo"        # status for approved tasks
waiting_state = "Pending"  # status for "waiting on someone" items
done_state = "Done"        # completed status for Mark done, ticked sub-issues and approved closes
followup_days = 3          # working days before a "waiting on" item comes due
default_priority = 4       # 0 none, 1 urgent, 2 high, 3 medium, 4 low
missions_initiative = ""   # Linear initiative name or id for the weekly check-in (blank groups by project)

# Your team's Linear labels -> task type (code, analysis, model, review, meeting, email,
# writing, admin). Checked before the title. Bug, Feature and Improvement are built in.
# [linear.label_types]
# "data quality" = "analysis"

[sweep]
agent = "claude"           # "claude" (Claude Code) or "antigravity" (Antigravity CLI)
claude_path = "claude"     # full path if TodoHub can't find it, e.g. "/Users/you/.local/bin/claude"
model = "sonnet"
agy_path = "agy"           # full path if launchd can't find it, e.g. "/Users/you/.local/bin/agy"
agy_model = "gemini-4-neon-medium"
max_turns = 60
timeout_minutes = 20
first_run_lookback_hours = 72
restricted = true          # run Claude Code with --restricted (ignores ~/.claude settings); keep on
# Your name comes from your Linear account. about_me follows it in the prompts, e.g.
# "Ada Lovelace, a staff engineer (about half client work, half development)".
about_me = ""

# Read-only tool allowlists (slack_tools, gmail_tools, grain_tools, calendar_tools, hubspot_tools) default
# to the built-in lists. Set one to [] to switch that source off, e.g.:
# gmail_tools = []
gmail_account = ""         # your Gmail address for "open in Gmail" links; empty = the browser's first Google account
linear_mentions = true     # read Linear notifications where someone @-mentions you
github_reviews = false     # a card for each open PR that asks for your review (the Pull requests tab lists them too)
meeting_prep = false       # a prep card for each meeting with people from outside your company
max_cards = 15             # new Inbox cards per sweep (0 = no limit); past it, the next sweep reads on from there
gh_path = "gh"
# extra_denied_servers = []  # your own MCP servers that no Claude run of TodoHub may use, on top of the built-in list

[app]
port = 8765
# Your work (Settings → You). client_side: the Client tab, the client balance and meeting prep; off, every issue is
# in Internal. dev_tools: Pull requests, GitHub review cards, and Start in periscope, Claude Code and Cursor.
# hours: an estimate of your hours by client, from the prompts you type in Claude Code; off, TodoHub reads no session file.
client_side = true
dev_tools = true
hours = false
weekly_checkin = false     # draft a weekly check-in during the afternoon wrap-up (Settings → You)
client_target = 0          # the % of the issues you close that should be client work; 0 = no target
client_logos = false       # look up client site icons on the web (Google and DuckDuckGo); off by default
# Daylight theme: where sunset is worked out. Leave the coordinates out to use the city your
# Mac's time zone is named after (America/New_York -> New York).
# daylight_place = "Springfield, IL"
# daylight_latitude = 39.78
# daylight_longitude = -89.65
# Periscope, for Start in periscope on an issue. Setting periscope_url turns Start in periscope on.
# periscope_url = "http://127.0.0.1:17374"
# periscope_app_id = "com.tom.periscope.app"  # lets Show bring the app to the front
"""


def home() -> Path:
    override = os.environ.get("TODOHUB_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "TodoHub"
    return Path.home() / ".todohub"


# Start in periscope and Start in Claude Code send the code prompt. Review in To review sends the review prompt, and
# Start in periscope for a review ticket's PR. Start in Claude Desktop puts the chat prompt in a new chat. {identifier},
# {title} and {url} become the issue's, and {pr} in the review prompt becomes the PR's URL.
DEFAULT_CODE_PROMPT = (
    "Read Linear ticket {identifier} ({url}) and its comments with the Linear tools. "
    "Sum up the ask, then propose a plan. Do not change code until I agree. "
    "Set the ticket to In Progress when you start to change code, and to In Review when its pull request is ready for "
    "review. Do not close it."
)
DEFAULT_REVIEW_PROMPT = (
    "Read Linear ticket {identifier} ({url}) and its comments with the Linear tools. "
    "Then review {pr} in this worktree: sum up the change and list the problems you find. "
    "Do not post anything on GitHub."
)
DEFAULT_CHAT_PROMPT = (
    "Read Linear ticket {identifier} ({url}) and its comments with the Linear connector. "
    "Sum up the ask, then help me with it. Set the ticket to In Progress when we start the work. Do not close it."
)

WORK_START_DEFAULT = "08:30"
WORK_END_DEFAULT = "18:00"
LUNCH_START_DEFAULT = "12:00"
LUNCH_MINUTES_DEFAULT = 60
LUNCH_MINUTES_MAX = 180
WORKDAY_MIN_MINUTES = 120                  # at least two hours between workday start and end
_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


@dataclass
class Settings:
    team_key: str = ""
    other_team_keys: list[str] = field(default_factory=list)   # Settings → Linear: a card can also go to these teams
    quote_excerpt: bool = True     # a new issue quotes the card's excerpt; off, it only links to the source
    due_today: bool = True         # a task with no date is due the day it is approved; off, it has no date
    client_label_group: str = "client"
    todo_state: str = "Todo"
    waiting_state: str = "Pending"
    done_state: str = "Done"
    followup_days: int = 3
    default_priority: int = 4
    missions_initiative: str = ""
    label_types: dict[str, str] = field(default_factory=dict)
    agent: str = "claude"
    claude_path: str = "claude"
    model: str = "sonnet"
    agy_path: str = "agy"
    agy_model: str = DEFAULT_AGY_MODEL
    agy_mcp_servers: dict[str, str] = field(default_factory=dict)
    agy_slack_tools: list[str] = field(default_factory=list)
    agy_grain_tools: list[str] = field(default_factory=list)
    agy_hubspot_tools: list[str] = field(default_factory=list)
    max_turns: int = 60
    timeout_minutes: int = 20
    first_run_lookback_hours: int = 72
    restricted: bool = True
    about_me: str = ""
    slack_groups: list[str] = field(default_factory=list)   # Settings → You: "@data-team", the groups that include you
    slack_tools: list[str] = field(default_factory=lambda: list(DEFAULT_SLACK_TOOLS))
    grain_tools: list[str] = field(default_factory=lambda: list(DEFAULT_GRAIN_TOOLS))
    gmail_tools: list[str] = field(default_factory=lambda: list(DEFAULT_GMAIL_TOOLS))
    slack_saved: bool = False        # Settings → Sources → Slack: a card for each message you save for Later
    gmail_starred: bool = False      # Settings → Sources → Gmail: a card for each email you star
    linear_mentions: bool = True
    github_reviews: bool = True
    meeting_prep: bool = True        # a config.toml from before this key keeps the prep cards; a new one says false
    client_side: bool = True         # Settings → You: off, no Client tab, balance or meeting prep; every issue is Internal
    dev_tools: bool = True           # Settings → You: off, no Pull requests, review cards or coding agents
    hours: bool = False              # Settings → You: on, TodoHub estimates your hours from Claude Code's session files
    weekly_checkin: bool = False     # Settings → You: on, the afternoon wrap-up drafts a weekly check-in
    client_target: int = 50          # % of closed issues that should be client work; 0 = none. A new config.toml says 0
    client_logos: bool = False       # Settings → Appearance: look up client logos on the web; off uses only cached files
    max_cards: int = 15
    gh_path: str = "gh"
    calendar_tools: list[str] = field(default_factory=lambda: list(DEFAULT_CALENDAR_TOOLS))
    hubspot_tools: list[str] = field(default_factory=lambda: list(DEFAULT_HUBSPOT_TOOLS))
    calendar_create_tool: str = "mcp__claude_ai_Google_Calendar__create_event"
    gmail_account: str = ""
    extra_denied_servers: list[str] = field(default_factory=list)
    port: int = 8765
    daylight_place: str = ""
    daylight_latitude: float | None = None
    daylight_longitude: float | None = None
    periscope_url: str = ""
    periscope_app_id: str = ""
    code_prompt: str = DEFAULT_CODE_PROMPT
    review_prompt: str = DEFAULT_REVIEW_PROMPT
    chat_prompt: str = DEFAULT_CHAT_PROMPT
    repos: list[str] = field(default_factory=list)     # Start in Claude Code's repos: absolute top folders
    session_comment: bool = True   # Settings → Repos and prompts: a start adds a comment to the issue
    source_prompts: dict[str, str] = field(default_factory=dict)   # Settings → Sources: a source's own prompt
    replaced_defaults: dict[str, str] = field(default_factory=dict)  # the default each prompt replaced, at its save
    prompt_agents: dict[str, str] = field(default_factory=dict)    # Settings → Sources: agent that authored a prompt
    every_source_rules: str = ""   # Settings → Sources → Every source: read after the prompts of all sources
    team_rule: str = ""            # Settings → Linear → Team rule: when a card goes to another team; "" = the default
    # Settings page: each source's state ("on", "paused", "removed"); a source not listed follows
    # config.toml. And when the sweep runs on its own.
    source_states: dict[str, str] = field(default_factory=dict)
    schedule_every: int = 2          # hours between sweeps
    schedule_start: int = 8          # first sweep of the day (hour)
    schedule_end: int = 16           # last possible sweep (hour)
    schedule_days: str = "weekdays"  # or "every day"
    days_off: list[dict] = field(default_factory=list)     # {"start": "2026-12-25", "end": "2027-01-01"}, both days included
    work_start: str = WORK_START_DEFAULT        # Settings → Schedule: workday start (HH:MM)
    work_end: str = WORK_END_DEFAULT            # Settings → Schedule: workday end (HH:MM)
    lunch_start: str = LUNCH_START_DEFAULT      # Settings → Schedule: lunch start (HH:MM)
    lunch_minutes: int = LUNCH_MINUTES_DEFAULT  # Settings → Schedule: lunch length in minutes (0 = no lunch)
    weekly_cap: float | None = None  # Settings → Schedule: sweeps pause once this week's runs cost this many US$
    notify_mode: str = "each"        # Settings → Notifications: "each", "digest", or "off"
    notify_sweep: bool = True        # new tasks after a sweep
    notify_morning: bool = True      # weekday 8am morning brief reminder
    notify_evening: bool = True      # weekday 5pm wrap-up reminder
    notify_source_fail: bool = True  # a source failing 2+ sweeps in a row
    notify_digest_hour: int = 9      # hour (6..21) for the daily digest when notify_mode == "digest"
    grain_configured: bool | None = None  # preserved by only()/without() so HubSpot still knows whether Grain is on

    @property
    def grain_on(self) -> bool:
        return bool(self.grain_tools) if self.grain_configured is None else self.grain_configured

    @property
    def home(self) -> Path:
        return home()

    @property
    def db_path(self) -> Path:
        return self.home / "todohub.db"

    @property
    def sweep_dir(self) -> Path:
        return self.home / "sweep"

    @property
    def log_dir(self) -> Path:
        return self.home / "logs"

    @property
    def config_path(self) -> Path:
        return self.home / "config.toml"

    @property
    def overrides_path(self) -> Path:
        return self.home / "settings.json"

    def schedule_hours(self) -> list[int]:
        """The hours the sweep runs at, e.g. [8, 10, 12, 14, 16]."""
        return list(range(self.schedule_start, self.schedule_end + 1, self.schedule_every))

    def is_day_off(self, d: date) -> bool:
        return any(o["start"] <= d.isoformat() <= o["end"] for o in self.days_off)

    def is_working_day(self, d: date) -> bool:
        """Monday to Friday, and not a day off."""
        return d.weekday() < 5 and not self.is_day_off(d)

    def add_working_days(self, start: date, days: int) -> date:
        """``days`` working days after ``start``."""
        d = start
        while days > 0:
            d += timedelta(days=1)
            if self.is_working_day(d):
                days -= 1
        return d

    def next_working_day(self, d: date) -> date:
        return self.add_working_days(d, 1)

    def working_days_left(self, d: date) -> list[date]:
        """The working days from ``d`` to the end of its week."""
        return [x for x in (d + timedelta(days=n) for n in range(7 - d.weekday())) if self.is_working_day(x)]

    def previous_working_day(self, d: date) -> date:
        d -= timedelta(days=1)
        while not self.is_working_day(d):
            d -= timedelta(days=1)
        return d

    def workday_windows(self) -> dict[str, int]:
        """Derived plan, midday note, wrap-up, and dusk hours from the user's working hours and lunch."""
        return workday_windows(self.work_start, self.work_end, self.lunch_start, self.lunch_minutes)

    def only(self, source: str) -> "Settings":
        """A copy with every source but ``source`` turned off, for a one-source sweep."""
        from dataclasses import replace
        return replace(
            self,
            slack_tools=self.slack_tools if source == "slack" else [],
            gmail_tools=self.gmail_tools if source == "gmail" else [],
            grain_tools=self.grain_tools if source == "grain" else [],
            calendar_tools=self.calendar_tools if source == "calendar" else [],
            hubspot_tools=self.hubspot_tools if source == "hubspot" else [],
            linear_mentions=self.linear_mentions and source == "linear",
            github_reviews=self.github_reviews and source == "github",
            grain_configured=self.grain_on,
        )

    def without(self, *sources: str) -> "Settings":
        """A copy with these claude.ai sources (keys of SOURCE_FIELDS) turned off, for a sweep that can't read them."""
        from dataclasses import replace
        return replace(self, **{SOURCE_FIELDS[s][0]: [] for s in sources}, grain_configured=self.grain_on)

    @property
    def active_model(self) -> str:
        return self.agy_model if self.agent == "antigravity" else self.model

    @property
    def agent_short_name(self) -> str:
        return "Antigravity" if self.agent == "antigravity" else "Claude"

    @property
    def periscope_on(self) -> bool:
        return bool(self.periscope_url) and self.dev_tools

    @property
    def claude_code_on(self) -> bool:
        return bool(self.repos) and self.dev_tools

    @property
    def client_share_target(self) -> float | None:
        """The client share to aim for, or None: no target set, or no Client side."""
        return self.client_target / 100 if self.client_side and self.client_target else None

    def enabled_sources(self) -> list[str]:
        return [
            name
            for name, tools in (
                ("slack", self.slack_tools), ("gmail", self.gmail_tools),
                ("grain", self.grain_tools), ("calendar", self.calendar_tools), ("hubspot", self.hubspot_tools),
                ("linear", self.linear_mentions), ("github", self.github_reviews),
            )
            if tools
        ]


# The first release wrote this line, which kept Gmail off; it's now on by default.
_OLD_GMAIL_OFF = "# Gmail stays off until its exact read-only tool names are confirmed.\ngmail_tools = []\n"


def ensure_home() -> Path:
    h = home()
    for p in (h, h / "sweep", h / "logs"):
        p.mkdir(parents=True, exist_ok=True)
    cfg = h / "config.toml"
    if not cfg.exists():
        cfg.write_text(DEFAULT_CONFIG)
    elif _OLD_GMAIL_OFF in (text := cfg.read_text()):
        cfg.write_text(text.replace(_OLD_GMAIL_OFF, "# gmail_tools = []   # uncomment to switch Gmail off\n"))
    return h


def load_settings() -> Settings:
    ensure_home()
    raw = tomllib.loads((home() / "config.toml").read_text())
    s = Settings()
    linear = raw.get("linear", {})
    sweep = raw.get("sweep", {})
    app = raw.get("app", {})
    s.team_key = linear.get("team_key", s.team_key)
    s.client_label_group = linear.get("client_label_group", s.client_label_group)
    s.todo_state = linear.get("todo_state", s.todo_state)
    s.waiting_state = linear.get("waiting_state", s.waiting_state)
    s.done_state = linear.get("done_state", s.done_state)
    s.followup_days = int(linear.get("followup_days", s.followup_days))
    s.default_priority = int(linear.get("default_priority", s.default_priority))
    s.missions_initiative = str(linear.get("missions_initiative", s.missions_initiative)).strip()
    s.label_types = _label_types(linear.get("label_types"))
    agent = sweep.get("agent")
    if isinstance(agent, str) and agent.strip() in VALID_AGENTS:
        s.agent = agent.strip()
    s.claude_path = sweep.get("claude_path", s.claude_path)
    s.model = sweep.get("model", s.model)
    agy_path = sweep.get("agy_path")
    if isinstance(agy_path, str) and agy_path.strip():
        s.agy_path = agy_path.strip()
    agy_model = sweep.get("agy_model")
    if isinstance(agy_model, str) and agy_model.strip():
        s.agy_model = agy_model.strip()
    else:
        s.agy_model = DEFAULT_AGY_MODEL
    raw_mcp_servers = sweep.get("agy_mcp_servers")
    if isinstance(raw_mcp_servers, dict):
        s.agy_mcp_servers = {
            k.strip().lower(): v.strip()
            for k, v in raw_mcp_servers.items()
            if isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()
        }
    for key in ("agy_slack_tools", "agy_grain_tools", "agy_hubspot_tools"):
        raw_tools = sweep.get(key)
        if isinstance(raw_tools, list):
            setattr(s, key, [t.strip() for t in raw_tools if isinstance(t, str) and t.strip()])
    s.max_turns = int(sweep.get("max_turns", s.max_turns))
    s.timeout_minutes = int(sweep.get("timeout_minutes", s.timeout_minutes))
    s.first_run_lookback_hours = int(sweep.get("first_run_lookback_hours", s.first_run_lookback_hours))
    s.restricted = bool(sweep.get("restricted", s.restricted))
    s.about_me = str(sweep.get("about_me", s.about_me)).strip()
    s.slack_tools = list(sweep.get("slack_tools", s.slack_tools))
    s.grain_tools = list(sweep.get("grain_tools", s.grain_tools))
    s.gmail_tools = list(sweep.get("gmail_tools", s.gmail_tools))
    s.gmail_account = sweep.get("gmail_account", s.gmail_account)
    s.calendar_tools = list(sweep.get("calendar_tools", s.calendar_tools))
    s.hubspot_tools = list(sweep.get("hubspot_tools", s.hubspot_tools))
    s.calendar_create_tool = sweep.get("calendar_create_tool", s.calendar_create_tool)
    s.linear_mentions = bool(sweep.get("linear_mentions", s.linear_mentions))
    s.github_reviews = bool(sweep.get("github_reviews", s.github_reviews))
    s.meeting_prep = bool(sweep.get("meeting_prep", s.meeting_prep))
    s.max_cards = int(sweep.get("max_cards", s.max_cards))
    s.gh_path = sweep.get("gh_path", s.gh_path)
    s.extra_denied_servers = list(sweep.get("extra_denied_servers", s.extra_denied_servers))
    s.port = int(app.get("port", s.port))
    s.client_side = bool(app.get("client_side", s.client_side))
    s.dev_tools = bool(app.get("dev_tools", s.dev_tools))
    s.hours = bool(app.get("hours", s.hours))
    s.weekly_checkin = bool(app.get("weekly_checkin", s.weekly_checkin))
    s.client_target = _percent(app.get("client_target"), s.client_target)
    s.daylight_place = str(app.get("daylight_place", s.daylight_place))
    s.daylight_latitude = _coord(app.get("daylight_latitude"), 90)
    s.daylight_longitude = _coord(app.get("daylight_longitude"), 180)
    if isinstance(app.get("client_logos"), bool):
        s.client_logos = app["client_logos"]
    s.periscope_url = str(app.get("periscope_url", s.periscope_url))
    s.periscope_app_id = str(app.get("periscope_app_id", s.periscope_app_id))
    apply_overrides(s, read_overrides())
    return s


# ---- the Settings page's choices ---------------------------------------------------------------
# Sources the Settings page can add, pause or remove: (key, name, Settings field, default).
SOURCE_FIELDS = {
    "slack": ("slack_tools", DEFAULT_SLACK_TOOLS),
    "gmail": ("gmail_tools", DEFAULT_GMAIL_TOOLS),
    "grain": ("grain_tools", DEFAULT_GRAIN_TOOLS),
    "calendar": ("calendar_tools", DEFAULT_CALENDAR_TOOLS),
    "hubspot": ("hubspot_tools", DEFAULT_HUBSPOT_TOOLS),
    "linear": ("linear_mentions", True),
    "github": ("github_reviews", True),
}
SOURCE_STATES = ("on", "paused", "removed")
SCHEDULE_EVERY = (1, 2, 3, 4)
SCHEDULE_DAYS = ("weekdays", "every day")
SCHEDULE_FIRST, SCHEDULE_LAST = 5, 22      # hours the schedule may start and end at
DAYS_OFF_MAX = 366                         # days in one range: a mistyped year is refused
FOLLOWUP_DAYS_MAX = 30                     # working days before a "waiting on" item is due


def is_date_range(value: object) -> bool:
    try:
        return date.fromisoformat(value["start"]) <= date.fromisoformat(value["end"])
    except (KeyError, TypeError, ValueError):
        return False


def parse_hhmm(value: object) -> int | None:
    """Minutes since midnight for a strict HH:MM string (00:00..23:59), else None."""
    if not isinstance(value, str) or not _HHMM_RE.fullmatch(value):
        return None
    hh, mm = value.split(":")
    return int(hh) * 60 + int(mm)


def workday_windows(
    work_start: str = WORK_START_DEFAULT,
    work_end: str = WORK_END_DEFAULT,
    lunch_start: str = LUNCH_START_DEFAULT,
    lunch_minutes: int = LUNCH_MINUTES_DEFAULT,
) -> dict[str, int]:
    """Derive morning plan, midday note, wrap-up, and dusk hours from working hours and lunch.

    Default 08:30–18:00 with 12:00 lunch (60m) yields the original windows:
    plan 6..11, note 12..15, wrap-up >= 15, dusk >= 17, morning notice 8.
    Early schedule 07:00–15:00 yields: plan 5..10, note 11/12..13, wrap-up >= 13, dusk >= 14.
    """
    start_m = parse_hhmm(work_start)
    end_m = parse_hhmm(work_end)
    if start_m is None or end_m is None or end_m - start_m < WORKDAY_MIN_MINUTES:
        start_m = parse_hhmm(WORK_START_DEFAULT)
        end_m = parse_hhmm(WORK_END_DEFAULT)
        assert start_m is not None and end_m is not None
    lunch_m = parse_hhmm(lunch_start)
    span_m = end_m - start_m
    start_h = start_m // 60

    plan_start_hour = max(4, start_h - 2)
    # Wrap-up starts in the last ~28% of the workday (capped at 3 h before end):
    # 08:30–18:00 -> 15, 09:00–17:00 -> 15, 07:00–15:00 -> 13.
    wrapup_hour = round((end_m - min(180, span_m * 0.28)) / 60)
    wrapup_hour = max(plan_start_hour + 2, min(22, wrapup_hour))

    # Midday note follows lunch when lunch sits inside the workday, else the workday midpoint.
    if lunch_minutes > 0 and lunch_m is not None and start_m + 60 <= lunch_m <= end_m - 60:
        raw_note = lunch_m // 60
    else:
        raw_note = round((start_m + end_m) / 120)
    note_hour = max(plan_start_hour + 1, min(wrapup_hour - 1, raw_note))
    plan_end_hour = min(note_hour, max(plan_start_hour + 1, start_h + 3))
    dusk_hour = max(wrapup_hour, min(23, (end_m - 60) // 60))
    morning_notice_hour = max(plan_start_hour, min(plan_end_hour - 1, start_h))
    return {
        "plan_start_hour": plan_start_hour,
        "plan_end_hour": plan_end_hour,
        "note_hour": note_hour,
        "wrapup_hour": wrapup_hour,
        "dusk_hour": dusk_hour,
        "morning_notice_hour": morning_notice_hour,
    }
NOTIFICATION_MODES = ("each", "digest", "off")
NOTIFICATION_DIGEST_FIRST, NOTIFICATION_DIGEST_LAST = 6, 21  # hours for the daily digest notification


def read_overrides() -> dict:
    """The Settings page's file; {} when it's missing or unreadable (config.toml then decides)."""
    try:
        data = json.loads((home() / "settings.json").read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_overrides(data: dict) -> None:
    path = ensure_home() / "settings.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True))
    tmp.replace(path)


def apply_overrides(s: Settings, data: dict) -> None:
    """Lay the Settings page's choices over config.toml. Values that don't make sense are ignored."""
    for key, state in (data.get("sources") or {}).items():
        if key not in SOURCE_FIELDS or state not in SOURCE_STATES:
            continue
        s.source_states[key] = state
        name, default = SOURCE_FIELDS[key]
        if isinstance(default, bool):
            setattr(s, name, state == "on")
        elif state != "on":
            setattr(s, name, [])
        elif not getattr(s, name):            # turned off in config.toml: back to the read-only defaults
            setattr(s, name, list(default))
    sched = data.get("schedule") or {}
    try:
        every, start, end = int(sched.get("every", s.schedule_every)), int(sched.get("start", s.schedule_start)), \
            int(sched.get("end", s.schedule_end))
    except (TypeError, ValueError):
        every, start, end = s.schedule_every, s.schedule_start, s.schedule_end
    if every in SCHEDULE_EVERY and SCHEDULE_FIRST <= start <= end <= SCHEDULE_LAST:
        s.schedule_every, s.schedule_start, s.schedule_end = every, start, end
    if sched.get("days") in SCHEDULE_DAYS:
        s.schedule_days = sched["days"]
    if isinstance(data.get("days_off"), list):
        s.days_off = [o for o in data["days_off"] if is_date_range(o)]
    wd = data.get("workday")
    if isinstance(wd, dict):
        ws = wd.get("start") if parse_hhmm(wd.get("start")) is not None else s.work_start
        we = wd.get("end") if parse_hhmm(wd.get("end")) is not None else s.work_end
        ws_m, we_m = parse_hhmm(ws), parse_hhmm(we)
        if ws_m is not None and we_m is not None and we_m - ws_m >= WORKDAY_MIN_MINUTES:
            s.work_start, s.work_end = ws, we
        if parse_hhmm(wd.get("lunch_start")) is not None:
            s.lunch_start = wd["lunch_start"]
        lm = wd.get("lunch_minutes")
        if type(lm) is int and 0 <= lm <= LUNCH_MINUTES_MAX:
            s.lunch_minutes = lm
    cap = data.get("weekly_cap")
    if type(cap) in (int, float) and cap > 0:
        s.weekly_cap = float(cap)
    day = data.get("daylight")
    if isinstance(day, dict):
        s.daylight_place = str(day.get("place") or "")[:80]
        s.daylight_latitude = _coord(day.get("latitude"), 90)
        s.daylight_longitude = _coord(day.get("longitude"), 180)
    linear = data.get("linear")
    if isinstance(linear, dict):
        if isinstance(linear.get("team_key"), str) and linear["team_key"]:
            s.team_key = linear["team_key"]
        others = linear.get("other_team_keys")
        if isinstance(others, list):
            s.other_team_keys = [k for k in others if isinstance(k, str) and k]
        elif isinstance(linear.get("private_team_key"), str) and linear["private_team_key"]:
            s.other_team_keys = [linear["private_team_key"]]      # the one Private team of v0.18
        for key in ("quote_excerpt", "due_today"):
            if isinstance(linear.get(key), bool):
                setattr(s, key, linear[key])
        for key in ("todo_state", "waiting_state", "done_state"):
            if isinstance(linear.get(key), str) and linear[key]:
                setattr(s, key, linear[key])
        for key, low, high in (("followup_days", 1, FOLLOWUP_DAYS_MAX), ("default_priority", 0, 4)):
            if type(linear.get(key)) is int and low <= linear[key] <= high:
                setattr(s, key, linear[key])
        if "label_types" in linear:
            s.label_types = _label_types(linear["label_types"])
    if isinstance(data.get("about_me"), str):          # Settings → You; it replaces config.toml's, even when empty
        s.about_me = data["about_me"].strip()
    for key in ("slack_saved", "gmail_starred"):       # Settings → Sources → Slack and Gmail
        if isinstance(data.get(key), bool):
            setattr(s, key, data[key])
    if isinstance(data.get("meeting_prep"), bool):     # Settings → Sources → Calendar
        s.meeting_prep = data["meeting_prep"]
    if isinstance(data.get("client_logos"), bool):     # Settings → Appearance → Client logos
        s.client_logos = data["client_logos"]
    if isinstance(data.get("slack_groups"), list):
        s.slack_groups = [g for g in data["slack_groups"] if isinstance(g, str)]
    for key in ("every_source_rules", "team_rule"):
        if isinstance(data.get(key), str):
            setattr(s, key, data[key].strip())
    start = data.get("start")
    if isinstance(start, dict):
        if isinstance(start.get("repos"), list):
            s.repos = [r for r in start["repos"] if isinstance(r, str)]
        for key in ("code_prompt", "review_prompt", "chat_prompt"):
            if isinstance(start.get(key), str) and start[key].strip() and not (key == "chat_prompt" and start[key].startswith("/")):
                setattr(s, key, start[key])           # Claude Desktop refuses a chat link that starts with /
        if isinstance(start.get("session_comment"), bool):
            s.session_comment = start["session_comment"]
        url = start.get("periscope_url")
        if isinstance(url, str) and (not url or is_periscope_url(url)):      # "" turns periscope off
            s.periscope_url = url
    for section in ("source_prompts", "replaced_defaults"):
        prompts = data.get(section)
        if isinstance(prompts, dict):    # "" is a prompt reset to the default
            setattr(s, section, {k: v for k, v in prompts.items() if isinstance(v, str) and v.strip()})
    agent = data.get("agent")
    if isinstance(agent, dict):
        provider = agent.get("provider")
        if isinstance(provider, str) and provider in VALID_AGENTS:
            s.agent = provider
        if isinstance(agent.get("claude_path"), str) and os.path.isabs(agent["claude_path"]):
            s.claude_path = agent["claude_path"]
        models = agent.get("models")
        if isinstance(models, dict):
            claude_model = models.get("claude")
            if isinstance(claude_model, str) and claude_model.strip():
                s.model = claude_model.strip()
            agy_model = models.get("antigravity")
            if isinstance(agy_model, str) and agy_model.strip():
                s.agy_model = agy_model.strip()
    prompt_agents = data.get("prompt_agents")
    if isinstance(prompt_agents, dict):
        s.prompt_agents = {
            k: v
            for k, v in prompt_agents.items()
            if isinstance(k, str) and k and isinstance(v, str) and v in VALID_AGENTS
        }
    sides = data.get("sides")
    if isinstance(sides, dict):          # Settings → You → Your work
        for key in ("client_side", "dev_tools", "hours", "weekly_checkin"):
            if isinstance(sides.get(key), bool):
                setattr(s, key, sides[key])
        if isinstance(sides.get("missions_initiative"), str):
            s.missions_initiative = sides["missions_initiative"].strip()[:120]
        s.client_target = _percent(sides.get("client_target"), s.client_target)
    notif = data.get("notifications")
    if isinstance(notif, dict):          # Settings → Notifications
        if notif.get("mode") in NOTIFICATION_MODES:
            s.notify_mode = notif["mode"]
        for key in ("sweep", "morning", "evening", "source_fail"):
            if isinstance(notif.get(key), bool):
                setattr(s, f"notify_{key}", notif[key])
        hour = notif.get("digest_hour")
        if type(hour) is int and NOTIFICATION_DIGEST_FIRST <= hour <= NOTIFICATION_DIGEST_LAST:
            s.notify_digest_hour = hour
    # A side that is off takes its parts with it, whatever their own settings say.
    s.meeting_prep = s.meeting_prep and s.client_side
    s.github_reviews = s.github_reviews and s.dev_tools


def source_state(s: Settings, key: str) -> str:
    """on, paused or removed: the Settings page's choice, else whether config.toml has it on."""
    if key in s.source_states:
        return s.source_states[key]
    return "on" if getattr(s, SOURCE_FIELDS[key][0]) else "removed"


_PERISCOPE_URL = re.compile(r"http://(?:127\.0\.0\.1|localhost|\[::1\]):([0-9]{1,5})/?")


def is_periscope_url(url: str) -> bool:
    """``url`` is a port on this Mac. Periscope has no sign-in, and a start sends it the issue and the prompt."""
    m = _PERISCOPE_URL.fullmatch(url)
    return bool(m) and 0 < int(m[1]) <= 65535


def _label_types(value) -> dict[str, str]:
    """Labels in lower case, each with its task type. An entry with an unknown type is left out."""
    if not isinstance(value, dict):
        return {}
    return {k.strip().lower(): v for k, v in value.items() if k.strip() and v in CATEGORIES}


def _percent(value, default: int) -> int:
    """A client target: a whole % from 0 to 99 (at 100, internal work could never catch up), else ``default``."""
    return value if type(value) is int and 0 <= value < 100 else default


def _coord(value, limit: float) -> float | None:
    """A latitude or longitude from config.toml, or None if it's missing or out of range."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if -limit <= v <= limit else None


def get_linear_key() -> str:
    """The Linear personal API key: $LINEAR_API_KEY first, then the macOS Keychain."""
    env = os.environ.get("LINEAR_API_KEY")
    if env:
        return env
    import keyring

    key = keyring.get_password(KEYRING_SERVICE, KEYRING_LINEAR)
    if not key:
        raise RuntimeError("No Linear API key. Open TodoHub to paste one, or run `todohub set-linear-key`.")
    return key


def set_linear_key(key: str) -> None:
    import keyring

    keyring.set_password(KEYRING_SERVICE, KEYRING_LINEAR, key)
