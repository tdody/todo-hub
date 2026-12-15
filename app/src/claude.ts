// Claude Code from the app: every sweep runs it, and TodoHub doesn't bundle it. This shows whether it is installed,
// new enough and signed in to claude.ai, with the one button that fixes it (install, update, sign in), and the
// claude.ai connectors it loads. The backend runs each step (claude_setup.py). Each state also shows the matching
// Terminal command, from the same backend check, for people who prefer Terminal.
import { api, ApiError } from "./api";
import type { ClaudeConnector, ClaudeStatus } from "./api";
import { copyText, h, link } from "./dom";

export const CONNECTORS_URL = "https://claude.ai/settings/connectors";

let status: ClaudeStatus | null = null;
let loadError = "";
let busy = false;                    // a click waiting on the backend
let confirmSwitch = false;           // Switch account asked once: the second click signs out
let code = "";                       // the sign-in code as typed
let found: ClaudeConnector[] | null = null;
let foundFor: string | null = null;  // the account that the connector list was read for
let foundError = "";
let finding = false;
let poll: number | undefined;
let redraw: () => void = () => undefined;

/** Read Claude Code's state. While a step runs, read it again 1.5 s after each answer, until the step ends. */
export async function loadClaude(onChange?: () => void): Promise<void> {
  if (onChange) redraw = onChange;
  window.clearTimeout(poll);
  poll = undefined;
  try {
    status = await api.claude();
    loadError = "";
  } catch (e) {
    loadError = e instanceof ApiError ? e.message : String(e);
  }
  if (status?.job?.running) poll = window.setTimeout(() => void loadClaude(), 1500);
  redraw();
}

/** Claude Code is installed, new enough and signed in to claude.ai. True until the first answer. */
export function claudeReady(): boolean {
  return !loadError && (!status || status.state === "ready");
}

async function act(call: () => Promise<ClaudeStatus>, fail: (e: unknown) => void) {
  busy = true;
  confirmSwitch = false;
  redraw();
  try {
    status = await call();
  } catch (e) {
    fail(e);
  } finally {
    busy = false;
  }
  await loadClaude();
}

async function findConnectors() {
  finding = true;
  foundError = "";
  redraw();
  try {
    found = await api.claudeConnectors();
    foundFor = status?.email ?? null;
  } catch (e) {
    foundError = e instanceof ApiError ? e.message : String(e);
  } finally {
    finding = false;
    redraw();
  }
}

const HEADLINE: Record<ClaudeStatus["state"], string> = {
  missing: "Claude Code isn't installed",
  broken: "Claude Code didn't answer",
  old: "Claude Code is too old for TodoHub",
  signed_out: "Claude Code isn't signed in",
  not_claude_ai: "Claude Code isn't signed in to claude.ai",
  ready: "Claude Code is ready",
};

const WHY: Partial<Record<ClaudeStatus["state"], string>> = {
  missing: "Install it here with Anthropic's own installer. It installs for you only, so your Mac won't ask for an admin password.",
  old: "Your version is missing a safety setting that sweeps need. Update it here.",
  signed_out: "Sign in with the claude.ai account that has your connectors (Slack, Gmail and the rest). Your browser opens.",
};

const BANNER: Record<ClaudeStatus["state"], string> = {
  missing: "Claude Code isn't installed, so sweeps can't run.",
  broken: "Claude Code didn't answer, so sweeps may not run.",
  old: "Claude Code is too old, so sweeps can't run.",
  signed_out: "Claude Code isn't signed in, so sweeps can't run.",
  not_claude_ai: "Claude Code isn't signed in to claude.ai, so sweeps can't read Slack, Gmail or your other connectors.",
  ready: "",
};

const DOING: Record<string, string> = { install: "Installing Claude Code", update: "Updating Claude Code", "sign-in": "Signing in" };

/** The banner over every page but Settings, while Claude Code isn't ready. */
export function claudeBanner(openSettings: () => void): HTMLElement | "" {
  if (claudeReady()) return "";
  return h("div", { class: "banner warn cc-banner" },
    h("span", {}, loadError ? "TodoHub couldn't check Claude Code." : BANNER[status!.state]),
    h("button", { type: "button", class: "link-btn", onclick: openSettings }, "Set it up"));
}

/** "Prefer Terminal? Run <command> Copy", for each step a card offers. */
export function terminalLine(command: string | null | undefined): HTMLElement | "" {
  if (!command) return "";
  return h("div", { class: "set-sub cc-term" }, "Prefer Terminal? Run ", h("code", {}, command), " ",
    h("button", { type: "button", class: "link-btn", onclick: () => void copyText(command) }, "Copy"));
}

