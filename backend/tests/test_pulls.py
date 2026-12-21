import json
import sys
from datetime import date

import pytest
from fastapi.testclient import TestClient

from todohub import pulls
from todohub.api import create_app
from todohub.config import load_settings
from todohub.db import DB

ME = "thib"


@pytest.fixture
def settings():
    return load_settings()


def person(login):
    return {"__typename": "User", "login": login}


def thread(starter, resolved=False, comments=1, body="Rename it.", path="api/report.py", line=88):
    return {"isResolved": resolved, "path": path, "line": line, "originalLine": line,
            "first": {"totalCount": comments, "nodes": [{"author": starter, "body": body, "createdAt": "2026-11-13T09:00:00Z"}]}}


def pr(number, title="Report list page", head="thib/eng-716-report-list", base="main", draft=False, decision=None,
       rollup=None, comments=(), threads=(), requests=(), reviews=(), asked=(), mergeable="MERGEABLE", unread=0, reviewed_at=None):
    return {
        "number": number, "title": title, "url": f"https://github.com/initech/platform/pull/{number}",
        "isDraft": draft, "createdAt": "2026-11-01T10:00:00Z", "updatedAt": "2026-11-13T10:00:00Z",
        "additions": 10, "deletions": 2, "reviewDecision": decision, "mergeable": mergeable,
        "baseRefName": base, "headRefName": head, "repository": {"nameWithOwner": "initech/platform"},
        "author": {"login": ME},
        "comments": {"nodes": [{"author": a} for a in comments]},
        "reviewThreads": {"totalCount": len(threads) + unread, "nodes": list(threads)},
        "reviewRequests": {"nodes": [{"requestedReviewer": r} for r in requests]},
        "latestReviews": {"nodes": [{"author": a, "state": s, "submittedAt": "2026-11-12T10:00:00Z"} for a, s in reviews]},
        "viewerLatestReview": reviewed_at and {"submittedAt": reviewed_at},
        "timelineItems": {"nodes": [{"createdAt": at, "requestedReviewer": r} for r, at in asked]},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": rollup}}]},
    }


def checks(state, *nodes):
    return {"state": state, "contexts": {"totalCount": len(nodes), "nodes": list(nodes)}}


def run(name, conclusion="SUCCESS", status="COMPLETED"):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion,
            "startedAt": "2026-11-13T10:00:00Z", "completedAt": "2026-11-13T10:01:12Z",
            "detailsUrl": f"https://github.com/initech/platform/actions/runs/7/{name}"}


FAKE_GH = """
import json, pathlib, sys
tmp, args = pathlib.Path(__file__).parent, sys.argv[1:]
ids = [a.removeprefix("ids[]=") for a in args if a.startswith("ids[]=")]
call = (f"nodes={len(ids)}" if ids else "one" if any(a.startswith("owner=") for a in args)
        else "weekly" if any("is:merged" in a or "updated:>=" in a for a in args) else "search")
with open(tmp / "calls.txt", "a") as f:
    print(call, file=f)
for a in args:
    if a.startswith("query="):
        (tmp / "query.txt").write_text(a)
        with open(tmp / "queries.txt", "a") as f:
            print(a, file=f)
if ids:
    prs = json.loads((tmp / "prs.json").read_text())
    print(json.dumps({"data": {"nodes": [prs[i] for i in ids]}}))
else:
    print((tmp / f"{call}.json").read_text())
"""


def fake_gh(tmp_path, settings, mine=(), review=(), reviewed=()):
    """A gh that answers the search and the reads by id for the given pull requests, and logs each call in
    calls.txt ("search", "nodes=<ids>", "one" or "weekly"), the last GraphQL query in query.txt and all of them
    in queries.txt. A read of one pull request prints one.json, and each query of the weekly read prints weekly.json."""
    (tmp_path / "search.json").write_text(json.dumps({"data": {
        "viewer": {"login": ME},
        **{side: {"issueCount": len(prs), "nodes": [{"id": f"PR_{p['number']}"} for p in prs]}
           for side, prs in (("mine", mine), ("review", review), ("reviewed", reviewed))},
    }}))
    (tmp_path / "prs.json").write_text(json.dumps({f"PR_{p['number']}": p for p in [*mine, *review, *reviewed]}))
    gh = tmp_path / "gh"
    gh.write_text(f"#!{sys.executable} -S\n{FAKE_GH}")
    gh.chmod(0o755)
    settings.gh_path = str(gh)
    return tmp_path / "calls.txt"


