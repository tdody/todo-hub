from datetime import date, datetime

from todohub import stats, tools
from todohub.config import load_settings
from todohub.db import DB
from todohub.sweep import feedback_section


def test_approval_rate_by_week_and_source():
    today = date(2026, 11, 4)          # a Wednesday
    decisions = [
        {"source": "slack", "status": "approved", "drop_reason": None, "decided_at": "2026-11-03T15:00:00+00:00"},
        {"source": "slack", "status": "dropped", "drop_reason": "noise", "decided_at": "2026-11-02T15:00:00+00:00"},
        {"source": "grain", "status": "approved", "drop_reason": None, "decided_at": "2026-11-02T15:00:00+00:00"},
        # Sunday 11pm in New York is still last week, though it's Monday in UTC
        {"source": "slack", "status": "dropped", "drop_reason": "not_mine", "decided_at": "2026-11-02T04:00:00+00:00"},
    ]
    out = stats.approval_rate(decisions, weeks=2, today=today)
    this, last = out["weeks"][1], out["weeks"][0]
    assert this["week"] == "2026-11-02" and last["week"] == "2026-10-26"
    assert this["sources"]["slack"] == {"approved": 1, "dropped": 1, "rate": 0.5}
    assert this["sources"]["all"]["rate"] == round(2 / 3, 3)
    assert last["sources"]["slack"]["rate"] == 0.0
    assert last["sources"]["grain"]["rate"] is None          # no decisions: no rate
    assert out["drop_reasons"] == {"noise": 1, "not_mine": 1}


def test_balance_client_share():
    today = date(2026, 11, 4)
    done = [
        {"list": "client", "completed_at": "2026-11-03T12:00:00Z"},
        {"list": "internal", "completed_at": "2026-11-02T12:00:00Z"},
        {"list": "internal", "completed_at": "2026-11-03T12:00:00Z"},
        {"list": "client", "completed_at": "2026-10-01T12:00:00Z"},   # too old
    ]
    out = stats.balance(done, weeks=2, today=today, target=0.5)
    assert out["weeks"][1] == {"week": "2026-11-02", "client": 1, "internal": 2, "client_share": 0.333}
    assert out["weeks"][0]["client_share"] is None and out["target"] == 0.5


def test_issue_counts():
    def issue(created, state="unstarted", completed=None, canceled=None, due=None):
        return {"createdAt": created, "completedAt": completed, "canceledAt": canceled, "state": {"type": state}, "dueDate": due}
    issues = [
        issue("2026-09-01T12:00:00Z"),                                                       # opened before, still open
        issue("2026-10-27T12:00:00Z", "completed", completed="2026-11-02T03:30:00Z", due="2026-11-01"),   # Sunday night in New York: on its due date
        issue("2026-10-28T12:00:00Z", "completed", completed="2026-11-02T05:30:00Z", due="2026-11-01"),   # Monday, half past midnight: one day late
        issue("2026-10-29T12:00:00Z", "canceled", canceled="2026-11-03T12:00:00Z"),          # not opened, open until canceled
        issue("2026-11-02T04:30:00Z", "duplicate", canceled="2026-11-03T12:00:00Z"),         # created on Sunday night
        issue("2026-11-02T05:30:00Z", "backlog"),                                            # created on Monday
    ]
    assert stats.issue_counts(issues, weeks=3, today=date(2026, 11, 4)) == {"weeks": [
        {"week": "2026-10-19", "opened": 0, "closed": 0, "still_open": 1, "close_days": [], "due_closed": 0, "on_time": 0},
        {"week": "2026-10-26", "opened": 2, "closed": 1, "still_open": 4, "close_days": [5.6], "due_closed": 1, "on_time": 1},
        {"week": "2026-11-02", "opened": 1, "closed": 1, "still_open": 2, "close_days": [4.7], "due_closed": 1, "on_time": 0},
    ]}


