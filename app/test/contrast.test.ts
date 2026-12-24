import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (file: string) => readFileSync(new URL(`../src/${file}`, import.meta.url), "utf8");

/** WCAG contrast of two #rrggbb colors, from 1 to 21. */
function contrast(a: string, b: string): number {
  const light = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const [dark, bright] = [light(a), light(b)].sort((x, y) => x - y);
  return (bright + 0.05) / (dark + 0.05);
}

test("--good text reaches 4.5:1 on surface and surface-2 in every theme", () => {
  const css = read("styles.css");
  const token = (name: string) => [...css.matchAll(new RegExp(`--${name}: (#[0-9a-f]{6});`, "g"))].map((m) => m[1]);
  const [good, surface, surface2] = [token("good"), token("surface"), token("surface-2")];
  // styles.css sets each token for light, for a dark Mac, then for the Dark theme.
  const themes = ["Light", "dark Mac", "Dark"].map((name, i) => [name, good[i], surface[i], surface2[i]]);
  // Each Daylight phase has its own surfaces on the light or dark base.
  const phases = [...read("daylight.ts").matchAll(/(\w+): \{ bg: .*? surface: "(#\w{6})", "surface-2": "(#\w{6})"/g)]
    .map(([, name, s, s2]) => [name, good[name === "night" ? 2 : 0], s, s2]);
  assert.equal(phases.length, 5);
  for (const [name, ink, ...surfaces] of [...themes, ...phases]) {
    for (const s of surfaces) assert.ok(contrast(ink, s) >= 4.5, `${name}: ${ink} on ${s} is ${contrast(ink, s).toFixed(2)}:1`);
  }
});
