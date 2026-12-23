from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import FakeLinear, make_issue
from todohub import agents, handled, stale, stats, sweep, tools
from todohub.api import TODAY_MAX, create_app
from todohub.config import load_settings
from todohub.db import DB
from todohub.linear import LinearError


@pytest.fixture
def stale_env():
    settings = load_settings()
    db = DB(settings.db_path)
    fake = FakeLinear()
    fake.states["team-eng"].append({"id": "s-Canceled", "name": "Canceled", "type": "canceled", "position": 4})
    fake.issues = [
        make_issue("ENG-1", "Rebin Globex grades", client="Globex", state="Todo", due="2026-10-10", priority=1),
        make_issue("ENG-2", "Fix outcome report copy", state="Todo", due=None, priority=0),
        make_issue("ENG-3", "Waiting on Sam: contract signoff", client="Globex", state="Pending", due="2026-10-15", priority=3),
    ]
    app = create_app(settings, db, linear_factory=lambda: fake)
    return TestClient(app), db, fake, settings


def _issue(ident, title="Task", *, updated_at="2026-10-01T12:00:00Z", state_type="unstarted",
           state_name="Todo", priority=0, due_date=None, client=None, project=None):
    return {
        "id": f"id-{ident}", "identifier": ident, "title": title,
        "url": f"https://linear.app/x/issue/{ident}",
        "updated_at": updated_at, "state_type": state_type, "state_name": state_name,
        "priority": priority, "due_date": due_date, "client": client, "project": project,
    }


def _today_ny() -> str:
    return datetime.now(stats.local_tz()).date().isoformat()


def test_shared_14_day_threshold_between_stale_and_prompt_issues():
    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    at_13d = (now - timedelta(days=13, hours=23)).isoformat()
    at_14d = (now - timedelta(days=14)).isoformat()

    assert stale.STALE_DAYS == 14
    assert not stale.is_stale(at_13d, now)
    assert stale.is_stale(at_14d, now)

    issues = [
        _issue("ENG-1", "Backlog 13d", updated_at=at_13d, state_type="backlog"),
        _issue("ENG-2", "Backlog 14d", updated_at=at_14d, state_type="backlog"),
        _issue("ENG-3", "Client backlog 14d", updated_at=at_14d, state_type="backlog", client="Globex"),
        _issue("ENG-4", "Due backlog 14d", updated_at=at_14d, state_type="backlog", due_date="2026-12-01"),
        _issue("ENG-5", "Active 14d", updated_at=at_14d, state_type="started"),
    ]
    kept = [i["identifier"] for i in sweep.prompt_issues(issues, now)]
    assert "ENG-2" not in kept
    assert set(kept) == {"ENG-1", "ENG-3", "ENG-4", "ENG-5"}


def test_stale_due_runs_once_per_iso_week_on_weekdays():
    settings = load_settings()
    db = DB(settings.db_path)

    mon = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc)  # Mon 9am NY
    tue = datetime(2026, 11, 17, 14, 0, tzinfo=timezone.utc)
    sat = datetime(2026, 11, 21, 14, 0, tzinfo=timezone.utc)
    sun = datetime(2026, 11, 22, 14, 0, tzinfo=timezone.utc)
    next_mon = datetime(2026, 11, 23, 14, 0, tzinfo=timezone.utc)

    assert not stale.stale_due(db, sat)
    assert not stale.stale_due(db, sun)
    assert stale.stale_due(db, mon)

    db.set_meta("stale_sweep_week", "2026-11-16")
    assert not stale.stale_due(db, mon)
    assert not stale.stale_due(db, tue)
    assert stale.stale_due(db, next_mon)


