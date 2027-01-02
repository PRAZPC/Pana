"""New and conflicting fictional histories, independent of the PDF collection."""

from dataclasses import replace

import pytest
from test_dialogue import event

from backend import context_plan, dialogue, discourse, episodes, reading, thread
from backend.answers import requires_decision
from backend.assistant import applicable, reply
from backend.conversation import linked_difference, requested_units
from backend.events import Event
from backend.reader import months
from backend.schema import Ask
from backend.sufficiency import interpret


def recorded(text, doc="a", date="2026-01-05", section="History"):
    source = event(text, section=section, date=date).first
    return Event((replace(source, doc=doc, id=doc + text, end=len(text)),))


def test_return_descriptor_wins_over_incidental_word_in_the_question():
    a = recorded("Has difficulty reading in the library.")
    b = recorded("Exercises in the garden.")
    c = recorded("Noticed a headache in the garden.", doc="b")
    turns = [[a, b], [a], [c]]
    data = Ask(
        question="Returning to the library, was a headache mentioned there?",
        history=["Describe my routine.", "What about reading?", "Any headaches?"],
        prior_sources=[[g.first.id for g in turn] for turn in turns],
    )
    focused, ambiguous = thread.focus(data, [a, b, c], None)
    assert not ambiguous and focused.history == data.history[:2]
    # A repeated word in two distinct episodes is not a unique referent.
    assert (
        thread.named_return(
            "Back to the garden, what else?", thread.topics(turns), turns
        )
        is None
    )


def test_negative_scope_keeps_anatomical_modifiers():
    no_pain = recorded("No pain.")
    assert reading.covers_scope(
        "Back to pain, was it present at my most recent visit?", no_pain
    )
    assert not reading.covers_scope("Did I have back pain?", no_pain)
    assert not reading.covers_scope("Back to shoulder pain, was it present?", no_pain)


@pytest.mark.parametrize("duration,delta", [(28, 15), (7, 6), (41, 28)])
def test_elliptical_difference_uses_only_two_active_compatible_values(duration, delta):
    a = recorded("Cycles for 13 minutes daily.")
    b = recorded(f"Cycles for {duration} minutes daily.", "b", "2026-06-08")
    other = recorded("Cycles for 18 minutes daily.", "x", "2026-03-05")
    q = "What is the difference in minutes?"
    result = linked_difference(q, [[other], [b, a]], reply)
    assert result["outcome"] == "comparison"
    assert f"{delta} minutes" in result["lead"]
    assert {s["doc"] for s in result["sources"]} == {"a", "b"}
    assert not linked_difference(q, [[a, b, other]], reply)
    assert not linked_difference(q, [[a, b], []], reply)
    assert not linked_difference("How much longer was I swimming?", [[a, b]], reply)
    assert not linked_difference("How many hours apart?", [[a, b]], reply)
    assert not linked_difference(
        q, [[a, recorded("Cycles for 2 hours daily.", "c", "2026-03-01")]], reply
    )


def test_inherited_comparison_preserves_both_dates_and_discloses_partial_coverage():
    old = recorded("Occasional ringing.")
    new = recorded("No ringing.", "b", "2026-06-08")
    extra = recorded("Mild soreness.", "b", "2026-06-08")
    distractor = recorded("Persistent soreness.", "c", "2026-06-21")
    ask = Ask(question="Compare that with January for ringing and soreness.")
    result = context_plan.compare_visits(
        ask,
        None,
        [old, new, extra, distractor],
        [[new, extra]],
        months(ask.question),
        applicable,
    )
    assert isinstance(result, reading.Reading) and result.gap
    assert set(result.items) == {old, new, extra}
    earlier_extra = recorded("No soreness.")
    complete = context_plan.compare_visits(
        ask, None, [old, new, extra, earlier_extra], [[new, extra]], [1], applicable
    )
    assert set(complete) == {old, earlier_extra, new, extra}
    assert not context_plan.compare_visits(
        ask, None, [old, new], [[old, new]], [1], applicable
    )


def test_distinct_claim_vocabularies_do_not_establish_truth():
    fact = recorded("Reported occasional stiffness, including twice a week.")
    rule, definitions = discourse.vocabulary(fact, 1, compact=True)
    left, right = definitions.splitlines()
    assert "including" in rule
    assert "twice" not in left and "stiffness" not in right
    assert not dialogue.grounded(
        "You reported occasional stiffness, including twice a day.", fact
    )


