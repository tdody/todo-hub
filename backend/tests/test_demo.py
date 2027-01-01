"""The demo, in its own process as the app starts it."""

import subprocess
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from todohub import cli, demo
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB
from todohub.linear import Linear


@pytest.fixture
def temp(tmp_path, monkeypatch):
    """Where a demo makes its folder."""
    (tmp_path / "temp").mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "temp"))
    monkeypatch.setenv("TODOHUB_TOKEN", "t")
    return tmp_path / "temp"


@pytest.fixture
def client(temp):
    process, url = demo.start()
    with httpx.Client(base_url=url, headers={"X-TodoHub-Token": "t"}) as http:
        yield http
    demo.stop(process)


def test_demo_linear_answers_each_method_of_linear_by_itself():
    public = {name for name, value in vars(Linear).items() if callable(value) and not name.startswith("_")}
    assert public - set(vars(demo.DemoLinear)) == {"initiative_projects"}      # it calls initiative_with_projects


def test_each_page_has_content_and_your_folder_stays_as_it_is(client, tmp_home):
    get = lambda path: client.get(path).raise_for_status().json()
    setup = get("/api/setup")
    assert (setup["linear"]["state"], setup["team_key"], setup["claude_code"]["signed_in"]) == ("ok", "ENG", True)
    assert {c["kind"] for c in get("/api/candidates")} == {"task", "waiting", "comment", "close", "followup", "stale"}
    assert len(get("/api/issues")) > 10
    pulls = get("/api/pulls")
    assert pulls["mine"] and pulls["review"] and pulls["reviewed"]
    brief = get("/api/brief")
    assert brief["plan"]["picks"] and brief["agenda"]
    assert all(week["client"] + week["internal"] for week in get("/api/stats/balance")["weeks"][:-1])
    assert get("/api/yesterday") and get("/api/runs")
    assert not tmp_home.exists()


def test_each_card_can_be_approved_and_dropped_and_undo_takes_both_back(client):
    issues = lambda: {i["identifier"]: (i["state"]["name"], i["due_date"]) for i in client.get("/api/issues").json()}
    before, cards = issues(), client.get("/api/candidates").json()
    created = 0
    for card in cards:
        choice = {"stale_action": "close"} if card["kind"] == "stale" else {}
        for step in ("approve", "drop"):
            client.post(f"/api/candidates/{card['id']}/{step}", json=choice).raise_for_status()
            created += len(issues()) > len(before)
            client.post(f"/api/candidates/{card['id']}/undo", json={}).raise_for_status()
            assert issues() == before, (card["title"], step)
    assert created > 3
    assert len(client.get("/api/candidates").json()) == len(cards)


@pytest.mark.parametrize("method, path, body", [
    ("POST", "/api/sweep", {}), ("POST", "/api/plan", None), ("POST", "/api/agenda", None), ("PUT", "/api/setup/linear-key", {"key": "lin_api_mine"})])
def test_what_needs_the_agent_or_your_key_is_refused(client, method, path, body):
    reply = client.request(method, path, json=body)
    assert (reply.status_code, reply.json()["error"][:12]) == (409, "Not in the d")


OUTSIDE = """
import os, pathlib, socket, sqlite3, subprocess, sys
from todohub import demo
inside, outside = map(pathlib.Path, sys.argv[1:])
(outside / "mine").write_text("")
demo._stay_in(inside)
(inside / "a").write_text("")
(inside / "a").rename(inside / "b")
(inside / "b").unlink()
(outside / "mine").read_text()
for name, attempt in {
    "write": lambda: (outside / "x").write_text(""), "change": lambda: open(outside / "mine", "a"),
    "folder": lambda: (outside / "x").mkdir(), "delete": lambda: (outside / "mine").unlink(),
    "move": lambda: (outside / "mine").rename(outside / "x"), "replace": lambda: ((inside / "c").write_text(""), (inside / "c").replace(outside / "mine")),
    "database": lambda: sqlite3.connect(outside / "x.db"), "program": lambda: subprocess.run(["true"]),
    "shell": lambda: os.system("true"), "internet": lambda: socket.create_connection(("127.0.0.1", 9)),
}.items():
    try:
        attempt()
    except demo.NotInDemo:
        continue
    print("not refused:", name)
"""


def test_the_demo_changes_nothing_outside_its_folder(tmp_path):
    for name in ("in", "in-but-not"):
        (tmp_path / name).mkdir()
    run = subprocess.run([sys.executable, "-c", OUTSIDE, tmp_path / "in", tmp_path / "in-but-not"], capture_output=True, text=True)
    assert (run.stdout, run.stderr) == ("", "")
    assert [p.name for p in (tmp_path / "in-but-not").iterdir()] == ["mine"]


def test_the_app_starts_one_demo_at_a_time_and_stops_it(temp):
    settings = load_settings()
    app = TestClient(create_app(settings, DB(settings.db_path)), headers={"X-TodoHub-Token": "t"})
    first = app.post("/api/demo").json()["url"]
    second = app.post("/api/demo").json()["url"]
    assert httpx.get(f"{second}/api/health").status_code == 200
    assert len(list(temp.glob("todohub-demo-*"))) == 1
    app.delete("/api/demo").raise_for_status()
    for url in (first, second):
        with pytest.raises(httpx.ConnectError):
            httpx.get(f"{url}/api/health")
    assert not list(temp.glob("todohub-demo-*"))


def test_the_command_opens_the_app_without_the_variables_of_its_own_unpacked_folder(monkeypatch):
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "/gone")
    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda args, env: calls.append((args, env)) or subprocess.CompletedProcess(args, 0))
    assert cli.main(["demo"]) == 0
    [(args, env)] = calls
    assert args[-1] == "--tab=demo" and "PATH" in env and "_PYI_APPLICATION_HOME_DIR" not in env
