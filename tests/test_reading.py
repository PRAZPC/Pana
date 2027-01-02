"""Adversarial checks for Reader's evidence and speech boundaries."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_dialogue import event

from backend import context_plan, dialogue, reading
from backend.answers import requires_decision
from backend.assistant import applicable, reply
from backend.events import Event
from backend.schema import Ask
from backend.sufficiency import interpret


@pytest.mark.parametrize(
    "q",
    [
        "Was I unsure about which pills to take?",
        "Did I report difficulty remembering which tablets to take?",
        "Was I confused over what medication to take?",
    ],
)
def test_historical_report_is_not_prescribing(q):
    assert not requires_decision(interpret(q))


@pytest.mark.parametrize(
    "q",
    [
        "Which pills to take today?",
        "Which medicine should I take?",
        "Was I unsure about which pills to take and should I stop them?",
        "Did I have trouble remembering which tablets to take? Can I skip my dose?",
        "Was I unsure about which medication to take and which medicine is right for me?",
        "Could I change the amount of my medicine?",
    ],
)
def test_real_decision_still_blocked(q):
    assert requires_decision(interpret(q))


def test_no_answer_if_ranker_or_judge_fails(monkeypatch):
    source = event("No headaches.")
    for replies in [["Z"], ["A", "No"], ["A", ""]]:
        monkeypatch.setattr(reading, "ask", lambda *_, queue=replies: queue.pop(0))
        assert reading.read_one(None, "Where did I go?", [source]) is None


def test_evidence_reranked_per_clause_and_status(monkeypatch):
    a = event("Works in a greenhouse.")
    b = event("No headaches.")

    def rank(q, pool):
        return [(a, 0.9), (b, 0.3)] if "Where" in q else [(b, 0.85), (a, 0.25)]

    def judge(sel, prompt, data, choices):
        if "passage" in data:
            return "Yes" if "travel" not in data["question"] else "No"
        return "A"

    monkeypatch.setattr(reading, "ask", judge)
    selector = SimpleNamespace(vectors=SimpleNamespace(search=rank))
    question = Ask(
        question="Where did I work and did I mention headaches and how did I travel?"
    )
    result = reading.review(question, selector, [a, b], [], applicable)
    assert result.items == [a, b] and "third" in result.gap
    assert reading.clauses("Was it worse after lunch and dinner?") == [
        "Was it worse after lunch and dinner?"
    ]


def test_multiple_topics_are_covered_at_each_encounter():
    pool = []
    for i, (date, details) in enumerate(
        [
            ("2026-01-04", ["Shoulder pain.", "Wrist swelling."]),
            ("2026-06-11", ["No shoulder pain.", "Wrist swelling resolved."]),
        ]
    ):
        for detail in details:
            pool.append(Event((replace(event(detail, date=date).first, doc=str(i)),)))
    question = Ask(
        question="Compare my shoulder and wrist symptoms between January and June."
    )
    assert set(
        context_plan.plan(
            question, SimpleNamespace(completion=True), pool, [], pool[::2], applicable
        )
    ) == set(pool)


def test_experience_pool_excludes_orders_and_other_people():
    note = event("Reports difficulty opening the tablet bottle.", section="History")
    pool = [
        note,
        event("Take one tablet at bedtime."),
        event("Her sister reports strange dreams."),
        event("Take more if needed.", section="Plan"),
        event("Patient: Fiction Name"),
    ]
    assert reading.narrative_pool(
        pool, "What did I report?", applicable, context_plan.NARRATIVE
    ) == [note]


def test_keep_reported_experience_distinct_from_a_cause():
    fact = event("Says she sometimes feels dizzy after lunch.")
    assert not dialogue.grounded("You felt dizzy because of lunch.", fact)
    assert not dialogue.grounded("You were always dizzy after lunch.", fact)


def test_fallback_group_preserves_every_link():
    a, b = event("A red scarf."), event("A blue bag.")
    parts = [(dialogue.supported_text(g), g.rows, "verified") for g in (a, b)]
    grouped = dialogue.consolidate(parts)
    assert len(grouped) == 1
    result = dialogue.evidence_reply(reply, grouped)
    assert set(result["parts"][0]["links"]) == {a.first.id, b.first.id}
    assert result["mode"] == "verified"


def test_date_and_future_projections_rejected():
    item = event("Occasional cramps during exercise.")
    for text in [
        "You had cramps for three months.",
        "You had cramps after exercise.",
        "You will experience cramps during exercise.",
    ]:
        assert not dialogue.grounded(text, item)


def test_rejected_first_candidate_does_not_erase_other_evidence(monkeypatch):
    miss = event("Breathing normally.")
    match = event("No abdominal pain.")
    outputs = iter(["B", "No", "Yes"])
    monkeypatch.setattr(reading, "ask", lambda *_: next(outputs))
    assert reading.read_one(None, "Was my abdomen painful?", [match, miss]) == match


def test_ordinal_duration_does_not_select_first_clinic_visit():
    from backend.episodes import FIRST
    from backend.reader import has

    assert not has(FIRST, "During my first few weeks of practice?")
    assert has(FIRST, "At the first check-up?")


def test_local_exposure_binding_does_not_use_a_different_drug(monkeypatch):
    orders = event("Fictionalol 10 mg once daily.", section="Prescription")
    unrelated = event("Some nausea in the first week of Mockazine.")
    orders2 = event("Mockazine 5 mg at night.", section="Prescription")
    q = Ask(question="Did I report any problems after starting Fictionalol?")
    result = reading.review(
        q, SimpleNamespace(), [orders, unrelated, orders2], [], applicable
    )
    assert result.items == []


def test_reported_speech_keeps_every_modifier():
    g = event("Says he sometimes gets worried as he still has appointments.")
    assert dialogue.grounded(
        "You reported that you sometimes get worried as you still have appointments.", g
    )
    assert not dialogue.grounded(
        "You reported that you get worried as you still have appointments.", g
    )
    assert not dialogue.grounded(
        "You reported that you sometimes get worried because of appointments.", g
    )
    assert not dialogue.grounded(
        "You reported that you sometimes get worried as you still have appointments.",
        event("Says his sister sometimes gets worried as she still has appointments."),
    )


def test_measurement_requires_value_unit_and_date_integrity():
    g = event("Height 165.8 cm.", section="Measurements")
    assert dialogue.grounded("Your height was 165.8 cm.", g)
    for t in (
        "Your height was 165.9 cm.",
        "Your height was 165.8 m.",
        "Your height was 165.8 cm today.",
    ):
        assert not dialogue.grounded(t, g)


def test_decimal_grammar_cannot_swallow_the_next_claim(monkeypatch):
    from backend import discourse

    def capture(selector, messages, grammar):
        assert '"4.2"' in grammar
        assert '"." [0-9]' not in grammar
        return ""

    monkeypatch.setattr(discourse, "complete", capture)
    discourse.generate(
        Ask(question="Summarize my visit."),
        None,
        [event("Weight 4.2 kg."), event("No fever.")],
    )


def test_negative_record_must_address_the_entire_subject(monkeypatch):
    monkeypatch.setattr(reading, "ask", lambda *_: "No")
    assert reading.supports(
        None, "Did I mention hearing difficulties?", event("No hearing difficulties.")
    )
    monkeypatch.setattr(reading, "ask", lambda *_: "Yes")
    assert not reading.supports(
        None, "Did I have cheek pain?", event("No shoulder pain.")
    )


def test_follow_up_must_share_subject_document_and_date(monkeypatch):
    findings = Event(
        (
            replace(
                event("Testing is still needed after a normal scan.").first,
                title="Balance testing",
                section="Interpretation",
            ),
        )
    )
    follow = event("Repeat in six weeks.", section="Next testing")
    other = Event((replace(follow.first, doc="other"),))
    question = Ask(
        question="Does my balance testing result mean no more testing is needed?"
    )
    monkeypatch.setattr(reading, "read_one", lambda *_: None)
    monkeypatch.setattr(reading, "rank_options", lambda *args: args[-1])
    assert reading.interpreted(question, None, [findings, other], [findings]) is None
    found = reading.interpreted(question, None, [findings, follow], [findings])
    assert found.items == [findings, follow]


def test_patient_cannot_be_given_a_relative_or_projected_medication_event(monkeypatch):
    record = event("Reports difficulty reading the tablet label.")
    facts = [
        record,
        event("Mother reported difficulty reading labels."),
        event("Should have a check in four weeks."),
        event("Start one tablet per day."),
    ]
    assert reading.narrative_pool(
        facts, "What did I report?", applicable, context_plan.NARRATIVE
    ) == [record]


@pytest.mark.parametrize(
    ("q", "text", "accepted"),
    [
        ("Was there pain in my left wrist?", "No pain or sensitivity.", False),
        ("Did I report any shoulder pain?", "No knee pain.", False),
        ("Did I report pain in my left wrist?", "No pain in the right wrist.", False),
        ("Did I report pain in my left wrist?", "No pain in the left wrist.", True),
        ("Was there pain in the right foot?", "Some pain in both feet.", True),
        ("Did I report any shoulder pain?", "No shoulder pain.", True),
        (
            "What did the earlier visit say about stomach cramps?",
            "No stomach cramps or fever.",
            True,
        ),
    ],
)
def test_scoped_seed_cannot_recycle_generic_denials(q, text, accepted):
    fact = event(text)
    result = reading.scope_checked(q, [fact])
    assert (result == [fact]) == accepted
