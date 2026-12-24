import json
import shlex
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from todohub import claude_code, sweep
from todohub.api import create_app
from todohub.claude_code import find_in_login_shell
from todohub.config import DEFAULT_CODE_PROMPT, load_settings
from todohub.db import DB
from todohub.linear import LinearError
from todohub.start import LAST_REPO_KEY, REPOS_KEY, StartError, fill_prompt
from conftest import FakeLinear, git, make_issue


def upstream(path: str) -> str | None:
    proc = subprocess.run(["git", "rev-parse", "--abbrev-ref", "@{upstream}"], cwd=path, capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else None


def branch_of(path: str) -> str:
    return git("branch", "--show-current", cwd=Path(path)).strip()


def test_tilde_shows_the_home_folder_as_a_tilde(monkeypatch):
    monkeypatch.setenv("HOME", "/Users/you")
    assert claude_code.tilde("/Users/you/code/api") == "~/code/api"
    assert claude_code.tilde("/Users/you") == "~"
    assert claude_code.tilde("/Users/yourself/api") == "/Users/yourself/api"
    assert claude_code.tilde("/opt/api") == "/opt/api"


def test_repo_top_is_the_absolute_top_folder(git_repo, monkeypatch):
    (git_repo / "src").mkdir()
    assert claude_code.repo_top(str(git_repo / "src")) == str(git_repo)
    monkeypatch.setenv("HOME", str(git_repo.parent))
    assert claude_code.repo_top("~/api") == str(git_repo)


def test_repo_top_is_none_outside_a_repo(tmp_path):
    (tmp_path / "plain").mkdir()
    assert claude_code.repo_top(str(tmp_path / "plain")) is None
    assert claude_code.repo_top(str(tmp_path / "nothing")) is None


def test_repo_top_of_a_worktree_is_the_main_repo(git_repo):
    (git_repo / "src").mkdir()
    path, _, _ = claude_code.find_or_add_worktree(str(git_repo), "me/eng-1")
    (Path(path) / "src").mkdir()
    assert claude_code.repo_top(path) == str(git_repo)
    assert claude_code.repo_top(str(Path(path) / "src")) == str(git_repo)
    assert claude_code.repo_top(str(git_repo / "src")) == str(git_repo)


def test_repo_top_is_none_for_a_path_that_is_not_absolute(git_repo, monkeypatch):
    monkeypatch.chdir(git_repo.parent)
    assert claude_code.repo_top("api") is None
    monkeypatch.chdir(git_repo)
    assert claude_code.repo_top("") is None and claude_code.repo_top(".") is None


def test_worktrees_lists_each_branch_and_its_folder(git_repo):
    other = git_repo.parent / "other"
    git("worktree", "add", "-q", "-b", "me/eng-1", str(other), cwd=git_repo)
    assert claude_code.worktrees(str(git_repo)) == {"main": str(git_repo), "me/eng-1": str(other)}


def test_worktrees_leaves_out_a_folder_deleted_by_hand(git_repo):
    gone = git_repo.parent / "gone"
    git("worktree", "add", "-q", "-b", "me/eng-1", str(gone), cwd=git_repo)
    shutil.rmtree(gone)
    assert claude_code.worktrees(str(git_repo)) == {"main": str(git_repo)}
    assert "gone" in git("worktree", "list", cwd=git_repo)      # worktrees() does not prune


def test_a_worktree_already_on_the_branch_is_used(git_repo):
    other = git_repo.parent / "other"
    git("worktree", "add", "-q", "-b", "me/eng-1", str(other), cwd=git_repo)
    assert claude_code.find_or_add_worktree(str(git_repo), "me/eng-1") == (str(other), True, [])


def test_a_local_branch_gets_a_worktree_next_to_the_repo(git_repo):
    git("branch", "me/eng-1", cwd=git_repo)
    path, reused, warnings = claude_code.find_or_add_worktree(str(git_repo), "me/eng-1")
    assert path == str(git_repo.parent / "api-worktrees" / "me-eng-1")
    assert not reused and warnings == [] and branch_of(path) == "me/eng-1"


def test_a_branch_only_origin_has_gets_a_local_branch_that_tracks_it(git_repo):
    path, _, warnings = claude_code.find_or_add_worktree(str(git_repo), "me/eng-2")
    assert warnings == [] and branch_of(path) == "me/eng-2" and upstream(path) == "origin/me/eng-2"


def test_a_new_branch_starts_from_origin_head_with_no_upstream(git_repo):
    git("commit", "-q", "--allow-empty", "-m", "local", cwd=git_repo)
    path, _, warnings = claude_code.find_or_add_worktree(str(git_repo), "me/eng-3")
    assert warnings == [] and branch_of(path) == "me/eng-3"
    assert upstream(path) is None            # so a push cannot go to the default branch
    assert git("rev-parse", "HEAD", cwd=Path(path)) == git("rev-parse", "origin/HEAD", cwd=git_repo)


def test_a_branch_from_head_has_no_upstream_either(git_repo):
    git("remote", "set-head", "origin", "-d", cwd=git_repo)
    git("config", "remote.origin.followRemoteHEAD", "never", cwd=git_repo)   # a fetch must not bring it back
    git("config", "branch.autoSetupMerge", "inherit", cwd=git_repo)
    path, _, warnings = claude_code.find_or_add_worktree(str(git_repo), "me/eng-3")
    assert warnings == [f"{claude_code.tilde(str(git_repo))} has no origin/HEAD. The new branch starts from HEAD."]
    assert upstream(path) is None


def test_the_fetch_finds_a_branch_origin_got_after_the_clone(git_repo):
    git("branch", "me/eng-6", "main", cwd=git_repo.parent / "origin.git")
    path, _, warnings = claude_code.find_or_add_worktree(str(git_repo), "me/eng-6")
    assert warnings == [] and upstream(path) == "origin/me/eng-6"


def test_a_worktree_folder_deleted_by_hand_is_pruned_first(git_repo):
    stale = git_repo.parent / "api-worktrees" / "me-eng-1"
    git("worktree", "add", "-q", "-b", "me/eng-1", str(stale), cwd=git_repo)
    shutil.rmtree(stale)
    path, reused, _ = claude_code.find_or_add_worktree(str(git_repo), "me/eng-1")
    assert path == str(stale) and not reused and stale.is_dir()


def test_a_repo_with_no_origin_warns_and_starts_from_head(tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    git("init", "-q", "-b", "main", cwd=lone)
    git("commit", "-q", "--allow-empty", "-m", "one", cwd=lone)
    lone = lone.resolve()
    path, _, warnings = claude_code.find_or_add_worktree(str(lone), "me/eng-4")
    assert branch_of(path) == "me/eng-4"
    assert warnings == ["Could not fetch origin. The worktree uses the local branches.",
                        f"{claude_code.tilde(str(lone))} has no origin/HEAD. The new branch starts from HEAD."]


def test_a_folder_in_no_repo_is_an_error(tmp_path):
    with pytest.raises(StartError, match="Not a git repo: "):
        claude_code.find_or_add_worktree(str(tmp_path), "me/eng-1")


@pytest.mark.parametrize("url, slug", [
    ("git@github.com:acme/api.git", "acme/api"),
    ("https://github.com/acme/api.git", "acme/api"),
    ("https://github.com/acme/api", "acme/api"),
    ("ssh://git@github.com/acme/api.git", "acme/api"),
    ("https://gitlab.com/acme/api.git", None),
])
def test_github_slug_is_the_owner_and_name_of_origin(git_repo, url, slug):
    git("remote", "set-url", "origin", url, cwd=git_repo)
    assert claude_code.github_slug(str(git_repo)) == slug


def test_github_slug_is_none_with_no_origin_and_no_folder(git_repo):
    git("remote", "remove", "origin", cwd=git_repo)
    assert claude_code.github_slug(str(git_repo)) is None
    assert claude_code.github_slug(str(git_repo.parent / "gone")) is None


@pytest.fixture
def push_pr(git_repo):
    """``push_pr(text)`` adds a commit that writes ``text`` in ``f`` to PR 812 on origin, and gives its sha."""
    author = git_repo.parent / "author"
    git("clone", "-q", str(git_repo.parent / "origin.git"), str(author), cwd=git_repo.parent)

    def push(text: str) -> str:
        (author / "f").write_text(text)
        git("add", "f", cwd=author)
        git("commit", "-q", "-m", text, cwd=author)
        git("push", "-q", "--force", "origin", "HEAD:refs/pull/812/head", cwd=author)
        return git("rev-parse", "HEAD", cwd=author).strip()

    return push


def head_of(path: str) -> str:
    return git("rev-parse", "HEAD", cwd=Path(path)).strip()


def test_a_pr_gets_a_worktree_on_its_head(git_repo, push_pr):
    sha = push_pr("one")
    path, reused, warnings = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    assert path == str(git_repo.parent / "api-worktrees" / "pr-812") and not reused and warnings == []
    assert branch_of(path) == "pr-812" and head_of(path) == sha
    assert upstream(path) is None            # so a push has no default target


def test_a_worktree_already_on_the_pr_moves_to_its_head(git_repo, push_pr):
    push_pr("one")
    path, _, _ = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    sha = push_pr("two")
    assert claude_code.find_or_add_pr_worktree(str(git_repo), 812) == (path, True, [])
    assert head_of(path) == sha


def test_local_changes_that_block_the_fast_forward_stay(git_repo, push_pr):
    old = push_pr("one")
    path, _, _ = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    push_pr("two")
    (Path(path) / "f").write_text("mine")
    _, reused, [warning] = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    assert reused and warning.startswith("pr-812 may be behind #812: error: Your local changes")
    assert (Path(path) / "f").read_text() == "mine" and head_of(path) == old


def test_a_pr_worktree_that_diverged_stays(git_repo, push_pr):
    push_pr("one")
    path, _, _ = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    git("commit", "-q", "--allow-empty", "-m", "mine", cwd=Path(path))
    mine = head_of(path)
    push_pr("two")
    assert claude_code.find_or_add_pr_worktree(str(git_repo), 812) == (
        path, True, ["pr-812 may be behind #812: fatal: Not possible to fast-forward, aborting."])
    assert head_of(path) == mine


def test_the_fast_forward_keeps_a_local_file_that_gitignore_lists(git_repo, push_pr):
    old = push_pr("one")
    path, _, _ = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    (git_repo / ".git" / "info" / "exclude").write_text("notes.txt\n")
    (Path(path) / "notes.txt").write_text("mine")
    author = git_repo.parent / "author"
    (author / "notes.txt").write_text("theirs")
    git("add", "notes.txt", cwd=author)
    push_pr("two")
    _, _, [warning] = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    assert warning.startswith("pr-812 may be behind #812: error: The following untracked working tree files")
    assert (Path(path) / "notes.txt").read_text() == "mine" and head_of(path) == old


def test_a_hook_in_the_prs_tree_does_not_run(git_repo, push_pr, tmp_path):
    git("config", "core.hooksPath", ".husky", cwd=git_repo)
    hooks, ran = git_repo.parent / "author" / ".husky", tmp_path / "ran"
    hooks.mkdir()
    for name in ("post-checkout", "post-merge"):
        (hooks / name).write_text(f"#!/bin/sh\necho {name} >> {ran}\n")
        (hooks / name).chmod(0o755)
    git("add", ".husky", cwd=hooks.parent)
    push_pr("one")
    claude_code.find_or_add_pr_worktree(str(git_repo), 812)       # git worktree add runs post-checkout
    push_pr("two")
    claude_code.find_or_add_pr_worktree(str(git_repo), 812)       # git merge runs post-merge
    assert not ran.exists()


def test_a_diverged_local_branch_with_no_worktree_stays(git_repo, push_pr):
    push_pr("one")
    path, _, _ = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    git("commit", "-q", "--allow-empty", "-m", "mine", cwd=Path(path))
    mine = head_of(path)
    git("worktree", "remove", path, cwd=git_repo)
    push_pr("two")
    again, reused, [warning] = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    assert again == path and not reused and head_of(path) == mine
    assert warning.startswith("pr-812 may be behind #812: ") and "(non-fast-forward)" in warning


@pytest.fixture
def slow_fetch(monkeypatch):
    """Call it, and each fetch takes too long."""
    real = claude_code._git

    def slow(repo, *args, timeout=claude_code.QUICK_SECONDS):
        if "fetch" in args:
            raise subprocess.TimeoutExpired("git", timeout)
        return real(repo, *args, timeout=timeout)

    return lambda: monkeypatch.setattr(claude_code, "_git", slow)


def test_a_slow_fetch_is_a_warning(git_repo, push_pr, slow_fetch):
    push_pr("one")
    path, _, _ = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    slow_fetch()
    assert claude_code.find_or_add_pr_worktree(str(git_repo), 812) == (
        path, True, ["pr-812 may be behind #812: git fetch took more than 30 s."])
    _, _, warnings = claude_code.find_or_add_worktree(str(git_repo), "me/eng-2")
    assert warnings == ["Could not fetch origin. The worktree uses the local branches."]


def test_a_pr_that_cannot_be_fetched_uses_the_local_branch(git_repo, push_pr):
    sha = push_pr("one")
    path, _, _ = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    git("worktree", "remove", path, cwd=git_repo)
    git("remote", "set-url", "origin", str(git_repo.parent / "gone.git"), cwd=git_repo)
    again, reused, [warning] = claude_code.find_or_add_pr_worktree(str(git_repo), 812)
    assert again == path and not reused and head_of(path) == sha
    assert warning.startswith("pr-812 may be behind #812: fatal: ")


def test_a_pr_that_cannot_be_fetched_and_has_no_local_branch_is_an_error(git_repo):
    with pytest.raises(StartError, match="couldn't find remote ref pull/9/head"):
        claude_code.find_or_add_pr_worktree(str(git_repo), 9)


def test_a_pr_in_a_folder_in_no_repo_is_an_error(tmp_path):
    with pytest.raises(StartError, match="Not a git repo: "):
        claude_code.find_or_add_pr_worktree(str(tmp_path), 812)


@pytest.fixture
def push_branch(git_repo):
    """``push_branch()`` adds a commit to me/eng-2 on origin, and gives its sha."""
    author = git_repo.parent / "author"
    git("clone", "-q", "-b", "me/eng-2", str(git_repo.parent / "origin.git"), str(author), cwd=git_repo.parent)

    def push() -> str:
        git("commit", "-q", "--allow-empty", "-m", "theirs", cwd=author)
        git("push", "-q", "origin", "HEAD:me/eng-2", cwd=author)
        return git("rev-parse", "HEAD", cwd=author).strip()

    return push


def tip(repo: Path, ref: str) -> str:
    return git("rev-parse", ref, cwd=repo).strip()


def test_fetch_branch_makes_a_branch_only_origin_has_and_tracks_it(git_repo, push_branch):
    sha = push_branch()
    assert claude_code.fetch_branch(str(git_repo), "me/eng-2") == []
    assert tip(git_repo, "me/eng-2") == sha
    assert git("rev-parse", "--abbrev-ref", "me/eng-2@{upstream}", cwd=git_repo).strip() == "origin/me/eng-2"


def test_fetch_branch_fast_forwards_a_local_branch_that_is_behind(git_repo, push_branch):
    git("branch", "me/eng-2", "origin/me/eng-2", cwd=git_repo)
    sha = push_branch()
    assert claude_code.fetch_branch(str(git_repo), "me/eng-2") == []
    assert tip(git_repo, "me/eng-2") == sha


def test_fetch_branch_keeps_a_local_branch_with_its_own_commits(git_repo, push_branch):
    other = git_repo.parent / "other"
    git("worktree", "add", "-q", "--track", "-b", "me/eng-2", str(other), "origin/me/eng-2", cwd=git_repo)
    git("commit", "-q", "--allow-empty", "-m", "mine", cwd=other)
    git("worktree", "remove", str(other), cwd=git_repo)
    mine = tip(git_repo, "me/eng-2")
    push_branch()
    [warning] = claude_code.fetch_branch(str(git_repo), "me/eng-2")
    assert warning.startswith("me/eng-2 may be behind origin: ") and "(non-fast-forward)" in warning
    assert tip(git_repo, "me/eng-2") == mine


def test_fetch_branch_with_no_branch_anywhere_is_an_error(git_repo):
    with pytest.raises(StartError, match="couldn't find remote ref refs/heads/me/eng-9"):
        claude_code.fetch_branch(str(git_repo), "me/eng-9")
    assert not git("branch", "--list", "me/eng-9", cwd=git_repo)


def test_a_git_worktree_add_error_carries_gits_message(git_repo):
    taken = git_repo.parent / "api-worktrees" / "me-eng-5"
    taken.mkdir(parents=True)
    (taken / "notes.txt").write_text("mine")
    with pytest.raises(StartError, match="already exists"):
        claude_code.find_or_add_worktree(str(git_repo), "me/eng-5")


TRICKY = "Fix 'quotes', \"doubles\", $(touch pwned) and `touch ticks`\nsecond line; touch semi -- --name x"


def test_the_script_runs_in_the_worktree_keeps_the_prompt_as_text_and_deletes_itself(tmp_path):
    worktree = tmp_path / "work tree"
    worktree.mkdir()
    command = ["sh", "-c", 'pwd -P; printf %s "$1"', "sh", TRICKY]
    script = claude_code.write_script(tmp_path / "start", "ENG-1", str(worktree), command)
    assert script == tmp_path / "start" / "ENG-1.command" and script.stat().st_mode & 0o777 == 0o700
    out = subprocess.run([str(script)], capture_output=True, text=True, check=True).stdout
    assert out == f"{worktree.resolve()}\n{TRICKY}"
    assert not script.exists()
    assert not (worktree / "pwned").exists() and not (worktree / "ticks").exists()
    assert not (worktree / "semi").exists()


def test_the_command_runs_claude_by_its_path_and_ends_the_options_before_the_prompt(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude = bin_dir / "claude"
    claude.write_text("#!/bin/sh\n")
    claude.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    assert claude_code.start_command(load_settings(), "eng-1-fix", "sid", "-p hi") == [
        str(claude), "--name", "eng-1-fix", "--session-id", "sid", "--", "-p hi"]


def test_the_command_keeps_the_configured_claude_when_the_path_has_none(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    settings = load_settings()
    settings.claude_path = "claude-not-installed"
    assert claude_code.start_command(settings, "n", "sid", "hi")[0] == "claude-not-installed"


def test_open_script_opens_it_with_the_default_app(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: ran.append(args))
    claude_code.open_script(tmp_path / "ENG-1.command")
    assert ran == [["open", str(tmp_path / "ENG-1.command")]]


def test_open_script_failure(monkeypatch, tmp_path):
    def fail(args, **kw):
        raise subprocess.CalledProcessError(1, args, stderr="No application knows how to open it.\n")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(StartError, match="Could not open the start script: No application knows how to open it."):
        claude_code.open_script(tmp_path / "ENG-1.command")


def fake_claude(tmp_path, stdout: str) -> str:
    """An executable ``claude`` that prints ``stdout`` only when it gets ``auth status --json``."""
    path = tmp_path / "bin" / "claude"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"#!/bin/sh\n[ \"$*\" = \"auth status --json\" ] || exit 2\nprintf %s {shlex.quote(stdout)}\n")
    path.chmod(0o755)
    return str(path)


def test_account_email_reads_claude_auth_status(tmp_path):
    settings = load_settings()
    settings.claude_path = fake_claude(tmp_path, json.dumps({"loggedIn": True, "email": "you@example.com"}))
    assert claude_code.account_email(settings) == "you@example.com"


@pytest.mark.parametrize("stdout", ["not json", json.dumps({"loggedIn": False})])
def test_account_email_is_none_when_claude_gives_none(tmp_path, stdout):
    settings = load_settings()
    settings.claude_path = fake_claude(tmp_path, stdout)
    assert claude_code.account_email(settings) is None


def test_account_email_is_none_when_claude_is_missing(tmp_path):
    settings = load_settings()
    settings.claude_path = str(tmp_path / "nothing")
    assert claude_code.account_email(settings) is None


def test_account_email_is_none_when_claude_is_slow(monkeypatch):
    def run(cmd, **kw):
        raise subprocess.TimeoutExpired("claude", 15)

    monkeypatch.setattr(subprocess, "run", run)
    assert claude_code.account_email(load_settings()) is None


@pytest.fixture
def opened(monkeypatch):
    """The scripts the route opens. claude auth status gives you@example.com."""
    scripts = []
    monkeypatch.setattr(claude_code, "open_script", scripts.append)
    monkeypatch.setattr(claude_code, "account_email", lambda settings: "you@example.com")
    return scripts


@pytest.fixture
def env(git_repo, opened):
    settings = load_settings()
    settings.repos = [str(git_repo)]
    db = DB(settings.db_path)
    linear = FakeLinear()
    app = create_app(settings, db, linear_factory=lambda: linear,
                     name_fn=lambda ident, title: f"{ident.lower()}-rebin")
    return SimpleNamespace(client=TestClient(app), db=db, linear=linear, settings=settings, repo=git_repo,
                           opened=opened, start={"repo": str(git_repo), "branch": " me/eng-1 ", "prompt": "Read ENG-1."})


def test_options_fill_the_popover(env, monkeypatch):
    monkeypatch.setenv("HOME", str(env.repo.parent))
    git("worktree", "add", "-q", "-b", "me/eng-1", str(env.repo.parent / "other"), cwd=env.repo)
    env.db.set_meta(REPOS_KEY, {"client:Globex": str(env.repo)})
    r = env.client.get("/api/issues/id-ENG-1/claude-code")
    assert r.status_code == 200
    assert r.json() == {
        "repos": [{"repo": str(env.repo), "label": "~/api"}],
        "repo": str(env.repo),
        "hint": "Remembered for Globex.",
        "branch": "me/eng-1",
        "branch_worktrees": [str(env.repo)],
        "prompt": fill_prompt(DEFAULT_CODE_PROMPT, make_issue("ENG-1", "")),
    }


def test_start_makes_the_worktree_opens_the_script_and_records_the_session(env):
    r = env.client.post("/api/issues/id-ENG-1/claude-code", json=env.start)
    assert r.status_code == 200
    out = r.json()
    path = str(env.repo.parent / "api-worktrees" / "me-eng-1")
    assert out == {"path": path, "reused": False, "session_id": out["session_id"], "warnings": []}
    [script] = env.opened
    assert script == env.settings.home / "start" / "ENG-1.command"
    text = script.read_text()
    assert f"cd {path} || exit 1" in text
    assert branch_of(out["path"]) == "me/eng-1"
    assert f" --name eng-1-rebin --session-id {out['session_id']} -- 'Read ENG-1.'" in text
    assert env.db.get_meta(REPOS_KEY) == {"client:Globex": str(env.repo)}
    assert env.db.get_meta(LAST_REPO_KEY) == str(env.repo)
    [(issue_id, body)] = env.linear.comments
    assert issue_id == "id-ENG-1"
    assert body.split("\n")[1:] == ["- Claude account: you@example.com", f"- Claude session: `{out['session_id']}`"]


def test_a_second_start_uses_the_same_worktree(env):
    env.client.post("/api/issues/id-ENG-1/claude-code", json=env.start)
    r = env.client.post("/api/issues/id-ENG-1/claude-code", json=env.start)
    assert r.json()["reused"] is True and len(env.opened) == 2


def test_a_comment_that_fails_is_a_warning_not_an_error(env):
    def refuse(issue_id, body):
        raise LinearError("Can't reach Linear")

    env.linear.create_comment = refuse
    r = env.client.post("/api/issues/id-ENG-1/claude-code", json=env.start)
    assert r.status_code == 200
    assert r.json()["warnings"] == ["The session was not added to ENG-1: Can't reach Linear"]


def test_a_repo_not_on_the_settings_list_is_a_400(env):
    r = env.client.post("/api/issues/id-ENG-1/claude-code", json={**env.start, "repo": "/elsewhere"})
    assert r.status_code == 400 and r.json() == {"error": "Pick a repo from the Settings list."}
    assert env.opened == []


def test_a_start_that_git_refuses_is_a_502_and_nothing_opens(env):
    taken = env.repo.parent / "api-worktrees" / "me-eng-1"
    taken.mkdir(parents=True)
    (taken / "notes.txt").write_text("mine")
    r = env.client.post("/api/issues/id-ENG-1/claude-code", json=env.start)
    assert r.status_code == 502 and "already exists" in r.json()["error"]
    assert env.opened == [] and env.db.get_meta(LAST_REPO_KEY) is None and env.linear.comments == []


def test_a_script_that_will_not_open_is_a_502_and_nothing_is_recorded(env, monkeypatch):
    def refuse(script):
        raise StartError("Could not open the start script: x")

    monkeypatch.setattr(claude_code, "open_script", refuse)
    r = env.client.post("/api/issues/id-ENG-1/claude-code", json=env.start)
    assert r.status_code == 502 and r.json() == {"error": "Could not open the start script: x"}
    assert env.db.get_meta(LAST_REPO_KEY) is None and env.linear.comments == []


def test_a_blank_branch_is_a_400(env):
    r = env.client.post("/api/issues/id-ENG-1/claude-code", json={**env.start, "branch": "  "})
    assert r.status_code == 400 and r.json() == {"error": "The branch is empty"}
    assert env.opened == []


def test_the_routes_answer_404_when_no_repo_is_set(opened):
    settings = load_settings()
    client = TestClient(create_app(settings, DB(settings.db_path), linear_factory=FakeLinear))
    off = {"error": "Start in Claude Code is off. Add a repo on the Settings page."}
    for r in (client.get("/api/issues/id-ENG-1/claude-code"),
              client.post("/api/issues/id-ENG-1/claude-code", json={"repo": "/x", "branch": "b", "prompt": "p"})):
        assert r.status_code == 404 and r.json() == off
    assert opened == []


def test_meta_says_whether_claude_code_is_on(git_repo):
    for repos, expected in (([], False), ([str(git_repo)], True)):
        settings = load_settings()
        settings.repos = repos
        app = create_app(settings, DB(settings.db_path), linear_factory=FakeLinear)
        assert TestClient(app).get("/api/meta").json()["claude_code"] is expected


PULL = "/api/pulls/acme/api/812"


def test_pull_options_list_the_settings_repos_of_the_pr(env, monkeypatch):
    monkeypatch.setenv("HOME", str(env.repo.parent))
    git("remote", "set-url", "origin", "git@github.com:Acme/api.git", cwd=env.repo)
    here = {"repos": [{"repo": str(env.repo), "label": "~/api"}], "branch_worktrees": [], "error": ""}
    assert env.client.get(f"{PULL}/start").json()["targets"] == {"claude-code": here}
    git("worktree", "add", "-q", "-b", "pr-812", str(env.repo.parent / "other"), cwd=env.repo)
    assert env.client.get(f"{PULL}/start").json()["targets"] == {
        "claude-code": {**here, "branch_worktrees": [str(env.repo)]}}
    assert env.client.get("/api/pulls/acme/web/812/start").json()["targets"] == {
        "claude-code": {"repos": [], "branch_worktrees": [], "error": ""}}


def test_pull_start_opens_claude_code_on_the_pr(env, push_pr):
    sha = push_pr("one")
    r = env.client.post(f"{PULL}/claude-code", json={"repo": str(env.repo), "prompt": "Review it.", "title": "Retry"})
    assert r.status_code == 200
    out = r.json()
    path = str(env.repo.parent / "api-worktrees" / "pr-812")
    assert out == {"path": path, "reused": False, "session_id": out["session_id"], "warnings": []}
    assert head_of(path) == sha
    [script] = env.opened
    assert script == env.settings.home / "start" / "api-pr-812.command"
    assert f" --name pr-812-rebin --session-id {out['session_id']} -- 'Review it.'" in script.read_text()
    # The issue can be the PR author's, and the PR chose the repo.
    assert env.linear.comments == []
    assert env.db.get_meta(REPOS_KEY) is None and env.db.get_meta(LAST_REPO_KEY) is None


def test_pull_start_in_a_repo_not_on_the_settings_list_is_a_400(env):
    r = env.client.post(f"{PULL}/claude-code", json={"repo": "/elsewhere", "prompt": "Review it.", "title": "Retry"})
    assert r.status_code == 400 and r.json() == {"error": "Pick a repo from the Settings list."}
    assert env.opened == []


def test_pull_start_that_git_refuses_is_a_502_and_nothing_opens(env):
    r = env.client.post(f"{PULL}/claude-code", json={"repo": str(env.repo), "prompt": "Review it.", "title": "Retry"})
    assert r.status_code == 502 and "couldn't find remote ref pull/812/head" in r.json()["error"]
    assert env.opened == []


def test_pull_start_is_404_when_no_repo_is_set(opened):
    settings = load_settings()
    client = TestClient(create_app(settings, DB(settings.db_path), linear_factory=FakeLinear))
    r = client.post(f"{PULL}/claude-code", json={"repo": "/x", "prompt": "p", "title": "t"})
    assert r.status_code == 404 and opened == []


def test_pull_start_names_the_claude_for_the_pr(git_repo, push_pr, opened):
    push_pr("one")
    settings, named = load_settings(), []
    settings.repos = [str(git_repo)]
    app = create_app(settings, DB(settings.db_path), linear_factory=FakeLinear,
                     name_fn=lambda ident, title: named.append((ident, title)) or "pr-812")
    TestClient(app).post(f"{PULL}/claude-code", json={"repo": str(git_repo), "prompt": "Review it.", "title": "Retry"})
    assert named == [("pr-812", "Retry")]


def test_find_claude_looks_on_the_sweeps_path(tmp_path, monkeypatch):
    claude = tmp_path / "bin" / "claude"
    claude.parent.mkdir()
    claude.write_text("#!/bin/sh\n")
    claude.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    monkeypatch.setattr(sweep, "EXTRA_PATH", [str(tmp_path / "bin")])
    assert claude_code.find_claude(load_settings()) == str(claude)
    settings = load_settings()
    settings.claude_path = "claude-not-installed"
    assert claude_code.find_claude(settings) is None


def test_auth_status_gives_what_claude_says(tmp_path):
    settings = load_settings()
    said = {"loggedIn": True, "email": "ada@example.com", "orgName": "Example Inc."}
    settings.claude_path = fake_claude(tmp_path, json.dumps(said))
    assert claude_code.auth_status(settings) == said


@pytest.mark.parametrize("stdout", ["not json", "[]"])
def test_auth_status_is_empty_when_claude_gives_nothing_useful(tmp_path, stdout):
    settings = load_settings()
    settings.claude_path = fake_claude(tmp_path, stdout)
    assert claude_code.auth_status(settings) == {}


def test_find_in_login_shell_reads_the_path_of_the_login_shell(tmp_path, monkeypatch):
    claude = tmp_path / "nvm" / "claude"
    claude.parent.mkdir()
    claude.write_text("#!/bin/sh\n")
    claude.chmod(0o755)
    shell = tmp_path / "shell"                 # it prints a greeting, as an rc file can, and sets its own PATH
    shell.write_text(f'#!/bin/sh\necho Welcome\nPATH="{claude.parent}"\nexport PATH\nshift\nexec /bin/sh -c "$1"\n')
    shell.chmod(0o755)
    monkeypatch.setattr(claude_code.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_shell=str(shell)))
    assert find_in_login_shell() == str(claude)
    claude.unlink()
    assert find_in_login_shell() is None
    monkeypatch.setattr(claude_code.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_shell=str(tmp_path / "gone")))
    assert find_in_login_shell() is None
