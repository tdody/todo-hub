# Sweep Agent Picker & Antigravity Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let TodoHub users choose between **Claude Code** and **Antigravity (`agy`)** in a new **Sweep agent** Settings UI, routing all background LLM runs (sweeps, morning plan, midday note, wrap-up, capture, Block time, Save as Gmail draft, and session naming) through the selected agent with strict read-only hardening.

**Architecture:** Introduce a focused `backend/src/todohub/agents.py` module that owns the agent registry, CLI discovery/status checks, dynamic `agy models` parsing, isolated per-run workspace plugin mounting (`.agents/plugins/todohub/mcp_config.json` → `todohub_todo-db`), read-only permission generation (`--sandbox`, `--settings`, `AGY_UNATTENDED=1`), and unified dispatch for `sweep.py`, `calendar_block.py`, `gmail_draft.py`, and `start.py`. Expose fast settings via `GET /api/settings`, lazy cached status/models via `GET /api/settings/agent/status`, and updates via `PUT /api/settings/agent`, paired with a new Morning Desk **Sweep agent** radio-card section in `app/src/settings.ts`.

**Tech Stack:** Python 3.11+ (FastAPI, Pydantic, pytest, uv), TypeScript + Vite (vanilla DOM via `h()` helper, Tauri desktop shell, `node --test`).

---

## File Map

| File | Responsibility |
|---|---|
| `backend/src/todohub/config.py` | Add `agent`, `agy_path`, `agy_model`, `agy_mcp_servers`, `agy_*_tools`, `prompt_agents` to `Settings`, `DEFAULT_CONFIG`, `load_settings`, and `apply_overrides`. |
| `backend/src/todohub/agents.py` *(new)* | Agent registry, `find_agy`, `list_agy_models`, readiness checks (`check_claude_status`, `check_antigravity_status`, `check_all_statuses`), MCP tool introspection, Antigravity permission & command builders, output parser, `invoke_sweep`, `run_one_off`, `skip_missing_sources`. |
| `backend/src/todohub/sweep.py` | Add `AGY_SOURCE_PROMPTS`, `default_source_prompt`, Antigravity `agenda_step`/`client_rule`, route `_invoke_claude` and `connectors.skip_missing` through `agents.py`, agent-neutral error messages. |
| `backend/src/todohub/sweep_prompt.md` | Template `$sent_email_examples` so Gmail reply-style lookup uses `gmail readonly read` under Antigravity and `search_threads`/`get_message` under Claude Code. |
| `backend/src/todohub/capture_prompt.md` | Template `$capture_read_hint` so Antigravity reads pasted Gmail links with `gmail readonly`. |
| `backend/src/todohub/calendar_block.py` | Add Antigravity `gcalendar mutate focus-time` prompt and dispatch through `agents.run_one_off`. |
| `backend/src/todohub/gmail_draft.py` | Add Antigravity `gmail mutate create-draft --body-file ./draft-body.txt` prompt, pass `files={"draft-body.txt": text}` to `agents.run_one_off`, accept Gmail URL or draft ID. |
| `backend/src/todohub/start.py` | Dispatch `claude_name` through `agents.run_one_off(settings, "name", ...)`. |
| `backend/src/todohub/cli.py` | Update `cmd_check` to check the active sweep agent (`claude` or `agy`). |
| `backend/src/todohub/api.py` | Add `PUT /api/settings/agent`, `GET /api/settings/agent/status` (cached 60s), `agent` payload on `GET /api/settings`, `agent_short_name` on `GET /api/meta`, `prompt_agents` on `PUT /api/settings/source-prompts/{key}`, and `antigravity` + `agent` on `GET /api/setup`. |
| `app/src/api.ts` | Add TypeScript interfaces for `AgentSettings`, `AgentStatusResponse`, `api.agentStatus`, `api.setAgent`; extend `AppSettings`, `Meta`, `SourcePrompt`, `SetupState`. |
| `app/src/settings.ts` | Add **Sweep agent** card above **Sources**, lazy status fetch + **Recheck**, model selector, source readiness banner, dynamic Sources `via`/warning/disabled `Check now`, Schedule USD note, agent-aware copy. |
| `app/src/styles.css` | Morning Desk styles for `.set-agents`, `.set-agent`, `.set-agent-mark`, `.set-radio`, `.set-dot`, `.set-agent-bar` (Light, Dark, Daylight, narrow container). |
| `app/src/setup.ts` | Make the required agent step support Claude Code or Antigravity (with inline toggle when choosing). |
| `app/src/main.ts` & `app/src/insights.ts` | Replace hardcoded `"Claude"` background-run status/recommendation strings with active `agent_short_name`. |
| `backend/tests/test_agents.py` *(new)* | Unit tests for `agents.py`, `calendar_block.py`, `gmail_draft.py`, and `start.py` Antigravity paths. |
| `backend/tests/test_settings.py`, `test_sweep.py`, `test_setup.py`, `test_cli.py` | Tests for config overrides, settings/agent API endpoints, Antigravity sweep prompts, setup state, and `todohub check`. |

---

### Task 1: Configuration & Overrides for Sweep Agent

**Files:**
- Modify: `backend/src/todohub/config.py`
- Test: `backend/tests/test_settings.py`

- [ ] **Step 1: Write the failing tests in `backend/tests/test_settings.py`**

Append these tests to `backend/tests/test_settings.py`:

```python
def test_agent_defaults_and_config_toml(tmp_home):
    s = load_settings()
    assert s.agent == "claude"
    assert s.agy_path == "agy"
    assert s.agy_model == "gemini-4-neon-medium"
    assert s.active_model == "sonnet"
    assert s.agent_short_name == "Claude"

    (tmp_home / "config.toml").write_text(
        '[sweep]\n'
        'agent = "antigravity"\n'
        'agy_path = "/opt/bin/agy"\n'
        'agy_model = "gemini-4-carbon-high"\n'
        'agy_mcp_servers = { slack = "work-slack" }\n'
        'agy_slack_tools = ["search_messages"]\n'
    )
    s = load_settings()
    assert s.agent == "antigravity"
    assert s.agy_path == "/opt/bin/agy"
    assert s.agy_model == "gemini-4-carbon-high"
    assert s.agy_mcp_servers == {"slack": "work-slack"}
    assert s.agy_slack_tools == ["search_messages"]
    assert s.active_model == "gemini-4-carbon-high"
    assert s.agent_short_name == "Antigravity"


def test_agent_overrides_preserve_each_agents_model(tmp_home):
    tmp_home.mkdir(parents=True, exist_ok=True)
    config.write_overrides({
        "agent": {
            "provider": "antigravity",
            "models": {"claude": "opus", "antigravity": "gemini-4-neon-high"},
        },
        "prompt_agents": {"gmail": "claude"},
    })
    s = load_settings()
    assert s.agent == "antigravity"
    assert s.model == "opus"
    assert s.agy_model == "gemini-4-neon-high"
    assert s.active_model == "gemini-4-neon-high"
    assert s.prompt_agents == {"gmail": "claude"}

    # Invalid provider is ignored and falls back to default
    config.write_overrides({"agent": {"provider": "unknown-agent", "models": {"claude": ""}}})
    s2 = load_settings()
    assert s2.agent == "claude"
    assert s2.model == "sonnet"
```

- [ ] **Step 2: Run the new tests to confirm they fail**

Run: `cd backend && .venv/bin/pytest tests/test_settings.py -k "agent_" -v`
Expected: FAIL with `AttributeError: 'Settings' object has no attribute 'agent'`

- [ ] **Step 3: Implement the config fields and override logic in `backend/src/todohub/config.py`**

