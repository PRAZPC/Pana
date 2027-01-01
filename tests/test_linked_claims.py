"""Tests with fictional facts for the source-to-sentence contract."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_dialogue import event

from backend import context_plan, dialogue, discourse, reading
from backend.assistant import applicable, reply
from backend.events import Event
from backend.schema import Ask


def test_dependent_status_keeps_source_and_position_after_fallback(monkeypatch):
    item = event("Mild ringing during the second week, now resolved.")
    draft = "[1] You experienced severe ringing after three weeks.\n[2] By the review, it had resolved."
    monkeypatch.setattr(dialogue, "write", lambda *_: draft)
    r = dialogue.compose_answer(Ask(question="What changed?"), None, [item], reply)
    first, last = r["parts"]
    assert first["origin"] == "verified" and last["origin"] == "qwen"
    assert first["links"] == last["links"] == [item.first.id]
    assert "second week" in first["text"] and "severe" not in r["lead"]
    assert last["text"] in draft and r["lead"].endswith(last["text"])


@pytest.mark.parametrize(
    "text",
    [
        "It has resolved today.",
        "At your appointment it had worsened.",
        "It had resolved after ten days.",
        "It had resolved because of treatment.",
        "At that visit your sister had resolved symptoms.",
    ],
)
def test_status_must_not_invent_a_timeline_or_cause(text):
    _, status = dialogue.decompose(event("A mild ache, now resolved."))
    assert not dialogue.grounded(text, status)


def test_changed_frequency_does_not_reuse_an_old_sentence():
    raw = "[1] You had headaches.\n[2] This happened twice a week."
    for amount, expected in [("twice", "qwen"), ("three times", "verified")]:
        fact = event(f"Headaches, including {amount} a week.")
        claims = dialogue.decompose(fact)
        segments, _ = discourse.unpack(
            raw, claims, dialogue.grounded, fallback=dialogue.supported_text
        )
        assert segments[-1][2] == expected
        assert amount in segments[-1][0]


def test_groups_never_start_with_an_orphan():
    filler = [event(f"Pain for {i} weeks.") for i in range(1, 6)]
    item = event("A sore throat, now improved.")
    a, b = dialogue.writing_batches([*filler, item])
    assert a == filler and b == dialogue.decompose(item)
    assert all(c.rows == item.rows for c in b)


def test_clock_reference_is_not_a_new_fact():
    source = event("Mild dizziness, now improved.")
    assert reading.attached_detail("How was it doing at the review?", source)
    assert not reading.attached_detail(
        "How was my hearing doing at the review?", source
    )
    assert not reading.attached_detail("What changed later?", source)
    assert not reading.attached_detail("How was it doing in October?", source)
    assert not reading.attached_detail(
        "How was it doing at the review?", event("Mild dizziness.")
    )


def test_topic_changed_but_scope_is_last_pair_not_all_recent_history():
    def dated(text, d):
        return Event((replace(event(text, date=d).first, doc=d),))

    dates = ["2026-01-01", "2026-03-02", "2026-03-24"]
    old = [dated("Walks most mornings.", d) for d in dates]
    target = [
        dated("No dizziness.", dates[1]),
        dated("Occasional dizziness.", dates[2]),
    ]
    q = Ask(question="Was there any difference in dizziness at those two visits?")
    assert (
        context_plan.plan(
            q,
            SimpleNamespace(completion=True),
            old + target + [dated("Severe dizziness.", dates[0])],
            [old[:1], old[1:]],
            old[1:],
            applicable,
        )
        == target
    )


def test_duration_cannot_be_relabelled_as_recovery():
    g = event("Mild cramps, now stable.")
    malformed = "[1,2] You reported mild cramps and it had resolved."
    parts, _ = discourse.unpack(
        malformed,
        dialogue.decompose(g),
        dialogue.grounded,
        fallback=dialogue.supported_text,
    )
    assert all(p[2] == "verified" for p in parts)
    assert "stable" in parts[-1][0]


def test_status_subject_is_bound_to_original_experience():
    item = event("Mild hoarseness during the third week of practice, now improved.")
    _, update = dialogue.decompose(item)
    assert dialogue.grounded("At the review, the hoarseness had improved.", update)
    assert not dialogue.grounded("At the review, the practice had improved.", update)
    assert not dialogue.grounded("By then, the hoarseness had resolved.", update)
    assert not dialogue.grounded("By then, you had improved.", update)


def test_frequency_is_presented_with_the_event():
    item = event("Occasional ringing, including twice a week.")
    assert next(dialogue.writing_batches([item])) == [item]


def test_last_encounter_lookup_uses_one_recent_subject():
    a = event("Occasional ringing.")
    b = event("Frequent headaches.")
    later = Event((replace(event("No ringing.").first, date="2026-04-10", doc="b"),))
    wrong = Event((replace(b.first, date="2026-04-10", doc="b"),))
    request = Ask(
        question="How about at the latest visit?",
        history=["What was documented about headaches?", "Did I have ringing?"],
    )
    assert context_plan.plan(
        request,
        SimpleNamespace(completion=True),
        [a, b, wrong, later],
        [[b], [a]],
        [wrong],
        applicable,
    ) == [later]
    assert (
        context_plan.plan(
            request,
            SimpleNamespace(completion=True),
            [a, b, wrong],
            [[b], [a]],
            [wrong],
            applicable,
        )
        is None
    )


def test_broad_proof_needs_related_live_records():
    a = event("Frequent headaches and cramps.")
    b = Event(
        (replace(event("Less frequent headaches.", date="2026-06-10").first, doc="b"),)
    )
    q = "Does that confirm all of the earlier problems resolved?"
    chosen = context_plan.evidence_window(q, [[a], [b]])
    assert chosen.items == [a, b] and chosen.gap
    assert (
        context_plan.evidence_window(q, [[event("Occasional ringing.")], [b]]) is None
    )
    assert context_plan.evidence_window(q, [[a], []]) is None
    assert (
        context_plan.evidence_window(
            "Does that confirm all the earlier rashes resolved?", [[a], [b]]
        )
        is None
    )


def test_same_encounter_rephrasing_is_not_a_change_of_interval():
    a = event("Mild irritation in the second week of practice.")
    assert dialogue.grounded(
        "You reported mild irritation during the second week of practice.", a
    )
    assert not dialogue.grounded(
        "You reported mild irritation after the second week of practice.", a
    )
    assert not dialogue.grounded(
        "You reported mild irritation during the third week of practice.", a
    )
