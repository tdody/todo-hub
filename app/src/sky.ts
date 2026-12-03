// The night sky of Wrap my day: a constellation for each client or project with work this week, a star for each
// issue closed (round, warm) and pull request merged (four points, cool). A star's size is its weight: the issue's
// priority, or the lines the pull request changed. A group keeps its figure night after night (its k-th star always
// lands on the same spot), so a constellation grows through the week; issues with no project make the Milky Way.
import { h, svg } from "./dom";
import type { Star } from "./api";

export type Box = [number, number, number, number];   // x0, y0, x1, y1
type Figure = { pts: { x: number; y: number }[]; edges: [number, number][]; w: number; h: number };
type Group = { key: string; week: Star[]; today: Star[] };
type Item = { g: Group; fig: Figure; scale: number; x: number; y: number; lines: boolean };

const hash = (s: string) => { let x = 2166136261; for (const c of s) x = Math.imul(x ^ c.charCodeAt(0), 16777619); return x >>> 0; };
function rng(seed: string): () => number {
  let a = hash(seed);
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const overlap = (a: Box, b: Box) =>
  Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));

/** A group's figure, like a star chart: the k-th star lands in a tilted disc that grows with k; the links are the
 *  shortest tree through the stars (it branches) plus up to three loops of 4 to 6 stars. */
function figure(key: string, n: number, step = 24): Figure {
  const r = rng(`shape:${key}`), tilt = r() * Math.PI, stretch = 1 + r() * 0.7;
  const turn = (x: number, y: number) => [x * Math.cos(tilt) - y * Math.sin(tilt), x * Math.sin(tilt) + y * Math.cos(tilt)];
  const pts = [{ x: 0, y: 0 }];
  for (let i = 1; i < n; i++) {
    const room = step * (1.1 + 0.9 * Math.sqrt(i));
    let pick: { x: number; y: number } | null = null, near: { x: number; y: number; gap: number } | null = null;
    for (let k = 0; k < 80 && !pick; k++) {
      const a = r() * Math.PI * 2, d = room * Math.sqrt(r());
      const [x, y] = turn(Math.cos(a) * d * stretch, (Math.sin(a) * d) / stretch);
      const gap = Math.min(...pts.map((q) => Math.hypot(q.x - x, q.y - y)));
      if (gap > step * 0.9 && gap < step * 2) pick = { x, y };          // near enough to join, far enough to read
      else if (gap > step * 0.9 && (!near || gap < near.gap)) near = { x, y, gap };
    }
    pts.push(pick ?? near ?? { x: pts[i - 1].x + step, y: pts[i - 1].y });
  }
  const dist = (a: number, b: number) => Math.hypot(pts[a].x - pts[b].x, pts[a].y - pts[b].y);
  const edges: [number, number][] = [], tree = new Set([0]);
  while (tree.size < n) {
    let best = { a: 0, b: 0, d: Infinity };
    for (const a of tree) for (let b = 0; b < n; b++) if (!tree.has(b) && dist(a, b) < best.d) best = { a, b, d: dist(a, b) };
    edges.push([best.a, best.b]);
    tree.add(best.b);
  }
  const side = (p: number, q: number, s: number) =>
    Math.sign((pts[q].x - pts[p].x) * (pts[s].y - pts[p].y) - (pts[q].y - pts[p].y) * (pts[s].x - pts[p].x));
  const cross = ([a, b]: [number, number], [c, d]: [number, number]) =>
    a !== c && a !== d && b !== c && b !== d && side(a, b, c) !== side(a, b, d) && side(c, d, a) !== side(c, d, b);
  const hops = (from: number, to: number) => {
    const seen = new Map([[from, 0]]), queue = [from];
    while (queue.length) {
      const v = queue.shift()!;
      for (const [a, b] of edges) {
        const w = a === v ? b : b === v ? a : -1;
        if (w >= 0 && !seen.has(w)) { seen.set(w, seen.get(v)! + 1); queue.push(w); }
      }
    }
    return seen.get(to) ?? 0;
  };
  let loops = n >= 4 ? Math.min(3, Math.floor((n + 1) / 6) + (r() < 0.6 ? 1 : 0)) : 0;
  const pairs: [number, number][] = [];
  for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) if (dist(a, b) < step * 2.6) pairs.push([a, b]);
  pairs.sort((x, y) => dist(...x) - dist(...y));
  for (const e of pairs) {
    if (!loops) break;
    const k = hops(...e);
    if (k >= 3 && k <= 5 && !edges.some((f) => cross(e, f))) { edges.push(e); loops--; }
  }
  const xs = pts.map((q) => q.x), ys = pts.map((q) => q.y);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  return { pts: pts.map((q) => ({ x: q.x - (x0 + x1) / 2, y: q.y - (y0 + y1) / 2 })), edges, w: x1 - x0, h: y1 - y0 };
}

