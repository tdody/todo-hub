# Sweep agent: choose between Claude Code and Antigravity

## Goal

Let the user choose which LLM-agent runs TodoHub's background work — starting with **Claude Code** and **Antigravity (`agy`)** — from a new **Sweep agent** section in Settings, so sweeps, daily plans, midday notes, evening wrap-ups, ⌥⌘T capture, Block time, Save as Gmail draft, and session naming can all run through Antigravity without editing `config.toml` by hand.

## Background

Today, every background LLM run in TodoHub invokes headless `claude -p` (`sweep.py`, `calendar_block.py`, `gmail_draft.py`, `start.py`) with `claude.ai` MCP connectors (`connectors.py`). The model (`sweep.model`) and binary path (`sweep.claude_path`) live only in `config.toml`, and Settings has no way to pick an agent or model.

Antigravity (`agy`) provides:

- Headless execution via `agy --print <prompt> --output-format json --no-server --sandbox --disable-slash-commands --model <model> --effort <effort> --print-timeout <seconds>s --settings <json>`.
- Native `gmail` and `gcalendar` plugins whose commands split cleanly into `readonly` and `mutate` namespaces (`gmail readonly ...`, `gcalendar readonly ...`, `gmail mutate create-draft`, `gcalendar mutate create`) and are gated by Antigravity's permission engine.
- Global MCP servers in `~/.gemini/config/mcp_config.json` (for Slack, Grain, HubSpot, etc.) and workspace plugin discovery in `<cwd>/.agents/plugins/<name>/mcp_config.json`, which lets TodoHub attach its own `todo-db` MCP server per run without touching `~/.gemini/config/mcp_config.json`.

## Scope

When the user selects an agent in Settings → **Sweep agent**, that agent runs all TodoHub background LLM work:

- Scheduled and manual sweeps (`sweep.run_sweep`)
- Morning plan (`sweep.run_plan`), midday note (`sweep.run_note`), and evening wrap-up (`sweep.run_wrapup`)
- Quick capture (`sweep.run_capture`)
- One-off write actions: **Block time** (`calendar_block.block_time`) and **Save as Gmail draft** (`gmail_draft.save_reply_draft`)
- Session naming (`start.claude_name`)

Interactive coding tools in **Agent tools** ("Start in periscope / Claude Code / Claude Desktop / Cursor") stay unchanged.

## Settings UI

A new **Sweep agent** section sits in the Settings TOC right above **Sources** (icon `✦`), styled in TodoHub's Morning Desk design system (`DESIGN.md`).

### Layout

1. **Card header:** title `Sweep agent`, hint `"Runs sweeps, daily plans, midday notes, wrap-ups, capture, Block time and Gmail drafts. Sweeps are always read-only."`, and a quiet **Recheck** `link-btn` on the right that refreshes CLI and source readiness.
2. **Agent radio cards** (`role="radiogroup"`, `aria-label="Sweep agent"`): 2-column grid matching the Appearance theme-picker interaction (`border-color: var(--accent)` and tinted focus/selection ring on `.on`; full keyboard support with Tab / Arrow keys). Each card shows:
   - Agent mark + name (**Claude Code**, **Antigravity**) + radio dot.
   - Short transport summary:
     - Claude Code: `"claude.ai connectors · restricted mode"`
     - Antigravity: `"Native Gmail & Calendar plugins + Antigravity MCP"`
   - Live readiness line with a colored status dot (`--good`, `--warn`, `--bad`):
     - Ready: `"Signed in · <email>"` (Claude Code) or `"Ready · agy"` (Antigravity)
     - Needs action: `"Signed out · run claude /login"` or `"Signed out · run agy login"`
     - Missing: `"Not installed · <binary> not found"`. Uninstalled cards stay clickable so the user can inspect or switch anyway; selecting an uninstalled agent saves the choice and shows a warning banner explaining that the CLI wasn't found on PATH.
3. **Inline configuration strip** (separated by a hairline `border-top` under the cards):
   - **Model** (`set-select`):
     - Claude Code options: `Sonnet` (`sonnet`), `Opus` (`opus`), `Haiku` (`haiku`), plus any custom model configured in `config.toml`.
     - Antigravity options: `Gemini 4 Neon` (`Gemini Neon`), `Gemini 4 Carbon` (`Gemini Carbon`), `Gemini 4 Hydrogen` (`Gemini Hydrogen`), `Orchestrator` (`Orchestrator`), plus any custom model configured in `config.toml`.
   - **Effort** (`set-select`, rendered only for agents that support effort — shown for Antigravity, hidden for Claude Code): `Low` (`low`), `Medium` (`medium`), `High` (`high`), `Extra` (`xhigh`).
   - **Source readiness summary** aligned right on the strip: e.g., `"3 of 4 enabled sources ready"`.
