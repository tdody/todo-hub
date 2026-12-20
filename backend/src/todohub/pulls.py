"""Open pull requests for the Pull requests tab, read from GitHub with `gh api graphql`: a search, then
the details of 10 pull requests in each call, all at the same time.

- mine: the open pull requests you opened.
- review: the open pull requests that ask for your review.
- reviewed: the open pull requests of others that you reviewed and that do not ask for your review now.
- weekly: for Insights, the pull requests you merged and reviewed each week, and the lines merged this week and last.
- daily: for Wrap my day, the pull requests you merged and reviewed today.

Everything is GitHub data; nothing is written by Claude. Comments, reviews and review requests
from bots are left out.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from . import stats
from .config import Settings
from .sources import gh_json

LISTS = ("mine", "review", "reviewed")
MAX_PRS = 50
# GitHub stops a query after about 10 seconds. 10 pull requests with all their details take 2 to 5.
PRS_PER_CALL = 10
# The newest review threads read per pull request. Each one costs GitHub a lookup: 30 keep a read
# near 25 of the 5,000 points an hour GitHub allows.
MAX_THREADS = 30
SHOWN_THREADS = 3            # open threads sent with each pull request; the rest are only counted
THREAD_TEXT = 280            # characters kept of a thread's first comment
REVIEW_STATES = {"APPROVED", "CHANGES_REQUESTED", "COMMENTED"}
FAILED_CHECKS = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"}
CI_STATE = {"SUCCESS": "passing", "FAILURE": "failing", "ERROR": "failing", "PENDING": "running", "EXPECTED": "running"}
# Linear's branch names hold the issue ("tdody/eng-646-add-report-url"), and titles often do.
ISSUE_REF = re.compile(r"\b([A-Za-z][A-Za-z0-9]{1,9}-\d+)\b")

FRAGMENTS = """
fragment reviewer on RequestedReviewer { __typename ... on User { login } ... on Team { name } ... on Bot { login } }
fragment pr on PullRequest {
  number title url isDraft createdAt updatedAt additions deletions
  reviewDecision mergeable baseRefName headRefName
  repository { nameWithOwner }
  author { login }
  comments(first: 50) { nodes { author { __typename } } }
  reviewThreads(last: $threads) {
    totalCount
    nodes {
      isResolved path line originalLine
      first: comments(first: 1) { totalCount nodes { author { __typename login } body createdAt } }
    }
  }
  reviewRequests(first: 20) { nodes { requestedReviewer { ...reviewer } } }
  viewerLatestReview { submittedAt }
  latestReviews(first: 20) { nodes { author { __typename login } state submittedAt } }
  timelineItems(itemTypes: [REVIEW_REQUESTED_EVENT], last: 30) {
    nodes { ... on ReviewRequestedEvent { createdAt requestedReviewer { ...reviewer } } }
  }
  commits(last: 1) { nodes { commit { statusCheckRollup { state contexts(first: 100) { totalCount nodes {
    __typename
    ... on CheckRun { name status conclusion startedAt completedAt detailsUrl }
    ... on StatusContext { context state targetUrl }
  } } } } } }
}
"""
SEARCH = """
query($n: Int!) {
  viewer { login }
  mine: search(query: "is:pr is:open author:@me archived:false sort:updated-desc", type: ISSUE, first: $n) {
    issueCount nodes { ... on PullRequest { id } }
  }
  review: search(query: "is:pr is:open review-requested:@me archived:false sort:updated-desc", type: ISSUE, first: $n) {
    issueCount nodes { ... on PullRequest { id } }
  }
  reviewed: search(query: "is:pr is:open reviewed-by:@me -review-requested:@me -author:@me archived:false sort:updated-desc", type: ISSUE, first: $n) {
    issueCount nodes { ... on PullRequest { id } }
  }
}
"""
DETAILS_QUERY = """
query($ids: [ID!]!, $threads: Int!) { nodes(ids: $ids) { ...pr } }
""" + FRAGMENTS
ONE_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $threads: Int!) {
  viewer { login }
  repository(owner: $owner, name: $name) { pullRequest(number: $number) { state ...pr } }
}
""" + FRAGMENTS


