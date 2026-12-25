import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from todohub import cli, stats, usage
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB
from conftest import FakeLinear


@pytest.fixture
def db():
    return DB(load_settings().db_path)


def test_a_count_row_holds_only_a_day_an_event_and_a_number(db):
    client = TestClient(create_app(load_settings(), db, linear_factory=FakeLinear))
    for event in ("merge", "merge", "page_inbox"):
        assert client.post("/api/usage", json={"event": event}).status_code == 200
    today = datetime.now(stats.local_tz()).date().isoformat()
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM usage_counts ORDER BY event")]
    assert rows == [{"day": today, "event": "merge", "count": 2}, {"day": today, "event": "page_inbox", "count": 1}]


def test_the_route_refuses_an_event_that_is_not_listed(db):
    client = TestClient(create_app(load_settings(), db, linear_factory=FakeLinear))
    assert client.post("/api/usage", json={"event": "Send Sam the Q1 review deck"}).status_code == 422
    assert db.usage_counts("2000-01-01") == {}


def test_the_app_and_the_backend_list_the_same_events():
    source = (Path(__file__).parents[2] / "app" / "src" / "usage.ts").read_text()
    listed = re.findall(r'"(\w+)"', re.search(r"USAGE_EVENTS = \[(.*?)\] as const", source, re.S)[1])
    assert listed == list(usage.NAMES)
    assert len(set(listed)) == len(listed)


def test_usage_prints_every_event_for_the_days_asked(db, capsys):
    today = datetime.now(stats.local_tz()).date()
    for days_ago in (0, 0, 6, 7, 29, 30):
        db.count_usage((today - timedelta(days=days_ago)).isoformat(), "mark_done")

    def printed(*args):
        assert cli.main(["usage", *args]) == 0
        out = capsys.readouterr().out
        return out, dict(line.split() for line in out.splitlines() if line.startswith("  "))

    out, counts = printed()
    assert list(counts) == list(usage.NAMES) and counts["mark_done"] == "5" and counts["merge"] == "0"
    assert "Client and Internal" in out.splitlines()
    assert printed("--days", "7")[1]["mark_done"] == "3"


def test_the_uses_of_page_dev_count_in_page_internal(db):
    today = datetime.now(stats.local_tz()).date().isoformat()
    for event in ("page_dev", "page_dev", "page_internal", "page_client"):
        db.count_usage(today, event)
    assert db.usage_counts(today) == {"page_internal": 3, "page_client": 1}
