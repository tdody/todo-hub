from datetime import date, datetime, timedelta

import pytest

from todohub import stats, sweep, tools
from todohub.api import create_app
from todohub.config import Settings, load_settings
from todohub.db import DB
from todohub.out_of_office import refuse_days_off, suggested_days_off
from conftest import FakeLinear
from fastapi.testclient import TestClient

MONDAY = date(2026, 11, 2)


@pytest.fixture
def db(tmp_path):
    return DB(tmp_path / "t.db")


def suggest(db, *events, settings=None, today=MONDAY):
    """The suggestions, as "first..last", when the calendar holds these (start, end) events."""
    tools.report_out_of_office(db, 1, events=[{"start": s, "end": e} for s, e in events])
    return [f"{r['start']}..{r['end']}" for r in suggested_days_off(settings or Settings(), db, today)]


def test_only_full_working_days_are_suggested(db):
    assert suggest(db, ("2026-11-11T00:00", "2026-11-12T00:00")) == ["2026-11-11..2026-11-11"]
    assert suggest(db, ("2026-11-11T08:30", "2026-11-11T18:00")) == ["2026-11-11..2026-11-11"]     # the working hours exactly
    assert suggest(db, ("2026-11-11T13:00", "2026-11-11T17:00")) == []
    assert suggest(db, ("2026-11-10T13:00", "2026-11-12T12:00")) == ["2026-11-11..2026-11-11"]     # part days at both ends
    assert suggest(db, ("2026-11-07T00:00", "2026-11-09T00:00")) == []                             # a weekend
    assert suggest(db, ("2026-10-26T00:00", "2026-11-04T00:00")) == ["2026-11-02..2026-11-03"]     # started before today
    assert suggest(db) == []


def test_working_days_in_a_row_are_one_suggestion(db):
    week = ("2026-11-05T00:00", "2026-11-11T00:00")
    assert suggest(db, week) == ["2026-11-05..2026-11-10"]                                         # over a weekend
    assert suggest(db, ("2026-11-05T00:00", "2026-11-06T00:00"), ("2026-11-06T00:00", "2026-11-07T00:00")) == ["2026-11-05..2026-11-06"]
    assert suggest(db, ("2026-11-05T00:00", "2026-11-06T00:00"), ("2026-11-09T00:00", "2026-11-10T00:00")) \
        == ["2026-11-05..2026-11-05", "2026-11-09..2026-11-09"]                                    # you work on Friday
    off = Settings(days_off=[{"start": "2026-11-05", "end": "2026-11-06"}])
    assert suggest(db, week, settings=off) == ["2026-11-09..2026-11-10"]                           # already days off


def test_refused_days_do_not_come_back(db):
    week = ("2026-11-09T00:00", "2026-11-14T00:00")
    assert suggest(db, week) == ["2026-11-09..2026-11-13"]
    refuse_days_off(db, date(2026, 11, 11), date(2026, 11, 11), MONDAY)
    assert suggest(db, week) == ["2026-11-09..2026-11-10", "2026-11-12..2026-11-13"]
    refuse_days_off(db, date(2026, 11, 12), date(2026, 11, 13), date(2026, 11, 12))
    assert db.get_meta("refused_days_off") == [{"start": "2026-11-12", "end": "2026-11-13"}]       # past ones are not kept


def test_report_checks_the_times(db):
    for start, end in (("Monday", "2026-11-11T17:00"), ("2026-11-11T17:00", "2026-11-11T09:00")):
        with pytest.raises(tools.ToolError):
            suggest(db, (start, end))
    with pytest.raises(tools.ToolError):
        tools.report_out_of_office(db, None, events=[])
    midnight = datetime(2026, 11, 11, tzinfo=stats.local_tz())
    assert suggest(db, (midnight.isoformat(), (midnight + timedelta(days=1)).isoformat())) == ["2026-11-11..2026-11-11"]   # with an offset


def test_answers_on_today():
    settings = load_settings()
    db = DB(settings.db_path)
    client = TestClient(create_app(settings, db, linear_factory=FakeLinear, sweep_launcher=lambda args: None))
    today = datetime.now(stats.local_tz()).date()
    first = settings.next_working_day(today + timedelta(days=7))
    second = settings.next_working_day(first + timedelta(days=7))
    tools.report_out_of_office(db, 1, events=[{"start": f"{d}T00:00", "end": f"{d + timedelta(days=1)}T00:00"} for d in (first, second)])
    suggested = lambda: client.get("/api/brief").json()["suggested_days_off"]
    answer = lambda d, add: client.post("/api/settings/days-off/answer", json={"start": str(d), "end": str(d), "add": add})
    one, two = ({"start": str(d), "end": str(d)} for d in (first, second))
    earlier = {"start": "2026-01-01", "end": "2026-01-01"}
    client.put("/api/settings/days-off", json={"days_off": [earlier]})
    assert suggested() == [one, two] and load_settings().days_off == [earlier]                     # nothing changes before a click
    assert answer(first, True).json()["schedule"]["days_off"] == [earlier, one]
    assert answer(second, False).json()["schedule"]["days_off"] == [earlier, one]
    assert suggested() == []
    bad = client.post("/api/settings/days-off/answer", json={"start": str(second), "end": str(first), "add": True})
    assert bad.status_code == 400


def test_the_sweep_asks_for_out_of_office_events():
    settings = Settings(source_prompts={"calendar": "My own prompt"})
    after = lambda: sweep.source_prompt(settings, sweep.User("Ada Lovelace"), "calendar", datetime.now(stats.local_tz()))["after"]
    assert '`eventType` ["OUT_OF_OFFICE"]' in after() and "Ada's primary calendar" in after() and "{" not in after()
    assert "mcp__todo-db__report_out_of_office" in sweep.TODO_DB_TOOLS
    settings.agent = "antigravity"
    assert "report_out_of_office" not in after()
