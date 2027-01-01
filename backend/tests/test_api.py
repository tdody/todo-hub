import dataclasses
import sqlite3
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from todohub import tools
from todohub.api import PREVIEW_DESCRIPTION, create_app, issue_description
from todohub.capture import named_project
from todohub.config import Settings, load_settings
from todohub.db import DB
from todohub.linear import LinearError
from conftest import FakeLinear, make_issue


@pytest.fixture
def env():
    settings = load_settings()
    db = DB(settings.db_path)
    db.set_meta("client_labels", ["Initech & Co", "Globex"])
    fake = FakeLinear()
    launched = []
    app = create_app(settings, db, linear_factory=lambda: fake, sweep_launcher=lambda args: launched.append(args))
    return TestClient(app), db, fake, launched


def seed(db, **over):
    args = dict(source="slack", source_id="C1:1.0", title="Send Sam the Q1 review deck", signal="ask",
                why="Sam asked for it.", excerpt="can you send\nthe file?", who="Sam",
                source_url="https://example.slack.com/archives/C1/p1", client_label="Initech & Co")
    args.update(over)
    return tools.add_candidate(db, None, **args)["id"]


def test_approve_creates_linear_issue(env):
    client, db, fake, _ = env
    cid = seed(db)
    r = client.post(f"/api/candidates/{cid}/approve", json={"title": "Send Sam the review deck", "due_date": "2026-11-07"})
    assert r.status_code == 200, r.text
    created = fake.created[0]
    assert created["title"] == "Send Sam the review deck"
    assert created["state_id"] == "s-Todo" and created["assignee_id"] == "me"
    assert created["label_ids"] == ["l-Initech & Co"]
    assert created["priority"] == 4          # default for "no priority"
    assert created["due_date"] == "2026-11-07"
    assert "> the file?" in created["description"] and "[Slack message](https://" in created["description"]
    assert r.json()["candidate"]["linear_identifier"] == "ENG-99"
    assert client.get("/api/candidates").json() == []
    assert client.post(f"/api/candidates/{cid}/approve").status_code == 409


def test_approve_attaches_links_and_creates_subtasks(env):
    client, db, fake, _ = env
    cid = seed(db, links=[{"url": "https://docs.google.com/d/1", "title": "Review [Q1] deck"}],
               subtasks=[{"title": "Pull the list"}, {"title": "Send to Sam", "due_date": "2026-11-06"}])
    # edit the subtasks before approving: rename one, add one, drop none
    r = client.post(f"/api/candidates/{cid}/approve", json={"subtasks": [
        {"title": "Pull the new-customer list"}, {"title": "Send to Sam", "due_date": "2026-11-06"},
        {"title": "Confirm receipt"}]})
    assert r.status_code == 200, r.text
    body = r.json()
    parent, *children = fake.created
    assert "**Links**\n- [Review (Q1) deck](https://docs.google.com/d/1)" in parent["description"]
    assert [c["title"] for c in children] == ["Pull the new-customer list", "Send to Sam", "Confirm receipt"]
    assert all(c["parent_id"] == "id-ENG-99" for c in children)
    assert children[1]["due_date"] == "2026-11-06" and children[0]["due_date"] is None
    assert all(c["label_ids"] == ["l-Initech & Co"] for c in children)
    assert fake.links == [
        ("id-ENG-99", "https://example.slack.com/archives/C1/p1", "Slack message"),
        ("id-ENG-99", "https://docs.google.com/d/1", "Review [Q1] deck"),
    ]
    assert len(body["subtasks"]) == 3 and body["warnings"] == []
    assert body["subtasks"][0]["parent"]["id"] == "id-ENG-99"


def test_approve_puts_the_steps_in_the_description_as_a_checklist(env):
    client, db, fake, _ = env
    cid = seed(db, steps=["Outline the deck", "Add the Q1 numbers"], subtasks=[{"title": "Book the review call"}])
    # edit the steps before approving: drop one, add one
    r = client.post(f"/api/candidates/{cid}/approve", json={"steps": ["Outline the deck", "Add the churn chart"]})
    assert r.status_code == 200, r.text
    parent, child = fake.created
    assert "**Steps**\n- [ ] Outline the deck\n- [ ] Add the churn chart\n" in parent["description"]
    assert child["title"] == "Book the review call"         # only the subtask becomes a sub-issue


def test_subtask_failure_is_a_warning_not_a_retry(env):
    client, db, fake, _ = env
    fake.fail_titles = {"Send to Sam"}
    cid = seed(db, subtasks=[{"title": "Pull the list"}, {"title": "Send to Sam"}])
    body = client.post(f"/api/candidates/{cid}/approve").json()
    assert len(body["subtasks"]) == 1
    assert body["warnings"] == ["Subtask not created (Send to Sam): boom"]
    assert db.get_candidate(cid)["status"] == "approved"


def test_drop_restore_and_edit(env):
    client, db, *_ = env
    cid = seed(db)
    assert client.patch(f"/api/candidates/{cid}", json={"client_label": "Nope"}).status_code == 400
    r = client.patch(f"/api/candidates/{cid}", json={"client_label": None, "priority": 2})
    assert r.json()["client_label"] is None and r.json()["priority"] == 2
    assert client.post(f"/api/candidates/{cid}/drop").json()["status"] == "dropped"
    assert client.post(f"/api/candidates/{cid}/restore").json()["status"] == "pending"


def test_issue_lists_and_edits(env):
    client, _, fake, _ = env
    issues = client.get("/api/issues").json()
    assert {i["identifier"]: i["list"] for i in issues} == {"ENG-1": "client", "ENG-2": "internal"}
    r = client.patch("/api/issues/id-ENG-2", json={"due_date": None, "state_id": "s-Done"})
    assert r.status_code == 200
    assert fake.updated[0] == ("id-ENG-2", {"stateId": "s-Done", "dueDate": None})
    assert client.patch("/api/issues/id-ENG-2", json={}).status_code == 400
    assert client.patch("/api/issues/id-ENG-2", json={"due_date": "soon"}).status_code == 422


def test_issues_done_this_week(env):
    from todohub import stats
    client, _, fake, _ = env
    fake.completed = [make_issue("ENG-7", "Send the deck", client="Globex", state="Done", completed="2026-11-03T15:00:00Z"),
                      make_issue("ENG-8", "Fix the export", state="Done", completed="2026-11-04T15:00:00Z")]
    done = client.get("/api/issues/done-this-week").json()
    assert [(i["identifier"], i["list"], i["completed_at"]) for i in done] == [
        ("ENG-8", "internal", "2026-11-04T15:00:00Z"), ("ENG-7", "client", "2026-11-03T15:00:00Z")]
    monday = stats.week_start(datetime.now(stats.local_tz()).date())
    assert datetime.fromisoformat(fake.completed_since) == stats.midnight(monday)


def test_edit_issue_title_and_description(env):
    client, _, fake, _ = env
    r = client.patch("/api/issues/id-ENG-2", json={"title": "  Fix the report copy "})
    assert r.status_code == 200 and r.json()["title"] == "Fix the report copy"     # the app shows what Linear returns
    assert fake.updated[-1] == ("id-ENG-2", {"title": "Fix the report copy"})
    assert client.patch("/api/issues/id-ENG-2", json={"description": "## Steps\n\n- one"}).status_code == 200
    assert fake.updated[-1] == ("id-ENG-2", {"description": "## Steps\n\n- one"})
    client.patch("/api/issues/id-ENG-2", json={"description": None})
    assert fake.updated[-1] == ("id-ENG-2", {"description": ""})
    r = client.patch("/api/issues/id-ENG-2", json={"title": "   "})
    assert r.status_code == 400 and r.json()["error"] == "The title can't be empty"
    assert client.patch("/api/issues/id-ENG-2", json={"title": "x" * 201}).status_code == 422
    assert len(fake.updated) == 3


def test_edit_issue_client_swaps_only_the_client_label(env):
    client, _, fake, _ = env
    r = client.patch("/api/issues/id-ENG-1", json={"client": "Initech & Co"})
    assert r.status_code == 200, r.text
    # ENG-1 has Bug and Globex; only Globex (in the client group) goes.
    assert fake.updated[-1] == ("id-ENG-1", {"removedLabelIds": ["l-Globex"], "addedLabelIds": ["l-Initech & Co"]})
    assert (r.json()["client"], r.json()["list"]) == ("Initech & Co", "client")   # the app re-sorts its lists from this
    r = client.patch("/api/issues/id-ENG-1", json={"client": None})      # to Internal
    assert fake.updated[-1] == ("id-ENG-1", {"removedLabelIds": ["l-Globex"]})
    assert (r.json()["client"], r.json()["list"]) == (None, "internal")
    client.patch("/api/issues/id-ENG-2", json={"client": "Globex"})      # from Internal
    assert fake.updated[-1] == ("id-ENG-2", {"addedLabelIds": ["l-Globex"]})
    r = client.patch("/api/issues/id-ENG-1", json={"client": "Globex"})  # already Globex: nothing to send
    assert r.status_code == 200 and r.json()["client"] == "Globex"
    r = client.patch("/api/issues/id-ENG-1", json={"client": "Vandelay"})
    assert r.status_code == 400 and r.json()["error"] == "No client label 'Vandelay' in Linear"
    assert len(fake.updated) == 3


def test_edit_issue_project(env):
    client, _, fake, _ = env
    r = client.patch("/api/issues/id-ENG-2", json={"project": "Globex"})
    assert fake.updated[-1] == ("id-ENG-2", {"projectId": "p-globex", "projectMilestoneId": None}) and r.json()["project"] == "Globex"
    client.patch("/api/issues/id-ENG-2", json={"project": None})
    assert fake.updated[-1] == ("id-ENG-2", {"projectId": None, "projectMilestoneId": None})
    r = client.patch("/api/issues/id-ENG-2", json={"project": "Old thing"})
    assert r.status_code == 400 and r.json()["error"] == "No open project 'Old thing' in Linear"
    assert len(fake.updated) == 2


def test_post_and_delete_comment(env):
    client, _, fake, _ = env
    r = client.post("/api/issues/id-ENG-1/comments", json={"body": "  Sent the file to Sam.  "})
    assert r.status_code == 200 and r.json() == {"id": "comment-1"}
    assert fake.comments == [("id-ENG-1", "Sent the file to Sam.")]
    assert client.delete("/api/comments/comment-1").json() == {"deleted": "comment-1"}
    assert fake.deleted_comments == ["comment-1"]
    r = client.post("/api/issues/id-ENG-1/comments", json={"body": "   "})
    assert r.status_code == 400 and r.json()["error"] == "The comment is empty"
    assert client.post("/api/issues/id-ENG-1/comments", json={"body": "x" * 2001}).status_code == 422
    assert len(fake.comments) == 1


def test_edit_issue_milestone(env):
    client, _, fake, _ = env
    fake.issues[1]["project"] = {"id": "p-globex", "name": "Globex"}
    r = client.patch("/api/issues/id-ENG-2", json={"milestone": "Beta"})
    assert fake.updated[-1] == ("id-ENG-2", {"projectMilestoneId": "m-beta"}) and r.json()["milestone"] == "Beta"
    client.patch("/api/issues/id-ENG-2", json={"milestone": None})
    assert fake.updated[-1] == ("id-ENG-2", {"projectMilestoneId": None})
    client.patch("/api/issues/id-ENG-1", json={"project": "Globex", "milestone": "Launch"})
    assert fake.updated[-1] == ("id-ENG-1", {"projectId": "p-globex", "projectMilestoneId": "m-launch"})
    r = client.patch("/api/issues/id-ENG-1", json={"milestone": "Beta"})      # ENG-1 has no project
    assert r.status_code == 400 and r.json()["error"] == "No milestone 'Beta' in Linear"
    r = client.patch("/api/issues/id-ENG-2", json={"milestone": "Nope"})
    assert r.status_code == 400 and r.json()["error"] == "No Globex milestone 'Nope' in Linear"
    assert len(fake.updated) == 3
    # Undo of a project change, after the old project's milestones left the list: the project still goes back.
    r = client.patch("/api/issues/id-ENG-1", json={"project": "Globex", "milestone": "Gone"})
    assert r.status_code == 200 and fake.updated[-1] == ("id-ENG-1", {"projectId": "p-globex", "projectMilestoneId": None})


def test_add_sub_issue_takes_the_parents_client_project_milestone_and_priority(env):
    client, _, fake, _ = env
    fake.issues[0].update(priority=2, project={"id": "p-globex", "name": "Globex"},
                          projectMilestone={"id": "m-beta", "name": "Beta"})
    r = client.post("/api/issues/id-ENG-1/sub-issues", json={"title": " Check the CSV "})
    assert r.status_code == 200, r.text
    assert r.json()["parent"]["id"] == "id-ENG-1"
    assert fake.created[-1] == {
        "team_id": "team-eng", "title": "Check the CSV", "description": "Part of ENG-1: Rebin Globex grades",
        "assignee_id": "me", "state_id": "s-Todo", "priority": 2, "due_date": None,
        "label_ids": ["l-Globex"], "parent_id": "id-ENG-1", "project_id": "p-globex", "project_milestone_id": "m-beta",
    }
    # an Internal parent without a project: no labels, no project
    client.post("/api/issues/id-ENG-2/sub-issues", json={"title": "Read the logs"})
    assert fake.created[-1]["label_ids"] == [] and fake.created[-1]["project_id"] is None
    r = client.post("/api/issues/id-ENG-1/sub-issues", json={"title": "   "})
    assert r.status_code == 400 and r.json()["error"] == "The title can't be empty"
    assert client.post("/api/issues/id-ENG-1/sub-issues", json={"title": "x" * 201}).status_code == 422
    assert len(fake.created) == 2


def test_sub_issue_of_another_teams_issue_goes_in_that_team(env):
    client, _, fake, _ = env
    fake.issues[0].update(team={"id": "team-ops"}, project={"id": "p-ops", "name": "Ops"})
    fake.team_states = lambda team_id: [{"id": "ops-later", "name": "Later", "type": "backlog", "position": 0},
                                        {"id": "ops-next", "name": "Next", "type": "unstarted", "position": 1}]
    assert client.post("/api/issues/id-ENG-1/sub-issues", json={"title": "Check the CSV"}).status_code == 200
    made = fake.created[-1]
    assert (made["team_id"], made["state_id"], made["project_id"]) == ("team-ops", "ops-next", "p-ops")
    fake.team_states = lambda team_id: [{"id": "ops-later", "name": "Later", "type": "backlog", "position": 0}]
    r = client.post("/api/issues/id-ENG-1/sub-issues", json={"title": "Check the CSV"})
    assert r.status_code == 502 and "no not-started status" in r.json()["error"]


@pytest.mark.parametrize("todo_state, expected", [
    ("Pending", "Pending"),     # the setting names a not-started status: it wins over the first one
    ("Ready", "Todo"),          # no status by that name: the team's first not-started one
])
def test_sub_issue_status_follows_the_todo_setting(todo_state, expected):
    """A new sub-issue gets it, and /api/meta names it for the app's untick."""
    settings = load_settings()
    settings.todo_state = todo_state
    fake = FakeLinear()
    client = TestClient(create_app(settings, DB(settings.db_path), linear_factory=lambda: fake,
                                   sweep_launcher=lambda args: None))
    assert client.post("/api/issues/id-ENG-1/sub-issues", json={"title": "Check the CSV"}).status_code == 200
    assert fake.created[-1]["state_id"] == f"s-{expected}"
    assert client.get("/api/meta").json()["todo_state"] == expected


@pytest.mark.parametrize("done_state, expected", [
    ("Shipped", "Shipped"),     # the setting names a completed status: it wins over the first one
    ("Closed", "Done"),         # no status by that name: the team's first completed one
    ("Pending", "Done"),        # names a status that isn't completed: the team's first completed one
])
def test_done_status_follows_the_done_setting(done_state, expected):
    """Closing from the Inbox uses it, and /api/meta names it for the app's Mark done and tick."""
    settings = load_settings()
    settings.done_state = done_state
    fake = FakeLinear()
    meta = fake.team_meta
    shipped = {"id": "s-Shipped", "name": "Shipped", "type": "completed", "position": 4}
    fake.team_meta = lambda *a: dataclasses.replace(meta(*a), states=[*meta(*a).states, shipped])
    db = DB(settings.db_path)
    client = TestClient(create_app(settings, db, linear_factory=lambda: fake, sweep_launcher=lambda args: None))
    assert client.get("/api/meta").json()["done_state"] == expected
    db.set_meta("open_issues", [{"identifier": "ENG-1", "title": "Rebin Globex grades"}])
    cid = tools.propose_close(db, None, source="slack", source_id="C1:2", source_url="https://example.slack.com/archives/C1/p2",
                              target_issue="ENG-1", why="Sent the grades.", excerpt="here they are")["id"]
    assert client.post(f"/api/candidates/{cid}/approve").status_code == 200
    assert fake.updated[-1] == ("id-ENG-1", {"stateId": f"s-{expected}"})


