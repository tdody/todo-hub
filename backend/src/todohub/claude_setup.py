"""Get Claude Code ready from the app: is it installed, new enough and signed in, and the one step that fixes it.

Every sweep runs ``claude``. TodoHub doesn't bundle it, so without this a new user needs Terminal to install it,
sign in and see which claude.ai connectors it loads. ``status`` says where Claude Code stands; ``Jobs`` runs the
step that fixes it (install, update, sign in) in the background, one at a time, and keeps its output for the app.

Each step runs only on a click in the app. The install is Anthropic's own installer (``claude.ai/install.sh``),
which puts ``claude`` in ``~/.local/bin`` for this user, without an admin password. It downloads the script first,
so a failed download is reported as a failure and never runs a half script. Signing in is ``claude auth login``:
it opens the browser and waits for the sign-in to finish. When the browser shows a code instead, the app sends it
to the waiting command."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import threading
from collections import deque
from pathlib import Path
from typing import Callable

from .config import Settings
from .sweep import _env

INSTALL_URL = "https://claude.ai/install.sh"
QUICK_SECONDS = 15
JOB_SECONDS = 600           # an install downloads ~100 MB; sign-in waits for you in the browser
_SIGN_IN_URL = re.compile(r"https://claude\.ai/oauth/authorize[^\s\"'<>]*")
# Where Claude Code takes a login that is not claude.ai's from: signing in again can't change these.
AUTH_ENV = {
    "ANTHROPIC_API_KEY": "the ANTHROPIC_API_KEY setting",
    "ANTHROPIC_AUTH_TOKEN": "the ANTHROPIC_AUTH_TOKEN setting",
    "CLAUDE_CODE_OAUTH_TOKEN": "the CLAUDE_CODE_OAUTH_TOKEN setting",
    "CLAUDE_CODE_USE_BEDROCK": "Amazon Bedrock (CLAUDE_CODE_USE_BEDROCK)",
    "CLAUDE_CODE_USE_VERTEX": "Google Vertex (CLAUDE_CODE_USE_VERTEX)",
}
AUTH_NAMES = {"api_key": "an API key", "api_key_helper": "an API key script", "oauth_token": "a sign-in token",
              "third_party": "a cloud provider account"}


# One line on each state, for `todohub check`. The app's card says the same in its own words.
SUMMARY = {"missing": "not installed.", "broken": "installed, but it didn't answer.",
           "old": "too old: it can't run sweeps with --restricted.", "signed_out": "not signed in.",
           "not_claude_ai": "not signed in to claude.ai.", "ready": "ready."}


def todohub_command() -> str:
    """How to run TodoHub's command line in Terminal: ``todohub`` when it is on the PATH, else the app's own."""
    from .selfcmd import frozen, self_command
    if shutil.which("todohub"):
        return "todohub"
    return shlex.join(self_command("cli")) if frozen() else "uv run todohub"


def _claude_word(path: str | None) -> str:
    """``claude`` when Terminal finds this one by that name, else its full path."""
    return "claude" if path is None or shutil.which("claude") == path else shlex.quote(path)


def terminal_fix(state: str, path: str | None) -> str | None:
    """The command that does in Terminal what the app's button does, for people who prefer it."""
    claude = _claude_word(path)
    return {"missing": f"curl -fsSL {INSTALL_URL} | bash",
            "old": f"{claude} update",
            "broken": f"{claude} doctor",
            "signed_out": f"{claude} auth login --claudeai",
            "not_claude_ai": f"{claude} auth logout && {claude} auth login --claudeai",
            "ready": f"{claude}   (then type /mcp to see the connectors)"}.get(state)


def find(settings: Settings) -> str | None:
    """The ``claude`` that sweeps run, found on the sweeps' PATH, or None."""
    found = shutil.which(settings.claude_path, path=_env()["PATH"])
    if found:
        return found
    path = Path(settings.claude_path).expanduser()
    return str(path) if path.is_absolute() and path.exists() else None


