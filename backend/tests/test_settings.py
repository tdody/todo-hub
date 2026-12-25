from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from todohub import agents, claude_code, config, cursor, schedule, sweep
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB
from conftest import FakeLinear


class FakeScheduler:
    ScheduleError = schedule.ScheduleError

    def __init__(self, installed=True, fail=False):
        self.is_installed, self.fail, self.installs = installed, fail, []

    def installed(self):
        return self.is_installed

    def supported(self):
        return True

    def install(self, settings):
        if self.fail:
            raise schedule.ScheduleError("launchctl said no")
        self.installs.append(settings.schedule_hours())
        self.is_installed = True


def client_for(scheduler=None):
    settings = load_settings()
    db = DB(settings.db_path)
    sched = scheduler or FakeScheduler()
    app = create_app(settings, db, linear_factory=lambda: FakeLinear(), scheduler=sched)
    return TestClient(app), settings, sched


def test_meeting_prep_is_off_for_a_new_install_and_on_for_an_older_config(tmp_home):
    assert load_settings().meeting_prep is False and load_settings().github_reviews is False   # the new config.toml
    (tmp_home / "config.toml").write_text("[sweep]\nlinear_mentions = true\n")                  # from before the key
    assert load_settings().meeting_prep is True and load_settings().github_reviews is True
    client, settings, _ = client_for()
    assert client.get("/api/settings").json()["meeting_prep"] is True
    assert client.put("/api/settings/meeting-prep", json={"meeting_prep": False}).json()["meeting_prep"] is False
    assert settings.meeting_prep is False and load_settings().meeting_prep is False


def test_client_logos_config_and_override_precedence(tmp_home):
    assert load_settings().client_logos is False                                                # default install
    (tmp_home / "config.toml").write_text("[app]\nport = 8765\n")                               # older config without key
    assert load_settings().client_logos is False
    (tmp_home / "config.toml").write_text('[app]\nclient_logos = "false"\n')                    # non-bool fails closed
    assert load_settings().client_logos is False
    (tmp_home / "config.toml").write_text("[app]\nclient_logos = true\n")                       # opted in via config.toml
    assert load_settings().client_logos is True
    config.write_overrides({"client_logos": False})                                             # settings.json wins
    assert load_settings().client_logos is False
    config.write_overrides({"client_logos": "yes"})                                             # invalid override ignored
    assert load_settings().client_logos is True


def test_the_private_team_of_an_older_release_is_your_first_other_team(tmp_home):
    tmp_home.mkdir(parents=True, exist_ok=True)
    config.write_overrides({"linear": {"private_team_key": "ME"}})
    assert load_settings().other_team_keys == ["ME"]
    config.write_overrides({"linear": {"private_team_key": "ME", "other_team_keys": ["LEAD"]}})
    assert load_settings().other_team_keys == ["LEAD"]
    config.write_overrides({"linear": {"private_team_key": "ME", "other_team_keys": []}})      # that team was removed
    assert load_settings().other_team_keys == []


def test_linear_choices_win_over_config_toml(tmp_home):
    tmp_home.mkdir(exist_ok=True)
    (tmp_home / "config.toml").write_text(
        '[linear]\ntodo_state = "Ready"\nwaiting_state = "Blocked"\ndone_state = "Shipped"\n'
        "followup_days = 45\ndefault_priority = 2\n")
    read = lambda s: (s.todo_state, s.waiting_state, s.done_state, s.followup_days, s.default_priority)
    config.write_overrides({"linear": {"team_key": "ENG"}})
    assert read(load_settings()) == ("Ready", "Blocked", "Shipped", 45, 2)
    config.write_overrides({"linear": {"waiting_state": "On hold", "followup_days": 5, "default_priority": 0}})
    assert read(load_settings()) == ("Ready", "On hold", "Shipped", 5, 0)
    config.write_overrides({"linear": {"waiting_state": 7, "done_state": "", "followup_days": "5", "default_priority": 9}})
    assert read(load_settings()) == ("Ready", "Blocked", "Shipped", 45, 2)


def test_overrides_turn_sources_off_and_back_on(tmp_home):
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text("[sweep]\ngmail_tools = []\ngithub_reviews = false\n")
    s = load_settings()
    assert config.source_state(s, "gmail") == "removed" and config.source_state(s, "slack") == "on"
    config.write_overrides({"sources": {"gmail": "on", "slack": "paused", "github": "on", "linear": "removed",
                                        "nope": "on", "grain": "maybe"}})
    s = load_settings()
    assert s.gmail_tools == config.DEFAULT_GMAIL_TOOLS        # back to the read-only defaults
    assert s.slack_tools == [] and config.source_state(s, "slack") == "paused"
    assert s.github_reviews is True and s.linear_mentions is False
    assert s.grain_tools == config.DEFAULT_GRAIN_TOOLS        # a bad state is ignored
    assert set(s.enabled_sources()) == {"gmail", "grain", "calendar", "hubspot", "github"}


def test_about_me_comes_from_config(tmp_home):
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text('[sweep]\nabout_me = "  a staff engineer  "\n')
    assert load_settings().about_me == "a staff engineer"


def test_schedule_overrides_and_hours():
    s = load_settings()
    assert s.schedule_hours() == [8, 10, 12, 14, 16]
    config.write_overrides({"schedule": {"every": 3, "start": 7, "end": 18, "days": "every day"}})
    s = load_settings()
    assert s.schedule_hours() == [7, 10, 13, 16] and s.schedule_days == "every day"
    p = schedule.schedule_plist(s)
    assert all("Weekday" not in t for t in p["StartCalendarInterval"]) and len(p["StartCalendarInterval"]) == 4
    d = schedule.describe(s, True)
    assert d["plan_hour"] == 7 and d["wrapup_hour"] == 16
    config.write_overrides({"schedule": {"every": 5, "start": 7, "end": 18}})       # invalid: ignored
    assert load_settings().schedule_hours() == [8, 10, 12, 14, 16]


