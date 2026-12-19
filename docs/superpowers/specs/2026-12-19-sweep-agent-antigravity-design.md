# Sweep agent: choose between Claude Code and Antigravity

## Goal

Let the user choose which LLM-agent runs TodoHub's background work — starting with **Claude Code** and **Antigravity (`agy`)** — from a new **Sweep agent** section in Settings, so sweeps, daily plans, midday notes, evening wrap-ups, ⌥⌘T capture, Block time, Save as Gmail draft, and session naming can all run through Antigravity without editing `config.toml` by hand.

## Background

Today, every background LLM run in TodoHub invokes headless `claude -p` (`sweep.py`, `calendar_block.py`, `gmail_draft.py`, `start.py`) with `claude.ai` MCP connectors (`connectors.py`). The model (`sweep.model`) and binary path (`sweep.claude_path`) live only in `config.toml`, and Settings has no way to pick an agent or model.

Empirical verification of `agy` on macOS confirmed the exact headless contract:

- **Headless invocation:** `agy --print <prompt> --output-format json --no-server --sandbox --disable-slash-commands --model <model_id> --print-timeout <seconds>s --settings <settings_file>`.
- **JSON output schema:** `{"conversation_id": str, "status": "SUCCESS" | ..., "response": str, "duration_seconds": float, "num_turns": int, "usage": {"input_tokens": int, "output_tokens": int, ...}}`. Antigravity runs on subscription/quota and does not emit `total_cost_usd`.
- **Model IDs:** `agy models` lists every model available on the user's account as `<id>  <Display Name>`, with reasoning tier encoded in the slug (e.g., `gemini-4-neon-medium`, `gemini-4-neon-high`, `gemini-4-carbon-medium`, `gemini-4-hydrogen-low`, `gemini-pro-orchestrator-neon`, `claude-sonnet-5-5-medium`).
- **Native Gmail & Calendar plugins:** `agy plugin list` reports installed/enabled plugins (`gmail`, `gcalendar`). Both separate `readonly` vs `mutate` subcommands (`gmail readonly search/read/get/get-thread`, `gmail mutate create-draft --body-file ...`, `gcalendar readonly events`, `gcalendar mutate focus-time`). Setting `AGY_UNATTENDED=1` in the environment hard-blocks all outbound Gmail send/reply/forward/trash commands at the CLI binary level while still allowing `mutate create-draft`.
- **Scoped `todo-db` MCP mounting:** Antigravity automatically discovers `<cwd>/.agents/plugins/<plugin_dir>/mcp_config.json` even outside a git repository under `--no-server`, and namespaces the server as `<plugin_dir>_<server_key>` (e.g., plugin `todohub` + server `todo-db` → `todohub_todo-db`). Global MCP servers are listed by `agy mcp list` and stored in `~/.gemini/config/mcp_config.json`.

## Scope

When the user selects an agent in Settings → **Sweep agent**, that agent runs all TodoHub background LLM work:

- Scheduled and manual sweeps (`sweep.run_sweep`)
- Morning plan (`sweep.run_plan`), midday note (`sweep.run_note`), and evening wrap-up (`sweep.run_wrapup`)
- Quick capture (`sweep.run_capture`)
- One-off write actions: **Block time** (`calendar_block.block_time`) and **Save as Gmail draft** (`gmail_draft.save_reply_draft`)
- Session naming (`start.claude_name`)
- CLI diagnostics (`cli.cmd_check`) and first-run setup (`GET /api/setup`, `app/src/setup.ts`)

Interactive coding tools in **Agent tools** ("Start in periscope / Claude Code / Claude Desktop / Cursor") stay unchanged.

## Settings UI

A new **Sweep agent** section sits in the Settings TOC right above **Sources** (icon `✦`), styled in TodoHub's Morning Desk design system (`DESIGN.md`).

### Layout

