import assert from "node:assert/strict";
import test from "node:test";
import { tourSteps } from "../src/tour-steps.ts";

const everyText = (o: Parameters<typeof tourSteps>[0]) => tourSteps(o).map((s) => `${s.at} ${s.text}`).join("\n");

test("a side that is off is not in the tour", () => {
  assert.match(everyText({ client: true, dev: true, empty: false }), /nav-client,nav-pulls Client and Internal hold[^]*Pull requests has/);
  const none = everyText({ client: false, dev: false, empty: false });
  assert.match(none, /nav-internal,nav-calendar Internal holds/);
  assert.doesNotMatch(none, /Client|Pull requests|nav-client|nav-pulls/);
});

test("an empty Inbox says how to fill it", () => {
  assert.match(everyText({ client: true, dev: true, empty: true }), /press r, then ↵/);
  assert.doesNotMatch(everyText({ client: true, dev: true, empty: false }), /press r/);
});
