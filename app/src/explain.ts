// The ? menu of a card and of an issue: what it is, and what each of its buttons does.
import { h } from "./dom";
import { ACTION_TEXT } from "./explain-text";
import type { Action } from "./explain-text";

/** A short card grows for its open menu: its pane scrolls, so it would cut the menu off. */
export function makeRoom(menu: HTMLDetailsElement) {
  const pane = menu.closest<HTMLElement>(".ib-pane, .td-st, .tl-pane");
  if (!pane) return;
  pane.style.minHeight = "";
  if (!menu.open) return;
  const end = menu.querySelector(".menu")!.getBoundingClientRect().bottom - pane.getBoundingClientRect().top + pane.scrollTop + 12;
  pane.style.minHeight = `${Math.min(end, parseFloat(getComputedStyle(pane).maxHeight) || end)}px`;
}

/** ``box``: the card or the pane whose marked buttons the menu lists, read when it opens. */
export function explainMenu(o: { title: string; text: string; box: string; id: string | number; onOpen: () => void }): HTMLElement {
  const rows = h("dl", {});
  const row = (name: string, key: string | undefined, text: string, inMenu = false) =>
    h("div", {}, h("dt", {}, name, key ? h("kbd", {}, key) : "", inMenu ? h("span", { class: "muted small" }, " in ⋯") : ""), h("dd", {}, text));
  const fill = (menu: HTMLElement) => {
    const buttons = [...menu.closest(menu.dataset.box!)!.querySelectorAll<HTMLElement>("[data-explain]")]
      .sort((a, b) => Number(b.matches(".primary")) - Number(a.matches(".primary")));      // the main action first
    rows.replaceChildren(...buttons.map((b) => {
      const [text, key] = ACTION_TEXT[b.dataset.explain as Action] as readonly [string, string?];
      const name = [...b.childNodes].filter((n) => n.nodeName !== "KBD").map((n) => n.textContent).join("").replace(/[▾☆]/g, "").trim();
      return row(name, b.querySelector("kbd")?.textContent ?? key, text, !!b.closest(".pane-menu .menu"));
    }), row("Undo", "⌘Z", "Reverses your last action, also in Linear."));
  };
  return h("details", { class: "drop-menu pane-menu explain-menu", "data-box": o.box,
      ontoggle: (e: Event) => {
        const menu = e.currentTarget as HTMLDetailsElement;
        if (menu.open) { fill(menu); o.onOpen(); }
        makeRoom(menu);
      } },
    h("summary", { class: "ghost-btn small-btn", title: "What is this?", "aria-label": "What is this?", "data-focus": `explain-${o.id}` }, "?"),
    h("div", { class: "menu", role: "region", "aria-label": o.title, tabindex: "0" }, h("h4", {}, o.title), h("p", {}, o.text), rows));
}
