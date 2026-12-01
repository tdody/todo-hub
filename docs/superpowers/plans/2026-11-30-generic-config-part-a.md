# Generic config, part A: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the 4 values that break a feature for a second user: the fixed New York time zone, Gmail links with no `gmail_account`, the HubSpot note search for "Thibault", and a failed GitHub source when `gh` is missing.

**Architecture:** One function, `stats.local_tz()`, gives the Mac's time zone (`$TZ` when set, else the `/etc/localtime` link). Every module calls it at the time of use, in place of three fixed `TZ` constants. The other 3 fixes are small changes in `tools.py`, the sweep prompt in `sweep.py`, and `sources.py`.

**Tech Stack:** Python 3.11+ (FastAPI backend, pytest), `zoneinfo`; TypeScript (Vite, `tsc`) for 2 text changes.

**Spec:** `docs/superpowers/specs/2026-11-30-generic-config-part-a-design.md`

**Working folder:** the worktree `~/dev/worktrees/todo-hub/generic-config-part-a` (branch `generic-config-part-a`). Every path below is relative to it.

**Commits:** end every commit message with this exact line, after a blank line:

```
Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```

The repo is public. Never write a company, client or person name, or a ticket ID, in code, tests or commit messages.

---

### Task 0: Set up the worktree

- [ ] **Step 1: Install the backend and app dependencies**

Run:

```bash
cd backend && uv sync --extra dev && cd ../app && npm ci && cd ..
```

Expected: no errors. Without `--extra dev`, pytest fails at import.

- [ ] **Step 2: Check that the suite passes before any change**

Run: `cd backend && uv run pytest -q`
Expected: `465 passed` (or more), no failures.

---

### Task 1: `stats.local_tz()` and the test zone

**Files:**
- Modify: `backend/src/todohub/stats.py` (the import block and the line after `TZ = ...`)
- Modify: `backend/tests/conftest.py` (a new autouse fixture after `tmp_home`)
- Test: `backend/tests/test_stats.py` (2 new tests at the end)

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_stats.py`:

```python
def test_local_tz_reads_the_localtime_link(tmp_path, monkeypatch):
    link = tmp_path / "localtime"
    link.symlink_to("/nonexistent/zoneinfo/America/Chicago")
    monkeypatch.delenv("TZ", raising=False)
    monkeypatch.setattr(stats, "LOCALTIME", str(link))
    assert stats.local_tz().key == "America/Chicago"


