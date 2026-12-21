"""Your hours of work by day: measured from the prompts you typed in Claude Code, a default for a ticket closed with
no measured time, and the hours you gave for a day and a client."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from . import stats
from .claude_code import tilde
from .config import Settings
from .db import DB
from .linear import Linear, shape_issue

SESSIONS = Path.home() / ".claude" / "projects"     # Claude Code's session files, in a folder for each project
CLAIM = timedelta(minutes=15)        # a prompt claims the time to your next prompt, and no more than this
DEFAULT_HOURS = 0.25                 # for a ticket closed with no measured time
INTERNAL, NO_TICKET = "Internal", "No ticket"
NOT_TYPED = ("<", "Caveat:", "[Request interrupted")     # how the text of a command or a note from Claude Code starts


def issue_ids(settings: Settings) -> re.Pattern | None:
    """Matches an issue ID of one of your teams; None when no team is set."""
    keys = [k for k in (settings.team_key, *settings.other_team_keys) if k]
    return re.compile(rf"\b(?:{'|'.join(map(re.escape, keys))})-\d+\b", re.I) if keys else None


def _typed(line: dict) -> str | None:
    """The text of a line that you typed. None for a subagent's line, a tool result, a command, a note from Claude
    Code, and a session that TodoHub started (``sdk-cli``)."""
    if line.get("type") != "user" or line.get("isSidechain") or line.get("isMeta") or line.get("entrypoint") == "sdk-cli":
        return None
    content = line["message"]["content"]
    if isinstance(content, str):
        parts = [content]
    elif any(p.get("type") == "tool_result" for p in content):
        return None
    else:
        parts = [p["text"] for p in content if p.get("type") == "text"]
    return "\n".join(p for p in parts if not p.lstrip().startswith(NOT_TYPED)) or None


def prompts(lines: Iterable[str], ids: re.Pattern | None) -> list[dict]:
    """The prompts you typed, from the lines of one session file: when, the branch, the folder, the session and the last
    issue ID in the text. The format is not documented: a line that does not have these parts is skipped."""
    out = []
    for raw in lines:
        if '"user"' not in raw:          # most lines are Claude's: skip them before the parse
            continue
        try:
            line = json.loads(raw)
            text = _typed(line)
            at = datetime.fromisoformat(line["timestamp"])
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if text is None:
            continue
        named = [m.group(0).upper() for m in ids.finditer(text)] if ids else []
        out.append({"at": at, "branch": line.get("gitBranch") or "", "folder": line.get("cwd") or "",
                    "session": line.get("sessionId") or "", "named": named[-1] if named else None})
    return out


def claims(typed: list[dict], ids: re.Pattern | None) -> list[dict]:
    """What each prompt claims. Its hours: the time to your next prompt in any session, ``CLAIM`` at most. Its ticket:
    the ID in the branch name; else the last ID you named in its session before it; else the first one after it."""
    typed = sorted(typed, key=lambda p: p["at"])
    named = defaultdict(list)
    for p in typed:
        if p["named"]:
            named[p["session"]].append(p)
    out = []
    for p, nxt in zip(typed, [*typed[1:], None]):
        in_branch = ids.search(p["branch"]) if ids else None
        said = named[p["session"]]
        before = [n for n in said if n["at"] <= p["at"]]
        ticket = in_branch.group(0).upper() if in_branch else (before[-1] if before else said[0])["named"] if said else None
        claim = min(CLAIM, nxt["at"] - p["at"]) if nxt else CLAIM
        out.append({"at": p["at"], "ticket": ticket, "folder": p["folder"], "hours": claim.total_seconds() / 3600})
    return out


def day_rows(day_claims: list[dict], closed: list[dict], issues: dict[str, dict], measured: set[str]) -> list[dict]:
    """One day's estimate: a row for each ticket and each folder with measured time, then a row of ``DEFAULT_HOURS`` for
    each issue in ``closed`` with no measured time (``measured``: the tickets with some on another day). ``issues``
    holds each ticket that Linear knows, shaped; a prompt with another ID counts for its folder."""
    rows: dict[tuple[str, str], dict] = {}
    for c in day_claims:
        issue = issues.get(c["ticket"])
        key = (issue["identifier"], "") if issue else ("", tilde(c["folder"]))
        row = rows.setdefault(key, _row(issue, key[1], "measured"))
        row["hours"] += c["hours"]
        row["prompts"] += 1
    for issue in closed:
        if (issue["identifier"], "") not in rows and issue["identifier"] not in measured:
            rows[issue["identifier"], ""] = {**_row(issue, "", "assumed"), "hours": DEFAULT_HOURS}
    return [r for r in rows.values() if r["hours"] > 0]


def _row(issue: dict | None, folder: str, kind: str) -> dict:
    """A folder's row has no client: ``stored`` gives it the one you chose for the folder."""
    return {"ticket": issue["identifier"] if issue else "", "folder": folder, "title": issue["title"] if issue else "",
            "client": (issue["client"] if issue["list"] == "client" else INTERNAL) if issue else "",
            "project": issue["project"] if issue else None, "kind": kind, "hours": 0.0, "prompts": 0}