def test_by_list_counts_all_and_each_list():
    items = [{"list": "client"}, {"list": "internal"}, {"list": "internal"}]
    assert stats.by_list(items, len) == {"all": 3, "client": 1, "internal": 2}


def test_approval_rate_leaves_out_decisions_after_the_last_week():
    decisions = [
        {"source": "slack", "signal": "ask", "status": "dropped", "drop_reason": "noise", "decided_at": "2026-10-27T15:00:00+00:00"},
        {"source": "gmail", "signal": "mention", "status": "dropped", "drop_reason": "not_mine", "decided_at": "2026-11-03T15:00:00+00:00"},
    ]
    out = stats.approval_rate(decisions, weeks=1, today=date(2026, 10, 28))
    assert out["drop_reasons"] == {"noise": 1} and set(out["weeks"][0]["sources"]) == {"slack", "all"}
    assert out["signals"] == [
        {"signal": "ask", "approved": 0, "dropped": 1, "rate": 0.0, "top_drop_reason": "noise", "drop_reasons": {"noise": 1}},
    ]


def test_approval_rate_by_signal():
    today = date(2026, 11, 4)
    assert stats.approval_rate([], weeks=8, today=today)["signals"] == []
    decisions = [
        # ask: 2 approved (including mixed-case/padded signal), 1 dropped (already_done) -> 66.7%
        {"source": "slack", "signal": "ask", "status": "approved", "drop_reason": None, "decided_at": "2026-11-03T15:00:00+00:00"},
        {"source": "gmail", "signal": " Ask ", "status": "approved", "drop_reason": None, "decided_at": "2026-10-28T15:00:00+00:00"},
        {"source": "slack", "signal": "ask", "status": "dropped", "drop_reason": "already_done", "decided_at": "2026-11-02T15:00:00+00:00"},
        # mention: 1 approved, 3 dropped (2 noise, 1 not_mine) -> 25%, most dropped so first
        {"source": "slack", "signal": "mention", "status": "approved", "drop_reason": None, "decided_at": "2026-11-03T15:00:00+00:00"},
        {"source": "slack", "signal": "mention", "status": "dropped", "drop_reason": "noise", "decided_at": "2026-11-03T15:00:00+00:00"},
        {"source": "slack", "signal": "mention", "status": "dropped", "drop_reason": "noise", "decided_at": "2026-10-29T15:00:00+00:00"},
        {"source": "slack", "signal": "mention", "status": "dropped", "drop_reason": "not_mine", "decided_at": "2026-10-27T15:00:00+00:00"},
        # 0-drop signals test -approved then signal-name tie-breaking: action_item (2), review_request (1), waiting_on (1)
        {"source": "grain", "signal": "action_item", "status": "approved", "drop_reason": None, "decided_at": "2026-11-03T15:00:00+00:00"},
        {"source": "grain", "signal": "action_item", "status": "approved", "drop_reason": None, "decided_at": "2026-11-02T15:00:00+00:00"},
        {"source": "slack", "signal": "waiting_on", "status": "approved", "drop_reason": None, "decided_at": "2026-11-03T15:00:00+00:00"},
        {"source": "github", "signal": "review_request", "status": "approved", "drop_reason": None, "decided_at": "2026-11-03T15:00:00+00:00"},
        # deadline: 0 approved, 2 dropped (tie: not_mine vs duplicate -> alphabetical 'duplicate')
        {"source": "gmail", "signal": "deadline", "status": "dropped", "drop_reason": "not_mine", "decided_at": "2026-11-03T15:00:00+00:00"},
        {"source": "gmail", "signal": "deadline", "status": "dropped", "drop_reason": "duplicate", "decided_at": "2026-11-03T15:00:00+00:00"},
        # commitment: 0 approved, 1 dropped with drop_reason=None -> 'other'; ties ask on 1 drop, lower rate -> before ask
        {"source": "slack", "signal": "commitment", "status": "dropped", "drop_reason": None, "decided_at": "2026-11-03T15:00:00+00:00"},
        # out of window and missing signal: ignored by signals breakdown
        {"source": "slack", "signal": "meeting_prep", "status": "dropped", "drop_reason": "noise", "decided_at": "2026-10-01T15:00:00+00:00"},
        {"source": "slack", "status": "approved", "drop_reason": None, "decided_at": "2026-11-03T15:00:00+00:00"},
    ]
    out = stats.approval_rate(decisions, weeks=2, today=today)
    assert out["signals"] == [
        {"signal": "mention", "approved": 1, "dropped": 3, "rate": 0.25, "top_drop_reason": "noise", "drop_reasons": {"noise": 2, "not_mine": 1}},
        {"signal": "deadline", "approved": 0, "dropped": 2, "rate": 0.0, "top_drop_reason": "duplicate", "drop_reasons": {"not_mine": 1, "duplicate": 1}},
        {"signal": "commitment", "approved": 0, "dropped": 1, "rate": 0.0, "top_drop_reason": "other", "drop_reasons": {"other": 1}},
        {"signal": "ask", "approved": 2, "dropped": 1, "rate": 0.667, "top_drop_reason": "already_done", "drop_reasons": {"already_done": 1}},
        {"signal": "action_item", "approved": 2, "dropped": 0, "rate": 1.0, "top_drop_reason": None, "drop_reasons": {}},
        {"signal": "review_request", "approved": 1, "dropped": 0, "rate": 1.0, "top_drop_reason": None, "drop_reasons": {}},
        {"signal": "waiting_on", "approved": 1, "dropped": 0, "rate": 1.0, "top_drop_reason": None, "drop_reasons": {}},
    ]


