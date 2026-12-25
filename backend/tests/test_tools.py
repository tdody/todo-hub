import pytest

from todohub import tools
from todohub.config import Settings, load_settings
from todohub.db import CARD_LIMIT_DETAIL, DB, KINDS


@pytest.fixture
def db():
    d = DB(load_settings().db_path)
    d.set_meta("client_labels", ["Initech & Co", "Globex"])
    d.set_meta("open_issue_identifiers", ["ENG-123"])
    return d


def add(db, **over):
    args = dict(source="slack", source_id="C1:1.0", title="Send Sam the Q1 review deck", signal="ask",
                why="Sam asked for it.", excerpt="can you send the file?",
                source_url="https://example.slack.com/archives/C1/p10")
    args.update(over)
    return tools.add_candidate(db, None, **args)


def test_add_and_dedup(db):
    assert add(db)["status"] == "added"
    assert add(db)["status"] == "already_in_queue"
    # same message, different task: allowed
    assert add(db, title="Book a review call")["status"] == "added"
    assert tools.is_seen(db, "slack", "C1:1.0") == {"seen": True}


def test_channel_is_the_slack_channel_or_the_title_of_the_meeting(db):
    for source, where in (("slack", "#support"), ("grain", "Globex weekly"), ("gmail", None)):
        r = add(db, source=source, source_id=f"{source}-1", channel="#support" if source == "slack" else "Globex weekly")
        assert db.get_candidate(r["id"])["channel"] == where


def test_normalizes_and_rejects_bad_fields(db):
    r = add(db, client_label="globex", due_date="next friday", priority=9,
            possible_duplicate="eng-1")
    c = db.get_candidate(r["id"])
    assert c["client_label"] == "Globex"
    assert c["due_date"] is None and c["priority"] == 0
    assert c["possible_duplicate"] is None
    assert c["source_url"] == "https://example.slack.com/archives/C1/p10"
    assert len(r["notes"]) == 3


def test_unknown_label_proposed_known_duplicate_kept(db):
    r = add(db, client_label="Acme", possible_duplicate="ENG-123")
    c = db.get_candidate(r["id"])
    assert c["client_label"] is None and c["new_client_label"] == "Acme" and c["possible_duplicate"] == "ENG-123"


def test_client_label_near_match_and_new_label(db):
    r = add(db, client_label="Globex, Inc.")
    c = db.get_candidate(r["id"])
    assert c["client_label"] == "Globex" and c["new_client_label"] is None
    assert r["notes"] == ["client_label 'Globex, Inc.' matched the label 'Globex'"]
    r = add(db, source_id="C1:2.0", client_label="Hooli")
    c = db.get_candidate(r["id"])
    assert c["client_label"] is None and c["new_client_label"] == "Hooli"
    assert r["notes"] == ["client_label 'Hooli' is not a label yet; proposed as a new client label"]


def test_a_name_that_matches_two_labels_gets_no_client(db):
    db.set_meta("client_labels", ["Globex", "Globex (Cypress)"])
    r = add(db, client_label="Globex Inc")
    c = db.get_candidate(r["id"])
    assert c["client_label"] is None and c["new_client_label"] is None
    assert r["notes"] == ["client_label 'Globex Inc' matches the labels 'Globex', 'Globex (Cypress)'; left empty"]


def test_no_new_client_label_without_the_label_list(db):
    db.set_meta("client_labels", [])
    r = add(db, client_label="Hooli")
    c = db.get_candidate(r["id"])
    assert c["client_label"] is None and c["new_client_label"] is None
    assert r["notes"] == ["client_label 'Hooli' left empty: no client labels are loaded"]


def test_team_is_one_of_your_other_teams_and_has_a_reason(db):
    db.set_meta("teams", [{"key": "ENG"}, {"key": "LEAD"}])      # your team first
    c = db.get_candidate(add(db, team="lead", team_reason="It names the people you review.")["id"])
    assert (c["team_key"], c["team_reason"]) == ("LEAD", "It names the people you review.")
    # Your own team is no recommendation, and a team that Settings does not list is left out.
    yours = add(db, source_id="C1:2.0", team="ENG", team_reason="Everyone can see it.")
    unlisted = add(db, source_id="C1:3.0", team="OPS", team_reason="It is about operations.")
    for r in (yours, unlisted):
        c = db.get_candidate(r["id"])
        assert (c["team_key"], c["team_reason"]) == (None, None)
    assert "notes" not in yours and unlisted["notes"] == ["team 'OPS' is not one of your teams; left empty"]


