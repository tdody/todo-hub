import dataclasses
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from todohub import hours, stats
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB
from todohub.linear import LinearError, shape_issue
from conftest import FakeLinear, make_issue


def typed(at, text="go on", branch="main", folder="/work/api", session="s1", **more):
    """A line of a session file: a prompt you typed at ``at`` (UTC)."""
    return json.dumps({"type": "user", "timestamp": at, "gitBranch": branch, "cwd": folder, "sessionId": session,
                       "message": {"role": "user", "content": text}, **more})


def settings_for(**over):
    return dataclasses.replace(load_settings(), team_key="ENG", other_team_keys=["OPS"], hours=True, **over)


IDS = hours.issue_ids(settings_for())


def test_prompts_keeps_only_what_you_typed():
    lines = [
        typed("2026-12-18T15:00:00Z", "fix eng-12, then OPS-3"),
        typed("2026-12-18T15:01:00Z", [{"type": "text", "text": "and the tests"}]),
        typed("2026-12-18T15:02:00Z", [{"type": "tool_result", "content": "ok"}]),
        typed("2026-12-18T15:03:00Z", "<command-name>/clear</command-name>"),
        typed("2026-12-18T15:04:00Z", "[Request interrupted by user]"),
        typed("2026-12-18T15:05:00Z", isSidechain=True),
        typed("2026-12-18T15:06:00Z", isMeta=True),
        typed("2026-12-18T15:07:00Z", entrypoint="sdk-cli"),
        json.dumps({"type": "assistant", "timestamp": "2026-12-18T15:08:00Z", "message": {"content": "the \"user\" asked"}}),
        json.dumps({"type": "user", "message": {"content": "no time"}}),
        '{"type": "user", "timest',
    ]
    found = hours.prompts(lines, IDS)
    assert [(p["at"].minute, p["named"]) for p in found] == [(0, "OPS-3"), (1, None)]
    assert found[0] | {"at": None} == {"at": None, "branch": "main", "folder": "/work/api", "session": "s1", "named": "OPS-3"}
    assert hours.issue_ids(dataclasses.replace(load_settings(), team_key="")) is None
    assert hours.prompts(lines, None)[0]["named"] is None


def test_a_prompt_claims_the_time_to_the_next_one():
    at = lambda hm, **more: hours.prompts([typed(f"2026-12-18T{hm}:00Z", **more)], IDS)[0]
    claimed = hours.claims([at("15:10", session="s1"), at("15:00", session="s1"), at("15:05", session="s2"), at("16:00")], IDS)
    assert [round(c["hours"] * 60) for c in claimed] == [5, 5, 15, 15]       # two sessions do not count twice


def test_the_ticket_of_a_prompt():
    at = lambda hm, **more: hours.prompts([typed(f"2026-12-18T{hm}:00Z", **more)], IDS)[0]
    claimed = hours.claims([
        at("15:00", branch="me/eng-7-fix", text="see ENG-9"),         # the branch wins
        at("15:01", session="s2"),                                    # named later in the session
        at("15:02", session="s2", text="this is ENG-9"),
        at("15:03", session="s2", text="now ENG-10"),
        at("15:04", session="s2"),                                    # the last one named before
        at("15:05", session="s3"),                                    # no ticket
    ], IDS)
    assert [c["ticket"] for c in claimed] == ["ENG-7", "ENG-9", "ENG-9", "ENG-10", "ENG-10", None]


def shaped(identifier, title, client=None, completed=None, client_side=True):
    return shape_issue(make_issue(identifier, title, client=client, completed=completed), settings_for(client_side=client_side))


def test_day_rows():
    home = str(Path.home())
    day_claims = [{"ticket": "ENG-7", "folder": "/work/api", "hours": 0.5}, {"ticket": "ENG-7", "folder": "/work/web", "hours": 0.25},
                  {"ticket": "ENG-404", "folder": f"{home}/dev/notes", "hours": 0.1}, {"ticket": None, "folder": f"{home}/dev/notes", "hours": 0.2}]
    issues = {"ENG-7": shaped("ENG-7", "Fix the export", client="Globex"), "ENG-8": shaped("ENG-8", "Reply"),
              "ENG-5": shaped("ENG-5", "Old work")}
    rows = hours.day_rows(day_claims, [issues["ENG-7"], issues["ENG-8"], issues["ENG-5"]], issues, measured={"ENG-5"})
    assert rows == [
        {"ticket": "ENG-7", "folder": "", "title": "Fix the export", "client": "Globex", "project": None, "kind": "measured",
         "hours": 0.75, "prompts": 2},
        {"ticket": "", "folder": "~/dev/notes", "title": "", "client": "", "project": None, "kind": "measured",
         "hours": pytest.approx(0.3), "prompts": 2},                    # Linear does not know ENG-404
        {"ticket": "ENG-8", "folder": "", "title": "Reply", "client": "Internal", "project": None, "kind": "assumed",
         "hours": 0.25, "prompts": 0},                                  # closed with no measured time; ENG-5 had some
    ]
    off = shaped("ENG-7", "Fix the export", client="Globex", client_side=False)
    assert hours.day_rows(day_claims[:1], [], {"ENG-7": off}, set())[0]["client"] == "Internal"