def test_settings_api_sources():
    client, settings, _ = client_for()
    body = client.get("/api/settings").json()
    assert [x["key"] for x in body["sources"]][:2] == ["slack", "gmail"]
    assert {x["key"]: x["state"] for x in body["sources"]}["github"] == "removed"     # a new install: no review cards
    assert all(x["state"] == "on" for x in body["sources"] if x["key"] != "github")
    r = client.put("/api/settings/sources/hubspot", json={"state": "paused"})
    assert r.status_code == 200
    assert next(x for x in r.json()["sources"] if x["key"] == "hubspot")["state"] == "paused"
    assert "hubspot" not in settings.enabled_sources()          # this process sees it at once
    client.put("/api/settings/sources/github", json={"state": "removed"})
    assert config.read_overrides()["sources"] == {"hubspot": "paused", "github": "removed"}
    assert client.put("/api/settings/sources/zoom", json={"state": "on"}).status_code == 404
    assert client.put("/api/settings/sources/slack", json={"state": "off"}).status_code == 422


def test_toggling_grain_updates_hubspot_task_grain_rule_value():
    client, _, _ = client_for()
    hubspot = lambda body: next(x for x in body["sources"] if x["key"] == "hubspot")
    assert "Grain" in hubspot(client.get("/api/settings").json())["prompt"]["values"]["hubspot_task_grain_rule"]
    paused = client.put("/api/settings/sources/grain", json={"state": "paused"}).json()
    assert hubspot(paused)["prompt"]["values"]["hubspot_task_grain_rule"] == ""
    resumed = client.put("/api/settings/sources/grain", json={"state": "on"}).json()
    assert "Grain" in hubspot(resumed)["prompt"]["values"]["hubspot_task_grain_rule"]


def test_settings_api_notifications_merges_and_validates():
    client, settings, _ = client_for()
    defaults = client.get("/api/settings").json()["notifications"]
    assert defaults == {"mode": "each", "sweep": True, "morning": True, "evening": True,
                        "source_fail": True, "digest_hour": 9}

    # Partial updates merge without clobbering sibling notification fields
    r = client.put("/api/settings/notifications", json={"sweep": False, "evening": False})
    assert r.status_code == 200
    assert r.json()["notifications"] == {"mode": "each", "sweep": False, "morning": True, "evening": False,
                                         "source_fail": True, "digest_hour": 9}
    assert settings.notify_sweep is False and settings.notify_morning is True

    r = client.put("/api/settings/notifications", json={"mode": "digest", "digest_hour": 8})
    assert r.status_code == 200
    assert r.json()["notifications"] == {"mode": "digest", "sweep": False, "morning": True, "evening": False,
                                         "source_fail": True, "digest_hour": 8}
    assert config.read_overrides()["notifications"] == {"sweep": False, "evening": False, "mode": "digest", "digest_hour": 8}

    # Corrupt overrides are ignored safely on load
    config.write_overrides({"notifications": {"mode": "loud", "sweep": "yes", "digest_hour": True}})
    reloaded = config.load_settings()
    assert reloaded.notify_mode == "each" and reloaded.notify_sweep is True and reloaded.notify_digest_hour == 9

    # Validation rejects unknown mode or out-of-range digest hour
    assert client.put("/api/settings/notifications", json={"mode": "loud"}).status_code == 422
    assert client.put("/api/settings/notifications", json={"digest_hour": 5}).status_code == 422
    assert client.put("/api/settings/notifications", json={"digest_hour": 22}).status_code == 422


def test_settings_api_schedule_reloads_launchd():
    client, settings, sched = client_for()
    r = client.put("/api/settings/schedule", json={"every": 1, "start": 9, "end": 17, "days": "weekdays"})
    assert r.status_code == 200, r.text
    assert r.json()["schedule"]["hours"] == list(range(9, 18))
    assert sched.installs == [list(range(9, 18))]
    assert client.put("/api/settings/schedule", json={"every": 5, "start": 9, "end": 17}).status_code == 400
    assert client.put("/api/settings/schedule", json={"every": 2, "start": 12, "end": 9}).status_code == 400
    assert client.put("/api/settings/schedule", json={"every": 2, "start": 2, "end": 9}).status_code == 422


def test_settings_api_days_off():
    client, settings, sched = client_for()
    assert client.get("/api/settings").json()["schedule"]["days_off"] == []
    year_end, one = {"start": "2026-12-24", "end": "2027-01-01"}, {"start": "2026-11-11", "end": "2026-11-11"}
    r = client.put("/api/settings/days-off", json={"days_off": [year_end, one]})
    assert r.json()["schedule"]["days_off"] == [one, year_end] and sched.installs == []
    s = load_settings()
    assert [s.is_day_off(date(2026, 12, d)) for d in (23, 24, 31)] == [False, True, True]
    assert s.next_working_day(date(2026, 12, 23)) == date(2027, 1, 4)         # Jan 2 and 3 are a weekend
    assert s.previous_working_day(date(2027, 1, 4)) == date(2026, 12, 23)
    for start, end, status in (("2026-12-24", "2026-12-23", 400), ("2026-12-24", "2072-12-26", 400), ("soon", "later", 422)):
        assert client.put("/api/settings/days-off", json={"days_off": [{"start": start, "end": end}]}).status_code == status
    client.put("/api/settings/schedule", json={"every": 2, "start": 8, "end": 14})
    assert load_settings().days_off == [one, year_end]                        # new hours keep the days off
    config.write_overrides({"days_off": [one, {"start": "2026-12-24"}, "x"]})
    assert load_settings().days_off == [one]


