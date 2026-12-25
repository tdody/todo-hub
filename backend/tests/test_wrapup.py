import asyncio
import json
import re
import stat
import sys
import textwrap
from datetime import date, datetime, timezone

import httpx
import pytest

from todohub import mcp_server, plan, stats, sweep, tools, wrapup
from todohub.config import Settings, load_settings
from todohub.db import DB
from todohub.linear import Linear, shape_issue
from conftest import FakeLinear, make_issue


@pytest.fixture
def db():
    d = DB(load_settings().db_path)
    d.set_meta("open_issue_identifiers", ["ENG-1", "ENG-2", "ENG-3", "ENG-4", "ENG-5"])
    return d


def test_report_wrapup_saves_day_and_week(db):
    r = tools.report_wrapup(
        db, 9, day="2026-11-06", summary="Globex items are out. Hooli slips.",
        items=[{"identifier": "eng-1", "action": "carry", "why": "Still first."},
               {"identifier": "ENG-2", "action": "move", "move_to": "2026-11-11", "why": "Waiting on data."},
               {"identifier": "ENG-3", "action": "ask", "message": "Hi Jordan, any news on the export?", "why": "Blocked."},
               {"identifier": "ENG-4", "action": "close", "why": "Riley confirmed she got the file in #hooli."},
               {"identifier": "ENG-1", "action": "close", "why": "dup"}],
        start_with={"identifier": "ENG-1", "why": "The review is Monday."},
        notes=["Shipped calibration diagnostics (ENG-5)", "", "Sent the mismatch table (ENG-9)"],
        checkin={"work": [{"mission": "Improve our scoring models", "items": ["Shipped calibration diagnostics (ENG-5)"]},
                          {"mission": "Other", "items": []}],
                 "next_week": ["Finish the re-binning (ENG-1)"], "review": ["Calibration doc: https://docs.google.com/x"],
                 "health": [{"mission": "Improve our scoring models", "status": "on_track", "why": "Diagnostics shipped."}]})
    assert r == {"status": "recorded", "items": 4, "work_groups": 1}
    w = db.get_meta("wrapups")["2026-11-06"]
    assert [i["action"] for i in w["items"]] == ["carry", "move", "ask", "close"]
    assert w["items"][1]["move_to"] == "2026-11-11" and w["items"][2]["message"].startswith("Hi Jordan")
    assert w["start_with"] == {"identifier": "ENG-1", "why": "The review is Monday."}
    assert w["notes"] == ["Shipped calibration diagnostics (ENG-5)", "Sent the mismatch table (ENG-9)"]
    c = db.get_meta("checkins")["2026-11-02"]                      # the week's Monday
    assert c["through"] == "2026-11-06" and c["work"][0]["items"] == ["Shipped calibration diagnostics (ENG-5)"]
    assert c["health"][0]["status"] == "on_track" and c["review"] == ["Calibration doc: https://docs.google.com/x"]

    bad = [dict(items=[{"identifier": "ENG-99", "action": "carry", "why": ""}]),
           dict(items=[{"identifier": "ENG-1", "action": "drop", "why": ""}]),
           dict(items=[{"identifier": "ENG-1", "action": "move", "move_to": "2026-11-06", "why": ""}]),
           dict(items=[{"identifier": "ENG-1", "action": "ask", "why": ""}]),
           dict(start_with={"identifier": "nope"}),
           dict(checkin="not-a-dict"),
           dict(checkin={"health": [{"mission": "X", "status": "great", "why": ""}]})]
    for kw in bad:
        with pytest.raises(tools.ToolError):
            tools.report_wrapup(db, 9, day="2026-11-06", summary="", **kw)
    with pytest.raises(tools.ToolError):
        tools.report_wrapup(db, None, day="2026-11-06", summary="")

    # Calling report_wrapup with checkin=None (weekly check-in off) leaves existing checkins untouched
    r_off = tools.report_wrapup(db, 10, day="2026-11-06", summary="Short day.", items=[], checkin=None)
    assert r_off == {"status": "recorded", "items": 0, "work_groups": 0}
    assert db.get_meta("checkins")["2026-11-02"]["work"][0]["items"] == ["Shipped calibration diagnostics (ENG-5)"]

    # On a fresh DB, checkin=None never creates a checkins entry
    db.set_meta("checkins", None)
    assert tools.report_wrapup(db, 11, day="2026-11-06", summary="Fresh day.", items=[], checkin=None)["work_groups"] == 0
    assert db.get_meta("checkins") is None


