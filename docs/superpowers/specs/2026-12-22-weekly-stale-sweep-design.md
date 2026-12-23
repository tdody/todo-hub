# Weekly stale-issue sweep

## Goal

Keep the Client and Internal lists trustworthy by surfacing open Linear issues that have gone quiet for 14+ days — or whose due date has slipped repeatedly (2+ times) — into the Inbox once a week with a concrete suggested action and full Undo support.

## Design

### One shared stale definition (`backend/src/todohub/stale.py`)

- `STALE_DAYS = 14` is the single stale threshold shared by both `sweep.prompt_issues()` (previously 30 days) and the weekly Inbox sweep (`stale.sync_stale()`).
- `is_stale(updated_at, now)` and `age_days(updated_at, now)` live in `stale.py` and are imported by `sweep.py`.

### Weekly cadence and selection

- Runs once per ISO week on working days (Mon–Fri) inside `sweep.run_sweep()`, tracked via `db.get_meta("stale_sweep_week")`. Zero LLM calls.
- Also available on demand via `todohub-sweep --stale`.
- Uses open issues from `refresh_linear_context()` plus `stats.due_slips(client.due_date_history(), settings.client_label_group)`. If Linear is unreachable, returns `0` without marking the week done so the next sweep retries.
- Eligible issues:
  1. Repeat due-date slippers (`count >= 2`): `signal = "stale_redate"`, suggesting *"Set a date you can keep."*
  2. Waiting-on issues untouched `>= 14` days: `signal = "stale_ping"`, suggesting a follow-up with a prefilled nudge (`reply_draft`; copied, never sent).
  3. Urgent/High priority issues untouched `>= 14` days: `signal = "stale_lower"`, suggesting lowering priority (Medium for Urgent, Low for High).
  4. Other open issues untouched `>= 14` days: `signal = "stale_close"`, suggesting closing, canceling, or snoozing.
- Skips issues that already have a pending or snoozed Inbox card targeting them, deduplicates per week via `source_id = f"stale:{identifier}:{week}"`, prioritizes repeat slippers then active work then backlog, and caps each weekly batch at `MAX_STALE_CARDS = 10`.
- Excluded from `db.decisions_since()` and `db.recent_decisions()` so housekeeping cards do not skew Insights' AI-sweep approval rate or few-shot examples, and never marked urgent in desktop notifications.

### Inbox card & Undo (`api.py`, `app/src/stale.ts`, `app/src/main.ts`)

- Stale cards (`kind = "stale"`) show the issue's current status/priority/due date, expandable description and comments, a 5-way action switch (**Close · Cancel · Set date · Lower priority · Ping**) with a dot on the recommended pick, **Snooze**, and **Keep** (dismiss without changing Linear).
- `POST /api/candidates/{cid}/approve` accepts `stale_action: "close" | "cancel" | "redate" | "lower_priority"`, applies the change in Linear, removes closed/canceled issues from Today (saving their Today position), and records the exact reverse mutation in `undo`.
- **Close**, **Cancel**, **Set date**, **Lower priority**, **Ping** (copy nudge + mark replied), **Snooze**, and **Keep** all go through the standard Undo banner and `⌘Z`.