def test_classify_all_four_suggestions_and_waiting_branches():
    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    fresh = (now - timedelta(days=3)).isoformat()
    old = (now - timedelta(days=21)).isoformat()

    # Fresh non-slipper -> None
    assert stale.classify(_issue("ENG-1", updated_at=fresh), None, "Pending", now) is None
    # Single slip while fresh -> None
    assert stale.classify(_issue("ENG-1", updated_at=fresh), {"count": 1, "days": 3}, "Pending", now) is None

    # Repeat slipper (even if recently updated) -> stale_redate
    slip = {"identifier": "ENG-2", "count": 2, "days": 9}
    c_slip = stale.classify(_issue("ENG-2", "Ship billing fix", updated_at=fresh, due_date="2026-11-25"), slip, "Pending", now)
    assert c_slip["signal"] == "stale_redate"
    assert "pushed 2×" in c_slip["why"] and "Set a date you can keep." in c_slip["why"]

    # Repeat slipper that is ALSO untouched 14+ days mentions both
    c_both = stale.classify(_issue("ENG-3", "Ship billing fix", updated_at=old, due_date="2026-11-25"), slip, "Pending", now)
    assert c_both["signal"] == "stale_redate" and "untouched for 21 days" in c_both["why"]

    # Waiting-on via Pending state alone (plain title) AND via "Waiting on" title alone (Todo state)
    c_pending = stale.classify(_issue("ENG-4", "Contract signoff", updated_at=old, state_name="Pending"), None, "Pending", now)
    assert c_pending["signal"] == "stale_ping" and "Waiting on someone for 21 days" in c_pending["why"]
    c_title = stale.classify(_issue("ENG-4B", "Waiting on Jordan: security review", updated_at=old, state_name="Todo"), None, "Pending", now)
    assert c_title["signal"] == "stale_ping"
    # Waiting-on issues whose due date was bumped twice by follow-ups are NOT flagged as stale_redate
    assert stale.classify(_issue("ENG-4C", "Waiting on Sam: file", updated_at=fresh, state_name="Pending"), slip, "Pending", now) is None
    assert stale.classify(_issue("ENG-4D", "Waiting on Sam: file", updated_at=old, state_name="Pending"), slip, "Pending", now)["signal"] == "stale_ping"

    # Urgent / High untouched 14+ days -> stale_lower, storing actual issue priority
    c_urg = stale.classify(_issue("ENG-5", "Refactor cache", updated_at=old, priority=1), None, "Pending", now)
    assert c_urg["signal"] == "stale_lower" and c_urg["priority"] == 1 and "Urgent" in c_urg["why"]
    c_high = stale.classify(_issue("ENG-6", "Clean logs", updated_at=old, priority=2), None, "Pending", now)
    assert c_high["signal"] == "stale_lower" and c_high["priority"] == 2 and "High" in c_high["why"]

    # Regular stale issue -> stale_close
    c_close = stale.classify(_issue("ENG-7", "Old cleanup", updated_at=old, priority=3), None, "Pending", now)
    assert c_close["signal"] == "stale_close" and "Untouched for 21 days" in c_close["why"]