def test_mcp_report_wrapup_enforces_weekly_checkin_off(db, monkeypatch):
    monkeypatch.setenv("TODOHUB_RUN_ID", "7")
    monkeypatch.setattr(mcp_server, "_db", db)
    # Default settings have weekly_checkin=False: even if the model sends notes and Checkin() / drafted checkin, drop them
    res = mcp_server.report_wrapup(
        day="2026-11-06", summary="Quiet day.", items=[],
        notes=["Should be ignored (ENG-1)"],
        checkin=mcp_server.Checkin(work=[mcp_server.CheckinGroup(mission="Other", items=["Hallucinated (ENG-1)"])]),
    )
    assert res == {"status": "recorded", "items": 0, "work_groups": 0}
    assert db.get_meta("wrapups")["2026-11-06"]["notes"] == []
    assert db.get_meta("checkins") is None

    # Empty Checkin() is also dropped when weekly_checkin=False and preserves any saved check-in
    db.set_meta("checkins", {"2026-11-02": {"week": "2026-11-02", "work": [{"mission": "Keep", "items": ["Done (ENG-1)"]}]}})
    mcp_server.report_wrapup(day="2026-11-06", summary="Quiet.", items=[], checkin=mcp_server.Checkin())
    assert db.get_meta("checkins")["2026-11-02"]["work"][0]["mission"] == "Keep"


def test_report_wrapup_keeps_a_next_step_for_carry_and_move(db):
    tools.report_wrapup(db, 9, day="2026-11-06", summary="", items=[
        {"identifier": "ENG-1", "action": "carry", "why": "Still first.", "next": "  Rerun the export with the new bins  "},
        {"identifier": "ENG-2", "action": "move", "move_to": "2026-11-11", "why": "Waiting.", "next": "x" * 200},
        {"identifier": "ENG-3", "action": "ask", "message": "Any news?", "why": "Blocked.", "next": "Ping Jordan"},
        {"identifier": "ENG-4", "action": "carry", "why": "Later.", "next": None}])
    items = db.get_meta("wrapups")["2026-11-06"]["items"]
    assert items[0]["next"] == "Rerun the export with the new bins"
    assert items[1]["next"] == "x" * 160
    assert "next" not in items[2] and "next" not in items[3]


def test_wrapup_due(db):
    ny = stats.local_tz()
    assert wrapup.wrapup_due(db, datetime(2026, 11, 6, 16, 0, tzinfo=ny))
    assert not wrapup.wrapup_due(db, datetime(2026, 11, 6, 14, 0, tzinfo=ny))      # the 2 PM sweep
    assert not wrapup.wrapup_due(db, datetime(2026, 11, 7, 16, 0, tzinfo=ny))      # Saturday
    db.set_meta("wrapups", {"2026-11-06": {}})
    assert not wrapup.wrapup_due(db, datetime(2026, 11, 6, 16, 0, tzinfo=ny))      # already written
    assert Settings().previous_working_day(date(2026, 11, 9)) == date(2026, 11, 6)
    assert Settings().next_working_day(date(2026, 11, 6)) == date(2026, 11, 9)


def test_wrapup_due_follows_the_macs_time_zone(db, monkeypatch):
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    assert not wrapup.wrapup_due(db, datetime(2026, 11, 6, 20, 0, tzinfo=timezone.utc))  # noon in LA, 3 PM in New York
    assert wrapup.wrapup_due(db, datetime(2026, 11, 6, 23, 30, tzinfo=timezone.utc))     # 3:30 PM in LA


def _shaped(ident, title, due=None, client=None, project=None, stype="unstarted", state="Todo", completed=None):
    i = make_issue(ident, title, client=client, due=due)
    i["state"] = {"id": "s", "name": state, "type": stype}
    i["project"] = {"id": "p", "name": project} if project else None
    if completed:
        i["completedAt"] = completed
    return shape_issue(i, load_settings())


