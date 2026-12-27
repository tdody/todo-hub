"""The fictional data of the demo: one team's issues, cards, pull requests, plan and half a year of history. Every date is
relative to today."""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta, timezone

from . import hours, stats, tools
from .config import Settings
from .db import DB
from .linear import TeamMeta
from .stale import slim_open_issues

WEEKS = 26
ME = {"id": "me", "name": "Ada Lovelace"}
KIM, SAM, JORDAN = ({"id": f"u-{n.split()[0].lower()}", "name": n} for n in ("Kim Park", "Sam Rivera", "Jordan Lee"))
USERS = [ME, KIM, SAM, JORDAN]
CLIENTS = ("Globex", "Hooli", "Initech & Co")
GROUP = {"id": "g-client", "color": "#f7c8c1", "team_id": None}
TEAM = {"id": "team-eng", "key": "ENG", "name": "Engineering", "private": False}
STATES = [{"id": f"s-{name}", "name": name, "type": kind, "position": n} for n, (name, kind) in enumerate((
    ("Backlog", "backlog"), ("Todo", "unstarted"), ("Pending", "unstarted"), ("In Progress", "started"),
    ("Done", "completed"), ("Canceled", "canceled")))]
PROJECTS = [{"id": f"p-{name}", "name": name}
            for name in ("Globex launch", "Hooli pilot", "Data platform", "Public API")]

# Work that comes back: title, client, project.
PAST = (
    ("Send Globex the weekly figures", "Globex", "Globex launch"), ("Fix the totals in the Globex report", "Globex", "Globex launch"),
    ("Review the Globex audience rules", "Globex", "Globex launch"), ("Answer Globex about the missing rows", "Globex", None),
    ("Prepare the Hooli weekly call", "Hooli", "Hooli pilot"), ("Load the new Hooli export", "Hooli", "Hooli pilot"),
    ("Check the Hooli match rate", "Hooli", "Hooli pilot"), ("Send Initech & Co the invoice details", "Initech & Co", None),
    ("Update the Initech & Co dashboard", "Initech & Co", None), ("Compare two models for Initech & Co", "Initech & Co", None),
    ("Fix the flaky import test", None, "Data platform"), ("Review the queue design", None, "Data platform"),
    ("Upgrade the database driver", None, "Data platform"), ("Add an index to the events table", None, "Data platform"),
    ("Write the changelog of the API", None, "Public API"), ("Fix the error text of the API", None, "Public API"),
    ("Add paging to the list route", None, "Public API"), ("Interview a data engineer", None, None),
    ("Write the notes of the team meeting", None, None),
)
DROPPED = (
    ("Read the newsletter about data trends", "noise"), ("Join the office lunch poll", "noise"), ("Renew the parking permit", "not_mine"),
    ("Approve the design budget", "not_mine"), ("Send the figures again", "duplicate"), ("Reply to the vendor survey", "noise"),
    ("Book a room for the review", "already_done"), ("Check the staging alert", "already_done"),
)


class Days:
    """Dates relative to today, in the Mac's time zone."""

    def __init__(self) -> None:
        self.now = datetime.now(stats.local_tz()).replace(microsecond=0)
        self.today = self.now.date()

    def work(self, n: int) -> date:
        """The ``n``-th working day after today, or before it; 0 is today."""
        d = self.today
        while n:
            d += timedelta(days=1 if n > 0 else -1)
            if d.weekday() < 5:
                n -= 1 if n > 0 else -1
        return d

    def at(self, d: date, hour: int, minute: int = 0) -> str:
        """This time of the day as Linear writes it, and never later than now."""
        moment = datetime.combine(d, time(hour, minute), stats.local_tz())
        return utc(min(moment, self.now - timedelta(minutes=5)))


def utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _issue(number: int, title: str, created: str, *, client: str | None = None, project: str | None = None,
           milestone: dict | None = None, state: str = "Todo", due: date | None = None, priority: int = 3,
           closed: str | None = None, assignee: dict = ME, text: str = "", labels: tuple[str, ...] = (),
           parent: dict | None = None, history: tuple[dict, ...] = ()) -> dict:
    status = next(s for s in STATES if s["name"] == state)
    return {
        "id": f"id-ENG-{number}", "identifier": f"ENG-{number}", "title": title,
        "url": f"https://linear.app/example/issue/ENG-{number}", "branchName": f"ada/eng-{number}", "description": text,
        "priority": priority, "estimate": None, "dueDate": due and due.isoformat(), "createdAt": created,
        "updatedAt": closed or created, "completedAt": closed if state == "Done" else None,
        "canceledAt": closed if state == "Canceled" else None,
        "state": {k: status[k] for k in ("id", "name", "type")},
        "project": next((p for p in PROJECTS if p["name"] == project), None),
        "projectMilestone": milestone and {k: milestone[k] for k in ("id", "name")},
        "parent": parent and {k: parent[k] for k in ("id", "identifier", "title")}, "team": {"id": TEAM["id"]},
        "assignee": assignee, "history": {"nodes": list(history)}, "comments": {"nodes": []},
        "labels": {"nodes": [{"id": f"l-{n}", "name": n, "color": "#8a94a6", "parent": None} for n in labels]
                   + ([{"id": f"l-{client}", "name": client, "color": GROUP["color"],
                        "parent": {"id": GROUP["id"], "name": "client"}}] if client else [])},
    }


def milestones(days: Days) -> dict[str, list[dict]]:
    def one(name: str, due: int, progress: int, is_next: bool = False) -> dict:
        return {"id": f"m-{name}", "name": name, "target_date": days.work(due).isoformat(), "progress": progress,
                "done": progress == 100, "next": is_next}

    return {"Globex launch": [one("Spec", -15, 100), one("Beta", 5, 60, True), one("Launch", 20, 10)],
            "Hooli pilot": [one("Kick-off", 3, 40, True), one("Results", 30, 0)],
            "Data platform": [one("Stable imports", 8, 55, True), one("Fast reports", 25, 10)],
            "Public API": [one("Version 2", 15, 20, True)]}


def team_meta(days: Days) -> TeamMeta:
    return TeamMeta(team=TEAM, states=STATES, client_labels=[{"id": f"l-{c}", "name": c} for c in CLIENTS],
                    viewer_id=ME["id"], viewer_name=ME["name"], projects=list(PROJECTS), milestones=milestones(days),
                    client_group=GROUP)


