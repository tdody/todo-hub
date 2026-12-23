# Weekly stale-issue sweep

## Goal

Keep the Client and Internal lists trustworthy by surfacing open Linear issues that have gone quiet for 14+ days — or whose due date has slipped repeatedly (2+ times) — into the Inbox once a week with a concrete suggested action and full Undo support.

## Design

### One shared stale definition (`backend/src/todohub/stale.py`)

- `STALE_DAYS = 14` is the single stale threshold shared by `sweep.prompt_issues()` and the weekly Inbox sweep (`stale.sync_stale()`).
- `is_stale(updated_at, now)` lives in `stale.py` and is called by both `sweep.prompt_issues()` and `stale.classify()`.

### Weekly cadence and selection

- Runs once per ISO week on working days (Mon–Fri) inside `sweep.run_sweep()` after the LLM sweep finishes (so housekeeping cards never consume `max_cards` or appear in the sweep prompt), tracked via `db.get_meta("stale_sweep_week")`. Zero LLM calls.
- Also available on demand via `todohub-sweep --stale`, recorded under a dedicated `"stale"` run trigger so it never shifts full-sweep lookback cursors or `latest_run("sweep")`.
- Uses fresh open issues from `refresh_linear_context()` plus `stats.due_slips(client.due_date_history(), settings.client_label_group)`. If Linear is unreachable, leaves `stale_sweep_week` unset so the next sweep retries.
- Eligible issues:
  1. Repeat due-date slippers (`count >= 2`): `signal = "stale_redate"`, suggesting *"Set a date you can keep."* Once reviewed, a slipper cools down and only resurfaces if it slips again later.
  2. Waiting-on issues untouched `>= 14` days: `signal = "stale_ping"`, suggesting a follow-up nudge (generated in the UI; copied, never sent).
  3. Urgent/High priority issues untouched `>= 14` days: `signal = "stale_lower"`, suggesting lowering priority (Medium for Urgent, Low for High).
  4. Other open issues untouched `>= 14` days: `signal = "stale_close"`, suggesting closing, canceling, or snoozing.
- Skips issues that already have a pending/snoozed Inbox card targeting them or were already surfaced this week (`db.is_seen("linear", f"stale:{ident}:{week}")`), prioritizes repeat slippers then active work then backlog, and caps each weekly batch at `MAX_STALE_CARDS = 10`.
- Excluded from `db.count_candidates_for_run()`, `db.decisions_since()`, and `db.recent_decisions()` so housekeeping cards do not count against sweep limits, Insights approval rates, or few-shot examples, and never marked urgent in desktop notifications.

### Inbox card & Undo (`api.py`, `app/src/stale.ts`, `app/src/main.ts`)

- Stale cards (`kind = "stale"`) show the issue's current status/priority/due date, expandable description and comments, a wrapping 5-way action switch (**Close · Cancel · Set date · Lower priority · Ping**) with a dot on the recommended pick, **Snooze**, and **Leave as is** (dismiss without changing Linear).
- `POST /api/candidates/{cid}/approve` requires an explicit `stale_action` (`close`, `cancel`, `redate`, or `lower_priority`) for stale cards, applies the change in Linear, removes closed/canceled issues from Today (also for regular `close` cards, saving their Today position), and records the exact reverse mutation in `undo`.
- **Close**, **Cancel**, **Set date**, **Lower priority**, **Ping** (copy nudge + mark replied), **Snooze**, and **Leave as is** all go through the standard Undo banner and `⌘Z`.
