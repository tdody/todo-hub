// Per-section Display, Grouping, and Ordering configuration for Client, Internal, and Project lists.
import type { Issue, Milestone, Slip, State } from "./api";

export type DisplaySection = "client" | "internal" | "project";
export type GroupBy = "none" | "milestone" | "status" | "priority" | "client" | "project" | "due";
export type SortBy = "priority" | "due" | "status" | "title" | "updated" | "created" | "pushed";
export type SortDir = "asc" | "desc";
export type SubIssuesMode = "nested" | "flat" | "hidden";
export type PropKey =
  | "status" | "id" | "priority" | "due" | "client" | "project" | "milestone"
  | "labels" | "pushed" | "updated" | "created" | "avatar";

export interface DisplayConfig {
  group: GroupBy;
  subGroup: GroupBy;
  sort: SortBy;
  sortDir: SortDir;
  showBacklog: boolean;
  subIssues: SubIssuesMode;
  showEmpty: boolean;
  compact: boolean;
  props: Record<PropKey, boolean>;
}

export const DISPLAY_PROPS: { id: PropKey; label: string }[] = [
  { id: "status", label: "Status" },
  { id: "id", label: "ID" },
  { id: "priority", label: "Priority" },
  { id: "due", label: "Due date" },
  { id: "client", label: "Client" },
  { id: "project", label: "Project" },
  { id: "milestone", label: "Milestone" },
  { id: "labels", label: "Labels" },
  { id: "pushed", label: "Pushed" },
  { id: "updated", label: "Updated" },
  { id: "created", label: "Created" },
  { id: "avatar", label: "Avatar" },
];

export const SORT_OPTIONS: { id: SortBy; label: string; ascHint: string; descHint: string }[] = [
  { id: "priority", label: "Priority", ascHint: "Urgent first", descHint: "Low first" },
  { id: "due", label: "Due date", ascHint: "Earliest first", descHint: "Latest first" },
  { id: "status", label: "Status", ascHint: "Active first", descHint: "Backlog first" },
  { id: "title", label: "Title", ascHint: "A → Z", descHint: "Z → A" },
  { id: "updated", label: "Updated", ascHint: "Newest first", descHint: "Stalest first" },
  { id: "created", label: "Created", ascHint: "Newest first", descHint: "Oldest first" },
  { id: "pushed", label: "Pushed", ascHint: "Most pushed", descHint: "Least pushed" },
];

export const DUE_BUCKETS = ["Late", "Due today", "This week", "Later", "No date"] as const;
export type DueBucket = (typeof DUE_BUCKETS)[number];

export const PRIORITY_ORDER: Record<number, number> = { 1: 1, 2: 2, 3: 3, 4: 4, 0: 5 };
export const PRIORITY_GROUPS: { value: number; name: string; dot: string }[] = [
  { value: 1, name: "Urgent", dot: "p1" },
  { value: 2, name: "High", dot: "p2" },
  { value: 3, name: "Medium", dot: "p3" },
  { value: 4, name: "Low", dot: "p4" },
  { value: 0, name: "No priority", dot: "p0" },
];

const VALID_GROUPS = new Set<GroupBy>(["none", "milestone", "status", "priority", "client", "project", "due"]);
const VALID_SORTS = new Set<SortBy>(["priority", "due", "status", "title", "updated", "created", "pushed"]);
const VALID_SUB_ISSUES = new Set<SubIssuesMode>(["nested", "flat", "hidden"]);

export function defaultDisplay(section: DisplaySection): DisplayConfig {
  return {
    group: section === "project" ? "milestone" : section === "client" ? "client" : "project",
    subGroup: "none",
    sort: "priority",
    sortDir: "asc",
    showBacklog: false,
    subIssues: "nested",
    showEmpty: section === "project",
    compact: false,
    props: {
      status: true,
      id: true,
      priority: true,
      due: true,
      client: section === "project",
      project: section === "client",
      milestone: false,
      labels: false,
      pushed: true,
      updated: false,
      created: false,
      avatar: true,
    },
  };
}

export function cloneDisplay(cfg: DisplayConfig): DisplayConfig {
  return { ...cfg, props: { ...cfg.props } };
}

export function displayEquals(a: DisplayConfig, b: DisplayConfig): boolean {
  if (
    a.group !== b.group || a.subGroup !== b.subGroup || a.sort !== b.sort || a.sortDir !== b.sortDir
    || a.showBacklog !== b.showBacklog || a.subIssues !== b.subIssues
    || a.showEmpty !== b.showEmpty || a.compact !== b.compact
  ) return false;
  return DISPLAY_PROPS.every((p) => a.props[p.id] === b.props[p.id]);
}

