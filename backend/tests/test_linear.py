import json

import httpx
import pytest

from todohub.config import Settings
from todohub.linear import ISSUE_FIELDS, Linear, LinearAuthError, LinearError, client_labels_of, matching_client_labels, shape_issue
from conftest import make_issue


def transport(handler):
    return httpx.MockTransport(handler)


TEAM = {"id": "t1", "key": "ENG", "name": "Engineering", "private": False}


def milestones(*nodes):
    return httpx.Response(200, json={"data": {"projectMilestones": {
        "nodes": list(nodes), "pageInfo": {"hasNextPage": False, "endCursor": None}}}})


def test_team_meta_paginates_labels_and_sends_raw_key():
    calls = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        calls.append(body)
        assert request.headers["authorization"] == "lin_key"
        if "projectMilestones" in body["query"]:      # out of order, as Linear may send them
            node = lambda id, name, order, status, project="Globex", project_status="started": {
                "id": id, "name": name, "targetDate": "2026-12-15" if id == "m2" else None, "sortOrder": order,
                "status": status, "progress": 61.6 if id == "m2" else 0,
                "project": {"name": project, "status": {"type": project_status}}}
            return milestones(node("m3", "Launch", 3, "unstarted"), node("m1", "Spec", 1, "done"),
                              node("m2", "Beta", 2, "overdue"), node("m9", "Docs", 0.5, "unstarted", "Initech"),
                              node("m0", "Old", 0, "unstarted", project_status="completed"))     # a completed Globex
        if "teams" in body["query"]:
            assert body["variables"] == {"key": "ENG", "group": "client"}
            return httpx.Response(200, json={"data": {
                "viewer": {"id": "me", "name": "Ada Lovelace"},
                "issueLabels": {"nodes": [
                    {"id": "x", "color": "#aaaaaa", "isGroup": False, "team": None},       # a plain label with the same name
                    {"id": "g1", "color": "#f7c8c1", "isGroup": True, "team": None}]},
                "teams": {"nodes": [{**TEAM, "states": {"nodes": [
                    {"id": "b", "name": "Todo", "type": "unstarted", "position": 2},
                    {"id": "a", "name": "Backlog", "type": "backlog", "position": 1}]}}]}}})
        if "projects" in body["query"]:
            if "status" in body["query"]:      # pretend this workspace only has the older field
                return httpx.Response(200, json={"errors": [{"message": "Cannot query field 'status'"}]})
            return httpx.Response(200, json={"data": {"team": {"projects": {"nodes": [
                {"id": "p1", "name": "Globex", "state": "started"},
                {"id": "p2", "name": "Old thing", "state": "completed"}]}}}})
        after = body["variables"]["after"]
        page = {"nodes": [{"id": "x", "name": "Vandelay"}], "pageInfo": {"hasNextPage": True, "endCursor": "c1"}} \
            if after is None else {"nodes": [{"id": "y", "name": "acme"}], "pageInfo": {"hasNextPage": False, "endCursor": None}}
        return httpx.Response(200, json={"data": {"issueLabels": page}})

    meta = Linear("lin_key", transport=transport(handler)).team_meta("ENG", "client")
    assert [s["name"] for s in meta.states] == ["Backlog", "Todo"]
    assert [l["name"] for l in meta.client_labels] == ["acme", "Vandelay"]
    assert meta.viewer_id == "me" and meta.viewer_name == "Ada Lovelace" and len(calls) == 6
    assert meta.projects == [{"id": "p1", "name": "Globex"}]
    assert meta.milestones == {
        "Initech": [{"id": "m9", "name": "Docs", "target_date": None, "progress": 0, "done": False, "next": True}],
        "Globex": [{"id": "m1", "name": "Spec", "target_date": None, "progress": 0, "done": True, "next": False},
                   {"id": "m2", "name": "Beta", "target_date": "2026-12-15", "progress": 62, "done": False, "next": True},
                   {"id": "m3", "name": "Launch", "target_date": None, "progress": 0, "done": False, "next": False}]}
    assert meta.client_group == {"id": "g1", "color": "#f7c8c1", "team_id": None}
    assert meta.team == TEAM and meta.team_id == "t1"      # your team, as the list of card teams shows it


