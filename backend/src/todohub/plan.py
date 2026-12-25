"""The morning plan: Claude picks what to do today and says why.

The first sweep of a working morning (6:00 to 11:00, the Mac's time zone) also plans the day, using
what it just read; "Re-plan" in the app runs a plan on its own (``todohub sweep --plan``). Either
way Claude only suggests: it saves the plan with the ``report_plan`` tool, and nothing is starred,
re-dated or sent until the user clicks.

What Claude sees for planning: today's calendar, this week's client/internal balance, and the open
issues worth considering today (late or due within three days, in their project's next milestone,
urgent or high priority, in progress, or a follow-up that's due), with their due dates, milestones,
priority, state and how many times the due date was pushed. A milestone's target date counts as a
due date for its issues; past 30 issues, those kept only for their milestone are left out first. For the recap of the last working day: its wrap-up summary, what was
closed that day, and what's already on today's list.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

import httpx

from .config import (LUNCH_MINUTES_DEFAULT, LUNCH_START_DEFAULT, WORK_END_DEFAULT, WORK_START_DEFAULT, Settings,
                     get_linear_key, parse_hhmm)
from .db import DB
from .linear import Linear, LinearError, milestone_of, shape_issue
from . import stats

log = logging.getLogger("todohub.plan")

DUE_SOON_DAYS = 3
MAX_CANDIDATES = 30


def today_local(now: datetime | None = None) -> date:
    tz = stats.local_tz()
    return (now or datetime.now(tz)).astimezone(tz).date()


def plan_due(db: DB, now: datetime | None = None, settings: Settings | None = None) -> bool:
    """A working morning with no plan saved for today yet."""
    tz = stats.local_tz()
    local = (now or datetime.now(tz)).astimezone(tz)
    s = settings or Settings()
    w = s.workday_windows()
    if not s.is_working_day(local.date()) or not (w["plan_start_hour"] <= local.hour < w["plan_end_hour"]):
        return False
    return local.date().isoformat() not in (db.get_meta("plans", {}) or {})


def free_minutes(
    agenda: list[dict] | None,
    start: str = WORK_START_DEFAULT,
    end: str = WORK_END_DEFAULT,
    lunch_start: str = LUNCH_START_DEFAULT,
    lunch_minutes: int = LUNCH_MINUTES_DEFAULT,
) -> int | None:
    """Minutes between ``start`` and ``end`` not taken by meetings or lunch. None without an agenda."""
    if agenda is None:
        return None
    lo, hi = parse_hhmm(start), parse_hhmm(end)
    if lo is None or hi is None or hi <= lo:
        return 0
    busy: list[tuple[int, int]] = []
    for e in agenda:
        s = parse_hhmm(e.get("start"))
        if s is None:
            continue
        f = parse_hhmm(e.get("end")) if e.get("end") else s + 30
        if f is None:
            f = s + 30
        s, f = max(s, lo), min(f, hi)
        if f > s:
            busy.append((s, f))
    if lunch_minutes > 0:
        lunch_lo = parse_hhmm(lunch_start)
        if lunch_lo is not None:
            ls, lf = max(lunch_lo, lo), min(lunch_lo + lunch_minutes, hi)
            if lf > ls:
                busy.append((ls, lf))
    busy.sort()
    taken, cur_s, cur_f = 0, None, None
    for s, f in busy:
        if cur_f is None or s > cur_f:
            if cur_f is not None:
                taken += cur_f - cur_s
            cur_s, cur_f = s, f
        else:
            cur_f = max(cur_f, f)
    if cur_f is not None:
        taken += cur_f - cur_s
    return max(0, hi - lo - taken)


def due_by(i: dict, milestones: dict[str, list[dict]] | None) -> str | None:
    """The issue's due date, or its open milestone's target date when that is earlier or the issue has none."""
    m = milestone_of(i, milestones)
    target = m["target_date"] if m and not m["done"] else None
    return min(filter(None, (i.get("due_date"), target)), default=None)


def candidates(issues: list[dict], waiting_state: str, today: date,
               milestones: dict[str, list[dict]] | None = None) -> list[dict]:
    """Open issues worth considering today: late or due soon (see due_by), in their project's next milestone,
    urgent or high, in progress, or a follow-up whose date has come."""
    soon = (today + timedelta(days=DUE_SOON_DAYS)).isoformat()
    t = today.isoformat()

    def own_reason(i: dict) -> bool:
        """Kept for itself: due soon, urgent or high, or in progress."""
        return (i.get("due_date") or "9") <= soon or i.get("priority") in (1, 2) or i["state"]["type"] == "started"

    def keep(i: dict) -> bool:
        if i["state"]["type"] in ("completed", "canceled"):
            return False
        if i["state"]["name"] == waiting_state:
            return bool(i.get("due_date")) and i["due_date"] <= t
        return own_reason(i) or (due_by(i, milestones) or "9") <= soon or bool((milestone_of(i, milestones) or {}).get("next"))

    picked = [i for i in issues if keep(i)]
    # Issues kept only for their milestone come after the rest, so they never push those past the cap.
    picked.sort(key=lambda i: (not own_reason(i), due_by(i, milestones) or "9999", i.get("priority") or 9))
    return picked[:MAX_CANDIDATES]


def _due_note(due: str | None, today: date) -> str:
    if not due:
        return "no due date"
    days = (date.fromisoformat(due) - today).days
    if days < 0:
        return f"due {due} ({-days} day{'s' if days != -1 else ''} late)"
    return "due today" if days == 0 else f"due {due} (in {days} day{'s' if days != 1 else ''})"


PRIORITY = {1: "urgent", 2: "high", 3: "medium", 4: "low"}
ISSUE_REFS = ("Mark each issue you name as `[short label](IDENTIFIER)`, a markdown link whose target is the "
              "issue identifier, e.g. \"Finish [the Globex proposal](ENG-123) before the review.\" The app turns "
              "each into a chip, so keep labels to a few words. No other links or markdown.")


def _tag(i: dict) -> str:
    return f"[client: {i['client']}]" if i.get("client") else "[internal]"


def issue_bits(i: dict, today: date, waiting_state: str, pushed: int = 0,
               milestones: dict[str, list[dict]] | None = None) -> list[str]:
    """What a prompt says about an open issue after its title: due date, milestone, parent, state, priority, slips,
    follow-up."""
    bits = [_due_note(i.get("due_date"), today)]
    if m := milestone_of(i, milestones):
        target = m["target_date"] and not m["done"] and _due_note(m["target_date"], today).removeprefix("due ")
        bits.append(f"milestone \"{m['name']}\"" + (" (the project's next)" if m["next"] else "")
                    + (f", target {target}" if target else ""))
    if i["parent"]:
        bits.append(f"sub-issue of {i['parent']['identifier']}")
    bits.append(i["state"]["name"])
    if i.get("priority") in PRIORITY:
        bits.append(PRIORITY[i["priority"]])
    if i.get("estimate") is not None:
        bits.append(f"estimate {i['estimate']}")
    if pushed:
        bits.append(f"due date pushed {pushed}×")
    if i["state"]["name"] == waiting_state:
        bits.append("a follow-up: waiting on someone")
    return bits


def issue_row(i: dict, today: date, waiting_state: str, pushed: int = 0,
              milestones: dict[str, list[dict]] | None = None) -> str:
    """One open issue for a prompt: identifier, client or internal, title, then its issue_bits."""
    return (f"  - {i['identifier']} {_tag(i)} {i['title']} | "
            + " | ".join(issue_bits(i, today, waiting_state, pushed, milestones)))


def week_balance(ctx: dict) -> str:
    """For the plan and the wrap-up: "This week so far: …", the client/internal split of the issues closed this
    week. Empty with the Client side off."""
    if not ctx["client_side"]:
        return ""
    split = (f"{ctx['client_done']} of the {ctx['done']} issues closed this week were client work"
             if ctx["done"] else "no issue is closed yet this week")
    return f"This week so far: {split}."


def balance_rule(ctx: dict) -> str:
    """What the plan weighs for the client/internal balance, with its target. Empty with the Client side off."""
    if not ctx["client_side"]:
        return ""
    target = f" (target: {round(ctx['target'] * 100)}% client)" if ctx["target"] else ""
    return f" the client/internal balance{target};"


def to_estimate(issues: list[dict], waiting_state: str, last_day: date | None, estimates: dict[str, int]) -> list[dict]:
    """The issues due by ``last_day`` with no estimate from an earlier plan, late ones too, for the week ahead."""
    due = [i for i in issues if last_day and i.get("due_date") and i["due_date"] <= last_day.isoformat()
           and i["state"]["name"] != waiting_state and i["identifier"] not in estimates]
    return sorted(due, key=lambda i: i["due_date"], reverse=True)[:MAX_CANDIDATES]


def on_today(db: DB, day: date, open_issues: list[dict]) -> list[dict]:
    """The open issues on the day's Today list, in its order."""
    by_id = {i["id"]: i for i in open_issues}
    return [by_id[t["issue_id"]] for t in db.get_today(day.isoformat()) if t["issue_id"] in by_id]


