# Start agent picker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An **Agent** row in the popovers that start in periscope: Claude Code or Antigravity, for this start only.

**Architecture:** Periscope's `GET /api/state` lists the agents it can run. The options routes send that list and the agent to select; the start routes take the agent from the popover in place of `settings.agent`. The last pick is a `meta` row in todohub.db, next to the last repo.

**Tech Stack:** FastAPI and pytest (`backend/`), TypeScript with the app's own `h()` (`app/src`), no new dependency.

Spec: `docs/superpowers/specs/2026-12-30-start-agent-picker-design.md`, part 1.

---

### Task 1: The backend lists, takes and remembers the agent

**Files:**
- Modify: `backend/src/todohub/periscope.py` (`AGENT_NAMES`, `Periscope.start_agents`, the timeout text)
- Modify: `backend/src/todohub/start.py` (`LAST_AGENT_KEY`, `default_agent`, `remember_agent`)
- Modify: `backend/src/todohub/api.py` (the two start bodies, `start_in_periscope`, `agent_options`, the two options routes, the two start routes)
- Test: `backend/tests/test_periscope.py`

- [ ] **Step 1: Write the failing tests.** `STATE` gets `"installed_agents": ["claude", "codex", "antigravity"]`. `START` and `PULL_START` get `"agent": "claude"`. The Antigravity tests post `{**START, "agent": "antigravity"}` with the Sweep agent on Claude. The exact answers of the options tests get `agents` and `agent`. New tests:

```python
AGENTS = [{"key": "antigravity", "name": "Antigravity"}, {"key": "claude", "name": "Claude Code"}]


def picks(client, path="/api/issues/id-ENG-1/periscope"):
    o = client.get(path).json()
    return [a["key"] for a in o["agents"]], o["agent"]


@pytest.mark.parametrize("env", ["claude", "antigravity"], indirect=True)
def test_options_select_the_sweep_agent_before_a_pick(env, request):
    # Codex is installed, but periscope's start route does not take it.
    assert picks(env[0]) == (["antigravity", "claude"], request.node.callspec.params["env"])


def test_a_pick_is_selected_the_next_time_and_keeps_the_sweep_agent(env, peri):
    client, db, _ = env
    peri.answer = httpx.Response(200, json={**SPAWNED, "agent": "antigravity"})
    client.post("/api/issues/id-ENG-1/periscope", json={**START, "agent": "antigravity"})
    assert picks(client)[1] == "antigravity"
    peri.catalog = SLUGGED
    assert client.get(f"{PULL}/start").json()["targets"]["periscope"]["agent"] == "antigravity"
    assert client.get("/api/settings").json()["agent"]["provider"] == "claude"
    peri.state = {**STATE, "installed_agents": ["claude"]}        # the pick is gone
    assert picks(client) == (["claude"], "claude")


def test_a_start_with_the_selected_agent_is_not_a_pick(env, peri):
    client, db, _ = env
    client.post("/api/issues/id-ENG-1/periscope", json=START)
    assert db.get_meta(LAST_AGENT_KEY) is None


@pytest.mark.parametrize("answer", [
    httpx.Response(502, json={"detail": "agy showed no composer in 15 s"}),
    httpx.Response(200, json=SPAWNED),                            # an older periscope: it started Claude
])
def test_a_pick_that_did_not_start_is_not_remembered(env, peri, answer):
    client, db, _ = env
    peri.answer = answer
    client.post("/api/issues/id-ENG-1/periscope", json={**START, "agent": "antigravity"})
    assert db.get_meta(LAST_AGENT_KEY) is None


@pytest.mark.parametrize("env", ["antigravity"], indirect=True)
def test_a_periscope_that_lists_no_agents_gives_no_choice(env, peri):
    peri.state = {"windows": []}
    assert picks(env[0]) == ([], "antigravity")


def test_a_review_sends_and_remembers_the_picked_agent(env, peri):
    client, db, _ = env
    peri.answer = httpx.Response(200, json={**SPAWNED, "agent": "antigravity"})
    client.post(f"{PULL}/periscope", json={**PULL_START, "agent": "antigravity"})
    assert peri.calls[-1][2]["agent"] == "antigravity"
    assert db.get_meta(LAST_AGENT_KEY) == "antigravity"
```

- [ ] **Step 2: Run them.** `cd backend && uv run pytest -q tests/test_periscope.py`. Expected: an import error for `LAST_AGENT_KEY`.

- [ ] **Step 3: Implement.**

`periscope.py`:

```python
AGENT_NAMES = {"antigravity": "Antigravity", "claude": "Claude Code"}    # what a start can use, A to Z

    def start_agents(self) -> list[str]:
        """The agents that a start can use on this Mac, A to Z. A periscope that does not list its agents gives none."""
        installed = self.state().get("installed_agents", [])
        return [a for a in AGENT_NAMES if a in installed]
```

`start.py`:

```python
LAST_AGENT_KEY = "start_last_agent"  # meta: the agent last picked for a start in periscope


def default_agent(db: DB, settings: Settings, agents: list[str]) -> str:
    """The agent the popover selects first from ``agents``: the last one you picked, else the Sweep agent."""
    usual = (db.get_meta(LAST_AGENT_KEY), settings.agent)
    return next((a for a in usual if a in agents), agents[0] if agents else settings.agent)


def remember_agent(db: DB, settings: Settings, agent: str) -> None:
    """Keep ``agent`` when you picked it. With no pick, a start keeps following the Sweep agent."""
    if agent != (db.get_meta(LAST_AGENT_KEY) or settings.agent):
        db.set_meta(LAST_AGENT_KEY, agent)
```

`api.py`: `agent: Literal["claude", "antigravity"]` in `PeriscopeStartIn` and `PullPeriscopeStartIn`; `start_in_periscope(what, agent, **start)` sends `agent`, warns when periscope answers another one, else calls `remember_agent`; and

```python
    def agent_options(p: Periscope) -> dict:
        """The popover's Agent row: the agents that a start can use, and the one to select."""
        found = p.start_agents()
        return {"agents": [{"key": a, "name": AGENT_NAMES[a]} for a in found], "agent": default_agent(db, settings, found)}
```

Both options routes read it with the catalog: `catalog, picks = periscope_call(lambda p: (p.catalog(), agent_options(p)))`.

- [ ] **Step 4: Run all backend tests.** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -m "Take the agent of a start in periscope from the popover"`

### Task 2: The Agent row

**Files:**
- Modify: `app/src/api.ts`, `app/src/start.ts`, `app/src/main.ts` (two shortcut lines)

- [ ] **Step 1: Types in `api.ts`.**

```ts
/** The Agent row: the agents that periscope can start on this Mac, A to Z, and the one to select. */
export interface AgentOptions {
  agents: { key: AgentProvider; name: string }[];
  agent: AgentProvider;
}
```

`StartOptions` and `PullStartTarget` extend `Partial<AgentOptions>` (periscope only). The bodies of `startInPeriscope` and `reviewInPeriscope` get `agent: AgentProvider`.

- [ ] **Step 2: The row in `start.ts`.** Session, Where and Agent share one helper:

```ts
/** A row of segments with one on. A click picks a segment and puts the focus on Start. */
function segmentRow(label: string, segs: { text: string; on: boolean; focus: string; disabled: boolean; pick: () => void }[]): HTMLElement {
  return h("div", { class: "start-field" }, h("span", {}, label),
    h("span", { class: "segmented", role: "group", "aria-label": label }, ...segs.map((s) => h("button", {
      type: "button", class: `seg${s.on ? " on" : ""}`, "aria-pressed": String(s.on), "data-focus": s.focus, disabled: s.disabled,
      onclick: () => { s.pick(); ctx.render(); focusStart(); },
    }, s.text))));
}

/** The Agent row, when periscope can start more than one agent. */
function agentRow(p: Fields, agents: AgentOptions["agents"] = []): HTMLElement | "" {
  return agents.length < 2 ? "" : segmentRow("Agent", agents.map(({ key, name }) => (
    { text: name, on: p.agent === key, focus: `start-agent-${key}`, disabled: p.starting, pick: () => { p.agent = key; } })));
}
```

`Fields` gets `agent: AgentProvider | null` (null when the target is not periscope). `openFor` and `selectTarget` set it from the options. `start` and `startReview` send it.

- [ ] **Step 3: `main.ts`.** "Start an agent on the issue in periscope" and "Open or start an agent in periscope".
- [ ] **Step 4: Check.** `cd app && npx tsc --noEmit && npm test`. Expected: no error, all pass.
- [ ] **Step 5: Look at it** in a browser with a scratch `TODOHUB_HOME` and a fake periscope: the three popovers, light and dark, a pick, Resume, Where: Claude Code, and one agent only.
- [ ] **Step 6: Commit.** `git commit -m "Pick the agent in the start popovers"`

### Task 3: README

- [ ] **Step 1:** Add the **Agent** bullet to **Start in periscope**, name it in **Review a pull request** and **Open in periscope**, and replace the Sweep agent where the text means the agent that starts.
- [ ] **Step 2: Commit.** `git commit -m "README: the Agent row"`
