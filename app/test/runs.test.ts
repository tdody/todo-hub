import assert from "node:assert/strict";
import test from "node:test";
import type { Run, Source } from "../src/api.ts";
import { emptyInboxText } from "../src/runs.ts";

const names = { slack: "Slack" } as Record<Source, string>;
const started_at = "2026-12-22T14:00:00Z";

test("The empty Inbox follows the state of the sweeps", () => {
  const text = (run: Run) => emptyInboxText(run, names);
  assert.equal(text({}), "No sweeps yet.");
  assert.equal(text({ status: "running", started_at }), "Sweeping…");
  assert.equal(text({ status: "running", started_at, scope: "slack" }), "Checking Slack…");
  assert.equal(text({ status: "ok", started_at }), "Nothing to review.");
});
