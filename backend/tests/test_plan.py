import json
import re
import stat
import sys
import textwrap
from datetime import date, datetime, timezone

import pytest

from todohub import plan, stats, sweep, tools
from todohub.config import load_settings
from todohub.db import DB
from conftest import FakeLinear, make_issue


@pytest.fixture
def db():
    d = DB(load_settings().db_path)
    d.set_meta("open_issue_identifiers", ["ENG-1", "ENG-2", "ENG-3", "ENG-4"])
    return d


def test_report_plan_saves_and_checks(db):
    r = tools.report_plan(db, 7, day="2026-11-05", headline="About 5 h free.", recap="Closed 2.", summary="Grades first.",
                          picks=[{"identifier": "eng-1", "why": "The 2:00 review needs it.", "minutes": 120},
                                 {"identifier": "ENG-2", "why": "Jordan asked.", "minutes": 1000},
                                 {"identifier": "ENG-1", "why": "dup", "minutes": 5}],
                          set_aside=[{"identifier": "ENG-3", "action": "move", "move_to": "2026-11-09", "why": "Blocked."},
                                     {"identifier": "ENG-4", "action": "ask", "message": "Hi Morgan, is this yours?", "why": "x"},
                                     {"identifier": "ENG-2", "action": "clear_date", "why": "already a pick"}])
    assert r == {"status": "recorded", "picks": 2, "set_aside": 2}
    p = db.get_meta("plans")["2026-11-05"]
    assert [x["identifier"] for x in p["picks"]] == ["ENG-1", "ENG-2"]
    assert p["picks"][1]["minutes"] == 480                        # clamped
    assert p["set_aside"][0]["move_to"] == "2026-11-09" and p["set_aside"][1]["message"].startswith("Hi Morgan")
    assert p["summary"] == "Grades first." and p["recap"] == "Closed 2." and p["run_id"] == 7

    bad = [dict(picks=[]), dict(picks=[{"identifier": "ENG-99", "why": "", "minutes": 5}]),
           dict(picks=[{"identifier": "rm -rf", "why": "", "minutes": 5}]),
           dict(picks=[{"identifier": "ENG-1", "why": "", "minutes": 5}],
                set_aside=[{"identifier": "ENG-3", "action": "move", "move_to": "2026-11-05"}]),
           dict(picks=[{"identifier": "ENG-1", "why": "", "minutes": 5}],
                set_aside=[{"identifier": "ENG-3", "action": "ask"}]),
           dict(picks=[{"identifier": "ENG-1", "why": "", "minutes": 5}],
                set_aside=[{"identifier": "ENG-3", "action": "close"}])]
    for kw in bad:
        with pytest.raises(tools.ToolError):
            tools.report_plan(db, 7, day="2026-11-05", headline="", recap="", summary="", **kw)
    with pytest.raises(tools.ToolError):
        tools.report_plan(db, None, day="2026-11-05", headline="", recap="", summary="",
                          picks=[{"identifier": "ENG-1", "why": "", "minutes": 5}])


def test_refs_to_unknown_issues_become_their_label():
    db = DB(load_settings().db_path)
    db.set_meta("open_issue_identifiers", ["ENG-1", "ENG-2"])
    text = ("Finish [the Globex grades](eng-1) before the review. [Hooli export](ENG-99) slipped; "
            "nudge Sam on [the deck](https://example.com/x). [Initech & Co data](ENG-2) is next.")
    clean = ("Finish [the Globex grades](ENG-1) before the review. Hooli export slipped; "
             "nudge Sam on the deck. [Initech & Co data](ENG-2) is next.")
    assert tools.clean_refs(text, {"ENG-1", "ENG-2"}) == clean
    assert tools.clean_refs("[x](ENG-7) and [y](not an id)", set()) == "[x](ENG-7) and y"   # no list: well-formed ones stay

    tools.report_plan(db, 7, day="2026-11-05", headline="H", recap=text, summary=text,
                      picks=[{"identifier": "ENG-1", "why": "", "minutes": 30}])
    saved = db.get_meta("plans")["2026-11-05"]
    assert saved["recap"] == clean and saved["summary"] == clean
    tools.report_wrapup(db, 7, day="2026-11-05", summary=text)
    assert db.get_meta("wrapups")["2026-11-05"]["summary"] == clean