def test_local_tz_prefers_the_tz_variable(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Paris")
    assert stats.local_tz().key == "Europe/Paris"
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd backend && uv run pytest tests/test_stats.py -q -k local_tz`
Expected: 2 failures, `AttributeError: ... has no attribute 'LOCALTIME'` and `... has no attribute 'local_tz'`.

- [ ] **Step 3: Add `local_tz()`**

In `backend/src/todohub/stats.py`, replace:

```python
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
```

with:

```python
from __future__ import annotations

import os
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
LOCALTIME = "/etc/localtime"


def local_tz() -> ZoneInfo:
    """The Mac's time zone: $TZ when set, else the zone that the /etc/localtime link names
    (…/zoneinfo/America/Chicago). System Settings keeps that link."""
    return ZoneInfo(os.environ.get("TZ") or os.path.realpath(LOCALTIME).split("zoneinfo/", 1)[1])
```

`TZ` stays until Task 2, so the suite stays green.

- [ ] **Step 4: Set the test zone for every test**

In `backend/tests/conftest.py`, after the `tmp_home` fixture, add:

```python
@pytest.fixture(autouse=True)
def new_york_time(monkeypatch):
    """Every test runs in New York time on any machine, subprocesses included (stats.local_tz reads $TZ)."""
    monkeypatch.setenv("TZ", "America/New_York")
```

- [ ] **Step 5: Run the tests**

Run: `cd backend && uv run pytest tests/test_stats.py -q && uv run pytest -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add backend/src/todohub/stats.py backend/tests/conftest.py backend/tests/test_stats.py
git commit -F - <<'EOF'
stats.local_tz(): the Mac's time zone, from $TZ or /etc/localtime

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 2: Use the Mac's time zone everywhere in the backend

**Files:**
- Modify: `backend/src/todohub/stats.py`, `sweep.py`, `tools.py`, `calendar_block.py`, `api.py`, `digest.py`, `note.py`, `plan.py`, `pulls.py`, `wrapup.py`, `mcp_server.py`, `db.py`, `summary.py`, `sweep_prompt.md` (all under `backend/src/todohub/`)
- Modify: `backend/tests/test_api.py`, `test_note.py`, `test_plan.py`, `test_wrapup.py`, `test_sweep.py`
- Test: `backend/tests/test_sweep.py`, `backend/tests/test_tools.py`

- [ ] **Step 1: Write the failing tests**

In `backend/tests/test_sweep.py`, change the first import line and the `todohub` import:

```python
from datetime import date, datetime, timedelta, timezone
```

```python
from todohub import stats, sweep, tools
```

Then append to `backend/tests/test_sweep.py`:

```python
def test_the_sweep_uses_the_macs_time_zone(monkeypatch):
    from todohub import calendar_block
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    assert sweep._fmt(datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)) == "Mon 2026-11-30 09:00 JST"
    assert "(2026-11-30, Asia/Tokyo)" in sweep.agenda_step(date(2026, 11, 30))
    start = datetime(2026, 11, 30, 9, 0, tzinfo=stats.local_tz())
    assert "- Time zone: Asia/Tokyo\n" in calendar_block.block_prompt("Focus", "", start, 30)
```

Append to `backend/tests/test_tools.py`:

```python
def test_today_is_in_the_macs_time_zone(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    monkeypatch.setenv("TZ", "Pacific/Kiritimati")     # UTC+14: a day ahead of New York most of the day
    assert tools.today_local() == datetime.now(ZoneInfo("Pacific/Kiritimati")).date()
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd backend && uv run pytest tests/test_sweep.py tests/test_tools.py -q -k "macs_time_zone"`
Expected: 2 failures. `_fmt` returns a New York time (`… 19:00 EST`), and `today_local()` returns the New York date.

- [ ] **Step 3: `stats.py` uses `local_tz()`**

In `backend/src/todohub/stats.py`:

1. Delete the line `TZ = ZoneInfo("America/New_York")`.
2. In the module docstring, replace `Monday to Sunday,\nAmerica/New_York. Captured` so the two lines read:

```
counting candidates decided (approved or dropped) during that week, Monday to Sunday,
in the Mac's time zone. Captured notes are left out: you typed them, so they'd always count
```

3. Replace the 3 functions that used `TZ`:

```python
def local_date(iso: str) -> date:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(local_tz()).date()


def week_starts(weeks: int, today: date | None = None) -> list[date]:
    this = week_start(today or datetime.now(local_tz()).date())
    return [this - timedelta(weeks=i) for i in reversed(range(weeks))]


def first_day(weeks: int, today: date | None = None) -> datetime:
    """Start of the oldest week shown, as an aware datetime (for queries)."""
    d = week_starts(weeks, today)[0]
    return datetime(d.year, d.month, d.day, tzinfo=local_tz())
```

- [ ] **Step 4: `sweep.py` uses `stats.local_tz()`**

In `backend/src/todohub/sweep.py`:

1. Delete `from zoneinfo import ZoneInfo` and `TZ = ZoneInfo("America/New_York")`.
2. Replace `from . import connectors, handled, mutes, note, outage, plan, sources, wrapup` with:

```python
from . import connectors, handled, mutes, note, outage, plan, sources, stats, wrapup
```

3. Replace the body of `_fmt`:

```python
def _fmt(dt: datetime) -> str:
    return dt.astimezone(stats.local_tz()).strftime("%a %Y-%m-%d %H:%M %Z")
```

4. In the meeting prep part of `source_sections`, replace `today = datetime.now(TZ).date()` with `today = datetime.now(stats.local_tz()).date()`, and replace `f"List the events on Thibault's primary calendar on {prep_day.isoformat()} (America/New_York). "` with:

```python
            f"List the events on Thibault's primary calendar on {prep_day.isoformat()} ({stats.local_tz().key}). "
```

5. Replace the last 2 lines of `meeting_prep_due`:

```python
    tz = stats.local_tz()
    today = (now or datetime.now(tz)).astimezone(tz).date()
    return datetime.fromisoformat(last).astimezone(tz).date() < today
```

6. In `_log_path`, replace `datetime.now(TZ)` with `datetime.now(stats.local_tz())`.
7. In `agenda_step`, replace `f"List the events on Thibault's primary calendar today ({today.isoformat()}, America/New_York) and call "` with:

```python
            f"List the events on Thibault's primary calendar today ({today.isoformat()}, {stats.local_tz().key}) and call "
```

8. In the module docstring, replace `(America/New_York), and by the app's` with `(the Mac's time zone), and by the app's`.

- [ ] **Step 5: `tools.py` and `calendar_block.py` use `stats.local_tz()`**

In `backend/src/todohub/tools.py`:

1. Delete `from zoneinfo import ZoneInfo` and `TZ = ZoneInfo("America/New_York")`.
2. Replace `from . import categories, mutes` with `from . import categories, mutes, stats`.
3. Replace each `datetime.now(TZ)` with `datetime.now(stats.local_tz())`:

```bash
sed -i '' 's/datetime\.now(TZ)/datetime.now(stats.local_tz())/g' backend/src/todohub/tools.py
```

In `backend/src/todohub/calendar_block.py`:

1. Replace `from .sweep import TZ, ClaudeCodeError, denied_servers, hardening_flags, run_claude_code` with:

```python
from . import stats
from .sweep import ClaudeCodeError, denied_servers, hardening_flags, run_claude_code
```

2. Replace `"- Time zone: America/New_York\n"` with `f"- Time zone: {stats.local_tz().key}\n"`.
3. Replace `start = start.replace(tzinfo=TZ)` with `start = start.replace(tzinfo=stats.local_tz())`.

- [ ] **Step 6: The other modules call `stats.local_tz()`**

Run:

```bash
cd backend/src/todohub
sed -i '' 's/stats\.TZ/stats.local_tz()/g' api.py digest.py note.py plan.py pulls.py wrapup.py
sed -i '' -e 's/HH:MM, 24-hour, America\/New_York/HH:MM, 24-hour, local time/' \
          -e 's/day: YYYY-MM-DD (America\/New_York)\./day: YYYY-MM-DD, local date./' mcp_server.py
sed -i '' 's/Current time: \$now (America\/New_York: \$now_local)/Current time: $now (local time: $now_local)/' sweep_prompt.md
sed -i '' "s/America\/New_York/the Mac's time zone/" api.py db.py plan.py summary.py
sed -i '' "s/Monday to Sunday, America\/New_York, as in/Monday to Sunday in the Mac's time zone, as in/" digest.py
sed -i '' "s/Monday to Sunday (ET)/Monday to Sunday (the Mac's time zone)/" pulls.py
cd ../../..
```

- [ ] **Step 7: The tests call `stats.local_tz()`**

Run:

```bash
cd backend/tests
sed -i '' 's/stats\.TZ/stats.local_tz()/g' test_api.py test_note.py test_plan.py test_wrapup.py
sed -i '' 's/sweep\.TZ/stats.local_tz()/g' test_sweep.py
cd ../..
```

- [ ] **Step 8: Check that no fixed zone is left**

Run:

```bash
git grep -n -E "(stats|sweep|tools)\.TZ\b|\bTZ = |\(TZ\)|tzinfo=TZ\b|America/New_York" -- backend
```

Expected: only these lines.
- `backend/src/todohub/config.py`: the Daylight example comment `(America/New_York -> New York)`.
- `backend/tests/conftest.py`: `monkeypatch.setenv("TZ", "America/New_York")`.

- [ ] **Step 9: Run the tests**

Run: `cd backend && uv run pytest -q`
Expected: all pass, with the 2 new tests from Step 1.

- [ ] **Step 10: Commit**

```bash
git add backend
git commit -F - <<'EOF'
Use the Mac's time zone, not New York, in the sweep, the plan, Insights and Block time

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 3: Insights texts without "(ET)"

**Files:**
- Modify: `app/src/insights.ts` (6 help texts), `app/src/api.ts` (2 comments)

- [ ] **Step 1: Remove "(ET)" and the fixed zone**

Run:

```bash
sed -i '' 's/ (ET)//g' app/src/insights.ts app/src/api.ts
sed -i '' "s/\/\/ HH:MM, America\/New_York/\/\/ HH:MM, the Mac's time zone/" app/src/api.ts
```

- [ ] **Step 2: Check the result**

Run: `git grep -n -E "\(ET\)|New_York" -- app/src ':!app/src/tzcoords.ts'`
Expected: no output.

Run: `git diff app/src/insights.ts | grep '^+' | head`
Expected: the texts read "Monday to Sunday, in any repo", "Monday to Sunday, into any branch", "Sunday night;", "Monday to Sunday. Canceled", "Monday to Sunday; canceled".

- [ ] **Step 3: Type check**

Run: `cd app && npx tsc --noEmit; cd ..`
Expected: no errors.

- [ ] **Step 4: Commit**

```bash
git add app/src/insights.ts app/src/api.ts
git commit -F - <<'EOF'
Insights: weeks follow the Mac's time zone, so the help texts drop "(ET)"

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 4: Gmail links with no `gmail_account`

**Files:**
- Modify: `backend/src/todohub/tools.py` (`gmail_url`, the email branch of `add_candidate`, `_source_link`)
- Test: `backend/tests/test_tools.py` (a new test after `test_gmail_link_is_built`)

- [ ] **Step 1: Write the failing test**

In `backend/tests/test_tools.py`, after `test_gmail_link_is_built`, add:

```python
def test_gmail_link_without_an_account_opens_the_first_signed_in_one(db):
    r = tools.add_candidate(db, None, source="gmail", source_id="18f2b", title="Reply to Sam", signal="ask",
                            why="w", excerpt="e", source_url="", gmail_account="")
    assert db.get_candidate(r["id"])["source_url"] == "https://mail.google.com/mail/u/0/#all/18f2b"
    assert tools._source_link("gmail", "18f2c", None, "") == "https://mail.google.com/mail/u/0/#all/18f2c"
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd backend && uv run pytest tests/test_tools.py -q -k first_signed_in`
Expected: FAIL with `ToolError: source_url is required for email.`

- [ ] **Step 3: Build the link with `u/0` when the account is empty**

In `backend/src/todohub/tools.py`, replace `gmail_url`:

```python
def gmail_url(account: str, message_id: str) -> str:
    """Gmail web link for a message, in ``account``, else in the first Google account signed in to the browser."""
    return f"https://mail.google.com/mail/u/{account or 0}/#all/{message_id}"
```

In `add_candidate`, replace:

```python
    elif not url:
        if src == "gmail" and gmail_account:
            url = gmail_url(gmail_account, sid)
        elif src == "gmail":
            raise ToolError("source_url is required for email.")
        else:
            raise ToolError(f"source_url is required. {MISSING_URL_HELP[src]}")
```

with:

```python
    elif not url:
        if src == "gmail":
            url = gmail_url(gmail_account, sid)
        else:
            raise ToolError(f"source_url is required. {MISSING_URL_HELP[src]}")
```

In `_source_link`, replace `if src == "gmail" and gmail_account:` with `if src == "gmail":`.

- [ ] **Step 4: Run the tests**

Run: `cd backend && uv run pytest tests/test_tools.py -q && uv run pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/tools.py backend/tests/test_tools.py
git commit -F - <<'EOF'
Gmail links open the first signed-in account when gmail_account is empty, so email cards no longer fail

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 5: The HubSpot note search uses the user's first name

**Files:**
- Modify: `backend/src/todohub/sweep.py` (2 lines of the HubSpot part of `source_sections`)
- Test: `backend/tests/test_sweep.py` (`test_hubspot_section_when_configured`)

- [ ] **Step 1: Write the failing test**

In `backend/tests/test_sweep.py`, in `test_hubspot_section_when_configured`, after the line `assert "as the source_id in every todo-db call" in section`, add:

```python
    assert "Thibault" not in section
    assert "owner id and first name with `get_user_details`" in section
    assert "CONTAINS_TOKEN the user's first name" in section
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd backend && uv run pytest tests/test_sweep.py -q -k hubspot_section`
Expected: FAIL on `assert "Thibault" not in section`.

- [ ] **Step 3: Change the 2 lines of the prompt**

In `backend/src/todohub/sweep.py`, replace:

```python
            "Get Thibault's owner id with `get_user_details`. Then run these two `search_crm_objects` searches "
```

with:

```python
            "Get the user's owner id and first name with `get_user_details`. Then run these two `search_crm_objects` searches "
```

and replace:

```python
            "- **Notes that mention him:** `NOTE` where `hs_note_body` CONTAINS_TOKEN `Thibault`, "
```

with:

```python
            "- **Notes that mention him:** `NOTE` where `hs_note_body` CONTAINS_TOKEN the user's first name, "
```

"him" stays: part B changes the pronouns.

- [ ] **Step 4: Run the tests**

Run: `cd backend && uv run pytest tests/test_sweep.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/sweep.py backend/tests/test_sweep.py
git commit -F - <<'EOF'
HubSpot: the note search looks for the user's own first name, from get_user_details

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 6: GitHub is off, not failed, when `gh` is missing

**Files:**
- Modify: `backend/src/todohub/sources.py` (`SourceError`, `gh_json`, `sync_github`)
- Test: `backend/tests/test_sweep.py` (2 changed asserts, 2 new tests after `test_github_review_requests`)

- [ ] **Step 1: Write the failing tests**

In `backend/tests/test_sweep.py`, replace:

```python
    assert by_source["linear"]["ok"] and not by_source["github"]["ok"]
    assert "Can't find gh" in by_source["github"]["detail"]
```

with:

```python
    assert by_source["linear"]["ok"] and by_source["github"]["ok"]
    assert by_source["github"]["detail"] == "Off: gh is not installed"
```

and replace:

```python
    assert "Can't find gh" in by_source["github"]["detail"]       # not a connector: untouched
```

with:

```python
    assert by_source["github"]["detail"] == "Off: gh is not installed"   # not a connector: untouched
```

After `test_github_review_requests`, add:

```python
def test_github_is_off_without_gh(settings):
    from todohub import sources
    settings.gh_path = "/nonexistent/gh"
    db = DB(settings.db_path)
    rid = db.start_run("manual", "2026-11-01T00:00:00+00:00")
    sources.sync_github(settings, db, rid)
    status = {s["source"]: s for s in db.get_run(rid, with_sources=True)["sources"]}["github"]
    assert status["ok"] and status["detail"] == "Off: gh is not installed"


def test_github_fails_when_gh_is_not_signed_in(settings, tmp_path):
    from todohub import sources
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\nexit 4\n")
    gh.chmod(0o755)
    settings.gh_path = str(gh)
    db = DB(settings.db_path)
    rid = db.start_run("manual", "2026-11-01T00:00:00+00:00")
    sources.sync_github(settings, db, rid)
    status = {s["source"]: s for s in db.get_run(rid, with_sources=True)["sources"]}["github"]
    assert not status["ok"] and "not signed in" in status["detail"]
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd backend && uv run pytest tests/test_sweep.py -q -k "github"`
Expected: `test_github_is_off_without_gh` and the 2 changed sweep tests fail (the status is not ok, the detail is "Can't find gh…"). `test_github_fails_when_gh_is_not_signed_in` passes already.

- [ ] **Step 3: A missing `gh` has its own error, and `sync_github` reports it as off**

In `backend/src/todohub/sources.py`, after `class SourceError(RuntimeError): pass`, add:

```python
class GhMissing(SourceError):
    pass
```

In `gh_json`, replace:

```python
    except FileNotFoundError:
        raise SourceError(f"Can't find gh at {settings.gh_path!r}. Install it or set sweep.gh_path.")
```

with:

```python
    except FileNotFoundError:
        raise GhMissing(f"Can't find gh at {settings.gh_path!r}. Install it or set sweep.gh_path.")
```

In `sync_github`, replace:

```python
    try:
        prs = github_review_requests(settings, env)
    except SourceError as exc:
```

with:

```python
    try:
        prs = github_review_requests(settings, env)
    except GhMissing:
        db.report_source_status(run_id, "github", True, "Off: gh is not installed", 0)
        return
    except SourceError as exc:
```

The Pull requests tab and `todohub check` still catch `SourceError`, so they do not change.

- [ ] **Step 4: Run the tests**

Run: `cd backend && uv run pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/sources.py backend/tests/test_sweep.py
git commit -F - <<'EOF'
GitHub source: "Off: gh is not installed" when gh is missing, not a failure on each sweep

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 7: Final checks

- [ ] **Step 1: Run every check**

Run:

```bash
cd backend && uv run pytest -q && cd ../app && npx tsc --noEmit && cd ..
```

Expected: all tests pass, and `tsc` prints nothing.

- [ ] **Step 2: Scan the branch for private data**

Read the added lines (`git diff origin/main -U0 | grep '^+'`). Check that they hold no company, client or person name, no home town, no email address and no real ticket ID. Keep the list of names to look for out of the repo: a scan pattern in a committed file publishes the names it looks for.

- [ ] **Step 3: Check the commit trailers**

Run: `git log origin/main..HEAD --format='%h %(trailers:key=Co-Authored-By,valueonly)'`
Expected: every commit shows `Claude Opus 5.5 <noreply@anthropic.com>`.

- [ ] **Step 4: Stop**

Do not push and do not open a pull request. Report the results, and wait for the user's OK.
