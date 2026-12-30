"""The demo: the app on fictional data (demo_data.py), in a process and a folder of its own. It needs no Linear key and no
agent, and nothing it does leaves that folder."""

from __future__ import annotations

import copy
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from . import demo_data
from .linear import Linear, LinearError
from .selfcmd import self_command

CLOSED = ("completed", "canceled", "duplicate")


class NotInDemo(PermissionError):
    """What the demo answers when a part of the app needs something outside it."""

    def __init__(self) -> None:
        super().__init__("Not in the demo: it does not run an agent, open another app or go online.")


# ---- in the app: start and stop the demo ----------------------------------------------------
def start() -> tuple[subprocess.Popen, str]:
    """Start a demo, and give its address once it answers. It has this process's API token."""
    process = subprocess.Popen(self_command("demo-api"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    url = process.stdout.readline().strip()
    if not url:
        stop(process)
        raise RuntimeError("The demo did not start. The reason is in logs/api.log.")
    return process, url


def stop(process: subprocess.Popen) -> None:
    process.stdin.close()          # the demo ends on it, and deletes its folder
    process.wait(10)
    process.stdout.close()


# ---- the demo's own process -----------------------------------------------------------------
class DemoLinear(Linear):
    """The demo's issues, in memory."""

    def __init__(self, days: demo_data.Days) -> None:
        self.meta = demo_data.team_meta(days)
        self.issues = {i["id"]: i for i in demo_data.issues(days, self.meta.milestones)}
        self.trash: dict[str, dict] = {}
        self.links: dict[str, dict] = {}
        self.number = 300              # the next new issue

    def gql(self, query: str, variables: dict | None = None) -> dict:
        raise LinearError("Not in the demo.")

    def close(self) -> None:
        pass

    def _mine(self, *states: str, closed: bool = False) -> list[dict]:
        """Copies: a caller keeps what an issue was before a change."""
        return copy.deepcopy([i for i in self.issues.values() if i["assignee"]["id"] == "me"
                              and (i["state"]["type"] in CLOSED) == closed and (not states or i["state"]["name"] in states)])

    def viewer_name(self) -> str:
        return self.meta.viewer_name

    def team_meta(self, team_key: str, client_group: str):
        return copy.deepcopy(self.meta)

    def teams(self) -> list[dict]:
        return [self.meta.team]

    def users(self) -> list[dict]:
        return list(demo_data.USERS)

    def team_members(self, team_id: str) -> list[dict]:
        return self.users()

    def team_states(self, team_id: str) -> list[dict]:
        return self.meta.states

    def team_projects(self, *_) -> list[dict]:
        return self.meta.projects

    def my_milestones(self) -> dict[str, list[dict]]:
        return self.meta.milestones

    def initiatives(self) -> list[dict]:
        return []

    def initiative_with_projects(self, ref: str) -> tuple[None, list]:
        return None, []

    def my_open_issues(self) -> list[dict]:
        return self._mine()

    def my_completed_issues(self, since_iso: str) -> list[dict]:
        return [i for i in self._mine("Done", closed=True) if _at(i["completedAt"]) >= _at(since_iso)]

    def my_closed_issues(self, since_iso: str) -> list[dict]:
        return [i for i in self._mine(closed=True) if _at(i["updatedAt"]) >= _at(since_iso)]

    def my_issue_dates(self, since_iso: str, before_iso: str) -> list[dict]:
        closed = [i for i in self._mine(closed=True) if _at(i["completedAt"] or i["canceledAt"]) >= _at(since_iso)]
        return [i for i in self._mine() + closed if _at(i["createdAt"]) < _at(before_iso)]

    def issues_numbered(self, team_key: str, numbers: list[int]) -> list[dict]:
        return copy.deepcopy([i for i in self.issues.values() if i["identifier"] in {f"{team_key}-{n}" for n in numbers}])

    def my_blockers(self) -> dict[str, list[dict]]:
        found = {i: [self.issues[b] for b in blockers if b in self.issues and self.issues[b]["state"]["type"] not in CLOSED]
                 for i, blockers in demo_data.BLOCKED_BY.items()}
        return {i: [{k: b[k] for k in ("identifier", "title")} for b in blockers] for i, blockers in found.items() if blockers}

    def due_date_history(self) -> list[dict]:
        return [i for i in self._mine() if i["dueDate"]]

    def waiting_since(self, state_name: str) -> dict[str, str]:
        return {i["id"]: max((h["createdAt"] for h in i["history"]["nodes"] if h.get("toState", {}).get("name") == state_name),
                             default=i["createdAt"]) for i in self._mine(state_name)}

    def touches(self, ids: list[str]) -> dict:
        return {"issues": {"nodes": [i for i in self._mine() if i["id"] in ids]}}

    def get_issue(self, id_or_identifier: str) -> dict:
        found = next((i for i in self.issues.values() if id_or_identifier in (i["id"], i["identifier"])), None)
        if not found:
            raise LinearError(f"Issue {id_or_identifier} not found.")
        return copy.deepcopy(found)

    def issue_preview(self, id_or_identifier: str) -> dict:
        def children(parent: dict) -> dict:
            return {"nodes": [{**i, "children": children(i)} for i in self.issues.values() if (i["parent"] or {}).get("id") == parent["id"]]}

        issue = self.get_issue(id_or_identifier)
        return {**issue, "children": copy.deepcopy(children(issue))}

    def create_issue(self, *, team_id, title, description, assignee_id, state_id, priority, due_date, label_ids, parent_id=None,
                     project_id=None, project_milestone_id=None, subscriber_ids=None) -> dict:
        self.number += 1
        now = _now()
        issue = {**self.get_issue("ENG-218"), "id": f"id-ENG-{self.number}", "identifier": f"ENG-{self.number}", "createdAt": now, "updatedAt": now,
                 "url": f"https://linear.app/example/issue/ENG-{self.number}", "branchName": f"ada/eng-{self.number}",
                 "assignee": next(u for u in demo_data.USERS if u["id"] == assignee_id), "labels": {"nodes": []},
                 "history": {"nodes": []}, "comments": {"nodes": []},
                 "parent": parent_id and {k: self.issues[parent_id][k] for k in ("id", "identifier", "title")}}
        self.issues[issue["id"]] = issue
        return self.update_issue(issue["id"], {
            "title": title, "description": description, "stateId": state_id, "priority": priority, "dueDate": due_date,
            "addedLabelIds": label_ids, "projectId": project_id, "projectMilestoneId": project_milestone_id})

    def update_issue(self, issue_id: str, changes: dict) -> dict:
        self.get_issue(issue_id)           # an unknown issue is a LinearError
        issue, now = self.issues[issue_id], _now()
        issue |= {k: changes[k] for k in ("title", "description", "priority", "dueDate") if k in changes} | {"updatedAt": now}
        if "stateId" in changes:
            state = next(s for s in self.meta.states if s["id"] == changes["stateId"])
            issue["state"] = {k: state[k] for k in ("id", "name", "type")}
            issue["completedAt"] = now if state["type"] == "completed" else None
            issue["canceledAt"] = now if state["type"] == "canceled" else None
            issue["history"]["nodes"].append({"createdAt": now, "actor": demo_data.ME, "toStateId": state["id"], "toState": {"name": state["name"]}})
        if "projectId" in changes:
            issue["project"] = next((p for p in self.meta.projects if p["id"] == changes["projectId"]), None)
        if "projectMilestoneId" in changes:
            every = [m for of_project in self.meta.milestones.values() for m in of_project]
            issue["projectMilestone"] = next(({k: m[k] for k in ("id", "name")} for m in every if m["id"] == changes["projectMilestoneId"]), None)
        labels = [x for x in issue["labels"]["nodes"] if x["id"] not in changes.get("removedLabelIds", [])]
        labels += [{**x, "color": demo_data.GROUP["color"], "parent": {"id": demo_data.GROUP["id"], "name": "client"}}
                   for x in self.meta.client_labels if x["id"] in changes.get("addedLabelIds", [])]
        issue["labels"] = {"nodes": labels}
        return copy.deepcopy(issue)

    def delete_issue(self, issue_id: str) -> None:
        self.get_issue(issue_id)
        self.trash[issue_id] = self.issues.pop(issue_id)

    def restore_issue(self, issue_id: str) -> None:
        self.issues[issue_id] = self.trash.pop(issue_id)

    def create_client_label(self, name: str, group: dict) -> dict:
        label = {"id": f"l-{name}", "name": name}
        self.meta.client_labels.append(label)
        return label

    def create_project(self, name: str, team_id: str) -> dict:
        project = {"id": f"p-{name}", "name": name}
        self.meta.projects.append(project)
        return project

    def create_comment(self, issue_id: str, body: str) -> str:
        self.number += 1
        self.issues[issue_id]["comments"]["nodes"].append(
            {"id": f"c-{self.number}", "body": body, "createdAt": _now(), "user": demo_data.ME})
        return f"c-{self.number}"

    def delete_comment(self, comment_id: str) -> None:
        for issue in self.issues.values():
            issue["comments"]["nodes"] = [c for c in issue["comments"]["nodes"] if c["id"] != comment_id]

    def issue_comments(self, issue_id: str) -> list[dict]:
        return self.get_issue(issue_id)["comments"]["nodes"]

    def add_link(self, issue_id: str, url: str, title: str) -> str:
        self.links[f"a-{len(self.links)}"] = {"issue": issue_id, "url": url}
        return f"a-{len(self.links) - 1}"

    def attachment_urls(self, issue_id: str) -> list[str]:
        return [x["url"] for x in self.links.values() if x["issue"] == issue_id]

    def delete_attachment(self, attachment_id: str) -> None:
        self.links[attachment_id] = {"issue": None, "url": ""}

    def fetch_upload(self, url: str) -> tuple[bytes, str]:
        raise LinearError("Not in the demo.")


def _at(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def _now() -> str:
    return demo_data.utc(datetime.now(timezone.utc))


def _refuse(*_, **__):
    raise NotInDemo


def _stay_in(folder: Path) -> None:
    """From here on, this process starts no program, opens no connection and changes no file outside ``folder``, whatever
    part of the app asks for it."""
    root = folder.resolve()

    def is_outside(path: object) -> bool:
        return not isinstance(path, int) and not Path(os.path.realpath(os.fsdecode(path))).is_relative_to(root)

    def check(event: str, args: tuple) -> None:
        if event in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "socket.connect", "socket.getaddrinfo"):
            raise NotInDemo
        if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR) and is_outside(args[0]):
            raise NotInDemo
        if event in ("os.mkdir", "os.remove", "os.rmdir", "sqlite3.connect", "shutil.rmtree") and is_outside(args[0]):
            raise NotInDemo
        if event in ("os.rename", "os.link", "os.symlink") and (is_outside(args[0]) or is_outside(args[1])):
            raise NotInDemo

    sys.addaudithook(check)


def create_demo_app(folder: Path):
    """The app on the demo's data. It changes modules of this process, so only the demo's own process can call it."""
    import keyring
    from keyring.backends import fail

    os.environ["TODOHUB_HOME"] = str(folder)
    os.environ["LINEAR_API_KEY"] = "demo"
    keyring.set_keyring(fail.Keyring())          # your keys stay in the Keychain, unread
    from . import agents, antigravity, api, claude_code, claude_desktop, cursor, hours, pulls, stats
    from .config import load_settings, write_overrides
    from .db import DB

    days = demo_data.Days()
    write_overrides({"linear": {"team_key": "ENG"}, "about_me": "I lead the data team, and I talk to clients.",
                     "sides": {"client_side": True, "dev_tools": True, "hours": True, "client_target": 50}})
    settings = load_settings()
    linear, db = DemoLinear(days), DB(settings.db_path)
    demo_data.fill(db, settings, days, linear.meta, list(linear.issues.values()))

    # The reads that go to GitHub, the agent and other apps.
    pull_requests = demo_data.pulls(days)
    pulls.read = lambda *_: copy.deepcopy(pull_requests)
    pulls.read_one = lambda settings, repo, number, env=None: next(
        (p for name in pulls.LISTS for p in pull_requests[name] if (p["repo"], p["number"]) == (repo, number)), None)
    pulls.weekly = lambda settings, env=None, weeks=8, today=None, finished=None: {
        "weeks": [demo_data.pull_week(w) for w in stats.week_starts(weeks, today)]}
    pulls.daily = lambda *_: {"merged": 1, "reviewed": 2, "merged_prs": demo_data.merged_this_week(days)}
    claude_code.find_claude = lambda settings: "/usr/local/bin/claude"
    claude_code.auth_status = lambda settings: {"loggedIn": True}
    agents.check_antigravity_status = lambda *_, **__: {"installed": False, "ready": False, "path": None, "detail": "Not in the demo", "sources": {}}
    agents.source_status = lambda settings: agents.check_claude_status(settings)["sources"]
    claude_desktop.is_installed = cursor.is_installed = antigravity.is_desktop_installed = lambda: False
    agents.find_agy = lambda settings: None
    api.gh_state = lambda settings: "ok"
    hours.SESSIONS = folder / "sessions"

    app = api.create_app(settings, db, linear_factory=lambda: linear, linear_for_key=_refuse, sweep_launcher=_refuse, block_fn=_refuse,
                         periscope_factory=_refuse, front_fn=_refuse, name_fn=lambda ident, title: title,
                         scheduler=SimpleNamespace(installed=lambda: True, supported=lambda: True, install=lambda settings: None))
    app.add_exception_handler(NotInDemo, lambda _, exc: api.JSONResponse({"error": str(exc)}, status_code=409))
    return app


def _end_with_app(folder: Path) -> None:
    """The app closes this pipe when you leave the demo, and it closes by itself when the app ends."""
    sys.stdin.read()
    os.chdir(folder)           # rmtree gives relative names, and _stay_in must find them in the folder
    shutil.rmtree(folder, ignore_errors=True)
    os._exit(0)


def serve() -> None:
    import uvicorn

    os.environ["TODOHUB_TOKEN"]          # never serve without a token
    folder = Path(tempfile.mkdtemp(prefix="todohub-demo-"))
    threading.Thread(target=_end_with_app, args=(folder,), daemon=True).start()
    app = create_demo_app(folder)
    listener = socket.create_server(("127.0.0.1", 0))
    _stay_in(folder)
    print(f"http://127.0.0.1:{listener.getsockname()[1]}", flush=True)
    uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[listener])


if __name__ == "__main__":
    serve()
