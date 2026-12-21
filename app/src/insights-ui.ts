// Shared Insights UI primitives used by both Overview (insights.ts) and Time (hours-time-view.ts).
import { h } from "./dom";

/** Scroll an element into view, respecting the OS Reduce Motion setting. */
export function scrollToEl(el: Element | null | undefined, block: ScrollLogicalPosition = "start") {
  const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  el?.scrollIntoView({ behavior: calm ? "auto" : "smooth", block });
}

/** A panel heading line: title, optional pill tags, and optional right-side control. */
export function panelHead(title: string, tags: (Node | "")[] = [], right: Node | "" = ""): HTMLElement {
  return h("div", { class: "panel-head" }, h("span", { class: "panel-title" }, h("h2", {}, title), ...tags), right);
}

/** A stat tile; clicking scrolls to a panel ID or runs a handler. */
export function tile(
  label: string,
  value: string | Node,
  sub: string,
  definition: string,
  target: string | (() => void),
  tone = "",
  actionHint = "",
  opts: { dialog?: boolean; focusId?: string } = {},
): HTMLElement {
  return h("button", {
    type: "button",
    class: `tile ${tone}`.trim(),
    title: definition,
    "aria-haspopup": opts.dialog ? "dialog" : null,
    "data-focus": opts.focusId ?? null,
    onclick: typeof target === "function" ? target : () => scrollToEl(document.getElementById(target), "start"),
  },
  h("span", { class: "tile-label" }, h("span", {}, label), actionHint ? h("span", { class: "tile-act" }, actionHint) : ""),
  h("b", { class: "tile-value" }, value),
  sub ? h("span", { class: "tile-sub" }, sub) : "");
}

/** Earlier (‹) or later (›) range/period step button shared on the Insights tab line. */
export function rangeStepButton(delta: -1 | 1, disabled: boolean, focusId: string, onClick: () => void): HTMLElement {
  return h("button", {
    type: "button",
    class: "ghost small-btn range-step",
    disabled,
    "aria-label": delta < 0 ? "Earlier" : "Later",
    title: delta < 0 ? "Earlier ( [ )" : "Later ( ] )",
    "data-focus": focusId,
    onclick: onClick,
  }, delta < 0 ? "‹" : "›");
}