@pytest.mark.parametrize("field,value", [("source", "teams"), ("signal", "fyi"), ("title", "  "), ("source_id", "")])
def test_required_fields(db, field, value):
    with pytest.raises(tools.ToolError):
        add(db, **{field: value})


def test_mark_seen(db):
    assert tools.is_seen(db, "grain", "m1") == {"seen": False}
    tools.mark_seen(db, "grain", "m1")
    assert tools.is_seen(db, "grain", "m1") == {"seen": True}


def test_report_needs_run(db):
    with pytest.raises(tools.ToolError):
        tools.report_source_status(db, None, source="slack", ok=True, detail="fine")


def test_source_url_required_with_help(db):
    with pytest.raises(tools.ToolError, match="permalink"):
        add(db, source_url=None)
    with pytest.raises(tools.ToolError, match="resolve_urls"):
        add(db, source="grain", source_url="javascript:alert(1)")


def test_gmail_link_is_built(db):
    r = tools.add_candidate(db, None, source="gmail", source_id="18f2a", title="Reply to Robin", signal="ask",
                            why="w", excerpt="e", source_url="", gmail_account="me@example.com")
    assert db.get_candidate(r["id"])["source_url"] == \
        "https://mail.google.com/mail/u/me@example.com/#all/18f2a"


def test_gmail_link_without_an_account_opens_the_first_signed_in_one(db):
    r = tools.add_candidate(db, None, source="gmail", source_id="18f2b", title="Reply to Sam", signal="ask",
                            why="w", excerpt="e", source_url="", gmail_account="")
    assert db.get_candidate(r["id"])["source_url"] == "https://mail.google.com/mail/u/0/#all/18f2b"
    assert tools._source_link("gmail", "18f2c", None, "") == "https://mail.google.com/mail/u/0/#all/18f2c"


def test_links_cleaned(db):
    r = add(db, links=[
        {"url": "https://docs.google.com/d/1", "title": "Q1 review deck"},
        {"url": "https://docs.google.com/d/1", "title": "dup"},
        {"url": "https://example.slack.com/archives/C1/p10", "title": "same as source"},
        {"url": "http://insecure.example", "title": "x"},
        {"url": "https://github.com/acme/api/pull/812", "title": ""},
        "not a dict",
    ])
    assert db.get_candidate(r["id"])["links"] == [
        {"url": "https://docs.google.com/d/1", "title": "Q1 review deck"},
        {"url": "https://github.com/acme/api/pull/812", "title": "https://github.com/acme/api/pull/812"},
    ]
    assert len(r["notes"]) == 2


def test_subtasks_cleaned(db):
    r = add(db, subtasks=[{"title": "Pull the list", "due_date": "2026-11-05"}, {"title": " "},
                          "Send to Sam", {"title": "Book call", "due_date": "friday"}])
    assert db.get_candidate(r["id"])["subtasks"] == [
        {"title": "Pull the list", "due_date": "2026-11-05"},
        {"title": "Send to Sam", "due_date": None},
        {"title": "Book call", "due_date": None},
    ]
    many = add(db, title="Big", subtasks=[f"step {i}" for i in range(14)])
    assert len(db.get_candidate(many["id"])["subtasks"]) == 10


def test_steps_cleaned(db):
    r = add(db, steps=[" Outline the deck ", "", "Add the Q1 numbers"])
    assert db.get_candidate(r["id"])["steps"] == ["Outline the deck", "Add the Q1 numbers"]
    many = add(db, title="Big", steps=[f"step {i}" for i in range(14)])
    assert len(db.get_candidate(many["id"])["steps"]) == 10 and "kept the first 10 steps" in many["notes"]


def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE candidates (id INTEGER PRIMARY KEY, run_id INTEGER, source TEXT NOT NULL, "
                  "source_id TEXT NOT NULL, source_url TEXT, title TEXT NOT NULL, title_key TEXT NOT NULL, "
                  "signal TEXT NOT NULL, why TEXT, excerpt TEXT, who TEXT, client_label TEXT, due_date TEXT, "
                  "priority INTEGER NOT NULL DEFAULT 0, possible_duplicate TEXT, status TEXT NOT NULL DEFAULT 'pending', "
                  "linear_identifier TEXT, linear_url TEXT, created_at TEXT NOT NULL, decided_at TEXT, "
                  "UNIQUE (source, source_id, title_key))")
        c.execute("INSERT INTO candidates (source, source_id, title, title_key, signal, created_at) "
                  "VALUES ('slack', 'a', 'Old task', 'old task', 'ask', '2026-11-01T00:00:00+00:00')")
    old = DB(path).list_candidates()[0]
    assert old["links"] == [] and old["steps"] == [] and old["subtasks"] == []


