# Pick the agent for a start in periscope

This spec covers part 1: Claude Code and Antigravity. Part 2 (Codex) has only its contract here.

## Goal

A start in periscope always uses the agent of **Settings → Sweep agent**. The user must be able to pick the agent for each start, and the sweeps must not change.

## Decisions (2026-12-30)

1. The choice is an **Agent** row in the start popover. Not chosen: one ⋯ menu item for each agent, and a menu in the Start button.
2. The popover selects the last agent that the user picked. Before a first pick, it selects the Sweep agent. Not chosen: always the Sweep agent, and the agent pinned in periscope.

## What the user sees

The row is in the three popovers that start in periscope:

| Popover | Place of the row | The row is hidden when |
|---|---|---|
| **periscope** in an issue's ⋯ menu (**p**) | after **Session**, before **PR** and **Repo** | **Resume** is selected: TodoHub resumes only Claude sessions |
| **Review** in To review | after **Where** and its hint | **Where** is Claude Code |
| **Open in periscope** in Mine | before **Repo** | never |

- The row is a segmented control, like **Session** and **Where**. Its label is "Agent". It lists the agents from A to Z: Antigravity, Claude Code.
- It lists only the agents that periscope can run on this Mac. With fewer than two, there is no row, and the popover looks as it does today.
- A click selects the agent and puts the focus on **Start**, as **Session** and **Where** do. So ↵ then starts.
- While a start runs, the row is disabled.
- The prompt, the repo and the branch do not change with the agent.
- The ⋯ menu, the toasts and the **p** key do not change.

A pick is a start with another agent than the popover selected first, and it counts when the start works. A start with the agent that was already selected is not a pick. So a user who never picks another agent keeps following the Sweep agent. The three popovers share one memory.

## Backend

1. `periscope.py`
   - `AGENT_NAMES = {"antigravity": "Antigravity", "claude": "Claude Code"}`: the agents that periscope's start route takes, from A to Z.
   - `Periscope.start_agents()`: the keys of `AGENT_NAMES` that are in `installed_agents` of `GET /api/state`. A periscope that sends no `installed_agents` gives none.
2. `start.py`
   - `LAST_AGENT_KEY = "start_last_agent"` in the `meta` table, next to `LAST_REPO_KEY`.
   - `default_agent(db, settings, agents)`: the last picked agent if it is in `agents`, else the Sweep agent, as today. Periscope can start an agent that its list misses.
3. `api.py`
   - `GET /api/issues/{id}/periscope` adds `agents: [{key, name}]` and `agent`, the one to select.
   - `GET /api/pulls/{owner}/{name}/{number}/start` adds the same two fields to `targets.periscope`.
   - `PeriscopeStartIn` and `PullPeriscopeStartIn` get a required `agent`, one of the keys of `AGENT_NAMES`, and a required `picked`: the user changed the agent in the row. The app and the backend ship together, so there are no defaults.
   - `start_in_periscope()` takes the agent from its caller, sends it, and saves it in `LAST_AGENT_KEY` when it is picked and periscope answers it. Its warning about an older periscope compares with this agent and uses `AGENT_NAMES`.

The Sweep agent still names the new pane (`claude_name`). The session comment already uses the agent that periscope answers.

`GET /api/state` took 0.1 to 1.2 s in 4 reads on 2026-12-30, but periscope's log shows builds of more than 15 s on some days. The popover waits 5 s for it at most, and shows "Asking periscope…" as today.

## App

1. `api.ts`: `agents` and `agent` in `StartOptions` and `PullStartTarget`, for periscope only, and `agent` and `picked` in the two start bodies. The type is `AgentProvider`, which exists.
2. `start.ts`: `Fields` gets `agent`. One `agentRow()` makes the row for both popovers. The start sends `p.agent`, and `picked` when it is not the agent of the options. A change of **Where** keeps the picked agent.
3. `main.ts`, the shortcut list:
   - "Start an agent on the issue in periscope"
   - "Open or start an agent in periscope"

No new CSS: the row uses `.start-field`, `.segmented` and `.seg`.

## Docs

README, **Start in periscope**, **Review a pull request** and **Open in periscope**: add the Agent row, and replace "the agent of Settings → Sweep agent" and "the Sweep agent" where they name the agent that starts. The sentences about the pane's name stay.

## Errors

| Case | Result |
|---|---|
| Periscope older than v0.13.0 gets `antigravity` | It starts Claude Code. The toast's warning says to update periscope, as today |
| The last picked agent is no longer installed | The popover selects the Sweep agent |
| Periscope's list misses the Sweep agent | The Sweep agent starts, as today. Periscope reports a program that is really missing |
| `GET /api/state` fails, or takes more than 5 s | No row, and the Sweep agent starts. The backend log has a warning |
| Antigravity reviews a PR from a fork | Periscope does not trust the folder, so the start can fail with periscope's message. This is so today when the Sweep agent is Antigravity |

## Tests

`backend/tests/test_periscope.py`:

- The options list the installed agents, from A to Z. They leave out one that the start route does not take (`codex`).
- The options select the Sweep agent, then the last picked agent, and the Sweep agent again when periscope lists neither.
- A periscope with no `installed_agents` gives no agents, and the Sweep agent.
- A start sends the picked agent and remembers it. The next options select it. `settings.agent` does not change.
- A start with no pick saves nothing, also after another start's pick. A start that periscope refuses saves nothing.
- A PR start sends and remembers the agent, and `targets.periscope` has the two fields.

By hand, in the real app: the row in the three popovers, in light and dark, and one Antigravity start and one Claude Code start.

## Part 2: Codex (its own spec)

1. **periscope, first:** `POST /api/linear/start` takes `agent: "codex"`, starts Codex in the worktree with the prompt, and answers `agent: "codex"` and the `session_id` of the Codex session, or None.
2. **TodoHub, then:** add `codex` to `AGENT_NAMES`, to the two bodies and to the type, and a "Codex session" line to `session_comment`. The row then shows Codex by itself, when it is installed.

A TodoHub with part 2 and an older periscope gets a 422 for Codex. Its message goes into the error toast.

## Not in scope

- A model or effort choice. Periscope's start route takes no model.
- Resume for Antigravity or Codex sessions.
- A chip for Antigravity in Mine. It shows only Claude, as today.
- Antigravity CLI and the Antigravity app as start tools outside periscope. This is the next step.
