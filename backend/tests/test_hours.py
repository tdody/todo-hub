import dataclasses
import json
import os
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from keyring.errors import KeyringError

from todohub import hours, stats
from todohub.api import create_app
from todohub.config import Settings, load_settings
from todohub.db import DB
from todohub.linear import LinearError, shape_issue
from conftest import FakeLinear, make_issue


def typed(at, text="go on", branch="main", folder="/work/api", session="s1", **more):
    """A line of a session file: a prompt you typed at ``at`` (UTC)."""
    return json.dumps({"type": "user", "timestamp": at, "gitBranch": branch, "cwd": folder, "sessionId": session,
                       "message": {"role": "user", "content": text}, **more})


def settings_for(**over):
    return dataclasses.replace(load_settings(), team_key="ENG", other_team_keys=["OPS"], hours=True, **over)


IDS = hours.issue_ids(Settings(team_key="ENG", other_team_keys=["OPS"], hours=True))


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
        # Malformed metadata or naive timestamps are skipped or sanitized safely.
        typed("2026-12-18T15:09:00", "naive timestamp"),
        typed("2026-12-18T15:10:00Z", "missing session", session=""),
        typed("2026-12-18T15:11:00Z", "non-str session", session=["s1"]),
        typed("2026-12-18T15:12:00Z", "missing folder", folder=""),
        typed("2026-12-18T15:13:00Z", "non-str folder", folder=123),
        typed("2026-12-18T15:14:00Z", "non-str branch ok", branch=123),
    ]
    found = hours.prompts(lines, IDS)
    assert [(p["at"].minute, p["named"], p["branch"]) for p in found] == [(0, "OPS-3", "main"), (1, None, "main"), (14, None, "")]
    assert found[0] | {"at": None} == {"at": None, "branch": "main", "folder": "/work/api", "session": "s1", "named": "OPS-3"}
    assert hours.issue_ids(dataclasses.replace(load_settings(), team_key="")) is None
    assert hours.prompts(lines, None)[0]["named"] is None


def test_issue_ids_bounds_and_underscores():
    assert [m.group(0).upper() for m in IDS.finditer("ENG-007 OPS-202612201530 beng-7 eng-7a")] == []
    assert IDS.search("me/eng-7_fix").group(0).upper() == "ENG-7"
    assert IDS.search("fix_eng-7").group(0).upper() == "ENG-7"
    assert IDS.search("eng-7_v2").group(0).upper() == "ENG-7"
    assert IDS.search("OPS-9999999").group(0).upper() == "OPS-9999999"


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
    assert [c["identifier"] for c in claimed] == ["ENG-7", "ENG-9", "ENG-9", "ENG-10", "ENG-10", None]

    # Empty sessions never leak ticket IDs across entries even if constructed directly.
    empty = [
        {"at": datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc), "branch": "", "folder": "/a", "session": "", "named": "ENG-7"},
        {"at": datetime(2026, 12, 18, 15, 5, tzinfo=timezone.utc), "branch": "", "folder": "/b", "session": "", "named": None},
    ]
    assert [c["identifier"] for c in hours.claims(empty, IDS)] == [None, None]


def shaped(identifier, title, client=None, completed=None, client_side=True):
    return shape_issue(make_issue(identifier, title, client=client, completed=completed), settings_for(client_side=client_side))


