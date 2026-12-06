# Start my day: moons on the horizon — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The morning cover shows the issues left open on the last working day as moons on the horizon, in the order you last touched them, with "You stopped here" and Claude's next step over the last one; at Start my day the sun rises behind it.

**Architecture:** The backend gets a new optional `next` field on wrap-up items and a `GET /api/yesterday` endpoint. The endpoint reads the previous working day's Today list, asks Linear for your history entries and comments on those issues (one query), and orders the open ones by your last touch (`stats.last_touched`, a pure function). The app reads the endpoint once a day and draws the moons with a new module, `app/src/moons.ts`, in the same way as `sky.ts` draws the night sky. `coverView` and `startDay` in `main.ts` call it.

**Tech Stack:** Python 3 / FastAPI / pytest (backend), TypeScript / Vite, no framework (app), CSS keyframes, Playwright-core for the browser check.

**Spec:** `docs/superpowers/specs/2026-12-05-start-my-day-moons-design.md`. The prototype is `.impeccable/mocks/start-my-day/b2.js`, `b2.css` and `check.mjs` (gitignored, local).

**Rules for this repo (read before you start):**
- The repo is public. Do not write client names, company names, ticket IDs or work emails in code, tests, commits or the branch name. Use the neutral test names that `backend/tests/conftest.py` already uses (Globex, Initech & Co, ENG-n).
- Commits stay local on the branch. Do not push and do not open a pull request: the user asks for that.
- Every commit message ends with this line, exactly: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
- Do not touch `~/Library/Application Support/TodoHub` (the user's real data).
- Write comments and docstrings short, about current behavior, in the codebase's own words.

---

## File structure

| File | Change | Responsibility |
|---|---|---|
| `backend/src/todohub/mcp_server.py` | modify | `WrapupItem.next`: the tool's field for the next step |
| `backend/src/todohub/tools.py` | modify | `report_wrapup` keeps and clips `next` for `carry` and `move` |
| `backend/src/todohub/wrapup.py` | modify | the wrap-up prompt asks for `next` |
| `backend/src/todohub/linear.py` | modify | `Linear.touches(ids)`: one query for the viewer, the issues' history and comments |
| `backend/src/todohub/stats.py` | modify | `last_touched(data, before)`: your last touch per issue, ordered |
| `backend/src/todohub/api.py` | modify | `GET /api/yesterday` |
| `backend/tests/conftest.py` | modify | `FakeLinear.touches` |
| `backend/tests/test_wrapup.py`, `test_stats.py`, `test_api.py` | modify | tests |
| `app/src/api.ts` | modify | `Yesterday` type, `api.yesterday()` |
| `app/src/moons.ts` | create | draws, lays out and links the moons, the note, the tooltip and the brief line |
| `app/src/main.ts` | modify | state, `ensureYesterday`, `yesterdayMoons`, `coverView` and `startDay` wiring |
| `app/src/styles.css` | modify | the moons' styles and their part of the sunrise |
| `DESIGN.md` | modify | the moon colors and the morning cover's moons |

---

### Task 0: Worktree

- [ ] **Step 1: Make the worktree and branch** (use superpowers:using-git-worktrees)

```bash
cd /Users/thibaultdody/github/tdody/todo-hub
git fetch origin
git worktree add /Users/thibaultdody/dev/worktrees/todo-hub/start-my-day-moons -b start-my-day-moons origin/main
cd /Users/thibaultdody/dev/worktrees/todo-hub/start-my-day-moons/backend && uv sync --extra dev
cp -cR /Users/thibaultdody/github/tdody/todo-hub/app/node_modules ../app/node_modules
```

Without `--extra dev`, `uv run pytest` takes another pytest from the PATH and fails at import.

- [ ] **Step 2: Check the base is green**

Run: `cd backend && uv run pytest -q`
Expected: all tests pass.

From here, every path is relative to the worktree root.

---

### Task 1: The wrap-up's next step (`next`)

**Files:**
- Modify: `backend/src/todohub/mcp_server.py` (class `WrapupItem`, about line 258)
- Modify: `backend/src/todohub/tools.py` (`report_wrapup`, the item loop, about line 512)
- Modify: `backend/src/todohub/wrapup.py` (`section`, the `items` lines, about line 207)
- Test: `backend/tests/test_wrapup.py`

- [ ] **Step 1: Write the failing tests**

Add to `backend/tests/test_wrapup.py`, after `test_report_wrapup_saves_day_and_week`:

```python
def test_report_wrapup_keeps_a_next_step_for_carry_and_move(db):
    tools.report_wrapup(db, 9, day="2026-11-06", summary="", items=[
        {"identifier": "ENG-1", "action": "carry", "why": "Still first.", "next": "  Rerun the export with the new bins  "},
        {"identifier": "ENG-2", "action": "move", "move_to": "2026-11-11", "why": "Waiting.", "next": "x" * 200},
        {"identifier": "ENG-3", "action": "ask", "message": "Any news?", "why": "Blocked.", "next": "Ping Jordan"},
        {"identifier": "ENG-4", "action": "carry", "why": "Later.", "next": None}])
    items = db.get_meta("wrapups")["2026-11-06"]["items"]
    assert items[0]["next"] == "Rerun the export with the new bins"
    assert items[1]["next"] == "x" * 160
    assert "next" not in items[2] and "next" not in items[3]
```

In `test_section_lists_the_day_and_the_week`, after the line `assert "last working day of the week" in text and "`checkin`" in text and "`close`" in text`, add:

```python
    assert "also give `next`: the first concrete step" in text
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd backend && uv run pytest tests/test_wrapup.py -q`
Expected: 2 failures: `KeyError: 'next'` and the `next` assertion in the prompt test.

- [ ] **Step 3: Add the field to the tool**

In `backend/src/todohub/mcp_server.py`, class `WrapupItem`, after the `message` field:

```python
    next: str | None = Field(default=None, description="carry and move only: the first concrete step to take on it next, at most 160 characters")
```

- [ ] **Step 4: Keep and clip it**

In `backend/src/todohub/tools.py`, `report_wrapup`, between the `if action == "ask":` block and `rows.append(row)`:

```python
        step = _clip(str(it.get("next") or ""), 160)
        if step and action in ("carry", "move"):
            row["next"] = step
```

- [ ] **Step 5: Ask for it in the prompt**

In `backend/src/todohub/wrapup.py`, `section`, after these two lines:

```python
        "  - `close` when what you read shows it's already done (say what shows it: who said what, where). "
        "Only with real evidence.\n"
```

add:

```python
        "  For each `carry` and `move` item, also give `next`: the first concrete step on it, at most 160 "
        "characters, from what you read (\"Rerun the export with the new bins\"). The next morning's cover shows it.\n"
```

- [ ] **Step 6: Run the tests**

Run: `cd backend && uv run pytest tests/test_wrapup.py tests/test_mcp_server.py -q`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add backend/src/todohub/mcp_server.py backend/src/todohub/tools.py backend/src/todohub/wrapup.py backend/tests/test_wrapup.py
git commit -m "Wrap my day: keep Claude's next step for each carried or moved issue

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: When you last touched each issue

**Files:**
- Modify: `backend/src/todohub/linear.py` (after `due_date_history`, about line 263)
- Modify: `backend/src/todohub/stats.py` (imports, and after `due_slips`)
- Modify: `backend/tests/conftest.py` (class `FakeLinear`)
- Test: `backend/tests/test_stats.py`

- [ ] **Step 1: Check the field names and the order in Linear's schema**

This reads only Linear's schema and the dates of 3 history entries. It uses the user's Linear key from the Keychain; if macOS asks for Keychain access, stop and ask the user.

```bash
cd backend && uv run python - <<'EOF'
from todohub.config import get_linear_key
from todohub.linear import Linear
l = Linear(get_linear_key())
f = {x["name"] for x in l.gql('{ __type(name: "IssueHistory") { fields { name } } }')["__type"]["fields"]}
need = {"createdAt", "actor", "fromDueDate", "toDueDate", "toStateId", "toTitle", "updatedDescription", "toPriority"}
print("missing:", sorted(need - f) or "none")
n = l.gql('{ viewer { assignedIssues(first: 1) { nodes { history(first: 3) { nodes { createdAt } } } } } }')
print("order:", [h["createdAt"] for h in n["viewer"]["assignedIssues"]["nodes"][0]["history"]["nodes"]])
l.close()
EOF
```

Expected: `missing: none`, and the dates in `order:` go from newest to oldest. If a field is missing, use the field the schema lists for the same change in Step 5 and Step 6. If the dates go from oldest to newest, write `last: 100` instead of `first: 100` in both connections of Step 6.

- [ ] **Step 2: Write the failing test**

In `backend/tests/test_stats.py`, change the first import line to `from datetime import date, datetime`, and add at the end:

```python
def test_last_touched_counts_only_my_work_before_today():
    before = datetime(2026, 12, 8, tzinfo=stats.local_tz())          # Tuesday's midnight in New York
    h = lambda at, who="me", **change: {"createdAt": at, "actor": {"id": who} if who else None, **change}
    c = lambda at, who="me": {"createdAt": at, "user": {"id": who}}
    node = lambda ident, history=(), comments=(): {"id": f"id-{ident}", "identifier": ident,
                                                    "history": {"nodes": list(history)}, "comments": {"nodes": list(comments)}}
    data = {"viewer": {"id": "me"}, "issues": {"nodes": [
        node("ENG-427", [h("2026-12-07T23:31:00.000Z", toStateId="s-ip")]),                        # Mon 6:31 PM
        node("ENG-418", [h("2026-12-07T20:10:00.000Z", toTitle="Fix the export"),                  # Mon 3:10 PM
                         h("2026-12-07T23:45:00.000Z", fromDueDate="2026-12-08", toDueDate="2026-12-10")],   # Set due: planning
             [c("2026-12-08T02:00:00.000Z", "jordan")]),                                           # a teammate, 9 PM
        node("ENG-433", [h("2026-12-08T13:00:00.000Z", toStateId="s-rev")],                        # Tue 8 AM: today
             [c("2026-12-07T15:05:00.000Z")]),                                                     # Mon 10:05 AM
        node("ENG-421", [h("2026-12-07T19:00:00.000Z", None, toStateId="s-ip"),                    # an integration
                         h("2026-12-07T18:20:00.000Z", fromDueDate="2026-12-07", toDueDate="2026-12-09", toStateId="s-ip")]),
        node("ENG-409"),
    ]}}
    out = stats.last_touched(data, before)
    assert [i["identifier"] for i in out] == ["ENG-409", "ENG-433", "ENG-421", "ENG-418", "ENG-427"]
    assert [i["touched_at"] for i in out] == [None, "2026-12-07T15:05:00.000Z", "2026-12-07T18:20:00.000Z",
                                              "2026-12-07T20:10:00.000Z", "2026-12-07T23:31:00.000Z"]
    assert out[0]["id"] == "id-ENG-409"
```

- [ ] **Step 3: Run it to see it fail**

Run: `cd backend && uv run pytest tests/test_stats.py -q`
Expected: FAIL with `AttributeError: module 'todohub.stats' has no attribute 'last_touched'`.

- [ ] **Step 4: Write `last_touched`**

In `backend/src/todohub/stats.py`, change `from datetime import date, datetime, timedelta` to `from datetime import date, datetime, timedelta, timezone`, and add after `due_slips`:

```python
def _utc(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def last_touched(data: dict, before: datetime) -> list[dict]:
    """The issues of ``data`` (Linear.touches) as {id, identifier, touched_at}, oldest touch first, no touch first.
    ``touched_at`` is the later of my newest history entry and my newest comment before ``before``. An entry that
    changes only the due date is planning (the "Set due" buttons), so it does not count."""
    me = data["viewer"]["id"]

    def planning(h: dict) -> bool:
        return bool(h.get("fromDueDate") or h.get("toDueDate")) and not (
            h.get("toStateId") or h.get("toTitle") or h.get("updatedDescription") or h.get("toPriority") is not None)

    out = []
    for n in data["issues"]["nodes"]:
        times = [h["createdAt"] for h in n["history"]["nodes"] if (h.get("actor") or {}).get("id") == me and not planning(h)]
        times += [c["createdAt"] for c in n["comments"]["nodes"] if (c.get("user") or {}).get("id") == me]
        mine = [t for t in times if _utc(t) < before]
        out.append({"id": n["id"], "identifier": n["identifier"], "touched_at": max(mine, key=_utc) if mine else None})
    return sorted(out, key=lambda i: _utc(i["touched_at"]) if i["touched_at"] else datetime.min.replace(tzinfo=timezone.utc))
```

- [ ] **Step 5: Run the test**

Run: `cd backend && uv run pytest tests/test_stats.py -q`
Expected: all pass.

- [ ] **Step 6: Add the Linear query**

In `backend/src/todohub/linear.py`, after `due_date_history`:

```python
    def touches(self, ids: list[str]) -> dict:
        """The viewer's id, and these issues while open, with their history and comments (stats.last_touched)."""
        # shortcut: reads 100 history entries and 100 comments per issue, the newest; enough for a day's work
        return self.gql(
            """
            query($ids: [ID!]) {
              viewer { id }
              issues(first: 50, filter: { id: { in: $ids }, state: { type: { nin: ["completed", "canceled", "duplicate"] } } }) {
                nodes {
                  id identifier
                  history(first: 100) { nodes { createdAt actor { id } fromDueDate toDueDate toStateId toTitle updatedDescription toPriority } }
                  comments(first: 100) { nodes { createdAt user { id } } }
                }
              }
            }
            """,
            {"ids": ids},
        )
```

- [ ] **Step 7: Add it to the fake client**

In `backend/tests/conftest.py`, class `FakeLinear`, after `my_issue_dates`:

```python
    def touches(self, ids):
        self.touches_asked = list(ids)
        return {"viewer": {"id": "me"}, "issues": {"nodes": [n for n in getattr(self, "touch_nodes", []) if n["id"] in ids]}}
```

- [ ] **Step 8: Run the backend tests**

Run: `cd backend && uv run pytest -q`
Expected: all pass.

- [ ] **Step 9: Commit**

```bash
git add backend/src/todohub/linear.py backend/src/todohub/stats.py backend/tests/conftest.py backend/tests/test_stats.py
git commit -m "Read when I last touched each issue: my history entries and comments in Linear

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: `GET /api/yesterday`

**Files:**
- Modify: `backend/src/todohub/api.py` (imports at line 44; the endpoint after `brief`, about line 1677)
- Test: `backend/tests/test_api.py`

- [ ] **Step 1: Write the failing tests**

Add at the end of `backend/tests/test_api.py`:

```python
# ---- the morning cover's moons ------------------------------------------------------------------
def _touched(ident, at):
    return {"id": f"id-{ident}", "identifier": ident, "comments": {"nodes": []},
            "history": {"nodes": [{"createdAt": at, "actor": {"id": "me"}}]}}


def _last_working_day(client):
    from datetime import date
    from todohub.wrapup import previous_working_day
    return previous_working_day(date.fromisoformat(client.get("/api/today").json()["day"])).isoformat()


def test_yesterday_orders_open_issues_by_my_last_touch(env):
    client, db, fake, _ = env
    day = _last_working_day(client)
    db.set_today(day, ["id-ENG-1", "id-ENG-2", "id-ENG-3"])
    db.set_meta("wrapups", {day: {"items": [{"identifier": "ENG-2", "action": "carry", "why": "", "next": "Rerun the export"}]}})
    fake.touch_nodes = [_touched("ENG-1", "2020-01-03T10:00:00.000Z"), _touched("ENG-2", "2020-01-02T10:00:00.000Z")]  # ENG-3 closed
    r = client.get("/api/yesterday").json()
    assert fake.touches_asked == ["id-ENG-1", "id-ENG-2", "id-ENG-3"]
    assert r == {"day": day, "error": None, "issues": [
        {"issue_id": "id-ENG-2", "touched_at": "2020-01-02T10:00:00.000Z", "next": "Rerun the export"},
        {"issue_id": "id-ENG-1", "touched_at": "2020-01-03T10:00:00.000Z", "next": None}]}


def test_yesterday_keeps_the_seven_touched_last(env):
    client, db, fake, _ = env
    day = _last_working_day(client)
    db.set_today(day, [f"id-ENG-{n}" for n in range(1, 10)])
    fake.touch_nodes = [_touched(f"ENG-{n}", f"2020-01-0{n}T10:00:00.000Z") for n in range(1, 10)]
    assert [i["issue_id"] for i in client.get("/api/yesterday").json()["issues"]] == [f"id-ENG-{n}" for n in range(3, 10)]


def test_yesterday_without_a_list_or_without_linear(env, monkeypatch):
    client, db, fake, _ = env
    r = client.get("/api/yesterday").json()
    assert r["issues"] == [] and r["error"] is None and not hasattr(fake, "touches_asked")     # no list: no Linear call
    db.set_today(r["day"], ["id-ENG-1"])
    def down(ids):
        raise LinearError("Linear is down.")
    monkeypatch.setattr(fake, "touches", down)
    assert client.get("/api/yesterday").json() == {"day": r["day"], "issues": [], "error": "Linear is down."}
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd backend && uv run pytest tests/test_api.py -q -k yesterday`
Expected: 3 failures, HTTP 404 (`KeyError` or an assertion on the 404 body).

- [ ] **Step 3: Write the endpoint**

In `backend/src/todohub/api.py`, after line 44 (`from .sweep import _env, next_working_day`), add:

```python
from .wrapup import previous_working_day
```

After the `brief` endpoint (before `def todays_run`), add:

```python
    @app.get("/api/yesterday", dependencies=auth)
    def yesterday() -> dict:
        """The morning cover's moons: the last working day's Today list, still open, in the order I last touched each
        issue (stats.last_touched), with the wrap-up's next step. The 7 touched last, at most."""
        today = date.fromisoformat(today_str())
        day = previous_working_day(today).isoformat()
        ids = [i["issue_id"] for i in db.get_today(day)]
        if not ids:
            return {"day": day, "issues": [], "error": None}
        try:
            data = linear_call(lambda l: l.touches(ids))
        except HTTPException as exc:
            return {"day": day, "issues": [], "error": str(exc.detail)}
        steps = {i["identifier"]: i.get("next") for i in ((db.get_meta("wrapups", {}) or {}).get(day) or {}).get("items", [])}
        return {"day": day, "error": None, "issues": [
            {"issue_id": i["id"], "touched_at": i["touched_at"], "next": steps.get(i["identifier"])}
            for i in stats.last_touched(data, stats.midnight(today))[-7:]]}
```

- [ ] **Step 4: Run the tests**

Run: `cd backend && uv run pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/src/todohub/api.py backend/tests/test_api.py
git commit -m "Add GET /api/yesterday: the last working day's open issues by my last touch

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: The app's API call

**Files:**
- Modify: `app/src/api.ts` (a type near `Brief`; the method after `brief:` at line 757)

- [ ] **Step 1: Add the type and the call**

In `app/src/api.ts`, after the `Brief` interface, add:

```ts
/** GET /api/yesterday: the morning cover's moons, oldest touch first. */
export interface Yesterday {
  day: string;                                   // the last working day
  issues: { issue_id: string; touched_at: string | null; next: string | null }[];
  error: string | null;                          // Linear could not be read: no moons
}
```

In `export const api = {`, after the `brief:` line, add:

```ts
  yesterday: () => call<Yesterday>("GET", "/api/yesterday"),
```

- [ ] **Step 2: Type-check**

Run: `cd app && npx tsc --noEmit`
Expected: no output.

- [ ] **Step 3: Commit**

```bash
git add app/src/api.ts
git commit -m "App: read the morning cover's moons from /api/yesterday

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: `moons.ts` and its styles

**Files:**
- Create: `app/src/moons.ts`
- Modify: `app/src/styles.css` (after `@keyframes td-band-in`, about line 1071)

- [ ] **Step 1: Write the module**

Create `app/src/moons.ts`:

```ts
// The morning cover's moons: the issues left open on the last working day's Today list stand on the horizon, left to
// right in the order you last touched them, each moon's phase its status. The last one is where you stopped, with
// Claude's next step for it. At Start my day the sun rises behind it and the dawn lights the moons you checked.
import { h, svg } from "./dom";
import type { Issue } from "./api";

export type Moon = { issue: Issue; touched_at: string | null; next: string | null };

/** What the moons need from the cover. */
export type MoonsCtx = {
  day: string;                      // the last working day: its times show without a weekday
  rising: Set<string> | null;       // during the sunrise: the ids checked at Start my day
  since: number;                    // ms since the moons first showed today, so a redraw does not replay their entrance
  go: (i: Issue) => void;           // a moon's action: its checklist row, as the brief's chips do
};

const R = 13;
/** How much of the moon is lit: a new moon (a thin edge) until work starts, gibbous in review. */
const lit = (i: Issue) => (i.state.type !== "started" ? 0.06 : i.state.name === "In Review" ? 0.8 : 0.5);

/** A waxing moon lit by fraction f: the right half, then the terminator as half an ellipse; the dark side has earthshine. */
function moonIcon(f: number): SVGElement {
  const rx = (R * Math.abs(2 * f - 1)).toFixed(2);
  return svg("svg", { class: "mn-m", width: 30, height: 30, viewBox: "-15 -15 30 30", "aria-hidden": "true" },
    svg("circle", { r: R, fill: "url(#mn-earth)" }),
    svg("path", { class: "mn-lit", d: `M0 ${-R}A${R} ${R} 0 0 1 0 ${R}A${rx} ${R} 0 0 ${f > 0.5 ? 1 : 0} 0 ${-R}Z` }),
    svg("circle", { class: "mn-day", r: R }), svg("circle", { class: "mn-edge", r: R }));
}

const earth = () => svg("svg", { width: 0, height: 0, "aria-hidden": "true", style: "position: absolute" },
  svg("defs", {}, svg("radialGradient", { id: "mn-earth", cx: 0.42, cy: 0.44, r: 0.62 },
    svg("stop", { offset: 0, style: "stop-color: var(--earthshine)" }), svg("stop", { offset: 1, style: "stop-color: var(--earthshine-edge)" }))));

/** "6:31 PM" on the last working day, else "Wed 6:31 PM". */
const when = (at: string, day: string) => new Date(at).toLocaleString([],
  new Date(at).toDateString() === new Date(`${day}T12:00:00`).toDateString()
    ? { hour: "numeric", minute: "2-digit" } : { weekday: "short", hour: "numeric", minute: "2-digit" });

const where = (i: Issue) => i.client ?? i.project ?? "No project";

/** The hills' crest above the cover's bottom edge at x, from the hill's own path (viewBox 852 × 16). */
function crest(sky: HTMLElement): (x: number) => number {
  const path = sky.querySelector<SVGPathElement>(".s-hill path")!, box = path.ownerSVGElement!.getBoundingClientRect();
  const pts: [number, number][] = [];
  for (let l = 0, L = path.getTotalLength(); l <= L; l += 2) {
    const p = path.getPointAtLength(l);
    if (p.x > 852) break;
    pts.push([(p.x * box.width) / 852, ((16 - p.y) * box.height) / 16]);
  }
  return (x) => {
    const j = Math.max(1, pts.findIndex((p) => p[0] >= x)), [ax, ay] = pts[j - 1], [bx, by] = pts[j];
    return ay + ((by - ay) * (x - ax)) / (bx - ax || 1);
  };
}

/** Puts the moons, the note and the brief's short-sky line on the morning cover `sky`, whose text is `cv`. Lays them out
 *  once the cover is in the page and again when the sky's size changes; during the sunrise, only once. */
export function drawMoons(sky: HTMLElement, cv: HTMLElement, moons: Moon[], ctx: MoonsCtx): void {
  const last = moons[moons.length - 1];
  const at = (m: Moon) => (m.touched_at ? when(m.touched_at, ctx.day) : null);
  const els = moons.map((m, k) => h("button", {
    class: `mn${ctx.rising ? (ctx.rising.has(m.issue.id) ? " up" : " down") : ""}`, "data-id": m.issue.id, style: `--d: ${350 + k * 170}ms`,
    "aria-label": `${m.issue.title}, ${where(m.issue)}. ${m === last ? "You stopped here. " : ""}${m.issue.state.name}`
      + `${at(m) ? `, last touched ${at(m)}` : ""}.${m.next ? ` Next: ${m.next}` : ""}`,
    onclick: () => ctx.go(m.issue),
  }, h("span", { class: "mn-t" }, m.issue.title), h("span", { class: "mn-g" }, where(m.issue)), moonIcon(lit(m.issue))));
  const note = h("div", { class: "mn-note", style: `--d: ${350 + moons.length * 170 + 150}ms` },
    h("b", {}, at(last) ? `You stopped here · ${at(last)}` : "You stopped here"),
    last.next ? h("span", {}, h("b", { class: "nx" }, "Next"), last.next) : "");
  const tip = h("div", { class: "sky-tip mn-tip", role: "tooltip", hidden: true });
  const stage = h("div", { class: "mn-stage", style: `--since: ${ctx.since}ms` },
    earth(), ctx.rising ? h("span", { class: "mn-dawn" }) : "", ...els, note, tip);
  // In a short window the horizon is below the fold: this line of the brief says where you stopped instead.
  const line = h("p", { class: "mn-stop", hidden: true }, h("b", {}, "Stopped"), at(last) ? `at ${at(last)} on ` : "on ",
    h("button", { class: "ref", title: `${last.issue.identifier} ${last.issue.title}`, onclick: () => ctx.go(last.issue) },
      h("span", { class: "k" }, last.issue.identifier), last.issue.title),
    `.${last.next ? ` Next: ${last.next}` : ""}`);
  cv.querySelector(".cv-brief")!.append(line);
  sky.classList.add("moons");
  sky.append(stage);

  const place = () => {
    const W = sky.clientWidth, H = sky.clientHeight, y = crest(sky);
    const m = parseFloat(getComputedStyle(cv).marginLeft), slot = (W - 2 * m) / els.length;
    els.forEach((el, k) => {
      const x = m + slot * (k + 0.5);
      el.style.left = `${x.toFixed(1)}px`;
      el.style.bottom = `${(y(x) - 4).toFixed(1)}px`;
      el.style.setProperty("--w", `${(slot - 10).toFixed(0)}px`);
    });
    const lastEl = els[els.length - 1], x0 = parseFloat(lastEl.style.left);
    const short = sky.getBoundingClientRect().bottom - parseFloat(lastEl.style.bottom) > innerHeight;   // the last moon is below the window
    note.hidden = short;
    line.hidden = !short;
    // The note is centered over the last moon, inside the sky; right of Start my day and its keys when it would reach them.
    const cf = cv.querySelector<HTMLElement>(".cf")!, cfRight = cv.offsetLeft + cf.offsetLeft + cf.offsetWidth + 16;
    const nw = note.offsetWidth, centered = x0 - nw / 2;
    note.style.maxWidth = `${W - 20}px`;
    note.style.left = `${Math.max(10, Math.min(W - 10 - nw, centered < cfRight ? cfRight : centered)).toFixed(1)}px`;
    note.style.bottom = `${(parseFloat(lastEl.style.bottom) + lastEl.offsetHeight + 6).toFixed(1)}px`;
    // The checklist ends above whatever stands under Start my day (52px at least, as in styles.css).
    const under = [...els, ...(short ? [] : [note])]
      .filter((el) => (el === note ? el.offsetLeft : el.offsetLeft - el.offsetWidth / 2) < cfRight);
    cv.style.marginBottom = `${Math.max(52, ...under.map((el) => H - el.offsetTop + 10))}px`;
    // At Start my day the dawn spreads from the last moon and reaches each moon at --t, before the cover fades (58%).
    const far = Math.max(...els.map((el) => Math.abs(parseFloat(el.style.left) - x0)), 1);
    sky.style.setProperty("--moon-x", `${x0}px`);
    stage.querySelector<HTMLElement>(".mn-dawn")?.style.setProperty("left", `${x0}px`);
    for (const el of els) el.style.setProperty("--t", `${(150 + (Math.abs(parseFloat(el.style.left) - x0) / far) * 600).toFixed(0)}ms`);
  };
  let laid = "";
  const ro = new ResizeObserver(() => {
    if (!sky.isConnected) return ro.disconnect();
    const size = `${sky.clientWidth}x${sky.clientHeight}`;
    if (size === laid) return;
    laid = size;
    place();
    if (ctx.rising) ro.disconnect();          // the sunrise folds the sky: lay out once, at its start
  });
  ro.observe(sky);
  if (ctx.rising) return;

  // A moon and its row light together; a moon's tooltip opens above it and above the note.
  const byId = new Map(moons.map((m) => [m.issue.id, m]));
  const light = (id: string | null) => {
    sky.querySelectorAll(".lit").forEach((el) => el.classList.remove("lit"));
    if (id) sky.querySelectorAll(`.pk[data-id="${id}"], .mn[data-id="${id}"]`).forEach((el) => el.classList.add("lit"));
  };
  const show = (el: HTMLElement) => {
    const m = byId.get(el.dataset.id!)!;
    tip.replaceChildren(h("b", {}, `${m.issue.state.name}${at(m) ? ` · last touched ${at(m)}` : ""}`),
      h("span", {}, h("span", { class: "k" }, m.issue.identifier), m.issue.title),
      m.next ? h("span", { class: "nx" }, h("b", {}, "Next"), m.next) : "");
    const box = stage.getBoundingClientRect(), r = el.getBoundingClientRect(), x = r.left - box.left + r.width / 2;
    const top = note.hidden ? r.top : Math.min(r.top, note.getBoundingClientRect().top), flip = x > box.width - 280;
    tip.classList.toggle("flip", flip);
    tip.style.left = `${flip ? x - 10 : x + 10}px`;
    tip.style.top = `${top - box.top - 6}px`;
    tip.hidden = false;
  };
  /** Scrolls the checklist, not the page, so the row lit from its moon shows. */
  const reveal = (row: HTMLElement | null) => {
    const list = row?.closest<HTMLElement>(".pks");
    if (!row || !list) return;
    const a = list.getBoundingClientRect(), b = row.getBoundingClientRect();
    if (b.top < a.top) list.scrollTop -= a.top - b.top + 6;
    else if (b.bottom > a.bottom) list.scrollTop += b.bottom - a.bottom + 6;
  };
  const point = (t: Element | null) => {
    const moon = t?.closest<HTMLElement>(".mn") ?? null, row = t?.closest<HTMLElement>(".pk[data-id]") ?? null;
    light(moon?.dataset.id ?? row?.dataset.id ?? null);
    if (!moon) { tip.hidden = true; return; }
    show(moon);
    reveal(sky.querySelector<HTMLElement>(`.pk[data-id="${moon.dataset.id}"]`));
  };
  sky.addEventListener("pointerover", (e) => point(e.target as Element));
  sky.addEventListener("pointerleave", () => point(null));
  sky.addEventListener("focusin", (e) => point(e.target as Element));
  sky.addEventListener("focusout", (e) => { if (!sky.contains(e.relatedTarget as Node | null)) point(null); });
  const onKey = (e: KeyboardEvent) => {
    if (!sky.isConnected) return document.removeEventListener("keydown", onKey);
    if (e.key === "Escape") point(null);       // closes a moon's tooltip
  };
  document.addEventListener("keydown", onKey);
}
```

- [ ] **Step 2: Add the styles**

In `app/src/styles.css`, after the line `@keyframes td-band-in { 0%, 88% { opacity: 0; } 100% { opacity: 1; } }`, add:

```css

/* The morning cover's moons (moons.ts): the last working day's open issues on the horizon, "You stopped here" over the
   last one. The colors are fixed, like the rest of the sky (DESIGN.md, Sky). */
.mn-stage { position: absolute; inset: 0; z-index: 2; pointer-events: none;
  --moon-ink: #140f26; --moon-light: #fff3dc; --moon-day: #fff1d6; --earthshine: #57507f; --earthshine-edge: #241d40;
  --dawn: 255, 206, 150; --moon-edge-up: rgba(150, 86, 60, .8); }
.mn { position: absolute; transform: translateX(-50%); display: flex; flex-direction: column; align-items: center; max-width: var(--w);
  padding: 0 2px; border: 0; border-radius: 6px; background: none; color: var(--moon-ink); font: inherit; pointer-events: auto; cursor: pointer;
  animation: mn-in 520ms cubic-bezier(.16, 1, .3, 1) calc(var(--d) - var(--since, 0ms)) both; }
.mn-t, .mn-g { max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height: 1.3; }
.mn-t { font-size: 12px; font-weight: 600; }
.mn-g { font-size: 11px; }
.mn-m { display: block; margin-top: 3px; overflow: visible; transition: transform .12s ease-out; }
.mn-lit { fill: var(--moon-light); }
.mn-day { fill: var(--moon-day); opacity: 0; }
.mn-edge { fill: none; stroke: rgba(255, 243, 220, .5); stroke-width: 1; }
.mn.lit .mn-m { transform: scale(1.12); filter: drop-shadow(0 0 6px rgba(255, 236, 210, .85)); }
.td-sky.cover .mn:focus-visible { outline-color: var(--moon-ink); }        /* the sky's white ring is lost on the dawn */
.td-sky.cover .pk.lit { background: rgba(255,255,255,.07); }
/* Where you stopped: a small night panel, darker than the checklist's because it stands on the dawn. */
.mn-note { position: absolute; display: flex; flex-direction: column; align-items: center; gap: 1px; padding: 4px 10px; border-radius: 8px;
  background: rgba(16, 14, 36, .55); border: 1px solid rgba(255, 255, 255, .2); color: #fff; font-size: 12px; line-height: 1.4;
  white-space: nowrap; animation: td-fade-in 420ms ease-out calc(var(--d) - var(--since, 0ms)) both; }
.mn-note[hidden] { display: none; }
.mn-note b { font-weight: 600; }
.mn-note > span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; color: rgba(255, 255, 255, .9); }
.mn-note .nx { margin-right: 6px; color: #f4c08a; }
.mn-tip { z-index: 4; }
.mn-tip .nx { color: rgba(255, 255, 255, .9); }
.mn-tip .nx b { margin-right: 4px; }
@keyframes mn-in { from { opacity: 0; transform: translate(-50%, 8px); } }

/* Start my day with moons: the sun rises behind the last moon, then takes its place in the band as the sky folds; the
   dawn spreads from there and each checked moon fills with light when it arrives (--t); the others dim with the text.
   All of it is offset by --elapsed, as the sunrise is, so a redraw goes on from where it was. */
.td-sky.rising.moons .s-sun { animation-name: td-sun, mn-sun-x; }
@keyframes mn-sun-x { 0%, 70% { left: var(--moon-x); } 100% { left: var(--sun-x); } }
.mn-dawn { position: absolute; bottom: 0; width: 1600px; height: 1600px; margin: 0 0 -800px -800px; border-radius: 50%;
  background: radial-gradient(closest-side, rgba(var(--dawn), .85), rgba(var(--dawn), .34) 55%, rgba(var(--dawn), 0));
  animation: mn-dawn 2350ms calc(var(--elapsed, 0ms) * -1) both; }
@keyframes mn-dawn { 0% { transform: scale(0); opacity: 0; animation-timing-function: cubic-bezier(.2, .7, .2, 1); } 8% { opacity: 1; }
  45% { transform: scale(1); } 58% { opacity: 1; } 70%, 100% { transform: scale(1); opacity: 0; } }
.td-sky.rising .mn { animation: mn-set 2350ms calc(var(--elapsed, 0ms) * -1) both; }
.td-sky.rising .mn.down { animation-name: mn-dim; }
.td-sky.rising .mn.up .mn-m { animation: mn-glow 500ms ease-out calc(var(--t) - var(--elapsed, 0ms)) both; }
.td-sky.rising .mn.up .mn-day { animation: mn-fill 500ms ease-out calc(var(--t) - var(--elapsed, 0ms)) both; }
.td-sky.rising .mn.up .mn-edge { animation: mn-edge 500ms ease-out calc(var(--t) - var(--elapsed, 0ms)) both; }
.td-sky.rising :is(.mn-t, .mn-g, .mn-note) { animation: mn-out 2350ms calc(var(--elapsed, 0ms) * -1) both; }
@keyframes mn-set { 0%, 58% { opacity: 1; } 68%, 100% { opacity: 0; } }
@keyframes mn-dim { 0% { opacity: 1; } 13%, 58% { opacity: .35; } 68%, 100% { opacity: 0; } }
@keyframes mn-glow { to { transform: scale(1.12); filter: drop-shadow(0 0 7px rgba(255, 190, 110, .95)); } }
@keyframes mn-fill { to { opacity: 1; } }
@keyframes mn-edge { to { stroke: var(--moon-edge-up); stroke-width: 1.4; } }
@keyframes mn-out { 13%, 100% { opacity: 0; } }
```

The existing rule `@media (prefers-reduced-motion: reduce) { .td-sky, .td-sky * { animation: none !important; ... } }` makes the moons show at once with Reduce motion; do not add another.

- [ ] **Step 3: Type-check**

Run: `cd app && npx tsc --noEmit`
Expected: no output. (`moons.ts` is not used yet; Task 6 uses it.)

- [ ] **Step 4: Commit**

```bash
git add app/src/moons.ts app/src/styles.css
git commit -m "Morning cover: draw yesterday's open issues as moons on the horizon

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Wire the moons into the cover and the sunrise

**Files:**
- Modify: `app/src/main.ts` (imports at lines 20 and 24; `state` at about line 97; `coverView` at about line 2513; `startDay` at about line 2598)

- [ ] **Step 1: Imports**

After line 20 (`import { drawSky, icon as skyIcon } from "./sky";`), add:

```ts
import { drawMoons } from "./moons";
import type { Moon } from "./moons";
```

In the `import type { ... } from "./api";` line (line 24), add `Yesterday` to the list.

- [ ] **Step 2: State**

In `state`, after the `coverApproved` line, add:

```ts
  yesterday: null as Yesterday | null, // the morning cover's moons (GET /api/yesterday)
  yesterdayFor: "",                   // the day they were read for: once a day
  moonsAt: 0,                         // when the moons first showed that day (ms), so a redraw does not replay their entrance
  planRiseChecked: null as Set<string> | null, // what was checked at Start my day: the moons it lights during the sunrise
```

- [ ] **Step 3: Read them once a day**

Before `function coverView(`, add:

```ts
/** The morning cover's moons, read the first time the cover shows each day. Without them the cover is as before. */
function ensureYesterday(day: string) {
  if (state.yesterdayFor === day) return;
  state.yesterdayFor = day;
  state.yesterday = null;
  state.moonsAt = 0;
  api.yesterday()
    .then((y) => { state.yesterday = y; if (state.tab === "today" && !editing()) render(); })
    .catch(() => undefined);
}

/** Yesterday's open issues as moons, with the issues the app has; one closed since then drops out. */
function yesterdayMoons(): Moon[] {
  return (state.yesterday?.issues ?? []).flatMap((m) => {
    const issue = state.issues.find((i) => i.id === m.issue_id && isOpen(i));
    return issue ? [{ issue, touched_at: m.touched_at, next: m.next }] : [];
  });
}
```

- [ ] **Step 4: Draw them in `coverView`**

In `coverView`, replace the `return h("section", { ... }, ...skyLayers(), h("div", { class: "cv" }, ...), bandText(b, sun.x < 50));` statement (from `return h("section", {` to the end of the function) with:

```ts
  const cv = h("div", { class: "cv" },
    h("h2", {}, "Good morning."),
    brief,
    picks.length || approved.length || already.length ? h("div", { class: "pks", role: "group", "aria-label": "What you'll take on today" },
      group(fromClaude ? "Claude suggests" : "Suggested from due dates", picks.map((p) => row(p.issue, p.why, p.minutes)), by),
      group("Approved this morning", approved.map((a) => row(a.issue, a.why, null))),
      group("Already on Today", already.map((i) => row(i, planAside(b, i)?.why ?? "", null)))) : "",
    h("div", { class: "cf" }, h("button", { class: "start", onclick: () => void startDay(b) }, ...coverFooter(b).label),
      h("span", { class: "tally n" }, ...coverFooter(b).tally)));
  const section = h("section", {
    class: `td-sky cover${rising ? " rising" : ""}`, "aria-label": "Plan your day",
    style: `${sun.vars}; --elapsed: ${rising ? Math.min(Date.now() - state.planRiseAt, RISE_MS) : 0}ms`,
  }, ...skyLayers(), cv, bandText(b, sun.x < 50));
  ensureYesterday(b.day);
  const moons = yesterdayMoons();
  if (moons.length) {
    state.moonsAt ||= Date.now();
    drawMoons(section, cv, moons, { day: state.yesterday!.day, rising: rising ? state.planRiseChecked : null,
      since: Date.now() - state.moonsAt, go: focusRow });
  }
  return section;
}
```

The `cv` children are the same as before; only the structure changes, so `drawMoons` gets the section and its text.

- [ ] **Step 5: Keep the checks for the sunrise**

In `startDay`, replace these two lines:

```ts
  state.planRiseAt = reduce ? 0 : Date.now();
  if (!reduce) window.setTimeout(() => { if (state.tab === "today") render(); }, RISE_MS + 50);
```

with:

```ts
  state.planRiseAt = reduce ? 0 : Date.now();
  state.planRiseChecked = reduce ? null : checked;    // the moons light these while the sun rises, across redraws
  if (!reduce) window.setTimeout(() => { state.planRiseChecked = null; if (state.tab === "today") render(); }, RISE_MS + 50);
```

- [ ] **Step 6: Build**

Run: `cd app && npm run build`
Expected: `tsc` prints nothing and `vite build` ends with `✓ built in …`.

- [ ] **Step 7: Commit**

```bash
git add app/src/main.ts
git commit -m "Morning cover: show the moons, and light the checked ones at Start my day

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: DESIGN.md

**Files:**
- Modify: `DESIGN.md` (front matter colors after `sky-amber`, line 53; `### Sky`, line 351; `### The Today Sky`, lines 598–603)

- [ ] **Step 1: Add the colors to the front matter**

After `  sky-amber: "#f4c08a"`, add:

```yaml
  moon-ink: "#140f26"
  moon-light: "#fff3dc"
  moon-day: "#fff1d6"
  earthshine: "#57507f"
  earthshine-edge: "#241d40"
```

- [ ] **Step 2: Name them in `### Sky`**

After the `- **Sky Amber** (`sky-amber`): …` bullet, add:

```markdown
- **The moons** (`moon-ink`, `moon-light`, `moon-day`, `earthshine` to `earthshine-edge`): the morning cover's moons on the horizon. Moon Ink is their labels and focus ring, because white fails on the bright dawn (Moon Ink measures 4.8:1 or more there). Moon Light is a moon's lit part and Earthshine its dark part. At Start my day a warm dawn glow (`rgb(255 206 150)`, 85% to 0) spreads from the last moon, and each checked moon fills with Moon Day under a warm rim (`rgb(150 86 60 / .8)`).
```

- [ ] **Step 3: Describe them in `### The Today Sky`**

After the `- **Sunrise:** …` bullet, add:

```markdown
- **Moons:** on the morning cover, the issues left open on the last working day's Today list stand on the hills as 26px moons, left to right in the order you last touched them (at most 7). A moon's phase is its status: new until work starts, half in progress, gibbous in review. Its title (12px, 600) and its client or project (11px) sit above it in Moon Ink. Over the last moon, a small night panel (55% night, a 20% white hairline) says "You stopped here" with the time, then Claude's next step after "Next" in Sky Amber. A moon and its checklist row light together; a moon's tooltip gives its status, when you last touched it and the next step, and a click goes to its row. When the window is too short to show the horizon, the brief gets a third line: "Stopped at … on" and the issue's chip. At Start my day the sun rises behind the last moon, the dawn spreads from it, the checked moons fill with light and the others dim.
```

In the bullet `- On any sky, keys are light-on-dark and focus is a 2px white outline offset 2px.`, replace the end with:

```markdown
- On any sky, keys are light-on-dark and focus is a 2px white outline offset 2px; on a moon the outline is Moon Ink.
```

- [ ] **Step 4: Commit**

```bash
git add DESIGN.md
git commit -m "DESIGN.md: the morning cover's moons and their colors

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Browser check on fake data (Chromium and WebKit)

This check is not committed: the repo has no browser tests. It runs the real app build against a fake backend, with no real data. Put the files in `${TMPDIR}todohub-moons-check/` (outside the repo).

**Files:**
- Create: `${TMPDIR}todohub-moons-check/serve.py`
- Create: `${TMPDIR}todohub-moons-check/check.mjs`

- [ ] **Step 1: Write the fake backend**

Create `${TMPDIR}todohub-moons-check/serve.py`:

```python
"""A fake TodoHub backend for the moons check: FakeLinear, Tuesday 2026-12-08 9 AM in New York, Monday's Today list and
wrap-up. Usage: TODOHUB_HOME=<scratch> python serve.py <worktree> <port>"""
import os
import sys
from datetime import datetime

repo, port = sys.argv[1], int(sys.argv[2])
sys.path.insert(0, f"{repo}/backend/tests")
os.environ.update(TZ="America/New_York", TODOHUB_TOKEN="x", LINEAR_API_KEY="lin_test")

import uvicorn
from conftest import FakeLinear, make_issue
from todohub import api, logos, pulls, stats
from todohub.config import load_settings
from todohub.db import DB
from todohub.sources import SourceError


class Tuesday(datetime):
    @classmethod
    def now(cls, tz=None):
        t = datetime(2026, 12, 8, 9, 0, tzinfo=stats.local_tz())
        return t.astimezone(tz) if tz else t.replace(tzinfo=None)


def no_gh(*args, **kwargs):
    raise SourceError("gh is off in this check")


api.datetime = Tuesday                  # today_str() reads it: the backend's day is Tuesday
pulls.read = no_gh                       # no real pull requests
logos.logos_for = lambda settings, clients: {c: None for c in clients}

fake = FakeLinear()


def issue(ident, title, state="Todo", stype="unstarted", client=None, project=None):
    i = make_issue(ident, title, client=client)
    i["state"] = {"id": f"s-{state}", "name": state, "type": stype}
    if project:
        i["project"] = {"id": f"p-{project}", "name": project}
    return i


fake.issues = [
    issue("ENG-409", "Write the churn memo", client="Globex"),
    issue("ENG-433", "Review the scoring change", "In Review", "started", project="Scoring"),
    issue("ENG-421", "Clean the March export", "In Progress", "started", client="Initech & Co"),
    issue("ENG-418", "Fix the export pagination", client="Globex"),
    issue("ENG-427", "Split the invoice job", "In Progress", "started", project="Billing"),
]
me = lambda at, **change: {"createdAt": at, "actor": {"id": "me"}, **change}
node = lambda ident, history=(), comments=(): {"id": f"id-{ident}", "identifier": ident,
                                                "history": {"nodes": list(history)}, "comments": {"nodes": list(comments)}}
fake.touch_nodes = [
    node("ENG-409"),
    node("ENG-433", [me("2026-12-08T13:00:00.000Z", toStateId="s-rev")], [{"createdAt": "2026-12-07T15:05:00.000Z", "user": {"id": "me"}}]),
    node("ENG-421", [me("2026-12-07T18:20:00.000Z", toStateId="s-ip")]),
    node("ENG-418", [me("2026-12-07T20:10:00.000Z", toTitle="Fix the export pagination"),
                     me("2026-12-07T23:45:00.000Z", fromDueDate="2026-12-08", toDueDate="2026-12-10")]),
    node("ENG-427", [me("2026-12-07T23:31:00.000Z", toStateId="s-ip")]),
]
settings = load_settings()
db = DB(settings.db_path)
ids = [i["id"] for i in fake.issues]
db.set_today("2026-12-07", ids)
db.set_today("2026-12-08", ids)          # Wrap my day carried them all
db.set_meta("wrapups", {"2026-12-07": {"day": "2026-12-07", "items": [
    {"identifier": "ENG-427", "action": "carry", "why": "", "next": "Move the PDF step into its own job, then rerun the March batch"},
    {"identifier": "ENG-418", "action": "carry", "why": "", "next": "Ask which page size the export expects"}]}})
api.TAURI_ORIGINS.append("http://127.0.0.1:1430")
uvicorn.run(api.create_app(settings, db, linear_factory=lambda: fake, sweep_launcher=lambda args: None),
            host="127.0.0.1", port=port, log_level="warning")
```

- [ ] **Step 2: Write the check**

Create `${TMPDIR}todohub-moons-check/check.mjs`:

```js
// The moons on the app's morning cover, against serve.py, in Chromium and WebKit at 1120×800, 760×800 and 760×520, then
// the empty, no-wrap-up and Reduce-motion cases. Run: node check.mjs <playwright-core dir> <app url> <backend url>
import { createRequire } from "node:module";
import { existsSync } from "node:fs";

const [pwDir, APP, BACKEND] = process.argv.slice(2);
const { chromium, webkit } = createRequire(import.meta.url)(pwDir);
const ORDER = ["ENG-409", "ENG-433", "ENG-421", "ENG-418", "ENG-427"].map((x) => `id-${x}`);
const failed = [];

// The moons and the note against the cover's text, against each other, and inside the sky.
const overlaps = () => {
  const box = (el) => el.getBoundingClientRect();
  const hit = (a, b) => a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1;
  const text = [...document.querySelectorAll(".cv h2, .cv-brief p:not([hidden]), .pks, .cf .start, .cf .tally")].map((el) => [el, box(el)]);
  const marks = [...document.querySelectorAll(".mn, .mn-note:not([hidden])")];
  const out = [];
  for (const m of marks) for (const [el, r] of text) if (hit(box(m), r)) out.push(`${m.className} × ${el.className || el.tagName}`);
  for (let i = 0; i < marks.length; i++) for (let j = i + 1; j < marks.length; j++)
    if (hit(box(marks[i]), box(marks[j]))) out.push(`${marks[i].className} × ${marks[j].className}`);
  const sky = document.querySelector(".td-sky.cover").getBoundingClientRect();
  for (const m of marks) { const r = box(m); if (r.left < sky.left || r.right > sky.right || r.top < sky.top) out.push(`${m.className} outside the sky`); }
  return out;
};

for (const type of [chromium, webkit]) {
  if (!existsSync(type.executablePath())) { console.log(`${type.name()}: no browser at ${type.executablePath()}`); continue; }
  const browser = await type.launch();
  const open = async (w, h, { reduce = false, change = null } = {}) => {
    const context = await browser.newContext({ viewport: { width: w, height: h }, timezoneId: "America/New_York",
      reducedMotion: reduce ? "reduce" : "no-preference" });
    await context.addInitScript((url) => {
      window.__TAURI_INTERNALS__ = { invoke: async (cmd) => (cmd === "backend_info" ? { url, token: "x", error: null } : null),
        transformCallback: () => 0 };
    }, BACKEND);
    const page = await context.newPage();
    page.errors = [];
    page.on("pageerror", (e) => page.errors.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error") console.log(`  (${type.name()} console) ${m.text()}`); });
    if (change) await page.route("**/api/yesterday", async (r) => {
      if (r.request().method() !== "GET") return r.continue();
      const res = await r.fetch();
      await r.fulfill({ response: res, json: change(await res.json()) });
    });
    await page.clock.install({ time: new Date("2026-12-08T09:00:00-05:00") });
    await page.goto(APP);
    await page.waitForSelector(".td-sky.cover", { timeout: 15000 });
    return page;
  };
  const check = (where, cond, what) => { if (!cond) failed.push(`${where}: ${what}`); };

  for (const [w, h] of [[1120, 800], [760, 800], [760, 520]]) {
    const where = `${type.name()} ${w}×${h}`, page = await open(w, h);
    await page.waitForSelector(".mn", { timeout: 15000 });
    await page.waitForTimeout(2600);                       // the entrance
    await page.screenshot({ path: `shots/${w}x${h}-cover-${type.name()}.png` });
    const bad = await page.evaluate(overlaps);
    check(where, !bad.length, `overlaps: ${bad.join(", ")}`);
    const facts = await page.evaluate(() => ({
      order: [...document.querySelectorAll(".mn")].map((m) => m.dataset.id),
      note: !document.querySelector(".mn-note").hidden, line: !document.querySelector(".mn-stop").hidden,
      noteText: document.querySelector(".mn-note").innerText,
    }));
    check(where, facts.order.join() === ORDER.join(), `moon order ${facts.order}`);
    check(where, facts.note === (h === 800) && facts.line === (h !== 800), `note ${facts.note}, brief line ${facts.line}`);
    if (facts.note) check(where, /You stopped here · 6:31\sPM/.test(facts.noteText) && /Move the PDF step/.test(facts.noteText), `note: ${facts.noteText}`);
    if (w === 1120) {                                      // a resize lays the moons out again
      await page.setViewportSize({ width: 900, height: h });
      await page.waitForTimeout(200);
      const moved = await page.evaluate(overlaps);
      check(where, !moved.length, `after a resize to 900: ${moved.join(", ")}`);
      await page.setViewportSize({ width: w, height: h });
      await page.waitForTimeout(200);
    }
    // A row lights its moon; a moon lights its row, scrolls it into the checklist's view, and its tooltip is above the note.
    await page.hover('.pk[data-id="id-ENG-418"]');
    check(where, await page.locator('.mn[data-id="id-ENG-418"]').evaluate((m) => m.classList.contains("lit")), "the row does not light its moon");
    await page.hover('.mn[data-id="id-ENG-427"]');
    check(where, await page.evaluate(() => {
      const r = document.querySelector('.pk[data-id="id-ENG-427"]'), a = r.closest(".pks").getBoundingClientRect(), b = r.getBoundingClientRect();
      const tip = document.querySelector(".mn-tip"), note = document.querySelector(".mn-note");
      return r.classList.contains("lit") && b.top >= a.top - 1 && b.bottom <= a.bottom + 1 && !tip.hidden
        && (note.hidden || tip.getBoundingClientRect().bottom <= note.getBoundingClientRect().top + 1);
    }), "the moon's row is not lit in view, or the tooltip covers the note");
    await page.screenshot({ path: `shots/${w}x${h}-hover-${type.name()}.png` });
    // Escape closes the tooltip; Enter on a moon goes to its row and does not start the day.
    await page.keyboard.press("Escape");
    check(where, await page.evaluate(() => document.querySelector(".mn-tip").hidden), "Escape leaves the tooltip open");
    await page.mouse.move(5, 5);
    await page.focus('.mn[data-id="id-ENG-421"]');
    await page.keyboard.press("Enter");
    check(where, await page.evaluate(() => document.activeElement?.dataset.id === "id-ENG-421" && document.activeElement.classList.contains("pk")
      && !document.querySelector(".rising")), "Enter on a moon does not go to its row, or starts the day");
    // Uncheck ENG-409 and start: after the save's redraw it is dim and the others fill; then the band.
    await page.click('.pk[data-id="id-ENG-409"]');
    await page.click(".td-sky.cover .start");
    await page.waitForTimeout(900);
    await page.screenshot({ path: `shots/${w}x${h}-rising-${type.name()}.png` });
    const rise = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll(".mn")].map((m) => [m.dataset.id, m.className])));
    check(where, /\bdown\b/.test(rise["id-ENG-409"] ?? "") && ORDER.slice(1).every((id) => /\bup\b/.test(rise[id] ?? "")),
      `during the sunrise: ${JSON.stringify(rise)}`);
    check(where, await page.evaluate(() => !!document.querySelector(".mn-dawn")), "no dawn during the sunrise");
    await page.waitForTimeout(1700);
    check(where, await page.evaluate(() => !!document.querySelector(".td-sky.band") && !document.querySelector(".mn")), "no band after the sunrise");
    check(where, !page.errors.length, `errors: ${page.errors.join(" | ")}`);
    await page.context().close();
  }

  // The edge cases, at 1120×800.
  const where = `${type.name()} 1120×800`;
  let page = await open(1120, 800, { change: (y) => ({ ...y, issues: [] }) });
  await page.waitForTimeout(1500);
  check(where, await page.evaluate(() => !document.querySelector(".mn-stage") && !document.querySelector(".mn-stop")), "no open issue: moons drawn");
  await page.click(".td-sky.cover .start");
  await page.waitForTimeout(2600);
  check(where, await page.evaluate(() => !!document.querySelector(".td-sky.band")), "no open issue: no band after Start my day");
  await page.context().close();
  page = await open(1120, 800, { change: (y) => ({ ...y, issues: y.issues.map((i) => ({ ...i, next: null })) }) });
  await page.waitForSelector(".mn");
  await page.waitForTimeout(2600);
  await page.hover('.mn[data-id="id-ENG-427"]');
  const text = await page.evaluate(() => document.querySelector(".td-sky.cover").innerText);
  check(where, !/NaN|undefined|null|Next/.test(text) && /You stopped here/.test(text), "no wrap-up: NaN, undefined, null or a Next line");
  await page.context().close();
  page = await open(1120, 800, { reduce: true });
  await page.waitForSelector(".mn");
  check(where, await page.evaluate(() => getComputedStyle(document.querySelector(".mn")).opacity === "1"), "Reduce motion: the moons are not shown at once");
  await page.click(".td-sky.cover .start");
  check(where, await page.evaluate(() => !!document.querySelector(".td-sky.band")), "Reduce motion: no band at once");
  check(where, !page.errors.length, `errors: ${page.errors.join(" | ")}`);
  await page.context().close();
  await browser.close();
}
console.log(failed.length ? `FAILED ${failed.length}:\n  ${failed.join("\n  ")}` : "all checks pass");
process.exitCode = failed.length ? 1 : 0;
```

- [ ] **Step 3: Start the fake backend and the app build** (each command in the background)

```bash
W=$(git rev-parse --show-toplevel); C="${TMPDIR}todohub-moons-check"; mkdir -p "$C/home" "$C/shots"
cd "$W/backend" && TODOHUB_HOME="$C/home" uv run python "$C/serve.py" "$W" 8793
```

```bash
cd "$(git rev-parse --show-toplevel)/app" && npm run build && npx vite preview --port 1430 --strictPort --host 127.0.0.1
```

Wait for both:

```bash
curl -s --retry-connrefused --retry 30 --retry-delay 1 http://127.0.0.1:8793/api/health && curl -s --retry-connrefused --retry 30 --retry-delay 1 -o /dev/null -w "%{http_code}\n" http://127.0.0.1:1430/
```

Expected: `{"ok":true}` then `200`.

- [ ] **Step 4: Run the check**

```bash
cd "${TMPDIR}todohub-moons-check" && node check.mjs /Users/thibaultdody/.npm/_npx/e41f203b7505f1fb/node_modules/playwright-core http://127.0.0.1:1430/ http://127.0.0.1:8793
```

Expected: `all checks pass`. Console errors print as information; an error that is not from the moons (for example a Tauri plugin call) does not fail the check, but say so in the report. Look at the screenshots in `${TMPDIR}todohub-moons-check/shots/`: the moons stand on the hills, the labels are readable, and the note is over the last moon.

If a check fails, fix the code in Task 5 or 6 (use superpowers:systematic-debugging), run the build again (restart the `vite preview` command) and run the check again. Commit each fix with a message that says what it fixes.

- [ ] **Step 5: Stop the servers**

```bash
for p in 8793 1430; do lsof -t -iTCP:$p -sTCP:LISTEN | xargs kill; done
```

---

### Task 9: Final checks

- [ ] **Step 1: The whole backend suite**

Run: `cd backend && uv run pytest -q`
Expected: all pass (the count is the base count plus 6).

- [ ] **Step 2: The app build**

Run: `cd app && npm run build`
Expected: no TypeScript errors; `✓ built in …`.

- [ ] **Step 3: The public-repo scan**

The main session runs this scan, not a subagent: its patterns are private and do not go in the repo. A subagent runs only the email part and reads the diff once for client names (the code and tests use only Globex, Initech & Co and ENG-n):

```bash
git diff origin/main... | python3 -c "
import re, sys
hits = sorted({m.group(0) for m in re.finditer(r'[\w.+-]+@(?!example\.com|anthropic\.com)[\w-]+\.[a-z]{2,}', sys.stdin.read())})
print(hits or 'no emails')"
```

Expected: `no emails`.

- [ ] **Step 4: Report**

Report to the user: the commits on `start-my-day-moons`, the test count, the build, the browser check result in both engines, and what was not checked (the real app with real Linear data; VoiceOver). Do not push.