def test_waiting_on_gets_a_followup_date(db):
    from datetime import date
    assert Settings().add_working_days(date(2026, 11, 6), 3) == date(2026, 11, 11)     # Fri + 3 working days = Wed
    r = add(db, title="Waiting on Sam: Q1 customer key", signal="waiting_on", asked_on="2026-11-05", settings=Settings())
    c = db.get_candidate(r["id"])
    assert c["kind"] == "waiting" and c["due_date"] == "2026-11-10"
    off = Settings(days_off=[{"start": "2026-11-09", "end": "2026-11-13"}])
    r = add(db, title="Waiting on Kim: the invoice", signal="waiting_on", asked_on="2026-11-05", settings=off)
    assert db.get_candidate(r["id"])["due_date"] == "2026-11-17"                 # Fri, then Mon and Tue after a week off
    r = add(db, title="Waiting on Mona: review", signal="waiting_on", due_date="2026-11-20")
    assert db.get_candidate(r["id"])["due_date"] == "2026-11-20"                 # a stated date wins


def test_propose_close_and_update(db):
    db.set_meta("open_issues", [{"identifier": "ENG-123", "title": "Pipeline audit"}])
    url = "https://example.slack.com/archives/C1/p11"
    r = tools.propose_close(db, None, source="slack", source_id="C1:2", source_url=url, target_issue="eng-123",
                            why="The client answered all four questions.", excerpt="answers attached")
    c = db.get_candidate(r["id"])
    assert c["kind"] == "close" and c["target_issue"] == "ENG-123" and c["title"] == "Close ENG-123: Pipeline audit"
    r = tools.propose_update(db, None, source="slack", source_id="C1:3", source_url=url, target_issue="ENG-123",
                             comment="Client moved the readout to Nov 12.", why="New date", excerpt="let's do the 12th")
    c = db.get_candidate(r["id"])
    assert c["kind"] == "comment" and c["comment"] == "Client moved the readout to Nov 12."
    with pytest.raises(tools.ToolError, match="not one of"):
        tools.propose_close(db, None, source="slack", source_id="C1:4", source_url=url, target_issue="ENG-1",
                            why="w", excerpt="e")
    with pytest.raises(tools.ToolError, match="comment is required"):
        tools.propose_update(db, None, source="slack", source_id="C1:5", source_url=url, target_issue="ENG-123",
                             comment=" ", why="w", excerpt="e")
    with pytest.raises(tools.ToolError, match="signal"):
        add(db, signal="done")


