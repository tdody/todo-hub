"""On-demand capture: turn a pasted link or a typed note into a candidate task.

A Slack, Gmail or Grain link needs Claude to read the item, so it starts a short
capture run (see sweep.run_capture). Anything else is a note: it becomes a candidate
right away, with any links in it attached, shorthand tokens parsed (priority, client,
due date), and the project it names.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from urllib.parse import urlparse

from . import tools
from .config import Settings
from .db import DB

URL_RE = re.compile(r"https://[^\s<>\"')\]]+")
MAX_INPUT = 4000
_PRIO_RE = re.compile(r"^!([1-4])$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_WEEKDAYS = {
    "mon": 0, "monday": 0,
    "tue": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}


def source_of(url: str) -> str | None:
    """Which connector can read this link, if any."""
    host = (urlparse(url).hostname or "").lower()
    if host.endswith("slack.com"):
        return "slack"
    if host == "mail.google.com":
        return "gmail"
    if host.endswith("grain.com"):
        return "grain"
    return None


def needs_claude(settings: Settings, text: str) -> bool:
    enabled = set(settings.enabled_sources())
    return any(source_of(u) in enabled for u in URL_RE.findall(text))


def named_project(text: str, projects: list[str]) -> str | None:
    """The project that ``text`` names, in any case. Spaces and punctuation may differ only between the
    name's words, so "Todo-hub" names TodoHub but "not able" does not name Notable. The longest name
    wins, so "Globex renewal" beats "Globex"."""
    def is_named(project: str) -> bool:
        words = re.findall(r"[^\W_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", project))   # TodoHub: Todo, Hub
        pattern = r"\b" + r"[\W_]*".join(words) + r"\b"
        return bool(words) and re.search(pattern, text, re.IGNORECASE) is not None
    return max(filter(is_named, projects), key=len, default=None)


def _match_client_token(token: str, client_labels: list[str]) -> str | None:
    """Match ``#name`` against the start of a client label (case-insensitive), only when unambiguous."""
    if not token.startswith("#") or len(token) < 2:
        return None
    needle = token[1:].lower()
    exact = [label for label in client_labels if label.lower() == needle]
    if len(exact) == 1:
        return exact[0]
    prefix = [label for label in client_labels if label.lower().startswith(needle)]
    return prefix[0] if len(prefix) == 1 else None


def _parse_due_token(token: str, today: date) -> date | None:
    """Parse ``today``, ``tomorrow``, a weekday name/abbrev, or ``YYYY-MM-DD``."""
    low = token.lower()
    if low == "today":
        return today
    if low == "tomorrow":
        return today + timedelta(days=1)
    if low in _WEEKDAYS:
        delta = ((_WEEKDAYS[low] - today.weekday()) % 7) or 7
        return today + timedelta(days=delta)
    if _ISO_DATE_RE.match(token):
        try:
            return date.fromisoformat(token)
        except ValueError:
            return None
    return None


def parse_shorthand(
    line: str,
    client_labels: list[str],
    today: date | None = None,
) -> tuple[str, int, str | None, str | None]:
    """Extract at most one priority (``!1``–``!4``), client (``#name``), and due date
    (``today``, ``tomorrow``, weekday, ``YYYY-MM-DD``) from ``line``. Recognized tokens are removed;
    everything else stays in place."""
    ref = today or tools.today_local()
    priority = 0
    client_label: str | None = None
    due_date: str | None = None
    kept: list[str] = []

    for token in line.split():
        if priority == 0 and (m := _PRIO_RE.match(token)):
            priority = int(m.group(1))
            continue
        if client_label is None and (matched := _match_client_token(token, client_labels)):
            client_label = matched
            continue
        if due_date is None and (parsed := _parse_due_token(token, ref)):
            due_date = parsed.isoformat()
            continue
        kept.append(token)

    return " ".join(kept).strip(), priority, client_label, due_date


def add_note(db: DB, text: str, *, today: date | None = None) -> dict:
    """A typed note (optionally with links and shorthand) becomes a candidate without calling Claude."""
    text = text.strip()[:MAX_INPUT]
    urls = URL_RE.findall(text)
    words = URL_RE.sub("", text).strip()
    lines = [l.strip() for l in words.splitlines() if l.strip()]
    first_line = lines[0] if lines else ""
    rest_lines = lines[1:]

    cleaned_title, priority, client_label, due_date = parse_shorthand(
        first_line, db.get_meta("client_labels", []), today,
    )
    title = cleaned_title or (urls[0] if urls else "")
    if not title:
        raise tools.ToolError("Type a task title, not just shorthand." if first_line else "Type a task or paste a link.")

    rest = "\n".join(rest_lines) or None
    project_text = "\n".join(part for part in (cleaned_title, rest) if part)
    return tools.add_candidate(
        db, None,
        source="manual", source_id=f"manual:{uuid.uuid4().hex[:12]}", title=title, signal="manual",
        why=rest or "Added by hand.", excerpt=text if len(text) <= 300 else text[:300] + "…",
        source_url=urls[0] if urls else None,
        links=[{"url": u, "title": u} for u in urls[1:]],
        client_label=client_label,
        due_date=due_date,
        priority=priority,
        project=named_project(project_text, db.get_meta("projects", [])),
    )
