// Mission wrap-up: at the end of a quarter, a text to edit and copy. The agent drafts the deliverables on a click; the other
// questions stay empty for you. Your edits stay in this browser until a newer draft arrives.
import { api, ApiError } from "./api";
import type { MissionWrapup } from "./api";
import { copyText, h, loadPref, modal, savePref } from "./dom";
import { clock } from "./locale";
import { missionText, withLinks } from "./mission-text";

const PREF = "todohub.mission-wrapup";
const COST = "under 1 min, $0.05 to $0.10";      // 120 closed issues took 16 seconds and $0.05

export function showMissionWrapup(w: MissionWrapup, agent: string, toast: (message: string) => void) {
  const d = w.draft, drafted = d ? missionText(d) : "";
  let saved: { base?: string; text?: string } = {};
  try { saved = JSON.parse(loadPref(PREF) ?? "{}"); } catch { /* start fresh */ }
  const area = h("textarea", { class: "ck-text", rows: 22, spellcheck: true, "aria-label": "Mission wrap-up",
    value: d && saved.base === d.made_at ? saved.text ?? drafted : drafted, oninput: () => keep() });
  const problem = h("div", { role: "alert" });
  // With edits, this button only puts the draft back, so a new draft cannot replace what you wrote.
  const run = h("button", { type: "button", class: d ? "link-btn" : "primary",
    onclick: () => { if (area.value !== drafted) { area.value = drafted; keep(); } else void draft(); } });
  const label = () => { run.textContent = area.value !== drafted ? `Back to ${agent}'s draft` : `${d ? "Draft again" : "Draft it"} · ${COST}`; };
  const keep = () => { savePref(PREF, JSON.stringify({ base: d?.made_at, text: area.value })); label(); };
  const draft = async () => {
    run.disabled = area.readOnly = true;
    run.textContent = `${agent} is on it…`;
    problem.replaceChildren();
    try {
      w.draft = await api.draftMissionWrapup();
    } catch (e) {
      problem.replaceChildren(h("div", { class: "banner error" }, e instanceof ApiError ? e.message : String(e)));
      run.disabled = area.readOnly = false;
      label();
      return;
    }
    if (!run.isConnected) { toast("The draft of your mission wrap-up is ready."); return; }
    close();
    showMissionWrapup(w, agent, toast);
  };
  const copy = h("button", { type: "button", class: "primary", onclick: async () => {
    if (await copyText(withLinks(area.value.trim(), d!.links))) { api.count("copy_mission_wrapup"); toast("Mission wrap-up copied."); close(); }
  } }, "Copy");
  label();
  const close = modal("Mission wrap-up", h("div", { class: "checkin" },
    h("p", { class: "muted small" }, d
      ? `Your deliverables in ${w.quarter}, drafted by ${agent} (${clock(d.made_at, true)}). The other answers are yours to write. Copy makes each issue ID a link.`
      : `${agent} lists what you delivered in ${w.quarter} for each mission, from your weekly check-ins and the issues you closed. `
        + "The other questions stay empty, because only you can answer them. Nothing is sent."),
    d ? area : "", problem), d ? [run, h("span", { class: "spacer" }), copy] : [run], d ? "wide" : "");
}