def test_propose_followup_validates_sources_due_date_and_dedup(db):
    from datetime import date

    today = date(2026, 12, 23)
    db.set_meta("open_issues", [
        {"identifier": "ENG-10", "title": "Waiting on Sam: lead export", "state_name": "Pending",
         "due_date": "2026-12-18", "client": "Globex"},
        {"identifier": "ENG-11", "title": "Waiting on Pat: contract", "state_name": "Pending",
         "due_date": "2026-12-23", "client": "Hooli"},
        {"identifier": "ENG-12", "title": "Waiting on Lee: future ask", "state_name": "Pending",
         "due_date": "2026-12-29", "client": None},
        {"identifier": "ENG-13", "title": "Active coding task", "state_name": "In Progress",
         "due_date": "2026-12-18", "client": None},
        {"identifier": "ENG-14", "title": "Waiting with no due date", "state_name": "Pending",
         "due_date": None, "client": None},
    ])
    slack_url = "https://example.slack.com/archives/C1/p11"

    # Rejects non-Slack/Gmail sources (Grain and manual have no thread to reply in)
    for bad_src in ("grain", "manual", "hubspot"):
        with pytest.raises(tools.ToolError, match="Slack and email"):
            tools.propose_followup(db, None, source=bad_src, source_id="m1", source_url="https://example.com/1",
                                   target_issue="ENG-10", reply_draft="Quick nudge!", why="Overdue", today=today)

    # Rejects non-waiting state, future due date, missing due date, empty draft
    with pytest.raises(tools.ToolError, match="not 'Pending'"):
        tools.propose_followup(db, None, source="slack", source_id="C1:1", source_url=slack_url,
                               target_issue="ENG-13", reply_draft="Ping", why="Overdue", today=today)
    with pytest.raises(tools.ToolError, match="not due|isn't due"):
        tools.propose_followup(db, None, source="slack", source_id="C1:1", source_url=slack_url,
                               target_issue="ENG-12", reply_draft="Ping", why="Not due", today=today)
    with pytest.raises(tools.ToolError, match="no follow-up due date"):
        tools.propose_followup(db, None, source="slack", source_id="C1:1", source_url=slack_url,
                               target_issue="ENG-14", reply_draft="Ping", why="No date", today=today)
    with pytest.raises(tools.ToolError, match="reply_draft is required"):
        tools.propose_followup(db, None, source="slack", source_id="C1:1", source_url=slack_url,
                               target_issue="ENG-10", reply_draft="   ", why="Overdue", today=today)

    # Overdue Slack waiting-on succeeds
    r1 = tools.propose_followup(
        db, None, source="slack", source_id="C1:10", source_url=slack_url,
        target_issue="ENG-10", reply_draft="Hey Sam, checking in on the lead export when you have a moment!",
        why="Due 2026-12-18 with no reply in the Slack thread.", today=today,
    )
    assert r1["status"] == "added"
    c1 = db.get_candidate(r1["id"])
    assert c1["kind"] == "followup" and c1["signal"] == "followup" and c1["category"] is None
    assert "followup" in KINDS
    assert c1["target_issue"] == "ENG-10" and c1["due_date"] == "2026-12-18"
    assert c1["client_label"] == "Globex" and c1["source_id"] == "C1:10#followup:2026-12-18"
    assert c1["reply_draft"] == "Hey Sam, checking in on the lead export when you have a moment!"

    # Partial unique index enforces at-most-one follow-up atomically at the DB layer even with a new source_id
    added_raw, cid_raw = db.add_candidate(
        None, source="gmail", source_id="different#followup:2026-12-18",
        source_url="https://mail.google.com/mail/u/0/#all/different",
        title="Follow up on ENG-10: another title", signal="followup",
        due_date="2026-12-18", kind="followup", target_issue="ENG-10", reply_draft="dup",
    )
    assert added_raw is False and cid_raw is None

    # At most one follow-up per issue per follow-up date (even with a different source_id, or after drop/approve)
    dup = tools.propose_followup(
        db, None, source="slack", source_id="C1:99", source_url=slack_url,
        target_issue="ENG-10", reply_draft="Second nudge", why="Still overdue", today=today,
    )
    assert dup == {"status": "already_in_queue"}
    db.decide(r1["id"], "dropped", drop_reason="other")
    dup_after_drop = tools.propose_followup(
        db, None, source="slack", source_id="C1:10", source_url=slack_url,
        target_issue="ENG-10", reply_draft="Third nudge", why="Still overdue", today=today,
    )
    assert dup_after_drop == {"status": "already_in_queue"}

    # Once the issue's due date advances to a new overdue follow-up date, a fresh follow-up is allowed
    db.set_meta("open_issues", [
        {"identifier": "ENG-10", "title": "Waiting on Sam: lead export", "state_name": "Pending",
         "due_date": "2026-12-22", "client": "Globex"},
        {"identifier": "ENG-11", "title": "Waiting on Pat: contract", "state_name": "Pending",
         "due_date": "2026-12-23", "client": "Hooli"},
    ])
    r_next = tools.propose_followup(
        db, None, source="slack", source_id="C1:10", source_url=slack_url,
        target_issue="ENG-10", reply_draft="Circling back once more on the lead export.",
        why="Due 2026-12-22 with no reply.", today=today,
    )
    assert r_next["status"] == "added" and db.get_candidate(r_next["id"])["due_date"] == "2026-12-22"

    # Due-today Gmail waiting-on builds a clean Gmail URL without the #followup suffix
    r_mail = tools.propose_followup(
        db, None, source="gmail", source_id="msg18a1b2c3", source_url="",
        target_issue="ENG-11", reply_draft="Hi Pat, quick nudge on the contract.",
        why="Due today with no reply.", gmail_account="ada@example.com", today=today,
    )
    c_mail = db.get_candidate(r_mail["id"])
    assert c_mail["source"] == "gmail" and c_mail["source_id"] == "msg18a1b2c3#followup:2026-12-23"
    assert c_mail["source_url"] == "https://mail.google.com/mail/u/ada@example.com/#all/msg18a1b2c3"