def test_read_shapes_mine(settings, tmp_path):
    bot = {"__typename": "Bot", "login": "linear-code"}
    fake_gh(tmp_path, settings, mine=[
        pr(1, head="thib/eng-716-report-list", decision="CHANGES_REQUESTED",
           rollup=checks("FAILURE", run("lint", "FAILURE"), run("test"), run("build", None, "IN_PROGRESS")),
           comments=[person("ana"), bot, bot],
           threads=[thread(person("ana"), comments=2), thread(person("raj")),
                    thread(person("ana"), resolved=True), thread(bot)],
           requests=[person("raj"), {"__typename": "Bot", "login": "copilot"}],
           reviews=[(person("ana"), "CHANGES_REQUESTED"), (bot, "APPROVED")],
           asked=[(person("raj"), "2026-11-10T10:00:00Z"), (person("raj"), "2026-11-12T10:00:00Z")]),
        pr(2, title="ENG-719: Paginate the report list", head="thib/paginate", base="thib/eng-716-report-list",
           draft=True, rollup=checks("PENDING", run("lint"), run("test", None, "QUEUED")), mergeable="CONFLICTING"),
        pr(3, head="thib/readme", reviews=[(person("raj"), "APPROVED")], unread=4),
    ])
    d = pulls.read(settings)
    first, second, third = d["mine"]
    assert d["login"] == ME and d["mine_total"] == 3
    assert first["stage"] == "changes_requested" and first["refs"] == ["ENG-716"]
    assert first["ci"] == {"state": "failing", "total": 3, "done": 2, "failing": [{"name": "lint", "seconds": 72, "url": "https://github.com/initech/platform/actions/runs/7/lint"}]}
    assert first["comments"] == 1 + 2 + 1 + 1          # ana's comment, then the people's threads; no bots
    assert first["open_threads"] == 2                  # the third is resolved; the bot's is left out
    assert first["threads"][0]["author"] == "ana" and first["threads"][0]["path"] == "api/report.py"
    assert first["reviewers"] == [{"login": "raj", "state": "waiting", "at": "2026-11-12T10:00:00Z"},
                                  {"login": "ana", "state": "changes_requested", "at": "2026-11-12T10:00:00Z"}]
    assert first["stacked_on"] is None
    assert second["stage"] == "draft" and second["stacked_on"] == 1 and second["conflicts"]
    assert second["ci"]["state"] == "running" and second["ci"]["done"] == 1
    assert second["refs"] == ["ENG-719"]
    # no review decision (the branch needs none): the reviews decide
    assert third["stage"] == "approved" and third["ci"]["state"] == "none"
    assert first["threads_unread"] == 0 and third["threads_unread"] == 4     # older threads than the newest 30


def test_read_review_requests(settings, tmp_path):
    team = {"__typename": "Team", "name": "platform"}
    fake_gh(tmp_path, settings, review=[
        pr(5, requests=[person(ME)], reviewed_at="2026-11-05T10:00:00Z",     # latestReviews leaves out who is asked again
           asked=[(person(ME), "2026-11-02T10:00:00Z"), (person(ME), "2026-11-11T10:00:00Z")]),
        pr(6, requests=[team], asked=[(team, "2026-11-09T10:00:00Z")]),
        pr(7, requests=[team]),
    ])
    five, six, seven = pulls.read(settings)["review"]
    assert five["asked_at"] == "2026-11-11T10:00:00Z" and five["reviewed_at"] == "2026-11-05T10:00:00Z"
    assert six["asked_at"] == "2026-11-09T10:00:00Z" and six["reviewed_at"] is None
    assert seven["asked_at"] == "2026-11-01T10:00:00Z"       # no request event: when it was opened


def test_read_reviewed(settings, tmp_path):
    fake_gh(tmp_path, settings, review=[pr(5)], reviewed=[pr(8, reviewed_at="2026-11-12T10:00:00Z"), pr(9)])
    d = pulls.read(settings)
    assert [p["number"] for p in d["review"]] == [5] and d["review_total"] == 1
    # your only review of #9 is not submitted yet
    assert [(p["number"], p["reviewed_at"]) for p in d["reviewed"]] == [(8, "2026-11-12T10:00:00Z")] and d["reviewed_total"] == 1


