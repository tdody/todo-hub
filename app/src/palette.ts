// The command palette (⌘K): a dialog with one box over what main.ts gives it to find. It reads nothing itself.
import { h, modal } from "./dom";
import { pickFoot, rowText, STEPS } from "./picker";
import { filterGroups } from "./picker-filter";
import type { Groups } from "./picker-filter";

/** ``text`` is what the box searches; ``note`` says more at the right; ``key`` does the same on its page. */
export interface PaletteItem { text: string; note?: string; key?: string | null; run: () => void }

export const PALETTE_LABEL = "Find an issue, a page or an action";

let refill: (() => void) | null = null;       // while it is open

export const isPaletteOpen = () => refill !== null;

/** The app has new data: show it in the open palette. The text stays, and the active row stays on its item. */
export const refreshPalette = () => refill?.();

/** A pick closes it first, so the focus is back on the page when the item runs. */
export function openPalette(groups: () => Groups<PaletteItem>) {
  let rows: { el: HTMLElement; item: PaletteItem; id: string }[] = [], active = -1, fills = 0, shown = "";
  const box = h("input", {
    type: "text", class: "pick-filter", role: "combobox", "aria-expanded": "true", "aria-autocomplete": "list",
    "aria-controls": "palette-list", "aria-label": PALETTE_LABEL, placeholder: `${PALETTE_LABEL}…`, autocomplete: "off",
    oninput: () => fill(), onkeydown: keys,
  });
  box.spellcheck = false;
  box.setAttribute("autocorrect", "off");
  const list = h("div", { class: "pick-list", id: "palette-list", role: "listbox", "aria-label": "Results" });
  const status = h("div", { class: "vh", role: "status" });        // VoiceOver hears how many rows the box finds

  function fill(refresh = false) {
    const typed = box.value.trim(), q = typed.toLowerCase(), found = filterGroups(groups(), typed, (x) => x.text);
    const now = JSON.stringify(found), was = refresh && rows.length ? rows[active]?.id : null;
    if (refresh && now === shown) {         // the same rows, but each must act on the page as it is now
      found.flatMap(([, items]) => items).forEach((item, n) => { rows[n].item = item; });
      return;
    }
    shown = now;
    rows = [];
    fills++;          // new option ids, so each new active row is read out
    list.replaceChildren(...found.map(([head, items], n) => h("div", { role: "group", "aria-labelledby": `palette-g${n}` },
      h("div", { class: "pick-head", id: `palette-g${n}` }, head), ...items.map((x) => row(x, q, `${head}: ${x.text}`)))));
    const none = `Nothing matches “${typed}”.`;
    if (!rows.length) list.append(h("div", { class: "pick-empty" }, none));
    status.textContent = rows.length ? `${rows.length} ${rows.length === 1 ? "result" : "results"}` : none;
    if (!refresh) list.scrollTop = 0;
    // When the active row's item is gone, no row is active: ↵ must not pick another one.
    setActive(was === null ? 0 : rows.findIndex((r) => r.id === was));
  }

  function row(item: PaletteItem, q: string, id: string): HTMLElement {
    const n = rows.length;
    const el = h("div", { id: `palette-${fills}-${n}`, role: "option", class: "pick-row", "aria-selected": "false",
      onmousemove: () => { if (active !== n) setActive(n); }, onclick: () => choose(n) },
      rowText(item.text, q), item.note && h("span", { class: "palette-note" }, item.note), item.key && h("kbd", {}, item.key));
    rows.push({ el, item, id });
    return el;
  }

  function setActive(n: number) {
    active = n;
    rows.forEach(({ el }, i) => { el.classList.toggle("active", i === n); el.setAttribute("aria-selected", String(i === n)); });
    const el = rows[n]?.el;
    if (!el) return box.removeAttribute("aria-activedescendant");
    box.setAttribute("aria-activedescendant", el.id);
    el.scrollIntoView({ block: "nearest" });
  }

  function keys(e: KeyboardEvent) {
    if (e.isComposing || e.keyCode === 229) return;       // WebKit sends the ↵ that ends an IME composition as 229
    if (STEPS[e.key]) setActive(Math.max(0, Math.min(rows.length - 1, active + STEPS[e.key])));
    else if (e.key === "Enter") choose(active);
    else return;
    e.preventDefault();
    e.stopPropagation();       // the pick closes the palette, and the page keys must not act on the same ↵
  }

  function choose(n: number) {
    const item = rows[n]?.item;
    if (!item) return;
    close();
    const field = document.activeElement;
    if (field?.matches("input, textarea")) (field as HTMLElement).blur();       // a pick saves an edit, as a click on the page does
    item.run();
  }

  fill();
  refill = () => fill(true);
  // A click in the list must not take the focus from the box.
  const close = modal("Command palette", h("div", { class: "palette-body",
    onmousedown: (e: Event) => { if (e.target !== box) e.preventDefault(); } }, box, status, list, pickFoot()), [], "palette", () => { refill = null; });
}