def test_plan_recap_reads_the_last_working_day(monkeypatch):
    db = DB(load_settings().db_path)
    fake = FakeLinear()
    fake.completed = [make_issue("ENG-5", "Send Globex the scores", client="Globex", state="Done",
                                 completed="2026-11-06T20:00:00Z"),                 # Friday afternoon
                      make_issue("ENG-6", "Fix the export", state="Done", completed="2026-11-05T20:00:00Z"),   # Thursday
                      make_issue("ENG-7", "Review the Hooli deck", state="Done", completed="2026-11-09T13:30:00Z")]  # Monday
    monkeypatch.setattr(plan, "Linear", lambda key: fake)
    db.set_meta("wrapups", {"2026-11-06": {"summary": "[The Globex scores](ENG-5) went out. Sam hasn't answered."}})
    db.set_today("2026-11-09", ["id-ENG-2", "id-ENG-404"])                         # carried; the second one is closed

    ctx = plan.gather(load_settings(), db, datetime(2026, 11, 9, 8, 0, tzinfo=stats.local_tz()))   # Monday
    assert fake.completed_since == "2026-11-06T05:00:00+00:00"                     # from Friday, not Monday
    assert ctx["prev_day"] == date(2026, 11, 6) and [i["identifier"] for i in ctx["done_prev"]] == ["ENG-5"]
    assert ctx["done"] == 1                                                        # the week's balance starts Monday
    assert [i["identifier"] for i in ctx["on_today"]] == ["ENG-2"]
    text = plan.section(ctx, "Ada", agenda_from_this_run=False)
    assert "Friday's wrap-up said: \"[The Globex scores](ENG-5) went out. Sam hasn't answered.\"" in text
    assert "Closed Friday:\n  - ENG-5 [client: Globex] Send Globex the scores" in text
    assert "carried over from Friday):\n  - ENG-2 [internal] Fix outcome report copy" in text
    assert "on Friday: how many issues Ada closed" in text

    ctx = plan.gather(load_settings(), db, datetime(2026, 11, 11, 8, 0, tzinfo=stats.local_tz()))  # Wednesday
    assert fake.completed_since == "2026-11-09T05:00:00+00:00"                     # the week's start
    assert ctx["prev_day"] == date(2026, 11, 10) and ctx["done_prev"] == []
    assert "No wrap-up was saved for Tuesday." in plan.section(ctx, "Ada", agenda_from_this_run=False)


def test_free_minutes():
    agenda = [{"start": "09:30", "end": "10:00"}, {"start": "14:00", "end": "14:45"},
              {"start": "14:30", "end": "15:00"}, {"start": "07:00", "end": "08:45"}, {"start": "16:00", "end": None}]
    # 8:30–18:00 = 570 min; busy 8:30–8:45 (15), 9:30–10 (30), 14:00–15:00 (60), 16:00–16:30 (30); lunch 60
    assert plan.free_minutes(agenda) == 570 - 135 - 60
    assert plan.free_minutes([]) == 510 and plan.free_minutes(None) is None
    # A meeting during lunch does not double-subtract lunch.
    assert plan.free_minutes([{"start": "12:00", "end": "12:30"}]) == 510
    assert plan.free_minutes([{"start": "11:30", "end": "12:30"}]) == 480
    # Custom working hours and lunch (7:00–15:00 = 480 min, 30 min lunch at 11:30).
    assert plan.free_minutes([], start="07:00", end="15:00", lunch_start="11:30", lunch_minutes=30) == 450
    assert plan.free_minutes([], start="07:00", end="15:00", lunch_start="12:00", lunch_minutes=0) == 480


def test_due_windows_follow_early_workday(db):
    from todohub import note, wrapup
    ny = stats.local_tz()
    s = load_settings()
    s.work_start, s.work_end, s.lunch_start, s.lunch_minutes = "07:00", "15:00", "11:30", 60
    # Plan: 5..10, note: 11..13, wrap-up: >= 13.
    assert plan.plan_due(db, datetime(2026, 11, 5, 5, 30, tzinfo=ny), settings=s)
    assert plan.plan_due(db, datetime(2026, 11, 5, 7, 0, tzinfo=ny), settings=s)
    assert not plan.plan_due(db, datetime(2026, 11, 5, 10, 0, tzinfo=ny), settings=s)
    assert note.note_due(db, datetime(2026, 11, 5, 11, 0, tzinfo=ny), settings=s)
    assert not note.note_due(db, datetime(2026, 11, 5, 13, 0, tzinfo=ny), settings=s)
    assert wrapup.wrapup_due(db, datetime(2026, 11, 5, 13, 0, tzinfo=ny), settings=s)
    assert wrapup.wrapup_due(db, datetime(2026, 11, 5, 14, 0, tzinfo=ny), settings=s)
    assert not wrapup.wrapup_due(db, datetime(2026, 11, 5, 12, 0, tzinfo=ny), settings=s)


