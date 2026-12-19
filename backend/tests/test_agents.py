import json
import subprocess

from todohub import agents, claude_code
from todohub.config import load_settings


def test_parse_agy_models_output():
    raw = (
        "\r\x1b[2K\u280b Fetching available models...\r"
        "\x1b[32mgemini-4-neon-high\x1b[0m            Gemini Neon (High)\n"
        "gemini-4-neon-medium          Gemini Neon (Medium)\n"
        "gemini-4-neon-high            Gemini Neon (High)\n"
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


def test_agent_options_includes_custom_models_without_mutating_defaults():
    claude_before = list(agents.CLAUDE_MODELS)
    agy_before = list(agents.FALLBACK_AGY_MODELS)

    s = load_settings()
    s.model = "custom-claude-model"
    s.agy_model = "custom-agy-model"

    opts = {entry["key"]: entry for entry in agents.agent_options(s)}
    assert {"value": "custom-claude-model", "label": "custom-claude-model"} in opts["claude"]["models"]
    assert {"value": "custom-agy-model", "label": "custom-agy-model"} in opts["antigravity"]["models"]
    assert agents.CLAUDE_MODELS == claude_before
    assert agents.FALLBACK_AGY_MODELS == agy_before


def test_list_agy_models_success_and_fallbacks(monkeypatch, caplog):
    s = load_settings()
    monkeypatch.setattr(agents, "find_agy", lambda _: "/custom/bin/agy")

    seen_cmds = []

    def ok_run(cmd, **kwargs):
        seen_cmds.append(cmd)
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout="gemini-custom-1  Gemini Custom 1\n",
            stderr="",
        )

    monkeypatch.setattr(agents.subprocess, "run", ok_run)
    assert agents.list_agy_models(s) == [{"value": "gemini-custom-1", "label": "Gemini Custom 1"}]
    assert seen_cmds == [["/custom/bin/agy", "models"]]

    monkeypatch.setattr(
        agents.subprocess,
        "run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom"),
    )
    with caplog.at_level("WARNING"):
        assert agents.list_agy_models(s) == agents.FALLBACK_AGY_MODELS
    assert "exited with 1" in caplog.text

    def raise_timeout(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 8)

    monkeypatch.setattr(agents.subprocess, "run", raise_timeout)
    caplog.clear()
    with caplog.at_level("WARNING"):
        assert agents.list_agy_models(s) == agents.FALLBACK_AGY_MODELS
    assert "Failed to list Antigravity models" in caplog.text

    def raise_oserror(cmd, **kwargs):
        raise OSError("no exec")

    monkeypatch.setattr(agents.subprocess, "run", raise_oserror)
    assert agents.list_agy_models(s) == agents.FALLBACK_AGY_MODELS

    monkeypatch.setattr(agents, "find_agy", lambda _: None)
    assert agents.list_agy_models(s) == agents.FALLBACK_AGY_MODELS


def test_match_agy_mcp_server():
    s = load_settings()
    servers = {
        "slack-dev": {},
        "Slack": {},
        "slacker": {},
        "company-grain-mcp": {},
    }
    assert agents.match_agy_mcp_server("slack", s, servers) == "Slack"
    assert agents.match_agy_mcp_server("SLACK", s, servers) == "Slack"
    assert agents.match_agy_mcp_server("grain", s, servers) == "company-grain-mcp"
    assert agents.match_agy_mcp_server("slack", s, {"slacker": {}}) is None

    s.agy_mcp_servers = {"slack": "slack-dev"}
    assert agents.match_agy_mcp_server("slack", s, servers) == "slack-dev"

    s.agy_mcp_servers = {"slack": "missing-server"}
    assert agents.match_agy_mcp_server("slack", s, servers) is None


def test_check_claude_status(monkeypatch):
    s = load_settings()

    monkeypatch.setattr(claude_code, "find_claude", lambda _: None)
    missing = agents.check_claude_status(s)
    assert missing["installed"] is False
    assert missing["ready"] is False
    assert "not found" in missing["detail"].lower()

    monkeypatch.setattr(claude_code, "find_claude", lambda _: "/Users/test/.local/bin/claude")
    monkeypatch.setattr(claude_code, "auth_status", lambda _: {"loggedIn": False})
    signed_out = agents.check_claude_status(s)
    assert signed_out["installed"] is True
    assert signed_out["ready"] is False
    assert "signed out" in signed_out["detail"].lower()

    monkeypatch.setattr(
        claude_code,
        "auth_status",
        lambda _: {"loggedIn": True, "email": "ada@example.com", "orgName": "Analytical Engine"},
    )
    signed_in = agents.check_claude_status(s)
    assert signed_in["installed"] is True
    assert signed_in["ready"] is True
    assert signed_in["email"] == "ada@example.com"
    assert signed_in["org"] == "Analytical Engine"
    assert "ada@example.com" in signed_in["detail"]
    assert signed_in["sources"]["gmail"]["via"] == "Gmail · claude.ai connector"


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
    monkeypatch.setattr(
        agents,
        "list_agy_models",
        lambda s: [{"value": "gemini-4-neon-medium", "label": "Gemini Neon (Medium)"}],
    )

    s = load_settings()
    st = agents.check_antigravity_status(s, cfg_dir=gemini)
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


def test_check_antigravity_status_missing_plugins_and_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "find_agy", lambda s: None)
    s = load_settings()
    s.agy_model = "custom-saved-model"
    st = agents.check_antigravity_status(s, cfg_dir=tmp_path / "missing")
    assert st["installed"] is False
    assert st["ready"] is False
    assert "not found" in st["detail"].lower()
    assert {"value": "custom-saved-model", "label": "custom-saved-model"} in st["models"]
    assert st["sources"]["gmail"]["ready"] is False
    assert "not installed" in (st["sources"]["gmail"]["detail"] or "").lower()
    assert st["sources"]["calendar"]["ready"] is False
    assert "not installed" in (st["sources"]["calendar"]["detail"] or "").lower()


def test_source_via_for_agent():
    assert agents.source_via("claude", "gmail") == "Gmail · claude.ai connector"
    assert agents.source_via("antigravity", "gmail") == "Gmail · Antigravity plugin (readonly)"
    assert agents.source_via("antigravity", "calendar") == "Google Calendar · Antigravity plugin (readonly)"
    assert agents.source_via("antigravity", "slack") == "Antigravity MCP"
    assert agents.source_via("antigravity", "linear") == "Linear API"
    assert agents.source_via("antigravity", "github") == "gh command"