def read(settings: Settings, env: dict | None = None) -> dict:
    """Your open pull requests, the ones that ask for your review and the ones you reviewed. Raises sources.SourceError."""
    data = (gh_json(settings, ["api", "graphql", "-f", f"query={SEARCH}", "-F", f"n={MAX_PRS}"], env) or {})["data"]
    me = data["viewer"]["login"]
    ids = {name: [n["id"] for n in data[name]["nodes"] if n] for name in LISTS}
    all_ids = [i for name in LISTS for i in ids[name]]

    def details(batch: list[str]) -> list[dict]:
        args = ["api", "graphql", "-f", f"query={DETAILS_QUERY}", "-F", f"threads={MAX_THREADS}"]
        return gh_json(settings, args + [a for i in batch for a in ("-f", f"ids[]={i}")], env)["data"]["nodes"]

    batches = [all_ids[i:i + PRS_PER_CALL] for i in range(0, len(all_ids), PRS_PER_CALL)]
    with ThreadPoolExecutor() as pool:
        found = dict(zip(all_ids, (pr for prs in pool.map(details, batches) for pr in prs)))
    prs = {name: [shape(found[i], me) for i in ids[name]] for name in LISTS}
    # reviewed-by also finds a pull request where your only review is not submitted yet
    reviewed = [p for p in prs["reviewed"] if p["reviewed_at"]]
    return {"login": me, "mine": _link_stacks(prs["mine"]), "review": prs["review"], "reviewed": reviewed,
            "mine_total": data["mine"]["issueCount"], "review_total": data["review"]["issueCount"],
            "reviewed_total": data["reviewed"]["issueCount"] - (len(prs["reviewed"]) - len(reviewed))}


def read_one(settings: Settings, repo: str, number: int, env: dict | None = None) -> dict | None:
    """One pull request read again, or None when it is closed or merged. Raises sources.SourceError."""
    owner, name = repo.split("/")
    data = (gh_json(settings, ["api", "graphql", "-f", f"query={ONE_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}",
                                 "-F", f"number={number}", "-F", f"threads={MAX_THREADS}"], env) or {})["data"]
    pr = data["repository"]["pullRequest"]
    return shape(pr, data["viewer"]["login"]) if pr["state"] == "OPEN" else None


def updated(d: dict, repo: str, number: int, pr: dict | None) -> dict:
    """The read ``d`` with one pull request read again. A closed or merged one (None) leaves its list."""
    def same(p: dict) -> bool:
        return (p["repo"], p["number"]) == (repo, number)

    out = dict(d)
    for name in LISTS:
        if not any(map(same, d[name])):
            continue
        if pr:
            prs = [pr if same(p) else p for p in d[name]]
        else:
            prs = [p for p in d[name] if not same(p)]
            out[f"{name}_total"] -= 1
        out[name] = _link_stacks(prs) if name == "mine" else prs
    return out


def without_hidden(d: dict, hidden: set[tuple[str, int]]) -> dict:
    """The read ``d`` with the pull requests you hid out of Mine and To review, and in ``hidden`` by list."""
    def is_hidden(p: dict) -> bool:
        return (p["repo"], p["number"]) in hidden

    out = {**d, "hidden": {}}
    for name in ("mine", "review"):     # Reviewed lists what you reviewed, so it hides nothing
        out["hidden"][name] = [p for p in d[name] if is_hidden(p)]
        out[name] = [p for p in d[name] if not is_hidden(p)]
        # shortcut: a hidden pull request past the first MAX_PRS still counts in the total; read more if hides pile up.
        out[f"{name}_total"] -= len(out["hidden"][name])
    return out


def _merged(start: date, days: int) -> str:
    """The search for your pull requests that GitHub merged (into any branch) in the ``days`` days from ``start``."""
    end = stats.midnight(start + timedelta(days=days)) - timedelta(seconds=1)
    return f"is:pr author:@me is:merged merged:{stats.midnight(start).isoformat()}..{end.isoformat()}"


def _reviewed(since: date) -> str:
    """The query part that ``_review_days`` reads: your login, and the pull requests of others that you reviewed
    since ``since``, with their last 30 reviews."""
    return (f'viewer {{ login }} reviewed: search(query: "is:pr reviewed-by:@me -author:@me updated:>={stats.midnight(since).isoformat()}", '
            "type: ISSUE, first: 100) { nodes { ... on PullRequest { repository { nameWithOwner } number "
            "reviews(last: 30) { nodes { author { login } submittedAt } } } } }")


def _review_days(data: dict) -> set[tuple[date, str, int]]:
    """(day, repository, number) for each day that you reviewed a pull request in the ``_reviewed`` result."""
    me = data["viewer"]["login"]
    return {(stats.local_date(r["submittedAt"]), pr["repository"]["nameWithOwner"], pr["number"])
            for pr in data["reviewed"]["nodes"] if pr
            for r in _nodes(pr, "reviews") if (r.get("author") or {}).get("login") == me and r.get("submittedAt")}