def _open_issues(days: Days, ms: dict[str, list[dict]]) -> list[dict]:
    def stone(project: str, name: str) -> dict:
        return next(m for m in ms[project] if m["name"] == name)

    def moved(*steps: int) -> list[dict]:
        """The due date went from each of these days to the next one."""
        return [{"createdAt": days.at(days.work(a), 16), "actor": ME, "fromDueDate": days.work(a).isoformat(),
                 "toDueDate": days.work(b).isoformat()} for a, b in zip(steps, steps[1:])]

    def started(day: int, hour: int) -> dict:
        return {"createdAt": days.at(days.work(day), hour), "actor": ME, "toStateId": "s-In Progress", "toState": {"name": "In Progress"}}

    ago = lambda n: days.at(days.work(-n), 10)
    globex, hooli, data = "Globex launch", "Hooli pilot", "Data platform"
    summary = _issue(212, "Write the quarterly summary for Initech & Co", ago(8), client="Initech & Co", state="In Progress",
                     due=days.work(1), text="One page for their steering group.\n\n- Results of the quarter\n- What comes next")
    return [
        _issue(218, "Fix the duplicate rows in the Globex export", ago(3), client="Globex", project=globex, milestone=stone(globex, "Beta"),
               state="In Progress", due=days.today, priority=1, labels=("Bug",), history=(started(-1, 15),),
               text="The export has two rows for each customer who changed address.\n\n- [x] Find the join\n- [ ] Add a test\n- [ ] Send a new file to Globex"),
        _issue(216, "Send Globex the audience sizes for the launch", ago(6), client="Globex", project=globex, milestone=stone(globex, "Beta"),
               due=days.work(-1), priority=2, history=(*moved(-5, -3, -1), started(-1, 11))),
        _issue(214, "Review the pilot plan with Hooli", ago(5), client="Hooli", project=hooli, milestone=stone(hooli, "Kick-off"),
               due=days.today, priority=2),
        summary,
        _issue(219, "Pull the figures of the quarter", ago(7), client="Initech & Co", due=days.today, parent=summary),
        _issue(220, "Draw the three charts", ago(7), client="Initech & Co", due=days.work(1), parent=summary),
        _issue(210, "Add a retry to the nightly import", ago(9), project=data, milestone=stone(data, "Stable imports"),
               state="In Progress", due=days.work(2), priority=2, history=(started(-1, 16),)),
        _issue(208, "Cut the build time of the reports in half", ago(12), project=data, milestone=stone(data, "Fast reports"),
               due=days.work(4)),
        _issue(206, "Move the scheduler to the new queue", ago(12), project=data, milestone=stone(data, "Stable imports"),
               due=days.work(3)),
        _issue(204, "Document the rate limits of the API", ago(14), project="Public API", milestone=stone("Public API", "Version 2"),
               priority=4),
        _issue(203, "Compare the two scoring models for Globex", ago(10), client="Globex", project=globex, milestone=stone(globex, "Launch"),
               due=days.work(3)),
        _issue(201, "Waiting on Jordan: signed data agreement from Hooli", ago(7), client="Hooli", project=hooli,
               milestone=stone(hooli, "Kick-off"), state="Pending", due=days.work(-1), priority=2,
               history=({"createdAt": ago(5), "actor": ME, "toStateId": "s-Pending", "toState": {"name": "Pending"}},)),
        _issue(199, "Get the sample file from Initech & Co", ago(4), client="Initech & Co", state="Pending", due=days.work(2)),
        _issue(197, "Plan the second audience for Globex", ago(6), client="Globex", project=globex, milestone=stone(globex, "Launch"),
               due=days.work(7)),
        _issue(195, "Answer the security questions of Initech & Co", ago(11), client="Initech & Co", due=days.work(-2), priority=3,
               history=moved(-6, -2)),
        _issue(190, "Clean up the old feature flags", ago(45), project="Public API", priority=4),
        _issue(188, "Prepare the team demo", ago(4), due=days.work(4)),
        _issue(198, "Set up the new queue", ago(12), project=data, assignee=KIM, state="In Progress", due=days.work(1)),
        _issue(193, "Pull the churn list for the review", ago(3), client="Hooli", assignee=SAM, due=days.work(2)),
    ]


BLOCKED_BY = {"id-ENG-206": ["id-ENG-198"]}


def issues(days: Days, ms: dict[str, list[dict]]) -> list[dict]:
    """The open issues, then the ones closed in the last ``WEEKS`` weeks, oldest first."""
    rng, out = random.Random(11), []
    first = stats.week_start(days.today) - timedelta(weeks=WEEKS - 1)
    for n in range((days.today - first).days + 1):
        day = first + timedelta(days=n)
        if day.weekday() > 4 and day != days.today:
            continue
        for _ in range(2 if day == days.today else rng.choice((0, 1, 1, 2, 2))):
            title, client, project = rng.choice(PAST)
            closed, created = days.at(day, rng.randint(10, 17), rng.randint(0, 59)), day - timedelta(days=rng.randint(1, 9))
            canceled = day != days.today and rng.random() < 0.07
            out.append(_issue(len(out) + 1, title, days.at(created, rng.randint(9, 16)), client=client, project=project,
                              state="Canceled" if canceled else "Done", priority=rng.choice((2, 3, 3, 4)), closed=closed,
                              due=day + timedelta(days=rng.choice((-2, 0, 0, 1, 2))) if rng.random() < 0.7 else None))
    return _open_issues(days, ms) + out