def test_section_lists_the_day_and_the_week():
    s = load_settings()
    today = date(2026, 11, 6)
    ctx = {
        "today": today, "next_day": date(2026, 11, 9), "week": date(2026, 11, 2),
        "plan": {"headline": "Clear Globex first.", "picks": [{"identifier": "ENG-1", "why": "Review at 2."}]},
        "why": {"ENG-1": "Review at 2."},
        "still_open": [_shaped("ENG-1", "Re-binning", due="2026-11-06", client="Globex", project="Improve our scoring models")],
        "done_today": [_shaped("ENG-5", "Calibration diagnostics", stype="completed", completed="2026-11-06T15:00:00Z")],
        "done_week": [_shaped("ENG-5", "Calibration diagnostics", stype="completed", completed="2026-11-06T15:00:00Z")],
        "upcoming": [_shaped("ENG-2", "Export pagination", due="2026-11-12")],
        "slips": {"id-ENG-1": {"count": 3}}, "waiting_state": s.waiting_state,
        "agenda_today": [{"start": "14:00", "end": "14:45", "title": "Globex review", "external": True}],
        "agenda_next": None, "initiative": "2027 Goals",
        "missions": [{"name": "Improve our scoring models", "mine": True, "status": "In Progress"},
                     {"name": "Pixel", "mine": False, "status": ""}],
        "notes": [("2026-11-04", ["Sent Riley the file (ENG-3)"])], "client_done": 1, "done": 3,
        "client_side": True, "dev_tools": True, "weekly_checkin": True,
    }
    text = wrapup.section(ctx, "Ada")
    assert "### Wrap up the day (Friday 2026-11-06)" in text
    assert "ENG-1 [client: Globex; project: Improve our scoring models] Re-binning | due today | Todo" in text
    assert "due date pushed 3×" in text and "this morning's reason: Review at 2." in text
    assert "Monday's meetings:\n  (not read yet)" in text and "14:00–14:45 Globex review (external)" in text
    assert "Wed: Sent Riley the file (ENG-3)" in text and "ENG-5 [internal] Calibration diagnostics (closed Fri)" in text
    assert "(Ada leads it: give its health)" in text and "  - Pixel\n" in text + "\n"
    assert "last working day of the week" in text and "`checkin`" in text and "`close`" in text
    assert "also give `next`: the first concrete step" in text
    assert "no pull request numbers or links" in text and "Never a pull request" in text
    assert "**Shipped work**" in text and "**Client outcomes**" in text and "**Internal outcomes**" in text
    assert "This week so far: 1 of the 3 issues" in text

    # Client off, Dev tools on: no client outcomes, keeps shipped work
    dev_only = wrapup.section({**ctx, "client_side": False, "dev_tools": True}, "Ada")
    assert "**Client outcomes**" not in dev_only and "This week so far" not in dev_only and "**Shipped work**" in dev_only

    # Dev tools off, Client on (e.g. account manager): client + key outcomes, no code/PR jargon
    am = wrapup.section({**ctx, "client_side": True, "dev_tools": False}, "Ada")
    assert "**Client outcomes**" in am and "**Key outcomes**" in am and "**Shipped work**" not in am
    assert "no pull request numbers" not in am and "Never a pull request" not in am

    # Dev tools off, Client off (e.g. executive/ops): key outcomes only, no code/client framing
    cxo = wrapup.section({**ctx, "client_side": False, "dev_tools": False}, "Ada")
    assert "**Key outcomes**" in cxo and "**Shipped work**" not in cxo and "**Client outcomes**" not in cxo

    # Weekly check-in off: omits checkin spec and weekly-only data blocks
    no_ck = wrapup.section({**ctx, "weekly_checkin": False}, "Ada")
    assert "Weekly check-in is off: omit `notes` and `checkin`" in no_ck
    assert "Closed this week:" not in no_ck and "Notes from earlier wrap-ups" not in no_ck and "2027 Goals" not in no_ck

    # Missing initiative projects vs blank initiative
    off = wrapup.section({**ctx, "today": date(2026, 11, 5), "next_day": date(2026, 11, 16)}, "Ada")     # Fri to Fri off
    assert "last working day of the week" in off and "how Monday, November 16 starts" in off
    text_missing = wrapup.section({**ctx, "missions": [], "today": date(2026, 11, 5), "next_day": date(2026, 11, 6)}, "Ada")
    assert "couldn't be read from Linear" in text_missing and "the week so far" in text_missing
    text_blank = wrapup.section({**ctx, "missions": [], "initiative": ""}, "Ada")
    assert "No initiative is selected." in text_blank and "couldn't be read" not in text_blank
    assert not re.search(r"(^|[.!?] )the user", wrapup.section(ctx, sweep.UNNAMED), re.M)          # no name saved yet


