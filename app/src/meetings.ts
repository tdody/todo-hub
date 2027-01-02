import type { Candidate, Recap } from "./api";

/** The id of a card's Grain meeting. The sweep can put a suffix after it (36 characters). */
export function meetingId(c: Pick<Candidate, "source" | "source_id">): string | null {
  return c.source === "grain" ? c.source_id.slice(0, 36) : null;
}

/** The cards in order, with the ones of one Grain meeting together at the place of its first. */
export function byMeeting<T extends Pick<Candidate, "id" | "source" | "source_id">>(cards: T[]): T[][] {
  const groups = new Map<string | number, T[]>();
  for (const c of cards) {
    const key = meetingId(c) ?? c.id;
    groups.set(key, [...(groups.get(key) ?? []), c]);
  }
  return [...groups.values()];
}

export interface InboxGroup<T> { cards: T[]; recap?: Recap }

/** ``byMeeting``, with the draft recap of each meeting. A recap with no cards is a group of its own, at the place of its
 *  time; the cards are newest first. */
export function inboxGroups<T extends Pick<Candidate, "id" | "source" | "source_id" | "created_at">>(cards: T[], recaps: Recap[]): InboxGroup<T>[] {
  const left = new Map(recaps.map((r) => [r.meeting_id, r]));
  const groups: InboxGroup<T>[] = byMeeting(cards).map((g) => {
    const id = meetingId(g[0]) ?? "", recap = left.get(id);
    left.delete(id);
    return { cards: g, recap };
  });
  for (const recap of left.values()) {
    const at = groups.findIndex((g) => (g.cards[0] ?? g.recap).created_at < recap.created_at);
    groups.splice(at < 0 ? groups.length : at, 0, { cards: [], recap });
  }
  return groups;
}

/** The rows of the list in order: each card, and each recap with no cards. */
export function inboxRows<T>(groups: InboxGroup<T>[]): (T | Recap)[] {
  return groups.flatMap<T | Recap>((g) => g.cards.length ? g.cards : g.recap ?? []);
}

/** The meeting's title; a card with no title has the people who were in it. */
export function meetingName(cards: Pick<Candidate, "channel" | "who">[]): string {
  const who = cards.find((c) => c.who)?.who;
  return cards.find((c) => c.channel)?.channel ?? (who ? `Meeting with ${who}` : "Grain meeting");
}
