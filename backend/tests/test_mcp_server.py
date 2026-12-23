import asyncio

import pytest
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from todohub import mcp_server


def test_validation_errors_reach_claude_with_their_message():
    """An anticipated ToolError keeps its message; a crash would only say 'Error executing tool'."""
    async def go():
        return await mcp_server.server.call_tool("add_candidate", {
            "source": "grain", "source_id": "m-1", "title": "Send deck", "signal": "action_item",
            "why": "w", "excerpt": "e", "source_url": "",
        })

    with pytest.raises(ToolError, match="resolve_urls") as info:
        asyncio.run(go())
    assert not isinstance(info.value, UnexpectedToolError)


def test_schema_requires_source_url_and_types_links():
    tools = {t.name: t for t in asyncio.run(mcp_server.server.list_tools())}
    schema = tools["add_candidate"].input_schema
    assert "source_url" in schema["required"]
    assert {"links", "steps", "subtasks"} <= set(schema["properties"])


def test_add_candidate_stores_the_steps(monkeypatch):
    monkeypatch.setattr(mcp_server, "_db", None)        # open this test's TODOHUB_HOME
    asyncio.run(mcp_server.server.call_tool("add_candidate", {
        "source": "slack", "source_id": "C1:1.0", "title": "Send Sam the Q1 review deck", "signal": "ask",
        "why": "w", "excerpt": "e", "source_url": "https://example.slack.com/archives/C1/p10",
        "steps": ["Outline the deck", "Add the Q1 numbers"],
    }))
    [c] = mcp_server._get_db().list_candidates()
    assert c["steps"] == ["Outline the deck", "Add the Q1 numbers"]


def test_add_candidate_takes_an_open_milestone_of_the_project(monkeypatch):
    monkeypatch.setattr(mcp_server, "_db", None)
    db = mcp_server._get_db()
    db.set_meta("projects", ["Globex"])
    db.set_meta("milestones", {"Globex": [
        {"id": "m-beta", "name": "Beta", "target_date": None, "progress": 0, "done": False, "next": True}]})
    asyncio.run(mcp_server.server.call_tool("add_candidate", {
        "source": "slack", "source_id": "C1:1.0", "title": "Send Sam the Q1 review deck", "signal": "ask",
        "why": "w", "excerpt": "e", "source_url": "https://example.slack.com/archives/C1/p10",
        "project": "Globex", "milestone": "beta",
    }))
    [c] = mcp_server._get_db().list_candidates()
    assert c["milestone"] == "Beta"


def test_hubspot_is_a_source_for_every_tool():
    tools = {t.name: t for t in asyncio.run(mcp_server.server.list_tools())}
    for name in ("is_seen", "mark_seen", "add_candidate", "propose_close", "propose_update", "report_source_status"):
        assert "hubspot" in tools[name].input_schema["properties"]["source"]["enum"], name
    assert set(tools["propose_followup"].input_schema["properties"]["source"]["enum"]) == {"slack", "gmail"}


def test_add_candidate_stops_at_the_card_limit_of_config_toml(monkeypatch, tmp_home):
    from todohub.config import load_settings
    from todohub.db import CARD_LIMIT_DETAIL
    load_settings()                                            # writes a new config.toml
    cfg = tmp_home / "config.toml"
    cfg.write_text(cfg.read_text().replace("max_cards = 15", "max_cards = 1"))
    monkeypatch.setattr(mcp_server, "_db", None)
    db = mcp_server._get_db()
    run = db.start_run("schedule", "2026-12-06T10:00:00+00:00")
    monkeypatch.setenv("TODOHUB_RUN_ID", str(run))
    for n in range(2):
        asyncio.run(mcp_server.server.call_tool("add_candidate", {
            "source": "slack", "source_id": f"C1:{n}.0", "title": f"Ask {n}", "signal": "ask",
            "why": "w", "excerpt": "e", "source_url": f"https://example.slack.com/archives/C1/p{n}"}))
    assert db.count_candidates_for_run(run) == 1 and db.has_hit_card_limit(run)
    assert db.get_run(run, with_sources=True)["sources"][0]["detail"] == CARD_LIMIT_DETAIL
