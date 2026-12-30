"""Start in Antigravity CLI: ``agy`` in the worktree, with the prompt. Start in Antigravity Desktop, the Antigravity app:
a new chat with the prompt. The app's link takes no folder (Antigravity 2.43.1, 2026-12-30)."""

from __future__ import annotations

import json
from urllib.parse import quote

from .start import app_path, open_app

BUNDLE_ID = "com.google.antigravity"


def is_installed() -> bool:
    """The app. ``agents.find_agy`` finds the CLI."""
    return bool(app_path(BUNDLE_ID))


def open_chat(prompt: str) -> None:
    open_app(["open", "antigravity://open?prompt=" + quote(prompt, safe="")], "Antigravity Desktop")


def start_command(agy: str, worktree: str, prompt: str) -> list[str]:
    """``agy`` trusts ``worktree`` for this session only. With ``=``, a prompt that starts with ``-`` stays the prompt."""
    return [agy, "--settings", json.dumps({"trustedWorkspaces": [worktree]}), f"--prompt-interactive={prompt}"]
