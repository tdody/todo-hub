"""Start in Antigravity CLI: ``agy`` in the worktree, with the prompt. Start in Antigravity Desktop, the Antigravity app:
it opens with the prompt copied. The app's own link is not used: it sends the prompt at once, in the project the app
used last (Antigravity 2.43.1, 2026-12-30)."""

from __future__ import annotations

import json
import os
import subprocess

from .start import OPEN_SECONDS, StartError, app_path, open_app

BUNDLE_ID = "com.google.antigravity"


def is_installed() -> bool:
    """The app. ``agents.find_agy`` finds the CLI."""
    return bool(app_path(BUNDLE_ID))


def copy_and_open(prompt: str) -> None:
    """``pbcopy`` reads UTF-8 only in a UTF-8 locale, and an app that Finder starts has none."""
    try:
        subprocess.run(["pbcopy"], input=prompt.encode(), env={**os.environ, "LC_ALL": "en_US.UTF-8"}, check=True,
                       timeout=OPEN_SECONDS)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise StartError("Couldn't copy the prompt. Antigravity Desktop did not open.") from None
    open_app(["open", "-b", BUNDLE_ID], "Antigravity Desktop")


def start_command(agy: str, worktree: str, prompt: str) -> list[str]:
    """``agy`` trusts ``worktree`` for this session only. With ``=``, a prompt that starts with ``-`` stays the prompt."""
    return [agy, "--settings", json.dumps({"trustedWorkspaces": [worktree]}), f"--prompt-interactive={prompt}"]
