"""Report a problem: what a person who helps you needs, for you to read, edit and copy. It holds no task and no message.

The page removes ``names`` from it, and keys, email addresses and your home folder (report.ts).
"""

from __future__ import annotations

import platform
import subprocess
from datetime import datetime
from typing import Callable

from . import agents, claude_code, cli, stats
from .config import Settings
from .db import DB
from .linear import Linear


def _when(iso: str | None) -> str:
    return datetime.fromisoformat(iso).astimezone(stats.local_tz()).strftime("%Y-%m-%d %H:%M") if iso else "never"


def _agent_version(settings: Settings) -> str:
    name, path = (("Antigravity", agents.find_agy(settings)) if settings.agent == "antigravity"
                  else ("Claude Code", claude_code.find_claude(settings)))
    if not path:
        return f"{name}: not found"
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"{name}: no version ({type(exc).__name__})"
    return f"{name} {out.splitlines()[0] if out else 'gives no version'}"


def _source_line(o: dict) -> str:
    if o["ok"] is None:
        return f"{o['source']}: not read yet"
    if o["ok"]:
        return f"{o['source']}: OK, {_when(o['at'])}"
    times = f"{o['fail_streak']} times in a row since {_when(o['failing_since'])}" if o["fail_streak"] > 1 else _when(o["at"])
    return f"{o['source']}: failed, {times}. Last worked: {_when(o['last_ok_at'])}. {o['detail'] or 'No error text.'}"


def problem_report(settings: Settings, db: DB, connect: Callable[[], Linear]) -> dict:
    lines, _, viewer_name = cli.check(settings, connect)
    run = db.latest_run()
    last = f"Last sweep: {run['status']}, {_when(run['started_at'])}. {run['error'] or ''}".rstrip() if run else "No sweep yet."
    name = viewer_name or db.get_meta("viewer_name", "") or ""
    return {"text": "\n".join([f"macOS {platform.mac_ver()[0]}", _agent_version(settings), "", "Check", *lines, "",
                               "Sources", *map(_source_line, db.source_overview(settings.enabled_sources())), last]),
            "names": [n for n in [name, *name.split()[:1], *(db.get_meta("client_labels", []) or [])] if n]}