def test_drop_reasons_feed_the_prompt():
    db = DB(load_settings().db_path)
    for i, (status, reason) in enumerate([("approved", None), ("dropped", "already_done"), ("pending", None)]):
        r = tools.add_candidate(db, None, source="slack", source_id=f"C:{i}", title=f"Task {i}", signal="ask",
                                why="w", excerpt="e", source_url=f"https://x.slack.com/archives/C/p{i}")
        if status != "pending":
            db.decide(r["id"], status, drop_reason=reason)
    text = feedback_section(db.recent_decisions())
    assert "Kept:\n  - [slack, ask] Task 0" in text
    assert "Task 1 (dropped: already done)" in text and "Task 2" not in text
    assert feedback_section({"approved": [], "dropped": []}) == "(no decisions yet)"


def test_a_delegated_drop_counts_as_kept_in_insights_and_the_digest():
    from todohub import digest
    db = DB(load_settings().db_path)
    for i, reason in enumerate(["delegated"] * 4 + ["noise"]):
        r = tools.add_candidate(db, None, source="slack", source_id=f"C:{i}", title=f"Task {i}", signal="ask",
                                why="w", excerpt="e", source_url=f"https://x.slack.com/archives/C/p{i}")
        db.decide(r["id"], "dropped", drop_reason=reason)
    decisions = db.decisions_since("2026-01-01T00:00:00+00:00")
    rate = stats.approval_rate(decisions, weeks=1)
    assert rate["weeks"][0]["sources"]["slack"] == {"approved": 4, "dropped": 1, "rate": 0.8}
    assert rate["drop_reasons"] == {"noise": 1}
    assert rate["signals"] == [
        {"signal": "ask", "approved": 4, "dropped": 1, "rate": 0.8, "top_drop_reason": "noise", "drop_reasons": {"noise": 1}},
    ]
    d = digest.build(week_offset=0, completed=[], open_issues=[], slips={"slips": {}, "checked": 0, "error": None},
                     decisions=decisions, runs=[], target=0.5, sources=["slack"])
    assert d["inbox"]["noisy"] is None and not any("Mute" in r["text"] for r in d["recommendations"])


