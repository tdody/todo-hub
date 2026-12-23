"""The wrap-up: looks back on the day and, when enabled, drafts a weekly check-in.

The afternoon sweep of a working day also writes the wrap-up, using what it just read; "Redo" in the app
runs one on its own (``todohub sweep --wrapup``). Either way the agent only suggests: it saves the
wrap-up with the ``report_wrapup`` tool, and nothing is carried, re-dated, closed or sent until
the user clicks.

What it writes:
  - a short summary of the day (what moved, what's stuck, how the next day starts);
  - a next step for each open item on the day's list (the morning's picks, then the rest of Today):
    carry it to the next working day, move its due date, ask someone (a message to copy), or close
    it when what it read shows it's done;
  - the issue to start the next working day with (the next morning's plan sees it);
  - when weekly check-in is on (Settings → You): short notes on what got done today, and the week's
    check-in draft (accomplishments by initiative project or project, next week, deliverables to
    review, health of projects the user leads), rebuilt each day from the week so far.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

import httpx

from .config import Settings, get_linear_key, workday_windows
from .db import DB
from .linear import Linear, LinearError, shape_issue
from . import plan, stats

log = logging.getLogger("todohub.wrapup")

MAX_NEXT_WEEK = 15
MAX_CLOSED = 40


def next_working_day(d: date) -> date:
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def previous_working_day(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def wrapup_due(db: DB, now: datetime | None = None, settings: Settings | None = None) -> bool:
    """A working afternoon from the wrap-up hour with no wrap-up saved for today yet."""
    tz = stats.local_tz()
    local = (now or datetime.now(tz)).astimezone(tz)
    w = settings.workday_windows() if settings else workday_windows()
    if local.weekday() >= 5 or local.hour < w["wrapup_hour"]:
        return False
    return local.date().isoformat() not in (db.get_meta("wrapups", {}) or {})


def start_with_yesterday(db: DB, today: date) -> dict | None:
    """What the last working day's wrap-up said to start today with: {identifier, why}, or None."""
    w = (db.get_meta("wrapups", {}) or {}).get(previous_working_day(today).isoformat()) or {}
    return w.get("start_with") or None