def test_read_asks_github_for_10_pull_requests_at_a_time(settings, tmp_path):
    # GitHub stops a query after about 10 seconds; 47 pull requests in one query took 11.
    calls = fake_gh(tmp_path, settings, mine=[pr(n) for n in range(1, 24)], review=[pr(n) for n in range(30, 33)],
                    reviewed=[pr(n, reviewed_at="2026-11-12T10:00:00Z") for n in range(40, 46)])
    d = pulls.read(settings)
    assert [p["number"] for p in d["mine"]] == list(range(1, 24))     # in the search's order
    assert [p["number"] for p in d["review"]] == [30, 31, 32]
    assert [p["number"] for p in d["reviewed"]] == list(range(40, 46))
    assert d["mine_total"] == 23 and d["review_total"] == 3
    assert sorted(calls.read_text().split()) == ["nodes=10", "nodes=10", "nodes=10", "nodes=2", "search"]


def test_pulls_endpoint_caches_and_keeps_the_last_read(settings, tmp_path):
    calls = fake_gh(tmp_path, settings, mine=[pr(1)])
    client = TestClient(create_app(settings, DB(settings.db_path)))
    body = client.get("/api/pulls").json()
    assert [p["number"] for p in body["mine"]] == [1] and body["read_at"] and body["error"] is None
    client.get("/api/pulls")
    assert calls.read_text().split() == ["search", "nodes=1"]    # read once, then from the cache

    (tmp_path / "gh").write_text("#!/bin/sh\necho 'To get started with GitHub CLI, please run:  gh auth login' >&2\nexit 4\n")
    body = client.get("/api/pulls?refresh=true").json()
    assert body["error"] == "gh is not signed in. Run gh auth login in a terminal." and body["error_at"]
    assert [p["number"] for p in body["mine"]] == [1]    # what was read before


def test_refresh_one_pull_request(settings, tmp_path):
    fake_gh(tmp_path, settings, mine=[pr(1, head="thib/a"), pr(2, head="thib/b", base="thib/a")], review=[pr(5)],
            reviewed=[pr(8, reviewed_at="2026-11-12T10:00:00Z")])
    client = TestClient(create_app(settings, DB(settings.db_path)))
    assert client.post("/api/pulls/initech/platform/2").status_code == 409      # no list read yet
    read_at = client.get("/api/pulls").json()["read_at"]

    def again(number, state="OPEN", **kw):
        (tmp_path / "one.json").write_text(json.dumps({"data": {
            "viewer": {"login": ME}, "repository": {"pullRequest": {**pr(number, **kw), "state": state}}}}))
        return client.post(f"/api/pulls/initech/platform/{number}")

    body = again(2, title="Paginate the list", head="thib/b", base="main").json()
    assert [(p["number"], p["title"], p["stacked_on"]) for p in body["mine"]] == [
        (1, "Report list page", None), (2, "Paginate the list", None)]   # no longer built on #1
    assert body["read_at"] == read_at                                   # the list's 5 minutes go on
    body = again(1, state="MERGED").json()
    assert [p["number"] for p in body["mine"]] == [2] and body["mine_total"] == 1
    assert again(5, title="Rename the export").json()["review"][0]["title"] == "Rename the export"
    body = again(8, state="MERGED").json()
    assert body["reviewed"] == [] and body["reviewed_total"] == 0

    (tmp_path / "gh").write_text("#!/bin/sh\necho 'GraphQL: Could not resolve to a PullRequest with the number of 9.' >&2\nexit 1\n")
    r = client.post("/api/pulls/initech/platform/9")
    assert r.status_code == 502 and "Could not resolve" in r.json()["error"]
    assert [p["number"] for p in client.get("/api/pulls").json()["mine"]] == [2]    # the last read stays


