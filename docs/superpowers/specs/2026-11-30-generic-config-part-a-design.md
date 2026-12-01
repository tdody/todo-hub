# Generic config, part A: what breaks for a teammate

## Goal

Some values in TodoHub fit only its first user. For a teammate on a Claude Enterprise plan, four of them break a feature. This spec fixes those four.

## Background

A read-only audit on 2026-11-30 listed the values that fit only one person. Part A is the items that break a feature. Part B is the items that work but give wrong results: the user's name and pronouns in the prompts, the work hours, the work days, the client target and the weekly check-in. Part B gets its own spec.

## Scope

In:

1. The time zone: use the Mac's time zone.
2. Gmail links: no failure when `gmail_account` is empty.
3. HubSpot notes: search for the user's own first name.
4. GitHub: a missing `gh` is not a failure.

Out:

- The status names "Todo" and "Pending", and the label group "client". The teammates' Linear workspace has them. The open-source release fixes them.
- The default start prompts, which tell Claude to use the Linear tools. Teammates have Linear in Claude. The open-source release fixes them.
- An Enterprise managed policy that blocks headless sweeps. The test on an Enterprise sign-in checks it.
- New Settings fields. The setup screen in the app can ask for the Gmail address later.

## 1. The time zone

Today `stats.py`, `sweep.py` and `tools.py` each set `TZ = ZoneInfo("America/New_York")`. The prompts, the todo-db tool texts and some comments also say "America/New_York" or "ET". launchd runs the sweeps in the Mac's local time. So for a teammate in another zone, the plan, the note, the wrap-up, Today, Block time and the Insights weeks use the wrong day and the wrong hours.

Change:

- `stats.local_tz()` returns the Mac's zone as a `ZoneInfo`. It reads the name from the `/etc/localtime` link: the part after `zoneinfo/`, for example `America/Chicago`. macOS keeps this link set from System Settings → Date & Time.
- When the `TZ` environment variable is set, its value wins, as in other Unix programs. The tests set it, so the backend code that they run in a subprocess uses the same zone.
- `stats.py` imports nothing from the package. So `sweep.py`, `tools.py`, `calendar_block.py` and the other modules can call it with no import cycle.
- The three `TZ` constants go away. Each use calls `local_tz()` when it runs. If the Mac changes its zone (for example on a trip), the app follows it with no restart.
- Text that names the zone uses `local_tz().key`:
  - the sweep prompt's calendar lines (`sweep.py`, meeting prep and today's agenda);
  - the Block time prompt (`calendar_block.py`).
- The todo-db tool texts (`mcp_server.py`) say "local time" in place of "America/New_York". The "Current time" line of each prompt gives the local time with its zone, so Claude knows which zone that is.
- Block time: `BlockIn.start` is HH:MM today in the Mac's zone. The app already sends the time on the Mac's clock, so the two now agree.
- Insights: the help texts drop "(ET)". Weeks run Monday to Sunday in the Mac's zone.
- Comments and docstrings that say "America/New_York" or "ET" say "the Mac's time zone".
- Days saved before this change stay as they are, with no migration. The first user's Mac is in New York, so its days do not change. A teammate starts with an empty database.

## 2. Gmail links

Today `tools.gmail_url(account, message_id)` makes `https://mail.google.com/mail/u/<account>/#all/<message_id>`. The todo-db tool tells Claude to pass an empty `source_url` for an email. With an empty `gmail_account`, the card then fails: "source_url is required for email." So a teammate who did not edit `config.toml` gets no email cards.

Change:

- `gmail_url` uses `u/0` when the account is empty. `u/0` is the first Google account signed in to the browser.
- The two callers in `tools.py` always build the link for an email. The error "source_url is required for email" goes away.

## 3. HubSpot notes

Today the HubSpot part of the sweep prompt says "Get Thibault's owner id with `get_user_details`". The note search then looks for notes where `hs_note_body` CONTAINS_TOKEN `Thibault`. For another user, it finds the first user's notes and misses their own.

Change:

- The prompt says: "Get the user's owner id and first name with `get_user_details`". The search uses CONTAINS_TOKEN with that first name.
- `get_user_details` returns the owner ID, the name and the email by default, so the sweep makes no new call.
- The other words in this section ("him", "his") stay for part B.

## 4. GitHub without gh

Today `sources.gh_json` raises "Can't find gh…" when `gh` is not installed. `sync_github` then reports the GitHub source as failed on each sweep. `github_reviews` is on by default, so a teammate without `gh` sees a failed source all the time.

Change:

- A missing `gh` has its own error, a subclass of `SourceError`.
- `sync_github` reports the GitHub source as working, with the note "Off: gh is not installed". The calendar source reports "Meeting prep already done today" in the same way.
- When `gh` is installed but not signed in, or when it fails, the source still fails. The user can fix that.
- `todohub check` and the Pull requests tab do not change.

## Tests

- `local_tz()` reads the zone name from a link that ends in `zoneinfo/<Area>/<City>`.
- The tests set `TZ=America/New_York`, so their days and hours do not depend on the machine that runs them.
- `local_tz()` uses `TZ` when it is set.
- An email card with no `source_url` and an empty `gmail_account` gets a `/mail/u/0/` link.
- The HubSpot part of the sweep prompt does not contain "Thibault", and asks `get_user_details` for the first name.
- A missing `gh` gives a working GitHub status with "Off: gh is not installed". A `gh` that is not signed in still gives a failed status.
- The frontend type check passes.

## Assumptions

- macOS always keeps `/etc/localtime` as a link into a `zoneinfo` folder.
- `$TZ`, when set, holds an IANA zone name (for example `America/Chicago`). Neither launchd nor the app sets it.
- A teammate's Gmail is the first Google account in the browser, or the teammate sets `gmail_account`.
- HubSpot notes name people by their first name, as the current search expects.
- A teammate who writes code installs `gh`. For the others, the GitHub source is off. A later item adds a switch for the whole Dev side.

## Not checked

- A `u/0` link when 2 Google accounts are signed in.
- A real sweep in a time zone other than New York.
