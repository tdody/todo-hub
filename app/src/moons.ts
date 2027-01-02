// The morning cover's moons: the issues left open on the last working day's Today list stand on the horizon, left to
// right in the order you last touched them, each moon's phase its status. The last one is where you stopped, with
// Claude's next step for it. At Start my day the sun rises behind it and the dawn lights the moons you checked.
import { h, svg } from "./dom";
import { isoDay } from "./issues";
import { clock } from "./locale";
import type { Issue } from "./api";

export type Moon = { issue: Issue; touched_at: string | null; next: string | null };

/** What the moons need from the cover. */
export type MoonsCtx = {
  day: string;                      // the last working day: its times show without a weekday
  riseChecked: Set<string> | null;  // null except during the sunrise
  since: number;                    // ms since the moons first showed today, so a redraw does not replay their entrance
  go: (i: Issue) => void;           // a moon's action: its checklist row, else the issue in Linear
  hill: SVGPathElement;             // the hills' path: the moons stand on its crest
  brief: HTMLElement;               // gets the short-sky line
  footer: HTMLElement;              // Start my day and its keys
};

const R = 13;
/** How much of the moon is lit: a new moon (a thin edge) until work starts, gibbous in review. */
const phase = (i: Issue) => (i.state.type !== "started" ? 0.06 : i.state.name === "In Review" ? 0.8 : 0.5);

/** A waxing moon lit by fraction f: the right half, then the terminator as half an ellipse; the dark side has earthshine. */
function moonIcon(f: number): SVGElement {
  const rx = (R * Math.abs(2 * f - 1)).toFixed(2);
  return svg("svg", { class: "mn-m", width: 30, height: 30, viewBox: "-15 -15 30 30", "aria-hidden": "true" },
    svg("circle", { r: R, fill: "url(#mn-earth)" }),
    svg("path", { class: "mn-lit", d: `M0 ${-R}A${R} ${R} 0 0 1 0 ${R}A${rx} ${R} 0 0 ${f > 0.5 ? 1 : 0} 0 ${-R}Z` }),
    svg("circle", { class: "mn-day", r: R }), svg("circle", { class: "mn-edge", r: R }));
}

const earth = () => svg("svg", { width: 0, height: 0, "aria-hidden": "true", style: "position: absolute" },
  svg("defs", {}, svg("radialGradient", { id: "mn-earth", cx: 0.42, cy: 0.44, r: 0.62 },
    svg("stop", { offset: 0, style: "stop-color: var(--earthshine)" }), svg("stop", { offset: 1, style: "stop-color: var(--earthshine-edge)" }))));

const where = (i: Issue) => i.client ?? i.project ?? "No project";

/** The hills' crest above the cover's bottom edge at x, from the hill's own path. */
function crest(path: SVGPathElement): (x: number) => number {
  const box = path.ownerSVGElement!.getBoundingClientRect(), vb = path.ownerSVGElement!.viewBox.baseVal;
  const pts: [number, number][] = [];
  for (let l = 0, L = path.getTotalLength(); l <= L; l += 2) {
    const p = path.getPointAtLength(l);
    if (p.x > vb.width) break;
    pts.push([(p.x * box.width) / vb.width, ((vb.height - p.y) * box.height) / vb.height]);
  }
  return (x) => {
    const j = Math.max(1, pts.findIndex((p) => p[0] >= x)), [ax, ay] = pts[j - 1], [bx, by] = pts[j];
    return ay + ((by - ay) * (x - ax)) / (bx - ax || 1);
  };
}

let current: { close: () => void; place: () => void } | null = null;   // the cover on screen
document.addEventListener("keydown", (e) => { if (e.key === "Escape") current?.close(); });   // closes a moon's tooltip
window.addEventListener("resize", () => current?.place());             // the fold moves with the window's height

/** Puts the moons, the note and the brief's short-sky line on the morning cover `sky`, whose text is `cv`. Lays them out
 *  once the cover is in the page and again when the sky's size changes; during the sunrise, only once. */