const LABEL_H = 40;
const labelWidth = (g: Group) => Math.max(g.key.length * 7.2, 26 + (g.today.length ? 34 : 0) + (g.week.length ? 92 : 0)) + 16;
/** The box a constellation and its label take. */
const boxOf = (it: Item): Box => {
  const w = Math.max(it.fig.w * it.scale + 24, labelWidth(it.g)) / 2, fh = it.fig.h * it.scale;
  return [it.x - w, it.y - fh / 2 - 6, it.x + w, it.y + fh / 2 + 8 + LABEL_H];
};

/**
 * Spreads boxes (centred at x, y) evenly over a W × H sky, clear of the text box `ex`: each box first moves to the
 * middle of the sky nearer to it than to any other (Lloyd steps), then overlapping boxes push apart, with a soft push
 * away from the edges and the text.
 */
function spread(bodies: { x: number; y: number; w: number; h: number }[], W: number, H: number, ex: Box) {
  const GAP = 16, clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));
  const free = W * H - overlap([0, 0, W, H], ex), K = 3 * Math.sqrt(free / Math.max(bodies.length, 1));
  const settle = (a: (typeof bodies)[number]) => {      // out of the text by the shortest move that stays in the sky
    const m = { right: ex[2] + GAP - (a.x - a.w / 2), down: ex[3] + GAP - (a.y - a.h / 2), left: a.x + a.w / 2 + GAP - ex[0], up: a.y + a.h / 2 + GAP - ex[1] };
    if (Object.values(m).every((v) => v > 0)) {
      const fits = (k: string, v: number) => k === "right" ? a.x + v + a.w / 2 <= W : k === "down" ? a.y + v + a.h / 2 <= H
        : k === "left" ? a.x - v - a.w / 2 >= 0 : a.y - v - a.h / 2 >= 0;
      const [k, v] = Object.entries(m).filter(([k, v]) => fits(k, v)).sort((x, y) => x[1] - y[1])[0] ?? ["down", m.down];
      if (k === "right") a.x += v; else if (k === "down") a.y += v; else if (k === "left") a.x -= v; else a.y -= v;
    }
    a.x = clamp(a.x, a.w / 2, W - a.w / 2);
    a.y = clamp(a.y, a.h / 2, H - a.h / 2);
  };
  const cells: [number, number][] = [];
  for (let y = 8; y < H; y += 14) for (let x = 8; x < W; x += 14) if (!(x > ex[0] && x < ex[2] && y > ex[1] && y < ex[3])) cells.push([x, y]);
  bodies.forEach(settle);
  for (let it = 0; it < 40; it++) {
    const sum = bodies.map(() => [0, 0, 0]);
    for (const [x, y] of cells) {
      let bi = 0, bd = Infinity;
      bodies.forEach((b, i) => { const d = (b.x - x) ** 2 + (b.y - y) ** 2; if (d < bd) { bd = d; bi = i; } });
      sum[bi][0] += x; sum[bi][1] += y; sum[bi][2]++;
    }
    bodies.forEach((b, i) => { if (sum[i][2]) { b.x = sum[i][0] / sum[i][2]; b.y = sum[i][1] / sum[i][2]; } settle(b); });
  }
  const step = (t: number) => {
    for (let i = 0; i < bodies.length; i++) for (let j = i + 1; j < bodies.length; j++) {
      const a = bodies[i], b = bodies[j], dx = b.x - a.x || 0.01, dy = b.y - a.y || 0.01;
      const ox = (a.w + b.w) / 2 + GAP - Math.abs(dx), oy = (a.h + b.h) / 2 + GAP - Math.abs(dy);
      if (ox > 0 && oy > 0) {
        if (ox / (a.w + b.w) < oy / (a.h + b.h)) { const m = (Math.sign(dx) * ox) / 2; a.x -= m; b.x += m; }
        else { const m = (Math.sign(dy) * oy) / 2; a.y -= m; b.y += m; }
      } else if (t) {
        const f = (K * t) / (dx * dx + dy * dy);
        a.x -= dx * f; a.y -= dy * f; b.x += dx * f; b.y += dy * f;
      }
    }
    for (const a of bodies) {
      if (t) {
        a.x += K * t * 0.5 * (1 / (a.x - a.w / 2 + 30) - 1 / (W - a.x - a.w / 2 + 30));
        a.y += K * t * 0.5 * (1 / (a.y - a.h / 2 + 30) - 1 / (H - a.y - a.h / 2 + 30));
      }
      settle(a);
    }
  };
  for (let it = 0; it < 220; it++) step(0.25 * (1 - it / 220));
  for (let it = 0; it < 60; it++) step(0);                // then only the hard rules: nothing on the text or another box
}

