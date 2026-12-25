import json
import stat
import sys
import textwrap
from datetime import timedelta
from pathlib import Path

import pytest

from conftest import FakeLinear
from todohub import mcp_server, note, plan, sweep, tools, wrapup
from todohub.api import issue_description
from todohub.config import Settings, load_settings
from todohub.db import DB

ADA = sweep.User("Ada Lovelace")
BRIEF = {"last_call": "Dec 18: they want  the export by Friday.", "you_owe": "[The grades](ENG-1), 5 days late.", "they_owe": "", "renewal": None}


def add_card(db, run_id=None, source_id="evt1", days=1, signal="meeting_prep", client="Globex"):
    due = (plan.today_local() + timedelta(days=days)).isoformat()
    return db.add_candidate(run_id, source="calendar", source_id=source_id, title=f"Prep for {source_id}", signal=signal,
                            source_url="https://calendar.google.com/x", due_date=due, client_label=client, who="Kim")[1]


@pytest.fixture
def db():
    d = DB(load_settings().db_path)
    d.set_meta("open_issue_identifiers", ["ENG-1"])
    return d


def test_report_prep_brief_keeps_the_parts_with_text(db):
    cid = add_card(db)
    assert db.get_candidate(cid)["prep_brief"] == {}
    assert tools.report_prep_brief(db, 1, card=cid, **BRIEF) == {"status": "recorded"}
    assert db.get_candidate(cid)["prep_brief"] == {"Last call": "Dec 18: they want the export by Friday.",
                                                   "You owe": "[The grades](ENG-1), 5 days late."}
    tools.report_prep_brief(db, 1, card=cid, you_owe="[Other work](ENG-99)")
    assert db.get_candidate(cid)["prep_brief"] == {"You owe": "Other work"}      # not one of your open issues
    with pytest.raises(tools.ToolError, match="at least one part"):
        tools.report_prep_brief(db, 1, card=cid, last_call=" ")
    with pytest.raises(tools.ToolError, match="no active run"):
        tools.report_prep_brief(db, None, card=cid, last_call="x")
    for other in (add_card(db, source_id="ask", signal="ask"), 999):
        with pytest.raises(tools.ToolError, match="card number"):
            tools.report_prep_brief(db, 1, card=other, last_call="x")


def test_the_issue_gets_the_brief_with_plain_identifiers(db):
    cid = add_card(db)
    assert "**Brief**" not in issue_description(db.get_candidate(cid))
    tools.report_prep_brief(db, 1, card=cid, **BRIEF)
    assert ("**Brief**\n- **Last call:** Dec 18: they want the export by Friday.\n- **You owe:** The grades (ENG-1), 5 days late.\n"
            in issue_description(db.get_candidate(cid)))


def test_prep_prompt_names_only_the_sources_that_are_on(db):
    s = Settings(grain_tools=["g"], hubspot_tools=["h"])
    issues = [{"identifier": "ENG-1", "title": "Rebin the grades", "client": "Globex", "due_date": None, "state_name": "Todo"},
              {"identifier": "ENG-2", "title": "Lead export", "client": "Globex", "due_date": None, "state_name": s.waiting_state},
              {"identifier": "ENG-3", "title": "Other", "client": "Initech", "due_date": None, "state_name": "Todo"},
              {"identifier": "ENG-4", "title": "Internal", "client": None, "due_date": None, "state_name": "Todo"}]
    cid, no_client = add_card(db), add_card(db, source_id="evt2", client=None)
    cards = [db.get_candidate(cid), db.get_candidate(no_client)]
    text = sweep.build_prep_prompt(s, ADA, cards, issues)
    assert f"### Card {cid}: Prep for evt1\n" in text and "event id `evt1`, with Kim" in text
    assert "  - ENG-1: Rebin the grades | no due date\n  - ENG-2: Lead export | no due date | waiting on them\n" in text
    assert "ENG-3" not in text and "ENG-4" not in text and text.count("(none)") == 1
    assert "`list_attended_meetings`" in text and "`search_crm_objects`" in text and "`get_event`" in text
    assert "`renewal`" in text and "No earlier call in Grain." in text and "$" not in text and "{grain" not in text
    s.grain_tools = s.hubspot_tools = []
    text = sweep.build_prep_prompt(s, ADA, cards, issues)
    assert not any(w in text for w in ("Grain", "HubSpot", "`last_call`", "`renewal`", "search_crm_objects"))
    s.agent = "antigravity"
    s.grain_tools = ["g"]
    assert "`gcalendar readonly events" in sweep.build_prep_prompt(s, ADA, cards, issues)


