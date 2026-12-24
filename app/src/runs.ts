// What the app says about the latest sweep.
import type { Run, Source } from "./api";

/** A sweep that runs: "Sweeping…", or "Checking Slack…" when it reads one source. */
export const runningText = (run: Run, names: Record<Source, string>): string =>
  run.scope ? `Checking ${names[run.scope]}…` : "Sweeping…";

/** The Inbox with no cards. */
export function emptyInboxText(run: Run, names: Record<Source, string>): string {
  if (run.status === "running") return runningText(run, names);
  return run.started_at ? "Nothing to review." : "No sweeps yet.";
}