def test_sync_stale_orders_caps_dedups_and_handles_decided_cards_on_force():
    settings = load_settings()
    db = DB(settings.db_path)
    now = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc)  # Mon

    # Existing pending card targeting ENG-SKIP should suppress a duplicate stale card
    db.add_candidate(None, source="slack", source_id="C1:1", title="Close ENG-SKIP", signal="done",
                     kind="close", target_issue="ENG-SKIP")
    # Existing snoozed card targeting ENG-SNOOZE should also suppress a duplicate stale card
    _, snoozed_id = db.add_candidate(None, source="linear", source_id="stale:ENG-SNOOZE:2026-11-09",
                                     title="ENG-SNOOZE: Old", signal="stale_close", kind="stale",
                                     target_issue="ENG-SNOOZE")
    db.snooze(snoozed_id, "2026-11-25")

    issues = [
        _issue("ENG-SKIP", "Already in inbox", updated_at="2026-09-01T00:00:00Z"),
        _issue("ENG-SNOOZE", "Snoozed", updated_at="2026-09-01T00:00:00Z"),
        _issue("ENG-SLIP", "Slipping issue", updated_at="2026-11-15T00:00:00Z", due_date="2026-11-20"),
    ]
    for idx in range(1, 7):
        issues.append(_issue(f"ENG-B{idx}", f"Backlog {idx}", updated_at=f"2026-08-0{idx}T00:00:00Z", state_type="backlog"))
        issues.append(_issue(f"ENG-A{idx}", f"Active {idx}", updated_at=f"2026-09-0{idx}T00:00:00Z", state_type="started"))

    slips = {"id-ENG-SLIP": {"identifier": "ENG-SLIP", "count": 3, "days": 14,
                             "changes": [{"from": "2026-11-01", "to": "2026-11-20", "at": "2026-11-15T10:00:00Z"}]}}
    added = stale.sync_stale(settings, db, None, issues, slips=slips, now=now)
    assert added == stale.MAX_STALE_CARDS
    assert db.get_meta("stale_sweep_week") == "2026-11-16"

    pending = [c for c in db.list_candidates("pending", today="2026-11-16") if c["kind"] == "stale"]
    targets = [c["target_issue"] for c in pending]
    assert "ENG-SKIP" not in targets and "ENG-SNOOZE" not in targets
    assert "ENG-SLIP" in targets
    for idx in range(1, 7):
        assert f"ENG-A{idx}" in targets
    assert {"ENG-B1", "ENG-B2", "ENG-B3"}.issubset(set(targets))
    assert "ENG-B6" not in targets

    # Decide all 10 cards from the first batch, then run force=True: must NOT starve B4-B6 or re-add the first 10.
    for c in pending:
        db.decide(c["id"], "dropped", drop_reason="other")
    assert stale.sync_stale(settings, db, None, issues, slips=slips, now=now) == 0
    assert stale.sync_stale(settings, db, None, issues, slips=slips, now=now, force=True) == 3
    next_targets = {c["target_issue"] for c in db.list_candidates("pending", today="2026-11-16") if c["kind"] == "stale"}
    assert next_targets == {"ENG-B4", "ENG-B5", "ENG-B6"}
    assert stale.sync_stale(settings, db, None, issues, slips=slips, now=now, force=True) == 0


def test_repeat_slipper_cools_down_after_review_until_newer_slip():
    settings = load_settings()
    db = DB(settings.db_path)
    week1 = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc)
    week2 = datetime(2026, 11, 23, 14, 0, tzinfo=timezone.utc)

    issue = _issue("ENG-9", "Ship billing fix", updated_at="2026-11-15T12:00:00Z", due_date="2026-12-01")
    slips_v1 = {"id-ENG-9": {
        "identifier": "ENG-9", "count": 2, "days": 10,
        "changes": [{"from": "2026-11-01", "to": "2026-11-10", "at": "2026-11-02T10:00:00Z"},
                    {"from": "2026-11-10", "to": "2026-11-20", "at": "2026-11-12T10:00:00Z"}],
    }}
    assert stale.sync_stale(settings, db, None, [issue], slips=slips_v1, now=week1) == 1
    [card] = [c for c in db.list_candidates("pending") if c["kind"] == "stale"]
    db.decide(card["id"], "approved", "ENG-9", issue["url"])
    # Backdate decided_at cleanly after the 2026-11-12 slip
    with db.connect() as conn:
        conn.execute("UPDATE candidates SET decided_at = ? WHERE id = ?", ("2026-11-16T15:00:00+00:00", card["id"]))

    # Next week, still fresh and no newer slip -> cooled down (not resurfaced)
    issue_week2 = {**issue, "updated_at": "2026-11-20T12:00:00Z"}
    assert stale.sync_stale(settings, db, None, [issue_week2], slips=slips_v1, now=week2) == 0

    # If it slips AGAIN after the review, it resurfaces
    slips_v2 = {"id-ENG-9": {
        "identifier": "ENG-9", "count": 3, "days": 17,
        "changes": [*slips_v1["id-ENG-9"]["changes"],
                    {"from": "2026-12-01", "to": "2026-12-08", "at": "2026-11-22T10:00:00Z"}],
    }}
    week3 = datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc)
    issue_week3 = {**issue, "updated_at": "2026-11-25T12:00:00Z"}
    assert stale.sync_stale(settings, db, None, [issue_week3], slips=slips_v2, now=week3) == 1


