# HubSpot deals, renewals, and tasks as sources

## Goal

Surface HubSpot deals with upcoming close or renewal dates (next 30 days), stage changes on those deals, and owned HubSpot tasks in the Inbox alongside HubSpot tickets and notes. Nothing is ever written to HubSpot.

## Scope

In:
1. **Deals and renewals** owned by the user whose `closedate` falls within the next 30 days (`today` through `in_30_days`), excluding closed stages, plus stage changes on those deals. When `deal:<id>` is added (non-`"limit"`), the sweep also calls `mark_seen` on `deal:<id>#stage:<stage_id>` so the initial stage is recorded as the baseline.
2. **Tasks** owned by the user that are not `COMPLETED`, due within the next 30 days or created since the last sweep window. Skip Grain-synced copies (`hs_object_source_detail_1 = "Grain"`) only when Grain is enabled.
3. **Follow-ups:** re-check approved Linear issues created from `deal:` and `task:` sources (in addition to `ticket:`):
   - closed deal stage → `propose_close` (`deal:<id>#closed`);
   - new open deal stage → `propose_update` (`deal:<id>#stage:<stage_id>`);
   - completed HubSpot task → `propose_close` (`task:<id>#closed`).

Out:
- Any write to HubSpot. All existing read-only tools in `DEFAULT_HUBSPOT_TOOLS` (`get_user_details`, `search_crm_objects`, `get_crm_objects`, `discover_hubspot_schema`, `search_owners`) already cover `DEAL` and `TASK`; no new tools are added and `DISALLOWED_TOOLS` keeps every HubSpot write tool denied.
- Logged emails and meetings (covered by Gmail and Grain).

## Behavior

- **Placeholders:** `prompt_values()` exposes `{today}`, `{in_30_days}` (`today + 30 days`), and `{hubspot_task_grain_rule}` (non-empty when Grain is configured on, empty when Grain is off).
- **One-source checks and transient outages:** `Settings.grain_on` preserves whether Grain is configured on across `Settings.only("hubspot")` ("Check now") and `Settings.without("grain")` (temporary Grain connector failure), so neither dumps Grain-copied HubSpot tasks into the queue.
- **Dedup (`source_id`):**
  - Upcoming deal/renewal: `deal:<id>` (`signal: "deadline"`, `due_date`: close/renewal date).
  - Stage change on a previously seen deal: `deal:<id>#stage:<stage_id>` (`propose_update` when an open issue covers the deal, else `add_candidate`).
  - Owned task: `task:<id>` (`signal: "ask"`, `due_date`: `hs_timestamp` when set).
  - Follow-up closes: `deal:<id>#closed`, `task:<id>#closed`.
- **Settings UI:** `app/src/settings.ts` adds `in_30_days` and `hubspot_task_grain_rule` to `NEEDS` so custom-prompt warnings explain missing placeholders cleanly.

## Verification

- Backend `pytest` covering `SOURCE_PROMPTS["hubspot"]`, `prompt_values`, Grain on/off/`only("hubspot")`/`without("grain")` behavior, `watched_section()` for `ticket:`/`deal:`/`task:` (and excluding `note:` and merged items), safety/follow-up prompt text, and read-only tool allow/deny lists.
- Frontend `node --test`, `tsc --noEmit`, and `vite build`.
