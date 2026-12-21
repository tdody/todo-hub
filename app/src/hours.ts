// The hours step: how you spent a day, by client. Each field starts at the estimate (backend hours.py), and you
// change the hours that are wrong. Wrap my day opens it before the sunset.
import { api } from "./api";
import type { HoursDay } from "./api";
import { h, modal } from "./dom";
import {
  addGroup, clampHours, createStepLifecycle, formatHours, meetingMinutes, missingClients, savePayload, source, sources,
  startHours, stepState, stepTotal,
} from "./hours-rows";
import type { ClientHours } from "./hours-rows";
import { localToday } from "./issues";

export interface HoursCtx {
  clients: string[];                      // your client labels, for "Add a client…"
  toast: (message: string) => void;
  fail: (e: unknown) => void;
}

export interface HoursStepOpts {
  wrap?: () => void;                      // if set, the day wraps when the step closes (saved, skipped, or not read)
  onSaved?: () => void;                   // runs after PUT /api/hours/day succeeds
}

/** Opens the step for ``day``. With ``opts.wrap``, the day wraps when the step closes: saved, skipped or not read. */
export function hoursStep(day: string, ctx: HoursCtx, opts: HoursStepOpts = {}) {
  const { wrap, onSaved } = opts;
  let fields = new Map<string, number>();             // client -> the hours in its field
  let estimated = new Set<string>();                  // clients present in d.rows (0 overrides their estimate)
  const body = h("div", { class: "hours-step" }, h("p", { class: "muted" }, "Reading your day…"));
  const save = h("button", { class: "primary", disabled: true }, wrap ? "Save and wrap my day" : "Save", h("kbd", {}, "↵"));

  const fill = (d: HoursDay) => {
    const state = stepState(d.rows, d.answers);
    fields = state.fields;
    estimated = state.estimated;
    const { groups, estimateTotal } = state;
    const open = new Set<string>(), total = h("b", {});
    const minutes = meetingMinutes(d.meetings);
    const tally = () => { total.textContent = formatHours(stepTotal(fields.values())); };
    const intro = h("p", {}, `${new Date(`${day}T12:00:00`).toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" })}. `
      + (d.rows.length ? `The estimate is ${formatHours(estimateTotal)} hours, from your prompts and the tickets you closed. Change the hours that are wrong.`
        : `${d.error ? "" : "TodoHub found no trace of your work for this day. "}Add your clients and their hours.`));
    // Keep the alert node stable outside the redrawn table so screen readers announce it once on load.
    const alert = d.error ? h("p", { class: "hours-err", role: "alert" }, `Couldn't estimate the day: ${d.error}`) : "";
    const tableWrap = h("div", { class: "tbl-wrap" });
    const meetingsLine = d.meetings.length
      ? h("p", { class: "muted small" }, `Meetings with people from outside: ${d.meetings.map((m) => m.title).join(", ")}`
        + `${minutes ? ` (${formatHours(minutes / 60)} h)` : ""}. They are not in the estimate.`)
      : "";
    body.replaceChildren(intro, alert, tableWrap, meetingsLine);

    const row = (g: ClientHours) => {
      const isOpen = open.has(g.client), from = g.rows.length ? sources(g) : "No trace: you added it";
      return [h("tr", { class: "hours-row", "data-client": g.client },
        h("td", {}, g.rows.length ? h("button", { class: "link-btn", "aria-expanded": String(isOpen),
          onclick: () => { if (isOpen) open.delete(g.client); else open.add(g.client); draw(g.client, "button"); } },
          h("span", { class: "hours-caret", "aria-hidden": "true" }, isOpen ? "▾" : "▸"), g.client) : h("span", { class: "hours-added" }, g.client)),
        h("td", { class: "hours-from", title: from }, from),
        h("td", { class: "num" }, h("input", { type: "number", class: `hours-field${fields.get(g.client) === startHours(g.hours) ? "" : " edited"}`,
          step: "0.25", min: "0", max: "24", value: String(fields.get(g.client)), "aria-label": `Hours for ${g.client}`,
          title: g.rows.length ? `The estimate is ${formatHours(startHours(g.hours))}` : undefined,
          oninput: (e: Event) => {
            const field = e.target as HTMLInputElement;
            fields.set(g.client, clampHours(field.value));
            field.classList.toggle("edited", fields.get(g.client) !== startHours(g.hours));
            tally();
          } }))),
      ...(isOpen ? g.rows.map((r) => h("tr", { class: "hours-sub" },
        h("td", { title: r.title }, h("b", {}, r.identifier || r.folder), r.title), h("td", { class: "hours-from" }, source(r)),
        h("td", { class: "num" }, formatHours(r.hours)))) : [])];
    };
    /** Draws the table again; the focus goes to ``what`` in the row of ``client`` (WebKit does not focus a clicked button). */
    const draw = (client?: string, what = "input") => {
      const missing = missingClients(ctx.clients, fields);
      tableWrap.replaceChildren(h("table", { class: "stats hours" },
        h("thead", {}, h("tr", {}, h("th", {}, "Client"), h("th", {}, "The estimate comes from"), h("th", { class: "num" }, "Hours"))),
        h("tbody", {}, ...groups.flatMap(row),
          h("tr", { class: "total" }, h("td", {}, "Total"),
            h("td", {}, missing.length ? h("select", { class: "hours-add", "aria-label": "Add a client with no trace that day",
              onchange: (e: Event) => { const c = (e.target as HTMLSelectElement).value; addGroup(groups, fields, c, 0.5); draw(c); } },
              h("option", { value: "" }, "Add a client…"), ...missing.map((c) => h("option", {}, c))) : ""),
            h("td", { class: "num" }, total)))));
      tally();
      const at = client ? [...tableWrap.querySelectorAll<HTMLElement>(".hours-row")].find((tr) => tr.dataset.client === client) : tableWrap;
      (at?.querySelector<HTMLElement>(what) ?? tableWrap.querySelector<HTMLElement>("select") ?? save).focus();
    };
    save.disabled = false;
    draw();
  };

  let closeModal = () => {};
  const life = createStepLifecycle(
    () => api.hoursDay(day),
    (payload) => api.setHoursDay(day, payload),
    {
      onFill: fill,
      onSaving: (saving) => { save.disabled = saving; },
      onSaved: () => { onSaved?.(); if (!wrap) ctx.toast("Hours saved."); },
      onFail: ctx.fail,
      onClose: () => { closeModal(); wrap?.(); },
    },
  );
  save.onclick = () => void life.submit(savePayload(fields, estimated));
  body.onkeydown = (e) => {
    if (e.key === "Enter" && e.target instanceof HTMLInputElement && !save.disabled) {
      e.preventDefault();
      void life.submit(savePayload(fields, estimated));
    }
  };
  const heading = wrap || day === localToday()
    ? "How did you spend today?"
    : `How did you spend ${new Date(`${day}T12:00:00`).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })}?`;
  closeModal = modal(heading, body, [
    h("span", { class: "muted small" }, wrap ? "A day you skip keeps the estimate." : "A client you set to 0 leaves the day."),
    h("span", { class: "spacer" }), ...(wrap ? [h("button", { class: "ghost", onclick: () => life.close() }, "Skip")] : []), save],
    "hours-dialog", () => life.close());
  life.start();
}