def test_hubspot_source(db):
    db.set_meta("open_issues", [{"identifier": "ENG-123", "title": "Count phone appends"}])
    url = "https://app.hubspot.com/contacts/6194453/record/0-5/479"
    r = add(db, source="hubspot", source_id="ticket:479", source_url=url, title="Count SecureOne phone appends")
    assert r["status"] == "added" and db.get_candidate(r["id"])["source"] == "hubspot"
    with pytest.raises(tools.ToolError, match="urlTemplate"):
        add(db, source="hubspot", source_id="note:120", source_url="")
    r = tools.propose_close(db, None, source="hubspot", source_id="ticket:479#closed", source_url=url,
                            target_issue="ENG-123", why="Ticket closed in HubSpot on 2026-08-31.", excerpt="Closed")
    assert db.get_candidate(r["id"])["kind"] == "close"


def test_today_is_in_the_macs_time_zone(monkeypatch):
    from datetime import date, datetime, timezone

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(tools, "datetime", Frozen)
    monkeypatch.setenv("TZ", "Pacific/Kiritimati")     # UTC+14
    assert tools.today_local() == date(2026, 12, 1)    # still Nov 30 in New York (07:00)


def test_the_card_limit_stops_the_sweep_and_no_source_is_read_to_the_end_after_it(db):
    run = db.start_run("schedule", "2026-12-06T10:00:00+00:00")
    tools.report_source_status(db, run, source="gmail", ok=True, detail="5 emails", items_scanned=5)   # before the limit

    def add(n):
        return tools.add_candidate(db, run, source="slack", source_id=f"C1:{n}", title=f"Ask {n}", signal="ask",
                                   why="w", excerpt="e", source_url=f"https://example.slack.com/archives/C1/p{n}",
                                   max_cards=2)

    assert [add(0)["status"], add(1)["status"]] == ["added", "added"]
    refused = add(2)
    assert refused["status"] == "limit" and "the next sweep reads on from here" in refused["notes"][0]
    assert db.count_candidates_for_run(run) == 2 and not db.is_seen("slack", "C1:2")       # read again next time
    tools.report_source_status(db, run, source="slack", ok=True, detail="done", items_scanned=9)
    tools.report_source_status(db, run, source="grain", ok=True, detail="2 meetings", items_scanned=2)
    tools.report_source_status(db, run, source="hubspot", ok=False, detail="Sign in again", items_scanned=None)
    by = {s["source"]: s for s in db.get_run(run, with_sources=True)["sources"]}
    assert by["gmail"]["detail"] == "5 emails"
    assert by["slack"]["detail"] == by["grain"]["detail"] == CARD_LIMIT_DETAIL and by["slack"]["ok"]
    assert by["hubspot"]["detail"] == "Sign in again" and not by["hubspot"]["ok"]     # a failure stays a failure
    db.finish_run(run, "ok", cost_usd=0.1, num_turns=3)
    assert db.last_ok_start("gmail") is not None and db.last_ok_start("slack") is None
    slack = db.source_overview(["slack"])[0]
    assert slack["stopped"] and slack["ok"] and slack["fail_streak"] == 0                  # not an error
    assert tools.add_candidate(db, None, source="slack", source_id="C1:3", title="Ask 3", signal="ask", why="w",
                               excerpt="e", source_url="https://example.slack.com/archives/C1/p3",
                               max_cards=2)["status"] == "added"                           # a capture has no limit