def gather(settings: Settings, db: DB, now: datetime | None = None) -> dict | None:
    """What the wrap-up prompt needs, read from Linear and the app. None when Linear can't be reached."""
    today = plan.today_local(now)
    week = stats.week_start(today)
    since_day = week if (settings.weekly_checkin or settings.client_side) else today
    since = stats.midnight(since_day).astimezone(timezone.utc)
    try:
        client = Linear(get_linear_key())
        try:
            issues = [shape_issue(i, settings) for i in client.my_open_issues()]
            done = [shape_issue(i, settings) for i in client.my_completed_issues(since.replace(microsecond=0).isoformat())]
            try:
                slips = stats.due_slips(client.due_date_history(), settings.client_label_group)
            except LinearError as exc:
                log.warning("No due-date history for the wrap-up: %s", exc)
                slips = {}
            initiative_name = settings.missions_initiative
            missions: list[dict] = []
            if settings.weekly_checkin and settings.missions_initiative:
                try:
                    if hasattr(client, "initiative_with_projects"):
                        resolved_name, missions = client.initiative_with_projects(settings.missions_initiative)
                        if resolved_name:
                            initiative_name = resolved_name
                    else:
                        missions = client.initiative_projects(settings.missions_initiative)
                except (LinearError, KeyError, TypeError) as exc:
                    log.warning("Couldn't read the weekly check-in initiative: %s", exc)
        finally:
            client.close()
    except (LinearError, RuntimeError, httpx.HTTPError) as exc:
        log.warning("Can't wrap up without Linear: %s", exc)
        return None

    done = [i for i in done if i.get("completed_at") and stats.local_date(i["completed_at"]) >= since_day]
    done.sort(key=lambda i: i["completed_at"])
    done_today = [i for i in done if stats.local_date(i["completed_at"]) == today]
    open_ = [i for i in issues if i["state"]["type"] not in ("completed", "canceled")]
    by_ident = {i["identifier"]: i for i in open_}
    by_id = {i["id"]: i for i in open_}

    day = today.isoformat()
    day_plan = (db.get_meta("plans", {}) or {}).get(day)
    why = {p["identifier"]: p.get("why", "") for p in (day_plan or {}).get("picks", [])}
    still_open, seen = [], set()
    for ident in why:
        if ident in by_ident and ident not in seen:
            seen.add(ident)
            still_open.append(by_ident[ident])
    for t in db.get_today(day):
        i = by_id.get(t["issue_id"])
        if i and i["identifier"] not in seen:
            seen.add(i["identifier"])
            still_open.append(i)

    upcoming: list[dict] = []
    notes: list[tuple[str, list[str]]] = []
    done_week: list[dict] = []
    if settings.weekly_checkin:
        # Next week: open issues due by next Friday, and work in progress, for "plan for next week".
        next_friday = week + timedelta(days=11)
        upcoming = [i for i in open_ if (i.get("due_date") and i["due_date"] <= next_friday.isoformat())
                    or i["state"]["type"] == "started"]
        upcoming.sort(key=lambda i: (i.get("due_date") or "9999", i.get("priority") or 9))
        upcoming = upcoming[:MAX_NEXT_WEEK]
        wrapups = db.get_meta("wrapups", {}) or {}
        notes = [(d, w.get("notes") or []) for d, w in sorted(wrapups.items())
                 if week.isoformat() <= d < day and w.get("notes")]
        done_week = done[-MAX_CLOSED:]

    agendas = db.get_meta("agendas", {}) or {}
    nxt = next_working_day(today)
    return {
        "today": today, "next_day": nxt, "week": week, "plan": day_plan, "why": why,
        "still_open": still_open, "done_today": done_today, "done_week": done_week,
        "upcoming": upcoming, "slips": slips, "waiting_state": settings.waiting_state,
        "agenda_today": agendas.get(day), "agenda_next": agendas.get(nxt.isoformat()),
        "missions": missions, "initiative": initiative_name, "notes": notes,
        "client_done": sum(1 for i in done if i["list"] == "client"), "done": len(done),
        "client_side": settings.client_side, "dev_tools": settings.dev_tools,
        "weekly_checkin": settings.weekly_checkin,
    }


def _tag(i: dict) -> str:
    bits = [f"client: {i['client']}" if i.get("client") else "internal"]
    if i.get("project"):
        bits.append(f"project: {i['project']}")
    return "[" + "; ".join(bits) + "]"


def _events(agenda: list[dict] | None) -> str:
    if agenda is None:
        return "  (not read yet)"
    return "\n".join(f"  - {e['start']}–{e.get('end') or '?'} {e['title']}" + (" (external)" if e.get("external") else "")
                     for e in agenda) or "  (no meetings)"


def _accomplishment_rules(client_side: bool, dev_tools: bool) -> tuple[str, str, str]:
    """What counts, plain-language guidance, and review guidance for the weekly check-in, shaped by the user's sides."""
    parts: list[str] = []
    if dev_tools:
        parts.append(
            "**Shipped work**: code, fixes, or systems that shipped (merged, released, or live), "
            "described by what they change for users or the team, not how they work."
        )
    if client_side:
        parts.append(
            "**Client outcomes**: deliverables handed over, renewals or deals progressed or closed, "
            "key client meetings with concrete outcomes, decks or analyses delivered, or client issues resolved."
        )
    if dev_tools:
        parts.append("**Internal outcomes**: finished designs, docs, decisions, or project milestones.")
        leave_out = (
            "Leave out routine check-ins, prep, casual emails and Slack replies, reviewing someone else's work "
            "without a completed outcome, minor admin, and work that only started."
        )
        plain = (
            "no pull request numbers or links, no repository, branch, function, table or API names, "
            "no internal jargon. Say what changed and who it helps, e.g. \"Checkout now retries timed-out "
            "payments automatically, cutting failed orders (ENG-123)\" rather than \"Merged retry middleware\". "
            "Keep the Linear issue identifier in parentheses at the end of each line."
        )
        review = (
            "documents, decks or dashboards {first_name} finished this week that the reader should look at, "
            "each \"title: link\". Never a pull request or code link. Empty if none."
        )
    else:
        parts.append(
            "**Key outcomes**: finished decks, memos, plans, decisions, partner or leadership meetings with "
            "concrete outcomes, or operational milestones."
        )
        leave_out = (
            "Leave out routine scheduling, casual emails and Slack replies, minor admin, and work that only started."
        )
        plain = (
            "concrete outcomes, what moved forward and who it helps, no internal jargon. "
            "Keep the Linear issue identifier in parentheses at the end of each line."
        )
        review = (
            "documents, decks, proposals or dashboards {first_name} finished this week that the reader should "
            "look at, each \"title: link\". Empty if none."
        )
    return " ".join(parts) + " " + leave_out, plain, review


