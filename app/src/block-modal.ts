// Multi-task calendar blocking modal: previews free slots for unblocked Today tasks, lets the user
// adjust times/durations or uncheck and re-pack, and creates focus events only on explicit confirm.
import { api, ApiError } from "./api";
import type { AgendaEvent, Today, TodayItem, WorkdaySettings } from "./api";
import { h, modal } from "./dom";
import { clock } from "./locale";
import {
  BLOCK_DURATIONS,
  blocksFromToday,
  formatDuration,
  freeMinutesToday,
  parseHM,
  planBlocks,
  slotConflict,
} from "./workday";
import type { BlockTaskInput, BusySpan, PlannedBlock } from "./workday";

export interface MultiBlockOpts {
  tasks: BlockTaskInput[];
  agenda: AgendaEvent[] | null;
  workday: WorkdaySettings;
  today: TodayItem[];
  day: string;
  block: (issueId: string, start: string, minutes: number) => Promise<Today>;
  onTodayUpdated: (items: TodayItem[]) => void;
  toast: (message: string, err?: boolean) => void;
}

type RowState = PlannedBlock & {
  manual: boolean;
  excluded: boolean;
  status: "idle" | "busy" | "done" | "error";
  error?: string;
};

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

/** Open the "Block free slots" dialog. Nothing is written to Google Calendar until the user clicks Block. */
export function openMultiBlockModal(opts: MultiBlockOpts): void {
  const { tasks, agenda, workday, day } = opts;
  let currentToday = opts.today;

  const existingBlocks = () => blocksFromToday(currentToday, day);
  const buildRows = (durations?: Map<string, number>, excluded = new Set<string>()): RowState[] => {
    const activeTasks = tasks
      .filter((t) => !excluded.has(t.id))
      .map((t) => ({ ...t, minutes: durations?.get(t.id) ?? t.minutes }));
    const packed = new Map(planBlocks(activeTasks, agenda, workday, new Date(), existingBlocks()).map((p) => [p.id, p]));
    return tasks.map((t) => {
      const p = packed.get(t.id);
      if (p) return { ...p, manual: false, excluded: false, status: "idle" };
      const mins = durations?.get(t.id) ?? (t.minutes ?? 60);
      return {
        id: t.id, identifier: t.identifier, title: t.title, start: "", minutes: mins,
        fits: false, checked: false, manual: false, excluded: true, status: "idle",
      };
    });
  };

  let rows: RowState[] = buildRows();
  let running = false;
  let cancelled = false;

  const listEl = h("div", { class: "mb-list" });
  const introEl = h("p", { class: "muted small", role: "status", "aria-live": "polite" });
  const liveEl = h("div", { class: "vh", role: "status", "aria-live": "polite" });
  const goBtn = h("button", { type: "button", class: "primary" }) as HTMLButtonElement;
  const repackBtn = h("button", { type: "button", class: "link-btn small" }, "Re-pack slots") as HTMLButtonElement;
  const cancelBtn = h("button", { type: "button", class: "ghost" }, "Cancel") as HTMLButtonElement;

  const rowConflict = (row: RowState): string | null => {
    if (!row.checked || row.status === "done") return null;
    const otherChecked: BusySpan[] = rows
      .filter((r) => r !== row && r.checked && r.start && /^\d{2}:\d{2}$/.test(r.start))
      .map((r) => {
        const from = parseHM(r.start);
        return { from, to: from + r.minutes, title: r.identifier };
      });
    return slotConflict(row.start, row.minutes, agenda, workday, [...existingBlocks(), ...otherChecked]);
  };

  const rowStatus = (row: RowState): { text: string; cls: string } => {
    if (row.status === "busy") return { text: "Blocking…", cls: "mb-status" };
    if (row.status === "done") return { text: `Blocked ${clock(row.start)} (${formatDuration(row.minutes)})`, cls: "mb-status ok" };
    if (row.status === "error") return { text: row.error ?? "Couldn't block", cls: "mb-status bad" };
    if (row.excluded) return { text: "Skipped — check to include", cls: "mb-status" };
    const conflict = rowConflict(row);
    if (conflict) return { text: conflict, cls: "mb-status warn" };
    if (!row.fits && !row.manual) return { text: "No free slot left today — pick a time or shorten another task", cls: "mb-status warn" };
    return { text: "", cls: "mb-status" };
  };

  const updateSummary = () => {
    const selected = rows.filter((r) => r.checked && r.status !== "done" && /^\d{2}:\d{2}$/.test(r.start));
    const fitN = rows.filter((r) => r.fits && !r.excluded).length;
    const free = freeMinutesToday(agenda, workday, new Date(), existingBlocks());
    introEl.textContent = agenda === null
      ? "Today's calendar hasn't been read yet, so slots follow your working hours, lunch, and existing blocks. Each checked task creates one focus event on your primary Google Calendar."
      : `${fitN} of ${rows.length} ${rows.length === 1 ? "task fits" : "tasks fit"} in ${free ? formatDuration(free) : "today's"} free time. Each checked task creates one focus event on your primary Google Calendar.`;
    goBtn.textContent = running ? "Blocking…" : selected.length ? `Block ${plural(selected.length, "task")}` : "Block tasks";
    goBtn.disabled = running || selected.length === 0;
    repackBtn.disabled = running || rows.some((r) => r.status === "done");
    cancelBtn.textContent = running ? "Stop" : rows.some((r) => r.status === "done" || r.status === "error") ? "Close" : "Cancel";
    cancelBtn.disabled = false;
  };

  const statusEls = new Map<string, HTMLElement>();
  const syncRowStatuses = () => {
    for (const row of rows) {
      const el = statusEls.get(row.id);
      if (!el) continue;
      const { text, cls } = rowStatus(row);
      el.textContent = text;
      el.className = cls;
      el.hidden = !text;
    }
  };

  const renderRows = () => {
    statusEls.clear();
    listEl.replaceChildren(...rows.map((row) => {
      const done = row.status === "done";
      const statusEl = h("div", { class: "mb-status" });
      statusEls.set(row.id, statusEl);
      const check = h("input", {
        type: "checkbox", class: "set-check", checked: row.checked, disabled: running || done,
        "aria-label": `Block ${row.identifier}`,
        onchange: () => {
          row.checked = check.checked;
          row.excluded = !check.checked;
          syncRowStatuses();
          updateSummary();
        },
      }) as HTMLInputElement;
      const time = h("input", {
        type: "time", class: "date mb-time", value: row.start, disabled: running || done,
        "aria-label": `Start time for ${row.identifier}`,
        oninput: () => {
          row.start = time.value;
          row.manual = true;
          if (row.start && !row.checked) {
            row.checked = true;
            row.excluded = false;
            check.checked = true;
          }
          syncRowStatuses();
          updateSummary();
        },
      }) as HTMLInputElement;
      const durations = [...new Set([...BLOCK_DURATIONS, row.minutes])].sort((a, c) => a - c);
      const len = h("select", {
        class: "mb-len", disabled: running || done, "aria-label": `Duration for ${row.identifier}`,
        onchange: () => {
          row.minutes = Number(len.value);
          syncRowStatuses();
          updateSummary();
        },
      }, ...durations.map((m) => h("option", { value: String(m), selected: m === row.minutes }, formatDuration(m)))) as HTMLSelectElement;
      return h("div", { class: `mb-row${done ? " done" : row.status === "error" ? " err" : ""}` },
        check,
        h("div", { class: "mb-main" },
          h("div", { class: "mb-title", title: `${row.identifier} ${row.title}` }, h("span", { class: "ident" }, row.identifier), row.title),
          statusEl),
        time,
        len);
    }));
    syncRowStatuses();
    updateSummary();
  };

  repackBtn.onclick = () => {
    const durations = new Map(rows.map((r) => [r.id, r.minutes]));
    const excluded = new Set(rows.filter((r) => r.excluded).map((r) => r.id));
    const prevStarts = new Map(rows.map((r) => [r.id, r.start]));
    rows = buildRows(durations, excluded).map((r) => (r.excluded && prevStarts.get(r.id) ? { ...r, start: prevStarts.get(r.id)! } : r));
    renderRows();
  };

  // Populate rows BEFORE mounting modal() so initial focus lands on the first task checkbox, not Re-pack slots.
  renderRows();
  const close = modal("Block free slots", h("div", {}, introEl, liveEl, listEl),
    [repackBtn, h("span", { class: "spacer" }), cancelBtn, goBtn], "wide", () => { cancelled = true; });
  cancelBtn.onclick = () => {
    if (running) {
      cancelled = true;
      liveEl.textContent = "Stopping after current block…";
      cancelBtn.disabled = true;
    } else {
      close();
    }
  };

  goBtn.onclick = async () => {
    if (running) return;
    running = true;
    cancelled = false;
    renderRows();
    cancelBtn.focus();   // keep keyboard focus inside the dialog while row inputs and Block are disabled
    let blockedCount = 0;
    let failedCount = 0;
    for (const row of rows) {
      if (cancelled) break;
      if (!row.checked || row.status === "done" || !/^\d{2}:\d{2}$/.test(row.start)) continue;
      row.status = "busy";
      row.error = undefined;
      liveEl.textContent = `Blocking ${row.identifier}…`;
      renderRows();
      try {
        const res = await opts.block(row.id, row.start, row.minutes);
        currentToday = res.items;
        row.status = "done";
        blockedCount += 1;
        liveEl.textContent = `Blocked ${row.identifier} at ${clock(row.start)}`;
      } catch (e) {
        row.status = "error";
        row.error = e instanceof ApiError ? e.message : String(e);
        failedCount += 1;
        liveEl.textContent = `Couldn't block ${row.identifier}: ${row.error}`;
      }
      if (!cancelled) renderRows();
    }
    running = false;
    if (blockedCount) api.count("block_free_slots");
    if (cancelled) {
      close();
      opts.onTodayUpdated(currentToday);
      if (blockedCount) opts.toast(`Blocked ${plural(blockedCount, "task")} before stopping`);
      return;
    }
    if (failedCount === 0) {
      close();
      opts.onTodayUpdated(currentToday);
      opts.toast(`Blocked ${plural(blockedCount, "task")} on your calendar`);
      // If all tasks were blocked, .td-fitbar-btn disappeared; restore focus to the active Today row.
      if (!document.activeElement || document.activeElement === document.body) {
        document.querySelector<HTMLElement>(".td-row.sel")?.focus();
      }
    } else {
      opts.onTodayUpdated(currentToday);
      renderRows();
      cancelBtn.focus();
      opts.toast(blockedCount ? `Blocked ${blockedCount}, ${failedCount} failed` : "Couldn't block the selected tasks", true);
    }
  };
}