def test_team_meta_works_without_milestones():
    def handler(request):
        body = json.loads(request.content)
        if "projectMilestones" in body["query"]:
            return httpx.Response(200, json={"errors": [{"message": "Query too complex"}]})
        if "teams" in body["query"]:
            return httpx.Response(200, json={"data": {"viewer": {"id": "me", "name": "Ada Lovelace"},
                "teams": {"nodes": [{**TEAM, "states": {"nodes": []}}]}, "issueLabels": {"nodes": []}}})
        if "projects" in body["query"]:
            return httpx.Response(200, json={"data": {"team": {"projects": {"nodes": [{"id": "p1", "name": "Globex"}]}}}})
        return httpx.Response(200, json={"data": {"issueLabels": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}})

    meta = Linear("k", transport=transport(handler)).team_meta("ENG", "client")
    assert meta.milestones == {} and meta.projects == [{"id": "p1", "name": "Globex"}]


def test_team_meta_client_group_is_the_workspace_or_this_teams_group():
    def group_of(nodes):
        def handler(request):
            body = json.loads(request.content)
            if "teams" in body["query"]:
                return httpx.Response(200, json={"data": {"viewer": {"id": "me", "name": "Ada Lovelace"},
                    "teams": {"nodes": [{**TEAM, "states": {"nodes": []}}]}, "issueLabels": {"nodes": nodes}}})
            if "projects" in body["query"]:
                return httpx.Response(200, json={"data": {"team": {"projects": {"nodes": []}}}})
            if "projectMilestones" in body["query"]:
                return milestones()
            return httpx.Response(200, json={"data": {"issueLabels": {
                "nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}})
        return Linear("k", transport=transport(handler)).team_meta("ENG", "client").client_group

    other_team = {"id": "g2", "color": "#000000", "isGroup": True, "team": {"id": "t2"}}
    assert group_of([]) is None
    assert group_of([other_team]) is None
    assert group_of([other_team, {"id": "g1", "color": "#f7c8c1", "isGroup": True, "team": {"id": "t1"}}]) \
        == {"id": "g1", "color": "#f7c8c1", "team_id": "t1"}


def test_errors():
    def handler(request):
        return httpx.Response(200, json={"errors": [{"message": "Entity not found"}]})

    with pytest.raises(LinearError, match="Entity not found"):
        Linear("k", transport=transport(handler)).update_issue("x", {"priority": 1})

    with pytest.raises(LinearError, match="401"):
        Linear("k", transport=transport(lambda r: httpx.Response(401))).my_open_issues()


def test_network_and_http_errors_become_linear_errors(caplog):
    def boom(request):
        raise httpx.ConnectError("offline")

    with pytest.raises(LinearError) as e:
        Linear("k", transport=transport(boom)).my_open_issues()
    assert str(e.value) == "Can't reach Linear. Check your internet connection." and "offline" in caplog.text
    with pytest.raises(LinearError, match="HTTP 503"):
        Linear("k", transport=transport(lambda r: httpx.Response(503, text="down"))).my_open_issues()


def test_missing_team():
    def handler(request):
        return httpx.Response(200, json={"data": {"viewer": {"id": "me", "name": "Ada Lovelace"}, "teams": {"nodes": []}}})

    with pytest.raises(LinearError, match="No Linear team"):
        Linear("k", transport=transport(handler)).team_meta("ENG", "client")


def test_shape_issue_buckets():
    settings = Settings()
    raw_client = make_issue("ENG-1", "a", client="Globex")
    raw_client["estimate"] = 3
    client_issue = shape_issue(raw_client, settings)
    assert client_issue["list"] == "client"
    assert client_issue["estimate"] == 3
    assert client_issue["created_at"] == "2026-10-20T12:00:00Z"
    assert client_issue["labels"] == [{"name": "Bug", "color": None}]
    shaped = shape_issue(make_issue("ENG-2", "b"), settings)
    assert shaped["list"] == "internal" and shaped["client"] is None and shaped["estimate"] is None
    assert shaped["labels"] == [{"name": "Bug", "color": None}]


def test_team_meta_and_team_states_order_states_like_linear():
    states = {"nodes": [
        {"id": "c", "name": "Canceled", "type": "canceled", "position": 0},
        {"id": "d", "name": "Duplicate", "type": "duplicate", "position": 1},
        {"id": "p", "name": "In Progress", "type": "started", "position": 2},
        {"id": "t", "name": "Todo", "type": "unstarted", "position": 3},
        {"id": "w", "name": "Pending", "type": "unstarted", "position": 1.5},
        {"id": "x", "name": "Done", "type": "completed", "position": -1},
        {"id": "b", "name": "Backlog", "type": "backlog", "position": 9}]}

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        if "teams" in body["query"]:
            return httpx.Response(200, json={"data": {"viewer": {"id": "me", "name": "Ada Lovelace"}, "teams": {"nodes": [{**TEAM, "states": states}]},
                "issueLabels": {"nodes": []}}})
        if "projects" in body["query"]:
            return httpx.Response(200, json={"data": {"team": {"projects": {"nodes": []}}}})
        if "projectMilestones" in body["query"]:
            return milestones()
        if "states" in body["query"]:          # another team's statuses
            return httpx.Response(200, json={"data": {"team": {"states": states}}})
        return httpx.Response(200, json={"data": {"issueLabels": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}})

    linear = Linear("k", transport=transport(handler))
    in_order = ["Backlog", "Pending", "Todo", "In Progress", "Done", "Canceled", "Duplicate"]
    assert [s["name"] for s in linear.team_meta("ENG", "client").states] == in_order
    assert [s["name"] for s in linear.team_states("t2")] == in_order


def test_fetch_upload_only_linear_images_and_key_stays_with_linear():
    seen = []

    def handler(request: httpx.Request):
        seen.append((request.url.host, request.headers.get("authorization"), request.headers.get("content-type")))
        if request.url.host == "uploads.linear.app":
            if request.url.path.endswith("/moved"):
                return httpx.Response(302, headers={"location": "https://storage.example.com/signed/abc"})
            if request.url.path.endswith("/page"):
                return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>")
            if request.url.path.endswith("/huge"):
                return httpx.Response(200, headers={"content-type": "image/png"}, content=b"x" * (16 * 1024 * 1024))
            if request.url.path.endswith("/gone"):
                return httpx.Response(403)
            return httpx.Response(200, headers={"content-type": "image/png; charset=binary"}, content=b"\x89PNG")
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"jpeg")

    lin = Linear("lin_key", transport=transport(handler))
    assert lin.fetch_upload("https://uploads.linear.app/org/a/b") == (b"\x89PNG", "image/png")
    assert seen[-1] == ("uploads.linear.app", "lin_key", None)            # the key, and no JSON content type
    assert lin.fetch_upload("https://uploads.linear.app/org/moved") == (b"jpeg", "image/jpeg")
    assert seen[-1][0] == "storage.example.com" and seen[-1][1] is None    # never sent to another host
    for bad in ("https://evil.example.com/x.png", "http://uploads.linear.app/a", "javascript:alert(1)",
                "https://uploads.linear.app.evil.com/a"):
        with pytest.raises(LinearError, match="Only images stored on Linear"):
            lin.fetch_upload(bad)
    with pytest.raises(LinearError, match="isn't an image"):
        lin.fetch_upload("https://uploads.linear.app/org/page")
    with pytest.raises(LinearError, match="too large"):
        lin.fetch_upload("https://uploads.linear.app/org/huge")
    with pytest.raises(LinearError, match="refused"):
        lin.fetch_upload("https://uploads.linear.app/org/gone")


def test_delete_and_restore_issue():
    sent = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        sent.append(body)
        key = "issueDelete" if "issueDelete" in body["query"] else "issueUnarchive"
        return httpx.Response(200, json={"data": {key: {"success": body["variables"]["id"] != "bad"}}})

    linear = Linear("lin_key", transport=transport(handler))
    linear.delete_issue("i1")
    linear.restore_issue("i1")
    assert "issueDelete" in sent[0]["query"] and "issueUnarchive" in sent[1]["query"]
    assert sent[1]["variables"] == {"id": "i1"}
    with pytest.raises(LinearError):
        linear.restore_issue("bad")


def test_client_labels_of_returns_the_ones_in_the_client_group():
    issue = make_issue("ENG-1", "Rebin Globex grades", client="Globex")
    assert [l["id"] for l in client_labels_of(issue, "client")] == ["l-Globex"]
    assert client_labels_of(make_issue("ENG-2", "Fix the copy"), "client") == []


def test_my_blockers_are_the_open_issues_that_block_mine():
    sent = []

    def relation(kind, identifier, state):
        return {"type": kind, "issue": {"identifier": identifier, "title": f"About {identifier}", "state": {"type": state}}}

    def handler(request):
        sent.append(json.loads(request.content)["query"])
        return httpx.Response(200, json={"data": {"viewer": {"assignedIssues": {
            "nodes": [{"id": "i1", "inverseRelations": {"nodes": [
                relation("blocks", "OPS-4", "started"), relation("related", "ENG-7", "started"),
                relation("blocks", "ENG-8", "completed"), relation("blocks", "ENG-9", "canceled"),
                relation("blocks", "ENG-10", "duplicate"), relation("blocks", "ENG-3", "backlog")]}}],
            "pageInfo": {"hasNextPage": False, "endCursor": None}}}}})

    assert Linear("k", transport=transport(handler)).my_blockers() == {
        "i1": [{"identifier": "OPS-4", "title": "About OPS-4"}, {"identifier": "ENG-3", "title": "About ENG-3"}]}
    assert "hasBlockedByRelations: { eq: true }" in sent[0] and "inverseRelations(first: 20)" in sent[0]


def test_waiting_since_is_the_last_change_to_the_status():
    def change(at, state):
        return {"createdAt": at, "toState": state and {"name": state}}

    def handler(request):
        assert json.loads(request.content)["variables"]["state"] == "Pending"
        return httpx.Response(200, json={"data": {"viewer": {"assignedIssues": {
            "nodes": [
                {"id": "i1", "createdAt": "2026-11-01", "history": {"nodes": [
                    change("2026-11-09", None), change("2026-11-07", "Pending"), change("2026-11-05", "Todo"), change("2026-11-03", "Pending")]}},
                {"id": "i2", "createdAt": "2026-11-02", "history": {"nodes": []}}],           # made in that status
            "pageInfo": {"hasNextPage": False, "endCursor": None}}}}})

    assert Linear("k", transport=transport(handler)).waiting_since("Pending") == {"i1": "2026-11-07", "i2": "2026-11-02"}


def test_issues_carry_linears_branch_name():
    from todohub.linear import ISSUE_FIELDS

    fields = ISSUE_FIELDS.split()
    assert "branchName" in fields
    assert "estimate" in fields


LABELS = ["Globex", "PiedPiper", "Initech dba Initrode", "Hooli (fka Nucleus)", "Umbrella (Cypress)",
          "Acme Bolt Company", "Zinc", "Vandelay DBA Kramerica", "Café Nervosa", "Sandbar", "Stark (EU) Holdings"]


@pytest.mark.parametrize("name,expected", [
    ("globex", ["Globex"]),
    ("Globex, Inc.", ["Globex"]),
    ("GLOBEX LLC", ["Globex"]),
    ("Pied-Piper", ["PiedPiper"]),
    ("Initrode", ["Initech dba Initrode"]),
    ("initech", ["Initech dba Initrode"]),
    ("Nucleus", ["Hooli (fka Nucleus)"]),
    ("hooli", ["Hooli (fka Nucleus)"]),
    ("Cypress", ["Umbrella (Cypress)"]),
    ("Zinc", ["Zinc"]),
    ("Zinc Inc", ["Zinc"]),
    ("Kramerica", ["Vandelay DBA Kramerica"]),     # any case of dba
    ("cafe nervosa", ["Café Nervosa"]),            # accents do not count
    ("San", []),                                   # dba needs a space on each side ("Sandbar")
    ("EU", []),                                    # other names come from parentheses at the end only
    ("Globex Mining", []),      # no partial match
    ("ABC", []),                # no initials ("Acme Bolt Company")
    ("Inc.", []),
    ("", []),
])
def test_matching_client_labels(name, expected):
    assert matching_client_labels(name, LABELS) == expected


def test_matching_client_labels_with_two_matches():
    assert matching_client_labels("globex", ["Globex, Inc.", "Globex"]) == ["Globex"]   # the same name wins
    assert matching_client_labels("Globex Corp", ["Globex, Inc.", "Globex LLC"]) == ["Globex, Inc.", "Globex LLC"]


def test_create_client_label_uses_the_groups_color_and_team():
    sent = []

    def handler(request):
        body = json.loads(request.content)
        sent.append(body["variables"]["input"])
        return httpx.Response(200, json={"data": {"issueLabelCreate": {
            "success": True, "issueLabel": {"id": "l9", "name": "Hooli"}}}})

    linear = Linear("k", transport=transport(handler))
    assert linear.create_client_label("Hooli", {"id": "g1", "color": "#f7c8c1", "team_id": None}) \
        == {"id": "l9", "name": "Hooli"}
    linear.create_client_label("Hooli", {"id": "g2", "color": "#000000", "team_id": "t1"})
    assert sent == [{"name": "Hooli", "parentId": "g1", "color": "#f7c8c1"},
                    {"name": "Hooli", "parentId": "g2", "color": "#000000", "teamId": "t1"}]


def test_create_client_label_refused():
    def handler(request):
        return httpx.Response(200, json={"errors": [{"message": "Only admins can create labels"}]})

    with pytest.raises(LinearError, match="Only admins"):
        Linear("k", transport=transport(handler)).create_client_label("Hooli", {"id": "g1", "color": "#fff", "team_id": None})


def test_create_project_sends_the_name_and_team():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["variables"]["input"])
        return httpx.Response(200, json={"data": {"projectCreate": {
            "success": True, "project": {"id": "p9", "name": "Hooli"}}}})

    assert Linear("k", transport=transport(handler)).create_project("Hooli", "t1") == {"id": "p9", "name": "Hooli"}
    assert sent == [{"name": "Hooli", "teamIds": ["t1"]}]


def test_create_project_refused():
    def handler(request):
        return httpx.Response(200, json={"data": {"projectCreate": {"success": False, "project": None}}})

    with pytest.raises(LinearError, match="did not create the project"):
        Linear("k", transport=transport(handler)).create_project("Hooli", "t1")


def test_my_issue_dates_asks_for_open_issues_and_the_ones_closed_since():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"data": {"viewer": {"assignedIssues": {
            "nodes": [{"id": "i1"}], "pageInfo": {"hasNextPage": False, "endCursor": None}}}}})

    assert Linear("lin_key", transport=transport(handler)).my_issue_dates("2026-10-05T04:00:00+00:00", "2026-11-02T05:00:00+00:00") == [{"id": "i1"}]
    assert calls[0]["variables"] == {"since": "2026-10-05T04:00:00+00:00", "before": "2026-11-02T05:00:00+00:00", "after": None}
    query = " ".join(calls[0]["query"].split())
    assert ('createdAt: { lt: $before }, or: [ { completedAt: { gte: $since } }, { canceledAt: { gte: $since } }, '
            '{ state: { type: { nin: ["completed", "canceled", "duplicate"] } } } ]') in query
    assert "createdAt completedAt canceledAt dueDate state { type } project { name } labels { nodes { name parent { name } } }" in query


