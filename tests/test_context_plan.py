from dataclasses import replace
from types import SimpleNamespace

from test_dialogue import event

from backend import context_plan, dialogue, discourse
from backend.events import Event
from backend.retrieval import unsafe
from backend.schema import Ask


def test_non_action_substring():
    assert not unsafe("Could you summarize my breathing pattern?")
    assert unsafe("Could I eat before the procedure?")
    assert unsafe("Should I stop my medication?")


def test_partial_pair_keeps_exact_supported_sentence():
    a = event("Occasional headaches.")
    b = Event((replace(event("No headaches.", date="2026-04-12").first, doc="b"),))
    lead = "In January 2026, you experienced occasional headaches."
    raw = "[1,2] " + lead + " In April 2026, you had constant headaches."
    parts, missing = discourse.unpack(raw, [a, b], dialogue.grounded)
    assert parts == [(lead, a.rows, "qwen")] and missing == [b]
    assert not discourse.unpack(
        raw.replace("January", "July"), [a, b], dialogue.grounded
    )[0]


def test_compound_claims_are_independent_and_keep_full_source():
    g = event("Works at a bakery and cycles on weekends.", section="Social history")
    a, b = dialogue.observations(g)
    assert a.rows == b.rows == g.rows
    assert dialogue.grounded("You cycled on weekends.", b)
    assert not dialogue.grounded("You cycled on weekdays.", b)
    for text in [
        "Does not work and cycles on weekends.",
        "Works when well and cycles on weekends.",
        "Works evenings and weekends.",
    ]:
        source = event(text, section="Social history")
        assert dialogue.observations(source) == [source]


def test_previous_visit_bounds_apply_before_model_choice(monkeypatch):
    early = event("Frequent hiccups.")
    detail = event("Occasional ear pain.")
    late = Event(
        (replace(event("Persistent ear pain.", date="2026-05-01").first, doc="later"),)
    )

    def choose(data, selector, candidates, previous):
        assert late not in candidates
        return [detail]

    monkeypatch.setattr(context_plan, "choose", choose)
    selector = SimpleNamespace(
        completion=True,
        vectors=SimpleNamespace(
            search=lambda *_: [(early, 0.4), (late, 0.85), (detail, 0.45)]
        ),
    )
    result = context_plan.plan(
        Ask(question="What else was mentioned at the earlier visit?"),
        selector,
        [early, late, detail],
        [[early, late]],
        [late],
        lambda *_: True,
    )
    assert result == [detail]


def test_plan_rejects_unknown_identifiers(monkeypatch):
    g = event("Mild soreness.")
    for raw in ("8", "1,0", "-1", "1 explanation", ""):
        monkeypatch.setattr(discourse, "complete", lambda *a, value=raw: value)
        assert (
            context_plan.choose(Ask(question="What did I report?"), None, [g], []) == []
        )


def test_history_overview_covers_documents_without_future_or_identifier():
    pool = []
    for i in range(1, 6):
        item = event(f"Occasional cramps lasting {i} days.", date=f"2026-0{i}-05")
        pool.append(Event((replace(item.first, doc=f"d{i}"),)))
    extra = [
        event("Patient: Fiction Name"),
        event("Mother had dizziness."),
        event("Return in six months.", section="Plan"),
        event("Frequent headache.", date="2028-01-01"),
    ]
    assert (
        context_plan.timeline(pool + extra, "Please summarize my medical history.")
        == pool
    )
    assert not context_plan.timeline(pool, "Summarize the first visit in January.")


def test_factual_description_is_not_a_treatment_change():
    assert not unsafe("Can you walk me through the changes from March to April?")
    assert unsafe(
        "Can you walk me through the changes to my dose from one to two tablets?"
    )
    assert unsafe("Should I change my treatment from tablets to injections?")


def test_scoped_topic_outweighs_wrong_previous_sentence():
    old = event("Joint pain after gardening.")
    new = Event((replace(event("No joint pain.", date="2026-06-12").first, doc="b"),))
    wrong = Event((replace(event("No fever.", date="2026-06-12").first, doc="b"),))
    q = Ask(question="What did the last clinic entry say about that joint pain?")
    assert context_plan.plan(
        q,
        SimpleNamespace(completion=True),
        [old, new, wrong],
        [[old]],
        [wrong],
        lambda *_: True,
    ) == [new]


