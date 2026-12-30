import os
import subprocess
from pathlib import Path

import pytest

from todohub import antigravity, claude_code, claude_desktop, cursor, hours
from todohub.linear import TeamMeta


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TODOHUB_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("TODOHUB_TOKEN", raising=False)
    monkeypatch.setenv("LINEAR_API_KEY", "lin_test")
    return tmp_path / "home"


@pytest.fixture(autouse=True)
def new_york_time(monkeypatch):
    """Every test runs in New York time on any machine, subprocesses included (stats.local_tz reads $TZ)."""
    monkeypatch.setenv("TZ", "America/New_York")


@pytest.fixture(autouse=True)
def no_desktop_apps(monkeypatch):
    """Claude Desktop, Cursor and Antigravity Desktop are not installed, unless a test says so: no test runs osascript or your login shell."""
    monkeypatch.setattr(claude_code, "find_in_login_shell", lambda: None)
    monkeypatch.setattr(claude_desktop, "is_installed", lambda: False)
    monkeypatch.setattr(cursor, "is_installed", lambda: False)
    monkeypatch.setattr(antigravity, "is_desktop_installed", lambda: False)


@pytest.fixture(autouse=True)
def sessions(tmp_path, monkeypatch) -> Path:
    """Claude Code's session files are an empty folder: no test reads the ones of this Mac."""
    monkeypatch.setattr(hours, "SESSIONS", tmp_path / "sessions")
    return hours.SESSIONS


@pytest.fixture(autouse=True)
def isolated_git(tmp_path, monkeypatch):
    """git reads a test config only: a test identity, no signing, no hooks. Nothing from this Mac."""
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = Test\n\temail = test@example.com\n"
                      "[commit]\n\tgpgsign = false\n[core]\n\thooksPath = /dev/null\n")
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def git_repo(tmp_path) -> Path:
    """``<tmp>/api``, a clone of a bare ``origin.git``. Origin has ``main`` and ``me/eng-2``; the clone has only
    ``main`` as a local branch."""
    seed = tmp_path / "seed"
    seed.mkdir()
    git("init", "-q", "-b", "main", cwd=seed)
    git("commit", "-q", "--allow-empty", "-m", "one", cwd=seed)
    git("branch", "me/eng-2", cwd=seed)
    git("clone", "-q", "--bare", str(seed), str(tmp_path / "origin.git"), cwd=tmp_path)
    git("clone", "-q", str(tmp_path / "origin.git"), str(tmp_path / "api"), cwd=tmp_path)
    return (tmp_path / "api").resolve()


def make_issue(identifier, title, client=None, state="Todo", due=None, priority=0, completed=None):
    labels = [{"id": "l-bug", "name": "Bug", "parent": None}]
    if client:
        labels.append({"id": f"l-{client}", "name": client, "parent": {"id": "g-client", "name": "client"}})
    return {
        "id": f"id-{identifier}", "identifier": identifier, "title": title,
        "url": f"https://linear.app/x/issue/{identifier}", "branchName": f"me/{identifier.lower()}",
        "priority": priority, "dueDate": due,
        "createdAt": "2026-10-20T12:00:00Z", "updatedAt": "2026-11-03T12:00:00Z", "completedAt": completed,
        "state": {"id": f"s-{state}", "name": state, "type": "unstarted"},
        "project": None, "parent": None, "labels": {"nodes": labels},
    }


