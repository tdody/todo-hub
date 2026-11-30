# Resume an issue's Claude session in periscope — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Start in periscope popover offers **Resume** for an issue that has a Claude session comment, and periscope opens that session again with the issue linked.

**Architecture:** periscope gets `POST /api/linear/resume`. It reuses the dashboard's resume path (`routes/sessions._window_new_resume`) and the guard and branch check of `POST /api/linear/start`. todo-hub reads the issue's newest session comment into the popover options, adds a Session row (`New | Resume <date>`), and sends a resume through a new route to periscope.

**Tech Stack:** periscope: FastAPI, pytest, `bin/check` (ruff, ty, biome). todo-hub: FastAPI + httpx (backend, pytest), TypeScript app without a test runner (`npx tsc --noEmit`).

**Spec:** `docs/superpowers/specs/2026-11-30-resume-in-periscope-design.md` (this repo).

**Order:** Part 1 (periscope) merges first. Part 2 (todo-hub) works only with a periscope that has the route.

---

## Part 1 — periscope

Repo: `~/github/tomplex/periscope`. Read first: its `CLAUDE.md`, `docs/testing.md` (no real threads that touch the activity DB) and the module docstring of `periscope/routes/linear.py`.

### Task 0: periscope worktree

- [ ] **Step 1: Make the worktree from origin/main**

```bash
cd ~/github/tomplex/periscope
git fetch origin
git worktree add .claude/worktrees/linear-resume -b linear-resume origin/main
cd .claude/worktrees/linear-resume
uv sync
```

- [ ] **Step 2: Check that the Linear route tests pass before any change**

Run: `uv run pytest tests/routes/test_linear.py -q`
Expected: all pass.

### Task 1: `branch_spawn.note_spawn`

The resume must record its spawn time as a start does, so a start on the branch in the next 60 s is refused. One helper serves both.

**Files:**
- Modify: `periscope/branch_spawn.py` (`spawn`, and a new `note_spawn` after `refuse_or_clear_recent_spawn`)

- [ ] **Step 1: Add `note_spawn` and use it in `spawn`**

In `periscope/branch_spawn.py`, after `refuse_or_clear_recent_spawn`, add:

```python
def note_spawn(key: tuple[str, str]) -> None:
    """A Claude was just spawned or resumed on `key`: refuse another spawn there for RECENT_SPAWN_S."""
    _recent_spawn[key] = time.monotonic()
```

In `spawn`, replace:

```python
    _recent_spawn[key] = time.monotonic()
```

with:

```python
    note_spawn(key)
```

- [ ] **Step 2: Run the tests that cover the record**

Run: `uv run pytest tests/routes/test_linear.py -q`
Expected: all pass (`test_a_start_before_the_spawned_claude_shows_is_refused` covers the record).

- [ ] **Step 3: Commit**

```bash
git add periscope/branch_spawn.py
git commit -m "branch_spawn: note_spawn records a spawn on a branch

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 2: `POST /api/linear/resume`

**Files:**
- Modify: `periscope/routes/linear.py`
- Test: `tests/routes/test_linear.py` (append)

- [ ] **Step 1: Write the failing tests**

In `tests/routes/test_linear.py`, add to the imports:

```python
from periscope.config import CLAUDE_EXEC
```

Append at the end of the file:

```python
# ---- POST /api/linear/resume: the issue's Claude session, opened again ----
RESUME_BODY = {"session_id": SID, "ticket": "ENG-1", "title": "Fix it"}
RESUMED = {
    "ok": True,
    "session": "resumes",
    "index": 3,
    "target": "resumes:3",
    "mode": "resume",
    "resumed_session_id": SID,
}


@pytest.fixture
def transcript(mocker, tmp_path):
    """The session's transcript. Its first event's cwd, the start folder, is tmp_path."""
    path = tmp_path / f"{SID}.jsonl"
    path.write_text(json.dumps({"type": "user", "cwd": str(tmp_path)}) + "\n")
    return mocker.patch("periscope.turns.jsonl_for_session", return_value=path)


@pytest.fixture
def git(mocker):
    """The start folder is a worktree of api on BODY's branch."""
    return mocker.patch(
        "periscope.git_pr.git_state_for",
        return_value={"repo_key": "/repos/api", "repo_label": "api", "branch": BODY["branch"]},
    )


@pytest.fixture
def stamp(mocker):
    return mocker.patch("periscope.pids.stamp_new_window", return_value="r1")


@pytest.fixture
def resume(mocker, stamp):
    """The dashboard's resume path; it never reaches tmux."""
    from periscope.launch_policy import Launch

    mocker.patch("periscope.usage.choose_launch", return_value=Launch("b", None, ""))
    return mocker.patch("periscope.routes.sessions._window_new_resume", return_value=dict(RESUMED))