# ---- GitHub ---------------------------------------------------------------------------------
def _pull(days: Days, number: int, title: str, *, repo: str = "acme/api", author: str = "ada", stage: str = "in_review", age: int = 2,
          size: tuple[int, int] = (40, 12), base: str = "main", ref: int | None = None, reviewers: tuple = (), ci: str = "passing",
          threads: tuple = (), reviewed: int | None = None) -> dict:
    at = lambda n: days.at(days.work(-n), 11)
    return {
        "number": number, "title": title, "url": f"https://github.com/{repo}/pull/{number}", "repo": repo, "author": author,
        "stage": stage, "created_at": at(age), "updated_at": at(max(0, age - 1)), "additions": size[0], "deletions": size[1],
        "base": base, "head": f"{author}/eng-{ref}" if ref else f"{author}/{repo.split('/')[1]}-{number}", "conflicts": False,
        "ci": {"state": ci, "total": 6, "done": 6 if ci != "running" else 4,
               "failing": [{"name": "backend tests", "seconds": 214, "url": None}] if ci == "failing" else []},
        "comments": len(threads) + 1, "open_threads": len(threads), "threads_unread": 0,
        "threads": [{"author": who, "path": path, "line": line, "at": at(1), "text": text} for who, path, line, text in threads],
        "reviewers": [{"login": who, "state": state, "at": at(1)} for who, state in reviewers],
        "refs": [f"ENG-{ref}"] if ref else [], "asked_at": at(age), "reviewed_at": None if reviewed is None else at(reviewed),
    }


def pulls(days: Days) -> dict:
    """What pulls.read gives."""
    mine = [
        _pull(days, 321, "Remove the duplicate rows from the export", stage="changes_requested", size=(86, 31), ref=218,
              reviewers=(("kim-p", "changes_requested"),),
              threads=(("kim-p", "export/rows.py", 48, "Can this join drop a customer with no address?"),)),
        _pull(days, 318, "Try the nightly import again after an error", stage="approved", age=3, size=(54, 9), ref=210,
              reviewers=(("sam-r", "approved"),)),
        {**_pull(days, 324, "Test the export with two addresses", age=1, size=(72, 0), base="ada/eng-218", ci="failing",
                 reviewers=(("kim-p", "waiting"),)), "stacked_on": 321},
        _pull(days, 97, "Show the rate limits in the docs", repo="acme/web", stage="draft", age=6, size=(140, 22), ref=204, ci="running"),
    ]
    review = [_pull(days, 102, "Add the usage page", repo="acme/web", author="kim-p", age=1, size=(212, 40), reviewers=(("ada", "waiting"),)),
              _pull(days, 311, "Set up the new queue", author="kim-p", age=5, size=(388, 120), ref=198)]
    reviewed = [_pull(days, 315, "Log the time of each import step", author="sam-r", stage="approved", age=4, size=(28, 6), reviewed=2)]
    return {"login": "ada", "mine": [{"stacked_on": None, **p} for p in mine], "review": review, "reviewed": reviewed,
            "mine_total": len(mine), "review_total": len(review), "reviewed_total": len(reviewed)}


def merged_this_week(days: Days) -> list[dict]:
    """The ``merged_prs`` of pulls.daily."""
    titles = ("Sort the export by customer", "Read the queue settings once", "Fix the date on the usage page", "Add an index to the events table")
    monday = stats.week_start(days.today)
    return [{"repo": "acme/web" if n == 2 else "acme/api", "number": 304 + n, "title": title, "lines": 30 + 45 * n, "refs": [],
             "merged_at": days.at(monday + timedelta(days=min(n, days.today.weekday())), 11 + n)} for n, title in enumerate(titles)]