/** The figures spread over the sky; null when they need more room than it has. */
function constellations(groups: Group[], W: number, H: number, ex: Box): Item[] | null {
  if (!groups.length) return [];                        // only the Milky Way
  const free = W * H - overlap([0, 0, W, H], ex);
  const figs = groups.map((g) => figure(g.key, g.week.length + g.today.length));
  for (let f = 1; f >= 0.45; f -= 0.05) {               // a small sky: smaller figures, to a point
    const items = groups.map((g, i) => {
      const q = rng(`home:${g.key}`);
      return { g, fig: figs[i], scale: f, x: q() * W, y: q() * H, lines: true };
    });
    const bodies = items.map((it) => { const b = boxOf(it); return { x: it.x, y: (b[1] + b[3]) / 2, w: b[2] - b[0], h: b[3] - b[1] }; });
    if (bodies.reduce((a, b) => a + (b.w + 16) * (b.h + 16), 0) > free * 0.62) continue;
    spread(bodies, W, H, ex);
    return items.map((it, i) => ({ ...it, x: bodies[i].x, y: bodies[i].y - bodies[i].h / 2 + (it.fig.h * it.scale) / 2 + 6 }));
  }
  return null;
}

/** One row along the bottom of the sky, biggest first; the tail folds into "N more", no project last. Neither of
 *  those two is a constellation, so their stars have no lines. */
function row(groups: Group[], loose: Group | null, W: number, top: number, H: number): Item[] {
  let cells = [...groups].sort((a, b) => b.today.length + b.week.length - a.today.length - a.week.length);
  const room = Math.max(2, Math.floor(W / 150)) - (loose ? 1 : 0);     // a label with "+N this week" takes about 150px
  let fold: Group | null = null;
  if (cells.length > room) {
    const tail = cells.slice(room - 1);
    fold = { key: `${tail.length} more`, week: tail.flatMap((g) => g.week), today: tail.flatMap((g) => g.today) };
    cells = [...cells.slice(0, room - 1), fold];
  }
  const none = loose && { ...loose, key: "No project" };
  if (none) cells.push(none);
  return cells.map((g, i) => {
    const cw = W / cells.length, fig = figure(g.key, g.week.length + g.today.length, 20);
    const scale = Math.min(1, (Math.min(cw - 26, 130)) / Math.max(fig.w, 1), (H - 44) / Math.max(fig.h, 1));
    return { g, fig, scale, x: cw * (i + 0.5), y: top + (H - 38) / 2 + 2, lines: g !== fold && g !== none };
  });
}