def test_plan_section_uses_configured_workday_and_estimate(monkeypatch):
    db = DB(load_settings().db_path)
    fake = FakeLinear()
    fake.completed = []
    fake.issues[0]["dueDate"] = "2026-11-05"
    fake.issues[0]["estimate"] = 3
    monkeypatch.setattr(plan, "Linear", lambda key: fake)
    db.set_meta("agendas", {"2026-11-05": [{"start": "09:00", "end": "10:00", "title": "Standup"}]})
    s = load_settings()
    s.work_start, s.work_end, s.lunch_start, s.lunch_minutes = "07:00", "15:00", "11:30", 30
    ctx = plan.gather(s, db, datetime(2026, 11, 5, 7, 0, tzinfo=stats.local_tz()))
    assert ctx["free"] == 480 - 60 - 30
    text = plan.section(ctx, "Ada", agenda_from_this_run=False)
    assert "between 07:00 and 15:00, after meetings and 30 minutes for lunch at 11:30." in text
    assert "estimate 3" in text


def test_plan_due(db):
    ny = stats.local_tz()
    assert plan.plan_due(db, datetime(2026, 11, 5, 8, 0, tzinfo=ny))
    assert not plan.plan_due(db, datetime(2026, 11, 5, 11, 0, tzinfo=ny))      # too late
    assert not plan.plan_due(db, datetime(2026, 11, 7, 8, 0, tzinfo=ny))       # Saturday
    db.set_meta("plans", {"2026-11-05": {}})
    assert not plan.plan_due(db, datetime(2026, 11, 5, 8, 0, tzinfo=ny))       # already planned


def test_plan_due_follows_the_macs_time_zone(db, monkeypatch):
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    assert plan.plan_due(db, datetime(2026, 11, 5, 16, 0, tzinfo=timezone.utc))      # 8 AM in LA, 11 AM in New York
    assert not plan.plan_due(db, datetime(2026, 11, 5, 13, 0, tzinfo=timezone.utc))  # 5 AM in LA, 8 AM in New York


def test_milestones_pick_and_describe_issues():
    s = load_settings()
    today = date(2026, 11, 5)
    milestones = {"Globex": [
        {"id": "m1", "name": "Spec", "target_date": "2026-10-01", "progress": 100, "done": True, "next": False},
        {"id": "m2", "name": "Beta", "target_date": None, "progress": 40, "done": False, "next": True},
        {"id": "m3", "name": "Launch", "target_date": "2026-11-06", "progress": 0, "done": False, "next": False},
        {"id": "m4", "name": "Docs", "target_date": None, "progress": 0, "done": False, "next": False}]}

    def in_milestone(ident, milestone, due=None):
        from todohub.linear import shape_issue
        i = make_issue(ident, ident, due=due)
        i.update(project={"id": "p", "name": "Globex"}, projectMilestone={"id": "x", "name": milestone})
        return shape_issue(i, s)

    issues = [in_milestone("ENG-1", "Beta"), in_milestone("ENG-2", "Launch", due="2026-12-01"),
              in_milestone("ENG-3", "Spec"), in_milestone("ENG-4", "Docs")]
    picked = plan.candidates(issues, s.waiting_state, today, milestones)
    assert [i["identifier"] for i in picked] == ["ENG-2", "ENG-1"]     # Launch's target counts as ENG-2's due date
    assert plan.issue_bits(picked[0], today, s.waiting_state, 0, milestones)[:2] == [
        "due 2026-12-01 (in 26 days)", 'milestone "Launch", target 2026-11-06 (in 1 day)']
    assert plan.issue_bits(picked[1], today, s.waiting_state, 0, milestones)[1] == 'milestone "Beta" (the project\'s next)'
    assert plan.issue_bits(issues[2], today, s.waiting_state, 0, milestones)[1] == 'milestone "Spec"'

    # Past the cap, the issues kept only for their milestone are left out first.
    started = in_milestone("ENG-9", "Docs")
    started["state"] = {"id": "s", "name": "In Progress", "type": "started"}
    many = [in_milestone(f"ENG-{n}", "Launch") for n in range(10, 10 + plan.MAX_CANDIDATES)]
    picked = plan.candidates(many + [started], s.waiting_state, today, milestones)
    assert len(picked) == plan.MAX_CANDIDATES and picked[0]["identifier"] == "ENG-9"


