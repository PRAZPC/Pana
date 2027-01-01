"""End-to-end checks on new data, including altered facts and missing support."""

import pytest
from test_grounded import add

from backend import assistant, synthesis
from backend.events import Event
from backend.evidence import Source
from backend.reader import resolve
from backend.schema import Answer, Ask


def query(path, question, history=(), hints=()):
    result = assistant.respond(
        Ask(question=question, history=list(history), prior_sources=list(hints)),
        None,
        path,
    )
    a = Answer.model_validate(result)
    assert all(set(p.links) <= {s.id for s in a.sources} for p in a.parts)
    return a


@pytest.fixture
def path(tmp_path, monkeypatch):
    monkeypatch.setattr(synthesis, "draft", lambda *_: "")
    return tmp_path / "conversation.db"


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ("three to five", "one", "2 to 4 fewer mugs"),
        ("four", "nine", "5 more mugs"),
        ("two", "two", "stayed the same"),
        ("two to five", "four", "overlap"),
        ("eight", "7", "1 fewer mug "),
    ],
)
def test_range_direction_and_changed_dates(path, before, after, expected):
    add(path, "a", "Visit note", "2026-01-08", f"Drinks {before} mugs of cocoa daily.")
    add(path, "b", "Visit note", "2026-06-10", f"Drinks {after} mugs of cocoa per day.")
    add(path, "c", "Visit note", "2026-07-08", "Drinks seven mugs of cider daily.")
    first = "How much cocoa was I drinking in January?"
    second = "And in June?"
    left = query(path, first)
    right = query(path, second, [first])
    assert [s.doc for s in left.sources] == ["a"]
    assert [s.doc for s in right.sources] == ["b"]
    answer = query(
        path,
        "How many fewer mugs per day?",
        [first, second],
        [left.lead_sources, right.lead_sources],
    )
    assert expected in answer.lead
    assert {s.doc for s in answer.sources} == {"a", "b"}
    assert set(answer.parts[0].links) == set(answer.lead_sources)


def test_different_frequency_and_subject(path):
    add(path, "a", "Log", "2026-01-08", "Drinks 5 bottles of soda daily.")
    add(path, "b", "Log", "2026-06-10", "Drinks 3 bottles of soda weekly.")
    add(path, "c", "Log", "2026-07-12", "Mother drinks 3 bottles of soda daily.")
    add(path, "d", "Log", "2026-08-08", "Drink 2 bottles of soda daily.")
    answer = query(path, "How did my soda intake change between January and June?")
    assert answer.partial and "2 fewer" not in answer.lead
    assert not query(path, "How much soda was I drinking in July?").sources
    assert not query(path, "How much soda was I drinking in August?").sources


def test_direction_and_qualifier(path):
    add(
        path,
        "a",
        "Log",
        "2026-04-25",
        "Cycles about 25 minutes most mornings and now drinks coffee without milk.",
    )
    a = query(path, "Did I stop drinking coffee in April?")
    assert a.lead.startswith("No.") and "coffee without milk" in a.lead
    assert "Cycles" not in a.lead
    b = query(path, "How many minutes did I cycle in April?")
    assert "about 25 minutes most mornings" in b.lead
    assert "coffee" not in b.lead


def test_family_scope_and_no_unrelated_record(path):
    add(
        path,
        "a",
        "Log",
        "2026-04-25",
        "Mother had asthma.",
        "Father had hay fever.",
        "The health worker examined both feet.",
    )
    a = query(path, "What health problems did my parents have?")
    assert "mother had asthma" in a.lead and "father had hay fever" in a.lead
    b = query(path, "Which parent had hay fever?")
    assert len(b.sources) == 1 and "father" in b.lead and "mother" not in b.lead
    c = query(path, "What did my sister have?")
    assert c.outcome == "unknown" and not c.sources
    d = query(path, "Did my mother have hay fever?")
    assert d.outcome == "unknown" and not d.sources


def test_active_sources_not_fabricated_context(path):
    add(path, "a", "Log", "2026-03-15", "Drinks three cans of lemonade every day.")
    first = "How many cans of lemonade did I drink in March?"
    a = query(path, first)
    trace = query(path, "Where did you find that?", [first], [a.lead_sources])
    assert trace.lead_sources and trace.lead_sources == a.lead_sources
    stale = query(path, "Show your sources.", [first], [["made-up"]])
    assert stale.outcome == "clarify" and not stale.sources
    new = query(path, "How much juice did I drink then?", [first], [a.lead_sources])
    assert not new.sources and "lemonade" not in new.lead


def test_new_topic_drops_previous_visit():
    q = "What colour was my scarf?"
    assert resolve(q, ["Was I drinking lemonade in June?"]) == q