// ---- drawing ----
const FOUR = "M0-5.2L1.1-1.1 5.2 0 1.1 1.1 0 5.2-1.1 1.1-5.2 0-1.1-1.1Z";
const radius = (s: Star) => s.kind === "closed" ? [2.2, 3.8, 3.1, 2.5, 1.9][s.weight] ?? 2.2 : s.weight > 500 ? 3.6 : s.weight > 50 ? 2.9 : 2.2;
function mark(s: Star, dim: boolean): SVGElement {
  const R = radius(s) * (dim ? 0.6 : 1);
  return svg("g", { class: "sky-m" },
    ...(dim ? [] : [svg("circle", { class: "sky-halo", r: (R * 2.9).toFixed(1), fill: `url(#sky-${s.kind === "closed" ? "warm" : "cool"})` })]),
    s.kind === "closed" ? svg("circle", { class: "sky-core", r: R })
      : svg("path", { class: "sky-core", transform: `scale(${(R / 2.4).toFixed(2)})`, d: FOUR }));
}
export function icon(kind: Star["kind"]): SVGElement {
  return svg("svg", { class: `sky-ico ${kind}`, width: 11, height: 11, viewBox: "-5.5 -5.5 11 11", "aria-hidden": "true" },
    kind === "closed" ? svg("circle", { r: 2.6 }) : svg("path", { d: FOUR }));
}
const when = (s: Star, today: boolean) => new Date(s.at).toLocaleString([], today ? { hour: "numeric", minute: "2-digit" }
  : { weekday: "short", hour: "numeric", minute: "2-digit" });

/** What the sky needs from the page: which stars are today's, when today's first one comes out (ms after the cover
 *  opened), and a priority's name. */
export type SkyDay = { isToday: (at: string) => boolean; start: number; priority: (value: number) => string };

/**
 * Draws the night sky in `stage` (W × H), around the text box `ex` (stage coordinates). Returns false when the
 * constellations need more room than the sky has. With `squeeze`, a sky that is too small gets one row of
 * constellations along its bottom instead.
 */
