import json


from todohub import preset
from todohub.config import load_settings, write_overrides
from test_settings import FakeScheduler, client_for

PRIVATE = {"about_me": "I work on data.", "slack_groups": ["@data-team"], "weekly_cap": 40,
           "start": {"repos": ["/Users/me/acme"], "periscope_url": "http://127.0.0.1:17374"},
           "agent": {"claude_path": "/opt/claude"}, "daylight": {"place": "Oslo"}, "days_off": [{"start": "2026-12-28", "end": "2026-12-28"}]}


def test_the_export_has_what_a_team_shares_and_nothing_private(tmp_home):
    write_overrides(PRIVATE | {"team_rule": "Hiring goes to LEAD.", "source_prompts": {"slack": "### Slack\nRead it."},
                               "linear": {"team_key": "ENG", "label_types": {"bug": "code"}}})
    client, settings, _ = client_for()
    r = client.post("/api/settings/preset/export").json()
    saved = json.loads((settings.home / preset.FILE).read_text())
    assert r["path"] == str(settings.home / preset.FILE) and len(r["values"]) == len(saved) - 1
    assert saved == {"todohub_preset": 1, "linear.team_key": "ENG", "linear.todo_state": "Todo", "linear.waiting_state": "Pending",
                     "linear.done_state": "Done", "linear.label_types": {"bug": "code"},
                     "schedule": {"every": 2, "start": 8, "end": 16, "days": "weekdays"},
                     "team_rule": "Hiring goes to LEAD.", "source_prompts.slack": "### Slack\nRead it."}
    assert {"name": "Slack prompt", "new": "### Slack\nRead it."} in r["values"]


def test_an_import_changes_only_the_keys_in_the_file_and_undo_puts_the_old_values_back(tmp_home):
    before = PRIVATE | {"linear": {"team_key": "ENG", "followup_days": 5}, "source_prompts": {"gmail": "### Email\nMine."},
                        "schedule": {"every": 1, "start": 9, "end": 17, "days": "weekdays"}}
    write_overrides(before)
    client, _, sched = client_for()
    given = {"todohub_preset": 1, "linear.team_key": "ME", "schedule": {"every": 3, "start": 8, "end": 17, "days": "every day"},
             "source_prompts.slack": "### Slack\nRead it.", "start.code_prompt": "Do {identifier}."}
    seen = client.post("/api/settings/preset", json={"preset": given}).json()
    assert {"name": "Team", "old": "ENG", "new": "ME"} in seen["changes"] and len(seen["changes"]) == 4 and not seen["notes"]
    assert load_settings().team_key == "ENG" and not sched.installs                            # a look changes nothing
    client.post("/api/settings/preset", json={"preset": given, "apply": True})
    s = load_settings()
    assert (s.team_key, s.followup_days, s.schedule_every, s.code_prompt) == ("ME", 5, 3, "Do {identifier}.")
    assert s.source_prompts == {"gmail": "### Email\nMine.", "slack": "### Slack\nRead it."}
    assert (s.about_me, s.slack_groups, s.repos) == ("I work on data.", ["@data-team"], ["/Users/me/acme"])
    assert sched.installs == [[8, 11, 14, 17]]
    slack = next(x for x in client.get("/api/settings").json()["sources"] if x["key"] == "slack")["prompt"]
    assert slack["custom"] and not slack["default_changed"] and slack["saved_for_agent"] == "claude"
    again = client.post("/api/settings/preset", json={"preset": given}).json()
    assert again["changes"] == [] and again["same"] == 4
    assert client.post("/api/settings/preset/undo").json() == {"ok": True}
    after = json.loads((tmp_home / "settings.json").read_text())
    assert {k: v for k, v in after.items() if v} == before and len(sched.installs) == 2
    assert client.post("/api/settings/preset/undo").status_code == 409


def test_an_import_names_what_it_skips(tmp_home):
    client, _, _ = client_for()
    given = {"todohub_preset": 2, "linear.color": "red", "about_me": "I am someone else.", "agent.claude_path": "/tmp/x",
             "start.repos": ["/tmp"], "start.chat_prompt": "/run it", "schedule": {"every": 7, "start": 8, "end": 18, "days": "weekdays"},
             "linear.label_types": {"Bug": "code", "chart": "a new type"}, "linear.done_state": 4, "team_rule": "x" * 8001,
             "every_source_rules": "Skip the bots."}
    r = client.post("/api/settings/preset", json={"preset": given, "apply": True}).json()
    assert [c["name"] for c in r["changes"]] == ["Label types", "Rules for every source"]
    assert r["changes"][0]["new"] == {"bug": "code"}
    for name in ("linear.color", "about_me", "agent.claude_path", "start.repos", "start.chat_prompt", "schedule", "linear.done_state",
                 "team_rule", "linear.label_types.chart"):
        assert name in r["notes"][0]
    assert load_settings().about_me == "" and load_settings().claude_path == "claude"
    assert client.post("/api/settings/preset", json={"preset": {"linear.team_key": "ENG"}}).status_code == 400


def test_a_team_that_linear_does_not_show_is_skipped_with_its_statuses(tmp_home):
    client, _, _ = client_for()
    given = {"todohub_preset": 1, "linear.team_key": "GLO", "linear.other_team_keys": ["LEAD", "HOO"], "linear.done_state": "Shipped"}
    r = client.post("/api/settings/preset", json={"preset": given}).json()
    assert [(c["name"], c["new"]) for c in r["changes"]] == [("Other teams", ["LEAD"])]
    assert "GLO, HOO" in r["notes"][0]


def test_an_import_stays_undoable_when_the_mac_schedule_fails(tmp_home):
    write_overrides({"linear": {"team_key": "ENG"}})
    sched = FakeScheduler(fail=True)
    client, _, _ = client_for(sched)
    given = {"todohub_preset": 1, "schedule": {"every": 4, "start": 8, "end": 18, "days": "weekdays"}}
    assert client.post("/api/settings/preset", json={"preset": given, "apply": True}).status_code == 502
    sched.fail = False
    assert client.post("/api/settings/preset/undo").status_code == 200 and load_settings().schedule_every == 2
