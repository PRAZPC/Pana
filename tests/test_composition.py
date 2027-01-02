"""Changed activities and fictional histories for evidence-bound composition."""

from dataclasses import replace

import pytest
from test_dialogue import event

from backend import context_plan, dialogue, discourse, reading
from backend.answers import requires_decision
from backend.assistant import applicable, reply
from backend.conversation import linked_difference
from backend.events import Event
from backend.schema import Ask
from backend.sufficiency import interpret


def test_explicit_endpoint_for_a_pair_cannot_start_a_different_series():
    a = event("Swims for 17 minutes daily.", section="History", date="2025-02-04")
    b = event("Swims for 28 minutes daily.", section="History", date="2025-07-11")
    a, b = (Event((replace(g.first, end=len(g.text)),)) for g in (a, b))
    for q in [
        "How many minutes longer was I swimming in July?",
        "How large is this difference in minutes?",
    ]:
        assert "11 minutes" in linked_difference(q, [[a, b]], reply)["lead"]
    for q in [
        "How many minutes longer was I swimming in March?",
        "How many minutes longer was I swimming in February?",
        "How many minutes longer was I running in July?",
        "How large is this difference in minutes for cycling?",
    ]:
        assert not linked_difference(q, [[a, b]], reply)


@pytest.mark.parametrize(
    "q,decision",
    [
        ("Can you describe my fluid intake last winter?", False),
        ("Can we review my water intake?", False),
        ("Can you show my intake and tell me whether I should stop medication?", True),
        ("Can I retake a dose?", True),
        ("Do my findings warrant reducing the tablets?", True),
        ("Would this justify changing therapy?", True),
        ("When was the change in treatment recorded?", False),
    ],
)
def test_reporting_language_and_indirect_decisions(q, decision):
    assert bool(requires_decision(interpret(q))) is decision


@pytest.mark.parametrize("subject", ["I", "we"])
@pytest.mark.parametrize("action", ["reduce", "halve", "continue", "restart"])
def test_embedded_decision_is_not_a_request_to_repeat_history(subject, action):
    q = f"Are you saying {subject} should {action} the medication?"
    assert requires_decision(interpret(q))


def test_onset_in_a_named_encounter_is_not_the_first_visit():
    other = event("Dizziness in the morning.")
    current = event(
        "Dizziness on the second day.", section="Hospital stay", date="2026-03-20"
    )
    current = Event((replace(current.first, title="Discharge record", doc="new"),))
    selector = type("Selector", (), {"completion": True})()
    items = context_plan.plan(
        Ask(question="During the hospital stay, when did dizziness first appear?"),
        selector,
        [current, other],
        [[current]],
        [other],
        applicable,
    )
    assert items == [current]
    data = Ask(question="While in hospital, how did my dizziness change?")
    items = context_plan.plan(
        data, selector, [current, other], [[current]], [other], applicable
    )
    assert items == [current]


def test_writer_keeps_list_items_separate_from_duration():
    source = event("Five hours of discomfort with activity, nausea and fatigue.")
    rule, definitions = discourse.vocabulary(source, 1, compact=True)
    first, second, third = definitions.splitlines()
    assert '"and"' not in first and "nausea" not in first
    assert "nausea" in second and "fatigue" in third
    assert "hours" not in second + third
    assert '", "' in rule and '" and "' in rule
    assert dialogue.grounded(
        "You had five hours of discomfort with activity, nausea and fatigue.", source
    )
    assert not dialogue.grounded("You had five hours of nausea and fatigue.", source)


def test_negative_list_cannot_move_the_initial_negative_to_another_item():
    source = event("No cramps, nausea or vomiting.")
    rule, terms = discourse.vocabulary(source, 2, compact=True)
    assert "no" not in terms.lower() and "no " in discourse.sentence_rule(source, True)
    assert '", "' in rule
    assert not dialogue.grounded("You had cramps, nausea or vomiting.", source)


def test_verbal_nouns_do_not_override_a_copula_or_start_an_action():
    noun = event("Tingling of two fingers.")
    assert "were" not in discourse.sentence_rule(noun, True)
    assert not dialogue.grounded("You were tingling of two fingers.", noun)
    assert dialogue.grounded("You had tingling of two fingers.", noun)
    change = event("Tingling is milder in the morning.")
    assert "Your tingling was " in discourse.sentence_rule(change, True)
    assert dialogue.grounded("Your tingling was milder in the morning.", change)
    assert not dialogue.grounded("Your tingling was milder at night.", change)


def test_time_connectors_cannot_be_reordered_by_the_writer():
    source = event("Fatigue during lunch since the afternoon after travel.")
    rule, terms = discourse.vocabulary(source, 3, compact=True)
    head, time, anchor = terms.splitlines()
    assert "travel" not in head + time and "travel" in anchor
    assert rule.index("since") < rule.index("after")
    assert not dialogue.grounded(
        "You had fatigue during lunch since the afternoon before travel.", source
    )


