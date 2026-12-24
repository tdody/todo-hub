import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { clock, hourLabel, num, setLocale, usd } from "../src/locale.ts";

afterEach(() => setLocale(null));

const at = new Date(2026, 11, 24, 16, 5);
const shown = () => [clock(at), clock("08:30"), clock(at.toISOString(), true), hourLabel(8), hourLabel(16), num(12345.6), usd(1234.5)]
  .map((s) => s.replace(/\s/g, " "));      // Intl puts a narrow space before PM

test("a 12-hour Mac shows AM or PM", () => {
  setLocale("en-US-u-hc-h12");
  assert.deepEqual(shown(), ["4:05 PM", "8:30 AM", "Thu 4:05 PM", "8am", "4pm", "12,345.6", "$1,234.50"]);
  assert.equal(hourLabel(0), "12am");
});

test("a US Mac with 24-hour time on", () => {
  setLocale("en-US-u-hc-h23");
  assert.deepEqual(shown(), ["16:05", "08:30", "Thu 16:05", "08:00", "16:00", "12,345.6", "$1,234.50"]);
});

test("a Mac in English with the region Germany", () => {
  setLocale("en-DE-u-hc-h23");
  assert.deepEqual(shown(), ["16:05", "8:30", "Thu 16:05", "8:00", "16:00", "12.345,6", "$1.234,50"]);
});
