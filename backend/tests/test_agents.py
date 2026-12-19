import io
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from todohub import agents, calendar_block, claude_code, gmail_draft, start, sweep
from todohub.config import load_settings
from todohub.db import DB, now_iso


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
        "probe_agy_models",
        lambda s, timeout=8: (True, [{"value": "gemini-4-neon-medium", "label": "Gemini Neon (Medium)"}], ""),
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


def test_antigravity_permissions_sweep_read_only(tmp_path):
    cfg_dir = tmp_path / ".gemini" / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "linear": {"url": "https://mcp.linear.app/mcp"},
            "slack": {"command": "npx", "args": ["slack-mcp"]},
            "other": {"command": "npx", "args": ["other-mcp"]},
        }
    }))
    s = load_settings()
    s.agent = "antigravity"
    s.agy_slack_tools = ["slack_search_public_and_private", "slack_read_thread"]
    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(todohub_todo-db/*)" in perms["allow"]
    assert "command(gmail readonly)" in perms["allow"]
    assert "command(gcalendar readonly)" in perms["allow"]
    assert "mcp(slack/slack_search_public_and_private)" in perms["allow"]
    assert "mcp(slack/slack_read_thread)" in perms["allow"]
    assert "mcp(slack/*)" not in perms["allow"]
    assert "write_file(*)" in perms["deny"]
    assert "command(gmail mutate)" in perms["deny"]
    assert "command(gcalendar mutate)" in perms["deny"]
    assert "mcp(linear/*)" in perms["deny"]
    assert "mcp(other/*)" in perms["deny"]


def test_antigravity_permissions_introspects_mcp_tools(tmp_path, monkeypatch):
    cfg_dir = tmp_path / ".gemini" / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "slack": {"command": "npx", "args": ["slack-mcp"]},
        }
    }))
    s = load_settings()
    s.agent = "antigravity"
    s.agy_slack_tools = []
    monkeypatch.setattr(
        agents,
        "introspect_stdio_mcp_tools",
        lambda server_cfg, timeout=8.0: ["search_messages", "send_message", "mystery_op"],
    )
    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(slack/search_messages)" in perms["allow"]
    assert "mcp(slack/send_message)" in perms["deny"]
    assert "mcp(slack/mystery_op)" in perms["deny"]
    assert "mcp(slack/*)" not in perms["allow"]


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
    assert "mcp(*)" in draft["deny"]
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
            cmd,
            0,
            stdout=json.dumps({
                "conversation_id": "abc",
                "status": "SUCCESS",
                "response": "Added 2 candidates.",
                "num_turns": 4,
                "usage": {"total_tokens": 1200},
            }),
            stderr="",
        )

    monkeypatch.setattr(agents.subprocess, "run", fake_run)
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
    assert not seen["cwd"].exists()
    assert "Added 2 candidates." in log_path.read_text()


def test_invoke_antigravity_handles_missing_binary_and_timeout(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    s.agy_path = "missing-agy"
    s.log_dir.mkdir(parents=True, exist_ok=True)

    seen_cwds = []

    def raise_missing(cmd, cwd, **kwargs):
        seen_cwds.append(Path(cwd))
        raise FileNotFoundError("no such file")

    monkeypatch.setattr(agents.subprocess, "run", raise_missing)
    out_missing = agents.invoke_antigravity(
        s, run_id=10, prompt="Scan", log_path=s.log_dir / "missing.log", header="sweep 10",
    )
    assert out_missing["status"] == "error"
    assert "missing-agy" in (out_missing["error"] or "")
    assert len(seen_cwds) == 1 and not seen_cwds[0].exists()

    def raise_timeout(cmd, cwd, **kwargs):
        seen_cwds.append(Path(cwd))
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 1))

    monkeypatch.setattr(agents.subprocess, "run", raise_timeout)
    out_timeout = agents.invoke_antigravity(
        s, run_id=11, prompt="Scan", log_path=s.log_dir / "timeout.log", header="sweep 11",
    )
    assert out_timeout["status"] == "error"
    assert "timed out" in (out_timeout["error"] or "").lower()
    assert len(seen_cwds) == 2 and not seen_cwds[1].exists()


def test_run_antigravity_one_off_writes_files_and_records_run(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    seen = {}

    def fake_run(cmd, cwd, env, capture_output, text, timeout):
        seen["cwd"] = Path(cwd)
        seen["body"] = (Path(cwd) / "draft-body.txt").read_text()
        seen["has_plugin"] = (Path(cwd) / ".agents").exists()
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=json.dumps({
                "status": "SUCCESS",
                "response": "https://mail.google.com/mail/u/0/#drafts/r123",
                "num_turns": 2,
            }),
            stderr="",
        )

    monkeypatch.setattr(agents.subprocess, "run", fake_run)
    res = agents.run_one_off(s, "draft", "Create draft", 60, "draft", files={"draft-body.txt": "Line 1\nLine 2"})
    assert seen["body"] == "Line 1\nLine 2"
    assert seen["has_plugin"] is False
    assert not seen["cwd"].exists()
    assert "https://mail.google.com/mail/u/0/#drafts/r123" in res["result"]

    db = DB(s.db_path)
    runs = db.list_runs()
    assert len(runs) == 1
    assert runs[0]["trigger"] == "draft"
    assert runs[0]["status"] == "ok"
    assert runs[0]["num_turns"] == 2
    assert runs[0]["cost_usd"] is None


def test_skip_missing_sources_for_antigravity(tmp_home, tmp_path, monkeypatch):
    cfg_dir = tmp_path / ".gemini" / "config"
    (cfg_dir / "plugins" / "gmail").mkdir(parents=True)
    (cfg_dir / "plugins" / "gmail" / "plugin.json").write_text('{"name": "gmail"}')
    (cfg_dir / "mcp_config.json").write_text(json.dumps({"mcpServers": {}}))

    monkeypatch.setattr(agents, "find_agy", lambda _: "/usr/local/bin/agy")
    monkeypatch.setattr(
        agents,
        "list_agy_models",
        lambda _: pytest.fail("skip_missing_sources should not run agy models"),
    )

    s = load_settings()
    s.agent = "antigravity"
    s.grain_tools = []
    s.calendar_tools = []
    s.hubspot_tools = []

    db = DB(s.db_path)
    run_id = db.start_run("manual", now_iso())
    updated_settings, missing = agents.skip_missing_sources(s, db, run_id, cfg_dir=cfg_dir)

    assert "slack" in missing
    assert "gmail" not in missing
    assert updated_settings.slack_tools == []
    assert updated_settings.gmail_tools == s.gmail_tools

    run = db.get_run(run_id, with_sources=True)
    by_source = {src["source"]: src for src in run["sources"]}
    assert "slack" in by_source
    assert by_source["slack"]["ok"] is False
    assert "slack" in (by_source["slack"]["detail"] or "").lower()
    assert "gmail" not in by_source


def test_introspect_stdio_mcp_tools_real_stdio_and_edge_cases(tmp_path, monkeypatch):
    # Non-command / HTTP server config returns [].
    assert agents.introspect_stdio_mcp_tools({"url": "https://example.com/mcp"}) == []
    assert agents.introspect_stdio_mcp_tools({}) == []

    # Real tiny python stdio MCP server that keeps stdin open and exits only after responding or on EOF.
    server_script = tmp_path / "mcp_server.py"
    server_script.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    msg = json.loads(line)\n"
        "    if msg.get('id') == 1:\n"
        "        print(json.dumps({'jsonrpc': '2.0', 'id': 1, 'result': {}}), flush=True)\n"
        "    elif msg.get('id') == 2:\n"
        "        print('123', flush=True)\n"
        "        print(json.dumps({'jsonrpc': '2.0', 'id': 2, 'result': {'tools': [{'name': 'list_channels'}, {'name': 42}, 'bad']}}), flush=True)\n"
    )
    tools = agents.introspect_stdio_mcp_tools({"command": sys.executable, "args": [str(server_script)]}, timeout=5.0)
    assert tools == ["list_channels"]

    # Fake Popen returning non-dict JSON stdout line followed by non-list tools.
    class FakeProc:
        def __init__(self, stdout_text):
            self.stdin = io.StringIO()
            self.stdout = io.StringIO(stdout_text)
            self.stderr = io.StringIO()
            self._rc = None

        def poll(self):
            return self._rc

        def terminate(self):
            self._rc = 0

        def kill(self):
            self._rc = -9

        def wait(self, timeout=None):
            self._rc = 0 if self._rc is None else self._rc
            return self._rc

    monkeypatch.setattr(
        agents.subprocess,
        "Popen",
        lambda *a, **kw: FakeProc('["not-a-dict"]\n' + json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"tools": "bad"}}) + "\n"),
    )
    assert agents.introspect_stdio_mcp_tools({"command": "fake-mcp"}) == []


def test_write_workspace_files_rejects_traversal_and_cleans_up_on_failure(tmp_home):
    s = load_settings()
    s.sweep_dir.mkdir(parents=True, exist_ok=True)
    before = set(s.sweep_dir.iterdir())

    for bad_path in ("../escape.txt", "/abs/path.txt", "", "."):
        with pytest.raises(ValueError):
            agents._prepare_agy_workspace(s, run_id=99, kind="draft", files={bad_path: "x"})

    assert set(s.sweep_dir.iterdir()) == before

    # Unknown kind also triggers cleanup.
    with pytest.raises(ValueError, match="Unknown Antigravity run kind"):
        agents._prepare_agy_workspace(s, run_id=100, kind="bogus")

    assert set(s.sweep_dir.iterdir()) == before


def test_parse_agy_json_failure_modes():
    norm, err = agents.parse_agy_json("not json", 1, "boom stderr")
    assert norm == {}
    assert "without JSON output" in err and "boom stderr" in err

    norm, err = agents.parse_agy_json("[1, 2]", 0, "")
    assert norm == {}
    assert "unexpected JSON" in err

    norm, err = agents.parse_agy_json(json.dumps({"status": "SUCCESS", "response": "ok"}), 2, "bad exit")
    assert norm["result"] == "ok"
    assert "SUCCESS" in err

    norm, err = agents.parse_agy_json(json.dumps({"status": "ERROR", "response": "rate limit"}), 0, "")
    assert "ERROR" in err and "rate limit" in err

    norm, err = agents.parse_agy_json(json.dumps({"status": "SUCCESS", "is_error": True, "response": "failed"}), 0, "")
    assert "failed" in err

    norm, err = agents.parse_agy_json(json.dumps({"status": "SUCCESS", "error": "permission denied"}), 0, "")
    assert "permission denied" in err


def test_run_one_off_error_fast_model_and_claude_delegation(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    seen_cmds = []
    seen_cwds = []

    def fake_name_run(cmd, cwd, **kwargs):
        seen_cmds.append(cmd)
        seen_cwds.append(Path(cwd))
        return subprocess.CompletedProcess(
            cmd, 0, stdout=json.dumps({"status": "SUCCESS", "response": "login-fix", "num_turns": 1}), stderr="",
        )

    monkeypatch.setattr(agents.subprocess, "run", fake_name_run)
    res = agents.run_one_off(s, "name", "Name this", 15, "name")
    assert res["result"] == "login-fix"
    assert seen_cmds[0][seen_cmds[0].index("--model") + 1] == agents.AGY_FAST_MODEL
    assert not seen_cwds[0].exists()

    # Antigravity error path records status="error" in DB and cleans up workspace.
    def fake_fail_run(cmd, cwd, **kwargs):
        seen_cwds.append(Path(cwd))
        return subprocess.CompletedProcess(
            cmd, 0, stdout=json.dumps({"status": "ERROR", "error": "quota exceeded", "num_turns": 1}), stderr="",
        )

    monkeypatch.setattr(agents.subprocess, "run", fake_fail_run)
    with pytest.raises(agents.AgentError, match="quota exceeded"):
        agents.run_one_off(s, "block", "Block time", 30, "block")
    assert not seen_cwds[1].exists()

    db = DB(s.db_path)
    runs = db.list_runs()
    assert runs[0]["trigger"] == "block"
    assert runs[0]["status"] == "error"
    assert "quota exceeded" in (runs[0]["error"] or "")

    # Claude delegation wraps ClaudeCodeError -> AgentError.
    s_claude = load_settings()
    s_claude.agent = "claude"

    def raise_claude_err(*args, **kwargs):
        raise sweep.ClaudeCodeError("claude exploded")

    monkeypatch.setattr(sweep, "run_claude_code", raise_claude_err)
    with pytest.raises(agents.AgentError, match="claude exploded"):
        agents.run_one_off(s_claude, "name", "Name", 15, "name", claude_cmd=["claude", "-p", "x"])


def test_antigravity_permissions_empty_discovery_unknown_kind_and_flat_gcalendar(tmp_path, monkeypatch):
    cfg_dir = tmp_path / ".gemini" / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "slack": {"url": "https://remote.slack.example/mcp"},
        }
    }))
    s = load_settings()
    s.agent = "antigravity"
    s.agy_slack_tools = []
    s.extra_denied_servers = [" mcp__custom__tool/ ", "   ", "/"]
    monkeypatch.setattr(agents, "introspect_stdio_mcp_tools", lambda server_cfg, timeout=8.0: [])

    # Remote Slack server with default settings gets built-in read-only tools, never blind wildcard.
    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(slack/slack_search_public_and_private)" in perms["allow"]
    assert "mcp(slack/*)" not in perms["allow"]
    assert "command(gcalendar create)" in perms["deny"]
    assert "command(gcalendar focus-time)" in perms["deny"]
    assert "mcp(custom/tool)" in perms["deny"]

    # When Slack is turned off, the remote server is explicitly denied.
    s.slack_tools = []
    perms_off = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(slack/*)" in perms_off["deny"]
    assert "mcp(slack/*)" not in perms_off["allow"]

    block = agents.antigravity_permissions(s, kind="block", cfg_dir=cfg_dir)
    assert "command(gcalendar create)" in block["deny"]
    assert "command(gcalendar mutate workloc-set)" in block["deny"]

    draft = agents.antigravity_permissions(s, kind="draft", cfg_dir=cfg_dir)
    assert "command(gmail mutate archive)" in draft["deny"]
    assert "command(gmail mutate update-draft)" in draft["deny"]

    with pytest.raises(ValueError, match="Unknown Antigravity run kind"):
        agents.antigravity_permissions(s, kind="unknown", cfg_dir=cfg_dir)


def test_block_time_uses_antigravity_focus_time(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    seen = {}

    def fake_one_off(settings, kind, prompt, timeout, trigger, **kwargs):
        seen["kind"] = kind
        seen["prompt"] = prompt
        seen["timeout"] = timeout
        seen["trigger"] = trigger
        return {
            "result": (
                "Description https://linear.app/x/issue/ENG-1 "
                "Created: https://www.google.com/calendar/event?eid=xyz"
            )
        }

    monkeypatch.setattr(agents, "run_one_off", fake_one_off)
    link = calendar_block.block_time(
        s,
        "Ship feature",
        "https://linear.app/x/issue/ENG-1",
        datetime(2026, 12, 19, 10, 0),
        45,
    )
    assert seen["kind"] == "block"
    assert 'gcalendar mutate focus-time "Focus: Ship feature" --start' in seen["prompt"]
    assert "--summary" not in seen["prompt"]
    assert "gcalendar readonly" not in seen["prompt"]
    assert link == "https://www.google.com/calendar/event?eid=xyz"

    monkeypatch.setattr(
        agents,
        "run_one_off",
        lambda *a, **kw: {"result": "Echoed https://linear.app/x/issue/ENG-1"},
    )
    assert calendar_block.block_time(
        s,
        "Ship feature",
        "https://linear.app/x/issue/ENG-1",
        datetime(2026, 12, 19, 10, 0),
        45,
    ) is None

    def fail_one_off(*args, **kwargs):
        raise agents.AgentError("agy calendar failed")

    monkeypatch.setattr(agents, "run_one_off", fail_one_off)
    with pytest.raises(calendar_block.BlockError, match="agy calendar failed"):
        calendar_block.block_time(
            s,
            "Ship feature",
            "https://linear.app/x/issue/ENG-1",
            datetime(2026, 12, 19, 10, 0),
            45,
        )


def test_save_reply_draft_uses_antigravity_body_file_and_accepts_draft_id(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    s.gmail_account = "ada@example.com"
    seen = {}

    def fake_one_off_id(settings, kind, prompt, timeout, trigger, **kwargs):
        seen["kind"] = kind
        seen["prompt"] = prompt
        seen["files"] = kwargs.get("files")
        return {"result": "Draft ID: r-987654321"}

    monkeypatch.setattr(agents, "run_one_off", fake_one_off_id)
    url = gmail_draft.save_reply_draft(s, "msg123456", "Thanks!\nWill send tomorrow.")
    assert seen["kind"] == "draft"
    assert "--body-file ./draft-body.txt" in seen["prompt"]
    assert "gmail readonly" not in seen["prompt"]
    assert seen["files"] == {"draft-body.txt": "Thanks!\nWill send tomorrow."}
    assert url == "https://mail.google.com/mail/u/ada@example.com/#drafts"

    monkeypatch.setattr(
        agents,
        "run_one_off",
        lambda *a, **kw: {"result": "Saved at https://mail.google.com/mail/u/ada@example.com/#drafts/r999"},
    )
    direct_url = gmail_draft.save_reply_draft(s, "msg123456", "Thanks!\nWill send tomorrow.")
    assert direct_url == "https://mail.google.com/mail/u/ada@example.com/#drafts/r999"

    for bad_reply in ("No draft created", "Request refused: not authenticated", "No draft id returned", "Error: draft id missing"):
        assert gmail_draft.DRAFT_ID_RE.search(bad_reply) is None
        monkeypatch.setattr(agents, "run_one_off", lambda *a, _r=bad_reply, **kw: {"result": _r})
        with pytest.raises(gmail_draft.DraftError, match="gmail plugin"):
            gmail_draft.save_reply_draft(s, "msg123456", "Thanks!\nWill send tomorrow.")

    with pytest.raises(gmail_draft.DraftError, match="Gmail message id"):
        gmail_draft.save_reply_draft(s, "-flag123", "Thanks!")

    def fail_one_off(*args, **kwargs):
        raise agents.AgentError("agy draft failed")

    monkeypatch.setattr(agents, "run_one_off", fail_one_off)
    with pytest.raises(gmail_draft.DraftError, match="agy draft failed"):
        gmail_draft.save_reply_draft(s, "msg123456", "Thanks!\nWill send tomorrow.")


def test_claude_name_uses_antigravity_fast_model(tmp_home, monkeypatch):
    s = load_settings()
    s.agent = "antigravity"
    seen = {}

    def fake_one_off(settings, kind, prompt, timeout, trigger, **kwargs):
        seen["kind"] = kind
        seen["prompt"] = prompt
        return {"result": "invoice-totals"}

    monkeypatch.setattr(agents, "run_one_off", fake_one_off)
    assert start.claude_name(s, "ENG-42", "Fix invoice totals") == "eng-42-invoice-totals"
    assert seen["kind"] == "name"

    def fail_one_off(*args, **kwargs):
        raise agents.AgentError("agy name failed")

    monkeypatch.setattr(agents, "run_one_off", fail_one_off)
    assert start.claude_name(s, "ENG-42", "Fix invoice totals") == "eng-42"


def test_antigravity_permissions_deny_enabled_plugin_mcp_servers_only(tmp_path):
    cfg_dir = tmp_path / ".gemini" / "config"
    (cfg_dir / "plugins" / "data-agent-kit").mkdir(parents=True)
    (cfg_dir / "plugins" / "data-agent-kit" / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "dak-bigquery": {"command": "bq-mcp"},
            "dak-gcs": {"url": "https://gcs.example/mcp"},
        }
    }))
    (cfg_dir / "plugins" / "cloudsql-helper").mkdir(parents=True)
    (cfg_dir / "plugins" / "cloudsql-helper" / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {"cloudsql": {"command": "sql-mcp"}}
    }))
    (cfg_dir / "plugins" / "disabled-plugin").mkdir(parents=True)
    (cfg_dir / "plugins" / "disabled-plugin" / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {"secret": {"command": "secret-mcp"}}
    }))
    (cfg_dir / "plugins" / "gmail").mkdir(parents=True)
    (cfg_dir / "plugins" / "gmail" / "plugin.json").write_text('{"name": "gmail"}')
    (cfg_dir / "config.json").write_text(json.dumps({
        "plugins": {
            "cloudsql-helper": {"enabled": True},
            "disabled-plugin": {"enabled": False},
        }
    }))
    (cfg_dir / "mcp_config.json").write_text(json.dumps({"mcpServers": {}}))

    assert agents.configured_agy_plugin_mcp_servers(cfg_dir) == [
        "cloudsql-helper_cloudsql",
        "data-agent-kit_dak-bigquery",
        "data-agent-kit_dak-gcs",
    ]

    s = load_settings()
    s.agent = "antigravity"
    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(data-agent-kit_dak-bigquery/*)" in perms["deny"]
    assert "mcp(data-agent-kit_dak-gcs/*)" in perms["deny"]
    assert "mcp(cloudsql-helper_cloudsql/*)" in perms["deny"]
    assert "mcp(disabled-plugin_secret/*)" not in perms["deny"]


def test_antigravity_permissions_rejects_wildcards_in_explicit_tools(tmp_path, monkeypatch):
    cfg_dir = tmp_path / ".gemini" / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "slack": {"url": "https://remote.slack.example/mcp"},
        }
    }))
    s = load_settings()
    s.agent = "antigravity"
    s.agy_slack_tools = ["*", "slack/*", "bad tool", ""]
    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert not any(rule.startswith("mcp(slack/") for rule in perms["allow"])
    assert "mcp(slack/*)" in perms["deny"]

    s.agy_slack_tools = ["*", "slack_read_thread", "foo/bar", "bad tool", ""]
    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(slack/slack_read_thread)" in perms["allow"]
    assert "mcp(slack/*)" not in perms["allow"]
    assert "mcp(slack/foo/bar)" not in perms["allow"]
    assert "mcp(slack/bad tool)" not in perms["allow"]
    assert "mcp(slack/*)" not in perms["deny"]

    # Stdio server with explicit allowlist also denies any introspected tool outside the explicit list.
    (cfg_dir / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "slack": {"command": "npx", "args": ["slack-mcp"]},
        }
    }))
    monkeypatch.setattr(
        agents,
        "introspect_stdio_mcp_tools",
        lambda server_cfg, timeout=8.0: ["slack_read_thread", "slack_list_channels", "slack_send_message"],
    )
    s.agy_slack_tools = ["*", "slack_read_thread"]
    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(slack/slack_read_thread)" in perms["allow"]
    assert "mcp(slack/*)" not in perms["allow"]
    assert "mcp(slack/slack_list_channels)" in perms["deny"]
    assert "mcp(slack/slack_send_message)" in perms["deny"]


def test_check_antigravity_status_and_client_rule_remote_mcp(tmp_path, monkeypatch):
    cfg_dir = tmp_path / ".gemini" / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {
            "slack": {"url": "https://mcp.slack.com/mcp"},
            "grain": {"url": "https://api.grain.com/_/mcp"},
            "hubspot": {"url": "https://mcp.hubspot.com"},
        }
    }))
    monkeypatch.setattr(agents, "find_agy", lambda s: "/Users/test/.local/bin/agy")

    s = load_settings()
    s.agent = "antigravity"
    s.agy_slack_tools = []
    s.agy_grain_tools = []
    s.agy_hubspot_tools = []

    # Built-in read-only defaults work out-of-the-box for remote Slack, Grain, and HubSpot MCP servers
    # with zero config.toml edits, and never emit blind mcp(server/*) allow rules.
    st = agents.check_antigravity_status(s, cfg_dir=cfg_dir, include_models=False)
    for src in ("slack", "grain", "hubspot"):
        assert st["sources"][src]["ready"] is True
        assert st["sources"][src]["server"] == src
        assert st["sources"][src]["detail"] is None
        assert agents.is_agy_mcp_source_ready(src, s, cfg_dir=cfg_dir) is True

    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(slack/slack_search_public_and_private)" in perms["allow"]
    assert "mcp(grain/list_attended_meetings)" in perms["allow"]
    assert "mcp(grain/resolve_urls)" in perms["allow"]
    assert "mcp(hubspot/search_crm_objects)" in perms["allow"]
    assert "mcp(hubspot/discover_hubspot_schema)" in perms["allow"]
    for src in ("slack", "grain", "hubspot"):
        assert f"mcp({src}/*)" not in perms["allow"]
        assert f"mcp({src}/*)" not in perms["deny"]

    # When Antigravity's local MCP schema cache exists, TodoHub discovers every real tool on the server,
    # allows read-only & built-in safe tools, and explicitly denies write tools.
    cache_dir = tmp_path / ".gemini" / "antigravity-cli" / "mcp" / "grain"
    cache_dir.mkdir(parents=True)
    for tool_name in ("list_attended_meetings", "resolve_urls", "delete_meeting"):
        (cache_dir / f"{tool_name}.json").write_text(json.dumps({"name": tool_name}))
    perms_cached = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(grain/list_attended_meetings)" in perms_cached["allow"]
    assert "mcp(grain/resolve_urls)" in perms_cached["allow"]
    assert "mcp(grain/delete_meeting)" in perms_cached["deny"]

    # Wildcard-only explicit override still fails closed (never allows blind wildcard).
    s.agy_slack_tools = ["*"]
    st = agents.check_antigravity_status(s, cfg_dir=cfg_dir, include_models=False)
    assert st["sources"]["slack"]["ready"] is False
    assert "agy_slack_tools" in (st["sources"]["slack"]["detail"] or "")

    # Explicit override narrows to that exact list and denies other cached tools.
    s.agy_grain_tools = ["list_attended_meetings"]
    perms_override = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir)
    assert "mcp(grain/list_attended_meetings)" in perms_override["allow"]
    assert "mcp(grain/resolve_urls)" in perms_override["deny"]
    assert "mcp(grain/delete_meeting)" in perms_override["deny"]

    monkeypatch.setattr(
        agents,
        "configured_agy_mcp_servers",
        lambda cfg_dir=None: {"hubspot": {"url": "https://mcp.hubspot.com"}},
    )
    assert "search_crm_objects" in sweep.client_rule(s)
    s.agy_hubspot_tools = ["*"]
    assert "search_crm_objects" not in sweep.client_rule(s)


def test_check_antigravity_status_signed_out_marks_not_ready(tmp_path, monkeypatch):
    s = load_settings()
    monkeypatch.setattr(agents, "find_agy", lambda _: "/Users/test/.local/bin/agy")
    monkeypatch.setattr(
        agents.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Error: not authenticated, run agy login"),
    )
    st = agents.check_antigravity_status(s, cfg_dir=tmp_path / "empty")
    assert st["installed"] is True
    assert st["ready"] is False
    assert "signed out" in st["detail"].lower()


def test_agy_path_expands_tilde(tmp_path, monkeypatch):
    fake_home = tmp_path / "home_dir"
    bin_dir = fake_home / ".local" / "bin"
    bin_dir.mkdir(parents=True)
    agy_bin = bin_dir / "agy"
    agy_bin.write_text("#!/bin/sh\nexit 0\n")
    agy_bin.chmod(0o755)
    monkeypatch.setenv("HOME", str(fake_home))

    s = load_settings()
    s.agy_path = "~/.local/bin/agy"
    assert agents.find_agy(s) == str(agy_bin)
    cmd = agents.antigravity_command(s, "hi", tmp_path / "s.json", 30)
    assert cmd[0] == str(agy_bin)


def test_plugin_json_disabled_respected(tmp_path, monkeypatch):
    cfg_dir = tmp_path / ".gemini" / "config"
    for name, body in (
        ("gmail", {"name": "gmail", "disabled": True}),
        ("gcalendar", {"name": "gcalendar", "disabled": True}),
        ("extra-off", {"name": "extra-off", "disabled": True}),
    ):
        d = cfg_dir / "plugins" / name
        d.mkdir(parents=True)
        (d / "plugin.json").write_text(json.dumps(body))
    (cfg_dir / "plugins" / "extra-off" / "mcp_config.json").write_text(json.dumps({"mcpServers": {"db": {"command": "x"}}}))
    # config.json overrides gcalendar back on, leaves gmail and extra-off at their plugin.json defaults
    (cfg_dir / "config.json").write_text(json.dumps({"plugins": {"gcalendar": {"enabled": True}}}))
    monkeypatch.setattr(agents, "find_agy", lambda _: "/usr/local/bin/agy")

    s = load_settings()
    st = agents.check_antigravity_status(s, cfg_dir=cfg_dir, include_models=False)
    assert st["sources"]["gmail"]["ready"] is False
    assert "disabled" in (st["sources"]["gmail"]["detail"] or "").lower()
    assert st["sources"]["calendar"]["ready"] is True
    assert agents.configured_agy_plugin_mcp_servers(cfg_dir) == []


def test_antigravity_permissions_skip_source_mcps_and_strip_stdio_type(tmp_path, tmp_home, monkeypatch):
    cfg_dir = tmp_path / ".gemini" / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "mcp_config.json").write_text(json.dumps({
        "mcpServers": {"slack": {"command": "npx", "args": ["slack-mcp"]}},
    }))
    called = []
    monkeypatch.setattr(agents, "introspect_stdio_mcp_tools", lambda *a, **kw: called.append(1) or ["search_messages"])

    s = load_settings()
    s.agent = "antigravity"
    perms = agents.antigravity_permissions(s, kind="sweep", cfg_dir=cfg_dir, include_source_mcps=False)
    assert called == []
    assert "mcp(slack/*)" in perms["deny"]
    assert "command(gmail)" in perms["deny"]
    assert "mcp(todohub_todo-db/*)" in perms["allow"]

    run_dir, _ = agents._prepare_agy_workspace(s, 7, "sweep", cfg_dir=cfg_dir, include_source_mcps=False)
    try:
        mcp = json.loads((run_dir / ".agents" / "plugins" / "todohub" / "mcp_config.json").read_text())
        assert "type" not in mcp["mcpServers"]["todo-db"]
        assert "command" in mcp["mcpServers"]["todo-db"]
    finally:
        import shutil as _sh
        _sh.rmtree(run_dir, ignore_errors=True)