def test_the_card_limit_lets_an_item_finish_and_refuses_proposals(db):
    db.set_meta("open_issues", [{"identifier": "ENG-123", "title": "Rebin Globex grades"}])
    run = db.start_run("schedule", "2026-12-06T10:00:00+00:00")

    def add(sid, title, max_cards=1):
        return tools.add_candidate(db, run, source="slack", source_id=sid, title=title, signal="ask", why="w",
                                   excerpt="e", source_url="https://example.slack.com/archives/C1/p1", max_cards=max_cards)

    assert add("C1:1", "Send the deck")["status"] == "added"
    assert add("C1:1", "Book the room")["status"] == "added"      # the same message: never split, or the rest is lost
    assert add("C1:2", "Ask 3")["status"] == "limit"
    assert add("C1:3", "Ask 4", max_cards=-1)["status"] == "added"   # 0 or less: no limit
    assert tools.propose_update(db, run, source="slack", source_id="C1:9", source_url="https://example.slack.com/x",
                                target_issue="ENG-123", comment="New date", why="w", excerpt="e",
                                max_cards=1)["status"] == "limit"
    # A failure report for the stopped source replaces its row, but not the fact that the sweep stopped.
    tools.report_source_status(db, run, source="slack", ok=False, detail="Rate limited", items_scanned=None)
    tools.report_source_status(db, run, source="gmail", ok=True, detail="3 emails", items_scanned=3)
    by = {s["source"]: s for s in db.get_run(run, with_sources=True)["sources"]}
    assert by["gmail"]["detail"] == CARD_LIMIT_DETAIL and db.has_hit_card_limit(run)


def sweep_run(db, monkeypatch, hour, status, *cards, trigger="schedule", slack_ok=True):
    """A run at ``hour`` that adds a Slack card for each (source_id, title), then ends with ``status``."""
    monkeypatch.setattr("todohub.db.now_iso", lambda: f"2026-12-06T{hour:02}:00:00+00:00")
    run = db.start_run(trigger, "2026-12-06T06:00:00+00:00")
    for sid, title in cards:
        assert tools.add_candidate(db, run, source="slack", source_id=sid, title=title, signal="ask", why="w", excerpt="e",
                                   source_url="https://example.slack.com/archives/C1/p1")["status"] == "added"
    if status == "ok":
        tools.report_source_status(db, run, source="slack", ok=slack_ok, detail="", items_scanned=1)
    db.finish_run(run, status)
    return run


def test_the_item_that_a_sweep_stopped_in_is_read_again_until_a_full_read(db, monkeypatch):
    sweep_run(db, monkeypatch, 8, "error", ("C1:1", "Send the deck"), ("C1:2", "Book the room"), ("C1:2", "Invite Sam"))
    db.add_candidate(1, source="linear", source_id="stale:ENG-9:w", title="Stale", signal="done", kind="stale")
    db.decide(db.list_candidates()[-1]["id"], "dropped", drop_reason="noise")
    assert tools.is_seen(db, "slack", "C1:1") == {"seen": True}       # the sweep went on to the next item
    again = tools.is_seen(db, "slack", "C1:2")
    assert again["seen"] is False and again["cards"] == ["Book the room", "Invite Sam"]
    assert "do not add them again" in again["notes"][0]
    assert tools.is_seen(db, "slack", "C1:3") == {"seen": False}      # never read: no card to name

    sweep_run(db, monkeypatch, 9, "ok", trigger="plan")               # not a sweep
    sweep_run(db, monkeypatch, 10, "ok", slack_ok=False)              # Slack failed: not read
    assert tools.is_seen(db, "slack", "C1:2")["seen"] is False
    sweep_run(db, monkeypatch, 12, "ok")                              # Slack read to the end, with no call for the item
    assert tools.is_seen(db, "slack", "C1:2") == {"seen": True}


def test_an_item_is_seen_once_its_other_tasks_are_cards_or_it_has_none(db, monkeypatch):
    sweep_run(db, monkeypatch, 8, "error", ("C1:1", "Send the deck"))
    sweep_run(db, monkeypatch, 10, "error", ("C1:1", "Book the room"), ("C1:2", "Invite Sam"))
    assert tools.is_seen(db, "slack", "C1:1") == {"seen": True}
    tools.mark_seen(db, "slack", "C1:2")                              # read again: no other task
    assert tools.is_seen(db, "slack", "C1:2") == {"seen": True}


def test_the_items_of_an_existing_database_stay_seen(db, monkeypatch):
    sweep_run(db, monkeypatch, 8, "error", ("C1:1", "Send the deck"))
    with db.connect() as c:                                           # as before TodoHub kept this mark
        c.execute("DELETE FROM meta WHERE key = 'items_seen_through_run'")
    db = DB(db.path)
    assert tools.is_seen(db, "slack", "C1:1") == {"seen": True}
    sweep_run(db, monkeypatch, 10, "error", ("C1:2", "Book the room"))
    assert tools.is_seen(DB(db.path), "slack", "C1:2")["seen"] is False
