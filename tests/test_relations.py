import pytest
from test_grounded import add

from backend import assistant, relations
from backend.schema import Answer, Ask


def lab(path, first=40, last=50, unit="mg/L"):
    for ident, stamp, name, value, u, interval in [
        ("a", "2026-01-12", "Zeta (panel)", first, "mg/L", "10 - 40"),
        ("b", "2026-06-05", "Zeta", last, unit, "20 - 45"),
    ]:
        add(
            path,
            ident,
            "Laboratory report",
            stamp,
            "Panel",
            ("Test", "Result", "Unit", "Reference"),
            (name, str(value), u, interval),
        )


def run(path, questions, selector):
    history = []
    hints = []
    for q in questions:
        data = Ask(
            question=q,
            history=history,
            prior_sources=hints,
            whole_library=True,
            assistant=True,
        )
        result = Answer.model_validate(assistant.respond(data, selector, path))
        history.append(q)
        hints.append(result.lead_sources)
        yield result


@pytest.fixture
def selector(monkeypatch):
    class Selector:
        completion = True

    def unavailable(*args, **kwargs):
        raise relations.ModelError("timeout")

    monkeypatch.setattr(relations, "draft", unavailable)
    return Selector()


def test_chained_operations(tmp_path, selector):
    path = tmp_path / "lab.db"
    lab(path)
    a, b, c = run(
        path,
        [
            "Which Zeta value was higher in January or June?",
            "What percentage did it fall by?",
            "Did either exceed the printed limits?",
        ],
        selector,
    )
    assert "higher on 5 June" in a.lead
    assert "increased by 25.00%" in b.lead
    assert "within" in c.lead and "above" in c.lead
    for v in (a, b, c):
        assert {s.doc for s in v.sources} == {"a", "b"}


@pytest.mark.parametrize(
    "first,unit,reason", [(0, "mg/L", "zero"), (10, "g/L", "units differ")]
)
def test_incompatible(tmp_path, selector, first, unit, reason):
    path = tmp_path / "lab.db"
    lab(path, first, 33, unit)
    (a,) = run(
        path, ["What percentage change in Zeta between January and June?"], selector
    )
    assert reason in a.uncertainty and a.partial


def family(path):
    add(
        path,
        "f",
        "Visit note",
        "2026-01-01",
        "Family history",
        "Sister had eczema.",
        "Brother had asthma.",
    )
    add(path, "p", "Visit note", "2026-03-01", "Assessment", "Eczema.")


def test_partial_intersection(tmp_path, selector):
    path = tmp_path / "family.db"
    family(path)
    a, b, c = run(
        path,
        [
            "What did my sister and brother have?",
            "Which of those did I have too?",
            "Does that show a genetic cause?",
        ],
        selector,
    )
    assert b.partial and "eczema" in b.lead and {s.doc for s in b.sources} == {"f", "p"}
    assert "doesn’t prove" in c.lead


def test_topic_switch_and_stale_sources(tmp_path, selector, monkeypatch):
    path = tmp_path / "record.db"
    lab(path)
    with assistant.connection(path) as db:
        rows = list(assistant.page_sources(db))
    q = "Which Zeta value was higher in January or June?"
    pair = relations.series(rows, set(), q)
    assert pair
    assert not relations.series(rows, {"stale"}, "How much did it rise?")
    assert not relations.series(rows, {s.id for s in pair}, "What about it in March?")
    monkeypatch.setattr(relations, "draft", lambda *a, **kw: "other")
    assert not relations.numeric(
        Ask(question="Was my weight outside the range?"),
        selector,
        rows,
        pair,
        assistant.reply,
    )


def test_cannot_join_qualifiers(tmp_path):
    path = tmp_path / "record.db"
    for i, name in enumerate(("Marker (left)", "Marker"), 1):
        add(
            path,
            str(i),
            "Laboratory report",
            f"2026-0{i}-02",
            "Left",
            ("Test", "Result", "Unit", "Reference"),
            (name, "5", "mg/L", "1 - 8"),
        )
    with assistant.connection(path) as db:
        rows = list(assistant.page_sources(db))
    assert not relations.series(rows, set(), "Compare Marker in January and February")


def test_comparison_direction_and_limits(tmp_path, selector):
    path = tmp_path / "lab.db"
    lab(path, 40, 15)
    a, b = run(
        path,
        [
            "Which Zeta reading was lower in January or June?",
            "Did either exceed its reference range?",
        ],
        selector,
    )
    assert "25 mg/L lower on 5 June" in a.lead
    assert "Neither result was above" in b.lead and "below" in b.lead
