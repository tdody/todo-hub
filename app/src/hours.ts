// The hours step: how you spent a day, by client. Each field starts at the estimate (backend hours.py), and you
// change the hours that are wrong. Wrap my day opens it before the sunset.
import { api } from "./api";
import type { HoursDay } from "./api";
import { h, modal } from "./dom";
import { localToday } from "./issues";
import { byClient, INTERNAL, meetingMinutes, source, sources, startHours } from "./hours-rows";
import type { ClientHours } from "./hours-rows";

export interface HoursCtx {
  clients: string[];                      // your client labels, for "Add a client…"
  toast: (message: string) => void;
  fail: (e: unknown) => void;
  saved?: () => void;                     // after a save
}

const hrs = (n: number) => String(Math.round(n * 100) / 100);

/** Opens the step for ``day``. With ``wrap``, the day wraps when the step closes: saved, skipped or not read. */
export function hoursStep(day: string, ctx: HoursCtx, wrap?: () => void) {
  const fields = new Map<string, number>();           // client -> the hours in its field
  const body = h("div", { class: "hours-step" }, h("p", { class: "muted" }, "Reading your day…"));
  const save = h("button", { class: "primary", disabled: true }, wrap ? "Save and wrap my day" : "Save", h("kbd", {}, "↵"));
  const send = async () => {
    save.disabled = true;
    try {
      await api.setHoursDay(day, Object.fromEntries(fields));
      if (!wrap) ctx.toast("Hours saved.");
      ctx.saved?.();
      close();
    } catch (e) {
      save.disabled = false;
      ctx.fail(e);
    }
  };
  save.onclick = () => void send();
  body.onkeydown = (e) => {
    if (e.key === "Enter" && e.target instanceof HTMLInputElement && !save.disabled) { e.preventDefault(); void send(); }
  };
  const date = new Date(`${day}T00:00`).toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
  const close = modal(`How did you spend ${day === localToday() ? "today" : date}?`, body, [
    h("span", { class: "muted small" }, wrap ? "A day you skip keeps the estimate." : "A client you set to 0 leaves the day."),
    h("span", { class: "spacer" }), ...(wrap ? [h("button", { class: "ghost", onclick: () => close() }, "Skip")] : []), save],
    "hours-dialog", wrap);

  const fill = (d: HoursDay) => {
    const groups = byClient(d.rows), open = new Set<string>(), total = h("b", {});
    for (const g of groups) fields.set(g.client, d.answers[g.client] ?? startHours(g.hours));
    const add = (client: string, hours: number) => { groups.push({ client, hours: 0, rows: [] }); fields.set(client, hours); };
    for (const [client, hours] of Object.entries(d.answers)) if (!groups.some((g) => g.client === client)) add(client, hours);
    const estimate = groups.reduce((n, g) => n + startHours(g.hours), 0), minutes = meetingMinutes(d.meetings);
    const tally = () => { total.textContent = hrs([...fields.values()].reduce((a, b) => a + b, 0)); };
    const row = (g: ClientHours) => {
      const isOpen = open.has(g.client), from = g.rows.length ? sources(g) : "No trace: you added it";
      return [h("tr", { class: "hours-row", "data-client": g.client },
        h("td", {}, g.rows.length ? h("button", { class: "link-btn", "aria-expanded": String(isOpen),
          onclick: () => { if (isOpen) open.delete(g.client); else open.add(g.client); draw(g.client, "button"); } },
          h("span", { class: "hours-caret", "aria-hidden": "true" }, isOpen ? "▾" : "▸"), g.client) : h("span", { class: "hours-added" }, g.client)),
        h("td", { class: "hours-from", title: from }, from),
        h("td", { class: "num" }, h("input", { type: "number", class: `hours-field${fields.get(g.client) === startHours(g.hours) ? "" : " edited"}`,
          step: "0.25", min: "0", max: "24", value: String(fields.get(g.client)), "aria-label": `Hours for ${g.client}`,
          title: g.rows.length ? `The estimate is ${hrs(startHours(g.hours))}` : undefined,
          oninput: (e: Event) => {
            const field = e.target as HTMLInputElement;
            fields.set(g.client, Math.min(24, Math.max(0, Number(field.value) || 0)));
            field.classList.toggle("edited", fields.get(g.client) !== startHours(g.hours));
            tally();
          } }))),
      ...(isOpen ? g.rows.map((r) => h("tr", { class: "hours-sub" },
        h("td", { title: r.title }, h("b", {}, r.identifier || r.folder), r.title), h("td", { class: "hours-from" }, source(r)),
        h("td", { class: "num" }, hrs(r.hours)))) : [])];
    };
    /** Draws the step again; the focus goes to ``what`` in the row of ``client`` (WebKit does not focus a clicked button). */
    const draw = (client?: string, what = "input") => {
      const missing = [...ctx.clients, INTERNAL].filter((c) => !fields.has(c));
      body.replaceChildren(
        h("p", {}, `${date}. `
          + (d.rows.length ? `The estimate is ${hrs(estimate)} hours, from your prompts and the tickets you closed. Change the hours that are wrong.`
            : `${d.error ? "" : "TodoHub found no trace of your work for this day. "}Add your clients and their hours.`)),
        d.error ? h("p", { class: "hours-err" }, `Couldn't estimate the day: ${d.error}`) : "",
        h("div", { class: "tbl-wrap" }, h("table", { class: "stats hours" },
          h("thead", {}, h("tr", {}, h("th", {}, "Client"), h("th", {}, "The estimate comes from"), h("th", { class: "num" }, "Hours"))),
          h("tbody", {}, ...groups.flatMap(row),
            h("tr", { class: "total" }, h("td", {}, "Total"),
              h("td", {}, missing.length ? h("select", { class: "hours-add", "aria-label": "Add a client with no trace that day",
                onchange: (e: Event) => { const client = (e.target as HTMLSelectElement).value; add(client, 0.5); draw(client); } },
                h("option", { value: "" }, "Add a client…"), ...missing.map((c) => h("option", {}, c))) : ""),
              h("td", { class: "num" }, total))))),
        d.meetings.length ? h("p", { class: "muted small" }, `Meetings with people from outside: ${d.meetings.map((m) => m.title).join(", ")}`
          + `${minutes ? ` (${hrs(minutes / 60)} h)` : ""}. They are not in the estimate.`) : "");
      tally();
      const at = client ? [...body.querySelectorAll<HTMLElement>(".hours-row")].find((tr) => tr.dataset.client === client) : body;
      at?.querySelector<HTMLElement>(what)?.focus();
    };
    save.disabled = false;
    draw();
  };
  // The day is not read: say why, and Wrap my day goes on.
  api.hoursDay(day).then((d) => { if (body.isConnected) fill(d); }, (e) => { close(); ctx.fail(e); });
}