1. Near the top of `backend/src/todohub/config.py`, add constants:
```python
VALID_AGENTS = ("claude", "antigravity")
DEFAULT_AGY_MODEL = "gemini-4-neon-medium"
```
2. Update `DEFAULT_CONFIG` under `[sweep]` to document `agent`, `agy_path`, and `agy_model`:
```toml
[sweep]
agent = "claude"           # "claude" or "antigravity"
claude_path = "claude"     # full path if launchd can't find it, e.g. "/Users/you/.local/bin/claude"
model = "sonnet"
agy_path = "agy"           # full path if launchd can't find it, e.g. "/Users/you/.local/bin/agy"
agy_model = "gemini-4-neon-medium"
```
3. Add fields to `Settings` dataclass:
```python
    agent: str = "claude"
    claude_path: str = "claude"
    model: str = "sonnet"
    agy_path: str = "agy"
    agy_model: str = DEFAULT_AGY_MODEL
    agy_mcp_servers: dict[str, str] = field(default_factory=dict)
    agy_slack_tools: list[str] = field(default_factory=list)
    agy_grain_tools: list[str] = field(default_factory=list)
    agy_hubspot_tools: list[str] = field(default_factory=list)
    prompt_agents: dict[str, str] = field(default_factory=dict)
```
4. Add properties on `Settings`:
```python
    @property
    def active_model(self) -> str:
        return self.agy_model if self.agent == "antigravity" else self.model

    @property
    def agent_short_name(self) -> str:
        return "Antigravity" if self.agent == "antigravity" else "Claude"
```
5. In `load_settings()`, load the new `[sweep]` keys:
```python
    agent = str(sweep.get("agent", s.agent)).strip().lower()
    if agent in VALID_AGENTS:
        s.agent = agent
    s.agy_path = str(sweep.get("agy_path", s.agy_path))
    s.agy_model = str(sweep.get("agy_model", s.agy_model)).strip() or DEFAULT_AGY_MODEL
    raw_servers = sweep.get("agy_mcp_servers")
    if isinstance(raw_servers, dict):
        s.agy_mcp_servers = {str(k): str(v) for k, v in raw_servers.items() if isinstance(k, str) and isinstance(v, str) and v.strip()}
    for field_name in ("agy_slack_tools", "agy_grain_tools", "agy_hubspot_tools"):
        if isinstance(sweep.get(field_name), list):
            setattr(s, field_name, [str(t) for t in sweep[field_name] if isinstance(t, str) and t.strip()])
```
6. In `apply_overrides(s, data)`, apply `"agent"` and `"prompt_agents"`:
```python
    agent_ov = data.get("agent")
    if isinstance(agent_ov, dict):
        prov = agent_ov.get("provider")
        if prov in VALID_AGENTS:
            s.agent = prov
        models = agent_ov.get("models")
        if isinstance(models, dict):
            cm = models.get("claude")
            if isinstance(cm, str) and cm.strip():
                s.model = cm.strip()
            am = models.get("antigravity")
            if isinstance(am, str) and am.strip():
                s.agy_model = am.strip()
    pa = data.get("prompt_agents")
    if isinstance(pa, dict):
        s.prompt_agents = {k: v for k, v in pa.items() if isinstance(k, str) and v in VALID_AGENTS}
```

- [ ] **Step 4: Run tests to verify pass**

Run: `cd backend && .venv/bin/pytest tests/test_settings.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/config.py backend/tests/test_settings.py
git commit -m "feat(config): add sweep agent and Antigravity settings"
```

---

### Task 2: Create `agents.py` — Registry, `agy models`, and Readiness Checks

**Files:**
- Create: `backend/src/todohub/agents.py`
- Create: `backend/tests/test_agents.py`

- [ ] **Step 1: Write failing tests in `backend/tests/test_agents.py`**

```python
import json
from pathlib import Path
from types import SimpleNamespace

from todohub import agents
from todohub.config import load_settings


def test_parse_agy_models_output():
    raw = (
        "\r\u280b Fetching available models...\r"
        "gemini-4-neon-high            Gemini Neon (High)\n"
        "gemini-4-neon-medium          Gemini Neon (Medium)\n"
        "gemini-pro-orchestrator-neon  Orchestrator (Neon)\n"
        "claude-sonnet-5-5-medium      Claude Sonnet 5.5 (Medium)\n"
    )
    parsed = agents.parse_agy_models(raw)
    assert parsed == [
        {"value": "gemini-4-neon-high", "label": "Gemini Neon (High)"},
        {"value": "gemini-4-neon-medium", "label": "Gemini Neon (Medium)"},
        {"value": "gemini-pro-orchestrator-neon", "label": "Orchestrator (Neon)"},
        {"value": "claude-sonnet-5-5-medium", "label": "Claude Sonnet 5.5 (Medium)"},
    ]


def test_check_antigravity_status_plugins_and_mcp(tmp_path, monkeypatch):
    gemini = tmp_path / ".gemini" / "config"
    (gemini / "plugins" / "gmail").mkdir(parents=True)
    (gemini / "plugins" / "gmail" / "plugin.json").write_text('{"name": "gmail"}')
    (gemini / "plugins" / "gcalendar").mkdir(parents=True)
    (gemini / "plugins" / "gcalendar" / "plugin.json").write_text('{"name": "gcalendar"}')
    (gemini / "config.json").write_text(json.dumps({"plugins": {"gcalendar": {"enabled": False}}}))
    (gemini / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "slack": {"command": "npx", "args": ["-y", "slack-mcp"]},
            "linear": {"url": "https://mcp.linear.app/mcp"},
        }
    }))
    monkeypatch.setattr(agents, "find_agy", lambda s: "/Users/test/.local/bin/agy")
    monkeypatch.setattr(agents, "list_agy_models", lambda s: [{"value": "gemini-4-neon-medium", "label": "Gemini Neon (Medium)"}])

    s = load_settings()
    st = agents.check_antigravity_status(s, gemini_config_dir=gemini)
    assert st["installed"] is True
    assert st["ready"] is True
    assert st["sources"]["gmail"]["ready"] is True
    assert "plugin" in st["sources"]["gmail"]["via"]
    assert st["sources"]["calendar"]["ready"] is False
    assert "disabled" in (st["sources"]["calendar"]["detail"] or "").lower()
    assert st["sources"]["slack"]["ready"] is True
    assert st["sources"]["slack"]["server"] == "slack"
    assert st["sources"]["grain"]["ready"] is False
    assert "mcp_config.json" in (st["sources"]["grain"]["detail"] or "")


def test_check_antigravity_status_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "find_agy", lambda s: None)
    s = load_settings()
    st = agents.check_antigravity_status(s, gemini_config_dir=tmp_path / "missing")
    assert st["installed"] is False
    assert st["ready"] is False
    assert "not found" in st["detail"].lower()


def test_source_via_for_agent():
    assert agents.source_via("claude", "gmail") == "Gmail · claude.ai connector"
    assert agents.source_via("antigravity", "gmail") == "Gmail · Antigravity plugin (readonly)"
    assert agents.source_via("antigravity", "calendar") == "Google Calendar · Antigravity plugin (readonly)"
    assert agents.source_via("antigravity", "slack") == "Antigravity MCP"
    assert agents.source_via("antigravity", "linear") == "Linear API"
    assert agents.source_via("antigravity", "github") == "gh command"
```

- [ ] **Step 2: Run the failing tests**

Run: `cd backend && .venv/bin/pytest tests/test_agents.py -v`
Expected: FAIL with `ImportError: cannot import name 'agents' from 'todohub'`

- [ ] **Step 3: Create `backend/src/todohub/agents.py` with registry, model listing, and readiness checks**

```python
"""LLM-agent registry, readiness checks, and headless runners (Claude Code and Antigravity)."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import claude_code, connectors
from .config import DEFAULT_AGY_MODEL, SOURCE_FIELDS, Settings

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
    "gmail": ("gmail", "Gmail · Antigravity plugin (readonly)"),
    "calendar": ("gcalendar", "Google Calendar · Antigravity plugin (readonly)"),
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

_MODEL_LINE_RE = re.compile(r"^([a-z0-9][a-z0-9._-]+)\s{2,}(.+)$")


def source_via(provider: str, source_key: str) -> str:
    table = AGY_SOURCE_VIA if provider == "antigravity" else CLAUDE_SOURCE_VIA
    return table.get(source_key, CLAUDE_SOURCE_VIA.get(source_key, ""))


def agent_options(settings: Settings) -> list[dict]:
    """Static agent catalog for GET /api/settings (always includes each agent's saved model)."""
    saved = {"claude": settings.model, "antigravity": settings.agy_model}
    out = []
    for entry in AGENT_REGISTRY:
        models = list(entry["models"])
        cur = saved[entry["key"]]
        if cur and not any(m["value"] == cur for m in models):
            models.append({"value": cur, "label": cur})
        out.append({
            "key": entry["key"],
            "name": entry["name"],
            "short_name": entry["short_name"],
            "summary": entry["summary"],
            "models": models,
        })
    return out


def _sweep_env() -> dict[str, str]:
    from .sweep import _env
    return _env()


def find_agy(settings: Settings) -> str | None:
    return shutil.which(settings.agy_path, path=_sweep_env()["PATH"])


def parse_agy_models(stdout: str) -> list[dict]:
    """Parse ``agy models`` output into [{value, label}, ...], stripping terminal spinner carriage returns."""
    models: list[dict] = []
    seen: set[str] = set()
    for raw_line in stdout.splitlines():
        line = raw_line.rsplit("\r", 1)[-1].strip()
        m = _MODEL_LINE_RE.match(line)
        if not m:
            continue
        model_id, label = m.group(1), m.group(2).strip()
        if model_id not in seen:
            seen.add(model_id)
            models.append({"value": model_id, "label": label})
    return models


def list_agy_models(settings: Settings, timeout: int = 8) -> list[dict]:
    if not find_agy(settings):
        return list(FALLBACK_AGY_MODELS)
    try:
        proc = subprocess.run([settings.agy_path, "models"], env=_sweep_env(),
                              capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return list(FALLBACK_AGY_MODELS)
    if proc.returncode != 0:
        return list(FALLBACK_AGY_MODELS)
    return parse_agy_models(proc.stdout) or list(FALLBACK_AGY_MODELS)


def _read_json_dict(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def gemini_config_dir() -> Path:
    return Path.home() / ".gemini" / "config"


def configured_agy_mcp_servers(cfg_dir: Path | None = None) -> dict[str, dict]:
    cfg = _read_json_dict((cfg_dir or gemini_config_dir()) / "mcp_config.json")
    servers = cfg.get("mcpServers")
    return servers if isinstance(servers, dict) else {}


def match_agy_mcp_server(source: str, settings: Settings, servers: dict[str, dict]) -> str | None:
    """Find the MCP server name in ~/.gemini/config/mcp_config.json for ``source``."""
    override = settings.agy_mcp_servers.get(source)
    if override:
        return override if override in servers else None
    for name in servers:
        low = name.lower()
        if low == source or source in re.split(r"[^a-z0-9]+", low):
            return name
    return None


def check_claude_status(settings: Settings) -> dict:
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


def check_antigravity_status(settings: Settings, gemini_config_dir: Path | None = None) -> dict:
    cfg_dir = gemini_config_dir or Path.home() / ".gemini" / "config"
    path = find_agy(settings)
    plugins_cfg = (_read_json_dict(cfg_dir / "config.json").get("plugins") or {})
    servers = configured_agy_mcp_servers(cfg_dir)

    sources_status: dict[str, dict] = {}
    for source, (plugin_name, via) in AGY_PLUGIN_SOURCES.items():
        plugin_dir = cfg_dir / "plugins" / plugin_name
        installed = (plugin_dir / "plugin.json").exists() or plugin_dir.is_dir()
        entry = plugins_cfg.get(plugin_name) if isinstance(plugins_cfg, dict) else None
        disabled = isinstance(entry, dict) and entry.get("enabled") is False
        if not installed:
            sources_status[source] = {
                "ready": False, "via": via,
                "detail": f"Antigravity {plugin_name} plugin is not installed. Run `agy plugin install {plugin_name}`.",
            }
        elif disabled:
            sources_status[source] = {
                "ready": False, "via": via,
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
                "ready": False, "via": via, "server": None,
                "detail": f"No {label} MCP server in ~/.gemini/config/mcp_config.json",
            }

    if not path:
        return {
            "installed": False,
            "ready": False,
            "path": None,
            "detail": f"Not installed · {settings.agy_path} not found",
            "models": list(FALLBACK_AGY_MODELS),
            "sources": sources_status,
        }

    models = list_agy_models(settings)
    if settings.agy_model and not any(m["value"] == settings.agy_model for m in models):
        models.append({"value": settings.agy_model, "label": settings.agy_model})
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
```