def test_hide_a_pull_request_from_mine_and_to_review(settings, tmp_path):
    calls = fake_gh(tmp_path, settings, mine=[pr(2), pr(3)], review=[pr(5), pr(6)],
                    reviewed=[pr(8, reviewed_at="2026-11-12T10:00:00Z")])
    client = TestClient(create_app(settings, DB(settings.db_path)))
    assert client.get("/api/pulls").json()["hidden"] == {"mine": [], "review": []}

    client.post("/api/pulls/initech/platform/2/hidden")
    body = client.post("/api/pulls/initech/platform/5/hidden").json()
    assert [p["number"] for p in body["mine"]] == [3] and body["mine_total"] == 1
    assert [p["number"] for p in body["review"]] == [6] and body["review_total"] == 1
    assert {k: [p["number"] for p in v] for k, v in body["hidden"].items()} == {"mine": [2], "review": [5]}
    body = client.get("/api/pulls?refresh=true").json()       # a new read from GitHub does not bring them back
    assert [p["number"] for p in body["mine"]] == [3] and [p["number"] for p in body["review"]] == [6]
    # Reviewed lists what you reviewed, so it hides nothing
    assert [p["number"] for p in client.post("/api/pulls/initech/platform/8/hidden").json()["reviewed"]] == [8]

    client.delete("/api/pulls/initech/platform/2/hidden")
    body = client.delete("/api/pulls/initech/platform/5/hidden").json()
    assert [p["number"] for p in body["mine"]] == [2, 3] and body["mine_total"] == 2
    assert [p["number"] for p in body["review"]] == [5, 6] and body["review_total"] == 2
    assert body["hidden"] == {"mine": [], "review": []}
    assert calls.read_text().split() == ["search", "nodes=5", "search", "nodes=5"]   # a hide and a restore read nothing


def test_hide_before_the_first_read(settings, tmp_path):
    calls = fake_gh(tmp_path, settings, review=[pr(5), pr(6)])
    client = TestClient(create_app(settings, DB(settings.db_path)))
    body = client.post("/api/pulls/initech/platform/5/hidden").json()       # after a restart: nothing read yet
    assert body["read_at"] is None and body["review"] == [] and body["hidden"] == {"mine": [], "review": []}
    assert not calls.exists()
    body = client.get("/api/pulls").json()
    assert [p["number"] for p in body["review"]] == [6] and [p["number"] for p in body["hidden"]["review"]] == [5]


def weekly_json(tmp_path, merged, *reviewed):
    """What GitHub returns for the queries of pulls.weekly: per week, the merged pull requests as (additions, deletions)
    or (additions, deletions, repository)."""
    def pr(number, *reviews):
        return {"repository": {"nameWithOwner": "initech/platform"}, "number": number,
                "reviews": {"nodes": [{"author": {"login": who}, "submittedAt": at} for who, at in reviews]}}
    (tmp_path / "weekly.json").write_text(json.dumps({"data": {
        "viewer": {"login": ME},
        **{f"w{i}": {"issueCount": len(prs), "nodes": [{"additions": a, "deletions": d, "repository": {"nameWithOwner": (repo or ["initech/platform"])[0]},
                                                        "createdAt": "2026-11-10T10:00:00Z", "mergedAt": "2026-11-10T15:30:00Z"}
                                                       for a, d, *repo in prs]}
           for i, prs in enumerate(merged)},
        "reviewed": {"nodes": [pr(*r) for r in reviewed]}}}))


def test_weekly_counts(settings, tmp_path):
    fake_gh(tmp_path, settings)
    weekly_json(tmp_path, [[(10, 1)] * 3, [], [(5, 5)], [], [], [(1, 0)] * 2, [(7, 2)] * 5, [(100, 20), (30, 5, "initech/web"), (7, 0), (1, 1)]],
                (5, (ME, "2026-11-10T15:00:00Z"), (ME, "2026-11-12T15:00:00Z"), ("ana", "2026-11-12T16:00:00Z")),
                (6, (ME, "2026-11-03T15:00:00Z"), (ME, "2026-11-11T15:00:00Z")),
                (7, ("raj", "2026-11-11T15:00:00Z")),
                (8, (ME, "2026-11-09T03:30:00Z")))          # Sunday night in ET, so the week of Nov 2
    read = pulls.weekly(settings, today=date(2026, 11, 12))
    query = (tmp_path / "queries.txt").read_text()
    assert query.count("is:merged") == 8                                                   # one query a week
    assert "merged:2026-09-21T00:00:00-04:00..2026-09-27T23:59:59-04:00" in query          # the first week, in summer time
    assert "merged:2026-11-09T00:00:00-05:00..2026-11-15T23:59:59-05:00" in query          # this week
    assert "updated:>=2026-09-21T00:00:00-04:00" in query and "viewer { login }" in query
    weeks = read["weeks"]
    assert [w["week"] for w in weeks][0] == "2026-09-21" and weeks[-1]["week"] == "2026-11-09"
    assert [w["merged"] for w in weeks] == [3, 0, 1, 0, 0, 2, 5, 4]
    assert weeks[1]["merge_hours"] == [] and weeks[-1]["merge_hours"] == [5.5] * 4      # from its creation to its merge
    assert weeks[1]["lines"] == [] and weeks[-2]["lines"] == [{"repo": "initech/platform", "additions": 35, "deletions": 10}]
    assert weeks[-1]["lines"] == [{"repo": "initech/platform", "additions": 108, "deletions": 21},
                                  {"repo": "initech/web", "additions": 30, "deletions": 5}]
    # #5 twice in one week counts once; #6 counts in both its weeks; raj's review of #7 is not yours
    assert [w["reviewed"] for w in weeks] == [0, 0, 0, 0, 0, 0, 2, 2]