4. **Contextual readiness banner** (shown only when one or more enabled sources are unavailable for the active agent): soft Morning Amber banner (`warn-bg` / `warn-ink`) naming the unready sources and what to do, with a **Jump to Sources ↓** link.

### How Sources, Schedule and copy adapt

- **Sources card:**
  - Each source's `via` label reflects the active agent:
    - With Claude Code: `"claude.ai connector"` (as today).
    - With Antigravity: `"Gmail · Antigravity plugin (readonly)"`, `"Google Calendar · Antigravity plugin (readonly)"`, and `"Antigravity MCP"` for Slack, Grain, and HubSpot. Linear (`"Linear API"`) and GitHub (`"gh command"`) are unchanged.
  - When a source is enabled and lacks its plugin/MCP server under Antigravity, its status sub-line shows a clear amber note (e.g., `"No Slack MCP server in ~/.gemini/config/mcp_config.json"`).
  - Footer link: `"Manage connectors in claude.ai ↗"` when Claude Code is active; quiet inline hint `"Manage Antigravity MCP & plugins with agy → /mcp"` when Antigravity is active.
- **Schedule card:** when Antigravity is active, add a quiet sub-note under the weekly cost line: `"Antigravity runs don't report USD cost; the weekly cap only counts runs with a reported cost."`
- **Agent-aware copy:** Settings strings that currently name `"Claude"` (`You` card hint, `Every source` hint, Prompt dialog `"What Claude gets now"`, `"What Claude is told..."`) use the active agent's short name (`Claude` vs `Antigravity`).

## Backend Architecture

### New module: `backend/src/todohub/agents.py`

Extracts agent-specific CLI construction, permission hardening, status checks, and output parsing behind a clean, extensible registry keyed by agent ID (`"claude"`, `"antigravity"`):

- **`AGENT_REGISTRY`**: ordered metadata for each agent (`key`, `name`, `short_name`, `summary`, `models`, `default_model`, `efforts`, `default_effort`).
- **`check_agent_status(settings, agent_key) -> dict`**:
  - **Claude Code:** checks `claude_code.find_claude(settings)` and `claude_code.auth_status(settings)`. Reports per-source `via` labels (`claude.ai connector`).
  - **Antigravity:** locates `settings.agy_path` on `_env()["PATH"]`, verifies CLI installation, inspects `~/.gemini/config/plugins/{gmail,gcalendar}` (plus `~/.gemini/config/config.json` disabled flags) for Gmail/Calendar plugins, and inspects `~/.gemini/config/mcp_config.json` (plus any `[sweep.antigravity]` server overrides in `config.toml`) to determine whether each enabled MCP source (Slack, Grain, HubSpot) has a matching server configured.
- **`invoke_sweep(settings, run_id, prompt, log_path, header) -> dict`**: dispatches to `_invoke_claude` (existing behavior, unchanged) or `_invoke_antigravity`.
- **`run_one_off(settings, kind, prompt, timeout, trigger) -> dict`**: dispatches `"block"`, `"draft"`, and `"name"` runs to the active agent with minimal permissions.
- **`skip_missing_sources(settings, db, run_id) -> tuple[Settings, dict[str, str]]`**:
  - For Claude Code: delegates to existing `connectors.skip_missing`.
  - For Antigravity: checks plugin/MCP presence for enabled sources; reports any missing source to `db.report_source_status(run_id, source, False, detail, None)` with an actionable fix and disables it for the run via `settings.without(*found)`.

### How Antigravity runs headless (`_invoke_antigravity` & one-off runs)

1. **Isolated per-run workspace:** create `settings.sweep_dir / f"agy-{run_id}-{uuid}"` (cleaned up in `finally:`) so parallel runs (`sweep`, `capture`, `plan`, `block`, `draft`) never conflict on `TODOHUB_RUN_ID`.
2. **Scoped `todo-db` MCP server:** for runs that need `todo-db` (`sweep`, `plan`, `note`, `wrapup`, `capture`), write:
   - `<run_dir>/.agents/plugins/todo-db/plugin.json` → `{"name": "todo-db"}`
   - `<run_dir>/.agents/plugins/todo-db/mcp_config.json` → `{"mcpServers": {"todo-db": {"command": ..., "args": ..., "env": {"TODOHUB_HOME": ..., "TODOHUB_RUN_ID": str(run_id)}}}}`
   One-off runs (`block`, `draft`, `name`) do not mount `todo-db`.
