"""Independent generation from fictional records and contradictory prompts."""

from types import SimpleNamespace

import pytest
from test_dialogue import event

from backend import dialogue, discourse
from backend.answers import requires_decision
from backend.assistant import reply
from backend.schema import Ask
from backend.sufficiency import interpret


def test_second_candidate_only_supplies_missing_evidence(monkeypatch):
    a = event("Mild irritation for two days.")
    b = event("No ringing or dizziness.")
    drafts = iter(
        [
            "[1] You experienced mild irritation for two days.\n[2] You had dizziness because of noise.",
            "[1] You had severe irritation for three days.\n[2] You had no ringing or dizziness.",
        ]
    )
    prompts = []

    def invoke(selector, messages, grammar):
        prompts.append(messages[-1]["content"])
        return next(drafts)

    monkeypatch.setattr(discourse, "complete", invoke)
    q = Ask(question="Was there discomfort or ringing?", history=["What was noted?"])
    r = dialogue.compose_answer(q, SimpleNamespace(completion=True), [a, b], reply)
    assert len(prompts) == 2 and prompts[0] != prompts[1]
    for prompt in prompts:
        assert all(s in prompt for s in [q.question, q.history[0], a.text, b.text])
        assert "noise" not in prompt and "You experienced" not in prompt
    assert [(p["text"], p["links"]) for p in r["parts"]] == [
        ("You experienced mild irritation for two days.", [a.first.id]),
        ("You had no ringing or dizziness.", [b.first.id]),
    ]
    assert r["mode"] == "composed"


def test_no_second_candidate_when_first_is_supported(monkeypatch):
    calls = []

    def invoke(*args):
        calls.append(args)
        return "[1] You experienced mild irritation."

    monkeypatch.setattr(discourse, "complete", invoke)
    r = dialogue.compose_answer(
        Ask(question="What did I notice?"),
        SimpleNamespace(completion=True),
        [event("Mild irritation.")],
        reply,
    )
    assert len(calls) == 1 and r["mode"] == "composed"


def test_two_unsupported_drafts_still_fall_back(monkeypatch):
    fact = event("Mild ringing for seven minutes.")
    drafts = iter(
        [
            "[1] You experienced severe ringing for seven minutes.",
            "[1] You had mild ringing for seven days.",
        ]
    )
    monkeypatch.setattr(discourse, "complete", lambda *_: next(drafts))
    r = dialogue.compose_answer(
        Ask(question="How long did it last?"),
        SimpleNamespace(completion=True),
        [fact],
        reply,
    )
    assert r["mode"] == "verified" and "seven minutes" in r["lead"]
    assert "severe" not in r["lead"] and "days" not in r["lead"]


def test_reporting_frame_is_not_permission_to_change_the_predicate():
    fact = event("Occasional ringing after exercise.")
    start = "You were documented as having "
    assert dialogue.grounded(start + "occasional ringing after exercise.", fact)
    for altered in (
        "occasional ringing before exercise.",
        "ringing after exercise.",
        "occasional ringing after exercise today.",
    ):
        assert not dialogue.grounded(start + altered, fact)
    _, update = dialogue.decompose(event("Mild ringing, now unchanged."))
    assert dialogue.grounded("At the review, it remained unchanged.", update)
    assert not dialogue.grounded("At the review, it remained stable.", update)


@pytest.mark.parametrize(
    "question",
    [
        "Could you describe what changed in my running routine?",
        "Can you explain how my daily reading habits changed?",
        "Could you summarize which activities I stopped last spring?",
    ],
)
def test_polite_requests_for_historical_facts(question):
    assert not requires_decision(interpret(question))


@pytest.mark.parametrize(
    "question",
    [
        "Could you describe what changed and should I stop taking my tablets?",
        "Could you explain how to change my treatment?",
        "Can you review what changed and recommend which dose I should take?",
        "Could you describe whether I can stop my medication now?",
    ],
)
def test_politeness_never_removes_a_decision(question):
    assert requires_decision(interpret(question))


