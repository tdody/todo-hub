"""A small Linear GraphQL client: just what TodoHub needs."""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import httpx

from .categories import categorize
from .config import Settings

log = logging.getLogger("todohub.linear")

API_URL = "https://api.linear.app/graphql"

ISSUE_FIELDS = """
    id identifier title url branchName priority estimate dueDate createdAt updatedAt completedAt canceledAt
    state { id name type }
    project { id name }
    projectMilestone { id name }
    parent { id identifier title }
    team { id }
    labels { nodes { id name color parent { id name } } }
"""


UPLOAD_HOSTS = ("uploads.linear.app",)       # where images pasted into Linear are stored
MAX_IMAGE_BYTES = 15 * 1024 * 1024


def is_linear_upload(url: str) -> bool:
    try:
        u = httpx.URL(url)
    except Exception:
        return False
    return u.scheme == "https" and u.host in UPLOAD_HOSTS


STATE_ORDER = {"triage": 0, "backlog": 1, "unstarted": 2, "started": 3, "completed": 4, "canceled": 5, "duplicate": 6}


def in_linear_order(states: list[dict]) -> list[dict]:
    """A team's statuses in Linear's menu order: by kind, then the team's order within it."""
    return sorted(states, key=lambda s: (STATE_ORDER.get(s["type"], 9), s["position"]))


class LinearError(RuntimeError):
    pass


class LinearAuthError(LinearError):
    """Linear refused the API key."""


def unreachable(exc: httpx.HTTPError) -> LinearError:
    log.warning("Can't reach Linear: %s", exc)
    return LinearError("Can't reach Linear. Check your internet connection.")


# The IssueHistory fields that make an entry work, not planning (stats.last_touched). Linear sends null, false or an
# empty list for a field that did not change.
WORK_FIELDS = ("toStateId", "toTitle", "updatedDescription", "toPriority", "toAssigneeId", "toProjectId", "toEstimate",
               "toCycleId", "toParentId", "addedLabelIds", "removedLabelIds")


@dataclass
class TeamMeta:
    team: dict                  # {id, key, name, private}
    states: list[dict]          # [{id, name, type, position}]
    client_labels: list[dict]   # [{id, name}], children of the client label group
    viewer_id: str
    viewer_name: str
    projects: list[dict] = field(default_factory=list)   # [{id, name}], not completed or canceled
    milestones: dict[str, list[dict]] = field(default_factory=dict)   # by project name: see Linear.my_milestones
    client_group: dict | None = None   # {id, color, team_id} of the client label group; None if Linear has none

    @property
    def team_id(self) -> str:
        return self.team["id"]


def card_teams(client: Linear, meta: TeamMeta, other_team_keys: list[str]) -> list[dict]:
    """The teams a card can go to: yours first, then the other teams in the order of Settings → Linear. A private
    team has its members, [{id, name}]: they are who sees its issues."""
    listed = client.teams() if other_team_keys else []      # your team is on the meta
    others = [t for key in other_team_keys for t in listed if t["key"] == key and t["id"] != meta.team_id]
    return [{**t, "members": client.team_members(t["id"]) if t["private"] else []} for t in [meta.team, *others]]