def _output(run: Callable[..., subprocess.CompletedProcess], cmd: list[str]) -> str | None:
    """What ``cmd`` printed, or None when it could not run, timed out or failed."""
    try:
        proc = run(cmd, env=_env(), capture_output=True, text=True, timeout=QUICK_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def auth_status(path: str, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> dict | None:
    """``claude auth status --json``, parsed, or None when it gives no JSON. It exits 1 when signed out, with JSON."""
    try:
        proc = run([path, "auth", "status", "--json"], env=_env(), capture_output=True, text=True,
                   timeout=QUICK_SECONDS)
        found = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def status(settings: Settings, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> dict:
    """Where Claude Code stands, with ``terminal``: the command that fixes it in Terminal."""
    out = _status(settings, run)
    out["terminal"] = None if out["fixed_by_env"] else terminal_fix(out["state"], out["path"])
    return out


def _status(settings: Settings, run: Callable[..., subprocess.CompletedProcess]) -> dict:
    """Where Claude Code stands. ``state`` is one of:

    - ``missing``: no ``claude`` on the sweeps' PATH.
    - ``broken``: it is there, but it did not answer ``--help`` or ``auth status`` (``detail`` says which).
    - ``old``: its ``--help`` has no ``--restricted``, which sweeps use (only when ``sweep.restricted`` is on).
    - ``signed_out``: not signed in.
    - ``not_claude_ai``: signed in another way (an API key, a cloud provider), so it gets no claude.ai connectors.
      ``fixed_by_env`` names the setting that does it, when signing in again can't change it.
    - ``ready``.
    """
    out: dict = {"state": "missing", "path": None, "version": None, "email": None, "org": None,
                 "auth_method": None, "detail": None, "fixed_by_env": None}
    path = find(settings)
    if not path:
        if Path(settings.claude_path).expanduser().is_absolute():
            out["detail"] = f"TodoHub looks for it at {settings.claude_path} (sweep.claude_path in config.toml)."
        return out
    out["path"] = path
    version = (_output(run, [path, "--version"]) or "").split()
    out["version"] = version[0] if version else None
    if settings.restricted:
        helptext = _output(run, [path, "--help"])
        if helptext is None:
            out.update(state="broken", detail="Claude Code didn't start. Try Check again in a minute, or reinstall it.")
            return out
        if "--restricted" not in helptext:
            out["state"] = "old"
            return out
    auth = auth_status(path, run)
    if auth is None:
        out.update(state="broken", detail="Claude Code didn't say whether it is signed in. Try Check again.")
        return out
    out["auth_method"] = auth.get("authMethod")
    out["email"] = auth.get("email")
    out["org"] = auth.get("orgName") or auth.get("organizationName")
    if not auth.get("loggedIn"):
        out["state"] = "signed_out"
    elif auth.get("authMethod") not in (None, "claude.ai"):
        out["state"] = "not_claude_ai"
        env = next((name for var, name in AUTH_ENV.items() if os.environ.get(var)), None)
        out["fixed_by_env"] = env
        how = AUTH_NAMES.get(str(auth.get("authMethod")), "another kind of login")
        out["detail"] = (f"Claude Code uses {how}, not your claude.ai account, so it can't read your connectors. "
                         + (f"It comes from {env} in TodoHub's environment: remove it, then restart TodoHub."
                            if env else "Click Switch account and sign in with claude.ai."))
    else:
        out["state"] = "ready"
    return out


def install_command(path: str | None) -> list[str]:
    """Install when Claude Code is missing (``path`` None); else update the one at ``path``.
    The script is downloaded in full before it runs, so a failed download fails the step."""
    if path is None:
        return ["/bin/bash", "-c", 'set -euo pipefail; f="$(mktemp)"; trap \'rm -f "$f"\' EXIT; '
                f'curl -fsSL "{INSTALL_URL}" -o "$f"; bash "$f"']
    return [path, "update"]


def sign_in_command(path: str, switch: bool) -> list[str]:
    """``claude auth login`` for claude.ai; with ``switch``, sign out first, in the same step."""
    if not switch:
        return [path, "auth", "login", "--claudeai"]
    return ["/bin/sh", "-c", '"$0" auth logout; exec "$0" auth login --claudeai', path]


class Jobs:
    """The one setup step running now, or the last one: what it is, its output, and how it ended.
    A step runs in its own process group, so Cancel and the time limit stop everything it started."""

    def __init__(self, popen: Callable[..., subprocess.Popen] = subprocess.Popen):
        self.popen = popen
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.kind = ""
        self.lines: deque[str] = deque(maxlen=40)
        self.url: str | None = None
        self.exit: int | None = None
        self.cancelled = False
        self.state_before: str | None = None    # the state that the step was started to fix

    def running(self) -> bool:
        """Until the step's output has been read to the end, not only until its first process exits."""
        return self.proc is not None and self.exit is None

    def start(self, kind: str, cmd: list[str], state_before: str | None = None) -> None:
        """Start ``cmd``. Raises RuntimeError when a step runs already, or ``cmd`` can't start."""
        with self.lock:
            if self.running():
                raise RuntimeError("Another Claude Code step is running. Wait for it, or click Cancel.")
            try:
                proc = self.popen(cmd, env=_env(), text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, bufsize=1, start_new_session=True)
            except OSError as exc:
                raise RuntimeError(f"Couldn't start it: {exc.strerror or exc}") from None
            self.proc, self.kind, self.url, self.exit, self.cancelled = proc, kind, None, None, False
            self.state_before = state_before
            self.lines.clear()
        done = threading.Event()
        threading.Thread(target=self._read, args=(proc, done), daemon=True).start()
        threading.Thread(target=self._limit, args=(proc, done), daemon=True).start()

    def _read(self, proc: subprocess.Popen, done: threading.Event) -> None:
        for line in proc.stdout or []:
            line = line.rstrip()
            with self.lock:
                if proc is not self.proc or not line:
                    continue
                self.lines.append(line)
                found = _SIGN_IN_URL.search(line)
                if found and self.url is None:
                    self.url = found.group(0).rstrip(".,)")
        code = proc.wait()
        with self.lock:
            if proc is self.proc:
                self.exit = code
        done.set()

    def _limit(self, proc: subprocess.Popen, done: threading.Event) -> None:
        """Past the time limit, stop the step: also the processes that it left running with its output open."""
        if not done.wait(JOB_SECONDS):
            _kill(proc)

    def send(self, text: str) -> None:
        """Type ``text`` and Enter into the running step: the code that the browser shows after sign-in."""
        with self.lock:
            if not self.running() or not self.proc or not self.proc.stdin or self.kind != "sign-in":
                raise RuntimeError("Nothing is waiting for a code. Click Sign in again.")
            try:
                self.proc.stdin.write(text.strip() + "\n")
                self.proc.stdin.flush()
            except OSError:
                raise RuntimeError("The sign-in has ended. Click Sign in again.") from None

    def cancel(self) -> None:
        with self.lock:
            if self.running() and self.proc:
                self.cancelled = True
                _kill(self.proc)

    def snapshot(self) -> dict | None:
        with self.lock:
            if not self.kind:
                return None
            return {"kind": self.kind, "running": self.running(), "exit": self.exit, "cancelled": self.cancelled,
                    "url": self.url, "output": list(self.lines), "state_before": self.state_before}


def _kill(proc: subprocess.Popen) -> None:
    """Stop the step and every process it started (curl, the installer, the browser wait)."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()