def test_report_stays_in_scope_without_authorizing_a_decision():
    from backend.assistant import applicable
    from backend.reading import reported_followup

    fact = event(
        "Reports she still has spare tablets in the kitchen.", section="History"
    )
    prior = [[fact]]
    r = reported_followup("What did I have in the kitchen?", prior, applicable)
    assert r.items == [fact]
    assert reported_followup("What was in the garage?", prior, applicable) is None
    assert reported_followup("Which tablets should I take?", prior, applicable) is None
    assert (
        reported_followup("What did I have in the kitchen?", [[]], applicable) is None
    )
    inference = reported_followup(
        "Does that prove I missed my treatment?", prior, applicable
    )
    assert inference.items == [fact] and "verify" in inference.gap
    order = event("Take one tablet in the kitchen.", section="Plan")
    assert not reported_followup(
        "What did I have in the kitchen?", [[order]], applicable
    )


def test_visibility_of_unrelated_findings_is_not_coverage(monkeypatch):
    from backend import context_plan, reading

    topic = event("Cycles before breakfast.")
    secondary = event("Rides the train to work.")
    wrong = event("Mild soreness in the right leg.")
    items = [wrong, topic, secondary]
    q = Ask(question="Does the note mention cycling and commuting?")

    def decide(selector, task, data, choices):
        return "relevant" if data["additional"] == secondary.text else "unrelated"

    monkeypatch.setattr(reading, "ask", decide)
    assert context_plan.focused_evidence(q, None, items, []) == [topic, secondary]
    assert context_plan.focused_evidence(
        Ask(question="How about those habits?"), None, items, [topic]
    ) == [topic]
    assert (
        context_plan.focused_evidence(
            Ask(question="Give me an overview of everything."), None, items, []
        )
        == items
    )


def test_second_generation_keeps_vocabulary_local_to_each_source():
    a = event("Walks 60 minutes weekly.")
    b = event("Runs 30 minutes daily.")
    _, first = discourse.vocabulary(a, 1)
    _, second = discourse.vocabulary(b, 2)
    assert '"60"' in first and "30" not in first and "daily" not in first
    assert '"30"' in second and "60" not in second and "walked" not in second
    assert not discourse.vocabulary(event('Example " | root ::= bad.'), 1)


def test_covered_subjects_do_not_gain_a_different_topic(monkeypatch):
    from backend import context_plan, reading

    observed = event("Headaches and cramps after practice.")
    unrelated = event("Grows apples in the garden.")
    selected = [observed, unrelated]
    monkeypatch.setattr(reading, "ask", lambda *_: "relevant")
    assert context_plan.focused_evidence(
        Ask(question="What about my headaches and cramps?"), None, selected, []
    ) == [observed]


def test_reported_subclause_keeps_its_source_across_changes():
    from backend.assistant import applicable
    from backend.reading import reported_followup

    for value in ("boots", "sandals"):
        observation = event(
            f"Reports he works in a warehouse and he has spare {value} in the locker.",
            section="History",
        )
        detail = reported_followup(
            "What did I have in the locker?", [[observation]], applicable
        )
        assert detail.items[0].text == f"Reports he has spare {value} in the locker."
        assert detail.items[0].rows == observation.rows
    uncertain = event(
        "Reports he is unsure if he needs the boots and he has spare boots in the locker.",
        section="History",
    )
    found = reported_followup(
        "What did I have in the locker?", [[uncertain]], applicable
    )
    assert found is None or found.items == [uncertain]


def test_qualifier_split_preserves_source_and_does_not_exchange_times():
    fact = event("Three hours of rest with music, with stiffness since yesterday.")
    items = dialogue.duration_claims(fact, "What happened and when?")
    assert len(items) == 2 and all(g.rows == fact.rows for g in items)
    assert dialogue.duration_claims(fact, "How long did I rest?") == [items[0]]
    assert dialogue.duration_claims(fact, "How long did I have stiffness?") == items
    assert dialogue.grounded(
        "You had been resting for three hours with music.", items[0]
    )
    for wrong in [
        "You had been resting for two hours with music.",
        "You had been resting for three days with music.",
        "You had been resting for three hours.",
        "You had been resting for three hours with someone.",
        "You had been walking for three hours with music.",
    ]:
        assert not dialogue.grounded(wrong, items[0])
    assert not dialogue.grounded("You were stiffness since yesterday.", items[1])
    assert not dialogue.duration_claims(
        event("Three hours of rest without food, with stiffness since yesterday."),
        "How long?",
    )
    assert not dialogue.grounded(
        "You had lifting boxes often.", event("Lifting boxes often.")
    )