class FakeLinear:
    """Stands in for todohub.linear.Linear in tests."""

    def __init__(self):
        self.created = []
        self.updated = []
        self.links = []
        self.comments = []
        self.comment_nodes = {}    # issue id -> [{body, createdAt}], what issue_comments reads
        self.deleted_issues = []
        self.deleted_comments = []
        self.fail_delete = set()   # delete_issue raises for these ids
        self.fail_titles = set()   # create_issue raises for these titles
        self.client_labels = [{"id": "l-Initech & Co", "name": "Initech & Co"}, {"id": "l-Globex", "name": "Globex"}]
        self.created_labels = []   # (name, group id)
        self.client_group = {"id": "g-client", "color": "#f7c8c1", "team_id": None}
        self.fail_label = False    # create_client_label raises
        self.projects = [{"id": "p-globex", "name": "Globex"}, {"id": "p-out", "name": "Improve our \"Forecast\" models"}]
        self.milestones = {"Globex": [
            {"id": "m-spec", "name": "Spec", "target_date": None, "progress": 100, "done": True, "next": False},
            {"id": "m-beta", "name": "Beta", "target_date": "2026-11-06", "progress": 40, "done": False, "next": True},
            {"id": "m-launch", "name": "Launch", "target_date": None, "progress": 0, "done": False, "next": False}]}
        self.team_list = [{"id": "team-eng", "key": "ENG", "name": "Engineering", "private": False},
                          {"id": "team-me", "key": "ME", "name": "Ada's tasks", "private": True},
                          {"id": "team-lead", "key": "LEAD", "name": "Leadership", "private": True},
                          {"id": "team-ops", "key": "OPS", "name": "Operations", "private": False}]
        self.members = {"team-me": ["me"], "team-lead": ["me", "u-kim"]}     # of the private teams
        status = lambda prefix, names: [{"id": f"{prefix}-{n}", "name": n, "type": t, "position": i}
                                        for i, (n, t) in enumerate(names)]
        self.states = {
            "team-eng": status("s", [("Backlog", "backlog"), ("Todo", "unstarted"), ("Pending", "unstarted"),
                                     ("Done", "completed")]),
            # a team made in Linear with its default statuses: no Pending
            "team-me": status("me", [("Backlog", "backlog"), ("Todo", "unstarted"), ("In Progress", "started"),
                                     ("Done", "completed")]),
            "team-lead": status("lead", [("Todo", "unstarted"), ("Pending", "unstarted"), ("Done", "completed")]),
            "team-ops": status("ops", [("Todo", "unstarted"), ("Pending", "unstarted"), ("Done", "completed")]),
        }
        self.issues = [
            make_issue("ENG-1", "Rebin Globex grades", client="Globex"),
            make_issue("ENG-2", "Fix outcome report copy"),
        ]

    def viewer_name(self):
        return "Ada Lovelace"

    def team_meta(self, team_key, client_group):
        from todohub.linear import LinearError
        key = team_key or "ENG"      # the tests' config.toml has no team_key
        team = next((t for t in self.team_list if t["key"] == key), None)
        if not team:
            raise LinearError(f"No Linear team with key {key!r}. Pick your team in Settings → Linear.")
        return TeamMeta(
            team=dict(team),
            states=list(self.states[team["id"]]),
            client_labels=list(self.client_labels),
            client_group=self.client_group,
            viewer_id="me",
            viewer_name="Ada Lovelace",
            projects=list(self.projects),
            milestones=dict(self.milestones),
        )

    def teams(self):
        return list(self.team_list)

    def users(self):
        return [{"id": "me", "name": "Ada Lovelace"}, {"id": "u-kim", "name": "Kim Park"},
                {"id": "u-sam", "name": "Sam Rivera"}]

    def team_members(self, team_id):
        return [u for u in self.users() if u["id"] in self.members[team_id]]

    def team_states(self, team_id):
        from todohub.linear import LinearError
        if team_id not in self.states:
            raise LinearError(f"No team {team_id}")
        return list(self.states[team_id])

    def my_open_issues(self):
        return self.issues

    def my_blockers(self):
        return self.blockers

    def waiting_since(self, state_name):
        self.waiting_asked = state_name
        return getattr(self, "waiting", {})

    def issues_numbered(self, team_key, numbers):
        call = (team_key, sorted(numbers))
        self.numbered_asked = call
        self.numbered_calls = [*getattr(self, "numbered_calls", []), call]
        return [i for i in getattr(self, "numbered", [])
                if i["identifier"].split("-")[0] == team_key and int(i["identifier"].split("-")[1]) in numbers]

    def my_completed_issues(self, since_iso):
        self.completed_since = since_iso
        return getattr(self, "completed", [])

    def my_closed_issues(self, since_iso):
        return getattr(self, "closed", [])

    def my_issue_dates(self, since_iso, before_iso):
        self.issue_dates_since, self.issue_dates_before = since_iso, before_iso
        return getattr(self, "issue_dates", [])

    def touches(self, ids):
        self.touches_asked = list(ids)
        return {"issues": {"nodes": [n for n in getattr(self, "touch_nodes", []) if n["id"] in ids]}}

    def create_client_label(self, name, group):
        from todohub.linear import LinearError
        if self.fail_label:
            raise LinearError("Only admins can create labels.")
        label = {"id": f"l-{name}", "name": name}
        self.created_labels.append((name, group["id"]))
        self.client_labels.append(label)
        return label

    def create_project(self, name, team_id):
        project = {"id": f"p-{name}", "name": name}
        self.projects.append(project)
        return project

    def create_issue(self, **kw):
        from todohub.linear import LinearError
        if kw["title"] in self.fail_titles:
            raise LinearError("boom")
        self.created.append(kw)
        issue = make_issue(f"ENG-{99 + len(self.created) - 1}", kw["title"], client=None)
        if kw.get("parent_id"):
            issue["parent"] = {"id": kw["parent_id"], "identifier": "ENG-99", "title": "parent"}
        return issue

    def get_issue(self, ident):
        from todohub.linear import LinearError
        found = next((i for i in self.issues if ident in (i["identifier"], i["id"])), None)
        if not found:
            raise LinearError(f"Issue {ident} not found.")
        return found

    def create_comment(self, issue_id, body):
        self.comments.append((issue_id, body))
        return f"comment-{len(self.comments)}"

    def delete_comment(self, comment_id):
        self.deleted_comments.append(comment_id)

    def delete_issue(self, issue_id):
        from todohub.linear import LinearError
        if issue_id in self.fail_delete:
            raise LinearError("nope")
        self.deleted_issues.append(issue_id)

    def restore_issue(self, issue_id):
        self.restored_issues = getattr(self, "restored_issues", []) + [issue_id]

    def add_link(self, issue_id, url, title):
        self.links.append((issue_id, url, title))
        return f"att-{len(self.links)}"

    blockers: dict = {}
    existing_links: dict = {}
    due_history: list = []
    due_history_calls = 0

    def fetch_upload(self, url):
        self.fetched = getattr(self, "fetched", 0) + 1
        return b"\x89PNG", "image/png"

    def initiatives(self):
        return list(getattr(self, "initiative_list", [
            {"id": "init-1", "name": "2027 Goals", "status": "Active"},
            {"id": "init-2", "name": "Platform Modernization", "status": "Planned"},
        ]))

    def initiative_with_projects(self, ref):
        self.initiative_asked = getattr(self, "initiative_asked", []) + [ref]
        name = next((i["name"] for i in self.initiatives() if i["id"] == ref or i["name"].lower() == ref.lower()), None)
        return name, getattr(self, "missions", [])

    def initiative_projects(self, ref):
        return self.initiative_with_projects(ref)[1]

    def due_date_history(self):
        self.due_history_calls += 1
        return self.due_history

    def attachment_urls(self, issue_id):
        return list(self.existing_links.get(issue_id, []))

    def issue_comments(self, issue_id):
        return list(self.comment_nodes.get(issue_id, []))

    def delete_attachment(self, attachment_id):
        self.deleted_attachments = getattr(self, "deleted_attachments", []) + [attachment_id]

    def issue_preview(self, ident):
        issue = dict(self.get_issue(ident))
        issue.update(description="Rebin the grades per channel.\n\n- use deciles", createdAt="2026-11-01T10:00:00Z",
                     assignee={"name": "Thibault"},
                     comments={"nodes": [{"body": f"note {n}", "createdAt": f"2026-11-0{n}T09:00:00Z",
                                          "user": {"name": "Jordan"}} for n in (4, 2, 3, 1)]},
                     children={"nodes": [{**c, "children": {"nodes": self._children(c)}} for c in self._children(issue)]})
        return issue

    def _children(self, issue):
        return [i for i in self.issues if (i.get("parent") or {}).get("id") == issue["id"]]

    def update_issue(self, issue_id, changes):
        """Records the change and returns the issue as Linear would after it; ``self.issues`` stays as it was."""
        self.updated.append((issue_id, changes))
        issue = dict(self.get_issue(issue_id))
        if "stateId" in changes:
            name = changes["stateId"].removeprefix("s-")
            issue["state"] = {"id": changes["stateId"], "name": name, "type": "completed" if name == "Done" else "unstarted"}
        for field in ("title", "description", "dueDate", "priority"):
            if field in changes:
                issue[field] = changes[field]
        if "projectId" in changes:
            projects = self.team_meta(None, None).projects
            issue["project"] = next((p for p in projects if p["id"] == changes["projectId"]), None)
        if "projectMilestoneId" in changes:
            every = [m for ms in self.milestones.values() for m in ms]
            issue["projectMilestone"] = next(({"id": m["id"], "name": m["name"]} for m in every
                                              if m["id"] == changes["projectMilestoneId"]), None)
        labels = [l for l in issue["labels"]["nodes"] if l["id"] not in changes.get("removedLabelIds", [])]
        labels += [{"id": i, "name": i.removeprefix("l-"), "parent": {"id": "g-client", "name": "client"}}
                   for i in changes.get("addedLabelIds", [])]
        issue["labels"] = {"nodes": labels}
        return issue

    notifications = []

    def gql(self, query, variables=None):
        if "notifications" in query:
            return {"notifications": {"nodes": self.notifications}}
        raise AssertionError("unexpected query")

    def close(self):
        pass
