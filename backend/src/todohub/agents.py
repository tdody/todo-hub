"""LLM-agent registry, readiness checks, and headless runners (Claude Code and Antigravity)."""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import claude_code
from .config import DEFAULT_AGY_MODEL, Settings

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


def find_agy(settings: Settings) -> str | None:
    """Antigravity CLI's full path on the sweep PATH, or None if not found."""
    return shutil.which(settings.agy_path, path=_sweep_env()["PATH"])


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


def list_agy_models(settings: Settings, timeout: int = 8) -> list[dict]:
    """Run ``agy models`` and parse available models, falling back to ``FALLBACK_AGY_MODELS``."""
    agy = find_agy(settings)
    if not agy:
        return list(FALLBACK_AGY_MODELS)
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
        return list(FALLBACK_AGY_MODELS)
    if proc.returncode != 0:
        log.warning("`%s models` exited with %s: %s", agy, proc.returncode, (proc.stderr or "").strip())
        return list(FALLBACK_AGY_MODELS)
    return parse_agy_models(proc.stdout) or list(FALLBACK_AGY_MODELS)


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


def check_antigravity_status(settings: Settings, cfg_dir: Path | None = None) -> dict:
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
        entry = plugins_cfg.get(plugin_name) if isinstance(plugins_cfg, dict) else None
        disabled = isinstance(entry, dict) and entry.get("enabled") is False
        if not installed:
            sources_status[source] = {
                "ready": False,
                "via": via,
                "detail": f"Antigravity {plugin_name} plugin is not installed. Run `agy plugin install {plugin_name}`.",
            }
        elif disabled:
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
        if server_name:
            sources_status[source] = {"ready": True, "via": via, "detail": None, "server": server_name}
        else:
            sources_status[source] = {
                "ready": False,
                "via": via,
                "server": None,
                "detail": f"No {label} MCP server in ~/.gemini/config/mcp_config.json",
            }

    if not path:
        return {
            "installed": False,
            "ready": False,
            "path": None,
            "detail": f"Not installed · {settings.agy_path} not found",
            "models": _with_saved_model(FALLBACK_AGY_MODELS, settings.agy_model),
            "sources": sources_status,
        }

    models = _with_saved_model(list_agy_models(settings), settings.agy_model)
    return {
        "installed": True,
        "ready": True,
        "path": claude_code.tilde(path),
        "detail": f"Ready · {claude_code.tilde(path)}",
        "models": models,
        "sources": sources_status,
    }


def check_all_statuses(settings: Settings) -> dict[str, dict]:
    """Run Claude Code and Antigravity status checks in parallel."""
    with ThreadPoolExecutor(2) as pool:
        c = pool.submit(check_claude_status, settings)
        a = pool.submit(check_antigravity_status, settings)
        return {"claude": c.result(), "antigravity": a.result()}