export function drawMoons(sky: HTMLElement, cv: HTMLElement, moons: Moon[], ctx: MoonsCtx): void {
  current = null;
  const last = moons[moons.length - 1];
  // "6:31 PM" on the last working day, else "Wed 6:31 PM".
  const at = (m: Moon) => (m.touched_at ? clock(m.touched_at, isoDay(new Date(m.touched_at)) !== ctx.day) : null);
  const els = moons.map((m, k) => h("button", {
    class: `mn${ctx.riseChecked ? (ctx.riseChecked.has(m.issue.id) ? " up" : " down") : ""}`, "data-id": m.issue.id, style: `--d: ${350 + k * 170}ms`,
    "aria-label": `${m.issue.title}, ${where(m.issue)}. ${m === last ? "You stopped here. " : ""}${m.issue.state.name}`
      + `${at(m) ? `, last touched ${at(m)}` : ""}.${m.next ? ` Next: ${m.next}` : ""}`,
    onclick: () => ctx.go(m.issue),
  }, h("span", { class: "mn-t" }, m.issue.title), h("span", { class: "mn-g" }, where(m.issue)), moonIcon(phase(m.issue))));
  // Hidden from screen readers: the last moon's name says the same.
  const note = h("div", { class: "mn-note", "aria-hidden": "true", style: `--d: ${350 + moons.length * 170 + 150}ms` },
    h("b", {}, at(last) ? `You stopped here · ${at(last)}` : "You stopped here"),
    last.next ? h("span", {}, h("b", { class: "nx" }, "Next"), last.next) : "");
  const tip = h("div", { class: "sky-tip mn-tip", role: "tooltip", hidden: true });
  const stage = h("div", { class: "mn-stage", role: "group", "aria-label": "Still open from yesterday", style: `--since: ${ctx.since}ms` },
    earth(), ctx.riseChecked ? h("span", { class: "mn-dawn" }) : "", ...els, note, tip);
  // In a short window the horizon is below the fold: this line of the brief says where you stopped instead.
  const line = h("p", { class: "mn-stop", hidden: true }, h("b", {}, "Stopped"), at(last) ? `at ${at(last)} on ` : "on ",
    h("button", { class: "ref", title: `${last.issue.identifier} ${last.issue.title}`, onclick: () => ctx.go(last.issue) },
      h("span", { class: "k" }, last.issue.identifier), last.issue.title),
    `.${last.next ? ` Next: ${last.next}` : ""}`);
  ctx.brief.append(line);
  sky.classList.add("moons");
  cv.after(stage);

  let shortAt = "";      // the window size at which the sky was short: the note makes the sky taller, so it must not come back there
  const place = () => {
    const W = sky.clientWidth, H = sky.clientHeight, y = crest(ctx.hill);
    const m = parseFloat(getComputedStyle(cv).marginLeft), slot = (W - 2 * m) / els.length;
    els.forEach((el, k) => {
      const x = m + slot * (k + 0.5);
      el.style.left = `${x.toFixed(1)}px`;
      el.style.bottom = `${(y(x) - 4).toFixed(1)}px`;
      el.style.setProperty("--w", `${(slot - 10).toFixed(0)}px`);
    });
    const lastEl = els[els.length - 1], x0 = parseFloat(lastEl.style.left);
    const size = `${W}x${innerHeight}`;
    const short = shortAt === size || sky.getBoundingClientRect().bottom - parseFloat(lastEl.style.bottom) > innerHeight;   // the last moon is below the window
    if (short) shortAt = size;
    note.hidden = short;
    line.hidden = !short;
    // The note is centered over the last moon, inside the sky; right of Start my day and its keys when it would reach them;
    // above every moon it spans.
    const cfRight = cv.offsetLeft + ctx.footer.offsetLeft + ctx.footer.offsetWidth + 16;
    note.style.maxWidth = `${W - 20}px`;
    const nw = note.offsetWidth, centered = x0 - nw / 2;
    const left = Math.max(10, Math.min(W - 10 - nw, centered < cfRight ? cfRight : centered));
    const spanned = els.filter((el) => { const l = el.offsetLeft - el.offsetWidth / 2; return l < left + nw && l + el.offsetWidth > left; });
    note.style.left = `${left.toFixed(1)}px`;
    note.style.bottom = `${(Math.max(H - lastEl.offsetTop, ...spanned.map((el) => H - el.offsetTop)) + 6).toFixed(1)}px`;
    // The checklist ends above whatever stands under Start my day (52px at least, as in styles.css).
    const under = [...els, ...(short ? [] : [note])]
      .filter((el) => (el === note ? el.offsetLeft : el.offsetLeft - el.offsetWidth / 2) < cfRight);
    cv.style.marginBottom = `${Math.max(52, ...under.map((el) => H - el.offsetTop + 10))}px`;
    // At Start my day the dawn spreads from the last moon and reaches each moon at --t, before the cover fades (58%).
    const far = Math.max(...els.map((el) => Math.abs(parseFloat(el.style.left) - x0)), 1);
    sky.style.setProperty("--moon-x", `${x0}px`);
    stage.querySelector<HTMLElement>(".mn-dawn")?.style.setProperty("left", `${x0}px`);
    for (const el of els) el.style.setProperty("--t", `${(150 + (Math.abs(parseFloat(el.style.left) - x0) / far) * 600).toFixed(0)}ms`);
  };
  let laid = "";
  const ro = new ResizeObserver(() => {
    if (!sky.isConnected) {
      if (current?.place === place) current = null;   // only this cover's slot: a newer cover may fill it first
      return ro.disconnect();
    }
    const size = `${sky.clientWidth}x${sky.clientHeight}`;
    if (size === laid) return;
    laid = size;
    place();
    if (ctx.riseChecked) ro.disconnect();     // the sunrise folds the sky: lay out once, at its start
  });
  ro.observe(sky);
  if (ctx.riseChecked) return;

  // A moon and its row light together; a moon's tooltip opens above it and above the note.
  const byId = new Map(moons.map((m) => [m.issue.id, m]));
  const light = (id: string | null) => {
    sky.querySelectorAll(".lit").forEach((el) => el.classList.remove("lit"));
    if (id) sky.querySelectorAll(`.pk[data-id="${id}"], .mn[data-id="${id}"]`).forEach((el) => el.classList.add("lit"));
  };
  const show = (el: HTMLElement) => {
    const m = byId.get(el.dataset.id!)!;
    tip.replaceChildren(h("b", {}, `${m.issue.state.name}${at(m) ? ` · last touched ${at(m)}` : ""}`),
      h("span", {}, h("span", { class: "k" }, m.issue.identifier), m.issue.title),
      m.next ? h("span", { class: "nx" }, h("b", {}, "Next"), m.next) : "");
    const box = stage.getBoundingClientRect(), r = el.getBoundingClientRect(), x = r.left - box.left + r.width / 2;
    const top = note.hidden ? r.top : Math.min(r.top, note.getBoundingClientRect().top), flip = x > box.width - 280;
    tip.classList.toggle("flip", flip);
    tip.style.left = `${flip ? x - 10 : x + 10}px`;
    tip.style.top = `${top - box.top - 6}px`;
    tip.hidden = false;
  };
  /** Scrolls the checklist, not the page, so the row lit from its moon shows. */
  const reveal = (row: HTMLElement | null) => {
    const list = row?.closest<HTMLElement>(".pks");
    if (!row || !list) return;
    const a = list.getBoundingClientRect(), b = row.getBoundingClientRect();
    if (b.top < a.top) list.scrollTop -= a.top - b.top + 6;
    else if (b.bottom > a.bottom) list.scrollTop += b.bottom - a.bottom + 6;
  };
  const point = (t: Element | null) => {
    const moon = t?.closest<HTMLElement>(".mn") ?? null, row = t?.closest<HTMLElement>(".pk[data-id]") ?? null;
    light(moon?.dataset.id ?? row?.dataset.id ?? null);
    if (!moon) { tip.hidden = true; return; }
    show(moon);
    reveal(sky.querySelector<HTMLElement>(`.pk[data-id="${moon.dataset.id}"]`));
  };
  sky.addEventListener("pointerover", (e) => point(e.target as Element));
  sky.addEventListener("pointerleave", () => point(null));
  sky.addEventListener("focusin", (e) => point(e.target as Element));
  sky.addEventListener("focusout", (e) => { if (!sky.contains(e.relatedTarget as Node | null)) point(null); });
  current = { close: () => point(null), place };
}