def test_resume_opens_the_session_again_and_links_the_ticket(client, transcript, git, resume, stamp, email, tmp_path):
    r = client.post("/api/linear/resume", json=RESUME_BODY)
    assert r.status_code == 200
    assert r.json() == {"mode": "resumed", "pid": "r1", "session_id": SID, "email": "you@example.com"}
    args, kwargs = resume.call_args
    assert args == ("resumes", f"{CLAUDE_EXEC} --resume {SID}", SID, "resume")
    assert kwargs == {"account": "b"}
    git.assert_called_once_with(str(tmp_path))
    stamp.assert_called_once_with("resumes:3")
    email.assert_called_once_with("b")
    assert store.get_window("r1") == {"linked_linear": "ENG-1", "linked_linear_title": "Fix it"}


def test_an_idle_closed_session_comes_back_with_its_pid(client, transcript, git, resume, stamp):
    resume.return_value = {**RESUMED, "pid": "old1"}
    assert client.post("/api/linear/resume", json=RESUME_BODY).json()["pid"] == "old1"
    stamp.assert_not_called()
    assert store.get_window("old1") == {"linked_linear": "ENG-1", "linked_linear_title": "Fix it"}


def test_a_claude_on_the_start_branch_is_reported_not_resumed(client, windows, transcript, git, resume):
    windows.return_value = [_win()]
    r = client.post("/api/linear/resume", json=RESUME_BODY)
    assert r.status_code == 200 and r.json() == {"mode": "existing", "pid": "p1"}
    resume.assert_not_called()


def test_a_session_id_that_is_not_a_uuid_is_422(client, transcript, resume):
    # The id is typed into a pane as `claude --resume <id>`.
    r = client.post("/api/linear/resume", json={**RESUME_BODY, "session_id": "x; rm -rf ~"})
    assert r.status_code == 422
    transcript.assert_not_called()
    resume.assert_not_called()


def test_a_resume_needs_a_ticket(client, transcript, resume):
    assert client.post("/api/linear/resume", json={**RESUME_BODY, "ticket": ""}).status_code == 422
    resume.assert_not_called()


def test_a_session_with_no_transcript_is_404(client, transcript, resume):
    transcript.return_value = None
    r = client.post("/api/linear/resume", json=RESUME_BODY)
    assert r.status_code == 404 and r.json()["detail"] == f"Claude has no transcript for session {SID}"
    resume.assert_not_called()


def test_a_refused_resume_keeps_its_detail_and_records_nothing(client, transcript, git, resume):
    from fastapi import HTTPException

    resume.side_effect = HTTPException(409, "already running outside tmux")
    r = client.post("/api/linear/resume", json=RESUME_BODY)
    assert r.status_code == 409 and r.json()["detail"] == "already running outside tmux"
    assert branch_spawn._recent_spawn == {} and branch_spawn._in_flight == set()


def test_a_resume_while_a_start_runs_on_the_branch_is_409(client, monkeypatch, transcript, git, resume):
    monkeypatch.setattr(branch_spawn, "_in_flight", {KEY})
    r = client.post("/api/linear/resume", json=RESUME_BODY)
    assert r.status_code == 409 and "already starting" in r.json()["detail"]
    resume.assert_not_called()


def test_a_start_right_after_a_resume_is_refused(client, transcript, git, resume, worktree, spawn, place):
    # The resumed Claude has not attached yet: a start would put a second Claude on the worktree.
    assert client.post("/api/linear/resume", json=RESUME_BODY).json()["mode"] == "resumed"
    r = client.post("/api/linear/start", json=BODY)
    assert r.status_code == 409 and "attached" in r.json()["detail"]
    spawn.assert_not_called()


def test_a_start_folder_outside_git_skips_the_branch_check(client, windows, transcript, git, resume):
    git.return_value = None
    windows.return_value = [_win()]
    assert client.post("/api/linear/resume", json=RESUME_BODY).json()["mode"] == "resumed"
    assert branch_spawn._recent_spawn == {}


def test_a_transcript_with_no_cwd_never_asks_git(client, transcript, git, resume):
    # git -C "" would read periscope's own folder.
    transcript.return_value.write_text(json.dumps({"type": "summary"}) + "\n")
    assert client.post("/api/linear/resume", json=RESUME_BODY).json()["mode"] == "resumed"
    git.assert_not_called()
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `uv run pytest tests/routes/test_linear.py -q -k "resume"`
Expected: FAIL. The new tests get 404 or 405 for `/api/linear/resume`, because the route does not exist.

- [ ] **Step 3: Write the route**

In `periscope/routes/linear.py`:

Add `import uuid` to the standard-library imports.

Replace the `periscope` imports with:

```python
from periscope import (
    branch_spawn,
    cleanup,
    git_pr,
    pids,
    projects,
    reviews,
    state_hub,
    store,
    turns,
    usage,
    worktree_spawn,
    worktrees,
)
from periscope.config import CLAUDE_EXEC
from periscope.repo_locks import repo_lock
from periscope.routes import sessions
from periscope.tmux import _run
```