def test_settings_api_workday_and_schedule_windows():
    client, settings, _ = client_for()
    body = client.get("/api/settings").json()
    assert body["workday"] == {
        "start": "08:30", "end": "18:00", "lunch_start": "12:00", "lunch_minutes": 60,
        "plan_start_hour": 6, "plan_end_hour": 11, "note_hour": 12, "wrapup_hour": 15,
        "dusk_hour": 17, "morning_notice_hour": 8,
    }
    assert body["schedule"]["plan_hour"] == 8
    assert body["schedule"]["note_hour"] == 12
    assert body["schedule"]["wrapup_hour"] == 16

    # Early schedule: 7 AM to 3 PM with 11:30 lunch, sweeps 7, 9, 11, 13, 15.
    client.put("/api/settings/schedule", json={"every": 2, "start": 7, "end": 15, "days": "weekdays"})
    r = client.put("/api/settings/workday", json={"start": "07:00", "end": "15:00", "lunch_start": "11:30"})
    assert r.status_code == 200, r.text
    wd = r.json()["workday"]
    assert wd["plan_start_hour"] == 5 and wd["plan_end_hour"] == 10
    assert wd["note_hour"] == 11 and wd["wrapup_hour"] == 13 and wd["dusk_hour"] == 14
    assert r.json()["schedule"]["plan_hour"] == 7
    assert r.json()["schedule"]["note_hour"] == 11
    assert r.json()["schedule"]["wrapup_hour"] == 13
    assert settings.work_start == "07:00" and settings.work_end == "15:00" and settings.lunch_start == "11:30"

    # Partial update: turn lunch off without losing start/end.
    r = client.put("/api/settings/workday", json={"lunch_minutes": 0})
    assert r.status_code == 200
    assert r.json()["workday"]["start"] == "07:00" and r.json()["workday"]["lunch_minutes"] == 0
    assert r.json()["workday"]["note_hour"] == 11

    # Validation rejects bad times, nulls, or workdays under 2 hours.
    assert client.put("/api/settings/workday", json={"start": "7:00"}).status_code == 400
    assert client.put("/api/settings/workday", json={"start": "14:00", "end": "15:00"}).status_code == 400
    assert client.put("/api/settings/workday", json={"start": None}).status_code == 400
    assert client.put("/api/settings/workday", json={"lunch_minutes": 200}).status_code == 422

    # Corrupt overrides in settings.json are ignored safely on load, and a partial PUT replaces the corrupt sibling.
    config.write_overrides({"workday": {"start": "18:00", "end": "08:00", "lunch_start": "noon", "lunch_minutes": True}})
    reloaded = config.load_settings()
    assert (reloaded.work_start, reloaded.work_end, reloaded.lunch_start, reloaded.lunch_minutes) == ("08:30", "18:00", "12:00", 60)
    client_corrupt, _, _ = client_for()
    r = client_corrupt.put("/api/settings/workday", json={"start": "09:00"})
    assert r.status_code == 200
    assert r.json()["workday"]["start"] == "09:00" and r.json()["workday"]["end"] == "18:00"
    assert config.load_settings().work_start == "09:00"


def test_workday_windows_edge_cases():
    # No-lunch fallback uses workday midpoint instead of lunch_start.
    with_lunch = config.workday_windows("08:30", "18:00", "10:30", 60)
    no_lunch = config.workday_windows("08:30", "18:00", "10:30", 0)
    assert with_lunch["note_hour"] == 10 and no_lunch["note_hour"] == 13

    # Late shift where default 12:00 lunch falls outside the workday uses midpoint (17:00).
    late = config.workday_windows("13:00", "21:00", "12:00", 60)
    assert late["plan_start_hour"] == 11 and late["note_hour"] == 17 and late["wrapup_hour"] == 19 and late["dusk_hour"] == 20

    # Short 2-hour minimum workdays keep strictly ordered non-empty windows.
    for start, end in (("10:00", "12:00"), ("04:00", "06:00")):
        w = config.workday_windows(start, end, "12:00", 60)
        assert 4 <= w["plan_start_hour"] < w["plan_end_hour"] <= w["note_hour"] < w["wrapup_hour"] <= w["dusk_hour"] <= 23

    # Malformed start/end falls back to default windows.
    assert config.workday_windows("bad", "18:00", "12:00", 60) == config.workday_windows()
    assert config.workday_windows("16:00", "17:00", "12:00", 60) == config.workday_windows()


def test_settings_api_schedule_not_installed_and_failure():
    client, _, sched = client_for(FakeScheduler(installed=False))
    client.put("/api/settings/schedule", json={"every": 2, "start": 8, "end": 16})
    assert sched.installs == []                                   # saved only
    assert client.post("/api/settings/schedule/install").json()["schedule"]["installed"] is True
    client, _, _ = client_for(FakeScheduler(fail=True))
    r = client.put("/api/settings/schedule", json={"every": 2, "start": 8, "end": 14})
    assert r.status_code == 502 and "Saved" in r.json()["error"]
    assert load_settings().schedule_end == 14


def test_settings_api_daylight():
    client, _, _ = client_for()
    r = client.put("/api/settings/daylight", json={"place": "Springfield, IL", "latitude": 39.78, "longitude": -89.65})
    assert r.json()["daylight"]["place"] == "Springfield, IL"
    assert client.get("/api/daylight").json()["location"] == {"lat": 39.78, "lon": -89.65, "place": "Springfield, IL"}
    assert client.put("/api/settings/daylight", json={"place": "x", "latitude": 44}).status_code == 400
    saved = client.put("/api/settings/daylight", json={"place": "burlington, vt"}).json()["daylight"]
    assert saved == {"place": "Burlington, VT", "latitude": 44.48, "longitude": -73.21}
    r = client.put("/api/settings/daylight", json={"place": "Nowhereville"})
    assert r.status_code == 400 and "Nowhereville" in r.json()["error"]
    assert client.get("/api/daylight").json()["location"]["place"] == "Burlington, VT"      # a place not found changes nothing
    client.put("/api/settings/daylight", json={"place": ""})
    assert client.get("/api/daylight").json()["location"] is None


def test_install_keeps_the_program_of_an_existing_schedule(tmp_path, monkeypatch):
    import plistlib
    monkeypatch.setattr(schedule, "plist_path", lambda: tmp_path / "agent.plist")
    monkeypatch.setattr(schedule, "supported", lambda: True)
    calls = []
    monkeypatch.setattr(schedule.subprocess, "call", lambda *a, **k: calls.append(a) or 0)
    monkeypatch.setattr(schedule.subprocess, "run", lambda *a, **k: calls.append(a) or SimpleNamespace(returncode=0, stderr=""))
    with open(tmp_path / "agent.plist", "wb") as fh:
        plistlib.dump({"ProgramArguments": ["/checkout/.venv/bin/todohub", "sweep"], "EnvironmentVariables": {"PATH": "/x"}}, fh)
    config.write_overrides({"schedule": {"every": 4, "start": 8, "end": 16}})
    schedule.install(load_settings())
    with open(tmp_path / "agent.plist", "rb") as fh:
        p = plistlib.load(fh)
    assert p["ProgramArguments"] == ["/checkout/.venv/bin/todohub", "sweep"] and p["EnvironmentVariables"] == {"PATH": "/x"}
    assert {t["Hour"] for t in p["StartCalendarInterval"]} == {8, 12, 16}
    assert any("bootstrap" in a[0] for a in calls)


