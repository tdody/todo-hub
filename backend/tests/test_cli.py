import json
import os
import subprocess

import pytest

from todohub import cli
from todohub.config import load_settings


def test_broad_allow_rules(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"permissions": {"allow": [
        "mcp__claude_ai_Slack", "mcp__claude_ai_Slack__slack_read_thread",
        "mcp__claude_ai_Gmail__forward", "Bash(git status)"]}}))
    assert cli.broad_allow_rules(load_settings(), f) == ["mcp__claude_ai_Slack", "mcp__claude_ai_Gmail__forward"]
    assert cli.broad_allow_rules(load_settings(), tmp_path / "missing.json") == []


def test_schedule_is_weekdays_five_times():
    from todohub import schedule
    p = schedule.schedule_plist(load_settings())
    slots = p["StartCalendarInterval"]
    assert len(slots) == 25
    assert {s["Weekday"] for s in slots} == {1, 2, 3, 4, 5}
    assert {s["Hour"] for s in slots} == {8, 10, 12, 14, 16}
    assert p["ProgramArguments"][-2:] == ["--trigger", "schedule"]


def test_old_config_turns_gmail_on(tmp_home):
    from todohub import config
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text(
        "[sweep]\n# Read-only tool allowlists. Leave a list empty to switch that source off.\n"
        "# Gmail stays off until its exact read-only tool names are confirmed.\ngmail_tools = []\n")
    s = config.load_settings()
    assert s.gmail_tools == config.DEFAULT_GMAIL_TOOLS and "gmail" in s.enabled_sources()
    assert "# gmail_tools = []" in (tmp_home / "config.toml").read_text()


def test_local_label_types_and_denied_servers(tmp_home):
    from todohub import config, sweep
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text(
        '[linear]\nteam_key = "ENG"\n[linear.label_types]\n"Data Quality" = "analysis"\n'
        '[sweep]\nextra_denied_servers = ["mcp__acme_internal"]\n')
    s = config.load_settings()
    assert s.team_key == "ENG" and s.label_types == {"data quality": "analysis"}
    assert sweep.denied_servers(s) == [*sweep.DENIED_SERVERS, "mcp__acme_internal"]


def test_hubspot_is_on_by_default_and_can_be_switched_off(tmp_home):
    from todohub import config
    s = config.load_settings()
    assert s.hubspot_tools == config.DEFAULT_HUBSPOT_TOOLS and "hubspot" in s.enabled_sources()
    assert "hubspot_tools" in (tmp_home / "config.toml").read_text()
    (tmp_home / "config.toml").write_text("[sweep]\nhubspot_tools = []\n")
    assert "hubspot" not in config.load_settings().enabled_sources()


def test_hubspot_read_tools_are_not_broad_rules(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"permissions": {"allow": [
        "mcp__claude_ai_HubSpot__search_crm_objects", "mcp__claude_ai_HubSpot__manage_crm_objects"]}}))
    assert cli.broad_allow_rules(load_settings(), f) == ["mcp__claude_ai_HubSpot__manage_crm_objects"]
    assert cli.CONNECTORS["hubspot"] == "claude.ai HubSpot"


def test_check_skips_gh_with_dev_tools_off(tmp_home, monkeypatch, capsys):
    from conftest import FakeLinear
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text('[app]\ndev_tools = false\n[sweep]\ngh_path = "/nonexistent/gh"\n')
    monkeypatch.setattr(cli, "Linear", lambda key: FakeLinear())
    cli.cmd_check(None)
    out = capsys.readouterr().out
    assert [line for line in out.splitlines() if line.startswith("GitHub")] == ["GitHub (gh): not used, Dev tools are off (Settings → You)."]


def test_check_warns_about_each_status_setting_linear_lacks(tmp_home, monkeypatch, capsys):
    from conftest import FakeLinear
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text(
        '[linear]\ntodo_state = "Todo"\nwaiting_state = "Blocked"\ndone_state = "Pending"\n'
        '[sweep]\ngithub_reviews = false\ngh_path = "/nonexistent/gh"\n')
    monkeypatch.setattr(cli, "Linear", lambda key: FakeLinear())
    assert cli.cmd_check(None) == 1
    out = capsys.readouterr().out
    assert "GitHub (gh): not found as '/nonexistent/gh'. The Pull requests tab and the review cards need it." in out
    warnings = [line.strip() for line in out.splitlines() if line.strip().startswith("!")]
    assert warnings == [
        "! No status named 'Blocked' (linear.waiting_state). Statuses: Backlog, Todo, Pending, Done",
        "! 'Pending' (linear.done_state) isn't a completed status, so Mark done, ticks and closes use the team's "
        "first completed status.",
    ]


