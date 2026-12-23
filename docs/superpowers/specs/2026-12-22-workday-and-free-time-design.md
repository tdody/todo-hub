# Working Hours, Lunch, and Free Calendar Time on Today

## Goal

1. **Working hours and lunch in Settings → Schedule** (`FDY-10513`): replace hardcoded `08:30–18:00` and `12:00–13:00` workday assumptions so morning plan, midday note, wrap-up, dusk view, reminder notifications, and free-time calculations all follow the user's configured schedule.
2. **Fit Today to free calendar time** (`FDY-9404`): surface remaining free calendar time in the Today brief, warn when Today's plan exceeds free time, default **Block time** to the next free gap fitting the chosen duration, and allow blocking multiple Today tasks into free slots at once with explicit confirmation.

## Design

### Backend (`config.py`, `api.py`, `plan.py`, `note.py`, `wrapup.py`, `schedule.py`, `sweep.py`, `linear.py`)

- **Settings (`settings.json` → `workday`):**
  - `start` (`"08:30"`), `end` (`"18:00"`), `lunch_start` (`"12:00"`), `lunch_minutes` (`60`, `0` = no lunch).
  - Validated via `PUT /api/settings/workday` (strict `HH:MM`, `end - start >= 120` minutes, `0 <= lunch_minutes <= 180`; partial updates merge with current values; corrupt overrides in `settings.json` are safely ignored on load).
- **Derived windows (`config.workday_windows`):**
  - Default `08:30–18:00` with `12:00` lunch (`60 min`) preserves the exact existing windows: plan `6–11`, midday note `12–15`, wrap-up from `15`, dusk from `17`, morning reminder `8`.
  - Early schedules such as `07:00–15:00` with `11:30` lunch derive sensible windows: plan `5–10`, midday note `11–13`, wrap-up from `13`, dusk from `14`, morning reminder `7`.
  - Returned inside `GET /api/settings` under `workday`, and used by `schedule.describe()`, `plan.plan_due()`, `note.note_due()`, `wrapup.wrapup_due()`, and `sweep.run_sweep()`.
- **Lunch-aware free time (`plan.free_minutes`):**
  - Merges the lunch interval `[lunch_start, lunch_start + lunch_minutes]` (when `lunch_minutes > 0`) into the busy intervals alongside meetings, eliminating double-subtraction when a meeting overlaps lunch.
- **Linear estimates (`linear.py`, `plan.py`):**
  - Fetches `estimate` in `ISSUE_FIELDS`, exposes it on shaped issues, and includes it in `plan.issue_bits()` so the planner sees Linear point estimates when estimating task minutes.

### Frontend (`app/src/workday.ts`, `app/src/settings.ts`, `app/src/notifications.ts`, `app/src/main.ts`, `app/src/styles.css`)

- **Pure module (`app/src/workday.ts` + `app/test/workday.test.ts`):**
  - `blocksFromToday`, `freeWindows`, `freeMinutesToday`, `nextFreeSlot`, `fitFor`, `planFit`, `planBlocks`.
  - Respects configured working hours, lunch (including `0 min` / off), meetings, and already-blocked Today items so new blocks never double-book existing focus events.
- **Settings → Schedule (`settings.ts`):**
  - Adds **Working hours and lunch** selects (start, end, lunch length, lunch start) with live window summary, plus a midday note marker on the sweep week grid and dynamic warning notes when no sweep falls in the plan, note, or wrap-up window.
  - Updates `notifications.ts` (`briefNotice`) and Settings → Notifications labels to follow configured morning/dusk hours.
- **Today & Block time (`main.ts`):**
  - Daytime band displays remaining free calendar time (`3 h 20 min free` / `No free time left`).
  - Morning cover footer and daytime queue fit bar compare estimated minutes of unblocked tasks against remaining free time and warn in amber when the plan doesn't fit.
  - Reading-pane **Block time ▾** popover defaults to `nextFreeSlot` for the chosen duration and recalculates when the user changes duration (unless the user manually edited the time).
  - **Block free slots…** opens a confirmation modal pre-packed by `planBlocks` with editable times/durations, **Re-pack slots**, and live per-row progress via `POST /api/today/{issue_id}/block` (nothing is written to Google Calendar until clicked).
