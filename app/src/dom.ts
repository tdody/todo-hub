// Tiny DOM helpers: text is always set as text, never parsed as HTML.
import { openUrl as openInBrowser } from "@tauri-apps/plugin-opener";
import { demoUrl, opensInDemo } from "./demo";

export type Child = Node | string | null | undefined | false;

export function h<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Record<string, unknown> = {},
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") {
      el.addEventListener(k.slice(2).toLowerCase(), v as EventListener);
    } else if (k === "class") {
      el.className = String(v);
    } else if (k in el && k !== "list") {
      (el as unknown as Record<string, unknown>)[k] = v;
    } else {
      el.setAttribute(k, v === true ? "" : String(v));
    }
  }
  for (const c of children) if (c !== null && c !== undefined && c !== false) el.append(c);
  return el;
}

/** SVG element with attributes; children appended as nodes or text. */
export function svg(tag: string, attrs: Record<string, string | number> = {}, ...children: (Node | string)[]): SVGElement {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
  for (const c of children) el.append(c);
  return el;
}

export function listWords(parts: string[]): string {
  return parts.length <= 1 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`;
}

/** Open a page in the browser. In the demo, main.ts shows a message instead. */
export function openUrl(url: string) {
  if (demoUrl && !opensInDemo(url)) dispatchEvent(new Event("demo-link"));
  else void openInBrowser(url);
}

export function link(text: string, url: string | null, cls = "link"): HTMLElement {
  if (!url) return h("span", { class: cls }, text);
  return h("a", { class: cls, href: url, onclick: (e: Event) => { e.preventDefault(); openUrl(url); } }, text);
}

const FOCUSABLE = 'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])';

/** A simple dialog over the page. Esc or the backdrop closes it, Tab stays inside it, and the focus goes back to where it was.
 *  ``onClose`` runs once after the dialog closes. */
export function modal(title: string, body: Node, actions: Node[] = [], cls = "", onClose?: () => void): () => void {
  const opener = document.activeElement as HTMLElement | null;     // the focus goes back there when it closes
  const { focus, edit } = opener?.dataset ?? {};                   // finds its copy after a re-render
  const copy = focus ? `[data-focus="${CSS.escape(focus)}"]` : edit ? `[data-edit="${CSS.escape(edit)}"]` : null;
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    overlay.remove();
    document.removeEventListener("keydown", onKey);
    const back = opener?.isConnected ? opener : copy ? document.querySelector<HTMLElement>(copy) : null;
    back?.focus();
    onClose?.();
  };
  const dialog = h("div", { class: `dialog ${cls}`.trim(), role: "dialog", "aria-modal": "true", "aria-label": title, tabIndex: -1 },
    h("div", { class: "dialog-head" }, h("h3", {}, title),
      h("button", { type: "button", class: "icon", "aria-label": "Close", onclick: close }, "×")),
    body,
    actions.length ? h("div", { class: "dialog-actions" }, ...actions) : "",
  );
  // Esc closes only the top dialog; Tab wraps within the top dialog.
  const onKey = (e: KeyboardEvent) => {
    if ([...document.querySelectorAll(".overlay")].at(-1) !== overlay) return;
    if (e.key === "Escape") { close(); return; }
    if (e.key !== "Tab") return;
    const items = [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.offsetParent !== null);
    if (!items.length) { e.preventDefault(); dialog.focus(); return; }
    const first = items[0], last = items[items.length - 1];
    if (e.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
      e.preventDefault(); last.focus();
    } else if (!e.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
      e.preventDefault(); first.focus();
    }
  };
  const overlay = h("div", { class: "overlay", onclick: (e: Event) => { if (e.target === overlay) close(); } }, dialog);
  document.addEventListener("keydown", onKey);
  document.body.append(overlay);
  const firstInBody = body instanceof Element ? body.querySelector<HTMLElement>(FOCUSABLE) : null;
  (firstInBody ?? dialog.querySelector<HTMLElement>(".dialog-actions button:not(:disabled)") ?? dialog).focus({ preventScroll: true });
  return close;
}

/** ``count`` shows beside the label; ``controls`` is the id of the panel the tab shows (the tab then
 *  gets the id "tab-<id>", and only the selected tab is in the Tab order). */
export type PageTab = { id: string; label: string; on: boolean; select: () => void; count?: number; controls?: string };

/** Every page's header: the title (with a short count beside it), then underline tabs when the
 *  page has views. ``right`` (the filter) sits on the tab line, or on the title line when there
 *  are no tabs. */
export function pageHead(title: string, opts: { sub?: string; tabs?: PageTab[]; label?: string; right?: Node | "" } = {}): HTMLElement {
  const titleLine = h("div", { class: `page-title${opts.tabs ? "" : " ruled"}` },
    h("h1", {}, title), opts.sub ? h("span", { class: "page-sub" }, opts.sub) : "",
    !opts.tabs && opts.right ? h("span", { class: "page-right" }, opts.right) : "");
  if (!opts.tabs) return h("div", { class: "page-head" }, titleLine);
  const tabs = opts.tabs;
  const tablist = h("div", {
    class: "page-tabs", role: "tablist", "aria-label": opts.label ?? `${title} view`,
    onkeydown: (e: KeyboardEvent) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key) || tabs.length < 2) return;
      const cur = tabs.findIndex((t) => t.on);
      const next = e.key === "Home" ? 0
        : e.key === "End" ? tabs.length - 1
        : ((cur < 0 ? 0 : cur) + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      if (next === cur) return;
      e.preventDefault();
      e.stopPropagation();
      tabs[next].select();
      requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-focus="page-tab-${CSS.escape(tabs[next].id)}"]`)?.focus());
    },
  },
    ...tabs.map((t) => h("button", {
      type: "button", role: "tab", class: t.on ? "on" : "", "aria-selected": String(t.on), onclick: t.select, "data-focus": `page-tab-${t.id}`,
      id: t.controls && `tab-${t.id}`, "aria-controls": t.controls, tabindex: t.on ? "0" : "-1",
    }, t.label, t.count !== undefined && h("span", { class: "count" }, String(t.count)))));
  return h("div", { class: "page-head" }, titleLine,
    h("div", { class: "page-tabline" }, tablist,
      opts.right ? h("span", { class: "page-right" }, opts.right) : ""));
}

/** Per-machine UI choices, the demo's apart from yours. Storage can be unavailable; the app then uses the defaults. */
const prefs = () => demoUrl ? sessionStorage : localStorage;
export function loadPref(key: string): string | null {
  try { return prefs().getItem(key); } catch { return null; }
}
export function savePref(key: string, value: string) {
  try { prefs().setItem(key, value); } catch { /* not remembered */ }
}

/** Copy ``text``: the Clipboard API, else a hidden textarea and execCommand. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = h("textarea", { value: text, style: "position:fixed;opacity:0" });
    document.body.append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  }
}