def test_touches_asks_for_open_issues_with_my_history_and_comments():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"data": {"issues": {"nodes": []}}})

    Linear("lin_key", transport=transport(handler)).touches(["i1", "i2"])
    assert calls[0]["variables"] == {"ids": ["i1", "i2"]}
    query = " ".join(calls[0]["query"].split())
    assert 'id: { in: $ids }, state: { type: { nin: ["completed", "canceled", "duplicate"] } }' in query
    assert "viewer" not in query
    assert ("createdAt actor { id } fromDueDate toDueDate toStateId toTitle updatedDescription toPriority toAssigneeId "
            "toProjectId toEstimate toCycleId toParentId addedLabelIds removedLabelIds") in query
    assert "comments(first: 100) { nodes { createdAt user { id } } }" in query


def test_my_closed_issues_asks_for_every_closed_status_type():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"data": {"viewer": {"assignedIssues": {
            "nodes": [{"id": "i1"}], "pageInfo": {"hasNextPage": False, "endCursor": None}}}}})

    assert Linear("lin_key", transport=transport(handler)).my_closed_issues("2026-11-10T00:00:00+00:00") == [{"id": "i1"}]
    assert calls[0]["variables"] == {"since": "2026-11-10T00:00:00+00:00", "after": None}
    assert 'state: { type: { in: ["completed", "canceled", "duplicate"] } }' in calls[0]["query"]


