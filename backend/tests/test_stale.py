from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import FakeLinear, make_issue
from todohub import handled, stale, sweep
from todohub.api import create_app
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


def test_shared_14_day_threshold_between_stale_and_prompt_issues():
    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    at_13d = (now - timedelta(days=13, hours=23)).isoformat()
    at_14d = (now - timedelta(days=14)).isoformat()

    assert stale.STALE_DAYS == 14
    assert sweep.STALE_BACKLOG_DAYS == stale.STALE_DAYS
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


def test_classify_all_four_suggestions():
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

    # Waiting on someone untouched 14+ days -> stale_ping with draft nudge
    c_wait = stale.classify(
        _issue("ENG-4", "Waiting on Jordan: security review", updated_at=old, state_name="Pending"),
        None, "Pending", now,
    )
    assert c_wait["signal"] == "stale_ping"
    assert "Waiting on someone for 21 days" in c_wait["why"]
    assert c_wait["reply_draft"] == "Hi Jordan, just following up on the security review. Any update?"

    # Urgent / High untouched 14+ days -> stale_lower with lowered priority suggestion
    c_urg = stale.classify(_issue("ENG-5", "Refactor cache", updated_at=old, priority=1), None, "Pending", now)
    assert c_urg["signal"] == "stale_lower" and c_urg["priority"] == 3 and "Urgent" in c_urg["why"]
    c_high = stale.classify(_issue("ENG-6", "Clean logs", updated_at=old, priority=2), None, "Pending", now)
    assert c_high["signal"] == "stale_lower" and c_high["priority"] == 4 and "High" in c_high["why"]

    # Regular stale issue -> stale_close
    c_close = stale.classify(_issue("ENG-7", "Old cleanup", updated_at=old, priority=3), None, "Pending", now)
    assert c_close["signal"] == "stale_close" and "Untouched for 21 days" in c_close["why"]


def test_sync_stale_orders_caps_dedups_and_skips_active_targets():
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
    # Add 6 backlog + 6 active stale issues to exercise ordering and MAX_STALE_CARDS=10 cap
    for idx in range(1, 7):
        issues.append(_issue(f"ENG-B{idx}", f"Backlog {idx}", updated_at=f"2026-08-0{idx}T00:00:00Z", state_type="backlog"))
        issues.append(_issue(f"ENG-A{idx}", f"Active {idx}", updated_at=f"2026-09-0{idx}T00:00:00Z", state_type="started"))

    slips = {"id-ENG-SLIP": {"identifier": "ENG-SLIP", "count": 3, "days": 14}}
    added = stale.sync_stale(settings, db, None, issues, slips=slips, now=now)
    assert added == stale.MAX_STALE_CARDS
    assert db.get_meta("stale_sweep_week") == "2026-11-16"

    pending = [c for c in db.list_candidates("pending", today="2026-11-16") if c["kind"] == "stale"]
    targets = [c["target_issue"] for c in pending]
    assert "ENG-SKIP" not in targets and "ENG-SNOOZE" not in targets
    assert "ENG-SLIP" in targets
    # All 6 active issues fit before backlog, leaving 3 oldest backlog issues (B1, B2, B3)
    for idx in range(1, 7):
        assert f"ENG-A{idx}" in targets
    assert {"ENG-B1", "ENG-B2", "ENG-B3"}.issubset(set(targets))
    assert "ENG-B6" not in targets

    # Running again in the same week adds 0 when not forced; force=True pulls only the remaining 3
    # (never duplicating the first 10), and a second force=True adds 0.
    assert stale.sync_stale(settings, db, None, issues, slips=slips, now=now) == 0
    assert stale.sync_stale(settings, db, None, issues, slips=slips, now=now, force=True) == 3
    assert stale.sync_stale(settings, db, None, issues, slips=slips, now=now, force=True) == 0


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


def test_stale_cards_excluded_from_approval_stats_and_recent_decisions():
    settings = load_settings()
    db = DB(settings.db_path)
    _, cid = db.add_candidate(None, source="linear", source_id="stale:ENG-1:2026-11-16",
                              title="ENG-1: Old", signal="stale_close", kind="stale", target_issue="ENG-1")
    db.decide(cid, "dropped", drop_reason="other")
    assert db.decisions_since("2026-01-01T00:00:00Z") == []
    assert db.recent_decisions()["dropped"] == []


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


def test_stale_close_and_undo_restores_state_and_today(stale_env):
    client, db, fake, _ = stale_env
    day = datetime.now().date().isoformat()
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


def test_stale_cancel_and_undo_restores_state_and_today(stale_env):
    client, db, fake, _ = stale_env
    day = datetime.now().date().isoformat()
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
    # Set a date on an issue that had none, then undo back to None
    cid1 = _seed_stale(db, "ENG-2", "stale_redate", due_date=None)
    r1 = client.post(f"/api/candidates/{cid1}/approve", json={"stale_action": "redate", "due_date": "2026-12-01"})
    assert r1.status_code == 200, r1.text
    assert fake.updated[-1] == ("id-ENG-2", {"dueDate": "2026-12-01"})
    assert client.post(f"/api/candidates/{cid1}/undo").status_code == 200
    assert fake.updated[-1] == ("id-ENG-2", {"dueDate": None})

    # Clear an existing due date, then undo restores the old due date
    cid2 = _seed_stale(db, "ENG-1", "stale_redate", due_date="2026-10-10")
    r2 = client.post(f"/api/candidates/{cid2}/approve", json={"stale_action": "redate", "due_date": None})
    assert r2.status_code == 200, r2.text
    assert fake.updated[-1] == ("id-ENG-1", {"dueDate": None})
    assert client.post(f"/api/candidates/{cid2}/undo").status_code == 200
    assert fake.updated[-1] == ("id-ENG-1", {"dueDate": "2026-10-10"})


def test_stale_lower_priority_and_undo(stale_env):
    client, db, fake, _ = stale_env
    cid = _seed_stale(db, "ENG-1", "stale_lower", priority=3)
    r = client.post(f"/api/candidates/{cid}/approve", json={"stale_action": "lower_priority", "priority": 4})
    assert r.status_code == 200, r.text
    assert fake.updated[-1] == ("id-ENG-1", {"priority": 4})

    u = client.post(f"/api/candidates/{cid}/undo")
    assert u.status_code == 200, u.text
    assert fake.updated[-1] == ("id-ENG-1", {"priority": 1})


def test_stale_cancel_errors_cleanly_when_team_has_no_canceled_status(stale_env):
    client, db, fake, _ = stale_env
    fake.states["team-eng"] = [s for s in fake.states["team-eng"] if s["type"] != "canceled"]
    cid = _seed_stale(db, "ENG-1", "stale_close")
    r = client.post(f"/api/candidates/{cid}/approve", json={"stale_action": "cancel"})
    assert r.status_code == 502
    assert "no canceled status" in r.json()["error"]
    assert db.get_candidate(cid)["status"] == "pending"
