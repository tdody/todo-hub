import assert from "node:assert/strict";
import { test } from "node:test";

import { signalLabel, sortedReasons, summarizeSignals, topReasonSummary } from "../src/insights-signals.ts";

const REASONS: Record<string, string> = {
  not_mine: "Not mine", already_done: "Already done", noise: "Not a task", duplicate: "Duplicate", other: "Other",
};

test("signalLabel maps known signals and formats unknown ones", () => {
  assert.equal(signalLabel("ask"), "Asked of you");
  assert.equal(signalLabel("review_request"), "Review requested");
  assert.equal(signalLabel("manual"), "Your note");
  assert.equal(signalLabel("followup"), "Follow up");
  assert.equal(signalLabel("custom_signal"), "custom signal");
});

test("sortedReasons orders by count descending and breaks ties by codepoint", () => {
  assert.deepEqual(
    sortedReasons({ not_mine: 2, duplicate: 2, noise: 3, other: 0 }),
    [["noise", 3], ["duplicate", 2], ["not_mine", 2]],
  );
  // Codepoint order: '_' (95) < 'a' (97), matching Python's tuple sort
  assert.deepEqual(sortedReasons({ a_b: 1, aa: 1 }), [["a_b", 1], ["aa", 1]]);
});

test("topReasonSummary handles no drops, single reason, and multiple reasons", () => {
  assert.equal(topReasonSummary(0, {}, REASONS), null);
  assert.equal(topReasonSummary(0, { noise: 1 }, REASONS), null);
  assert.deepEqual(topReasonSummary(2, { noise: 2 }, REASONS), {
    label: "Not a task",
    share: null,
    title: "Not a task: 2",
  });
  assert.deepEqual(topReasonSummary(5, { not_mine: 2, noise: 3 }, REASONS), {
    label: "Not a task",
    share: "(3/5)",
    title: "Not a task: 3, Not mine: 2",
  });
  assert.deepEqual(topReasonSummary(4, { not_mine: 2, duplicate: 2 }, REASONS), {
    label: "Duplicate",
    share: "(2/4)",
    title: "Duplicate: 2, Not mine: 2",
  });
});

test("summarizeSignals reconciles totals and drop reasons strictly from shown rows", () => {
  assert.deepEqual(summarizeSignals([]), { approved: 0, dropped: 0, rate: null, drop_reasons: {} });
  const sum = summarizeSignals([
    { signal: "mention", approved: 1, dropped: 3, rate: 0.25, top_drop_reason: "noise", drop_reasons: { noise: 2, not_mine: 1 } },
    { signal: "ask", approved: 3, dropped: 1, rate: 0.75, top_drop_reason: "not_mine", drop_reasons: { not_mine: 1 } },
    { signal: "action_item", approved: 2, dropped: 0, rate: 1.0, top_drop_reason: null, drop_reasons: {} },
  ]);
  assert.deepEqual(sum, {
    approved: 6,
    dropped: 4,
    rate: 0.6,
    drop_reasons: { noise: 2, not_mine: 2 },
  });
  // Top reason derived from aggregated rows matches codepoint tie-break ('noise' < 'not_mine')
  assert.deepEqual(topReasonSummary(sum.dropped, sum.drop_reasons, REASONS), {
    label: "Not a task",
    share: "(2/4)",
    title: "Not a task: 2, Not mine: 2",
  });
});