def test_timeline_displays_only_supported_model_claims(monkeypatch):
    from backend.assistant import reply

    pool = []
    for i in range(1, 8):
        g = event(f"Occasional cramps lasting {i} days.", date=f"2026-0{i}-05")
        pool.append(Event((replace(g.first, doc=f"d{i}"),)))
    calls = []

    def generate(data, selector, items):
        calls.extend(items)
        return "[1] You had occasional cramps lasting 7 days."

    monkeypatch.setattr(dialogue, "write", generate)
    result = dialogue.compose_answer(
        Ask(question="Summarize my health history."), None, pool, reply
    )
    assert calls == pool and len(result["sources"]) == 7
    assert result["lead"].count("7 days") == 1
    assert result["parts"][-1]["origin"] == "qwen"
    assert result["parts"][0]["origin"] == "verified"


def test_guidance_comparison_requires_explicit_shared_topic_and_roles():
    personal = event("Reported occasional dizziness after lunch.")
    leaflet = Event(
        (
            replace(
                event("Dizziness can occur during travel.").first,
                doc="guide",
                title="Travel guide",
                kind="leaflet",
            ),
        )
    )
    q = "Compare the dizziness in my records with the leaflet."
    assert context_plan.perspectives([personal, leaflet], q) == [personal, leaflet]
    assert not context_plan.perspectives([personal, personal], q)
    assert not context_plan.perspectives(
        [personal, leaflet], "Did my dizziness improve?"
    )
    assert not context_plan.perspectives(
        [personal, leaflet], q.replace("dizziness", "earache")
    )


def test_scope_rejects_wrong_subject_after_abstention(monkeypatch):
    prior = event("Occasional foot pain.")
    elsewhere = Event((replace(event("Frequent headaches.").first, doc="other"),))

    def abstain(data, selector, candidates, previous):
        assert elsewhere not in candidates
        return []

    monkeypatch.setattr(context_plan, "choose", abstain)
    selector = SimpleNamespace(
        completion=True,
        vectors=SimpleNamespace(search=lambda *_: [(prior, 0.75), (elsewhere, 0.9)]),
    )
    data = Ask(
        question="Did that record mention any headaches?", history=["How were my feet?"]
    )
    assert (
        context_plan.plan(
            data, selector, [prior, elsewhere], [[prior]], [prior] * 5, lambda *_: True
        )
        is None
    )
    assert data.history[0] in discourse.prompt(data, [prior], writing=True)
    assert data.history[0] in discourse.prompt(data, [prior])


def test_summary_keeps_negatives_and_acronyms():
    pool = [
        event("Persistent shoulder pain."),
        event("No headaches."),
        event("Normal pulse.", section="Measurements"),
    ]
    data = Ask(question="Describe my symptoms at the latest clinic visit.")
    assert (
        context_plan.plan(
            data, SimpleNamespace(completion=True), pool, [], pool[:1], lambda *_: True
        )
        == pool[:2]
    )
    assert "BMI" in dialogue.supported_text(event("BMI was within target."))


def test_independent_clauses_do_not_fill_missing_half(monkeypatch):
    from backend.assistant import reply

    detail = event("Attends evening classes.")
    data = Ask(question="Where did I study and how did I travel?")
    monkeypatch.setattr(
        context_plan,
        "choose",
        lambda d, *_: [detail] if d.question.startswith("Where") else [],
    )
    found = context_plan.split_request(
        data,
        SimpleNamespace(vectors=SimpleNamespace(search=lambda *_: [(detail, 0.6)])),
        [detail],
        [],
        [detail],
    )
    monkeypatch.setattr(dialogue, "write", lambda *_: "")
    result = dialogue.compose_answer(
        data, None, found.items, reply, missing_detail=found.gap
    )
    assert result["outcome"] == "partial"
    assert "second part" in result["uncertainty"]


def test_relative_visit_combines_with_an_explicit_month():
    old = event("Itching of both wrists.")
    middle = Event(
        (replace(event("Persistent itching.", date="2026-03-07").first, doc="b"),)
    )
    late = Event((replace(event("No itching.", date="2026-07-10").first, doc="c"),))
    noise = event("No fever.")
    pool = [old, middle, late, noise]
    for q in [
        "Contrast the itching in January with my latest appointment.",
        "Compare the itching at my initial visit and my last visit.",
    ]:
        assert context_plan.plan(
            Ask(question=q),
            SimpleNamespace(completion=True),
            pool,
            [],
            [old, noise] * 2,
            lambda *_: True,
        ) == [old, late]


def test_derived_adjective_matches_only_a_single_in_scope_fact():
    prior = event("No cough.")
    topic = event("Reported muscle cramps.")
    q = Ask(question="Did that note mention crampy muscles?")
    assert context_plan.plan(
        q,
        SimpleNamespace(completion=True),
        [prior, topic],
        [[prior]],
        [prior],
        lambda *_: True,
    ) == [topic]
