"""Numbers for the Insights tab.

Approval rate, per source and week, and per signal over the range:
    approved / (approved + dropped)
counting candidates decided (approved or dropped) during that week, Monday to Sunday,
in the Mac's time zone. Captured notes are left out: you typed them, so they'd always count
as approved. Still-pending candidates aren't counted. A week with no decisions has no
rate (None), not 0.

Client vs internal balance, per week:
    client share = completed client-labeled issues / all completed issues
counting your Linear issues whose completedAt falls in that week. Canceled issues aren't
counted. The target is Settings.client_share_target (None: no target).

Issues opened and still open, per week:
    opened = issues created that week, except the ones that are canceled or duplicates now
    still open = issues open when the week ended (this week: now), also when canceled later
counting the issues assigned to you now.
"""

from __future__ import annotations

import os
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .linear import WORK_FIELDS, name_key

LOCALTIME = "/etc/localtime"


def local_tz() -> ZoneInfo:
    """The Mac's time zone: $TZ when set, else the zone that the /etc/localtime link names
    (…/zoneinfo/America/Chicago). System Settings keeps that link."""
    return ZoneInfo(os.environ.get("TZ") or os.readlink(LOCALTIME).split("zoneinfo/", 1)[1])


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def local_date(iso: str) -> date:
    return datetime.fromisoformat(iso).astimezone(local_tz()).date()


def week_starts(weeks: int, today: date | None = None) -> list[date]:
    this = week_start(today or datetime.now(local_tz()).date())
    return [this - timedelta(weeks=i) for i in reversed(range(weeks))]


def midnight(d: date) -> datetime:
    """The start of ``d`` in the Mac's time zone, as an aware datetime (for queries)."""
    return datetime(d.year, d.month, d.day, tzinfo=local_tz())


def first_day(weeks: int, today: date | None = None) -> datetime:
    """Start of the oldest week shown, as an aware datetime (for queries)."""
    return midnight(week_starts(weeks, today)[0])


def _rate(approved: int, dropped: int) -> float | None:
    total = approved + dropped
    return round(approved / total, 3) if total else None


def by_list(items: list[dict], count) -> dict:
    """``count`` of all ``items``, and of the ones of each list ("client" | "internal")."""
    return {"all": count(items), **{name: count([i for i in items if i["list"] == name]) for name in ("client", "internal")}}


def approval_rate(decisions: list[dict], weeks: int = 8, today: date | None = None) -> dict:
    """Approved ÷ (approved + dropped) for each week, source and signal, and how many a sweep missed (db.missed)."""
    starts = week_starts(weeks, today)
    counts: dict = defaultdict(lambda: {"approved": 0, "dropped": 0})
    sig_counts: dict = defaultdict(lambda: {"approved": 0, "dropped": 0})
    sig_reasons: dict = defaultdict(lambda: defaultdict(int))
    reasons: dict = defaultdict(int)
    missed: dict = defaultdict(lambda: defaultdict(int))
    sources: set[str] = set()
    for d in decisions:
        wk = week_start(local_date(d["decided_at"]))
        if not starts[0] <= wk <= starts[-1]:
            continue
        sources.add(d["source"])
        if d["status"] == "missed":
            missed[wk][d["source"]] += 1
            missed[wk]["all"] += 1
            continue
        counts[(wk, d["source"])][d["status"]] += 1
        counts[(wk, "all")][d["status"]] += 1
        sig = (d.get("signal") or "").strip().lower()
        if sig:
            sig_counts[sig][d["status"]] += 1
        if d["status"] == "dropped":
            reason = d.get("drop_reason") or "other"
            reasons[reason] += 1
            if sig:
                sig_reasons[sig][reason] += 1
    rows = []
    for wk in starts:
        row = {"week": wk.isoformat(), "sources": {}, "missed": dict(missed[wk])}
        for s in sorted(sources) + ["all"]:
            c = counts[(wk, s)]
            row["sources"][s] = {**c, "rate": _rate(c["approved"], c["dropped"])}
        rows.append(row)
    signals = []
    for sig, c in sig_counts.items():
        rs = dict(sig_reasons[sig])
        top = min(rs.items(), key=lambda kv: (-kv[1], kv[0]))[0] if rs else None
        signals.append({
            "signal": sig,
            "approved": c["approved"],
            "dropped": c["dropped"],
            "rate": _rate(c["approved"], c["dropped"]),
            "top_drop_reason": top,
            "drop_reasons": rs,
        })
    signals.sort(key=lambda r: (-r["dropped"], r["rate"] if r["rate"] is not None else 1.0, -r["approved"], r["signal"]))
    return {"weeks": rows, "drop_reasons": dict(reasons), "signals": signals}


def due_slips(issues: list[dict], client_group: str = "client") -> dict:
    """Due-date slips for issues fetched with their history.

    A slip is one change that moved the due date later: both the old and the new date are set and
    the new one is after the old. Setting a first due date, clearing it, or moving it earlier
    isn't a slip. ``days`` is the total pushed, summed over the slips."""
    out: dict = {}
    for i in issues:
        changes = []
        for n in sorted((i.get("history") or {}).get("nodes", []), key=lambda n: n.get("createdAt") or ""):
            # Linear sends these as dates ("2026-11-06") or as midnight UTC timestamps
            # ("2026-11-06T00:00:00.000Z"); the day is the first ten characters either way.
            old, new = (n.get("fromDueDate") or "")[:10], (n.get("toDueDate") or "")[:10]
            if old and new and new > old:
                changes.append({"from": old, "to": new, "at": n.get("createdAt"),
                                "by": (n.get("actor") or {}).get("name")})
        if not changes:
            continue
        client = next((l["name"] for l in (i.get("labels") or {}).get("nodes", [])
                       if (l.get("parent") or {}).get("name") == client_group), None)
        out[i["id"]] = {
            "identifier": i["identifier"], "title": i["title"], "url": i.get("url"), "due_date": i.get("dueDate"),
            "client": client, "count": len(changes),
            "days": sum((date.fromisoformat(c["to"]) - date.fromisoformat(c["from"])).days for c in changes),
            "changes": changes,
        }
    return out