def pull_week(week: date) -> dict:
    """One week of pulls.weekly; a week keeps its figures."""
    rng = random.Random(week.toordinal())
    merged = rng.randint(2, 7)
    return {"week": week.isoformat(), "merged": merged, "merge_hours": [round(rng.uniform(2, 60), 1) for _ in range(merged)],
            "lines": [{"repo": "acme/api", "additions": rng.randint(120, 900), "deletions": rng.randint(40, 400)},
                      {"repo": "acme/web", "additions": rng.randint(20, 300), "deletions": rng.randint(5, 120)}],
            "reviewed": rng.randint(1, 6)}


# ---- todohub.db -----------------------------------------------------------------------------
def fill(db: DB, settings: Settings, days: Days, meta: TeamMeta, every_issue: list[dict]) -> None:
    mine = [i for i in every_issue if i["assignee"] == ME]
    open_issues = [i for i in mine if i["state"]["type"] not in ("completed", "canceled")]
    slim = slim_open_issues(open_issues, settings.client_label_group)
    for key, value in {
        "teams": [{**TEAM, "members": []}], "viewer_name": ME["name"], "client_labels": list(CLIENTS),
        "projects": [p["name"] for p in PROJECTS], "milestones": meta.milestones, "open_issues": slim,
        "open_issue_identifiers": [i["identifier"] for i in slim],
    }.items():
        db.set_meta(key, value)
    closed = [i for i in mine if i["state"]["type"] in ("completed", "canceled")]
    _fill_history(db, days, closed)
    _fill_hours(db, days, open_issues + closed)
    run = db.start_run("schedule", utc(days.now - timedelta(hours=4)))
    for source, read in (("slack", 46), ("gmail", 31), ("grain", 2), ("calendar", 14), ("hubspot", 5), ("linear", 9), ("github", 3)):
        db.report_source_status(run, source, True, "", read)
    _fill_cards(db, settings, days, run)
    _fill_days(db, settings, days, run)
    db.finish_run(run, "ok", cost_usd=0.31, num_turns=24)


def _fill_history(db: DB, days: Days, closed: list[dict]) -> None:
    """The runs, and the cards you approved and dropped, of the last ``WEEKS`` weeks."""
    rng = random.Random(5)
    runs = []
    for n in range(WEEKS * 7, 0, -1):
        day = days.today - timedelta(days=n)
        if day.weekday() < 5:
            runs += [(kind, days.at(day, hour), round(rng.uniform(*cost), 3)) for kind, hour, cost in (
                ("schedule", 8, (.15, .4)), ("plan", 8, (.06, .12)), ("schedule", 12, (.1, .3)), ("note", 13, (.02, .05)),
                ("schedule", 16, (.1, .3)), ("wrapup", 17, (.05, .1)))]
    sources = ("slack", "slack", "slack", "gmail", "gmail", "grain", "grain", "linear", "github", "hubspot")
    cards = [(rng.choice(sources), i["title"], i["createdAt"], "approved", None, i) for i in closed if rng.random() < 0.75]
    for n in range(WEEKS * 7):
        day = days.today - timedelta(days=n)
        if day.weekday() < 5 and rng.random() < 0.4:
            title, reason = rng.choice(DROPPED)
            cards.append((rng.choice(sources), title, days.at(day, rng.randint(9, 16)), "dropped", reason, None))
    with db.connect() as c:
        c.executemany("INSERT INTO runs (trigger, started_at, finished_at, status, since, cost_usd, num_turns) VALUES (?, ?, ?, 'ok', ?, ?, 20)",
                      [(kind, at, at, at, cost) for kind, at, cost in runs])
        c.executemany(
            "INSERT INTO candidates (source, source_id, source_url, title, title_key, signal, who, client_label, status, drop_reason, "
            "linear_identifier, linear_url, created_at, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(source, f"past-{n}", "https://example.com/message", title, title.lower(), "ask", rng.choice(USERS[1:])["name"],
              next((c for c in CLIENTS if c in title), None), status, reason, i and i["identifier"], i and i["url"], at, at)
             for n, (source, title, at, status, reason, i) in enumerate(cards)])


