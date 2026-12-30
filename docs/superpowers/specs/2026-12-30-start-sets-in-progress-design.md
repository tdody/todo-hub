# A start sets In Progress

## Goal

When you start an agent on an issue, the issue stays in Todo until someone moves it by hand. The default prompts ask the agent to do it, but a prompt that you saved does not have that sentence. A start must move the issue.

## Decisions (2026-12-30)

1. TodoHub sets a status only on a start. Pull request steps stay with Linear's Git automation, or with you.
2. The app makes the change, not the backend routes: `editIssue` in `app/src/main.ts` has Undo, the error toast and the status of an issue in another team.

## Behavior

- A start that works moves the issue to In Progress. This applies to periscope, Claude Code, Cursor and Claude Desktop in an issue's **⋯** menu, to **Resume**, and to an agent that is already on the branch.
- Only your open issues that are not started move (triage, backlog and not-started statuses, which include the waiting status). A teammate's sub-issue does not move. An issue never moves back from a later status, such as In Review.
- The status is the team's first started one, in Linear's order. There is no setting.
- A second toast says "ENG-123 moved to In Progress", with **Undo** (**⌘Z**).
- If Linear refuses the change, an error toast says so. The agent still runs.
- **Review** in To review and **Open in periscope** in Mine set no status: they start on a pull request.
- The default code and chat prompts no longer ask for In Progress. The code prompt still asks for In Review. A saved prompt does not change.

## Code

- `app/src/issues.ts`: `startedStatus(issue, states)` gives the status, or nothing for an issue that is started or closed.
- `app/src/main.ts`: `markStarted(issue)` reads the issue from your open issues, then calls `editIssue`. It counts as the usage event `start_sets_status`, not as an edit by hand.
- `app/src/start.ts`: `start()` and `openChat()` call it after a start that works.
- `backend/src/todohub/config.py`: the two default prompts. `backend/src/todohub/usage.py`: the event.

## Limits

- The app reads Linear every minute. If you move an issue in Linear and start an agent on it before the next read, the start can move it back to In Progress. Undo reverses that.
- An agent that stops does not move the issue back.

## Tests

- `app/test/issues.test.ts`: `startedStatus` for an issue in each kind of status, and for a team with no started status.
- `backend/tests/test_usage.py` compares the two event lists already.