def test_day_rows():
    home = str(Path.home())
    day_claims = [{"identifier": "ENG-7", "folder": "/work/api", "hours": 0.5}, {"identifier": "ENG-7", "folder": "/work/web", "hours": 0.25},
                  {"identifier": "ENG-404", "folder": f"{home}/dev/notes", "hours": 0.1}, {"identifier": None, "folder": f"{home}/dev/notes", "hours": 0.2}]
    issues = {"ENG-7": shaped("ENG-7", "Fix the export", client="Globex"), "ENG-8": shaped("ENG-8", "Reply"),
              "ENG-5": shaped("ENG-5", "Old work")}
    rows = hours.day_rows(day_claims, [issues["ENG-7"], issues["ENG-8"], issues["ENG-5"]], issues, measured={"ENG-5"})
    assert rows == [
        {"identifier": "ENG-7", "folder": "", "title": "Fix the export", "client": "Globex", "project": None, "kind": "measured",
         "hours": 0.75, "prompts": 2},
        {"identifier": "", "folder": "~/dev/notes", "title": "", "client": "", "project": None, "kind": "measured",
         "hours": pytest.approx(0.3), "prompts": 2},                    # Linear does not know ENG-404
        {"identifier": "ENG-8", "folder": "", "title": "Reply", "client": "Internal", "project": None, "kind": "assumed",
         "hours": 0.25, "prompts": 0},                                  # closed with no measured time; ENG-5 had some
    ]
    # Raw client label is preserved in storage even when client_side is off; stored() projects at read time.
    off = shaped("ENG-7", "Fix the export", client="Globex", client_side=False)
    assert hours.day_rows(day_claims[:1], [], {"ENG-7": off}, set())[0]["client"] == "Globex"


def test_zero_hour_measured_claim_does_not_drop_closed_ticket():
    same_time = hours.claims([
        hours.prompts([typed("2026-12-18T15:00:00Z", branch="me/eng-7")], IDS)[0],
        hours.prompts([typed("2026-12-18T15:00:00Z", branch="me/eng-8", session="s2")], IDS)[0],
    ], IDS)
    issues = {"ENG-7": shaped("ENG-7", "Closed"), "ENG-8": shaped("ENG-8", "Active")}
    rows = hours.day_rows(same_time, [issues["ENG-7"]], issues, set())
    assert {(r["identifier"], r["kind"], r["hours"]) for r in rows} == {("ENG-8", "measured", 0.25), ("ENG-7", "assumed", 0.25)}