def gather(settings: Settings, db: DB, now: datetime | None = None) -> dict | None:
    """What the planning prompt needs, read from Linear. None when Linear can't be reached."""
    today = today_local(now)
    week = stats.week_start(today)
    prev = settings.previous_working_day(today)
    first = min(week, prev)                 # on a Monday, the last working day is in last week
    since = stats.midnight(first).astimezone(timezone.utc)
    try:
        client = Linear(get_linear_key())
        try:
            issues = [shape_issue(i, settings) for i in client.my_open_issues()]
            done = [shape_issue(i, settings) for i in client.my_completed_issues(since.replace(microsecond=0).isoformat())]
            try:
                slips = stats.due_slips(client.due_date_history(), settings.client_label_group)
            except LinearError as exc:          # nice to have; plan without it
                log.warning("No due-date history for the plan: %s", exc)
                slips = {}
        finally:
            client.close()
    except (LinearError, RuntimeError, httpx.HTTPError) as exc:
        log.warning("Can't plan without Linear: %s", exc)
        return None
    done = [i for i in done if i.get("completed_at")]
    done_prev = [i for i in done if stats.local_date(i["completed_at"]) == prev]
    done = [i for i in done if stats.local_date(i["completed_at"]) >= week]
    agenda = (db.get_meta("agendas", {}) or {}).get(today.isoformat())
    prev_wrapup = (db.get_meta("wrapups", {}) or {}).get(prev.isoformat()) or {}
    milestones = db.get_meta("milestones", {})          # read with the open issues (sweep.refresh_linear_context)
    left = settings.working_days_left(today)
    return {
        "to_estimate": to_estimate(issues, settings.waiting_state, left[-1] if left else None, db.get_meta("estimates", {}) or {}),
        "start_with": prev_wrapup.get("start_with"), "prev_day": prev,
        "prev_wrapup_summary": prev_wrapup.get("summary"), "done_prev": done_prev,
        "on_today": on_today(db, today, issues),
        "today": today, "issues": candidates(issues, settings.waiting_state, today, milestones), "milestones": milestones,
        "waiting_state": settings.waiting_state, "slips": slips, "agenda": agenda,
        "work_start": settings.work_start, "work_end": settings.work_end,
        "lunch_start": settings.lunch_start, "lunch_minutes": settings.lunch_minutes,
        "free": free_minutes(agenda, settings.work_start, settings.work_end,
                             settings.lunch_start, settings.lunch_minutes),
        "client_done": sum(1 for i in done if i["list"] == "client"), "done": len(done),
        "client_side": settings.client_side, "target": settings.client_share_target,
    }