def test_the_plan_names_the_parent_of_a_sub_issue():
    from todohub.linear import shape_issue
    sub = make_issue("ENG-2", "Write the tests", due="2026-11-05")
    sub["parent"] = {"id": "id-ENG-1", "identifier": "ENG-1", "title": "Ship the export"}
    s = load_settings()
    bits = plan.issue_bits(shape_issue(sub, s), date(2026, 11, 5), s.waiting_state)
    assert bits == ["due today", "sub-issue of ENG-1", "Todo"]
    assert "sub-issue" not in " ".join(plan.issue_bits(shape_issue(make_issue("ENG-1", "Ship the export"), s), date(2026, 11, 5), s.waiting_state))


def test_plan_gather_uses_the_cached_milestones(monkeypatch):
    db = DB(load_settings().db_path)
    fake = FakeLinear()
    fake.completed = []
    fake.issues[1].update(project={"id": "p-globex", "name": "Globex"}, projectMilestone={"id": "m-beta", "name": "Beta"})
    monkeypatch.setattr(plan, "Linear", lambda key: fake)
    db.set_meta("milestones", fake.milestones)
    ctx = plan.gather(load_settings(), db, datetime(2026, 11, 5, 8, 0, tzinfo=stats.local_tz()))
    assert "ENG-2" in [i["identifier"] for i in ctx["issues"]]
    assert 'milestone "Beta" (the project\'s next), target 2026-11-06' in plan.section(ctx, "Ada", False)


def test_candidates_and_section():
    s = load_settings()
    today = date(2026, 11, 5)

    def shaped(ident, title, due=None, priority=0, state="Todo", stype="unstarted", client=None):
        i = make_issue(ident, title, client=client, due=due, priority=priority)
        i["state"] = {"id": "s", "name": state, "type": stype}
        from todohub.linear import shape_issue
        return shape_issue(i, s)

    issues = [shaped("ENG-1", "Grades", due="2026-11-05", priority=2, client="Globex"),
              shaped("ENG-2", "Far away", due="2026-12-01"),
              shaped("ENG-3", "Started", stype="started", state="In Progress"),
              shaped("ENG-4", "Waiting on Jordan: export", due="2026-11-04", state=s.waiting_state),
              shaped("ENG-5", "Waiting on Bo: data", due="2026-11-20", state=s.waiting_state),
              shaped("ENG-6", "Late one", due="2026-11-01")]
    picked = plan.candidates(issues, s.waiting_state, today)
    assert [i["identifier"] for i in picked] == ["ENG-6", "ENG-4", "ENG-1", "ENG-3"]
    ctx = {"today": today, "issues": picked, "waiting_state": s.waiting_state,
           "slips": {"id-ENG-6": {"count": 3}}, "agenda": [{"start": "14:00", "end": "14:45", "title": "Globex review", "external": True}],
           "free": 300, "client_done": 0, "done": 4, "client_side": True, "target": 0.5, "prev_day": date(2026, 11, 4), "prev_wrapup_summary": None,
           "done_prev": [], "on_today": [], "to_estimate": []}
    text = plan.section(ctx, "Ada", agenda_from_this_run=False)
    assert "ENG-6 [internal] Late one | due 2026-11-01 (4 days late) | Todo | due date pushed 3×" in text
    assert "ENG-1 [client: Globex] Grades | due today | Todo | high" in text
    assert "a follow-up: waiting on someone" in text
    assert "14:00–14:45 Globex review (external)" in text and "About 300 minutes are free for Ada" in text
    assert "0 of the 4 issues closed this week were client work" in text
    assert "next milestone; the client/internal balance (target: 50% client); urgent" in text and "(client vs internal)" in text
    assert "next milestone; the client/internal balance; urgent" in plan.section({**ctx, "target": None}, "Ada", False)
    off = plan.section({**ctx, "client_side": False}, "Ada", False)
    assert "next milestone; urgent and high priority" in off and "balance" not in off and "client vs" not in off
    assert "`summary`" in text and "`set_aside`" in text and "`recap`" in text and "[short label](IDENTIFIER)" in text
    assert "No wrap-up was saved for Wednesday." in text and "Closed Wednesday:\n  (none)" in text
    assert not re.search(r"(^|[.!?] )the user", plan.section(ctx, sweep.UNNAMED, False), re.M)   # no name saved yet
    ctx["agenda"] = None
    assert "listed for `report_agenda` above" in plan.section(ctx, "Ada", agenda_from_this_run=True)
    assert not re.search(r"(^|[.!?] )the user", plan.section(ctx, sweep.UNNAMED, False), re.M)