def test_meta_and_sweep(env):
    client, db, _, launched = env
    m = client.get("/api/meta").json()
    assert [s["name"] for s in m["states"]] == ["Backlog", "Todo", "Pending", "Done"]
    assert (m["todo_state"], m["done_state"]) == ("Todo", "Done")
    assert m["sources"] == ["slack", "gmail", "grain", "calendar", "hubspot", "linear"]     # a new install: no review cards
    assert client.post("/api/sweep").status_code == 202 and launched == [["--trigger", "manual"]]
    assert client.post("/api/sweep", json={"source": "fax"}).status_code == 400
    assert client.post("/api/sweep", json={"source": "gmail"}).json() == {"started": True, "source": "gmail"}
    assert launched[-1] == ["--trigger", "manual", "--source", "gmail"]
    rid = db.start_run("manual", "2026-11-03T00:00:00+00:00")
    db.set_meta("run_scopes", {str(rid): "gmail"})
    db.report_source_status(rid, "gmail", False, "needs sign-in", 0)
    latest = client.get("/api/runs/latest").json()
    assert latest["scope"] == "gmail"
    over = {o["source"]: o for o in latest["source_overview"]}
    assert over["gmail"]["ok"] is False and over["gmail"]["detail"] == "needs sign-in" and over["slack"]["ok"] is None
    assert client.post("/api/sweep").status_code == 409
    # a run stuck in "running" for longer than the timeout no longer blocks
    with db.connect() as c:
        c.execute("UPDATE runs SET started_at = '2026-01-01T00:00:00+00:00'")
    assert client.post("/api/sweep").status_code == 202


def test_token_required(monkeypatch):
    monkeypatch.setenv("TODOHUB_TOKEN", "s3cret")
    settings = load_settings()
    client = TestClient(create_app(settings, DB(settings.db_path), linear_factory=FakeLinear))
    assert client.get("/api/candidates").status_code == 401
    assert client.get("/api/candidates", headers={"X-TodoHub-Token": "s3cret"}).status_code == 200
    assert client.get("/api/health").status_code == 200


def test_description_without_optional_fields():
    text = issue_description({"source": "grain", "signal": "action_item", "created_at": "2026-11-03T10:00:00+00:00"})
    assert text.startswith("**Source:** Grain meeting")


def test_capture_note_is_immediate(env):
    client, db, _, launched = env
    r = client.post("/api/capture", json={"text": "Draft Globex readout outline\nfor Friday https://docs.google.com/d/9 https://github.com/x/pull/1"})
    assert r.status_code == 200 and r.json()["mode"] == "note"
    c = r.json()["candidate"]
    assert c["title"] == "Draft Globex readout outline" and c["source"] == "manual"
    assert c["source_url"] == "https://docs.google.com/d/9"
    assert c["links"] == [{"url": "https://github.com/x/pull/1", "title": "https://github.com/x/pull/1"}]
    assert c["why"] == "for Friday"
    assert launched == []
    assert client.post("/api/capture", json={"text": "   "}).status_code == 400


def test_capture_note_suggests_the_project_it_names(env):
    client, db, _, _ = env
    db.set_meta("projects", ["TodoHub", "Globex", "Globex renewal", "AI"])
    r = client.post("/api/capture", json={"text": "Todo-hub: show the sprint"})
    assert r.json()["candidate"]["project"] == "TodoHub"
    assert named_project("Prep the globex RENEWAL call", ["Globex", "Globex renewal"]) == "Globex renewal"
    assert named_project("Maintain the docs", ["AI"]) is None          # a name only counts on word edges
    assert named_project("Not able to log in", ["Notable"]) is None    # nor split inside one word
    assert named_project("the todo hub sprint", ["TodoHub"]) == "TodoHub"
    assert named_project("Fix it", ["🚀"]) is None             # a name with no letters names nothing


def test_capture_link_starts_claude(env):
    client, db, _, launched = env
    link = "https://example.slack.com/archives/C1/p1730650000123456"
    r = client.post("/api/capture", json={"text": f"this one {link}"})
    assert r.status_code == 202 and r.json()["mode"] == "claude"
    assert launched == [["--capture", f"this one {link}"]]
    db.start_run("capture", "2026-11-03T00:00:00+00:00")
    assert client.post("/api/capture", json={"text": link}).status_code == 409
    # a running capture doesn't block sweeps, and vice versa
    assert client.post("/api/sweep").status_code == 202
    assert client.get("/api/runs/latest?kind=capture").json()["trigger"] == "capture"
    assert client.get("/api/runs/latest").json() == {"week_cost": {"week_usd": 0, "weekly_cap": None, "paused": None}}


def test_drop_reason_and_stats(env):
    client, db, *_ = env
    a, b = seed(db), seed(db, title="Something else")
    assert client.post(f"/api/candidates/{a}/drop", json={"reason": "not_mine"}).json()["drop_reason"] == "not_mine"
    assert client.post(f"/api/candidates/{b}/drop", json={"reason": "bogus"}).status_code == 422
    assert client.post(f"/api/candidates/{b}/approve").status_code == 200
    restored = client.post(f"/api/candidates/{a}/restore").json()
    assert restored["status"] == "pending" and restored["drop_reason"] is None and restored["decided_at"] is None
    client.post(f"/api/candidates/{a}/drop")      # no body: reason "other"
    week = client.get("/api/stats/approval?weeks=1").json()["all"]
    assert week["weeks"][0]["sources"]["all"] == {"approved": 1, "dropped": 1, "rate": 0.5}
    assert week["drop_reasons"] == {"other": 1}


def test_drop_other_note_and_feedback(env):
    from todohub import sweep as sweep_mod

    client, db, *_ = env
    a = seed(db, title="Weekly standup")
    b = seed(db, title="Noise item")
    c = seed(db, title="Blank note item")
    d = seed(db, title="Undo note item")

    dropped = client.post(f"/api/candidates/{a}/drop", json={"reason": "other", "note": "  weekly standup,\nnever a task  "})
    assert dropped.status_code == 200 and dropped.json()["drop_note"] == "weekly standup, never a task"
    # Note is ignored for non-'other' reasons (both at HTTP and DB layers)
    assert client.post(f"/api/candidates/{b}/drop", json={"reason": "noise", "note": "ignored"}).json()["drop_note"] is None
    # Whitespace-only note collapses to None and renders as plain "(dropped: other)"
    blank = client.post(f"/api/candidates/{c}/drop", json={"reason": "other", "note": "  \n\t  "})
    assert blank.status_code == 200 and blank.json()["drop_note"] is None
    # Exposed in /api/decided and fed back into sweep.feedback_section
    decided = {item["id"]: item for item in client.get("/api/decided").json()["items"]}
    assert decided[a]["drop_note"] == "weekly standup, never a task"
    assert decided[c]["drop_note"] is None
    fb = sweep_mod.feedback_section(db.recent_decisions())
    assert "(dropped: other: weekly standup, never a task)" in fb
    assert "(dropped: other)" in fb and "(dropped: other: )" not in fb
    assert "(dropped: noise)" in fb
    # Over 200 chars rejected; restore and undo both clear drop_note; re-deciding clears it too
    assert client.post(f"/api/candidates/{d}/drop", json={"reason": "other", "note": "x" * 201}).status_code == 422
    assert client.post(f"/api/candidates/{a}/restore").json()["drop_note"] is None
    assert client.post(f"/api/candidates/{d}/drop", json={"reason": "other", "note": "custom reason"}).json()["drop_note"] == "custom reason"
    undone = client.post(f"/api/candidates/{d}/undo")
    assert undone.status_code == 200 and undone.json()["candidate"]["drop_note"] is None
    assert client.post(f"/api/candidates/{d}/drop", json={"reason": "noise"}).json()["drop_note"] is None
    assert db.decide(b, "dropped", drop_reason="noise", drop_note="ignored")["drop_note"] is None


def test_approve_waiting_goes_to_pending(env):
    client, db, fake, _ = env
    cid = seed(db, title="Waiting on Sam: customer key", signal="waiting_on", asked_on="2026-11-05")
    client.post(f"/api/candidates/{cid}/approve")
    assert fake.created[0]["state_id"] == "s-Pending" and fake.created[0]["due_date"] == "2026-11-10"


def test_a_task_with_no_date_is_due_the_day_it_is_approved(env):
    client, db, fake, _ = env
    dup_env(db)
    today = client.get("/api/today").json()["day"]
    no_date = seed(db, source_id="C1:a", title="Send Sam the deck")
    cleared = seed(db, source_id="C1:b", title="Book the Hooli room")
    dated = seed(db, source_id="C1:c", title="Ship the Globex model", due_date="2026-11-20")
    waiting = seed(db, source_id="C1:d", title="Waiting on Sam: customer key", signal="waiting_on")
    db.update_candidate(waiting, due_date=None)      # a waiting card with no follow-up date gets no default
    client.post(f"/api/candidates/{no_date}/approve")
    client.post(f"/api/candidates/{cleared}/approve", json={"due_date": None})
    client.post(f"/api/candidates/{dated}/approve")
    client.post(f"/api/candidates/{waiting}/approve")
    assert [c["due_date"] for c in fake.created] == [today, None, "2026-11-20", None]
    # The default is not the card's: undo puts it back with no date, and a merge has no date to move.
    client.post(f"/api/candidates/{no_date}/undo")
    assert db.get_candidate(no_date)["due_date"] is None
    linked = seed(db, source_id="C1:e", title="Send Jordan the table", possible_duplicate="ENG-1")
    r = client.post(f"/api/candidates/{linked}/merge", json={"comment": "More.", "move_due_date": True})
    assert r.status_code == 200, r.text
    assert fake.updated == []


def test_for_today_puts_the_new_issue_on_today_and_undo_takes_it_off(env):
    client, db, fake, _ = env
    client.put("/api/today", json={"issue_ids": ["id-ENG-1"]})
    client.post(f"/api/candidates/{seed(db, source_id='C1:a', title='Book the Hooli room')}/approve")
    cid = seed(db, source_id="C1:b")
    r = client.post(f"/api/candidates/{cid}/approve", json={"for_today": True, "priority": 2})
    assert r.status_code == 200, r.text
    today = client.get("/api/today").json()
    assert [i["issue_id"] for i in today["items"]] == ["id-ENG-1", "id-ENG-100"]
    assert db.get_undo(cid)["today"] == {"day": today["day"], "issue_id": "id-ENG-100"}
    assert client.post(f"/api/candidates/{cid}/undo").status_code == 200
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1"]


def test_for_today_puts_the_subtasks_on_today_too_and_undo_takes_them_off(env):
    client, db, fake, _ = env
    client.put("/api/today", json={"issue_ids": ["id-ENG-1"]})
    cid = seed(db, subtasks=[{"title": "Pull the list"}, {"title": "Send to Sam"}])
    body = client.post(f"/api/candidates/{cid}/approve", json={"for_today": True}).json()
    added = [body["issue"]["id"], *(s["id"] for s in body["subtasks"])]
    assert len(added) == 3
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1", *added]
    fake.fail_delete = {added[0]}                     # the parent won't delete: undo stops after the subtasks
    assert client.post(f"/api/candidates/{cid}/undo").status_code == 502
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1", added[0]]
    fake.fail_delete = set()
    assert client.post(f"/api/candidates/{cid}/undo").status_code == 200
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1"]


def test_for_today_warns_once_for_the_subtasks_that_do_not_fit(env):
    client, db, fake, _ = env
    client.put("/api/today", json={"issue_ids": [f"id-ENG-{n}" for n in range(1, 30)]})
    cid = seed(db, subtasks=[{"title": "Pull the list"}, {"title": "Send to Sam"}])
    body = client.post(f"/api/candidates/{cid}/approve", json={"for_today": True}).json()
    today = [i["issue_id"] for i in client.get("/api/today").json()["items"]]
    assert len(today) == 30 and today[-1] == body["issue"]["id"]
    left = ", ".join(s["identifier"] for s in body["subtasks"])
    assert body["warnings"] == [f"Today is full (30 issues), so {left} are not on it."]


def test_for_today_leaves_a_full_today_alone(env):
    client, db, fake, _ = env
    full = [f"id-ENG-{n}" for n in range(1, 31)]
    client.put("/api/today", json={"issue_ids": full})
    cid = seed(db)
    r = client.post(f"/api/candidates/{cid}/approve", json={"for_today": True})
    assert r.status_code == 200, r.text
    assert any("Today is full" in w for w in r.json()["warnings"])
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == full
    assert "today" not in db.get_undo(cid)


def test_for_today_on_a_merge_puts_the_issue_on_today(env):
    client, db, fake, _ = env
    dup_env(db)
    first = seed(db, source_id="C1:a", title="Send Jordan the table", possible_duplicate="ENG-1")
    client.post(f"/api/candidates/{first}/merge", json={"comment": "More.", "for_today": True})
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1"]
    # ENG-1 is on Today already: the second merge leaves the list alone, and so does its undo
    second = seed(db, source_id="C1:b", title="Send Jordan the notes", possible_duplicate="ENG-1")
    client.post(f"/api/candidates/{second}/merge", json={"comment": "Again.", "for_today": True})
    assert "today" not in db.get_undo(second)
    client.post(f"/api/candidates/{second}/undo")
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1"]
    client.post(f"/api/candidates/{first}/undo")
    assert client.get("/api/today").json()["items"] == []


def test_approve_close_and_comment(env):
    client, db, fake, _ = env
    db.set_meta("open_issues", [{"identifier": "ENG-1", "title": "Rebin Globex grades"}])
    url = "https://example.slack.com/archives/C1/p11"
    close = tools.propose_close(db, None, source="slack", source_id="C1:2", source_url=url, target_issue="ENG-1",
                                why="Sent the rebinned grades.", excerpt="here are the new cut-lines")["id"]
    body = client.post(f"/api/candidates/{close}/approve").json()
    assert fake.updated == [("id-ENG-1", {"stateId": "s-Done"})]
    assert fake.comments[0][0] == "id-ENG-1" and "Closed from TodoHub: Sent the rebinned grades." in fake.comments[0][1]
    assert f"[Slack message]({url})" in fake.comments[0][1] and "> here are the new cut-lines" in fake.comments[0][1]
    assert body["issue"]["state"]["name"] == "Done" and fake.created == []

    upd = tools.propose_update(db, None, source="slack", source_id="C1:3", source_url=url, target_issue="ENG-1",
                               comment="Readout moved to Nov 12.", why="w", excerpt="e")["id"]
    r = client.post(f"/api/candidates/{upd}/approve", json={"comment": "Readout moved to Thu Nov 12."})
    assert r.status_code == 200
    assert fake.comments[1] == ("id-ENG-1", f"Readout moved to Thu Nov 12.\n\n**Source:** [Slack message]({url})")


def test_followup_approve_bumps_due_date_and_undo_restores(tmp_home):
    from datetime import datetime as dt, timedelta
    from todohub import handled, stats

    settings = load_settings()
    db = DB(settings.db_path)
    today = dt.now(stats.local_tz()).date()
    overdue = (today - timedelta(days=2)).isoformat()
    expected_next = settings.add_working_days(today, settings.followup_days).isoformat()

    # Original waiting-on card categorized as "analysis": approving a follow-up must NOT overwrite it to "email".
    orig = tools.add_candidate(
        db, None, source="gmail", source_id="msg18a1b2c3", source_url="",
        title="Waiting on Sam: Q1 data", signal="waiting_on", why="Asked Sam", excerpt="Can you send Q1 data?",
        category="analysis",
    )["id"]
    db.decide(orig, "approved", "ENG-7", "https://linear.app/x/ENG-7")

    fake = FakeLinear()
    fake.issues = [make_issue("ENG-7", "Waiting on Sam: Q1 data", state="Pending", due=overdue)]
    db.set_meta("open_issues", [{
        "identifier": "ENG-7", "title": "Waiting on Sam: Q1 data",
        "state_name": "Pending", "due_date": overdue, "client": "Globex",
    }])
    client = TestClient(create_app(settings, db, linear_factory=lambda: fake))

    cid = tools.propose_followup(
        db, None, source="gmail", source_id="msg18a1b2c3", source_url="",
        target_issue="ENG-7", reply_draft="Hi Sam, checking in on the Q1 data.",
        why=f"Due {overdue} with no reply yet.", today=today,
    )["id"]

    # Inbox candidate still shows "email" icon via categorization while stored category stays None
    listed = {c["id"]: c for c in client.get("/api/candidates").json()}
    assert listed[cid]["category"] == "email"
    assert listed[cid]["reply_draft"] == "Hi Sam, checking in on the Q1 data."

    # handled.match flags a pending follow-up if the open issue left Pending or was already pushed later
    fu_row = db.get_candidate(cid)
    assert handled.match(
        fu_row, [{"identifier": "ENG-7", "title": "Waiting on Sam: Q1 data", "state_name": "In Progress", "due_date": overdue}], []
    )["how"] == "updated"
    assert handled.match(
        fu_row, [{"identifier": "ENG-7", "title": "Waiting on Sam: Q1 data", "state_name": "Pending", "due_date": expected_next}], []
    )["how"] == "updated"

    # Approve moves Linear dueDate forward by followup_days working days (no new issue created)
    ap = client.post(f"/api/candidates/{cid}/approve", json={"reply_draft": "Hi Sam, quick nudge on the Q1 data!"})
    assert ap.status_code == 200, ap.text
    assert fake.created == []
    assert fake.updated[-1] == ("id-ENG-7", {"dueDate": expected_next})
    assert ap.json()["issue"]["due_date"] == expected_next
    assert ap.json()["candidate"]["status"] == "approved" and ap.json()["candidate"]["kind"] == "followup"
    # Linear issue preserves its original "analysis" category rather than getting overwritten to "email"
    issues = {i["identifier"]: i for i in client.get("/api/issues").json()}
    assert issues["ENG-7"]["category"] == "analysis"
    decided = {i["id"]: i for i in client.get("/api/decided").json()["items"]}
    assert decided[cid]["kind"] == "followup"

    # Undo restores the original overdue dueDate and returns the card to pending
    un = client.post(f"/api/candidates/{cid}/undo")
    assert un.status_code == 200, un.text
    assert fake.updated[-1] == ("id-ENG-7", {"dueDate": overdue})
    assert un.json()["candidate"]["status"] == "pending"

    # Guard: if Linear already has a later due date than next_due, approving keeps it with a warning
    far_future = (today + timedelta(days=20)).isoformat()
    fake.issues = [make_issue("ENG-7", "Waiting on Sam: Q1 data", state="Pending", due=far_future)]
    updates_before = len(fake.updated)
    ap_keep = client.post(f"/api/candidates/{cid}/approve")
    assert ap_keep.status_code == 200 and len(fake.updated) == updates_before
    assert any(far_future in w for w in ap_keep.json()["warnings"])