export function groupOptionsFor(section: DisplaySection, hasMilestones: boolean, clientSide: boolean): { id: GroupBy; label: string }[] {
  const opts: { id: GroupBy; label: string }[] = [{ id: "none", label: "No grouping" }];
  if (section === "project" && hasMilestones) opts.push({ id: "milestone", label: "Milestone" });
  opts.push({ id: "status", label: "Status" });
  opts.push({ id: "priority", label: "Priority" });
  if (clientSide && (section === "client" || section === "project")) opts.push({ id: "client", label: "Client" });
  if (section === "internal" || section === "client") opts.push({ id: "project", label: "Project" });
  opts.push({ id: "due", label: "Due date" });
  return opts;
}

/** Resolve the grouping key for a specific view (e.g., a project with no milestones falls back from
 *  milestone grouping to status grouping without overwriting the saved preference). */
export function resolveGroup(group: GroupBy, section: DisplaySection, hasMilestones: boolean, clientSide: boolean): GroupBy {
  const allowed = new Set(groupOptionsFor(section, hasMilestones, clientSide).map((o) => o.id));
  if (allowed.has(group)) return group;
  if (group === "milestone") return "status";
  if (group === "client") return section === "project" ? (hasMilestones ? "milestone" : "status") : "project";
  return "status";
}

export function resolveSubGroup(
  subGroup: GroupBy, primary: GroupBy, section: DisplaySection, hasMilestones: boolean, clientSide: boolean,
): GroupBy {
  if (primary === "none" || subGroup === "none" || subGroup === primary) return "none";
  const allowed = new Set(groupOptionsFor(section, hasMilestones, clientSide).map((o) => o.id));
  return allowed.has(subGroup) ? subGroup : "none";
}

export function parseDisplay(raw: string | null, section: DisplaySection, legacyLayout?: string | null): DisplayConfig {
  const base = defaultDisplay(section);
  if (!raw) {
    if (legacyLayout === "status" || legacyLayout === "board") base.group = "status";
    return base;
  }
  try {
    const parsed = JSON.parse(raw) as Partial<DisplayConfig>;
    if (!parsed || typeof parsed !== "object") return base;
    const group = VALID_GROUPS.has(parsed.group as GroupBy) ? (parsed.group as GroupBy) : base.group;
    let subGroup = VALID_GROUPS.has(parsed.subGroup as GroupBy) ? (parsed.subGroup as GroupBy) : base.subGroup;
    if (group === "none" || subGroup === group) subGroup = "none";
    const props = { ...base.props };
    if (parsed.props && typeof parsed.props === "object") {
      for (const p of DISPLAY_PROPS) {
        if (typeof (parsed.props as Record<string, unknown>)[p.id] === "boolean") {
          props[p.id] = (parsed.props as Record<string, boolean>)[p.id];
        }
      }
    }
    return {
      group,
      subGroup,
      sort: VALID_SORTS.has(parsed.sort as SortBy) ? (parsed.sort as SortBy) : base.sort,
      sortDir: parsed.sortDir === "desc" ? "desc" : "asc",
      showBacklog: typeof parsed.showBacklog === "boolean" ? parsed.showBacklog : base.showBacklog,
      subIssues: VALID_SUB_ISSUES.has(parsed.subIssues as SubIssuesMode) ? (parsed.subIssues as SubIssuesMode) : base.subIssues,
      showEmpty: typeof parsed.showEmpty === "boolean" ? parsed.showEmpty : base.showEmpty,
      compact: typeof parsed.compact === "boolean" ? parsed.compact : base.compact,
      props,
    };
  } catch {
    return base;
  }
}

/** A saved tab or side, by its name in the app: a saved "dev" is Internal. */
export function savedName(saved: string | null): string | null {
  return saved === "dev" ? "internal" : saved;
}

export function displayKey(section: DisplaySection): string {
  return `todohub.display.${section}`;
}

export function displayDefaultKey(section: DisplaySection): string {
  return `todohub.displayDefault.${section}`;
}

export function dueBucket(due: string | null, today: string): DueBucket {
  if (!due) return "No date";
  if (due < today) return "Late";
  if (due === today) return "Due today";
  const diff = Math.round((Date.parse(`${due}T12:00:00`) - Date.parse(`${today}T12:00:00`)) / 86400000);
  return diff <= 7 ? "This week" : "Later";
}

export interface CompareCtx {
  sort: SortBy;
  dir: SortDir;
  stateRank: (s: State) => number;
  slips?: Record<string, Slip> | null;
}