def test_weekly_digest():
    from datetime import date
    from todohub import digest
    today = date(2026, 11, 5)          # a Thursday; the week starts Mon Nov 2
    def issue(ident, lst, completed=None, due=None, client=None):
        return {"identifier": ident, "title": f"T {ident}", "client": client, "url": f"u/{ident}", "list": lst,
                "due_date": due, "completed_at": completed}
    completed = [issue("A-1", "client", "2026-11-03T15:00:00Z", client="Globex"),
                 issue("A-2", "internal", "2026-11-04T15:00:00Z"), issue("A-3", "internal", "2026-11-05T15:00:00Z"),
                 issue("A-4", "internal", "2026-11-05T16:00:00Z"),
                 issue("A-5", "internal", "2026-10-28T15:00:00Z")]           # last week
    open_issues = [issue("B-1", "client", due="2026-11-01", client="Globex"), issue("B-2", "internal", due="2026-11-09")]
    slips = {"slips": {"x": {"identifier": "B-1", "title": "T", "client": "Globex", "url": "u/B-1", "count": 3, "days": 9,
                             "due_date": "2026-11-01"},
                       "y": {"identifier": "B-2", "title": "T", "client": None, "url": "u/B-2", "count": 1, "days": 2,
                             "due_date": "2026-11-09"}}, "checked": 2, "error": None}
    decisions = ([{"source": "gmail", "status": "dropped", "decided_at": "2026-11-03T15:00:00Z"}] * 5
                 + [{"source": "gmail", "status": "approved", "decided_at": "2026-11-03T15:00:00Z"}]
                 + [{"source": "slack", "status": "approved", "decided_at": "2026-11-04T15:00:00Z"}]
                 + [{"source": "slack", "status": "dropped", "decided_at": "2026-10-29T15:00:00Z"}])  # last week
    runs = [{"trigger": "schedule", "started_at": "2026-11-03T13:00:00Z", "cost_usd": 0.4},
            {"trigger": "capture", "started_at": "2026-11-03T14:00:00Z", "cost_usd": 0.1},
            {"trigger": "schedule", "started_at": "2026-10-30T13:00:00Z", "cost_usd": 0.5}]
    d = digest.build(week_offset=0, completed=completed, open_issues=open_issues, slips=slips,
                     decisions=decisions, runs=runs, today=today, target=0.5, sources=["gmail", "slack"])
    assert d["week"] == "2026-11-02" and d["week_end"] == "2026-11-08" and d["current"]
    assert d["closed"] == {"total": 4, "client": 1, "internal": 3, "client_share": 0.25, "prev_total": 1, "target": 0.5}
    assert d["headline"] == "4 issues closed. Client work fell behind."
    assert [w["identifier"] for w in d["wins"]] == ["A-4", "A-3", "A-2", "A-1"]
    assert [s["identifier"] for s in d["slipping"]] == ["B-1"]
    assert [o["identifier"] for o in d["overdue"]] == ["B-1"]
    assert d["inbox"] == {"approved": 2, "dropped": 5, "noisy": "Gmail",
                          "by_source": {"Gmail": {"approved": 1, "dropped": 5}, "Slack": {"approved": 1, "dropped": 0}}}
    assert d["sweeps"] == {"runs": 1, "cost_usd": 0.4}
    recs = d["recommendations"]
    assert len(recs) == 3 and recs[0]["url"] == "u/B-1" and "pushed 3 times (9 days)" in recs[0]["text"]
    assert recs[1]["tab"] == "client" and "25%" in recs[1]["text"]
    assert recs[2]["tab"] == "client" and "1 open issue is overdue. Re-date or close it." in recs[2]["text"]
    assert recs[2]["issues"] == ["B-1"] and recs[2]["label"] == "Show B-1"

    last = digest.build(week_offset=1, completed=completed, open_issues=open_issues, slips=slips,
                        decisions=decisions, runs=runs, today=today, target=0.5, sources=["gmail", "slack"])
    assert last["week"] == "2026-10-26" and not last["current"]
    assert last["closed"]["total"] == 1 and last["headline"] == "1 issue closed."
    assert last["inbox"]["dropped"] == 1 and last["sweeps"]["runs"] == 1


