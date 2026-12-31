// The team preset: one file with the settings that a team shares. Each dialog shows the values: Export those in the file,
// Import those that change.
import { revealItemInDir } from "@tauri-apps/plugin-opener";
import { api, ApiError } from "./api";
import type { PresetValue } from "./api";
import { CATEGORY_NAME } from "./avatars";
import type { Category } from "./avatars";
import { h, modal } from "./dom";
import { hourLabel } from "./locale";

function valueText(v: PresetValue["new"]): string {
  if (typeof v === "string") return v || "not set";
  if (Array.isArray(v)) return v.join(", ") || "none";
  if (typeof v.every === "number") {
    return `${v.days === "weekdays" ? "Weekdays" : "Every day"}, ${v.every === 1 ? "each hour" : `every ${v.every} hours`} from ${hourLabel(Number(v.start))} to ${hourLabel(Number(v.end))}`;
  }
  return Object.entries(v).map(([label, type]) => `${label}: ${CATEGORY_NAME[type as Category]}`).join("\n") || "none";
}

function valueRow(v: PresetValue): HTMLElement {
  const old = v.old === undefined ? "" : valueText(v.old);
  return h("div", { class: "preset-row" }, h("b", {}, v.name), h("div", { class: "preset-value" }, valueText(v.new)),
    !old ? "" : old.length > 80 || old.includes("\n")
      ? h("details", {}, h("summary", { class: "muted" }, "Yours now"), h("div", { class: "preset-value muted" }, old))
      : h("div", { class: "muted" }, `Yours now: ${old}`));
}

const button = (label: string, cls: string, onclick: () => void) => h("button", { type: "button", class: cls, onclick }, label);

export async function exportPreset() {
  const { path, values } = await api.exportPreset();
  api.count("export_preset");
  const where = h("p", { class: "muted" });
  modal("Team preset", h("div", { class: "preset", tabIndex: 0, role: "group", "aria-label": "What the file has" },
    h("p", {}, "The file is ready. Read it before you share it: a prompt can have names in it."), where, ...values.map(valueRow)),
  [button("Show in Finder", "primary", () => void revealItemInDir(path).catch(() => { where.textContent = `The file is at ${path}`; }))]);
}

/** Pick a file, show what it changes, and import it. ``imported`` gets the text for the banner beside Undo. */
export function importPreset(imported: (done: string) => void) {
  const pick = h("input", { type: "file", accept: ".json,application/json", hidden: true, oncancel: () => pick.remove(), onchange: async () => {
    const file = pick.files?.[0];
    pick.remove();
    if (file) await showImport(file, imported);
  } });
  document.body.append(pick);      // WebKit can discard an input outside the document while its picker is open
  pick.click();
}

async function showImport(file: File, imported: (done: string) => void) {
  const refuse = (why: string) => {
    const close = modal("Import a preset", h("p", { class: "preset" }, why), [button("Close", "primary", () => close())]);
  };
  let preset: unknown;
  try {
    preset = JSON.parse(await file.text());
  } catch {
    return refuse("This file is not a TodoHub team preset.");
  }
  const send = (apply: boolean) => api.importPreset(preset, apply).catch((e) => { refuse(e instanceof ApiError ? e.message : String(e)); return null; });
  const found = await send(false);
  if (!found) return;
  const n = found.changes.length;
  const same = found.same ? `${found.same} ${found.same === 1 ? "setting is" : "settings are"} the same as yours. ` : "";
  const run = button(`Import ${n} ${n === 1 ? "setting" : "settings"}`, "primary", async () => {
    run.disabled = true;
    const saved = await send(true);
    close();
    if (!saved) return;
    api.count("import_preset");
    imported(`Preset imported: ${n} ${n === 1 ? "setting" : "settings"}.`);
  });
  const close = modal("Import a preset", h("div", { class: "preset", tabIndex: 0, role: "group", "aria-label": "What the preset changes" },
    h("p", {}, n ? "Import a preset only from a person you trust: its prompts tell the agent what to read and what to do." : "This preset changes nothing here."),
    same ? h("p", { class: "muted" }, same) : "", ...found.notes.map((x) => h("p", { class: "muted" }, x)), ...found.changes.map(valueRow)),
  n ? [button("Cancel", "ghost", () => close()), run] : [button("Close", "primary", () => close())]);
}
