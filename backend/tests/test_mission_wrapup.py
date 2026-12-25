import json
from datetime import date

import pytest

from todohub import agents, mission_wrapup
from todohub.config import load_settings, write_overrides
from todohub.db import DB
from conftest import FakeLinear, make_issue
from test_settings import client_for

GLOBEX = "https://docs.example.com/globex-report"


def closed(identifier, title, day):
    return make_issue(identifier, title, state="Done", completed=f"{day}T15:00:00.000Z")


@pytest.fixture
def ctx(tmp_home, monkeypatch):
    monkeypatch.setattr(agents, "run_one_off", None)         # no test here starts a real run
    write_overrides({"sides": {"weekly_checkin": True, "missions_initiative": "Company goals"}})
    settings = load_settings()
    db = DB(settings.db_path)
    db.set_meta("checkins", {"2026-09-21": {"week": "2026-09-21", "work": [{"mission": "Old", "items": ["Too early"]}], "review": []},
                             "2026-12-14": {"week": "2026-12-14", "work": [{"mission": "Globex launch", "items": ["Sent the plan (ENG-40)"]}],
                                            "review": [f"Globex report: {GLOBEX}"]}})
    linear = FakeLinear()
    linear.my_completed_issues = lambda since: [closed("ENG-41", "Launch report", "2026-12-15"), closed("ENG-40", "Launch plan", "2026-10-02")]
    linear.initiative_projects = lambda ref: [{"name": "Globex launch", "mine": True, "status": "Started"}, {"name": "Hiring", "mine": True, "status": "Started"},
                                              {"name": "Someone else's", "mine": False, "status": "Started"}]
    return settings, db, mission_wrapup.gather(linear, settings, db, date(2026, 12, 28))


def test_the_last_two_weeks_of_a_quarter():
    assert [mission_wrapup.is_quarter_end(date(2026, 12, d)) for d in (17, 18, 31)] == [False, True, True]
    assert not mission_wrapup.is_quarter_end(date(2027, 1, 1)) and mission_wrapup.is_quarter_end(date(2027, 3, 31))
    assert [mission_wrapup.quarter_name(mission_wrapup.quarter_start(date(2026, m, 5))) for m in (1, 6, 7, 12)] == [
        "Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026"]


def test_the_prompt_has_the_quarter_only(ctx):
    settings, _, found = ctx
    prompt = mission_wrapup.build_prompt(found, settings, "Ada")
    assert "Ada's mission wrap-up for Q4 2026" in prompt and "Too early" not in prompt
    assert "  - Globex launch: Sent the plan (ENG-40)" in prompt and f"to review: Globex report: {GLOBEX}" in prompt
    assert prompt.index("ENG-40 [") < prompt.index("ENG-41 [") and "Launch report (closed Dec 15)" in prompt
    found["missions"] = []
    assert "Missions:\n  - All work\n" in mission_wrapup.build_prompt(found, settings, "Ada")


def test_the_draft_keeps_known_links_only_and_shows_a_mission_you_lead_with_no_work(ctx, monkeypatch):
    settings, db, found = ctx
    seen = {}

    def run(settings, kind, prompt, timeout, trigger, *, claude_cmd):
        seen["cmd"] = claude_cmd
        lines = [f"Launch report: {GLOBEX} (ENG-41)", "Made up: https://example.com/none (ENG-99)"]
        return {"result": "Here it is:\n```json\n" + json.dumps({"Globex launch": lines}) + "\n```"}
    monkeypatch.setattr(agents, "run_one_off", run)
    draft = mission_wrapup.draft(settings, db, found, "Ada")
    assert draft["missions"] == [{"mission": "Globex launch", "items": [f"Launch report: {GLOBEX} (ENG-41)", "Made up:  (ENG-99)"]},
                                 {"mission": "Hiring", "items": []}]
    assert list(draft["links"]) == ["ENG-41"] and db.get_meta("mission_wrapup") == draft
    assert seen["cmd"][-2:] == ["--tools", ""] and "--strict-mcp-config" in seen["cmd"]


def test_an_answer_that_is_not_json_is_an_error(ctx):
    with pytest.raises(agents.AgentError, match="not a list of deliverables"):
        mission_wrapup.read_answer("I could not do it.", "", ctx[2])


def test_the_brief_offers_it_at_the_end_of_a_quarter_with_the_checkin_on(ctx, monkeypatch):
    _, db, _ = ctx
    client, settings, _ = client_for()
    monkeypatch.setattr(mission_wrapup, "is_quarter_end", lambda day: True)
    quarter = client.get("/api/brief").json()["mission_wrapup"]["quarter"]
    db.set_meta("mission_wrapup", {"quarter": "Q1 2020"})
    assert client.get("/api/brief").json()["mission_wrapup"] == {"quarter": quarter, "draft": None}
    db.set_meta("mission_wrapup", {"quarter": quarter, "missions": []})
    assert client.get("/api/brief").json()["mission_wrapup"]["draft"] == {"quarter": quarter, "missions": []}
    settings.weekly_checkin = False
    assert client.get("/api/brief").json()["mission_wrapup"] is None
    db.start_run("mission_wrapup", "2099-01-01T00:00:00+00:00")
    assert client.post("/api/mission-wrapup").status_code == 409
