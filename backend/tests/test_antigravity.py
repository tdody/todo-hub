import subprocess
from types import SimpleNamespace

import pytest
from conftest import FakeLinear, git, make_issue
from fastapi.testclient import TestClient

from todohub import agents, antigravity, claude_code
# Bound at import, before conftest's no_desktop_apps replaces the module's is_installed for each test.
from todohub.antigravity import is_installed
from todohub.api import create_app
from todohub.config import DEFAULT_CHAT_PROMPT, load_settings
from todohub.db import DB
from todohub.start import LAST_REPO_KEY, StartError, fill_prompt

AGY = "/opt/bin/agy"


def test_the_command_trusts_the_worktree_and_keeps_any_prompt_a_prompt():
    assert antigravity.start_command(AGY, '/dev/a "b"', "-x: fix\nit") == [
        AGY, "--settings", '{"trustedWorkspaces": ["/dev/a \\"b\\""]}', "--prompt-interactive=-x: fix\nit"]


def test_is_installed_asks_launch_services_for_the_app(monkeypatch):
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="/Applications/Antigravity.app\n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    assert is_installed() is True
    assert "'com.google.antigravity'" in ran[0][4]


def test_open_chat_opens_the_encoded_link(monkeypatch):
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: ran.append(args))
    antigravity.open_chat("Read ENG-1 & fix #2?\nThanks")
    assert ran == [["open", "antigravity://open?prompt=Read%20ENG-1%20%26%20fix%20%232%3F%0AThanks"]]


def test_open_chat_failure(monkeypatch):
    def fail(args, **kw):
        raise subprocess.CalledProcessError(1, "open", stderr="no handler\n")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(StartError, match="Could not open Antigravity Desktop."):
        antigravity.open_chat("Read ENG-1.")


@pytest.fixture
def env(git_repo, monkeypatch):
    """Both tools installed. ``scripts`` gets the text of each start script, ``chats`` each prompt for the app."""
    scripts, chats = [], []
    monkeypatch.setattr(agents, "find_agy", lambda settings: AGY)
    monkeypatch.setattr(antigravity, "is_installed", lambda: True)
    monkeypatch.setattr(antigravity, "open_chat", chats.append)
    monkeypatch.setattr(claude_code, "open_script", lambda path: scripts.append(path.read_text()))
    settings = load_settings()
    settings.repos = [str(git_repo)]
    db = DB(settings.db_path)
    linear = FakeLinear()
    client = TestClient(create_app(settings, db, linear_factory=lambda: linear))
    client.get("/api/meta")
    return SimpleNamespace(client=client, db=db, linear=linear, repo=git_repo, scripts=scripts, chats=chats,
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


@pytest.mark.parametrize(("change", "error"), [
    ({"repo": "/elsewhere"}, "Pick a repo from the Settings list."),
    ({"branch": "  "}, "The branch is empty"),
])
def test_a_bad_repo_or_branch_is_a_400_and_opens_nothing(env, change, error):
    r = env.client.post("/api/issues/id-ENG-1/antigravity-cli", json={**env.start, **change})
    assert r.status_code == 400 and r.json() == {"error": error}
    assert env.scripts == []


def test_a_desktop_start_opens_a_chat_with_the_chat_prompt(env):
    r = env.client.post("/api/issues/id-ENG-1/antigravity-desktop")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert env.chats == [fill_prompt(DEFAULT_CHAT_PROMPT, make_issue("ENG-1", ""))]


def test_meta_and_the_routes_when_neither_is_installed(env, monkeypatch):
    monkeypatch.setattr(agents, "find_agy", lambda settings: None)
    monkeypatch.setattr(antigravity, "is_installed", lambda: False)
    meta = env.client.get("/api/meta?refresh=true").json()
    assert (meta["antigravity_cli"], meta["antigravity_desktop"]) == (False, False)
    r = env.client.post("/api/issues/id-ENG-1/antigravity-cli", json=env.start)
    assert r.status_code == 404 and r.json() == {"error": "Antigravity CLI is not installed."}
    r = env.client.post("/api/issues/id-ENG-1/antigravity-desktop")
    assert r.status_code == 404 and r.json() == {"error": "Antigravity Desktop is not installed."}
    assert (env.scripts, env.chats) == ([], [])


def test_meta_says_that_both_are_installed(env):
    meta = env.client.get("/api/meta").json()
    assert (meta["antigravity_cli"], meta["antigravity_desktop"]) == (True, True)
