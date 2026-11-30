# Resume an issue's Claude session in periscope

## Goal

When an issue has a Claude session, **Start in periscope** can open that conversation again, in place of a new one.

Today todo-hub writes each new session ID in a comment on the issue, but never reads it back. After the Claude exits (idle close, a reboot, `/exit`), the next start always makes a new session, so the work and context of the old one are lost to the issue.

## Scope

In:

- periscope: a new route, `POST /api/linear/resume`, that resumes a session by its ID and links the issue to the pane.
- todo-hub: the Start in periscope popover reads the issue's newest session comment and shows a **Session** row, `New | Resume <date>`. Resume asks periscope to resume that session.

Out:

- Resume in the Start in Claude Code and Start in Cursor popovers.
- A list of older sessions. The popover offers the newest only.
- A Linear comment for a resume. The issue already records the session.
- Making the worktree again when cleanup removed it.
- Putting the resumed pane in the worktree's tmux session. It goes in `resumes`, as the dashboard's resume does.

## The popover

- The popover shows the **Session** row only when the options have a `session`. With no session, the popover does not change.
- The row uses the segmented control of Review's **Where** row: `New | Resume 17 Nov`. **New** is selected when the popover opens.
- With **New**, the popover works as it does today. The hint under the row says: "ENG-123 has a session from 17 Nov 2026, 14:32 (you@example.com)." With no email, the hint has no parenthesis.
- With **Resume**, the popover hides the PR, Repo, Branch and Prompt rows and their hints. The session has its own folder and conversation, so they do not apply. The hint says: "Opens the 17 Nov conversation again, in the folder where it started. Periscope picks the Claude account."
- With **Resume**, the button says **Resume** (↵), and **Resuming…** while the request runs.
- The toast says "Resumed ENG-123 in periscope", with **Show**. Mode "existing" gives the toast of a start: "ENG-123 is already open in periscope", with **Show**. An error is an error toast with periscope's detail.
- The date and time are in the app's local time, from the comment's `createdAt`.

## periscope (one PR to the periscope repo)

1. `routes/linear.py` gets `POST /api/linear/resume`. Body:

   ```python
   class ResumeBody(BaseModel):
       session_id: uuid.UUID          # goes into a command typed in tmux: never a free string
       ticket: str = Field(min_length=1)
       title: str = ""
   ```

   `ticket` is required, so a resume never clears the link of an idle-closed pane that gets its old pid back.

2. The route:
   1. `sid = str(body.session_id)`. `transcript = jsonl_for_session(sid)`. When it is `None`, answer 404 "Claude has no transcript for session <sid>", the text of `resume_refusal`.
   2. `cwd = _start_cwd(transcript)`. When `cwd` is a folder, `git = git_state_for(cwd)` (in a thread), else `git = None`.
      The check matters: `_start_cwd` gives `""` for a transcript with no `cwd`, and git reads `-C ""` as
      periscope's own folder.
   3. When `git` has a branch: `key = (git["repo_label"], git["branch"])`. Under `branch_spawn.one_at_a_time(key)`, find `reviews.claude_on_branch` among the `state_hub.current_windows()` whose `repo_key` is `git["repo_key"]`, then call `branch_spawn.refuse_or_clear_recent_spawn(key, claude)`. A Claude on the branch answers `{mode: "existing", pid}`. This is the guard and the check of `/api/linear/start`, so a start and a resume on one branch cannot race.
   4. When `git` is `None` (no start folder, the folder is gone, or it is not in a git repo), the route skips step 3. `_resuming` in `_window_new_resume` still refuses a second resume of the session.
   5. `account = usage.choose_launch(None).account`, then `_window_new_resume(RESUME_SESSION, f"{CLAUDE_EXEC} --resume {sid}", sid, "resume", account=account)` in a thread. This is the path of the dashboard's resume button and of the `resume_session` tool, with all its refusals.
   6. `pid = result.get("pid") or stamp_new_window(result["target"])`. The `pid` is in the result when idle close closed the pane: the window gets its old pid, name and links back.
   7. With a branch, record the spawn time for `key`, so a start on the branch in the next 60 s is refused, as after a start. `branch_spawn` gets a one-line `note_spawn(key)`, and `branch_spawn.spawn` uses it too.
   8. `store.set_window_fields(pid, linked_linear=body.ticket, linked_linear_title=body.title or None)`.
   9. Answer `{mode: "resumed", pid, session_id: sid, email: store.account_email(account)}`.

3. `routes/linear.py` imports `_window_new_resume` and `RESUME_SESSION` from `routes/sessions.py`, as `channels.py` does. The module docstring names the new route.

4. README, after the `/api/linear/start` paragraph: "`POST /api/linear/resume` takes a Claude `session_id` and a Linear issue. Periscope resumes the session in the folder where it started, as the dashboard's resume does, and links the issue to the card. It answers mode `resumed` with the pane's `pid` and the account's `email`. If a Claude is already on that folder's branch, it reports that pane and resumes nothing."

### Errors