def _fill_hours(db: DB, days: Days, every: list[dict]) -> None:
    rng, final = random.Random(3), (days.now + timedelta(days=2)).isoformat()      # so no day is estimated again
    for n in range(WEEKS * 7):
        day, rows = days.today - timedelta(days=n), []
        if day.weekday() < 5 or n == 0:
            worked = [i for i in every if i["createdAt"][:10] <= day.isoformat() <= (i["completedAt"] or days.today.isoformat())[:10]]
            for i in rng.sample(worked, min(len(worked), rng.randint(3, 5))):
                client = next((x["name"] for x in i["labels"]["nodes"] if x["parent"]), hours.INTERNAL)
                rows.append({"identifier": i["identifier"], "folder": "", "title": i["title"], "client": client,
                             "project": i["project"] and i["project"]["name"], "kind": "measured",
                             "hours": round(rng.uniform(0.5, 2.2), 2), "prompts": rng.randint(3, 20)})
            rows.append({"identifier": "", "folder": "~/code/acme/tools", "title": "", "client": "", "project": None,
                         "kind": "measured", "hours": 0.5, "prompts": 4})
        db.set_work_day(day.isoformat(), rows, final)
        if rows and 0 < n and day.weekday() != 2:              # you confirmed every past day but the Wednesdays
            answers: dict[str, float] = {}
            for row in rows:
                client = row["client"] or hours.NO_TICKET
                answers[client] = answers.get(client, 0) + round(row["hours"] * 4) / 4
            db.set_hours_answers(day.isoformat(), answers)


CALL = "5f0c2a1e-0000-4000-8000-000000000001"      # a meeting in Grain


