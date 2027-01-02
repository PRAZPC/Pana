import pytest
from test_grounded import add
from test_relations import run, selector  # noqa: F401

from backend import grounding, relations


def test_specificity_and_ambiguity():
    groups = {"x": ["North scale"], "y": ["South scale"], "z": ["Friction"]}
    assert grounding.best_labels("Compare South scale", groups) == ["y"]
    assert set(grounding.best_labels("the scale", groups)) == {"x", "y"}
    assert set(grounding.best_labels("Friction and South scale", groups)) == {"z", "y"}


@pytest.mark.parametrize(
    ("value", "interval", "expected"),
    [
        (9, "below 10", "within"),
        (10, "< 10", "at the excluded boundary of"),
        (10, "≤10", "within"),
        (11, "above 10", "within"),
        (10, ">=11", "below"),
        (23, "9 - 21", "above"),
        (5, "8 - 2", None),
        (5, "", None),
        (15, "up to 3 or above 6", None),
    ],
)
def test_reference(value, interval, expected):
    assert relations.reference(value, interval) == expected


def test_cross_document_columns(tmp_path, selector):  # noqa: F811
    p = tmp_path / "x.db"
    add(
        p,
        "a",
        "Lab",
        "2026-01-13",
        "Results",
        ("Test", "Result", "Unit", "Reference"),
        ("West scale", "20", "kg", "below 15"),
        ("East scale", "52", "kg", "above 15"),
    )
    add(
        p,
        "b",
        "Visit",
        "2026-06-08",
        "Measurements",
        ("Measurement", "Today", "Previous"),
        ("West scale", "12 kg", "20 kg"),
        ("East scale", "34 kg", "52 kg"),
    )
    a, b = run(
        p,
        [
            "How did West scale change between January and June?",
            "Did either meet the stated limit?",
        ],
        selector,
    )
    assert "8 kg lower" in a.lead and {r.doc for r in a.sources} == {"a", "b"}
    assert b.partial and "above" in b.lead
    assert all("East" not in r.excerpt for r in b.sources)


def test_many_sources_and_changed_middle(tmp_path, selector):  # noqa: F811
    path = tmp_path / "multi.db"
    for m, x in enumerate([30, 44, 30], 1):
        add(
            path,
            str(m),
            "Lab",
            f"2026-0{m}-02",
            "Results",
            ("Test", "Result", "Unit", "Reference"),
            ("Index", str(x), "mg/L", "25 - 40"),
        )
    a, b, c = run(
        path,
        [
            "Compare Index for January, February and March.",
            "What was the overall percent change?",
            "Were those within the ranges?",
        ],
        selector,
    )
    assert "varied" in a.lead and "44" in a.lead
    assert "net change was 0%" in b.lead
    assert "1 of 3" in c.lead
    for answer in (a, b, c):
        assert len({s.doc for s in answer.sources}) == 3


def test_abstention_does_not_discard_active_series(tmp_path, selector, monkeypatch):  # noqa: F811
    from test_relations import lab

    path = tmp_path / "abstain.db"
    lab(path, 50, 50)
    monkeypatch.setattr(relations, "draft", lambda *args, **kwargs: "other")
    first, next_answer = run(
        path,
        ["Compare Zeta in January and June.", "What percentage change occurred?"],
        selector,
    )
    assert "0%" in next_answer.lead and next_answer.lead_sources == first.lead_sources


def test_section_cannot_supply_a_fabricated_or_unrelated_claim(monkeypatch):
    from test_library import record

    from backend import assistant, sections
    from backend.schema import Ask

    class Selector:
        model = object()

    first = record(
        "example", "The package was collected at the station.", section="Collection"
    )
    other = record(
        "other",
        "The envelope stayed at the depot.",
        day="2026-04-03",
        section="Collection",
    )
    rows = [first.first, other.first]

    def locate(q):
        return sections.locate(
            Ask(question=q), Selector(), [], rows, assistant.reply, assistant.applicable
        )

    monkeypatch.setattr(sections, "draft", lambda *a, **kw: other.text)
    assert locate("What happened at collection in March?") is None
    monkeypatch.setattr(sections, "draft", lambda *a, **kw: first.text)
    assert locate("What happened at collection in March?")["lead_sources"] == [
        first.first.id
    ]
    assert locate("What was the fare in March?") is None
    assert locate("Which medicine should I take in March?") is None