def test_answered():
    row = lambda client, h, ticket: {"ticket": ticket, "folder": "", "title": "", "client": client, "project": None,
                                     "kind": "measured", "hours": h, "prompts": 3}
    rows = [row("Globex", 1.5, "ENG-1"), row("Globex", 0.5, "ENG-2"), row("Internal", 2.0, "ENG-3"), row("Hooli", 1.0, "ENG-4")]
    out = hours.answered(rows, {"Globex": 4, "Hooli": 0, "Initech & Co": 1.5})
    assert [(r["client"], r["ticket"], r["hours"], r["confirmed"]) for r in out] == [
        ("Globex", "ENG-1", 3.0, True), ("Globex", "ENG-2", 1.0, True), ("Internal", "ENG-3", 2.0, False), ("Initech & Co", "", 1.5, True)]
    assert out[-1]["kind"] == "answer"
    assert hours.answered([], {"Globex": 0}) == []


def at_noon(day: str) -> datetime:
    """Noon in New York on ``day``, in UTC."""
    return datetime.fromisoformat(f"{day}T17:00:00+00:00")


def test_bring_up_to_date_stores_each_day_until_it_is_final(sessions):
    db, fake, settings = DB(load_settings().db_path), FakeLinear(), settings_for()
    fake.completed = [make_issue("ENG-9", "Send the file", client="Globex", completed="2026-12-18T15:00:00Z")]
    fake.numbered = [make_issue("ENG-7", "Fix the export")]
    file = sessions / "work-api" / "a.jsonl"
    file.parent.mkdir(parents=True)
    file.write_text("\n".join([typed("2026-12-17T15:00:00Z", branch="me/eng-7"), typed("2026-12-18T15:00:00Z", branch="me/eng-7"),
                               typed("2026-12-18T15:06:00Z", folder="/work/notes")]))
    first, last = date(2026, 12, 17), date(2026, 12, 20)

    hours.bring_up_to_date(db, settings, fake, first, last, now=at_noon("2026-12-18"))
    assert fake.numbered_asked == ("ENG", [7]) and fake.completed_since == "2026-12-17T05:00:00+00:00"
    rows = hours.stored(db, first, last)
    assert sorted(rows) == ["2026-12-17", "2026-12-18"]                 # no day after today
    assert [(r["ticket"] or r["folder"], r["client"], r["kind"], round(r["hours"], 2)) for r in rows["2026-12-18"]] == [
        ("/work/notes", "No ticket", "measured", 0.25), ("ENG-9", "Globex", "assumed", 0.25), ("ENG-7", "Internal", "measured", 0.1)]

    # The next day: the 17th is final and is not read again; the 18th is read once more, then it is final too.
    file.write_text("\n".join([typed("2026-12-18T15:00:00Z", branch="me/eng-7"), typed("2026-12-18T23:00:00Z", branch="me/eng-9")]))
    hours.bring_up_to_date(db, settings, fake, first, last, now=at_noon("2026-12-19"))
    assert fake.completed_since == "2026-12-18T05:00:00+00:00"
    rows = hours.stored(db, first, last)
    assert [(r["ticket"], r["hours"]) for r in rows["2026-12-17"]] == [("ENG-7", 0.25)]
    assert [(r["ticket"], r["kind"], r["hours"]) for r in rows["2026-12-18"]] == [("ENG-7", "measured", 0.25), ("ENG-9", "measured", 0.25)]
    assert rows["2026-12-19"] == []

    fake.completed_since = None
    hours.bring_up_to_date(db, settings, fake, first, date(2026, 12, 18), now=at_noon("2026-12-20"))
    assert fake.completed_since is None                                 # nothing to estimate: Linear is not read


# ---- the routes -----------------------------------------------------------------------------------------------

@pytest.fixture
def env(sessions):
    settings = settings_for()
    db = DB(settings.db_path)
    db.set_meta("client_labels", ["Initech & Co", "Globex"])
    fake = FakeLinear()
    fake.numbered = [make_issue("ENG-7", "Fix the export", client="Globex")]
    now = datetime.now(timezone.utc)
    (sessions / "work-api").mkdir(parents=True)
    (sessions / "work-api" / "a.jsonl").write_text("\n".join([typed(now.isoformat(), branch="me/eng-7"),
                                                              typed((now + timedelta(seconds=1)).isoformat(), folder="/work/notes")]))
    return TestClient(create_app(settings, db, linear_factory=lambda: fake)), db, fake, now.astimezone(stats.local_tz()).date().isoformat()