3. **Command line:**
   ```text
   <agy_path> --print <prompt>
              --output-format json
              --no-server
              --sandbox
              --disable-slash-commands
              --model <model>
              --effort <effort>
              --print-timeout <timeout>s
              --settings <session_settings_json>
   ```
   (For `name`, `--model` uses `Gemini Hydrogen` and `--effort low` for speed.)
4. **Read-only permission hardening (`--settings`):**
   Antigravity evaluates `Deny > Ask > Allow`, and unlisted `Ask` actions soft-deny in print mode.
   - **Sweeps / plan / note / wrap-up / capture:**
     - `deny`: `write_file(*)`, `command(gmail mutate)`, `command(gcalendar mutate)`, `mcp(linear/*)`, `mcp(linear-personal/*)`, plus mutating tools / servers from `extra_denied_servers` and non-enabled source servers.
     - `allow`: `mcp(todo-db/*)`, `command(gmail readonly)` (when Gmail is enabled), `command(gcalendar readonly)` (when Calendar is enabled), plus read-only MCP rules `mcp(<server>/<tool>)` (or `mcp(<server>/*)` paired with explicit write-word denies from `connectors.classify`) for enabled Slack/Grain/HubSpot MCP servers.
   - **Block time (`kind="block"`):**
     - `deny`: `write_file(*)`, `mcp(*)`, `command(gmail)`, `command(gcalendar mutate delete)`, `command(gcalendar mutate update)`, `command(gcalendar mutate rsvp)`
     - `allow`: `command(gcalendar readonly)`, `command(gcalendar mutate create)`
   - **Save as Gmail draft (`kind="draft"`):**
     - `deny`: `write_file(*)`, `mcp(*)`, `command(gcalendar)`, `command(gmail mutate send)`, `command(gmail mutate reply)`, `command(gmail mutate forward)`, `command(gmail mutate delete-draft)`
     - `allow`: `command(gmail readonly)`, `command(gmail mutate create-draft)`
   - **Session naming (`kind="name"`):**
     - `deny`: `write_file(*)`, `command(*)`, `mcp(*)`
5. **Output & error parsing:**
   - Parse `stdout` JSON defensively (supporting common fields: `result` / `response` / `text`, `is_error` / `error`, `num_turns` / `turns`, `total_cost_usd` / `cost_usd`). If `stdout` is non-JSON and exit code is 0, treat plain text as `result` for one-off helpers (`name`, `block`, `draft`), while sweeps rely on `todo-db` MCP calls and log full `stdout`/`stderr`.
   - When `agy` is missing (`FileNotFoundError`), return `"Can't find Antigravity at '<agy_path>'. Install agy or set sweep.agy_path in config.toml."`
   - On timeout, return `"Timed out after <timeout_minutes> minutes."`

### Prompt adaptations for Antigravity

- **Sweep source prompts (`sweep.py`, `sweep_prompt.md`):**
  - Default **Gmail** prompt under Antigravity instructs the agent to run `gmail readonly search ... --json` and `gmail readonly read ... --json`, and `sweep_prompt.md`'s email reply-style instruction uses a template variable so Antigravity is told to run `gmail readonly search "in:sent" --max 5 --json` and `gmail readonly read` instead of Claude's `search_threads`/`get_message`.
  - Default **Calendar** prompt under Antigravity instructs the agent to run `gcalendar readonly events --date <date> --max 50 --json` for today and `{prep_date}`.
  - User-customized prompts in `settings.source_prompts` are never overwritten.