- [ ] **Step 4: Run tests to verify pass**

Run: `cd backend && .venv/bin/pytest tests/test_agents.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/agents.py backend/tests/test_agents.py
git commit -m "feat(agents): add agent registry, agy model discovery, and status checks"
```

---

### Task 3: Antigravity Headless Runner, Scoped `todo-db` Plugin, Permission Hardening & JSON Parsing

**Files:**
- Modify: `backend/src/todohub/agents.py`
- Test: `backend/tests/test_agents.py`

- [ ] **Step 1: Write failing tests in `backend/tests/test_agents.py`**

Append to `backend/tests/test_agents.py`:

```python
import subprocess


def test_antigravity_permissions_sweep_read_only(tmp_path):
    gemini = tmp_path / ".gemini" / "config"
    gemini.mkdir(parents=True)
    (gemini / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "linear": {"url": "https://mcp.linear.app/mcp"},
            "slack": {"command": "npx", "args": ["slack-mcp"]},
            "other": {"command": "npx", "args": ["other-mcp"]},
        }
    }))
    s = load_settings()
    s.agent = "antigravity"
    s.agy_slack_tools = ["slack_search_public_and_private", "slack_read_thread"]
    perms = agents.antigravity_permissions(s, kind="sweep", gemini_config_dir=gemini)
    assert "mcp(todohub_todo-db/*)" in perms["allow"]
    assert "command(gmail readonly)" in perms["allow"]
    assert "command(gcalendar readonly)" in perms["allow"]
    assert "mcp(slack/slack_search_public_and_private)" in perms["allow"]
    assert "mcp(slack/*)" not in perms["allow"]            # never blind wildcard on 3rd-party MCP
    assert "write_file(*)" in perms["deny"]
    assert "command(gmail mutate)" in perms["deny"]
    assert "command(gcalendar mutate)" in perms["deny"]
    assert "mcp(linear/*)" in perms["deny"]
    assert "mcp(other/*)" in perms["deny"]


def test_antigravity_permissions_one_off_modes():
    s = load_settings()
    block = agents.antigravity_permissions(s, kind="block")
    assert block["allow"] == ["command(gcalendar readonly)", "command(gcalendar mutate focus-time)"]
    assert "write_file(*)" in block["deny"]
    assert "mcp(*)" in block["deny"]
    assert "command(gcalendar mutate delete)" in block["deny"]

    draft = agents.antigravity_permissions(s, kind="draft")
    assert draft["allow"] == ["command(gmail readonly)", "command(gmail mutate create-draft)"]
    assert "write_file(*)" in draft["deny"]
    assert "command(gmail mutate send)" in draft["deny"]

    name = agents.antigravity_permissions(s, kind="name")
    assert name["allow"] == []
    assert set(name["deny"]) >= {"write_file(*)", "command(*)", "mcp(*)"}


def test_invoke_antigravity_mounts_todohub_plugin_and_cleans_up(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    s.agy_model = "gemini-4-neon-medium"
    seen = {}

    def fake_run(cmd, cwd, env, capture_output, text, timeout):
        seen["cmd"] = cmd
        seen["cwd"] = Path(cwd)
        seen["env"] = env
        plugin_dir = Path(cwd) / ".agents" / "plugins" / "todohub"
        seen["plugin_json"] = json.loads((plugin_dir / "plugin.json").read_text())
        seen["mcp_json"] = json.loads((plugin_dir / "mcp_config.json").read_text())
        settings_path = Path(cmd[cmd.index("--settings") + 1])
        seen["settings_json"] = json.loads(settings_path.read_text())
        return subprocess.CompletedProcess(
            cmd, 0,
            stdout=json.dumps({
                "conversation_id": "abc", "status": "SUCCESS",
                "response": "Added 2 candidates.", "num_turns": 4,
                "usage": {"total_tokens": 1200},
            }),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    log_path = s.log_dir / "sweep-test.log"
    s.log_dir.mkdir(parents=True, exist_ok=True)
    out = agents.invoke_antigravity(s, run_id=42, prompt="Scan sources", log_path=log_path, header="sweep 42")

    assert out["status"] == "ok"
    assert out["turns"] == 4
    assert out["cost"] is None
    assert out["result"]["result"] == "Added 2 candidates."
    assert out["connector_failure"] is None
    assert seen["env"]["AGY_UNATTENDED"] == "1"
    assert "--no-server" in seen["cmd"]
    assert "--sandbox" in seen["cmd"]
    assert "--disable-slash-commands" in seen["cmd"]
    assert seen["cmd"][seen["cmd"].index("--model") + 1] == "gemini-4-neon-medium"
    assert seen["plugin_json"] == {"name": "todohub"}
    assert seen["mcp_json"]["mcpServers"]["todo-db"]["env"]["TODOHUB_RUN_ID"] == "42"
    assert "mcp(todohub_todo-db/*)" in seen["settings_json"]["permissions"]["allow"]
    assert not seen["cwd"].exists()        # temp run dir cleaned up
    assert "Added 2 candidates." in log_path.read_text()


def test_run_antigravity_one_off_writes_files_and_records_run(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    seen = {}

    def fake_run(cmd, cwd, env, capture_output, text, timeout):
        seen["body"] = (Path(cwd) / "draft-body.txt").read_text()
        seen["has_plugin"] = (Path(cwd) / ".agents").exists()
        return subprocess.CompletedProcess(
            cmd, 0,
            stdout=json.dumps({"status": "SUCCESS", "response": "https://mail.google.com/mail/u/0/#drafts/r123", "num_turns": 2}),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    res = agents.run_one_off(s, "draft", "Create draft", 60, "draft", files={"draft-body.txt": "Line 1\nLine 2"})
    assert seen["body"] == "Line 1\nLine 2"
    assert seen["has_plugin"] is False
    assert "https://mail.google.com/mail/u/0/#drafts/r123" in res["result"]
```

- [ ] **Step 2: Run the failing tests**

Run: `cd backend && .venv/bin/pytest tests/test_agents.py -v`
Expected: FAIL with `AttributeError: module 'todohub.agents' has no attribute 'antigravity_permissions'`

- [ ] **Step 3: Implement runner, permission builder, MCP tool introspection, and dispatchers in `backend/src/todohub/agents.py`**

Append to `backend/src/todohub/agents.py`:

```python
import shutil as _shutil
import uuid
from .db import DB, now_iso

AGY_FAST_MODEL = "gemini-4-hydrogen-low"
AGY_PLUGIN_DIR_NAME = "todohub"
AGY_TODO_DB_SERVER = f"{AGY_PLUGIN_DIR_NAME}_todo-db"

_AGY_SWEEP_DENY_BASE = [
    "write_file(*)",
    "command(gmail mutate)",
    "command(gcalendar mutate)",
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
]


class AgentError(RuntimeError):
    """Raised when a one-off agent run (block, draft, name) fails."""


def _agy_source_tools_setting(settings: Settings, source: str) -> list[str]:
    return list(getattr(settings, f"agy_{source}_tools", []) or [])


def introspect_stdio_mcp_tools(server_cfg: dict, timeout: float = 8.0) -> list[str]:
    """Query a local stdio MCP server's ``tools/list`` without calling any tool. Returns [] on error."""
    cmd = server_cfg.get("command")
    if not isinstance(cmd, str) or not cmd:
        return []
    args = [str(a) for a in (server_cfg.get("args") or [])]
    env = {**_sweep_env(), **{str(k): str(v) for k, v in (server_cfg.get("env") or {}).items()}}
    init_req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                      "clientInfo": {"name": "todohub", "version": "1.0"}}})
    notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
    list_req = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    try:
        proc = subprocess.run(
            [cmd, *args], input=f"{init_req}\n{notif}\n{list_req}\n",
            env=env, capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    for line in proc.stdout.splitlines():
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get("id") == 2 and isinstance(msg.get("result"), dict):
            return [t["name"] for t in (msg["result"].get("tools") or []) if isinstance(t, dict) and t.get("name")]
    return []


def _classify_agy_mcp_tools(source: str, server_name: str, settings: Settings, servers: dict[str, dict]) -> tuple[list[str], list[str]]:
    """Return ``(allowed_rules, denied_rules)`` for an Antigravity MCP source. Never grants blind ``mcp(server/*)``."""
    explicit = _agy_source_tools_setting(settings, source)
    if explicit:
        return [f"mcp({server_name}/{t})" for t in explicit], []
    discovered = introspect_stdio_mcp_tools(servers.get(server_name) or {})
    allowed, denied = [], []
    for tool in discovered:
        if connectors.classify(tool, server_name) == "read":
            allowed.append(f"mcp({server_name}/{tool})")
        else:
            denied.append(f"mcp({server_name}/{tool})")
    return allowed, denied


def antigravity_permissions(settings: Settings, kind: str, gemini_config_dir: Path | None = None) -> dict[str, list[str]]:
    """Build ``permissions`` ({allow, deny}) for ``agy --settings`` according to run ``kind``."""
    if kind == "block":
        return {"allow": ["command(gcalendar readonly)", "command(gcalendar mutate focus-time)"], "deny": list(_AGY_BLOCK_DENY)}
    if kind == "draft":
        return {"allow": ["command(gmail readonly)", "command(gmail mutate create-draft)"], "deny": list(_AGY_DRAFT_DENY)}
    if kind == "name":
        return {"allow": [], "deny": ["write_file(*)", "command(*)", "mcp(*)"]}

    # Sweep / plan / note / wrapup / capture: strictly read-only + todohub_todo-db
    allow = [f"mcp({AGY_TODO_DB_SERVER}/*)"]
    deny = list(_AGY_SWEEP_DENY_BASE)
    if settings.gmail_tools:
        allow.append("command(gmail readonly)")
    else:
        deny.append("command(gmail)")
    if settings.calendar_tools:
        allow.append("command(gcalendar readonly)")
    else:
        deny.append("command(gcalendar)")

    servers = configured_agy_mcp_servers(gemini_config_dir)
    enabled_servers: set[str] = set()
    for source in AGY_MCP_SOURCES:
        if not getattr(settings, SOURCE_FIELDS[source][0]):
            continue
        server_name = match_agy_mcp_server(source, settings, servers)
        if not server_name:
            continue
        enabled_servers.add(server_name)
        src_allow, src_deny = _classify_agy_mcp_tools(source, server_name, settings, servers)
        allow.extend(src_allow)
        deny.extend(src_deny)

    for server_name in servers:
        if server_name not in enabled_servers:
            rule = f"mcp({server_name}/*)"
            if rule not in deny:
                deny.append(rule)
    for extra in settings.extra_denied_servers:
        clean = extra.removeprefix("mcp__").replace("__", "/")
        rule = f"mcp({clean})" if "/" in clean else f"mcp({clean}/*)"
        if rule not in deny:
            deny.append(rule)

    return {"allow": list(dict.fromkeys(allow)), "deny": list(dict.fromkeys(deny))}


def _prepare_agy_workspace(settings: Settings, run_id: int, kind: str,
                           files: dict[str, str] | None = None,
                           gemini_config_dir: Path | None = None) -> tuple[Path, Path]:
    """Create an isolated run dir with optional todohub MCP plugin, session-settings.json, and extra files."""
    from .sweep import mcp_config
    settings.sweep_dir.mkdir(parents=True, exist_ok=True)
    run_dir = settings.sweep_dir / f"agy-{kind}-{run_id}-{uuid.uuid4().hex[:8]}"
    run_dir.mkdir(parents=True, exist_ok=True)
    if kind == "sweep":
        plugin_dir = run_dir / ".agents" / "plugins" / AGY_PLUGIN_DIR_NAME
        plugin_dir.mkdir(parents=True, exist_ok=True)
        (plugin_dir / "plugin.json").write_text(json.dumps({"name": AGY_PLUGIN_DIR_NAME}))
        (plugin_dir / "mcp_config.json").write_text(json.dumps(mcp_config(settings, run_id), indent=2))
    for rel, content in (files or {}).items():
        (run_dir / rel).write_text(content)
    settings_path = run_dir / "session-settings.json"
    settings_path.write_text(json.dumps(
        {"permissions": antigravity_permissions(settings, kind, gemini_config_dir=gemini_config_dir)}, indent=2
    ))
    return run_dir, settings_path


def antigravity_command(settings: Settings, prompt: str, settings_path: Path,
                        timeout_seconds: int, model: str | None = None) -> list[str]:
    return [
        settings.agy_path,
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
    env = _sweep_env()
    env["AGY_UNATTENDED"] = "1"
    return env


def parse_agy_json(stdout: str, returncode: int, stderr: str) -> tuple[dict, str | None]:
    """Parse ``agy --output-format json`` stdout into a normalized result dict and optional error string."""
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        err = f"Antigravity exited {returncode} without JSON output: {stderr.strip()[:500]}"
        return {}, err
    if not isinstance(payload, dict):
        return {}, f"Antigravity returned unexpected JSON: {stdout[:300]}"
    text = str(payload.get("response") or payload.get("result") or "")
    status_val = str(payload.get("status") or "")
    is_ok = returncode == 0 and status_val.upper() in ("SUCCESS", "OK", "") and not payload.get("is_error")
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


def invoke_antigravity(settings: Settings, run_id: int, prompt: str, log_path: Path, header: str) -> dict:
    """Run headless Antigravity once for a sweep/plan/note/wrapup/capture. Never raises."""
    out: dict = {"status": "error", "cost": None, "turns": None, "error": None, "result": {}, "connector_failure": None}
    timeout_s = settings.timeout_minutes * 60
    run_dir, settings_path = _prepare_agy_workspace(settings, run_id, "sweep")
    try:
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
    finally:
        _shutil.rmtree(run_dir, ignore_errors=True)
    return out


def invoke_sweep(settings: Settings, run_id: int, prompt: str, log_path: Path, header: str) -> dict:
    """Run a sweep/plan/note/wrapup/capture with the configured agent."""
    if settings.agent == "antigravity":
        return invoke_antigravity(settings, run_id, prompt, log_path, header)
    from .sweep import _invoke_claude
    return _invoke_claude(settings, run_id, prompt, log_path, header)


def run_one_off(settings: Settings, kind: str, prompt: str, timeout: int, trigger: str, *,
                claude_allowed: list[str] | None = None, claude_max_turns: int = 3,
                claude_cmd: list[str] | None = None, files: dict[str, str] | None = None) -> dict:
    """Run a targeted helper (block, draft, name) using the configured agent. Raises AgentError on failure."""
    if settings.agent != "antigravity":
        from .sweep import ClaudeCodeError, one_off_command, run_claude_code
        cmd = claude_cmd if claude_cmd is not None else one_off_command(settings, prompt, claude_allowed or [], claude_max_turns)
        try:
            return run_claude_code(settings, cmd, timeout, trigger)
        except ClaudeCodeError as exc:
            raise AgentError(str(exc)) from None

    db = DB(settings.db_path)
    run_id = db.start_run(trigger, now_iso())
    run_dir, settings_path = _prepare_agy_workspace(settings, run_id, kind, files=files)
    normalized: dict = {}
    error = None
    try:
        model = AGY_FAST_MODEL if kind == "name" else settings.agy_model
        cmd = antigravity_command(settings, prompt, settings_path, timeout, model=model)
        try:
            proc = subprocess.run(cmd, cwd=run_dir, env=_agy_env(), capture_output=True, text=True, timeout=timeout + 15)
        except FileNotFoundError:
            raise AgentError(f"Can't find Antigravity at {settings.agy_path!r}.") from None
        except subprocess.TimeoutExpired:
            raise AgentError(f"Antigravity did not finish in {timeout} s.") from None
        normalized, err = parse_agy_json(proc.stdout, proc.returncode, proc.stderr)
        if err is not None:
            raise AgentError(err)
        return normalized
    except Exception as exc:
        error = str(exc)
        raise
    finally:
        _shutil.rmtree(run_dir, ignore_errors=True)
        db.finish_run(run_id, "ok" if error is None else "error",
                      cost_usd=normalized.get("total_cost_usd"), num_turns=normalized.get("num_turns"), error=error)


def skip_missing_sources(settings: Settings, db: DB, run_id: int,
                         gemini_config_dir: Path | None = None) -> tuple[Settings, dict[str, str]]:
    """Report enabled sources the active agent can't read as failed and turn them off for this run."""
    if settings.agent != "antigravity":
        return connectors.skip_missing(settings, db, run_id)
    st = check_antigravity_status(settings, gemini_config_dir=gemini_config_dir)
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
```

