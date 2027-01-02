// The events that TodoHub counts on this Mac, and the one that each key counts. The backend's usage.py has the same names
// by page or feature (test_usage.py compares them). A count is a day, a name from this list and a number: no content.
export const USAGE_EVENTS = [
  // Pages
  "page_inbox", "page_today", "page_client", "page_internal", "page_calendar", "page_pulls", "page_insights", "page_settings",
  "pick_client", "pick_project",
  // Capture
  "run_now", "check_source", "capture_note", "capture_link", "capture_from_anywhere", "key_capture",
  // Inbox
  "approve_task", "approve_waiting", "approve_close", "approve_comment", "approve_followup", "approve_stale", "leave_stale",
  "merge", "for_today", "other_team", "delegate", "replied", "drop", "drop_delegated", "drop_handled", "keep_handled",
  "bulk_approve", "bulk_drop", "bulk_close", "mute", "unmute", "set_category", "copy_reply", "copy_reply_open_slack",
  "copy_recap", "dismiss_recap", "restore_candidate",
  "key_inbox_move", "key_inbox_approve", "key_inbox_drop", "key_inbox_merge", "key_inbox_replied", "key_inbox_select", "key_inbox_copy", "key_inbox_recap",
  "key_inbox_title", "key_inbox_client", "key_inbox_project",
  // Today
  "today_urgency", "today_status", "today_client_or_project", "today_waiting", "start_day", "wrap_day", "load_calendar", "add_days_off", "refuse_days_off",
  "replan", "renote",
  "rewrap",
  "week_ahead", "add_to_today", "remove_from_today", "mark_done", "block_time", "block_free_slots", "move_to_tomorrow", "set_claude_date",
  "copy_nudge", "copy_message", "balance", "weekly_checkin", "copy_weekly_checkin", "mission_wrapup", "copy_mission_wrapup", "save_hours", "key_today_move",
  "key_today_check", "key_today_start", "key_today_done", "key_today_tomorrow", "key_today_block", "key_today_copy",
  "key_today_date", "key_today_add", "key_today_open", "key_today_wrap", "key_today_sort",
  // Client and Internal
  "group_client", "group_project", "group_status", "group_milestone", "group_priority", "group_due", "group_none",
  "display_options", "weekly_summary", "copy_weekly_summary", "key_list_move", "key_list_done", "key_list_fold",
  "key_list_display", "key_list_group",
  // Reading pane
  "edit_status", "edit_priority", "edit_due_date", "edit_title", "edit_description", "edit_client", "edit_project",
  "edit_milestone", "create_project", "create_client_label", "open_sub_issue", "add_sub_issue", "tick_sub_issue",
  "add_comment", "delete_issue", "key_pane_title", "key_pane_description", "key_pane_sub_issue", "key_pane_comment",
  "key_pane_client", "key_pane_project", "key_pane_periscope", "key_pane_open", "key_pane_back",
  // Calendar
  "calendar_list", "calendar_month", "calendar_side", "move_due_date", "key_calendar_move", "key_calendar_date",
  "key_calendar_side", "key_calendar_view", "key_calendar_open", "key_calendar_done",
  // Pull requests
  "pulls_mine_needs", "pulls_mine_in_review", "pulls_mine_changes_requested", "pulls_mine_approved", "pulls_mine_all",
  "pulls_review_all", "pulls_review_old", "pulls_review_reviewed", "pulls_review_again", "pulls_note", "sort_pulls",
  "group_pulls", "fold_stack", "open_pull", "open_pull_in_github", "open_pull_issue", "show_pull_issue", "copy_branch",
  "refresh_pulls", "refresh_pull", "hide_pull", "restore_pull", "key_pulls_move", "key_pulls_view", "key_pulls_open",
  "key_pulls_github", "key_pulls_issue", "key_pulls_group", "key_pulls_hide", "key_pulls_periscope",
  // Insights
  "insights_overview", "insights_digest", "insights_time", "insights_side", "insights_range", "insights_issues",
  "digest_week", "copy_digest", "time_period", "copy_time_report", "set_work_folder", "sweep_history", "key_insights_side",
  "key_insights_range", "key_insights_week",
  // Start an agent
  "start_in_periscope", "resume_in_periscope", "start_in_claude_code", "start_in_cursor", "start_in_claude_desktop",
  "start_in_antigravity_cli", "start_in_antigravity_desktop",
  "review_in_periscope", "review_in_claude_code", "start_pull_in_periscope", "show_in_periscope", "start_sets_status",
  // Themes
  "theme_system", "theme_light", "theme_dark", "theme_daylight", "key_theme",
  // Settings
  "settings_you", "settings_appearance", "settings_agent", "settings_sources", "settings_linear", "settings_schedule",
  "settings_notifications", "settings_tools", "settings_start",
  // Every page
  "undo", "filter", "sources", "run_log", "report_problem", "export_preset", "import_preset", "sidebar", "shortcuts", "tour", "demo", "explain", "key_tab", "key_palette", "key_filter", "key_undo",
  "key_reload", "key_sidebar", "key_sources", "key_zoom", "key_shortcuts",
] as const;
export type UsageEvent = (typeof USAGE_EVENTS)[number];

