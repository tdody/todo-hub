# Notification settings

## Goal

Let each person keep only the Mac notifications they want in **Settings → Notifications**: turn each kind on or off, switch to one daily digest at a chosen hour, or mute all Mac notifications while keeping the menu bar Inbox count.

## Model & Persistence

Stored under `"notifications"` in `settings.json` (partial updates merge like `sides` and `linear`):

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `mode` | `"each" \| "digest" \| "off"` | `"each"` | Delivery mode |
| `sweep` | `bool` | `true` | New tasks after a sweep finishes |
| `morning` | `bool` | `true` | Weekday 8am morning brief reminder |
| `evening` | `bool` | `true` | Weekday 5pm wrap-up reminder |
| `source_fail` | `bool` | `true` | Source failing 2+ sweeps in a row (once a day) |
| `digest_hour` | `int` (`6..21`) | `9` | Hour for the daily digest when `mode == "digest"` |

API:
- `GET /api/settings` includes `"notifications"`.
- `PUT /api/settings/notifications` accepts any subset of fields, validates via Pydantic (`NotificationsIn`), saves to `settings.json`, and returns `settings_body()`.

## Behavior

- **As they happen (`"each"`):** each of the four notification types fires only when its own toggle is `true`.
- **One daily digest (`"digest"`):** suppresses per-sweep, morning, evening, and source-fail alerts. Fires at most once per day (`daily-digest-<YYYY-MM-DD>`) during `[digest_hour, min(24, digest_hour + 3))` on weekdays (or every day when `schedule.days == "every day"`), once no sweep is running, summarizing pending/urgent tasks (top 3 titles, urgent first) and any failing sources (or an Inbox-clear note).
- **Off (`"off"`):** suppresses all Mac notifications.
- **Startup guard:** `currentNotifications()` returns `null` until `loadSettings()` completes, preventing spurious notifications at launch for users who muted them.

## Verification

- Backend `pytest tests/test_settings.py`: defaults, partial merges, corrupt override resilience, and `422` validation.
- Frontend `node --test test/notifications.test.ts`: pure rules in `app/src/notifications.ts` covering all modes, toggles, urgent sorting, 3-hour sweep freshness cutoff, running sweep guard, failing source streak threshold, weekday vs every-day digest schedule, and digest copy variants.
- Frontend `tsc --noEmit` and `vite build`.