def test_issue_comments_reads_every_page():
    def handler(request: httpx.Request):
        body = json.loads(request.content)
        assert body["variables"]["id"] == "id-ENG-1"
        if body["variables"]["after"] is None:
            page = {"nodes": [{"body": "a", "createdAt": "2026-11-17T10:00:00.000Z"}],
                    "pageInfo": {"hasNextPage": True, "endCursor": "c1"}}
        else:
            page = {"nodes": [{"body": "b", "createdAt": "2026-11-18T10:00:00.000Z"}],
                    "pageInfo": {"hasNextPage": False, "endCursor": None}}
        return httpx.Response(200, json={"data": {"issue": {"comments": page}}})

    comments = Linear("lin_key", transport=transport(handler)).issue_comments("id-ENG-1")
    assert [c["body"] for c in comments] == ["a", "b"]


def test_teams_lists_the_teams_by_name():
    def handler(request):
        assert "teams(first: 250)" in json.loads(request.content)["query"]
        return httpx.Response(200, json={"data": {"teams": {"nodes": [
            {"id": "t2", "key": "ME", "name": "my tasks", "private": True},
            {"id": "t1", "key": "ENG", "name": "Engineering", "private": False}]}}})

    assert [t["key"] for t in Linear("k", transport=transport(handler)).teams()] == ["ENG", "ME"]


