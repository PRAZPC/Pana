"""Independent narrative and topic changes using fictional sources."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_dialogue import event

from backend import context_plan, dialogue, discourse, episodes, reading, thread
from backend.assistant import reply
from backend.events import Event
from backend.schema import Ask


@pytest.mark.parametrize("activity", ["cycling", "knitting"])
def test_first_pass_can_connect_two_independently_verified_clauses(
    monkeypatch, activity
):
    facts = [event("Mild itching."), event(f"Occasional discomfort while {activity}.")]
    question = Ask(question="Was that severe after swimming?")
    calls = []
    text = f"You had mild itching, and you experienced occasional discomfort while {activity}."

    def generate(selector, messages, grammar):
        calls.append(grammar)
        assert question.question in messages[-1]["content"]
        assert text not in messages[-1]["content"]
        assert "[1,2]" in grammar and "[1]" in grammar and "[2]" in grammar
        assert "swimming" not in grammar and "severe" not in grammar
        vocab = [line for line in grammar.splitlines() if line.startswith("term")]
        assert len(vocab) == 2
        assert activity not in vocab[0] and activity in vocab[1]
        return "[1,2] " + text

    monkeypatch.setattr(discourse, "complete", generate)
    result = dialogue.compose_answer(
        question, SimpleNamespace(completion=True), facts, reply
    )
    assert len(calls) == 1
    assert result["parts"] == [
        dict(origin="qwen", text=text, links=[g.first.id for g in facts])
    ]
    # Even a sentence using only source words can have the wrong scope.
    swapped = f"[1,2] You had mild discomfort, and you experienced occasional itching while {activity}."
    assert not discourse.unpack(swapped, facts, dialogue.grounded)[0]


def test_no_combined_prose_across_speakers_negations_or_visits():
    a = event("Brief ringing.")
    assert not discourse.coordinate(a, event("No hearing loss."))
    assert not discourse.coordinate(a, event("Reports mild discomfort."))
    assert not discourse.coordinate(a, event("Brief soreness.", date="2026-03-02"))
    assert not discourse.coordinate(a, event("Slight discomfort.", section="History"))


def test_heading_scope_is_unique_to_the_live_collection():
    a = event("Brief itching.")
    first = Event((replace(a.first, title="Optometry review"),))
    next_visit = Event((replace(first.first, doc="b", date="2026-03-10"),))
    q = "What brought me to optometry?"
    assert context_plan.named_encounter(q, [first]) == ("a", first.first.date)
    assert context_plan.named_encounter(q, [first, next_visit]) is None
    assert context_plan.named_encounter("What happened next?", [first]) is None


def test_explicit_switch_does_not_erase_history():
    ask = Ask(
        question="Changing the subject, what did the letter say?",
        history=["What did I report?"],
        prior_sources=[["previous"]],
    )
    current, ambiguous = thread.focus(ask, [], None)
    assert not ambiguous and not current.history and not current.prior_sources
    assert ask.history and ask.prior_sources == [["previous"]]


def test_topic_marker_does_not_imply_longitudinal_comparison():
    assert not context_plan.spans_visits(
        "Different question. What was in my last letter?"
    )
    assert not context_plan.spans_visits("Changing topics, how was my sleep?")
    assert context_plan.spans_visits("Changing topics, how did my sleep change?")
    assert context_plan.spans_visits("New subject. Compare the two letters.")


def test_boundary_survives_the_next_followup_without_losing_return_targets():
    a, b = event("Mild soreness."), event("Occasional ringing.")
    ask = Ask(
        question="And what else did I mention?",
        history=["What did I report about soreness?", "New topic. Was there ringing?"],
        prior_sources=[[a.first.id], [b.first.id]],
    )
    current, ambiguous = thread.focus(ask, [a, b], None)
    assert not ambiguous and current.history == ask.history[1:]
    assert current.prior_sources == [[b.first.id]]
    ask.question = "Returning to soreness, was it mild?"
    prior, ambiguous = thread.focus(ask, [a, b], None)
    assert not ambiguous and prior.history == ask.history[:1]


def test_selection_is_bounded_and_ordered(monkeypatch):
    first, second = event("Mild irritation."), event("Occasional soreness.")
    question = Ask(question="What did I report about irritation and soreness?")
    for result, expected in [
        ("B,A", [second, first]),
        ("A,A", [first]),
        ("B,C", []),
        ("0", []),
    ]:
        monkeypatch.setattr(discourse, "complete", lambda *a, value=result: value)
        assert context_plan.choose(question, None, [first, second], []) == expected


def test_empty_turn_cannot_supply_a_premise():
    ask = Ask(question="Does that establish a link?", history=["Did the event happen?"])
    assert reading.review(ask, None, [], [[]], lambda *_: True).items == []


def test_past_observation_is_not_a_direction_even_after_instruction_turn():
    direction = event("Keep a diary of discomfort.", section="Instructions")
    actual = event("Brief discomfort after exercise.")
    pool = [direction, actual]
    selector = SimpleNamespace(
        vectors=SimpleNamespace(search=lambda *_: [(direction, 0.99), (actual, 0.62)])
    )
    q = Ask(question="What discomfort did I experience?")
    assert episodes.pack(q, selector, pool, [[direction]]) == [actual]
    assert not episodes.pack(q, selector, [direction], [[direction]])
    guide = Ask(question="What instructions was I given about discomfort?")
    assert direction in episodes.pack(guide, selector, pool, [])


def test_named_encounter_applies_before_generic_ranking():
    earlier = event("Persistent tingling.")
    recent = Event(
        (
            replace(
                earlier.first, title="Audiology visit", doc="c", excerpt="Mild ringing."
            ),
        )
    )
    selector = SimpleNamespace(
        vectors=SimpleNamespace(search=lambda *_: [(earlier, 0.99), (recent, 0.61)])
    )
    ask = Ask(question="Can you summarise what I reported at audiology?")
    assert episodes.pack(ask, selector, [earlier, recent], [[earlier]]) == [recent]


def test_later_date_alone_does_not_imply_resolution():
    a = event("Occasional cramping.")
    b = event("No ringing.", date="2026-03-20")
    later = Event((replace(b.first, doc="b"),))
    selector = SimpleNamespace(
        completion=True, vectors=SimpleNamespace(search=lambda *_: [(later, 0.98)])
    )
    question = Ask(
        question="How was that at my latest visit?", history=["Did I have cramps?"]
    )
    assert (
        context_plan.plan(
            question, selector, [a, later], [[a]], [later], lambda *_: True
        )
        is None
    )


def test_rejected_visit_cannot_fall_through_to_a_different_date(monkeypatch):
    earlier = event("Occasional sneezing.")
    later = Event((replace(event("Mild itching.").first, doc="b", date="2026-06-01"),))
    ask = Ask(
        question="Was there itching at the first visit?",
        history=["What happened in June?"],
    )
    selector = SimpleNamespace(
        completion=True,
        vectors=SimpleNamespace(search=lambda *_: [(later, 0.99), (earlier, 0.42)]),
    )
    monkeypatch.setattr(context_plan, "choose", lambda *args: [])
    monkeypatch.setattr(reading, "read_one", lambda *args: None)
    # None asks for uncertainty. An empty list delegates to a wider search.
    assert (
        context_plan.plan(
            ask, selector, [earlier, later], [[later]], [later], lambda *_: True
        )
        is None
    )