Call `sessions._window_new_resume`, `turns.jsonl_for_session`, `git_pr.git_state_for` and `pids.stamp_new_window` through their modules, as written below. The tests patch them there.

Append at the end of the file:

```python
class ResumeBody(BaseModel):
    session_id: uuid.UUID  # typed into a pane as `claude --resume <id>`: never a free string
    ticket: str = Field(min_length=1)  # an idle-closed pane gets its pid back, and no ticket would clear its link
    title: str = ""


@router.post("/api/linear/resume")
async def linear_resume(body: ResumeBody):
    sid = str(body.session_id)
    transcript = turns.jsonl_for_session(sid)
    if transcript is None:
        raise HTTPException(404, f"Claude has no transcript for session {sid}")
    cwd = sessions._start_cwd(transcript)
    # `git -C ""` reads periscope's own folder: a transcript with no cwd has no branch.
    git = await asyncio.to_thread(git_pr.git_state_for, cwd) if os.path.isdir(cwd) else None
    if not (git and git.get("branch")):
        return await _resume(body, sid, None)
    key = (git["repo_label"], git["branch"])
    with branch_spawn.one_at_a_time(key):
        on_repo = [w for w in await state_hub.current_windows() if w.get("repo_key") == git["repo_key"]]
        claude = reviews.claude_on_branch(on_repo, {git["branch"]})
        branch_spawn.refuse_or_clear_recent_spawn(key, claude)
        if claude:
            return {"mode": "existing", "pid": claude["pid"]}
        return await _resume(body, sid, key)


async def _resume(body: ResumeBody, sid: str, key: tuple[str, str] | None) -> dict:
    pid, account = await asyncio.to_thread(_resume_pane, sid)
    if key:
        branch_spawn.note_spawn(key)
    store.set_window_fields(pid, linked_linear=body.ticket, linked_linear_title=body.title or None)
    email = await asyncio.to_thread(store.account_email, account)
    return {"mode": "resumed", "pid": pid, "session_id": sid, "email": email}


def _resume_pane(sid: str) -> tuple[str, str]:
    """Resume `sid` in a new window of `resumes`, as the dashboard's resume does: the window's pid and its account."""
    account = usage.choose_launch().account
    result = sessions._window_new_resume(
        sessions.RESUME_SESSION, f"{CLAUDE_EXEC} --resume {sid}", sid, "resume", account=account
    )
    # An idle-closed pane comes back with its own pid, stamped in the spawn; any other window gets one now.
    return result.get("pid") or pids.stamp_new_window(result["target"]), account
```

Replace the module docstring's first line with:

```python
"""POST /api/linear/start and POST /api/linear/resume — another app on this Mac starts Claude on a Linear issue's
branch or on a pull request, or opens an issue's Claude session again.
```

Then, before the line `Selecting the pane is a separate request …`, add this paragraph to the docstring:

```
A resume takes a Claude session id and a ticket. It finds the folder where the session started, refuses with the
start's guard and answers mode "existing" for a Claude on that folder's branch, else resumes the session through the
dashboard's resume path (routes/sessions._window_new_resume) and links the ticket. A session whose folder has no
branch skips the check.
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `uv run pytest tests/routes/test_linear.py -q`
Expected: all pass, the start tests and the new resume tests.

- [ ] **Step 5: Commit**

```bash
git add periscope/routes/linear.py tests/routes/test_linear.py
git commit -m "linear: POST /api/linear/resume opens an issue's Claude session again and links the issue

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 3: README, checks, full suite

**Files:**
- Modify: `README.md` (after the `/api/linear/start` paragraph, before the `GET /api/open/catalog` line)

- [ ] **Step 1: Add the README paragraph**

Insert this paragraph after the line `none to the card.`:

```markdown
`POST /api/linear/resume` takes a Claude `session_id` and a Linear issue.
Periscope resumes the session in the folder where it started, as the
dashboard's resume does, and links the issue to the card. It answers mode
`resumed` with the pane's `pid` and the account's `email`. If a Claude is
already on that folder's branch, it reports that pane and resumes nothing.
```

- [ ] **Step 2: Run the linters**

Run: `bin/check --fix && bin/check`
Expected: zero violations. `ruff format` can wrap lines in `routes/linear.py`. Keep its changes.

- [ ] **Step 3: Run the full suite**

Run: `uv run pytest -q`
Expected: all pass. If `tests/test_channel_shim.py` fails at random, run `uv sync` (see `docs/testing.md`).

- [ ] **Step 4: Commit**

```bash
git add README.md periscope/routes/linear.py
git commit -m "readme: POST /api/linear/resume

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 4: periscope PR

- [ ] **Step 1: File the Linear ticket**

Use the `linear-personal` tools (team THI, project P-THI-4), never the work workspace. Title: "Resume an issue's Claude session from another app". Note its ID, for example `THI-480`.

- [ ] **Step 2: Ask Tom before the push**

Ask for approval. Do not push without it.

- [ ] **Step 3: Push and open the PR**

```bash
git push -u origin linear-resume
gh pr create --repo tomplex/periscope --base main --head linear-resume \
  --title "THI-<n>: POST /api/linear/resume opens an issue's Claude session again" \
  --body-file "<scratchpad>/pr-body.md"