class Linear:
    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None):
        # Personal API keys go in the Authorization header as-is (no "Bearer").
        self._client = httpx.Client(
            headers={"Authorization": api_key, "Content-Type": "application/json"},
            timeout=30,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def gql(self, query: str, variables: dict | None = None) -> dict:
        try:
            resp = self._client.post(API_URL, json={"query": query, "variables": variables or {}})
        except httpx.HTTPError as exc:
            raise unreachable(exc) from exc
        if resp.status_code == 401:
            raise LinearAuthError("Linear rejected the API key (401). Quit and reopen TodoHub to paste a new one.")
        if resp.status_code >= 400 and not resp.headers.get("content-type", "").startswith("application/json"):
            raise LinearError(f"Linear returned HTTP {resp.status_code}.")
        body = resp.json()
        if errors := body.get("errors"):
            message = "; ".join(e.get("message", str(e)) for e in errors)
            if any((e.get("extensions") or {}).get("code") == "AUTHENTICATION_ERROR" for e in errors):
                raise LinearAuthError(message)
            raise LinearError(message)
        if not body.get("data"):
            raise LinearError(f"Unexpected response from Linear (HTTP {resp.status_code}).")
        return body["data"]

    def fetch_upload(self, url: str) -> tuple[bytes, str]:
        """An image pasted into Linear: (bytes, content type). Only Linear's upload server, only
        images, at most MAX_IMAGE_BYTES. The API key goes along because those files are private;
        httpx drops it if Linear redirects to another host (a signed storage link)."""
        if not is_linear_upload(url):
            raise LinearError("Only images stored on Linear can be loaded.")
        req = self._client.build_request("GET", url, headers={"Accept": "image/*"})
        req.headers.pop("Content-Type", None)          # the client's JSON default; a GET has no body
        try:
            resp = self._client.send(req, stream=True, follow_redirects=True)
            try:
                if resp.status_code in (401, 403):
                    raise LinearError(f"Linear refused the image (HTTP {resp.status_code}).")
                if resp.status_code >= 400:
                    raise LinearError(f"Linear returned HTTP {resp.status_code} for the image.")
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if not ctype.startswith("image/"):
                    raise LinearError("That link isn't an image.")
                data = bytearray()
                for chunk in resp.iter_bytes():
                    data += chunk
                    if len(data) > MAX_IMAGE_BYTES:
                        raise LinearError("The image is too large to show here.")
            finally:
                resp.close()
        except httpx.HTTPError as exc:
            raise unreachable(exc) from exc
        return bytes(data), ctype

    def _paginate(self, query: str, path: list[str], variables: dict | None = None) -> list[dict]:
        nodes: list[dict] = []
        after = None
        while True:
            data = self.gql(query, {**(variables or {}), "after": after})
            conn: Any = data
            for key in path:
                if not isinstance(conn, dict):
                    return nodes
                conn = conn.get(key)
            if not isinstance(conn, dict):
                return nodes
            nodes.extend(conn.get("nodes") or [])
            if not (conn.get("pageInfo") or {}).get("hasNextPage"):
                return nodes
            after = conn["pageInfo"].get("endCursor")

    # ---- reads ------------------------------------------------------------------------
    def viewer_name(self) -> str:
        """Whose key this is. It is the smallest query that checks the key."""
        return self.gql("query { viewer { name } }")["viewer"]["name"]

    def team_meta(self, team_key: str, client_group: str) -> TeamMeta:
        data = self.gql(
            """
            query($key: String!, $group: String!) {
              viewer { id name }
              teams(filter: { key: { eq: $key } }) {
                nodes { id key name private states { nodes { id name type position } } }
              }
              issueLabels(filter: { name: { eq: $group } }) { nodes { id color isGroup team { id } } }
            }
            """,
            {"key": team_key, "group": client_group},
        )
        teams = data["teams"]["nodes"]
        if not teams:
            raise LinearError(f"No Linear team with key {team_key!r}. Pick your team in Settings → Linear, "
                              "or check that the API key is from the right workspace.")
        team = teams[0]
        labels = self._paginate(
            """
            query($group: String!, $after: String) {
              issueLabels(first: 250, after: $after, filter: { parent: { name: { eq: $group } } }) {
                nodes { id name }
                pageInfo { hasNextPage endCursor }
              }
            }
            """,
            ["issueLabels"],
            {"group": client_group},
        )
        projects = self.team_projects(team["id"])
        try:
            milestones = self.my_milestones()
        except LinearError as exc:      # nice to have: the app works without them
            log.warning("No milestones from Linear: %s", exc)
            milestones = {}
        # The client label group: a workspace group or this team's. A plain label can have the same name.
        node = next((g for g in data["issueLabels"]["nodes"]
                     if g["isGroup"] and (g["team"] is None or g["team"]["id"] == team["id"])), None)
        group = node and {"id": node["id"], "color": node["color"], "team_id": node["team"] and node["team"]["id"]}
        return TeamMeta(
            team={k: team[k] for k in ("id", "key", "name", "private")},
            states=in_linear_order(team["states"]["nodes"]),
            client_labels=sorted(labels, key=lambda l: l["name"].lower()),
            viewer_id=data["viewer"]["id"],
            viewer_name=data["viewer"]["name"],
            projects=sorted(projects, key=lambda p: p["name"].lower()),
            milestones=milestones,
            client_group=group,
        )

    def teams(self) -> list[dict]:
        """The teams you can see, by name: [{id, key, name, private}]."""
        data = self.gql("query { teams(first: 250) { nodes { id key name private } } }")
        return sorted(data["teams"]["nodes"], key=lambda t: t["name"].lower())

    def users(self) -> list[dict]:
        """The workspace's active members, by name: [{id, name}]."""
        data = self.gql("query { users(first: 250, filter: { active: { eq: true } }) { nodes { id name } } }")
        return sorted(data["users"]["nodes"], key=lambda u: u["name"].lower())

    def team_members(self, team_id: str) -> list[dict]:
        """A team's active members, by name: [{id, name}]. They are who sees the issues of a private team."""
        data = self.gql("query($id: String!) { team(id: $id) { members(first: 250) { nodes { id name } } } }",
                        {"id": team_id})
        return sorted(data["team"]["members"]["nodes"], key=lambda u: u["name"].lower())

    def team_projects(self, team_id: str) -> list[dict]:
        """Active projects (not completed or canceled). Tries the current and the older Linear
        field for project status, and returns [] rather than failing if neither works."""
        for status_field, read in (
            ("status { type }", lambda p: (p.get("status") or {}).get("type")),
            ("state", lambda p: p.get("state")),
        ):
            try:
                data = self.gql(
                    f"query($id: String!) {{ team(id: $id) {{ projects(first: 250) {{ nodes {{ id name {status_field} }} }} }} }}",
                    {"id": team_id},
                )
            except LinearError:
                continue
            return [
                {"id": p["id"], "name": p["name"]}
                for p in data["team"]["projects"]["nodes"]
                if (read(p) or "") not in ("completed", "canceled")
            ]
        return []

    def my_milestones(self) -> dict[str, list[dict]]:
        """The milestones of the open projects that hold my open issues, by project name, in Linear's order:
        [{id, name, target_date, progress (0-100), done, next}]. The next one is the first that is not done.
        A separate query: inside team_projects() it passes Linear's complexity limit. A completed project
        can have the name of an open one, so it is left out."""
        nodes = self._paginate(
            """
            query($after: String) {
              projectMilestones(first: 250, after: $after, filter: { project: { issues: { some: {
                assignee: { isMe: { eq: true } }, state: { type: { nin: ["completed", "canceled", "duplicate"] } }
              } } } }) {
                nodes { id name targetDate sortOrder status progress project { name status { type } } }
                pageInfo { hasNextPage endCursor }
              }
            }
            """,
            ["projectMilestones"],
        )
        by_project: dict[str, list[dict]] = {}
        for m in sorted(nodes, key=lambda m: m["sortOrder"]):
            if m["project"]["status"]["type"] in ("completed", "canceled"):
                continue
            milestones = by_project.setdefault(m["project"]["name"], [])
            done = m["status"] == "done"
            milestones.append({"id": m["id"], "name": m["name"], "target_date": m["targetDate"],
                               "progress": round(m["progress"]), "done": done,
                               "next": not done and all(x["done"] for x in milestones)})
        return by_project

    def initiatives(self) -> list[dict]:
        """Active and planned Linear initiatives, Active first then by name: [{id, name, status}]."""
        nodes = self._paginate(
            """
            query($after: String) {
              initiatives(first: 100, after: $after) {
                nodes { id name status }
                pageInfo { hasNextPage endCursor }
              }
            }
            """,
            ["initiatives"],
        )
        keep = [
            {"id": n["id"], "name": n["name"], "status": n.get("status") or ""}
            for n in nodes
            if n.get("name") and str(n.get("status") or "").lower() != "completed"
        ]
        return sorted(keep, key=lambda i: (0 if i["status"].lower() == "active" else 1, i["name"].lower()))

    def initiative_with_projects(self, ref: str) -> tuple[str | None, list[dict]]:
        """Resolve an initiative by id or name -> (initiative_name, [{name, mine, status}]).
        Canceled projects and completed initiatives (on name lookup when active/planned matches exist)
        are excluded, and project names are deduplicated."""
        fields = "name status projects(first: 100) { nodes { name lead { isMe } status { type name } } }"
        attempts = (
            (f"query($ref: String!) {{ initiative(id: $ref) {{ {fields} }} }}", lambda d: [d.get("initiative")]),
            (f"query($ref: String!) {{ initiatives(first: 10, filter: {{ name: {{ eqIgnoreCase: $ref }} }}) {{ nodes {{ {fields} }} }} }}",
             lambda d: (d.get("initiatives") or {}).get("nodes") or []),
        )
        for query, initiatives in attempts:
            try:
                data = self.gql(query, {"ref": ref})
            except LinearError:
                continue
            found = [i for i in initiatives(data) if i]
            if not found:
                continue
            if len(found) > 1 or any(str(i.get("status") or "").lower() == "completed" for i in found):
                non_completed = [i for i in found if str(i.get("status") or "").lower() != "completed"]
                if non_completed:
                    # Prefer Active over Planned when multiple share a name
                    non_completed.sort(key=lambda i: 0 if str(i.get("status") or "").lower() == "active" else 1)
                    found = [non_completed[0]]
                else:
                    # Name lookup matched only Completed initiative(s); don't pull stale projects
                    if "initiatives(" in query:
                        return None, []
            chosen = found[0]
            projects: list[dict] = []
            seen: set[str] = set()
            for p in (chosen.get("projects") or {}).get("nodes") or []:
                if ((p.get("status") or {}).get("type") or "") == "canceled":
                    continue
                pname = p.get("name") or ""
                if not pname or pname in seen:
                    continue
                seen.add(pname)
                projects.append({
                    "name": pname,
                    "mine": bool((p.get("lead") or {}).get("isMe")),
                    "status": ((p.get("status") or {}).get("name") or ""),
                })
            return chosen.get("name") or None, projects
        return None, []

    def initiative_projects(self, ref: str) -> list[dict]:
        """Projects in an initiative, found by its name or id: [{name, mine (I lead it), status}],
        canceled ones left out. [] when the initiative isn't found or the query fails: the weekly
        check-in draft then groups by project instead."""
        return self.initiative_with_projects(ref)[1]

    def my_open_issues(self) -> list[dict]:
        return self._paginate(
            f"""
            query($after: String) {{
              viewer {{
                assignedIssues(
                  first: 100, after: $after,
                  filter: {{ state: {{ type: {{ nin: ["completed", "canceled", "duplicate"] }} }} }}
                ) {{
                  nodes {{ {ISSUE_FIELDS} }}
                  pageInfo {{ hasNextPage endCursor }}
                }}
              }}
            }}
            """,
            ["viewer", "assignedIssues"],
        )

    def my_blockers(self) -> dict[str, list[dict]]:
        """The open issues that block my open issues, by the id of mine: [{identifier, title}]. A blocker can be in any
        team and have any assignee. A separate query: when Linear refuses it, my_open_issues() still works."""
        nodes = self._paginate(
            """
            query($after: String) {
              viewer {
                assignedIssues(first: 50, after: $after, filter: {
                  state: { type: { nin: ["completed", "canceled", "duplicate"] } }, hasBlockedByRelations: { eq: true }
                }) {
                  nodes { id inverseRelations(first: 20) { nodes { type issue { identifier title state { type } } } } }
                  pageInfo { hasNextPage endCursor }
                }
              }
            }
            """,
            ["viewer", "assignedIssues"],
        )
        # shortcut: reads the 20 newest relations of an issue; read more pages when a blocker can be older than those
        found = {n["id"]: [{"identifier": r["issue"]["identifier"], "title": r["issue"]["title"]}
                           for r in n["inverseRelations"]["nodes"] if r["type"] == "blocks"
                           and r["issue"]["state"]["type"] not in ("completed", "canceled", "duplicate")] for n in nodes}
        return {issue_id: blockers for issue_id, blockers in found.items() if blockers}

    def due_date_history(self) -> list[dict]:
        """My open issues that have a due date, with their history (for due-date slips)."""
        return self._paginate(
            """
            query($after: String) {
              viewer {
                assignedIssues(
                  first: 25, after: $after,
                  filter: { state: { type: { nin: ["completed", "canceled", "duplicate"] } }, dueDate: { null: false } }
                ) {
                  nodes {
                    id identifier title url dueDate
                    labels { nodes { name parent { name } } }
                    history(first: 50) { nodes { createdAt fromDueDate toDueDate actor { name } } }
                  }
                  pageInfo { hasNextPage endCursor }
                }
              }
            }
            """,
            ["viewer", "assignedIssues"],
        )

    def waiting_since(self, state_name: str) -> dict[str, str]:
        """When each of my issues in the status ``state_name`` went into it, by issue id."""
        nodes = self._paginate(
            """
            query($after: String, $state: String!) {
              viewer {
                assignedIssues(first: 25, after: $after, filter: { state: { name: { eq: $state } } }) {
                  nodes { id createdAt history(first: 50) { nodes { createdAt toState { name } } } }
                  pageInfo { hasNextPage endCursor }
                }
              }
            }
            """,
            ["viewer", "assignedIssues"],
            {"state": state_name},
        )
        # shortcut: reads the 50 newest changes of an issue; read more pages when the status change can be older than those
        return {n["id"]: max((x["createdAt"] for x in n["history"]["nodes"] if (x["toState"] or {}).get("name") == state_name),
                             default=n["createdAt"]) for n in nodes}

    def touches(self, ids: list[str]) -> dict:
        """These issues while open, with their history and comments (stats.last_touched)."""
        # shortcut: reads 100 history entries and 100 comments per issue, the newest; enough for a day's work
        return self.gql(
            """
            query($ids: [ID!]) {
              issues(first: 50, filter: { id: { in: $ids }, state: { type: { nin: ["completed", "canceled", "duplicate"] } } }) {
                nodes {
                  id identifier
                  history(first: 100) { nodes { createdAt actor { id } fromDueDate toDueDate %s } }
                  comments(first: 100) { nodes { createdAt user { id } } }
                }
              }
            }
            """ % " ".join(WORK_FIELDS),
            {"ids": ids},
        )

    def issues_numbered(self, team_key: str, numbers: list[int]) -> list[dict]:
        """The issues of one team with these numbers. A number that Linear does not know is left out."""
        return self._paginate(
            f"""
            query($after: String, $filter: IssueFilter) {{
              issues(first: 100, after: $after, filter: $filter) {{
                nodes {{ {ISSUE_FIELDS} }}
                pageInfo {{ hasNextPage endCursor }}
              }}
            }}
            """,
            ["issues"],
            {"filter": {"team": {"key": {"eq": team_key}}, "number": {"in": numbers}}},
        )

    def my_completed_issues(self, since_iso: str) -> list[dict]:
        """Issues assigned to me that were completed (not canceled) since ``since_iso``."""
        return self._paginate(
            f"""
            query($after: String, $since: DateTimeOrDuration!) {{
              viewer {{
                assignedIssues(
                  first: 100, after: $after,
                  filter: {{ completedAt: {{ gte: $since }}, state: {{ type: {{ eq: "completed" }} }} }}
                ) {{
                  nodes {{ {ISSUE_FIELDS} }}
                  pageInfo {{ hasNextPage endCursor }}
                }}
              }}
            }}
            """,
            ["viewer", "assignedIssues"],
            {"since": since_iso},
        )

    def my_closed_issues(self, since_iso: str) -> list[dict]:
        """Issues assigned to me that are closed (completed, canceled or duplicate) and were touched
        since ``since_iso``."""
        return self._paginate(
            f"""
            query($after: String, $since: DateTimeOrDuration!) {{
              viewer {{
                assignedIssues(
                  first: 100, after: $after,
                  filter: {{ updatedAt: {{ gte: $since }}, state: {{ type: {{ in: ["completed", "canceled", "duplicate"] }} }} }}
                ) {{
                  nodes {{ {ISSUE_FIELDS} }}
                  pageInfo {{ hasNextPage endCursor }}
                }}
              }}
            }}
            """,
            ["viewer", "assignedIssues"],
            {"since": since_iso},
        )

    def my_issue_dates(self, since_iso: str, before_iso: str) -> list[dict]:
        """The dates, due date, status type, project and labels of my issues created before ``before_iso`` that are open or were
        closed (completed, canceled or duplicate) since ``since_iso``."""
        # Open by status type: in an ``or``, a null completedAt also returns issues closed before ``since_iso``.
        return self._paginate(
            """
            query($after: String, $since: DateTimeOrDuration!, $before: DateTimeOrDuration!) {
              viewer {
                assignedIssues(
                  first: 100, after: $after,
                  filter: { createdAt: { lt: $before }, or: [
                    { completedAt: { gte: $since } }, { canceledAt: { gte: $since } },
                    { state: { type: { nin: ["completed", "canceled", "duplicate"] } } }
                  ] }
                ) {
                  nodes { createdAt completedAt canceledAt dueDate state { type } project { name } labels { nodes { name parent { name } } } }
                  pageInfo { hasNextPage endCursor }
                }
              }
            }
            """,
            ["viewer", "assignedIssues"],
            {"since": since_iso, "before": before_iso},
        )

    # ---- writes -----------------------------------------------------------------------
    def create_issue(self, *, team_id: str, title: str, description: str, assignee_id: str,
                     state_id: str, priority: int, due_date: str | None,
                     label_ids: list[str], parent_id: str | None = None,
                     project_id: str | None = None, project_milestone_id: str | None = None,
                     subscriber_ids: list[str] | None = None) -> dict:
        fields = {
            "teamId": team_id,
            "title": title,
            "description": description,
            "assigneeId": assignee_id,
            "stateId": state_id,
            "priority": priority,
            "dueDate": due_date,
            "labelIds": label_ids,
        }
        if parent_id:
            fields["parentId"] = parent_id
        if project_id:
            fields["projectId"] = project_id
        if project_milestone_id:
            fields["projectMilestoneId"] = project_milestone_id
        if subscriber_ids:
            fields["subscriberIds"] = subscriber_ids
        data = self.gql(
            f"""
            mutation($input: IssueCreateInput!) {{
              issueCreate(input: $input) {{ success issue {{ {ISSUE_FIELDS} }} }}
            }}
            """,
            {"input": fields},
        )
        result = data["issueCreate"]
        if not result["success"]:
            raise LinearError("Linear did not create the issue.")
        return result["issue"]

    def create_client_label(self, name: str, group: dict) -> dict:
        """Add a label to the client label group, with the group's color and team (none for a workspace group)."""
        fields = {"name": name, "parentId": group["id"], "color": group["color"]}
        if group["team_id"]:
            fields["teamId"] = group["team_id"]
        data = self.gql(
            """
            mutation($input: IssueLabelCreateInput!) {
              issueLabelCreate(input: $input) { success issueLabel { id name } }
            }
            """,
            {"input": fields},
        )
        result = data["issueLabelCreate"]
        if not result["success"]:
            raise LinearError("Linear did not create the label.")
        return result["issueLabel"]

    def create_project(self, name: str, team_id: str) -> dict:
        """Add a project to the team."""
        data = self.gql(
            """
            mutation($input: ProjectCreateInput!) {
              projectCreate(input: $input) { success project { id name } }
            }
            """,
            {"input": {"name": name, "teamIds": [team_id]}},
        )
        result = data["projectCreate"]
        if not result["success"]:
            raise LinearError("Linear did not create the project.")
        return result["project"]

    def get_issue(self, id_or_identifier: str) -> dict:
        """Look an issue up by UUID or by identifier such as ENG-123."""
        data = self.gql(f"query($id: String!) {{ issue(id: $id) {{ {ISSUE_FIELDS} }} }}", {"id": id_or_identifier})
        if not data.get("issue"):
            raise LinearError(f"Issue {id_or_identifier} not found.")
        return data["issue"]

    def team_states(self, team_id: str) -> list[dict]:
        data = self.gql("query($id: String!) { team(id: $id) { states { nodes { id name type position } } } }",
                        {"id": team_id})
        return in_linear_order(data["team"]["states"]["nodes"])

    def create_comment(self, issue_id: str, body: str) -> str:
        """Add a comment; returns its id."""
        data = self.gql(
            "mutation($input: CommentCreateInput!) { commentCreate(input: $input) { success comment { id } } }",
            {"input": {"issueId": issue_id, "body": body}},
        )
        if not data["commentCreate"]["success"]:
            raise LinearError("Linear did not add the comment.")
        return (data["commentCreate"].get("comment") or {}).get("id") or ""

    def delete_comment(self, comment_id: str) -> None:
        data = self.gql("mutation($id: String!) { commentDelete(id: $id) { success } }", {"id": comment_id})
        if not data["commentDelete"]["success"]:
            raise LinearError("Linear did not delete the comment.")

    def delete_issue(self, issue_id: str) -> None:
        """Move an issue to Linear's trash (it can be restored from there for 30 days)."""
        data = self.gql("mutation($id: String!) { issueDelete(id: $id) { success } }", {"id": issue_id})
        if not data["issueDelete"]["success"]:
            raise LinearError("Linear did not delete the issue.")

    def restore_issue(self, issue_id: str) -> None:
        """Bring an issue back out of Linear's trash."""
        data = self.gql("mutation($id: String!) { issueUnarchive(id: $id) { success } }", {"id": issue_id})
        if not data["issueUnarchive"]["success"]:
            raise LinearError("Linear did not restore the issue.")

    def add_link(self, issue_id: str, url: str, title: str) -> str:
        """Attach a link to an issue; it shows in the issue's Links section. Returns its id."""
        data = self.gql(
            """
            mutation($input: AttachmentCreateInput!) {
              attachmentCreate(input: $input) { success attachment { id } }
            }
            """,
            {"input": {"issueId": issue_id, "url": url, "title": title}},
        )
        if not data["attachmentCreate"]["success"]:
            raise LinearError(f"Linear did not attach {url}.")
        return (data["attachmentCreate"].get("attachment") or {}).get("id") or ""

    def attachment_urls(self, issue_id: str) -> list[str]:
        """The URLs of the issue's links, in the order Linear gives them."""
        data = self.gql("query($id: String!) { issue(id: $id) { attachments(first: 100) { nodes { url } } } }",
                        {"id": issue_id})
        return [a["url"] for a in ((data.get("issue") or {}).get("attachments") or {}).get("nodes", [])]

    def issue_comments(self, issue_id: str) -> list[dict]:
        """Every comment on the issue: {body, createdAt}."""
        return self._paginate(
            """
            query($id: String!, $after: String) {
              issue(id: $id) {
                comments(first: 100, after: $after) {
                  nodes { body createdAt }
                  pageInfo { hasNextPage endCursor }
                }
              }
            }
            """,
            ["issue", "comments"],
            {"id": issue_id},
        )

    def delete_attachment(self, attachment_id: str) -> None:
        data = self.gql("mutation($id: String!) { attachmentDelete(id: $id) { success } }", {"id": attachment_id})
        if not data["attachmentDelete"]["success"]:
            raise LinearError("Linear did not remove the link.")

    def issue_preview(self, id_or_identifier: str) -> dict:
        """An issue with its description, assignee, recent comments and two levels of sub-issues, for a quick look."""
        data = self.gql(
            f"""
            query($id: String!) {{
              issue(id: $id) {{
                {ISSUE_FIELDS}
                description createdAt
                assignee {{ name }}
                comments(first: 50) {{ nodes {{ body createdAt user {{ name }} }} }}
                children(first: 50) {{ nodes {{
                  {ISSUE_FIELDS} assignee {{ name }}
                  children(first: 50) {{ nodes {{ {ISSUE_FIELDS} assignee {{ name }} }} }}
                }} }}
              }}
            }}
            """,
            {"id": id_or_identifier},
        )
        if not data.get("issue"):
            raise LinearError(f"Issue {id_or_identifier} not found.")
        return data["issue"]

    def update_issue(self, issue_id: str, changes: dict) -> dict:
        """``changes`` is an IssueUpdateInput, in Linear's field names."""
        data = self.gql(
            f"""
            mutation($id: String!, $input: IssueUpdateInput!) {{
              issueUpdate(id: $id, input: $input) {{ success issue {{ {ISSUE_FIELDS} }} }}
            }}
            """,
            {"id": issue_id, "input": changes},
        )
        result = data["issueUpdate"]
        if not result["success"]:
            raise LinearError("Linear did not update the issue.")
        return result["issue"]


def client_labels_of(issue: dict, client_group: str) -> list[dict]:
    """The issue's labels in the client label group (normally one)."""
    return [l for l in issue["labels"]["nodes"] if (l.get("parent") or {}).get("name") == client_group]


def client_label_of(issue: dict, client_group: str) -> str | None:
    found = client_labels_of(issue, client_group)
    return found[0]["name"] if found else None


def milestone_of(i: dict, milestones: dict[str, list[dict]] | None) -> dict | None:
    """The milestone of an issue or card (``project`` and ``milestone`` by name), from Linear.my_milestones."""
    return next((m for m in (milestones or {}).get(i.get("project") or "", []) if m["name"] == i.get("milestone")), None)


LEGAL_SUFFIXES = {"inc", "llc", "co", "corp", "corporation", "ltd", "company"}


def name_key(name: str) -> str:
    """Lowercase letters and digits without accents, and without a last word that is a legal suffix
    ("Globex, Inc." -> "globex", "Café" -> "cafe")."""
    words = [w for w in (re.sub(r"[\W_]", "", unicodedata.normalize("NFKD", w)) for w in name.lower().split()) if w]
    if len(words) > 1 and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return "".join(words)


def _names_of(label: str) -> list[str]:
    """A label's name and its other names: "A dba B", "A (fka B)" and "A (B)" also name A and B."""
    names = [label]
    for pattern in (r"(.+?)\s+dba\s+(.+)", r"(.+?)\s*\((?:fka\s+)?(.+?)\)\s*"):
        m = re.fullmatch(pattern, label, re.IGNORECASE)
        if m:
            names += [m.group(1), m.group(2)]
    return names


def matching_client_labels(name: str, labels: list[str]) -> list[str]:
    """The client labels that ``name`` names: one, none, or more than one for an unclear name. Case, accents,
    punctuation and a legal suffix do not count, and a label's other names count. Of two or more matches, the
    label with the same name wins."""
    key = name_key(name)
    found = [label for label in labels if any(name_key(n) == key for n in _names_of(label))]
    same = [label for label in found if label.lower() == name.strip().lower()]
    return same if len(same) == 1 else found


def list_of(client: str | None, settings: Settings) -> str:
    """The list of an issue or card with this client label: "client" or "internal"."""
    return "client" if client and settings.client_side else "internal"


def shape_issue(issue: dict, settings: Settings) -> dict:
    """Flatten a Linear issue for the app, and say which list it belongs to."""
    client = client_label_of(issue, settings.client_label_group)
    labels = [
        {"name": l["name"], "color": l.get("color")}
        for l in issue["labels"]["nodes"]
        if (l.get("parent") or {}).get("name") != settings.client_label_group
    ]
    return {
        "id": issue["id"],
        "identifier": issue["identifier"],
        "title": issue["title"],
        "url": issue["url"],
        "priority": issue["priority"],
        "estimate": issue.get("estimate"),
        "due_date": issue["dueDate"],
        "created_at": issue["createdAt"],
        "updated_at": issue["updatedAt"],
        "completed_at": issue.get("completedAt"),
        "state": issue["state"],
        "project": issue["project"]["name"] if issue.get("project") else None,
        "milestone": issue["projectMilestone"]["name"] if issue.get("projectMilestone") else None,
        "parent": issue.get("parent"),
        "client": client,
        "labels": labels,
        "list": list_of(client, settings),
        "category": categorize(issue["title"], [l["name"] for l in issue["labels"]["nodes"]],
                               label_types=settings.label_types),
    }
