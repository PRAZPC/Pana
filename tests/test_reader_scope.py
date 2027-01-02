from backend.assistant import applicable
from backend.events import Event
from backend.evidence import Source
from backend.reader import resolve
from backend.synthesis import validate


def test_sides():
    text = resolve("And the left side?", ["How was my right knee?"])
    assert "right" not in text
    assert not applicable(text, "Exam", "Tender right knee.")
    assert applicable(text, "Exam", "Normal left knee.")


def test_actor():
    assert not applicable("Do I have seizures?", "History", "Her aunt had seizures.")
    assert not applicable("What was my work?", "Family history", "Works at a hotel.")


def test_whole_dated_predicate():
    g = Event(
        (
            Source(
                "x",
                "document",
                "Log",
                "2026-09-14",
                "Uses a grey brace on the right wrist.",
                "Log",
                section="History",
            ),
        )
    )
    assert validate("In September, you used a grey brace on the right wrist.", g)
    for s in [
        "In September, you used a grey brace on the left wrist.",
        "In October, you used a grey brace on the right wrist.",
        "In September 2025, you used a grey brace on the right wrist.",
        "In September, you used a grey brace.",
        "In September, you never used a grey brace on the right wrist.",
    ]:
        assert not validate(s, g)