- [ ] **Step 4: Run tests to verify pass**

Run: `cd backend && .venv/bin/pytest tests/test_agents.py -v`
Expected: PASS (8 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/agents.py backend/tests/test_agents.py
git commit -m "feat(agents): implement Antigravity headless runner, permissions, and plugin mounting"
```

---

### Task 4: Wire `sweep.py`, `sweep_prompt.md`, and `capture_prompt.md` to `agents.py`

**Files:**
- Modify: `backend/src/todohub/sweep.py`
- Modify: `backend/src/todohub/sweep_prompt.md`
- Modify: `backend/src/todohub/capture_prompt.md`
- Test: `backend/tests/test_sweep.py`

- [ ] **Step 1: Write failing tests in `backend/tests/test_sweep.py`**

Append to `backend/tests/test_sweep.py`:

```python
def test_antigravity_prompts_use_cli_plugins_and_skip_hubspot_when_unavailable(tmp_home):
    from datetime import datetime, timezone
    s = load_settings()
    s.agent = "antigravity"
    user = sweep.User("Ada Lovelace")
    since = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)

    gmail_p = sweep.source_prompt(s, user, "gmail", since)
    assert "gmail readonly" in gmail_p["text"]
    assert "search_threads" not in gmail_p["text"]

    cal_p = sweep.source_prompt(s, user, "calendar", since)
    assert "gcalendar readonly events" in cal_p["text"]

    prompt = sweep.build_prompt(s, user, since, ["Globex"], [], [])
    assert 'gmail readonly read "in:sent" --max 5' in prompt
    assert "search_threads" not in prompt

    cap = sweep.build_capture_prompt(s, user, "https://mail.google.com/mail/u/0/#inbox/abc", ["Globex"], [])
    assert "gmail readonly" in cap

    agenda = sweep.agenda_step(user, since.date(), s)
    assert "gcalendar readonly events" in agenda


def test_run_sweep_dispatches_to_antigravity(tmp_home, monkeypatch):
    from todohub import agents
    s = load_settings()
    s.agent = "antigravity"
    s.slack_tools = []
    s.grain_tools = []
    s.hubspot_tools = []
    s.linear_mentions = False
    s.github_reviews = False
    called = {}

    monkeypatch.setattr(agents, "skip_missing_sources", lambda settings, db, run_id: (settings, {}))
    monkeypatch.setattr(sweep, "refresh_linear_context", lambda settings, db: [])
    monkeypatch.setattr(sweep, "recheck_pending", lambda settings, db, open_issues: 0)

    def fake_invoke(settings, run_id, prompt, log_path, header):
        called["agent"] = settings.agent
        called["prompt"] = prompt
        return {"status": "ok", "cost": None, "turns": 2, "error": None, "result": {"result": "done"}, "connector_failure": None}

    monkeypatch.setattr(agents, "invoke_sweep", fake_invoke)
    run = sweep.run_sweep(s, trigger="manual")
    assert run["status"] == "ok"
    assert called["agent"] == "antigravity"
    assert "gmail readonly" in called["prompt"]
```

- [ ] **Step 2: Run the failing tests**

Run: `cd backend && .venv/bin/pytest tests/test_sweep.py -k "antigravity" -v`
Expected: FAIL

- [ ] **Step 3: Update `sweep_prompt.md`, `capture_prompt.md`, and `sweep.py`**

1. In `backend/src/todohub/sweep_prompt.md`, replace:
   - `Before the first email reply, find the 5 latest sent emails with \`search_threads\` (\`in:sent\`, any date) and open each with \`get_message\`.`
   with:
   - `$sent_email_examples`
2. In `backend/src/todohub/capture_prompt.md`, replace:
   - `1. Open each Slack, Gmail or Grain link above with the read tools. For Slack, read the thread; for email, the thread; for Grain, the meeting's notes and action items.`
   with:
   - `1. Open each Slack, Gmail or Grain link above with the read tools$capture_read_hint. For Slack, read the thread; for email, the thread; for Grain, the meeting's notes and action items.`
3. In `backend/src/todohub/sweep.py`:
   - Import `agents` alongside `connectors, handled, ...`.
   - Add `AGY_SOURCE_PROMPTS`:
     ```python
     AGY_SOURCE_PROMPTS = {
         "gmail": (
             "### Gmail: emails since {since}\n"
             "Use the `gmail` CLI (`gmail readonly search` / `gmail readonly read`, never pass `--json` to `readonly read`, "
             "and use `gmail readonly get <id>` or `gmail readonly get-thread <id>` for a single item) to read the emails in "
             "{first_name}'s inbox that a person wrote to {first_name}, plus {first_name}'s sent emails (to catch commitments). "
             "Skip newsletters, marketing, receipts and automated notifications, with one exception: Google Docs, Sheets and "
             "Slides emails saying someone **assigned you an action item** or **mentioned you in a comment** are tasks. "
             "For those, take the title from the comment, use the comment's docs.google.com link from the email as the "
             "source_url, and add the document to `links`. Use the Gmail message id as the source_id."
         ),
         "calendar": (
             "### Google Calendar: meeting prep for {prep_day}\n"
             "Run `gcalendar readonly events --date {prep_date} --max 50 --json` ({time_zone}) for {first_name}'s primary calendar. "
             "For each event with attendees outside {first_name}'s own email domain (a client or partner call), propose a prep task: "
             '`signal` "meeting_prep", `source` "calendar", the event id as `source_id`, its htmlLink as `source_url`, '
             'title "Prep for the <client> call <weekday> <time>", `due_date` the meeting date, '
             "`client_label` only when the company is a customer (see \"Filling the fields\"), "
             "and `steps`: one \"Check <identifier>: <title>\" for each of {first_name}'s open issues with that client label "
             "(from the list below, up to 8), plus \"Review notes from the last <client> call\" if Grain has one. "
             "Link the agenda or deck if the event has one. Skip internal meetings, declined events, and all-day events.\n"
             "Also run `gcalendar readonly events --date {today} --max 50 --json` and call `report_agenda` once with every "
             "timed event that {first_name} hasn't declined (start and end as HH:MM, title, htmlLink, and whether people "
             "outside {first_name}'s domain attend), for the morning brief. "
             "Call `report_agenda` a second time with day {prep_date} and every timed event that {first_name} hasn't declined "
             "that day (internal ones too), for the evening wrap-up. Then call `report_source_status` for \"calendar\"."
         ),
     }


     def default_source_prompt(settings: Settings, source: str) -> str:
         if settings.agent == "antigravity" and source in AGY_SOURCE_PROMPTS:
             return AGY_SOURCE_PROMPTS[source]
         return SOURCE_PROMPTS[source]
     ```
   - Update `source_prompt(...)` to use `default_source_prompt(settings, source)` as the fallback when `source` is not in `settings.source_prompts`.
   - Update `client_rule(settings)`: when `settings.agent == "antigravity"`, only emit the HubSpot `search_crm_objects` rule if `settings.hubspot_tools` is non-empty AND `agents.match_agy_mcp_server("hubspot", settings, agents.configured_agy_mcp_servers())` is truthy; otherwise return the generic company-name fallback.
   - Update `build_prompt(...)` to pass `sent_email_examples`:
     ```python
     sent_email_examples=(
         'Before the first email reply, read the 5 latest sent emails with `gmail readonly read "in:sent" --max 5`.'
         if settings.agent == "antigravity" else
         "Before the first email reply, find the 5 latest sent emails with `search_threads` (`in:sent`, any date) and open each with `get_message`."
     )
     ```
   - Update `build_capture_prompt(...)` to pass `capture_read_hint`:
     ```python
     capture_read_hint=(
         " (for Gmail, use `gmail readonly get <id>` or `gmail readonly read`)"
         if settings.agent == "antigravity" else ""
     )
     ```
   - Update `agenda_step(user: User, today: date, settings: Settings | None = None) -> str`:
     when `settings and settings.agent == "antigravity"`, instruct `gcalendar readonly events --date {today.isoformat()} --max 50 --json`.
   - Pass `settings` to `agenda_step(...)` in `build_plan_prompt` and `build_note_prompt`.
   - Replace `connectors.skip_missing(settings, db, run_id)` with `agents.skip_missing_sources(settings, db, run_id)` in `run_sweep`.
   - Replace all 5 `_invoke_claude(...)` calls in `run_sweep`, `run_plan`, `run_note`, `run_wrapup`, `run_capture` with `agents.invoke_sweep(...)`.
   - Replace hardcoded `"Claude finished without saving..."` / `"Claude didn't add..."` with `f"{settings.agent_short_name} finished without saving..."` / `f"{settings.agent_short_name} didn't add..."`.

- [ ] **Step 4: Run tests to verify pass**

