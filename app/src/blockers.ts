// Which of your issues another open issue blocks, and which ones were blocked until their last open blocker closed.
import type { Blocker, Issue } from "./api";

/** The chip's text: the first open blocker with how many more, "Unblocked", or "" for none. */
export function blockerText(blockers: Blocker[] | undefined, wasBlocked: boolean): string {
  if (!blockers) return wasBlocked ? "Unblocked" : "";
  return `Blocked by ${blockers[0].identifier}${blockers.length > 1 ? ` +${blockers.length - 1}` : ""}`;
}

/** Your open issues that are blocked now, or were (``before``) and you did not open them since. */
export function rememberBlocked(before: Set<string>, blockers: Record<string, Blocker[]>, issues: Pick<Issue, "id">[]): Set<string> {
  return new Set(issues.map((i) => i.id).filter((id) => before.has(id) || blockers[id]));
}
