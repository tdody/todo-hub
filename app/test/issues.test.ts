import assert from "node:assert/strict";
import test from "node:test";
import type { Issue, State } from "../src/api.ts";
import { startedStatus } from "../src/issues.ts";

const states: State[] = [
  { id: "s-backlog", name: "Backlog", type: "backlog" }, { id: "s-pending", name: "Pending", type: "unstarted" },
  { id: "s-todo", name: "Todo", type: "unstarted" }, { id: "s-progress", name: "In Progress", type: "started" },
  { id: "s-review", name: "In Review", type: "started" }, { id: "s-done", name: "Done", type: "completed" },
  { id: "s-canceled", name: "Canceled", type: "canceled" },
];
const moved = (state: State, team = states) => startedStatus({ state } as Issue, team)?.name;

test("a start moves an issue that is not started to In Progress, and leaves the others", () => {
  assert.deepEqual(states.map((s) => [s.name, moved(s)]), [
    ["Backlog", "In Progress"], ["Pending", "In Progress"], ["Todo", "In Progress"], ["In Progress", undefined],
    ["In Review", undefined], ["Done", undefined], ["Canceled", undefined]]);
});

test("a team with no started status moves nothing", () => {
  assert.equal(moved(states[2], states.filter((s) => s.type !== "started")), undefined);
});