# A sweep that makes the prep card, then the run that writes its brief: which one it is comes from the prompt.
FAKE = textwrap.dedent("""\
    #!{python}
    import json, os, sys
    args = sys.argv[1:]
    prompt = args[args.index("-p") + 1]
    env = json.load(open(args[args.index("--mcp-config") + 1]))["mcpServers"]["todo-db"]["env"]
    os.environ.update(env)
    sys.path.insert(0, {src!r})
    from todohub import tools
    from todohub.db import DB
    from todohub.config import load_settings
    db = DB(load_settings().db_path)
    run_id, prep = int(env["TODOHUB_RUN_ID"]), prompt.startswith("You are preparing")
    if prep:
        open(os.path.join(os.environ["TODOHUB_HOME"], "prep.json"), "w").write(json.dumps(args))
        card = next(c for c in db.list_candidates() if c["source_id"] == "evt1")
        if {save}:
            tools.report_prep_brief(db, run_id, card=card["id"], last_call="No earlier call in Grain.")
    elif {card}:
        tools.add_candidate(db, run_id, source="calendar", source_id="evt1", title="Prep for the Globex call", signal="meeting_prep",
                            why="w", excerpt="e", source_url="https://calendar.google.com/x", due_date={due!r})
    print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "num_turns": 3,
                      "total_cost_usd": 0.12 if prep else 0.6, "result": "H", "permission_denials": []}}))
""")


def run_fake_sweep(tmp_path, monkeypatch, save=True, card=True, only=None):
    fake = tmp_path / "claude"
    fake.write_text(FAKE.format(python=sys.executable, src=str(Path(sweep.__file__).parent.parent), save=save, card=card,
                                due=(plan.today_local() + timedelta(days=1)).isoformat()))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    for mod in (sweep, plan, wrapup, note):
        monkeypatch.setattr(mod, "Linear", lambda key: FakeLinear())
    for mod, due in ((sweep.stale, "stale_due"), (plan, "plan_due"), (note, "note_due"), (wrapup, "wrapup_due")):
        monkeypatch.setattr(mod, due, lambda db, *a, **kw: False)
    s = load_settings()
    s.claude_path, s.gh_path, s.meeting_prep = str(fake), "/nonexistent/gh", True
    return s, sweep.run_sweep(s, "manual", only)


@pytest.mark.parametrize("only", [None, "calendar"])
def test_the_sweep_that_makes_a_prep_card_starts_the_run_of_its_brief(tmp_path, monkeypatch, only):
    s, run = run_fake_sweep(tmp_path, monkeypatch, only=only)
    db = DB(s.db_path)
    assert run["status"] == "ok" and run["cost_usd"] == 0.6, run
    prep, swept = db.list_runs(5)
    assert (prep["trigger"], prep["status"], prep["cost_usd"], swept["id"]) == ("prep", "ok", 0.12, run["id"])
    assert db.list_candidates()[0]["prep_brief"] == {"Last call": "No earlier call in Grain."}
    assert db.latest_run()["id"] == run["id"]                            # not counted as a sweep
    argv = json.loads((s.home / "prep.json").read_text())
    allowed = argv[argv.index("--allowedTools") + 1]
    assert "mcp__todo-db__report_prep_brief" in allowed and "Grain" in allowed and "Slack" not in allowed and "Gmail" not in allowed


def test_a_prep_run_that_saves_nothing_is_an_error(tmp_path, monkeypatch):
    s, run = run_fake_sweep(tmp_path, monkeypatch, save=False)
    prep = DB(s.db_path).list_runs(1)[0]
    assert run["status"] == "ok" and prep["status"] == "error"
    assert "without the brief of 1 of 1 prep card." in prep["error"]


def test_a_sweep_with_no_new_prep_card_starts_no_run(tmp_path, monkeypatch, db):
    add_card(db, source_id="older")
    s, run = run_fake_sweep(tmp_path, monkeypatch, card=False)
    assert [r["id"] for r in db.list_runs(5)] == [run["id"]]


def test_prep_cards_without_brief_leaves_out_past_meetings(db):
    ahead, past, briefed = add_card(db), add_card(db, source_id="past", days=-1), add_card(db, source_id="briefed")
    tools.report_prep_brief(db, 1, card=briefed, last_call="x")
    assert [c["id"] for c in sweep.prep_cards_without_brief(db)] == [ahead]


def test_the_tool_is_served_and_allowed():
    import asyncio
    names = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
    assert "report_prep_brief" in names and "mcp__todo-db__report_prep_brief" in sweep.TODO_DB_TOOLS