def test_date_actor_and_polarity_protected():
    claim = Event(
        (
            Source(
                "f",
                "document",
                "Visit note",
                "2026-02-12",
                "Does not smoke.",
                "Log",
                section="Social history",
            ),
        )
    )
    assert synthesis.validate("You didn’t smoke.", claim)
    assert synthesis.validate("On 12 February 2026, you did not smoke.", claim)
    for sentence in [
        "Your father did not smoke.",
        "You smoked.",
        "You never smoked.",
        "On 11 February 2026, you did not smoke.",
        "You did not smoke because of a cough.",
    ]:
        assert not synthesis.validate(sentence, claim)


def test_personal_paraphrase_accepted_through_generation(monkeypatch):
    from backend.reader import Hit

    claim = Event(
        (
            Source(
                "f",
                "document",
                "Visit note",
                "2026-02-12",
                "Uses a blue umbrella.",
                "Log",
                section="History",
            ),
        )
    )
    monkeypatch.setattr(synthesis, "draft", lambda *_: "You used a blue umbrella.")
    q = "What umbrella did I use?"
    assert synthesis.generate(None, q, q, [Hit(claim, 1, frozenset())], [claim]) == [
        ("You used a blue umbrella.", claim)
    ]
    monkeypatch.setattr(synthesis, "draft", lambda *_: "You used a red umbrella.")
    assert synthesis.generate(None, q, q, [Hit(claim, 1, frozenset())], [claim]) == []


def test_unknown_year_or_changed_object(path):
    add(
        path,
        "a",
        "Visit note",
        "2026-04-25",
        "Drinks two glasses of apple juice daily.",
    )
    for q in (
        "How much apple juice did I drink in April 2024?",
        "Did I drink cranberry juice in April?",
    ):
        answer = query(path, q)
        assert answer.outcome == "unknown" and not answer.sources


def test_missing_detail_is_not_a_zero(path):
    add(path, "a", "Visit note", "2026-02-02", "Drinks two mugs of cocoa daily.")
    add(path, "b", "Visit note", "2026-07-12", "Drinks cocoa without milk.")
    q = "How much cocoa did I drink in February?"
    answer = query(path, "And in July?", [q])
    assert answer.partial and "without milk" in answer.lead
    assert "amount" in answer.uncertainty and "two" not in answer.lead
    assert [s.doc for s in answer.sources] == ["b"]


def test_history_does_not_convert_other_people_or_plans():
    for section, text, draft in [
        ("Family history", "Uses a cane.", "You used a cane."),
        ("History", "Mother uses a cane.", "You used a cane."),
        ("Instructions", "Walks if supervised.", "You walked."),
        ("History", "Has no rash today.", "You had no rash."),
        ("History", "Has a cough.", "You had a cough because of an allergy."),
    ]:
        event = Event(
            (
                Source(
                    "f",
                    "document",
                    "Visit note",
                    "2026-02-12",
                    text,
                    "Log",
                    section=section,
                ),
            )
        )
        assert not synthesis.validate(draft, event)


def test_advice_does_not_prove_action(path):
    add(path, "a", "Visit note", "2026-02-02", "Drink two mugs of cocoa daily.")
    answer = query(path, "How many mugs of cocoa did I drink in July?")
    assert not answer.sources and "2 mugs" not in answer.lead


def test_duration_across_different_routines(path):
    add(path, "a", "Log", "2025-02-02", "Swims about 38 minutes most evenings.")
    add(path, "b", "Log", "2025-08-09", "Swims 21 minutes most days.")
    q = "Was I swimming longer in August than in February?"
    a = query(path, q)
    assert "about 17 minutes shorter" in a.lead
    b = query(path, "How much shorter was that?", [q], [a.lead_sources])
    assert "17 minutes shorter" in b.lead and len(b.sources) == 2
    assert query(
        path, "Was I swimming more in total in August than in February?"
    ).partial


@pytest.mark.parametrize(
    "second,expected",
    [
        ("Brother has asthma.", "Yes."),
        ("Brother had eczema.", "No."),
        ("Brother may have asthma.", None),
        ("Brother had no symptoms.", None),
    ],
)
def test_relative_comparison(path, second, expected):
    add(path, "a", "Log", "2025-02-02", "Sister had asthma.", second)
    a = query(path, "Did my sister and brother share the same medical condition?")
    assert len(a.sources) == 2
    if expected:
        assert a.lead.startswith(expected)
    else:
        assert a.partial


def test_order_and_relative_follow_up(path):
    add(path, "a", "Log", "2025-01-02", "Runs 15 minutes most mornings.")
    add(path, "b", "Log", "2025-09-02", "Runs 25 minutes most evenings.")
    add(path, "c", "Log", "2025-01-03", "Mother had eczema.", "Father had asthma.")
    for left, right, expected in [
        ("January", "September", "No."),
        ("September", "January", "Yes."),
    ]:
        result = query(path, f"Was I running more in {left} than in {right}?")
        assert result.lead.startswith(expected)
    first = "What did my parents have?"
    a = query(path, first)
    b = query(path, "Did they have the same condition?", [first], [a.lead_sources])
    assert b.lead.startswith("No.") and len(b.sources) == 2