def test_gather_skips_initiatives_when_weekly_checkin_is_off(db, monkeypatch):
    fake = FakeLinear()
    monkeypatch.setattr(wrapup, "Linear", lambda key: fake)
    db.set_meta("wrapups", {"2026-11-04": {"notes": ["Earlier note (ENG-1)"]}})
    s = load_settings()
    s.weekly_checkin = False
    s.client_side = False
    s.dev_tools = False
    s.missions_initiative = "init-1"
    ctx = wrapup.gather(s, db, datetime(2026, 11, 6, 16, 0, tzinfo=stats.local_tz()))
    assert ctx["weekly_checkin"] is False and ctx["dev_tools"] is False
    assert ctx["missions"] == [] and ctx["upcoming"] == [] and ctx["notes"] == [] and ctx["done_week"] == []
    # When both weekly_checkin and client_side are off, only today's completed issues are queried
    assert fake.completed_since.startswith("2026-11-06")
    assert not getattr(fake, "initiative_asked", [])

    # When weekly_checkin is on but missions_initiative is blank, skip Linear initiative lookup
    s.weekly_checkin = True
    s.missions_initiative = ""
    ctx_blank = wrapup.gather(s, db, datetime(2026, 11, 6, 16, 0, tzinfo=stats.local_tz()))
    assert ctx_blank["weekly_checkin"] is True and ctx_blank["missions"] == [] and ctx_blank["notes"] == [("2026-11-04", ["Earlier note (ENG-1)"])]
    assert not getattr(fake, "initiative_asked", [])

    # When configured by initiative ID, gather resolves its human-readable name for the prompt
    s.missions_initiative = "init-1"
    fake.missions = [{"name": "Improve our scoring models", "mine": True, "status": "In Progress"}]
    ctx_on = wrapup.gather(s, db, datetime(2026, 11, 6, 16, 0, tzinfo=stats.local_tz()))
    assert ctx_on["weekly_checkin"] is True and ctx_on["missions"] == fake.missions
    assert ctx_on["initiative"] == "2027 Goals"
    assert fake.initiative_asked == ["init-1"]


def test_linear_initiatives_lists_active_and_planned():
    pages = [
        {"nodes": [
            {"id": "i-done", "name": "Old Goals", "status": "completed"},
            {"id": "i-null", "name": "No Status", "status": None},
            {"id": "i-blank", "name": "", "status": "Active"},
            {"id": "i-act2", "name": "Zeta", "status": "Active"},
        ], "pageInfo": {"hasNextPage": True, "endCursor": "c1"}},
        {"nodes": [
            {"id": "i-plan", "name": "Alpha Plan", "status": "Planned"},
            {"id": "i-act1", "name": "Beta", "status": "active"},
        ], "pageInfo": {"hasNextPage": False, "endCursor": None}},
    ]
    seen_after = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        seen_after.append(body["variables"].get("after"))
        return httpx.Response(200, json={"data": {"initiatives": pages[len(seen_after) - 1]}})

    got = Linear("k", transport=httpx.MockTransport(handler)).initiatives()
    assert seen_after == [None, "c1"]
    assert got == [
        {"id": "i-act1", "name": "Beta", "status": "active"},
        {"id": "i-act2", "name": "Zeta", "status": "Active"},
        {"id": "i-plan", "name": "Alpha Plan", "status": "Planned"},
        {"id": "i-null", "name": "No Status", "status": ""},
    ]

    # Null initiatives connection (e.g. plan without Initiatives) returns [] instead of raising TypeError
    null_got = Linear("k", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"data": {"initiatives": None}}))).initiatives()
    assert null_got == []


def test_plan_sees_yesterdays_start_with(db, monkeypatch):
    monkeypatch.setattr(plan, "Linear", lambda key: FakeLinear())
    db.set_meta("wrapups", {"2026-11-06": {"start_with": {"identifier": "ENG-1", "why": "The review is Monday."}}})
    ctx = plan.gather(load_settings(), db, datetime(2026, 11, 9, 8, 0, tzinfo=stats.local_tz()))   # Monday
    assert ctx["start_with"]["identifier"] == "ENG-1"
    assert "suggested starting today with ENG-1: The review is Monday." in plan.section(ctx, "Ada", agenda_from_this_run=False)


