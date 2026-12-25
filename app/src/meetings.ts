import type { Candidate } from "./api";

/** The cards in order, with the ones of one Grain meeting together at the place of its first. The sweep can put a
 *  suffix after a meeting's id (36 characters). */
export function byMeeting<T extends Pick<Candidate, "id" | "source" | "source_id">>(cards: T[]): T[][] {
  const groups = new Map<string | number, T[]>();
  for (const c of cards) {
    const key = c.source === "grain" ? c.source_id.slice(0, 36) : c.id;
    groups.set(key, [...(groups.get(key) ?? []), c]);
  }
  return [...groups.values()];
}

/** The meeting's title; a card with no title has the people who were in it. */
export function meetingName(cards: Pick<Candidate, "channel" | "who">[]): string {
  const who = cards.find((c) => c.who)?.who;
  return cards.find((c) => c.channel)?.channel ?? (who ? `Meeting with ${who}` : "Grain meeting");
}
