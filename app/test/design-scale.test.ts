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

test("each padding, margin and gap up to 22px is a step of DESIGN.md", () => {
  // two 1px values are borders: the lines of the month grid, and the page tabs over their line
  const spaced = css.replace(/(\.cm-grid \{[^}]*?)gap: 1px/, "$1").replace(/(\.page-tabs button \{[^}]*?)margin-bottom: -1px/, "$1");
  const values = [...all(spaced, /(?<![\w-])(?:padding|margin|gap|row-gap|column-gap)(?:-[a-z]+)*:([^;}]+)/g)].join(" ");
  const used = new Set([...all(values, /(?<![\w.])([\d.]+px)/g)].filter((v) => parseFloat(v) <= 22));
  assert.deepEqual(off(used, all(design.slice(design.indexOf("\nspacing:"), design.indexOf("\ncomponents:")), /"([\d.]+px)"/g)), []);
});

test("the weights are 400, 600 and 700, and 650 on the brand name", () => {
  assert.deepEqual([...all(css.replace(/\.brand \{[^}]+\}/, ""), /font-weight: *(\d+)/g)].sort(), ["400", "600", "700"]);
});