def test_check_uses_antigravity_when_selected(tmp_home, monkeypatch, capsys):
    from conftest import FakeLinear
    from todohub import agents, claude_code

    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text('[app]\ndev_tools = false\n[sweep]\nagent = "antigravity"\n')
    monkeypatch.setattr(cli, "Linear", lambda key: FakeLinear())
    monkeypatch.setattr(claude_code, "find_claude", lambda settings: None)
    monkeypatch.setattr(agents, "find_agy", lambda settings: "/opt/bin/agy")

    assert cli.cmd_check(None) == 0
    out = capsys.readouterr().out
    assert "Antigravity: /opt/bin/agy" in out
    assert "Claude Code" not in out

    monkeypatch.setattr(agents, "find_agy", lambda settings: None)
    assert cli.cmd_check(None) == 1
    out = capsys.readouterr().out
    assert "Antigravity: not found as" in out


def _set_key(tmp_home, monkeypatch, team_key, fake):
    tmp_home.mkdir(parents=True, exist_ok=True)
    (tmp_home / "config.toml").write_text(f'[linear]\nteam_key = "{team_key}"\n')
    saved = []
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: "lin_api_x")
    monkeypatch.setattr(cli, "Linear", lambda key: fake)
    monkeypatch.setattr(cli, "set_linear_key", saved.append)
    return cli.cmd_set_linear_key(None), saved


def test_set_linear_key_works_before_a_team_is_picked(tmp_home, monkeypatch, capsys):
    # Settings → Linear lists the teams only once a key is saved, so the key must save without a team.
    from conftest import FakeLinear
    code, saved = _set_key(tmp_home, monkeypatch, "", FakeLinear())
    out = capsys.readouterr().out
    assert code == 0 and saved == ["lin_api_x"] and "Pick your team in Settings → Linear" in out and "ENG (Engineering)" in out


def test_set_linear_key_with_a_team(tmp_home, monkeypatch, capsys):
    from conftest import FakeLinear
    code, saved = _set_key(tmp_home, monkeypatch, "ENG", FakeLinear())
    assert code == 0 and saved == ["lin_api_x"] and "Saved. Team ENG:" in capsys.readouterr().out


def test_set_linear_key_with_a_team_from_another_workspace(tmp_home, monkeypatch, capsys):
    from conftest import FakeLinear
    code, saved = _set_key(tmp_home, monkeypatch, "NOPE", FakeLinear())
    out = capsys.readouterr().out
    assert code == 0 and saved == ["lin_api_x"] and "Team NOPE isn't in this key's workspace" in out


def test_set_linear_key_rejected(tmp_home, monkeypatch, capsys):
    from conftest import FakeLinear
    from todohub.linear import LinearError
    fake = FakeLinear()
    def rejected():
        raise LinearError("Linear rejected the API key (401).")
    fake.teams = rejected
    code, saved = _set_key(tmp_home, monkeypatch, "", fake)
    assert code == 1 and saved == [] and "Key not saved" in capsys.readouterr().out


@pytest.mark.parametrize("code, state", [(0, "ok"), (1, "signed_out"), (None, "missing"), ("timeout", "missing")])
def test_gh_state(monkeypatch, code, state):
    from todohub import sources

    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    settings = load_settings()

    def run(args, **kw):
        assert args == [settings.gh_path, "auth", "token"]
        assert os.path.expanduser("~/.local/bin") in kw["env"]["PATH"]
        assert kw["stdout"] == subprocess.DEVNULL
        if code is None:
            raise FileNotFoundError(args[0])
        if code == "timeout":
            raise subprocess.TimeoutExpired(args, 10)
        return subprocess.CompletedProcess(args, code)

    monkeypatch.setattr(subprocess, "run", run)
    assert sources.gh_state(settings) == state
