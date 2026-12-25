"""Weekly stale-issue sweep: surface untouched open issues and repeat due-date slippers.

Defines the single stale threshold (STALE_DAYS = 14) shared between the sweep prompt filter
(`sweep.prompt_issues`) and the weekly Inbox review (`sync_stale`). Runs once per ISO week on
working days with zero LLM calls, proposing a concrete next step for each issue:

- Repeat due-date slippers (pushed 2+ times): "set a date you can keep" (`stale_redate`)
- Waiting-on issues untouched 14+ days: ping someone (`stale_ping`)
- Urgent/High priority issues untouched 14+ days: lower the priority (`stale_lower`)
- Other open issues untouched 14+ days: close, cancel, or leave as is (`stale_close`)
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone

import httpx

from . import stats
from .config import Settings, get_linear_key
from .db import DB
from .linear import Linear, LinearError, client_label_of

log = logging.getLogger("todohub.stale")

STALE_DAYS = 14
SLIP_MIN_COUNT = 2
MAX_STALE_CARDS = 10
# Allow minor clock skew between Linear's history timestamp and local UTC when checking if a slip was already reviewed.
SLIP_DECISION_SKEW = timedelta(seconds=60)

_WAITING_RE = re.compile(r"^waiting on ([^:]+):\s*(.+)$", re.IGNORECASE)
_PRIO_NAMES = {1: "Urgent", 2: "High", 3: "Medium", 4: "Low"}


def parse_timestamp(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def age_days(updated_at: str | None, now: datetime | None = None) -> int | None:
    """Whole days since ``updated_at``, or None when missing/unparseable."""
    dt = parse_timestamp(updated_at)
    if dt is None:
        return None
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    return max(0, (ref - dt).days)


def is_stale(updated_at: str | None, now: datetime | None = None) -> bool:
    """True when ``updated_at`` is at least STALE_DAYS old."""
    days = age_days(updated_at, now)
    return days is not None and days >= STALE_DAYS


def stale_due(db: DB, now: datetime | None = None, settings: Settings | None = None) -> bool:
    """Once per ISO week, on a working day."""
    tz = stats.local_tz()
    today = (now or datetime.now(tz)).astimezone(tz).date()
    if not (settings or Settings()).is_working_day(today):
        return False
    return db.get_meta("stale_sweep_week") != stats.week_start(today).isoformat()


def slim_open_issues(issues: list[dict], client_group: str) -> list[dict]:
    """Project raw Linear open issues into the shared slim shape used by sweep prompts and stale checks."""
    return [
        {
            "id": i.get("id"),
            "identifier": i["identifier"],
            "title": i["title"],
            "client": client_label_of(i, client_group),
            "project": i["project"]["name"] if i.get("project") else None,
            "milestone": i["projectMilestone"]["name"] if i.get("projectMilestone") else None,
            "state_type": (i.get("state") or {}).get("type"),
            "state_name": (i.get("state") or {}).get("name"),
            "priority": i.get("priority") or 0,
            "updated_at": i.get("updatedAt"),
            "due_date": i.get("dueDate"),
            "url": i.get("url"),
            "created_at": i.get("createdAt"),
        }
        for i in issues
    ]


def _is_waiting(issue: dict, waiting_state: str) -> bool:
    state_name = (issue.get("state_name") or "").strip()
    if waiting_state and state_name.lower() == waiting_state.lower():
        return True
    return bool(_WAITING_RE.match((issue.get("title") or "").strip()))


def _slip_acknowledged(slip: dict | None, decided_at: str | None) -> bool:
    """True when a stale card for this issue was already decided at or after the latest due-date slip."""
    if not slip or not decided_at:
        return False
    decided = parse_timestamp(decided_at)
    changes = slip.get("changes") or []
    latest_at = parse_timestamp(changes[-1].get("at")) if changes else None
    if decided is None or latest_at is None:
        return False
    return decided + SLIP_DECISION_SKEW >= latest_at


def classify(issue: dict, slip: dict | None, waiting_state: str, now: datetime | None = None) -> dict | None:
    """Return candidate fields for an open issue that needs a weekly check-in, or None."""
    age = age_days(issue.get("updated_at"), now)
    stale = age is not None and age >= STALE_DAYS
    waiting = _is_waiting(issue, waiting_state)
    # Waiting-on issues advance their due date whenever a follow-up is sent, so don't misclassify
    # those scheduled follow-up bumps as slipped commitments.
    slipping = bool(slip and slip.get("count", 0) >= SLIP_MIN_COUNT) and not waiting
    if not stale and not slipping:
        return None

    ident = issue["identifier"]
    raw_title = (issue.get("title") or "").strip()
    card_title = f"{ident}: {raw_title}"[:200]
    prio = int(issue.get("priority") or 0)
    due = issue.get("due_date")

    if slipping:
        count = int(slip["count"])
        days = int(slip.get("days") or 0)
        days_part = f" ({days} {'day' if days == 1 else 'days'} total)" if days else ""
        age_part = f" and untouched for {age} days" if stale else ""
        signal = "stale_redate"
        why = f"Due date pushed {count}×{days_part}{age_part}. Set a date you can keep."
    elif _is_waiting(issue, waiting_state):
        signal = "stale_ping"
        why = f"Waiting on someone for {age} days. Ping them, or close it if it's done."
    elif prio in (1, 2):
        signal = "stale_lower"
        why = f"Marked {_PRIO_NAMES[prio]} but untouched for {age} days. Lower the priority, close it, or leave it as is."
    else:
        signal = "stale_close"
        why = f"Untouched for {age} days. Close it, cancel it, or leave it as is."

    return {
        "title": card_title,
        "signal": signal,
        "why": why,
        "target_issue": ident,
        "source_url": issue.get("url"),
        "client_label": issue.get("client"),
        "project": issue.get("project"),
        "due_date": due,
        "priority": prio,
    }


def _priority_rank(issue: dict, slip: dict | None, now: datetime) -> tuple[int, int, int]:
    """Sort key (smaller comes first): repeat slippers first, then active issues, then backlog, oldest first."""
    slip_count = int(slip["count"]) if slip and slip.get("count", 0) >= SLIP_MIN_COUNT else 0
    if slip_count:
        return (0, -slip_count, -int(slip.get("days") or 0))
    age = age_days(issue.get("updated_at"), now) or 0
    bucket = 2 if issue.get("state_type") == "backlog" else 1
    return (bucket, -age, 0)


def sync_stale(
    settings: Settings,
    db: DB,
    run_id: int | None,
    open_issues: list[dict] | None = None,
    *,
    slips: dict[str, dict] | None = None,
    now: datetime | None = None,
    force: bool = False,
    raise_on_error: bool = False,
) -> int:
    """Propose Inbox cards for stale open issues and repeat due-date slippers, once per ISO week.

    Returns the number of new cards added. On Linear read error, leaves ``stale_sweep_week`` unset
    so the next sweep retries (or re-raises when ``raise_on_error`` is True).
    """
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if not force and not stale_due(db, ref, settings):
        return 0

    if open_issues is None or slips is None:
        try:
            client = Linear(get_linear_key())
            try:
                if open_issues is None:
                    open_issues = slim_open_issues(client.my_open_issues(), settings.client_label_group)
                if slips is None:
                    slips = stats.due_slips(client.due_date_history(), settings.client_label_group)
            finally:
                client.close()
        except (LinearError, RuntimeError, httpx.HTTPError) as exc:
            log.warning("Couldn't read Linear for weekly stale sweep: %s", exc)
            if raise_on_error:
                raise
            return 0

    week = stats.week_start(ref.astimezone(stats.local_tz()).date()).isoformat()
    slips_by_ident = {s["identifier"]: s for s in slips.values() if s.get("identifier")}
    last_decided = db.latest_stale_decisions()

    # Skip issues that already have a pending card targeting them.
    active_targets = {
        c["target_issue"]
        for c in db.list_candidates("pending")
        if c.get("target_issue")
    }

    eligible: list[tuple[tuple[int, int, int], dict]] = []
    for issue in open_issues:
        ident = issue.get("identifier")
        if not ident or ident in active_targets or db.is_seen("linear", f"stale:{ident}:{week}"):
            continue
        slip = slips_by_ident.get(ident)
        if _slip_acknowledged(slip, last_decided.get(ident)):
            slip = None
        card = classify(issue, slip, settings.waiting_state, ref)
        if not card:
            continue
        eligible.append((_priority_rank(issue, slip, ref), card))

    eligible.sort(key=lambda item: item[0])

    added = 0
    for _, card in eligible[:MAX_STALE_CARDS]:
        ident = card["target_issue"]
        source_id = f"stale:{ident}:{week}"
        ok, _ = db.add_candidate(
            run_id,
            source="linear",
            source_id=source_id,
            kind="stale",
            **card,
        )
        added += int(ok)

    db.set_meta("stale_sweep_week", week)
    return added