def _fill_cards(db: DB, settings: Settings, days: Days, run: int) -> None:
    def card(source: str, sid: str, title: str, signal: str, why: str, excerpt: str, **more) -> int:
        url = "https://example.slack.com/archives/C01/" if source == "slack" else f"https://example.com/{source}/"
        return tools.add_candidate(db, run, source=source, source_id=sid, source_url=url + sid.replace(":", "-").replace("#", "-"),
                                   title=title, signal=signal, why=why, excerpt=excerpt, settings=settings, **more)["id"]

    slack = "https://example.slack.com/archives/C01/"
    meeting = days.work(1)
    given = card("slack", "C01:10", "Pull the churn list for the review", "ask", "Jordan asks for the list before the review.",
                 "Can someone pull the churn list before the review?", who="Jordan Lee in #hooli", client_label="Hooli")
    db.decide(given, "approved", "ENG-193", "https://linear.app/example/issue/ENG-193", delegate=SAM["name"])
    tools.propose_followup(db, run, source="slack", source_id="C01:9", source_url=f"{slack}p9", target_issue="ENG-201",
                           reply_draft="Hi Jordan, did Hooli send the signed agreement? We need it before the kick-off.",
                           why="No reply in the thread since you asked.", excerpt="I will ask their legal team this week.")
    tools.propose_update(db, run, source="gmail", source_id="g3", source_url="https://example.com/gmail/g3", target_issue="ENG-203",
                         comment="Globex wants the comparison on the last 12 months, not 6.", why="Globex changed what they want to compare.",
                         excerpt="On second thought, please use the last 12 months.")
    tools.propose_close(db, run, source="gmail", source_id="g4", source_url="https://example.com/gmail/g4", target_issue="ENG-199",
                        why="Initech & Co sent the sample file.", excerpt="Attached: the sample file you asked for.")
    db.add_candidate(run, source="linear", source_id="stale:ENG-190", source_url="https://linear.app/example/issue/ENG-190",
                     title="ENG-190: Clean up the old feature flags", signal="stale_close", kind="stale", target_issue="ENG-190",
                     why="Low priority, and nobody touched it for 9 weeks.")
    card("hubspot", "deal:1", "Prepare the renewal of Initech & Co", "deadline", "The renewal is in 4 weeks.",
         "Renewal: Initech & Co, stage Negotiation", client_label="Initech & Co", due_date=days.work(20).isoformat())
    card("github", "acme/web#102", "Review acme/web #102: Add the usage page", "review_request", "Kim asks for your review.",
         "Add the usage page", who="kim-p")
    card("slack", "C02:5", "Waiting on Sam: access to the staging bucket", "waiting_on", "Sam said that they will add you today.",
         "Sure, I will add you today.", who="Sam Rivera in #data-platform", project="Data platform")
    card("gmail", "g5", "Book the room for the team demo", "commitment", "You said that you will book the room.",
         "I will book the room.", who="Kim Park", done_proof="Kim wrote later: the room is booked.", done_url="https://example.com/gmail/g6")
    card("slack", "C01:12", "Fix the double customers in the Globex export", "ask", "Kim reports the same rows as ENG-218.",
         "The Globex file has some customers twice, can you look?", who="Kim Park in #globex", client_label="Globex",
         possible_duplicate="ENG-218", duplicate_advice="drop", duplicate_reason="The same rows, in the same file.")
    card("grain", f"{CALL}#2", "Share the recording of the scoring call with Sam", "action_item", "You took this action in the call.",
         "Ada: I will send Sam the recording.", who="Initech & Co scoring call", client_label="Initech & Co", due_date=days.work(1).isoformat())
    card("grain", f"{CALL}#1", "Write up the scoring decision for Initech & Co", "action_item", "You took this action in the call.",
         "Ada: I will write up what we decided and send it.", who="Initech & Co scoring call", client_label="Initech & Co",
         due_date=days.work(2).isoformat(), priority=2, subtasks=[{"title": "Ask Kim to check the figures"}, {"title": "Send it to Initech & Co"}])
    tools.report_recap(db, run, meeting_id=CALL, title="Initech & Co scoring call", who="Pat (Initech & Co), Kim Park",
                       source_url="https://example.com/grain/call",
                       text="Hi Pat,\n\nThank you for the call. We decided to use the simple model first, and to compare it with the "
                            "second one after a month.\n\nI will send you the write-up this week. You will send us the list of closed accounts.\n\nAda")
    card("gmail", "g2", "Send Hooli the timeline of the pilot", "commitment", "You promised it in this thread.",
         "I will send you the timeline tomorrow.", who="Robin (Hooli)", client_label="Hooli", project="Hooli pilot",
         due_date=days.work(1).isoformat(), priority=2)
    card("slack", "C01:20", "Send Kim the audience counts for Globex", "ask", "Kim needs the counts for the launch page.",
         "Hey Ada, can you send me the final counts for the three audiences today?", who="Kim Park in #globex", sender="Kim Park",
         channel="#globex", client_label="Globex", project="Globex launch", due_date=days.today.isoformat(), priority=2,
         steps=["Count the three audiences", "Post the counts in the thread"], reply_draft="Hi Kim, yes. You will have them by 4.")
    prep = card("calendar", "e1", f"Prep for the Globex weekly {meeting:%a} 10:00", "meeting_prep", "You meet people from Globex.",
                f"{meeting:%a} 10:00-10:30 Globex weekly", who="Kim Park, Lee (Globex)", client_label="Globex",
                due_date=meeting.isoformat(), steps=["Check ENG-218: the duplicate rows", "Read the notes of the last call"])
    tools.report_prep_brief(db, run, card=prep, last_call="They want the new export before the launch, and a second audience after it.",
                            you_owe="[the audience sizes](ENG-216), late, and [the export](ENG-218), due today.",
                            they_owe="The final text of the launch page.")
    db.add_mute("sender", "gmail", "news@example.com", "news@example.com")