Run: `cd backend && .venv/bin/pytest tests/test_sweep.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/sweep.py backend/src/todohub/sweep_prompt.md backend/src/todohub/capture_prompt.md backend/tests/test_sweep.py
git commit -m "feat(sweep): dispatch sweeps, plans, notes, wrap-ups, and capture via agents.py"
```

---

### Task 5: Wire `calendar_block.py`, `gmail_draft.py`, and `start.py` to `agents.run_one_off`

**Files:**
- Modify: `backend/src/todohub/calendar_block.py`
- Modify: `backend/src/todohub/gmail_draft.py`
- Modify: `backend/src/todohub/start.py`
- Test: `backend/tests/test_agents.py`

- [ ] **Step 1: Write failing tests in `backend/tests/test_agents.py`**

Append to `backend/tests/test_agents.py`:

```python
from datetime import datetime
from todohub import calendar_block, gmail_draft, start


def test_block_time_uses_antigravity_focus_time(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    seen = {}

    def fake_one_off(settings, kind, prompt, timeout, trigger, **kw):
        seen["kind"] = kind
        seen["prompt"] = prompt
        return {"result": "Link: https://www.google.com/calendar/event?eid=xyz"}

    monkeypatch.setattr(agents, "run_one_off", fake_one_off)
    url = calendar_block.block_time(s, "Ship feature", "https://linear.app/x/issue/ENG-1", datetime(2026, 12, 19, 10, 0), 45)
    assert seen["kind"] == "block"
    assert "gcalendar mutate focus-time" in seen["prompt"]
    assert url == "https://www.google.com/calendar/event?eid=xyz"


def test_save_reply_draft_uses_antigravity_body_file_and_accepts_draft_id(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    s.gmail_account = "ada@example.com"
    seen = {}

    def fake_one_off(settings, kind, prompt, timeout, trigger, **kw):
        seen["kind"] = kind
        seen["prompt"] = prompt
        seen["files"] = kw.get("files")
        return {"result": "Draft ID: r-987654321"}

    monkeypatch.setattr(agents, "run_one_off", fake_one_off)
    url = gmail_draft.save_reply_draft(s, "msg123456", "Thanks!\nWill send tomorrow.")
    assert seen["kind"] == "draft"
    assert "--body-file ./draft-body.txt" in seen["prompt"]
    assert seen["files"] == {"draft-body.txt": "Thanks!\nWill send tomorrow."}
    assert url == "https://mail.google.com/mail/u/ada@example.com/#drafts"


def test_claude_name_uses_antigravity_fast_model(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    seen = {}

    def fake_one_off(settings, kind, prompt, timeout, trigger, **kw):
        seen["kind"] = kind
        return {"result": "invoice-totals"}

    monkeypatch.setattr(agents, "run_one_off", fake_one_off)
    assert start.claude_name(s, "ENG-42", "Fix invoice totals") == "eng-42-invoice-totals"
    assert seen["kind"] == "name"
```

- [ ] **Step 2: Run the failing tests**

Run: `cd backend && .venv/bin/pytest tests/test_agents.py -k "block_time or save_reply_draft or claude_name" -v`
Expected: FAIL

- [ ] **Step 3: Update `calendar_block.py`, `gmail_draft.py`, and `start.py`**

1. In `backend/src/todohub/calendar_block.py`:
   - Add `agy_block_prompt(title, url, start, minutes)` instructing `gcalendar readonly events --date <YYYY-MM-DD> --max 50 --json` followed by `gcalendar mutate focus-time --start <iso> --duration <minutes>m --summary "Focus: <safe_title>"` (with description if `link` is present) and replying with only the event's https link.
   - In `block_time(...)`, select `agy_block_prompt` when `settings.agent == "antigravity"` else `block_prompt`, and call `agents.run_one_off(settings, "block", prompt, 180, "block", claude_allowed=[settings.calendar_create_tool], claude_max_turns=3)` catching `agents.AgentError` → `BlockError`.
2. In `backend/src/todohub/gmail_draft.py`:
   - Add `DRAFT_ID_RE = re.compile(r"\b(?:draft[ _-]?id[:=\s]+)?(r-?[A-Za-z0-9_-]{6,64})\b", re.IGNORECASE)` and `agy_draft_prompt(message_id)` instructing `gmail readonly get <message_id>` followed by `gmail mutate create-draft --message <message_id> --body-file ./draft-body.txt` and replying with the draft's Gmail URL or draft ID.
   - In `save_reply_draft(...)`, when `settings.agent == "antigravity"`, call `agents.run_one_off(settings, "draft", agy_draft_prompt(message_id), 180, "draft", files={"draft-body.txt": text})`, catching `agents.AgentError` → `DraftError`. Accept either `GMAIL_URL_RE.search(out)` or `DRAFT_ID_RE.search(out)` (returning `f"https://mail.google.com/mail/u/{settings.gmail_account or '0'}/#drafts"` when only an ID is returned).
   - For Claude Code, keep exact existing prompt & URL check via `agents.run_one_off(..., claude_allowed=allowed, claude_max_turns=4)`.
3. In `backend/src/todohub/start.py`:
   - In `claude_name(...)`, build `cmd` for Claude Code as today and call `agents.run_one_off(settings, "name", prompt, NAME_SECONDS, "name", claude_cmd=cmd)`, catching `agents.AgentError` and returning `ident` on error.

- [ ] **Step 4: Run tests to verify pass**

Run: `cd backend && .venv/bin/pytest tests/test_agents.py tests/test_start.py tests/test_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/calendar_block.py backend/src/todohub/gmail_draft.py backend/src/todohub/start.py backend/tests/test_agents.py
git commit -m "feat(agents): route Block time, Gmail draft, and session naming through active agent"
```

---

### Task 6: Update `api.py` and `cli.py` for Agent Settings, Lazy Status, Setup, and `todohub check`

**Files:**
- Modify: `backend/src/todohub/api.py`
- Modify: `backend/src/todohub/cli.py`
- Test: `backend/tests/test_settings.py`, `backend/tests/test_setup.py`, `backend/tests/test_cli.py`

- [ ] **Step 1: Write failing tests in `backend/tests/test_settings.py`, `test_setup.py`, and `test_cli.py`**

Add to `backend/tests/test_settings.py`:

```python
def test_settings_api_agent_switch_and_status(monkeypatch):
    from todohub import agents
    calls = {"n": 0}

    def fake_statuses(settings):
        calls["n"] += 1
        return {
            "claude": {"installed": True, "ready": True, "detail": "Signed in · a@example.com", "sources": {}},
            "antigravity": {
                "installed": True, "ready": True, "detail": "Ready · ~/.local/bin/agy",
                "models": [{"value": "gemini-4-neon-high", "label": "Gemini Neon (High)"}],
                "sources": {"gmail": {"ready": True, "via": "Gmail · Antigravity plugin (readonly)", "detail": None}},
            },
        }

    monkeypatch.setattr(agents, "check_all_statuses", fake_statuses)
    client, settings, _ = client_for()

    # GET /api/settings does NOT trigger subprocess status checks
    body = client.get("/api/settings").json()
    assert calls["n"] == 0
    assert body["agent"]["provider"] == "claude"
    assert body["agent"]["short_name"] == "Claude"
    assert [o["key"] for o in body["agent"]["options"]] == ["claude", "antigravity"]

    # Lazy status endpoint caches for 60s and recheck=true bypasses cache
    st1 = client.get("/api/settings/agent/status").json()
    st2 = client.get("/api/settings/agent/status").json()
    st3 = client.get("/api/settings/agent/status?recheck=true").json()
    assert calls["n"] == 2
    assert st1["statuses"]["antigravity"]["ready"] is True
    assert st3["statuses"]["claude"]["ready"] is True

    # PUT /api/settings/agent switches provider and updates model independently
    r = client.put("/api/settings/agent", json={"provider": "antigravity", "model": "gemini-4-neon-high"})
    assert r.status_code == 200
    assert r.json()["agent"]["provider"] == "antigravity"
    assert r.json()["agent"]["models"] == {"claude": "sonnet", "antigravity": "gemini-4-neon-high"}
    assert next(x for x in r.json()["sources"] if x["key"] == "gmail")["via"] == "Gmail · Antigravity plugin (readonly)"
    assert settings.agent == "antigravity"
    assert client.get("/api/meta").json()["agent_short_name"] == "Antigravity"

    # Switching back preserves Antigravity's model
    r2 = client.put("/api/settings/agent", json={"provider": "claude"})
    assert r2.json()["agent"]["models"] == {"claude": "sonnet", "antigravity": "gemini-4-neon-high"}

    # Validation
    assert client.put("/api/settings/agent", json={"provider": "bogus"}).status_code == 400
    assert client.put("/api/settings/agent", json={"model": "   "}).status_code == 400
```

Add to `backend/tests/test_cli.py`:

```python
def test_check_uses_antigravity_when_selected(tmp_home, monkeypatch, capsys):
    from todohub import agents, cli
    (tmp_home / "config.toml").write_text('[linear]\nteam_key = "ENG"\n[sweep]\nagent = "antigravity"\n')
    monkeypatch.setattr(cli, "Linear", lambda key: FakeLinear())
    monkeypatch.setattr(agents, "find_agy", lambda s: "/Users/test/.local/bin/agy")
    monkeypatch.setattr(cli, "gh_state", lambda s: "ok")
    monkeypatch.setattr(cli.schedule, "installed", lambda: False)
    assert cli.cmd_check(SimpleNamespace()) == 0
    out = capsys.readouterr().out
    assert "Antigravity: /Users/test/.local/bin/agy" in out
```

Add to `backend/tests/test_setup.py` (also update `no_claude_or_gh` fixture to mock `agents.find_agy` to `None` by default):

```python
def test_setup_state_reports_antigravity(monkeypatch):
    from todohub import agents
    monkeypatch.setattr(agents, "find_agy", lambda s: "/Users/test/.local/bin/agy")
    data = client().get("/api/setup").json()
    assert data["agent"] == "claude"
    assert data["antigravity"]["installed"] is True
    assert data["antigravity"]["ready"] is True
```

- [ ] **Step 2: Run the failing tests**

Run: `cd backend && .venv/bin/pytest tests/test_settings.py -k "agent_switch" tests/test_cli.py -k "antigravity" -v`
Expected: FAIL

- [ ] **Step 3: Implement API endpoints in `backend/src/todohub/api.py` and `cmd_check` in `backend/src/todohub/cli.py`**

1. In `backend/src/todohub/api.py`:
   - Import `agents` and `VALID_AGENTS`, `default_source_prompt`.
   - Add `AgentIn`:
     ```python
     class AgentIn(BaseModel):
         provider: str | None = None
         model: str | None = None
     ```
   - Add `AGENT_STATUS_TTL_SECONDS = 60` and extend `cache` with `"agent_status": None, "agent_status_at": 0.0`.
   - Update `save_override(...)` merge-dict list to include `"agent"` and `"prompt_agents"`.
   - In `GET /api/meta`, add `"agent_short_name": settings.agent_short_name`.
   - In `settings_body()`:
     - Use `agents.source_via(settings.agent, k)` for each source's `"via"`.
     - Use `default_source_prompt(settings, k)` for `prompt(k)`'s default, and add `"saved_for_agent": settings.prompt_agents.get(k) if custom else None`.
     - Add `"agent"`:
       ```python
       "agent": {
           "provider": settings.agent,
           "short_name": settings.agent_short_name,
           "models": {"claude": settings.model, "antigravity": settings.agy_model},
           "options": agents.agent_options(settings),
       },
       ```
   - Add `GET /api/settings/agent/status`:
     ```python
     @app.get("/api/settings/agent/status", dependencies=auth)
     def get_agent_status(recheck: bool = False) -> dict:
         with lock:
             fresh = cache["agent_status"] is not None and time.time() - cache["agent_status_at"] < AGENT_STATUS_TTL_SECONDS
             if not recheck and fresh:
                 return {"statuses": cache["agent_status"]}
         statuses = agents.check_all_statuses(settings)
         with lock:
             cache["agent_status"] = statuses
             cache["agent_status_at"] = time.time()
         return {"statuses": statuses}
     ```
   - Add `PUT /api/settings/agent`:
     ```python
     @app.put("/api/settings/agent", dependencies=auth)
     def set_agent(body: AgentIn) -> dict:
         changes = body.model_dump(include=body.model_fields_set)
         current = read_overrides().get("agent")
         models = dict(current.get("models")) if isinstance(current, dict) and isinstance(current.get("models"), dict) else {}
         target = settings.agent
         if "provider" in changes:
             if changes["provider"] not in VALID_AGENTS:
                 raise HTTPException(400, f"Unknown agent {changes['provider']!r}. Pick one of: {', '.join(VALID_AGENTS)}.")
             target = changes["provider"]
         if "model" in changes:
             model = (changes["model"] or "").strip()
             if not model or len(model) > 100:
                 raise HTTPException(400, "Model must be 1 to 100 characters.")
             models[target] = model
         patch: dict = {"models": models}
         if "provider" in changes:
             patch["provider"] = target
         save_override(agent=patch)
         with lock:
             cache["agent_status"] = None
         return settings_body()
     ```
   - Update `PUT /api/settings/source-prompts/{key}` to use `default = default_source_prompt(settings, key)` and save `prompt_agents={key: settings.agent if custom else ""}`.
   - Update `GET /api/setup` to also check `agents.find_agy(settings)` in the thread pool and return:
     ```python
     "agent": settings.agent,
     "antigravity": {"path": agy_path and claude_code.tilde(agy_path), "installed": bool(agy_path), "ready": bool(agy_path)},
     ```
2. In `backend/src/todohub/cli.py`:
   - In `cmd_check`, when `settings.agent == "antigravity"`, check `agents.find_agy(settings)` and print `Antigravity: <path>` (or mark `ok = False` with install guidance) instead of failing on missing `claude`. Keep existing Claude Code + restricted-mode check when `settings.agent == "claude"`.

- [ ] **Step 4: Run tests to verify pass**

Run: `cd backend && .venv/bin/pytest tests/test_settings.py tests/test_setup.py tests/test_cli.py tests/test_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/api.py backend/src/todohub/cli.py backend/tests/test_settings.py backend/tests/test_setup.py backend/tests/test_cli.py
git commit -m "feat(api,cli): add agent settings/status endpoints, setup state, and check support"
```

---

### Task 7: Update Frontend API Types & Client (`app/src/api.ts`)

**Files:**
- Modify: `app/src/api.ts`

- [ ] **Step 1: Add agent types and extend `AppSettings`, `Meta`, `SourcePrompt`, `SetupState` in `app/src/api.ts`**

Add types:

```ts
export type AgentProvider = "claude" | "antigravity";

export interface AgentModelOption {
  value: string;
  label: string;
}

export interface AgentOption {
  key: AgentProvider;
  name: string;
  short_name: string;
  summary: string;
  models: AgentModelOption[];
}

export interface AgentSourceStatus {
  ready: boolean;
  via: string;
  detail: string | null;
  server?: string | null;
}

export interface AgentStatus {
  installed: boolean;
  ready: boolean;
  path?: string | null;
  detail: string;
  models?: AgentModelOption[];
  sources: Record<string, AgentSourceStatus>;
}

export interface AgentSettings {
  provider: AgentProvider;
  short_name: string;
  models: Record<AgentProvider, string>;
  options: AgentOption[];
}

export interface AgentStatusResponse {
  statuses: Record<AgentProvider, AgentStatus>;
}
```

Update existing interfaces:
- `Meta`: add `agent_short_name?: string;`
- `SetupState`: add `agent?: AgentProvider; antigravity?: { path: string | null; installed: boolean; ready: boolean };`
- `SourcePrompt`: add `saved_for_agent?: AgentProvider | null;`
- `AppSettings`: add `agent: AgentSettings;`

Add methods on `api`:
```ts
  agentStatus: (recheck = false) =>
    call<AgentStatusResponse>("GET", `/api/settings/agent/status${recheck ? "?recheck=true" : ""}`),
  setAgent: (patch: { provider?: AgentProvider; model?: string }) =>
    call<AppSettings>("PUT", "/api/settings/agent", patch),
```

- [ ] **Step 2: Run TypeScript typecheck to verify clean compile**

Run: `cd app && npm run build`
Expected: PASS (0 TypeScript errors)

- [ ] **Step 3: Commit**

```bash
git add app/src/api.ts
git commit -m "feat(app): add Sweep agent API types and client methods"
```

---

### Task 8: Build Settings → Sweep Agent UI & Adapt Sources/Schedule/CSS

**Files:**
- Modify: `app/src/settings.ts`
- Modify: `app/src/styles.css`

- [ ] **Step 1: Add lazy agent status state & helpers to `app/src/settings.ts`**

Add state right beside `teams` lazy-loading state:

```ts
let agentStatuses: Record<AgentProvider, AgentStatus> | null = null;
let agentStatusLoading = false;
let agentStatusError = "";

function loadAgentStatus(ctx: SettingsCtx, recheck = false) {
  agentStatusLoading = true;
  agentStatusError = "";
  ctx.rerender();
  api.agentStatus(recheck)
    .then((r) => { agentStatuses = r.statuses; })
    .catch((e) => { agentStatusError = e instanceof ApiError ? e.message : String(e); })
    .finally(() => { agentStatusLoading = false; ctx.rerender(); });
}

/** Short name of the active sweep agent ("Claude" or "Antigravity"). */
export function activeAgentName(): string {
  return data?.agent.short_name ?? "Claude";
}
```

- [ ] **Step 2: Add `agentSection(ctx)` card and register it in `settingsView` TOC right above `sources`**