export function compareIssues(a: Issue, b: Issue, ctx: CompareCtx): number {
  const mult = ctx.dir === "desc" ? -1 : 1;
  let cmp = 0;
  switch (ctx.sort) {
    case "priority":
      cmp = (PRIORITY_ORDER[a.priority] ?? 5) - (PRIORITY_ORDER[b.priority] ?? 5);
      break;
    case "due": {
      // Undated issues always sit at the bottom, regardless of direction.
      if (!a.due_date && !b.due_date) cmp = 0;
      else if (!a.due_date) return 1;
      else if (!b.due_date) return -1;
      else cmp = a.due_date.localeCompare(b.due_date);
      break;
    }
    case "status":
      cmp = ctx.stateRank(a.state) - ctx.stateRank(b.state);
      break;
    case "title":
      cmp = a.title.localeCompare(b.title);
      break;
    case "updated":
      cmp = b.updated_at.localeCompare(a.updated_at);
      break;
    case "created":
      cmp = (b.created_at ?? "").localeCompare(a.created_at ?? "");
      break;
    case "pushed": {
      const sa = ctx.slips?.[a.id]?.count ?? 0;
      const sb = ctx.slips?.[b.id]?.count ?? 0;
      cmp = sb - sa;
      break;
    }
  }
  if (cmp !== 0) return cmp * mult;
  // Deterministic tie-breakers: priority, due date, newest updated, identifier.
  const pa = (PRIORITY_ORDER[a.priority] ?? 5) - (PRIORITY_ORDER[b.priority] ?? 5);
  if (pa !== 0) return pa;
  if (a.due_date !== b.due_date) return (a.due_date ?? "9999") < (b.due_date ?? "9999") ? -1 : 1;
  const upd = b.updated_at.localeCompare(a.updated_at);
  if (upd !== 0) return upd;
  return a.identifier.localeCompare(b.identifier);
}

export interface GroupBucket {
  key: string;
  label: string;
  items: Issue[];
  milestone?: Milestone | null;
  state?: State;
  priority?: number;
  client?: string | null;
  project?: string | null;
  dueBucket?: DueBucket;
}

export interface GroupCtx {
  today: string;
  states: State[];
  milestones: Milestone[];
  showBacklog: boolean;
  showEmpty: boolean;
  filtered: boolean;
}

export function groupIssues(items: Issue[], group: GroupBy, ctx: GroupCtx): GroupBucket[] {
  if (group === "none") return [{ key: "all", label: "", items }];

  let buckets: GroupBucket[] = [];
  if (group === "milestone") {
    const known = new Set(ctx.milestones.map((m) => m.name));
    buckets = ctx.milestones.map((m) => ({
      key: m.name, label: m.name, milestone: m,
      items: items.filter((i) => i.milestone === m.name),
    }));
    buckets.push({
      key: "__none__", label: "No milestone", milestone: null,
      items: items.filter((i) => !i.milestone || !known.has(i.milestone)),
    });
  } else if (group === "status") {
    buckets = ctx.states
      .filter((s) => s.type !== "backlog" || ctx.showBacklog)
      .map((s) => ({ key: s.id, label: s.name, state: s, items: items.filter((i) => i.state.id === s.id) }));
  } else if (group === "priority") {
    buckets = PRIORITY_GROUPS.map((p) => ({
      key: String(p.value), label: p.name, priority: p.value,
      items: items.filter((i) => i.priority === p.value),
    }));
  } else if (group === "client") {
    const names = [...new Set(items.map((i) => i.client).filter((x): x is string => !!x))]
      .sort((a, b) => a.localeCompare(b));
    buckets = names.map((name) => ({
      key: name, label: name, client: name,
      items: items.filter((i) => i.client === name),
    }));
    const internal = items.filter((i) => !i.client);
    if (internal.length || ctx.showEmpty) {
      buckets.push({ key: "__internal__", label: "Internal", client: null, items: internal });
    }
  } else if (group === "project") {
    const names = [...new Set(items.map((i) => i.project).filter((x): x is string => !!x))]
      .sort((a, b) => a.localeCompare(b));
    buckets = names.map((name) => ({
      key: name, label: name, project: name,
      items: items.filter((i) => i.project === name),
    }));
    const none = items.filter((i) => !i.project);
    if (none.length || ctx.showEmpty) {
      buckets.push({ key: "__none__", label: "No project", project: null, items: none });
    }
  } else if (group === "due") {
    buckets = DUE_BUCKETS.map((b) => ({
      key: b, label: b, dueBucket: b,
      items: items.filter((i) => dueBucket(i.due_date, ctx.today) === b),
    }));
  }

  return buckets.filter((b) => {
    if (b.items.length > 0) return true;
    if (!ctx.showEmpty || ctx.filtered) return false;
    if (group === "milestone" && !b.milestone) return false;
    return true;
  });
}

export function sortDirTooltip(sort: SortBy, dir: SortDir): string {
  const opt = SORT_OPTIONS.find((s) => s.id === sort) ?? SORT_OPTIONS[0];
  return dir === "asc" ? `${opt.ascHint} (click to reverse)` : `${opt.descHint} (click to reverse)`;
}

export function displaySummary(cfg: DisplayConfig, def: DisplayConfig): string {
  if (displayEquals(cfg, def)) return "";
  const opt = SORT_OPTIONS.find((s) => s.id === cfg.sort) ?? SORT_OPTIONS[0];
  return `${opt.label} ${cfg.sortDir === "asc" ? "↑" : "↓"}`;
}
