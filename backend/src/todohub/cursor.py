"""Start in Cursor: the worktree opens in the Cursor editor, and the app copies the prompt for you to paste.
Cursor's prompt link opens in its Agents window, in the repo that window has, not in the worktree (Cursor 3.32.10,
2026-11-28)."""

from __future__ import annotations

from .start import is_app_installed, open_app

BUNDLE_ID = "com.todesktop.230313mzl4w4u92"


def is_installed() -> bool:
    return is_app_installed(BUNDLE_ID)


def open_worktree(path: str) -> None:
    """By bundle ID, not with the ``cursor`` command: that command is a separate install."""
    open_app(["-b", BUNDLE_ID, path], "Cursor")
