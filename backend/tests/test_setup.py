import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from keyring.errors import KeyringLocked, PasswordSetError

from todohub import agents, api, claude_code, connectors
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB
from todohub.linear import LinearAuthError, LinearError
from todohub.start import StartError
from conftest import FakeLinear


class RefusedLinear(FakeLinear):
    def viewer_name(self):
        raise LinearAuthError("Linear rejected the API key (401).")


class OfflineLinear(FakeLinear):
    def viewer_name(self):
        raise LinearError("Can't reach Linear: offline")


def no_key():
    raise RuntimeError("No Linear API key. Run `todohub set-linear-key` first.")


def keychain_denied():
    raise KeyringLocked("Failed to unlock the keyring!")


@pytest.fixture(autouse=True)
def no_claude_or_gh(monkeypatch):
    """Claude Code, Antigravity and gh are not on the test Mac, unless a test says so."""
    monkeypatch.setattr(claude_code, "find_claude", lambda settings: None)
    monkeypatch.setattr(agents, "find_agy", lambda settings: None)
    monkeypatch.setattr(api, "gh_state", lambda settings: "missing")


@pytest.fixture
def keychain(monkeypatch):
    saved = {}
    monkeypatch.setattr(api, "set_linear_key", lambda key: saved.update(key=key))
    return saved


def client(linear_factory=FakeLinear, linear_for_key=lambda key: FakeLinear()):
    settings = load_settings()
    app = create_app(settings, DB(settings.db_path), linear_factory=linear_factory, linear_for_key=linear_for_key)
    return TestClient(app)


@pytest.mark.parametrize("factory, state", [(no_key, "missing"), (keychain_denied, "missing"),
                                            (RefusedLinear, "refused"), (OfflineLinear, "unreachable"),
                                            (FakeLinear, "ok")])
def test_setup_reads_the_linear_key(factory, state):
    linear = client(linear_factory=factory).get("/api/setup").json()["linear"]
    assert linear["state"] == state
    assert linear["viewer_name"] == ("Ada Lovelace" if state == "ok" else None)


def test_setup_gives_the_saved_team():
    c = client()
    assert c.get("/api/setup").json()["team_key"] == ""        # the tests' config.toml has no team
    assert c.put("/api/settings/linear", json={"team_key": "ENG"}).status_code == 200
    assert c.get("/api/setup").json()["team_key"] == "ENG"


def test_setup_reads_claude_code(monkeypatch):
    c = client()
    assert c.get("/api/setup").json()["claude_code"] == {"path": None, "signed_in": False, "email": None, "org": None}
    monkeypatch.setattr(claude_code, "find_claude", lambda settings: str(Path.home() / ".local/bin/claude"))
    monkeypatch.setattr(claude_code, "auth_status", lambda settings: {"loggedIn": False})
    assert c.get("/api/setup").json()["claude_code"]["signed_in"] is False
    monkeypatch.setattr(claude_code, "auth_status",
                        lambda settings: {"loggedIn": True, "email": "ada@example.com", "orgName": "Example Inc."})
    assert c.get("/api/setup").json()["claude_code"] == {
        "path": "~/.local/bin/claude", "signed_in": True, "email": "ada@example.com", "org": "Example Inc."}


def test_setup_checks_gh_only_with_dev_tools(tmp_home):
    assert client().get("/api/setup").json()["gh"] == {"needed": True, "state": "missing"}
    (tmp_home / "config.toml").write_text("[app]\ndev_tools = false\n")
    assert client().get("/api/setup").json()["gh"] == {"needed": False, "state": None}


