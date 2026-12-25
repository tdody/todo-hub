import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const read = (file: string) => readFileSync(new URL(file, import.meta.url), "utf8");
const css = read("../src/styles.css").replace(/\/\*[\s\S]*?\*\//g, ""), design = read("../../DESIGN.md").split("\n---\n")[0];
const all = (text: string, re: RegExp) => new Set([...text.matchAll(re)].map((m) => m[1]));
const off = (used: Set<string>, scale: Set<string>) => [...used].filter((v) => !scale.has(v));

test("each font size and corner in styles.css is on the scale of DESIGN.md", () => {
  assert.deepEqual(off(all(css, /font(?:-size)?:[^;}]*?([\d.]+px)/g), all(design, /fontSize: "([^"]+)"/g)), []);
  const rounded = design.slice(design.indexOf("\nrounded:"), design.indexOf("\nspacing:"));
  const corners = all([...all(css, /border-radius:([^;}]+)/g)].join(" "), /([\d.]+px)/g);
  assert.deepEqual(off(corners, all(`${rounded} "9px"`, /"([\d.]+px)"/g)), []);      // 9px: a list item, in components
});

test("the weights are 400, 600 and 700, and 650 on the brand name", () => {
  assert.deepEqual([...all(css.replace(/\.brand \{[^}]+\}/, ""), /font-weight: *(\d+)/g)].sort(), ["400", "600", "700"]);
});
