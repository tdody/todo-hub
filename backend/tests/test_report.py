import subprocess
from types import SimpleNamespace

import pytest
from conftest import FakeLinear
from keyring.errors import KeyringError

from todohub import claude_code, report
from todohub.config import load_settings
from todohub.db import DB


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr(claude_code, "find_claude", lambda settings: "/opt/bin/claude")
    monkeypatch.setattr(report.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="5.1.0 (Claude Code)\n", returncode=0))
    settings = load_settings()
    settings.dev_tools = False
    return settings, DB(settings.db_path)


def test_report_has_the_versions_the_check_and_each_source(ready):
    settings, db = ready
    for ok in (True, False, False):
        run = db.start_run("schedule", "2026-12-20T00:00:00+00:00")
        db.report_source_status(run, "slack", ok, "Read 4 messages about the launch" if ok else "Sign-in needed", 4)
        db.finish_run(run, "ok" if ok else "error", error=None if ok else "Slack did not answer")
    db.set_meta("viewer_name", "Jordan Lee")
    db.set_meta("client_labels", ["Globex"])
    got = report.problem_report(settings, db, FakeLinear)
    text = got["text"]
    assert text.startswith("macOS ") and "Claude Code 5.1.0 (Claude Code)" in text and "Linear: OK, as " in text
    assert "slack: failed, 2 times in a row since " in text and "Sign-in needed" in text
    assert "launch" not in text                                # what a sweep read stays out
    assert "gmail: not read yet" in text and "Last sweep: error, " in text and "Slack did not answer" in text
    assert got["names"] == ["Ada Lovelace", "Ada", "Globex"]     # as in the check, not the stored name


def test_report_works_when_linear_and_claude_code_do_not(ready, monkeypatch):
    settings, db = ready

    def locked():
        raise KeyringError("Keychain refused")

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("claude", 10)
    monkeypatch.setattr(report.subprocess, "run", slow)
    text = report.problem_report(settings, db, locked)["text"]
    assert "Linear: FAILED. Keychain refused" in text and "Claude Code: no version (TimeoutExpired)" in text and "No sweep yet." in text
    monkeypatch.setattr(claude_code, "find_claude", lambda settings: None)
    assert "Claude Code: not found\n" in report.problem_report(settings, db, locked)["text"]
