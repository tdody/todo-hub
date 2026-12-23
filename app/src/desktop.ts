// Desktop integration: menu-bar count, Mac notifications, and events from the menu bar
// and the ⌥⌘T shortcut. Each call is a no-op outside the Tauri app (e.g. in a browser).
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { isPermissionGranted, requestPermission, sendNotification } from "@tauri-apps/plugin-notification";
import type { Candidate, NotificationSettings, Run } from "./api";
import { isoDay } from "./issues";
import { isUrgentCandidate, sweepNotice } from "./notifications";

export const inTauri = () => "__TAURI_INTERNALS__" in window;

export function setTrayCount(count: number) {
  if (inTauri()) void invoke("set_tray_count", { count }).catch(() => undefined);
}

/** The tab that Update and restart asked for, if any. */
export async function startTab(): Promise<string | null> {
  return inTauri() ? invoke<string | null>("start_tab").catch(() => null) : null;
}

export function onDesktopEvent(name: "capture" | "run-now", handler: () => void) {
  if (inTauri()) void listen(name, handler).catch(() => undefined);
}

let allowed: boolean | null = null;
async function canNotify(): Promise<boolean> {
  if (!inTauri()) return false;
  if (allowed === null) {
    try {
      allowed = (await isPermissionGranted()) || (await requestPermission()) === "granted";
    } catch {
      allowed = false;
    }
  }
  return allowed;
}

function inDays(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return isoDay(d);
}

/** Urgent = priority urgent or high, or due within two days (today, tomorrow, the day after). */
export function isUrgent(c: Candidate): boolean {
  return isUrgentCandidate(c, inDays(2));
}

/** One notification per sweep that added tasks: "TodoHub: 4 new tasks to review (1 urgent)", with
 *  the first titles, urgent ones first. Sent once the sweep has finished, so tasks it adds one by
 *  one make one notification; once per sweep, across app restarts. Typed captures don't notify. */
export async function notifySweep(run: Run, pending: Candidate[], prefs: NotificationSettings | null) {
  if (!prefs) return;
  const notice = sweepNotice(run, pending, Date.now(), inDays(2), prefs);
  if (notice) await notifyOnce(notice.key, notice.title, notice.body);
}

/** A Mac notification at most once per key (e.g. "brief-morning-2026-11-04"). */
export async function notifyOnce(key: string, title: string, body: string) {
  try {
    if (localStorage.getItem(`notified:${key}`)) return;
    if (!(await canNotify())) return;
    localStorage.setItem(`notified:${key}`, "1");
  } catch {
    return;       // no storage: skip rather than notify every minute
  }
  sendNotification({ title, body });
}