1. **Card header:** title `Sweep agent`, hint `"Runs sweeps, daily plans, midday notes, wrap-ups, capture, Block time and Gmail drafts. Sweeps are always read-only."`, and a quiet **Recheck** `link-btn` on the right that triggers a fresh status + model check.
2. **Agent radio cards** (`role="radiogroup"`, `aria-label="Sweep agent"`): 2-column grid matching the Appearance theme-picker pattern (`border-color: var(--accent)` and tinted ring on `.on`; full keyboard support with Tab / Arrow keys). Each card shows:
   - Agent mark + name (**Claude Code**, **Antigravity**) + radio dot.
   - Short transport summary:
     - Claude Code: `"claude.ai connectors · restricted mode"`
     - Antigravity: `"Native Gmail & Calendar plugins + Antigravity MCP"`
   - Live readiness line loaded lazily via `GET /api/settings/agent/status` (so app startup stays instant, matching `api.teams()`), with a colored status dot (`--good`, `--warn`, `--bad`):
     - Loading: `"Checking…"`
     - Ready: `"Signed in · <email>"` (Claude Code) or `"Ready · agy"` (Antigravity)
     - Needs action: `"Signed out · run claude /login"` or `"Signed out · run agy login"`
     - Missing: `"Not installed · <binary> not found"`. Uninstalled cards remain clickable so the user can inspect or switch anyway; selecting an uninstalled agent saves the choice and displays a warning banner explaining that the CLI wasn't found on PATH.
3. **Inline configuration strip** (separated by a hairline `border-top` under the cards):
   - **Model** (`set-select`):
     - Claude Code options: `Sonnet` (`sonnet`), `Opus` (`opus`), `Haiku` (`haiku`), plus any custom model configured in `config.toml`.
     - Antigravity options: populated dynamically from `agy models` when installed (e.g., `Gemini Neon (Medium)`, `Gemini Neon (High)`, `Gemini Carbon (Medium)`, `Gemini Hydrogen (Medium)`, `Orchestrator (Neon)`, `Claude Sonnet 5.5 (Medium)`), falling back to a built-in catalog of verified slugs (`gemini-4-neon-medium`, `gemini-4-neon-high`, `gemini-4-carbon-medium`, `gemini-4-hydrogen-medium`, `gemini-pro-orchestrator-neon`) if `agy` isn't available yet, plus any custom model from `config.toml`. Because Antigravity model IDs encode the effort tier directly, there is no separate Effort dropdown that could produce invalid combinations.
   - **Source readiness summary** aligned right on the strip: e.g., `"3 of 4 enabled sources ready"`.