def _fill_days(db: DB, settings: Settings, days: Days, run: int) -> None:
    """The agendas, the Today lists, and what the agent wrote until now: the plan, the note and the wrap-up."""
    today, before = days.today.isoformat(), days.work(-1).isoformat()
    standup = {"start": "09:30", "end": "09:45", "title": "Standup"}
    meetings = {
        0: [standup, {"start": "11:00", "end": "11:30", "title": "Hooli pilot check", "external": True}, {"start": "15:00", "end": "15:30", "title": "1:1 with Kim"}],
        1: [standup, {"start": "10:00", "end": "10:30", "title": "Globex weekly", "external": True}],
        2: [standup, {"start": "13:00", "end": "14:00", "title": "Queue design review"}],
        3: [standup, {"start": "14:00", "end": "14:45", "title": "Hooli kick-off", "external": True}],
        4: [standup, {"start": "16:00", "end": "16:30", "title": "Team demo"}],
        -1: [standup, {"start": "14:00", "end": "14:30", "title": "Initech & Co scoring call", "external": True}],
    }
    for n, events in meetings.items():
        tools.report_agenda(db, run, day=days.work(n).isoformat(), events=events)
    issue = lambda number: f"id-ENG-{number}"
    db.set_today(before, [issue(216), issue(218), issue(210)])
    db.set_today(today, [issue(218), issue(214)])
    tools.report_wrapup(db, run, day=before, summary="Good progress on [the export](ENG-218). The audience sizes wait on a last check.", items=[
        {"identifier": "ENG-216", "action": "carry", "next": "Check the third audience, then send all three."},
        {"identifier": "ENG-218", "action": "carry", "next": "Add the test with two addresses."},
        {"identifier": "ENG-210", "action": "carry", "next": "Merge the pull request."}],
        start_with={"identifier": "ENG-216", "why": "Globex waits for it."})
    tools.report_plan(
        db, run, day=today, headline="Globex first: the export and the audience sizes",
        recap="You found the cause of [the duplicate rows](ENG-218) and got an approval for [the import](ENG-210).",
        summary="The Globex weekly is on the next working day, so finish [the export](ENG-218) and send [the sizes](ENG-216) today.",
        picks=[{"identifier": "ENG-216", "minutes": 30, "why": "Late, and Globex needs it for the launch."},
               {"identifier": "ENG-218", "minutes": 90, "why": "Urgent, and Kim asked for one change in the pull request."},
               {"identifier": "ENG-214", "minutes": 45, "why": "You meet Hooli at 11:00."},
               {"identifier": "ENG-219", "minutes": 60, "why": "The summary is due on the next working day."}],
        set_aside=[{"identifier": "ENG-195", "action": "move", "move_to": days.work(3).isoformat(), "why": "Nobody waits for it this week."},
                   {"identifier": "ENG-201", "action": "ask", "message": "Hi Jordan, any news on the signed agreement?", "why": "No reply since you asked."}],
        estimates=[{"identifier": f"ENG-{n}", "minutes": m} for n, m in ((206, 180), (208, 240), (203, 150), (210, 45), (212, 120), (188, 60))])
    windows = settings.workday_windows()
    if days.now.hour >= windows["note_hour"]:
        tools.report_note(db, run, day=today, headline="Send the audience sizes before your 1:1",
                          summary="[The export](ENG-218) needs one more hour. After it, [the figures](ENG-219) fit before the end of the day.")
    if days.now.hour >= windows["wrapup_hour"]:
        tools.report_wrapup(db, run, day=today, summary="You closed two issues. [The export](ENG-218) needs one more test.", items=[
            {"identifier": "ENG-218", "action": "carry", "next": "Add the test with two addresses."},
            {"identifier": "ENG-219", "action": "carry", "next": "Copy the figures to the summary."},
            {"identifier": "ENG-195", "action": "move", "move_to": days.work(3).isoformat(), "why": "Nobody waits for it this week."}],
            start_with={"identifier": "ENG-218", "why": "Globex asks about it in the weekly call."})