```

Write the body to `pr-body.md` in the session's scratchpad directory. It says what the route does, and lists these assumptions for the reviewer:

- `git_state_for` on a worktree gives the `repo_label` and `branch` that the start's guard key uses.
- When cleanup removed the start folder, `_window_new_resume` starts the pane in `~`, and `claude --resume` can fail there.
- The resumed pane goes into the `resumes` tmux session, as the dashboard's resume does.

End the body with:

```
🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

- [ ] **Step 4: Merge on green CI, then deploy**

Merge when CI is green and Tom agrees. On this Mac, `git -C ~/github/tomplex/periscope pull --ff-only` on `main`, then `bin/periscope restart`. Remove the worktree and the branch (`git worktree remove`, `git branch -d`). Do not use `--force`.

---

## Part 2 — todo-hub

Repo: `~/github/tdody/todo-hub`. Work in the worktree `~/github/tdody/todo-hub-worktrees/resume-in-periscope` (branch `resume-in-periscope`, which has the spec and this plan).

### Task 5: Setup

- [ ] **Step 1: Install and run the suites before any change**

```bash
cd ~/github/tdody/todo-hub-worktrees/resume-in-periscope
git fetch origin && git rebase origin/main
(cd backend && uv sync --extra dev && uv run pytest -q)
(cd app && npm ci && npx tsc --noEmit)
```

Expected: the tests pass, and tsc prints nothing.

### Task 6: `session_comment` and `latest_session`

**Files:**
- Modify: `backend/src/todohub/start.py`
- Modify: `backend/src/todohub/api.py:314-326` (`add_session_comment`) and its `from .start import` line
- Test: `backend/tests/test_start.py` (append)

- [ ] **Step 1: Write the failing tests**

In `backend/tests/test_start.py`, add to the imports:

```python
from datetime import datetime, timezone
```

and add `latest_session` and `session_comment` to the `from todohub.start import (...)` list.

Append at the end of the file:

```python
SID = "3f2a9c1e-5b7d-4e2a-9f10-2c4d6e8a0b1c"
OLD_SID = "0b1c2c4d-6e8a-4e2a-9f10-3f2a9c1e5b7d"
NOW = datetime(2026, 11, 17, 14, 32, 5, 123456, tzinfo=timezone.utc)


def test_session_comment_records_the_start_the_account_and_the_session():
    assert session_comment("you@example.com", SID, NOW) == (
        "- Started: 2026-11-17T14:32:05+00:00\n"
        "- Claude account: you@example.com\n"
        f"- Claude session: `{SID}`")
    assert "- Claude account: unknown" in session_comment(None, SID, NOW)


def test_latest_session_reads_what_session_comment_writes():
    comments = [{"body": session_comment("you@example.com", SID, NOW), "createdAt": "2026-11-17T19:32:05.000Z"}]
    assert latest_session(comments) == {"id": SID, "created": "2026-11-17T19:32:05.000Z", "email": "you@example.com"}


def test_latest_session_is_the_newest_session_comment():
    comments = [
        {"body": session_comment("you@example.com", SID, NOW), "createdAt": "2026-11-20T10:00:00.000Z"},
        {"body": "Looks good to me.", "createdAt": "2026-11-21T10:00:00.000Z"},
        {"body": session_comment("you@example.com", OLD_SID, NOW), "createdAt": "2026-11-17T10:00:00.000Z"},
    ]
    assert latest_session(comments)["id"] == SID


def test_latest_session_with_no_session_comment_is_none():
    assert latest_session([]) is None
    malformed = {"body": "- Claude session: `not-a-uuid`", "createdAt": "2026-11-17T10:00:00.000Z"}
    assert latest_session([malformed]) is None


def test_a_session_with_an_unknown_account_has_no_email():
    comments = [{"body": session_comment(None, SID, NOW), "createdAt": "2026-11-17T10:00:00.000Z"}]
    assert latest_session(comments)["email"] is None
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `cd backend && uv run pytest tests/test_start.py -q`
Expected: FAIL with `ImportError: cannot import name 'latest_session'`.

- [ ] **Step 3: Write the two functions**

In `backend/src/todohub/start.py`, add `from datetime import datetime` to the imports. After the `_SENTENCE` line, add:

```python
_SESSION = re.compile(r"^- Claude session: `([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})`$", re.M)
_ACCOUNT = re.compile(r"^- Claude account: (.+)$", re.M)
```

At the end of the file, add:

```python
def session_comment(email: str | None, session_id: str, now: datetime) -> str:
    """The comment that records a new Claude session on an issue. ``latest_session`` reads it back."""
    return (f"- Started: {now.replace(microsecond=0).isoformat()}\n"
            f"- Claude account: {email or 'unknown'}\n"
            f"- Claude session: `{session_id}`")