def test_hours_routes_are_off_until_you_turn_them_on(sessions):
    settings = load_settings()
    client = TestClient(create_app(settings, DB(settings.db_path), linear_factory=FakeLinear))
    assert client.get("/api/settings").json()["sides"]["hours"] is False
    for call in (client.get("/api/hours/day?day=2026-12-18"), client.get("/api/hours?start=2026-12-14&end=2026-12-20"),
                 client.put("/api/hours/day", json={"day": "2026-12-18", "hours": {}}),
                 client.put("/api/hours/folder", json={"folder": "/work/notes", "client": None})):
        assert call.status_code == 404
    assert client.put("/api/settings/sides", json={"hours": True}).json()["sides"]["hours"] is True
    assert load_settings().hours is True


def test_the_day_for_the_hours_step(env):
    client, db, fake, today = env
    db.set_meta("agendas", {today: [{"start": "10:00", "end": "10:30", "title": "Globex sync", "link": None, "external": True},
                                    {"start": "11:00", "end": "11:30", "title": "Standup", "link": None, "external": False}]})
    body = client.get(f"/api/hours/day?day={today}").json()
    assert [(r["ticket"] or r["folder"], r["client"]) for r in body["rows"]] == [("/work/notes", "No ticket"), ("ENG-7", "Globex")]
    assert [m["title"] for m in body["meetings"]] == ["Globex sync"]
    assert body["answers"] == {} and body["error"] is None

    assert client.put("/api/hours/day", json={"day": today, "hours": {"Globex": 2, "Internal": 1.5, "No ticket": 0}}).status_code == 200
    assert client.get(f"/api/hours/day?day={today}").json()["answers"] == {"Globex": 2, "Internal": 1.5, "No ticket": 0}
    assert client.put("/api/hours/day", json={"day": today, "hours": {"Globex": 3}}).json() == {"answers": {"Globex": 3}}
    assert db.hours_answers(today, today) == {today: {"Globex": 3}}      # the day's earlier answers are replaced

    tomorrow = (date.fromisoformat(today) + timedelta(days=1)).isoformat()
    for bad in ({"day": tomorrow, "hours": {"Globex": 1}}, {"day": today, "hours": {"Stark": 1}}, {"day": today, "hours": {"Globex": 25}},
                {"day": today, "hours": {"Globex": -1}}, {"day": "soon", "hours": {}}):
        assert client.put("/api/hours/day", json=bad).status_code == 422, bad


def test_the_report_applies_your_answers(env):
    client, db, fake, today = env
    start = (date.fromisoformat(today) - timedelta(days=6)).isoformat()
    client.put("/api/hours/day", json={"day": today, "hours": {"Globex": 2, "Initech & Co": 1}})
    body = client.get(f"/api/hours?start={start}&end={today}").json()
    assert [(r["day"], r["ticket"] or r["folder"] or r["kind"], r["client"], round(r["hours"], 2), r["confirmed"]) for r in body["rows"]] == [
        (today, "/work/notes", "No ticket", 0.25, False), (today, "ENG-7", "Globex", 2, True), (today, "answer", "Initech & Co", 1, True)]
    assert body["answered"] == [today] and body["error"] is None
    assert client.get(f"/api/hours?start={today}&end={start}").status_code == 422
    assert client.get(f"/api/hours?start=2026-01-01&end=2026-06-01").status_code == 422


def test_a_folder_gets_a_client(env):
    client, db, fake, today = env
    assert client.put("/api/hours/folder", json={"folder": "/work/notes", "client": "Globex"}).json() == {"folders": {"/work/notes": "Globex"}}
    rows = client.get(f"/api/hours/day?day={today}").json()["rows"]
    assert {(r["ticket"] or r["folder"], r["client"]) for r in rows} == {("/work/notes", "Globex"), ("ENG-7", "Globex")}
    assert client.put("/api/hours/folder", json={"folder": "/work/notes", "client": "Stark"}).status_code == 422
    assert client.put("/api/hours/folder", json={"folder": "/work/notes", "client": "Internal"}).status_code == 200
    assert client.put("/api/hours/folder", json={"folder": "/work/notes", "client": None}).json() == {"folders": {}}


def test_when_linear_cannot_be_read_the_stored_day_stays(env):
    client, db, fake, today = env
    assert len(client.get(f"/api/hours/day?day={today}").json()["rows"]) == 2

    def down(since_iso):
        raise LinearError("Linear is down")
    fake.my_completed_issues = down
    body = client.get(f"/api/hours/day?day={today}").json()
    assert body["error"] == "Linear is down" and len(body["rows"]) == 2
