from datetime import datetime

from todohub import stats, summary, tools
from todohub.config import load_settings
from todohub.db import DB

AGENDAS = {"2026-12-29": [{"start": "10:00", "end": "10:30", "title": "Weekly", "link": "https://calendar.google.com/e2"}]}


def at(day, hhmm="12:00"):
    return datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=stats.local_tz())


def card(source_id, day, **more):
    return {"source": "calendar", "signal": "meeting_prep", "source_id": source_id, "due_date": day, "title": source_id,
            "source_url": f"https://calendar.google.com/{source_id}", "created_at": at(day).isoformat(), "prep_brief": {}, **more}


def grain(day):
    return card("g1", day, source="grain", signal="action_item", source_url="https://grain.com/g1", due_date=None)


def test_next_and_last_meeting_come_from_the_prep_cards():
    cards = [card("e1", "2026-12-18"), card("e2", "2026-12-29")]
    dates = summary.client_dates(cards, AGENDAS, at("2026-12-25"))
    assert dates["next_meeting"] == {"day": "2026-12-29", "start": "10:00", "end": "10:30", "url": "https://calendar.google.com/e2"}
    assert dates["last_meeting"]["day"] == "2026-12-18" and dates["last_meeting"]["start"] is None
    # On the day itself, the meeting is the next one until it ends.
    assert summary.client_dates(cards, AGENDAS, at("2026-12-29", "10:15"))["next_meeting"]["day"] == "2026-12-29"
    over = summary.client_dates(cards, AGENDAS, at("2026-12-29", "10:30"))
    assert over["next_meeting"] is None and over["last_meeting"]["day"] == "2026-12-29"


def test_grain_gives_the_notes_and_no_day_of_a_meeting():
    dates = summary.client_dates([card("e1", "2026-12-18"), grain("2026-12-21")], {}, at("2026-12-25"))
    assert dates["last_meeting"]["day"] == "2026-12-18"
    assert dates["notes"] == {"day": "2026-12-21", "url": "https://grain.com/g1"}
    assert summary.client_dates([grain("2026-12-21")], {}, at("2026-12-25"))["last_meeting"] is None


def test_a_client_with_no_cards_has_no_dates():
    assert summary.client_dates([], AGENDAS, at("2026-12-25")) == {"next_meeting": None, "last_meeting": None, "notes": None, "deal": None, "renewal": None}


def test_deal_and_renewal():
    deals = [card(f"deal:{n}", day, source="hubspot", signal="deadline") for n, day in ((1, "2026-12-01"), (2, "2027-01-20"), (3, "2027-01-10"))]
    briefs = [card("e1", "2026-12-18", prep_brief={"Renewal": "Feb 1."}), card("e2", "2026-12-21", prep_brief={"You owe": "x"})]
    dates = summary.client_dates(deals + briefs, {}, at("2026-12-25"))
    assert dates["deal"] == {"day": "2027-01-10", "title": "deal:3", "url": "https://calendar.google.com/deal:3"}
    assert dates["renewal"] == "Feb 1."


def test_client_cards_are_only_those_of_the_client_that_have_a_date():
    db = DB(load_settings().db_path)
    db.set_meta("client_labels", ["Globex", "Hooli"])

    def add(source, sid, signal, client):
        return tools.add_candidate(db, None, source=source, source_id=sid, title=f"Task {sid}", signal=signal, why="w", excerpt="e",
                                   source_url="https://example.com/x", client_label=client)["id"]
    kept = [add("calendar", "e1", "meeting_prep", "Globex"), add("grain", "g1", "action_item", "Globex"),
            add("hubspot", "deal:1", "deadline", "Globex")]
    add("calendar", "e2", "meeting_prep", "Hooli"), add("slack", "C1:1", "ask", "Globex"), add("hubspot", "ticket:1", "ask", "Globex")
    db.decide(kept[0], "dropped", drop_reason="noise")           # you still have the meeting
    assert [c["id"] for c in db.client_cards("Globex")] == kept