@pytest.mark.parametrize(
    "question, decision",
    [
        ("Can you take us through what was noted before the examination?", False),
        ("Could you guide me through my earlier reports?", False),
        ("I need to prepare for a visit. Could you give me an overview?", False),
        ("Would you give me a brief explanation of the older notes?", False),
        ("Would you give me a different medication?", True),
        ("Give me a simple summary. Should I stop taking my medicine?", True),
        (
            "Can you take me through the records and tell me if I should stop therapy?",
            True,
        ),
        ("Should I take a higher dose?", True),
        ("Can you walk me through how to double my medication?", True),
    ],
)
def test_explanation_request_does_not_hide_a_treatment_choice(question, decision):
    assert bool(requires_decision(interpret(question))) is decision


def test_different_observations_about_one_subject_at_one_encounter():
    a = recorded("Irritation after cycling.")
    b = recorded("Irritation improved overnight.")
    c = recorded("Occasional tingling.", "b")
    turns = [[a], [b], [c]]
    groups = thread.topics(turns)
    assert thread.named_return(
        "Back to irritation, when was it worse?", groups, turns
    ) == [0, 1]


def test_unique_observation_is_only_half_a_comparison():
    a = recorded("Frequent cramping.")
    b = recorded("Rare sneezing.", "b", "2026-04-20")
    q = Ask(question="Compare cramping between January and April.")
    result = context_plan.compare_visits(q, None, [a, b], [], [1, 4], applicable)
    assert result.items == [a] and result.gap


def test_duration_ignores_counts_but_never_combines_different_activities():
    a = recorded("Runs for 11 minutes daily.")
    b = recorded("Runs for 20 minutes daily.", "b", "2026-05-25")
    beverage = recorded("Drinks two cups of cocoa daily.")
    ask = "What is the difference between these durations?"
    result = linked_difference(ask, [[a, beverage, b]], reply)
    assert "9 minutes" in result["lead"]
    assert beverage.first.id not in result["lead_sources"]
    other = recorded("Swims for 21 minutes daily.", "c", "2026-03-13")
    assert not linked_difference(ask, [[other, beverage, b]], reply)
    assert not linked_difference(ask, [[a, other, b]], reply)


def test_setting_uses_document_metadata_and_respects_ambiguity():
    first = recorded("Difficulty sleeping.", "x", section="Hospital stay")
    clinic = recorded("Earlier inpatient care was discussed.", "other")
    second = recorded("Normal appetite.", "y", section="Hospital stay")
    assert context_plan.named_encounter(
        "What happened during inpatient care?", [clinic, first]
    ) == (first.first.doc, first.first.date)
    assert (
        context_plan.named_encounter(
            "What happened during inpatient care?", [first, second]
        )
        is None
    )


def test_indirect_subject_requires_model_confirmation_and_valid_operands(monkeypatch):
    a = recorded("Swims for 15 minutes daily.")
    b = recorded("Swims for 29 minutes daily.", "b", "2026-06-08")
    q = "How many minutes longer were those sessions?"
    selector = type("Selector", (), {"completion": True})()
    monkeypatch.setattr(reading, "ask", lambda *_: "different")
    assert linked_difference(q, [[a, b]], reply, selector) is None
    monkeypatch.setattr(reading, "ask", lambda *_: "same")
    assert "14 minutes" in linked_difference(q, [[a, b]], reply, selector)["lead"]
    assert not linked_difference(q, [[a]], reply, selector)
    assert not linked_difference(
        q,
        [[a, recorded("Runs for 29 minutes daily.", "b", "2026-06-08")]],
        reply,
        selector,
    )


def test_encounter_word_cannot_override_an_ordinal_visit():
    old = recorded("Occasional tingling.", section="Symptoms")
    later = recorded("Persistent cramps.", "b", "2026-06-11", "Reason for admission")

    class Ranking:
        @staticmethod
        def search(q, pool):
            return [(later, 0.9), (old, 0.1)]

    selector = type("Selector", (), {"vectors": Ranking()})()
    data = Ask(question="Summarize my first clinic visit before my admission.")
    assert episodes.pack(data, selector, [later, old], []) == [old]