FAKE_PLANNER = textwrap.dedent("""\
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
        tools.report_plan(db, int(env["TODOHUB_RUN_ID"]), day={day!r}, headline="H", recap="R", summary="S",
                          picks=[{{"identifier": "ENG-1", "why": "Globex is waiting.", "minutes": 60}}])
    print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "num_turns": 3,
                      "total_cost_usd": 0.03, "result": "1 pick", "permission_denials": []}}))
""")


def _planner(tmp_path, monkeypatch, save=True):
    fake = tmp_path / "claude"
    src = str(__import__("pathlib").Path(sweep.__file__).parent.parent)
    fake.write_text(FAKE_PLANNER.format(python=sys.executable, src=src, save=save,
                                        day=datetime.now(stats.local_tz()).date().isoformat()))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(sweep, "Linear", lambda key: FakeLinear())
    monkeypatch.setattr(plan, "Linear", lambda key: FakeLinear())
    monkeypatch.setattr(sweep.stale, "stale_due", lambda db, *a, **kw: False)
    s = load_settings()
    s.claude_path = str(fake)
    return s


def test_run_plan(tmp_path, monkeypatch):
    s = _planner(tmp_path, monkeypatch)
    s.about_me = "a staff engineer"
    run = sweep.run_plan(s)
    assert run["status"] == "ok" and run["trigger"] == "plan", run
    db = DB(s.db_path)
    today = datetime.now(stats.local_tz()).date().isoformat()
    assert db.get_meta("plans")[today]["picks"][0]["identifier"] == "ENG-1"
    assert db.latest_run("plan")["id"] == run["id"] and db.latest_run() is None   # not a sweep
    argv = json.loads((s.home / "argv.json").read_text())
    prompt = argv[argv.index("-p") + 1]
    assert prompt.startswith("You are planning the day for Ada Lovelace, a staff engineer, who asked")
    assert "### Plan the day" in prompt and "$" not in prompt
    assert "## First: today's calendar" in prompt           # no agenda saved yet
    assert "mcp__todo-db__report_plan" in argv[argv.index("--allowedTools") + 1].split(",")


def test_run_plan_without_saving_is_an_error(tmp_path, monkeypatch):
    s = _planner(tmp_path, monkeypatch, save=False)
    run = sweep.run_plan(s)
    assert run["status"] == "error" and "without saving a plan" in run["error"]


def test_run_agenda_reads_only_the_calendar(tmp_path, monkeypatch):
    s = _planner(tmp_path, monkeypatch, save=False)
    run = sweep.run_agenda(s)
    assert run["status"] == "error" and "without saving your calendar" in run["error"]
    fake = tmp_path / "claude"
    today = plan.today_local().isoformat()
    fake.write_text(fake.read_text().replace(
        "if False:", f'tools.report_agenda(db, int(env["TODOHUB_RUN_ID"]), day={today!r}, events=[])\nif False:'))
    run = sweep.run_agenda(s)
    assert (run["status"], run["trigger"]) == ("ok", "agenda"), run
    db = DB(s.db_path)
    assert db.get_meta("agendas") == {today: []} and not db.get_meta("plans")
    assert db.latest_run() is None and sweep.calendar_due(db)      # the first sweep still reads it, for the prep cards
    argv = json.loads((s.home / "argv.json").read_text())
    prompt = argv[argv.index("-p") + 1]
    assert "## First: today's calendar" in prompt and "Plan the day" not in prompt and "$" not in prompt
    allowed = argv[argv.index("--allowedTools") + 1]
    assert s.calendar_tools[0] in allowed and s.slack_tools[0] not in allowed and s.gmail_tools[0] not in allowed


def test_morning_sweep_plans_the_day(tmp_path, monkeypatch):
    s = _planner(tmp_path, monkeypatch)
    s.gh_path = "/nonexistent/gh"
    monkeypatch.setattr(plan, "plan_due", lambda db, **kw: True)
    sweep.run_sweep(s, "schedule")
    prompt = (lambda a: a[a.index("-p") + 1])(json.loads((s.home / "argv.json").read_text()))
    assert "### Plan the day" in prompt
    assert prompt.index("### Google Calendar") < prompt.index("### Plan the day")
    monkeypatch.setattr(plan, "plan_due", lambda db, **kw: False)
    sweep.run_sweep(s, "schedule")
    prompt = (lambda a: a[a.index("-p") + 1])(json.loads((s.home / "argv.json").read_text()))
    assert "### Plan the day" not in prompt