def weekly(settings: Settings, env: dict | None = None, weeks: int = 8, today: date | None = None,
           finished: dict | None = None) -> dict:
    """Per week, Monday to Sunday (the Mac's time zone): your pull requests that GitHub merged (into any
    branch), the hours each took from its creation, the lines they added and deleted in each repository, and
    the pull requests of others you reviewed (each counts once a week). ``finished``: the merged pull requests
    of the weeks that are over, by Monday; a week in it is not read again, and each new one is added.
    Raises sources.SourceError."""
    starts = stats.week_starts(weeks, today)
    finished = {} if finished is None else finished
    asked = {f"w{i}": d for i, d in enumerate(starts) if d not in finished}
    # One query a week: a query that reads the lines of 8 weeks passes GitHub's 10-second limit about half the time.
    # shortcut: one page of 100 a week; page it if a week passes 100.
    queries = [f'{name}: search(query: "{_merged(d, 7)}", type: ISSUE, first: 100) '
               "{ issueCount nodes { ... on PullRequest { additions deletions createdAt mergedAt repository { nameWithOwner } } } }"
               for name, d in asked.items()]
    with ThreadPoolExecutor(8) as pool:
        reviews, *found = pool.map(lambda q: (gh_json(settings, ["api", "graphql", "-f", f"query={{ {q} }}"], env) or {})["data"],
                                   [_reviewed(starts[0]), *queries])
    reviewed = {(stats.week_start(d), repo, number) for d, repo, number in _review_days(reviews)}

    def shape_week(merged: dict) -> dict:
        prs = [pr for pr in merged["nodes"] if pr]
        repos: dict = {}
        for pr in prs:
            repo = repos.setdefault(pr["repository"]["nameWithOwner"], {"additions": 0, "deletions": 0})
            repo["additions"] += pr["additions"]
            repo["deletions"] += pr["deletions"]
        hours = lambda pr: (datetime.fromisoformat(pr["mergedAt"]) - datetime.fromisoformat(pr["createdAt"])).total_seconds() / 3600
        return {"merged": merged["issueCount"], "merge_hours": [round(hours(pr), 1) for pr in prs],
                "lines": [{"repo": name, **repo} for name, repo in repos.items()]}

    read = {d: shape_week(data[name]) for (name, d), data in zip(asked.items(), found)}
    over = datetime.now(stats.local_tz()).date()
    finished.update({d: week for d, week in read.items() if d + timedelta(days=7) <= over})
    return {"weeks": [{"week": d.isoformat(), **(finished.get(d) or read[d]), "reviewed": sum(w == d for w, _, _ in reviewed)}
                      for d in starts]}


def daily(settings: Settings, env: dict | None = None, today: date | None = None) -> dict:
    """Today (the Mac's time zone): your pull requests that GitHub merged, and the pull requests of others
    you reviewed. Also each pull request you merged this week, from Monday, for the night sky of Wrap my day.
    Raises sources.SourceError."""
    today = today or datetime.now(stats.local_tz()).date()
    monday = stats.week_start(today)
    # shortcut: one page of 100 a week (two busy weeks had 97 in all); page it if a week passes 100.
    week = (f'week: search(query: "{_merged(monday, (today - monday).days + 1)}", type: ISSUE, first: 100) '
            "{ nodes { ... on PullRequest { repository { nameWithOwner } number title mergedAt additions deletions headRefName } } }")
    query = f'{{ merged: search(query: "{_merged(today, 1)}", type: ISSUE, first: 0) {{ issueCount }} {week} {_reviewed(today)} }}'
    data = (gh_json(settings, ["api", "graphql", "-f", f"query={query}"], env) or {})["data"]
    merged_prs = [{"repo": pr["repository"]["nameWithOwner"], "number": pr["number"], "title": pr["title"],
                   "merged_at": pr["mergedAt"], "lines": pr["additions"] + pr["deletions"], "refs": _refs(pr)}
                  for pr in data["week"]["nodes"] if pr]
    return {"merged": data["merged"]["issueCount"], "reviewed": sum(d == today for d, _, _ in _review_days(data)),
            "merged_prs": merged_prs}


def _refs(pr: dict) -> list[str]:
    """The Linear issues a pull request names in its branch or its title, such as ENG-12."""
    return list(dict.fromkeys(m.upper() for m in ISSUE_REF.findall(f"{pr['headRefName']} {pr['title']}")))


def _link_stacks(mine: list[dict]) -> list[dict]:
    """Set ``stacked_on``: the number of your open pull request whose head branch is this one's base."""
    heads = {(p["repo"], p["head"]): p["number"] for p in mine}
    return [{**p, "stacked_on": heads.get((p["repo"], p["base"]))} for p in mine]