export function drawSky(stage: HTMLElement, W: number, H: number, ex: Box, stars: Star[], day: SkyDay, squeeze = false): boolean {
  const { isToday, start } = day;
  const byKey = new Map<string, Group>();
  for (const s of stars) {
    const key = s.group ?? "";
    const g = byKey.get(key) ?? byKey.set(key, { key, week: [], today: [] }).get(key)!;
    (isToday(s.at) ? g.today : g.week).push(s);
  }
  const loose = byKey.get("") ?? null;
  const named = [...byKey.values()].filter((g) => g.key).sort((a, b) => a.key.localeCompare(b.key));
  let items = constellations(named, W, H, ex), milky = !!items;
  if (!items && !squeeze) return false;
  if (!items) {
    const top = Math.max(0, Math.min(ex[3] + 8, H - 110));
    items = row(named, loose, W, top, H - top);
  }

  // Today's stars come out in the order of the day; this week's earlier ones come with the night.
  const todays = stars.filter((s) => isToday(s.at));
  const gap = todays.length > 1 ? Math.min(140, 1700 / (todays.length - 1)) : 0;
  const delay = new Map(todays.map((s, k) => [s, start + k * gap]));
  const NIGHT = 1400;
  const at = (s: Star) => delay.get(s) ?? NIGHT;
  const parts: SVGElement[] = [], labels: HTMLElement[] = [], info = new Map<SVGElement, [Star, string]>();
  const starEl = (s: Star, key: string, x: number, y: number) => {
    const dim = !isToday(s.at);
    const el = svg("g", { class: `sky-s ${s.kind}${dim ? " wk" : ""}`, transform: `translate(${x.toFixed(1)} ${y.toFixed(1)})`, style: `--d: ${at(s)}ms` },
      mark(s, dim), svg("circle", { class: "sky-hit", r: 9 }));
    info.set(el, [s, key]);
    return el;
  };
  const label = (g: Group, name: string, x: number, y: number, d: number) => {
    const c = g.today.filter((s) => s.kind === "closed").length, m = g.today.length - c;
    labels.push(h("button", { class: `sky-lab${g.today.length ? "" : " quiet"}`, "data-g": g.key, style: `left: ${x.toFixed(0)}px; top: ${y.toFixed(0)}px; --d: ${d}ms`,
      "aria-label": `${name}: ${[c && `${c} closed`, m && `${m} merged`].filter(Boolean).join(", ") || "nothing today"}${g.week.length ? `, +${g.week.length} this week` : ""}` },
      h("span", { class: "sky-n" }, name),
      h("span", { class: "sky-k" }, c ? h("span", {}, icon("closed"), String(c)) : "", m ? h("span", {}, icon("merged"), String(m)) : "",
        g.week.length ? h("span", { class: "sky-wk" }, `+${g.week.length} this week`) : "")));
  };

  for (const it of items) {
    const all = [...it.g.week, ...it.g.today], pos = (i: number) => [it.x + it.fig.pts[i].x * it.scale, it.y + it.fig.pts[i].y * it.scale];
    const lines = it.lines ? it.fig.edges.map(([a, b]) => {
      const [ax, ay] = pos(a), [bx, by] = pos(b);
      return svg("line", { class: `sky-l${Math.max(a, b) < it.g.week.length ? " wk" : ""}`, x1: ax.toFixed(1), y1: ay.toFixed(1), x2: bx.toFixed(1), y2: by.toFixed(1),
        style: `--len: ${Math.hypot(bx - ax, by - ay).toFixed(1)}; --d: ${Math.max(at(all[a]), at(all[b]))}ms` });
    }) : [];
    parts.push(svg("g", { class: "sky-c", "data-g": it.g.key }, ...lines, ...all.map((s, i) => starEl(s, it.g.key, ...(pos(i) as [number, number])))));
    label(it.g, it.g.key, it.x, it.y + (it.fig.h * it.scale) / 2 + 8, it.g.today.length ? Math.max(...it.g.today.map(at)) + 100 : NIGHT);
  }

  // The Milky Way: a faint band under the text; the issues with no project are its stars.
  if (milky) {
    const below = Math.min(H - 40, Math.max(ex[3], 0)), ang = -0.12, cx = W * 0.5, cy = (below + H) / 2;
    const bl = W * 0.56, bw = Math.max(18, (H - below) * 0.22), r = rng("milky");
    const along = (u: number, v: number) => [cx + u * Math.cos(ang) - v * Math.sin(ang), cy + u * Math.sin(ang) + v * Math.cos(ang)];
    const spot = (spread: number, depth: number) => {
      for (let k = 0; k < 20; k++) {
        const [x, y] = along((r() - 0.5) * spread * bl, (r() + r() - 1) * bw * depth);
        if (y > 0 && y < H && !overlap([x - 1, y - 1, x + 1, y + 1], ex)) return [x, y];
      }
      return along(0, 0);
    };
    const band = svg("g", { class: "sky-milky", "data-g": "" },
      svg("ellipse", { cx, cy, rx: bl, ry: bw, transform: `rotate(${((ang * 180) / Math.PI).toFixed(1)} ${cx} ${cy})`, fill: "url(#sky-band)" }),
      ...Array.from({ length: 70 }, () => { const [x, y] = spot(1.8, 0.7); return svg("circle", { class: "sky-dust", cx: x.toFixed(1), cy: y.toFixed(1), r: (0.35 + r() * 0.6).toFixed(2) }); }));
    parts.unshift(band);
    if (loose) {
      const ls = [...loose.week, ...loose.today];
      const pts = ls.map(() => spot(1.6, 0.45));
      band.append(...ls.map((s, i) => starEl(s, "", pts[i][0], pts[i][1])));
      const mx = pts.reduce((a, p) => a + p[0], 0) / pts.length, my = pts.reduce((a, p) => a + p[1], 0) / pts.length;
      const rects = items.map(boxOf), LW = 150;
      let best: { x: number; y: number; score: number } | null = null;
      for (let u = -0.9; u <= 0.9; u += 0.05) for (const v of [-1.4, -0.7, 0, 0.7, 1.4]) {
        const [x, y] = along(u * bl, v * bw), b: Box = [x - LW / 2, y, x + LW / 2, y + LABEL_H];
        if (b[0] < 0 || b[2] > W || b[1] < 0 || b[3] > H || overlap(b, ex)) continue;
        const score = rects.reduce((a, rr) => a + overlap(b, rr), 0) * 100 + Math.hypot(x - mx, y - my);
        if (!best || score < best.score) best = { x, y, score };
      }
      if (best) label(loose, "No project", best.x, best.y, loose.today.length ? Math.max(...loose.today.map(at)) + 100 : NIGHT);
    }
  }

  const tip = h("div", { class: "sky-tip", role: "tooltip", hidden: true });
  const svgEl = svg("svg", { class: "sky-svg", width: W, height: H, viewBox: `0 0 ${W} ${H}`, "aria-hidden": "true" },
    svg("defs", {},
      ...[["warm", "#ffe3b0"], ["cool", "#c9d8ff"]].map(([id, c]) => svg("radialGradient", { id: `sky-${id}` },
        svg("stop", { offset: 0, "stop-color": c, "stop-opacity": 0.55 }), svg("stop", { offset: 1, "stop-color": c, "stop-opacity": 0 }))),
      svg("radialGradient", { id: "sky-band" }, svg("stop", { offset: 0, "stop-color": "#cfc6ff", "stop-opacity": 0.16 }),
        svg("stop", { offset: 0.6, "stop-color": "#cfc6ff", "stop-opacity": 0.06 }), svg("stop", { offset: 1, "stop-color": "#cfc6ff", "stop-opacity": 0 }))),
    ...parts);
  // Hover or focus a name: its constellation lights up and the others dim. Hover a star: it says what it was.
  const light = (key: string | null) => {
    stage.classList.toggle("hi", key !== null);
    stage.querySelectorAll<HTMLElement | SVGElement>("[data-g]").forEach((el) => el.classList.toggle("hi", el.dataset.g === key));
  };
  stage.replaceChildren(svgEl, ...labels, tip);
  stage.onpointerover = (e) => {
    const t = e.target as Element, lab = t.closest<HTMLElement>(".sky-lab"), st = t.closest<SVGElement>(".sky-s");
    if (lab) light(lab.dataset.g ?? "");
    const found = st && info.get(st);
    if (!found) { if (!lab) tip.hidden = true; return; }
    const [s, key] = found;
    light(key);
    const weight = s.kind === "merged" ? `${s.weight} lines` : s.weight ? `${day.priority(s.weight)} priority` : "";
    tip.replaceChildren(h("b", {}, [`${s.kind === "closed" ? "Closed" : "Merged"} ${when(s, isToday(s.at))}`, weight].filter(Boolean).join(" · ")),
      h("span", {}, h("span", { class: "k" }, s.ref), s.title));
    const box = stage.getBoundingClientRect(), rr = st.getBoundingClientRect(), x = rr.left - box.left + rr.width / 2;
    tip.classList.toggle("flip", x > box.width - 280);
    tip.style.left = `${x > box.width - 280 ? x - 14 : x + 14}px`;
    tip.style.top = `${rr.top - box.top - 6}px`;
    tip.hidden = false;
  };
  stage.onpointerout = (e) => { if (!stage.contains(e.relatedTarget as Node)) { light(null); tip.hidden = true; } };
  stage.addEventListener("focusin", (e) => { const lab = (e.target as Element).closest<HTMLElement>(".sky-lab"); if (lab) light(lab.dataset.g ?? ""); });
  stage.addEventListener("focusout", () => light(null));
  return true;
}