def test_start_settings_from_the_settings_page():
    s = load_settings()
    assert (s.code_prompt, s.review_prompt, s.chat_prompt, s.repos) == \
        (config.DEFAULT_CODE_PROMPT, config.DEFAULT_REVIEW_PROMPT, config.DEFAULT_CHAT_PROMPT, [])
    assert not s.claude_code_on
    config.write_overrides({"start": {"repos": ["/code/api", 7], "code_prompt": "Read {identifier}.",
                                      "review_prompt": "Review {pr}.", "chat_prompt": "   "}})
    s = load_settings()
    assert s.repos == ["/code/api"] and s.claude_code_on
    assert s.code_prompt == "Read {identifier}." and s.review_prompt == "Review {pr}."
    assert s.chat_prompt == config.DEFAULT_CHAT_PROMPT


def test_periscope_is_off_by_default():
    s = load_settings()
    assert s.periscope_url == "" and s.periscope_app_id == "" and not s.periscope_on


def test_periscope_url_and_app_id_from_config_toml(tmp_home):
    load_settings()   # writes the default config.toml
    cfg = tmp_home / "config.toml"
    cfg.write_text(cfg.read_text().replace(
        "[app]\n", '[app]\nperiscope_url = "http://127.0.0.1:17375"\nperiscope_app_id = "com.example.periscope"\n'))
    s = load_settings()
    assert s.periscope_url == "http://127.0.0.1:17375" and s.periscope_on
    assert s.periscope_app_id == "com.example.periscope"


def test_settings_api_prompts():
    client, _, _ = client_for()
    start = client.get("/api/settings").json()["start"]
    assert start["code_prompt"] == start["default_code_prompt"] == config.DEFAULT_CODE_PROMPT
    assert start["review_prompt"] == start["default_review_prompt"] == config.DEFAULT_REVIEW_PROMPT
    assert start["chat_prompt"] == start["default_chat_prompt"] == config.DEFAULT_CHAT_PROMPT
    r = client.put("/api/settings/prompts/chat", json={"prompt": " Help with {identifier}. "})
    assert r.status_code == 200 and r.json()["start"]["chat_prompt"] == "Help with {identifier}."
    r = client.put("/api/settings/prompts/code", json={"prompt": "Read {identifier}."})
    assert r.json()["start"]["code_prompt"] == "Read {identifier}."
    assert r.json()["start"]["chat_prompt"] == "Help with {identifier}."        # one save keeps the others
    r = client.put("/api/settings/prompts/review", json={"prompt": "Review {pr}."})
    assert r.json()["start"]["review_prompt"] == "Review {pr}."
    assert r.json()["start"]["code_prompt"] == "Read {identifier}."
    r = client.put("/api/settings/prompts/chat", json={"prompt": ""})
    assert r.json()["start"]["chat_prompt"] == config.DEFAULT_CHAT_PROMPT
    assert client.put("/api/settings/prompts/other", json={"prompt": "x"}).status_code == 422
    client.put("/api/settings/prompts/code", json={"prompt": config.DEFAULT_CODE_PROMPT})
    assert config.read_overrides()["start"]["code_prompt"] == ""      # a later default still reaches this user


def test_marked_items_are_searched_only_when_on():
    client, settings, _ = client_for()
    def after(source):
        return sweep.source_prompt(settings, sweep.User("Ada Lovelace"), source, datetime.now(timezone.utc))["after"]
    assert after("slack") == after("gmail") == ""
    body = client.put("/api/settings/marked", json={"slack_saved": True}).json()
    assert body["slack_saved"] and not body["gmail_starred"] and load_settings().slack_saved
    day = (datetime.now(sweep.stats.local_tz()).date() - timedelta(days=14)).isoformat()
    assert f"`is:saved after:{day}`" in after("slack") and "Ada marked each result" in after("slack") and after("gmail") == ""
    client.put("/api/settings/marked", json={"gmail_starred": True, "slack_saved": False})
    assert after("slack") == "" and "`is:starred newer_than:14d`" in after("gmail") and "{" not in after("gmail")


def test_settings_api_source_prompts():
    client, settings, _ = client_for()
    client.get("/api/meta")                                             # the app reads the name from Linear on start
    sources = {s["key"]: s for s in client.get("/api/settings").json()["sources"]}
    assert sources["github"]["prompt"] is None                          # Claude never reads GitHub
    slack = sources["slack"]["prompt"]
    assert slack["text"] == slack["default"] == sweep.SOURCE_PROMPTS["slack"] and not slack["custom"]
    assert slack["values"]["first_name"] == "Ada" and slack["values"]["since"] and slack["after"] == ""
    assert sources["linear"]["prompt"]["after"] == "(the new mentions, read when the sweep runs)"
    assert "`report_recap`" in sources["grain"]["prompt"]["after"] and "from Ada to them" in sources["grain"]["prompt"]["after"]
    settings.client_side = False
    assert sweep.source_prompt(settings, sweep.User("Ada Lovelace"), "grain", datetime.now(timezone.utc))["after"] == ""       # no clients, no recaps
    settings.client_side = True
    custom = slack["default"].replace("@-mention {first_name};", "@-mention {first_name} or @data-team;")
    r = client.put("/api/settings/source-prompts/slack", json={"prompt": f" {custom}\n"})
    assert r.status_code == 200
    saved = next(s for s in r.json()["sources"] if s["key"] == "slack")["prompt"]
    assert saved["text"] == custom and saved["custom"]
    client.put("/api/settings/source-prompts/grain", json={"prompt": "### Grain\nRead {first_name}'s meetings."})
    assert load_settings().source_prompts == {"slack": custom, "grain": "### Grain\nRead {first_name}'s meetings."}
    client.put("/api/settings/source-prompts/slack", json={"prompt": sweep.SOURCE_PROMPTS["slack"]})
    assert config.read_overrides()["source_prompts"]["slack"] == ""     # a later default still reaches this user
    r = client.put("/api/settings/source-prompts/grain", json={"prompt": ""})
    assert next(s for s in r.json()["sources"] if s["key"] == "grain")["prompt"]["text"] == sweep.SOURCE_PROMPTS["grain"]
    assert settings.source_prompts == {}
    assert client.get("/api/settings").json()["every_source"] == {
        "text": "", "default": "", "values": {"first_name": "Ada"}, "after": "", "custom": False, "default_changed": False}
    r = client.put("/api/settings/every-source", json={"prompt": " Board topics go in the Exec project. "})
    assert r.json()["every_source"]["text"] == "Board topics go in the Exec project." and r.json()["every_source"]["custom"]
    assert load_settings().every_source_rules == "Board topics go in the Exec project."
    assert client.put("/api/settings/every-source", json={"prompt": ""}).json()["every_source"]["text"] == ""
    assert "every" not in config.read_overrides().get("replaced_defaults", {})
    for key in ("github", "every"):
        assert client.put(f"/api/settings/source-prompts/{key}", json={"prompt": "x"}).status_code == 404
    assert client.put("/api/settings/source-prompts/slack", json={"prompt": "x" * 8001}).status_code == 422


