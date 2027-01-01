// Desktop integration: menu-bar count, Mac notifications, and events from the menu bar
// and the ⌥⌘T shortcut. Each call is a no-op outside the Tauri app (e.g. in a browser).
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { isPermissionGranted, requestPermission, sendNotification } from "@tauri-apps/plugin-notification";
import type { Notice } from "./notifications";
import { demoUrl } from "./demo";

export const inTauri = () => "__TAURI_INTERNALS__" in window;

// The menu bar and the notifications are about your own tasks, so the demo leaves both as they are.
export function setTrayCount(count: number) {
  if (inTauri() && !demoUrl) void invoke("set_tray_count", { count }).catch(() => undefined);
}

/** The tab that Update and restart asked for, if any. */
export async function startTab(): Promise<string | null> {
  return inTauri() ? invoke<string | null>("start_tab").catch(() => null) : null;
}

/** The Mac's region and clock as a language tag, for locale.ts. */
export async function macLocale(): Promise<string | null> {
  return inTauri() ? invoke<string | null>("mac_locale").catch(() => null) : null;
}

/** The backend's log since it started, for a report while it does not answer. */
export async function backendLog(): Promise<string> {
  return inTauri() ? invoke<string>("backend_log").catch(() => "") : "";
}

export function onDesktopEvent(name: "capture" | "run-now" | "open-today", handler: () => void) {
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

/** A Mac notification at most once per key (e.g. "brief-morning-2026-11-04"). With ``tab``, a click opens that tab. */
export async function notifyOnce({ key, title, body, tab }: Notice) {
  if (demoUrl) return;
  try {
    if (localStorage.getItem(`notified:${key}`)) return;
    if (!(await canNotify())) return;
    localStorage.setItem(`notified:${key}`, "1");
  } catch {
    return;       // no storage: skip rather than notify every minute
  }
  sendNotification({ title, body, actionTypeId: tab });
}