def latest_session(comments: list[dict]) -> dict | None:
    """{id, created, email} of the newest comment that ``session_comment`` wrote, or None. ``comments`` are Linear's
    {body, createdAt}. ``email`` is None when the comment says ``unknown``."""
    found = None
    for c in comments:
        if (m := _SESSION.search(c["body"])) and (found is None or c["createdAt"] > found["created"]):
            account = _ACCOUNT.search(c["body"])
            email = account.group(1) if account and account.group(1) != "unknown" else None
            found = {"id": m.group(1), "created": c["createdAt"], "email": email}
    return found
```

- [ ] **Step 4: Make `add_session_comment` use `session_comment`**

In `backend/src/todohub/api.py`, change the import line to:

```python
from .start import (StartError, claude_name, default_repo, fill_prompt, fill_review_prompt, latest_session,
                    remember_repo, session_comment)
```

In `add_session_comment`, replace the three-line `comment = (...)` expression with:

```python
        comment = session_comment(email, session_id, datetime.now(stats.TZ))
```

- [ ] **Step 5: Run the tests to see them pass**

Run: `cd backend && uv run pytest tests/test_start.py tests/test_periscope.py tests/test_claude_code.py -q`
Expected: all pass. The session-comment tests in `test_periscope.py` still pass, because the text is the same.

- [ ] **Step 6: Commit**

```bash
git add backend/src/todohub/start.py backend/src/todohub/api.py backend/tests/test_start.py
git commit -m "Read the newest session comment back: session_comment writes it, latest_session reads it

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 7: `Linear.issue_comments`

The name is not `comments`: `FakeLinear.comments` is already the list of the comments that a test created.

**Files:**
- Modify: `backend/src/todohub/linear.py` (after `attachment_urls`)
- Modify: `backend/tests/conftest.py` (`FakeLinear`)
- Test: `backend/tests/test_linear.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/test_linear.py`:

```python
def test_issue_comments_reads_every_page():
    def handler(request: httpx.Request):
        body = json.loads(request.content)
        assert body["variables"]["id"] == "id-ENG-1"
        if body["variables"]["after"] is None:
            page = {"nodes": [{"body": "a", "createdAt": "2026-11-17T10:00:00.000Z"}],
                    "pageInfo": {"hasNextPage": True, "endCursor": "c1"}}
        else:
            page = {"nodes": [{"body": "b", "createdAt": "2026-11-18T10:00:00.000Z"}],
                    "pageInfo": {"hasNextPage": False, "endCursor": None}}
        return httpx.Response(200, json={"data": {"issue": {"comments": page}}})

    comments = Linear("lin_key", transport=transport(handler)).issue_comments("id-ENG-1")
    assert [c["body"] for c in comments] == ["a", "b"]
```

- [ ] **Step 2: Run the test to see it fail**

Run: `cd backend && uv run pytest tests/test_linear.py -q -k issue_comments`
Expected: FAIL with `AttributeError: 'Linear' object has no attribute 'issue_comments'`.

- [ ] **Step 3: Write `issue_comments`**

In `backend/src/todohub/linear.py`, after `attachment_urls`, add:

```python
    def issue_comments(self, issue_id: str) -> list[dict]:
        """Every comment on the issue: {body, createdAt}."""
        return self._paginate(
            """
            query($id: String!, $after: String) {
              issue(id: $id) {
                comments(first: 100, after: $after) {
                  nodes { body createdAt }
                  pageInfo { hasNextPage endCursor }
                }
              }
            }
            """,
            ["issue", "comments"],
            {"id": issue_id},
        )
```

- [ ] **Step 4: Give `FakeLinear` the same method**

In `backend/tests/conftest.py`, in `FakeLinear.__init__`, after `self.comments = []`, add:

```python
        self.comment_nodes = {}    # issue id -> [{body, createdAt}], what issue_comments reads
```

After `FakeLinear.attachment_urls`, add:

```python
    def issue_comments(self, issue_id):
        return list(self.comment_nodes.get(issue_id, []))
```

- [ ] **Step 5: Run the test to see it pass**

Run: `cd backend && uv run pytest tests/test_linear.py -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add backend/src/todohub/linear.py backend/tests/conftest.py backend/tests/test_linear.py
git commit -m "Linear: issue_comments reads every comment on an issue

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 8: the popover options have the issue's session

**Files:**
- Modify: `backend/src/todohub/api.py` (`periscope_options`, its docstring and its returned dict)
- Test: `backend/tests/test_periscope.py`

- [ ] **Step 1: Write the failing tests**

In `backend/tests/test_periscope.py`, `test_options_fill_the_popover`: add `"session": None,` after `"pr_hint": "",` in the expected dict.

After `test_options_fill_the_popover`, add:

```python
def test_options_offer_the_newest_session(env, linear):
    client, _, _ = env
    linear.comment_nodes["id-ENG-1"] = [{
        "body": f"- Started: 2026-11-17T14:32:05-05:00\n- Claude account: you@example.com\n- Claude session: `{SID}`",
        "createdAt": "2026-11-17T19:32:05.000Z",
    }]
    assert client.get("/api/issues/id-ENG-1/periscope").json()["session"] == {
        "id": SID, "created": "2026-11-17T19:32:05.000Z", "email": "you@example.com"}