def test_setup_state_reports_antigravity(monkeypatch):
    c = client()
    data = c.get("/api/setup").json()
    assert data["agent"] == "claude"
    assert data["antigravity"]["installed"] is False
    assert data["antigravity"]["ready"] is False
    assert data["antigravity"]["path"] is None

    monkeypatch.setattr(agents, "find_agy", lambda settings: str(Path.home() / ".local/bin/agy"))
    monkeypatch.setattr(agents, "probe_agy_models", lambda settings, timeout=8: (False, agents.FALLBACK_AGY_MODELS, "Signed out · run agy login"))
    data = c.get("/api/setup").json()
    assert data["antigravity"] == {
        "path": "~/.local/bin/agy", "installed": True, "ready": False, "detail": "Signed out · run agy login",
    }

    monkeypatch.setattr(agents, "probe_agy_models", lambda settings, timeout=8: (True, agents.FALLBACK_AGY_MODELS, ""))
    data = c.get("/api/setup").json()
    assert data["antigravity"]["path"] == "~/.local/bin/agy"
    assert data["antigravity"]["installed"] is True
    assert data["antigravity"]["ready"] is True


def test_a_good_key_is_saved_and_never_sent_back(keychain):
    r = client().put("/api/setup/linear-key", json={"key": " lin_api_good \n"})
    assert r.status_code == 200 and keychain == {"key": "lin_api_good"}
    assert r.json()["linear"]["state"] == "ok" and "lin_api_good" not in r.text


def test_a_saved_key_reads_the_team_again(keychain):
    reads = []

    class CountingLinear(FakeLinear):
        def team_meta(self, team_key, client_group):
            reads.append(team_key)
            return super().team_meta(team_key, client_group)

    c = client(linear_factory=CountingLinear)
    assert c.get("/api/meta").status_code == 200 and len(reads) == 1
    assert c.put("/api/setup/linear-key", json={"key": "lin_api_good"}).status_code == 200
    assert c.get("/api/meta").status_code == 200 and len(reads) == 2


def test_a_refused_key_is_not_saved(keychain):
    r = client(linear_for_key=lambda key: RefusedLinear()).put("/api/setup/linear-key", json={"key": "lin_api_bad"})
    assert r.status_code == 400 and keychain == {}
    assert r.json()["error"] == ("Linear did not accept this key. Copy it again from Linear: "
                                 "the whole key starts with lin_api_.")


def test_a_key_is_not_saved_when_linear_is_down(keychain):
    r = client(linear_for_key=lambda key: OfflineLinear()).put("/api/setup/linear-key", json={"key": "lin_api_x"})
    assert r.status_code == 502 and keychain == {}
    assert r.json()["error"] == "Could not check the key with Linear: Can't reach Linear: offline"


def test_the_keychain_error_is_shown(monkeypatch):
    def fail(key):
        raise PasswordSetError("User canceled the operation")

    monkeypatch.setattr(api, "set_linear_key", fail)
    r = client().put("/api/setup/linear-key", json={"key": "lin_api_good"})
    assert r.status_code == 500
    assert r.json()["error"] == ("The Keychain did not save the key: User canceled the operation. "
                                 "Try again, and choose Always Allow if macOS asks.")


def test_an_empty_key_is_refused_before_linear(keychain):
    assert client().put("/api/setup/linear-key", json={"key": ""}).status_code == 422 and keychain == {}


@pytest.mark.parametrize("key", ["lin_api_SECRET\nrest", "lin_api_SECRET" + "x" * 200, "lin_api_SECRÉT"])
def test_a_key_that_is_not_a_key_is_refused_without_a_copy(keychain, key):
    def no_linear(key):
        raise AssertionError("Linear must not see it")

    r = client(linear_for_key=no_linear).put("/api/setup/linear-key", json={"key": key})
    assert r.status_code == 400 and keychain == {} and "SECR" not in r.text


def test_claude_login_opens_terminal_with_the_sign_in(monkeypatch):
    opened = []
    monkeypatch.setattr(claude_code, "open_script", lambda path: opened.append(path.read_text()))
    assert client().post("/api/setup/claude-login").json() == {"ok": True}
    assert opened and opened[0].endswith("exec claude auth login\n")


