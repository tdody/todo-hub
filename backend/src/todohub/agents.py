"""LLM-agent registry, readiness checks, and headless runners (Claude Code and Antigravity)."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import claude_code, connectors
from .config import DEFAULT_AGY_MODEL, SOURCE_FIELDS, Settings
from .db import DB, now_iso

log = logging.getLogger("todohub.agents")

CLAUDE_MODELS = [
    {"value": "sonnet", "label": "Sonnet"},
    {"value": "opus", "label": "Opus"},
    {"value": "haiku", "label": "Haiku"},
]
FALLBACK_AGY_MODELS = [
    {"value": "gemini-4-neon-medium", "label": "Gemini Neon (Medium)"},
    {"value": "gemini-4-neon-high", "label": "Gemini Neon (High)"},
    {"value": "gemini-4-carbon-medium", "label": "Gemini Carbon (Medium)"},
    {"value": "gemini-4-hydrogen-medium", "label": "Gemini Hydrogen (Medium)"},
    {"value": "gemini-4-hydrogen-low", "label": "Gemini Hydrogen (Low)"},
    {"value": "gemini-pro-orchestrator-neon", "label": "Orchestrator (Neon)"},
    {"value": "gemini-pro-orchestrator", "label": "Orchestrator (Carbon)"},
]

AGENT_REGISTRY = (
    {
        "key": "claude",
        "name": "Claude Code",
        "short_name": "Claude",
        "summary": "claude.ai connectors · restricted mode",
        "default_model": "sonnet",
        "models": CLAUDE_MODELS,
    },
    {
        "key": "antigravity",
        "name": "Antigravity",
        "short_name": "Antigravity",
        "summary": "Native Gmail & Calendar plugins + Antigravity MCP",
        "default_model": DEFAULT_AGY_MODEL,
        "models": FALLBACK_AGY_MODELS,
    },
)

AGY_PLUGIN_SOURCES = {
    "gmail": "gmail",
    "calendar": "gcalendar",
}
AGY_MCP_SOURCES = ("slack", "grain", "hubspot")
SOURCE_LABELS = {
    "slack": "Slack",
    "gmail": "Gmail",
    "grain": "Grain",
    "calendar": "Google Calendar",
    "hubspot": "HubSpot",
}
CLAUDE_SOURCE_VIA = {
    "slack": "claude.ai connector",
    "gmail": "Gmail · claude.ai connector",
    "grain": "claude.ai connector",
    "calendar": "Google Calendar · claude.ai connector",
    "hubspot": "claude.ai connector",
    "linear": "Linear API",
    "github": "gh command",
}
AGY_SOURCE_VIA = {
    "slack": "Antigravity MCP",
    "gmail": "Gmail · Antigravity plugin (readonly)",
    "grain": "Antigravity MCP",
    "calendar": "Google Calendar · Antigravity plugin (readonly)",
    "hubspot": "Antigravity MCP",
    "linear": "Linear API",
    "github": "gh command",
}

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_MODEL_LINE_RE = re.compile(r"^([a-z0-9][a-z0-9._-]+)\s{2,}(.+)$")
_AUTH_ERR_RE = re.compile(r"login|sign[ -]?in|unauthenticated|not authenticated|credential|token", re.IGNORECASE)


def source_via(provider: str, source_key: str) -> str:
    """Display label for how ``provider`` accesses ``source_key``."""
    table = AGY_SOURCE_VIA if provider == "antigravity" else CLAUDE_SOURCE_VIA
    return table.get(source_key, CLAUDE_SOURCE_VIA.get(source_key, ""))


def _with_saved_model(models: list[dict], saved: str) -> list[dict]:
    out = list(models)
    if saved and not any(m["value"] == saved for m in out):
        out.append({"value": saved, "label": saved})
    return out


def agent_options(settings: Settings) -> list[dict]:
    """Static agent catalog for GET /api/settings (always includes each agent's saved model)."""
    saved = {"claude": settings.model, "antigravity": settings.agy_model}
    return [
        {
            "key": entry["key"],
            "name": entry["name"],
            "short_name": entry["short_name"],
            "summary": entry["summary"],
            "models": _with_saved_model(entry["models"], saved[entry["key"]]),
        }
        for entry in AGENT_REGISTRY
    ]


def _sweep_env() -> dict[str, str]:
    from .sweep import _env
    return _env()


def _resolve_agy_path(settings: Settings) -> str:
    """Expand ``~`` in ``settings.agy_path`` so ``~/.local/bin/agy`` works in ``which`` and ``subprocess``."""
    return os.path.expanduser(settings.agy_path)


def find_agy(settings: Settings) -> str | None:
    """Antigravity CLI's full path on the sweep PATH, or None if not found."""
    return shutil.which(_resolve_agy_path(settings), path=_sweep_env()["PATH"])


def parse_agy_models(stdout: str) -> list[dict]:
    """Parse ``agy models`` output into [{value, label}, ...], stripping ANSI escapes and spinner carriage returns."""
    models: list[dict] = []
    seen: set[str] = set()
    for raw_line in stdout.splitlines():
        line = _ANSI_ESCAPE_RE.sub("", raw_line).rsplit("\r", 1)[-1].strip()
        m = _MODEL_LINE_RE.match(line)
        if not m:
            continue
        model_id, label = m.group(1), m.group(2).strip()
        if model_id not in seen:
            seen.add(model_id)
            models.append({"value": model_id, "label": label})
    return models


def probe_agy_models(settings: Settings, timeout: int = 8) -> tuple[bool, list[dict], str]:
    """Run ``agy models`` and return ``(ok, models, error_detail)``.

    ``ok`` is False when ``agy`` is missing, signed out, or fails to list models.
    """
    agy = find_agy(settings)
    if not agy:
        return False, list(FALLBACK_AGY_MODELS), f"Not installed · {settings.agy_path} not found"
    try:
        proc = subprocess.run(
            [agy, "models"],
            env=_sweep_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Failed to list Antigravity models via %s: %s", agy, exc)
        return False, list(FALLBACK_AGY_MODELS), f"Couldn't check Antigravity: {exc}"
    if proc.returncode != 0:
        combined = f"{(proc.stderr or '').strip()} {(proc.stdout or '').strip()}".strip()
        log.warning("`%s models` exited with %s: %s", agy, proc.returncode, combined[:300])
        if _AUTH_ERR_RE.search(combined):
            return False, list(FALLBACK_AGY_MODELS), "Signed out · run agy login"
        detail = f"Not ready · {combined[:120]}" if combined else f"Not ready · agy exited with {proc.returncode}"
        return False, list(FALLBACK_AGY_MODELS), detail
    return True, parse_agy_models(proc.stdout) or list(FALLBACK_AGY_MODELS), ""


def list_agy_models(settings: Settings, timeout: int = 8) -> list[dict]:
    """Run ``agy models`` and parse available models, falling back to ``FALLBACK_AGY_MODELS``."""
    _ok, models, _err = probe_agy_models(settings, timeout=timeout)
    return models


def _read_json_dict(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def gemini_config_dir() -> Path:
    """Default Antigravity/Gemini configuration directory."""
    return Path.home() / ".gemini" / "config"


def configured_agy_mcp_servers(cfg_dir: Path | None = None) -> dict[str, dict]:
    """Return configured MCP servers from ``mcp_config.json``."""
    cfg = _read_json_dict((cfg_dir or gemini_config_dir()) / "mcp_config.json")
    servers = cfg.get("mcpServers")
    return servers if isinstance(servers, dict) else {}


def _is_plugin_enabled(plugin_dir: Path, plugins_cfg: dict) -> bool:
    """Whether an installed plugin is active: config.json ``enabled`` wins, else plugin.json ``disabled``."""
    entry = plugins_cfg.get(plugin_dir.name) if isinstance(plugins_cfg, dict) else None
    if isinstance(entry, dict) and isinstance(entry.get("enabled"), bool):
        return entry["enabled"]
    return not bool(_read_json_dict(plugin_dir / "plugin.json").get("disabled"))


def configured_agy_plugin_mcp_servers(cfg_dir: Path | None = None) -> list[str]:
    """Return namespaced MCP server IDs (``<plugin>_<server>``) mounted by enabled Antigravity plugins."""
    root = cfg_dir or gemini_config_dir()
    plugins_dir = root / "plugins"
    if not plugins_dir.is_dir():
        return []
    plugins_cfg = _read_json_dict(root / "config.json").get("plugins")
    if not isinstance(plugins_cfg, dict):
        plugins_cfg = {}
    servers_out: list[str] = []
    for plugin_dir in sorted(plugins_dir.iterdir()):
        if not plugin_dir.is_dir():
            continue
        if not _is_plugin_enabled(plugin_dir, plugins_cfg):
            continue
        mcp_cfg = _read_json_dict(plugin_dir / "mcp_config.json")
        servers = mcp_cfg.get("mcpServers")
        if not isinstance(servers, dict):
            continue
        for server_key in servers:
            if isinstance(server_key, str) and server_key:
                servers_out.append(f"{plugin_dir.name}_{server_key}")
    return servers_out


def match_agy_mcp_server(source: str, settings: Settings, servers: dict[str, dict]) -> str | None:
    """Find the MCP server name in ~/.gemini/config/mcp_config.json for ``source``."""
    source = source.lower()
    override = settings.agy_mcp_servers.get(source)
    if override:
        return override if override in servers else None
    for name in servers:
        if name.lower() == source:
            return name
    for name in servers:
        if source in re.split(r"[^a-z0-9]+", name.lower()):
            return name
    return None


def check_claude_status(settings: Settings) -> dict:
    """Check whether Claude Code is installed and signed in."""
    path = claude_code.find_claude(settings)
    if not path:
        return {
            "installed": False,
            "ready": False,
            "path": None,
            "detail": f"Not installed · {settings.claude_path} not found",
            "sources": {},
        }
    status = claude_code.auth_status(settings)
    signed_in = status.get("loggedIn") is True
    email = status.get("email")
    detail = (f"Signed in · {email}" if email else "Signed in") if signed_in else "Signed out · run claude /login"
    return {
        "installed": True,
        "ready": signed_in,
        "path": claude_code.tilde(path),
        "email": email,
        "org": status.get("orgName"),
        "detail": detail,
        "sources": {k: {"ready": True, "via": source_via("claude", k), "detail": None} for k in SOURCE_LABELS},
    }


def check_antigravity_status(
    settings: Settings,
    cfg_dir: Path | None = None,
    include_models: bool = True,
) -> dict:
    """Check Antigravity CLI installation, available models, plugins, and MCP servers."""
    cfg_dir = cfg_dir or gemini_config_dir()
    path = find_agy(settings)
    plugins_cfg = _read_json_dict(cfg_dir / "config.json").get("plugins") or {}
    servers = configured_agy_mcp_servers(cfg_dir)

    sources_status: dict[str, dict] = {}
    for source, plugin_name in AGY_PLUGIN_SOURCES.items():
        via = source_via("antigravity", source)
        plugin_dir = cfg_dir / "plugins" / plugin_name
        installed = plugin_dir.is_dir()
        if not installed:
            sources_status[source] = {
                "ready": False,
                "via": via,
                "detail": f"Antigravity {plugin_name} plugin is not installed. Run `agy plugin install {plugin_name}`.",
            }
        elif not _is_plugin_enabled(plugin_dir, plugins_cfg):
            sources_status[source] = {
                "ready": False,
                "via": via,
                "detail": f"Antigravity {plugin_name} plugin is disabled. Run `agy plugin enable {plugin_name}`.",
            }
        else:
            sources_status[source] = {"ready": True, "via": via, "detail": None}

    for source in AGY_MCP_SOURCES:
        label = SOURCE_LABELS[source]
        via = source_via("antigravity", source)
        server_name = match_agy_mcp_server(source, settings, servers)
        if not server_name:
            sources_status[source] = {
                "ready": False,
                "via": via,
                "server": None,
                "detail": f"No {label} MCP server in ~/.gemini/config/mcp_config.json",
            }
        elif not _is_agy_mcp_server_ready(source, server_name, settings, servers, cfg_dir):
            sources_status[source] = {
                "ready": False,
                "via": via,
                "server": server_name,
                "detail": (
                    f"Remote MCP server '{server_name}' needs read-only tools listed in "
                    f"sweep.agy_{source}_tools in config.toml."
                ),
            }
        else:
            sources_status[source] = {"ready": True, "via": via, "detail": None, "server": server_name}

    if not path:
        return {
            "installed": False,
            "ready": False,
            "path": None,
            "detail": f"Not installed · {settings.agy_path} not found",
            "models": _with_saved_model(FALLBACK_AGY_MODELS, settings.agy_model),
            "sources": sources_status,
        }

    if not include_models:
        return {
            "installed": True,
            "ready": True,
            "path": claude_code.tilde(path),
            "detail": f"Ready · {claude_code.tilde(path)}",
            "models": _with_saved_model(FALLBACK_AGY_MODELS, settings.agy_model),
            "sources": sources_status,
        }

    probe_ok, raw_models, probe_err = probe_agy_models(settings)
    models = _with_saved_model(raw_models, settings.agy_model)
    return {
        "installed": True,
        "ready": probe_ok,
        "path": claude_code.tilde(path),
        "detail": f"Ready · {claude_code.tilde(path)}" if probe_ok else probe_err,
        "models": models,
        "sources": sources_status,
    }


def check_all_statuses(settings: Settings) -> dict[str, dict]:
    """Run Claude Code and Antigravity status checks in parallel."""
    with ThreadPoolExecutor(2) as pool:
        c = pool.submit(check_claude_status, settings)
        a = pool.submit(check_antigravity_status, settings)
        return {"claude": c.result(), "antigravity": a.result()}


AGY_FAST_MODEL = "gemini-4-hydrogen-low"
AGY_PLUGIN_DIR_NAME = "todohub"
AGY_TODO_DB_SERVER = f"{AGY_PLUGIN_DIR_NAME}_todo-db"

_AGY_FLAT_GCALENDAR_MUTATIONS = [
    "command(gcalendar create)",
    "command(gcalendar delete)",
    "command(gcalendar update)",
    "command(gcalendar rsvp)",
    "command(gcalendar move)",
    "command(gcalendar quick-add)",
    "command(gcalendar recurring)",
    "command(gcalendar import-ics)",
    "command(gcalendar workloc-set)",
]

_AGY_SWEEP_DENY_BASE = [
    "write_file(*)",
    "command(gmail mutate)",
    "command(gcalendar mutate)",
    *_AGY_FLAT_GCALENDAR_MUTATIONS,
    "command(gcalendar focus-time)",
    "mcp(linear/*)",
    "mcp(linear-personal/*)",
]
_AGY_BLOCK_DENY = [
    "write_file(*)",
    "mcp(*)",
    "command(gmail)",
    "command(gcalendar mutate create)",
    "command(gcalendar mutate delete)",
    "command(gcalendar mutate update)",
    "command(gcalendar mutate rsvp)",
    "command(gcalendar mutate quick-add)",
    "command(gcalendar mutate move)",
    "command(gcalendar mutate recurring)",
    "command(gcalendar mutate import-ics)",
    "command(gcalendar mutate workloc-set)",
    *_AGY_FLAT_GCALENDAR_MUTATIONS,
]
_AGY_DRAFT_DENY = [
    "write_file(*)",
    "mcp(*)",
    "command(gcalendar)",
    "command(gmail mutate send)",
    "command(gmail mutate reply)",
    "command(gmail mutate forward)",
    "command(gmail mutate send-draft)",
    "command(gmail mutate send-with-attachment)",
    "command(gmail mutate delete-draft)",
    "command(gmail mutate trash)",
    "command(gmail mutate react)",
    "command(gmail mutate archive)",
    "command(gmail mutate batch-modify)",
    "command(gmail mutate thread-modify)",
    "command(gmail mutate update-draft)",
    "command(gmail mutate create-label)",
    "command(gmail mutate update-label)",
    "command(gmail mutate delete-label)",
    "command(gmail mutate add-label)",
    "command(gmail mutate remove-label)",
    "command(gmail mutate mark-read)",
    "command(gmail mutate mark-unread)",
    "command(gmail mutate create-reaction)",
    "command(gmail mutate delete-reaction)",
    "command(gmail mutate unreact)",
]


class AgentError(RuntimeError):
    """Raised when a one-off agent run (block, draft, name) fails."""


def _is_valid_agy_tool_name(name: object) -> bool:
    return isinstance(name, str) and bool(name) and not any(ch in "*/" or ch.isspace() for ch in name)


def _agy_source_tools_setting(settings: Settings, source: str) -> list[str]:
    raw = getattr(settings, f"agy_{source}_tools", []) or []
    return [t for t in raw if _is_valid_agy_tool_name(t)]


def _is_stdio_mcp_server(server_cfg: dict) -> bool:
    return isinstance(server_cfg, dict) and isinstance(server_cfg.get("command"), str) and bool(server_cfg["command"])


def agy_mcp_cache_dir(cfg_dir: Path | None = None) -> Path:
    """Directory where Antigravity caches discovered MCP tool schemas (~/.gemini/antigravity-cli/mcp)."""
    root = cfg_dir or gemini_config_dir()
    return root.parent / "antigravity-cli" / "mcp"


def cached_agy_mcp_tools(server_name: str, cfg_dir: Path | None = None) -> list[str]:
    """Read discovered tool names from Antigravity's local MCP schema cache (no network or subprocess)."""
    server_dir = agy_mcp_cache_dir(cfg_dir) / server_name
    if not server_dir.is_dir():
        return []
    tools: list[str] = []
    seen: set[str] = set()
    for path in sorted(server_dir.glob("*.json")):
        data = _read_json_dict(path)
        name = data.get("name") if isinstance(data.get("name"), str) else path.stem
        if _is_valid_agy_tool_name(name) and name not in seen:
            seen.add(name)
            tools.append(name)
    return tools


def _builtin_agy_read_tools(source: str, settings: Settings) -> list[str]:
    """Built-in read-only bare tool names for TodoHub's known MCP sources (Slack, Grain, HubSpot)."""
    entry = SOURCE_FIELDS.get(source)
    if not entry or not isinstance(entry[1], list):
        return []
    raw = getattr(settings, entry[0], None) or entry[1]
    tools: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        bare = item.split("__", 2)[-1] if item.startswith("mcp__") else item
        if _is_valid_agy_tool_name(bare) and bare not in seen:
            seen.add(bare)
            tools.append(bare)
    return tools


def _is_agy_mcp_server_ready(
    source: str,
    server_name: str,
    settings: Settings,
    servers: dict[str, dict],
    cfg_dir: Path | None = None,
) -> bool:
    raw_explicit = getattr(settings, f"agy_{source}_tools", []) or []
    if raw_explicit:
        return bool(_agy_source_tools_setting(settings, source))
    server_cfg = servers.get(server_name) or {}
    return (
        _is_stdio_mcp_server(server_cfg)
        or bool(cached_agy_mcp_tools(server_name, cfg_dir))
        or bool(_builtin_agy_read_tools(source, settings))
    )


def is_agy_mcp_source_ready(
    source: str,
    settings: Settings,
    cfg_dir: Path | None = None,
) -> bool:
    """Whether an Antigravity MCP source has a configured server and read-only tools available."""
    resolved_cfg_dir = cfg_dir or gemini_config_dir()
    servers = configured_agy_mcp_servers(resolved_cfg_dir)
    server_name = match_agy_mcp_server(source, settings, servers)
    return bool(server_name and _is_agy_mcp_server_ready(source, server_name, settings, servers, resolved_cfg_dir))


def introspect_stdio_mcp_tools(server_cfg: dict, timeout: float = 8.0) -> list[str]:
    """Query a local stdio MCP server's ``tools/list`` without calling any tool. Returns [] on error."""
    if not isinstance(server_cfg, dict):
        return []
    cmd = server_cfg.get("command")
    if not isinstance(cmd, str) or not cmd:
        return []
    raw_args = server_cfg.get("args")
    args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
    raw_env = server_cfg.get("env")
    extra_env = {str(k): str(v) for k, v in raw_env.items()} if isinstance(raw_env, dict) else {}
    env = {**_sweep_env(), **extra_env}
    init_req = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "todohub", "version": "1.0"},
        },
    })
    notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
    list_req = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    try:
        proc = subprocess.Popen(
            [cmd, *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            text=True,
        )
    except OSError:
        return []
    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    try:
        if proc.stdin is not None:
            proc.stdin.write(f"{init_req}\n{notif}\n{list_req}\n")
            proc.stdin.flush()
        if proc.stdout is None:
            return []
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("id") == 2 and isinstance(msg.get("result"), dict):
                tools = msg["result"].get("tools")
                if not isinstance(tools, list):
                    return []
                return [
                    t["name"]
                    for t in tools
                    if isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"]
                ]
        return []
    except (OSError, ValueError):
        return []
    finally:
        timer.cancel()
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        else:
            proc.wait()


def _classify_agy_mcp_tools(
    source: str,
    server_name: str,
    settings: Settings,
    servers: dict[str, dict],
    cfg_dir: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Return ``(allowed_rules, denied_rules)`` for an Antigravity MCP source. Never grants blind ``mcp(server/*)``."""
    server_cfg = servers.get(server_name) or {}
    discovered = cached_agy_mcp_tools(server_name, cfg_dir)
    if not discovered and _is_stdio_mcp_server(server_cfg):
        discovered = introspect_stdio_mcp_tools(server_cfg)

    raw_explicit = getattr(settings, f"agy_{source}_tools", []) or []
    if raw_explicit:
        explicit = _agy_source_tools_setting(settings, source)
        if not explicit:
            return [], []
        explicit_set = set(explicit)
        allowed = [f"mcp({server_name}/{t})" for t in explicit]
        denied = [f"mcp({server_name}/{t})" for t in discovered if t not in explicit_set]
        return allowed, denied

    builtin = _builtin_agy_read_tools(source, settings)
    if discovered:
        builtin_set = set(builtin)
        allowed, denied = [], []
        for tool in discovered:
            rule = f"mcp({server_name}/{tool})"
            if tool in builtin_set or connectors.classify(tool, server_name) == "read":
                allowed.append(rule)
            else:
                denied.append(rule)
        return allowed, denied

    return [f"mcp({server_name}/{t})" for t in builtin], []


def antigravity_permissions(
    settings: Settings,
    kind: str,
    cfg_dir: Path | None = None,
    include_source_mcps: bool = True,
) -> dict[str, list[str]]:
    """Build ``permissions`` ({allow, deny}) for ``agy --settings`` according to run ``kind``."""
    if kind == "block":
        return {
            "allow": ["command(gcalendar readonly)", "command(gcalendar mutate focus-time)"],
            "deny": list(_AGY_BLOCK_DENY),
        }
    if kind == "draft":
        return {
            "allow": ["command(gmail readonly)", "command(gmail mutate create-draft)"],
            "deny": list(_AGY_DRAFT_DENY),
        }
    if kind == "name":
        return {"allow": [], "deny": ["write_file(*)", "command(*)", "mcp(*)"]}
    if kind != "sweep":
        raise ValueError(f"Unknown Antigravity run kind: {kind!r}")

    # Sweep (or plan/note/wrapup with include_source_mcps=False): strictly read-only + todohub_todo-db.
    allow = [f"mcp({AGY_TODO_DB_SERVER}/*)"]
    deny = list(_AGY_SWEEP_DENY_BASE)
    if include_source_mcps and settings.gmail_tools:
        allow.append("command(gmail readonly)")
    else:
        deny.append("command(gmail)")
    if settings.calendar_tools:
        allow.append("command(gcalendar readonly)")
    else:
        deny.append("command(gcalendar)")

    resolved_cfg_dir = cfg_dir or gemini_config_dir()
    servers = configured_agy_mcp_servers(resolved_cfg_dir)
    enabled_servers: set[str] = set()
    if include_source_mcps:
        for source in AGY_MCP_SOURCES:
            if not getattr(settings, SOURCE_FIELDS[source][0]):
                continue
            server_name = match_agy_mcp_server(source, settings, servers)
            if not server_name:
                continue
            src_allow, src_deny = _classify_agy_mcp_tools(source, server_name, settings, servers, resolved_cfg_dir)
            if src_allow:
                enabled_servers.add(server_name)
            allow.extend(src_allow)
            deny.extend(src_deny)

    for server_name in servers:
        if server_name not in enabled_servers:
            deny.append(f"mcp({server_name}/*)")
    for ns_server in configured_agy_plugin_mcp_servers(resolved_cfg_dir):
        deny.append(f"mcp({ns_server}/*)")
    for extra in settings.extra_denied_servers:
        clean = extra.strip().removeprefix("mcp__").replace("__", "/").strip("/")
        if clean:
            deny.append(f"mcp({clean})" if "/" in clean else f"mcp({clean}/*)")

    return {"allow": list(dict.fromkeys(allow)), "deny": list(dict.fromkeys(deny))}


def _write_workspace_files(run_dir: Path, files: dict[str, str]) -> None:
    """Write ``files`` inside ``run_dir`` while rejecting absolute paths and traversal outside ``run_dir``."""
    root = run_dir.resolve()
    for rel, content in files.items():
        if not rel or Path(rel).is_absolute():
            raise ValueError(f"Invalid relative file path: {rel!r}")
        target = (run_dir / rel).resolve()
        if not target.is_relative_to(root) or target == root:
            raise ValueError(f"Path escapes workspace: {rel!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)


def _prepare_agy_workspace(
    settings: Settings,
    run_id: int,
    kind: str,
    files: dict[str, str] | None = None,
    cfg_dir: Path | None = None,
    include_source_mcps: bool = True,
) -> tuple[Path, Path]:
    """Create an isolated run dir with optional todohub MCP plugin, session-settings.json, and extra files."""
    from .sweep import mcp_config

    settings.sweep_dir.mkdir(parents=True, exist_ok=True)
    run_dir = settings.sweep_dir / f"agy-{kind}-{run_id}-{uuid.uuid4().hex[:8]}"
    run_dir.mkdir(parents=True, exist_ok=True)
    try:
        if kind == "sweep":
            plugin_dir = run_dir / ".agents" / "plugins" / AGY_PLUGIN_DIR_NAME
            plugin_dir.mkdir(parents=True, exist_ok=True)
            (plugin_dir / "plugin.json").write_text(json.dumps({"name": AGY_PLUGIN_DIR_NAME}))
            # Antigravity's stdio mcp_config.json schema uses command/args/env (no Claude "type" key).
            agy_mcp = {
                "mcpServers": {
                    name: {k: v for k, v in srv.items() if k != "type"}
                    for name, srv in mcp_config(settings, run_id).get("mcpServers", {}).items()
                }
            }
            (plugin_dir / "mcp_config.json").write_text(json.dumps(agy_mcp, indent=2))
        if files:
            _write_workspace_files(run_dir, files)
        settings_path = run_dir / "session-settings.json"
        settings_path.write_text(json.dumps(
            {"permissions": antigravity_permissions(
                settings, kind, cfg_dir=cfg_dir, include_source_mcps=include_source_mcps,
            )},
            indent=2,
        ))
        return run_dir, settings_path
    except Exception:
        shutil.rmtree(run_dir, ignore_errors=True)
        raise


def antigravity_command(
    settings: Settings,
    prompt: str,
    settings_path: Path,
    timeout_seconds: int,
    model: str | None = None,
) -> list[str]:
    """Build the headless ``agy`` CLI invocation."""
    return [
        _resolve_agy_path(settings),
        "--print", prompt,
        "--output-format", "json",
        "--no-server",
        "--sandbox",
        "--disable-slash-commands",
        "--model", model or settings.agy_model,
        "--print-timeout", f"{timeout_seconds}s",
        "--settings", str(settings_path),
    ]


def _agy_env() -> dict[str, str]:
    """Subprocess environment for headless Antigravity with outbound Gmail mutations blocked."""
    env = _sweep_env()
    env["AGY_UNATTENDED"] = "1"
    return env


def parse_agy_json(stdout: str, returncode: int, stderr: str) -> tuple[dict, str | None]:
    """Parse ``agy --output-format json`` stdout into a normalized result dict and optional error string."""
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return {}, f"Antigravity exited {returncode} without JSON output: {stderr.strip()[:500]}"
    if not isinstance(payload, dict):
        return {}, f"Antigravity returned unexpected JSON: {stdout[:300]}"
    text = str(payload.get("response") or payload.get("result") or "")
    status_val = str(payload.get("status") or "")
    is_ok = (
        returncode == 0
        and status_val.upper() in ("SUCCESS", "OK", "")
        and not payload.get("is_error")
        and not payload.get("error")
    )
    normalized = {
        "result": text,
        "num_turns": payload.get("num_turns"),
        "total_cost_usd": payload.get("total_cost_usd"),
        "status": status_val,
        "conversation_id": payload.get("conversation_id"),
        "usage": payload.get("usage"),
    }
    if not is_ok:
        detail = payload.get("error") or text or stderr.strip()
        return normalized, f"Antigravity ended with {status_val or f'exit {returncode}'}: {str(detail)[:500]}"
    return normalized, None


def invoke_antigravity(
    settings: Settings,
    run_id: int,
    prompt: str,
    log_path: Path,
    header: str,
    *,
    include_source_mcps: bool = True,
) -> dict:
    """Run headless Antigravity once for a sweep/plan/note/wrapup/capture. Never raises."""
    out: dict = {"status": "error", "cost": None, "turns": None, "error": None, "result": {}, "connector_failure": None}
    timeout_s = settings.timeout_minutes * 60
    run_dir: Path | None = None
    try:
        run_dir, settings_path = _prepare_agy_workspace(
            settings, run_id, "sweep", include_source_mcps=include_source_mcps,
        )
        cmd = antigravity_command(settings, prompt, settings_path, timeout_s)
        proc = subprocess.run(cmd, cwd=run_dir, env=_agy_env(), capture_output=True, text=True, timeout=timeout_s + 30)
        log_path.write_text(
            f"$ agy --print <prompt> ({header})\n\n"
            f"--- prompt ---\n{prompt}\n\n--- stdout ---\n{proc.stdout}\n\n--- stderr ---\n{proc.stderr}\n"
        )
        normalized, err = parse_agy_json(proc.stdout, proc.returncode, proc.stderr)
        out["result"] = normalized
        out["turns"] = normalized.get("num_turns")
        out["cost"] = normalized.get("total_cost_usd")
        if err is None:
            out["status"] = "ok"
        else:
            out["error"] = err
    except FileNotFoundError:
        out["error"] = f"Can't find Antigravity at {settings.agy_path!r}. Install agy or set sweep.agy_path in config.toml."
    except subprocess.TimeoutExpired:
        out["error"] = f"Timed out after {settings.timeout_minutes} minutes."
    except (OSError, subprocess.SubprocessError) as exc:
        out["error"] = f"Antigravity failed: {exc}"
    finally:
        if run_dir is not None:
            shutil.rmtree(run_dir, ignore_errors=True)
    return out


def invoke_sweep(
    settings: Settings,
    run_id: int,
    prompt: str,
    log_path: Path,
    header: str,
    *,
    include_source_mcps: bool = True,
) -> dict:
    """Run a sweep/plan/note/wrapup/capture with the configured agent."""
    if settings.agent == "antigravity":
        return invoke_antigravity(
            settings, run_id, prompt, log_path, header, include_source_mcps=include_source_mcps,
        )
    from .sweep import _invoke_claude
    return _invoke_claude(settings, run_id, prompt, log_path, header)


def run_one_off(
    settings: Settings,
    kind: str,
    prompt: str,
    timeout: int,
    trigger: str,
    *,
    claude_allowed: list[str] | None = None,
    claude_max_turns: int = 3,
    claude_cmd: list[str] | None = None,
    files: dict[str, str] | None = None,
) -> dict:
    """Run a targeted helper (block, draft, name) using the configured agent. Raises AgentError on failure."""
    if settings.agent != "antigravity":
        from .sweep import ClaudeCodeError, one_off_command, run_claude_code

        cmd = claude_cmd if claude_cmd is not None else one_off_command(
            settings, prompt, claude_allowed or [], claude_max_turns,
        )
        try:
            return run_claude_code(settings, cmd, timeout, trigger)
        except ClaudeCodeError as exc:
            raise AgentError(str(exc)) from None

    db = DB(settings.db_path)
    run_id = db.start_run(trigger, now_iso())
    run_dir: Path | None = None
    normalized: dict = {}
    ok = False
    error: str | None = None
    try:
        try:
            run_dir, settings_path = _prepare_agy_workspace(settings, run_id, kind, files=files)
        except (OSError, ValueError) as exc:
            raise AgentError(f"Failed to prepare Antigravity workspace: {exc}") from None
        model = AGY_FAST_MODEL if kind == "name" else settings.agy_model
        cmd = antigravity_command(settings, prompt, settings_path, timeout, model=model)
        try:
            proc = subprocess.run(cmd, cwd=run_dir, env=_agy_env(), capture_output=True, text=True, timeout=timeout + 15)
        except FileNotFoundError:
            raise AgentError(f"Can't find Antigravity at {settings.agy_path!r}.") from None
        except subprocess.TimeoutExpired:
            raise AgentError(f"Antigravity did not finish in {timeout} s.") from None
        except (OSError, subprocess.SubprocessError) as exc:
            raise AgentError(f"Antigravity failed: {exc}") from None
        normalized, err = parse_agy_json(proc.stdout, proc.returncode, proc.stderr)
        if err is not None:
            raise AgentError(err)
        ok = True
        return normalized
    except Exception as exc:
        error = str(exc)
        raise
    finally:
        if run_dir is not None:
            shutil.rmtree(run_dir, ignore_errors=True)
        db.finish_run(
            run_id,
            "ok" if ok else "error",
            cost_usd=normalized.get("total_cost_usd"),
            num_turns=normalized.get("num_turns"),
            error=error if not ok else None,
        )


def skip_missing_sources(
    settings: Settings,
    db: DB,
    run_id: int,
    cfg_dir: Path | None = None,
) -> tuple[Settings, dict[str, str]]:
    """Report enabled sources the active agent can't read as failed and turn them off for this run."""
    if settings.agent != "antigravity":
        return connectors.skip_missing(settings, db, run_id)
    st = check_antigravity_status(settings, cfg_dir=cfg_dir, include_models=False)
    missing: dict[str, str] = {}
    for source in (*AGY_PLUGIN_SOURCES, *AGY_MCP_SOURCES):
        if not getattr(settings, SOURCE_FIELDS[source][0]):
            continue
        info = st["sources"].get(source) or {}
        if not info.get("ready"):
            detail = info.get("detail") or f"{SOURCE_LABELS[source]} is not ready in Antigravity."
            missing[source] = detail
            db.report_source_status(run_id, source, False, detail, None)
    return settings.without(*missing), missing