| Case | periscope answers |
|---|---|
| A malformed `session_id` | 422 |
| Claude deleted the transcript (`cleanupPeriodDays`) | 404 "Claude has no transcript for session …" |
| The session runs outside tmux, for example from Start in Claude Code | 409 "already running outside tmux" |
| The session runs in a pane that is not on its start branch | 409 "already running in <target>" |
| The transcript changed in the last 60 s | 409 "session looks live …" |
| A resume of this session started seconds ago | 409 "already resumed in <target>" |
| A start or resume on the branch is running | 409 "a Claude is already starting on this branch" |
| A start on the branch in the last 60 s, not attached yet | 409 "a pane was spawned … ago and hasn't attached yet" |

### Tests, in `tests/routes/test_linear.py`

- A resume answers `{mode: "resumed", pid, session_id, email}`, sends `claude --resume <id>`, and links the ticket and title to the pid.
- An idle-closed session answers with the record's pid.
- A Claude on the start folder's branch answers `{mode: "existing", pid}` and resumes nothing.
- A `session_id` that is not a UUID answers 422, and nothing reaches tmux.
- A session with no transcript answers 404.
- A resume while a start runs on the same branch answers 409.
- A start folder with no git state skips the branch check and resumes.

## todo-hub (one PR to the todo-hub repo)

1. `linear.py`: `Linear.issue_comments(issue_id) -> list[dict]` reads every comment's `body` and `createdAt` with `_paginate`
   (`comments(first: 100, after: $after)`). It is not `comments`: the tests' `FakeLinear.comments` is the list of the
   comments a test created.
2. `start.py`: one module holds both directions of the session comment, so one test pins the format.
   - `session_comment(email, session_id, now) -> str` builds the text that `add_session_comment` writes today. `add_session_comment` uses it.
   - `latest_session(comments) -> dict | None` gives `{id, created, email}` from the newest comment (by `createdAt`) that has a line `- Claude session: \`<uuid>\``. `email` is `None` when the account line is missing or says `unknown`.
3. `api.py`:
   - `GET /api/issues/{id}/periscope` adds `session: latest_session(...)` to its answer. This is one more Linear call when the popover opens.
   - New `POST /api/issues/{id}/periscope/resume`, body `PeriscopeResumeIn {session_id: str (1–64)}`, with `periscope_auth`. It reads the issue, calls `Periscope.resume(session_id=…, ticket=issue["identifier"], title=issue["title"])`, and answers periscope's result with `warnings: []`. It adds no comment and does not change the remembered repos. A periscope 409 keeps periscope's detail: each 409 above says a different thing.
4. `periscope.py`: `Periscope.resume(*, session_id, ticket, title)` posts to `/api/linear/resume` with `QUICK_SECONDS`. Its docstring names the two answers.
5. `app/src/api.ts`:
   - `StartOptions` gets `session?: { id: string; created: string; email: string | null } | null`. Only the periscope options send it.
   - `PeriscopeStart.mode` gets `"resumed"`.
   - `api.resumeInPeriscope(issueId, { session_id })`.
6. `app/src/start.ts`:
   - `Popover` gets `resume: boolean`, `false` when the popover opens.
   - `startPopover` renders the Session row first, when `o.session` is set. With `p.resume`, it renders only the Session row, its hint and the actions.
   - `canStart` is `!p.starting` when `p.resume`.
   - `start()` calls `api.resumeInPeriscope(i.id, { session_id: o.session.id })` when `p.resume`.
   - `startButton` gets `["Resume", "Resuming…"]` when `p.resume`.
   - `runStart`'s toast says "Resumed … in periscope" for mode `resumed`.
7. README, under **Start in periscope**, after the session-comment bullet: "When the issue has a session comment, the popover starts with a **Session** row: **New** (selected) or **Resume** with the newest session's date. **Resume** hides the other fields and asks periscope to open that conversation again, in the folder where it started. Periscope picks the Claude account. A resume adds no comment. If the conversation runs already, or Claude deleted it, an error toast says so."

### Tests

In `backend/tests/test_start.py`:

- `latest_session` parses the text of `session_comment`, so the format cannot drift in one direction.
- No session comment gives `None`. Two session comments give the newer one. A comment with `unknown` as the account gives `email: None`. A line with a malformed ID is not a session.

In `backend/tests/test_periscope.py`:

- The periscope options have `session` from the comments, or `None`.
- The resume route sends the session ID, ticket and title to periscope, answers with `warnings: []`, and adds no comment.
- A periscope 409 on a resume keeps periscope's detail.
- Test data uses `example.com` emails only. The repo is public.

The app has no test runner. Check by hand in the app:

- an issue with no session;
- an issue with a session, New and Resume;
- the three toasts.

## Order

Merge periscope first. A todo-hub with a periscope that does not have the route shows "Not Found" in an error toast when you press Resume. A periscope with the route and an older todo-hub changes nothing.

## Assumptions

- The newest session comment is the session that you want to resume.
- `git_state_for` on a worktree gives the `repo_label` and `branch` that `/api/linear/start` uses for its guard key. Both come from the main checkout's folder name.
- The start folder still exists. When cleanup removed the worktree, `_window_new_resume` starts the pane in `~`, and `claude --resume` can fail there. Not checked.
- A session from Start in Claude Code resumes in periscope only when its account keeps its transcripts in the shared `~/.claude/projects`. Not checked.
- Linear gives each comment's `createdAt` in UTC ISO format.
