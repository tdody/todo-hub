// Pure helpers for weekly stale-issue Inbox cards (no DOM/Tauri imports, tested with node --test).
import type { Signal } from "./api";

export type StaleAction = "close" | "cancel" | "redate" | "lower_priority" | "ping";

export const STALE_ACTIONS: { value: StaleAction; label: string }[] = [
  { value: "close", label: "Close" },
  { value: "cancel", label: "Cancel" },
  { value: "redate", label: "Set date" },
  { value: "lower_priority", label: "Lower priority" },
  { value: "ping", label: "Ping" },
];

export function recommendedStaleAction(signal: Signal): StaleAction {
  if (signal === "stale_redate") return "redate";
  if (signal === "stale_ping") return "ping";
  if (signal === "stale_lower") return "lower_priority";
  return "close";
}

/** Suggested lowered priority: Medium (3) for Urgent (1), Low (4) for everything else. */
export function suggestedLowerPriority(currentPriority: number): number {
  return currentPriority === 1 ? 3 : 4;
}

/** Primary button label on a stale-issue Inbox card. */
export function staleActionLabel(
  action: StaleAction,
  ident: string | null,
  opts?: { due?: string | null; priorityName?: string },
): string {
  const ref = ident || "issue";
  if (action === "close") return `Close ${ref}`;
  if (action === "cancel") return `Cancel ${ref}`;
  if (action === "redate") return opts?.due ? "Set due date" : "Clear due date";
  if (action === "lower_priority") return opts?.priorityName ? `Set ${opts.priorityName}` : "Lower priority";
  return "Copy nudge";
}

/** Undo toast copy for each stale-issue action. */
export function staleOutcomeText(
  action: StaleAction,
  ident: string,
  opts?: { dueText?: string; priorityName?: string },
): { banner: string; undone: string } {
  if (action === "close") {
    return { banner: `Closed ${ident}`, undone: `${ident} reopened and back in the Inbox` };
  }
  if (action === "cancel") {
    return { banner: `Canceled ${ident}`, undone: `${ident} reopened and back in the Inbox` };
  }
  if (action === "redate") {
    return {
      banner: opts?.dueText ? `${ident} due ${opts.dueText}` : `${ident} due date cleared`,
      undone: `${ident} due date reverted, back in the Inbox`,
    };
  }
  if (action === "lower_priority") {
    return {
      banner: opts?.priorityName ? `${ident} priority set to ${opts.priorityName}` : `${ident} priority updated`,
      undone: `${ident} priority reverted, back in the Inbox`,
    };
  }
  return { banner: `Nudge copied for ${ident}`, undone: `${ident} back in the Inbox` };
}

const IDENT_PREFIX_RE = /^[A-Z][A-Z0-9]*-\d+:\s*/;
const WAITING_RE = /^waiting on ([^:]+):\s*(.+)$/i;

/** Strip leading "ENG-123: " from a stale card's title. */
export function stripIdentPrefix(title: string): string {
  return title.replace(IDENT_PREFIX_RE, "").trim();
}

/** The person in a "Waiting on Jordan: lead export" title, or null. */
export const waitingOn = (title: string): string | null => title.trim().match(WAITING_RE)?.[1].trim() ?? null;

/** Polite follow-up message for a Waiting-on or plain issue title. Copied, never sent. */
export function nudgeForTitle(title: string): string {
  const clean = title.trim();
  const m = clean.match(WAITING_RE);
  return m
    ? `Hi ${m[1].trim()}, just following up on the ${m[2].trim()}. Any update?`
    : `Hi, just following up on ${clean}. Any update?`;
}

/** Default follow-up message for a stale card when switching to Ping (copied, never sent). */
export function staleNudge(title: string, draft: string | null | undefined): string {
  const saved = (draft ?? "").trim();
  if (saved) return saved;
  return nudgeForTitle(stripIdentPrefix(title));
}

/** List-row chip text for a stale card ("Slipped" for repeat slippers, "Stale" otherwise). */
export function staleChipText(signal: Signal): string {
  return signal === "stale_redate" ? "Slipped" : "Stale";
}
