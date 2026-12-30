// What the ? menu of a card or an issue says (no DOM imports, tested with node --test).
import type { Kind, Signal } from "./api";

/** Each action, with its key when its button does not show it. */
export const ACTION_TEXT = {
  approve: ["Makes the Linear issue, with the fields that you see here.", "a"],
  track: ["Makes a Linear issue in your waiting status, so that you can follow it.", "a"],
  closeIssue: ["Marks the issue done in Linear, with a comment that says why.", "a"],
  comment: ["Posts the text above as a comment on the issue.", "a"],
  followup: ["Click it after you sent the message. The issue gets a later due date, for the next follow-up.", "a"],
  pick: ["Does what you picked on the card.", "a"],
  merge: ["Adds this task to the issue that you have. You see each change before you do it."],
  create: ["Makes a separate Linear issue."],
  dropPick: ["Removes the card, because your issue covers it."],
  staleClose: ["Marks the issue done in Linear."],
  staleCancel: ["Moves the issue to Canceled in Linear."],
  staleDate: ["Changes or clears the due date in Linear."],
  stalePriority: ["Gives the issue a lower priority in Linear."],
  stalePing: ["Copies a message for the person. You send it yourself."],
  leave: ["Removes the card. The issue does not change.", "d"],
  drop: ["Removes the card. The next sweep learns from your reason.", "d"],
  dropHandled: ["Removes the card. There is nothing left to do."],
  keep: ["Keeps the card, and removes this note."],
  replied: ["You answered already. Removes the card, and makes no issue."],
  delegate: ["Makes the issue for a teammate. You follow it in Linear."],
  forToday: ["Also puts the new issue on your Today list."],
  copy: ["Copies the text. You send it yourself."],
  done: ["Marks the issue done in Linear."],
  carry: ["Puts the issue on the Today list of the next workday."],
  setDue: ["Changes the due date in Linear to this day."],
  clearDue: ["Removes the due date in Linear."],
  block: ["Puts time for this issue in your calendar."],
  addToday: ["Puts the issue on your Today list."],
  removeToday: ["Takes the issue off your Today list. It stays open."],
  start: ["Opens the tool with a prompt for this issue, or with the prompt copied. If the issue is yours and is not started, it moves to In Progress."],
  delete: ["Moves the issue to the trash of Linear, after you confirm."],
  open: ["Opens the issue in Linear."],
} as const satisfies Record<string, readonly [text: string, key?: string]>;
export type Action = keyof typeof ACTION_TEXT;

/** Marks a button for the ? menu, which lists the marked buttons of its card. */
export const explained = (action: Action) => ({ "data-explain": action });

const STALE = "Nothing changed on this issue for 14 days or more.";
const SIGNAL_TEXT: Record<Signal, string> = {
  ask: "Somebody asks you to do this.",
  commitment: "You said that you would do this.",
  action_item: "The notes of a meeting give you this task.",
  deadline: "You take part in something that has a date.",
  manual: "You added this task yourself.",
  waiting_on: "You asked somebody for this, and you wait for it.",
  done: "A new message shows that this issue is done.",
  update: "A new message adds something to this issue.",
  followup: "You wait for an answer, and it is time to ask again.",
  meeting_prep: "You meet people from outside soon. This task is to prepare for it.",
  review_request: "Somebody asks for your review.",
  mention: "Somebody mentioned you.",
  marked: "You marked this message to get a card for it.",
  stale_close: STALE,
  stale_redate: "The due date of this issue moved 2 times or more. Set a date that you can keep.",
  stale_lower: `${STALE} Its priority is high.`,
  stale_ping: `${STALE} It waits for somebody.`,
};

/** What a card is: why it is here, then what the sweep noticed about it. */
export function cardText(c: { signal: Signal; kind: Kind; linked: boolean; handled: boolean }): string {
  return [SIGNAL_TEXT[c.signal],
    c.kind === "task" || c.kind === "waiting" ? "It is not in Linear until you approve it." : "",
    c.linked ? "It looks like an issue that you have." : "",
    c.handled ? "It also looks done already." : ""].filter(Boolean).join(" ");
}

export const ISSUE_TEXT = "This issue is in Linear. Click its title, status, priority or date to change it there.";
