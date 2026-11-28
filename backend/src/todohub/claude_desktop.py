"""Start in Claude Desktop: a new chat with the prompt in its message box. Claude Desktop fills the box from
the link's ``q`` and does not send it (Claude Desktop 6.6395.1, 2026-11-19)."""

from __future__ import annotations

from urllib.parse import quote

from .start import is_app_installed, open_app

BUNDLE_ID = "com.anthropic.claudefordesktop"


def is_installed() -> bool:
    return is_app_installed(BUNDLE_ID)


def open_chat(prompt: str) -> None:
    open_app(["claude://claude.ai/new?q=" + quote(prompt, safe="")], "Claude Desktop")