def test_initiative_projects_falls_back_to_the_name():
    calls = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        calls.append(body["query"])
        if "initiative(id:" in body["query"]:
            return httpx.Response(200, json={"errors": [{"message": "Entity not found"}]})
        return httpx.Response(200, json={"data": {"initiatives": {"nodes": [
            {"name": "2027 Goals", "status": "Completed", "projects": {"nodes": [
                {"name": "Stale completed project", "lead": None, "status": {"type": "started", "name": "In Progress"}}]}},
            {"name": "2027 Goals", "status": "Active", "projects": {"nodes": [
                {"name": "Improve our scoring models", "lead": {"isMe": True}, "status": {"type": "started", "name": "In Progress"}},
                {"name": "Improve our scoring models", "lead": {"isMe": True}, "status": {"type": "started", "name": "In Progress"}},
                {"name": "Pixel", "lead": {"isMe": False}, "status": {"type": "started", "name": "In Progress"}},
                {"name": "Old one", "lead": None, "status": {"type": "canceled", "name": "Canceled"}}]}},
        ]}}})

    name, got = Linear("k", transport=httpx.MockTransport(handler)).initiative_with_projects("2027 Goals")
    assert name == "2027 Goals"
    assert got == [{"name": "Improve our scoring models", "mine": True, "status": "In Progress"},
                   {"name": "Pixel", "mine": False, "status": "In Progress"}]
    assert len(calls) == 2
    nothing = Linear("k", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"errors": [{"message": "no"}]}))).initiative_projects("2027 Goals")
    assert nothing == []


def test_mcp_tool_schema():
    names = {t.name: t for t in asyncio.run(mcp_server.server.list_tools())}
    schema = names["report_wrapup"].input_schema
    assert {"day", "summary", "items"} <= set(schema["required"])
    assert "checkin" in schema["properties"]


FAKE = textwrap.dedent("""\
    #!{python}
    import json, os, sys
    args = sys.argv[1:]
    cfg = json.load(open(args[args.index("--mcp-config") + 1]))
    env = cfg["mcpServers"]["todo-db"]["env"]
    os.environ.update(env)
    sys.path.insert(0, {src!r})
    from todohub import tools
    from todohub.db import DB
    from todohub.config import load_settings
    db = DB(load_settings().db_path)
    open(os.path.join(os.environ["TODOHUB_HOME"], "argv.json"), "w").write(json.dumps(args))
    if {save}:
        tools.report_wrapup(db, int(env["TODOHUB_RUN_ID"]), day={day!r}, summary="S",
                            items=[{{"identifier": "ENG-1", "action": "carry", "why": "Globex is waiting."}}],
                            checkin={{"work": [{{"mission": "Other", "items": ["Fixed copy (ENG-2)"]}}]}})
    print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "num_turns": 3,
                      "total_cost_usd": 0.03, "result": "1 item", "permission_denials": []}}))
""")


def _claude(tmp_path, monkeypatch, save=True):
    fake = tmp_path / "claude"
    src = str(__import__("pathlib").Path(sweep.__file__).parent.parent)
    fake.write_text(FAKE.format(python=sys.executable, src=src, save=save, day=datetime.now(stats.local_tz()).date().isoformat()))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    for mod in (sweep, plan, wrapup):
        monkeypatch.setattr(mod, "Linear", lambda key: FakeLinear())
    monkeypatch.setattr(sweep.stale, "stale_due", lambda db, *a, **kw: False)
    s = load_settings()
    s.claude_path = str(fake)
    return s