def test_sync_stale_fetches_raw_linear_issues_and_due_slips_end_to_end(monkeypatch):
    settings = load_settings()
    db = DB(settings.db_path)
    now = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc)

    raw_stale = make_issue("ENG-10", "Stale task", client="Globex", state="Todo", priority=2)
    raw_stale["updatedAt"] = "2026-10-01T12:00:00Z"
    raw_slip = make_issue("ENG-11", "Slipping task", client="Globex", state="Todo", due="2026-11-25", priority=3)
    raw_slip["updatedAt"] = "2026-11-15T12:00:00Z"
    history = [{
        "id": "id-ENG-11", "identifier": "ENG-11", "title": "Slipping task",
        "url": raw_slip["url"], "dueDate": "2026-11-25",
        "labels": raw_slip["labels"],
        "history": {"nodes": [
            {"createdAt": "2026-11-01T10:00:00Z", "fromDueDate": "2026-11-05", "toDueDate": "2026-11-15", "actor": {"name": "Ada"}},
            {"createdAt": "2026-11-10T10:00:00Z", "fromDueDate": "2026-11-15", "toDueDate": "2026-11-25", "actor": {"name": "Ada"}},
        ]},
    }]

    class StubLinear(FakeLinear):
        def my_open_issues(self): return [raw_stale, raw_slip]
        def due_date_history(self): return history

    monkeypatch.setattr(stale, "Linear", lambda _key: StubLinear())
    added = stale.sync_stale(settings, db, None, open_issues=None, slips=None, now=now)
    assert added == 2
    by_target = {c["target_issue"]: c for c in db.list_candidates("pending")}
    assert by_target["ENG-10"]["signal"] == "stale_lower" and by_target["ENG-10"]["priority"] == 2
    assert by_target["ENG-11"]["signal"] == "stale_redate" and "pushed 2×" in by_target["ENG-11"]["why"]


def test_sync_stale_leaves_week_unset_when_linear_fails(monkeypatch):
    settings = load_settings()
    db = DB(settings.db_path)
    now = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc)

    class BrokenLinear:
        def __init__(self, _key): pass
        def due_date_history(self): raise LinearError("offline")
        def close(self): pass

    monkeypatch.setattr(stale, "Linear", BrokenLinear)
    added = stale.sync_stale(settings, db, None, [_issue("ENG-1")], now=now)
    assert added == 0
    assert db.get_meta("stale_sweep_week") is None
    assert stale.stale_due(db, now)


def test_stale_cards_do_not_consume_run_card_limit():
    settings = load_settings()
    db = DB(settings.db_path)
    run_id = db.start_run("schedule", "2026-11-16T08:00:00Z")
    now = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc)
    issues = [_issue(f"ENG-{i}", f"Old {i}", updated_at="2026-09-01T00:00:00Z") for i in range(1, 12)]
    assert stale.sync_stale(settings, db, run_id, issues, slips={}, now=now) == stale.MAX_STALE_CARDS
    assert db.count_candidates_for_run(run_id) == 0

    r = tools.add_candidate(
        db, run_id, source="slack", source_id="C1:1", source_url="https://example.slack.com/archives/C1/p1",
        title="Fresh ask from Sam", signal="ask", why="w", excerpt="e", max_cards=1,
    )
    assert r["status"] == "added"
    assert db.count_candidates_for_run(run_id) == 1


def test_run_stale_and_cli_use_stale_trigger_and_surface_linear_errors(monkeypatch):
    settings = load_settings()
    db = DB(settings.db_path)
    fake = FakeLinear()
    fake.issues = [make_issue("ENG-1", "Old task", client="Globex")]
    fake.issues[0]["updatedAt"] = "2026-09-01T12:00:00Z"
    fake.due_date_history = lambda: []

    monkeypatch.setattr(sweep, "Linear", lambda _key: fake)
    monkeypatch.setattr(stale, "Linear", lambda _key: fake)
    monkeypatch.setattr(agents, "invoke_sweep", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("LLM must not run")))

    run = sweep.run_stale(settings)
    assert run["status"] == "ok" and run["trigger"] == "stale"
    # Must NOT hijack latest_run("sweep") or last_successful_start()
    assert db.latest_run("sweep") is None
    assert db.last_successful_start() is None
    assert len([c for c in db.list_candidates("pending") if c["kind"] == "stale"]) == 1

    # CLI --stale dispatches to run_stale and exits 0 on ok, 1 on Linear failure
    monkeypatch.setattr(sweep, "load_settings", lambda: settings)
    assert sweep.main(["--stale"]) == 0

    class BrokenLinear:
        def __init__(self, _key): pass
        def team_meta(self, *a): raise LinearError("Linear down")
        def close(self): pass

    monkeypatch.setattr(sweep, "Linear", BrokenLinear)
    err_run = sweep.run_stale(settings)
    assert err_run["status"] == "error" and err_run["trigger"] == "stale"
    assert sweep.main(["--stale"]) == 1


