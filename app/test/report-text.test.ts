import assert from "node:assert/strict";
import { test } from "node:test";
import { lastError, redact } from "../src/report-text.ts";

test("redact takes out names, keys, addresses and the home folder", () => {
  assert.equal(redact("Linear: OK, as Jordan Lee. Jordan's key lin_api_AbC123 for jordan@example.co.uk", ["Jordan Lee", "Jordan"]),
    "Linear: OK, as [name]. [name]'s key [key] for [email]");
  assert.equal(redact("Settings folder: /Users/jlee/Library/Application Support/TodoHub", []), "Settings folder: ~/Library/Application Support/TodoHub");
  assert.equal(redact("globex: no channel #globex-data, and Initech & Co (US) too. Globexia stays.", ["Globex", "Initech & Co (US)"]),
    "[name]: no channel #[name]-data, and [name] too. Globexia stays.");
  assert.equal(redact("slack: failed\nGlobex", ["Globex"]), "slack: failed\n[name]");
});

test("lastError prefers the end of a traceback", () => {
  const log = "INFO:     Started\nERROR:    Traceback (most recent call last):\n  File \"db.py\", line 1\n    raise Error\nsqlite3.OperationalError: disk I/O error\n\nERROR:    Application startup failed. Exiting.\n";
  assert.equal(lastError(log), "sqlite3.OperationalError: disk I/O error");
  assert.equal(lastError("INFO: up\nERROR:    [Errno 48] address already in use\nINFO: down"), "ERROR:    [Errno 48] address already in use");
  assert.equal(lastError("INFO: up"), undefined);
});
