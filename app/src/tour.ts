// The guided tour: a ring on a real part of the sidebar, and a card beside it. It shows one time after the setup, and again
// from the ? sheet.
import { h, loadPref, modal, savePref } from "./dom";
import type { TourStep } from "./tour-steps";

const PREF = "todohub.tour";      // "due": it shows at the next start; "shown": it does not

/** The setup calls it as it ends. */
export function planTour() {
  if (!loadPref(PREF)) savePref(PREF, "due");
}

export const isTourDue = () => loadPref(PREF) === "due";

/** ``go`` shows the page of a step; ``onClose`` runs when the tour ends, also with Skip or Esc. */
export function openTour(steps: TourStep[], go: (tab: NonNullable<TourStep["tab"]>) => void, onClose: () => void) {
  savePref(PREF, "shown");
  let i = 0;
  const ring = h("div", { class: "tour-ring", "aria-hidden": "true",
    onmousedown: (e: Event) => e.preventDefault() });      // a click beside the card keeps the focus in it
  const text = h("div", { class: "tour-text", "aria-live": "polite" });
  const count = h("span", { class: "muted small spacer" });
  const move = (by: number) => { i += by; if (i === steps.length) close(); else show(); };
  const skip = h("button", { type: "button", class: "link-btn", onclick: () => close() }, "Skip the tour");
  const back = h("button", { type: "button", class: "ghost small-btn", onclick: () => move(-1) }, "Back");
  const next = h("button", { type: "button", class: "primary small-btn", onclick: () => move(1) });
  const place = () => {
    const boxes = steps[i].at.map((k) => document.querySelector(`.sidebar [data-focus="${k}"]`)!.getBoundingClientRect());
    const top = Math.min(...boxes.map((b) => b.top)), right = Math.max(...boxes.map((b) => b.right));
    const left = Math.min(...boxes.map((b) => b.left)), bottom = Math.max(...boxes.map((b) => b.bottom));
    Object.assign(ring.style, { left: `${left - 4}px`, top: `${top - 4}px`, width: `${right - left + 8}px`, height: `${bottom - top + 8}px` });
    const card = text.closest<HTMLElement>(".dialog")!;
    Object.assign(card.style, { left: `${right + 16}px`, top: `${Math.max(12, Math.min(top - 4, innerHeight - card.offsetHeight - 12))}px` });
  };
  const show = () => {
    const step = steps[i];
    if (step.tab) go(step.tab);
    text.replaceChildren(h("h4", {}, step.title), h("p", {}, step.text));
    count.textContent = `${i + 1} of ${steps.length}`;
    back.hidden = !i;
    skip.hidden = i === steps.length - 1;
    next.textContent = skip.hidden ? "Done" : "Next";
    place();
    next.focus({ preventScroll: true });
  };
  const close = modal("Tour of TodoHub", text, [count, skip, back, next], "tour", () => {
    removeEventListener("resize", place);
    onClose();
  });
  text.closest(".overlay")!.prepend(ring);
  text.closest<HTMLElement>(".dialog")!.addEventListener("keydown", (e) => {      // on a Mac, Tab can skip the buttons
    if (e.key === "ArrowRight" && i < steps.length - 1) move(1);
    if (e.key === "ArrowLeft" && i) move(-1);
  });
  addEventListener("resize", place);
  show();
}