def last_touched(data: dict, before: datetime, me: str) -> list[dict]:
    """The issues of ``data`` (Linear.touches) as {id, identifier, touched_at}, oldest touch first, no touch first.
    ``touched_at`` is the later of my (``me``) newest history entry and my newest comment before ``before``. An entry
    that changes only the due date is planning (the "Set due" buttons), so it does not count."""

    def planning(h: dict) -> bool:
        return bool(h.get("fromDueDate") or h.get("toDueDate")) and not any(
            (v := h.get(f)) is not None and v is not False and v != [] for f in WORK_FIELDS)     # 0 is a real change

    out = []
    for n in data["issues"]["nodes"]:
        times = [h["createdAt"] for h in n["history"]["nodes"] if (h.get("actor") or {}).get("id") == me and not planning(h)]
        times += [c["createdAt"] for c in n["comments"]["nodes"] if (c.get("user") or {}).get("id") == me]
        mine = [t for t in times if datetime.fromisoformat(t) < before]
        out.append({"id": n["id"], "identifier": n["identifier"], "touched_at": max(mine, key=datetime.fromisoformat) if mine else None})
    return sorted(out, key=lambda i: datetime.fromisoformat(i["touched_at"]) if i["touched_at"] else datetime.min.replace(tzinfo=timezone.utc))


def balance(completed: list[dict], weeks: int = 8, today: date | None = None, *, target: float | None) -> dict:
    """``completed`` holds shaped issues with ``completed_at`` and ``list`` ("client" | "internal"). ``target``: the client
    share to aim for, or None for no target."""
    starts = week_starts(weeks, today)
    counts: dict = defaultdict(lambda: {"client": 0, "internal": 0})
    for i in completed:
        if not i.get("completed_at"):
            continue
        wk = week_start(local_date(i["completed_at"]))
        if wk >= starts[0]:
            counts[wk][i["list"]] += 1
    rows = []
    for wk in starts:
        c = counts[wk]
        total = c["client"] + c["internal"]
        rows.append({"week": wk.isoformat(), **c, "client_share": round(c["client"] / total, 3) if total else None})
    return {"weeks": rows, "target": target}


def opened(issues: list[dict], start: date, end: date) -> int:
    """The issues created from ``start`` to before ``end``, except the ones that are canceled or duplicates now."""
    return sum(start <= local_date(i["createdAt"]) < end and i["state"]["type"] not in ("canceled", "duplicate") for i in issues)


def issue_counts(issues: list[dict], weeks: int = 8, today: date | None = None) -> dict:
    """``issues`` holds the dates of my open issues and of the ones closed since the first week (Linear.my_issue_dates).
    ``close_days``: for each issue completed that week, the days from its creation. ``due_closed``: the ones
    completed that week that had a due date; ``on_time``: the ones of them completed on or before it."""
    rows = []
    for wk in week_starts(weeks, today):
        end = wk + timedelta(days=7)
        created = [i for i in issues if local_date(i["createdAt"]) < end]
        closed = [i for i in created if i["completedAt"] and wk <= local_date(i["completedAt"]) < end]
        due = [i for i in closed if i["dueDate"]]
        rows.append({
            "week": wk.isoformat(),
            "opened": opened(created, wk, end),
            "closed": len(closed),
            "still_open": sum(not (at := i["completedAt"] or i["canceledAt"]) or local_date(at) >= end for i in created),
            "close_days": [round((datetime.fromisoformat(i["completedAt"]) - datetime.fromisoformat(i["createdAt"])).total_seconds() / 86400, 1)
                           for i in closed],
            "due_closed": len(due),
            "on_time": sum(local_date(i["completedAt"]) <= date.fromisoformat(i["dueDate"]) for i in due),
        })
    return {"weeks": rows}


def sky(closed: list[dict], prs: list[dict], projects: list[str]) -> list[dict]:
    """The night sky of Wrap my day: a star for each issue closed (shaped issues) and each pull request merged
    (``pulls.daily``'s ``merged_prs``), in the order they happened. An issue's group is its client, else its project,
    else None. A pull request takes the group of the closed issue it names (its ``refs``), else a project with the
    repo's name, else the repo's name. The weight is the issue's priority, or the lines the pull request changed."""
    groups = {i["identifier"]: i["client"] or i["project"] for i in closed}
    by_name = {name_key(p): p for p in projects}

    def pr_group(pr: dict) -> str | None:
        linked = [ref for ref in pr["refs"] if ref in groups]
        repo = pr["repo"].split("/")[-1]
        return groups[linked[0]] if linked else by_name.get(name_key(repo), repo)

    stars = [{"kind": "closed", "group": i["client"] or i["project"], "at": i["completed_at"], "ref": i["identifier"],
              "title": i["title"], "weight": i["priority"]} for i in closed]
    stars += [{"kind": "merged", "group": pr_group(pr), "at": pr["merged_at"], "ref": f"{pr['repo'].split('/')[-1]} #{pr['number']}",
               "title": pr["title"], "weight": pr["lines"]} for pr in prs]
    return sorted(stars, key=lambda s: datetime.fromisoformat(s["at"]))
