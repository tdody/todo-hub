"""Start in Claude Code: a worktree on Linear's branch, or on a pull request, next to the repo, and a ``.command``
script that the Mac's default app for ``.command`` files runs. The script starts Claude Code in the worktree with
the prompt."""

from __future__ import annotations

import json
import logging
import os
import pwd
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from .config import Settings
from .start import StartError
from .sweep import _env

log = logging.getLogger("todohub.claude_code")

QUICK_SECONDS = 15
FETCH_SECONDS = 30
ADD_SECONDS = 60
_GITHUB_ORIGIN = re.compile(r"github\.com[:/]+([^/]+/[^/]+?)(?:\.git)?/?$")


def tilde(path: str) -> str:
    """``path`` with the home folder shown as ``~``, for labels and messages."""
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def _git(repo: str, *args: str, timeout: int = QUICK_SECONDS) -> subprocess.CompletedProcess:
    # GIT_TERMINAL_PROMPT=0 stops HTTPS credential prompts. _env adds the Homebrew folders that hooks need.
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=timeout,
                          env={**_env(), "GIT_TERMINAL_PROMPT": "0"})


def _git_problem(repo: str, *args: str, timeout: int) -> str:
    """Why git did not do it, on one line, or "". No hook runs: in a PR's worktree it can be the PR's own."""
    try:
        proc = _git(repo, "-c", "core.hooksPath=/dev/null", "-c", "advice.diverging=false", *args, timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"git {args[0]} took more than {timeout} s."
    return "" if proc.returncode == 0 else " ".join(proc.stderr.split()) or f"git {args[0]} failed."


def github_slug(repo: str) -> str | None:
    """The ``owner/name`` of the repo's origin on GitHub, or None."""
    m = _GITHUB_ORIGIN.search(_git(repo, "remote", "get-url", "origin").stdout.strip())
    return m.group(1) if m else None


def catalog(repos: list[dict]) -> dict:
    """``repos`` ({repo, label}) in the shape of periscope's catalog: each with its ``slug``, and their worktrees."""
    return {"repos": [{**r, "slug": github_slug(r["repo"])} for r in repos],
            "worktrees": [{"repo": r["repo"], "branch": b} for r in repos for b in worktrees(r["repo"])]}


def repo_top(path: str) -> str | None:
    """The absolute top folder of the git repo that ``path`` (``~`` allowed) is in, or None.
    A path in a linked worktree gives the main repo. A submodule gives itself.
    Git reads a path that is not absolute from the folder the backend runs in, so it gives None."""
    folder = Path(path).expanduser()
    if not folder.is_absolute():
        return None
    proc = _git(str(folder), "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir")
    if proc.returncode != 0:
        return None
    top, common = proc.stdout.splitlines()
    return str(Path(common).parent) if Path(common).name == ".git" else top


def worktrees(repo: str) -> dict[str, str]:
    """{branch: path} for the repo's worktrees that are on a branch. A repo that is gone gives {}."""
    found: dict[str, str] = {}
    for block in _git(repo, "worktree", "list", "--porcelain").stdout.split("\n\n"):
        lines = block.splitlines()
        if any(line.startswith("prunable") for line in lines):     # its folder was deleted by hand
            continue
        path = next((line.removeprefix("worktree ") for line in lines if line.startswith("worktree ")), "")
        for line in lines:
            if line.startswith("branch refs/heads/"):
                found[line.removeprefix("branch refs/heads/")] = path
    return found


def _has_ref(repo: str, ref: str) -> bool:
    return _git(repo, "show-ref", "--verify", "--quiet", ref).returncode == 0


def _checked_out(repo: str) -> dict[str, str]:
    """``worktrees(repo)``, after a prune: a worktree folder deleted by hand blocks a new one."""
    if repo_top(repo) is None:
        raise StartError(f"Not a git repo: {tilde(repo)}")
    _git(repo, "worktree", "prune")
    return worktrees(repo)


def _new_path(repo: str, branch: str) -> str:
    return str(Path(repo).parent / f"{Path(repo).name}-worktrees" / branch.replace("/", "-"))


def _add_worktree(repo: str, *args: str) -> None:
    try:
        proc = _git(repo, "worktree", "add", "--quiet", *args, timeout=ADD_SECONDS)
    except subprocess.TimeoutExpired:
        raise StartError(f"git worktree add took more than {ADD_SECONDS} s. It may still finish.") from None
    if proc.returncode != 0:
        raise StartError(proc.stderr.strip() or "git worktree add failed.")


def find_or_add_worktree(repo: str, branch: str) -> tuple[str, bool, list[str]]:
    """The worktree on ``branch``: the one already on it (reused), else a new one in
    ``<repo>-worktrees/<branch with - for />``. Also the warnings for the toast."""
    if branch in (checked_out := _checked_out(repo)):
        return checked_out[branch], True, []
    warnings: list[str] = []
    if _git_problem(repo, "fetch", "--quiet", "origin", timeout=FETCH_SECONDS):
        warnings.append("Could not fetch origin. The worktree uses the local branches.")
    path = _new_path(repo, branch)
    if _has_ref(repo, f"refs/heads/{branch}"):
        args = [path, branch]
    elif _has_ref(repo, f"refs/remotes/origin/{branch}"):
        args = ["--track", "-b", branch, path, f"origin/{branch}"]
    elif _has_ref(repo, "refs/remotes/origin/HEAD"):
        args = ["--no-track", "-b", branch, path, "origin/HEAD"]      # no upstream, so a push cannot go to the default branch
    else:
        warnings.append(f"{tilde(repo)} has no origin/HEAD. The new branch starts from HEAD.")
        args = ["--no-track", "-b", branch, path, "HEAD"]
    _add_worktree(repo, *args)
    return path, False, warnings


def find_or_add_pr_worktree(repo: str, number: int) -> tuple[str, bool, list[str]]:
    """The worktree on pull request ``number`` as the branch ``pr-<N>``: the one already on it, brought up to the PR
    by a fast-forward (reused), else a new one in ``<repo>-worktrees/pr-<N>``. Also the warnings for the toast."""
    branch, head = f"pr-{number}", f"pull/{number}/head"
    path = _checked_out(repo).get(branch)
    reused = path is not None
    if path:
        problem = (_git_problem(path, "fetch", "origin", head, timeout=FETCH_SECONDS)
                   # By default, a fast-forward overwrites a local file that .gitignore lists.
                   or _git_problem(path, "merge", "--ff-only", "--no-overwrite-ignore", "FETCH_HEAD", timeout=ADD_SECONDS))
    else:
        problem = _git_problem(repo, "fetch", "origin", f"{head}:{branch}", timeout=FETCH_SECONDS)
        if problem and not _has_ref(repo, f"refs/heads/{branch}"):
            raise StartError(problem)
        path = _new_path(repo, branch)
        _add_worktree(repo, path, branch)
    return path, reused, [f"{branch} may be behind #{number}: {problem}"] if problem else []


def fetch_branch(repo: str, branch: str) -> list[str]:
    """Make the local ``branch`` from origin's, tracking it, or fast-forward it to origin's. Call it only when no
    worktree is on ``branch``: git does not fetch into a branch that a worktree has. A local branch that the fetch
    cannot move stays as it is, with a warning for the toast."""
    ref = f"refs/heads/{branch}"
    had = _has_ref(repo, ref)
    problem = _git_problem(repo, "fetch", "origin", f"{ref}:{ref}", timeout=FETCH_SECONDS)
    if had:
        return [f"{branch} may be behind origin: {problem}"] if problem else []
    if problem:
        raise StartError(problem)
    _git(repo, "branch", f"--set-upstream-to=origin/{branch}", branch)
    return []


def find_claude(settings: Settings) -> str | None:
    """Claude Code's full path, on the PATH that the sweeps use; None when it is not there."""
    return shutil.which(settings.claude_path, path=_env()["PATH"])


def find_in_login_shell() -> str | None:
    """Claude Code's full path on the PATH of your login shell, which nvm or another version manager can change; None
    when it is not there. An rc file can print a greeting, so only the last line counts."""
    try:
        proc = subprocess.run([pwd.getpwuid(os.getuid()).pw_shell, "-lic", "/usr/bin/printenv PATH"], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=QUICK_SECONDS, start_new_session=True)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("The login shell gave no PATH: %s", exc)
        return None
    return shutil.which("claude", path=(proc.stdout.splitlines() or [""])[-1])


def start_command(settings: Settings, name: str, session_id: str, prompt: str) -> list[str]:
    """Finds ``claude`` on the PATH that the sweeps use. If it is not there, the terminal's PATH must find it.
    ``--`` ends the options, so a prompt that starts with ``-`` stays the prompt."""
    claude = find_claude(settings) or settings.claude_path
    return [claude, "--name", name, "--session-id", session_id, "--", prompt]


def write_script(folder: Path, identifier: str, worktree: str, command: list[str]) -> Path:
    """``<folder>/<identifier>.command``: it deletes itself, goes to the worktree, then runs ``command``.
    ``shlex`` quotes each value, so text from Linear stays text."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{identifier}.command"
    path.write_text(f'#!/bin/sh\nrm -f -- "$0"\ncd {shlex.quote(worktree)} || exit 1\nexec {shlex.join(command)}\n')
    path.chmod(0o700)
    return path


def install_command() -> list[str]:
    """Anthropic's own install command, then the sign-in. The installer puts ``claude`` in ~/.local/bin."""
    return ["bash", "-c", "set -o pipefail; curl -fsSL https://claude.ai/install.sh | bash && exec ~/.local/bin/claude auth login"]


def open_script(path: Path) -> None:
    """Run the script in the Mac's default app for ``.command`` files (Terminal, unless you changed it)."""
    try:
        subprocess.run(["open", str(path)], check=True, capture_output=True, text=True, timeout=QUICK_SECONDS)
    except subprocess.CalledProcessError as exc:
        raise StartError(f"Could not open the start script: {(exc.stderr or '').strip() or exc}") from None
    except subprocess.TimeoutExpired as exc:
        raise StartError(f"Could not open the start script: {exc}") from None


def auth_status(settings: Settings) -> dict:
    """What ``claude auth status --json`` says: loggedIn, email, orgName and more; {} when Claude Code gives none."""
    try:
        proc = subprocess.run([settings.claude_path, "auth", "status", "--json"], env=_env(),
                              capture_output=True, text=True, timeout=QUICK_SECONDS)
        status = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        log.warning("No Claude sign-in status: %s", exc)
        return {}
    return status if isinstance(status, dict) else {}


def account_email(settings: Settings) -> str | None:
    """The signed-in Claude account's email; None when Claude Code gives none."""
    return auth_status(settings).get("email") or None
