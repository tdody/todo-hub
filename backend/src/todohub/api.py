"""Local HTTP API the Tauri app talks to. Binds to 127.0.0.1 only.

When the app starts it generates a random token and passes it in TODOHUB_TOKEN; every
request must then carry it in the X-TodoHub-Token header.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Callable, Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from keyring.errors import KeyringError
from pydantic import BaseModel, Field, StringConstraints

from . import agents, calendar_block, connectors, demo, digest, handled, hours, mission_wrapup
from . import capture as capture_mod
from . import antigravity, claude_code, claude_desktop, cursor, logos, mutes, places, preset, pulls, report, schedule, stats, summary, tools, usage
from .categories import CATEGORIES, categorize
from .config import (DEFAULT_CHAT_PROMPT, DEFAULT_CODE_PROMPT, DEFAULT_REVIEW_PROMPT, FOLLOWUP_DAYS_MAX,
                     LUNCH_MINUTES_MAX, DAYS_OFF_MAX, is_periscope_url,
                     NOTIFICATION_DIGEST_FIRST, NOTIFICATION_DIGEST_LAST, SCHEDULE_DAYS, SCHEDULE_EVERY,
                     SCHEDULE_FIRST, SCHEDULE_LAST, SOURCE_FIELDS, VALID_AGENTS, WORKDAY_MIN_MINUTES, Settings,
                     get_linear_key, load_settings, parse_hhmm, read_overrides, set_linear_key, source_state,
                     write_overrides)
from .db import DB
from .linear import (Linear, LinearAuthError, LinearError, TeamMeta, card_teams, client_label_of, client_labels_of,
                     is_linear_upload, list_of, matching_client_labels, milestone_of, name_key, shape_issue)
from .out_of_office import refuse_days_off, suggested_days_off
from .periscope import AGENT_NAMES, Periscope, PeriscopeError, bring_to_front, claudes, pr_links, pr_repos, review_prs
from .selfcmd import self_command
from .sources import SourceError, gh_state
from .start import (LAST_AGENT_KEY, SESSIONS_KEY, StartError, claude_name, default_agent, default_repo, fill_prompt,
                    fill_review_prompt, latest_session, remember_repo, session_comment)
from .sweep import (SOURCE_PROMPTS, TEAM_RULE, User, _env, default_source_prompt, rules_values,
                    source_prompt, sweep_starts, team_rule_values, week_cost)
from .tools import ToolError

TAURI_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost", "http://localhost:1420"]
META_TTL_SECONDS = 600
PULLS_TTL_SECONDS = 300       # a read takes GitHub about 20 points and 5 to 8 seconds
AGENT_STATUS_TTL_SECONDS = 60
TODAY_MAX = 30                # issues on a day's Today list at most
SOURCE_NAMES = {"slack": "Slack message", "gmail": "Email", "grain": "Grain meeting", "calendar": "Calendar event",
                "hubspot": "HubSpot", "manual": "Link"}

PRESET_NAMES = {                # the settings of a team preset, as Settings names them
    "linear.team_key": "Team", "linear.other_team_keys": "Other teams", "linear.todo_state": "Status of an approved task",
    "linear.waiting_state": "Status of a waiting item", "linear.done_state": "Status of a done issue",
    "linear.label_types": "Label types", "schedule": "Schedule", "team_rule": "Team rule",
    "every_source_rules": "Rules for every source", "start.code_prompt": "Code prompt",
    "start.review_prompt": "Review prompt", "start.chat_prompt": "Chat prompt"}

log = logging.getLogger("todohub.api")


class SubtaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class CandidateEdit(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    client_label: str | None = None
    due_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    priority: int | None = Field(default=None, ge=0, le=4)
    steps: list[Annotated[str, Field(min_length=1, max_length=200)]] | None = Field(default=None, max_length=10)
    subtasks: list[SubtaskIn] | None = Field(default=None, max_length=10)
    comment: str | None = Field(default=None, min_length=1, max_length=4000)
    project: str | None = None
    milestone: str | None = None        # a milestone of the card's project, by name
    category: Literal["code", "analysis", "model", "review", "meeting", "email", "writing", "admin"] | None = None
    reply_draft: str | None = Field(default=None, max_length=4000)


class ApproveIn(CandidateEdit):
    for_today: bool = False          # also put the issue on today's Today list
    delegate_id: str | None = None   # a teammate's Linear user id: the issue is theirs, and you follow it
    team_key: str | None = None      # the team the issue goes in; None: the one the sweep recommends, else yours
    stale_action: Literal["close", "cancel", "redate", "lower_priority"] | None = None


class MergeIn(ApproveIn):
    """A merge: the card's edits (``comment`` is the text to post) and the issue fields to change."""
    move_due_date: bool = False      # set the issue's due date to the card's
    raise_priority: bool = False     # set the issue's priority to the card's


class MuteIn(BaseModel):
    kind: Literal["sender", "channel", "repo"]
    source: Literal["slack", "gmail", "grain", "calendar", "linear", "github", "hubspot", "manual"]
    value: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=200)
    drop_pending: bool = False        # also drop cards already in the Inbox that match


class CarryIn(BaseModel):
    issue_ids: list[str] = Field(max_length=30)


class TodayIn(BaseModel):
    issue_ids: list[str] = Field(max_length=TODAY_MAX)


class SourceStateIn(BaseModel):
    state: Literal["on", "paused", "removed"]


class AgentIn(BaseModel):
    provider: str | None = None
    model: str | None = None
    claude_path: str | None = Field(default=None, max_length=500)       # ~ is allowed; empty: back to config.toml's


class ScheduleIn(BaseModel):
    every: int
    start: int = Field(ge=SCHEDULE_FIRST, le=SCHEDULE_LAST)
    end: int = Field(ge=SCHEDULE_FIRST, le=SCHEDULE_LAST)
    days: Literal["weekdays", "every day"] = "weekdays"


class RecapIn(BaseModel):
    done: bool


class DayOffIn(BaseModel):
    start: date
    end: date


class DaysOffIn(BaseModel):
    days_off: list[DayOffIn] = Field(max_length=100)


class DaysOffAnswerIn(DayOffIn):
    add: bool


class WorkdayIn(BaseModel):
    """Settings → Schedule: working hours and lunch; only the fields sent change."""
    start: str | None = None
    end: str | None = None
    lunch_start: str | None = None
    lunch_minutes: int | None = Field(default=None, ge=0, le=LUNCH_MINUTES_MAX)


class DaylightIn(BaseModel):
    place: str = Field(default="", max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class PromptIn(BaseModel):
    prompt: str = Field(max_length=8000)       # empty: back to the default


class PresetIn(BaseModel):
    preset: dict                     # the content of the file
    apply: bool = False              # False: only say what it changes


class AboutMeIn(BaseModel):
    about_me: str = Field(max_length=500)


class SessionCommentIn(BaseModel):
    session_comment: bool


class PeriscopeIn(BaseModel):
    periscope_url: str = Field(max_length=100)      # empty: periscope is off


LabelName = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=80)]


class LinearIn(BaseModel):
    """Settings → Linear; only the fields sent change."""
    team_key: str = Field(default="", min_length=1)
    other_team_keys: list[str] = []  # the teams a card can go to, after your team
    quote_excerpt: bool = True
    due_today: bool = True
    todo_state: str = ""             # names of your team's statuses, each of a type in STATUS_TYPES
    waiting_state: str = ""
    done_state: str = ""
    followup_days: int = Field(default=3, ge=1, le=FOLLOWUP_DAYS_MAX)
    default_priority: int = Field(default=4, ge=0, le=4)
    label_types: dict[LabelName, Literal[CATEGORIES]] = Field(default={}, max_length=100)     # all of them


# The Linear status types that each status setting can use. settings.ts lists the same.
STATUS_TYPES = {
    "todo_state": ("backlog", "unstarted"),
    "waiting_state": ("backlog", "unstarted", "started"),
    "done_state": ("completed",),
}


class SlackGroupsIn(BaseModel):
    slack_groups: str = Field(max_length=500)


class MarkedIn(BaseModel):
    slack_saved: bool | None = None
    gmail_starred: bool | None = None


class MeetingPrepIn(BaseModel):
    meeting_prep: bool


class ClientLogosIn(BaseModel):
    client_logos: bool


class WeeklyCapIn(BaseModel):
    weekly_cap: float | None = Field(default=None, gt=0, le=100_000)     # US$; None = no cap


class LinearKeyIn(BaseModel):
    key: str = Field(min_length=1)     # a Linear personal API key; never logged or sent back


class SidesIn(BaseModel):
    """Settings → You → Your work; only the fields sent change."""
    client_side: bool = True
    dev_tools: bool = True
    hours: bool = False
    weekly_checkin: bool = False
    missions_initiative: str = Field(default="", max_length=120)
    client_target: int = Field(default=0, ge=0, le=99)       # % of closed issues; 0 = no target


class NotificationsIn(BaseModel):
    """Settings → Notifications; only the fields sent change."""
    mode: Literal["each", "digest", "off"] = "each"
    sweep: bool = True
    morning: bool = True
    evening: bool = True
    source_fail: bool = True
    digest_hour: int = Field(default=9, ge=NOTIFICATION_DIGEST_FIRST, le=NOTIFICATION_DIGEST_LAST)


class HoursIn(BaseModel):
    """Your hours for one day: client label, "Internal" or "No ticket" -> hours."""
    day: date
    hours: dict[str, Annotated[float, Field(ge=0, le=24)]]


class WorkFolderIn(BaseModel):
    folder: str = Field(min_length=1, max_length=500)
    client: str | None        # a client label or "Internal"; None: the folder's hours go back to "No ticket"


class RepoIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)       # a folder in a git repo; ~ is allowed


class StartIn(BaseModel):
    repo: str = Field(min_length=1, max_length=500)       # a repo path from the Settings list
    branch: str = Field(min_length=1, max_length=250)
    prompt: str = Field(min_length=1, max_length=8000)


StartAgent = Literal[tuple(AGENT_NAMES)]


class PeriscopeStartIn(BaseModel):
    repo: str = Field(min_length=1, max_length=500)       # a repo path from periscope's catalog
    # Exactly one of: the branch to start on, or a PR that periscope checks out as pr-<N>.
    branch: str = Field(default="", max_length=250)
    pr: int | None = Field(default=None, gt=0)
    prompt: str = Field(min_length=1, max_length=8000)
    agent: StartAgent
    picked: bool                                          # you changed the agent in the Agent row


class PullStartIn(BaseModel):
    repo: str = Field(min_length=1, max_length=500)       # a repo path from the popover's options
    prompt: str = Field(min_length=1, max_length=8000)
    title: str = Field(max_length=500)                    # the PR's title, for Claude's name


class PullPeriscopeStartIn(PullStartIn):
    ticket: str = Field(default="", max_length=50)        # periscope's field: the Linear issue on the card, or ""
    ticket_title: str = Field(default="", max_length=500)
    branch: str = Field(default="", max_length=250)       # your PR's branch to start on; "": a review, on pr-<N>
    agent: StartAgent
    picked: bool                                          # you changed the agent in the Agent row


class PeriscopeShowIn(BaseModel):
    pid: str = Field(min_length=1, max_length=100)


class PeriscopeResumeIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)   # from the options' session; periscope checks it is a UUID


# The Settings page's sources, in the order it lists them: key, name, what it reads.
SOURCE_INFO = [
    ("slack", "Slack", "Direct asks and mentions"),
    ("gmail", "Email", "Someone asking you for something"),
    ("grain", "Grain", "Meeting action items"),
    ("calendar", "Calendar", "Meetings and free time"),
    ("hubspot", "HubSpot", "Tickets, notes, deals and tasks"),
    ("linear", "Linear mentions", "Where someone @-mentions you"),
    ("github", "GitHub reviews", "PRs waiting on your review"),
]


class BlockIn(BaseModel):
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")    # HH:MM today, the Mac's time zone
    minutes: int = Field(ge=15, le=240)


class RunIn(BaseModel):
    source: str | None = None


class DropIn(BaseModel):
    reason: Literal["not_mine", "already_done", "noise", "duplicate", "delegated", "other"] = "other"
    note: str | None = Field(default=None, max_length=200)


class CaptureIn(BaseModel):
    text: str = Field(max_length=4000)


class ProjectIn(BaseModel):
    name: str = Field(max_length=200)


class ClientLabelIn(BaseModel):
    name: str = Field(max_length=200)


class IssueEdit(BaseModel):
    state_id: str | None = None
    priority: int | None = Field(default=None, ge=0, le=4)
    due_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    title: str | None = Field(default=None, max_length=200)
    description: str | None = None      # Markdown; empty or null clears it
    client: str | None = None           # a client label's name; null makes it an Internal issue
    project: str | None = None          # an open project's name; null takes it out of its project
    milestone: str | None = None        # a milestone of the issue's project, by name; null takes it out of its milestone


class RestoreIn(BaseModel):
    today_position: int | None = Field(default=None, ge=0)


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class SubIssueIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class UsageIn(BaseModel):
    event: Literal[usage.NAMES]


PREVIEW_DESCRIPTION = 6000   # characters of an issue's description in the reading pane
PREVIEW_COMMENT = 1500       # characters of each of the latest three comments
IMAGE_CACHE = 40             # Linear images kept in memory for the reading pane


def _md(text: str) -> str:
    """Keep a link title from breaking the markdown link around it."""
    return text.replace("[", "(").replace("]", ")")


def issue_description(c: dict) -> str:
    lines: list[str] = []
    if c.get("why"):
        lines += [c["why"], ""]
    if c.get("excerpt"):
        lines += ["> " + line for line in c["excerpt"].splitlines()] + [""]
    if c.get("prep_brief"):
        lines += ["**Brief**", *(f"- **{part}:** {tools.plain_refs(text)}" for part, text in c["prep_brief"].items()), ""]
    if c.get("steps"):
        lines += ["**Steps**", *(f"- [ ] {step}" for step in c["steps"]), ""]
    source = SOURCE_NAMES.get(c["source"], c["source"])
    link = f"[{source}]({c['source_url']})" if c.get("source_url") else source
    who = f" · {c['who']}" if c.get("who") else ""
    lines.append(f"**Source:** {link}{who}")
    lines.append("")
    if c.get("links"):
        lines.append("**Links**")
        lines += [f"- [{_md(l['title'])}]({l['url']})" for l in c["links"]]
        lines.append("")
    lines.append(f"_Captured by TodoHub ({c['signal'].replace('_', ' ')}) on {c['created_at'][:10]}._")
    return "\n".join(lines)


