// Report a problem: a text that you read, edit and copy. Nothing is sent from here.
import { getVersion } from "@tauri-apps/api/app";
import { api, ApiError } from "./api";
import { copyText, h, modal } from "./dom";
import { backendLog } from "./desktop";
import { lastError, redact } from "./report-text";

/** ``problem``: what the page showed when the backend did not answer. */
export async function reportProblem(problem = "") {
  api.count("report_problem");
  const area = h("textarea", { class: "summary-text", rows: 18, "aria-label": "Report", value: "Reading…", readOnly: true });
  const copy = h("button", { type: "button", class: "primary", disabled: true, onclick: async () => {
    if (await copyText(area.value)) copy.textContent = "Copied";
    else { area.select(); copy.textContent = "Press ⌘C"; }
  } }, "Copy");
  modal("Report a problem", h("div", {},
    h("p", { class: "muted small" }, "Read it, edit it, copy it, and send it yourself. Nothing is sent from here. Names, keys and email addresses are taken out."), area), [copy], "wide");
  const parts = [`TodoHub ${await getVersion().catch(() => "(no version)")}`];
  let names: string[] = [];
  if (problem) parts.push(`The page showed: ${problem}`);
  try {
    const report = await api.problemReport();
    parts.push(report.text);
    names = report.names;
  } catch (e) {
    const log = lastError(await backendLog());
    parts.push(`No report from the backend: ${e instanceof ApiError ? e.message : String(e)}`, log ? `Last error in its log: ${log}` : "No error in its log.");
  }
  area.value = redact(parts.join("\n"), names);
  area.readOnly = false;
  copy.disabled = false;
}

export const reportButton = (problem = "") => h("button", { type: "button", class: "link-btn", "data-focus": "report-problem",
  onclick: () => void reportProblem(problem) }, "Report a problem");