def test_digest_without_a_target_says_nothing_of_the_balance():
    from todohub import digest
    def issue(ident, lst):
        return {"identifier": ident, "title": "T", "client": None, "url": "u", "list": lst, "due_date": "2026-11-01",
                "completed_at": "2026-11-03T15:00:00Z"}
    done = [issue(f"A-{n}", "client") for n in range(4)]
    args = dict(week_offset=0, completed=done, open_issues=[issue("B-1", "internal")], slips={"slips": {}},
                decisions=[], runs=[], sources=[], today=date(2026, 11, 5))
    d = digest.build(**args, target=0.5)
    assert d["headline"] == "4 issues closed. Internal work fell behind."
    assert any(r["label"] == "Show internal work" and r["tab"] == "internal" for r in d["recommendations"])
    assert any(r["label"] == "Show B-1" for r in d["recommendations"])
    d = digest.build(**args, target=None)
    assert d["headline"] == "4 issues closed." and not any("work" in r["label"] for r in d["recommendations"])


def test_digest_names_hubspot_and_suggests_nothing_for_a_source_that_is_off():
    from todohub import digest
    decisions = [{"source": "hubspot", "status": "dropped", "decided_at": "2026-11-03T15:00:00Z"}] * 5
    args = dict(week_offset=0, completed=[], open_issues=[], slips={"slips": {}, "checked": 0, "error": None},
                decisions=decisions, runs=[], today=date(2026, 11, 5), target=0.5)
    d = digest.build(**args, sources=["hubspot"])
    assert d["inbox"]["by_source"] == {"HubSpot": {"approved": 0, "dropped": 5}}
    assert "HubSpot: you dropped 5 of 5" in d["recommendations"][0]["text"]
    off = digest.build(**args, sources=["slack"])
    assert off["recommendations"] == [] and off["inbox"]["by_source"] == d["inbox"]["by_source"]     # the count stays


def test_local_tz_reads_the_localtime_link(tmp_path, monkeypatch):
    (tmp_path / "zoneinfo").symlink_to(tmp_path / "zoneinfo.default")    # as /var/db/timezone/zoneinfo
    link = tmp_path / "localtime"
    link.symlink_to(tmp_path / "zoneinfo" / "America" / "Chicago")
    monkeypatch.delenv("TZ", raising=False)
    monkeypatch.setattr(stats, "LOCALTIME", str(link))
    assert stats.local_tz().key == "America/Chicago"


