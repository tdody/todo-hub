import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "vite";

test("the file input is in the document while you pick a file, because WebKit can discard it otherwise", async () => {
  const page: unknown[] = [];
  let inPage: boolean | null = null;
  const input = Object.assign(new EventTarget(), {
    files: [], type: "", accept: "", hidden: false,
    click: () => { inPage = page.includes(input); },
    remove: () => { page.splice(page.indexOf(input), 1); },
  });
  Object.assign(globalThis, { document: { createElement: () => input, body: { append: (el: unknown) => page.push(el) } } });
  const vite = await createServer({ configFile: false, logLevel: "silent", server: { middlewareMode: true, ws: false }, appType: "custom" });
  try {
    const { importPreset } = await vite.ssrLoadModule("/src/preset.ts") as typeof import("../src/preset");
    importPreset(() => undefined);
    assert.equal(inPage, true);
    input.dispatchEvent(new Event("cancel"));
    assert.deepEqual(page, []);
  } finally { await vite.close(); }
});