def _only_plan_due(monkeypatch):
    from todohub import note, wrapup
    monkeypatch.setattr(plan, "plan_due", lambda db, **kw: True)
    monkeypatch.setattr(note, "note_due", lambda db, **kw: False)
    monkeypatch.setattr(wrapup, "wrapup_due", lambda db, **kw: False)


def test_a_sweep_that_runs_out_of_turns_before_the_plan_plans_in_its_own_run(tmp_path, monkeypatch):
    s = _planner(tmp_path, monkeypatch, save=False)          # the sweep ends without saving a plan
    s.gh_path = "/nonexistent/gh"
    _only_plan_due(monkeypatch)
    sweep.run_sweep(s, "schedule")
    db = DB(s.db_path)
    assert db.latest_run("plan") is not None                 # the plan ran alone after the sweep
    prompt = (lambda a: a[a.index("-p") + 1])(json.loads((s.home / "argv.json").read_text()))
    assert prompt.startswith("You are planning the day for")


def test_a_sweep_that_saved_the_plan_starts_no_plan_run(tmp_path, monkeypatch):
    s = _planner(tmp_path, monkeypatch)
    s.gh_path = "/nonexistent/gh"
    _only_plan_due(monkeypatch)
    sweep.run_sweep(s, "schedule")
    assert DB(s.db_path).latest_run("plan") is None


def test_the_plan_run_waits_for_the_sweep_lock_and_skips_a_plan_in_progress(tmp_path, monkeypatch):
    s = _planner(tmp_path, monkeypatch, save=False)
    s.gh_path = "/nonexistent/gh"
    _only_plan_due(monkeypatch)
    locks = []

    def plan_alone(settings):
        with sweep._exclusive(settings, "sweep"):         # free: the sweep has let it go
            locks.append("sweep")
        raise sweep.AlreadyRunning("A plan is already running.")     # a Re-plan in progress

    monkeypatch.setattr(sweep, "run_plan", plan_alone)
    run = sweep.run_sweep(s, "schedule")
    assert run["status"] == "ok" and locks == ["sweep"]


def test_plan_asks_once_for_the_estimates_of_the_week(monkeypatch, db):
    fake = FakeLinear()
    fake.completed = []
    fake.issues = [make_issue("ENG-1", "Late", due="2026-11-02"), make_issue("ENG-2", "Due on Friday", due="2026-11-06"),
                   make_issue("ENG-3", "Next week", due="2026-11-09"), make_issue("ENG-4", "No date"),
                   make_issue("ENG-5", "Waiting on Sam", state="Pending", due="2026-11-05"),
                   make_issue("ENG-6", "Has one", due="2026-11-05")]
    monkeypatch.setattr(plan, "Linear", lambda key: fake)
    known = [i["identifier"] for i in fake.issues]
    db.set_meta("open_issue_identifiers", known)
    db.set_meta("estimates", {"ENG-6": 90, "ENG-77": 30})
    wednesday = datetime(2026, 11, 4, 8, 0, tzinfo=stats.local_tz())
    ctx = plan.gather(load_settings(), db, wednesday)
    text = plan.section(ctx, "Ada", agenda_from_this_run=False)
    assert [i["identifier"] for i in ctx["to_estimate"]] == ["ENG-2", "ENG-1"]
    assert "- `estimates`: for each issue under" in text and "ENG-2 [internal] Due on Friday" in text.split("To estimate (due this week or late):")[1]
    run = db.start_run("plan", "2026-11-04T13:00:00+00:00")
    save = {"day": "2026-11-04", "headline": "h", "recap": "r", "summary": "s", "picks": [{"identifier": "ENG-1", "why": "w", "minutes": 30}]}
    tools.report_plan(db, run, **save, estimates=[{"identifier": "ENG-2", "minutes": 9999}, {"identifier": "eng-1", "minutes": 60}])
    assert db.get_meta("estimates") == {"ENG-6": 90, "ENG-77": 30, "ENG-2": 2400, "ENG-1": 60}      # ENG-77 is closed: kept
    text = plan.section(plan.gather(load_settings(), db, wednesday), "Ada", agenda_from_this_run=False)
    assert "estimates" not in text and "To estimate" not in text
    tools.report_plan(db, run, **save)                                                    # a Re-plan keeps them
    assert db.get_meta("estimates")["ENG-2"] == 2400