def test_settings_api_team_rule(monkeypatch):
    client, settings, _ = client_for()
    client.get("/api/meta")                                             # the app reads the name from Linear on start
    rule = lambda: client.get("/api/settings").json()["team_rule"]
    assert rule() == {"text": sweep.TEAM_RULE, "default": sweep.TEAM_RULE,
                      "values": {"first_name": "Ada", "team": "Engineering"}, "after": "",
                      "custom": False, "default_changed": False}
    r = client.put("/api/settings/team-rule", json={"prompt": " Hiring and pay go to LEAD.\n"})
    assert r.json()["team_rule"]["text"] == "Hiring and pay go to LEAD." and r.json()["team_rule"]["custom"]
    assert load_settings().team_rule == "Hiring and pay go to LEAD."
    assert settings.replaced_defaults == {"team_rule": sweep.TEAM_RULE}
    monkeypatch.setattr("todohub.api.TEAM_RULE", "A new default.")        # a later release
    assert rule()["default_changed"] and rule()["default"] == "A new default."
    client.put("/api/settings/team-rule", json={"prompt": "Hiring and pay go to LEAD."})
    assert not rule()["default_changed"]
    client.put("/api/settings/team-rule", json={"prompt": "A new default."})     # the default's text follows the default
    assert config.read_overrides()["team_rule"] == "" and rule() | {"values": {}} == {
        "text": "A new default.", "default": "A new default.", "values": {}, "after": "", "custom": False,
        "default_changed": False}
    client.put("/api/settings/team-rule", json={"prompt": "x"})
    assert client.put("/api/settings/team-rule", json={"prompt": ""}).json()["team_rule"]["custom"] is False
    assert client.put("/api/settings/team-rule", json={"prompt": "x" * 8001}).status_code == 422


def test_a_new_default_shows_on_a_custom_prompt_until_the_next_save(monkeypatch):
    client, settings, _ = client_for()
    slack = lambda: next(s for s in client.get("/api/settings").json()["sources"] if s["key"] == "slack")["prompt"]
    client.put("/api/settings/source-prompts/slack", json={"prompt": "### Slack\nRead @data-team too."})
    assert settings.replaced_defaults == {"slack": sweep.SOURCE_PROMPTS["slack"]} and not slack()["default_changed"]
    monkeypatch.setitem(sweep.SOURCE_PROMPTS, "slack", "### Slack: a new default\n{since}")    # a later release
    assert slack()["default_changed"] and slack()["default"] == "### Slack: a new default\n{since}"
    client.put("/api/settings/source-prompts/slack", json={"prompt": "### Slack\nRead @data-team too."})
    assert not slack()["default_changed"]
    client.put("/api/settings/source-prompts/slack", json={"prompt": ""})
    assert settings.replaced_defaults == {} and config.read_overrides()["replaced_defaults"] == {"slack": ""}
    monkeypatch.setitem(sweep.SOURCE_PROMPTS, "slack", "### Slack: a third default")
    assert not slack()["default_changed"]                                   # no custom prompt: the default applies


def test_settings_api_slack_groups():
    client, settings, _ = client_for()
    assert client.get("/api/settings").json()["slack_groups"] == []
    r = client.put("/api/settings/slack-groups", json={"slack_groups": " data-team, @analytics  @data-team "})
    assert r.status_code == 200 and r.json()["slack_groups"] == ["@data-team", "@analytics"]     # one @, no repeats
    assert load_settings().slack_groups == ["@data-team", "@analytics"]
    slack = next(s for s in r.json()["sources"] if s["key"] == "slack")["prompt"]
    assert "@data-team, @analytics (search for each handle)" in slack["values"]["slack_groups"]
    r = client.put("/api/settings/slack-groups", json={"slack_groups": "@data team!"})
    assert r.status_code == 400 and r.json()["error"].startswith("@team! is not a Slack handle")
    assert settings.slack_groups == ["@data-team", "@analytics"]                                  # unchanged
    assert client.put("/api/settings/slack-groups", json={"slack_groups": ""}).json()["slack_groups"] == []


def test_settings_api_about_you(tmp_home):
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text('[sweep]\nabout_me = "a data scientist"\n')
    client, settings, _ = client_for()
    assert client.get("/api/meta").json()["viewer_name"] == "Ada Lovelace"     # the app reads Linear on start
    assert DB(settings.db_path).get_meta("viewer_name") == "Ada Lovelace"       # for a sweep before the first one
    assert client.get("/api/settings").json()["about_me"] == "a data scientist"
    r = client.put("/api/settings/about-me", json={"about_me": " a staff\nengineer "})
    assert r.status_code == 200 and r.json()["about_me"] == "a staff engineer"   # one line
    assert load_settings().about_me == "a staff engineer"                      # each sweep reads it when it starts
    assert client.put("/api/settings/about-me", json={"about_me": ""}).json()["about_me"] == ""
    assert load_settings().about_me == ""                                      # empty in Settings: none, not config.toml's


def test_a_chat_prompt_that_starts_with_a_slash_is_refused():
    client, _, _ = client_for()
    r = client.put("/api/settings/prompts/chat", json={"prompt": " /review {identifier}"})
    assert r.status_code == 400 and r.json() == {"error": "The chat prompt cannot start with /."}
    assert client.put("/api/settings/prompts/code", json={"prompt": "/review {identifier}"}).status_code == 200