def test_run_sweep_runs_stale_after_llm_and_skips_when_only_or_cached(monkeypatch):
    settings = load_settings()
    settings.slack_tools = ["mcp__claude_ai_Slack__slack_search_public_and_private"]
    settings.gmail_tools = []
    settings.grain_tools = []
    settings.calendar_tools = []
    settings.hubspot_tools = []
    settings.linear_mentions = False
    settings.github_reviews = False

    fake = FakeLinear()
    fake.issues = [make_issue("ENG-1", "Old issue", client="Globex")]
    fake.issues[0]["updatedAt"] = "2026-09-01T12:00:00Z"
    fake.due_date_history = lambda: []

    seen_pending_in_prompt = []
    monkeypatch.setattr(sweep, "Linear", lambda _key: fake)
    monkeypatch.setattr(stale, "Linear", lambda _key: fake)
    monkeypatch.setattr(agents, "skip_missing_sources", lambda s, db, run_id, cfg_dir=None: (s, {}))
    monkeypatch.setattr(sweep.plan, "plan_due", lambda db, **kw: False)
    monkeypatch.setattr(sweep.note, "note_due", lambda db, **kw: False)
    monkeypatch.setattr(sweep.wrapup, "wrapup_due", lambda db, **kw: False)
    monkeypatch.setattr(stale, "stale_due", lambda db, *a, **kw: True)

    def fake_invoke(s, run_id, prompt, log_path, header):
        seen_pending_in_prompt.append([c["target_issue"] for c in DB(s.db_path).list_candidates("pending")])
        DB(s.db_path).report_source_status(run_id, "slack", True, "ok", 1)
        return {"status": "ok", "cost": 0.01, "turns": 1, "error": None, "result": {"result": "ok"}, "connector_failure": None}

    monkeypatch.setattr(agents, "invoke_sweep", fake_invoke)

    # One-source sweep skips stale sync
    sweep.run_sweep(settings, "manual", only="slack")
    db = DB(settings.db_path)
    assert db.get_meta("stale_sweep_week") is None
    assert db.list_candidates("pending") == []

    # Full sweep runs stale sync AFTER invoke_sweep (no stale cards in pending queue while LLM runs)
    sweep.run_sweep(settings, "schedule")
    assert seen_pending_in_prompt[-1] == []
    assert db.get_meta("stale_sweep_week") is not None
    assert [c["target_issue"] for c in db.list_candidates("pending")] == ["ENG-1"]

    # When Linear fails during refresh_linear_context (cached fallback), stale_sweep_week is NOT marked
    db.set_meta("stale_sweep_week", None)

    class BrokenLinear:
        def __init__(self, _key): pass
        def team_meta(self, *a): raise LinearError("offline")
        def my_closed_issues(self, *a): raise LinearError("offline")
        def close(self): pass

    monkeypatch.setattr(sweep, "Linear", BrokenLinear)
    sweep.run_sweep(settings, "schedule")
    assert db.get_meta("stale_sweep_week") is None


