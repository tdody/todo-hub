from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import FakeLinear
from todohub import capture, tools
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB


LABELS = ["Initech & Co", "Globex", "Globex Europe", "North Star"]
TUE = date(2026, 12, 22)  # Tuesday


def test_parse_shorthand_priority_tokens():
    title, prio, client, due = capture.parse_shorthand("Fix billing bug !1", LABELS, TUE)
    assert (title, prio, client, due) == ("Fix billing bug", 1, None, None)

    assert capture.parse_shorthand("!4 Clean logs", LABELS, TUE)[:2] == ("Clean logs", 4)
    # Invalid priorities stay in title untouched
    assert capture.parse_shorthand("Check !0 and !5 and foo!2", LABELS, TUE)[:2] == ("Check !0 and !5 and foo!2", 0)
    # Only the first recognized priority token is consumed
    assert capture.parse_shorthand("!2 Fix bug !3", LABELS, TUE)[:2] == ("Fix bug !3", 2)


def test_parse_shorthand_client_tokens():
    # Prefix match ignoring case, including labels with spaces & punctuation
    assert capture.parse_shorthand("Send Q1 deck #ini", LABELS, TUE) == ("Send Q1 deck", 0, "Initech & Co", None)
    assert capture.parse_shorthand("#NORTH Review contract", LABELS, TUE) == ("Review contract", 0, "North Star", None)
    # Exact match beats longer prefix ("Globex" vs "Globex Europe")
    assert capture.parse_shorthand("Sync #globex", LABELS, TUE) == ("Sync", 0, "Globex", None)
    # Ambiguous prefix stays in title
    assert capture.parse_shorthand("Sync #glob", LABELS, TUE) == ("Sync #glob", 0, None, None)
    # Non-matching tags (#123, bare #) stay in title
    assert capture.parse_shorthand("Fix issue #123 and #", LABELS, TUE) == ("Fix issue #123 and #", 0, None, None)


def test_parse_shorthand_due_date_tokens():
    assert capture.parse_shorthand("Ship report today", LABELS, TUE)[3] == "2026-12-22"
    assert capture.parse_shorthand("Ship report tomorrow", LABELS, TUE)[3] == "2026-12-23"
    # Upcoming weekday later this week (Tue -> Fri = +3d)
    assert capture.parse_shorthand("Send notes fri", LABELS, TUE) == ("Send notes", 0, None, "2026-12-25")
    # Same weekday moves to next week (+7d)
    assert capture.parse_shorthand("Standup Tuesday", LABELS, TUE) == ("Standup", 0, None, "2026-12-29")
    # Earlier weekday wraps to next week (Tue -> Mon = +6d)
    assert capture.parse_shorthand("Prep monday", LABELS, TUE) == ("Prep", 0, None, "2026-12-28")
    # Explicit ISO date
    assert capture.parse_shorthand("Renew contract 2027-01-15", LABELS, TUE) == ("Renew contract", 0, None, "2027-01-15")
    # Invalid ISO date and possessives stay in title
    assert capture.parse_shorthand("Review Friday's notes 2026-02-31", LABELS, TUE) == (
        "Review Friday's notes 2026-02-31", 0, None, None,
    )


def test_add_note_combines_shorthand_project_links_and_rejects_empty_title():
    settings = load_settings()
    db = DB(settings.db_path)
    db.set_meta("client_labels", LABELS)
    db.set_meta("projects", ["TodoHub", "Globex"])

    res = capture.add_note(
        db,
        "Todo-hub: ship shorthand #ini !2 fri https://example.com/spec\nDetails on line two",
        today=TUE,
    )
    assert res["status"] == "added"
    cand = db.get_candidate(res["id"])
    assert cand["title"] == "Todo-hub: ship shorthand"
    assert cand["priority"] == 2
    assert cand["client_label"] == "Initech & Co"
    assert cand["due_date"] == "2026-12-25"
    assert cand["project"] == "TodoHub"
    assert cand["why"] == "Details on line two"
    assert cand["source_url"] == "https://example.com/spec"

    # Shorthand-only with a URL uses the URL as title
    res_url = capture.add_note(db, "!1 #globex https://example.com/doc", today=TUE)
    cand_url = db.get_candidate(res_url["id"])
    assert cand_url["title"] == "https://example.com/doc" and cand_url["priority"] == 1 and cand_url["client_label"] == "Globex"

    # Shorthand-only with no title and no URL raises ToolError
    with pytest.raises(tools.ToolError, match="title"):
        capture.add_note(db, "!1 #globex today", today=TUE)


def test_capture_endpoint_applies_shorthand_without_llm():
    settings = load_settings()
    db = DB(settings.db_path)
    db.set_meta("client_labels", LABELS)
    launched = []
    app = create_app(settings, db, linear_factory=lambda: FakeLinear(), sweep_launcher=lambda args: launched.append(args))
    client = TestClient(app)

    r = client.post("/api/capture", json={"text": "Send forecast #ini !2 2026-12-30"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "note" and launched == []
    cand = body["candidate"]
    assert cand["title"] == "Send forecast"
    assert cand["client_label"] == "Initech & Co"
    assert cand["priority"] == 2
    assert cand["due_date"] == "2026-12-30"

    assert client.post("/api/capture", json={"text": "!1 #globex"}).status_code == 400