type KeyEvents = Record<string, UsageEvent>;
type KeyPress = Pick<KeyboardEvent, "key" | "shiftKey" | "metaKey" | "ctrlKey">;

const PANE: KeyEvents = { e: "key_pane_title", E: "key_pane_description", S: "key_pane_sub_issue", C: "key_pane_comment",
  L: "key_pane_client", P: "key_pane_project", p: "key_pane_periscope", o: "key_pane_open" };
const LIST: KeyEvents = { ...PANE, "⌘enter": "key_list_done", arrowleft: "key_list_fold", arrowright: "key_list_fold",
  g: "key_list_display", v: "key_list_group", ...arrows("key_list_move") };
const PAGE_KEYS: Record<string, KeyEvents> = {
  inbox: { ...arrows("key_inbox_move"), a: "key_inbox_approve", "⌘enter": "key_inbox_approve", d: "key_inbox_drop",
    m: "key_inbox_merge", R: "key_inbox_replied", x: "key_inbox_select", X: "key_inbox_select", n: "key_inbox_copy", N: "key_inbox_recap", e: "key_inbox_title", L: "key_inbox_client", P: "key_inbox_project" },
  today: { ...PANE, ...arrows("key_today_move"), x: "key_today_check", "⌘enter": "key_today_done",
    M: "key_today_tomorrow", b: "key_today_block", n: "key_today_copy", D: "key_today_date", a: "key_today_add",
    o: "key_today_open", w: "key_today_wrap", v: "key_today_sort" },
  client: LIST,
  internal: LIST,
  calendar: { ...PANE, ...arrows("key_calendar_move"), "[": "key_calendar_date", "]": "key_calendar_date", "{": "key_calendar_date",
    "}": "key_calendar_date", v: "key_calendar_view", enter: "key_calendar_open", "⌘enter": "key_calendar_done" },
  pulls: { ...arrows("key_pulls_move"), 1: "key_pulls_view", " ": "key_pulls_open", enter: "key_pulls_open", o: "key_pulls_github",
    l: "key_pulls_issue", g: "key_pulls_group", h: "key_pulls_hide", p: "key_pulls_periscope" },
  insights: { 1: "key_insights_side", ",": "key_insights_range", ".": "key_insights_range", arrowleft: "key_insights_week",
    arrowright: "key_insights_week", enter: "key_insights_week" },
};
const EVERY_PAGE: KeyEvents = { "⌘1": "key_tab", "⌘,": "key_tab", "⌘k": "key_palette", c: "key_capture", "/": "key_filter",
  "⌘z": "key_undo", "⌘r": "key_reload", "⌘s": "key_sidebar", t: "key_theme", r: "key_sources", "⌘+": "key_zoom", "⌘=": "key_zoom", "⌘-": "key_zoom",
  "⌘0": "key_zoom", "?": "key_shortcuts" };

function arrows(event: UsageEvent): KeyEvents {
  return { j: event, k: event, arrowdown: event, arrowup: event };
}

/** What a key counts on a page. ⌃ is ⌘, 1 to 9 are "1", and Caps Lock changes nothing, as in the page's own keys. A key
 *  that does two things on its page (↵ in Today, 1 to 3 in Calendar) is not here: it counts where it acts. */
export function keyEvent(page: string, e: KeyPress): UsageEvent | undefined {
  const key = (e.metaKey || e.ctrlKey ? "⌘" : "") + (e.shiftKey ? e.key : e.key.toLowerCase()).replace(/^[1-9]$/, "1");
  return PAGE_KEYS[page]?.[key] ?? EVERY_PAGE[key];
}
