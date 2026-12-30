import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "vite";

test("a page that asks while the backend starts gets its data, not an error, and nothing is counted yet", async () => {
  const asked: string[] = [];
  let refused = 2;
  Object.assign(globalThis, {
    window: { __TAURI_INTERNALS__: { invoke: async () => ({ url: "http://backend", token: "x", error: null }) } },
    fetch: async (url: string) => {
      if (refused > 0) { refused--; throw new TypeError("Load failed"); }
      asked.push(new URL(url).pathname);
      return new Response(url.endsWith("/api/issues") ? '[{"id":"1"}]' : "{}");
    },
  });
  const vite = await createServer({ configFile: false, logLevel: "silent", server: { middlewareMode: true, ws: false }, appType: "custom" });
  try {
    const { api } = await vite.ssrLoadModule("/src/api.ts") as typeof import("../src/api");
    api.count("page_today");
    const [issues] = await Promise.all([api.issues(), api.brief()]);
    assert.deepEqual(issues, [{ id: "1" }]);
    assert.deepEqual(asked.sort(), ["/api/brief", "/api/health", "/api/issues"]);
  } finally { await vite.close(); }
});