```

`SID` is defined lower in the file. The test reads it when it runs, so that is correct.

- [ ] **Step 2: Run the tests to see them fail**

Run: `cd backend && uv run pytest tests/test_periscope.py -q -k options`
Expected: FAIL. The answer has no `session` key.

- [ ] **Step 3: Add `session` to the options**

In `periscope_options` in `backend/src/todohub/api.py`, add to the returned dict, after `"prs": prs, "pr_hint": pr_hint,`:

```python
            # Last: when periscope is not running, the catalog call fails first and Linear is not asked.
            "session": latest_session(linear_call(lambda l: l.issue_comments(raw["id"]))),
```

Add this sentence at the end of its docstring: "Also the issue's newest Claude session (``session``), or None."

- [ ] **Step 4: Run the tests to see them pass**

Run: `cd backend && uv run pytest tests/test_periscope.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/api.py backend/tests/test_periscope.py
git commit -m "Start in periscope: the popover options have the issue's newest Claude session

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 9: `Periscope.resume` and `POST /api/issues/{id}/periscope/resume`

**Files:**
- Modify: `backend/src/todohub/periscope.py` (`Periscope`, after `start`)
- Modify: `backend/src/todohub/api.py` (a model after `PeriscopeShowIn`, a route after `periscope_start`)
- Test: `backend/tests/test_periscope.py`

- [ ] **Step 1: Write the failing tests**

In `backend/tests/test_periscope.py`:

In the `peri` fixture, add `resume_answer=httpx.Response(200, json=RESUMED)` to the `SimpleNamespace(...)` call. In `handler`, before the `/api/select` branch, add:

```python
        if request.url.path == "/api/linear/resume":
            return p.resume_answer
```

Add `resume_answer` to the fixture's docstring: "set ``resume_answer`` to change what POST /api/linear/resume answers".

After the line `STARTED = re.compile(...)`, add:

```python
RESUMED = {"mode": "resumed", "pid": "r1", "session_id": SID, "email": "you@example.com"}
```

In `test_the_routes_answer_404_when_periscope_is_off`, add to the tuple of requests:

```python
              client.post("/api/issues/id-ENG-1/periscope/resume", json={"session_id": SID}),
```

After `test_client_start_with_no_ticket_sends_none`, add:

```python
def test_client_resume(peri):
    client = Periscope(URL, transport=peri.transport)
    assert client.resume(session_id=SID, ticket="ENG-1", title="Fix") == RESUMED
    assert peri.calls == [("POST", "/api/linear/resume", {"session_id": SID, "ticket": "ENG-1", "title": "Fix"})]
```

After `test_other_periscope_errors_carry_its_detail`, add:

```python
def test_resume_sends_the_session_and_the_issue_and_adds_no_comment(env, peri, linear):
    client, db, _ = env
    r = client.post("/api/issues/id-ENG-1/periscope/resume", json={"session_id": SID})
    assert r.status_code == 200 and r.json() == {**RESUMED, "warnings": []}
    assert peri.calls == [("POST", "/api/linear/resume",
                           {"session_id": SID, "ticket": "ENG-1", "title": "Rebin Globex grades"})]
    assert linear.comments == []
    assert db.get_meta(LAST_REPO_KEY) is None


def test_a_resume_that_finds_a_claude_on_the_branch_answers_existing(env, peri):
    client, _, _ = env
    peri.resume_answer = httpx.Response(200, json={"mode": "existing", "pid": "p1"})
    r = client.post("/api/issues/id-ENG-1/periscope/resume", json={"session_id": SID})
    assert r.json() == {"mode": "existing", "pid": "p1", "warnings": []}


def test_a_resume_periscope_refuses_keeps_its_detail(env, peri):
    # Each of periscope's 409s on a resume says a different thing: the start's "already starting" would hide it.
    client, _, _ = env
    peri.resume_answer = httpx.Response(409, json={"detail": "already running outside tmux"})
    r = client.post("/api/issues/id-ENG-1/periscope/resume", json={"session_id": SID})
    assert r.status_code == 409 and r.json() == {"error": "already running outside tmux"}
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `cd backend && uv run pytest tests/test_periscope.py -q -k "resume or periscope_is_off"`
Expected: FAIL. `Periscope` has no `resume`, and the todo-hub route answers 404 or 405.

- [ ] **Step 3: Write `Periscope.resume`**

In `backend/src/todohub/periscope.py`, after `start`, add:

```python
    def resume(self, *, session_id: str, ticket: str, title: str) -> dict:
        """Open Claude session ``session_id`` again, in the folder where it started, and show ``ticket`` and its
        ``title`` on its card. {mode: "resumed", pid, session_id, email}, or {mode: "existing", pid} when a Claude is
        already on that folder's branch. A periscope without the route answers "Not Found"."""
        return self._call("POST", "/api/linear/resume", {"session_id": session_id, "ticket": ticket, "title": title})