def test_daily_counts(settings, tmp_path):
    calls = fake_gh(tmp_path, settings)
    def pr(number, *reviews):
        return {"repository": {"nameWithOwner": "initech/platform"}, "number": number,
                "reviews": {"nodes": [{"author": {"login": who}, "submittedAt": at} for who, at in reviews]}}
    week = [{"repository": {"nameWithOwner": "initech/platform"}, "number": 9, "title": "Faster rebins",
             "url": "https://github.com/initech/platform/pull/9", "mergedAt": "2026-11-10T15:00:00Z", "additions": 40,
             "deletions": 2, "headRefName": "me/eng-7-faster-rebins"}, None]
    (tmp_path / "weekly.json").write_text(json.dumps({"data": {
        "viewer": {"login": ME}, "merged": {"issueCount": 2}, "week": {"nodes": week},
        "reviewed": {"nodes": [pr(5, (ME, "2026-11-12T15:00:00Z"), (ME, "2026-11-12T18:00:00Z")),
                               pr(6, (ME, "2026-11-11T15:00:00Z")),
                               pr(7, ("raj", "2026-11-12T15:00:00Z")),
                               pr(8, (ME, "2026-11-13T03:30:00Z"))]}}}))       # still Nov 12 in ET
    assert pulls.daily(settings, today=date(2026, 11, 12)) == {"merged": 2, "reviewed": 2, "merged_prs": [
        {"repo": "initech/platform", "number": 9, "title": "Faster rebins",
         "merged_at": "2026-11-10T15:00:00Z", "lines": 42, "refs": ["ENG-7"]}]}
    assert calls.read_text().split() == ["weekly"]                             # one call, with is:merged
    query = (tmp_path / "query.txt").read_text()
    assert "merged:2026-11-12T00:00:00-05:00..2026-11-12T23:59:59-05:00" in query
    assert "merged:2026-11-09T00:00:00-05:00..2026-11-12T23:59:59-05:00" in query    # this week, from Monday
    assert "updated:>=2026-11-12T00:00:00-05:00" in query and "viewer { login }" in query


def test_weekly_endpoint_caches_each_range(settings, tmp_path):
    calls = fake_gh(tmp_path, settings)
    weekly_json(tmp_path, [[(1, 1)] * n for n in range(1, 5)])
    client = TestClient(create_app(settings, DB(settings.db_path)))
    body = client.get("/api/pulls/weekly?weeks=4&end=2026-11-12").json()
    assert [w["week"] for w in body["weeks"]] == ["2026-10-19", "2026-10-26", "2026-11-02", "2026-11-09"]
    client.get("/api/pulls/weekly?weeks=4&end=2026-11-14")       # the same week: from the cache
    client.get("/api/pulls/weekly?weeks=4&end=2026-11-05")       # another range: read again
    # the first read: a query a week and one for the reviews; the second: the one week not read yet, and the reviews
    assert calls.read_text().split() == ["weekly"] * 7


def test_weekly_endpoint_caches_and_reports_errors(settings, tmp_path):
    calls = fake_gh(tmp_path, settings)
    weekly_json(tmp_path, [[(1, 1)] * n for n in range(1, 9)])
    client = TestClient(create_app(settings, DB(settings.db_path)))
    body = client.get("/api/pulls/weekly").json()
    assert [w["merged"] for w in body["weeks"]] == [1, 2, 3, 4, 5, 6, 7, 8] and body["error"] is None
    client.get("/api/pulls/weekly")
    assert calls.read_text().split() == ["weekly"] * 9        # read once, then from the cache
    (tmp_path / "gh").write_text("#!/bin/sh\necho 'To get started with GitHub CLI, please run:  gh auth login' >&2\nexit 4\n")
    body = client.get("/api/pulls/weekly?refresh=true").json()
    assert body == {"weeks": [], "error": "gh is not signed in. Run gh auth login in a terminal."}
