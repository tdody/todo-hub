import assert from "node:assert/strict";
import test from "node:test";
import {
  nudgeForTitle,
  recommendedStaleAction,
  STALE_ACTIONS,
  staleActionLabel,
  staleChipText,
  staleNudge,
  staleOutcomeText,
  stripIdentPrefix,
  suggestedLowerPriority,
} from "../src/stale.ts";

test("recommendedStaleAction maps each stale signal to its default action", () => {
  assert.equal(recommendedStaleAction("stale_redate"), "redate");
  assert.equal(recommendedStaleAction("stale_ping"), "ping");
  assert.equal(recommendedStaleAction("stale_lower"), "lower_priority");
  assert.equal(recommendedStaleAction("stale_close"), "close");
  assert.equal(STALE_ACTIONS.map((a) => a.value).join(","), "close,cancel,redate,lower_priority,ping");
});

test("suggestedLowerPriority maps Urgent to Medium and everything else to Low", () => {
  assert.equal(suggestedLowerPriority(1), 3);
  assert.equal(suggestedLowerPriority(2), 4);
  assert.equal(suggestedLowerPriority(3), 4);
  assert.equal(suggestedLowerPriority(0), 4);
});

test("staleActionLabel and staleOutcomeText format every action", () => {
  assert.equal(staleActionLabel("close", "ENG-12"), "Close ENG-12");
  assert.equal(staleActionLabel("cancel", "ENG-12"), "Cancel ENG-12");
  assert.equal(staleActionLabel("redate", "ENG-12", { due: "2026-12-01" }), "Set due date");
  assert.equal(staleActionLabel("redate", "ENG-12", { due: null }), "Clear due date");
  assert.equal(staleActionLabel("lower_priority", "ENG-12", { priorityName: "Low" }), "Set Low");
  assert.equal(staleActionLabel("ping", "ENG-12"), "Copy nudge");

  assert.equal(staleOutcomeText("close", "ENG-12").banner, "Closed ENG-12");
  assert.equal(staleOutcomeText("cancel", "ENG-12").banner, "Canceled ENG-12");
  assert.equal(staleOutcomeText("redate", "ENG-12", { dueText: "Dec 1" }).banner, "ENG-12 due Dec 1");
  assert.equal(staleOutcomeText("redate", "ENG-12").banner, "ENG-12 due date cleared");
  assert.equal(staleOutcomeText("lower_priority", "ENG-12", { priorityName: "Low" }).banner, "ENG-12 priority set to Low");
  assert.equal(staleOutcomeText("ping", "ENG-12").banner, "Nudge copied for ENG-12");
});

test("stripIdentPrefix, nudgeForTitle, staleNudge, and staleChipText handle waiting-on and plain titles", () => {
  assert.equal(stripIdentPrefix("ENG-42: Refresh Globex export"), "Refresh Globex export");
  assert.equal(
    nudgeForTitle("Waiting on Jordan: security review"),
    "Hi Jordan, just following up on the security review. Any update?",
  );
  assert.equal(
    nudgeForTitle("Refresh Globex export"),
    "Hi, just following up on Refresh Globex export. Any update?",
  );
  assert.equal(staleNudge("ENG-42: Refresh Globex export", "Custom draft"), "Custom draft");
  assert.equal(
    staleNudge("ENG-42: Waiting on Jordan: security review", null),
    "Hi Jordan, just following up on the security review. Any update?",
  );
  assert.equal(
    staleNudge("ENG-42: Refresh Globex export", ""),
    "Hi, just following up on Refresh Globex export. Any update?",
  );
  assert.equal(staleChipText("stale_redate"), "Slipped");
  assert.equal(staleChipText("stale_close"), "Stale");
});
