import subprocess
from types import SimpleNamespace

import pytest
from conftest import FakeLinear, git
from fastapi.testclient import TestClient

from todohub import cursor
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB
# Bound at import, before conftest's no_claude_desktop_or_cursor replaces the module's is_installed for each test.
from todohub.cursor import is_installed
from todohub.start import LAST_REPO_KEY, REPOS_KEY, StartError


def test_is_installed_asks_launch_services_for_cursor(monkeypatch):
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="/Applications/Cursor.app\n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    assert is_installed() is True
    assert cursor.BUNDLE_ID in ran[0][4]


def test_open_worktree_opens_the_folder_and_the_prompt_in_the_agent_window(monkeypatch):
    ran = []
    monkeypatch.setattr(cursor, "app_path", lambda bundle_id: "/Applications/Cursor.app")
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: ran.append(args))
    cursor.open_worktree("/dev/api-worktrees/me-eng-1", "Fix ENG-1 & ship.\nThanks")
    assert ran == [["/Applications/Cursor.app/Contents/Resources/app/bin/cursor", "--glass",
                    "/dev/api-worktrees/me-eng-1"],
                   ["open", "-b", "com.todesktop.230313mzl4w4u92"],
                   ["open", "cursor://anysphere.cursor-deeplink/prompt?text=Fix%20ENG-1%20%26%20ship.%0AThanks"]]


def test_open_worktree_failure(monkeypatch):
    def fail(args, **kw):
        raise subprocess.CalledProcessError(1, "cursor", stderr="error\n")

    monkeypatch.setattr(cursor, "app_path", lambda bundle_id: "/Applications/Cursor.app")
    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(StartError, match="Could not open Cursor."):
        cursor.open_worktree("/dev/api", "Fix it.")


def test_open_worktree_after_cursor_is_removed(monkeypatch):
    # The meta cache can still say installed: the command is then not found.
    monkeypatch.setattr(cursor, "app_path", lambda bundle_id: "")
    with pytest.raises(StartError, match="Could not open Cursor."):
        cursor.open_worktree("/dev/api", "Fix it.")


@pytest.fixture
def env(git_repo, monkeypatch):
    opened = []
    monkeypatch.setattr(cursor, "is_installed", lambda: True)
    monkeypatch.setattr(cursor, "open_worktree", lambda path, prompt: opened.append((path, prompt)))
    settings = load_settings()
    settings.repos = [str(git_repo)]
    db = DB(settings.db_path)
    linear = FakeLinear()
    client = TestClient(create_app(settings, db, linear_factory=lambda: linear))
    client.get("/api/meta")
    return SimpleNamespace(client=client, db=db, linear=linear, repo=git_repo, opened=opened,
                           start={"repo": str(git_repo), "branch": " me/eng-1 ", "prompt": "Fix ENG-1."})


def test_start_opens_the_worktree_on_the_branch_and_remembers_the_repo(env):
    r = env.client.post("/api/issues/id-ENG-1/cursor", json=env.start)
    assert r.status_code == 200
    path = str(env.repo.parent / "api-worktrees" / "me-eng-1")
    assert r.json() == {"path": path, "reused": False, "warnings": []}
    assert env.opened == [(path, "Fix ENG-1.")]
    assert git("branch", "--show-current", cwd=env.repo.parent / "api-worktrees" / "me-eng-1").strip() == "me/eng-1"
    assert env.db.get_meta(REPOS_KEY) == {"client:Globex": str(env.repo)}
    assert env.db.get_meta(LAST_REPO_KEY) == str(env.repo)
    assert env.linear.comments == []


def test_a_second_start_opens_the_same_worktree(env):
    env.client.post("/api/issues/id-ENG-1/cursor", json=env.start)
    r = env.client.post("/api/issues/id-ENG-1/cursor", json=env.start)
    assert r.json()["reused"] is True and env.opened[0] == env.opened[1]


@pytest.mark.parametrize(("change", "error"), [
    ({"repo": "/elsewhere"}, "Pick a repo from the Settings list."),
    ({"branch": "  "}, "The branch is empty"),
])
def test_a_bad_repo_or_branch_is_a_400_and_opens_nothing(env, change, error):
    r = env.client.post("/api/issues/id-ENG-1/cursor", json={**env.start, **change})
    assert r.status_code == 400 and r.json() == {"error": error}
    assert env.opened == []


def test_an_open_that_fails_is_a_502(env, monkeypatch):
    def fail(path, prompt):
        raise StartError("Could not open Cursor.")

    monkeypatch.setattr(cursor, "open_worktree", fail)
    r = env.client.post("/api/issues/id-ENG-1/cursor", json=env.start)
    assert r.status_code == 502 and r.json() == {"error": "Could not open Cursor."}


def test_the_route_answers_404_when_cursor_is_not_installed(git_repo, monkeypatch):
    monkeypatch.setattr(cursor, "open_worktree", pytest.fail)
    settings = load_settings()
    settings.repos = [str(git_repo)]
    c = TestClient(create_app(settings, DB(settings.db_path), linear_factory=FakeLinear))
    c.get("/api/meta")
    r = c.post("/api/issues/id-ENG-1/cursor", json={"repo": str(git_repo), "branch": "me/eng-1", "prompt": "Fix ENG-1."})
    assert r.status_code == 404 and r.json() == {"error": "Cursor is not installed."}


@pytest.mark.parametrize("installed", [False, True])
def test_meta_says_whether_cursor_is_installed(monkeypatch, installed):
    monkeypatch.setattr(cursor, "is_installed", lambda: installed)
    settings = load_settings()
    meta = TestClient(create_app(settings, DB(settings.db_path), linear_factory=FakeLinear)).get("/api/meta").json()
    assert meta["cursor"] is installed