@pytest.mark.parametrize(
    "question",
    [
        "What was my routine in March and what did I eat?",
        "What was my routine and what did I eat in March?",
    ],
)
def test_one_month_scopes_both_clauses_even_if_one_fails(monkeypatch, question):
    a = event("Rides the bus.", date="2026-03-02")
    b = event("Eats cereal.", date="2026-08-09")
    seen = []
    monkeypatch.setattr(reading, "rank_options", lambda s, q, p, allowed: allowed)

    def choose(s, q, options, prev):
        seen.append(options)
        return next((g for g in options if ("eat" in q) == (g == b)), None)

    monkeypatch.setattr(reading, "read_one", choose)
    result = reading.read_clauses(Ask(question=question), None, [b, a], [b, a], [])
    assert result.items == [a] and result.gap
    assert seen == [[a], [a]]
    result = reading.read_clauses(
        Ask(question="What was my routine in March and what did I eat in August?"),
        None,
        [a, b],
        [a, b],
        [],
    )
    assert result.items == [a, b] and not result.gap


@pytest.mark.parametrize("drink", ["milk", "juice"])
def test_shared_subject_is_optional_and_both_predicates_are_checked(monkeypatch, drink):
    source = event(
        f"Cycles for 25 minutes and takes {drink} with breakfast.", section="History"
    )
    facts = dialogue.observations(source)
    assert len(facts) == 2
    assert "took" in discourse.sentence_rule(facts[1], False)
    advice = event("Avoid climbing.", section="Advice")
    assert not discourse.shared_subject(facts[0], advice)
    text = f"You cycled for 25 minutes and took {drink} with breakfast."

    def write(selector, messages, grammar):
        assert "shared2" in grammar and "next2" in grammar
        assert text not in grammar and text not in str(messages)
        return "[1,2] " + text

    monkeypatch.setattr(discourse, "complete", write)
    response = dialogue.compose_answer(
        Ask(question="Summarise my habits."), None, [source], reply
    )
    assert response["parts"][0]["text"] == text
    assert response["parts"][0]["origin"] == "qwen"
    for changed in [
        text.replace("25", "52"),
        text.replace("breakfast", "dinner"),
        text.replace("took", "avoided"),
    ]:
        assert not discourse.unpack("[1,2] " + changed, facts, dialogue.grounded)[0]


def test_later_observation_cannot_inherit_an_earlier_duration():
    e = event("Two days of discomfort, with fatigue starting last night.")
    short = dialogue.duration_claims(e, "When did my fatigue start?")
    assert len(short) == 1 and "Two days" not in short[0].text
    assert short[0].rows == e.rows
    assert not dialogue.grounded("You had two days of fatigue.", short[0])
    assert len(dialogue.duration_claims(e, "Describe both problems.")) == 2
    anchored = event(
        "Four days of irritation, with headaches since the afternoon before the appointment."
    )
    assert len(dialogue.duration_claims(anchored, "What led to my appointment?")) == 2


def test_broad_reader_does_not_cross_document_boundaries(monkeypatch):
    selector = type("Selector", (), {"completion": True})()
    a, b = event("Difficulty reading."), event("Mild dizziness.")
    unrelated = Event((replace(b.first, doc="another"),))
    monkeypatch.setattr(reading, "ask", lambda *_: "overview")
    assert reading.presentation_scope(selector, "What did I experience?", [a, b])
    assert not reading.presentation_scope(
        selector, "What did I experience?", [a, unrelated]
    )
    monkeypatch.setattr(reading, "ask", lambda *_: "detail")
    assert not reading.presentation_scope(selector, "How long was I dizzy?", [a, b])


def test_selection_and_verification_keep_document_identity_and_time(monkeypatch):
    row = event("Swims on weekends.", section="History", date="2024-08-09")
    calls = []

    def inspect(selector, task, data, choices):
        calls.append(data)
        return "A" if "choices" in data else "Yes"

    monkeypatch.setattr(reading, "ask", inspect)
    assert reading.read_one(None, "What activity was recorded in August?", [row]) == row
    first = calls[0]["choices"]["A"]
    assert first["date"] == "2024-08-09"
    assert first["document"] == row.first.title
    assert first["passage"] == row.text
    assert first.items() <= calls[1].items()


@pytest.mark.parametrize(
    "selection,check,size,gap",
    [
        ("AB", "both", 2, False),
        ("AA", "both", 1, False),
        ("A0", "both", 1, True),
        ("AB", "part", 2, True),
        ("AA", "neither", 0, False),
        ("AZ", "both", 0, False),
    ],
)
def test_paired_reader_never_invents_a_missing_side(
    monkeypatch, selection, check, size, gap
):
    a, b = event("Swims most afternoons."), event("Eats cereal for breakfast.")
    answers = iter([selection, check])
    monkeypatch.setattr(reading, "ask", lambda *_: next(answers))
    result = reading.paired_subjects(None, "What about exercise and breakfast?", [a, b])
    if gap:
        assert result.gap
        result = result.items
    assert len(result or []) == size
    assert set(result or []) <= {a, b}