def shape(pr: dict, me: str) -> dict:
    reviews = {r["author"]["login"]: r for r in _nodes(pr, "latestReviews")
               if r.get("author") and _is_person(r["author"]) and r["state"] in REVIEW_STATES}
    asked = {}
    for e in _nodes(pr, "timelineItems"):          # oldest first, so the last request for each reviewer wins
        if who := _reviewer(e.get("requestedReviewer")):
            asked[who] = e["createdAt"]
    waiting = [w for r in _nodes(pr, "reviewRequests") if (w := _reviewer(r.get("requestedReviewer")))]
    people_threads = [t for t in _nodes(pr, "reviewThreads") if _is_person(_first(t).get("author"))]
    open_threads = [t for t in people_threads if not t["isResolved"]]
    others = {login: r for login, r in reviews.items() if login != me}
    return {
        "number": pr["number"], "title": pr["title"], "url": pr["url"],
        "repo": pr["repository"]["nameWithOwner"], "author": (pr.get("author") or {}).get("login") or "ghost",
        "stage": _stage(pr, others), "created_at": pr["createdAt"], "updated_at": pr["updatedAt"],
        "additions": pr["additions"], "deletions": pr["deletions"],
        "base": pr["baseRefName"], "head": pr["headRefName"], "conflicts": pr["mergeable"] == "CONFLICTING",
        "ci": _ci(pr),
        "comments": sum(_is_person(c.get("author")) for c in _nodes(pr, "comments"))
                    + sum(t["first"]["totalCount"] for t in people_threads),
        "open_threads": len(open_threads),
        "threads_unread": (pr.get("reviewThreads") or {}).get("totalCount", 0) - len(_nodes(pr, "reviewThreads")),
        "threads": [_thread(t) for t in open_threads[:SHOWN_THREADS]],
        "reviewers": [{"login": w, "state": "waiting", "at": asked.get(w)} for w in waiting if w != me]
                     + [{"login": login, "state": r["state"].lower(), "at": r["submittedAt"]}
                        for login, r in others.items() if login not in waiting],
        "refs": _refs(pr),
        # For the review tab: when you were asked (your own request, else the team's), and when you last reviewed it.
        "asked_at": asked.get(me) or max((asked[w] for w in waiting if w in asked), default=pr["createdAt"]),
        "reviewed_at": (pr["viewerLatestReview"] or {}).get("submittedAt"),   # latestReviews leaves out who is asked again
    }


def _stage(pr: dict, reviews: dict) -> str:
    if pr["isDraft"]:
        return "draft"
    decision = pr.get("reviewDecision")
    if decision is None:                 # the branch needs no review, so GitHub leaves the decision empty
        states = {r["state"] for r in reviews.values()}
        decision = "CHANGES_REQUESTED" if "CHANGES_REQUESTED" in states else "APPROVED" if "APPROVED" in states else None
    return {"APPROVED": "approved", "CHANGES_REQUESTED": "changes_requested"}.get(decision, "in_review")


def _ci(pr: dict) -> dict:
    commits = _nodes(pr, "commits")
    rollup = commits[0]["commit"].get("statusCheckRollup") if commits else None
    if not rollup:
        return {"state": "none", "total": 0, "done": 0, "failing": []}
    done, failing = 0, []
    for c in rollup["contexts"]["nodes"]:
        if c["__typename"] == "CheckRun":
            done += c["status"] == "COMPLETED"
            if c.get("conclusion") in FAILED_CHECKS:
                failing.append({"name": c["name"], "seconds": _seconds(c.get("startedAt"), c.get("completedAt")),
                                "url": c.get("detailsUrl")})
        else:
            done += c.get("state") not in ("PENDING", "EXPECTED")
            if c.get("state") in ("FAILURE", "ERROR"):
                failing.append({"name": c["context"], "seconds": None, "url": c.get("targetUrl")})
    return {"state": CI_STATE.get(rollup["state"], "running"), "total": rollup["contexts"]["totalCount"],
            "done": done, "failing": failing}


def _thread(t: dict) -> dict:
    c = _first(t)
    text = " ".join((c.get("body") or "").split())
    return {"author": (c.get("author") or {}).get("login") or "ghost", "path": t["path"],
            "line": t.get("line") or t.get("originalLine"), "at": c.get("createdAt"),
            "text": text if len(text) <= THREAD_TEXT else text[:THREAD_TEXT - 1].rstrip() + "…"}


def _nodes(pr: dict, field: str) -> list[dict]:
    return [n for n in ((pr.get(field) or {}).get("nodes") or []) if n]


def _first(thread: dict) -> dict:
    return (thread["first"]["nodes"] or [{}])[0]


def _is_person(author: dict | None) -> bool:
    """A deleted account (no author) still counts as a person; a bot does not."""
    return (author or {}).get("__typename") != "Bot"


def _reviewer(r: dict | None) -> str | None:
    """A requested reviewer's login, or a team's name; None for a bot."""
    if not r or r.get("__typename") == "Bot":
        return None
    return r.get("login") or r.get("name")


def _seconds(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    return int((datetime.fromisoformat(end.replace("Z", "+00:00"))
                - datetime.fromisoformat(start.replace("Z", "+00:00"))).total_seconds())