def test_stale_cards_excluded_from_approval_stats_and_recent_decisions():
    settings = load_settings()
    db = DB(settings.db_path)
    _, cid_drop = db.add_candidate(None, source="linear", source_id="stale:ENG-1:2026-11-16",
                                   title="ENG-1: Old", signal="stale_close", kind="stale", target_issue="ENG-1")
    _, cid_app = db.add_candidate(None, source="linear", source_id="stale:ENG-2:2026-11-16",
                                  title="ENG-2: Old", signal="stale_close", kind="stale", target_issue="ENG-2")
    _, cid_rep = db.add_candidate(None, source="linear", source_id="stale:ENG-3:2026-11-16",
                                  title="ENG-3: Wait", signal="stale_ping", kind="stale", target_issue="ENG-3")
    _, cid_real = db.add_candidate(None, source="slack", source_id="C1:9",
                                   title="Real task", signal="ask", kind="task")
    db.decide(cid_drop, "dropped", drop_reason="other")
    db.decide(cid_app, "approved", "ENG-2", "https://linear.app/x/issue/ENG-2")
    db.decide(cid_rep, "approved", replied=True)
    db.decide(cid_real, "approved", "ENG-99", "https://linear.app/x/issue/ENG-99")

    decisions = db.decisions_since("2026-01-01T00:00:00Z")
    assert len(decisions) == 1 and decisions[0]["source"] == "slack"
    recent = db.recent_decisions()
    assert [r["title"] for r in recent["approved"]] == ["Real task"]
    assert recent["dropped"] == []


def test_handled_recheck_flags_stale_card_only_after_issue_closes():
    settings = load_settings()
    db = DB(settings.db_path)
    _, cid = db.add_candidate(None, source="linear", source_id="stale:ENG-1:2026-11-16",
                              title="ENG-1: Rebin Globex grades", signal="stale_close",
                              kind="stale", target_issue="ENG-1")
    open_issues = [_issue("ENG-1", "Rebin Globex grades")]
    assert handled.recheck(db, open_issues, []) == 0
    assert db.get_candidate(cid)["handled"] is None

    closed = [{"identifier": "ENG-1", "title": "Rebin Globex grades", "url": "https://linear.app/x/issue/ENG-1",
               "state_type": "completed", "closed_at": "2026-11-17T10:00:00Z"}]
    assert handled.recheck(db, [], closed) == 1
    assert db.get_candidate(cid)["handled"]["identifier"] == "ENG-1"


def _seed_stale(db: DB, ident: str, signal: str, *, due_date=None, priority=0) -> int:
    _, cid = db.add_candidate(
        None, source="linear", source_id=f"stale:{ident}:2026-11-16",
        source_url=f"https://linear.app/x/issue/{ident}",
        title=f"{ident}: Sample stale issue", signal=signal, why="Untouched for 21 days.",
        kind="stale", target_issue=ident, due_date=due_date, priority=priority,
    )
    return cid


def test_stale_approve_requires_explicit_stale_action(stale_env):
    client, db, _, _ = stale_env
    cid = _seed_stale(db, "ENG-3", "stale_ping")
    r = client.post(f"/api/candidates/{cid}/approve", json={})
    assert r.status_code == 400
    assert "stale_action" in r.json()["error"]
    assert db.get_candidate(cid)["status"] == "pending"


def test_stale_close_and_undo_restores_state_and_today(stale_env):
    client, db, fake, _ = stale_env
    day = _today_ny()
    db.set_today(day, ["id-ENG-2", "id-ENG-1"])
    cid = _seed_stale(db, "ENG-1", "stale_close")

    r = client.post(f"/api/candidates/{cid}/approve", json={"stale_action": "close"})
    assert r.status_code == 200, r.text
    assert fake.updated[-1] == ("id-ENG-1", {"stateId": "s-Done"})
    assert [i["issue_id"] for i in db.get_today(day)] == ["id-ENG-2"]

    u = client.post(f"/api/candidates/{cid}/undo")
    assert u.status_code == 200, u.text
    assert fake.updated[-1] == ("id-ENG-1", {"stateId": "s-Todo"})
    assert [i["issue_id"] for i in db.get_today(day)] == ["id-ENG-2", "id-ENG-1"]
    assert db.get_candidate(cid)["status"] == "pending"