1. In `settingsView`, insert `["agent", "Sweep agent", () => agentSection(ctx)]` right before `["sources", "Sources", () => sources(data!, ctx)]`.
2. In `sectionIcon`, return `"✦"` for `id === "agent"`.
3. Implement `agentSection(ctx)`:
   - Trigger `loadAgentStatus(ctx)` once on first render when `!agentStatuses && !agentStatusLoading && !agentStatusError`.
   - Render radio group (`role="radiogroup"`, `aria-label="Sweep agent"`, `.set-agents`) with arrow-key navigation across `data!.agent.options`:
     - Each option button has `.set-agent${active ? " on" : ""}${st && !st.installed ? " missing" : ""}`, agent mark (`C` / `A`), name, `.set-radio`, summary, and live status dot (`.set-dot.good` / `.warn` / `.bad`) + status detail (or `"Checking…"` while loading).
     - Clicking selects that provider via `save("agent", ctx, async () => { const s = await api.setAgent({ provider: opt.key }); await ctx.metaChanged(); return s; }, `${opt.name} selected for sweeps and background runs.`)`.
   - Render `.set-agent-bar` below the cards:
     - **Model** label + `setSelect("agent-model", "Model", curModel, modelOptions, (v) => save("agent-model", ctx, () => api.setAgent({ model: v }), "Model saved."))` where `modelOptions` uses `agentStatuses?.[provider]?.models` when loaded (falling back to `opt.models`, always including `curModel`).
     - Right-aligned source readiness summary when statuses are loaded (e.g., `"3 of 4 enabled sources ready"`).
   - Render contextual Morning Amber banner (`.banner.warn.set-agent-banner`) if:
     - active agent is not installed/ready (`st && !st.ready`), OR
     - any enabled source has `ready === false` under the active agent (with a **Jump to Sources ↓** `link-btn` that scrolls to `#set-sources`).
   - Card header right-side action: **Recheck** `link-btn` calling `loadAgentStatus(ctx, true)` (disabled while `agentStatusLoading`).

- [ ] **Step 3: Adapt `sources()`, `youSection()`, `openPrompt()`, and `scheduleSection()` in `app/src/settings.ts`**

1. In `sources(d, ctx)`:
   - Look up `srcSt = agentStatuses?.[d.agent.provider]?.sources?.[s.key]`.
   - If `on && srcSt && !srcSt.ready && srcSt.detail`, show an amber warning sub-line (`class: "set-sub set-warn"`) and disable the row's **Check now** button with `title: srcSt.detail`.
   - If `s.prompt?.custom && s.prompt.saved_for_agent && s.prompt.saved_for_agent !== d.agent.provider`, append a `set-custom set-stale` badge: `saved for ${s.prompt.saved_for_agent === "antigravity" ? "Antigravity" : "Claude"}`.
   - Footer action: show `link("Manage connectors in claude.ai ↗", CONNECTORS_URL, "ghost-btn small-btn")` when `d.agent.provider === "claude"`, and `h("span", { class: "set-sub set-agy-hint" }, "Manage Antigravity MCP & plugins with ", h("code", {}, "agy"), " → ", h("code", {}, "/mcp"))` when `d.agent.provider === "antigravity"`.
2. In `youSection`, `openPrompt`, `promptKind`, `promptWarnings`: replace hardcoded `"Claude"` with `activeAgentName()`.
3. In `scheduleSection`: when `data!.agent.provider === "antigravity"`, render a quiet sub-line: `"Antigravity runs don't report USD cost; the weekly cap only counts runs with a reported cost."`

- [ ] **Step 4: Add Morning Desk styles to `app/src/styles.css`**

Add right above `/* sources */` in `app/src/styles.css`:

```css
/* sweep agent */
.set-agents { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.set-agent { border: 1px solid var(--border); border-radius: 10px; padding: 11px 12px; background: var(--surface);
  color: var(--ink); font: inherit; text-align: left; cursor: pointer; display: flex; flex-direction: column; gap: 6px; }
.set-agent:hover { border-color: color-mix(in srgb, var(--accent) 45%, var(--border)); }
.set-agent.on { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 5%, var(--surface));
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 22%, transparent); }
.set-agent.missing:not(.on) { background: var(--surface-2); opacity: .78; }
.set-agent-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.set-agent-id { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; font-size: 13.5px; }
.set-agent-mark { width: 22px; height: 22px; border-radius: 6px; display: inline-flex; align-items: center; justify-content: center;
  font-size: 11px; font-weight: 700; flex: none; }
.set-agent-mark.am-claude { background: color-mix(in srgb, #a4551a 16%, var(--surface)); color: #a4551a; }
.set-agent-mark.am-antigravity { background: color-mix(in srgb, var(--accent) 14%, var(--surface)); color: var(--accent); }
.set-radio { width: 15px; height: 15px; border-radius: 50%; border: 1.5px solid var(--border);
  display: inline-flex; align-items: center; justify-content: center; flex: none; }
.set-agent.on .set-radio { border-color: var(--accent); }
.set-agent.on .set-radio::after { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--accent); }
.set-agent-status { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); }
.set-dot { width: 7px; height: 7px; border-radius: 50%; flex: none; background: var(--muted); }
.set-dot.good { background: var(--good); }
.set-dot.warn { background: var(--warn-ink); }
.set-dot.bad { background: var(--bad); }
.set-agent-bar { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border);
  display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; }
.set-agent-bar .set-agent-summary { margin-left: auto; }
.set-agent-banner { margin-top: 10px; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.set-agy-hint { display: inline-flex; align-items: center; gap: 4px; }
```

And inside `@container (max-width: 596px)` add:
```css
  .set-agents { grid-template-columns: 1fr; }
```

- [ ] **Step 5: Build and test the frontend**

Run: `cd app && npm test && npm run build`
Expected: PASS (all unit tests pass, TypeScript + Vite build clean)

- [ ] **Step 6: Commit**

```bash
git add app/src/settings.ts app/src/styles.css
git commit -m "feat(settings): add Sweep agent picker UI and Antigravity source status"
```

---

### Task 9: Update First-Run Setup (`setup.ts`) and App-Wide Agent Copy (`main.ts`, `insights.ts`)

**Files:**
- Modify: `app/src/setup.ts`
- Modify: `app/src/main.ts`
- Modify: `app/src/insights.ts`

- [ ] **Step 1: Update `app/src/setup.ts` so the required agent step supports Antigravity or Claude Code**

- Rename step `"claude"` display to `"Sweep agent"` (keeping `id: "claude"` or `"agent"`), with an inline agent picker (`Claude Code` | `Antigravity`) that calls `api.setAgent({ provider })` and reloads setup state.
- When `settings.agent.provider === "antigravity"`:
  - `mark` is `"ok"` if `s.antigravity?.ready` else `"todo"`.
  - `status` is `Ready (${s.antigravity.path}).` when installed, or `"Antigravity (agy) not found on this Mac."`
  - Body shows `Check again` and a hint to install `agy` or switch back to Claude Code.
- When `settings.agent.provider === "claude"`: keep exact existing Claude Code login/install body, plus the switch-to-Antigravity button.
- Update the Ready step copy from `"Finish the needed steps first: the Linear key, your team and Claude Code."` to `"Finish the needed steps first: the Linear key, your team and a sweep agent."`

- [ ] **Step 2: Update `app/src/main.ts` and `app/src/insights.ts` to use `agent_short_name`**

1. In `app/src/main.ts`:
   - Add helper: `const agentName = () => state.meta?.agent_short_name || "Claude";`
   - Update user-facing strings for background runs:
     - `Claude recommends ...` → `${agentName()} recommends ...`
     - `Claude recommended ...` → `${agentName()} recommended ...`
     - `Claude's recommendation` → `${agentName()}'s recommendation`
     - `Asking Claude…` → `Asking ${agentName()}…`
     - `Claude is wrapping up your day.` → `${agentName()} is wrapping up your day.`
     - `Claude is planning your day.` → `${agentName()} is planning your day.`
     - `Claude is writing a fresh note.` → `${agentName()} is writing a fresh note.`
     - `drafted by Claude` / `Back to Claude's draft` → `drafted by ${agentName()}` / `Back to ${agentName()}'s draft`
     - `Claude is on it…` / `h("span", { class: "who" }, agentName())` / redo tooltip.
2. In `app/src/insights.ts`:
   - Update the sweep cost tile tooltip from `"Claude Code's figure, at list price."` to `"Reported run cost (Claude Code at list price; Antigravity does not report USD cost)."`

- [ ] **Step 3: Run frontend tests and production build**

Run: `cd app && npm test && npm run build`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add app/src/setup.ts app/src/main.ts app/src/insights.ts
git commit -m "feat(app): support Antigravity in first-run setup and agent-aware UI copy"
```

---

### Task 10: Full Verification & Spec Audit

**Files:**
- Verify all modified files across `backend/` and `app/`

- [ ] **Step 1: Run complete backend test suite**

Run: `cd backend && .venv/bin/pytest -q`
Expected: ALL tests pass (0 failed)

- [ ] **Step 2: Run backend linter (if installed)**

Run: `cd backend && .venv/bin/ruff check src tests`
Expected: 0 errors (or fix any lint issues found)

- [ ] **Step 3: Run complete frontend test suite and production build**

Run: `cd app && npm test && npm run build`
Expected: ALL tests pass and Vite build succeeds cleanly

- [ ] **Step 4: Review git log and diff against spec**

Run: `git log -n 12 --oneline && git status -s`
Verify every item in `docs/superpowers/specs/2026-12-19-sweep-agent-antigravity-design.md` is implemented and tested, with no leftover temporary files or untracked debug artifacts.