def test_settings_api_repos(git_repo, monkeypatch):
    monkeypatch.setenv("HOME", str(git_repo.parent))
    client, settings, _ = client_for()
    assert client.get("/api/settings").json()["start"]["repos"] == []
    (git_repo / "src").mkdir()
    r = client.post("/api/settings/repos", json={"path": " ~/api/src "})
    assert r.status_code == 200 and r.json()["start"]["repos"] == [{"repo": str(git_repo), "label": "~/api"}]
    assert settings.repos == [str(git_repo)] and settings.claude_code_on
    r = client.post("/api/settings/repos", json={"path": str(git_repo)})
    assert r.json()["start"]["repos"] == [{"repo": str(git_repo), "label": "~/api"}]      # no second copy
    r = client.post("/api/settings/repos", json={"path": "~/nothing"})
    assert r.status_code == 400 and r.json() == {"error": "Not a git repo: ~/nothing"}
    r = client.delete("/api/settings/repos", params={"repo": str(git_repo)})
    assert r.json()["start"]["repos"] == [] and not settings.claude_code_on


def test_a_blank_repo_path_is_not_the_folder_the_backend_runs_in(git_repo, monkeypatch):
    monkeypatch.chdir(git_repo)
    client, settings, _ = client_for()
    r = client.post("/api/settings/repos", json={"path": "   "})
    assert r.status_code == 400 and r.json() == {"error": "Not a git repo: "}
    assert settings.repos == []


def test_a_start_key_that_is_not_a_dict_does_not_block_a_save(tmp_home):
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "settings.json").write_text('{"start": "x"}')
    client, _, _ = client_for()
    r = client.put("/api/settings/prompts/code", json={"prompt": "Read {identifier}."})
    assert r.status_code == 200 and r.json()["start"]["code_prompt"] == "Read {identifier}."


def test_a_repo_path_in_a_worktree_adds_nothing_new(git_repo):
    path, _, _ = claude_code.find_or_add_worktree(str(git_repo), "me/eng-1")
    client, settings, _ = client_for()
    assert client.post("/api/settings/repos", json={"path": str(git_repo)}).status_code == 200
    assert client.post("/api/settings/repos", json={"path": path}).status_code == 200
    assert settings.repos == [str(git_repo)]


def test_sides_turn_off_their_parts(tmp_home, git_repo, monkeypatch):
    s = load_settings()                                   # a new config.toml
    assert (s.client_side, s.dev_tools, s.client_target, s.weekly_checkin, s.missions_initiative) == (True, True, 0, False, "")
    (tmp_home / "config.toml").write_text('[app]\nperiscope_url = "http://127.0.0.1:17374"\n')      # from before the keys
    assert load_settings().client_target == 50
    monkeypatch.setattr(cursor, "is_installed", lambda: True)
    client, settings, _ = client_for()
    assert client.post("/api/settings/repos", json={"path": str(git_repo)}).status_code == 200
    meta = client.get("/api/meta").json()
    assert (meta["periscope"], meta["claude_code"]) == (True, True)
    body = client.put("/api/settings/sides", json={"dev_tools": False}).json()
    assert body["sides"] == {"client_side": True, "dev_tools": False, "hours": False,
                             "weekly_checkin": False, "missions_initiative": "", "client_target": 50}
    assert "github" not in [x["key"] for x in body["sources"]] and not settings.github_reviews
    meta = client.get("/api/meta").json()
    assert (meta["periscope"], meta["claude_code"]) == (False, False)
    start = {"repo": str(git_repo), "branch": "me/eng-1", "prompt": "Fix ENG-1."}
    for r in (client.get("/api/pulls"), client.get("/api/issues/id-ENG-1/periscope"),
              client.post("/api/issues/id-ENG-1/claude-code", json=start), client.post("/api/issues/id-ENG-1/cursor", json=start)):
        assert r.status_code == 404 and r.json() == {"error": "Dev tools are off in Settings → You."}
    assert client.put("/api/settings/sides", json={"client_target": 100}).status_code == 422
    (tmp_home / "config.toml").write_text("[app]\nclient_target = 150\n")       # out of range: the default
    assert load_settings().client_target == 50
    body = client.put("/api/settings/sides", json={"client_side": False, "client_target": 40}).json()
    assert body["sides"] == {"client_side": False, "dev_tools": False, "hours": False,
                             "weekly_checkin": False, "missions_initiative": "", "client_target": 40}
    assert body["meeting_prep"] is False and load_settings().meeting_prep is False
    body = client.put("/api/settings/sides", json={"client_side": True, "dev_tools": True}).json()
    assert body["meeting_prep"] is True and "github" in [x["key"] for x in body["sources"]]     # back as they were


def test_weekly_checkin_setting_and_initiatives(tmp_home, monkeypatch):
    from todohub.config import apply_overrides, Settings
    from todohub.linear import LinearError

    s = load_settings()
    assert s.weekly_checkin is False and s.missions_initiative == ""
    (tmp_home / "config.toml").write_text('[linear]\nmissions_initiative = "Legacy Goals"\n[app]\nweekly_checkin = true\n')
    s = load_settings()
    assert s.weekly_checkin is True and s.missions_initiative == "Legacy Goals"

    client, settings, fake = client_for()
    inits = client.get("/api/initiatives")
    assert inits.status_code == 200
    assert [i["name"] for i in inits.json()] == ["2027 Goals", "Platform Modernization"]

    body = client.put("/api/settings/sides", json={"weekly_checkin": True, "missions_initiative": "  init-1  "}).json()
    assert body["sides"]["weekly_checkin"] is True and body["sides"]["missions_initiative"] == "init-1"
    assert settings.weekly_checkin is True and settings.missions_initiative == "init-1"
    assert load_settings().missions_initiative == "init-1"

    # Whitespace-only missions_initiative normalizes to "" and overrides config.toml
    body = client.put("/api/settings/sides", json={"missions_initiative": "   "}).json()
    assert body["sides"]["missions_initiative"] == "" and load_settings().missions_initiative == ""
    assert client.put("/api/settings/sides", json={"missions_initiative": "x" * 121}).status_code == 422
    body = client.put("/api/settings/sides", json={"weekly_checkin": False}).json()
    assert body["sides"]["weekly_checkin"] is False and load_settings().weekly_checkin is False

    # apply_overrides truncates overlong strings and ignores wrong types
    check = Settings()
    apply_overrides(check, {"sides": {"weekly_checkin": "yes", "missions_initiative": 42}})
    assert check.weekly_checkin is False and check.missions_initiative == ""
    apply_overrides(check, {"sides": {"weekly_checkin": True, "missions_initiative": "  " + "a" * 150 + "  "}})
    assert check.weekly_checkin is True and check.missions_initiative == "a" * 120

    # GET /api/initiatives maps LinearError -> 502 and RuntimeError (missing key) -> 503
    bad_linear = FakeLinear()
    bad_linear.initiatives = lambda: (_ for _ in ()).throw(LinearError("Linear down"))
    err_client = TestClient(create_app(settings, DB(settings.db_path), linear_factory=lambda: bad_linear))
    assert err_client.get("/api/initiatives").status_code == 502
    missing_key_client = TestClient(create_app(
        settings, DB(settings.db_path), linear_factory=lambda: (_ for _ in ()).throw(RuntimeError("No Linear API key")),
    ))
    assert missing_key_client.get("/api/initiatives").status_code == 503


