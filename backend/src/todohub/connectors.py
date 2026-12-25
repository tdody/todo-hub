"""Which claude.ai connectors Claude Code can see, and which of their tools only read.

Claude Code announces its MCP servers and every tool it has in an "init" message when a headless
run starts, before the model is called. ``discover`` starts a run exactly as a sweep does (same
folder, restricted mode, the todo-db MCP config, the same allowed tools), reads that message and
stops the run, so nothing is asked of the model and no tool is called. (Restricted mode loads no
MCP servers at all without an --mcp-config, so a plainer start sees no connectors.) The one
difference from a sweep: no --disallowedTools, so write tools show up and can be labelled; a
server with no tools here can't be used by a sweep either. ``classify`` sorts each tool by name:

- read:    the name starts with a reading verb (get, list, search, fetch, read, ...) and has no
           writing word in it. Pre-ticked when a source is set up.
- write:   it starts with, or contains, a word that changes or sends something (create, update,
           delete, send, share, ...). Can never be allowed for a sweep.
- unclear: neither. Shown unticked with a warning; you decide.

Connectors don't label their tools as reading or writing, so this is a judgment from names,
deliberately cautious: a read tool with an odd name is left unclear rather than allowed.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

from . import outage
from .config import SOURCE_FIELDS, Settings

log = logging.getLogger("todohub.connectors")

CONNECTOR_PREFIX = "mcp__claude_ai_"
# Connectors TodoHub already reads as built-in sources (see config.py's tool lists).
BUILTIN = {"Slack": "slack", "Gmail": "gmail", "Grain": "grain", "Google_Calendar": "calendar", "HubSpot": "hubspot"}
# Each of those sources' connector as /mcp names it: "calendar" -> "Google Calendar".
CONNECTOR_NAMES = {source: server.replace("_", " ") for server, source in BUILTIN.items()}

# Verbs a tool name may start with to count as reading.
READ_VERBS = {
    "get", "list", "search", "fetch", "read", "find", "query", "describe", "lookup", "look", "show",
    "view", "count", "download", "retrieve", "inspect", "preview", "whoami", "my", "me",
}
# Words that change or send something: a name starting with one is "write", and a name holding
# one anywhere is never "read".
WRITE_WORDS = {
    "create", "update", "delete", "remove", "send", "post", "reply", "forward", "write", "upload", "trash",
    "untrash", "share", "unshare", "invite", "cancel", "publish", "merge", "submit", "approve", "execute",
    "run", "modify", "insert", "patch", "put", "edit", "set", "save", "add", "move", "archive", "unarchive",
    "mark", "unmark", "label", "unlabel", "assign", "unassign", "close", "complete", "restore", "enable",
    "disable", "start", "stop", "rename", "copy", "duplicate", "transfer", "grant", "revoke", "pin", "unpin",
    "react", "star", "subscribe", "unsubscribe", "join", "leave", "book", "accept", "decline", "respond",
    "schedule", "draft", "comment", "import", "apply", "rotate", "force", "retire", "sync", "trigger",
    "deploy", "clear", "reset", "toggle", "change", "convert", "mutate", "batch", "manage", "connect",
    "disconnect", "authorize", "login", "logout", "pay", "refund", "order", "purchase", "register", "kick",
    "ban", "mute", "unmute", "resolve", "dismiss", "snooze", "unsnooze", "upsert", "replace", "append",
}


def words(tool: str, server: str = "") -> list[str]:
    """``slack_search_public`` -> ["search", "public"] (the server's own name dropped);
    ``getMeetingSummary`` -> ["get", "meeting", "summary"]."""
    parts = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", tool).lower()
    out = [w for w in re.split(r"[^a-z0-9]+", parts) if w]
    lead = {p.lower() for p in re.split(r"[^A-Za-z0-9]+", server) if p}
    while out[1:] and out[0] in lead:
        out = out[1:]
    return out


def classify(tool: str, server: str = "") -> str:
    w = words(tool, server)
    if not w:
        return "unclear"
    if len(w) > 1 and w[0] not in READ_VERBS | WRITE_WORDS and w[1] in READ_VERBS | WRITE_WORDS:
        w = w[1:]          # a product name first: outlook_search_email, teams_send_message
    if w[0] in WRITE_WORDS:
        return "write"
    if w[0] in READ_VERBS:
        return "unclear" if any(x in WRITE_WORDS for x in w[1:]) else "read"
    return "write" if any(x in WRITE_WORDS for x in w) else "unclear"


def split_tool(full: str) -> tuple[str, str] | None:
    """``mcp__claude_ai_Zoom__list_meetings`` -> ("Zoom", "list_meetings"); None for other tools."""
    if not full.startswith(CONNECTOR_PREFIX) or "__" not in full[len(CONNECTOR_PREFIX):]:
        return None
    server, tool = full[len(CONNECTOR_PREFIX):].split("__", 1)
    return server, tool


def from_init(event: dict, denied: list[str] | None = None) -> list[dict]:
    """The claude.ai connectors in an init message, each with its tools sorted and classified."""
    denied = denied or []
    servers: dict[str, dict] = {}
    for s in event.get("mcp_servers") or []:
        name = str(s.get("name", ""))
        # Claude Code names them "claude.ai Zoom"; tool names use claude_ai_Zoom.
        if name.startswith("claude.ai "):
            key = re.sub(r"[^A-Za-z0-9]+", "_", name[len("claude.ai "):]).strip("_")
            servers[key] = {"server": key, "name": name[len("claude.ai "):], "status": s.get("status"), "tools": []}
    for full in event.get("tools") or []:
        hit = split_tool(str(full))
        if not hit:
            continue
        server, tool = hit
        entry = servers.setdefault(server, {"server": server, "name": server.replace("_", " "), "status": None, "tools": []})
        entry["tools"].append({"name": tool, "full": full, "kind": classify(tool, server)})
    out = []
    for key, entry in sorted(servers.items(), key=lambda kv: kv[1]["name"].lower()):
        order = {"read": 0, "unclear": 1, "write": 2}
        entry["tools"].sort(key=lambda t: (order[t["kind"]], t["name"]))
        entry["builtin"] = BUILTIN.get(key)
        entry["denied"] = any(f"{CONNECTOR_PREFIX}{key}" == d or f"{CONNECTOR_PREFIX}{key}".startswith(d + "__")
                              for d in denied)
        out.append(entry)
    return out


class DiscoveryError(RuntimeError):
    pass


def init_only(cmd: list[str]) -> list[str]:
    """``cmd`` as a start-up check: streaming (for the init message), with a cheap model and a
    placeholder prompt. ``init_event`` stops it at the init message, so the prompt is never answered."""
    cmd = list(cmd)
    i = cmd.index("--output-format")
    cmd[i:i + 2] = ["--output-format", "stream-json", "--verbose"]
    cmd[cmd.index("--model") + 1] = "haiku"
    cmd[cmd.index("-p") + 1] = "Reply with OK."
    return cmd


def sweep_check_command(settings: Settings) -> list[str]:
    """A sweep's own command, stopped at its init message: it loads exactly the tools a sweep gets."""
    from .sweep import claude_command, mcp_config
    return init_only(claude_command(settings, "Reply with OK.", json.dumps(mcp_config(settings, 0))))


def discovery_command(settings: Settings) -> list[str]:
    """A sweep's start-up check without the deny list, so that write tools show too."""
    cmd = sweep_check_command(settings)
    i = cmd.index("--disallowedTools")
    del cmd[i:i + 2]
    return cmd


def init_event(settings: Settings, timeout: float = 90,
               popen: Callable[..., subprocess.Popen] = subprocess.Popen, cmd: list[str] = ()) -> dict:
    """Start a run, return its init message, and stop the run."""
    from .sweep import _env
    settings.sweep_dir.mkdir(parents=True, exist_ok=True)
    try:
        proc = popen(cmd, cwd=settings.sweep_dir, env=_env(), text=True,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise DiscoveryError(f"Can't find Claude Code at {settings.claude_path!r}.")
    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    try:
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "system" and event.get("subtype") == "init":
                return event
        err = (proc.stderr.read() if proc.stderr else "") or ""
        raise DiscoveryError(f"Claude Code ended without listing its tools. {err.strip()[:300]}".strip())
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
        proc.wait()


def discover(settings: Settings, report: dict | None = None, **kw) -> list[dict]:
    """The connectors a sweep can see and their tools. ``report`` gets the raw start-up summary,
    for `todohub connectors --debug`."""
    from .sweep import denied_servers
    event = init_event(settings, cmd=discovery_command(settings), **kw)
    if report is not None:
        report.update(summarize(event))
    return from_init(event, denied_servers(settings))


def summarize(event: dict) -> dict:
    """An init message in short: each MCP server's status and how many tools each server has."""
    prefixes: dict[str, int] = {}
    for t in event.get("tools") or []:
        key = "__".join(str(t).split("__")[:2]) if str(t).startswith("mcp__") else "(built-in)"
        prefixes[key] = prefixes.get(key, 0) + 1
    return {"servers": [(s.get("name"), s.get("status")) for s in event.get("mcp_servers") or []], "tools": prefixes}


def probe_commands(settings: Settings) -> list[tuple[str, list[str]]]:
    """Ways to start Claude Code, to see which one loads the claude.ai connectors. Each run is
    stopped at its init message, before the model answers."""
    from .sweep import hardening_flags
    sweep = sweep_check_command(settings)
    bare = [settings.claude_path, "-p", "Reply with OK.", *hardening_flags(settings),
            "--output-format", "stream-json", "--verbose", "--model", "haiku", "--max-turns", "1"]
    return [("restricted, no MCP config", bare),
            ("exactly like a sweep", sweep),
            ("discovery (a sweep without the deny list)", discovery_command(settings)),
            ("not restricted", [a for a in bare if a != "--restricted"])]


def probe(settings: Settings, **kw) -> list[tuple[str, dict | str]]:
    out: list[tuple[str, dict | str]] = []
    for label, cmd in probe_commands(settings):
        try:
            out.append((label, summarize(init_event(settings, cmd=cmd, **kw))))
        except DiscoveryError as exc:
            out.append((label, str(exc)))
    return out


def connector_states(settings: Settings, timeout: float = 30) -> dict[str, str]:
    """How Claude Code sees the connector of each claude.ai source, on or off: "ok", "no_tools" (loaded, with none
    of the tools TodoHub may use), "not_loaded", or Claude Code's own status when it didn't connect ("needs-auth").
    A start-up check (a few seconds, no model call) lists the tools. Raises DiscoveryError when the check fails or
    Anthropic's connector service didn't respond."""
    with tempfile.TemporaryDirectory() as tmp:
        debug = Path(tmp) / "claudeai.log"
        event = init_event(settings, timeout=timeout, cmd=[
            *sweep_check_command(settings), "--debug=claudeai-mcp", "--debug-file", str(debug)])
        lines = debug.read_text(errors="replace").splitlines() if debug.exists() else []
    failure = outage.connector_failure(lines)
    if failure is not None:
        raise DiscoveryError(f"Anthropic's connector service didn't respond{f' ({failure})' if failure else ''}.")
    loaded = set(event.get("tools") or [])
    servers = {s.get("name"): s.get("status") for s in event.get("mcp_servers") or []}
    out = {}
    for server, source in BUILTIN.items():
        field, default = SOURCE_FIELDS[source]
        status = servers.get(f"claude.ai {CONNECTOR_NAMES[source]}")
        if loaded & set(getattr(settings, field) or default):
            out[source] = "ok"
        elif any(t.startswith(f"{CONNECTOR_PREFIX}{server}__") for t in loaded):
            out[source] = "no_tools"
        else:
            out[source] = "not_loaded" if status in (None, "connected") else status
    return out


def missing(settings: Settings, timeout: float = 30) -> dict[str, str]:
    """The sweep's claude.ai sources that Claude Code can't read, each with what to do. Without it, such a source gets
    no tools, and shows only "Not reported by the sweep." Empty when no claude.ai source is on, or when the check
    fails: the sweep then reads every source (and reports an outage itself), and the failure goes to the log only."""
    wanted = [source for source in BUILTIN.values() if getattr(settings, SOURCE_FIELDS[source][0])]
    if not wanted:
        return {}
    try:
        states = connector_states(settings, timeout)
    except DiscoveryError as exc:
        log.warning("The connector check failed, so the sweep reads every source: %s", exc)
        return {}
    out = {}
    for source in wanted:
        name, state = CONNECTOR_NAMES[source], states[source]
        if state == "no_tools":
            out[source] = (f"The {name} connector is connected, but none of the tools TodoHub may use are among its "
                           "tools, so it wasn't read. Its tool names may have changed: update TodoHub, or set "
                           f"`{SOURCE_FIELDS[source][0]}` in config.toml.")
        elif state == "not_loaded":
            out[source] = (f"Claude Code didn't load the claude.ai {name} connector, so it wasn't read. In Terminal, "
                           f"run `claude`, then `/mcp`, and check that {name} is connected. If it isn't listed, run "
                           f"`/logout` and `/login` with the claude.ai account where {name} is connected, "
                           "or turn this source off.")
        elif state != "ok":
            out[source] = (f"The claude.ai {name} connector didn't connect ({state}), so it wasn't read. Reconnect "
                           f"{name} in claude.ai → Settings → Connectors, or turn this source off.")
    return out


def skip_missing(settings: Settings, db, run_id: int) -> tuple[Settings, dict[str, str]]:
    """Report each source that Claude Code can't read (``missing``) as failed, with what to do, and turn it off
    for this run."""
    found = missing(settings)
    for source, detail in found.items():
        db.report_source_status(run_id, source, False, detail, None)
    return settings.without(*found), found
