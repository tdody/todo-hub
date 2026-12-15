import dataclasses
import json
import os
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from todohub import claude_setup, config, connectors
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB
from todohub.linear import LinearError
from conftest import FakeLinear

SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "email": "you@example.com", "orgName": "Example"}


def fake_claude(tmp_path, help_text="--restricted  Restricted mode", auth=None, login_wait=True):
    """A ``claude`` that writes each call to ``calls.log``. It answers --version, --help and ``auth status --json``
    (and only with --json), and its ``auth login --claudeai`` prints a link, then waits for a code."""
    auth_json = json.dumps(auth if auth is not None else SIGNED_IN)
    log = tmp_path / "calls.log"
    path = tmp_path / "claude"
    wait = 'read code; echo "got $code"' if login_wait else "true"
    path.write_text(f"""#!/bin/sh
echo "$*" >> "{log}"
case "$*" in
  "--version") echo "2.1.346 (Claude Code)" ;;
  "--help") echo '{help_text}' ;;
  "auth status --json") echo '{auth_json}' ;;
  "auth logout") echo "Logged out" ;;
  "auth login --claudeai") echo "Opening browser to sign in…"; echo "If the browser didn't open, visit:";
                           echo "https://claude.ai/oauth/authorize?x=1"; {wait} ;;
  "update") echo "Claude Code is up to date (2.1.346)" ;;
  *) echo "unknown: $*" >&2; exit 2 ;;
esac
""")
    path.chmod(0o755)
    return str(path)


def calls(tmp_path):
    return (tmp_path / "calls.log").read_text().splitlines()


def settings_with(claude_path, **over):
    return dataclasses.replace(load_settings(), claude_path=claude_path, **over)