def test_agent_defaults_and_config_toml(tmp_home):
    s = load_settings()
    assert s.agent == "claude"
    assert s.agy_path == "agy"
    assert s.agy_model == "gemini-4-neon-medium"
    assert s.active_model == "sonnet"
    assert s.agent_short_name == "Claude"
    assert s.agy_mcp_servers == {}
    assert s.agy_slack_tools == []
    assert s.agy_grain_tools == []
    assert s.agy_hubspot_tools == []
    assert s.prompt_agents == {}

    (tmp_home / "config.toml").write_text(
        '[sweep]\n'
        'agent = "antigravity"\n'
        'agy_path = "/opt/bin/agy"\n'
        'agy_model = "gemini-4-carbon-high"\n'
        'agy_mcp_servers = { slack = "work-slack" }\n'
        'agy_slack_tools = ["search_messages"]\n'
    )
    s = load_settings()
    assert s.agent == "antigravity"
    assert s.agy_path == "/opt/bin/agy"
    assert s.agy_model == "gemini-4-carbon-high"
    assert s.agy_mcp_servers == {"slack": "work-slack"}
    assert s.agy_slack_tools == ["search_messages"]
    assert s.active_model == "gemini-4-carbon-high"
    assert s.agent_short_name == "Antigravity"


def test_agent_overrides_preserve_each_agents_model(tmp_home):
    tmp_home.mkdir(parents=True, exist_ok=True)
    config.write_overrides({
        "agent": {
            "provider": "antigravity",
            "models": {"claude": "opus", "antigravity": "gemini-4-neon-high"},
        },
        "prompt_agents": {"gmail": "claude"},
    })
    s = load_settings()
    assert s.agent == "antigravity"
    assert s.model == "opus"
    assert s.agy_model == "gemini-4-neon-high"
    assert s.active_model == "gemini-4-neon-high"
    assert s.prompt_agents == {"gmail": "claude"}

    config.write_overrides({
        "agent": {
            "provider": "unknown-agent",
            "models": {"claude": "", "antigravity": "   "},
        },
        "prompt_agents": {"gmail": "unknown-agent", "slack": "antigravity"},
    })
    s = load_settings()
    assert s.agent == "claude"
    assert s.model == "sonnet"
    assert s.agy_model == "gemini-4-neon-medium"
    assert s.active_model == "sonnet"
    assert s.prompt_agents == {"slack": "antigravity"}


def test_settings_api_agent_switch_and_status(monkeypatch):
    status_calls = []

    def fake_statuses(settings):
        status_calls.append(settings.agent)
        return {
            "claude": {"installed": True, "ready": True, "path": "~/.local/bin/claude", "detail": "Signed in"},
            "antigravity": {"installed": True, "ready": True, "path": "/opt/bin/agy", "detail": "Ready · /opt/bin/agy"},
        }

    monkeypatch.setattr(agents, "check_all_statuses", fake_statuses)
    client, settings, _ = client_for()

    # GET /api/settings does NOT invoke agents.check_all_statuses
    body = client.get("/api/settings").json()
    assert status_calls == []
    assert body["agent"]["provider"] == "claude"
    assert body["agent"]["short_name"] == "Claude"
    assert body["agent"]["models"] == {"claude": "sonnet", "antigravity": "gemini-4-neon-medium"}
    assert [o["key"] for o in body["agent"]["options"]] == ["claude", "antigravity"]

    # GET /api/settings/agent/status caches for 60s and ?recheck=true bypasses cache
    r1 = client.get("/api/settings/agent/status")
    assert r1.status_code == 200 and "statuses" in r1.json()
    assert len(status_calls) == 1
    r2 = client.get("/api/settings/agent/status")
    assert r2.status_code == 200 and len(status_calls) == 1
    r3 = client.get("/api/settings/agent/status", params={"recheck": "true"})
    assert r3.status_code == 200 and len(status_calls) == 2

    # PUT /api/settings/agent switches provider, persists model, updates via/meta, invalidates status cache
    r = client.put("/api/settings/agent", json={"provider": "antigravity", "model": "gemini-4-neon-high"})
    assert r.status_code == 200, r.text
    switched = r.json()
    assert switched["agent"]["provider"] == "antigravity"
    assert switched["agent"]["short_name"] == "Antigravity"
    assert switched["agent"]["models"] == {"claude": "sonnet", "antigravity": "gemini-4-neon-high"}
    gmail_src = next(s for s in switched["sources"] if s["key"] == "gmail")
    assert gmail_src["via"] == "Gmail · Antigravity plugin (readonly)"
    assert client.get("/api/meta").json()["agent_short_name"] == "Antigravity"
    client.get("/api/settings/agent/status")
    assert len(status_calls) == 3

    # Switching back preserves antigravity's model
    r = client.put("/api/settings/agent", json={"provider": "claude"})
    assert r.status_code == 200
    assert r.json()["agent"]["provider"] == "claude"
    assert r.json()["agent"]["models"]["antigravity"] == "gemini-4-neon-high"

    # Sending model without provider updates the currently active provider's model (claude)
    r = client.put("/api/settings/agent", json={"model": "opus"})
    assert r.status_code == 200
    assert r.json()["agent"]["models"] == {"claude": "opus", "antigravity": "gemini-4-neon-high"}
    assert settings.model == "opus"

    # Validation
    assert client.put("/api/settings/agent", json={"provider": "openai"}).status_code == 400
    assert client.put("/api/settings/agent", json={"model": ""}).status_code == 400
    assert client.put("/api/settings/agent", json={"model": "   "}).status_code == 400
    assert client.put("/api/settings/agent", json={"model": "x" * 101}).status_code == 400
    assert client.put("/api/settings/agent", json={"model": "--evil"}).status_code == 400
    assert client.put("/api/settings/agent", json={"model": "bad model"}).status_code == 400

    # Custom source prompt records prompt_agents and shows saved_for_agent across agent switches
    r = client.put("/api/settings/source-prompts/gmail", json={"prompt": "### Gmail\nCustom claude prompt."})
    assert r.status_code == 200
    assert settings.prompt_agents == {"gmail": "claude"}
    gmail_prompt = next(s for s in r.json()["sources"] if s["key"] == "gmail")["prompt"]
    assert gmail_prompt["saved_for_agent"] == "claude"

    r = client.put("/api/settings/agent", json={"provider": "antigravity"})
    assert r.status_code == 200
    gmail_prompt = next(s for s in r.json()["sources"] if s["key"] == "gmail")["prompt"]
    assert gmail_prompt["saved_for_agent"] == "claude"
    assert gmail_prompt["default_changed"] is False

    r = client.put("/api/settings/source-prompts/gmail", json={"prompt": ""})
    assert r.status_code == 200
    gmail_prompt = next(s for s in r.json()["sources"] if s["key"] == "gmail")["prompt"]
    assert gmail_prompt["saved_for_agent"] is None
    assert settings.prompt_agents == {}

    gmail_prompt = next(s for s in client.get("/api/settings").json()["sources"] if s["key"] == "gmail")["prompt"]
    assert gmail_prompt["default"] == sweep.AGY_SOURCE_PROMPTS["gmail"]
    assert gmail_prompt["text"] == sweep.AGY_SOURCE_PROMPTS["gmail"]

    r = client.put("/api/settings/source-prompts/gmail", json={"prompt": sweep.AGY_SOURCE_PROMPTS["gmail"]})
    assert r.status_code == 200
    gmail_prompt = next(s for s in r.json()["sources"] if s["key"] == "gmail")["prompt"]
    assert gmail_prompt["custom"] is False
    assert gmail_prompt["saved_for_agent"] is None