def test_local_tz_prefers_the_tz_variable(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Paris")
    monkeypatch.setattr(stats, "LOCALTIME", "/nonexistent")
    assert stats.local_tz().key == "Europe/Paris"


def test_weeks_follow_the_macs_time_zone(monkeypatch):
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    assert stats.local_date("2026-11-30T07:00:00Z") == date(2026, 11, 29)    # Sunday 11 PM in LA, Monday in New York
    assert stats.week_start(stats.local_date("2026-11-30T07:00:00Z")) == date(2026, 11, 23)


def test_sky_groups_issues_and_pull_requests():
    def issue(ident, client=None, project=None, at="2026-11-12T15:00:00Z", priority=2):
        return {"identifier": ident, "title": f"Title {ident}", "client": client, "project": project, "completed_at": at,
                "priority": priority}
    def pr(repo, number, refs=(), at="2026-11-12T16:00:00Z", lines=120):
        return {"repo": repo, "number": number, "title": f"PR {number}", "merged_at": at, "lines": lines, "refs": list(refs)}
    closed = [issue("ENG-1", client="Globex", project="Forecast models"), issue("ENG-2", project="Forecast models", at="2026-11-12T14:00:00Z"),
              issue("ENG-3")]
    prs = [pr("acme/models", 81, ["ENG-2"]),                    # names a closed issue: its group
           pr("acme/models", 82, ["ENG-3"]),                    # names an issue with no project: no group
           pr("acme/todo-hub", 140),                            # the repo's name matches a project
           pr("acme/todo-hub", 141, ["ENG-9", "ENG-1"]),        # the closed issue it names wins over the repo's project
           pr("acme/periscope", 7, at="2026-11-12T13:00:00Z")]  # else the repo is the group
    stars = stats.sky(closed, prs, ["Forecast models", "TodoHub"])
    assert [(s["kind"], s["ref"], s["group"]) for s in stars] == [
        ("merged", "periscope #7", "periscope"), ("closed", "ENG-2", "Forecast models"), ("closed", "ENG-1", "Globex"),
        ("closed", "ENG-3", None), ("merged", "models #81", "Forecast models"), ("merged", "models #82", None),
        ("merged", "todo-hub #140", "TodoHub"), ("merged", "todo-hub #141", "Globex")]      # a client wins over a project
    assert stars[1] == {"kind": "closed", "group": "Forecast models", "at": "2026-11-12T14:00:00Z", "ref": "ENG-2",
                        "title": "Title ENG-2", "weight": 2}
    assert stars[0]["weight"] == 120


def test_last_touched_counts_only_my_work_before_today():
    before = datetime(2026, 12, 8, tzinfo=stats.local_tz())          # Tuesday's midnight in New York
    h = lambda at, who="me", **change: {"createdAt": at, "actor": {"id": who} if who else None, **change}
    c = lambda at, who="me": {"createdAt": at, "user": {"id": who}}
    node = lambda ident, history=(), comments=(): {"id": f"id-{ident}", "identifier": ident,
                                                    "history": {"nodes": list(history)}, "comments": {"nodes": list(comments)}}
    data = {"issues": {"nodes": [
        node("ENG-427", [h("2026-12-07T23:31:00.000Z", toStateId="s-ip")]),                        # Mon 6:31 PM
        node("ENG-418", [h("2026-12-07T20:10:00.000Z", toTitle="Fix the export"),                  # Mon 3:10 PM
                         h("2026-12-07T23:45:00.000Z", fromDueDate="2026-12-08", toDueDate="2026-12-10")],   # Set due: planning
             [c("2026-12-08T02:00:00.000Z", "jordan")]),                                           # a teammate, 9 PM
        node("ENG-433", [h("2026-12-08T13:00:00.000Z", toStateId="s-rev")],                        # Tue 8 AM: today
             [c("2026-12-07T15:05:00.000Z")]),                                                     # Mon 10:05 AM
        node("ENG-421", [h("2026-12-07T19:00:00.000Z", None, toStateId="s-ip"),                    # an integration
                         h("2026-12-07T18:20:00.000Z", fromDueDate="2026-12-07", toDueDate="2026-12-09", toStateId="s-ip")]),
        node("ENG-409"),
    ]}}
    out = stats.last_touched(data, before, "me")
    assert [i["identifier"] for i in out] == ["ENG-409", "ENG-433", "ENG-421", "ENG-418", "ENG-427"]
    assert [i["touched_at"] for i in out] == [None, "2026-12-07T15:05:00.000Z", "2026-12-07T18:20:00.000Z",
                                              "2026-12-07T20:10:00.000Z", "2026-12-07T23:31:00.000Z"]
    assert out[0]["id"] == "id-ENG-409"


def test_a_due_date_entry_that_changes_anything_else_is_work():
    before = datetime(2026, 12, 8, tzinfo=stats.local_tz())
    due = {"fromDueDate": "2026-12-08", "toDueDate": "2026-12-10"}
    node = lambda ident, **change: {"id": ident, "identifier": ident, "comments": {"nodes": []}, "history": {"nodes": [
        {"createdAt": "2026-12-07T12:00:00.000Z", "actor": {"id": "me"}, **due, **change}]}}
    changes = {"ENG-1": {"toPriority": 0}, "ENG-2": {"toTitle": "New"}, "ENG-3": {"updatedDescription": True},
               "ENG-4": {"addedLabelIds": ["l"]}, "ENG-5": {"toEstimate": 0}, "ENG-6": {"toAssigneeId": "u"},
               "ENG-7": {}, "ENG-8": {"toPriority": None, "updatedDescription": False, "addedLabelIds": [], "removedLabelIds": []}}
    data = {"issues": {"nodes": [node(i, **c) for i, c in changes.items()]}}
    touched = {i["identifier"]: i["touched_at"] is not None for i in stats.last_touched(data, before, "me")}
    assert touched == {"ENG-1": True, "ENG-2": True, "ENG-3": True, "ENG-4": True, "ENG-5": True, "ENG-6": True,
                       "ENG-7": False, "ENG-8": False}


def test_a_captured_message_that_a_sweep_had_read_is_a_miss():
    db = DB(load_settings().db_path)

    def run(trigger, at, since="2026-11-02T08:00:00+00:00", ok=True):
        rid = db.start_run(trigger, since)
        for source in ("slack", "gmail", "grain") if trigger == "schedule" else ():
            db.report_source_status(rid, source, ok, "", 1)
        db.finish_run(rid, "ok")
        with db.connect() as c:
            c.execute("UPDATE runs SET started_at = ?, finished_at = ? WHERE id = ?", (at, at, rid))
        return rid

    def card(rid, source, source_id, title, **decided):
        r = tools.add_candidate(db, rid, source=source, source_id=source_id, title=title, signal="ask", why="Sam\nasks.",
                                excerpt="e", source_url="https://x.example.com/1")
        if decided:
            db.decide(r["id"], **decided)

    def slack(at):
        return f"C1:{int(datetime.fromisoformat(at).timestamp())}.000100"

    def gmail(at):
        return f"{int(datetime.fromisoformat(at).timestamp() * 1000) << 20:016x}"

    sweep = run("schedule", "2026-11-03T12:00:00+00:00")
    card(sweep, "grain", "meet-1", "Send the notes")
    db.mark_seen("grain", "meet-2")
    with db.connect() as c:
        c.execute("UPDATE candidates SET created_at = '2026-11-03T12:00:00+00:00'")
        c.execute("UPDATE seen SET seen_at = '2026-11-03T12:00:00+00:00'")
    run("schedule", "2026-11-03T16:00:00+00:00", ok=False)                 # read nothing
    for source, source_id, title, decided in [
        ("slack", slack("2026-11-03T09:00:00+00:00"), "Read in Slack", {"status": "approved"}),
        ("slack", slack("2026-11-03T13:00:00+00:00"), "Newer than the last read", {}),
        ("slack", slack("2026-11-01T09:00:00+00:00"), "Older than the first read", {}),
        ("slack", slack("2026-11-03T10:00:00+00:00"), "No task", {"status": "dropped", "drop_reason": "noise"}),
        ("gmail", gmail("2026-11-03T09:00:00+00:00"), "Read in Gmail", {"status": "dropped", "drop_reason": "delegated"}),
        ("gmail", gmail("2026-11-03T13:00:00+00:00"), "Newer email", {}),
        ("grain", "meet-1#2", "Read in a meeting with a card", {}),
        ("grain", "meet-2", "Read in a meeting with no card", {}),
        ("grain", "meet-3", "Meeting never read", {}),
    ]:
        rid = run("capture", "2026-11-03T17:00:00+00:00")
        card(rid, source, source_id, title, **decided)
        if title == "Read in Slack":
            card(rid, source, source_id + "#2", "A second task of the same message")
    card(None, "manual", "manual:1", "A typed note")
    missed = db.missed()
    assert [m["title"] for m in missed] == [
        "Read in a meeting with no card", "Read in a meeting with a card", "Read in Gmail", "Read in Slack"]
    assert "Missed:\n  - [grain, ask] Read in a meeting with no card (Sam asks.)" in feedback_section(db.recent_decisions())

    week = stats.approval_rate(missed, weeks=1, today=date(2026, 11, 4))["weeks"][0]
    assert week["missed"] == {"grain": 2, "gmail": 1, "slack": 1, "all": 4}
    assert week["sources"]["all"] == {"approved": 0, "dropped": 0, "rate": None}          # the rate does not change