def test_answered():
    row = lambda client, h, identifier: {"identifier": identifier, "folder": "", "title": "", "client": client, "project": None,
                                         "kind": "measured", "hours": h, "prompts": 3}
    rows = [row("Globex", 1.5, "ENG-1"), row("Globex", 0.5, "ENG-2"), row("Internal", 2.0, "ENG-3"), row("Hooli", 1.0, "ENG-4")]
    out = hours.answered(rows, {"Globex": 4, "Hooli": 0, "Initech & Co": 1.5})
    assert [(r["client"], r["identifier"], r["hours"], r["confirmed"]) for r in out] == [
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
    assert [(r["identifier"] or r["folder"], r["client"], r["kind"], round(r["hours"], 2)) for r in rows["2026-12-18"]] == [
        ("/work/notes", "No ticket", "measured", 0.25), ("ENG-9", "Globex", "assumed", 0.25), ("ENG-7", "Internal", "measured", 0.1)]

    # client_side projects stored rows and mapped folders reversibly at read time.
    db.set_meta("work_folders", {"/work/notes": "Globex"})
    off_rows = hours.stored(db, first, last, client_side=False)
    assert {r["client"] for r in off_rows["2026-12-18"]} == {"Internal"}
    on_rows = hours.stored(db, first, last, client_side=True)
    assert {(r["identifier"] or r["folder"], r["client"]) for r in on_rows["2026-12-18"]} == {
        ("/work/notes", "Globex"), ("ENG-9", "Globex"), ("ENG-7", "Internal")}

    # The next day: the 17th is final and is not read again; the 18th is read once more, then it is final too.
    file.write_text("\n".join([typed("2026-12-18T15:00:00Z", branch="me/eng-7"), typed("2026-12-18T23:00:00Z", branch="me/eng-9")]))
    hours.bring_up_to_date(db, settings, fake, first, last, now=at_noon("2026-12-19"))
    assert fake.completed_since == "2026-12-18T05:00:00+00:00"
    rows = hours.stored(db, first, last)
    assert [(r["identifier"], r["hours"]) for r in rows["2026-12-17"]] == [("ENG-7", 0.25)]
    assert [(r["identifier"], r["kind"], r["hours"]) for r in rows["2026-12-18"]] == [("ENG-7", "measured", 0.25), ("ENG-9", "measured", 0.25)]
    assert rows["2026-12-19"] == []

    fake.completed_since = None
    hours.bring_up_to_date(db, settings, fake, first, date(2026, 12, 18), now=at_noon("2026-12-20"))
    assert fake.completed_since is None                                 # nothing to estimate: Linear is not read


def test_cross_day_measured_tickets_skip_assumed_default(sessions):
    db, fake, settings = DB(load_settings().db_path), FakeLinear(), settings_for()
    # Path 1: within a single multi-day call, ENG-10 is measured on Dec 17 and closed on Dec 18.
    fake.completed = [make_issue("ENG-10", "In-batch", completed="2026-12-18T15:00:00Z")]
    file = sessions / "work-api" / "a.jsonl"
    file.parent.mkdir(parents=True)
    file.write_text("\n".join([
        typed("2026-12-17T15:00:00Z", branch="me/eng-10"),
        typed("2026-12-17T16:00:00Z", branch="me/eng-11"),
    ]))
    fake.numbered = [make_issue("ENG-11", "Stored-day")]
    hours.bring_up_to_date(db, settings, fake, date(2026, 12, 17), date(2026, 12, 18), now=at_noon("2026-12-18"))
    rows = hours.stored(db, date(2026, 12, 17), date(2026, 12, 18))
    assert {(r["identifier"], r["kind"]) for r in rows["2026-12-17"]} == {("ENG-10", "measured"), ("ENG-11", "measured")}
    assert rows["2026-12-18"] == []

    # Path 2: in a later call, ENG-11 (measured on stored Dec 17) and unmeasured ENG-13 close on Dec 19.
    fake.completed = [
        make_issue("ENG-11", "Stored-day", completed="2026-12-19T15:00:00Z"),
        make_issue("ENG-13", "Unmeasured", completed="2026-12-19T16:00:00Z"),
    ]
    hours.bring_up_to_date(db, settings, fake, date(2026, 12, 19), date(2026, 12, 19), now=at_noon("2026-12-19"))
    assert db.measured_identifiers() == {"ENG-10", "ENG-11"}
    rows19 = hours.stored(db, date(2026, 12, 19), date(2026, 12, 19))["2026-12-19"]
    assert [(r["identifier"], r["kind"], r["hours"]) for r in rows19] == [("ENG-13", "assumed", 0.25)]


def test_local_timezone_boundaries_across_utc_midnight(sessions):
    db, fake, settings = DB(load_settings().db_path), FakeLinear(), settings_for()
    # In America/New_York (UTC-5 in Dec): 02:00Z is Dec 18 21:00, 03:00Z is Dec 18 22:00.
    fake.completed = [make_issue("ENG-20", "Evening close", completed="2026-12-19T03:00:00Z")]
    fake.numbered = [make_issue("ENG-21", "Evening prompt")]
    file = sessions / "work-api" / "a.jsonl"
    file.parent.mkdir(parents=True)
    file.write_text(typed("2026-12-19T02:00:00Z", branch="me/eng-21"))

    # At 04:00Z (Dec 18 23:00 EST), today is still Dec 18 — Dec 19 is future and not stamped yet.
    hours.bring_up_to_date(db, settings, fake, date(2026, 12, 18), date(2026, 12, 19),
                           now=datetime.fromisoformat("2026-12-19T04:00:00+00:00"))
    rows = hours.stored(db, date(2026, 12, 18), date(2026, 12, 19))
    assert sorted(rows) == ["2026-12-18"]
    assert {(r["identifier"], r["kind"]) for r in rows["2026-12-18"]} == {("ENG-21", "measured"), ("ENG-20", "assumed")}
    assert "2026-12-19" not in db.work_days("2026-12-18", "2026-12-19")

    # At 06:00Z (Dec 19 01:00 EST), Dec 18 was stamped on Dec 18 so it is re-estimated once more.
    file.write_text("\n".join([typed("2026-12-19T02:00:00Z", branch="me/eng-21"), typed("2026-12-19T04:30:00Z", branch="me/eng-20")]))
    hours.bring_up_to_date(db, settings, fake, date(2026, 12, 18), date(2026, 12, 18),
                           now=datetime.fromisoformat("2026-12-19T06:00:00+00:00"))
    rows18 = hours.stored(db, date(2026, 12, 18), date(2026, 12, 18))["2026-12-18"]
    assert {(r["identifier"], r["kind"]) for r in rows18} == {("ENG-21", "measured"), ("ENG-20", "measured")}


def test_mtime_pruning_and_cross_day_session_carry_over(sessions):
    db, fake, settings = DB(load_settings().db_path), FakeLinear(), settings_for()
    fake.numbered = [make_issue("ENG-7", "Carry"), make_issue("ENG-99", "Stale")]
    folder = sessions / "work-api"
    folder.mkdir(parents=True)
    stale = folder / "old.jsonl"
    stale.write_text(typed("2026-12-18T15:00:00Z", branch="me/eng-99"))
    old_ts = (stats.midnight(date(2026, 12, 18)) - timedelta(hours=1)).timestamp()
    os.utime(stale, (old_ts, old_ts))

    carry = folder / "carry.jsonl"
    carry.write_text("\n".join([
        typed("2026-12-17T15:00:00Z", "working on ENG-7", branch="main", session="s-carry"),
        typed("2026-12-18T15:00:00Z", "follow up", branch="main", session="s-carry"),
    ]))
    hours.bring_up_to_date(db, settings, fake, date(2026, 12, 18), date(2026, 12, 18), now=at_noon("2026-12-18"))
    rows = hours.stored(db, date(2026, 12, 18), date(2026, 12, 18))["2026-12-18"]
    assert [r["identifier"] for r in rows] == ["ENG-7"]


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
    assert [(r["identifier"] or r["folder"], r["client"]) for r in body["rows"]] == [("/work/notes", "No ticket"), ("ENG-7", "Globex")]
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
    today_d = date.fromisoformat(today)
    day_est = (today_d - timedelta(days=2)).isoformat()
    day_ans = (today_d - timedelta(days=1)).isoformat()
    # Finalized past days: one unanswered estimate day, one answer-only day (no prompts/closed tickets).
    db.set_work_day(day_est, [{"identifier": "ENG-3", "folder": "", "title": "Older", "client": "Globex", "project": None,
                               "kind": "measured", "hours": 1.0, "prompts": 4}], f"{today}T12:00:00+00:00")
    db.set_work_day(day_ans, [], f"{today}T12:00:00+00:00")
    assert client.put("/api/hours/day", json={"day": day_ans, "hours": {"Globex": 1.5}}).status_code == 200
    assert client.put("/api/hours/day", json={"day": today, "hours": {"Globex": 2, "Initech & Co": 1}}).status_code == 200

    start = (today_d - timedelta(days=6)).isoformat()
    body = client.get(f"/api/hours?start={start}&end={today}").json()
    assert [(r["day"], r["identifier"] or r["folder"] or r["kind"], r["client"], round(r["hours"], 2), r["confirmed"]) for r in body["rows"]] == [
        (day_est, "ENG-3", "Globex", 1.0, False),
        (day_ans, "answer", "Globex", 1.5, True),
        (today, "/work/notes", "No ticket", 0.25, False),
        (today, "ENG-7", "Globex", 2, True),
        (today, "answer", "Initech & Co", 1, True),
    ]
    assert body["answered"] == [day_ans, today] and body["error"] is None
    assert client.get(f"/api/hours?start={today}&end={start}").status_code == 422
    # 100 inclusive days (start + 99) is allowed; 101 inclusive days (start + 100) is rejected.
    assert client.get("/api/hours?start=2026-01-01&end=2026-04-10").status_code == 200
    assert client.get("/api/hours?start=2026-01-01&end=2026-04-11").status_code == 422


def test_a_folder_gets_a_client(env):
    client, db, fake, today = env
    # Store rows first so retroactive remapping of persisted work_hours is verified.
    before = client.get(f"/api/hours/day?day={today}").json()["rows"]
    assert {(r["identifier"] or r["folder"], r["client"]) for r in before} == {("/work/notes", "No ticket"), ("ENG-7", "Globex")}

    assert client.put("/api/hours/folder", json={"folder": "/work/notes", "client": "Globex"}).json() == {"folders": {"/work/notes": "Globex"}}
    rows = client.get(f"/api/hours/day?day={today}").json()["rows"]
    assert {(r["identifier"] or r["folder"], r["client"]) for r in rows} == {("/work/notes", "Globex"), ("ENG-7", "Globex")}

    assert client.put("/api/hours/folder", json={"folder": "/work/notes", "client": "Stark"}).status_code == 422
    assert client.put("/api/hours/folder", json={"folder": "/work/notes", "client": "Internal"}).status_code == 200
    rows = client.get(f"/api/hours/day?day={today}").json()["rows"]
    assert {(r["identifier"] or r["folder"], r["client"]) for r in rows} == {("/work/notes", "Internal"), ("ENG-7", "Globex")}

    assert client.put("/api/hours/folder", json={"folder": "/work/notes", "client": None}).json() == {"folders": {}}
    rows = client.get(f"/api/hours/day?day={today}").json()["rows"]
    assert {(r["identifier"] or r["folder"], r["client"]) for r in rows} == {("/work/notes", "No ticket"), ("ENG-7", "Globex")}

    # A choice for a folder covers the folders in it; the nearest choice wins. The report returns the choices.
    client.put("/api/hours/folder", json={"folder": "/work", "client": "Globex"})
    report = client.get(f"/api/hours?start={today}&end={today}").json()
    assert report["folders"] == {"/work": "Globex"}
    assert {(r["identifier"] or r["folder"], r["client"]) for r in report["rows"]} == {("/work/notes", "Globex"), ("ENG-7", "Globex")}
    client.put("/api/hours/folder", json={"folder": "/work/notes", "client": "Internal"})
    rows = client.get(f"/api/hours/day?day={today}").json()["rows"]
    assert {(r["identifier"] or r["folder"], r["client"]) for r in rows} == {("/work/notes", "Internal"), ("ENG-7", "Globex")}
    for folder in ("/work", "/work/notes"):
        client.put("/api/hours/folder", json={"folder": folder, "client": None})

    # Home-directory paths are normalized with tilde() to match stored work_hours.folder values.
    home_folder = f"{Path.home()}/dev/notes"
    assert client.put("/api/hours/folder", json={"folder": home_folder, "client": "Globex"}).json() == {"folders": {"~/dev/notes": "Globex"}}
    assert client.put("/api/hours/folder", json={"folder": home_folder, "client": None}).json() == {"folders": {}}


def test_require_clients_refreshes_cache_and_allows_renamed_day_clients(env):
    client, db, fake, today = env
    # Stale cache refresh: Hooli is in Linear but not yet in cached client_labels.
    fake.client_labels = [*fake.client_labels, {"id": "l-hooli", "name": "Hooli"}]
    assert client.put("/api/hours/day", json={"day": today, "hours": {"Hooli": 1.0}}).status_code == 200
    assert "Hooli" in db.get_meta("client_labels", [])

    # Renamed/deleted client already on a stored day can still be saved even while Linear is offline.
    past = (date.fromisoformat(today) - timedelta(days=3)).isoformat()
    db.set_work_day(past, [{"identifier": "ENG-5", "folder": "", "title": "Old client", "client": "RenamedCo", "project": None,
                            "kind": "measured", "hours": 2.0, "prompts": 5}], f"{today}T12:00:00+00:00")
    fake.team_meta = lambda *a, **k: (_ for _ in ()).throw(LinearError("offline"))
    assert client.put("/api/hours/day", json={"day": past, "hours": {"RenamedCo": 2.5}}).status_code == 200
    assert client.put("/api/hours/day", json={"day": past, "hours": {"UnknownCo": 1.0}}).status_code == 502


def test_when_linear_or_sessions_fail_stored_data_stays(env, sessions):
    client, db, fake, today = env
    assert len(client.get(f"/api/hours/day?day={today}").json()["rows"]) == 2

    def down(since_iso):
        raise LinearError("Linear is down")
    fake.my_completed_issues = down
    body = client.get(f"/api/hours/day?day={today}").json()
    assert body["error"] == "Linear is down" and len(body["rows"]) == 2

    # Unreadable session file returns HTTP 200 with error and stored rows intact.
    session_file = sessions / "work-api" / "a.jsonl"
    session_file.chmod(0o000)
    try:
        res = client.get(f"/api/hours/day?day={today}")
        assert res.status_code == 200
        body = res.json()
        assert body["error"] and len(body["rows"]) == 2
    finally:
        session_file.chmod(0o644)

    # Unreadable session directory also surfaces an error instead of silently finalizing zero hours.
    sessions.chmod(0o000)
    try:
        res = client.get(f"/api/hours/day?day={today}")
        assert res.status_code == 200
        assert res.json()["error"]
    finally:
        sessions.chmod(0o755)


def test_finalized_days_skip_linear_and_keychain_errors_degrade(sessions):
    settings = settings_for()
    db = DB(settings.db_path)
    past = "2026-12-10"
    db.set_work_day(past, [{"identifier": "ENG-1", "folder": "", "title": "Done", "client": "Internal", "project": None,
                            "kind": "measured", "hours": 1.0, "prompts": 2}], "2026-12-12T12:00:00+00:00")
    calls = 0

    def broken_factory():
        nonlocal calls
        calls += 1
        raise KeyringError("Keychain locked")

    client = TestClient(create_app(settings, db, linear_factory=broken_factory))
    # Finalized past day never touches linear_factory / Keychain.
    res = client.get(f"/api/hours/day?day={past}")
    assert res.status_code == 200 and res.json()["error"] is None and len(res.json()["rows"]) == 1 and calls == 0

    # Unfinalized day degrades to HTTP 200 with error when Keychain fails or Linear key is missing.
    today = datetime.now(stats.local_tz()).date().isoformat()
    res = client.get(f"/api/hours/day?day={today}")
    assert res.status_code == 200 and "Keychain locked" in res.json()["error"] and calls == 1


def test_concurrent_hours_requests_estimate_once(sessions):
    settings = settings_for()
    db = DB(settings.db_path)
    started = threading.Event()
    release = threading.Event()
    calls = 0

    class SlowLinear(FakeLinear):
        def my_completed_issues(self, since_iso):
            nonlocal calls
            calls += 1
            started.set()
            release.wait(timeout=5)
            return []

    client = TestClient(create_app(settings, db, linear_factory=SlowLinear))
    past = "2026-12-10"
    results = []
    t1 = threading.Thread(target=lambda: results.append(client.get(f"/api/hours/day?day={past}").status_code))
    t2 = threading.Thread(target=lambda: results.append(client.get(f"/api/hours/day?day={past}").status_code))
    t1.start()
    assert started.wait(timeout=5)
    t2.start()
    release.set()
    t1.join(timeout=5)
    t2.join(timeout=5)
    assert results == [200, 200] and calls == 1
