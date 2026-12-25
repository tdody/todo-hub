// Signal labels and drop-reason summaries for Insights (no DOM or Tauri imports, so node --test can run it).
import type { Signal, SignalRate } from "./api";

export const SIGNAL_NAME: Record<Signal, string> = {
  ask: "Asked of you", commitment: "You committed", action_item: "Action item", deadline: "Deadline", manual: "Your note",
  waiting_on: "Waiting on", done: "Looks done", update: "Issue update", followup: "Follow up", meeting_prep: "Meeting prep",
  review_request: "Review requested", mention: "Mentioned you", marked: "You marked this",
  stale_close: "Stale issue", stale_redate: "Slipped due date", stale_lower: "Stale priority", stale_ping: "Stale follow-up",
};

export function signalLabel(signal: string): string {
  return (SIGNAL_NAME as Record<string, string | undefined>)[signal] ?? signal.replaceAll("_", " ");
}

/** Drop reasons ordered by count descending, with codepoint tie-breaking to match Python's stats.approval_rate. */
export function sortedReasons(reasons: Record<string, number>): [string, number][] {
  return Object.entries(reasons)
    .filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
}

export function topReasonSummary(
  dropped: number,
  reasons: Record<string, number>,
  labels: Record<string, string>,
): { label: string; share: string | null; title: string } | null {
  const entries = sortedReasons(reasons);
  if (!entries.length || dropped <= 0) return null;
  const [topKey, topCount] = entries[0];
  return {
    label: labels[topKey] ?? topKey,
    share: entries.length > 1 ? `(${topCount}/${dropped})` : null,
    title: entries.map(([k, v]) => `${labels[k] ?? k}: ${v}`).join(", "),
  };
}

/** Totals across the signal rows shown, including aggregated drop reasons so the All row reconciles with its rows. */
export function summarizeSignals(rows: SignalRate[]): {
  approved: number;
  dropped: number;
  rate: number | null;
  drop_reasons: Record<string, number>;
} {
  let approved = 0;
  let dropped = 0;
  const drop_reasons: Record<string, number> = {};
  for (const r of rows) {
    approved += r.approved;
    dropped += r.dropped;
    for (const [k, v] of Object.entries(r.drop_reasons)) {
      if (v > 0) drop_reasons[k] = (drop_reasons[k] ?? 0) + v;
    }
  }
  const total = approved + dropped;
  return { approved, dropped, rate: total ? approved / total : null, drop_reasons };
}
