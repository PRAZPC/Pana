"""Independent, fictional documents and history entries for the plain answer path."""

import pytest
from test_grounded import add, ask

from backend.db import connection
from backend.model import Choice, ModelError
from backend.schema import Edit, Note, UpdateNote
from backend.store import note


def leaflet(path):
    add(
        path,
        "guide",
        "General leaflet",
        "2025-05-03",
        "EQUIPMENT",
        "Choose earplugs instead of headphones.",
    )
    with connection(path, True) as db:
        db.execute("UPDATE documents SET kind='leaflet' WHERE id='guide'")


@pytest.mark.parametrize(
    "q",
    [
        "What does the handout suggest about earplugs versus headphones, and did I follow it?",
        "Did I follow the advice, and what did the leaflet say about earplugs and headphones?",
    ],
)
def test_personal_adherence(tmp_path, q):
    path = tmp_path / "guide.db"
    leaflet(path)
    add(
        path,
        "other",
        "Clinic",
        "2025-05-05",
        "PLAN",
        "She was advised to try headphones.",
    )
    initial = ask(path, q)
    assert (
        initial.outcome == "partial"
        and "earplugs instead of headphones" in initial.lead
    )
    assert "clinic" in initial.lead and [s.doc for s in initial.sources] == ["guide"]
    with connection(path, True) as db:
        uid = note(
            db, Note(category="Daily habits", text="I chose earplugs each morning.")
        )["id"]
    current = ask(path, q)
    assert "each morning" in current.lead and "My history" in current.lead
    assert current.sources[-1].revision == 1
    with connection(path, True) as db:
        note(
            db,
            UpdateNote(
                category="Daily habits", text="I never used earplugs.", revision=1
            ),
            uid,
        )
    edited = ask(path, q)
    assert (
        "never" in edited.lead
        and "morning" not in edited.lead
        and edited.sources[-1].revision == 2
    )
    with connection(path, True) as db:
        note(db, Edit(revision=2), uid, True)
    assert ask(path, q).lead == initial.lead


@pytest.mark.parametrize(
    "wording,expected,state",
    [
        (
            "Resume swimming once the dressing is removed.",
            "once the dressing is removed",
            "partial",
        ),
        ("Return to swimming on 2025-09-15.", "15 September 2025", "supported"),
        ("Do not return to swimming until reviewed.", "Do not return", "partial"),
    ],
)
def test_dates_and_conditions(tmp_path, wording, expected, state):
    path = tmp_path / "events.db"
    add(
        path,
        "ev",
        "Hospital discharge",
        "2025-08-03",
        "ADVICE",
        "Visit the lab on 2025-08-19.",
        wording,
    )
    r = ask(path, "Did the hospital give a date to go back to swimming?")
    assert r.outcome == state and expected in r.lead and "19 August" not in r.lead
    assert [s.excerpt for s in r.sources] == [wording]
    assert not ask(path, "When was I due to resume climbing?").sources
    assert ask(path, "Should I resume swimming now?").outcome == "decision"


def test_descriptive_column_scope(tmp_path):
    path = tmp_path / "visits.db"
    q = "Did the March and July hand checks show numbness?"
    add(path, "first", "Outpatient exam", "2025-03-04", ("Hand", "Sensation normal"))
    first = ask(path, q)
    assert first.outcome == "partial" and not first.lead.startswith("No.")
    add(
        path,
        "later",
        "Review",
        "2025-07-05",
        ("Area", "Current", "Previous"),
        ("Hand", "Reduced sensation", "Normal sensation"),
    )
    changed = ask(path, q)
    assert "reduced" in changed.lead.lower() and "normal" in changed.lead.lower()
    assert len(changed.sources) == 2 and not changed.lead.startswith("No.")
    add(path, "conflict", "Second review", "2025-07-05", ("Hand", "Sensation normal"))
    conflict = ask(path, q)
    assert "disagree" in conflict.lead and len(conflict.sources) == 3


@pytest.mark.parametrize("reply", ["stale", "invalid", "unavailable"])
def test_bad_selection_cannot_introduce_a_claim(tmp_path, reply):
    path = tmp_path / "v.db"
    add(
        path,
        "a",
        "Hearing appointment",
        "2025-01-05",
        "PROCEDURE",
        "A small pad was fitted over the left ear.",
    )

    class Selector:
        def select(self, q, items):
            if reply == "stale":
                return Choice(intent="find", ids=["unknown"], template="review")
            raise ModelError(reply)

    r = ask(path, "What method was used at my hearing appointment?", Selector())
    assert (
        not r.sources
        and r.outcome in ("clarify", "error")
        and "missing" not in r.lead.lower()
    )


@pytest.mark.parametrize("reverse", [True, False])
def test_two_independent_properties(tmp_path, reverse):
    path = tmp_path / "mix.db"
    add(
        path,
        "a",
        "Therapy",
        "2025-04-19",
        "FINDINGS",
        "Scarf colour: amber.",
        "Splint size: 14 cm.",
        "Shelf height: 90 cm.",
    )
    questions = ["What colour was my scarf", "what size was the splint"]
    if reverse:
        questions.reverse()
    both = ask(path, " and ".join(questions) + "?")
    assert "amber" in both.lead and "14 cm" in both.lead and len(both.sources) == 2
    partial = ask(path, "What colour was my scarf and what size was the cushion?")
    assert "amber" in partial.lead and "size" in partial.uncertainty
    assert len(partial.sources) == 1 and partial.outcome == "partial"


@pytest.mark.parametrize("volume", ["1.7 mL", "0.35 mL"])
def test_volume_does_not_match_a_mass_or_concentration(tmp_path, volume):
    path = tmp_path / "volume.db"
    add(
        path,
        "s",
        "Therapy",
        "2025-01-20",
        "MEASUREMENTS",
        "Gel strength: 3 mg.",
        "Gel concentration: 4 mg/mL.",
        "Gel volume: " + volume + ".",
    )
    r = ask(path, "What volume of gel was used?")
    assert volume in r.lead and "mg" not in r.lead


def test_single_explicit_negative_is_dated(tmp_path):
    path = tmp_path / "polarity.db"
    add(path, "a", "Visit", "2025-04-06", "EXAMINATION", "No bruising.")
    r = ask(path, "Did I have bruising?")
    assert r.lead.startswith("No.") and "6 April" in r.lead and len(r.sources) == 1
    assert not ask(path, "Did I have blisters?").lead.startswith("No.")