def test_stale_undo_respects_today_max_cap(stale_env):
    client, db, _, _ = stale_env
    day = _today_ny()
    db.set_today(day, ["id-ENG-1"])
    cid = _seed_stale(db, "ENG-1", "stale_close")
    assert client.post(f"/api/candidates/{cid}/approve", json={"stale_action": "close"}).status_code == 200
    # Fill Today to TODAY_MAX before undoing
    db.set_today(day, [f"id-FILL-{i}" for i in range(TODAY_MAX)])
    assert client.post(f"/api/candidates/{cid}/undo").status_code == 200
    assert len(db.get_today(day)) == TODAY_MAX
    assert "id-ENG-1" not in [i["issue_id"] for i in db.get_today(day)]


def test_stale_cancel_and_undo_restores_state_and_today(stale_env):
    client, db, fake, _ = stale_env
    day = _today_ny()
    db.set_today(day, ["id-ENG-1", "id-ENG-2"])
    cid = _seed_stale(db, "ENG-1", "stale_close")

    r = client.post(f"/api/candidates/{cid}/approve", json={"stale_action": "cancel"})
    assert r.status_code == 200, r.text
    assert fake.updated[-1] == ("id-ENG-1", {"stateId": "s-Canceled"})
    assert [i["issue_id"] for i in db.get_today(day)] == ["id-ENG-2"]

    u = client.post(f"/api/candidates/{cid}/undo")
    assert u.status_code == 200, u.text
    assert fake.updated[-1] == ("id-ENG-1", {"stateId": "s-Todo"})
    assert [i["issue_id"] for i in db.get_today(day)] == ["id-ENG-1", "id-ENG-2"]


def test_stale_redate_set_and_clear_with_undo(stale_env):
    client, db, fake, _ = stale_env
    cid1 = _seed_stale(db, "ENG-2", "stale_redate", due_date=None)
    r1 = client.post(f"/api/candidates/{cid1}/approve", json={"stale_action": "redate", "due_date": "2026-12-01"})
    assert r1.status_code == 200, r1.text
    assert fake.updated[-1] == ("id-ENG-2", {"dueDate": "2026-12-01"})
    assert client.post(f"/api/candidates/{cid1}/undo").status_code == 200
    assert fake.updated[-1] == ("id-ENG-2", {"dueDate": None})

    cid2 = _seed_stale(db, "ENG-1", "stale_redate", due_date="2026-10-10")
    r2 = client.post(f"/api/candidates/{cid2}/approve", json={"stale_action": "redate", "due_date": None})
    assert r2.status_code == 200, r2.text
    assert fake.updated[-1] == ("id-ENG-1", {"dueDate": None})
    assert client.post(f"/api/candidates/{cid2}/undo").status_code == 200
    assert fake.updated[-1] == ("id-ENG-1", {"dueDate": "2026-10-10"})


def test_stale_lower_priority_explicit_and_default_with_undo(stale_env):
    client, db, fake, _ = stale_env
    cid = _seed_stale(db, "ENG-1", "stale_lower", priority=1)
    r = client.post(f"/api/candidates/{cid}/approve", json={"stale_action": "lower_priority", "priority": 4})
    assert r.status_code == 200, r.text
    assert fake.updated[-1] == ("id-ENG-1", {"priority": 4})

    u = client.post(f"/api/candidates/{cid}/undo")
    assert u.status_code == 200, u.text
    assert fake.updated[-1] == ("id-ENG-1", {"priority": 1})

    # When priority is omitted, falls back cleanly from target's current priority (Urgent 1 -> Medium 3)
    r2 = client.post(f"/api/candidates/{cid}/approve", json={"stale_action": "lower_priority"})
    assert r2.status_code == 200, r2.text
    assert fake.updated[-1] == ("id-ENG-1", {"priority": 3})


def test_stale_cancel_errors_cleanly_when_team_has_no_canceled_status(stale_env):
    client, db, fake, _ = stale_env
    fake.states["team-eng"] = [s for s in fake.states["team-eng"] if s["type"] != "canceled"]
    cid = _seed_stale(db, "ENG-1", "stale_close")
    r = client.post(f"/api/candidates/{cid}/approve", json={"stale_action": "cancel"})
    assert r.status_code == 502
    assert "no canceled status" in r.json()["error"]
    assert db.get_candidate(cid)["status"] == "pending"
