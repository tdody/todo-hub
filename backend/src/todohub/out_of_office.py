"""Days off to suggest, from the out-of-office events that the sweep read. You add or refuse each one on Today."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from .config import DAYS_OFF_MAX, Settings
from .db import DB


def suggested_days_off(settings: Settings, db: DB, today: date) -> list[dict]:
    """The working days from ``today`` on that an event covers from the workday's start to its end, without the ones you
    refused. Working days in a row are one range, {"start", "end"}, both days included."""
    events = [(datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])) for e in db.get_meta("out_of_office") or []]
    refused = db.get_meta("refused_days_off") or []
    work_start, work_end = time.fromisoformat(settings.work_start), time.fromisoformat(settings.work_end)

    def is_out(d: date) -> bool:
        return any(start <= datetime.combine(d, work_start) and datetime.combine(d, work_end) <= end for start, end in events)

    ranges: list[dict] = []
    in_row = False
    for d in (today + timedelta(days=n) for n in range(DAYS_OFF_MAX if events else 0)):
        if not settings.is_working_day(d):
            continue
        day = d.isoformat()
        if not is_out(d) or any(r["start"] <= day <= r["end"] for r in refused):
            in_row = False
        elif in_row:
            ranges[-1]["end"] = day
        else:
            ranges.append({"start": day, "end": day})
            in_row = True
    return ranges


def refuse_days_off(db: DB, start: date, end: date, today: date) -> None:
    """Do not suggest these dates again."""
    kept = [r for r in db.get_meta("refused_days_off") or [] if r["end"] >= today.isoformat()]
    db.set_meta("refused_days_off", [*kept, {"start": start.isoformat(), "end": end.isoformat()}])