def test_project_suggestion_flows_to_linear(env):
    client, db, fake, _ = env
    client.get("/api/meta")                          # caches the project names
    db.set_meta("open_issues", [])
    cid = seed(db, project="globex", subtasks=[{"title": "Pull leads"}])
    assert db.get_candidate(cid)["project"] == "Globex"
    assert client.patch(f"/api/candidates/{cid}", json={"project": "Nope"}).status_code == 400
    client.post(f"/api/candidates/{cid}/approve")
    assert [c["project_id"] for c in fake.created] == ["p-globex", "p-globex"]
    assert "Globex" in client.get("/api/meta").json()["projects"]


def test_milestone_suggestion_flows_to_linear(env):
    client, db, fake, _ = env
    assert client.get("/api/meta").json()["milestones"]["Globex"][1]["next"]      # also caches them for the cards
    db.set_meta("open_issues", [])
    cid = seed(db, project="Globex", milestone="beta", subtasks=[{"title": "Pull leads"}])
    assert db.get_candidate(cid)["milestone"] == "Beta"
    assert client.patch(f"/api/candidates/{cid}", json={"milestone": "Nope"}).status_code == 400
    assert client.patch(f"/api/candidates/{cid}", json={"milestone": "Spec"}).status_code == 400      # done
    assert client.patch(f"/api/candidates/{cid}", json={"milestone": "Launch"}).status_code == 200
    client.post(f"/api/candidates/{cid}/approve")
    assert [c["project_milestone_id"] for c in fake.created] == ["m-launch", "m-launch"]
    # The sweep leaves out a done milestone and one without the project; a project change clears it.
    assert db.get_candidate(seed(db, source_id="C1:2.0", project="Globex", milestone="Spec"))["milestone"] is None
    assert db.get_candidate(seed(db, source_id="C1:3.0", milestone="Beta"))["milestone"] is None
    cid = seed(db, source_id="C1:4.0", project="Globex", milestone="Beta")
    client.patch(f"/api/candidates/{cid}", json={"project": None})
    assert db.get_candidate(cid)["milestone"] is None
    # The project and the milestone picked in the same Approve.
    client.post(f"/api/candidates/{seed(db, source_id='C1:5.0')}/approve", json={"project": "Globex", "milestone": "Beta"})
    assert fake.created[-1]["project_milestone_id"] == "m-beta"
    # A milestone renamed in Linear since the card got it: no milestone, and Approve says so.
    cid = seed(db, source_id="C1:6.0", project="Globex")
    db.update_candidate(cid, milestone="Old beta")
    r = client.post(f"/api/candidates/{cid}/approve")
    assert fake.created[-1]["project_milestone_id"] is None
    assert "Globex has no milestone 'Old beta' in Linear now, so the issue has no milestone." in r.json()["warnings"]


def test_new_project_is_created_once_and_can_be_picked(env):
    client, db, fake, _ = env
    assert client.post("/api/projects", json={"name": " globex "}).json() == {"id": "p-globex", "name": "Globex"}
    assert client.post("/api/projects", json={"name": "Hooli"}).json() == {"id": "p-Hooli", "name": "Hooli"}
    assert "Hooli" in client.get("/api/meta").json()["projects"]       # known right after the create
    cid = seed(db)
    assert client.patch(f"/api/candidates/{cid}", json={"project": "Hooli"}).status_code == 200
    assert client.post("/api/projects", json={"name": "hoo-li"}).json()["name"] == "Hooli"
    assert [p["name"] for p in fake.projects].count("Hooli") == 1
    assert client.post("/api/projects", json={"name": "  "}).status_code == 400


def test_new_client_label_is_created_once_and_can_be_picked(env):
    client, db, fake, _ = env
    # Existing label matched by name key (legal suffix & case ignored) does not create a near-duplicate
    assert client.post("/api/client-labels", json={"name": " globex, inc. "}).json() == {
        "id": "l-Globex", "name": "Globex", "created": False,
    }
    assert client.post("/api/client-labels", json={"name": "Initech"}).json() == {
        "id": "l-Initech & Co", "name": "Initech & Co", "created": False,
    }
    assert fake.created_labels == []

    # Creating a new label refreshes meta immediately and adopts matching pending Inbox cards
    pending_new = seed(db, source_id="C1:acme", client_label="Acme, Inc.")
    assert db.get_candidate(pending_new)["new_client_label"] == "Acme, Inc."
    r = client.post("/api/client-labels", json={"name": "Acme"})
    assert r.status_code == 200, r.text
    assert r.json() == {"id": "l-Acme", "name": "Acme", "created": True}
    adopted = db.get_candidate(pending_new)
    assert adopted["client_label"] == "Acme" and adopted["new_client_label"] is None
    assert "Acme" in client.get("/api/meta").json()["client_labels"]
    assert client.patch("/api/issues/id-ENG-2", json={"client": "Acme"}).status_code == 200
    assert fake.updated[-1] == ("id-ENG-2", {"addedLabelIds": ["l-Acme"]})
    cid = seed(db)
    assert client.patch(f"/api/candidates/{cid}", json={"client_label": "Acme"}).status_code == 200

    # Near-duplicate creation reuses the newly created label
    assert client.post("/api/client-labels", json={"name": "ac-me"}).json() == {
        "id": "l-Acme", "name": "Acme", "created": False,
    }
    assert [l["name"] for l in fake.client_labels].count("Acme") == 1
    assert client.post("/api/client-labels", json={"name": "  "}).status_code == 400

    # Ambiguous match -> 409; missing client label group or Linear refusal -> 502
    fake.client_labels.extend([{"id": "l-v1", "name": "North Star"}, {"id": "l-v2", "name": "North-Star"}])
    assert client.post("/api/client-labels", json={"name": "northstar"}).status_code == 409
    fake.fail_label = True
    assert client.post("/api/client-labels", json={"name": "Soylent"}).status_code == 502
    fake.fail_label = False
    fake.client_group = None
    assert client.post("/api/client-labels", json={"name": "Soylent"}).status_code == 502


def test_today_and_time_blocks(tmp_path):
    settings = load_settings()
    db = DB(settings.db_path)
    fake = FakeLinear()
    blocks = []

    def fake_block(**kw):
        blocks.append(kw)
        return "https://calendar.google.com/event?eid=abc"

    client = TestClient(create_app(settings, db, linear_factory=lambda: fake, block_fn=fake_block))
    r = client.put("/api/today", json={"issue_ids": ["id-ENG-1", "id-ENG-2", "id-ENG-1"]}).json()
    assert [i["issue_id"] for i in r["items"]] == ["id-ENG-1", "id-ENG-2"]
    assert client.post("/api/today/id-ENG-9/block", json={"start": "10:00", "minutes": 60}).status_code == 400
    assert client.post("/api/today/id-ENG-1/block", json={"start": "25:00", "minutes": 60}).status_code == 422
    r = client.post("/api/today/id-ENG-1/block", json={"start": "10:30", "minutes": 90}).json()
    assert blocks[0]["title"] == "ENG-1 Rebin Globex grades" and blocks[0]["minutes"] == 90
    assert blocks[0]["start"].hour == 10 and blocks[0]["start"].minute == 30
    item = r["items"][0]
    assert item["event_minutes"] == 90 and item["event_link"].startswith("https://calendar.google.com")
    # reordering keeps the block
    r = client.put("/api/today", json={"issue_ids": ["id-ENG-2", "id-ENG-1"]}).json()
    assert r["items"][1]["event_link"] and r["items"][0]["event_link"] is None


def test_time_blocks_use_the_macs_time_zone(monkeypatch):
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    settings = load_settings()
    blocks = []
    client = TestClient(create_app(settings, DB(settings.db_path), linear_factory=FakeLinear,
                                   block_fn=lambda **kw: blocks.append(kw) or "https://calendar.google.com/x"))
    client.put("/api/today", json={"issue_ids": ["id-ENG-1"]})
    client.post("/api/today/id-ENG-1/block", json={"start": "10:30", "minutes": 30})
    assert blocks[0]["start"].tzinfo.key == "America/Los_Angeles" and blocks[0]["start"].hour == 10


def test_issue_stats(env):
    from datetime import datetime, timezone
    client, _, fake, _ = env
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    globex = {"nodes": [{"name": "Globex", "parent": {"name": "client"}}]}
    fake.issue_dates = [
        {"createdAt": now, "completedAt": None, "canceledAt": None, "state": {"type": "unstarted"}, "labels": globex, "project": {"name": "Rollout"}, "dueDate": None},
        {"createdAt": now, "completedAt": now, "canceledAt": None, "state": {"type": "completed"}, "labels": {"nodes": []}, "project": {"name": "Platform"}, "dueDate": now[:10]},
        {"createdAt": now, "completedAt": None, "canceledAt": None, "state": {"type": "unstarted"}, "labels": {"nodes": []}, "project": None, "dueDate": None},
    ]
    body = client.get("/api/stats/issues?weeks=4").json()
    rows = body["all"]["weeks"]
    assert len(rows) == 4
    assert rows[-1]["opened"] == 3 and rows[-1]["still_open"] == 2
    assert rows[-1]["close_days"] == [0.0] and (body["internal"]["weeks"][-1]["due_closed"], body["internal"]["weeks"][-1]["on_time"]) == (1, 1)
    assert body["client"]["weeks"][-1]["still_open"] == 1 and body["internal"]["weeks"][-1]["still_open"] == 1
    assert [(c["client"], c["weeks"][-1]["opened"], c["weeks"][-1]["closed"]) for c in body["clients"]] == [("Globex", 1, 0), (None, 2, 1)]
    # the Internal issues by project; a client issue's project is not one of them
    assert [(p["project"], p["weeks"][-1]["opened"], p["weeks"][-1]["closed"]) for p in body["projects"]] == [("Platform", 1, 1), (None, 1, 0)]
    assert fake.issue_dates_since[:10] == rows[0]["week"]          # the first week's Monday, 00:00 in New York


def test_stats_take_the_end_of_the_range(env):
    client, db, fake, _ = env
    issues = client.get("/api/stats/issues?weeks=2&end=2026-11-04").json()
    assert [w["week"] for w in issues["all"]["weeks"]] == ["2026-10-26", "2026-11-02"]
    assert (fake.issue_dates_since[:10], fake.issue_dates_before[:10]) == ("2026-10-26", "2026-11-09")
    client.post(f"/api/candidates/{seed(db)}/drop", json={"reason": "noise"})          # decided now, after the range
    approval = client.get("/api/stats/approval?weeks=2&end=2026-11-04").json()["all"]
    assert approval["drop_reasons"] == {} and approval["signals"] == [] and approval["weeks"][1]["week"] == "2026-11-02"
    assert client.get("/api/stats/issues?end=soon").status_code == 422


def test_approval_stats_for_each_list(env):
    client, db, *_ = env
    a = seed(db, signal="ask")
    b = seed(db, title="Something else", client_label=None, signal="mention")
    c = seed(db, title="Another mention", client_label=None, signal="mention")
    manual = seed(db, title="Manual note", source="manual", signal="manual")
    _, stale = db.add_candidate(None, source="linear", source_id="ENG-9:stale", title="Stale issue",
                                signal="stale_close", kind="stale", target_issue="ENG-9")
    client.post(f"/api/candidates/{a}/approve")
    client.post(f"/api/candidates/{b}/drop", json={"reason": "noise"})
    client.post(f"/api/candidates/{c}/drop", json={"reason": "noise"})
    client.post(f"/api/candidates/{manual}/approve")
    client.post(f"/api/candidates/{stale}/drop", json={"reason": "other"})
    body = client.get("/api/stats/approval?weeks=1").json()
    assert body["client"]["weeks"][0]["sources"]["all"] == {"approved": 1, "dropped": 0, "rate": 1.0}
    assert body["client"]["signals"] == [
        {"signal": "ask", "approved": 1, "dropped": 0, "rate": 1.0, "top_drop_reason": None, "drop_reasons": {}},
    ]
    assert body["internal"]["drop_reasons"] == {"noise": 2}
    assert body["internal"]["signals"] == [
        {"signal": "mention", "approved": 0, "dropped": 2, "rate": 0.0, "top_drop_reason": "noise", "drop_reasons": {"noise": 2}},
    ]
    assert body["all"]["weeks"][0]["sources"]["all"]["rate"] == round(1 / 3, 3)
    assert body["all"]["signals"] == [
        {"signal": "mention", "approved": 0, "dropped": 2, "rate": 0.0, "top_drop_reason": "noise", "drop_reasons": {"noise": 2}},
        {"signal": "ask", "approved": 1, "dropped": 0, "rate": 1.0, "top_drop_reason": None, "drop_reasons": {}},
    ]


def run_at(db, at, usd):
    run = db.start_run("schedule", at)
    db.finish_run(run, "ok", cost_usd=usd)
    with db.connect() as c:
        c.execute("UPDATE runs SET started_at = ? WHERE id = ?", (at, run))


def test_cost_of_a_range(env):
    client, db, *_ = env
    assert client.get("/api/stats/cost?weeks=1").json() == {"usd": 0, "first_run": None}
    for at, usd in (("2026-10-20T15:00:00+00:00", 2.0), ("2026-11-03T15:00:00+00:00", 1.5), ("2026-11-10T15:00:00+00:00", 4.0)):
        run_at(db, at, usd)
    assert client.get("/api/stats/cost?weeks=1&end=2026-11-04").json() == {"usd": 1.5, "first_run": "2026-10-20"}
    assert client.get("/api/stats/cost?weeks=3&end=2026-11-04").json()["usd"] == 3.5


def test_digest_counts_the_runs_of_an_old_week(env):
    from datetime import datetime, timedelta, timezone
    client, db, *_ = env
    run_at(db, (datetime.now(timezone.utc) - timedelta(weeks=9)).replace(microsecond=0).isoformat(), 0.5)
    assert client.get("/api/digest?week=9").json()["sweeps"] == {"runs": 1, "cost_usd": 0.5}