@pytest.mark.parametrize("works", [True, False])
def test_claude_install_opens_terminal_with_the_install_then_the_sign_in(monkeypatch, tmp_path, works):
    """The script runs with a fake curl, so nothing is downloaded. A download that fails does not go on to the sign-in."""
    opened = []
    monkeypatch.setattr(claude_code, "open_script", opened.append)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert client().post("/api/setup/claude-install").json() == {"ok": True}
    claude = tmp_path / ".local/bin/claude"
    curl = tmp_path / "bin/curl"
    curl.parent.mkdir()
    curl.write_text(f"""#!/bin/sh
[ "$*" = "-fsSL https://claude.ai/install.sh" ] || exit 2
{"" if works else "exit 22"}
echo 'mkdir -p ~/.local/bin; printf "#!/bin/sh\\necho ran \\$*" > ~/.local/bin/claude; chmod +x ~/.local/bin/claude'
""")
    curl.chmod(0o755)
    ran = subprocess.run([opened[0]], env={"HOME": str(tmp_path), "PATH": f"{curl.parent}:/usr/bin:/bin"},
                         capture_output=True, text=True, timeout=10)
    assert claude.exists() == works and ran.stdout.strip() == ("ran auth login" if works else "")
    assert (ran.returncode == 0) == works


def test_agy_login_opens_terminal_with_the_sign_in(monkeypatch):
    opened = []
    monkeypatch.setattr(claude_code, "open_script", lambda path: opened.append(path.read_text()))
    assert client().post("/api/setup/agy-login").json() == {"ok": True}
    assert opened and opened[0].endswith("exec agy login\n")


def test_claude_login_failure_is_shown(monkeypatch):
    def fail(path):
        raise StartError("Could not open the start script: no app for .command files")

    monkeypatch.setattr(claude_code, "open_script", fail)
    r = client().post("/api/setup/claude-login")
    assert r.status_code == 502 and r.json()["error"] == "Could not open the start script: no app for .command files"


def test_the_source_check_says_which_connectors_claude_can_open(monkeypatch):
    c = client()
    settings = load_settings()
    monkeypatch.setattr(connectors, "init_event", lambda s, **kw: {
        "tools": [*settings.slack_tools, *settings.calendar_tools, "mcp__claude_ai_Gmail__search_emails_v2"],
        "mcp_servers": [{"name": "claude.ai HubSpot", "status": "needs-auth"}]})
    c.put("/api/settings/sources/calendar", json={"state": "removed"})
    found = c.get("/api/setup/sources").json()
    assert {k: v["ready"] for k, v in found.items()} == {
        "slack": True, "gmail": False, "grain": False, "calendar": True, "hubspot": False}   # a source that is off too
    assert "Update TodoHub" in found["gmail"]["detail"] and found["grain"]["detail"] is found["hubspot"]["detail"] is None


@pytest.mark.parametrize("debug, error", [
    (None, "Can't find Claude Code"), ("[claudeai-mcp] Fetch failed (503) after 3 attempt(s)", "didn't respond (HTTP 503)")])
def test_a_source_check_that_fails_is_no_answer(monkeypatch, debug, error):
    def init_event(s, cmd=(), **kw):
        if debug is None:
            raise connectors.DiscoveryError("Can't find Claude Code at 'claude'.")
        Path(cmd[cmd.index("--debug-file") + 1]).write_text(debug)
        return {"tools": []}
    monkeypatch.setattr(connectors, "init_event", init_event)
    r = client().get("/api/setup/sources")
    assert r.status_code == 502 and error in r.json()["error"]


def test_the_source_check_reads_the_antigravity_sources(monkeypatch, tmp_path):
    monkeypatch.setattr(agents, "gemini_config_dir", lambda: tmp_path)
    c = client()
    assert c.put("/api/settings/agent", json={"provider": "antigravity"}).status_code == 200
    found = c.get("/api/setup/sources").json()
    assert not found["slack"]["ready"] and found["slack"]["detail"]