def program(path, mode=0o755):
    path.write_text("#!/bin/sh\n")
    path.chmod(mode)
    return str(path)


def test_the_claude_path_in_settings_wins_over_config_toml(tmp_path):
    client, settings, _ = client_for()
    settings.config_path.write_text('[sweep]\nclaude_path = "/from/config/claude"\n')
    claude = program(tmp_path / "claude")
    for bad in ("claude", "bin/claude", str(tmp_path), str(tmp_path / "missing"), program(tmp_path / "text", 0o644)):
        r = client.put("/api/settings/agent", json={"claude_path": bad})
        assert r.status_code == 400 and bad in r.json()["error"]
    r = client.put("/api/settings/agent", json={"claude_path": f" {claude} "})
    assert r.status_code == 200 and r.json()["agent"]["claude_path"] == claude
    assert load_settings().claude_path == claude
    assert client.put("/api/settings/agent", json={"claude_path": ""}).json()["agent"]["claude_path"] == "/from/config/claude"


def test_a_claude_that_only_the_login_shell_finds_is_saved_once(tmp_path, monkeypatch):
    client, settings, _ = client_for()
    claude, looks = program(tmp_path / "claude"), []
    monkeypatch.setattr(agents, "check_all_statuses", lambda s: {})
    monkeypatch.setattr(sweep, "EXTRA_PATH", [])
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    monkeypatch.setattr(claude_code, "find_in_login_shell", lambda: looks.append(1) or claude)
    client.get("/api/settings/agent/status")
    assert load_settings().claude_path == claude
    client.get("/api/settings/agent/status", params={"recheck": "true"})
    assert looks == [1]


def test_a_claude_path_you_set_is_never_replaced(tmp_path, monkeypatch):
    client, settings, _ = client_for()
    settings.claude_path = "/gone/claude"
    monkeypatch.setattr(agents, "check_all_statuses", lambda s: {})
    monkeypatch.setattr(claude_code, "find_in_login_shell", lambda: 1 / 0)
    assert client.get("/api/settings/agent/status").status_code == 200


def test_the_periscope_url_must_be_on_this_mac():
    client, settings, _ = client_for()
    settings.config_path.write_text('[app]\nperiscope_url = "http://127.0.0.1:1"\n')
    for bad in ("127.0.0.1:17374", "https://127.0.0.1:17374", "http://example.com:17374", "http://127.0.0.1",
                "http://127.0.0.1:99999", "http://127.0.0.1:17374/api", "http://127.0.0.1:17374@example.com",
                "http://127.0.0.1.example.com:80", "file:///etc/hosts"):
        assert client.put("/api/settings/periscope", json={"periscope_url": bad}).status_code == 400, bad
    for good in ("http://127.0.0.1:17374", "http://localhost:17374/", "http://[::1]:17374"):
        r = client.put("/api/settings/periscope", json={"periscope_url": f" {good} "})
        assert r.status_code == 200 and r.json()["start"]["periscope_url"] == good
        assert load_settings().periscope_on
    client.put("/api/settings/periscope", json={"periscope_url": ""})      # off, whatever config.toml says
    assert load_settings().periscope_url == ""


def test_the_label_types_in_settings_replace_the_ones_in_config_toml():
    client, settings, _ = client_for()
    settings.config_path.write_text('[linear.label_types]\n"Data Quality" = "analysis"\nOdd = "nonsense"\n')
    assert load_settings().label_types == {"data quality": "analysis"}
    r = client.put("/api/settings/linear", json={"label_types": {" Docs ": "writing", "Bug": "review"}})
    assert r.status_code == 200 and r.json()["linear"]["label_types"] == {"docs": "writing", "bug": "review"}
    assert load_settings().label_types == {"docs": "writing", "bug": "review"}
    for bad in ({"docs": "nonsense"}, {" ": "code"}, {"x" * 81: "code"}):
        assert client.put("/api/settings/linear", json={"label_types": bad}).status_code == 422, bad
    assert client.put("/api/settings/linear", json={"label_types": {}}).json()["linear"]["label_types"] == {}