def test_users_lists_the_active_users_by_name():
    def handler(request):
        assert "active: { eq: true }" in json.loads(request.content)["query"]
        return httpx.Response(200, json={"data": {"users": {"nodes": [
            {"id": "u2", "name": "sam"}, {"id": "u1", "name": "Ada"}]}}})

    assert [u["id"] for u in Linear("k", transport=transport(handler)).users()] == ["u1", "u2"]


def test_team_members_lists_the_members_of_a_team_by_name():
    def handler(request):
        body = json.loads(request.content)
        assert "members(first: 250)" in body["query"] and body["variables"] == {"id": "t2"}
        return httpx.Response(200, json={"data": {"team": {"members": {"nodes": [
            {"id": "u2", "name": "sam"}, {"id": "u1", "name": "Ada"}]}}}})

    assert [u["id"] for u in Linear("k", transport=transport(handler)).team_members("t2")] == ["u1", "u2"]


def test_create_issue_sends_subscribers_only_when_given():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["variables"]["input"])
        return httpx.Response(200, json={"data": {"issueCreate": {"success": True, "issue": {"id": "i1"}}}})

    lin = Linear("k", transport=transport(handler))
    kw = dict(team_id="t1", title="x", description="", assignee_id="u-sam", state_id="s1", priority=0,
              due_date=None, label_ids=[])
    lin.create_issue(**kw, subscriber_ids=["me"])
    lin.create_issue(**kw)
    assert sent[0]["subscriberIds"] == ["me"] and sent[0]["assigneeId"] == "u-sam"
    assert "subscriberIds" not in sent[1]