- **Block time (`calendar_block.py`) & Gmail draft (`gmail_draft.py`):**
  - Under Antigravity, `block_prompt` instructs `gcalendar mutate create` (checking `gcalendar readonly events` first, no attendees, returning the event `Link:`), and `draft_prompt` instructs `gmail readonly read` + `gmail mutate create-draft` (returning the draft's Gmail URL or ID-built link).

## Configuration & Data Model

### `config.toml` (`[sweep]`)

All new keys have safe defaults; existing configs behave identically (`agent = "claude"`):

```toml
[sweep]
agent = "claude"              # "claude" or "antigravity"
claude_path = "claude"
model = "sonnet"
agy_path = "agy"              # full path if launchd can't find it, e.g. "/Users/you/.local/bin/agy"
agy_model = "Gemini Neon"
agy_effort = "medium"         # low, medium, high, xhigh
# Optional Antigravity MCP server names for non-plugin sources (matched automatically if omitted):
# agy_mcp_servers = { slack = "slack", grain = "grain", hubspot = "hubspot" }
```

### `settings.json` (written by Settings UI)

```json
{
  "agent": {
    "provider": "antigravity",
    "models": {
      "claude": "sonnet",
      "antigravity": "Gemini Neon"
    },
    "effort": "medium"
  }
}
```

- `Settings` dataclass adds: `agent: str = "claude"`, `agy_path: str = "agy"`, `agy_model: str = "Gemini Neon"`, `agy_effort: str = "medium"`, `agy_mcp_servers: dict[str, str] = field(default_factory=dict)`, plus helper properties `active_model` and `agent_display_name`.
- `apply_overrides` validates `provider` against `AGENT_REGISTRY`, applies per-provider model overrides (`claude` → `settings.model`, `antigravity` → `settings.agy_model`), and validates `effort` against `("low", "medium", "high", "xhigh")`.

## HTTP API (`api.py`)

### `GET /api/settings` (and `?recheck=true`)

Adds an `"agent"` field to the existing settings response:

```json
{
  "agent": {
    "provider": "antigravity",
    "models": { "claude": "sonnet", "antigravity": "Gemini Neon" },
    "effort": "medium",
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
        ],
        "efforts": null
      },
      {
        "key": "antigravity",
        "name": "Antigravity",
        "short_name": "Antigravity",
        "summary": "Native Gmail & Calendar plugins + Antigravity MCP",
        "models": [
          { "value": "Gemini Neon", "label": "Gemini 4 Neon" },
          { "value": "Gemini Carbon", "label": "Gemini 4 Carbon" },
          { "value": "Gemini Hydrogen", "label": "Gemini 4 Hydrogen" },
          { "value": "Orchestrator", "label": "Orchestrator" }
        ],
        "efforts": [
          { "value": "low", "label": "Low" },
          { "value": "medium", "label": "Medium" },
          { "value": "high", "label": "High" },
          { "value": "xhigh", "label": "Extra" }
        ]
      }
    ],
    "statuses": {
      "claude": { "installed": true, "ready": true, "detail": "Signed in · me@example.com", "sources": {} },
      "antigravity": {
        "installed": true,
        "ready": true,
        "detail": "Ready · agy",
        "sources": {
          "gmail": { "ready": true, "via": "Gmail · Antigravity plugin (readonly)", "detail": null },
          "calendar": { "ready": true, "via": "Google Calendar · Antigravity plugin (readonly)", "detail": null },
          "slack": { "ready": false, "via": "Antigravity MCP", "detail": "No Slack MCP server in ~/.gemini/config/mcp_config.json" }
        }
      }
    }
  }
}
```

- Agent statuses are cached in memory for 60 seconds and refreshed immediately when `recheck=true` is passed (from the **Recheck** button) or after `PUT /api/settings/agent`.
- `sources[i].via` in `settings_body()` is derived from the active agent's source metadata.

### `PUT /api/settings/agent`

Request body (all fields optional; only provided fields change):

```json
{ "provider": "antigravity", "model": "Gemini Neon", "effort": "medium" }
```

- Validates `provider` (`400` if unknown), `model` (`400` if empty or > 100 chars), and `effort` (`400` if not in `low|medium|high|xhigh`). When `model` is sent without `provider`, it updates the currently active provider's model; when both are sent, it updates the named `provider`'s model.
- Persists to `settings.json` under `"agent"` (merging `models` so the inactive agent's model is preserved), reloads settings, and returns `settings_body()`.

## Testing

- **`backend/tests/test_agents.py`:**
  - Command construction for Claude Code and Antigravity (`--print`, `--output-format json`, `--no-server`, `--sandbox`, `--disable-slash-commands`, `--model`, `--effort`, `--print-timeout`, `--settings`).
  - Isolated per-run `todo-db` plugin directory creation and guaranteed cleanup on success and error.
  - Permission rule generation for sweeps (read-only: `write_file(*)` and `mutate` denied), Block time (only `gcalendar mutate create`), Gmail draft (only `gmail mutate create-draft`), and session naming (all tools denied).
  - JSON & error parsing, timeout handling, missing binary handling.
  - Antigravity readiness detection against temporary `~/.gemini/config/` fixtures (enabled/disabled plugins, present/missing MCP servers, custom server overrides).
- **`backend/tests/test_settings.py`, `test_api.py`, `test_sweep.py`:**
  - Config defaults and `settings.json` round-trip for `agent`, per-provider `models`, and `effort`.
  - `GET /api/settings`, `GET /api/settings?recheck=true`, and `PUT /api/settings/agent` validation and persistence.
  - Switching agents updates `sources[].via` and default Gmail/Calendar prompts without clobbering custom prompts.
  - `run_sweep`, `calendar_block.block_time`, `gmail_draft.save_reply_draft`, and `start.claude_name` dispatch cleanly through `agents.py`.
- **Frontend (`app/`):**
  - TypeScript typecheck and Vite production build (`npm run build`), plus `npm test`.
  - Visual check of Settings → Sweep agent in Light, Dark, and Daylight themes and narrow window (760×520).