```

- [ ] **Step 4: Write the model and the route**

In `backend/src/todohub/api.py`, after `class PeriscopeShowIn`, add:

```python
class PeriscopeResumeIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)   # from the options' session; periscope checks it is a UUID
```

After the `periscope_start` route, add:

```python
    @app.post("/api/issues/{issue_id}/periscope/resume", dependencies=periscope_auth)
    def periscope_resume(issue_id: str, body: PeriscopeResumeIn) -> dict:
        """Ask periscope to open the issue's Claude session again and link the issue to its pane. It adds no comment:
        the issue records the session already. Periscope's 409s keep their detail: each one says a different thing."""
        issue = shape_issue(linear_call(lambda l: l.get_issue(issue_id)), settings)
        result = periscope_call(lambda p: p.resume(session_id=body.session_id, ticket=issue["identifier"],
                                                   title=issue["title"]))
        return {**result, "warnings": []}
```

- [ ] **Step 5: Run the tests to see them pass**

Run: `cd backend && uv run pytest -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add backend/src/todohub/periscope.py backend/src/todohub/api.py backend/tests/test_periscope.py
git commit -m "Start in periscope: POST /api/issues/{id}/periscope/resume asks periscope to open the issue's session again

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 10: the Session row in the popover

The app has no test runner. `npx tsc --noEmit` checks the types, and Task 11 checks the popover by hand.

**Files:**
- Modify: `app/src/api.ts` (`StartOptions`, `PeriscopeStart`, `api`)
- Modify: `app/src/start.ts` (`Popover`, `openFor`, `canStart`, `runStart`, `start`, `startPopover`, a new `sessionRows`)

- [ ] **Step 1: The types and the API call**

In `app/src/api.ts`, before `export interface StartOptions`, add:

```ts
/** An issue's newest Claude session, from its session comment. */
export interface PeriscopeSession {
  id: string;
  created: string;                              // the comment's createdAt, ISO
  email: string | null;                         // the Claude account; null when the comment says unknown
}
```

In `StartOptions`, after `pr_hint?: string;`, add:

```ts
  session?: PeriscopeSession | null;            // periscope only: the issue's newest session, or null
```

In `PeriscopeStart`, replace the `mode` line with:

```ts
  mode: "spawned" | "existing" | "resumed";     // existing: a Claude was already on the branch; resumed: the issue's session
```

In the `api` object, after `startInPeriscope`, add:

```ts
  resumeInPeriscope: (issueId: string, body: { session_id: string }) =>
    call<PeriscopeStart>("POST", `/api/issues/${encodeURIComponent(issueId)}/periscope/resume`, body),
```

- [ ] **Step 2: The popover state**

In `app/src/start.ts`:

Add `PeriscopeSession` to the `import type { … } from "./api";` list, and add:

```ts
import { when } from "./issues";
```

In `interface Popover`, after `promptEdited: boolean;`, add:

```ts
  resume: boolean;                      // Resume is selected: open the issue's session again (periscope only)
```

In `openFor`, add `resume: false,` to the new popover object, after `promptEdited: false,`.

Replace `canStart` with:

```ts
/** Start can run: no start already running, and for a new session a repo, a PR or a branch, and a prompt. */
function canStart(p: Popover): boolean {
  if (p.starting) return false;
  return p.resume || (!!p.repo && (p.pr !== null || !!p.branch.trim()) && !!p.prompt.trim());
}
```

- [ ] **Step 3: The request and the toast**

In `start(i)`, after `const { target, repo, prompt, pr } = p, body = { repo, branch: p.branch, prompt };`, add:

```ts
  const session = p.resume ? p.options?.session : null;
```

and replace the request expression passed to `runStart` with:

```ts
    i.identifier, () => (session ? api.resumeInPeriscope(i.id, { session_id: session.id })
      : target === "claude-code" ? api.startInClaudeCode(i.id, body)
      : target === "cursor" ? api.startInCursor(i.id, body)
      : api.startInPeriscope(i.id, pr ? { repo, prompt, pr: pr.number } : body)));
```

In `runStart`, replace the `ctx.toast(r.mode === "existing" ? … : …, {` line with:

```ts
      ctx.toast(r.mode === "existing" ? `${what} is already open in periscope`
        : r.mode === "resumed" ? `Resumed ${what} in periscope` : `Started ${what} in periscope`,
```

The `{ label: "Show", … }` argument after it does not change.