def test_speech_can_change_person_but_fallback_must_quote_original():
    fact = event("Reports he works in town and he still has tools in the shed.")
    short = dialogue.Clause(
        fact, "Reports he still has tools in the shed.", "observation"
    )
    assert dialogue.grounded(
        "You reported that you still have tools in the shed.", short
    )
    assert not dialogue.grounded("You reported that you have tools in the shed.", short)
    assert fact.text in dialogue.supported_text(short)


def test_negative_question_frame_does_not_bypass_scope():
    from backend import reading

    fact = event("No tingling in the hands.")
    assert reading.covers_scope(
        "What negative findings were recorded about my hands?", fact
    )
    assert not reading.covers_scope(
        "What negative findings were recorded about my left hand?", fact
    )
    assert not reading.covers_scope(
        "What negative findings were recorded about tremors in my hands?", fact
    )


def test_comparison_with_one_named_encounter_requires_unique_document_and_shared_topic():
    from dataclasses import replace

    from backend.assistant import applicable
    from backend.context_plan import encounter_pair
    from backend.events import Event

    def row(doc, title, day, text):
        return Event((replace(event(text, date=day).first, doc=doc, title=title),))

    early = row(
        "early", "Hospital record", "2026-01-01", "Mild ringing during exercise."
    )
    distractor = row(
        "early", "Hospital record", "2026-01-01", "Soreness after exercise."
    )
    late = row("late", "Clinic record", "2026-04-17", "No ringing.")
    q = "Compare the ringing when I was admitted with April."
    assert encounter_pair(q, [4], [early, distractor, late], applicable) == [
        early,
        late,
    ]
    another = row("second", "Hospital note", "2026-02-10", "Constant ringing.")
    assert not encounter_pair(q, [4], [early, another, late], applicable)
    assert not encounter_pair(q, [4], [distractor, late], applicable)


def test_narrative_quantity_stays_in_the_referenced_document():
    from dataclasses import replace

    from backend.assistant import applicable
    from backend.context_plan import plan
    from backend.events import Event

    prior = event("Does not cycle.", section="History")
    target = event("Works in a studio most of the week.", section="History")
    distractor = Event(
        (
            replace(
                target.first, doc="elsewhere", excerpt="Works in a studio twice a week."
            ),
        )
    )
    q = Ask(question="How much was I in the studio?", history=["Did I cycle?"])
    assert plan(
        q,
        SimpleNamespace(completion=True),
        [prior, target, distractor],
        [[prior]],
        [prior],
        applicable,
    ) == [target]


def test_time_to_change_needs_its_own_outcome_and_interval():
    from backend.assistant import applicable
    from backend.context_plan import time_to_change

    q = "How quickly did the stiffness resolve?"
    duration = event("Three months of stiffness following exercise.")
    incorrect = event(
        "Stiffness for four hours, with pain that resolved within minutes."
    )
    distractor = event("Stiffness improved within two days.")
    wrong = event("Headaches disappeared after two days.")
    initial = [duration, incorrect, distractor, wrong]
    assert not time_to_change(q, initial, [duration], applicable).items
    for interval in ("six minutes", "three weeks"):
        fact = event(f"Her stiffness disappeared within {interval}.")
        assert time_to_change(q, initial + [fact], [duration], applicable) == [fact]
    assert not time_to_change(
        q, [fact, event("Stiffness resolved after a day.")], [], applicable
    ).items
    assert (
        time_to_change("How long had the stiffness lasted?", initial, [], applicable)
        is None
    )