def wait_done(client, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        body = client.get("/api/claude").json()
        if body["job"] and not body["job"]["running"]:
            return body
        time.sleep(0.05)
    raise AssertionError("the step did not finish")


def wait_jobs(jobs, seconds=5):
    end = time.time() + seconds
    while jobs.running() and time.time() < end:
        time.sleep(0.02)
    return jobs.snapshot()


# ---- status ----

def test_missing_when_claude_is_not_on_the_path(tmp_path):
    out = claude_setup.status(settings_with("no-such-claude"))
    assert out["state"] == "missing" and out["path"] is None and out["detail"] is None


def test_missing_names_a_custom_path_from_config(tmp_path):
    out = claude_setup.status(settings_with(str(tmp_path / "nope")))
    assert out["state"] == "missing" and str(tmp_path / "nope") in out["detail"]


def test_ready_with_a_claude_ai_sign_in(tmp_path):
    out = claude_setup.status(settings_with(fake_claude(tmp_path)))
    assert {k: out[k] for k in ("state", "version", "email", "org", "auth_method")} == {
        "state": "ready", "version": "2.1.346", "email": "you@example.com", "org": "Example", "auth_method": "claude.ai"}


def test_old_only_when_help_answers_without_restricted(tmp_path):
    claude = fake_claude(tmp_path, help_text="--print")
    assert claude_setup.status(settings_with(claude))["state"] == "old"
    assert claude_setup.status(settings_with(claude, restricted=False))["state"] == "ready"


def test_broken_not_old_when_help_fails(tmp_path):
    def run(cmd, **kw):
        if cmd[1:] == ["--help"]:
            raise subprocess.TimeoutExpired(cmd, 15)
        return subprocess.run(cmd, **kw)
    out = claude_setup.status(settings_with(fake_claude(tmp_path)), run=run)
    assert out["state"] == "broken" and "didn't start" in out["detail"]


def test_broken_not_signed_out_when_auth_status_gives_no_json(tmp_path):
    def run(cmd, **kw):
        if cmd[1:3] == ["auth", "status"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")
        return subprocess.run(cmd, **kw)
    assert claude_setup.status(settings_with(fake_claude(tmp_path)), run=run)["state"] == "broken"


def test_signed_out(tmp_path):
    assert claude_setup.status(settings_with(fake_claude(tmp_path, auth={"loggedIn": False})))["state"] == "signed_out"


def test_api_key_sign_in_in_plain_words(tmp_path, monkeypatch):
    for var in claude_setup.AUTH_ENV:
        monkeypatch.delenv(var, raising=False)
    out = claude_setup.status(settings_with(fake_claude(tmp_path, auth={"loggedIn": True, "authMethod": "api_key"})))
    assert out["state"] == "not_claude_ai" and out["fixed_by_env"] is None
    assert "an API key, not your claude.ai account" in out["detail"] and "Switch account" in out["detail"]


def test_api_key_from_the_environment_says_where_it_comes_from(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    out = claude_setup.status(settings_with(fake_claude(tmp_path, auth={"loggedIn": True, "authMethod": "api_key"})))
    assert out["fixed_by_env"] == "the ANTHROPIC_API_KEY setting" and "Switch account" not in out["detail"]


# ---- commands ----

def test_install_downloads_the_script_before_running_it():
    cmd = claude_setup.install_command(None)
    assert cmd[:2] == ["/bin/bash", "-c"] and "pipefail" in cmd[2] and claude_setup.INSTALL_URL in cmd[2]
    assert claude_setup.install_command("/x/claude") == ["/x/claude", "update"]


def test_a_failed_download_fails_the_install():
    """With `curl … | bash`, a failed curl still exits 0. Here the download comes first, so the step fails."""
    cmd = claude_setup.install_command(None)
    cmd[2] = cmd[2].replace(claude_setup.INSTALL_URL, "file:///no/such/install.sh")
    assert subprocess.run(cmd, capture_output=True).returncode != 0


# ---- steps ----

def alive(pid: int) -> bool:
    """Running, not gone and not a zombie waiting for a parent to reap it."""
    time.sleep(0.1)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(out) and not out.startswith("Z")


def test_cancel_stops_the_step_and_what_it_started(tmp_path):
    """The installer runs as `bash -c` with children: Cancel stops them all, so the step ends at once."""
    jobs = claude_setup.Jobs()
    marker = tmp_path / "child.pid"
    jobs.start("install", ["/bin/bash", "-c", f"sleep 30 & echo $! > {marker}; wait"])
    end = time.time() + 5
    while not marker.exists() and time.time() < end:
        time.sleep(0.02)
    time.sleep(0.05)
    jobs.cancel()
    snap = wait_jobs(jobs)
    assert snap["running"] is False and snap["cancelled"] is True
    assert not alive(int(marker.read_text()))


def test_time_limit_stops_a_step(monkeypatch):
    monkeypatch.setattr(claude_setup, "JOB_SECONDS", 0.2)
    jobs = claude_setup.Jobs()
    jobs.start("sign-in", ["/bin/sh", "-c", "read x"])
    snap = wait_jobs(jobs)
    assert snap["running"] is False and snap["exit"] != 0


def test_a_new_step_starts_clean():
    jobs = claude_setup.Jobs()
    jobs.start("sign-in", ["/bin/sh", "-c", "echo https://claude.ai/oauth/authorize?old=1; sleep 30"])
    end = time.time() + 5
    while not jobs.snapshot()["url"] and time.time() < end:
        time.sleep(0.02)
    jobs.cancel()
    wait_jobs(jobs)
    jobs.start("update", ["/bin/sh", "-c", "echo updated"])
    snap = wait_jobs(jobs)
    assert snap["kind"] == "update" and snap["url"] is None and snap["output"] == ["updated"]
    assert snap["exit"] == 0 and snap["cancelled"] is False


# ---- the API ----

@pytest.fixture
def client(tmp_path):
    def make(claude_path=None, jobs=None, **kw):
        s = settings_with(claude_path or fake_claude(tmp_path, **kw))
        return TestClient(create_app(s, DB(s.db_path), linear_factory=FakeLinear, sweep_launcher=lambda a: None,
                                     claude_jobs=jobs))
    return make


class Recorder:
    """Stands in for Popen: records the command and gives a step that ends at once."""

    def __init__(self):
        self.cmds = []

    def __call__(self, cmd, **kw):
        self.cmds.append(cmd)
        return subprocess.Popen(["true"], **kw)


def test_api_install_when_missing_runs_the_installer(client):
    rec = Recorder()
    c = client(claude_path="no-such-claude", jobs=claude_setup.Jobs(popen=rec))
    body = c.post("/api/claude/install").json()
    assert body["job"]["kind"] == "install" and body["job"]["state_before"] == "missing"
    assert rec.cmds == [claude_setup.install_command(None)]


def test_api_update_keeps_the_output(client):
    c = client(help_text="--print")
    assert c.get("/api/claude").json()["state"] == "old"
    assert c.post("/api/claude/install").json()["job"]["kind"] == "update"
    body = wait_done(c)
    assert body["job"]["exit"] == 0 and body["job"]["output"] == ["Claude Code is up to date (2.1.346)"]


def test_api_sign_in_shows_the_link_and_takes_a_code(client, tmp_path):
    c = client(auth={"loggedIn": False})
    body = c.post("/api/claude/login").json()
    assert body["state"] == "signed_out" and body["job"]["kind"] == "sign-in"
    end = time.time() + 5
    while not c.get("/api/claude").json()["job"]["url"] and time.time() < end:
        time.sleep(0.05)
    assert c.get("/api/claude").json()["job"]["url"] == "https://claude.ai/oauth/authorize?x=1"
    assert c.post("/api/claude/login", params={"switch": True}).status_code == 409    # one step at a time
    assert c.post("/api/claude/login/code", json={"code": "abc#123"}).status_code == 200
    assert wait_done(c)["job"]["output"][-1] == "got abc#123"
    assert c.post("/api/claude/login/code", json={"code": "x"}).status_code == 409    # nothing waits now
    assert "auth login --claudeai" in calls(tmp_path)


def test_api_switch_account_signs_out_then_in_as_one_step(client, tmp_path):
    c = client(login_wait=False)
    assert c.post("/api/claude/login", params={"switch": True}).status_code == 200
    wait_done(c)
    assert [line for line in calls(tmp_path) if line.startswith("auth l")] == ["auth logout", "auth login --claudeai"]


def test_api_no_switch_when_the_environment_sets_the_login(client, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "t")
    c = client(auth={"loggedIn": True, "authMethod": "oauth_token"})
    r = c.post("/api/claude/login", params={"switch": True})
    assert r.status_code == 409 and "CLAUDE_CODE_OAUTH_TOKEN" in r.json()["error"]


def test_api_connectors_lists_names_tool_counts_and_blocked(client, monkeypatch):
    found = [{"name": "Slack", "status": "connected", "tools": [{}, {}], "builtin": "slack", "denied": False},
             {"name": "HubSpot", "status": "connected", "tools": [{}], "builtin": "hubspot", "denied": True},
             {"name": "Google Drive", "status": "connected", "tools": [{}], "builtin": None, "denied": True}]
    monkeypatch.setattr(connectors, "discover", lambda settings: found)
    # Sweeps lift HubSpot's block to read it, so only Google Drive shows as blocked.
    assert client().get("/api/claude/connectors").json() == [
        {"name": "Slack", "status": "connected", "tools": 2, "builtin": "slack", "denied": False},
        {"name": "HubSpot", "status": "connected", "tools": 1, "builtin": "hubspot", "denied": False},
        {"name": "Google Drive", "status": "connected", "tools": 1, "builtin": None, "denied": True}]


def test_api_connectors_says_why_it_failed(client, monkeypatch):
    def fail(settings):
        raise connectors.DiscoveryError("Claude Code ended without listing its tools.")
    monkeypatch.setattr(connectors, "discover", fail)
    r = client().get("/api/claude/connectors")
    assert r.status_code == 502 and "without listing" in r.json()["error"]


# ---- the Linear key ----

class KeyLinear(FakeLinear):
    def __init__(self, key, teams):
        super().__init__()
        self.key, self.team_list = key, teams

    def teams(self):
        if self.key != "lin_good":
            raise LinearError("Authentication required")
        return self.team_list


@pytest.fixture
def key_app(monkeypatch):
    saved = []
    monkeypatch.setattr("todohub.api.set_linear_key", saved.append)

    def make(teams):
        s = load_settings()
        app = create_app(s, DB(s.db_path), linear_factory=FakeLinear, sweep_launcher=lambda a: None,
                         linear_for_key=lambda key: KeyLinear(key, teams))
        return TestClient(app), saved
    return make


ENG = {"id": "t1", "key": "ENG", "name": "Engineering", "private": False}


def test_linear_key_is_checked_before_it_is_saved(key_app):
    c, saved = key_app([ENG])
    r = c.put("/api/settings/linear-key", json={"key": "lin_bad"})
    assert r.status_code == 400 and "didn't accept" in r.json()["error"] and saved == []


def test_linear_key_with_one_team_saves_that_team(key_app):
    c, saved = key_app([ENG])
    body = c.put("/api/settings/linear-key", json={"key": " lin_good "}).json()
    assert saved == ["lin_good"] and body["linear"]["team_key"] == "ENG"
    assert config.read_overrides()["linear"]["team_key"] == "ENG"


def test_linear_key_with_several_teams_leaves_the_pick_to_you(key_app):
    c, _ = key_app([ENG, {"id": "t2", "key": "OPS", "name": "Ops", "private": False}])
    body = c.put("/api/settings/linear-key", json={"key": "lin_good"}).json()
    assert body["linear"]["team_key"] == "" and body["linear"]["has_key"] is True


# ---- the Terminal path ----

def test_terminal_fix_names_the_command_for_each_state():
    assert claude_setup.terminal_fix("missing", None) == f"curl -fsSL {claude_setup.INSTALL_URL} | bash"
    assert claude_setup.terminal_fix("old", "/odd place/claude") == "'/odd place/claude' update"
    assert claude_setup.terminal_fix("signed_out", "/x/claude").endswith("auth login --claudeai")


def test_check_reports_the_same_state_as_the_app(tmp_path, monkeypatch, capsys):
    from todohub import cli

    class NoLinear:
        def __init__(self, key):
            raise LinearError("offline")
    monkeypatch.setattr(cli, "Linear", NoLinear)
    monkeypatch.setattr(cli, "load_settings", lambda: settings_with(fake_claude(tmp_path, auth={"loggedIn": False})))
    assert cli.cmd_check(None) == 1
    out = capsys.readouterr().out
    assert "Claude Code: not signed in." in out and "auth login --claudeai" in out and "Settings → Claude Code" in out


def test_check_says_ready_with_the_account(tmp_path, monkeypatch, capsys):
    from todohub import cli

    class NoLinear:
        def __init__(self, key):
            raise LinearError("offline")
    monkeypatch.setattr(cli, "Linear", NoLinear)
    monkeypatch.setattr(cli, "load_settings", lambda: settings_with(fake_claude(tmp_path)))
    cli.cmd_check(None)
    assert "v2.1.346, signed in as you@example.com (Example)" in capsys.readouterr().out
