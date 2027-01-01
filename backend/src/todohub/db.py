"""SQLite storage: the candidate queue, sweep runs and per-source status."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY,
    trigger       TEXT NOT NULL,              -- schedule | manual (sweeps) | capture | plan | wrapup | note | block | name
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    status        TEXT NOT NULL,              -- running | ok | error
    since         TEXT NOT NULL,              -- messages after this time were scanned
    cost_usd      REAL,
    num_turns     INTEGER,
    error         TEXT,
    log_path      TEXT
);

CREATE TABLE IF NOT EXISTS candidates (
    id                 INTEGER PRIMARY KEY,
    run_id             INTEGER REFERENCES runs(id),
    source             TEXT NOT NULL,         -- one of SOURCES
    source_id          TEXT NOT NULL,         -- message ts / email id / meeting id
    source_url         TEXT,
    title              TEXT NOT NULL,
    title_key          TEXT NOT NULL,         -- normalized title, for dedup
    signal             TEXT NOT NULL,         -- one of tools.TASK_SIGNALS, or done | update (a Linear issue to close or update)
    why                TEXT,
    excerpt            TEXT,
    who                TEXT,                  -- who asked / who was in the meeting
    client_label       TEXT,
    due_date           TEXT,
    priority           INTEGER NOT NULL DEFAULT 0,
    possible_duplicate TEXT,                  -- Linear identifier of a similar open issue
    links              TEXT NOT NULL DEFAULT '[]',        -- JSON [{url, title}] mentioned in the source
    subtasks           TEXT NOT NULL DEFAULT '[]',        -- JSON [{title, due_date}]
    status             TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | dropped
    drop_reason        TEXT,                  -- not_mine | already_done | noise | duplicate | delegated | other
    drop_note          TEXT,                  -- optional one-line note when drop_reason = 'other'
    kind               TEXT NOT NULL DEFAULT 'task',      -- task | waiting | close | comment | stale | followup
    target_issue       TEXT,                  -- close/comment: the Linear identifier it acts on
    comment            TEXT,                  -- comment: the proposed update
    project            TEXT,                  -- suggested Linear project name
    milestone          TEXT,                  -- suggested milestone of that project, by name
    category           TEXT,                  -- task type: code | analysis | model | review | meeting | email | writing | admin
    linear_identifier  TEXT,
    linear_url         TEXT,
    created_at         TEXT NOT NULL,
    decided_at         TEXT,
    UNIQUE (source, source_id, title_key)
);

CREATE TABLE IF NOT EXISTS source_status (
    run_id        INTEGER REFERENCES runs(id),
    source        TEXT NOT NULL,
    ok            INTEGER NOT NULL,
    detail        TEXT,
    items_scanned INTEGER,
    PRIMARY KEY (run_id, source)
);

CREATE TABLE IF NOT EXISTS seen (              -- items scanned that produced no task
    source     TEXT NOT NULL,
    source_id  TEXT NOT NULL,
    seen_at    TEXT NOT NULL,
    PRIMARY KEY (source, source_id)
);

CREATE TABLE IF NOT EXISTS today (               -- issues picked for a day, in order
    day            TEXT NOT NULL,               -- YYYY-MM-DD, the Mac's time zone
    issue_id       TEXT NOT NULL,
    position       INTEGER NOT NULL,
    event_start    TEXT,                        -- calendar block, if one was made
    event_minutes  INTEGER,
    event_link     TEXT,
    PRIMARY KEY (day, issue_id)
);

CREATE TABLE IF NOT EXISTS mute_rules (          -- senders, channels and repos the sweep should skip
    id              INTEGER PRIMARY KEY,
    kind            TEXT NOT NULL,                   -- sender | channel | repo
    source          TEXT NOT NULL,                   -- slack | gmail | linear | github
    value           TEXT NOT NULL,                   -- lowercased sender, Slack channel id, or owner/repo
    label           TEXT NOT NULL,                   -- what to show: "news@vendor.com", "#alerts", "org/repo"
    created_at      TEXT NOT NULL,
    blocked         INTEGER NOT NULL DEFAULT 0,      -- candidates refused since
    last_blocked_at TEXT,
    UNIQUE (kind, source, value)
);

CREATE TABLE IF NOT EXISTS hidden_pulls (        -- pull requests that Mine and To review do not show; nothing changes on GitHub
    repo    TEXT NOT NULL,                       -- owner/name
    number  INTEGER NOT NULL,
    PRIMARY KEY (repo, number)
);

CREATE TABLE IF NOT EXISTS recaps (              -- the draft recap email of a call with people from outside
    meeting_id  TEXT PRIMARY KEY,                -- the Grain meeting id
    title       TEXT NOT NULL,
    who         TEXT,
    source_url  TEXT NOT NULL,
    text        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    done_at     TEXT                             -- when you copied or dismissed it
);

CREATE TABLE IF NOT EXISTS work_hours (           -- a day's estimate of your hours: a row for each ticket or folder
    day        TEXT NOT NULL,                    -- YYYY-MM-DD, the Mac's time zone
    identifier TEXT NOT NULL,                    -- issue identifier; '' for prompts on no ticket
    folder     TEXT NOT NULL,                    -- where those prompts were typed; '' for a ticket
    title      TEXT NOT NULL,
    client     TEXT NOT NULL,                    -- the ticket's client label, or 'Internal'; '' for a folder
    project    TEXT,
    kind       TEXT NOT NULL,                    -- measured | assumed
    hours      REAL NOT NULL,
    prompts    INTEGER NOT NULL,
    PRIMARY KEY (day, identifier, folder)
);

CREATE TABLE IF NOT EXISTS work_days (            -- when each day was last estimated
    day           TEXT PRIMARY KEY,
    estimated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hours_answers (        -- the hours you gave for a day and a client; they replace the estimate
    day     TEXT NOT NULL,
    client  TEXT NOT NULL,                       -- a client label, 'Internal' or 'No ticket'
    hours   REAL NOT NULL,
    PRIMARY KEY (day, client)
);

CREATE TABLE IF NOT EXISTS usage_counts (         -- how many times you used a page, an action or a key; see usage.py
    day     TEXT NOT NULL,                       -- YYYY-MM-DD, the Mac's time zone
    event   TEXT NOT NULL,                       -- a name from usage.EVENTS
    count   INTEGER NOT NULL,
    PRIMARY KEY (day, event)
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

SOURCES = ("slack", "gmail", "grain", "calendar", "linear", "github", "hubspot", "manual")
SWEEP_TRIGGERS = ("schedule", "manual")
CAPTURE_TRIGGERS = ("capture",)
PLAN_TRIGGERS = ("plan",)
WRAPUP_TRIGGERS = ("wrapup",)
NOTE_TRIGGERS = ("note",)
CANDIDATE_FIELDS = (
    "id", "run_id", "source", "source_id", "source_url", "title", "signal", "why", "excerpt", "who",
    "client_label", "new_client_label", "due_date", "priority", "possible_duplicate", "links", "steps", "subtasks", "status", "drop_reason", "drop_note", "kind", "target_issue", "comment", "project", "milestone", "category",
    "duplicate_advice", "duplicate_reason", "reply_draft", "prep_brief", "sender", "channel", "handled", "team_key", "team_reason",
    "linear_identifier", "linear_url", "replied", "delegate", "created_at", "decided_at",
)
EDITABLE_FIELDS = ("title", "client_label", "due_date", "priority", "why", "steps", "subtasks", "comment", "project", "milestone",
                   "category", "reply_draft")
JSON_FIELDS = ("links", "steps", "subtasks", "prep_brief")
HOURS_FIELDS = ("day", "identifier", "folder", "title", "client", "project", "kind", "hours", "prompts")
# Columns added after the first release, so an existing queue is upgraded in place.
MIGRATIONS = {
    "links": "ALTER TABLE candidates ADD COLUMN links TEXT NOT NULL DEFAULT '[]'",
    "subtasks": "ALTER TABLE candidates ADD COLUMN subtasks TEXT NOT NULL DEFAULT '[]'",
    "drop_reason": "ALTER TABLE candidates ADD COLUMN drop_reason TEXT",
    "drop_note": "ALTER TABLE candidates ADD COLUMN drop_note TEXT",
    "kind": "ALTER TABLE candidates ADD COLUMN kind TEXT NOT NULL DEFAULT 'task'",
    "target_issue": "ALTER TABLE candidates ADD COLUMN target_issue TEXT",
    "comment": "ALTER TABLE candidates ADD COLUMN comment TEXT",
    "project": "ALTER TABLE candidates ADD COLUMN project TEXT",
    "milestone": "ALTER TABLE candidates ADD COLUMN milestone TEXT",
    "category": "ALTER TABLE candidates ADD COLUMN category TEXT",
    # What an approval did in Linear (JSON), so it can be undone.
    "undo": "ALTER TABLE candidates ADD COLUMN undo TEXT",
    # For a possible duplicate: drop | merge | new, and a one-line reason.
    "duplicate_advice": "ALTER TABLE candidates ADD COLUMN duplicate_advice TEXT",
    "duplicate_reason": "ALTER TABLE candidates ADD COLUMN duplicate_reason TEXT",
    # A reply the user could send to an ask (Slack or email), drafted by the sweep.
    "reply_draft": "ALTER TABLE candidates ADD COLUMN reply_draft TEXT",
    # What to know before the meeting of a prep card (JSON {part: text}); see tools.report_prep_brief.
    "prep_brief": "ALTER TABLE candidates ADD COLUMN prep_brief TEXT NOT NULL DEFAULT '{}'",
    # Who and where a candidate came from, for mute rules.
    "sender": "ALTER TABLE candidates ADD COLUMN sender TEXT",
    "channel": "ALTER TABLE candidates ADD COLUMN channel TEXT",
    # A Linear issue that seems to have handled a pending candidate already (JSON); see handled.py.
    "handled": "ALTER TABLE candidates ADD COLUMN handled TEXT",
    # A client label to create on approve, for a customer that has none yet; see tools.add_candidate.
    "new_client_label": "ALTER TABLE candidates ADD COLUMN new_client_label TEXT",
    # The parts of one deliverable, a checklist in the issue's description (JSON [title]).
    "steps": "ALTER TABLE candidates ADD COLUMN steps TEXT NOT NULL DEFAULT '[]'",
    # 1: approved with no Linear issue, because the user answered it (Replied).
    "replied": "ALTER TABLE candidates ADD COLUMN replied INTEGER NOT NULL DEFAULT 0",
    # The teammate an approved task was delegated to: the issue's assignee.
    "delegate": "ALTER TABLE candidates ADD COLUMN delegate TEXT",
    # The team the sweep recommends for the issue when it is not your own, and why; see tools.add_candidate.
    "team_key": "ALTER TABLE candidates ADD COLUMN team_key TEXT",
    "team_reason": "ALTER TABLE candidates ADD COLUMN team_reason TEXT",
}
KINDS = ("task", "waiting", "close", "comment", "stale", "followup")
# A source that a sweep stopped at the card limit (Settings.max_cards): not an error, and not read to the end, so the
# next sweep reads it again from its last full read.
CARD_LIMIT_DETAIL = "Stopped at the card limit: the next sweep reads on from here"

MISSED_EXAMPLES = 10            # missed tasks in the sweep prompt
DROP_REASONS = ("not_mine", "already_done", "noise", "duplicate", "delegated", "other")


def _row(row: sqlite3.Row) -> dict:
    d = dict(row)
    for f in JSON_FIELDS:
        if f in d:
            d[f] = json.loads(d[f] or "[]")
    if "handled" in d:
        d["handled"] = json.loads(d["handled"]) if d["handled"] else None
    return d


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _item(source_id: str) -> str:
    """The message or the meeting of a card: a second task of the same one has its id with "#2"."""
    return source_id.split("#", 1)[0]


def sent_at(source: str, source_id: str) -> datetime | None:
    """When a Slack message or an email was sent: its id holds the time. None for any other id."""
    if source == "slack" and (ts := re.fullmatch(r"\w+:(\d{10})\.\d+", source_id)):
        seconds = int(ts[1])
    elif source == "gmail" and re.fullmatch(r"[0-9a-f]{16}", source_id):
        seconds = (int(source_id, 16) >> 20) / 1000
    else:
        return None
    return datetime.fromtimestamp(seconds, timezone.utc)


def title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


class DB:
    def __init__(self, path: Path | str):
        self.path = str(path)
        with self.connect() as c:
            c.executescript(SCHEMA)
            have = {r["name"] for r in c.execute("PRAGMA table_info(candidates)")}
            for column, sql in MIGRATIONS.items():
                if column not in have:
                    c.execute(sql)
            c.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_candidates_followup_once "
                "ON candidates (target_issue, due_date) "
                "WHERE kind = 'followup' AND target_issue IS NOT NULL AND due_date IS NOT NULL"
            )
            # Each item of the runs up to this one stays seen, also the item that a run stopped in.
            c.execute("INSERT OR IGNORE INTO meta (key, value) "
                      "SELECT 'items_seen_through_run', COALESCE(MAX(id), 0) FROM runs")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- meta -------------------------------------------------------------------------
    def get_meta(self, key: str, default: Any = None) -> Any:
        with self.connect() as c:
            row = c.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set_meta(self, key: str, value: Any) -> None:
        with self.connect() as c:
            c.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )

    # ---- runs -------------------------------------------------------------------------
    def start_run(self, trigger: str, since: str, log_path: str | None = None) -> int:
        with self.connect() as c:
            cur = c.execute(
                "INSERT INTO runs (trigger, started_at, status, since, log_path) VALUES (?, ?, 'running', ?, ?)",
                (trigger, now_iso(), since, log_path),
            )
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, status: str, cost_usd: float | None = None,
                   num_turns: int | None = None, error: str | None = None) -> None:
        with self.connect() as c:
            c.execute(
                "UPDATE runs SET finished_at = ?, status = ?, cost_usd = ?, num_turns = ?, error = ? WHERE id = ?",
                (now_iso(), status, cost_usd, num_turns, error, run_id),
            )

    def cost_since(self, since_iso: str, before_iso: str = "9") -> float:
        """What every run started at or after ``since_iso``, and before ``before_iso``, cost, in US$."""
        with self.connect() as c:
            return c.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM runs WHERE started_at >= ? AND started_at < ?",
                             (since_iso, before_iso)).fetchone()[0]

    def runs_since(self, since_iso: str) -> list[dict]:
        """The trigger, start and cost of every run started at or after ``since_iso``."""
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT trigger, started_at, cost_usd FROM runs WHERE started_at >= ?", (since_iso,))]

    def first_run_at(self) -> str | None:
        with self.connect() as c:
            return c.execute("SELECT MIN(started_at) FROM runs").fetchone()[0]

    def get_run(self, run_id: int, with_sources: bool = False) -> dict | None:
        with self.connect() as c:
            row = c.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if not row:
                return None
            run = dict(row)
            run["added"] = c.execute("SELECT COUNT(*) FROM candidates WHERE run_id = ?", (run_id,)).fetchone()[0]
            if with_sources:
                run["sources"] = [
                    {**dict(r), "ok": bool(r["ok"])} for r in c.execute(
                        "SELECT source, ok, detail, items_scanned FROM source_status WHERE run_id = ? ORDER BY source",
                        (run_id,),
                    )
                ]
        return run

    def list_runs(self, limit: int = 30) -> list[dict]:
        with self.connect() as c:
            ids = [r["id"] for r in c.execute("SELECT id FROM runs ORDER BY id DESC LIMIT ?", (limit,))]
        return [self.get_run(i, with_sources=True) for i in ids]

    def count_candidates_for_run(self, run_id: int) -> int:
        with self.connect() as c:
            return c.execute(
                "SELECT COUNT(*) FROM candidates WHERE run_id = ? AND kind != 'stale'", (run_id,)
            ).fetchone()[0]

    def latest_run(self, kind: str = "sweep") -> dict | None:
        """Latest sweep (scheduled or manual), or latest capture when kind="capture"."""
        triggers = {"capture": CAPTURE_TRIGGERS, "plan": PLAN_TRIGGERS, "wrapup": WRAPUP_TRIGGERS,
                    "note": NOTE_TRIGGERS, "agenda": ("agenda",), "mission_wrapup": ("mission_wrapup",)}.get(kind, SWEEP_TRIGGERS)
        marks = ", ".join("?" * len(triggers))
        with self.connect() as c:
            row = c.execute(
                f"SELECT id FROM runs WHERE trigger IN ({marks}) ORDER BY id DESC LIMIT 1", triggers
            ).fetchone()
        return self.get_run(row["id"], with_sources=True) if row else None

    def last_successful_start(self) -> str | None:
        with self.connect() as c:
            row = c.execute(
                "SELECT started_at FROM runs WHERE status = 'ok' AND trigger IN ('schedule', 'manual') "
                "ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return row["started_at"] if row else None

    def last_ok_start(self, source: str) -> str | None:
        """Start of the latest finished sweep in which ``source`` reported success, read to the end."""
        with self.connect() as c:
            row = c.execute(
                "SELECT r.started_at FROM runs r JOIN source_status s ON s.run_id = r.id "
                "WHERE s.source = ? AND s.ok = 1 AND COALESCE(s.detail, '') != ? AND r.status = 'ok' "
                "AND r.trigger IN ('schedule', 'manual') ORDER BY r.id DESC LIMIT 1",
                (source, CARD_LIMIT_DETAIL)).fetchone()
        return row["started_at"] if row else None

    FAIL_STREAK_LOOKBACK = 20      # reports looked at when counting failures in a row

    def source_overview(self, sources: list[str]) -> list[dict]:
        """Per source: its latest report in any sweep (full or one-source), when it last worked, and
        how many of its latest reports failed in a row (``fail_streak``, from ``failing_since``)."""
        out = []
        with self.connect() as c:
            for source in sources:
                rows = c.execute(
                    "SELECT s.ok, s.detail, s.items_scanned, r.started_at, r.id FROM source_status s "
                    "JOIN runs r ON r.id = s.run_id WHERE s.source = ? AND r.trigger IN ('schedule', 'manual') "
                    "ORDER BY r.id DESC LIMIT ?", (source, self.FAIL_STREAK_LOOKBACK)).fetchall()
                row = rows[0] if rows else None
                streak = 0
                for r in rows:
                    if r["ok"]:
                        break
                    streak += 1
                out.append({"source": source, "ok": bool(row["ok"]) if row else None,
                            "detail": row["detail"] if row else None, "at": row["started_at"] if row else None,
                            "stopped": bool(row) and row["detail"] == CARD_LIMIT_DETAIL,
                            "run_id": row["id"] if row else None, "last_ok_at": self.last_ok_start(source),
                            "fail_streak": streak, "failing_since": rows[streak - 1]["started_at"] if streak else None})
        return out

    def note_card_limit(self, run_id: int) -> None:
        """This run reached the card limit. Kept apart from the source reports, which a later report can replace."""
        runs = self.get_meta("card_limit_runs", []) or []
        if run_id not in runs:
            self.set_meta("card_limit_runs", (runs + [run_id])[-50:])

    def has_hit_card_limit(self, run_id: int) -> bool:
        return run_id in (self.get_meta("card_limit_runs", []) or [])

    def first_stopped_since(self, source: str) -> str | None:
        """For a source that stopped at the card limit before any full read: the start of its oldest such sweep."""
        with self.connect() as c:
            row = c.execute(
                "SELECT MIN(r.since) AS since FROM runs r JOIN source_status s ON s.run_id = r.id "
                "WHERE s.source = ? AND s.detail = ? AND r.trigger IN ('schedule', 'manual')",
                (source, CARD_LIMIT_DETAIL)).fetchone()
        return row["since"] if row else None

    def has_reported(self, source: str) -> bool:
        with self.connect() as c:
            return c.execute("SELECT 1 FROM source_status WHERE source = ? LIMIT 1", (source,)).fetchone() is not None

    def mark_stale_runs(self, older_than_iso: str) -> None:
        """A run still 'running' from before ``older_than_iso`` died without cleaning up."""
        with self.connect() as c:
            c.execute(
                "UPDATE runs SET status = 'error', finished_at = ?, error = 'Run was interrupted' "
                "WHERE status = 'running' AND started_at < ?",
                (now_iso(), older_than_iso),
            )

    def report_source_status(self, run_id: int, source: str, ok: bool, detail: str,
                             items_scanned: int | None) -> None:
        with self.connect() as c:
            c.execute(
                "INSERT INTO source_status (run_id, source, ok, detail, items_scanned) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(run_id, source) DO UPDATE SET ok = excluded.ok, detail = excluded.detail, "
                "items_scanned = excluded.items_scanned",
                (run_id, source, int(ok), detail, items_scanned),
            )

    # ---- candidates -------------------------------------------------------------------
    def is_seen(self, source: str, source_id: str) -> bool:
        with self.connect() as c:
            row = c.execute(
                "SELECT 1 FROM candidates WHERE source = ? AND source_id = ? "
                "UNION ALL SELECT 1 FROM seen WHERE source = ? AND source_id = ? LIMIT 1",
                (source, source_id, source, source_id),
            ).fetchone()
        return row is not None

    def has_card(self, source: str, source_id: str) -> bool:
        with self.connect() as c:
            return c.execute("SELECT 1 FROM candidates WHERE source = ? AND source_id = ?", (source, source_id)).fetchone() is not None

    def unfinished_cards(self, source: str, source_id: str) -> list[str]:
        """The titles of the item's cards when a run stopped in it, so it can hold more tasks: the run ended as an
        error, its last card is from the item, and no sweep has read ``source`` to the end since. Else []."""
        with self.connect() as c:
            run = c.execute(
                "SELECT r.started_at FROM runs r JOIN candidates c ON c.run_id = r.id WHERE r.status = 'error' "
                "AND r.id > (SELECT CAST(value AS INTEGER) FROM meta WHERE key = 'items_seen_through_run') "
                "AND c.id = (SELECT MAX(id) FROM candidates WHERE source = ? AND source_id = ?) "
                "AND c.id = (SELECT MAX(id) FROM candidates WHERE run_id = r.id AND kind != 'stale') "
                "AND NOT EXISTS (SELECT 1 FROM seen WHERE source = c.source AND source_id = c.source_id)",
                (source, source_id)).fetchone()
            titles = [r["title"] for r in c.execute(
                "SELECT title FROM candidates WHERE source = ? AND source_id = ? ORDER BY id", (source, source_id))]
        return titles if run and (self.last_ok_start(source) or "") < run["started_at"] else []

    def mark_seen(self, source: str, source_id: str) -> None:
        with self.connect() as c:
            c.execute(
                "INSERT OR IGNORE INTO seen (source, source_id, seen_at) VALUES (?, ?, ?)",
                (source, source_id, now_iso()),
            )

    def add_candidate(self, run_id: int | None, **f: Any) -> tuple[bool, int | None]:
        """Insert a candidate. Returns (added, id); added is False for a duplicate."""
        key = title_key(f["title"])
        with self.connect() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO candidates (run_id, source, source_id, source_url, title, title_key, signal, "
                "why, excerpt, who, client_label, new_client_label, due_date, priority, possible_duplicate, links, steps, "
                "subtasks, kind, target_issue, comment, project, milestone, category, duplicate_advice, duplicate_reason, reply_draft, "
                "sender, channel, team_key, team_reason, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id, f["source"], f["source_id"], f.get("source_url"), f["title"], key, f["signal"],
                    f.get("why"), f.get("excerpt"), f.get("who"), f.get("client_label"),
                    f.get("new_client_label"), f.get("due_date"),
                    int(f.get("priority") or 0), f.get("possible_duplicate"),
                    json.dumps(f.get("links") or []), json.dumps(f.get("steps") or []),
                    json.dumps(f.get("subtasks") or []),
                    f.get("kind") or "task", f.get("target_issue"), f.get("comment"), f.get("project"), f.get("milestone"),
                    f.get("category"), f.get("duplicate_advice"), f.get("duplicate_reason"),
                    f.get("reply_draft"), f.get("sender"), f.get("channel"), f.get("team_key"), f.get("team_reason"),
                    now_iso(),
                ),
            )
            if cur.rowcount == 0:
                return False, None
            return True, int(cur.lastrowid)

    def list_candidates(self, status: str = "pending") -> list[dict]:
        with self.connect() as c:
            rows = c.execute(
                f"SELECT {', '.join(CANDIDATE_FIELDS)} FROM candidates WHERE status = ? ORDER BY created_at DESC, id DESC",
                (status,),
            ).fetchall()
        return [_row(r) for r in rows]

    def set_undo(self, cid: int, record: dict | None) -> None:
        with self.connect() as c:
            c.execute("UPDATE candidates SET undo = ? WHERE id = ?", (json.dumps(record) if record else None, cid))

    def get_undo(self, cid: int) -> dict | None:
        with self.connect() as c:
            row = c.execute("SELECT undo FROM candidates WHERE id = ?", (cid,)).fetchone()
        return json.loads(row["undo"]) if row and row["undo"] else None

    def get_candidate(self, cid: int) -> dict | None:
        with self.connect() as c:
            row = c.execute(f"SELECT {', '.join(CANDIDATE_FIELDS)} FROM candidates WHERE id = ?", (cid,)).fetchone()
        return _row(row) if row else None

    def client_cards(self, client: str) -> list[dict]:
        """Every card of a client that tells when you meet or renew: meeting prep, Grain and HubSpot deals, oldest first."""
        with self.connect() as c:
            rows = c.execute(
                f"SELECT {', '.join(CANDIDATE_FIELDS)} FROM candidates WHERE client_label = ? "
                "AND (signal = 'meeting_prep' OR source = 'grain' OR source_id LIKE 'deal:%') ORDER BY id", (client,)).fetchall()
        return [_row(r) for r in rows]

    def update_candidate(self, cid: int, **changes: Any) -> dict | None:
        changes = {k: v for k, v in changes.items() if k in EDITABLE_FIELDS}
        if "client_label" in changes:
            changes["new_client_label"] = None      # a candidate has a client label or a new one, never both
        for f in JSON_FIELDS:
            if f in changes:
                changes[f] = json.dumps(changes[f] or [])
        if changes:
            sets = ", ".join(f"{k} = ?" for k in changes)
            params = list(changes.values())
            if "title" in changes:
                sets += ", title_key = ?"
                params.append(title_key(changes["title"]))
            with self.connect() as c:
                c.execute(f"UPDATE candidates SET {sets} WHERE id = ?", (*params, cid))
        return self.get_candidate(cid)

    def claim(self, cid: int) -> bool:
        """Mark a pending candidate as being approved. False if another request got there first."""
        with self.connect() as c:
            return c.execute(
                "UPDATE candidates SET status = 'approving' WHERE id = ? AND status = 'pending'", (cid,)
            ).rowcount == 1

    def release(self, cid: int | None = None) -> None:
        """Undo a claim after a failed approval (or, with no id, all claims left by a crash)."""
        with self.connect() as c:
            if cid is None:
                c.execute("UPDATE candidates SET status = 'pending' WHERE status = 'approving'")
            else:
                c.execute("UPDATE candidates SET status = 'pending' WHERE id = ? AND status = 'approving'", (cid,))

    def set_handled(self, cid: int, handled: dict | None) -> None:
        with self.connect() as c:
            c.execute("UPDATE candidates SET handled = ? WHERE id = ?",
                      (json.dumps(handled) if handled else None, cid))

    def set_prep_brief(self, cid: int, brief: dict[str, str]) -> None:
        with self.connect() as c:
            c.execute("UPDATE candidates SET prep_brief = ? WHERE id = ?", (json.dumps(brief), cid))

    def decide(self, cid: int, status: str, linear_identifier: str | None = None,
               linear_url: str | None = None, drop_reason: str | None = None,
               replied: bool = False, delegate: str | None = None,
               drop_note: str | None = None) -> dict | None:
        decided = None if status == "pending" else now_iso()
        note = drop_note if status == "dropped" and drop_reason == "other" else None
        with self.connect() as c:
            c.execute(
                "UPDATE candidates SET status = ?, decided_at = ?, linear_identifier = ?, linear_url = ?, "
                "drop_reason = ?, drop_note = ?, replied = ?, delegate = ? WHERE id = ?",
                (status, decided, linear_identifier, linear_url, drop_reason, note, replied, delegate, cid),
            )
        return self.get_candidate(cid)

    # ---- today ------------------------------------------------------------------------
    def get_today(self, day: str) -> list[dict]:
        with self.connect() as c:
            rows = c.execute(
                "SELECT issue_id, position, event_start, event_minutes, event_link FROM today "
                "WHERE day = ? ORDER BY position", (day,)).fetchall()
        return [dict(r) for r in rows]

    def set_today(self, day: str, issue_ids: list[str]) -> list[dict]:
        """Replace the day's picks with ``issue_ids`` in that order; keep blocks already made."""
        with self.connect() as c:
            keep = {r["issue_id"]: dict(r) for r in c.execute("SELECT * FROM today WHERE day = ?", (day,))}
            c.execute("DELETE FROM today WHERE day = ?", (day,))
            for pos, issue_id in enumerate(dict.fromkeys(issue_ids)):
                old = keep.get(issue_id, {})
                c.execute(
                    "INSERT INTO today (day, issue_id, position, event_start, event_minutes, event_link) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (day, issue_id, pos, old.get("event_start"), old.get("event_minutes"), old.get("event_link")),
                )
        return self.get_today(day)

    def set_block(self, day: str, issue_id: str, start: str, minutes: int, link: str | None) -> None:
        with self.connect() as c:
            c.execute(
                "UPDATE today SET event_start = ?, event_minutes = ?, event_link = ? WHERE day = ? AND issue_id = ?",
                (start, minutes, link, day, issue_id),
            )

    # ---- learning from decisions ------------------------------------------------------
    # ---- mute rules ---------------------------------------------------------------------
    def list_mutes(self) -> list[dict]:
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM mute_rules ORDER BY created_at DESC, id DESC")]

    def add_mute(self, kind: str, source: str, value: str, label: str) -> dict:
        with self.connect() as c:
            c.execute("INSERT OR IGNORE INTO mute_rules (kind, source, value, label, created_at) VALUES (?, ?, ?, ?, ?)",
                      (kind, source, value, label, now_iso()))
            row = c.execute("SELECT * FROM mute_rules WHERE kind = ? AND source = ? AND value = ?",
                            (kind, source, value)).fetchone()
        return dict(row)

    def delete_mute(self, rule_id: int) -> bool:
        with self.connect() as c:
            return c.execute("DELETE FROM mute_rules WHERE id = ?", (rule_id,)).rowcount > 0

    def bump_mute(self, rule_id: int) -> None:
        with self.connect() as c:
            c.execute("UPDATE mute_rules SET blocked = blocked + 1, last_blocked_at = ? WHERE id = ?", (now_iso(), rule_id))

    # ---- pull requests hidden from Mine and To review -----------------------------------
    def hidden_pulls(self) -> set[tuple[str, int]]:
        with self.connect() as c:
            return {(r["repo"], r["number"]) for r in c.execute("SELECT repo, number FROM hidden_pulls")}

    def hide_pull(self, repo: str, number: int) -> None:
        with self.connect() as c:
            c.execute("INSERT OR IGNORE INTO hidden_pulls (repo, number) VALUES (?, ?)", (repo, number))

    def restore_pull(self, repo: str, number: int) -> None:
        with self.connect() as c:
            c.execute("DELETE FROM hidden_pulls WHERE repo = ? AND number = ?", (repo, number))

    # ---- recaps ---------------------------------------------------------------------------
    def add_recap(self, meeting_id: str, title: str, who: str | None, source_url: str, text: str) -> bool:
        """False when the meeting has one already, also one that you copied or dismissed."""
        with self.connect() as c:
            return c.execute("INSERT OR IGNORE INTO recaps (meeting_id, title, who, source_url, text, created_at) "
                             "VALUES (?, ?, ?, ?, ?, ?)", (meeting_id, title, who, source_url, text, now_iso())).rowcount > 0

    def list_recaps(self) -> list[dict]:
        """The drafts that you did not copy or dismiss yet, newest first."""
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT meeting_id, title, who, source_url, text, created_at FROM recaps "
                                               "WHERE done_at IS NULL ORDER BY created_at DESC")]

    def set_recap_done(self, meeting_id: str, done: bool) -> bool:
        with self.connect() as c:
            return c.execute("UPDATE recaps SET done_at = ? WHERE meeting_id = ?",
                             (now_iso() if done else None, meeting_id)).rowcount > 0

    # ---- usage counts -----------------------------------------------------------------
    def count_usage(self, day: str, event: str) -> None:
        with self.connect() as c:
            c.execute("INSERT INTO usage_counts (day, event, count) VALUES (?, ?, 1) "
                      "ON CONFLICT(day, event) DO UPDATE SET count = count + 1", (day, event))

    def usage_counts(self, first: str) -> dict[str, int]:
        """The uses of each event from the day ``first``; an event with none is not in it. The rows of ``page_dev`` are
        uses of ``page_internal``."""
        with self.connect() as c:
            return {r["name"]: r["n"] for r in
                    c.execute("SELECT CASE event WHEN 'page_dev' THEN 'page_internal' ELSE event END AS name, "
                              "SUM(count) AS n FROM usage_counts WHERE day >= ? GROUP BY name", (first,))}

    # ---- hours ------------------------------------------------------------------------
    def work_hours(self, first: str, last: str) -> list[dict]:
        with self.connect() as c:
            return [dict(r) for r in c.execute(f"SELECT {', '.join(HOURS_FIELDS)} FROM work_hours WHERE day BETWEEN ? AND ? "
                                               "ORDER BY day, hours DESC", (first, last))]

    def set_work_day(self, day: str, rows: list[dict], estimated_at: str) -> None:
        """Replace the estimate of ``day``."""
        with self.connect() as c:
            c.execute("DELETE FROM work_hours WHERE day = ?", (day,))
            c.executemany(f"INSERT INTO work_hours ({', '.join(HOURS_FIELDS)}) VALUES ({', '.join('?' * len(HOURS_FIELDS))})",
                          [(day, *(r[f] for f in HOURS_FIELDS[1:])) for r in rows])
            c.execute("INSERT OR REPLACE INTO work_days (day, estimated_at) VALUES (?, ?)", (day, estimated_at))

    def work_days(self, first: str, last: str) -> dict[str, str]:
        """When each day from ``first`` to ``last`` was last estimated; a day never estimated is not in it."""
        with self.connect() as c:
            return {r["day"]: r["estimated_at"] for r in
                    c.execute("SELECT day, estimated_at FROM work_days WHERE day BETWEEN ? AND ?", (first, last))}

    def measured_identifiers(self) -> set[str]:
        with self.connect() as c:
            return {r["identifier"] for r in c.execute("SELECT DISTINCT identifier FROM work_hours WHERE kind = 'measured' AND identifier != ''")}

    def hours_answers(self, first: str, last: str) -> dict[str, dict[str, float]]:
        """day -> client -> the hours you gave."""
        out: dict[str, dict[str, float]] = {}
        with self.connect() as c:
            for r in c.execute("SELECT day, client, hours FROM hours_answers WHERE day BETWEEN ? AND ?", (first, last)):
                out.setdefault(r["day"], {})[r["client"]] = r["hours"]
        return out

    def set_hours_answers(self, day: str, hours: dict[str, float]) -> None:
        """Replace your answers for ``day``."""
        with self.connect() as c:
            c.execute("DELETE FROM hours_answers WHERE day = ?", (day,))
            c.executemany("INSERT INTO hours_answers (day, client, hours) VALUES (?, ?, ?)", [(day, k, v) for k, v in hours.items()])

    def list_decided(self, since_iso: str, limit: int = 300) -> list[dict]:
        """Approved and dropped candidates decided since ``since_iso``, latest decision first."""
        with self.connect() as c:
            rows = c.execute(
                f"SELECT {', '.join(CANDIDATE_FIELDS)} FROM candidates WHERE status IN ('approved', 'dropped') "
                "AND decided_at >= ? ORDER BY decided_at DESC, id DESC LIMIT ?", (since_iso, limit)).fetchall()
        return [_row(r) for r in rows]

    def decided_since(self, source: str, since_iso: str) -> list[dict]:
        """Approved and dropped candidates from one source, decided since ``since_iso``."""
        with self.connect() as c:
            rows = c.execute(
                f"SELECT {', '.join(CANDIDATE_FIELDS)} FROM candidates WHERE source = ? "
                "AND status IN ('approved', 'dropped') AND decided_at >= ?", (source, since_iso)).fetchall()
        return [_row(r) for r in rows]

    def missed(self) -> list[dict]:
        """The messages and meetings that a sweep had already read when you captured them by hand, newest first.
        Each counts once. A capture that you dropped was no task, so it is left out."""
        swept = ("FROM runs w JOIN source_status s ON s.run_id = w.id WHERE s.source = c.source AND s.ok = 1 "
                 "AND COALESCE(s.detail, '') != :card_limit AND w.status = 'ok' AND w.trigger IN ('schedule', 'manual') "
                 "AND w.finished_at <= r.started_at")
        with self.connect() as c:
            captured = c.execute(
                "SELECT c.run_id, c.source, c.source_id, c.signal, c.title, c.why, 'missed' AS status, "
                "COALESCE(c.client_label, c.new_client_label) AS client, r.started_at AS decided_at, "
                f"(SELECT MIN(w.since) {swept}) AS read_from, (SELECT MAX(w.started_at) {swept}) AS read_to "
                "FROM candidates c JOIN runs r ON r.id = c.run_id WHERE r.trigger = 'capture' "
                "AND (c.status != 'dropped' OR c.drop_reason = 'delegated') ORDER BY c.id DESC",
                {"card_limit": CARD_LIMIT_DETAIL}).fetchall()
            read_at: dict[tuple[str, str], str] = {}
            for r in c.execute(
                    "SELECT source, source_id, seen_at AS at FROM seen UNION ALL SELECT c.source, c.source_id, c.created_at "
                    "FROM candidates c JOIN runs r ON r.id = c.run_id WHERE r.trigger IN ('schedule', 'manual') ORDER BY at DESC"):
                read_at[r["source"], _item(r["source_id"])] = r["at"]
        found = {}
        for row in captured:
            item = _item(row["source_id"])
            if sent := sent_at(row["source"], item):
                read = row["read_to"] and (
                    datetime.fromisoformat(row["read_from"]) <= sent < datetime.fromisoformat(row["read_to"]))
            else:
                read = read_at.get((row["source"], item), row["decided_at"]) < row["decided_at"]
            if read:
                found[row["run_id"], row["source"], item] = dict(row)
        return list(found.values())

    def recent_decisions(self, limit: int = 15) -> dict:
        """The latest kept, dropped and missed candidates, shown to the sweep as examples."""
        with self.connect() as c:
            kept = c.execute(
                "SELECT title, source, signal FROM candidates WHERE status = 'approved' AND source != 'manual' "
                "AND kind != 'stale' ORDER BY decided_at DESC LIMIT ?", (limit,)).fetchall()
            dropped = c.execute(
                "SELECT title, source, signal, drop_reason, drop_note FROM candidates WHERE status = 'dropped' "
                "AND kind != 'stale' ORDER BY decided_at DESC LIMIT ?", (limit,)).fetchall()
        return {"approved": [dict(r) for r in kept], "dropped": [dict(r) for r in dropped],
                "missed": self.missed()[:MISSED_EXAMPLES]}

    def has_followup(self, target_issue: str, due_date: str) -> bool:
        """True when a follow-up card already exists (any status) for this issue and follow-up date."""
        with self.connect() as c:
            row = c.execute(
                "SELECT 1 FROM candidates WHERE kind = 'followup' AND target_issue = ? AND due_date = ? LIMIT 1",
                (target_issue, due_date),
            ).fetchone()
        return row is not None

    def followup_keys(self, target_issues: list[str]) -> set[tuple[str, str]]:
        """Existing (target_issue, due_date) pairs for follow-up cards, so sweeps skip already-proposed dates."""
        if not target_issues:
            return set()
        marks = ", ".join("?" * len(target_issues))
        with self.connect() as c:
            rows = c.execute(
                f"SELECT target_issue, due_date FROM candidates "
                f"WHERE kind = 'followup' AND target_issue IN ({marks}) AND due_date IS NOT NULL",
                target_issues,
            ).fetchall()
        return {(r["target_issue"], r["due_date"]) for r in rows}

    def watched_issues(self, open_identifiers: list[str], limit: int = 40) -> list[dict]:
        """Open Linear issues that TodoHub created, with the source they came from."""
        if not open_identifiers:
            return []
        marks = ", ".join("?" * len(open_identifiers))
        with self.connect() as c:
            rows = c.execute(
                f"SELECT linear_identifier, title, kind, source, source_id, source_url, who, possible_duplicate, "
                f"decided_at FROM candidates WHERE status = 'approved' AND kind IN ('task', 'waiting') "
                f"AND linear_identifier IN ({marks}) AND source != 'manual' ORDER BY decided_at DESC LIMIT ?",
                (*open_identifiers, limit)).fetchall()
        return [dict(r) for r in rows]

    def replied_threads(self, since_iso: str, sources: list[str], limit: int = 40) -> list[dict]:
        """Cards marked Replied since ``since_iso``, from ``sources``: the sweep reads those threads for a new ask."""
        if not sources:
            return []
        marks = ", ".join("?" * len(sources))
        with self.connect() as c:
            rows = c.execute(
                f"SELECT title, source, source_id, source_url, who, decided_at FROM candidates "
                f"WHERE status = 'approved' AND replied = 1 AND source IN ({marks}) "
                f"AND source_url IS NOT NULL AND decided_at >= ? ORDER BY decided_at DESC LIMIT ?",
                (*sources, since_iso, limit)).fetchall()
        return [dict(r) for r in rows]

    def delegated(self) -> dict[str, dict]:
        """The issues that you gave to a teammate from a card, by identifier: {delegate, decided_at}."""
        with self.connect() as c:
            rows = c.execute("SELECT linear_identifier, delegate, decided_at FROM candidates WHERE status = 'approved' "
                             "AND delegate IS NOT NULL AND linear_identifier IS NOT NULL").fetchall()
        return {r["linear_identifier"]: {"delegate": r["delegate"], "decided_at": r["decided_at"]} for r in rows}

    def categories_by_identifier(self) -> dict[str, str]:
        """Task type of each Linear issue with an approved card, so lists show the same icon. A merge gives an issue
        another card: the latest approval wins. Action cards (close, comment, stale, followup) never overwrite it."""
        with self.connect() as c:
            rows = c.execute(
                "SELECT linear_identifier, category FROM candidates "
                "WHERE status = 'approved' AND kind IN ('task', 'waiting') "
                "AND linear_identifier IS NOT NULL AND category IS NOT NULL "
                "ORDER BY decided_at").fetchall()
        return {r["linear_identifier"]: r["category"] for r in rows}

    def latest_stale_decisions(self) -> dict[str, str]:
        """Most recent decision timestamp per target_issue for decided stale-issue cards."""
        with self.connect() as c:
            rows = c.execute(
                "SELECT target_issue, MAX(decided_at) AS decided_at FROM candidates "
                "WHERE kind = 'stale' AND status IN ('approved', 'dropped') "
                "AND target_issue IS NOT NULL AND decided_at IS NOT NULL "
                "GROUP BY target_issue"
            ).fetchall()
        return {r["target_issue"]: r["decided_at"] for r in rows}

    def decisions_since(self, since_iso: str) -> list[dict]:
        """Approved and dropped cards, for Insights and the digest. A Delegated drop was a real task: it counts as kept."""
        with self.connect() as c:
            rows = c.execute(
                "SELECT source, signal, CASE WHEN drop_reason = 'delegated' THEN 'approved' ELSE status END AS status, "
                "drop_reason, decided_at, COALESCE(client_label, new_client_label) AS client FROM candidates "
                "WHERE status IN ('approved', 'dropped') AND source != 'manual' AND kind != 'stale' AND decided_at >= ?",
                (since_iso,)).fetchall()
        return [dict(r) for r in rows]