def test_run_wrapup(tmp_path, monkeypatch):
    s = _claude(tmp_path, monkeypatch)
    s.about_me = "a staff engineer"
    run = sweep.run_wrapup(s)
    assert run["status"] == "ok" and run["trigger"] == "wrapup", run
    db = DB(s.db_path)
    today = datetime.now(stats.local_tz()).date().isoformat()
    assert db.get_meta("wrapups")[today]["items"][0]["identifier"] == "ENG-1"
    assert db.latest_run("wrapup")["id"] == run["id"] and db.latest_run() is None
    argv = json.loads((s.home / "argv.json").read_text())
    prompt = argv[argv.index("-p") + 1]
    assert prompt.startswith("You are wrapping up the day for Ada Lovelace, a staff engineer, who asked")
    assert "### Wrap up the day" in prompt and "$" not in prompt
    assert "Weekly check-in is off: omit `notes` and `checkin`" in prompt
    assert "mcp__todo-db__report_wrapup" in argv[argv.index("--allowedTools") + 1].split(",")

    # Turning weekly_checkin on includes check-in instructions, initiative projects, and side-shaped rules
    s.weekly_checkin = True
    s.dev_tools = False
    s.missions_initiative = "init-1"
    run_on = sweep.run_wrapup(s)
    assert run_on["status"] == "ok"
    prompt_on = (lambda a: a[a.index("-p") + 1])(json.loads((s.home / "argv.json").read_text()))
    assert "Weekly check-in is off" not in prompt_on
    assert "**Client outcomes**" in prompt_on and "**Key outcomes**" in prompt_on and "**Shipped work**" not in prompt_on


def test_run_wrapup_without_saving_is_an_error(tmp_path, monkeypatch):
    s = _claude(tmp_path, monkeypatch, save=False)
    run = sweep.run_wrapup(s)
    assert run["status"] == "error" and "without saving a wrap-up" in run["error"]


def test_afternoon_sweep_wraps_up(tmp_path, monkeypatch):
    s = _claude(tmp_path, monkeypatch)
    s.gh_path = "/nonexistent/gh"
    monkeypatch.setattr(plan, "plan_due", lambda db, **kw: False)
    monkeypatch.setattr(wrapup, "wrapup_due", lambda db, **kw: True)
    sweep.run_sweep(s, "schedule")
    prompt = (lambda a: a[a.index("-p") + 1])(json.loads((s.home / "argv.json").read_text()))
    assert "### Wrap up the day" in prompt
    monkeypatch.setattr(wrapup, "wrapup_due", lambda db, **kw: False)
    sweep.run_sweep(s, "schedule")
    prompt = (lambda a: a[a.index("-p") + 1])(json.loads((s.home / "argv.json").read_text()))
    assert "### Wrap up the day" not in prompt


@pytest.mark.parametrize("saved", [False, True])
def test_a_sweep_that_did_not_save_the_wrapup_writes_it_in_its_own_run(tmp_path, monkeypatch, saved):
    from todohub import note
    s = _claude(tmp_path, monkeypatch, save=saved)
    s.gh_path = "/nonexistent/gh"
    monkeypatch.setattr(plan, "plan_due", lambda db, **kw: False)
    monkeypatch.setattr(note, "note_due", lambda db, **kw: False)
    monkeypatch.setattr(wrapup, "wrapup_due", lambda db, **kw: True)
    sweep.run_sweep(s, "schedule")
    assert (DB(s.db_path).latest_run("wrapup") is None) == saved


def test_run_sweep_forwards_settings_to_due_windows(tmp_path, monkeypatch):
    from todohub import note
    s = _claude(tmp_path, monkeypatch)
    s.gh_path = "/nonexistent/gh"
    s.work_start, s.work_end, s.lunch_start, s.lunch_minutes = "07:00", "15:00", "11:30", 60
    seen: dict[str, object] = {}

    def rec(name, result):
        def fn(db, now=None, settings=None):
            seen[name] = settings
            return result
        return fn

    monkeypatch.setattr(plan, "plan_due", rec("plan", False))
    monkeypatch.setattr(note, "note_due", rec("note", False))
    monkeypatch.setattr(wrapup, "wrapup_due", rec("wrapup", True))
    sweep.run_sweep(s, "schedule")
    assert set(seen) == {"plan", "note", "wrapup"}
    for forwarded in seen.values():
        assert forwarded is not None
        assert (forwarded.work_start, forwarded.work_end, forwarded.lunch_start, forwarded.lunch_minutes) == (
            "07:00", "15:00", "11:30", 60,
        )
    prompt = (lambda a: a[a.index("-p") + 1])(json.loads((s.home / "argv.json").read_text()))
    assert "### Wrap up the day" in prompt
