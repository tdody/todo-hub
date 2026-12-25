"""Weekly client summary: a plain-text draft you can edit and send yourself. And the dates in the client's header.

For one client label it lists what was completed this week (Monday to now, the Mac's time zone),
what's open, and what you're waiting on from them (issues in the waiting status). Linear
identifiers are left out because the reader is the client.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from . import stats

WAITING_PREFIX = re.compile(r"^waiting on [^:]+:\s*", re.I)


def _when(d: str | None) -> str:
    return date.fromisoformat(d[:10]).strftime("%b %-d") if d else ""


def client_summary(client: str, week_start: date, open_issues: list[dict], completed: list[dict],
                   waiting_state: str) -> str:
    mine = [i for i in open_issues if i.get("client") == client]
    waiting = [i for i in mine if i["state"]["name"] == waiting_state]
    active = [i for i in mine if i["state"]["name"] != waiting_state and not i.get("parent")]
    done = [i for i in completed if i.get("client") == client]

    active.sort(key=lambda i: (i["priority"] or 9, i["due_date"] or "9999"))
    lines = [f"{client}: update for the week of {week_start.strftime('%b %-d')}", ""]

    lines.append("Done this week")
    lines += [f"- {i['title']}" for i in done] or ["- Nothing closed yet this week"]
    lines.append("")

    lines.append("In progress")
    for i in active:
        due = f" (target {_when(i['due_date'])})" if i.get("due_date") else ""
        lines.append(f"- {i['title']}{due}")
    if not active:
        lines.append("- Nothing open right now")

    if waiting:
        lines += ["", "Waiting on your side"]
        lines += [f"- {WAITING_PREFIX.sub('', i['title'])}" for i in waiting]
    return "\n".join(lines) + "\n"


def client_dates(cards: list[dict], agendas: dict[str, list[dict]], now: datetime) -> dict:
    """The next and the last meeting with a client, and its renewal, from the cards of the client (``DB.client_cards``).
    A prep card has the day of its meeting. A Grain card has only the day that the sweep read the call."""
    today, hhmm = now.date().isoformat(), now.strftime("%H:%M")
    events = {e["link"]: e for rows in agendas.values() for e in rows if e.get("link")}

    def meeting(c: dict) -> dict:
        event = events.get(c["source_url"], {})
        return {"day": c["due_date"], "start": event.get("start"), "end": event.get("end"), "url": c["source_url"]}

    def is_over(m: dict) -> bool:
        return m["day"] < today or (m["day"] == today and bool(m["start"]) and (m["end"] or m["start"]) <= hhmm)

    meetings = sorted((meeting(c) for c in cards if c["signal"] == "meeting_prep" and c["due_date"]),
                      key=lambda m: (m["day"], m["start"] or ""))
    grain = [c for c in cards if c["source"] == "grain"]
    deals = [c for c in cards if c["source_id"].startswith("deal:") and (c["due_date"] or "") >= today]
    renewals = [c["prep_brief"]["Renewal"] for c in cards if c["prep_brief"].get("Renewal")]
    return {"next_meeting": next((m for m in meetings if not is_over(m)), None), "last_meeting": next((m for m in reversed(meetings) if is_over(m)), None),
            "notes": {"day": stats.local_date(grain[-1]["created_at"]).isoformat(), "url": grain[-1]["source_url"]} if grain else None,
            "deal": min(({"day": c["due_date"], "title": c["title"], "url": c["source_url"]} for c in deals),
                        key=lambda d: d["day"], default=None),
            "renewal": renewals[-1] if renewals else None}
