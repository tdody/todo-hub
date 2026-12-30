import subprocess
from types import SimpleNamespace

import pytest
from conftest import FakeLinear, git
from fastapi.testclient import TestClient

from todohub import agents, antigravity, claude_code
# Bound at import, before conftest's no_desktop_apps replaces the module's is_desktop_installed for each test.
from todohub.antigravity import is_desktop_installed
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB
from todohub.start import LAST_REPO_KEY, OPEN_SECONDS, StartError

AGY = "/opt/bin/agy"


def test_the_command_trusts_the_worktree_and_keeps_any_prompt_a_prompt():
    assert antigravity.start_command(AGY, '/dev/a "b"', "me/eng-1", "-x: fix\nit") == [
        AGY, "--settings", '{"trustedWorkspaces": ["/dev/a \\"b\\""]}', "--prompt-interactive=-x: fix\nit"]


@pytest.mark.parametrize(("branch", "trusted"), [("pr-7", False), ("pr-7-notes", True), ("me/pr-7", True)])
def test_the_command_does_not_trust_a_pull_requests_worktree(branch, trusted):
    assert ("--settings" in antigravity.start_command(AGY, "/dev/a", branch, "Fix it.")) is trusted


def test_is_desktop_installed_asks_launch_services(monkeypatch):
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="/Applications/Antigravity.app\n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    assert is_desktop_installed() is True
    assert "'com.google.antigravity'" in ran[0][4]


def test_a_desktop_open_copies_the_prompt_as_utf_8_then_opens_the_app(monkeypatch):
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: ran.append((cmd, kw)))
    antigravity.copy_and_open("Read ENG-1 — café\nThanks")
    [(copy, kw), (opened, _)] = ran
    assert copy == ["pbcopy"] and opened == ["open", "-b", "com.google.antigravity"]
    assert kw["input"] == "Read ENG-1 — café\nThanks".encode() and kw["env"]["LC_ALL"] == "en_US.UTF-8"
    assert kw["check"] is True and kw["timeout"] == OPEN_SECONDS


@pytest.mark.parametrize(("fails", "failure", "error", "tried"), [
    ("pbcopy", subprocess.CalledProcessError(1, "pbcopy"), "Couldn't copy the prompt. Antigravity Desktop did not open.", ["pbcopy"]),
    ("pbcopy", subprocess.TimeoutExpired("pbcopy", 15), "Couldn't copy the prompt. Antigravity Desktop did not open.", ["pbcopy"]),
    ("open", subprocess.CalledProcessError(1, "open"), "Could not open Antigravity Desktop.", ["pbcopy", "open"]),
])
def test_a_desktop_open_that_fails_says_which_step(monkeypatch, caplog, fails, failure, error, tried):
    ran = []

    def run(cmd, **kw):
        ran.append(cmd[0])
        if cmd[0] == fails:
            raise failure

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(StartError) as raised:
        antigravity.copy_and_open("Read ENG-1.")
    assert str(raised.value) == error and ran == tried
    assert f"{fails} failed: {failure}" in caplog.text


@pytest.fixture
def env(git_repo, monkeypatch):
    """Both tools installed. ``scripts`` gets the text of each start script, ``copied`` each prompt for the app."""
    scripts, copied = [], []
    monkeypatch.setattr(agents, "find_agy", lambda settings: AGY)
    monkeypatch.setattr(antigravity, "is_desktop_installed", lambda: True)
    monkeypatch.setattr(antigravity, "copy_and_open", copied.append)
    monkeypatch.setattr(claude_code, "open_script", lambda path: scripts.append(path.read_text()))
    settings = load_settings()
    settings.repos = [str(git_repo)]
    db = DB(settings.db_path)
    linear = FakeLinear()
    client = TestClient(create_app(settings, db, linear_factory=lambda: linear))
    client.get("/api/meta")
    return SimpleNamespace(client=client, settings=settings, db=db, linear=linear, repo=git_repo, scripts=scripts, copied=copied,
                           start={"repo": str(git_repo), "branch": " me/eng-1 ", "prompt": "Fix ENG-1; it's $HOME."})


def test_a_cli_start_opens_agy_in_the_worktree_and_remembers_the_repo(env):
    r = env.client.post("/api/issues/id-ENG-1/antigravity-cli", json=env.start)
    path = env.repo.parent / "api-worktrees" / "me-eng-1"
    assert r.status_code == 200 and r.json() == {"path": str(path), "reused": False, "warnings": []}
    [script] = env.scripts
    assert f"cd {path} || exit 1\n" in script
    assert script.endswith(f"""exec {AGY} --settings '{{"trustedWorkspaces": ["{path}"]}}' """
                           """'--prompt-interactive=Fix ENG-1; it'"'"'s $HOME.'\n""")
    assert git("branch", "--show-current", cwd=path).strip() == "me/eng-1"
    assert env.db.get_meta(LAST_REPO_KEY) == str(env.repo)
    assert env.linear.comments == []


def test_a_cli_start_on_a_pull_requests_branch_lets_agy_ask_for_trust(env):
    assert env.client.post("/api/issues/id-ENG-1/antigravity-cli", json={**env.start, "branch": "pr-7"}).status_code == 200
    assert "--settings" not in env.scripts[0] and "--prompt-interactive=" in env.scripts[0]


def test_with_dev_tools_off_only_the_desktop_start_works(env):
    assert env.client.put("/api/settings/sides", json={"dev_tools": False}).status_code == 200
    r = env.client.post("/api/issues/id-ENG-1/antigravity-cli", json=env.start)
    assert r.status_code == 404 and r.json() == {"error": "Dev tools are off in Settings → You."}
    assert env.client.post("/api/issues/id-ENG-1/antigravity-desktop").status_code == 200
    assert (len(env.scripts), len(env.copied)) == (0, 1)


@pytest.mark.parametrize(("change", "error"), [
    ({"repo": "/elsewhere"}, "Pick a repo from the Settings list."),
    ({"branch": "  "}, "The branch is empty"),
])
def test_a_bad_repo_or_branch_is_a_400_and_opens_nothing(env, change, error):
    r = env.client.post("/api/issues/id-ENG-1/antigravity-cli", json={**env.start, **change})
    assert r.status_code == 400 and r.json() == {"error": error}
    assert env.scripts == []


def test_a_desktop_start_copies_your_chat_prompt(env):
    env.settings.chat_prompt = "Look at {identifier}."
    r = env.client.post("/api/issues/id-ENG-1/antigravity-desktop")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert env.copied == ["Look at ENG-1."]


def test_meta_and_the_routes_when_neither_is_installed(env, monkeypatch):
    monkeypatch.setattr(agents, "find_agy", lambda settings: None)
    monkeypatch.setattr(antigravity, "is_desktop_installed", lambda: False)
    meta = env.client.get("/api/meta?refresh=true").json()
    assert (meta["antigravity_cli"], meta["antigravity_desktop"]) == (False, False)
    r = env.client.post("/api/issues/id-ENG-1/antigravity-cli", json=env.start)
    assert r.status_code == 404 and r.json() == {"error": "Antigravity CLI is not installed."}
    r = env.client.post("/api/issues/id-ENG-1/antigravity-desktop")
    assert r.status_code == 404 and r.json() == {"error": "Antigravity Desktop is not installed."}
    assert (env.scripts, env.copied) == ([], [])


def test_meta_says_that_both_are_installed(env):
    meta = env.client.get("/api/meta").json()
    assert (meta["antigravity_cli"], meta["antigravity_desktop"]) == (True, True)
