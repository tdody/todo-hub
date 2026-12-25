import assert from "node:assert/strict";
import { test } from "node:test";
import { byMeeting, meetingName } from "../src/meetings.ts";

const A = "0b8f7a52-1111-4c3d-9e2f-000000000001", B = "0b8f7a52-1111-4c3d-9e2f-000000000002";
const card = (id: number, source: "grain" | "slack", source_id: string) => ({ id, source, source_id });

test("the cards of one meeting come together, at the place of its first", () => {
  const cards = [card(1, "grain", A), card(2, "slack", "C1:1"), card(3, "grain", B), card(4, "grain", `${A}#deck`), card(5, "slack", "C1:1")];
  assert.deepEqual(byMeeting(cards).map((g) => g.map((c) => c.id)), [[1, 4], [2], [3], [5]]);
});

test("a meeting has its title, else its people", () => {
  assert.equal(meetingName([{ channel: null, who: "Sam" }, { channel: "Globex weekly", who: "Sam, Kim" }]), "Globex weekly");
  assert.equal(meetingName([{ channel: null, who: null }, { channel: null, who: "Sam, Kim" }]), "Meeting with Sam, Kim");
  assert.equal(meetingName([{ channel: null, who: null }]), "Grain meeting");
});