def create_app(settings: Settings | None = None, db: DB | None = None,
               linear_factory: Callable[[], Linear] | None = None,
               linear_for_key: Callable[[str], Linear] = Linear,
               sweep_launcher: Callable[[list[str]], None] | None = None,
               block_fn: Callable[..., str | None] | None = None,
               periscope_factory: Callable[[], Periscope] | None = None,
               front_fn: Callable[[str], None] | None = None,
               name_fn: Callable[[str, str], str] | None = None,
               scheduler=schedule) -> FastAPI:
    settings = settings or load_settings()
    db = db or DB(settings.db_path)
    db.release()     # approvals interrupted by a crash go back to the Inbox
    linear_factory = linear_factory or (lambda: linear_for_key(get_linear_key()))
    periscope_factory = periscope_factory or (lambda: Periscope(settings.periscope_url))
    front = front_fn or bring_to_front
    name_claude = name_fn or (lambda ident, title: claude_name(settings, ident, title))
    token = os.environ.get("TODOHUB_TOKEN")

    def default_launcher(args: list[str]) -> None:
        """Start a sweep or capture in the background; it outlives this request."""
        subprocess.Popen(
            [*self_command("sweep"), *args],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        )

    launch = sweep_launcher or default_launcher
    block = block_fn or (lambda **kw: calendar_block.block_time(settings, **kw))
    app = FastAPI(title="TodoHub", docs_url=None, redoc_url=None)

    # An unexpected error would otherwise come back as a bare 500 from the outermost layer,
    # without the CORS headers, and the app's web view would only say "Load failed". Catch it
    # here, inside CORS, so the app shows what went wrong; the traceback goes to api.log.
    @app.middleware("http")
    async def unexpected_errors(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception as exc:  # noqa: BLE001 - reported to the app, logged in full
            traceback.print_exc()
            return JSONResponse({"error": f"{request.url.path} failed: {type(exc).__name__}: {exc}"}, status_code=500)

    app.add_middleware(
        CORSMiddleware, allow_origins=TAURI_ORIGINS, allow_methods=["*"], allow_headers=["*"],
    )

    cache: dict = {"meta": None, "at": 0.0, "teams": []}
    lock = threading.Lock()
    overrides_lock = threading.Lock()
    agent_status_cache: dict = {"statuses": None, "at": 0.0, "gen": 0}
    agent_status_lock = threading.Lock()
    create_lock = threading.Lock()   # one check-and-create of a client label or project at a time
    hours_lock = threading.Lock()    # one hours estimation pass at a time so concurrent reads share results

    def check_token(request: Request) -> None:
        # Only loopback names: blocks DNS-rebinding pages that point a hostname at 127.0.0.1.
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in ("127.0.0.1", "localhost", "testserver", "::1"):
            raise HTTPException(403, "Bad Host header")
        if token and not secrets.compare_digest(request.headers.get("x-todohub-token", ""), token):
            raise HTTPException(401, "Bad or missing token")

    def linear_call(fn: Callable[[Linear], object]):
        client = None
        try:
            client = linear_factory()
            return fn(client)
        except LinearError as exc:
            raise HTTPException(502, str(exc))
        except (RuntimeError, KeyringError) as exc:   # missing API key or Keychain refused
            raise HTTPException(503, str(exc))
        finally:
            if client is not None:
                client.close()

    def periscope_call(fn: Callable[[Periscope], object]):
        client = periscope_factory()
        try:
            return fn(client)
        except PeriscopeError as exc:
            raise HTTPException(exc.status, str(exc))
        finally:
            client.close()

    def record_session(issue: dict, agent: str, email: str | None, session_id: str) -> list[str]:
        """Record a new session of ``agent`` in a comment on the issue. A comment that Linear refuses is a warning, not
        an error: the agent already runs. With the session comment off, todohub.db keeps a Claude one for Resume."""
        now = datetime.now(stats.local_tz())
        comment = session_comment(agent, email, session_id, now)
        if not settings.session_comment:
            if agent == "claude":
                kept = {"body": comment, "createdAt": now.astimezone(timezone.utc).isoformat()}
                db.set_meta(SESSIONS_KEY, {**db.get_meta(SESSIONS_KEY, {}), issue["id"]: kept})
            return []
        client = linear_factory()
        try:
            client.create_comment(issue["id"], comment)
        except LinearError as exc:
            return [f"The session was not added to {issue['identifier']}: {exc}"]
        finally:
            client.close()
        return []

    def team_meta(refresh: bool = False) -> TeamMeta:
        with lock:
            if refresh or cache["meta"] is None or time.time() - cache["at"] > META_TTL_SECONDS:
                def read(l: Linear) -> tuple[TeamMeta, list[dict]]:
                    meta = l.team_meta(settings.team_key, settings.client_label_group)
                    return meta, card_teams(l, meta, settings.other_team_keys)

                cache["meta"], cache["teams"] = linear_call(read)
                cache["at"] = time.time()
                cache["claude_desktop"] = claude_desktop.is_installed()
                cache["cursor"] = cursor.is_installed()
                cache["antigravity_desktop"] = antigravity.is_desktop_installed()
                db.set_meta("teams", cache["teams"])
                db.set_meta("viewer_name", cache["meta"].viewer_name)
                db.set_meta("client_labels", [l["name"] for l in cache["meta"].client_labels])
                db.set_meta("projects", [p["name"] for p in cache["meta"].projects])
                db.set_meta("milestones", cache["meta"].milestones)
            return cache["meta"]

    def adopt_client_label(label_name: str, skip_cid: int | None = None) -> None:
        """Pending Inbox cards waiting to create ``label_name`` now use the real label."""
        names = [l["name"] for l in team_meta().client_labels]
        for other in db.list_candidates("pending"):
            if other["id"] != skip_cid and other.get("new_client_label") \
                    and matching_client_labels(other["new_client_label"], names) == [label_name]:
                db.update_candidate(other["id"], client_label=label_name)

    def ensure_client_label(name: str) -> tuple[dict, bool]:
        """The client label ``name`` names, from Linear's labels as they are now, created in the client
        label group if there is none. Returns the label and whether it was created. A 409 if ``name`` names
        two or more labels."""
        with create_lock:
            m = team_meta(refresh=True)
            found = matching_client_labels(name, [label["name"] for label in m.client_labels])
            if len(found) == 1:
                existing = next(label for label in m.client_labels if label["name"] == found[0])
                adopt_client_label(existing["name"])
                return existing, False
            if found:
                raise HTTPException(409, f"Couldn't create the client label {name}: it matches the labels "
                                         f"{', '.join(map(repr, found))}. Pick one.")
            if not m.client_group:
                raise HTTPException(502, f"Couldn't create the client label {name}: Linear has no label group "
                                         f"named {settings.client_label_group!r}.")
            try:
                label = linear_call(lambda l: l.create_client_label(name, m.client_group))
            except HTTPException as exc:
                raise HTTPException(exc.status_code, f"Couldn't create the client label {name}: {exc.detail}")
            team_meta(refresh=True)      # the Inbox lists and the edit check know the label now
            adopt_client_label(label["name"])
            return label, True

    def id_by_name(items: list[dict], name: str | None, what: str) -> str | None:
        """The id of the client label, project or milestone called ``name`` (None for none); a 400 if Linear has none."""
        if name is None:
            return None
        found = next((x for x in items if x["name"] == name), None)
        if not found:
            raise HTTPException(400, f"No {what} {name!r} in Linear")
        return found["id"]

    def todo_status(states: list[dict]) -> dict | None:
        """The status a new or reopened sub-issue gets: the one named ``todo_state``, else the team's first
        not-started one."""
        return next((s for s in states if s["name"] == settings.todo_state), None) or \
            next((s for s in states if s["type"] == "unstarted"), None)

    def done_status(states: list[dict]) -> dict | None:
        """The status closing an issue moves it to: the completed one named ``done_state``, else the team's first
        completed one."""
        completed = [s for s in states if s["type"] == "completed"]
        return next((s for s in completed if s["name"] == settings.done_state), None) or next(iter(completed), None)

    def canceled_status(states: list[dict]) -> dict | None:
        """The status canceling an issue moves it to: 'Canceled' when present, else the team's first canceled one."""
        canceled = [s for s in states if s["type"] == "canceled"]
        return next((s for s in canceled if s["name"].lower() == "canceled"), None) or next(iter(canceled), None)

    def issue_team_states(l: Linear, m: TeamMeta, team_id: str | None) -> list[dict]:
        """The statuses of an issue's team: the team's from the cache, another team's from Linear."""
        return m.states if team_id in (None, m.team_id) else l.team_states(team_id)

    def sub_issue_team(l: Linear, m: TeamMeta, parent: dict) -> tuple[str, str]:
        """The team a sub-issue of ``parent`` goes in (the parent's, so its project fits) and the id of its Todo
        status there (todo_status). Raises LinearError when that team has no not-started status."""
        team_id = (parent.get("team") or {}).get("id") or m.team_id
        todo = todo_status(issue_team_states(l, m, team_id))
        if not todo:
            raise LinearError("the parent's team has no not-started status")
        return team_id, todo["id"]

    def team_status(l: Linear, issue: dict, state_id: str) -> str:
        """The app lists the team's statuses. An issue in another team gets its own team's status
        with the same name, else the first one of the same type."""
        m = team_meta()
        picked = next((s for s in m.states if s["id"] == state_id), None)
        if not picked:
            return state_id
        states = issue_team_states(l, m, (issue.get("team") or {}).get("id"))
        same = next((s for s in states if s["name"] == picked["name"]), None) or \
            next((s for s in states if s["type"] == picked["type"]), None)
        if not same:
            raise LinearError(f"{issue['identifier']}'s team has no {picked['name']} status")
        return same["id"]

    def create_sub_issue(l: Linear, m: TeamMeta, parent: dict, title: str, *, team_id: str, state_id: str,
                         label_ids: list[str], priority: int, due_date: str | None = None) -> dict:
        """A sub-issue under ``parent``, an issue already in Linear: in ``team_id`` and ``state_id`` (from
        sub_issue_team) and the parent's project and milestone, assigned to you."""
        return l.create_issue(
            team_id=team_id, title=title, description=f"Part of {parent['identifier']}: {parent['title']}",
            assignee_id=m.viewer_id, state_id=state_id, priority=priority, due_date=due_date,
            label_ids=label_ids, parent_id=parent["id"], project_id=(parent.get("project") or {}).get("id"),
            project_milestone_id=(parent.get("projectMilestone") or {}).get("id"),
        )

    def candidate_or_404(cid: int) -> dict:
        c = db.get_candidate(cid)
        if not c:
            raise HTTPException(404, "No such candidate")
        return c

    auth = [Depends(check_token)]

    def today_str() -> str:
        return datetime.now(stats.local_tz()).date().isoformat()

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True}

    demos: list[subprocess.Popen] = []

    @app.post("/api/demo", dependencies=auth)
    def start_demo() -> dict:
        """Start a demo and give its address (demo.py). There is one demo at a time."""
        stop_demo()
        try:
            process, url = demo.start()
        except RuntimeError as exc:
            raise HTTPException(500, str(exc))
        demos.append(process)
        return {"url": url}

    @app.delete("/api/demo", dependencies=auth)
    def stop_demo() -> dict:
        while demos:
            demo.stop(demos.pop())
        return {"ok": True}

    @app.get("/api/problem-report", dependencies=auth)
    def problem_report() -> dict:
        return report.problem_report(settings, db, linear_factory)

    @app.get("/api/meta", dependencies=auth)
    def meta(refresh: bool = False) -> dict:
        m = team_meta(refresh)
        return {
            "team_key": settings.team_key,
            # The teams a card can go to, yours first. The card says who else sees an issue in a private team.
            "teams": [{k: t[k] for k in ("id", "key", "name", "private")}
                      | {"other_members": [u["name"] for u in t["members"] if u["id"] != m.viewer_id]}
                      for t in cache["teams"]],
            "viewer_name": m.viewer_name,          # the Linear key's owner: whose tasks the sweep looks for
            "states": m.states,
            "client_labels": [l["name"] for l in m.client_labels],
            "projects": [p["name"] for p in m.projects],
            "milestones": m.milestones,
            "priorities": [
                {"value": 0, "name": "No priority"}, {"value": 1, "name": "Urgent"},
                {"value": 2, "name": "High"}, {"value": 3, "name": "Medium"}, {"value": 4, "name": "Low"},
            ],
            "sources": settings.enabled_sources(),
            "agent_short_name": settings.agent_short_name,
            "todo_state": (todo_status(m.states) or {}).get("name"),
            "done_state": (done_status(m.states) or {}).get("name"),
            "periscope": settings.periscope_on,
            "claude_code": settings.claude_code_on,
            "claude_desktop": cache["claude_desktop"],
            "cursor": cache["cursor"],
            "antigravity_cli": agents.find_agy(settings) is not None,
            "antigravity_desktop": cache["antigravity_desktop"],
        }

    @app.get("/api/daylight", dependencies=auth)
    def daylight() -> dict:
        """Where the Daylight theme works out sunset: config.toml's daylight_latitude/longitude,
        or null to use the Mac's time zone (the app does that part)."""
        lat, lon = settings.daylight_latitude, settings.daylight_longitude
        if lat is None or lon is None:
            return {"location": None}
        return {"location": {"lat": lat, "lon": lon,
                             "place": settings.daylight_place or f"{lat:.2f}, {lon:.2f}"}}

    # ---- Settings page ----------------------------------------------------------------
    # Its choices go to settings.json in the TodoHub folder (config.toml stays as you wrote it) and
    # apply at once: this process reloads them, and each sweep reads them when it starts.
    def reload_settings() -> None:
        settings.__dict__.update(load_settings().__dict__)

    def save_override(**sections) -> None:
        """Write these sections of settings.json in one write. A dict merges into a section that is a map of keys."""
        with overrides_lock:
            _save_override_unlocked(**sections)

    def _save_override_unlocked(**sections) -> None:
        data = read_overrides()
        for section, value in sections.items():
            if (isinstance(value, dict) and isinstance(data.get(section), dict)
                    and section in ("sources", "start", "source_prompts", "replaced_defaults", "linear", "sides",
                                    "agent", "prompt_agents", "notifications", "workday")):
                data[section] = {**data[section], **value}
            else:
                data[section] = value
        write_overrides(data)
        reload_settings()

    def look_for_claude() -> None:
        """When no path is set and the sweeps' PATH has no Claude Code, save the path that the login shell has."""
        if (settings.claude_path == "claude" and not claude_code.find_claude(settings)
                and (path := claude_code.find_in_login_shell())):
            save_override(agent={"claude_path": path})

    def own_prompt(text: str, default: str) -> str:
        """The prompt you saved, or "" when it is the default's text: a later default then still reaches you."""
        return "" if text.strip() == default else text.strip()

    def default_changed(key: str, default: str, custom: bool) -> bool:
        """Whether a release changed the default of prompt ``key`` after you saved your own."""
        return custom and settings.replaced_defaults.get(key, default) != default

    def repo_labels() -> list[dict]:
        return [{"repo": r, "label": claude_code.tilde(r)} for r in settings.repos]

    def settings_body() -> dict:
        status = {o["source"]: o for o in db.source_overview([k for k, *_ in SOURCE_INFO])}
        since, sinces = sweep_starts(settings, db)
        user = User.saved(settings, db)     # run_user's warning is for runs

        def prompt(k: str) -> dict | None:
            """What the sweep sends for source k, its default, whether the prompt is yours, and whether the default
            changed after you saved it; None for GitHub."""
            if k not in SOURCE_PROMPTS:
                return None
            default, custom = default_source_prompt(settings, k), k in settings.source_prompts
            saved_for = settings.prompt_agents.get(k) if custom else None
            changed = default_changed(k, default, custom) and not (saved_for and saved_for != settings.agent)
            return source_prompt(settings, user, k, sinces.get(k, since), "(the new mentions, read when the sweep runs)") | {
                "default": default, "custom": custom, "default_changed": changed,
                "saved_for_agent": saved_for}

        return {
            "sources": [{"key": k, "name": name, "reads": reads, "via": agents.source_via(settings.agent, k),
                         "state": source_state(settings, k), "status": status.get(k), "prompt": prompt(k)}
                        for k, name, reads in SOURCE_INFO
                        if k != "github" or settings.dev_tools],
            "agent": {
                "provider": settings.agent,
                "short_name": settings.agent_short_name,
                "models": {"claude": settings.model, "antigravity": settings.agy_model},
                "options": agents.agent_options(settings),
                "claude_path": settings.claude_path,
            },
            "every_source": {"text": settings.every_source_rules, "default": "", "values": rules_values(user), "after": "",
                             "custom": bool(settings.every_source_rules), "default_changed": False},
            "team_rule": {"text": settings.team_rule or TEAM_RULE, "default": TEAM_RULE,
                          "values": team_rule_values(user, (db.get_meta("teams") or [{"name": "your team"}])[0]["name"]),
                          "after": "", "custom": bool(settings.team_rule),
                          "default_changed": default_changed("team_rule", TEAM_RULE, bool(settings.team_rule))},
            "schedule": schedule.describe(settings, scheduler.installed()) | {"supported": scheduler.supported()},
            "workday": {
                "start": settings.work_start,
                "end": settings.work_end,
                "lunch_start": settings.lunch_start,
                "lunch_minutes": settings.lunch_minutes,
                **settings.workday_windows(),
            },
            "cost": week_cost(settings, db),
            "daylight": {"place": settings.daylight_place, "latitude": settings.daylight_latitude,
                         "longitude": settings.daylight_longitude},
            "about_me": settings.about_me,
            "slack_groups": settings.slack_groups,
            "slack_saved": settings.slack_saved,
            "gmail_starred": settings.gmail_starred,
            "meeting_prep": settings.meeting_prep,
            "client_logos": settings.client_logos,
            "sides": {"client_side": settings.client_side, "dev_tools": settings.dev_tools, "hours": settings.hours,
                      "weekly_checkin": settings.weekly_checkin, "missions_initiative": settings.missions_initiative,
                      "client_target": settings.client_target},
            "notifications": {
                "mode": settings.notify_mode,
                "sweep": settings.notify_sweep,
                "morning": settings.notify_morning,
                "evening": settings.notify_evening,
                "source_fail": settings.notify_source_fail,
                "digest_hour": settings.notify_digest_hour,
            },
            "linear": {"team_key": settings.team_key, "other_team_keys": settings.other_team_keys,
                       "quote_excerpt": settings.quote_excerpt, "due_today": settings.due_today,
                       "todo_state": settings.todo_state, "waiting_state": settings.waiting_state,
                       "done_state": settings.done_state, "followup_days": settings.followup_days,
                       "default_priority": settings.default_priority,
                       "label_types": settings.label_types},
            "start": {"repos": repo_labels(), "code_prompt": settings.code_prompt,
                      "review_prompt": settings.review_prompt, "chat_prompt": settings.chat_prompt,
                      "session_comment": settings.session_comment,
                      "periscope_url": settings.periscope_url,
                      "default_code_prompt": DEFAULT_CODE_PROMPT, "default_review_prompt": DEFAULT_REVIEW_PROMPT,
                      "default_chat_prompt": DEFAULT_CHAT_PROMPT},
        }

    @app.get("/api/settings", dependencies=auth)
    def get_settings() -> dict:
        return settings_body()

    @app.get("/api/settings/agent/status", dependencies=auth)
    def get_agent_status(recheck: bool = False) -> dict:
        with agent_status_lock:
            if (not recheck and agent_status_cache["statuses"] is not None
                    and time.time() - agent_status_cache["at"] <= AGENT_STATUS_TTL_SECONDS):
                return {"statuses": agent_status_cache["statuses"]}
            gen = agent_status_cache["gen"]
        look_for_claude()
        statuses = agents.check_all_statuses(settings)
        with agent_status_lock:
            if agent_status_cache["gen"] == gen:
                agent_status_cache["statuses"] = statuses
                agent_status_cache["at"] = time.time()
        return {"statuses": statuses}

    @app.put("/api/settings/agent", dependencies=auth)
    def set_agent(body: AgentIn) -> dict:
        if body.provider is not None and body.provider not in VALID_AGENTS:
            raise HTTPException(400, f"Unknown agent {body.provider!r}")
        model: str | None = None
        if body.model is not None:
            model = body.model.strip()
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,99}", model):
                raise HTTPException(400, "Invalid model name.")
        claude_path: str | None = None
        if body.claude_path is not None:
            claude_path = os.path.expanduser(body.claude_path.strip())
            if claude_path and not (os.path.isabs(claude_path) and os.path.isfile(claude_path) and os.access(claude_path, os.X_OK)):
                raise HTTPException(400, f"No program at {claude_path}. Give the full path that `which claude` prints in Terminal.")
        changed = False
        with overrides_lock:
            provider = body.provider if body.provider is not None else settings.agent
            agent_patch: dict = {}
            if body.provider is not None:
                agent_patch["provider"] = provider
            if model is not None:
                existing_agent = read_overrides().get("agent")
                existing_models = (existing_agent.get("models")
                                   if isinstance(existing_agent, dict) and isinstance(existing_agent.get("models"), dict)
                                   else {})
                agent_patch["models"] = {**existing_models, provider: model}
            if claude_path is not None:
                agent_patch["claude_path"] = claude_path
            if agent_patch:
                _save_override_unlocked(agent=agent_patch)
                changed = True
        if changed:
            with agent_status_lock:
                agent_status_cache["statuses"] = None
                agent_status_cache["at"] = 0.0
                agent_status_cache["gen"] += 1
        return settings_body()

    @app.put("/api/settings/sources/{key}", dependencies=auth)
    def set_source(key: str, body: SourceStateIn) -> dict:
        if key not in SOURCE_FIELDS:
            raise HTTPException(404, f"No source called {key}")
        save_override(sources={key: body.state})
        return settings_body()

    def reload_schedule() -> None:
        """An installed schedule takes the saved hours now."""
        if scheduler.installed():
            try:
                scheduler.install(settings)
            except schedule.ScheduleError as exc:
                raise HTTPException(502, f"Saved, but the Mac schedule wasn't updated: {exc}")

    @app.put("/api/settings/schedule", dependencies=auth)
    def set_schedule(body: ScheduleIn) -> dict:
        """Save the hours and, when the schedule is installed, reload it so they apply now."""
        if body.every not in SCHEDULE_EVERY:
            raise HTTPException(400, f"every must be one of {', '.join(map(str, SCHEDULE_EVERY))} hours")
        if body.end < body.start:
            raise HTTPException(400, "The last sweep can't be before the first")
        if body.days not in SCHEDULE_DAYS:
            raise HTTPException(400, "days must be weekdays or every day")
        save_override(schedule=body.model_dump())
        reload_schedule()
        return settings_body()

    def check_days_off(o: DayOffIn) -> None:
        if not 0 <= (o.end - o.start).days < DAYS_OFF_MAX:
            raise HTTPException(400, "Days off must end on or after their first day, and last a year at most")

    @app.put("/api/settings/days-off", dependencies=auth)
    def set_days_off(body: DaysOffIn) -> dict:
        for o in body.days_off:
            check_days_off(o)
        save_override(days_off=sorted((o.model_dump(mode="json") for o in body.days_off), key=lambda o: o["start"]))
        return settings_body()

    @app.post("/api/settings/days-off/answer", dependencies=auth)
    def answer_days_off(body: DaysOffAnswerIn) -> dict:
        """The answer to a suggestion on Today: add these days off, or do not suggest them again."""
        check_days_off(body)
        if body.add:
            with overrides_lock:
                _save_override_unlocked(days_off=sorted(
                    [*settings.days_off, body.model_dump(mode="json", include={"start", "end"})], key=lambda o: o["start"]))
        else:
            refuse_days_off(db, body.start, body.end, date.fromisoformat(today_str()))
        return settings_body()

    @app.put("/api/settings/workday", dependencies=auth)
    def set_workday(body: WorkdayIn) -> dict:
        """Save working hours and lunch. Plan, midday note, and wrap-up windows follow them."""
        changes = body.model_dump(include=body.model_fields_set)
        if any(v is None for v in changes.values()):
            raise HTTPException(400, "Working hours and lunch fields cannot be null")
        for key in ("start", "end", "lunch_start"):
            if key in changes and parse_hhmm(changes[key]) is None:
                raise HTTPException(400, f"{key} must be HH:MM (e.g. 08:30)")
        with overrides_lock:
            next_start = changes.get("start", settings.work_start)
            next_end = changes.get("end", settings.work_end)
            s_m, e_m = parse_hhmm(next_start), parse_hhmm(next_end)
            assert s_m is not None and e_m is not None
            if e_m - s_m < WORKDAY_MIN_MINUTES:
                raise HTTPException(400, "Workday end must be at least 2 hours after start")
            if changes:
                # Persist both start and end whenever either changes so any corrupt sibling value on disk is replaced.
                if "start" in changes or "end" in changes:
                    changes = {**changes, "start": next_start, "end": next_end}
                _save_override_unlocked(workday=changes)
        return settings_body()

    @app.put("/api/settings/weekly-cap", dependencies=auth)
    def set_weekly_cap(body: WeeklyCapIn) -> dict:
        save_override(weekly_cap=body.weekly_cap)
        return settings_body()

    @app.post("/api/settings/schedule/install", dependencies=auth)
    def install_schedule() -> dict:
        try:
            scheduler.install(settings)
        except schedule.ScheduleError as exc:
            raise HTTPException(502, str(exc))
        return settings_body()

    @app.put("/api/settings/daylight", dependencies=auth)
    def set_daylight(body: DaylightIn) -> dict:
        """Where Daylight follows the sun. A place with no coordinates gets those of its city; with no place too, it
        uses the Mac's time zone."""
        if (body.latitude is None) != (body.longitude is None):
            raise HTTPException(400, "Give both latitude and longitude, or neither")
        place = body.model_dump()
        if body.latitude is None and body.place.strip():
            place = places.find(body.place)
            if not place:
                raise HTTPException(400, f"“{body.place.strip()}” is not in the city list. Try a larger city near it, or "
                                         "type its latitude and longitude.")
        save_override(daylight=place)
        return settings_body()

    @app.put("/api/settings/about-me", dependencies=auth)
    def set_about_me(body: AboutMeIn) -> dict:
        """What you do, which each Claude run reads after your name. It replaces about_me in config.toml."""
        save_override(about_me=" ".join(body.about_me.split()))      # one line: it goes in a prompt's first sentence
        return settings_body()

    @app.get("/api/teams", dependencies=auth)
    def linear_teams() -> list[dict]:
        """The Linear teams you can see, for Settings → Linear. It works when the saved team is gone."""
        return linear_call(lambda l: l.teams())

    @app.get("/api/initiatives", dependencies=auth)
    def linear_initiatives() -> list[dict]:
        """Active and planned Linear initiatives, for Settings → You → Weekly check-in."""
        return linear_call(lambda l: l.initiatives())

    @app.put("/api/settings/linear", dependencies=auth)
    def set_linear(body: LinearIn) -> dict:
        """Where an approved task goes (your team, your other teams), the statuses TodoHub uses, and what an issue
        gets (the quote, a due date, a priority)."""
        changes = body.model_dump(include=body.model_fields_set)
        if statuses := changes.keys() & STATUS_TYPES.keys():
            states = team_meta().states
            for key in statuses:
                if changes[key] not in [s["name"] for s in states if s["type"] in STATUS_TYPES[key]]:
                    raise HTTPException(400, f"Team {settings.team_key} has no status {changes[key]!r} for this setting")
            todo = changes.get("todo_state") or (todo_status(states) or {}).get("name")
            if statuses != {"done_state"} and changes.get("waiting_state", settings.waiting_state) == todo:
                raise HTTPException(400, f"Approved tasks go to {todo}, so waiting items need another status")
        teams_change = "team_key" in changes or "other_team_keys" in changes
        if teams_change:
            team_key = changes.get("team_key", settings.team_key)
            others = changes.get("other_team_keys", settings.other_team_keys)
            known = [t["key"] for t in linear_call(lambda l: l.teams())]
            if team_key and team_key not in known:
                raise HTTPException(400, f"No Linear team with key {team_key!r}")
            # Each other team once. Your team is not one of them, nor is a team that Linear no longer shows you.
            changes["other_team_keys"] = [k for k in dict.fromkeys(others) if k != team_key and k in known]
        save_override(linear=changes)
        if teams_change:
            team_meta(refresh=True)      # the statuses, projects, client labels and card teams follow the teams
        return settings_body()

    @app.get("/api/setup", dependencies=auth)
    def setup_state() -> dict:
        """What the first-run setup checks: the Linear key, your team, Claude Code, Claude Desktop and gh.
        The checks run at the same time, so the reply waits only for the slowest one."""
        def claude_check() -> tuple[str | None, dict]:
            look_for_claude()
            claude = claude_code.find_claude(settings)
            return claude, claude_code.auth_status(settings) if claude else {}

        def agy_check() -> dict:
            st = agents.check_antigravity_status(settings)
            return {"path": st["path"], "installed": st["installed"], "ready": st["ready"], "detail": st["detail"]}

        with ThreadPoolExecutor(4) as pool:
            claude_future = pool.submit(claude_check)
            agy_future = pool.submit(agy_check)
            desktop = pool.submit(claude_desktop.is_installed)
            gh = pool.submit(gh_state, settings) if settings.dev_tools else None
            try:
                client = linear_factory()
            except (RuntimeError, KeyringError) as exc:  # no key, or the Keychain refused to give it
                linear = {"state": "missing", "viewer_name": None, "error": str(exc)}
            else:
                try:
                    linear = {"state": "ok", "viewer_name": client.viewer_name(), "error": None}
                except LinearAuthError as exc:
                    linear = {"state": "refused", "viewer_name": None, "error": str(exc)}
                except LinearError as exc:               # Linear is down: the setup does not show for that
                    linear = {"state": "unreachable", "viewer_name": None, "error": str(exc)}
                finally:
                    client.close()
        claude, status = claude_future.result()
        return {
            "linear": linear,
            "team_key": settings.team_key,
            "agent": settings.agent,
            "claude_code": {"path": claude and claude_code.tilde(claude), "signed_in": status.get("loggedIn") is True,
                            "email": status.get("email"), "org": status.get("orgName")},
            "antigravity": agy_future.result(),
            "claude_desktop": desktop.result(),
            "gh": {"needed": settings.dev_tools, "state": gh.result() if gh else None},
        }

    @app.get("/api/setup/sources", dependencies=auth)
    def setup_sources() -> dict[str, dict]:
        """Whether the sweep agent can open each source. A few seconds with Claude Code, and no model call."""
        try:
            return agents.source_status(settings)
        except connectors.DiscoveryError as exc:
            raise HTTPException(502, str(exc)) from None

    @app.put("/api/setup/linear-key", dependencies=auth)
    def save_linear_key(body: LinearKeyIn) -> dict:
        """Check the key with Linear, then keep it in the Keychain. A key that Linear refuses is not saved."""
        key = body.key.strip()
        # A 422 reply and an httpx error both repeat the value they refuse, so a bad key stops here.
        if not re.fullmatch(r"[!-~]{1,200}", key):
            raise HTTPException(400, "This is not a Linear key. Copy it again from Linear: "
                                     "the whole key starts with lin_api_.")
        client = linear_for_key(key)
        try:
            client.viewer_name()
        except LinearAuthError:
            raise HTTPException(400, "Linear did not accept this key. Copy it again from Linear: "
                                     "the whole key starts with lin_api_.") from None
        except LinearError as exc:
            raise HTTPException(502, f"Could not check the key with Linear: {exc}") from None
        finally:
            client.close()
        try:
            set_linear_key(key)
        except KeyringError as exc:
            raise HTTPException(500, f"The Keychain did not save the key: {exc}. "
                                     "Try again, and choose Always Allow if macOS asks.") from None
        with lock:
            cache["meta"] = None                     # the team data is read again, with the new key
        return setup_state()

    def run_in_terminal(name: str, folder: str, command: list[str]) -> None:
        """Run ``command`` in ``folder``, in a terminal. A StartError becomes a 502 with its text."""
        claude_code.open_script(claude_code.write_script(settings.home / "start", name, folder, command))

    @app.post("/api/setup/claude-login", dependencies=auth)
    def claude_login() -> dict:
        """Open Terminal with Claude Code's sign-in. The setup reads the result with Check again."""
        claude = claude_code.find_claude(settings) or settings.claude_path
        run_in_terminal("claude-login", str(Path.home()), [claude, "auth", "login"])
        return {"ok": True}

    @app.post("/api/setup/claude-install", dependencies=auth)
    def claude_install() -> dict:
        """Open Terminal with the install of Claude Code, then its sign-in. The setup reads the result with Check again."""
        run_in_terminal("claude-install", str(Path.home()), claude_code.install_command())
        return {"ok": True}

    @app.post("/api/setup/agy-login", dependencies=auth)
    def agy_login() -> dict:
        """Open Terminal with Antigravity's sign-in. Settings and Setup read the result on Recheck / Check again."""
        agy = agents.find_agy(settings) or agents._resolve_agy_path(settings)
        run_in_terminal("agy-login", str(Path.home()), [agy, "login"])
        return {"ok": True}

    @app.put("/api/settings/slack-groups", dependencies=auth)
    def set_slack_groups(body: SlackGroupsIn) -> dict:
        """The Slack user groups that include you ("@data-team, @analytics"): the sweep reads what is sent to them."""
        handles = list(dict.fromkeys("@" + g.lstrip("@") for g in re.split(r"[\s,]+", body.slack_groups) if g.strip("@")))
        bad = next((g for g in handles if not re.fullmatch(r"@[\w.-]+", g)), None)
        if bad:
            raise HTTPException(400, f"{bad} is not a Slack handle: use letters, numbers, dots, dashes and underscores.")
        save_override(slack_groups=handles)
        return settings_body()

    @app.put("/api/settings/sides", dependencies=auth)
    def set_sides(body: SidesIn) -> dict:
        """Which sides of the work you have: Client (tab, balance, meeting prep), Dev tools (Pull requests, review
        cards, coding agents), Hours, and Weekly check-in. Internal is always on, and every issue shows there when
        Client is off."""
        changes = body.model_dump(include=body.model_fields_set)
        if "missions_initiative" in changes:
            changes["missions_initiative"] = changes["missions_initiative"].strip()
        save_override(sides=changes)
        return settings_body()

    @app.put("/api/settings/notifications", dependencies=auth)
    def set_notifications(body: NotificationsIn) -> dict:
        """Settings → Notifications: delivery mode (each, digest, off), per-kind toggles, and daily digest hour."""
        save_override(notifications=body.model_dump(include=body.model_fields_set))
        return settings_body()

    @app.put("/api/settings/meeting-prep", dependencies=auth)
    def set_meeting_prep(body: MeetingPrepIn) -> dict:
        """A prep card for each meeting with people from outside. Off, the sweep still reads the day's agenda."""
        save_override(meeting_prep=body.meeting_prep)
        return settings_body()

    @app.put("/api/settings/marked", dependencies=auth)
    def set_marked(body: MarkedIn) -> dict:
        """A card for each Slack message that you save for Later, and for each email that you star."""
        save_override(**body.model_dump(exclude_none=True))
        return settings_body()

    @app.put("/api/settings/client-logos", dependencies=auth)
    def set_client_logos(body: ClientLogosIn) -> dict:
        """Look up client site icons on the web (Google and DuckDuckGo). Off by default."""
        save_override(client_logos=body.client_logos)
        return settings_body()

    @app.put("/api/settings/prompts/{kind}", dependencies=auth)
    def set_prompt(kind: Literal["code", "review", "chat"], body: PromptIn) -> dict:
        """Save the code prompt (a start in periscope or in a worktree), the review prompt (Review in To review, and
        periscope for a review ticket's PR) or the chat prompt (the desktop apps). An empty prompt, or the default's
        text, follows the default."""
        prompt = body.prompt.strip()
        if kind == "chat" and prompt.startswith("/"):
            raise HTTPException(400, "The chat prompt cannot start with /.")    # Claude Desktop refuses that link
        default = {"code": DEFAULT_CODE_PROMPT, "review": DEFAULT_REVIEW_PROMPT, "chat": DEFAULT_CHAT_PROMPT}[kind]
        save_override(start={f"{kind}_prompt": own_prompt(prompt, default)})
        return settings_body()

    @app.put("/api/settings/periscope", dependencies=auth)
    def set_periscope(body: PeriscopeIn) -> dict:
        """Where periscope listens; it turns on Start in periscope."""
        url = body.periscope_url.strip()
        if url and not is_periscope_url(url):
            raise HTTPException(400, "Give an address on this Mac with its port, for example http://127.0.0.1:17374.")
        save_override(start={"periscope_url": url})
        return settings_body()

    @app.put("/api/settings/session-comment", dependencies=auth)
    def set_session_comment(body: SessionCommentIn) -> dict:
        """Whether a start adds a comment with its session to the issue."""
        save_override(start={"session_comment": body.session_comment})
        return settings_body()

    @app.put("/api/settings/source-prompts/{key}", dependencies=auth)
    def set_source_prompt(key: str, body: PromptIn) -> dict:
        """Save the sweep prompt of a source, and the default it replaces. An empty prompt, or the default's text,
        follows the default."""
        if key not in SOURCE_PROMPTS:
            raise HTTPException(404, f"{key} has no sweep prompt.")
        default = default_source_prompt(settings, key)
        custom = own_prompt(body.prompt, default)
        save_override(
            source_prompts={key: custom},
            replaced_defaults={key: custom and default},
            prompt_agents={key: settings.agent if custom else ""},
        )
        return settings_body()

    @app.put("/api/settings/every-source", dependencies=auth)
    def set_every_source_rules(body: PromptIn) -> dict:
        """Save the rules for every source, which Claude reads after the prompts of all sources. Empty: no rules."""
        save_override(every_source_rules=body.prompt.strip())
        return settings_body()

    @app.put("/api/settings/team-rule", dependencies=auth)
    def set_team_rule(body: PromptIn) -> dict:
        """Save the team rule, which says when a card goes to a team other than yours, and the default it replaces.
        An empty rule, or the default's text, follows the default."""
        custom = own_prompt(body.prompt, TEAM_RULE)
        save_override(team_rule=custom, replaced_defaults={"team_rule": custom and TEAM_RULE})
        return settings_body()

    # ---- team preset ------------------------------------------------------------------
    preset_undo: list[dict] = []     # the values that each import replaced, by their place in settings.json

    def preset_name(path: str) -> str:
        section, _, key = path.partition(".")
        return f"{next(name for k, name, _ in SOURCE_INFO if k == key)} prompt" if section == "source_prompts" else PRESET_NAMES[path]

    def save_preset(new: dict) -> dict:
        """Put these values in settings.json, apply them, and return the ones they replace."""
        with overrides_lock:
            data = read_overrides()
            old = {path: preset.get(data, path) for path in new}
            for path, value in new.items():
                preset.put(data, path, value)
            write_overrides(data)
            reload_settings()
        with lock:
            cache["meta"] = None                     # the statuses, projects and client labels follow the team
        return old

    @app.post("/api/settings/preset/export", dependencies=auth)
    def export_preset() -> dict:
        """Write the team preset to a file in the TodoHub folder, and say what is in it."""
        found = preset.export(settings)
        path = settings.home / preset.FILE
        path.write_text(json.dumps(found, indent=2, ensure_ascii=False))
        return {"path": str(path), "values": [{"name": preset_name(k), "new": v} for k, v in found.items() if k != preset.MARK]}

    @app.post("/api/settings/preset", dependencies=auth)
    def import_preset(body: PresetIn) -> dict:
        """What a team preset changes here, and what it cannot change. ``apply`` saves the changes."""
        if preset.MARK not in body.preset:
            raise HTTPException(400, "This file is not a TodoHub team preset.")
        found, skipped = preset.read(body.preset, settings)
        notes = [f"Skipped, because this version of TodoHub does not take them from a preset: {', '.join(skipped)}."] if skipped else []
        if {"linear.team_key", "linear.other_team_keys"} & found.keys():
            known = [t["key"] for t in linear_call(lambda l: l.teams())]
            team = found.get("linear.team_key", settings.team_key)
            others = found.get("linear.other_team_keys", [])
            missing = [k for k in dict.fromkeys([team, *others]) if k and k not in known]
            if missing:
                notes.append(f"Skipped, because Linear does not show you the team: {', '.join(missing)}.")
            if team in missing:                      # its statuses go with it
                found = {k: v for k, v in found.items() if k != "linear.team_key" and not k.endswith("_state")}
            if others := [k for k in others if k in known and k != team]:
                found["linear.other_team_keys"] = others
            else:
                found.pop("linear.other_team_keys", None)
        now = preset.values(settings)
        new = {k: v for k, v in found.items() if v != now[k]}
        if body.apply and new:
            saved = dict(new)                        # with a prompt go the default it replaces and its agent, as in a save
            for k in new:
                section, _, source = k.partition(".")
                if section == "source_prompts":
                    saved |= {f"replaced_defaults.{source}": default_source_prompt(settings, source),
                              f"prompt_agents.{source}": settings.agent}
                elif k == "team_rule":
                    saved["replaced_defaults.team_rule"] = TEAM_RULE
            preset_undo.append(save_preset(saved))
            if "schedule" in new:
                reload_schedule()
        return {"changes": [{"name": preset_name(k), "old": now[k], "new": v} for k, v in new.items()],
                "same": len(found) - len(new), "notes": notes}

    @app.post("/api/settings/preset/undo", dependencies=auth)
    def undo_preset() -> dict:
        """Put back the values that the last import replaced."""
        if not preset_undo:
            raise HTTPException(409, "There is no import to undo.")
        old = preset_undo.pop()
        save_preset(old)
        if "schedule" in old:
            reload_schedule()
        return {"ok": True}

    @app.post("/api/settings/repos", dependencies=auth)
    def add_repo(body: RepoIn) -> dict:
        """Add the top folder of the git repo that ``path`` is in to the repos that a start can use."""
        path = body.path.strip()
        top = claude_code.repo_top(path)
        if top is None:
            raise HTTPException(400, f"Not a git repo: {claude_code.tilde(path)}")
        if top not in settings.repos:
            save_override(start={"repos": [*settings.repos, top]})
        return settings_body()

    @app.delete("/api/settings/repos", dependencies=auth)
    def remove_repo(repo: str) -> dict:
        save_override(start={"repos": [r for r in settings.repos if r != repo]})
        return settings_body()

    # ---- review queue -----------------------------------------------------------------
    @app.get("/api/candidates", dependencies=auth)
    def candidates(status: str = "pending") -> list[dict]:
        if status not in ("pending", "approved", "dropped"):
            raise HTTPException(400, "status must be pending, approved or dropped")
        rows = db.list_candidates(status)
        open_titles = {i["identifier"]: i["title"] for i in db.get_meta("open_issues", [])}
        for c in rows:
            if not c.get("category"):       # candidates from before task types existed
                c["category"] = categorize(c["title"], signal=c["signal"], source=c["source"])
            c["mute_keys"] = mutes.keys(c)
            if c.get("possible_duplicate") and not c.get("duplicate_advice"):   # from before advice existed
                c["duplicate_advice"], c["duplicate_reason"] = tools.advise_duplicate(
                    c["title"], c["possible_duplicate"], open_titles.get(c["possible_duplicate"]))
        return rows

    @app.post("/api/candidates/recheck", dependencies=auth)
    def recheck_handled() -> dict:
        """Compare pending candidates with my open and recently closed issues now (the sweep does
        this too). Returns how many look handled in Linear already."""
        since = (datetime.now(timezone.utc) - timedelta(days=handled.CLOSED_LOOKBACK_DAYS)).replace(microsecond=0).isoformat()
        group = settings.client_label_group
        def fetch(l: Linear) -> tuple[list[dict], list[dict]]:
            return ([handled.slim(i, group) for i in l.my_open_issues()],
                    [handled.slim(i, group) for i in l.my_closed_issues(since)])
        open_issues, closed = linear_call(fetch)
        return {"flagged": handled.recheck(db, open_issues, closed, waiting_state=settings.waiting_state)}

    @app.post("/api/candidates/{cid}/keep", dependencies=auth)
    def keep_candidate(cid: int) -> dict:
        """Not handled after all: clear the flag and don't match it to that issue again."""
        handled.keep(db, candidate_or_404(cid))
        return candidate_or_404(cid)

    @app.post("/api/projects", dependencies=auth)
    def create_project(body: ProjectIn) -> dict:
        """The open project with the same name key ("Todo Hub" is TodoHub), added to the team in Linear
        when there is none."""
        name = body.name.strip()
        if not name:
            raise HTTPException(400, "The project name can't be empty")
        with create_lock:
            m = team_meta(refresh=True)
            project = next((p for p in m.projects if name_key(p["name"]) == name_key(name)), None)
            if not project:
                project = linear_call(lambda l: l.create_project(name, m.team_id))
                team_meta(refresh=True)      # the pickers and the card edit check know the project now
            return project

    @app.post("/api/client-labels", dependencies=auth)
    def create_client_label(body: ClientLabelIn) -> dict:
        """The client label with the same name key ("Globex, Inc." is Globex), added to Linear's
        client label group when there is none."""
        name = body.name.strip()
        if not name:
            raise HTTPException(400, "The client label name can't be empty")
        label, created = ensure_client_label(name)
        return {**label, "created": created}

    @app.patch("/api/candidates/{cid}", dependencies=auth)
    def edit_candidate(cid: int, edit: CandidateEdit) -> dict:
        c = candidate_or_404(cid)
        changes = edit.model_dump(include=edit.model_fields_set)
        if changes.get("client_label"):
            if changes["client_label"] not in db.get_meta("client_labels", []):
                raise HTTPException(400, f"Unknown client label {changes['client_label']!r}")
        if changes.get("project"):
            if changes["project"] not in db.get_meta("projects", []):
                raise HTTPException(400, f"Unknown project {changes['project']!r}")
        if "project" in changes and "milestone" not in changes:
            changes["milestone"] = None         # a milestone belongs to one project
        if changes.get("milestone"):
            project = changes.get("project", c["project"])
            if changes["milestone"] not in [x["name"] for x in db.get_meta("milestones", {}).get(project or "", []) if not x["done"]]:
                raise HTTPException(400, f"Unknown milestone {changes['milestone']!r} for project {project!r}")
        return db.update_candidate(cid, **changes)

    def source_line(c: dict) -> str:
        source = SOURCE_NAMES.get(c["source"], c["source"])
        return f"**Source:** [{source}]({c['source_url']})" if c.get("source_url") else f"**Source:** {source}"

    def remove_from_today(issue_id: str) -> dict | None:
        """Take an issue off today's Today list when closed or canceled. Returns what undo needs to restore it."""
        day = today_str()
        ids = [i["issue_id"] for i in db.get_today(day)]
        if issue_id not in ids:
            return None
        pos = ids.index(issue_id)
        db.set_today(day, [x for x in ids if x != issue_id])
        return {"day": day, "issue_id": issue_id, "position": pos}

    def act_on_issue(c: dict, m: TeamMeta, edit: ApproveIn) -> dict:
        """Approve a 'close', 'comment', or 'stale' candidate acting on an existing Linear issue."""
        warnings: list[str] = []
        undo: dict = {"comments": []}
        closed_or_canceled = False

        def run(l: Linear) -> dict:
            nonlocal closed_or_canceled
            target = l.get_issue(c["target_issue"])
            undo["issue"] = target["id"]

            def move_status(picker, kind_name: str) -> dict:
                nonlocal closed_or_canceled
                dest = picker(issue_team_states(l, m, (target.get("team") or {}).get("id")))
                if not dest:
                    raise LinearError(f"{c['target_issue']}'s team has no {kind_name} status")
                moved = l.update_issue(target["id"], {"stateId": dest["id"]})
                undo["restore"] = {"stateId": target["state"]["id"]}
                closed_or_canceled = True
                return moved

            if c["kind"] == "close":
                closed = move_status(done_status, "completed")
                quote = "\n".join("> " + line for line in (c.get("excerpt") or "").splitlines())
                try:
                    undo["comments"].append(l.create_comment(target["id"], "\n\n".join(
                        part for part in (f"Closed from TodoHub: {c.get('why') or 'done'}", quote, source_line(c)) if part)))
                except LinearError as exc:
                    warnings.append(f"Closed, but the comment wasn't added: {exc}")
                return closed
            if c["kind"] == "stale":
                action = edit.stale_action
                if action == "close":
                    return move_status(done_status, "completed")
                if action == "cancel":
                    return move_status(canceled_status, "canceled")
                if action == "redate":
                    updated_issue = l.update_issue(target["id"], {"dueDate": c["due_date"]})
                    undo["restore"] = {"dueDate": target.get("dueDate")}
                    return updated_issue
                # action == "lower_priority"
                current_prio = int(target.get("priority") or 0)
                new_prio = int(edit.priority) if "priority" in edit.model_fields_set and edit.priority is not None else (
                    3 if current_prio == 1 else 4
                )
                updated_issue = l.update_issue(target["id"], {"priority": new_prio})
                undo["restore"] = {"priority": current_prio}
                return updated_issue
            if c["kind"] == "followup":
                next_due = settings.add_working_days(date.fromisoformat(today_str()), settings.followup_days).isoformat()
                current_due = target.get("dueDate")
                if current_due and current_due >= next_due:
                    warnings.append(f"{target['identifier']} is already due {current_due}, so its due date was kept.")
                    return target
                updated_issue = l.update_issue(target["id"], {"dueDate": next_due})
                undo["restore"] = {"dueDate": current_due}
                return updated_issue
            undo["comments"].append(l.create_comment(target["id"], f"{c['comment']}\n\n{source_line(c)}"))
            return target

        issue = linear_call(run)
        if closed_or_canceled:
            if removed := remove_from_today(issue["id"]):
                undo["restore_today"] = removed
        updated = db.decide(c["id"], "approved", issue["identifier"], issue["url"])
        undo["comments"] = [x for x in undo["comments"] if x]
        db.set_undo(c["id"], undo)
        return {"candidate": updated, "issue": shape_issues([issue])[0],
                "subtasks": [], "warnings": warnings, "created_label": None}

    def add_to_today(issue_id: str, warnings: list[str]) -> dict | None:
        """Put an issue at the end of today's Today list. Returns what undo needs to take it off again, or None
        when it is on the list already or the list is full."""
        day = today_str()
        ids = [i["issue_id"] for i in db.get_today(day)]
        if issue_id in ids:
            return None
        if len(ids) >= TODAY_MAX:
            warnings.append(f"Today is full ({TODAY_MAX} issues), so the issue is not on it.")
            return None
        db.set_today(day, [*ids, issue_id])
        return {"day": day, "issue_id": issue_id}

    def add_subtasks_to_today(subtasks: list[dict], warnings: list[str]) -> None:
        """Put the subtasks that approve made on Today, with one warning for those that do not fit."""
        left = [s["identifier"] for s in subtasks if not add_to_today(s["id"], [])]
        if left:
            warnings.append(f"Today is full ({TODAY_MAX} issues), so {', '.join(left)} "
                            f"{'is' if len(left) == 1 else 'are'} not on it.")

    @app.post("/api/candidates/{cid}/approve", dependencies=auth)
    def approve(cid: int, edit: ApproveIn | None = None) -> dict:
        c = candidate_or_404(cid)
        if c["status"] != "pending":
            raise HTTPException(409, f"Already {c['status']}")
        edit = edit or ApproveIn()
        if c["kind"] == "stale" and not edit.stale_action:
            raise HTTPException(400, "stale_action is required for stale issue cards")
        if edit.model_fields_set:
            c = edit_candidate(cid, edit)
        if not db.claim(cid):
            raise HTTPException(409, "Already being approved")
        try:
            return approve_claimed(c, edit)
        finally:
            db.release(cid)      # no-op once the candidate is marked approved

    def approve_claimed(c: dict, edit: ApproveIn) -> dict:
        cid = c["id"]
        m = team_meta()
        if not settings.quote_excerpt:
            c = {**c, "excerpt": None, "prep_brief": {}}      # a local copy: the card keeps both
        if c["kind"] in ("close", "comment", "stale", "followup"):
            return act_on_issue(c, m, edit)

        warnings: list[str] = []
        if edit.delegate_id:      # the issue is the teammate's: not on your Today list
            edit = edit.model_copy(update={"for_today": False})
        by_key = {t["key"]: t for t in cache["teams"]}
        if edit.team_key and edit.team_key not in by_key:
            raise HTTPException(400, f"{edit.team_key} is not one of your teams: add it in Settings → Linear")
        # The team picked on the card, else the one the sweep recommends, else yours.
        team = by_key.get(edit.team_key or c.get("team_key")) or cache["teams"][0]
        team_key, team_id, states = team["key"], team["id"], m.states
        if team_id != m.team_id:
            c = {**c, "project": None}      # the projects on the card are your team's
            if team["private"]:
                c = {**c, "excerpt": None, "prep_brief": {}, "new_client_label": None}
            states = linear_call(lambda l: l.team_states(team_id))
        state_name = settings.waiting_state if c["kind"] == "waiting" else settings.todo_state
        state = next((s for s in states if s["name"] == state_name), None) or todo_status(states)
        if not state:
            raise HTTPException(500, f"Team {team_key} has no not-started status")
        assignee_id, delegate = m.viewer_id, None
        if edit.delegate_id:
            delegate = next((u["name"] for u in linear_call(lambda l: l.users()) if u["id"] == edit.delegate_id), None)
            if not delegate:
                raise HTTPException(400, "That teammate is not in Linear any more")
            assignee_id = edit.delegate_id
        if state["name"] != state_name:
            warnings.append(f"Team {team_key} has no {state_name} status, so the issue is in {state['name']}.")
        label_ids = [l["id"] for l in m.client_labels if l["name"] == c["client_label"]]
        # A client label group made in your team has labels that another team can't use.
        if (label_ids or c.get("new_client_label")) and (m.client_group or {}).get("team_id") not in (None, team_id):
            warnings.append(f"Client labels belong to team {settings.team_key}, so the issue has no client label.")
            label_ids, c = [], {**c, "new_client_label": None}
        created_label = None
        if c.get("new_client_label"):
            label, created = ensure_client_label(c["new_client_label"])
            label_ids = [label["id"]]
            created_label = label["name"] if created else None
            db.update_candidate(cid, client_label=label["name"])     # also clears new_client_label
        project_id = next((p["id"] for p in m.projects if p["name"] == c.get("project")), None)
        milestone_id = (milestone_of(c, m.milestones) or {}).get("id") if project_id else None
        if project_id and c.get("milestone") and not milestone_id:
            warnings.append(f"{c['project']} has no milestone {c['milestone']!r} in Linear now, so the issue has no milestone.")
        # A priority picked in the card wins, even "No priority" (0).
        chosen_priority = edit.priority if "priority" in edit.model_fields_set else None
        priority = chosen_priority if chosen_priority is not None else (c["priority"] or settings.default_priority)
        # With due_today, a task with no date is due the day it is approved, unless the card cleared the date.
        due_date = c["due_date"]
        if not due_date and c["kind"] == "task" and "due_date" not in edit.model_fields_set and settings.due_today:
            due_date = today_str()
        issue = linear_call(lambda l: l.create_issue(
            team_id=team_id, title=c["title"], description=issue_description(c),
            assignee_id=assignee_id, state_id=state["id"], priority=priority,
            due_date=due_date, label_ids=label_ids, project_id=project_id, project_milestone_id=milestone_id,
            subscriber_ids=[m.viewer_id] if delegate else None,      # you follow what you hand out
        ))
        # The parent issue exists now, so mark the candidate approved before the extras:
        # a failure below must not lead to a second issue on retry.
        updated = db.decide(cid, "approved", issue["identifier"], issue["url"], delegate=delegate)
        undo = {"issues": [issue["id"]]}     # newest last; undo deletes them in reverse
        if created_label:
            undo["created_label"] = created_label     # undo keeps the label and says so
        if edit.for_today and (added := add_to_today(issue["id"], warnings)):
            undo["today"] = added
        db.set_undo(cid, undo)
        created: list[dict] = []

        client = linear_factory()
        try:
            source = SOURCE_NAMES.get(c["source"], c["source"])
            links = ([{"url": c["source_url"], "title": source}] if c.get("source_url") else []) + c["links"]
            for link in links:
                try:
                    client.add_link(issue["id"], link["url"], link["title"])
                except LinearError as exc:
                    warnings.append(f"Link not attached ({link['title']}): {exc}")
            for sub in c["subtasks"]:
                try:
                    child = client.create_issue(
                        team_id=team_id, title=sub["title"],
                        description=f"Part of {issue['identifier']}: {c['title']}",
                        assignee_id=assignee_id, state_id=state["id"], priority=priority,
                        due_date=sub.get("due_date"), label_ids=label_ids, parent_id=issue["id"],
                        project_id=project_id, project_milestone_id=milestone_id,
                    )
                    created.append(shape_issue(child, settings))
                    undo["issues"].append(child["id"])
                    db.set_undo(cid, undo)
                except LinearError as exc:
                    warnings.append(f"Subtask not created ({sub['title']}): {exc}")
        finally:
            client.close()
        if edit.for_today:
            add_subtasks_to_today(created, warnings)

        return {
            "candidate": updated,
            "issue": shape_issues([issue])[0],
            "subtasks": created,
            "warnings": warnings,
            "created_label": created_label,
        }

    @app.post("/api/candidates/{cid}/replied", dependencies=auth)
    def replied(cid: int) -> dict:
        """Mark a card you answered as Replied: approved with no Linear issue. The sweep counts it as kept, and
        reads the thread for a new ask for a week."""
        c = candidate_or_404(cid)
        if c["status"] != "pending":
            raise HTTPException(409, f"Already {c['status']}")
        updated = db.decide(cid, "approved", replied=True)
        db.set_undo(cid, {"issues": []})       # nothing in Linear to reverse
        return updated

    @app.get("/api/teammates", dependencies=auth)
    def teammates(team_key: str | None = None) -> list[dict]:
        """Who Delegate to… can give an issue of this team to: the active members but you. Only a member of a
        private team can have its issues."""
        me = team_meta().viewer_id
        team = next((t for t in cache["teams"] if t["key"] == team_key), None)
        if team and team["private"]:
            return [u for u in linear_call(lambda l: l.team_members(team["id"])) if u["id"] != me]
        return [u for u in linear_call(lambda l: l.users()) if u["id"] != me]

    @app.post("/api/candidates/{cid}/merge", dependencies=auth)
    def merge(cid: int, body: MergeIn | None = None) -> dict:
        """Add a candidate to the open issue it is linked to, instead of making a new issue: the
        comment, its links, its subtasks as sub-issues and, when asked, its due date and priority."""
        c = candidate_or_404(cid)
        if c["status"] != "pending":
            raise HTTPException(409, f"Already {c['status']}")
        if c["kind"] not in ("task", "waiting") or not c.get("possible_duplicate"):
            raise HTTPException(400, "Only a task linked to an open issue can be merged")
        body = body or MergeIn()
        if body.model_fields_set:
            c = edit_candidate(cid, body)
        if not c.get("comment"):
            raise HTTPException(400, "A merge needs a comment")
        if not db.claim(cid):
            raise HTTPException(409, "Already being approved")
        try:
            return merge_claimed(c, body)
        finally:
            db.release(cid)

    def merge_claimed(c: dict, body: MergeIn) -> dict:
        cid = c["id"]
        m = team_meta()
        warnings: list[str] = []
        created: list[dict] = []
        try:
            client = linear_factory()
        except RuntimeError as exc:      # missing API key
            raise HTTPException(503, str(exc))
        try:
            try:
                target = client.get_issue(c["possible_duplicate"])
                comment_id = client.create_comment(
                    target["id"], f"{c['comment']}\n\n{source_line(c)}\n\n_Merged from TodoHub._")
            except LinearError as exc:
                raise HTTPException(502, str(exc))
            # The comment is in, so the candidate counts as handled; the rest is best effort.
            updated = db.decide(cid, "approved", target["identifier"], target["url"])
            undo: dict = {"issue": target["id"], "comments": [comment_id] if comment_id else [],
                          "attachments": [], "issues": []}
            if body.for_today and (added := add_to_today(target["id"], warnings)):
                undo["today"] = added
            db.set_undo(cid, undo)

            # The app's copy of the issue can be old: change a field only if the card's value is still
            # sooner (due date) or higher (priority: a smaller number, 0 is none) than the issue's now.
            changes = {}
            if (body.move_due_date and c["due_date"]
                    and (not target.get("dueDate") or c["due_date"] < target["dueDate"])):
                changes["dueDate"] = c["due_date"]
            if (body.raise_priority and c["priority"]
                    and (not target.get("priority") or c["priority"] < target["priority"])):
                changes["priority"] = c["priority"]
            if changes:
                undo["restore"] = {field: target.get(field) for field in changes}
                db.set_undo(cid, undo)
                try:
                    target = client.update_issue(target["id"], changes)
                except LinearError as exc:
                    undo.pop("restore")
                    db.set_undo(cid, undo)
                    what = " and ".join(name for field, name in (("dueDate", "due date"), ("priority", "priority"))
                                        if field in changes)
                    warnings.append(f"{target['identifier']}'s {what} {'were' if len(changes) > 1 else 'was'} "
                                    f"not changed: {exc}")

            source = SOURCE_NAMES.get(c["source"], c["source"])
            links = ([{"url": c["source_url"], "title": source}] if c.get("source_url") else []) + c["links"]
            try:
                have = client.attachment_urls(target["id"]) if links else []
            except LinearError:
                have = []
            for link in links:
                if link["url"] in have:
                    continue          # already on the issue; leave it alone (and out of undo)
                try:
                    attachment_id = client.add_link(target["id"], link["url"], link["title"])
                    if attachment_id:
                        undo["attachments"].append(attachment_id)
                        db.set_undo(cid, undo)
                except LinearError as exc:
                    warnings.append(f"Link not attached ({link['title']}): {exc}")

            if c["subtasks"]:
                label_ids = [l["id"] for l in m.client_labels if l["name"] == c["client_label"]]
                priority = c["priority"] or target.get("priority") or settings.default_priority
                try:
                    team_id, state_id = sub_issue_team(client, m, target)      # one status read for them all
                except LinearError as exc:
                    warnings += [f"Subtask not created ({sub['title']}): {exc}" for sub in c["subtasks"]]
                else:
                    for sub in c["subtasks"]:
                        try:
                            child = create_sub_issue(
                                client, m, target, sub["title"], team_id=team_id, state_id=state_id,
                                label_ids=label_ids, priority=priority, due_date=sub.get("due_date"),
                            )
                            created.append(shape_issue(child, settings))
                            undo["issues"].append(child["id"])
                            db.set_undo(cid, undo)
                        except LinearError as exc:
                            warnings.append(f"Subtask not created ({sub['title']}): {exc}")
        finally:
            client.close()
        if body.for_today:
            add_subtasks_to_today(created, warnings)
        return {"candidate": updated, "issue": shape_issues([target])[0], "subtasks": created,
                "warnings": warnings}

    # ---- mute rules ---------------------------------------------------------------------
    @app.get("/api/recaps", dependencies=auth)
    def list_recaps() -> list[dict]:
        return db.list_recaps()

    @app.put("/api/recaps/{meeting_id}", dependencies=auth)
    def set_recap(meeting_id: str, body: RecapIn) -> dict:
        """You copied or dismissed the draft (done), or took that back."""
        if not db.set_recap_done(meeting_id, body.done):
            raise HTTPException(404, "No recap for this meeting")
        return {"done": body.done}

    @app.get("/api/mutes", dependencies=auth)
    def list_mutes() -> list[dict]:
        return db.list_mutes()

    @app.post("/api/mutes", dependencies=auth)
    def add_mute(body: MuteIn) -> dict:
        """Stop proposing tasks from a sender, channel or repo. With drop_pending, cards already
        waiting in the Inbox from it are dropped too (as noise); their ids come back for undo."""
        value = body.value.strip().lower() if body.kind != "channel" else body.value.strip()
        rule = db.add_mute(body.kind, body.source, value, body.label.strip())
        dropped: list[int] = []
        if body.drop_pending:
            key = (rule["kind"], rule["source"], rule["value"])
            for c in db.list_candidates("pending"):
                if key in {(k["kind"], k["source"], k["value"]) for k in mutes.keys(c)}:
                    db.decide(c["id"], "dropped", drop_reason="noise")
                    dropped.append(c["id"])
        return {"rule": rule, "dropped_ids": dropped}

    @app.delete("/api/mutes/{rule_id}", dependencies=auth)
    def delete_mute(rule_id: int) -> dict:
        if not db.delete_mute(rule_id):
            raise HTTPException(404, "No such mute rule")
        return {"deleted": rule_id}

    @app.post("/api/mutes/decline", dependencies=auth)
    def decline_mute(body: MuteIn) -> dict:
        """'Not now' on a suggestion: don't suggest muting this one again."""
        mutes.decline(db, {"kind": body.kind, "source": body.source, "value": body.value})
        return {"declined": True}

    @app.get("/api/candidates/{cid}/mute-suggestion", dependencies=auth)
    def mute_suggestion(cid: int) -> dict:
        """After a drop: a sender, channel or repo worth muting, or null."""
        return {"suggestion": mutes.suggestion(db, candidate_or_404(cid))}

    @app.post("/api/candidates/{cid}/drop", dependencies=auth)
    def drop(cid: int, body: DropIn | None = None) -> dict:
        c = candidate_or_404(cid)
        if c["status"] != "pending":
            raise HTTPException(409, f"Already {c['status']}")
        reason = body.reason if body else "other"
        note = (" ".join((body.note or "").split()) or None) if (body and reason == "other") else None
        return db.decide(cid, "dropped", drop_reason=reason, drop_note=note)

    def utc(at: datetime) -> str:
        return at.astimezone(timezone.utc).replace(microsecond=0).isoformat()

    def completed_since_weeks(weeks: int) -> list[dict]:
        since = utc(stats.first_day(weeks))
        raw = linear_call(lambda l: l.my_completed_issues(since))
        return [shape_issue(i, settings) for i in raw]

    @app.get("/api/stats/balance", dependencies=auth)
    def balance_stats(weeks: int = 8) -> dict:
        weeks = max(1, min(weeks, 26))
        return stats.balance(completed_since_weeks(weeks), weeks, target=settings.client_share_target)

    @app.get("/api/stats/issues", dependencies=auth)
    def issue_stats(weeks: int = 8, end: date | None = None) -> dict:
        """Per week, my issues opened, closed (with the days each took, and how many met their due date) and still open: for all of them, for each list, for each client
        (None: no client), and for each project of the Internal list (None: no project). ``end``: a day in the
        last week; default, this week."""
        weeks = max(1, min(weeks, 28))          # twice a quarter of 14 weeks
        starts = stats.week_starts(weeks, end)
        since, before = utc(stats.midnight(starts[0])), utc(stats.midnight(starts[-1] + timedelta(days=7)))
        clients: dict = {}
        for i in linear_call(lambda l: l.my_issue_dates(since, before)):
            clients.setdefault(client_label_of(i, settings.client_label_group), []).append(i)
        issues = [{**i, "list": list_of(c, settings)} for c, found in clients.items() for i in found]
        projects: dict = {}
        for i in issues:
            if i["list"] == "internal":
                projects.setdefault((i["project"] or {}).get("name"), []).append(i)
        counts = lambda found: stats.issue_counts(found, weeks, end)
        return {**stats.by_list(issues, counts), "clients": [{"client": c, **counts(found)} for c, found in clients.items()],
                "projects": [{"project": p, **counts(found)} for p, found in projects.items()]}

    @app.get("/api/stats/cost", dependencies=auth)
    def cost_stats(weeks: int = 8, end: date | None = None) -> dict:
        """What every run in the weeks cost, and the day of the first recorded run (None: no run yet)."""
        weeks = max(1, min(weeks, 26))
        starts = stats.week_starts(weeks, end)
        first = db.first_run_at()
        return {"usd": round(db.cost_since(utc(stats.midnight(starts[0])), utc(stats.midnight(starts[-1] + timedelta(days=7)))), 2),
                "first_run": first and stats.local_date(first).isoformat()}

    @app.get("/api/stats/today", dependencies=auth)
    def today_stats() -> dict:
        """For Wrap my day: the issues opened today (as Insights counts them), the pull requests reviewed and
        merged today, and this week's stars for the night sky (``stats.sky``). A source that cannot be read gives
        None for its counts, no stars, and its error; with neither source, the stars are None. The project names
        are the ones /api/meta saved last, so a pull request keeps its project while Linear is down."""
        today = date.fromisoformat(today_str())
        since, before = utc(stats.midnight(today)), utc(stats.midnight(today + timedelta(days=1)))
        out = {"opened": None, "linear_error": None, "reviewed": None, "merged": None, "github_error": None, "stars": None}
        closed = prs = None
        with ThreadPoolExecutor(2) as pool:          # GitHub takes 1 to 3 s; read Linear at the same time
            github = pool.submit(pulls.daily, settings, _env(), today) if settings.dev_tools else None
            try:
                opened = stats.opened(linear_call(lambda l: l.my_issue_dates(since, before)), today, today + timedelta(days=1))
                closed = completed_since_weeks(1)
                out["opened"] = opened
            except HTTPException as exc:
                out["linear_error"] = exc.detail
            try:
                counts = github.result() if github else None
                if counts:
                    prs = counts.pop("merged_prs")
                    out.update(counts)
            except SourceError as exc:
                out["github_error"] = str(exc)
        if closed is not None or prs is not None:
            out["stars"] = stats.sky(closed or [], prs or [], db.get_meta("projects", []))
        return out

    # ---- hours by client ----------------------------------------------------------------------
    def require_hours() -> None:
        if not settings.hours:
            raise HTTPException(404, "Hours are off in Settings → You.")

    hours_auth = [*auth, Depends(require_hours)]

    def estimate_error(first: date, last: date) -> str | None:
        """Bring the stored estimate up to date. When Linear or the session files cannot be read, say why; what is stored stays."""
        with hours_lock:
            if not hours.pending_days(db, first, last):
                return None
            try:
                linear_call(lambda l: hours.bring_up_to_date(db, settings, l, first, last))
            except HTTPException as exc:
                return exc.detail
            except OSError as exc:
                return str(exc)
        return None

    def require_clients(names: set[str]) -> None:
        if names - set(db.get_meta("client_labels", [])):
            team_meta(refresh=True)                   # a label made since the last read
        if unknown := names - set(db.get_meta("client_labels", [])):
            raise HTTPException(422, f"No client label {sorted(unknown)[0]!r}")

    @app.get("/api/hours/day", dependencies=hours_auth)
    def hours_day(day: date) -> dict:
        """For the hours step of Wrap my day: the estimate of one day, the hours you gave for it, and its meetings
        with people from outside (the agenda keeps the latest few days only)."""
        error, iso = estimate_error(day, day), day.isoformat()
        agenda = (db.get_meta("agendas", {}) or {}).get(iso) or []
        return {"rows": hours.stored(db, day, day, client_side=settings.client_side).get(iso, []),
                "answers": db.hours_answers(iso, iso).get(iso, {}),
                "meetings": [e for e in agenda if e["external"]], "error": error}

    @app.put("/api/hours/day", dependencies=hours_auth)
    def set_hours_day(body: HoursIn) -> dict:
        """Your hours for one day replace its earlier answers. A client you leave out keeps its estimate."""
        if body.day > date.fromisoformat(today_str()):
            raise HTTPException(422, "That day has not come yet.")
        iso = body.day.isoformat()
        existing = ({r["client"] for r in hours.stored(db, body.day, body.day, client_side=settings.client_side).get(iso, [])}
                    | set(db.hours_answers(iso, iso).get(iso, {})))
        require_clients(set(body.hours) - {hours.INTERNAL, hours.NO_TICKET} - existing)
        db.set_hours_answers(iso, body.hours)
        return {"answers": body.hours}

    @app.get("/api/hours", dependencies=hours_auth)
    def hours_report(start: date, end: date) -> dict:
        """For Insights → Time: every row from ``start`` to ``end`` with your answers applied, the days you
        answered, and the client you chose for each folder. 100 days at most."""
        if not start <= end <= start + timedelta(days=99):
            raise HTTPException(422, "The period is 1 to 100 days.")
        error = estimate_error(start, end)
        return {"rows": hours.report(db, start, end, client_side=settings.client_side),
                "answered": sorted(db.hours_answers(start.isoformat(), end.isoformat())),
                "folders": db.get_meta("work_folders", {}), "error": error}

    @app.put("/api/hours/folder", dependencies=hours_auth)
    def set_work_folder(body: WorkFolderIn) -> dict:
        """The client of the prompts typed in a folder on no ticket, on every day."""
        folder = claude_code.tilde(body.folder.strip())
        if not folder:
            raise HTTPException(422, "Folder is required.")
        folders = db.get_meta("work_folders", {})
        if body.client is None:
            folders.pop(folder, None)
        else:
            require_clients({body.client} - {hours.INTERNAL})
            folders[folder] = body.client
        db.set_meta("work_folders", folders)
        return {"folders": folders}

    @app.get("/api/clients/{client}/dates", dependencies=auth)
    def client_dates(client: str) -> dict:
        """The meetings and the renewal in the header of a client: only what TodoHub stored, so no source is read."""
        return summary.client_dates(db.client_cards(client), db.get_meta("agendas", {}) or {}, datetime.now(stats.local_tz()))

    @app.get("/api/clients/{client}/summary", dependencies=auth)
    def client_summary(client: str) -> dict:
        if client not in db.get_meta("client_labels", []):
            team_meta()
            if client not in db.get_meta("client_labels", []):
                raise HTTPException(404, f"No client label {client!r}")
        week = stats.week_starts(1)[0]
        open_issues = [shape_issue(i, settings) for i in linear_call(lambda l: l.my_open_issues())]
        text = summary.client_summary(client, week, open_issues, completed_since_weeks(1), settings.waiting_state)
        return {"client": client, "text": text}

    @app.get("/api/runs", dependencies=auth)
    def runs(limit: int = 30) -> list[dict]:
        scopes = db.get_meta("run_scopes", {}) or {}
        return [r | {"scope": scopes.get(str(r["id"]))} for r in db.list_runs(max(1, min(limit, 200)))]

    @app.get("/api/runs/{run_id}/log", dependencies=auth)
    def run_log(run_id: int) -> dict:
        run = db.get_run(run_id)
        if not run:
            raise HTTPException(404, "No such run")
        path = Path(run["log_path"] or "")
        # Only ever serve files from the logs folder.
        if not run["log_path"] or path.resolve().parent != settings.log_dir.resolve() or not path.exists():
            return {"text": "", "missing": True}
        text = path.read_text(errors="replace")
        return {"text": text[-120_000:], "truncated": len(text) > 120_000, "missing": False}

    @app.get("/api/stats/approval", dependencies=auth)
    def approval_stats(weeks: int = 8, end: date | None = None) -> dict:
        """The approval rate (stats.approval_rate) of all cards, and of the cards of each list."""
        weeks = max(1, min(weeks, 26))
        decisions = [{**d, "list": list_of(d["client"], settings)} for d in [*db.decisions_since(utc(stats.first_day(weeks, end))), *db.missed()]]
        return stats.by_list(decisions, lambda found: stats.approval_rate(found, weeks, end))

    @app.post("/api/candidates/{cid}/undo", dependencies=auth)
    def undo(cid: int) -> dict:
        """Put an approved or dropped candidate back in the Inbox, reversing what it did in Linear:
        created issues go to Linear's trash, a closed or merged-into issue gets its old fields back,
        and posted comments are deleted. The issue it put on Today, and each issue it deletes, come off
        that day's list. A client label it created stays. If Linear fails part-way, what's left is kept
        for a retry."""
        c = candidate_or_404(cid)
        if c["status"] == "pending":
            raise HTTPException(409, "Nothing to undo: it's already in the Inbox")
        warnings: list[str] = []
        kept_label = None
        if c["status"] == "approved":
            record = db.get_undo(cid)
            if not record:
                raise HTTPException(409, f"{c['linear_identifier'] or 'This'} was approved before undo existed; "
                                         "change it in Linear instead.")
            kept_label = record.get("created_label")
            try:
                client = linear_factory()
            except RuntimeError as exc:      # missing API key
                raise HTTPException(503, str(exc))
            try:
                if record.get("restore"):            # the issue's fields as they were
                    client.update_issue(record["issue"], record["restore"])
                    record.pop("restore")
                    db.set_undo(cid, record)
                for attachment_id in list(record.get("attachments", [])):
                    try:
                        client.delete_attachment(attachment_id)
                    except LinearError as exc:
                        warnings.append(f"A link on {c['linear_identifier']} wasn't removed: {exc}")
                    record["attachments"].remove(attachment_id)
                    db.set_undo(cid, record)
                day = record["today"]["day"] if record.get("today") else today_str()
                while record.get("issues"):          # subtasks first, then the parent; each comes off Today
                    gone = record["issues"][-1]
                    client.delete_issue(gone)
                    db.set_today(day, [i["issue_id"] for i in db.get_today(day) if i["issue_id"] != gone])
                    record["issues"].pop()
                    db.set_undo(cid, record)
                for comment_id in list(record.get("comments", [])):
                    try:
                        client.delete_comment(comment_id)
                    except LinearError as exc:
                        warnings.append(f"The comment on {c['target_issue'] or c['linear_identifier']} "
                                        f"wasn't deleted: {exc}")
                    record["comments"].remove(comment_id)
                    db.set_undo(cid, record)
            except LinearError as exc:
                raise HTTPException(502, f"Couldn't undo in Linear: {exc}. Try again.")
            finally:
                client.close()
            if record.get("today"):          # the Today list that approve put the issue on
                day, issue_id = record["today"]["day"], record["today"]["issue_id"]
                db.set_today(day, [i["issue_id"] for i in db.get_today(day) if i["issue_id"] != issue_id])
            if record.get("restore_today"):  # the Today list that close/cancel took the issue off
                day = record["restore_today"]["day"]
                issue_id = record["restore_today"]["issue_id"]
                pos = record["restore_today"]["position"]
                ids = [i["issue_id"] for i in db.get_today(day) if i["issue_id"] != issue_id]
                if len(ids) < TODAY_MAX:
                    ids.insert(min(max(0, pos), len(ids)), issue_id)
                    db.set_today(day, ids)
            db.set_undo(cid, None)
        return {"candidate": db.decide(cid, "pending"), "warnings": warnings, "kept_label": kept_label}

    DECIDED_FIELDS = ("id", "title", "status", "kind", "drop_reason", "drop_note", "decided_at", "source", "source_url",
                      "who", "client_label", "linear_identifier", "linear_url", "target_issue", "why", "replied", "delegate")

    @app.get("/api/decided", dependencies=auth)
    def decided(days: int = 30, limit: int = 300) -> dict:
        """The Inbox's "Recently decided": approved and dropped cards of the last ``days``, newest
        decision first. ``more`` is true when the limit cut the list short."""
        days, limit = max(1, min(days, 365)), max(1, min(limit, 1000))
        since = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
        rows = db.list_decided(since, limit + 1)
        return {"days": days, "more": len(rows) > limit,
                "items": [{k: r.get(k) for k in DECIDED_FIELDS} for r in rows[:limit]]}

    @app.post("/api/candidates/{cid}/restore", dependencies=auth)
    def restore(cid: int) -> dict:
        c = candidate_or_404(cid)
        if c["status"] != "dropped":
            raise HTTPException(409, "Only dropped candidates can be restored")
        return db.decide(cid, "pending")

    # ---- Linear lists -----------------------------------------------------------------
    def shape_issues(raw: list[dict]) -> list[dict]:
        """Linear issues shaped for the app. The issues TodoHub created keep the type you approved."""
        known = db.categories_by_identifier()
        shaped = [shape_issue(i, settings) for i in raw]
        for issue in shaped:
            issue["category"] = known.get(issue["identifier"], issue["category"])
        return shaped

    @app.get("/api/issues", dependencies=auth)
    def issues() -> list[dict]:
        return shape_issues(linear_call(lambda l: l.my_open_issues()))

    @app.get("/api/blockers", dependencies=auth)
    def blockers() -> dict[str, list[dict]]:
        """The open issues that block yours, by the id of yours (Linear.my_blockers)."""
        try:
            return linear_call(lambda l: l.my_blockers())
        except HTTPException as exc:      # the app shows no error for this read
            log.warning("No blockers from Linear: %s", exc.detail)
            raise

    @app.get("/api/issues/done-this-week", dependencies=auth)
    def done_this_week() -> list[dict]:
        """Your issues completed since Monday, the last one first. Canceled and duplicate ones are not in it."""
        try:
            done = shape_issues(linear_call(lambda l: l.my_completed_issues(utc(stats.first_day(1)))))
        except HTTPException as exc:      # the app shows no error for this read
            log.warning("No completed issues from Linear: %s", exc.detail)
            raise
        return sorted(done, key=lambda i: i["completed_at"] or "", reverse=True)

    @app.get("/api/waiting", dependencies=auth)
    def waiting() -> dict:
        """What the Waiting view needs beside your open issues: since when each of yours waits, by its id, and the open
        issues that you delegated, each with the teammate and the date you delegated it."""
        given = db.delegated()
        numbers: dict[str, list[int]] = {}
        for identifier in given:
            team_key, number = identifier.rsplit("-", 1)
            numbers.setdefault(team_key, []).append(int(number))
        try:
            since, found = linear_call(lambda l: (l.waiting_since(settings.waiting_state), [
                i for team_key, wanted in numbers.items() for i in l.issues_numbered(team_key, wanted)]))
        except HTTPException as exc:      # the app shows no error for this read
            log.warning("No waiting issues from Linear: %s", exc.detail)
            raise
        return {"since": since, "delegated": [
            {**i, "delegate": given[i["identifier"]]["delegate"], "delegated_at": given[i["identifier"]]["decided_at"]}
            for i in shape_issues(found) if i["state"]["type"] not in ("completed", "canceled", "duplicate")]}

    images: dict[str, tuple[bytes, str]] = {}     # recent Linear images, oldest first

    @app.get("/api/linear-image", dependencies=auth)
    def linear_image(url: str) -> Response:
        """An image pasted into a Linear description or comment, fetched with the Linear API key
        (those files are private). Only Linear's upload server; the last 40 are kept in memory."""
        if not is_linear_upload(url):
            raise HTTPException(400, "Only images stored on Linear can be loaded.")
        hit = images.pop(url, None) or linear_call(lambda l: l.fetch_upload(url))
        images[url] = hit
        while len(images) > IMAGE_CACHE:
            images.pop(next(iter(images)))
        return Response(content=hit[0], media_type=hit[1], headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/issues/{ident}/preview", dependencies=auth)
    def issue_preview(ident: str) -> dict:
        """A quick look at an issue: its description, latest comments and sub-issues."""
        raw = linear_call(lambda l: l.issue_preview(ident))
        nodes = sorted((raw.get("comments") or {}).get("nodes", []), key=lambda n: n.get("createdAt") or "")
        description = (raw.get("description") or "").strip()
        return {
            **shape_issue(raw, settings),
            "assignee": (raw.get("assignee") or {}).get("name"),
            # Long enough to read the whole thing in the app's pane (rendered as Markdown there). One cut
            # short isn't editable in the app: saving the cut text would drop the rest in Linear.
            "description": description[:PREVIEW_DESCRIPTION],
            "description_truncated": len(description) > PREVIEW_DESCRIPTION,
            "comment_count": len(nodes),
            "comments": [
                {"author": (n.get("user") or {}).get("name") or "Someone", "created_at": n.get("createdAt"),
                 "body": (n.get("body") or "").strip()[:PREVIEW_COMMENT]}
                for n in nodes[-3:]
            ],
            # Done ones too. A tick in another team gets that team's status (team_status).
            "sub_issues": sub_issues(raw),
        }

    def sub_issues(raw: dict) -> list[dict]:
        """``raw``'s sub-issues, oldest first, each with its own: as deep as the query loaded them."""
        return [
            {**shape_issue(n, settings), "assignee": (n.get("assignee") or {}).get("name"), "sub_issues": sub_issues(n)}
            for n in sorted((raw.get("children") or {}).get("nodes", []), key=lambda n: n.get("createdAt") or "")
        ]

    slip_cache: dict = {"at": 0.0, "data": None}

    # ---- Start in periscope -----------------------------------------------------------------
    def require_dev_tools() -> None:
        if not settings.dev_tools:
            raise HTTPException(404, "Dev tools are off in Settings → You.")

    dev_auth = [*auth, Depends(require_dev_tools)]

    def require_periscope() -> None:
        if not settings.periscope_on:
            raise HTTPException(404, "Start in periscope is off. Set the Periscope URL in Settings → Agent tools.")

    periscope_auth = [*dev_auth, Depends(require_periscope)]       # Dev tools off: the 404 says so

    def agent_row(p: Periscope) -> dict:
        """The popover's Agent row: the agents that a start can use, and the one to select. The row is optional, so a
        periscope that does not answer in time gives no agents."""
        try:
            found = p.start_agents()
        except PeriscopeError as exc:
            log.warning("No agents from periscope: %s", exc)
            found = []
        return {"agents": [{"key": a, "name": AGENT_NAMES[a]} for a in found], "agent": default_agent(db, settings, found)}

    def start_in_periscope(what: str, agent: str, picked: bool, **start) -> dict:
        """Periscope's answer to a start of ``agent``, with its warning in ``warnings``. ``what`` names the start in the
        409. It remembers a picked agent. A periscope that answers another one (an older one starts only Claude) adds a
        warning instead."""
        try:
            result = periscope_call(lambda p: p.start(**start, agent=agent))
        except HTTPException as exc:
            if exc.status_code == 409:
                raise HTTPException(409, f"Periscope is already starting {what}.")
            raise
        warning = result.pop("warning", None)
        warnings = [warning] if warning else []
        if result.get("agent", "claude") != agent:
            warnings.append(f"This periscope starts only Claude Code. Update periscope to start {AGENT_NAMES[agent]}.")
        elif picked:
            db.set_meta(LAST_AGENT_KEY, agent)
        return {**result, "warnings": warnings}

    @app.get("/api/issues/{issue_id}/periscope", dependencies=periscope_auth)
    def periscope_options(issue_id: str) -> dict:
        """What the popover shows first: periscope's repos, the one to select and why, Linear's branch, the
        repos with a worktree already on it, and the code prompt filled in for the issue. For a review ticket, also
        its PRs that periscope can check out (``prs``), or why it has none (``pr_hint``). Also the Agent row, and the
        issue's newest Claude session (``session``), or None."""
        raw = linear_call(lambda l: l.get_issue(issue_id))
        [issue] = shape_issues([raw])
        catalog, row = periscope_call(lambda p: (p.catalog(), agent_row(p)))
        kept = db.get_meta(SESSIONS_KEY, {}).get(raw["id"])
        repos = [{"repo": r["repo"], "label": r["label"]} for r in catalog["repos"]]
        repo, hint = default_repo(db, issue, [r["repo"] for r in repos])
        branch = raw["branchName"]
        prs, pr_hint = [], ""
        # An older periscope sends no slug, and cannot check out a PR.
        if issue["category"] == "review" and any("slug" in r for r in catalog["repos"]):
            urls = linear_call(lambda l: l.attachment_urls(issue["id"]))
            prs, pr_hint = review_prs(pr_links(urls), catalog, settings.review_prompt, issue)
        return {
            "repos": repos, "repo": repo, "hint": hint, "branch": branch,
            "branch_worktrees": sorted({w["repo"] for w in catalog["worktrees"] if w["branch"] == branch}),
            "prompt": fill_prompt(settings.code_prompt, issue),
            "prs": prs, "pr_hint": pr_hint, **row,
            # After the catalog call: when periscope is not running, that call fails first and Linear is not asked.
            "session": latest_session(linear_call(lambda l: l.issue_comments(raw["id"])) + ([kept] if kept else [])),
        }

    @app.post("/api/issues/{issue_id}/periscope", dependencies=periscope_auth)
    def periscope_start(issue_id: str, body: PeriscopeStartIn) -> dict:
        """Ask periscope to start the picked agent on the branch, or on the PR, with the prompt and a name from Haiku. A
        branch start remembers the repo for the issue's project (or client); a PR start does not, because the PR
        chose the repo. The agent already on the branch is answered as mode "existing". Periscope's warning is the
        first warning. ``record_session`` records a new session, with the agent that periscope answers."""
        branch = body.branch.strip()
        if bool(branch) == (body.pr is not None):
            raise HTTPException(400, "Send a branch or a PR.")
        issue = shape_issue(linear_call(lambda l: l.get_issue(issue_id)), settings)
        result = start_in_periscope(
            issue["identifier"], body.agent, body.picked, repo=body.repo, branch=branch, pr=body.pr,
            ticket=issue["identifier"], title=issue["title"], prompt=body.prompt,
            name=name_claude(issue["identifier"], issue["title"]))
        if body.pr is None:
            remember_repo(db, issue, body.repo)
        agent = result.get("agent", "claude")             # an older periscope answers no agent: it started Claude
        if result.get("session_id"):
            result["warnings"] += record_session(issue, agent, result.get("email"), result["session_id"])
        elif settings.session_comment and result["mode"] == "spawned" and agent == "antigravity":
            result["warnings"].append(f"Periscope found no Antigravity session, so {issue['identifier']} records none.")
        return result

    @app.post("/api/issues/{issue_id}/periscope/resume", dependencies=periscope_auth)
    def periscope_resume(issue_id: str, body: PeriscopeResumeIn) -> dict:
        """Ask periscope to open the issue's Claude session again and link the issue to its pane. It adds no comment:
        the issue records the session already. Periscope's 409s keep their detail: each one says a different thing."""
        issue = shape_issue(linear_call(lambda l: l.get_issue(issue_id)), settings)
        result = periscope_call(lambda p: p.resume(session_id=body.session_id, ticket=issue["identifier"],
                                                   title=issue["title"]))
        return {**result, "warnings": []}

    @app.post("/api/periscope/show", dependencies=periscope_auth)
    def periscope_show(body: PeriscopeShowIn) -> dict:
        """Select the pane in periscope, then bring periscope to the front if periscope_app_id is set."""
        def select_then_front(p: Periscope) -> None:
            p.select(body.pid)
            if settings.periscope_app_id:
                front(settings.periscope_app_id)

        periscope_call(select_then_front)
        return {"ok": True}

    @app.get("/api/periscope/claudes", dependencies=periscope_auth)
    def periscope_claudes() -> list[dict]:
        """The Claude on each branch in periscope, with the GitHub repo of its repo's origin."""
        return periscope_call(lambda p: claudes(p.state()))

    # ---- Start in Claude Code -----------------------------------------------------------------
    def require_claude_code() -> None:
        if not settings.claude_code_on:
            raise HTTPException(404, "Start in Claude Code is off. Add a repo on the Settings page.")

    claude_code_auth = [*dev_auth, Depends(require_claude_code)]

    def start_in_claude_code(ident: str, title: str, script_name: str, prompt: str,
                             worktree: tuple[str, bool, list[str]]) -> dict:
        """Open a script that starts Claude Code in ``worktree``, as claude_code found or added it. Haiku names the
        Claude for the issue or PR with the ID ``ident`` and the title."""
        path, reused, warnings = worktree
        session_id = str(uuid.uuid4())
        command = claude_code.start_command(settings, name_claude(ident, title), session_id, prompt)
        run_in_terminal(script_name, path, command)
        return {"path": path, "reused": reused, "session_id": session_id, "warnings": warnings}

    def require_listed(repo: str) -> None:
        """Git and the start script run only in a repo you listed."""
        if repo not in settings.repos:
            raise HTTPException(400, "Pick a repo from the Settings list.")

    def listed_branch(body: StartIn) -> str:
        """The body's branch, stripped, once its repo is one you listed."""
        branch = body.branch.strip()
        if not branch:
            raise HTTPException(400, "The branch is empty")
        require_listed(body.repo)
        return branch

    @app.get("/api/issues/{issue_id}/claude-code", dependencies=claude_code_auth)
    def claude_code_options(issue_id: str) -> dict:
        """What the popover shows first: the Settings repos, the one to select and why, Linear's branch, the
        repos with a worktree already on it, and the code prompt filled in for the issue."""
        raw = linear_call(lambda l: l.get_issue(issue_id))
        issue = shape_issue(raw, settings)
        repo, hint = default_repo(db, issue, settings.repos)
        branch = raw["branchName"]
        return {
            "repos": repo_labels(), "repo": repo, "hint": hint, "branch": branch,
            "branch_worktrees": [r for r in settings.repos if branch in claude_code.worktrees(r)],
            "prompt": fill_prompt(settings.code_prompt, issue),
        }

    @app.post("/api/issues/{issue_id}/claude-code", dependencies=claude_code_auth)
    def claude_code_start(issue_id: str, body: StartIn) -> dict:
        """Find or make the worktree on the branch, then open a script that starts Claude Code there with the
        prompt and a name from Haiku, then remember the repo for the issue's project (or client), and record the
        new session."""
        branch = listed_branch(body)
        issue = shape_issue(linear_call(lambda l: l.get_issue(issue_id)), settings)
        result = start_in_claude_code(issue["identifier"], issue["title"], issue["identifier"], body.prompt,
                                      claude_code.find_or_add_worktree(body.repo, branch))
        remember_repo(db, issue, body.repo)
        result["warnings"] += record_session(issue, "claude", claude_code.account_email(settings),
                                             result["session_id"])
        return result

    # ---- Start in Cursor: the popover asks the Claude Code route above for its options ------------
    def require_cursor() -> None:
        if not cache.get("cursor"):
            raise HTTPException(404, "Cursor is not installed.")

    @app.post("/api/issues/{issue_id}/cursor", dependencies=[*claude_code_auth, Depends(require_cursor)])
    def cursor_start(issue_id: str, body: StartIn) -> dict:
        """Find or make the worktree on the branch and open it in Cursor's Agent window with the prompt, then
        remember the repo for the issue's project (or client)."""
        branch = listed_branch(body)
        issue = shape_issue(linear_call(lambda l: l.get_issue(issue_id)), settings)
        path, reused, warnings = claude_code.find_or_add_worktree(body.repo, branch)
        cursor.open_worktree(path, body.prompt)
        remember_repo(db, issue, body.repo)
        return {"path": path, "reused": reused, "warnings": warnings}

    # ---- Start in Antigravity CLI and Antigravity Desktop ---------------------------------------
    @app.post("/api/issues/{issue_id}/antigravity-cli", dependencies=claude_code_auth)
    def antigravity_cli_start(issue_id: str, body: StartIn) -> dict:
        """Find or make the worktree on the branch, then open a script that starts ``agy`` there with the prompt, then
        remember the repo for the issue's project (or client). The popover asks the Claude Code route for its options."""
        agy = agents.find_agy(settings)
        if not agy:
            raise HTTPException(404, "Antigravity CLI is not installed.")
        branch = listed_branch(body)
        issue = shape_issue(linear_call(lambda l: l.get_issue(issue_id)), settings)
        path, reused, warnings = claude_code.find_or_add_worktree(body.repo, branch)
        run_in_terminal(f"{issue['identifier']}-antigravity", path, antigravity.start_command(agy, path, branch, body.prompt))
        remember_repo(db, issue, body.repo)
        return {"path": path, "reused": reused, "warnings": warnings}

    @app.post("/api/issues/{issue_id}/antigravity-desktop", dependencies=auth)
    def antigravity_desktop_start(issue_id: str) -> dict:
        """Copy the chat prompt, filled in for the issue, and open Antigravity Desktop."""
        if not cache.get("antigravity_desktop"):
            raise HTTPException(404, "Antigravity Desktop is not installed.")
        issue = shape_issue(linear_call(lambda l: l.get_issue(issue_id)), settings)
        antigravity.copy_and_open(fill_prompt(settings.chat_prompt, issue))
        return {"ok": True}

    # ---- Start in Claude Desktop --------------------------------------------------------------
    def require_claude_desktop() -> None:
        if not cache.get("claude_desktop"):
            raise HTTPException(404, "Claude Desktop is not installed.")

    @app.post("/api/issues/{issue_id}/claude-desktop", dependencies=[*auth, Depends(require_claude_desktop)])
    def claude_desktop_start(issue_id: str) -> dict:
        """Open a new Claude Desktop chat with the chat prompt, filled in for the issue, in its message box."""
        issue = shape_issue(linear_call(lambda l: l.get_issue(issue_id)), settings)
        claude_desktop.open_chat(fill_prompt(settings.chat_prompt, issue))
        return {"ok": True}

    @app.get("/api/slips", dependencies=auth)
    def slips(refresh: bool = False) -> dict:
        """Due-date slips on my open issues (see stats.due_slips). Cached for 15 minutes."""
        if refresh or not slip_cache["data"] or time.time() - slip_cache["at"] > 15 * 60:
            try:
                raw = linear_call(lambda l: l.due_date_history())
            except HTTPException as exc:
                return {"slips": {}, "checked": 0, "error": str(exc.detail)}
            slip_cache.update(at=time.time(), data={
                "slips": stats.due_slips(raw, settings.client_label_group), "checked": len(raw), "error": None})
        return slip_cache["data"]

    pull_cache: dict = {"at": 0.0, "data": None, "read_at": None, "error": None, "error_at": None}
    pull_lock = threading.Lock()

    @app.get("/api/pulls", dependencies=dev_auth)
    def pull_requests(refresh: bool = False) -> dict:
        """Open pull requests from GitHub (see pulls.py), read again after 5 minutes. When gh fails, the
        last good read comes back with the error."""
        with pull_lock:
            if refresh or time.time() - pull_cache["at"] > PULLS_TTL_SECONDS:
                started = datetime.now(timezone.utc).replace(microsecond=0)
                # One clock: the app asks again 5 minutes after read_at or error_at, so the cache ages from the same instant.
                pull_cache["at"] = started.timestamp()
                try:
                    pull_cache.update(data=pulls.read(settings, _env()), read_at=started.isoformat(), error=None, error_at=None)
                except SourceError as exc:
                    pull_cache.update(error=str(exc), error_at=started.isoformat())
            return pulls_payload()

    @app.post("/api/pulls/{owner}/{name}/{number}", dependencies=dev_auth)
    def pull_request_again(owner: str, name: str, number: int) -> dict:
        """Read one pull request again and put it in the last read. The 5-minute read of the list is unchanged."""
        with pull_lock:
            if pull_cache["data"] is None:      # the backend restarted after the app read the list
                raise HTTPException(409, "There is no list to update yet. Use Refresh all.")
            try:
                pr = pulls.read_one(settings, f"{owner}/{name}", number, _env())
            except SourceError as exc:
                raise HTTPException(502, str(exc))
            pull_cache["data"] = pulls.updated(pull_cache["data"], f"{owner}/{name}", number, pr)
            return pulls_payload()

    # ---- Review a pull request, or start on your own (Open in periscope, in Mine) ------------------
    # No session comment: the Linear issue that a PR names can be its author's, and a comment can notify them. A start
    # from Mine goes through the same routes, so it adds none either.
    @app.get("/api/pulls/{owner}/{name}/{number}/start", dependencies=dev_auth)
    def pull_start_options(owner: str, name: str, number: int, ident: str = "", branch: str = "") -> dict:
        """What Review's popover shows first: ``ident``, the Linear issue that the PR's row shows, the review prompt
        filled in, and for each target that is on, its repos whose origin is the PR's repo and the ones with a worktree
        on pr-<N>. Periscope's also has the Agent row. With ``branch``, your PR's: periscope only, the worktrees on that
        branch, and the code prompt filled in as Start in periscope fills it, or no prompt when there is no issue."""
        slug, url = f"{owner}/{name}", f"https://github.com/{owner}/{name}/pull/{number}"
        on = branch or f"pr-{number}"
        issue, issue_hint = None, ""
        if ident:
            try:
                issue = shape_issue(linear_call(lambda l: l.get_issue(ident)), settings)
            except HTTPException as exc:
                issue_hint = f"The prompt leaves {ident} out: {exc.detail}"
        targets = {}
        if settings.periscope_on:
            try:
                catalog, row = periscope_call(lambda p: (p.catalog(), agent_row(p)))
                targets["periscope"] = {**pr_repos(catalog, slug, on), **row, "error": ""}
            except HTTPException as exc:
                targets["periscope"] = {"repos": [], "branch_worktrees": [], "error": exc.detail}
        if settings.claude_code_on and not branch:
            targets["claude-code"] = {**pr_repos(claude_code.catalog(repo_labels()), slug, on), "error": ""}
        if branch:
            prompt = fill_prompt(settings.code_prompt, issue) if issue else ""
        else:
            prompt = fill_review_prompt(settings.review_prompt, issue, url)
        return {
            "issue": {"identifier": issue["identifier"], "title": issue["title"]} if issue else None,
            "issue_hint": issue_hint,
            "prompt": prompt,
            "targets": targets,
        }

    @app.post("/api/pulls/{owner}/{name}/{number}/periscope", dependencies=periscope_auth)
    def pull_periscope_start(owner: str, name: str, number: int, body: PullPeriscopeStartIn) -> dict:
        """Ask periscope to start the agent on the PR with the prompt and a name from Haiku: on pr-<N>, or on ``branch``
        for your own PR. With no worktree on ``branch``, the local branch first gets origin's commits, because periscope
        makes a branch that is not local from the default branch and does not fetch one that is. The repo is one of the
        options, whose origin is the PR's repo. The agent already on the branch is answered as mode "existing"."""
        warnings = []
        if body.branch:
            found = pr_repos(periscope_call(lambda p: p.catalog()), f"{owner}/{name}", body.branch)
            if body.repo not in [r["repo"] for r in found["repos"]]:       # git runs in it
                raise HTTPException(400, f"No periscope repo at {body.repo} has {owner}/{name} as its origin.")
            if body.repo not in found["branch_worktrees"]:
                warnings = claude_code.fetch_branch(body.repo, body.branch)
        result = start_in_periscope(
            f"#{number}", body.agent, body.picked, repo=body.repo, branch=body.branch,
            pr=None if body.branch else number, ticket=body.ticket, title=body.ticket_title, prompt=body.prompt,
            name=name_claude(f"pr-{number}", body.title))
        return {**result, "warnings": warnings + result["warnings"]}

    @app.post("/api/pulls/{owner}/{name}/{number}/claude-code", dependencies=claude_code_auth)
    def pull_claude_code_start(owner: str, name: str, number: int, body: PullStartIn) -> dict:
        """Find or make the worktree on pr-<N>, then open a script that starts Claude Code there with the prompt and a
        name from Haiku."""
        require_listed(body.repo)
        return start_in_claude_code(f"pr-{number}", body.title, f"{name}-pr-{number}", body.prompt,
                                    claude_code.find_or_add_pr_worktree(body.repo, number))

    pull_week_cache: dict = {}
    finished_pull_weeks: dict = {}          # the weeks that are over do not change: pulls.weekly reads each one once

    @app.get("/api/pulls/weekly", dependencies=dev_auth)
    def pull_weeks(refresh: bool = False, weeks: int = 8, end: date | None = None) -> dict:
        """Pull requests merged (with their lines in each repository) and reviewed per week (see pulls.weekly), for Insights.
        ``end``: a day in the last week; default, this week. Each range is cached for 15 minutes."""
        weeks = max(1, min(weeks, 26))
        key = (weeks, stats.week_starts(1, end)[0])
        cached = pull_week_cache.get(key)
        if refresh or not cached or time.time() - cached["at"] > 15 * 60:
            try:
                weekly = pulls.weekly(settings, _env(), weeks, end, finished_pull_weeks)
            except SourceError as exc:
                return {"weeks": [], "error": str(exc)}
            cached = pull_week_cache[key] = {"at": time.time(), "data": {**weekly, "error": None}}
        return cached["data"]

    @app.post("/api/pulls/{owner}/{name}/{number}/hidden", dependencies=dev_auth)
    def hide_pull(owner: str, name: str, number: int) -> dict:
        """Hide a pull request from Mine or To review, in TodoHub only; nothing changes on GitHub. The answer is the
        last read without it, so it goes at once."""
        db.hide_pull(f"{owner}/{name}", number)
        return pulls_payload()

    @app.delete("/api/pulls/{owner}/{name}/{number}/hidden", dependencies=dev_auth)
    def restore_pull(owner: str, name: str, number: int) -> dict:
        db.restore_pull(f"{owner}/{name}", number)
        return pulls_payload()

    def pulls_payload() -> dict:
        """The last read, with the hidden pull requests out of Mine and To review (see pulls.without_hidden)."""
        empty = {"login": None, "mine": [], "review": [], "reviewed": [], "mine_total": 0, "review_total": 0, "reviewed_total": 0}
        return {**pulls.without_hidden(pull_cache["data"] or empty, db.hidden_pulls()), "read_at": pull_cache["read_at"],
                "error": pull_cache["error"], "error_at": pull_cache["error_at"]}

    @app.get("/api/digest", dependencies=auth)
    def weekly_digest(week: int = 0) -> dict:
        """The weekly digest (see digest.py). week: 0 = this week, 1 = last week, up to 26."""
        week = max(0, min(week, 26))
        since = utc(stats.first_day(week + 1))
        open_issues = [shape_issue(i, settings) for i in linear_call(lambda l: l.my_open_issues())]
        return digest.build(week_offset=week, completed=completed_since_weeks(week + 2), open_issues=open_issues,
                            slips=slips(), decisions=db.decisions_since(since), runs=db.runs_since(since),
                            target=settings.client_share_target, sources=settings.enabled_sources())

    @app.get("/api/logos", dependencies=auth)
    def client_logos(clients: str = "") -> dict:
        """Logos as data URIs for the given client labels ("|"-separated); null = show initials."""
        names = [c for c in clients.split("|") if c][:150]
        return logos.logos_for(settings, names)

    @app.patch("/api/issues/{issue_id}", dependencies=auth)
    def edit_issue(issue_id: str, edit: IssueEdit) -> dict:
        fields = edit.model_fields_set
        if not fields:
            raise HTTPException(400, "Nothing to change")
        changes: dict = {}
        if "state_id" in fields:
            if not edit.state_id:
                raise HTTPException(400, "state_id can't be empty")
            changes["stateId"] = edit.state_id
        if "priority" in fields:
            changes["priority"] = edit.priority or 0
        if "due_date" in fields:
            changes["dueDate"] = edit.due_date   # None clears it
        if "title" in fields:
            title = (edit.title or "").strip()
            if not title:
                raise HTTPException(400, "The title can't be empty")
            changes["title"] = title
        if "description" in fields:
            changes["description"] = edit.description or ""
        if "project" in fields:
            changes["projectId"] = id_by_name(team_meta().projects, edit.project, "open project")
            changes["projectMilestoneId"] = None      # a milestone belongs to one project
        new_client = id_by_name(team_meta().client_labels, edit.client, "client label") if "client" in fields else None

        def run(l: Linear) -> dict:
            labels: dict = {}
            milestone_only = "milestone" in fields and "project" not in fields
            current = l.get_issue(issue_id) if "client" in fields or "stateId" in changes or milestone_only else {}
            if "milestone" in fields:
                project = (current.get("project") or {}).get("name") if milestone_only else edit.project
                milestones = team_meta().milestones.get(project or "", [])
                if milestone_only:
                    changes["projectMilestoneId"] = id_by_name(milestones, edit.milestone,
                                                               f"{project} milestone" if project else "milestone")
                elif found := next((x for x in milestones if x["name"] == edit.milestone), None):
                    changes["projectMilestoneId"] = found["id"]
                elif edit.milestone:      # an Undo to a project whose milestones left the list: the project still goes back
                    log.warning("No milestone %r in %r for %s; set the project only", edit.milestone, project, issue_id)
            if "stateId" in changes:
                changes["stateId"] = team_status(l, current, changes["stateId"])
            # A client change swaps the label in the client group and keeps every other label.
            if "client" in fields:
                old = [x["id"] for x in client_labels_of(current, settings.client_label_group)]
                new = [new_client] if new_client else []
                if removed := [x for x in old if x not in new]:
                    labels["removedLabelIds"] = removed
                if added := [x for x in new if x not in old]:
                    labels["addedLabelIds"] = added
                if not changes and not labels:      # it already has that client: nothing to send
                    return current
            return l.update_issue(issue_id, changes | labels)

        return shape_issues([linear_call(run)])[0]

    @app.delete("/api/issues/{issue_id}", dependencies=auth)
    def delete_issue(issue_id: str) -> dict:
        """Move an issue to Linear's trash (restorable there for 30 days) and take it off Today.
        Returns where it sat on Today (or null) so an undo can put it back."""
        linear_call(lambda l: l.delete_issue(issue_id))
        day = today_str()
        ids = [i["issue_id"] for i in db.get_today(day)]
        at = ids.index(issue_id) if issue_id in ids else None
        if at is not None:
            db.set_today(day, [i for i in ids if i != issue_id])
        return {"deleted": issue_id, "today_position": at}

    @app.post("/api/issues/{issue_id}/restore", dependencies=auth)
    def restore_issue(issue_id: str, body: RestoreIn | None = None) -> dict:
        """Undo a delete: bring the issue back from Linear's trash (and onto Today if it was there)."""
        def run(l: Linear) -> dict:
            l.restore_issue(issue_id)
            return l.get_issue(issue_id)
        issue = linear_call(run)
        if body and body.today_position is not None:
            day = today_str()
            ids = [i["issue_id"] for i in db.get_today(day) if i["issue_id"] != issue_id]
            ids.insert(min(body.today_position, len(ids)), issue_id)
            db.set_today(day, ids)
        return shape_issues([issue])[0]

    @app.post("/api/issues/{issue_id}/comments", dependencies=auth)
    def add_comment(issue_id: str, body: CommentIn) -> dict:
        """Post a comment as you. Returns its id, so Undo can delete it."""
        text = body.body.strip()
        if not text:
            raise HTTPException(400, "The comment is empty")
        return {"id": linear_call(lambda l: l.create_comment(issue_id, text))}

    @app.delete("/api/comments/{comment_id}", dependencies=auth)
    def delete_comment(comment_id: str) -> dict:
        linear_call(lambda l: l.delete_comment(comment_id))
        return {"deleted": comment_id}

    @app.post("/api/issues/{issue_id}/sub-issues", dependencies=auth)
    def add_sub_issue(issue_id: str, body: SubIssueIn) -> dict:
        """A sub-issue made as merging an Inbox task makes them (create_sub_issue), with the parent's client label
        and priority. Undo deletes it like any issue."""
        title = body.title.strip()
        if not title:
            raise HTTPException(400, "The title can't be empty")
        m = team_meta()

        def run(l: Linear) -> dict:
            parent = l.get_issue(issue_id)
            team_id, state_id = sub_issue_team(l, m, parent)
            return create_sub_issue(l, m, parent, title, team_id=team_id, state_id=state_id,
                                    priority=parent["priority"],
                                    label_ids=[x["id"] for x in client_labels_of(parent, settings.client_label_group)])

        return shape_issue(linear_call(run), settings)

    # ---- sweeps -----------------------------------------------------------------------
    @app.get("/api/runs/latest", dependencies=auth)
    def latest_run(kind: str = "sweep") -> dict:
        run = db.latest_run("capture" if kind == "capture" else "sweep") or {}
        if kind != "capture" and run:
            # A one-source sweep ("Check now") reports only its source; the overview keeps the rest.
            run["scope"] = (db.get_meta("run_scopes", {}) or {}).get(str(run["id"]))
            run["source_overview"] = db.source_overview(settings.enabled_sources())
        if kind != "capture":
            run["week_cost"] = week_cost(settings, db)
        return run

    def clear_stale() -> None:
        # A run left "running" by a crash shouldn't block the button forever.
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.timeout_minutes + 5)
        db.mark_stale_runs(cutoff.replace(microsecond=0).isoformat())

    @app.post("/api/sweep", dependencies=auth, status_code=202)
    def run_now(body: RunIn | None = None) -> dict:
        """Sweep every source, or only ``body.source``."""
        clear_stale()
        source = body.source if body else None
        if source and source not in settings.enabled_sources():
            raise HTTPException(400, f"{source} isn't an enabled source")
        run = db.latest_run()
        if run and run["status"] == "running":
            raise HTTPException(409, "A sweep is already running")
        if paused := week_cost(settings, db)["paused"]:
            raise HTTPException(409, f"{paused} To sweep now, raise the cap in Settings → Schedule.")
        launch(["--trigger", "manual", *(["--source", source] if source else [])])
        return {"started": True, "source": source}

    # ---- today --------------------------------------------------------------------------
    @app.get("/api/today", dependencies=auth)
    def get_today() -> dict:
        return {"day": today_str(), "items": db.get_today(today_str())}

    @app.put("/api/today", dependencies=auth)
    def put_today(body: TodayIn) -> dict:
        return {"day": today_str(), "items": db.set_today(today_str(), body.issue_ids)}

    @app.post("/api/today/carry", dependencies=auth)
    def carry_over(body: CarryIn) -> dict:
        """End of day: put unfinished Today items on the next working day's list."""
        day = date.fromisoformat(today_str())
        nxt = settings.next_working_day(day).isoformat()
        have = [i["issue_id"] for i in db.get_today(nxt)]
        items = db.set_today(nxt, have + [i for i in body.issue_ids if i not in have])
        return {"day": nxt, "items": items}

    @app.delete("/api/today/carry", dependencies=auth)
    def undo_carry(body: CarryIn) -> dict:
        """Undo a carry: take these issues off the next working day's list."""
        nxt = settings.next_working_day(date.fromisoformat(today_str())).isoformat()
        items = db.set_today(nxt, [i["issue_id"] for i in db.get_today(nxt) if i["issue_id"] not in body.issue_ids])
        return {"day": nxt, "items": items}

    @app.get("/api/brief", dependencies=auth)
    def brief() -> dict:
        """What the morning brief and the wrap-up need beyond the issue list: today's and the next
        working day's agendas (saved by the first sweep of the day), the issues completed today, the
        next working day's Today list, and Claude's plan, midday note and wrap-up."""
        day = today_str()
        next_day = settings.next_working_day(date.fromisoformat(day)).isoformat()
        agendas = db.get_meta("agendas", {}) or {}
        legacy = db.get_meta("agenda", None)          # before agendas were kept per day
        if day not in agendas and legacy and legacy.get("day") == day:
            agendas = {**agendas, day: legacy["events"]}
        start = stats.midnight(date.fromisoformat(day))
        since = start.astimezone(timezone.utc).isoformat()
        try:
            done = shape_issues([i for i in linear_call(lambda l: l.my_completed_issues(since))
                                 if (i.get("completedAt") or "") and datetime.fromisoformat(i["completedAt"].replace("Z", "+00:00")) >= start])
            done.sort(key=lambda i: i.get("completed_at") or "", reverse=True)
            error = None
        except HTTPException as exc:
            done, error = [], str(exc.detail)
        return {
            "day": day,
            "next_day": next_day,
            "agenda": agendas.get(day),
            "agenda_run": todays_run("agenda"),
            "reads_calendar": bool(settings.calendar_tools),
            "suggested_days_off": suggested_days_off(settings, db, date.fromisoformat(day)),
            "next_agenda": agendas.get(next_day),
            "week": [{"day": d.isoformat(), "agenda": agendas.get(d.isoformat())}
                     for d in settings.working_days_left(date.fromisoformat(day))],
            "estimates": db.get_meta("estimates", {}) or {},
            "next_today": [i["issue_id"] for i in db.get_today(next_day)],
            "completed_today": done,
            "waiting_state": settings.waiting_state,
            "error": error,
            "plan": (db.get_meta("plans", {}) or {}).get(day),
            "plan_run": todays_run("plan"),
            "note": (db.get_meta("notes", {}) or {}).get(day),
            "note_run": todays_run("note"),
            "wrapup": (db.get_meta("wrapups", {}) or {}).get(day),
            "wrapup_run": todays_run("wrapup"),
            "checkin": ((db.get_meta("checkins", {}) or {}).get(stats.week_start(date.fromisoformat(day)).isoformat())
                        if settings.weekly_checkin else None),
            "mission_wrapup": mission_wrapup_state(date.fromisoformat(day)),
        }

    def mission_wrapup_state(today: date) -> dict | None:
        """The quarter to wrap up and its draft, in the last 2 weeks of the quarter with Weekly check-in on."""
        if not settings.weekly_checkin or not mission_wrapup.is_quarter_end(today):
            return None
        quarter = mission_wrapup.quarter_name(mission_wrapup.quarter_start(today))
        saved = db.get_meta("mission_wrapup") or {}
        return {"quarter": quarter, "draft": saved if saved.get("quarter") == quarter else None}

    @app.post("/api/mission-wrapup", dependencies=auth)
    def draft_mission_wrapup() -> dict:
        """Ask Claude for the deliverables of the quarter (a run of its own, under a minute), and return the draft."""
        clear_stale()
        run = db.latest_run("mission_wrapup")
        if run and run["status"] == "running":
            raise HTTPException(409, f"{settings.agent_short_name} is already writing it. Open this again in a minute.")
        ctx = linear_call(lambda l: mission_wrapup.gather(l, settings, db, date.fromisoformat(today_str())))
        try:
            return mission_wrapup.draft(settings, db, ctx, User.saved(settings, db).first_name)
        except agents.AgentError as exc:
            raise HTTPException(502, str(exc))

    @app.get("/api/yesterday", dependencies=auth)
    def yesterday() -> dict:
        """The morning cover's moons: the last working day's Today list, still open, in the order I last touched each
        issue (stats.last_touched), with the wrap-up's next step. The 7 touched last, at most."""
        today = date.fromisoformat(today_str())
        day = settings.previous_working_day(today).isoformat()
        ids = [i["issue_id"] for i in db.get_today(day)]
        if not ids:
            return {"day": day, "issues": [], "error": None}
        try:
            data = linear_call(lambda l: l.touches(ids))
            me = team_meta().viewer_id
        except HTTPException as exc:
            return {"day": day, "issues": [], "error": str(exc.detail)}
        data["issues"]["nodes"].sort(key=lambda n: ids.index(n["id"]))     # ties in last_touched keep the Today order
        steps = {i["identifier"]: i.get("next") for i in ((db.get_meta("wrapups", {}) or {}).get(day) or {}).get("items", [])}
        return {"day": day, "error": None, "issues": [
            {"issue_id": i["id"], "touched_at": i["touched_at"], "next": steps.get(i["identifier"])}
            for i in stats.last_touched(data, stats.midnight(today), me)[-7:]]}

    def todays_run(kind: str) -> dict | None:
        """The latest "Re-plan" (or note or wrap-up "Redo") run, if it's from today: running, or how it ended."""
        run = db.latest_run(kind)
        if not run or not run["started_at"] or stats.local_date(run["started_at"]).isoformat() != today_str():
            return None
        return {k: run.get(k) for k in ("id", "status", "error", "started_at", "finished_at")}

    @app.post("/api/agenda", dependencies=auth, status_code=202)
    def load_agenda() -> dict:
        """Ask Claude to read today's calendar (a run of its own, without a plan)."""
        clear_stale()
        run = db.latest_run("agenda")
        if run and run["status"] == "running":
            raise HTTPException(409, f"{settings.agent_short_name} is already reading your calendar")
        launch(["--agenda"])
        return {"started": True}

    @app.post("/api/plan", dependencies=auth, status_code=202)
    def replan() -> dict:
        """Ask Claude for a fresh plan for today (a run of its own, about a minute)."""
        clear_stale()
        run = db.latest_run("plan")
        if run and run["status"] == "running":
            raise HTTPException(409, f"{settings.agent_short_name} is already planning")
        launch(["--plan"])
        return {"started": True}

    @app.post("/api/note", dependencies=auth, status_code=202)
    def renote() -> dict:
        """Ask Claude for a fresh midday note (a run of its own, about a minute)."""
        clear_stale()
        run = db.latest_run("note")
        if run and run["status"] == "running":
            raise HTTPException(409, f"{settings.agent_short_name} is already writing a note")
        launch(["--note"])
        return {"started": True}

    @app.post("/api/wrapup", dependencies=auth, status_code=202)
    def rewrap() -> dict:
        """Ask Claude for a fresh wrap-up of today (a run of its own, about a minute)."""
        clear_stale()
        run = db.latest_run("wrapup")
        if run and run["status"] == "running":
            raise HTTPException(409, f"{settings.agent_short_name} is already wrapping up")
        launch(["--wrapup"])
        return {"started": True}

    @app.post("/api/today/{issue_id}/block", dependencies=auth)
    def block_time(issue_id: str, body: BlockIn) -> dict:
        day = today_str()
        if issue_id not in {i["issue_id"] for i in db.get_today(day)}:
            raise HTTPException(400, "Add the issue to Today first")
        issue = linear_call(lambda l: l.get_issue(issue_id))
        hh, mm = map(int, body.start.split(":"))
        start = datetime.now(stats.local_tz()).replace(hour=hh, minute=mm, second=0, microsecond=0)
        try:
            link = block(title=f"{issue['identifier']} {issue['title']}", url=issue["url"], start=start,
                         minutes=body.minutes)
        except calendar_block.BlockError as exc:
            raise HTTPException(502, str(exc))
        db.set_block(day, issue_id, start.isoformat(), body.minutes, link)
        return {"day": day, "items": db.get_today(day)}

    # ---- usage counts -----------------------------------------------------------------
    @app.post("/api/usage", dependencies=auth)
    def count_usage(body: UsageIn) -> dict:
        """The app calls it for each use of a page, an action or a key, once the action worked. The count stays in todohub.db."""
        db.count_usage(today_str(), body.event)
        return {"ok": True}

    # ---- on-demand capture ------------------------------------------------------------
    @app.post("/api/capture", dependencies=auth)
    def capture(body: CaptureIn) -> JSONResponse:
        """A typed note becomes a candidate now; a Slack/Gmail/Grain link starts a short Claude run."""
        text = body.text.strip()
        if not text:
            raise HTTPException(400, "Type a task or paste a link.")
        if not capture_mod.needs_claude(settings, text):
            try:
                result = capture_mod.add_note(db, text)
            except ToolError as exc:
                raise HTTPException(400, str(exc))
            return JSONResponse({"mode": "note", "candidate": db.get_candidate(result["id"]) if "id" in result else None,
                                 "status": result["status"]})
        clear_stale()
        run = db.latest_run("capture")
        if run and run["status"] == "running":
            raise HTTPException(409, "A capture is already running; try again in a moment")
        launch(["--capture", text])
        return JSONResponse({"mode": "claude", "started": True}, status_code=202)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    @app.exception_handler(StartError)
    async def start_error(_: Request, exc: StartError) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=502)

    return app


def _exit_with_parent() -> None:
    """When the app that started us goes away (even killed outright), stop too."""
    parent = os.getppid()

    def watch() -> None:
        while True:
            time.sleep(2)
            if os.getppid() != parent:
                os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def serve() -> None:
    parser = argparse.ArgumentParser(description="Run the TodoHub local API.")
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    settings = load_settings()
    if not os.environ.get("TODOHUB_TOKEN"):
        # Never serve without a token: any web page could otherwise post to localhost.
        os.environ["TODOHUB_TOKEN"] = secrets.token_hex(24)
        print(f"No TODOHUB_TOKEN set; using {os.environ['TODOHUB_TOKEN']} (send it as X-TodoHub-Token).")
    if os.environ.get("TODOHUB_EXIT_WITH_PARENT"):
        _exit_with_parent()
    uvicorn.run(create_app(settings), host="127.0.0.1", port=args.port or settings.port, log_level="warning")


if __name__ == "__main__":
    serve()
