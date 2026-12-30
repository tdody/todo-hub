# Start in Antigravity CLI and Antigravity Desktop: design

Part 3 of [the agent picker](2026-12-30-start-agent-picker-design.md). It needs no change in periscope.

## Goal

An issue's **⋯** menu can start the work in Antigravity CLI (`agy` in a terminal) and in Antigravity Desktop (the Antigravity app), without periscope.

## What the user sees

- The menu lists, A to Z: Antigravity CLI, Antigravity Desktop, Claude Code, Claude Desktop, Cursor, periscope. A tool shows only when it is installed. Antigravity CLI also needs a repo in **Settings → Repos and prompts**.
- **Antigravity CLI** works like Claude Code: the popover has Repo, Branch and Prompt (the code prompt). **Start** makes or reuses the worktree and opens a terminal, where `agy` gets the prompt.
- **Antigravity Desktop** has no popover. TodoHub copies the chat prompt and opens the app. The user picks the project there, pastes the prompt and sends it. The menu item says that it copies the prompt.
- **Settings → Agent tools** has a row for each.
- A start moves the issue to In Progress with **Undo**, as in each other tool.

The name is Antigravity Desktop because "Antigravity" alone is already the CLI agent in **Settings → Sweep agent** and in the **Agent** row. Antigravity IDE is another app and is not part of this.

## Facts

| Fact | Source | Effect |
|---|---|---|
| `agy --prompt-interactive` runs a first prompt and keeps the session open | CLI reference, `agy --help` (1.6.6) | One command starts the work |
| `--settings` applies to one session and is never saved. Periscope already trusts a worktree this way | CLI reference, periscope v0.13.0 | No trust question for the user's own worktree |
| `agy` has no option for a session name or a new session's id | `agy --help` | No name from the Sweep agent, and no session comment, as for Cursor |
| The app's only documented link is `antigravity://open?prompt=…`. It takes no folder | Antigravity press page | TodoHub cannot pick the project |
| With the app open, that link sends the prompt at once, in the project the app used last | One start by hand (2.43.1) | TodoHub does not use the link: an agent could change files in the wrong project |
| With the app closed, the prompt was lost | One start by hand (2.43.1) | The same |
| `pbcopy` breaks accents when the process has no UTF-8 locale | A test with an empty environment | TodoHub sets the locale for the copy |

## Backend

1. New `antigravity.py`:
   - `is_desktop_installed()` and `copy_and_open(prompt)` for the app (`com.google.antigravity`): `pbcopy`, then `open -b`. The copy is on the server because WebKit can refuse a copy after a request.
   - `start_command(agy, worktree, branch, prompt)`: `[agy, "--settings", '{"trustedWorkspaces": ["<worktree>"]}', "--prompt-interactive=<prompt>"]`. The `=` keeps a prompt that starts with `-` a prompt. On `pr-<N>`, the branch that Review makes, it leaves out `--settings`: the code can be a fork's, so `agy` asks the user.
2. `api.py`:
   - `meta` gets `antigravity_cli` (`agents.find_agy`) and `antigravity_desktop`, read at the same time as `cursor`.
   - `POST /api/issues/{id}/antigravity-cli`: the steps of the Cursor route, but it opens a start script with `claude_code.write_script` and `open_script`. The popover asks the Claude Code route for its options, as Cursor does.
   - `POST /api/issues/{id}/antigravity-desktop`: the steps of the Claude Desktop route.
3. `usage.py`: the events `start_in_antigravity_cli` and `start_in_antigravity_desktop`.
4. `demo.py` and the tests' `conftest.py`: both tools are not installed.

## App

1. `api.ts`: the two `meta` fields, the two calls, and `antigravity-cli` in `StartTarget`.
2. `start.ts`: two rows in `agentTools`. `openDesktop` takes the tool, for the two desktop apps.
3. `settings.ts`: with Dev tools off, the card shows the two desktop apps.
4. `usage.ts`: the two events.
5. README and the texts that list the start tools.

## Errors

| Case | Result |
|---|---|
| The tool is not installed | 404 with "… is not installed." The menu does not show it |
| `agy` is not signed in | It asks in the terminal |
| The worktree fails | The message of Start in Claude Code |
| The copy fails | "Couldn't copy the prompt. Antigravity Desktop did not open." |
| The app does not open | "Could not open Antigravity Desktop." |

## Tests

- The command: the trust setting for the worktree, a prompt that starts with `-`, and quotes from an issue title that stay text in the script.
- The copy: UTF-8, before the app opens, and the app stays closed when the copy fails.
- The routes: a start opens the script in the worktree and remembers the repo, a 404 when not installed, a repo that is not in the list is refused.
- The menu and the Settings card: both tools on, off, and with no repo.
- By hand, after the user agrees: one real start in each tool, with a harmless prompt. It uses a little of the user's Antigravity quota.

## Not in scope

- **Review** in Pull requests, and a review ticket's PR. The tools are in the ⋯ menu only, as Cursor.
- A worktree for the app, a session comment, and a resume.
- A step in the first-run setup.
- Antigravity IDE, Codex and Cursor CLI.
