// Pull requests: stacks, the next step and groups, worked out from GitHub data and your Linear issues.
// The Pull requests tab (pulls.ts) shows them and sorts by them.
import type { Issue, PullRequest, Pulls } from "./api";
import { groupMark } from "./avatars";
import type { Group } from "./avatars";
import { h } from "./dom";

export interface StacksCtx {
  /** The last read from GitHub. */
  data: () => Pulls | null;
  /** Your open Linear issues. */
  issues: () => Issue[];
}
let ctx: StacksCtx;
export function setupStacks(c: StacksCtx) { ctx = c; }

export type Tone = "red" | "amb" | "ok" | "mute";
interface Step { label: string; tone: Tone; rank: number; needs: boolean }

// ---- small helpers, for pulls.ts too ------------------------------------------------------------
export const MIN = 60_000, HOUR = 60 * MIN, DAY = 24 * HOUR;
export const keyOf = (p: PullRequest) => `${p.repo}#${p.number}`;
export const since = (iso: string | null) => (iso ? Math.max(0, Date.now() - Date.parse(iso)) : 0);
export const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

// ---- stacks: a pull request whose base branch is another one of yours is built on it ------------
let index = { data: null as Pulls | null, byKey: new Map<string, PullRequest>(), kids: new Map<string, PullRequest[]>() };
function stacks() {
  const data = ctx.data();
  if (index.data !== data) {
    const mine = data?.mine ?? [];
    const byKey = new Map(mine.map((p) => [keyOf(p), p]));
    const kids = new Map<string, PullRequest[]>();
    for (const p of mine) {
      const up = p.stacked_on ? byKey.get(`${p.repo}#${p.stacked_on}`) : undefined;
      if (up && up !== p) kids.set(keyOf(up), [...(kids.get(keyOf(up)) ?? []), p].sort((a, b) => a.number - b.number));
    }
    index = { data, byKey, kids };
  }
  return index;
}
const under = (p: PullRequest) => (p.stacked_on ? stacks().byKey.get(`${p.repo}#${p.stacked_on}`) : undefined);
export function rootOf(p: PullRequest): PullRequest {
  const seen = new Set<PullRequest>();
  let r = p;
  for (let up = under(r); up && !seen.has(up); up = under(r)) { seen.add(r); r = up; }
  return r;
}
/** The stack from its base: each pull request, then the ones built on it. */
export function membersOf(root: PullRequest): PullRequest[] {
  const out: PullRequest[] = [];
  const walk = (p: PullRequest) => {
    if (out.includes(p)) return;
    out.push(p);
    for (const k of stacks().kids.get(keyOf(p)) ?? []) walk(k);
  };
  walk(root);
  return out;
}

// ---- the next step: one per pull request, from GitHub data only --------------------------------
const STEP = (label: string, tone: Tone, rank: number, needs: boolean): Step => ({ label, tone, rank, needs });
const waiting = (p: PullRequest) => p.reviewers.filter((r) => r.state === "waiting");
export const waitDays = (p: PullRequest) => Math.floor(Math.max(0, ...waiting(p).map((r) => since(r.at))) / DAY);
/** Rank orders the Next step column; ``needs`` puts the pull request under Needs you. */
export function stepOf(p: PullRequest): Step {
  const ci = p.ci.state;
  if (p.stage === "draft") {
    return STEP(ci === "running" ? "Waiting for CI" : ci === "failing" ? "Fix CI" : "Mark ready for review", "mute", 10, false);
  }
  if (ci === "failing") return STEP("Fix CI", "red", 0, true);
  if (p.conflicts) return STEP("Resolve conflicts", "red", 1, true);
  if (p.open_threads) return STEP(`Resolve ${plural(p.open_threads, "thread")}`, "amb", 2, true);
  const asked = waiting(p);
  if (p.stage === "changes_requested" && !asked.length) return STEP("Re-request review", "amb", 3, true);
  if (p.stage === "approved") {
    const base = under(p);
    return base ? STEP(`Merge after #${base.number}`, "mute", 7, false) : STEP("Merge", "ok", 6, true);
  }
  if (ci === "running") return STEP("Waiting for CI", "mute", 8, false);
  if (!asked.length) return p.reviewers.length ? STEP("Re-request review", "amb", 3, true) : STEP("Find a reviewer", "amb", 4, true);
  const who = asked.map((r) => r.login).join(", "), days = waitDays(p);
  return days >= 2 ? STEP(`Waiting on ${who} · ${days} days`, "amb", 5, true) : STEP(`Waiting on ${who}`, "mute", 9, false);
}
/** Its next step waits on a reviewer. */
export const awaitsReview = (p: PullRequest) => stepOf(p).label.startsWith("Waiting on ");
export const needsYou = (p: PullRequest) => stepOf(p).needs;
export const isReady = (p: PullRequest) => p.stage === "approved" && p.ci.state === "passing" && !p.conflicts && !under(p);

/** The Linear issue a branch or title names, when its team key is one your issues use. */
export function linearOf(p: PullRequest): { ident: string; issue?: Issue; url: string | null } | null {
  const issues = ctx.issues();
  const teams = new Set(issues.map((i) => i.identifier.split("-")[0]));
  const ident = p.refs.find((r) => teams.has(r.split("-")[0]));
  if (!ident) return null;
  const issue = issues.find((i) => i.identifier === ident);
  const workspace = issues[0]?.url.match(/^https:\/\/linear\.app\/[^/]+\/issue\//)?.[0];
  return { ident, issue, url: issue?.url ?? (workspace ? workspace + ident : null) };
}
/** The Linear issue's ID as a chip that opens it in Linear. The l key does the same from the keyboard. */
export const linearRef = (ident: string) =>
  h("button", { class: "ref", "data-act": "lin", tabindex: "-1", title: `Open ${ident} in Linear` }, h("span", { class: "k" }, ident));

// ---- groups: the client label, else the project, of the pull request's Linear issue ------------
/** The one way to ask which client or project a pull request belongs to: null ("No client or
 *  project") when it names no Linear issue, or one that is not one of your open issues. A stack's
 *  is its base's. */
export function groupOf(p: PullRequest): Group {
  const issue = linearOf(p)?.issue;
  if (issue?.client) return { kind: "client", name: issue.client };
  return issue?.project ? { kind: "project", name: issue.project } : null;
}
export const groupKey = (g: Group) => (g ? `${g.kind}:${g.name}` : "none");
export const groupName = (g: Group) => g?.name ?? "No client or project";
/** The Client / project cell. ``named`` false leaves it empty, under a row in the same group. */
export const groupCell = (g: Group, named = true) => h("td", { class: "grp" },
  named && h("span", { class: `gi${g ? "" : " none"}`, title: groupName(g) }, groupMark(g), h("span", {}, groupName(g))));