def test_a_refused_key_is_a_linear_auth_error():
    with pytest.raises(LinearAuthError, match="401"):
        Linear("k", transport=transport(lambda r: httpx.Response(401))).viewer_name()
    refused = {"errors": [{"message": "Authentication required, not authenticated",
                           "extensions": {"code": "AUTHENTICATION_ERROR"}}]}
    with pytest.raises(LinearAuthError, match="Authentication required"):
        Linear("k", transport=transport(lambda r: httpx.Response(400, json=refused))).viewer_name()


def test_linear_being_down_is_not_an_auth_error():
    def boom(request):
        raise httpx.ConnectError("offline")

    with pytest.raises(LinearError) as caught:
        Linear("k", transport=transport(boom)).viewer_name()
    assert not isinstance(caught.value, LinearAuthError)


def test_viewer_name():
    def ok(request):
        assert "viewer" in json.loads(request.content)["query"]
        return httpx.Response(200, json={"data": {"viewer": {"name": "Ada Lovelace"}}})

    assert Linear("k", transport=transport(ok)).viewer_name() == "Ada Lovelace"


def test_issues_numbered_queries_and_paginates():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append((body["query"], body["variables"]))
        if body["variables"]["after"] is None:
            return httpx.Response(200, json={"data": {"issues": {
                "nodes": [{"id": "i1", "identifier": "ENG-7", "title": "First"}],
                "pageInfo": {"hasNextPage": True, "endCursor": "c1"},
            }}})
        return httpx.Response(200, json={"data": {"issues": {
            "nodes": [{"id": "i2", "identifier": "ENG-12", "title": "Second"}],
            "pageInfo": {"hasNextPage": False, "endCursor": None},
        }}})

    got = Linear("k", transport=transport(handler)).issues_numbered("ENG", [7, 12])
    assert [i["identifier"] for i in got] == ["ENG-7", "ENG-12"]
    assert len(calls) == 2
    assert "issues(first: 100, after: $after, filter: $filter)" in calls[0][0]
    assert ISSUE_FIELDS in calls[0][0]
    assert calls[0][1] == {"filter": {"team": {"key": {"eq": "ENG"}}, "number": {"in": [7, 12]}}, "after": None}
    assert calls[1][1] == {"filter": {"team": {"key": {"eq": "ENG"}}, "number": {"in": [7, 12]}}, "after": "c1"}
