import assert from "node:assert/strict";
import { test } from "node:test";
import { byMeeting, inboxGroups, inboxRows, meetingName } from "../src/meetings.ts";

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

test("a meeting has its recap; a recap with no cards has its own place by time", () => {
  const at = (c: ReturnType<typeof card>, created_at: string) => ({ ...c, created_at });
  const recap = (meeting_id: string, created_at: string) => ({ meeting_id, created_at, title: "Globex weekly", who: null, source_url: "", text: "" });
  const cards = [at(card(1, "grain", `${A}#deck`), "2026-01-05T15:00"), at(card(2, "slack", "C1:1"), "2026-01-05T09:00")];
  const shape = (recaps: ReturnType<typeof recap>[]) => inboxGroups(cards, recaps).map((g) => [g.cards.map((c) => c.id), g.recap?.meeting_id]);
  assert.deepEqual(shape([recap(A, "2026-01-05T15:00"), recap(B, "2026-01-05T12:00")]), [[[1], A], [[], B], [[2], undefined]]);
  assert.deepEqual(shape([recap(B, "2026-01-04T12:00")]), [[[1], undefined], [[2], undefined], [[], B]]);
  assert.deepEqual(inboxGroups([], [recap(B, "2026-01-04T12:00"), recap(A, "2026-01-05T12:00")]).map((g) => g.recap?.meeting_id), [A, B]);
});

test("the rows are each card, and only the recaps with no cards", () => {
  const recap = (meeting_id: string) => ({ meeting_id, created_at: "2026-01-05T12:00", title: "Globex weekly", who: null, source_url: "", text: "" });
  const a = recap(A), b = recap(B), cards = [card(1, "grain", A), card(2, "grain", `${A}#deck`), card(3, "slack", "C1:1")];
  assert.deepEqual(inboxRows([{ cards: cards.slice(0, 2), recap: a }, { cards: [], recap: b }, { cards: cards.slice(2) }]), [cards[0], cards[1], b, cards[2]]);
});
