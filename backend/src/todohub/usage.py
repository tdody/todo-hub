"""The events that TodoHub counts, by page or feature. app/src/usage.ts has the same names (test_usage.py compares them).

A count row is a day, one of these names and a number: no task text, person, client or channel. The rows stay in
todohub.db, and `todohub usage` reads them. A view counts when its page opens on it and when you switch to it, and a theme
when the app starts with it and when you pick it: the app remembers both, so a use is not always a switch.
"""

from __future__ import annotations

EVENTS: dict[str, tuple[str, ...]] = {
    "Pages": ("page_inbox", "page_today", "page_client", "page_internal", "page_calendar", "page_pulls", "page_insights",
              "page_settings", "pick_client", "pick_project"),
    "Capture": ("run_now", "check_source", "capture_note", "capture_link", "capture_from_anywhere", "key_capture"),
    "Inbox": (
        "approve_task", "approve_waiting", "approve_close", "approve_comment", "approve_followup", "approve_stale",
        "leave_stale", "merge", "for_today", "other_team", "delegate", "replied", "drop", "drop_delegated",
        "drop_handled", "keep_handled", "bulk_approve", "bulk_drop", "bulk_close", "mute", "unmute", "set_category",
        "copy_reply", "copy_reply_open_slack", "copy_recap", "dismiss_recap", "restore_candidate",
        "key_inbox_move", "key_inbox_approve", "key_inbox_drop", "key_inbox_merge", "key_inbox_replied",
        "key_inbox_select", "key_inbox_copy", "key_inbox_recap", "key_inbox_title", "key_inbox_client", "key_inbox_project"),
    "Today": (
        "today_urgency", "today_status", "today_client_or_project", "today_waiting",
        "start_day", "wrap_day", "load_calendar", "add_days_off", "refuse_days_off", "replan", "renote", "rewrap", "week_ahead", "add_to_today", "remove_from_today", "mark_done",
        "block_time", "block_free_slots", "move_to_tomorrow", "set_claude_date", "copy_nudge", "copy_message",
        "balance", "weekly_checkin", "copy_weekly_checkin", "mission_wrapup", "copy_mission_wrapup", "save_hours",
        "key_today_move", "key_today_check", "key_today_start", "key_today_done", "key_today_tomorrow",
        "key_today_block", "key_today_copy", "key_today_date", "key_today_add", "key_today_open", "key_today_wrap",
        "key_today_sort"),
    "Client and Internal": (
        "group_client", "group_project", "group_status", "group_milestone", "group_priority", "group_due", "group_none",
        "display_options", "weekly_summary", "copy_weekly_summary",
        "key_list_move", "key_list_done", "key_list_fold", "key_list_display", "key_list_group"),
    "Reading pane": (
        "edit_status", "edit_priority", "edit_due_date", "edit_title", "edit_description", "edit_client",
        "edit_project", "edit_milestone", "create_project", "create_client_label", "open_sub_issue", "add_sub_issue",
        "tick_sub_issue", "add_comment", "delete_issue",
        "key_pane_title", "key_pane_description", "key_pane_sub_issue", "key_pane_comment", "key_pane_client",
        "key_pane_project", "key_pane_periscope", "key_pane_open", "key_pane_back"),
    "Calendar": (
        "calendar_list", "calendar_month", "calendar_side", "move_due_date",
        "key_calendar_move", "key_calendar_date", "key_calendar_side", "key_calendar_view", "key_calendar_open",
        "key_calendar_done"),
    "Pull requests": (
        "pulls_mine_needs", "pulls_mine_in_review", "pulls_mine_changes_requested", "pulls_mine_approved",
        "pulls_mine_all", "pulls_review_all", "pulls_review_old", "pulls_review_reviewed", "pulls_review_again",
        "pulls_note", "sort_pulls", "group_pulls", "fold_stack", "open_pull", "open_pull_in_github",
        "open_pull_issue", "show_pull_issue", "copy_branch", "refresh_pulls", "refresh_pull", "hide_pull",
        "restore_pull",
        "key_pulls_move", "key_pulls_view", "key_pulls_open", "key_pulls_github", "key_pulls_issue", "key_pulls_group",
        "key_pulls_hide", "key_pulls_periscope"),
    "Insights": (
        "insights_overview", "insights_digest", "insights_time", "insights_side", "insights_range", "insights_issues",
        "digest_week", "copy_digest", "time_period", "copy_time_report", "set_work_folder", "sweep_history",
        "key_insights_side", "key_insights_range", "key_insights_week"),
    "Start an agent": (
        "start_in_periscope", "resume_in_periscope", "start_in_claude_code", "start_in_cursor",
        "start_in_claude_desktop", "start_in_antigravity_cli", "start_in_antigravity_desktop", "review_in_periscope",
        "review_in_claude_code", "start_pull_in_periscope", "show_in_periscope", "start_sets_status"),
    "Themes": ("theme_system", "theme_light", "theme_dark", "theme_daylight", "key_theme"),
    "Settings": ("settings_you", "settings_appearance", "settings_agent", "settings_sources", "settings_linear",
                 "settings_schedule", "settings_notifications", "settings_tools", "settings_start"),
    "Every page": (
        "undo", "filter", "sources", "run_log", "report_problem", "export_preset", "import_preset", "sidebar", "shortcuts", "tour", "demo", "explain",
        "key_tab", "key_palette", "key_filter", "key_undo", "key_reload", "key_sidebar", "key_sources", "key_zoom",
        "key_shortcuts"),
}
NAMES = tuple(event for events in EVENTS.values() for event in events)
