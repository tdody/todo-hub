import assert from "node:assert/strict";
import { test } from "node:test";
import { missionText, withLinks } from "../src/mission-text.ts";

const url = "https://linear.app/example/issue/ENG-41/launch-report";

test("each mission has its deliverables and the empty questions in the order of a wrap-up", () => {
  const text = missionText({ quarter: "Q4 2026", made_at: "", links: {}, missions: [
    { mission: "Globex launch", items: ["Launch report (ENG-41)"] }, { mission: "Scoring API", items: [] }] });
  assert.match(text, /^## Globex launch\n\nCompleted \(yes or no\):\n\nDeliverables:\n- Launch report \(ENG-41\)\n\nIf not completed/);
  assert.match(text, /\n\n\n## Scoring API\n\nCompleted \(yes or no\):\n\nDeliverables:\n\nIf not/);
  assert.ok(text.indexOf("Most proud of:") < text.indexOf("Hardest part:") && text.endsWith("Open to Show & Tell (yes, no or maybe):"));
});

test("a known issue ID becomes a link, and an address stays as it is", () => {
  assert.equal(withLinks(`Report (ENG-41, ENG-4): ${url}`, { "ENG-41": url }), `Report ([ENG-41](${url}), ENG-4): ${url}`);
});