def bring_up_to_date(db: DB, settings: Settings, linear: Linear, first: date, last: date, now: datetime | None = None) -> None:
    """Estimates and stores each day from ``first`` to ``last`` that is not final. A day is final once it was estimated
    after it was over: Claude Code deletes old session files, so a stored day is not read again."""
    now = now or datetime.now(timezone.utc)
    tz = stats.local_tz()
    last = min(last, now.astimezone(tz).date())
    stamped = db.work_days(first.isoformat(), last.isoformat())
    days = [d for d in (first + timedelta(days=i) for i in range((last - first).days + 1))
            if d.isoformat() not in stamped or stats.local_date(stamped[d.isoformat()]) <= d]
    if not days:
        return
    since, ids = stats.midnight(days[0]), issue_ids(settings)
    typed = []
    for path in SESSIONS.glob("*/*.jsonl"):
        if path.stat().st_mtime >= since.timestamp():     # the whole file: an ID named on an earlier day still counts
            with path.open(errors="ignore") as lines:
                typed += prompts(lines, ids)
    by_day = defaultdict(list)
    for c in claims(typed, ids):
        by_day[c["at"].astimezone(tz).date()].append(c)
    closed = [shape_issue(i, settings) for i in linear.my_completed_issues(since.astimezone(timezone.utc).isoformat())]
    issues = {i["identifier"]: i for i in closed}
    numbers = defaultdict(list)
    for ticket in {c["ticket"] for d in days for c in by_day[d] if c["ticket"]} - set(issues):
        key, number = ticket.split("-")
        numbers[key].append(int(number))
    for key, wanted in numbers.items():
        issues |= {i["identifier"]: shape_issue(i, settings) for i in linear.issues_numbered(key, wanted)}
    measured = db.measured_tickets()
    for d in days:
        rows = day_rows(by_day[d], [i for i in closed if stats.local_date(i["completed_at"]) == d], issues, measured)
        db.set_work_day(d.isoformat(), rows, now.isoformat())
        measured |= {r["ticket"] for r in rows if r["kind"] == "measured"}


def stored(db: DB, first: date, last: date) -> dict[str, list[dict]]:
    """The stored estimate of each day from ``first`` to ``last``. A folder's client is the one you chose for it, else
    ``NO_TICKET``."""
    folders = db.get_meta("work_folders", {})
    by_day = defaultdict(list)
    for r in db.work_hours(first.isoformat(), last.isoformat()):
        by_day[r.pop("day")].append({**r, "client": r["client"] or folders.get(r["folder"], NO_TICKET)})
    return by_day


def answered(rows: list[dict], answers: dict[str, float]) -> list[dict]:
    """One day's rows with your answers. An answer replaces the estimate of its client, and the client's rows keep their
    shares. A client with no estimate gets one row. A row at 0 hours is left out."""
    total = defaultdict(float)
    for r in rows:
        total[r["client"]] += r["hours"]
    out = [{**r, "hours": r["hours"] * answers[r["client"]] / total[r["client"]] if r["client"] in answers else r["hours"],
            "confirmed": r["client"] in answers} for r in rows]
    out += [{"ticket": "", "folder": "", "title": "", "client": client, "project": None, "kind": "answer", "hours": hours,
             "prompts": 0, "confirmed": True} for client, hours in answers.items() if not total[client]]
    return [r for r in out if r["hours"] > 0]


def report(db: DB, first: date, last: date) -> list[dict]:
    """Every row from ``first`` to ``last`` with its day, your answers applied."""
    rows, answers = stored(db, first, last), db.hours_answers(first.isoformat(), last.isoformat())
    return [{"day": day, **r} for day in sorted({*rows, *answers}) for r in answered(rows.get(day, []), answers.get(day, {}))]