def test_today_stats(env, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    from conftest import make_issue
    from todohub import pulls, stats
    from todohub.sources import SourceError
    client, db, fake, _ = env
    now = datetime.now(timezone.utc).replace(microsecond=0)
    def issue(created, state="unstarted"):
        return {"createdAt": created.isoformat(), "completedAt": None, "canceledAt": None, "state": {"type": state}}
    fake.issue_dates = [issue(now), issue(now, "completed"), issue(now, "canceled"), issue(now - timedelta(days=2))]
    fake.completed = [make_issue("ENG-5", "Ship Globex grade cut-lines", client="Globex", state="Done", completed=now.isoformat())]
    pr = {"repo": "acme/api", "number": 3, "title": "Retry exports", "merged_at": now.isoformat(), "lines": 12, "refs": ["ENG-5"]}
    seen = {}
    monkeypatch.setattr(pulls, "daily", lambda settings, env, today: seen.update(today=today) or {"merged": 1, "reviewed": 3, "merged_prs": [pr]})
    body = client.get("/api/stats/today").json()
    assert {k: v for k, v in body.items() if k != "stars"} == {"opened": 2, "linear_error": None, "reviewed": 3, "merged": 1, "github_error": None}
    assert [(s["kind"], s["ref"], s["group"]) for s in body["stars"]] == [("closed", "ENG-5", "Globex"), ("merged", "api #3", "Globex")]
    assert seen["today"] == datetime.now(ZoneInfo("America/New_York")).date()
    assert fake.issue_dates_since[:10] == seen["today"].isoformat()          # midnight in New York, as UTC
    assert fake.completed_since[:10] == stats.week_start(seen["today"]).isoformat()   # this week's stars, from Monday

    def gh_fails(*args):
        raise SourceError("gh is not signed in. Run gh auth login in a terminal.")
    monkeypatch.setattr(pulls, "daily", gh_fails)
    body = client.get("/api/stats/today").json()
    assert {k: v for k, v in body.items() if k != "stars"} == {"opened": 2, "linear_error": None, "reviewed": None, "merged": None,
                                                              "github_error": "gh is not signed in. Run gh auth login in a terminal."}
    assert [s["kind"] for s in body["stars"]] == ["closed"]                  # the issues still shine

    def no_key(*args):
        raise RuntimeError("No Linear API key.")
    todo = {**pr, "repo": "acme/todo-hub", "number": 4, "refs": []}
    monkeypatch.setattr(pulls, "daily", lambda settings, env, today: {"merged": 2, "reviewed": 3, "merged_prs": [pr, todo]})
    monkeypatch.setattr(fake, "my_completed_issues", no_key)               # the second Linear read fails: Linear is down
    db.set_meta("projects", ["TodoHub"])                                     # the names /api/meta saved last
    body = client.get("/api/stats/today").json()
    assert {k: v for k, v in body.items() if k != "stars"} == {"opened": None, "linear_error": "No Linear API key.", "reviewed": 3,
                                                              "merged": 2, "github_error": None}
    assert [(s["ref"], s["group"]) for s in body["stars"]] == [("api #3", "api"), ("todo-hub #4", "TodoHub")]   # no issue to link: the repo

    monkeypatch.setattr(pulls, "daily", gh_fails)
    assert client.get("/api/stats/today").json()["stars"] is None

    monkeypatch.setattr(pulls, "daily", pytest.fail)                         # Dev tools off: TodoHub does not run gh
    client.put("/api/settings/sides", json={"dev_tools": False})
    body = client.get("/api/stats/today").json()
    assert (body["reviewed"], body["merged"], body["github_error"]) == (None, None, None)


def test_balance_summary_runs_and_logs(env):
    from datetime import datetime, timezone
    from conftest import make_issue
    client, db, fake, _ = env
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    fake.completed = [make_issue("ENG-5", "Ship Globex grade cut-lines", client="Globex", state="Done", completed=now),
                      make_issue("ENG-6", "Refactor report", state="Done", completed=now)]
    fake.issues.append(make_issue("ENG-7", "Waiting on Pat: lead export", client="Globex", state="Pending"))
    week = client.get("/api/stats/balance?weeks=4").json()["weeks"][-1]
    assert week["client"] == 1 and week["internal"] == 1 and week["client_share"] == 0.5

    text = client.get("/api/clients/Globex/summary").json()["text"]
    assert "Done this week\n- Ship Globex grade cut-lines" in text
    assert "In progress\n- Rebin Globex grades" in text
    assert "Waiting on your side\n- lead export" in text and "ENG-" not in text
    assert client.get("/api/clients/Acme/summary").status_code == 404

    fake.issues = None                          # the header's dates read only what TodoHub stored
    assert client.get("/api/clients/Globex/dates").json() == {"next_meeting": None, "last_meeting": None, "notes": None, "deal": None, "renewal": None}

    settings = load_settings()
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    log = settings.log_dir / "sweep-1.log"
    log.write_text("--- prompt ---\nhello")
    rid = db.start_run("manual", now, str(log))
    outside = db.start_run("manual", now, "/etc/passwd")
    db.set_meta("run_scopes", {str(rid): "slack"})       # a Check now
    runs = client.get("/api/runs").json()
    assert [(r["id"], r["scope"]) for r in runs] == [(outside, None), (rid, "slack")]
    assert client.get(f"/api/runs/{rid}/log").json()["text"].endswith("hello")
    assert client.get(f"/api/runs/{outside}/log").json() == {"text": "", "missing": True}


def test_a_card_with_a_snooze_date_from_an_older_version_is_in_the_inbox():
    settings = load_settings()
    with sqlite3.connect(settings.db_path) as c:
        c.execute("CREATE TABLE candidates (id INTEGER PRIMARY KEY, run_id INTEGER, source TEXT NOT NULL, "
                  "source_id TEXT NOT NULL, source_url TEXT, title TEXT NOT NULL, title_key TEXT NOT NULL, "
                  "signal TEXT NOT NULL, why TEXT, excerpt TEXT, who TEXT, client_label TEXT, due_date TEXT, "
                  "priority INTEGER NOT NULL DEFAULT 0, possible_duplicate TEXT, status TEXT NOT NULL DEFAULT 'pending', "
                  "snooze_until TEXT, linear_identifier TEXT, linear_url TEXT, created_at TEXT NOT NULL, decided_at TEXT, "
                  "UNIQUE (source, source_id, title_key))")
        c.execute("INSERT INTO candidates (source, source_id, title, title_key, signal, snooze_until, created_at) "
                  "VALUES ('slack', 'a', 'Send the Globex plan', 'send the globex plan', 'ask', '2099-01-05', "
                  "'2026-11-01T00:00:00+00:00')")
    client = TestClient(create_app(settings, DB(settings.db_path), linear_factory=FakeLinear))
    assert [c["title"] for c in client.get("/api/candidates").json()] == ["Send the Globex plan"]


def test_hardening(env):
    client, db, fake, _ = env
    # DNS-rebinding style request: right port, foreign Host
    assert client.get("/api/candidates", headers={"Host": "evil.example"}).status_code == 403
    # "No priority" chosen in the card sticks
    cid = seed(db, priority=3)
    client.post(f"/api/candidates/{cid}/approve", json={"priority": 0})
    assert fake.created[-1]["priority"] == 0
    # a second approve can't slip in while one is in flight
    cid2 = seed(db, title="Another")
    assert db.claim(cid2) and not db.claim(cid2)
    assert client.post(f"/api/candidates/{cid2}/approve").status_code == 409
    db.release(cid2)
    assert db.get_candidate(cid2)["status"] == "pending"
    # a failed Linear call puts the candidate back in the Inbox
    fake.fail_titles = {"Another"}
    assert client.post(f"/api/candidates/{cid2}/approve").status_code == 502
    assert db.get_candidate(cid2)["status"] == "pending"


def test_close_uses_the_target_issues_team(env):
    client, db, fake, _ = env
    other = make_issue("OPS-3", "Rotate keys")
    other["team"] = {"id": "team-ops"}
    fake.issues.append(other)
    fake.team_states = lambda team_id: [{"id": "ops-done", "name": "Shipped", "type": "completed", "position": 3}]
    db.set_meta("open_issues", [{"identifier": "OPS-3", "title": "Rotate keys"}])
    cid = tools.propose_close(db, None, source="slack", source_id="C:7", source_url="https://x.slack.com/archives/C/p7",
                              target_issue="OPS-3", why="done", excerpt="rotated")["id"]
    assert client.post(f"/api/candidates/{cid}/approve").status_code == 200
    assert fake.updated[-1] == ("id-OPS-3", {"stateId": "ops-done"})


def test_categories_in_candidates_and_issues(env):
    client, db, fake, _ = env
    cid = seed(db, title="Draft the Globex readout deck")
    assert client.get("/api/candidates").json()[0]["category"] == "writing"
    client.patch(f"/api/candidates/{cid}", json={"category": "analysis"})
    body = client.post(f"/api/candidates/{cid}/approve").json()
    fake.issues.append(make_issue("ENG-99", "Draft the Globex readout deck"))
    cats = {i["identifier"]: i["category"] for i in client.get("/api/issues").json()}
    assert cats["ENG-99"] == "analysis"          # the type you approved wins over the title rule
    assert cats["ENG-2"] == "code"               # "Fix outcome report copy" + Bug label
    assert client.patch(f"/api/candidates/{seed(db, title='x')}", json={"category": "nope"}).status_code == 422


def test_issue_answers_keep_the_type_you_approved(env):
    from datetime import datetime as dt, timezone as tz
    client, db, fake, _ = env
    cid = seed(db, title="Draft the Globex readout deck", category="analysis")
    issue = client.post(f"/api/candidates/{cid}/approve").json()["issue"]
    assert (issue["identifier"], issue["category"]) == ("ENG-99", "analysis")     # the Bug label's rule gives "code"
    fake.issues.append(make_issue("ENG-99", "Draft the Globex readout deck"))
    assert client.patch("/api/issues/id-ENG-99", json={"priority": 2}).json()["category"] == "analysis"
    assert client.post("/api/issues/id-ENG-99/restore").json()["category"] == "analysis"
    db.set_meta("open_issues", [{"identifier": "ENG-99", "title": "Draft the Globex readout deck"}])
    db.set_meta("open_issue_identifiers", ["ENG-99"])
    upd = tools.propose_update(db, None, source="slack", source_id="C1:2", source_url="https://x/p2",
                               target_issue="ENG-99", comment="Readout moved.", why="w", excerpt="e")["id"]
    assert client.post(f"/api/candidates/{upd}/approve").json()["issue"]["category"] == "analysis"
    dup = seed(db, source_id="C1:3", title="Add the lift chart", possible_duplicate="ENG-99", category="analysis")
    assert client.post(f"/api/candidates/{dup}/merge", json={"comment": "More."}).json()["issue"]["category"] == "analysis"
    fake.completed = [make_issue("ENG-99", "Draft the Globex readout deck", state="Done",
                                 completed=dt.now(tz.utc).isoformat())]
    assert client.get("/api/brief").json()["completed_today"][0]["category"] == "analysis"


def test_logos_endpoint(env, monkeypatch):
    from todohub import logos
    client, *_ = env
    assert client.get("/api/settings").json()["client_logos"] is False
    monkeypatch.setattr(logos, "_download", lambda d, c: b"\x89PNG\r\n\x1a\n" + b"\0" * 200)
    (load_settings().home / "client_domains.json").write_text(
        '{"Globex": "globex.example", "Initech": "initech.example", "Hooli": null}'
    )
    # Off by default: no web lookup, uncached domains stay null.
    r = client.get("/api/logos", params={"clients": "Globex|Hooli|Unknown Co"}).json()
    assert r == {"Globex": None, "Hooli": None, "Unknown Co": None}
    # Opting in via Settings enables the download and persists the setting.
    s = client.put("/api/settings/client-logos", json={"client_logos": True})
    assert s.status_code == 200 and s.json()["client_logos"] is True
    assert load_settings().client_logos is True
    r2 = client.get("/api/logos", params={"clients": "Globex|Hooli|Unknown Co"}).json()
    assert r2["Globex"] and r2["Globex"].startswith("data:image/png;base64,")
    assert r2["Hooli"] is None and r2["Unknown Co"] is None
    # Turning it back off serves cached Globex and leaves uncached Initech null without hitting the web.
    assert client.put("/api/settings/client-logos", json={"client_logos": False}).json()["client_logos"] is False
    assert load_settings().client_logos is False
    monkeypatch.setattr(logos, "_download", lambda d, c: (_ for _ in ()).throw(AssertionError("unexpected network call")))
    r3 = client.get("/api/logos", params={"clients": "Globex|Initech|Hooli"}).json()
    assert r3["Globex"] == r2["Globex"] and r3["Initech"] is None and r3["Hooli"] is None


# ---- undo ---------------------------------------------------------------------------------------
def test_undo_approve_trashes_issues_and_returns_to_inbox(env):
    client, db, fake, _ = env
    cid = seed(db, subtasks=[{"title": "Pull the list"}, {"title": "Send to Sam"}])
    assert client.post(f"/api/candidates/{cid}/approve").status_code == 200
    r = client.post(f"/api/candidates/{cid}/undo")
    assert r.status_code == 200, r.text
    assert r.json()["kept_label"] is None
    assert fake.deleted_issues == ["id-ENG-101", "id-ENG-100", "id-ENG-99"]   # subtasks first
    c = r.json()["candidate"]
    assert c["status"] == "pending" and c["linear_identifier"] is None
    assert [x["id"] for x in client.get("/api/candidates").json()] == [cid]
    assert db.get_undo(cid) is None
    assert client.post(f"/api/candidates/{cid}/undo").status_code == 409     # nothing left to undo
    # approving again works and makes a fresh issue
    assert client.post(f"/api/candidates/{cid}/approve").status_code == 200


def test_undo_resumes_after_a_linear_failure(env):
    client, db, fake, _ = env
    cid = seed(db, subtasks=[{"title": "Pull the list"}])
    client.post(f"/api/candidates/{cid}/approve")
    fake.fail_delete = {"id-ENG-99"}                  # the parent won't delete
    r = client.post(f"/api/candidates/{cid}/undo")
    assert r.status_code == 502 and "Try again" in r.json()["error"]
    assert db.get_candidate(cid)["status"] == "approved"
    assert db.get_undo(cid) == {"issues": ["id-ENG-99"]}   # the subtask is already gone
    fake.fail_delete = set()
    assert client.post(f"/api/candidates/{cid}/undo").status_code == 200
    assert fake.deleted_issues == ["id-ENG-100", "id-ENG-99"]


def test_undo_close_reopens_and_deletes_comment(env):
    client, db, fake, _ = env
    db.set_meta("open_issues", [{"identifier": "ENG-1", "title": "Rebin Globex grades"}])
    close = tools.propose_close(db, None, source="slack", source_id="C1:2", source_url="https://x/p1",
                                target_issue="ENG-1", why="Sent.", excerpt="here")["id"]
    client.post(f"/api/candidates/{close}/approve")
    assert db.get_undo(close)["restore"] == {"stateId": "s-Todo"}
    r = client.post(f"/api/candidates/{close}/undo")
    assert r.status_code == 200, r.text
    assert fake.updated[-1] == ("id-ENG-1", {"stateId": "s-Todo"})     # back to its old status
    assert fake.deleted_comments == ["comment-1"] and fake.deleted_issues == []

    upd = tools.propose_update(db, None, source="slack", source_id="C1:3", source_url="https://x/p2",
                               target_issue="ENG-1", comment="Moved.", why="w", excerpt="e")["id"]
    client.post(f"/api/candidates/{upd}/approve")
    assert client.post(f"/api/candidates/{upd}/undo").status_code == 200
    assert fake.deleted_comments == ["comment-1", "comment-2"]


def test_undo_of_closes_last_one_first_puts_today_back_in_order(env):
    client, db, fake, _ = env
    db.set_meta("open_issues", [{"identifier": i["identifier"], "title": i["title"]} for i in fake.issues])
    client.put("/api/today", json={"issue_ids": ["id-ENG-1", "id-ENG-2"]})
    closes = [tools.propose_close(db, None, source="slack", source_id=f"C1:{ident}", source_url="https://x/p1",
                                  target_issue=ident, why="Sent.", excerpt="here")["id"] for ident in ("ENG-1", "ENG-2")]
    for cid in closes:
        assert client.post(f"/api/candidates/{cid}/approve").status_code == 200
    assert client.get("/api/today").json()["items"] == []
    for cid in reversed(closes):
        assert client.post(f"/api/candidates/{cid}/undo").status_code == 200
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1", "id-ENG-2"]


def test_undo_drop_and_old_approvals(env):
    client, db, fake, _ = env
    cid = seed(db)
    client.post(f"/api/candidates/{cid}/drop", json={"reason": "noise"})
    c = client.post(f"/api/candidates/{cid}/undo").json()["candidate"]
    assert c["status"] == "pending" and c["drop_reason"] is None
    # approved before undo existed: no record, so it says so instead of guessing
    old = seed(db, source_id="C1:9", title="Old one")
    db.decide(old, "approved", "ENG-5", "https://linear.app/x/issue/ENG-5")
    r = client.post(f"/api/candidates/{old}/undo")
    assert r.status_code == 409 and "before undo existed" in r.json()["error"]


# ---- duplicates -------------------------------------------------------------------------------
def dup_env(db):
    db.set_meta("open_issues", [{"identifier": "ENG-1", "title": "Rebin Globex grades"}])
    db.set_meta("open_issue_identifiers", ["ENG-1"])


def test_duplicate_advice_from_sweep_or_worked_out(env):
    client, db, fake, _ = env
    dup_env(db)
    a = seed(db, source_id="C1:a", title="Rebin Globex grades", possible_duplicate="eng-1")
    b = seed(db, source_id="C1:b", title="Send Jordan the rebinned grade table", possible_duplicate="ENG-1")
    c = seed(db, source_id="C1:c", title="Rebin Globex grades for Q2", possible_duplicate="ENG-1",
             duplicate_advice="new", duplicate_reason="Q2 is a separate deliverable")
    d = seed(db, source_id="C1:d", title="Unrelated", duplicate_advice="drop")      # no duplicate: no advice
    rows = {r["id"]: r for r in client.get("/api/candidates").json()}
    assert rows[a]["duplicate_advice"] == "drop" and "ENG-1" in rows[a]["duplicate_reason"]
    assert rows[b]["duplicate_advice"] == "merge"
    assert (rows[c]["duplicate_advice"], rows[c]["duplicate_reason"]) == ("new", "Q2 is a separate deliverable")
    assert rows[d]["duplicate_advice"] is None
    # candidates saved before advice existed get one when listed
    db.update_candidate(b, title="Send Jordan the rebinned grade table")
    with db.connect() as conn:
        conn.execute("UPDATE candidates SET duplicate_advice = NULL, duplicate_reason = NULL WHERE id = ?", (a,))
    assert {r["id"]: r for r in client.get("/api/candidates").json()}[a]["duplicate_advice"] == "drop"


def test_merge_adds_comment_links_and_subtasks_then_undoes(env):
    client, db, fake, _ = env
    dup_env(db)
    fake.existing_links = {"id-ENG-1": ["https://example.slack.com/archives/C1/p1"]}   # source already linked
    cid = seed(db, title="Send Jordan the rebinned grade table", possible_duplicate="ENG-1", due_date="2026-11-09",
               links=[{"url": "https://docs.google.com/d/9", "title": "Grade table"}],
               subtasks=[{"title": "Export the table"}])
    r = client.post(f"/api/candidates/{cid}/merge", json={"comment": "**More from Slack · Sam:** Send Jordan the table"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["candidate"]["status"] == "approved" and body["candidate"]["linear_identifier"] == "ENG-1"
    assert fake.comments[0] == ("id-ENG-1", "**More from Slack · Sam:** Send Jordan the table\n\n"
                                "**Source:** [Slack message](https://example.slack.com/archives/C1/p1)\n\n"
                                "_Merged from TodoHub._")
    assert db.get_candidate(cid)["comment"] == "**More from Slack · Sam:** Send Jordan the table"
    assert fake.updated == []                       # no flag: the issue's fields stay
    assert fake.links == [("id-ENG-1", "https://docs.google.com/d/9", "Grade table")]   # no second source link
    assert fake.created[0]["parent_id"] == "id-ENG-1" and fake.created[0]["title"] == "Export the table"
    assert [s["title"] for s in body["subtasks"]] == ["Export the table"]
    assert client.post(f"/api/candidates/{cid}/merge", json={"comment": "Again."}).status_code == 409

    r = client.post(f"/api/candidates/{cid}/undo")
    assert r.status_code == 200, r.text
    assert fake.deleted_comments == ["comment-1"] and fake.deleted_attachments == ["att-1"]
    assert fake.deleted_issues == ["id-ENG-99"]
    assert r.json()["candidate"]["status"] == "pending"


def test_merge_sub_issues_follow_the_target(env):
    client, db, fake, _ = env
    dup_env(db)
    fake.issues[0].update(team={"id": "team-ops"}, project={"id": "p-ops", "name": "Ops"})
    reads = []

    def ops_states(team_id):
        reads.append(team_id)
        return [{"id": "ops-next", "name": "Next", "type": "unstarted", "position": 1}]
    fake.team_states = ops_states
    cid = seed(db, title="Send Jordan the table", possible_duplicate="ENG-1", priority=2,
               subtasks=[{"title": "Export the table", "due_date": "2026-11-12"}, {"title": "Send it"}])
    r = client.post(f"/api/candidates/{cid}/merge", json={"comment": "More."})
    assert r.status_code == 200, r.text
    made = fake.created[0]
    assert (made["team_id"], made["state_id"], made["project_id"]) == ("team-ops", "ops-next", "p-ops")
    assert (made["label_ids"], made["priority"], made["due_date"]) == (["l-Initech & Co"], 2, "2026-11-12")
    assert [x["title"] for x in fake.created] == ["Export the table", "Send it"]
    assert reads == ["team-ops"]          # the target team's statuses are read once, not once per subtask

    def unreachable(team_id):
        raise LinearError("Can't reach Linear")
    fake.team_states = unreachable
    cid = seed(db, source_id="C1:z", title="Another", possible_duplicate="ENG-1",
               subtasks=[{"title": "Export the table"}, {"title": "Send it"}])
    r = client.post(f"/api/candidates/{cid}/merge", json={"comment": "More."})
    assert r.status_code == 200, r.text
    assert r.json()["warnings"] == ["Subtask not created (Export the table): Can't reach Linear",
                                    "Subtask not created (Send it): Can't reach Linear"]
    assert len(fake.created) == 2


def test_merge_needs_a_flagged_duplicate(env):
    client, db, fake, _ = env
    cid = seed(db)
    assert client.post(f"/api/candidates/{cid}/merge").status_code == 400


def test_merge_needs_a_comment(env):
    client, db, fake, _ = env
    dup_env(db)
    cid = seed(db, possible_duplicate="ENG-1")
    r = client.post(f"/api/candidates/{cid}/merge")
    assert r.status_code == 400 and "comment" in r.json()["error"]
    assert fake.comments == [] and db.get_candidate(cid)["status"] == "pending"
    long = "x" * 2300                    # a 1,000-character why and quote, the title and the labels
    assert client.post(f"/api/candidates/{cid}/merge", json={"comment": long}).status_code == 200
    assert fake.comments[0][1].startswith(long + "\n\n**Source:**")


def test_merge_moves_the_due_date_and_raises_the_priority_then_undoes(env):
    client, db, fake, _ = env
    dup_env(db)
    fake.issues[0].update(dueDate="2026-11-28", priority=3)
    cid = seed(db, possible_duplicate="ENG-1", due_date="2026-11-20", priority=2)
    r = client.post(f"/api/candidates/{cid}/merge",
                    json={"comment": "More.", "move_due_date": True, "raise_priority": True})
    assert r.status_code == 200, r.text
    assert fake.updated == [("id-ENG-1", {"dueDate": "2026-11-20", "priority": 2})]
    assert (r.json()["issue"]["due_date"], r.json()["issue"]["priority"]) == ("2026-11-20", 2)
    assert db.get_undo(cid)["restore"] == {"dueDate": "2026-11-28", "priority": 3}
    assert client.post(f"/api/candidates/{cid}/undo").status_code == 200
    assert fake.updated[-1] == ("id-ENG-1", {"dueDate": "2026-11-28", "priority": 3})
    assert fake.deleted_comments == ["comment-1"]


def test_merge_moves_only_the_due_date(env):
    client, db, fake, _ = env
    dup_env(db)
    cid = seed(db, possible_duplicate="ENG-1", due_date="2026-11-20", priority=2)
    r = client.post(f"/api/candidates/{cid}/merge", json={"comment": "More.", "move_due_date": True})
    assert r.status_code == 200, r.text
    assert fake.updated == [("id-ENG-1", {"dueDate": "2026-11-20"})]
    assert db.get_undo(cid)["restore"] == {"dueDate": None}


def test_merge_changes_only_what_is_still_sooner_or_higher(env):
    client, db, fake, _ = env
    dup_env(db)
    fake.issues[0].update(dueDate="2026-11-15", priority=1)      # changed in Linear since the app read it
    cid = seed(db, possible_duplicate="ENG-1", due_date="2026-11-20", priority=2)
    r = client.post(f"/api/candidates/{cid}/merge",
                    json={"comment": "More.", "move_due_date": True, "raise_priority": True})
    assert r.status_code == 200, r.text
    assert fake.updated == [] and "restore" not in db.get_undo(cid)
    fake.issues[0].update(dueDate="2026-11-28", priority=0)      # no priority: any priority is higher
    cid = seed(db, source_id="C1:y", possible_duplicate="ENG-1", due_date="2026-11-20", priority=4)
    client.post(f"/api/candidates/{cid}/merge", json={"comment": "More.", "move_due_date": True, "raise_priority": True})
    assert fake.updated == [("id-ENG-1", {"dueDate": "2026-11-20", "priority": 4})]


def test_merge_stays_when_the_field_update_fails(env):
    client, db, fake, _ = env
    dup_env(db)

    def refuse(issue_id, changes):
        raise LinearError("Can't reach Linear")
    fake.update_issue = refuse
    cid = seed(db, possible_duplicate="ENG-1", due_date="2026-11-20", priority=2)
    r = client.post(f"/api/candidates/{cid}/merge",
                    json={"comment": "More.", "move_due_date": True, "raise_priority": True})
    assert r.status_code == 200, r.text
    assert r.json()["candidate"]["status"] == "approved"
    assert r.json()["warnings"] == ["ENG-1's due date and priority were not changed: Can't reach Linear"]
    assert "restore" not in db.get_undo(cid)


def test_issue_preview(env):
    client, db, fake, _ = env
    r = client.get("/api/issues/ENG-1/preview")
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["identifier"] == "ENG-1" and p["client"] == "Globex" and p["assignee"] == "Thibault"
    assert p["description"].startswith("Rebin the grades") and p["comment_count"] == 4
    assert [c["body"] for c in p["comments"]] == ["note 2", "note 3", "note 4"]     # latest three, oldest first
    assert client.get("/api/issues/ENG-404/preview").status_code == 502


@pytest.mark.parametrize("raw, truncated", [
    ("x" * PREVIEW_DESCRIPTION, False),
    ("x" * (PREVIEW_DESCRIPTION + 1), True),
    ("  " + "x" * PREVIEW_DESCRIPTION + "\n\n", False),      # surrounding whitespace doesn't count
])
def test_issue_preview_says_when_the_description_was_cut(env, raw, truncated):
    client, _, fake, _ = env
    preview = fake.issue_preview
    fake.issue_preview = lambda ident: {**preview(ident), "description": raw}
    p = client.get("/api/issues/ENG-1/preview").json()
    assert (p["description_truncated"], len(p["description"])) == (truncated, PREVIEW_DESCRIPTION)


def test_issue_preview_lists_sub_issues(env):
    client, _, fake, _ = env
    parent = {"id": "id-ENG-1", "identifier": "ENG-1", "title": "Rebin Globex grades"}
    mine = make_issue("ENG-5", "Check the CSV", state="Done")
    mine.update(parent=parent, team={"id": "team-eng"}, assignee={"name": "Sam"}, createdAt="2026-11-05T10:00:00Z")
    other = make_issue("OPS-7", "Rotate the key")
    other.update(parent=parent, team={"id": "team-ops"}, createdAt="2026-11-04T10:00:00Z")
    grand = make_issue("ENG-6", "Count the rows")
    grand.update(parent={"id": "id-ENG-5", "identifier": "ENG-5", "title": "Check the CSV"}, createdAt="2026-11-06T10:00:00Z")
    fake.issues += [mine, other, grand]
    subs = client.get("/api/issues/ENG-1/preview").json()["sub_issues"]
    assert [(s["identifier"], s["state"]["name"], s["assignee"]) for s in subs] == [
        ("OPS-7", "Todo", None), ("ENG-5", "Done", "Sam")]
    # One more level, for the pane's tree; Linear's query stops there.
    assert [[g["identifier"] for g in s["sub_issues"]] for s in subs] == [[], ["ENG-6"]]
    assert subs[1]["sub_issues"][0]["sub_issues"] == []
    assert client.get("/api/issues/ENG-2/preview").json()["sub_issues"] == []


# ---- reply drafts -------------------------------------------------------------------------------
def test_reply_drafts_kept_for_asks(env):
    client, db, _, _ = env
    mail = seed(db, source="gmail", source_id="18f2c0ffee12ab", source_url="https://mail.google.com/mail/u/0/#all/18f2c0ffee12ab",
                reply_draft="  Sure, I'll send it Thursday.  ")
    slack = seed(db, source_id="C1:2.0", reply_draft="On it!")
    meeting = seed(db, source="grain", source_id="m1", signal="action_item", source_url="https://grain.com/share/recording/m1",
                   reply_draft="Should be dropped")
    rows = {r["id"]: r for r in client.get("/api/candidates").json()}
    assert rows[mail]["reply_draft"] == "Sure, I'll send it Thursday."
    assert rows[slack]["reply_draft"] == "On it!" and rows[meeting]["reply_draft"] is None

    assert client.patch(f"/api/candidates/{slack}", json={"reply_draft": "On it, tomorrow."}).json()["reply_draft"] == "On it, tomorrow."


# ---- morning brief and wrap-up ----------------------------------------------------------------
def test_brief_when_linear_fails(env, monkeypatch):
    """Today reads `error` to say that Linear could not be read: the closed issues are then [], not a count of 0."""
    from todohub.linear import LinearError
    client, _, fake, _ = env
    def down(*args):
        raise LinearError("Linear is down.")
    monkeypatch.setattr(fake, "my_completed_issues", down)
    r = client.get("/api/brief")
    assert r.status_code == 200
    assert r.json()["completed_today"] == [] and r.json()["error"] == "Linear is down."


def test_agenda_brief_and_carry_over(env, monkeypatch):
    from todohub import api as api_mod
    client, db, fake, _ = env
    day = client.get("/api/today").json()["day"]
    rid = db.start_run("schedule", "2026-11-04T13:00:00+00:00")
    out = tools.report_agenda(db, rid, day=day, events=[
        {"start": "14:00", "end": "14:30", "title": "Globex weekly", "external": True,
         "link": "https://www.google.com/calendar/event?eid=abc"},
        {"start": "09:30", "end": "nope", "title": "Standup", "link": "https://evil.example/x"},
        {"start": "all day", "title": "Holiday"},
    ])
    assert out["events"] == 2
    from datetime import datetime as dt, timezone as tz
    fake.completed = [make_issue("ENG-7", "Shipped the deck", state="Done", completed=dt.now(tz.utc).isoformat()),
                      make_issue("ENG-8", "Done last month", state="Done", completed="2026-10-01T15:00:00Z")]
    b = client.get("/api/brief").json()
    assert [e["title"] for e in b["agenda"]] == ["Standup", "Globex weekly"]          # sorted, all-day skipped
    assert b["agenda"][0]["link"] is None and b["agenda"][0]["end"] is None          # bad link and time dropped
    assert b["agenda"][1]["external"] is True and b["agenda"][1]["link"] == "https://www.google.com/calendar/event?eid=abc"
    assert [i["identifier"] for i in b["completed_today"]] == ["ENG-7"]
    assert b["waiting_state"] == "Pending" and b["next_day"] > day and b["error"] is None

    assert b["next_agenda"] is None                                                    # tomorrow not read yet
    tools.report_agenda(db, rid, day=b["next_day"], events=[{"start": "09:30", "end": "09:45", "title": "Standup"}])
    b2 = client.get("/api/brief").json()
    assert [e["title"] for e in b2["next_agenda"]] == ["Standup"] and len(b2["agenda"]) == 2   # both days kept
    left = load_settings().working_days_left(date.fromisoformat(day))
    assert [d["day"] for d in b2["week"]] == [d.isoformat() for d in left] and b2["estimates"] == {}
    assert all(len(d["agenda"]) == 2 for d in b2["week"] if d["day"] == day)
    for n in range(10, 22):
        tools.report_agenda(db, rid, day=f"2001-01-{n}", events=[])
    assert len(db.get_meta("agendas")) == tools.KEPT_AGENDAS and day in db.get_meta("agendas")      # only the latest few days

    db.set_meta("agendas", {})
    db.set_meta("agenda", {"day": "2001-01-01", "events": [{"start": "09:00", "title": "old"}]})
    assert client.get("/api/brief").json()["agenda"] is None                          # yesterday's agenda isn't shown
    db.set_meta("agenda", {"day": day, "events": [{"start": "09:00", "title": "legacy"}]})
    assert client.get("/api/brief").json()["agenda"][0]["title"] == "legacy"           # older single-day format still read

    r = client.post("/api/today/carry", json={"issue_ids": ["id-ENG-1", "id-ENG-2"]}).json()
    assert r["day"] == b["next_day"] and [i["issue_id"] for i in r["items"]] == ["id-ENG-1", "id-ENG-2"]
    r = client.post("/api/today/carry", json={"issue_ids": ["id-ENG-2", "id-ENG-3"]}).json()
    assert [i["issue_id"] for i in r["items"]] == ["id-ENG-1", "id-ENG-2", "id-ENG-3"]  # merged, no repeats


# ---- marked items -------------------------------------------------------------------------------
def test_marked_item_always_gets_one_card(env):
    client, db, _, _ = env
    db.add_mute("channel", "slack", "C1", "#data-alerts")
    db.mark_seen("slack", "C1:1.0")                              # a sweep read it and found no task
    assert tools.is_seen(db, "slack", "C1:1.0")["seen"] and not tools.is_seen(db, "slack", "C1:1.0", marked=True)["seen"]
    args = dict(source="slack", source_id="C1:1.0", title="Send Sam the Q1 deck", why="You saved it.", excerpt="the deck?",
                source_url="https://example.slack.com/archives/C1/p1", reply_draft="On it.")
    assert tools.add_candidate(db, None, signal="ask", **args)["status"] == "muted"
    assert tools.add_candidate(db, None, signal="marked", **args)["status"] == "added"
    [card] = client.get("/api/candidates").json()
    assert (card["signal"], card["reply_draft"]) == ("marked", "On it.")
    client.post(f"/api/candidates/{card['id']}/drop", json={"reason": "other"})
    assert tools.is_seen(db, "slack", "C1:1.0", marked=True)["seen"]              # one card, also after you drop it


# ---- recaps -------------------------------------------------------------------------------------
def test_recap_waits_until_it_is_done(env):
    client, db, _, _ = env
    meeting = "0b8f7a52-1111-4c3d-9e2f-000000000001"
    recap = dict(title=" Globex weekly ", who="Jordan, Kim", source_url="https://grain.example.com/share/1", text=" Hi Jordan,\n\nThank you.\n")
    assert tools.report_recap(db, 1, meeting_id=f"{meeting}#recap", **recap) == {"status": "recorded"}
    assert tools.report_recap(db, 2, meeting_id=meeting, **recap | {"text": "Again"}) == {"status": "already_recorded"}
    [r] = client.get("/api/recaps").json()
    assert (r["meeting_id"], r["title"], r["text"]) == (meeting, "Globex weekly", "Hi Jordan,\n\nThank you.")
    assert client.put(f"/api/recaps/{meeting}", json={"done": True}).json() == {"done": True}
    assert client.get("/api/recaps").json() == []
    assert tools.report_recap(db, 3, meeting_id=meeting, **recap) == {"status": "already_recorded"}      # a copied one does not come back
    client.put(f"/api/recaps/{meeting}", json={"done": False})
    assert len(client.get("/api/recaps").json()) == 1
    assert client.put("/api/recaps/other", json={"done": True}).status_code == 404
    for bad in ({"text": " "}, {"title": ""}, {"source_url": "javascript:alert(1)"}):
        with pytest.raises(tools.ToolError):
            tools.report_recap(db, 1, meeting_id="other", **recap | bad)
    with pytest.raises(tools.ToolError):
        tools.report_recap(db, None, meeting_id="other", **recap)


# ---- mute rules ---------------------------------------------------------------------------------
def test_mute_suggestion_rule_and_enforcement(env):
    from todohub import mutes, sweep
    client, db, fake, _ = env
    bot = dict(source="slack", sender="AlertBot", channel="#data-alerts", client_label=None)
    ids = [seed(db, source_id=f"C9ALERT:{n}.0", title=f"Alert {n}", **bot) for n in range(4)]
    keys = {k["kind"]: k for k in client.get("/api/candidates").json()[0]["mute_keys"]}
    assert keys["channel"] == {"kind": "channel", "source": "slack", "value": "C9ALERT", "label": "#data-alerts"}
    assert keys["sender"]["value"] == "alertbot"

    # two drops: too few; an "already done" drop doesn't count; the third noise drop does
    client.post(f"/api/candidates/{ids[0]}/drop", json={"reason": "noise"})
    client.post(f"/api/candidates/{ids[1]}/drop", json={"reason": "already_done"})
    client.post(f"/api/candidates/{ids[2]}/drop", json={"reason": "not_mine"})
    assert client.get(f"/api/candidates/{ids[2]}/mute-suggestion").json()["suggestion"] is None
    client.post(f"/api/candidates/{ids[3]}/drop", json={"reason": "noise"})
    s = client.get(f"/api/candidates/{ids[3]}/mute-suggestion").json()["suggestion"]
    assert s["drops"] == 3 and s["kind"] in ("sender", "channel")

    # "not now" is remembered for that key
    client.post("/api/mutes/decline", json={k: s[k] for k in ("kind", "source", "value", "label")})
    nxt = client.get(f"/api/candidates/{ids[3]}/mute-suggestion").json()["suggestion"]
    assert nxt is None or nxt["kind"] != s["kind"]

    # muting the channel drops what's waiting from it, and the sweep can't add more
    waiting = seed(db, source_id="C9ALERT:9.0", title="Alert 9", **bot)
    other = seed(db, source_id="C1:7.0", title="Real ask")
    r = client.post("/api/mutes", json={"kind": "channel", "source": "slack", "value": "C9ALERT",
                                        "label": "#data-alerts", "drop_pending": True}).json()
    assert r["dropped_ids"] == [waiting] and db.get_candidate(other)["status"] == "pending"
    out = tools.add_candidate(db, None, source="slack", source_id="C9ALERT:10.0", title="Alert 10", signal="ask",
                              why="w", excerpt="e", source_url="https://example.slack.com/archives/C9ALERT/p10")
    assert out["status"] == "muted" and db.is_seen("slack", "C9ALERT:10.0")
    assert client.get("/api/mutes").json()[0]["blocked"] == 1
    from datetime import datetime as dt, timezone as tz
    prompt = sweep.build_prompt(load_settings(), sweep.User("Ada Lovelace"), dt.now(tz.utc), [], [], [],
                                muted=db.list_mutes())
    assert "### Muted sources" in prompt and "Slack channel #data-alerts" in prompt

    # unmuting lets it through again
    assert client.delete(f"/api/mutes/{r['rule']['id']}").status_code == 200
    assert tools.add_candidate(db, None, source="slack", source_id="C9ALERT:11.0", title="Alert 11", signal="ask",
                               why="w", excerpt="e", source_url="https://example.slack.com/archives/C9ALERT/p11")["status"] == "added"
    assert client.delete(f"/api/mutes/{r['rule']['id']}").status_code == 404


def test_mute_keys_for_email_dm_and_github():
    from todohub import mutes
    assert mutes.keys({"source": "gmail", "source_id": "m1", "sender": "News@Vendor.com"}) == [
        {"kind": "sender", "source": "gmail", "value": "news@vendor.com", "label": "News@Vendor.com"}]
    assert mutes.keys({"source": "slack", "source_id": "D123:1.0", "sender": "Sam"}) == [
        {"kind": "sender", "source": "slack", "value": "sam", "label": "Sam"}]        # a DM: no channel key
    gh = mutes.keys({"source": "github", "source_id": "https://github.com/Acme/Widgets/pull/9",
                     "source_url": "https://github.com/Acme/Widgets/pull/9", "sender": "dependabot"})
    assert {k["kind"]: k["value"] for k in gh} == {"sender": "dependabot", "repo": "acme/widgets"}


# ---- due-date slips -----------------------------------------------------------------------------
def test_due_date_slips(env):
    client, db, fake, _ = env
    h = lambda at, old, new, who="Thibault": {"createdAt": at, "fromDueDate": old, "toDueDate": new, "actor": {"name": who}}
    fake.due_history = [
        {"id": "id-ENG-1", "identifier": "ENG-1", "title": "Rebin Globex grades", "url": "u1", "dueDate": "2026-11-12",
         "labels": {"nodes": [{"name": "Globex", "parent": {"name": "client"}}]},
         "history": {"nodes": [h("2026-10-20T10:00:00Z", None, "2026-10-24"),          # first date: not a slip
                               h("2026-10-23T10:00:00Z", "2026-10-24", "2026-10-31"),  # +7
                               h("2026-10-30T10:00:00Z", "2026-10-31", "2026-10-28"),  # earlier: not a slip
                               h("2026-11-02T10:00:00Z", "2026-10-28", "2026-11-12", "Jordan")]}},  # +15
        {"id": "id-ENG-2", "identifier": "ENG-2", "title": "Fix copy", "url": "u2", "dueDate": "2026-11-20",
         "labels": {"nodes": []}, "history": {"nodes": [h("2026-11-01T10:00:00Z", "2026-11-10", None)]}},  # cleared
    ]
    fake.due_history_calls = 0
    r = client.get("/api/slips").json()
    assert r["checked"] == 2 and r["error"] is None and list(r["slips"]) == ["id-ENG-1"]
    s = r["slips"]["id-ENG-1"]
    assert (s["count"], s["days"], s["client"]) == (2, 22, "Globex")
    assert [(c["from"], c["to"], c["by"]) for c in s["changes"]] == [("2026-10-24", "2026-10-31", "Thibault"),
                                                                     ("2026-10-28", "2026-11-12", "Jordan")]
    client.get("/api/slips")
    assert fake.due_history_calls == 1                  # cached
    client.get("/api/slips?refresh=true")
    assert fake.due_history_calls == 2



def test_due_date_slips_with_timestamps():
    """Linear's history can send due dates as midnight UTC timestamps, not plain dates."""
    from todohub import stats
    issue = {"id": "id-ENG-3", "identifier": "ENG-3", "title": "Deck", "dueDate": "2026-11-09", "labels": {"nodes": []},
             "history": {"nodes": [{"createdAt": "2026-11-02T10:00:00Z", "fromDueDate": "2026-11-06T00:00:00.000Z",
                                    "toDueDate": "2026-11-09T00:00:00.000Z", "actor": {"name": "Thibault"}}]}}
    s = stats.due_slips([issue])["id-ENG-3"]
    assert (s["count"], s["days"]) == (1, 3)
    assert (s["changes"][0]["from"], s["changes"][0]["to"]) == ("2026-11-06", "2026-11-09")

def test_digest_endpoint(env):
    from datetime import datetime, timezone
    from conftest import make_issue
    client, db, fake, _ = env
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    fake.completed = [make_issue("ENG-5", "Ship Globex grade cut-lines", client="Globex", state="Done", completed=now)]
    d = client.get("/api/digest").json()
    assert d["current"] and d["closed"]["total"] == 1 and d["wins"][0]["identifier"] == "ENG-5"
    assert d["headline"] == "1 issue closed."
    assert client.get("/api/digest?week=1").json()["current"] is False


# ---- candidates handled in Linear by hand ---------------------------------------------------------
def test_handled_in_linear(env):
    from todohub import handled
    client, db, fake, _ = env
    db.set_meta("open_issue_identifiers", ["ENG-1"])
    deck = seed(db, source_id="C1:1.0", title="Send Sam the Q1 review deck")
    dup = seed(db, source_id="C1:2.0", title="Rebin the Initech grades", possible_duplicate="ENG-1")
    other = seed(db, source_id="C1:3.0", title="Plan the offsite agenda", client_label=None)
    made = seed(db, source_id="C1:4.0", title="Fix outcome report copy for Initech", client_label=None)
    later = "2999-01-01T00:00:00Z"                       # created after every candidate
    closed_deck = make_issue("ENG-9", "Send Sam the Q1 review deck!", client="Initech & Co", state="Done",
                             completed="2026-11-04T15:00:00Z")
    closed_dup = make_issue("ENG-1", "Rebin Globex grades", client="Globex", state="Canceled")
    closed_dup["state"]["type"] = "canceled"
    fake.closed = [closed_deck, closed_dup]
    fake.issues = [dict(make_issue("ENG-12", "Fix the outcome report copy for Initech"), createdAt=later)]

    assert client.post("/api/candidates/recheck").json() == {"flagged": 3}
    rows = {c["id"]: c for c in client.get("/api/candidates").json()}
    h = rows[deck]["handled"]
    assert (h["identifier"], h["how"], h["why"]) == ("ENG-9", "closed", "similar title") and h["url"]
    assert (rows[dup]["handled"]["identifier"], rows[dup]["handled"]["how"]) == ("ENG-1", "canceled")
    assert rows[dup]["handled"]["why"] == "the possible duplicate"
    assert rows[made]["handled"]["how"] == "opened" and rows[made]["handled"]["identifier"] == "ENG-12"
    assert rows[other]["handled"] is None

    # Keep: the flag goes away and that issue isn't matched again.
    kept = client.post(f"/api/candidates/{deck}/keep").json()
    assert kept["handled"] == {"kept": ["ENG-9"]}
    assert client.post("/api/candidates/recheck").json() == {"flagged": 2}
    assert next(c for c in client.get("/api/candidates").json() if c["id"] == deck)["handled"] == {"kept": ["ENG-9"]}

    # An open issue created before the candidate arrived isn't "made by hand" for it.
    fake.issues = [dict(make_issue("ENG-12", "Fix the outcome report copy for Initech"), createdAt="2000-01-01T00:00:00Z")]
    client.post("/api/candidates/recheck")
    assert next(c for c in client.get("/api/candidates").json() if c["id"] == made)["handled"] is None

    # A close suggestion whose target was closed by hand.
    c = db.get_candidate(other)
    assert handled.match({**c, "kind": "close", "target_issue": "ENG-9"}, [], [handled.slim(closed_deck)])["how"] == "closed"


def test_a_card_with_proof_that_the_work_is_done(env):
    client, db, fake, _ = env
    cid = seed(db, title="Send Sam the deck", done_proof="You sent it in #globex on Tue", done_url="https://example.slack.com/archives/C1/p2")
    plain = seed(db, source_id="C1:9.0", title="Plan the offsite agenda", done_url="https://example.slack.com/archives/C1/p3")

    def handled(i):
        return next(c for c in client.get("/api/candidates").json() if c["id"] == i)["handled"]
    proof = {"how": "done", "why": "You sent it in #globex on Tue", "url": "https://example.slack.com/archives/C1/p2", "kept": []}
    assert handled(cid) == proof and handled(plain) is None
    assert client.post("/api/candidates/recheck").json() == {"flagged": 1}
    assert handled(cid) == proof                     # the check against Linear keeps it
    assert client.post(f"/api/candidates/{cid}/keep").json()["handled"] == {"kept": []}
    assert client.post("/api/candidates/recheck").json() == {"flagged": 0}


def test_daylight_location(env, monkeypatch, tmp_path):
    from todohub.config import load_settings
    client, *_ = env
    assert client.get("/api/daylight").json() == {"location": None}       # use the Mac's time zone
    settings = load_settings()
    settings.config_path.write_text(
        '[app]\ndaylight_place = "Springfield, IL"\ndaylight_latitude = 39.78\ndaylight_longitude = -89.65\n')
    s2 = load_settings()
    assert (s2.daylight_place, s2.daylight_latitude, s2.daylight_longitude) == ("Springfield, IL", 39.78, -89.65)
    from todohub.api import create_app
    from fastapi.testclient import TestClient
    from todohub.db import DB
    c2 = TestClient(create_app(s2, DB(s2.db_path), linear_factory=FakeLinear))
    assert c2.get("/api/daylight").json() == {"location": {"lat": 39.78, "lon": -89.65, "place": "Springfield, IL"}}
    settings.config_path.write_text('[app]\ndaylight_latitude = 144\ndaylight_longitude = -89.65\n')
    assert load_settings().daylight_latitude is None                         # out of range is ignored


def test_hubspot_cards_link_back_and_can_be_muted(env):
    from todohub import mutes
    client, db, fake, _ = env
    url = "https://app.hubspot.com/contacts/6194453/objects/0-46/120"
    cid = seed(db, source="hubspot", source_id="note:120", signal="mention", source_url=url,
               sender="Monica Hall", client_label=None)
    assert f"**Source:** [HubSpot]({url})" in issue_description(db.get_candidate(cid))
    [card] = client.get("/api/candidates").json()
    key = {"kind": "sender", "source": "hubspot", "value": "monica hall", "label": "Monica Hall"}
    assert card["mute_keys"] == [key]
    r = client.post("/api/mutes", json={**key, "drop_pending": True})
    assert r.status_code == 200 and r.json()["dropped_ids"] == [cid]
    assert "sender Monica Hall (HubSpot)" in mutes.prompt_section(db.list_mutes())


def test_a_refused_read_of_the_blockers_leaves_the_issue_lists(env):
    client, _db, fake, _ = env
    fake.blockers = {"id-ENG-1": [{"identifier": "OPS-4", "title": "Load the file"}]}
    assert client.get("/api/blockers").json() == fake.blockers

    def refused():
        raise LinearError("Query too complex")
    fake.my_blockers = refused
    r = client.get("/api/blockers")
    assert r.status_code == 502 and "Query too complex" in r.json()["error"]
    assert [i["identifier"] for i in client.get("/api/issues").json()] == ["ENG-1", "ENG-2"]


def test_unexpected_error_reaches_the_app_with_cors(env):
    """A bug in an endpoint comes back as JSON the app can show, not a bare 500 the web view
    reports as "Load failed"."""
    client, _db, fake, _ = env
    client.raise_server_exceptions = False

    def boom():
        raise ValueError("bad date")
    fake.my_open_issues = boom
    r = client.get("/api/digest", headers={"Origin": "tauri://localhost"})
    assert r.status_code == 500
    assert r.json()["error"] == "/api/digest failed: ValueError: bad date"
    assert r.headers.get("access-control-allow-origin") == "tauri://localhost"


def test_brief_has_the_plan_and_replan_starts_a_run(env):
    from datetime import datetime
    from todohub import stats
    client, db, fake, launched = env
    day = datetime.now(stats.local_tz()).date().isoformat()
    b = client.get("/api/brief").json()
    assert b["plan"] is None and b["plan_run"] is None
    db.set_meta("plans", {day: {"day": day, "headline": "H", "summary": "S", "picks": [], "set_aside": []}})
    assert client.get("/api/brief").json()["plan"]["headline"] == "H"
    assert client.post("/api/plan").status_code == 202 and launched[-1] == ["--plan"]
    run_id = db.start_run("plan", "x")
    assert client.get("/api/brief").json()["plan_run"]["status"] == "running"
    assert client.post("/api/plan").status_code == 409
    db.finish_run(run_id, "error", error="nope")
    assert client.get("/api/brief").json()["plan_run"]["error"] == "nope"


def test_load_agenda_starts_a_run(env):
    client, db, fake, launched = env
    b = client.get("/api/brief").json()
    assert (b["agenda"], b["agenda_run"], b["reads_calendar"]) == (None, None, True)
    assert client.post("/api/agenda").status_code == 202 and launched[-1] == ["--agenda"]
    db.start_run("agenda", "x")
    assert client.get("/api/brief").json()["agenda_run"]["status"] == "running"
    assert client.post("/api/agenda").status_code == 409


def test_brief_has_the_wrapup_and_checkin_and_redo_starts_a_run(env):
    from datetime import datetime
    from todohub import stats
    client, db, fake, launched = env
    today = datetime.now(stats.local_tz()).date()
    b = client.get("/api/brief").json()
    assert b["wrapup"] is None and b["wrapup_run"] is None and b["checkin"] is None
    week = stats.week_start(today).isoformat()
    db.set_meta("wrapups", {today.isoformat(): {"day": today.isoformat(), "summary": "S", "items": []}})
    db.set_meta("checkins", {week: {"week": week, "work": [], "next_week": [], "review": [], "health": []}})
    b = client.get("/api/brief").json()
    # Weekly check-in is off by default, so saved check-ins stay hidden until enabled
    assert b["wrapup"]["summary"] == "S" and b["checkin"] is None
    assert client.put("/api/settings/sides", json={"weekly_checkin": True}).status_code == 200
    b = client.get("/api/brief").json()
    assert b["wrapup"]["summary"] == "S" and b["checkin"]["week"] == week
    assert client.post("/api/wrapup").status_code == 202 and launched[-1] == ["--wrapup"]
    run_id = db.start_run("wrapup", "x")
    assert client.get("/api/brief").json()["wrapup_run"]["status"] == "running"
    assert client.get("/api/brief").json()["plan_run"] is None          # a wrap-up isn't a re-plan
    assert client.post("/api/wrapup").status_code == 409
    db.finish_run(run_id, "ok")
    assert client.post("/api/wrapup").status_code == 202


def test_brief_has_the_note_and_redo_starts_a_run(env):
    from datetime import datetime
    from todohub import stats
    client, db, fake, launched = env
    day = datetime.now(stats.local_tz()).date().isoformat()
    b = client.get("/api/brief").json()
    assert b["note"] is None and b["note_run"] is None
    db.set_meta("notes", {day: {"day": day, "headline": "Finish the Globex grades.", "summary": "S"}})
    assert client.get("/api/brief").json()["note"]["headline"] == "Finish the Globex grades."
    assert client.post("/api/note").status_code == 202 and launched[-1] == ["--note"]
    run_id = db.start_run("note", "x")
    b = client.get("/api/brief").json()
    assert b["note_run"]["status"] == "running" and b["plan_run"] is None and b["wrapup_run"] is None
    assert client.post("/api/note").status_code == 409
    db.finish_run(run_id, "ok")
    assert client.post("/api/note").status_code == 202


def test_running_plan_note_wrapup_conflict_uses_active_agent_name():
    settings = load_settings()
    settings.agent = "antigravity"
    db = DB(settings.db_path)
    app = create_app(settings, db, linear_factory=FakeLinear, sweep_launcher=lambda args: None)
    client = TestClient(app)

    for kind, endpoint, expected in (
        ("plan", "/api/plan", "Antigravity is already planning"),
        ("note", "/api/note", "Antigravity is already writing a note"),
        ("wrapup", "/api/wrapup", "Antigravity is already wrapping up"),
    ):
        db.start_run(kind, "x")
        res = client.post(endpoint)
        assert res.status_code == 409
        assert res.json()["error"] == expected


def test_undo_carry_and_next_today(env):
    client, db, fake, _ = env
    b = client.get("/api/brief").json()
    assert b["next_today"] == []
    client.post("/api/today/carry", json={"issue_ids": ["id-ENG-1", "id-ENG-2", "id-ENG-3"]})
    assert client.get("/api/brief").json()["next_today"] == ["id-ENG-1", "id-ENG-2", "id-ENG-3"]
    r = client.request("DELETE", "/api/today/carry", json={"issue_ids": ["id-ENG-3", "id-ENG-1", "id-ENG-9"]})
    assert r.status_code == 200
    assert r.json()["day"] == b["next_day"] and [i["issue_id"] for i in r.json()["items"]] == ["id-ENG-2"]
    assert client.get("/api/brief").json()["next_today"] == ["id-ENG-2"]
    assert db.get_today(client.get("/api/today").json()["day"]) == []                 # today's list untouched


def test_linear_image_proxy_only_linear_and_cached(env):
    client, db, fake, launched = env
    url = "https://uploads.linear.app/org/a/b"
    r = client.get("/api/linear-image", params={"url": url})
    assert r.status_code == 200 and r.content == b"\x89PNG" and r.headers["content-type"] == "image/png"
    assert client.get("/api/linear-image", params={"url": url}).status_code == 200 and fake.fetched == 1   # cached
    assert client.get("/api/linear-image", params={"url": "https://evil.example.com/a.png"}).status_code == 400


def test_delete_issue_moves_to_trash_and_restores(env):
    client, db, fake, _ = env
    client.put("/api/today", json={"issue_ids": ["id-ENG-2", "id-ENG-1"]})
    r = client.delete("/api/issues/id-ENG-1")
    assert r.status_code == 200, r.text
    assert r.json() == {"deleted": "id-ENG-1", "today_position": 1}
    assert fake.deleted_issues == ["id-ENG-1"]
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-2"]
    # undo: back from the trash and onto Today where it was
    r = client.post("/api/issues/id-ENG-1/restore", json={"today_position": 1})
    assert r.status_code == 200 and r.json()["identifier"] == "ENG-1"
    assert fake.restored_issues == ["id-ENG-1"]
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-2", "id-ENG-1"]
    # an issue that wasn't on Today restores without touching it
    client.delete("/api/issues/id-ENG-2")
    assert client.post("/api/issues/id-ENG-2/restore").status_code == 200
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1"]


def test_delete_issue_failure_keeps_today(env):
    client, db, fake, _ = env
    fake.fail_delete.add("id-ENG-1")
    client.put("/api/today", json={"issue_ids": ["id-ENG-1"]})
    assert client.delete("/api/issues/id-ENG-1").status_code == 502
    assert [i["issue_id"] for i in client.get("/api/today").json()["items"]] == ["id-ENG-1"]


def test_recently_decided_lists_and_restores(env):
    client, db, fake, _ = env
    a = seed(db, source_id="C1:1", title="Send the deck")
    b = seed(db, source_id="C1:2", title="Thanks for the update")
    c = seed(db, source_id="C1:3", title="Still pending")
    client.post(f"/api/candidates/{a}/approve", json={})
    client.post(f"/api/candidates/{b}/drop", json={"reason": "noise"})
    with db.connect() as conn:          # an old decision falls outside the window
        old = seed(db, source_id="C1:4", title="Old drop")
        conn.execute("UPDATE candidates SET status = 'dropped', decided_at = '2026-01-01T00:00:00+00:00' WHERE id = ?", (old,))
    r = client.get("/api/decided").json()
    assert [i["title"] for i in r["items"]] == ["Thanks for the update", "Send the deck"] and r["more"] is False
    approved = r["items"][1]
    assert approved["status"] == "approved" and approved["linear_identifier"] == "ENG-99"
    assert approved["why"] == "Sam asked for it."
    assert r["items"][0]["drop_reason"] == "noise" and "excerpt" not in r["items"][0]
    assert client.get("/api/decided?limit=1").json()["more"] is True
    # Restore brings the drop back to the Inbox; approved cards can't be restored this way.
    assert client.post(f"/api/candidates/{b}/restore").json()["status"] == "pending"
    assert client.post(f"/api/candidates/{a}/restore").status_code == 409
    assert [i["title"] for i in client.get("/api/decided").json()["items"]] == ["Send the deck"]
    assert {x["id"] for x in client.get("/api/candidates").json()} == {b, c}


def test_approve_creates_the_new_client_label_first(env):
    client, db, fake, _ = env
    cid = seed(db, client_label="Hooli", subtasks=[{"title": "Pull the list"}])
    assert db.get_candidate(cid)["new_client_label"] == "Hooli"
    r = client.post(f"/api/candidates/{cid}/approve")
    assert r.status_code == 200, r.text
    assert fake.created_labels == [("Hooli", "g-client")]
    assert [c["label_ids"] for c in fake.created] == [["l-Hooli"], ["l-Hooli"]]     # the issue and its subtask
    body = r.json()
    assert body["created_label"] == "Hooli"
    assert body["candidate"]["client_label"] == "Hooli" and body["candidate"]["new_client_label"] is None
    assert "Hooli" in db.get_meta("client_labels")


def test_approve_uses_a_client_label_made_in_the_meantime(env):
    client, db, fake, _ = env
    cid = seed(db, client_label="Hooli")
    assert client.get("/api/meta").status_code == 200       # fills the cache
    fake.client_labels.append({"id": "l-hooli-inc", "name": "Hooli, Inc."})
    r = client.post(f"/api/candidates/{cid}/approve")
    assert r.status_code == 200, r.text
    assert fake.created_labels == [] and fake.created[0]["label_ids"] == ["l-hooli-inc"]
    assert r.json()["created_label"] is None and r.json()["candidate"]["client_label"] == "Hooli, Inc."


def test_approve_creates_no_label_when_the_name_matches_two_labels_now(env):
    client, db, fake, _ = env
    cid = seed(db, client_label="Hooli")
    fake.client_labels += [{"id": "l-hooli-inc", "name": "Hooli, Inc."}, {"id": "l-hooli-n", "name": "Hooli (Nucleus)"}]
    r = client.post(f"/api/candidates/{cid}/approve")
    assert r.status_code == 409
    assert r.json()["error"] == ("Couldn't create the client label Hooli: it matches the labels 'Hooli, Inc.', "
                                 "'Hooli (Nucleus)'. Pick one.")
    assert fake.created_labels == [] and fake.created == []
    c = db.get_candidate(cid)
    assert c["status"] == "pending" and c["new_client_label"] == "Hooli"


def test_a_refused_client_label_creates_no_issue(env):
    client, db, fake, _ = env
    cid = seed(db, client_label="Hooli")
    fake.fail_label = True
    r = client.post(f"/api/candidates/{cid}/approve")
    assert r.status_code == 502
    assert r.json()["error"] == "Couldn't create the client label Hooli: Only admins can create labels."
    assert fake.created == []
    c = db.get_candidate(cid)
    assert c["status"] == "pending" and c["new_client_label"] == "Hooli"


def test_a_label_made_before_a_refused_issue_is_used_on_the_next_try(env):
    client, db, fake, _ = env
    cid = seed(db, title="Book the Hooli kickoff", client_label="Hooli")
    fake.fail_titles = {"Book the Hooli kickoff"}
    assert client.post(f"/api/candidates/{cid}/approve").status_code == 502
    assert fake.created_labels == [("Hooli", "g-client")]
    assert db.get_candidate(cid)["client_label"] == "Hooli"           # the label exists now
    fake.fail_titles = set()
    r = client.post(f"/api/candidates/{cid}/approve")
    assert r.status_code == 200, r.text
    assert fake.created_labels == [("Hooli", "g-client")] and fake.created[0]["label_ids"] == ["l-Hooli"]


def test_two_candidates_for_one_new_client_make_one_label(env):
    client, db, fake, _ = env
    first = seed(db, client_label="Hooli")
    second = seed(db, source_id="C1:2.0", title="Book the Hooli kickoff", client_label="Hooli")
    assert client.post(f"/api/candidates/{first}/approve").status_code == 200
    assert client.post(f"/api/candidates/{second}/approve").status_code == 200
    assert fake.created_labels == [("Hooli", "g-client")]
    assert [c["label_ids"] for c in fake.created] == [["l-Hooli"], ["l-Hooli"]]


def test_approve_gives_the_new_label_to_the_other_cards_for_the_customer(env):
    client, db, fake, _ = env
    first = seed(db, client_label="Hooli")
    second = seed(db, source_id="C1:2.0", title="Book the Hooli kickoff", client_label="Hooli Inc")
    other = seed(db, source_id="C1:3.0", title="Send Acme the deck", client_label="Acme")
    assert client.post(f"/api/candidates/{first}/approve").status_code == 200
    c = db.get_candidate(second)
    assert c["client_label"] == "Hooli" and c["new_client_label"] is None
    assert db.get_candidate(other)["new_client_label"] == "Acme"


def test_approve_does_not_give_the_new_label_to_a_card_whose_name_matches_two_labels(env):
    client, db, fake, _ = env
    first = seed(db, client_label="Hooli (Nucleus)")
    second = seed(db, source_id="C1:2.0", title="Book the Hooli kickoff", client_label="Hooli")
    fake.client_labels.append({"id": "l-hooli-inc", "name": "Hooli, Inc."})
    assert client.post(f"/api/candidates/{first}/approve").status_code == 200
    c = db.get_candidate(second)
    assert c["client_label"] is None and c["new_client_label"] == "Hooli"


def test_setting_the_client_clears_the_new_client_label(env):
    client, db, *_ = env
    cid = seed(db, client_label="Hooli")
    r = client.patch(f"/api/candidates/{cid}", json={"client_label": "Globex"})
    assert r.json()["client_label"] == "Globex" and r.json()["new_client_label"] is None
    cid = seed(db, source_id="C1:2.0", client_label="Hooli")
    r = client.patch(f"/api/candidates/{cid}", json={"client_label": None})
    assert r.json()["client_label"] is None and r.json()["new_client_label"] is None


def test_undo_keeps_a_created_client_label(env):
    client, db, fake, _ = env
    cid = seed(db, client_label="Hooli")
    assert client.post(f"/api/candidates/{cid}/approve").status_code == 200
    r = client.post(f"/api/candidates/{cid}/undo")
    assert r.status_code == 200, r.text
    assert r.json()["kept_label"] == "Hooli" and fake.deleted_issues == ["id-ENG-99"]
    c = r.json()["candidate"]
    assert c["status"] == "pending" and c["client_label"] == "Hooli" and c["new_client_label"] is None


def test_no_client_label_group_creates_no_issue(env):
    client, db, fake, _ = env
    cid = seed(db, client_label="Hooli")
    fake.client_group = None
    r = client.post(f"/api/candidates/{cid}/approve")
    assert r.status_code == 502
    assert r.json()["error"] == "Couldn't create the client label Hooli: Linear has no label group named 'client'."
    assert fake.created == [] and db.get_candidate(cid)["new_client_label"] == "Hooli"


# ---- the morning cover's moons ------------------------------------------------------------------
def _touched(ident, at):
    return {"id": f"id-{ident}", "identifier": ident, "comments": {"nodes": []},
            "history": {"nodes": [{"createdAt": at, "actor": {"id": "me"}}]}}


def _last_working_day(client):
    from datetime import date
    return Settings().previous_working_day(date.fromisoformat(client.get("/api/today").json()["day"])).isoformat()


def test_yesterday_orders_open_issues_by_my_last_touch(env):
    client, db, fake, _ = env
    day = _last_working_day(client)
    db.set_today(day, ["id-ENG-1", "id-ENG-2", "id-ENG-3"])
    db.set_meta("wrapups", {day: {"items": [{"identifier": "ENG-2", "action": "carry", "why": "", "next": "Rerun the export"}]}})
    fake.touch_nodes = [_touched("ENG-1", "2020-01-03T10:00:00.000Z"), _touched("ENG-2", "2020-01-02T10:00:00.000Z")]  # ENG-3 closed
    r = client.get("/api/yesterday").json()
    assert fake.touches_asked == ["id-ENG-1", "id-ENG-2", "id-ENG-3"]
    assert r == {"day": day, "error": None, "issues": [
        {"issue_id": "id-ENG-2", "touched_at": "2020-01-02T10:00:00.000Z", "next": "Rerun the export"},
        {"issue_id": "id-ENG-1", "touched_at": "2020-01-03T10:00:00.000Z", "next": None}]}


def test_yesterday_ignores_a_touch_from_today(env):
    from datetime import date, timedelta, timezone
    from todohub import stats
    client, db, fake, _ = env
    day = _last_working_day(client)
    db.set_today(day, ["id-ENG-1", "id-ENG-2"])
    today = stats.midnight(date.fromisoformat(client.get("/api/today").json()["day"]))
    late = (today + timedelta(hours=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    eng2 = _touched("ENG-2", "2020-01-02T10:00:00.000Z")
    eng2["history"]["nodes"].append({"createdAt": late, "actor": {"id": "me"}})
    fake.touch_nodes = [_touched("ENG-1", "2020-01-03T10:00:00.000Z"), eng2]
    r = client.get("/api/yesterday").json()
    assert [(i["issue_id"], i["touched_at"]) for i in r["issues"]] == [
        ("id-ENG-2", "2020-01-02T10:00:00.000Z"), ("id-ENG-1", "2020-01-03T10:00:00.000Z")]


def test_yesterday_orders_issues_with_no_touch_like_the_today_list(env):
    client, db, fake, _ = env
    day = _last_working_day(client)
    db.set_today(day, ["id-ENG-1", "id-ENG-2", "id-ENG-3"])
    fake.touch_nodes = [{"id": f"id-ENG-{n}", "identifier": f"ENG-{n}", "comments": {"nodes": []}, "history": {"nodes": []}}
                        for n in (3, 1, 2)]                      # Linear answers in another order
    assert [i["issue_id"] for i in client.get("/api/yesterday").json()["issues"]] == ["id-ENG-1", "id-ENG-2", "id-ENG-3"]


def test_yesterday_keeps_the_seven_touched_last(env):
    client, db, fake, _ = env
    day = _last_working_day(client)
    db.set_today(day, [f"id-ENG-{n}" for n in range(1, 10)])
    fake.touch_nodes = [_touched(f"ENG-{n}", f"2020-01-0{n}T10:00:00.000Z") for n in range(1, 10)]
    assert [i["issue_id"] for i in client.get("/api/yesterday").json()["issues"]] == [f"id-ENG-{n}" for n in range(3, 10)]


def test_yesterday_without_a_list_or_without_linear(env, monkeypatch):
    client, db, fake, _ = env
    r = client.get("/api/yesterday").json()
    assert r["issues"] == [] and r["error"] is None and not hasattr(fake, "touches_asked")     # no list: no Linear call
    db.set_today(r["day"], ["id-ENG-1"])
    def down(ids):
        raise LinearError("Linear is down.")
    monkeypatch.setattr(fake, "touches", down)
    assert client.get("/api/yesterday").json() == {"day": r["day"], "issues": [], "error": "Linear is down."}


# ---- Settings → Linear: where an approved task goes and what it shows --------------------------------
def test_approve_into_a_private_team_has_no_excerpt_new_label_or_project(env):
    client, db, fake, _ = env
    assert client.put("/api/settings/linear", json={"other_team_keys": ["ME"]}).status_code == 200
    cid = seed(db, client_label="Hooli", project="Globex", subtasks=[{"title": "Pull the list"}])
    waiting = seed(db, source_id="C1:w", title="Waiting on Sam: customer key", signal="waiting_on", client_label="Globex")
    r = client.post(f"/api/candidates/{cid}/approve", json={"team_key": "ME"})
    assert r.status_code == 200, r.text
    issue, sub = fake.created
    assert issue["team_id"] == sub["team_id"] == "team-me" and issue["state_id"] == sub["state_id"] == "me-Todo"
    assert "> the file?" not in issue["description"] and "[Slack message](https://" in issue["description"]
    assert issue["label_ids"] == [] and fake.created_labels == [] and r.json()["created_label"] is None
    assert issue["project_id"] is None
    assert db.get_candidate(cid)["new_client_label"] == "Hooli"      # nothing told the other cards about a label
    # A team made in Linear has no Pending status: a waiting card goes to Todo, and the app says so.
    r = client.post(f"/api/candidates/{waiting}/approve", json={"team_key": "ME"})
    assert fake.created[-1]["state_id"] == "me-Todo" and fake.created[-1]["label_ids"] == ["l-Globex"]
    assert r.json()["warnings"] == ["Team ME has no Pending status, so the issue is in Todo."]


def test_approve_into_another_team_leaves_out_a_client_label_that_only_your_team_can_use(env):
    client, db, fake, _ = env
    fake.client_group = {"id": "g-client", "color": "#f7c8c1", "team_id": "team-eng"}     # made in ENG, not the workspace
    client.put("/api/settings/linear", json={"team_key": "ENG", "other_team_keys": ["ME"]})
    cid = seed(db, client_label="Globex")
    r = client.post(f"/api/candidates/{cid}/approve", json={"team_key": "ME"})
    assert r.status_code == 200 and fake.created[0]["label_ids"] == []
    assert r.json()["warnings"] == ["Client labels belong to team ENG, so the issue has no client label."]
    # A new client label is not made: the other team could not use it.
    client.put("/api/settings/linear", json={"other_team_keys": ["OPS"]})
    new = seed(db, source_id="C1:2.0", client_label="Hooli")
    r = client.post(f"/api/candidates/{new}/approve", json={"team_key": "OPS"})
    assert r.status_code == 200 and fake.created[-1]["label_ids"] == [] and fake.created_labels == []
    assert r.json()["warnings"] == ["Client labels belong to team ENG, so the issue has no client label."]


def test_approve_into_a_public_other_team_has_no_project_and_keeps_the_excerpt_and_a_new_client_label(env):
    client, db, fake, _ = env
    client.put("/api/settings/linear", json={"other_team_keys": ["OPS"]})
    cid = seed(db, client_label="Hooli", project="Globex")
    r = client.post(f"/api/candidates/{cid}/approve", json={"team_key": "OPS"})
    assert r.status_code == 200, r.text
    issue = fake.created[0]
    assert issue["team_id"] == "team-ops" and issue["project_id"] is None      # the project is your team's
    assert "> the file?" in issue["description"]
    assert issue["label_ids"] == ["l-Hooli"] and r.json()["created_label"] == "Hooli"      # a workspace label group


def test_approve_takes_only_a_team_from_settings(env):
    client, db, fake, _ = env
    cid = seed(db)
    r = client.post(f"/api/candidates/{cid}/approve", json={"team_key": "ME"})
    assert r.status_code == 400 and "Settings → Linear" in r.json()["error"]
    assert fake.created == [] and db.get_candidate(cid)["status"] == "pending"


def test_approve_with_no_team_picked_uses_the_team_the_sweep_recommends(env):
    client, db, fake, _ = env
    client.put("/api/settings/linear", json={"other_team_keys": ["ME", "LEAD"]})
    cid = seed(db, team="LEAD", team_reason="It names the people you review.")
    client.post(f"/api/candidates/{cid}/approve")
    assert fake.created[-1]["team_id"] == "team-lead" and fake.created[-1]["state_id"] == "lead-Todo"
    # The team picked on the card wins, your own team included.
    picked = seed(db, source_id="C1:2.0", team="LEAD")
    client.post(f"/api/candidates/{picked}/approve", json={"team_key": "ENG"})
    assert fake.created[-1]["team_id"] == "team-eng" and "> the file?" in fake.created[-1]["description"]
    # Settings no longer lists the recommended team: the issue goes to your team.
    unlisted = seed(db, source_id="C1:3.0", team="LEAD")
    client.put("/api/settings/linear", json={"other_team_keys": ["ME"]})
    client.post(f"/api/candidates/{unlisted}/approve")
    assert fake.created[-1]["team_id"] == "team-eng"


def test_with_the_excerpt_off_an_issue_and_a_close_comment_only_link_to_the_source(env):
    client, db, fake, _ = env
    assert client.put("/api/settings/linear", json={"quote_excerpt": False}).json()["linear"]["quote_excerpt"] is False
    cid = seed(db)
    client.post(f"/api/candidates/{cid}/approve")
    assert "> " not in fake.created[0]["description"] and "Sam asked for it." in fake.created[0]["description"]
    assert db.get_candidate(cid)["excerpt"] == "can you send\nthe file?"       # the card keeps it
    new_client = seed(db, source_id="C1:2.0", client_label="Hooli")
    client.post(f"/api/candidates/{new_client}/approve")
    assert "> " not in fake.created[-1]["description"] and fake.created[-1]["label_ids"] == ["l-Hooli"]
    db.set_meta("open_issues", [{"identifier": "ENG-2", "title": "Fix outcome report copy"}])
    close = tools.propose_close(db, None, source="slack", source_id="C:7", source_url="https://x.slack.com/archives/C/p7",
                                target_issue="ENG-2", why="shipped", excerpt="it is live")["id"]
    assert client.post(f"/api/candidates/{close}/approve").status_code == 200
    assert "> it is live" not in fake.comments[-1][1] and "[Slack message](https://" in fake.comments[-1][1]


@pytest.mark.parametrize("quote, team, shown", [(True, None, True), (False, None, False), (True, "ME", False)])
def test_the_brief_of_a_prep_card_goes_to_the_issue_as_the_excerpt_does(env, quote, team, shown):
    client, db, fake, _ = env
    assert client.put("/api/settings/linear", json={"other_team_keys": ["ME"], "quote_excerpt": quote}).status_code == 200
    cid = seed(db, signal="meeting_prep")
    tools.report_prep_brief(db, 1, card=cid, last_call="They want the export by Friday.")
    assert client.get("/api/candidates").json()[0]["prep_brief"] == {"Last call": "They want the export by Friday."}
    assert client.post(f"/api/candidates/{cid}/approve", json={"team_key": team} if team else {}).status_code == 200
    assert ("**Last call:** They want the export by Friday." in fake.created[0]["description"]) is shown


def test_with_due_today_off_a_task_with_no_date_has_none(env):
    client, db, fake, _ = env
    client.put("/api/settings/linear", json={"due_today": False})
    cid = seed(db)
    client.post(f"/api/candidates/{cid}/approve")
    assert fake.created[0]["due_date"] is None


def test_settings_linear_takes_only_teams_linear_has(env):
    client, db, fake, _ = env
    assert client.get("/api/teams").json()[1] == {"id": "team-me", "key": "ME", "name": "Ada's tasks", "private": True}
    r = client.put("/api/settings/linear", json={"team_key": "NOPE"})
    assert r.status_code == 400 and "NOPE" in r.json()["error"]
    assert client.put("/api/settings/linear", json={"team_key": ""}).status_code == 422
    # Each other team once. Your team is not one of them, nor is a team that Linear does not show you.
    linear = client.put("/api/settings/linear",
                        json={"team_key": "ENG", "other_team_keys": ["LEAD", "ME", "LEAD", "ENG", "NOPE"]}).json()["linear"]
    assert linear["other_team_keys"] == ["LEAD", "ME"]
    linear = client.put("/api/settings/linear", json={"team_key": "ME"}).json()["linear"]
    assert linear == {"team_key": "ME", "other_team_keys": ["LEAD"], "quote_excerpt": True, "due_today": True,
                      "todo_state": "Todo", "waiting_state": "Pending", "done_state": "Done", "followup_days": 3,
                      "default_priority": 4,
                      "label_types": {}}
    assert load_settings().team_key == "ME"          # settings.json wins over config.toml


def test_settings_linear_statuses_of_a_team_with_no_pending(env):
    client, db, fake, _ = env
    put = lambda **change: client.put("/api/settings/linear", json=change)
    put(team_key="ME")
    waiting = lambda sid: client.post(f"/api/candidates/{seed(db, source_id=sid, signal='waiting_on')}/approve").json()
    assert "no Pending status" in waiting("C1:2.0")["warnings"][0]
    # Only a status of the team, of a type that fits, and not the one that approved tasks get.
    for change in ({"waiting_state": "Pending"}, {"waiting_state": "Done"}, {"waiting_state": "Todo"}, {"waiting_state": ""},
                   {"todo_state": "In Progress"}, {"done_state": "Todo"}):
        r = put(**change)
        assert r.status_code == 400, change
    assert "ME has no status 'Todo'" in r.json()["error"]
    linear = put(waiting_state="In Progress", todo_state="Backlog").json()["linear"]
    assert (linear["todo_state"], linear["waiting_state"], linear["done_state"]) == ("Backlog", "In Progress", "Done")
    assert waiting("C1:3.0")["warnings"] == [] and fake.created[-1]["state_id"] == "me-In Progress"
    assert client.get("/api/meta").json()["todo_state"] == "Backlog"
    assert put(todo_state="In Progress").status_code == 400


def test_settings_linear_followup_days_and_default_priority(env):
    client, db, fake, _ = env
    for change in ({"followup_days": 0}, {"followup_days": 31}, {"default_priority": 5}, {"default_priority": -1}):
        assert client.put("/api/settings/linear", json=change).status_code == 422, change
    client.put("/api/settings/linear", json={"followup_days": 5, "default_priority": 0})
    assert load_settings().followup_days == 5
    client.post(f"/api/candidates/{seed(db)}/approve")
    assert fake.created[0]["priority"] == 0


def test_meta_lists_the_teams_a_card_can_go_to_your_team_first(env):
    client, db, fake, _ = env
    assert client.get("/api/meta").json()["teams"] == [
        {"id": "team-eng", "key": "ENG", "name": "Engineering", "private": False, "other_members": []}]
    client.put("/api/settings/linear", json={"other_team_keys": ["LEAD", "ME"]})
    # A private team other than yours names its members but you: the card says who sees the issue.
    assert [(t["key"], t["private"], t["other_members"]) for t in client.get("/api/meta").json()["teams"]] == [
        ("ENG", False, []), ("LEAD", True, ["Kim Park"]), ("ME", True, [])]
    # The sweep's prompt and add_candidate read the same list.
    assert [(t["key"], [u["name"] for u in t["members"]]) for t in db.get_meta("teams")] == [
        ("ENG", []), ("LEAD", ["Ada Lovelace", "Kim Park"]), ("ME", ["Ada Lovelace"])]


def test_meta_reads_the_team_list_of_linear_only_for_the_other_teams(env):
    client, db, fake, _ = env
    listed, reads = fake.teams, []
    fake.teams = lambda: reads.append(1) or listed()
    assert [t["key"] for t in client.get("/api/meta?refresh=true").json()["teams"]] == ["ENG"] and reads == []
    client.put("/api/settings/linear", json={"other_team_keys": ["LEAD"]})
    fake.teams = lambda: [t for t in listed() if t["key"] != "ENG"]      # your team is past the first page of teams
    assert [t["key"] for t in client.get("/api/meta?refresh=true").json()["teams"]] == ["ENG", "LEAD"]


def test_after_a_team_change_approve_and_the_statuses_follow_the_new_team(env):
    client, db, fake, _ = env
    assert client.get("/api/meta").json()["states"][0]["id"] == "s-Backlog"        # fills the cache with ENG
    client.put("/api/settings/linear", json={"team_key": "ME"})
    assert client.get("/api/meta").json()["states"][0]["id"] == "me-Backlog"
    cid = seed(db, client_label="Hooli", project="Globex")
    client.post(f"/api/candidates/{cid}/approve")
    issue = fake.created[0]
    assert issue["team_id"] == "team-me" and issue["state_id"] == "me-Todo"
    # Your own team keeps the excerpt, a new client label and the project, also when it is private.
    assert "> the file?" in issue["description"] and fake.created_labels == [("Hooli", "g-client")]
    assert issue["project_id"] == "p-globex"


def test_settings_linear_works_when_the_saved_team_is_gone(env):
    client, db, fake, _ = env
    client.put("/api/settings/linear", json={"team_key": "ME"})
    fake.team_list = [t for t in fake.team_list if t["key"] != "ME"]        # the team was removed in Linear
    r = client.get("/api/meta?refresh=true")
    assert r.status_code == 502 and "Settings → Linear" in r.json()["error"]
    assert [t["key"] for t in client.get("/api/teams").json()] == ["ENG", "LEAD", "OPS"]
    assert client.put("/api/settings/linear", json={"team_key": "ENG"}).status_code == 200
    assert client.get("/api/meta").status_code == 200


def test_the_excerpt_and_date_settings_save_without_linear(env):
    client, db, fake, _ = env
    def down():
        raise LinearError("Linear is down")
    fake.teams = down
    r = client.put("/api/settings/linear", json={"quote_excerpt": False, "due_today": False})
    assert r.status_code == 200 and r.json()["linear"]["due_today"] is False


def test_a_status_change_on_an_issue_in_another_team_uses_that_teams_status(env):
    client, db, fake, _ = env
    mine = make_issue("ME-4", "Plan the offsite")
    mine["team"] = {"id": "team-me"}
    eng = make_issue("ENG-5", "Fix the export")
    eng["team"] = {"id": "team-eng"}
    fake.issues += [mine, eng]
    assert client.patch("/api/issues/id-ME-4", json={"state_id": "s-Done"}).status_code == 200
    assert client.patch("/api/issues/id-ME-4", json={"state_id": "s-Pending"}).status_code == 200    # none: same type
    assert client.patch("/api/issues/id-ME-4", json={"state_id": "me-Backlog"}).status_code == 200   # its own: as is
    assert client.patch("/api/issues/id-ENG-5", json={"state_id": "s-Done"}).status_code == 200
    assert [c["stateId"] for _, c in fake.updated] == ["me-Done", "me-Todo", "me-Backlog", "s-Done"]
    # A team with no status of that name or kind: Linear is not asked to change anything.
    fake.states["team-me"] = [s for s in fake.states["team-me"] if s["type"] == "backlog"]
    r = client.patch("/api/issues/id-ME-4", json={"state_id": "s-Done"})
    assert r.status_code == 502 and r.json()["error"] == "ME-4's team has no Done status" and len(fake.updated) == 4


# ---- Replied, Delegate to and the delegated drop reason ---------------------------------------------
def test_replied_closes_a_card_with_no_issue_and_undo_brings_it_back(env):
    client, db, fake, _ = env
    cid = seed(db)
    r = client.post(f"/api/candidates/{cid}/replied")
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["replied"] == 1
    assert fake.created == [] and r.json()["linear_identifier"] is None
    assert client.post(f"/api/candidates/{cid}/replied").status_code == 409
    item = client.get("/api/decided").json()["items"][0]
    assert item["replied"] == 1 and item["delegate"] is None
    assert db.recent_decisions()["approved"][0]["title"] == "Send Sam the Q1 review deck"     # kept, for the sweep
    undone = client.post(f"/api/candidates/{cid}/undo").json()["candidate"]
    assert undone["status"] == "pending" and undone["replied"] == 0 and fake.deleted_issues == []


def test_delegate_assigns_the_issue_to_a_teammate_and_you_follow_it(env):
    client, db, fake, _ = env
    kim, sam = {"id": "u-kim", "name": "Kim Park"}, {"id": "u-sam", "name": "Sam Rivera"}
    assert client.get("/api/teammates").json() == [kim, sam]     # not you
    assert client.put("/api/settings/linear", json={"other_team_keys": ["ME", "LEAD"]}).status_code == 200
    # Only a member of a private team can have its issues.
    assert client.get("/api/teammates", params={"team_key": "LEAD"}).json() == [kim]
    assert client.get("/api/teammates", params={"team_key": "ME"}).json() == []
    assert client.get("/api/teammates", params={"team_key": "ENG"}).json() == [kim, sam]
    cid = seed(db, subtasks=[{"title": "Pull the list"}])
    # The issue is the teammate's: For today does not apply.
    r = client.post(f"/api/candidates/{cid}/approve", json={"delegate_id": "u-kim", "team_key": "LEAD", "for_today": True})
    assert r.status_code == 200, r.text
    issue, sub = fake.created
    assert issue["assignee_id"] == sub["assignee_id"] == "u-kim" and issue["subscriber_ids"] == ["me"]
    assert issue["team_id"] == "team-lead" and client.get("/api/today").json()["items"] == []
    assert r.json()["candidate"]["delegate"] == "Kim Park"
    # Your own team, when it is private, takes only its members too.
    client.put("/api/settings/linear", json={"team_key": "LEAD", "other_team_keys": []})
    assert client.get("/api/teammates", params={"team_key": "LEAD"}).json() == [kim]
    assert client.get("/api/decided").json()["items"][0]["delegate"] == "Kim Park"
    other = seed(db, source_id="C1:x", title="Book the room")
    r = client.post(f"/api/candidates/{other}/approve", json={"delegate_id": "u-gone"})
    assert r.status_code == 400 and db.get_candidate(other)["status"] == "pending"
    mine = seed(db, source_id="C1:y", title="Draft the note")
    client.post(f"/api/candidates/{mine}/approve")
    assert fake.created[-1]["assignee_id"] == "me" and fake.created[-1].get("subscriber_ids") is None


def test_waiting_has_the_dates_and_the_open_issues_you_delegated(env):
    client, db, fake, _ = env
    fake.waiting = {"id-ENG-1": "2026-11-02T09:00:00.000Z"}
    assert client.get("/api/waiting").json() == {"since": fake.waiting, "delegated": []}
    assert fake.waiting_asked == "Pending" and not hasattr(fake, "numbered_calls")     # nothing delegated: no read
    for n, (title, state, kind) in enumerate((("Pull the list", "Todo", "unstarted"), ("Book the room", "Done", "completed"))):
        cid = seed(db, source_id=f"C1:{n}", title=title)
        client.post(f"/api/candidates/{cid}/approve", json={"delegate_id": "u-kim"})
        ident = db.get_candidate(cid)["linear_identifier"]
        fake.numbered = [*getattr(fake, "numbered", []), {**make_issue(ident, title), "state": {"id": "s", "name": state, "type": kind}}]
    client.post(f"/api/candidates/{seed(db, source_id='C1:mine', title='Draft the note')}/approve")
    first = next(c for c in client.get("/api/decided").json()["items"] if c["title"] == "Pull the list")
    [issue] = client.get("/api/waiting").json()["delegated"]          # not the closed one, and not mine
    assert (issue["title"], issue["delegate"]) == ("Pull the list", "Kim Park")
    assert issue["delegated_at"] == first["decided_at"]


def test_a_delegated_drop_does_not_count_against_the_sender(env):
    client, db, fake, _ = env
    ids = [seed(db, source_id=f"C9:{n}.0", title=f"Ask {n}", sender="Sam", channel="#ops", client_label=None)
           for n in range(4)]
    for cid in ids:
        assert client.post(f"/api/candidates/{cid}/drop", json={"reason": "delegated"}).status_code == 200
    assert client.get(f"/api/candidates/{ids[-1]}/mute-suggestion").json()["suggestion"] is None
    assert client.get("/api/decided").json()["items"][0]["drop_reason"] == "delegated"


def test_with_client_off_every_issue_is_internal_and_there_is_no_target(env):
    client, db, fake, _ = env
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    fake.completed = [make_issue("ENG-9", "Send Globex the scores", client="Globex", completed=now)]
    assert client.get("/api/stats/balance?weeks=1").json()["target"] is None          # a new config: no target
    assert client.put("/api/settings/sides", json={"client_target": 50}).status_code == 200
    week = client.get("/api/stats/balance?weeks=1").json()
    assert week["target"] == 0.5 and (week["weeks"][-1]["client"], week["weeks"][-1]["internal"]) == (1, 0)
    assert {i["identifier"]: i["list"] for i in client.get("/api/issues").json()}["ENG-1"] == "client"
    client.put("/api/settings/sides", json={"client_side": False})
    assert {i["identifier"]: i["list"] for i in client.get("/api/issues").json()}["ENG-1"] == "internal"
    week = client.get("/api/stats/balance?weeks=1").json()
    assert week["target"] is None and (week["weeks"][-1]["client"], week["weeks"][-1]["internal"]) == (0, 1)
