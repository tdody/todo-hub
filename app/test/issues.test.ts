import assert from "node:assert/strict";
import test from "node:test";
import type { Issue, State } from "../src/api.ts";
import { startMove } from "../src/issues.ts";

const status = (name: string, type: string): State => ({ id: `s-${name}`, name, type });
const states = [
  status("Triage", "triage"), status("Backlog", "backlog"), status("Pending", "unstarted"), status("Todo", "unstarted"),
  status("In Progress", "started"), status("In Review", "started"), status("Done", "completed"), status("Canceled", "canceled"),
  status("Duplicate", "duplicate"),
];
const blocked = status("Blocked", "started");
/** The status that a start on your issue in ``from`` moves it to. */
const moved = (from: State, team = states, waiting = "Pending") =>
  startMove("mine", [{ id: "mine", state: from } as Issue], team, waiting)?.to.name;

test("a start moves an issue that is not started to In Progress, and leaves the others", () => {
  assert.deepEqual(states.map((s) => [s.name, moved(s)]), [
    ["Triage", "In Progress"], ["Backlog", "In Progress"], ["Pending", "In Progress"], ["Todo", "In Progress"],
    ["In Progress", undefined], ["In Review", undefined], ["Done", undefined], ["Canceled", undefined], ["Duplicate", undefined]]);
});

test("an issue that is not in your list stays, and your issue comes back as the list has it", () => {
  const listed = { id: "mine", state: states[3] } as Issue;
  assert.equal(startMove("teammate", [listed], states, "Pending"), undefined);
  assert.equal(startMove("mine", [listed], states, "Pending")?.issue, listed);
});

test("a start never moves an issue to the waiting status, and takes it out of a started one", () => {
  assert.equal(moved(states[3], [blocked, ...states], "Blocked"), undefined);
  assert.equal(moved(states[3], states, "In Progress"), undefined);          // not to In Review
  assert.equal(moved(blocked, [...states, blocked], "Blocked"), "In Progress");
});

test("a team with no started status moves nothing", () => {
  assert.equal(moved(states[3], states.filter((s) => s.type !== "started")), undefined);
});
