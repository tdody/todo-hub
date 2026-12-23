from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import FakeLinear
from todohub import capture, tools
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB


LABELS = ["Initech & Co", "Globex", "Globex Europe", "North Star", "Café Nervosa"]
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
    # Separator and accent folding lets multi-word & accented labels match unambiguously
    assert capture.parse_shorthand("Renewal #globex-eu", LABELS, TUE) == ("Renewal", 0, "Globex Europe", None)
    assert capture.parse_shorthand("Renewal #globexe", LABELS, TUE) == ("Renewal", 0, "Globex Europe", None)
    assert capture.parse_shorthand("Invoice #north-star", LABELS, TUE) == ("Invoice", 0, "North Star", None)
    assert capture.parse_shorthand("Follow up #cafe", LABELS, TUE) == ("Follow up", 0, "Café Nervosa", None)
    # Exact match beats longer prefix ("Globex" vs "Globex Europe")
    assert capture.parse_shorthand("Sync #globex", LABELS, TUE) == ("Sync", 0, "Globex", None)
    # Ambiguous prefix and punctuation-only tokens stay in title
    assert capture.parse_shorthand("Sync #glob", LABELS, TUE) == ("Sync #glob", 0, None, None)
    assert capture.parse_shorthand("Keep #--- in title", LABELS, TUE) == ("Keep #--- in title", 0, None, None)
    # Non-matching tags (#123, bare #) stay in title
    assert capture.parse_shorthand("Fix issue #123 and #", LABELS, TUE) == ("Fix issue #123 and #", 0, None, None)
    # Only the first recognized client token is consumed
    assert capture.parse_shorthand("Sync #ini #north", LABELS, TUE) == ("Sync #north", 0, "Initech & Co", None)


def test_parse_shorthand_due_date_tokens():
    assert capture.parse_shorthand("Ship report today", LABELS, TUE) == ("Ship report", 0, None, "2026-12-22")
    assert capture.parse_shorthand("Ship report tomorrow", LABELS, TUE) == ("Ship report", 0, None, "2026-12-23")
    # Upcoming weekday later this week (Tue -> Fri = +3d)
    assert capture.parse_shorthand("Send notes fri", LABELS, TUE) == ("Send notes", 0, None, "2026-12-25")
    # Same weekday moves to next week (+7d)
    assert capture.parse_shorthand("Standup Tuesday", LABELS, TUE) == ("Standup", 0, None, "2026-12-29")
    # Earlier weekday wraps to next week (Tue -> Mon = +6d)
    assert capture.parse_shorthand("Prep monday", LABELS, TUE) == ("Prep", 0, None, "2026-12-28")
    # Leading and mixed edge shorthand runs work after sigil tokens are stripped
    assert capture.parse_shorthand("Ship report today !1", LABELS, TUE) == ("Ship report", 1, None, "2026-12-22")
    assert capture.parse_shorthand("!2 #ini fri Ship report", LABELS, TUE) == ("Ship report", 2, "Initech & Co", "2026-12-25")
    # Mid-sentence bare date words stay in prose titles; trailing shorthand wins over mid-sentence weekday
    assert capture.parse_shorthand("PR sat in review", LABELS, TUE) == ("PR sat in review", 0, None, None)
    assert capture.parse_shorthand("Prep for Friday readout", LABELS, TUE) == ("Prep for Friday readout", 0, None, None)
    assert capture.parse_shorthand("Schedule Monday call fri", LABELS, TUE) == ("Schedule Monday call", 0, None, "2026-12-25")
    # Explicit ISO date works anywhere, and only one due date is consumed
    assert capture.parse_shorthand("Renew contract 2027-01-15", LABELS, TUE) == ("Renew contract", 0, None, "2027-01-15")
    assert capture.parse_shorthand("Sync 2026-12-22 fri", LABELS, TUE) == ("Sync fri", 0, None, "2026-12-22")
    assert capture.parse_shorthand("Sync today fri", LABELS, TUE) == ("Sync today", 0, None, "2026-12-25")
    # Invalid ISO date and possessives stay in title
    assert capture.parse_shorthand("Review Friday's notes 2026-02-31", LABELS, TUE) == (
        "Review Friday's notes 2026-02-31", 0, None, None,
    )


def test_parse_shorthand_uses_local_today_when_omitted(monkeypatch):
    monkeypatch.setattr(tools, "today_local", lambda: TUE)
    assert capture.parse_shorthand("Send notes fri", LABELS) == ("Send notes", 0, None, "2026-12-25")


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

    # Shorthand-only with a URL uses the URL as title, and consumed #globex does not match project "Globex"
    res_url = capture.add_note(db, "!1 #globex https://example.com/doc", today=TUE)
    cand_url = db.get_candidate(res_url["id"])
    assert cand_url["title"] == "https://example.com/doc"
    assert cand_url["priority"] == 1
    assert cand_url["client_label"] == "Globex"
    assert cand_url["project"] is None

    # Plain note with consumed #globex also excludes "Globex" from project matching
    res_plain = capture.add_note(db, "Review contract #globex", today=TUE)
    cand_plain = db.get_candidate(res_plain["id"])
    assert cand_plain["title"] == "Review contract"
    assert cand_plain["client_label"] == "Globex"
    assert cand_plain["project"] is None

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
