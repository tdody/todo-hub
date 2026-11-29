"""Start in Cursor: the worktree opens in Cursor's Agent window, with the prompt in a new chat. The prompt link has no
folder: it fills a chat in the repo that the Agent window has, so the folder opens first. Cursor asks you to confirm
the prompt (Cursor 3.32.10, 2026-11-28)."""

from __future__ import annotations

from urllib.parse import quote

from .start import app_path, open_app

BUNDLE_ID = "com.todesktop.230313mzl4w4u92"


def is_installed() -> bool:
    return bool(app_path(BUNDLE_ID))


def open_worktree(path: str, prompt: str) -> None:
    """With the ``cursor`` command inside the app: the one on PATH is a separate install. ``--glass`` opens the Agent
    window, not an editor window. That command leaves a running Cursor behind other apps, so ``open`` brings it to
    the front."""
    open_app([app_path(BUNDLE_ID) + "/Contents/Resources/app/bin/cursor", "--glass", path], "Cursor")
    open_app(["open", "-b", BUNDLE_ID], "Cursor")
    open_app(["open", "cursor://anysphere.cursor-deeplink/prompt?text=" + quote(prompt, safe="")], "Cursor")