def test_inherit_date_but_no_assumed_facts_from_an_unanswered_turn():
    old = recorded("No sneezing.")
    new = recorded("Occasional sneezing.", "b", "2026-06-08")
    other = recorded("Persistent sneezing.", "d", "2026-03-27")
    data = Ask(
        question="Compare that with June for sneezing.",
        history=["Was I sneezing constantly in January?"],
        prior_sources=[[]],
    )
    assert context_plan.compare_visits(
        data, None, [new, old, other], [[]], [6], applicable
    ) == [old, new]
    partial = context_plan.compare_visits(
        data, None, [new, other], [[]], [6], applicable
    )
    assert partial.items == [new] and partial.gap


def test_implicit_comparison_needs_a_positive_scope_decision(monkeypatch):
    old = recorded("Frequent hiccups.")
    new = recorded("No hiccups.", "b", "2026-06-08")
    data = Ask(question="How does that stack up against the June entry for hiccups?")
    selector = type("Selector", (), {"completion": True})()
    for decision in ("", "single", "both"):
        monkeypatch.setattr(reading, "ask", lambda *args, label=decision: label)
        result = context_plan.compare_visits(
            data, selector, [old, new], [[old]], [6], applicable
        )
        assert result == ([old, new] if decision == "both" else None)


def test_named_return_can_point_to_the_encounter_in_multiple_turns():
    a = recorded("Low energy.", section="Hospital stay")
    b = recorded("Uneventful recovery.", section="Hospital stay")
    c = recorded("Nausea today.", "c")
    turns = [[a], [b], [c]]
    assert thread.named_return(
        "Back to the hospital, how was my energy?", thread.topics(turns), turns
    ) == [0, 1]


def test_another_topic_starts_a_fresh_search():
    data = Ask(
        question="Another topic. What was recorded about my appetite?",
        history=["Summarize my day."],
        prior_sources=[[]],
    )
    focused, ambiguous = thread.focus(data, [], None)
    assert not ambiguous and not focused.history and not focused.prior_sources


def test_modal_auxiliary_is_not_a_container_unit():
    assert requested_units("Can we see the change in hours?") == {"hour"}
    assert requested_units("Can you check how many cans or bottles?") == {
        "can",
        "bottle",
    }
    assert requested_units("Was that one can a day?") == {"can"}
    left = recorded("Cycles for 23 minutes daily.")
    right = recorded("Cycles for 19 minutes daily.", "b", "2026-03-31")
    result = linked_difference(
        "Can you calculate the difference in durations?", [[left, right]], reply
    )
    assert "4 minutes" in result["lead"]


def test_within_encounter_change_cannot_borrow_an_unrelated_prior_denial():
    outside = recorded("No dizziness.", section="Symptoms")
    first = recorded("Reported dizziness.", "b", "2026-03-31", "Reason for admission")
    last = recorded("Dizziness improved.", "b", "2026-03-31", "Hospital stay")
    selector = type("Selector", (), {"completion": True})()
    data = Ask(question="How did my dizziness change during the inpatient stay?")
    result = context_plan.plan(
        data, selector, [outside, first, last], [], [outside], applicable
    )
    assert set(result) == {first, last}


def test_adjacent_turn_difference_requires_an_explicit_pair_and_compatible_subject():
    a = recorded("Cycles for 32 minutes daily.")
    b = recorded("Cycles for 17 minutes daily.", "b", "2026-04-11")
    c = recorded("Swims for 17 minutes daily.", "c", "2026-04-11")
    q = "How many minutes apart were those?"
    assert "15 minutes" in linked_difference(q, [[b], [a]], reply)["lead"]
    for history in ([[a], [], [b]], [[c], [a]], [[b, c], [a]], [[a], [a]]):
        assert not linked_difference(q, history, reply)
    assert not linked_difference("How much longer?", [[b], [a]], reply)


def test_explicit_subject_and_calendar_pair_supersede_ambiguous_return():
    a = recorded("Frequent sneezing.")
    b = recorded("No sneezing.", "b", "2026-04-01")
    data = Ask(
        question="Returning to my symptoms, compare sneezing in January and April.",
        history=["My first visit?", "The second visit?"],
        prior_sources=[[a.first.id], [b.first.id]],
    )
    focused, ambiguous = thread.focus(data, [a, b], None)
    assert not ambiguous and not focused.history