def section(ctx: dict, first_name: str, agenda_from_this_run: bool) -> str:
    """The "plan the day" part of the prompt."""
    today: date = ctx["today"]

    def row(i: dict) -> str:
        return issue_row(i, today, ctx["waiting_state"], (ctx["slips"].get(i["id"]) or {}).get("count", 0),
                         ctx.get("milestones"))

    issues = "\n".join(row(i) for i in ctx["issues"]) or "  (none)"

    work_start = ctx.get("work_start", WORK_START_DEFAULT)
    work_end = ctx.get("work_end", WORK_END_DEFAULT)
    lunch_start = ctx.get("lunch_start", LUNCH_START_DEFAULT)
    lunch_minutes = ctx.get("lunch_minutes", LUNCH_MINUTES_DEFAULT)
    if lunch_minutes <= 0:
        lunch_phrase = ""
    elif lunch_minutes == 60:
        lunch_phrase = (" and an hour for lunch" if lunch_start == LUNCH_START_DEFAULT
                        else f" and an hour for lunch at {lunch_start}")
    else:
        lunch_phrase = (f" and {lunch_minutes} minutes for lunch"
                        + ("" if lunch_start == LUNCH_START_DEFAULT else f" at {lunch_start}"))

    if ctx["agenda"] is not None:
        events = "\n".join(f"  - {e['start']}–{e.get('end') or '?'} {e['title']}" + (" (external)" if e.get("external") else "")
                           for e in ctx["agenda"]) or "  (no meetings)"
        time_line = (f"Today's meetings:\n{events}\n\nAbout {ctx['free']} minutes are free for {first_name} between "
                     f"{work_start} and {work_end}, after meetings{lunch_phrase}.")
    elif agenda_from_this_run:
        time_line = ("Use today's events you listed for `report_agenda` above. If you did not list them (the sweep "
                     "stopped before the calendar), list today's events on the primary calendar and call "
                     f"`report_agenda` now. Count the free time between {work_start} and {work_end}, minus meetings"
                     f"{lunch_phrase}.")
    else:
        time_line = f"Today's meetings for {first_name} aren't known; assume about 5 hours of free time."
    week = week_balance(ctx)
    balance = f"\n\n{week}" if week else ""
    sw = ctx.get("start_with")
    yesterday = (f"\n\nLast working day's wrap-up suggested starting today with {sw['identifier']}: {sw.get('why', '')} "
                 "Weigh it, but pick differently if what you read since changes things." if sw else "")
    prev_name = ctx["prev_day"].strftime("%A")
    prev_wrapup = (f"{prev_name}'s wrap-up said: \"{ctx['prev_wrapup_summary']}\"" if ctx.get("prev_wrapup_summary")
                   else f"No wrap-up was saved for {prev_name}.")
    done_prev = "\n".join(f"  - {i['identifier']} {_tag(i)} {i['title']}" for i in ctx["done_prev"]) or "  (none)"
    listed = "\n".join(row(i) for i in ctx["on_today"]) or "  (empty)"
    to_do = "\n".join(row(i) for i in ctx["to_estimate"])

    return (
        f"### Plan the day ({today.strftime('%A %Y-%m-%d')})\n"
        f"Plan the day for {first_name}, whose workday starts at {work_start}. Call `report_plan` once, after the sources "
        "above, with:\n"
        "- `picks`: 2 to 6 of the issues below to do today, most important first. Weigh: a person waiting "
        "and the work is late; what today's meetings need (do the prep before the meeting); due today or "
        "soon, or in a milestone that is late or due soon; the project's next milestone;"
        f"{balance_rule(ctx)} urgent and high priority. Pick a follow-up "
        "only when its date has come; it's usually 5 minutes. Never pick an issue and its sub-issue together.\n"
        "  - `why`: one sentence, at most 25 words, saying why today, with the concrete reason: who asked "
        "and where, which meeting needs it, the date. Use what you read in the sources. "
        "Never a generic reason like \"it's important\".\n"
        "  - `minutes`: your estimate of how long it takes, 5 to 240.\n"
        "  Keep the total within the free time, with some slack.\n"
        "- `set_aside`: every **late** issue below that you didn't pick, each with a next step: `move` with "
        f"`move_to` (a realistic new date), `ask` with `message` (a short, friendly note {first_name} could send to "
        f"whoever owns it or blocks it, in {first_name}'s voice), or `clear_date` (no one is waiting on it). Add a "
        "one-sentence `why`.\n"
        "- `headline`: one line for the top of the plan, like \"About 5 h free around 3 meetings. Here's a "
        "plan for 3½ h.\"\n"
        f"- `recap`: one or two short sentences, about 30 words in all, on {prev_name}: how many issues {first_name} "
        f"closed{' (client vs internal)' if ctx['client_side'] else ''}, what carried over, what slipped, and who "
        "still hasn't answered.\n"
        "- `summary`: two short sentences, about 35 words in all, the way a colleague would say it, about the "
        "shape of today: the meeting that matters, what to do before it, what to do after.\n"
        f"  In `recap` and `summary`: {ISSUE_REFS}\n"
        + ("- `estimates`: for each issue under \"To estimate\", also the ones you picked: your estimate in `minutes` of all "
           "the work left on it, 5 to 2400.\n" if to_do else "")
        + "You may open a message or a meeting to understand an issue (read-only). Planning "
        "never adds candidates.\n\n"
        f"{time_line}{balance}{yesterday}\n\n"
        f"{prev_wrapup}\n\nClosed {prev_name}:\n{done_prev}\n\n"
        f"On today's list already (mostly carried over from {prev_name}):\n{listed}\n\n"
        f"Issues to consider:\n{issues}"
        + (f"\n\nTo estimate (due this week or late):\n{to_do}" if to_do else "")
    )