function jobView(s: ClaudeStatus, fail: (e: unknown) => void): Node | "" {
  const job = s.job;
  if (!job) return "";
  const signIn = job.kind === "sign-in";
  const lines = job.output.slice(-6).join("\n");
  const out = lines ? h("pre", { class: "cc-out" }, lines) : "";
  if (job.running) {
    return h("div", { class: "cc-job" },
      h("div", { class: "set-sub" }, signIn ? "Finish signing in in the browser window that opened." : `${DOING[job.kind]}…`,
        " ", h("button", { type: "button", class: "link-btn", onclick: () => void act(api.claudeCancel, fail) }, "Cancel")),
      signIn && job.url ? h("div", { class: "set-sub" }, "Browser didn't open? ", link("Open the sign-in page ↗", job.url, "link-btn")) : "",
      signIn ? h("form", { class: "set-row-inline cc-code",
        onsubmit: (e: Event) => { e.preventDefault(); const c = code; code = ""; void act(() => api.claudeCode(c), fail); } },
        h("input", { type: "text", class: "set-input", placeholder: "If the page shows a code, paste it here",
          value: code, "aria-label": "Sign-in code", oninput: (e: Event) => { code = (e.target as HTMLInputElement).value; } }),
        h("button", { type: "submit", class: "ghost small-btn", disabled: busy }, "Send code")) : "",
      signIn ? h("div", { class: "set-sub" }, "No code? Finish in the browser, and this card updates by itself.") : "",
      !signIn ? out : "");
  }
  if (job.cancelled) return h("div", { class: "cc-job set-sub" }, `Cancelled the ${job.kind}.`);
  if (job.exit !== 0) {
    return h("div", { class: "cc-job" },
      h("div", { class: "set-sub bad" }, `The ${job.kind} didn't work. The last lines it printed:`), out);
  }
  // It ended well, but the state it was meant to fix is still there: say so, with what it printed.
  if (job.state_before && job.state_before === s.state && s.state !== "ready") {
    return h("div", { class: "cc-job" },
      h("div", { class: "set-sub bad" }, `The ${job.kind} finished, but TodoHub still sees the same problem.`), out);
  }
  return "";
}

/** Settings → Claude Code. */
export function claudeCard(fail: (e: unknown) => void): (Node | string)[] {
  if (!status) return [h("p", { class: "set-sub" }, loadError ? `Couldn't check Claude Code: ${loadError}` : "Checking…")];
  const s = status;
  const running = !!s.job?.running;
  const button = (label: string, call: () => Promise<ClaudeStatus>, cls = "primary") =>
    h("button", { type: "button", class: `${cls} small-btn`, disabled: busy || running, onclick: () => {
      found = null;              // a new account loads other connectors
      void act(call, fail);
    } }, label);
  const switchBtn = confirmSwitch
    ? h("span", { class: "cc-confirm set-sub" }, "Sweeps stop until you finish signing in again. ",
        button("Sign out and switch", () => api.claudeLogin(true), "ghost"), " ",
        h("button", { type: "button", class: "link-btn", onclick: () => { confirmSwitch = false; redraw(); } }, "Keep this account"))
    : h("button", { type: "button", class: "ghost small-btn", disabled: busy || running,
        onclick: () => { confirmSwitch = true; redraw(); } }, "Switch account");
  const action = s.state === "missing" ? button("Install Claude Code", api.claudeInstall)
    : s.state === "old" ? button("Update Claude Code", api.claudeInstall)
    : s.state === "broken" ? button("Update Claude Code", api.claudeInstall)
    : s.state === "signed_out" ? button("Sign in", () => api.claudeLogin(false))
    : s.state === "not_claude_ai" && !s.fixed_by_env ? button("Switch account", () => api.claudeLogin(true)) : "";
  const who = s.email ? `${s.email}${s.org ? ` · ${s.org}` : ""}` : "";
  const list = found && foundFor === (s.email ?? null) ? found : null;
  const out: (Node | string)[] = [
    h("div", { class: `cc-state cc-${s.state}` },
      h("div", { class: "set-src-name" }, HEADLINE[s.state], s.version ? h("small", {}, `v${s.version}`) : ""),
      h("div", { class: s.state === "ready" ? "set-sub" : "set-sub bad" },
        s.state === "ready" ? `Signed in as ${who || "your claude.ai account"}.` : [WHY[s.state], s.detail].filter(Boolean).join(" "))),
    loadError ? h("p", { class: "set-sub bad" }, `Couldn't check again: ${loadError}`) : "",
    jobView(s, fail),
    h("div", { class: "set-btns" }, action,
      s.state === "ready" ? switchBtn : "",
      s.state === "ready" ? h("button", { type: "button", class: "ghost small-btn", disabled: finding || running,
        onclick: () => void findConnectors() }, finding ? "Checking…" : list ? "Check connectors again" : "Show connectors") : "",
      h("button", { type: "button", class: "link-btn", disabled: busy || running, onclick: () => void loadClaude() }, "Check again")),
    running ? "" : terminalLine(s.terminal),
  ];
  if (s.state === "ready" && (list || foundError)) {
    const note = (c: ClaudeConnector) => c.denied ? "blocked for sweeps in config.toml"
      : c.status === "needs-auth" ? "reconnect it in claude.ai" : c.status === "failed" ? "couldn't connect"
      : c.status === "pending" ? "still connecting" : "";
    out.push(foundError ? h("p", { class: "set-sub bad" }, `Couldn't list the connectors: ${foundError}`)
      : h("div", { class: "cc-connectors" },
        h("div", { class: "set-sub" }, list!.length
          ? "The claude.ai connectors Claude Code loads for a sweep:"
          : "Claude Code loads no claude.ai connectors. Connect them in claude.ai, with the account above."),
        h("ul", {}, ...list!.map((c) => h("li", {}, h("b", {}, c.name),
          h("span", { class: "muted" }, ` · ${c.tools} ${c.tools === 1 ? "tool" : "tools"}${note(c) ? ` · ${note(c)}` : ""}`)))),
        h("div", { class: "set-sub" }, "One missing? ", link("Connect it in claude.ai ↗", CONNECTORS_URL, "link-btn"),
          " Then check again. Still missing? Claude Code may be signed in to another account: use Switch account.")));
  }
  return out;
}