- [ ] **Step 4: The Session row**

In `app/src/start.ts`, before `startPopover`, add:

```ts
/** The Session row and its hint: New, or Resume the issue's newest session. */
function sessionRows(p: Popover, s: PeriscopeSession, ident: string): HTMLElement[] {
  const day = new Date(s.created).toLocaleDateString([], { month: "short", day: "numeric" });
  const pick = (resume: boolean) => h("button", {
    type: "button", class: `seg${p.resume === resume ? " on" : ""}`, "aria-pressed": String(p.resume === resume),
    "data-focus": resume ? "start-resume" : "start-new", disabled: p.starting,
    onclick: () => { p.resume = resume; ctx.render(); },
  }, resume ? `Resume ${day}` : "New");
  return [
    h("div", { class: "start-field" }, h("span", {}, "Session"),
      h("span", { class: "segmented", role: "group", "aria-label": "Session" }, pick(false), pick(true))),
    h("p", { class: "start-hint" }, p.resume
      ? `Opens the ${day} conversation again, in the folder where it started. Periscope picks the Claude account.`
      : `${ident} has a session from ${when(s.created)}${s.email ? ` (${s.email})` : ""}.`),
  ];
}
```

In `startPopover`, replace:

```ts
  const go = startButton(p, run, p.target === "cursor" ? ["Open in Cursor", "Opening…"] : undefined);
```

with:

```ts
  const go = startButton(p, run, p.resume ? ["Resume", "Resuming…"]
    : p.target === "cursor" ? ["Open in Cursor", "Opening…"] : undefined);
  // The session keeps its own folder and conversation: with Resume, the other rows do not apply.
  const session = p.target === "periscope" ? o.session : null;
  const sessions = session ? sessionRows(p, session, i.identifier) : [];
```

Before `const repoHint = …`, add:

```ts
  if (p.resume && session) return frame(label, run, ...sessions, actions(p, go));
```

In the final `return frame(label, run,` call, add `...sessions,` as the first field, before the Cursor hint:

```ts
  return frame(label, run,
    ...sessions,
    p.target === "cursor"
```

- [ ] **Step 5: Check the types**

Run: `cd app && npx tsc --noEmit`
Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add app/src/api.ts app/src/start.ts
git commit -m "Start in periscope: a Session row offers New or Resume when the issue has a session

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 11: README, check by hand, PR

**Files:**
- Modify: `README.md` (section **Start in periscope**)

- [ ] **Step 1: Add the README bullet**

In `README.md`, under **Start in periscope**, after the bullet that starts with "When periscope starts a new Claude, todo-hub adds a comment", add:

```markdown
- When the issue has a session comment, the popover starts with a **Session** row: **New** (selected) or **Resume** with the newest session's date. **Resume** hides the other fields and asks periscope to open that conversation again, in the folder where it started. Periscope picks the Claude account. A resume adds no comment. If a Claude is already on that branch, the toast says so, and **Show** selects it. If the conversation runs already, or Claude deleted it, an error toast says so. Resume needs a periscope that answers `POST /api/linear/resume`.
```

- [ ] **Step 2: Check the popover by hand**

Prerequisite: Part 1 is merged and periscope restarted. Run the app from this worktree as the README says, with `app.periscope_url` set. Then check:

1. An issue with no session comment: the popover has no Session row and starts as before.
2. An issue with a session comment: the Session row shows `New | Resume <date>`, New is selected, and the hint gives the date and the email.
3. Resume selected: only the Session row, its hint and Cancel / Resume show. ↵ resumes; the toast says "Resumed ENG-… in periscope"; Show selects the pane, and the card shows the issue.
4. Resume while that Claude still runs on the branch: the toast says "… is already open in periscope".
5. Resume a session whose transcript is gone (use an issue with an old or fake session comment): an error toast with periscope's 404 text.

- [ ] **Step 3: Run the suites**

```bash
(cd backend && uv run pytest -q)
(cd app && npx tsc --noEmit)
```

Expected: the tests pass, and tsc prints nothing.

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "README: Resume in the Start in periscope popover

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 5: Ask Tom before the push, then open the PR**

Ask for approval. Then:

```bash
git push -u origin resume-in-periscope
gh pr create --repo tdody/todo-hub --base main --head resume-in-periscope \
  --title "Start in periscope: resume the issue's Claude session" --body-file "<scratchpad>/pr-body.md"
```

Write the body to `pr-body.md` in the session's scratchpad directory. It says what changed, links the periscope PR, and lists these assumptions for the reviewer:

- The newest session comment is the session that you want to resume.
- A session from Start in Claude Code resumes in periscope only when its account keeps its transcripts in the shared `~/.claude/projects`.
- Linear gives each comment's `createdAt` in UTC ISO format, so a string comparison orders them.
- Test data uses `example.com` emails only.

End the body with:

```
🤖 Generated with [Claude Code](https://claude.com/claude-code)
```