4. **Contextual readiness banner** (shown only when the active agent isn't installed/signed in, or when one or more enabled sources are unavailable for the active agent): soft Morning Amber banner (`warn-bg` / `warn-ink`) naming what's missing and what to do, with a **Jump to Sources ↓** link when source-related.

### How Sources, Schedule, Setup, and App Copy Adapt

- **Sources card:**
  - Each source's `via` label reflects the active agent:
    - Claude Code: `"claude.ai connector"` (as today).
    - Antigravity: `"Gmail · Antigravity plugin (readonly)"`, `"Google Calendar · Antigravity plugin (readonly)"`, and `"Antigravity MCP"` for Slack, Grain, and HubSpot. Linear (`"Linear API"`) and GitHub (`"gh command"`) are unchanged.
  - When a source is enabled and lacks its plugin or MCP server under Antigravity, its status sub-line shows a clear amber note (e.g., `"No Slack MCP server in ~/.gemini/config/mcp_config.json"`) and its **Check now** button is disabled with that reason in `title` (while **Check all now** remains enabled and skips unready sources cleanly via `skip_missing_sources`).
  - Footer action: `"Manage connectors in claude.ai ↗"` when Claude Code is active; quiet inline hint `"Manage Antigravity MCP & plugins with agy → /mcp"` when Antigravity is active.
  - Custom prompts: if a user saved a custom source prompt under one agent, we store which agent it was saved for (`prompt_agents`) and show a quiet amber badge (`"saved for Claude"` / `"saved for Antigravity"`) when viewing under the other agent so they know it may reference the other agent's tools.
- **Schedule card:** when Antigravity is active, show a quiet sub-note under the weekly cost line: `"Antigravity runs don't report USD cost; the weekly cap only counts runs with a reported cost."`
- **App-wide agent name:** expose `agent_short_name` (`"Claude"` or `"Antigravity"`) on `GET /api/meta` and `GET /api/settings`, and replace hardcoded `"Claude"` status/recommendation copy across `settings.ts`, `main.ts` (`"Asking <agent>…"`, `"<agent> is planning your day"`, `"<agent> recommends …"`, `"drafted by <agent>"`), and `insights.ts` cost tooltip.
- **First-run setup (`setup.ts`, `GET /api/setup`) & `todohub check` (`cli.py`):**
  - `GET /api/setup` reports both `claude_code` and `antigravity` readiness (plus `agent`: active provider).
  - Setup's required agent step passes when the active agent (or either Claude Code or Antigravity if picking during setup) is installed and ready, so a user without Claude Code can finish setup using Antigravity.
  - `todohub check` checks the active agent (`claude` or `agy`) instead of unconditionally failing when `claude` is absent.

## Backend Architecture

### New module: `backend/src/todohub/agents.py`

Encapsulates agent metadata, status checks, command construction, permission hardening, and output parsing behind a clean registry keyed by provider ID (`"claude"`, `"antigravity"`):

- **`AGENT_REGISTRY`**: ordered metadata for each provider (`key`, `name`, `short_name`, `summary`, `default_model`, `fallback_models`).
- **`find_agy(settings) -> str | None`**: finds `settings.agy_path` on `_env()["PATH"]` (which already includes `~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`).
- **`list_agy_models(settings) -> list[dict]`**: parses `agy models` (`<id>  <label>`), cached with status; falls back to `fallback_models` if `agy` is missing or errors.
- **`check_agent_status(settings, provider) -> dict`**:
  - **Claude Code:** uses `claude_code.find_claude` + `claude_code.auth_status` (5s timeout).
  - **Antigravity:** locates `agy`, reads `~/.gemini/config/plugins/{gmail,gcalendar}` + `~/.gemini/config/config.json` disabled flags for Gmail/Calendar plugins, and reads `~/.gemini/config/mcp_config.json` (plus `settings.agy_mcp_servers` overrides) for Slack/Grain/HubSpot MCP servers. Never spawns an LLM call.
- **`invoke_sweep(settings, run_id, prompt, log_path, header) -> dict`**: dispatches to existing `_invoke_claude` (unchanged) or `_invoke_antigravity`.
- **`run_one_off(settings, kind, prompt, timeout, trigger, *, files=None) -> dict`**: dispatches `"block"`, `"draft"`, and `"name"` runs to the active agent (`files` lets `gmail_draft.py` place `draft-body.txt` inside the isolated Antigravity run directory before launching `agy`).
- **`skip_missing_sources(settings, db, run_id) -> tuple[Settings, dict[str, str]]`**:
  - Claude Code: delegates to existing `connectors.skip_missing`.
  - Antigravity: checks plugin/MCP readiness for enabled sources, records an actionable error via `db.report_source_status(run_id, source, False, detail, None)` for any unready source, and disables it for the run via `settings.without(*found)`.

### How Antigravity runs headless (`_invoke_antigravity` & one-off runs)

1. **Isolated per-run workspace:** create `settings.sweep_dir / f"agy-{run_id}-{uuid4().hex[:8]}"` (removed in `finally:`) so parallel runs (`sweep`, `capture`, `plan`, `block`, `draft`) never collide on `TODOHUB_RUN_ID`.
2. **Scoped `todo-db` plugin:** for runs needing `todo-db` (`sweep`, `plan`, `note`, `wrapup`, `capture`), write:
   - `<run_dir>/.agents/plugins/todohub/plugin.json` → `{"name": "todohub"}`
   - `<run_dir>/.agents/plugins/todohub/mcp_config.json` → `{"mcpServers": {"todo-db": {"command": ..., "args": ..., "env": {"TODOHUB_HOME": ..., "TODOHUB_RUN_ID": str(run_id)}}}}`
   Antigravity mounts this server as `todohub_todo-db`. One-off runs (`block`, `draft`, `name`) do not mount `todo-db`.
3. **Subprocess environment:** `_env()` plus `AGY_UNATTENDED="1"` (hard-blocking all outbound Gmail send/reply/forward/trash commands at the `gmail` CLI binary level).
4. **Command line:**
   ```text
   <agy_path> --print <prompt>
              --output-format json
              --no-server
              --sandbox
              --disable-slash-commands
              --model <model_id>
              --print-timeout <timeout>s
              --settings <run_dir>/session-settings.json
   ```
   (For `name`, `--model` uses `gemini-4-hydrogen-low` for speed; if it times out or fails, `start.claude_name` falls back to the issue identifier just as it does today.)
5. **Read-only permission hardening (`session-settings.json`):**
   Antigravity evaluates `Deny > Ask > Allow`, and `--sandbox` enforces terminal sandboxing regardless of the user's global preset.
   - **Sweeps / plan / note / wrap-up / capture:**
     - `deny`: `write_file(*)`, `command(gmail mutate)`, `command(gcalendar mutate)`, `mcp(linear/*)`, `mcp(linear-personal/*)`, plus every other configured MCP server in `~/.gemini/config/mcp_config.json` not belonging to an enabled source, plus `extra_denied_servers`, plus any non-read tools on enabled MCP servers.
     - `allow`: `mcp(todohub_todo-db/*)`, `command(gmail readonly)` (when Gmail is enabled), `command(gcalendar readonly)` (when Calendar is enabled), plus **explicit read-only MCP tool rules** (`mcp(<server>/<tool>)`) for enabled Slack/Grain/HubSpot MCP servers. Never grant blind `mcp(<server>/*)` on third-party source servers: either use the explicit read-only tool allowlist configured in `config.toml` (`agy_slack_tools`, `agy_grain_tools`, `agy_hubspot_tools`) or inspect the server's tool list via MCP `tools/list` and allow only `connectors.classify(...) == "read"` tools while explicitly denying all `write` and `unclear` tools.
   - **Block time (`kind="block"`):**
     - `deny`: `write_file(*)`, `mcp(*)`, `command(gmail)`, `command(gcalendar mutate create)`, `command(gcalendar mutate delete)`, `command(gcalendar mutate update)`, `command(gcalendar mutate rsvp)`, `command(gcalendar mutate quick-add)`, `command(gcalendar mutate move)`
     - `allow`: `command(gcalendar readonly)`, `command(gcalendar mutate focus-time)`
   - **Save as Gmail draft (`kind="draft"`):**
     - TodoHub writes the validated reply text to `<run_dir>/draft-body.txt` before invoking `agy` (so `write_file(*)` stays denied and multiline bodies never touch shell quoting or model re-generation).
     - `deny`: `write_file(*)`, `mcp(*)`, `command(gcalendar)`, `command(gmail mutate send)`, `command(gmail mutate reply)`, `command(gmail mutate forward)`, `command(gmail mutate delete-draft)`, `command(gmail mutate send-draft)`, `command(gmail mutate trash)`
     - `allow`: `command(gmail readonly)`, `command(gmail mutate create-draft)`
   - **Session naming (`kind="name"`):**
     - `deny`: `write_file(*)`, `command(*)`, `mcp(*)`
6. **Output & error parsing:**
   - Parse `stdout` as JSON: success when `proc.returncode == 0` and `payload.get("status") == "SUCCESS"`.
   - Map `payload["response"]` → `result`, `payload.get("num_turns")` → `turns`, `cost` → `None` (or `total_cost_usd` if ever emitted).
   - Write full prompt, `stdout`, and `stderr` to `log_path`.
   - Missing binary (`FileNotFoundError`): `"Can't find Antigravity at '<agy_path>'. Install agy or set sweep.agy_path in config.toml."`
   - Timeout: `"Timed out after <timeout_minutes> minutes."`

### Prompt & Helper Adaptations for Antigravity

- **Sweep source prompts (`sweep.py`, `sweep_prompt.md`):**
  - Default **Gmail** prompt under Antigravity instructs `gmail readonly search ... --max 25` / `gmail readonly read ... --max 10` (explicitly without `--json` on `readonly read` to keep plain-text bodies compact), `gmail readonly get <MESSAGE_ID>` / `gmail readonly get-thread <THREAD_ID>` for watched/replied threads, and `gmail readonly read "in:sent" --max 5` for reply-style examples (via template variable in `sweep_prompt.md`).
  - Default **Calendar** prompt and `agenda_step()` (used by `plan_prompt.md` and `note_prompt.md`) instruct `gcalendar readonly events --date <date> --max 50 --json`.
  - **`capture_prompt.md`:** adds a short agent-aware line so Antigravity uses `gmail readonly get` / `gmail readonly read` for pasted Gmail links.
  - **`client_rule()`:** checks whether HubSpot is actually enabled and ready for the active agent (avoiding Claude-specific `search_crm_objects` instructions when Antigravity has no HubSpot MCP server).
- **Block time (`calendar_block.py`):** under Antigravity, instructs `gcalendar readonly events --date <today> --max 50 --json` followed by `gcalendar mutate focus-time --start ... --duration ... --summary "Focus: <safe_title>"` (which structurally forbids attendees) and returns the printed `Link:`.
- **Save as Gmail draft (`gmail_draft.py`):** under Antigravity, writes `<run_dir>/draft-body.txt`, instructs `gmail readonly get <message_id>` + `gmail mutate create-draft --message <message_id> --body-file ./draft-body.txt`, and accepts either a returned `https://mail.google.com/...` URL or a draft ID (falling back to the Gmail drafts URL using `settings.gmail_account` when only an ID is printed).

## Configuration & Data Model

### `config.toml` (`[sweep]`)

All new keys have safe defaults; existing configs behave identically (`agent = "claude"`):

```toml
[sweep]
agent = "claude"                    # "claude" or "antigravity"
claude_path = "claude"
model = "sonnet"
agy_path = "agy"                    # full path if launchd can't find it, e.g. "/Users/you/.local/bin/agy"
agy_model = "gemini-4-neon-medium"  # any model ID from `agy models`
# Optional Antigravity MCP server names and read-only tool allowlists for non-plugin sources:
# agy_mcp_servers = { slack = "slack", grain = "grain", hubspot = "hubspot" }
# agy_slack_tools = []
# agy_grain_tools = []
# agy_hubspot_tools = []
```

### `settings.json` (written by Settings UI)

```json
{
  "agent": {
    "provider": "antigravity",
    "models": {
      "claude": "sonnet",
      "antigravity": "gemini-4-neon-medium"
    }
  }
}
```

- `Settings` dataclass adds: `agent: str = "claude"`, `agy_path: str = "agy"`, `agy_model: str = "gemini-4-neon-medium"`, `agy_mcp_servers: dict[str, str] = field(default_factory=dict)`, `agy_slack_tools: list[str] = field(default_factory=list)`, `agy_grain_tools: list[str] = field(default_factory=list)`, `agy_hubspot_tools: list[str] = field(default_factory=list)`, `prompt_agents: dict[str, str] = field(default_factory=dict)`, plus helpers `active_model` and `agent_short_name`.
- `apply_overrides` validates `provider` against `AGENT_REGISTRY` and applies per-provider model overrides (`claude` → `settings.model`, `antigravity` → `settings.agy_model`), preserving each agent's chosen model when switching back and forth.

## HTTP API (`api.py`)

### `GET /api/settings` (fast, no subprocess calls)

Adds an `"agent"` field to the settings response:

```json
{
  "agent": {
    "provider": "antigravity",
    "short_name": "Antigravity",
    "models": { "claude": "sonnet", "antigravity": "gemini-4-neon-medium" },
    "options": [
      {
        "key": "claude",
        "name": "Claude Code",
        "short_name": "Claude",
        "summary": "claude.ai connectors · restricted mode",
        "models": [
          { "value": "sonnet", "label": "Sonnet" },
          { "value": "opus", "label": "Opus" },
          { "value": "haiku", "label": "Haiku" }
        ]
      },
      {
        "key": "antigravity",
        "name": "Antigravity",
        "short_name": "Antigravity",
        "summary": "Native Gmail & Calendar plugins + Antigravity MCP",
        "models": [
          { "value": "gemini-4-neon-medium", "label": "Gemini Neon (Medium)" },
          { "value": "gemini-4-neon-high", "label": "Gemini Neon (High)" },
          { "value": "gemini-4-carbon-medium", "label": "Gemini Carbon (Medium)" },
          { "value": "gemini-4-hydrogen-medium", "label": "Gemini Hydrogen (Medium)" },
          { "value": "gemini-pro-orchestrator-neon", "label": "Orchestrator (Neon)" }
        ]
      }
    ]
  }
}
```

- `sources[i].via` reflects the active agent, and `sources[i].prompt` includes `saved_for_agent` when a custom prompt was saved under a different agent.
- `GET /api/meta` also includes `agent_short_name` (`"Claude"` | `"Antigravity"`) for Today, Inbox, and Insights copy.

### `GET /api/settings/agent/status` (lazy, cached 60s, `?recheck=true` bypasses cache)

Runs Claude Code and Antigravity status checks in parallel (5s timeout each) plus `agy models` when `agy` is installed:

```json
{
  "statuses": {
    "claude": { "installed": true, "ready": true, "detail": "Signed in · me@example.com", "sources": {} },
    "antigravity": {
      "installed": true,
      "ready": true,
      "detail": "Ready · agy",
      "models": [
        { "value": "gemini-4-neon-medium", "label": "Gemini Neon (Medium)" }
      ],
      "sources": {
        "gmail": { "ready": true, "via": "Gmail · Antigravity plugin (readonly)", "detail": null },
        "calendar": { "ready": true, "via": "Google Calendar · Antigravity plugin (readonly)", "detail": null },
        "slack": { "ready": false, "via": "Antigravity MCP", "detail": "No Slack MCP server in ~/.gemini/config/mcp_config.json" }
      }
    }
  }
}
```

### `PUT /api/settings/agent`

Request body (all fields optional; only provided fields change):

```json
{ "provider": "antigravity", "model": "gemini-4-neon-high" }
```

- Validates `provider` (`400` if unknown) and `model` (`400` if empty or > 100 chars). When `model` is sent without `provider`, it updates the currently active provider's model; when both are sent, it updates the named `provider`'s model.
- Persists to `settings.json` under `"agent"` (merging `models` so the inactive agent's model is preserved), reloads settings, and returns `settings_body()`.

## Testing

- **`backend/tests/test_agents.py`:**
  - Command construction for Claude Code and Antigravity (`--print`, `--output-format json`, `--no-server`, `--sandbox`, `--disable-slash-commands`, `--model`, `--print-timeout`, `--settings`, and `AGY_UNATTENDED=1`).
  - Isolated per-run `.agents/plugins/todohub/mcp_config.json` creation, `todohub_todo-db` permission rule, and guaranteed cleanup on success and error.
  - Permission rule generation for sweeps (read-only: `write_file(*)`, `gmail mutate`, `gcalendar mutate`, unrelated MCP servers denied; no blind `mcp(server/*)` on third-party servers), Block time (`gcalendar mutate focus-time` only), Gmail draft (`gmail mutate create-draft` + backend-written `draft-body.txt`), and session naming (all tools denied).
  - Real `agy --output-format json` payload parsing (`status`, `response`, `num_turns`, `cost=None`), `agy models` parsing, timeout handling, and missing binary handling.
  - Antigravity readiness detection against temporary `~/.gemini/config/` fixtures (enabled/disabled plugins, present/missing MCP servers, custom server overrides).
- **`backend/tests/test_settings.py`, `test_api.py`, `test_sweep.py`, `test_cli.py`, `test_setup.py`:**
  - Config defaults and `settings.json` round-trip for `agent` and per-provider `models`.
  - `GET /api/settings`, `GET /api/settings/agent/status` (including caching & `recheck=true`), `PUT /api/settings/agent`, and `GET /api/setup`.
  - Switching agents updates `sources[].via`, default Gmail/Calendar prompts, `agenda_step`, `capture_prompt`, `client_rule`, and flags custom prompts authored for the other agent.
  - `run_sweep`, `calendar_block.block_time`, `gmail_draft.save_reply_draft`, `start.claude_name`, and `cli.cmd_check` dispatch cleanly through `agents.py`.
- **Frontend (`app/`):**
  - TypeScript typecheck and Vite production build (`npm run build`), plus `npm test`.
  - Visual verification of Settings → Sweep agent and Sources in Light, Dark, and Daylight themes and narrow window (760×520).