def section(ctx: dict, first_name: str) -> str:
    """The "wrap up the day" part of the prompt."""
    today: date = ctx["today"]
    nxt: date = ctx["next_day"]
    next_name = nxt.strftime("%A")
    friday = today.weekday() == 4
    checkin_on = bool(ctx.get("weekly_checkin"))

    rows = []
    for i in ctx["still_open"]:
        bits = plan.issue_bits(i, today, ctx["waiting_state"], (ctx["slips"].get(i["id"]) or {}).get("count", 0))
        if ctx["why"].get(i["identifier"]):
            bits.append(f"this morning's reason: {ctx['why'][i['identifier']]}")
        rows.append(f"  - {i['identifier']} {_tag(i)} {i['title']} | " + " | ".join(bits))
    still_open = "\n".join(rows) or "  (nothing: everything on today's list is done)"

    p = ctx["plan"]
    plan_text = (f"This morning's plan: \"{p.get('headline', '')}\"\n"
                 + "\n".join(f"  - {x['identifier']}: {x.get('why', '')}" for x in p.get("picks", []))
                 if p else "No plan was made this morning.")
    done_today = "\n".join(f"  - {i['identifier']} {_tag(i)} {i['title']}" for i in ctx["done_today"]) or "  (none yet)"
    balance = plan.week_balance(ctx)

    checkin_data = ""
    if checkin_on:
        dev_tools = bool(ctx.get("dev_tools", True))
        done_week = "\n".join(
            f"  - {i['identifier']} {_tag(i)} {i['title']} (closed {stats.local_date(i['completed_at']).strftime('%a')})"
            for i in ctx["done_week"]) or "  (none)"
        notes = "\n".join(f"  - {datetime.fromisoformat(d).strftime('%a')}: " + " / ".join(n) for d, n in ctx["notes"]) or "  (none)"
        upcoming = "\n".join(f"  - {i['identifier']} {_tag(i)} {i['title']} | {plan._due_note(i.get('due_date'), today)} | {i['state']['name']}"
                             for i in ctx["upcoming"]) or "  (none)"
        initiative = (ctx.get("initiative") or "").strip()
        if ctx["missions"]:
            missions = "\n".join(f"  - {m['name']}" + (f" ({first_name} leads it: give its health)" if m["mine"] else "")
                                 + (f" [{m['status']}]" if m.get("status") else "") for m in ctx["missions"])
            missions_note = f"Projects in the \"{initiative}\" initiative:\n{missions}"
            group_rule = (
                "groups, one per initiative project (use the project names below exactly; accomplishments that are "
                "in none of them go in one group named \"Other\"). Each group lists those lines. A project with no "
                "accomplishment this week gets no group. Use the closed issues, the notes from earlier days and what "
                "you read."
            )
            health_rule = (
                f"for each listed project {first_name} leads, `status` (on_track, at_risk or off_track) and `why` in "
                f"one plain sentence, which {first_name} confirms or changes."
            )
        else:
            why_no_init = (f"The \"{initiative}\" initiative couldn't be read from Linear (or has no active projects)"
                           if initiative else "No initiative is selected")
            missions_note = (f"{why_no_init}. Group the work by each issue's project name "
                             "(and \"Other\" for work with no project), and leave `health` empty.")
            group_rule = (
                "groups, one per project name (accomplishments with no project go in one group named \"Other\"). "
                "Each group lists those lines. Use the closed issues, the notes from earlier days and what you read."
            )
            health_rule = (
                "leave empty because no initiative projects were loaded."
                if initiative else "leave empty because no initiative is selected."
            )

        what_counts, plain_rule, review_rule = _accomplishment_rules(bool(ctx["client_side"]), dev_tools)
        week_word = (f"Today is the last working day of the week, so this is the draft {first_name} will share."
                     if friday else "The week isn't over: write it as the week so far; it's rebuilt each day.")
        checkin_spec = (
            f"- `notes`: zero to three short first-person lines on what {first_name} accomplished today, each naming the "
            "issue identifier. Accomplishments only, as defined under `checkin`; leave it empty on a day without "
            "one. Kept for the week's check-in.\n"
            f"- `checkin`: {first_name}'s weekly check-in draft, Monday to today, rebuilt from scratch, for a broad "
            f"audience that isn't necessarily technical. Write in {first_name}'s voice, first person, plain and short, "
            "no hype, nothing you can't back up, so that anyone at the company understands every line.\n"
            f"  - What counts: real accomplishments only. {what_counts}\n"
            f"  - Plain language: {plain_rule}\n"
            f"  - `work`: {group_rule}\n"
            f"  - `next_week`: short plain lines with identifiers: the results {first_name} expects to deliver by next "
            "Friday (from what's open and due, or in flight), worded the same way.\n"
            f"  - `review`: {review_rule.format(first_name=first_name)}\n"
            f"  - `health`: {health_rule}\n"
            f"  {week_word}\n"
            f"Don't write how the week went, help needed, highlights or shoutouts: {first_name} writes those.\n"
        )
        checkin_data = (
            f"\n\nClosed this week:\n{done_week}\n\n"
            f"Notes from earlier wrap-ups this week:\n{notes}\n\n"
            f"Open and due by next Friday, or in progress:\n{upcoming}\n\n"
            f"{missions_note}"
        )
    else:
        checkin_spec = "Weekly check-in is off: omit `notes` and `checkin` when calling `report_wrapup`.\n"

    return (
        f"### Wrap up the day ({today.strftime('%A %Y-%m-%d')})\n"
        f"Wrap up the day for {first_name}, who closes it in TodoHub late in the afternoon. Call `report_wrapup` once, after the sources "
        "above, with:\n"
        f"- `summary`: two or three short sentences, the way a colleague would say it: what moved today, "
        f"what's stuck and why, how {next_name} starts. One idea per sentence, under 15 words each; the app "
        f"shows it as one short paragraph under the day's score. {plan.ISSUE_REFS}\n"
        "- `items`: one for every issue under \"Still open\" below, each with `why` (one sentence, at most 25 "
        "words, with the concrete reason from what you read) and an `action`:\n"
        f"  - `carry`: it's still the right thing to do next; it goes on {next_name}'s Today list.\n"
        f"  - `move` with `move_to` (a realistic new due date after today) when it won't happen {next_name}.\n"
        f"  - `ask` with `message` when someone else is blocking it: a short, friendly note in {first_name}'s voice.\n"
        "  - `close` when what you read shows it's already done (say what shows it: who said what, where). "
        "Only with real evidence.\n"
        "  For each `carry` and `move` item, also give `next`: the first concrete step on it, at most 160 "
        "characters, from what you read (\"Rerun the export with the new bins\"). The next morning's cover shows it.\n"
        f"- `start_with`: the one open issue to start {next_name} with, and `why` in one sentence. "
        f"{next_name}'s morning plan will see it.\n"
        f"{checkin_spec}"
        "You may open a Slack thread, email or Grain meeting to check an item (read-only). Wrapping up never "
        "adds candidates.\n\n"
        f"{plan_text}\n\n"
        f"Done today:\n{done_today}\n\n"
        f"Still open (today's list):\n{still_open}\n\n"
        f"Today's meetings:\n{_events(ctx['agenda_today'])}\n\n"
        f"{next_name}'s meetings:\n{_events(ctx['agenda_next'])}"
        + (f"\n\n{balance}" if balance else "")
        + checkin_data
    )
