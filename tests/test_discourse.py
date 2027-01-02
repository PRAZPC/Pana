"""Fictional observations only."""

from dataclasses import replace

from test_dialogue import event

from backend import assistant, dialogue, discourse
from backend.events import Event
from backend.schema import Ask


def test_rewrite_preserves_meaning():
    source = event("Intermittent ringing.")
    assert dialogue.grounded("You intermittently experienced ringing.", source)
    assert not dialogue.grounded("You regularly experienced ringing.", source)
    assert not dialogue.grounded(
        "You intermittently experienced ringing due to stress.", source
    )


def test_citations_reordered_joined_and_forged():
    a = event("Occasional itching.")
    b = event("Mild irritation.")
    text = "You had occasional itching and mild irritation."
    check = dialogue.grounded
    parts, missing = discourse.unpack("[2,1] " + text, [b, a], check)
    assert not missing and parts == [(text, a.rows + b.rows, "qwen")]
    for invalid in [
        "[1,2] " + text,
        "[1,9] " + text,
        "[1,1] " + text,
        "[2] " + text,
        "[2,1] " + text.replace("and", "because of"),
    ]:
        assert not discourse.unpack(invalid, [b, a], check)[0]
    later = Event((replace(b.first, date="2026-04-02"),))
    assert not discourse.unpack("[1,2] " + text, [a, later], check)[0]


def test_extra_sentence_must_be_proved():
    a = event("Mild dizziness, now resolved.")
    assert dialogue.grounded(
        "You experienced mild dizziness. By this visit, it had resolved.", a
    )
    assert not dialogue.grounded("You experienced mild dizziness. It had improved.", a)
    assert not dialogue.grounded(
        "You experienced mild dizziness. It had resolved because of treatment.", a
    )
    assert not dialogue.grounded("You experienced mild dizziness.", a)
    assert not dialogue.grounded(
        "You experienced mild dizziness. It had resolved.",
        event("Mild dizziness, now worse."),
    )


def test_context_preserved_without_editing_rejected_claims(monkeypatch):
    a = event("Mild discomfort.")
    b = event("Occasional cramping.", date="2026-03-02")
    q = Ask(
        question="How had things changed?", history=["What did I notice initially?"]
    )
    calls = []

    def infer(s, messages, deadline, grammar, complete):
        calls.append(messages[-1]["content"])
        return "[1] You had mild discomfort.\n[2] You had frequent cramping."

    monkeypatch.setattr(discourse, "draft", infer)
    result = dialogue.compose_answer(q, None, [a, b], assistant.reply)
    assert len(calls) == 1 and q.question in calls[0] and q.history[0] in calls[0]
    assert result["mode"] == "blended" and "frequent" not in result["lead"]
    assert [part["origin"] for part in result["parts"]] == ["qwen", "verified"]


def test_decimal_and_scope():
    a = event("Has lost 2.5 kg.")
    assert not dialogue.grounded("You had lost 2 5 kg.", a)
    assert not dialogue.grounded("You had lost 25 kg.", a)
    assert not dialogue.grounded("You had lost 2.5 kg in March 2026.", a)


def test_wrong_label_requires_unique_full_proof_in_same_visit():
    a = event("Mild discomfort.")
    b = event("Intermittent fatigue.")
    sentence = "[2] You experienced mild discomfort."
    parts, missing = discourse.unpack(sentence, [a, b], dialogue.grounded)
    assert missing == [b]
    assert parts == [(sentence[4:], a.rows, "qwen")]
    for candidates in (
        [a, b, a],
        [a, Event((replace(b.first, doc="b"),))],
        [a, Event((replace(b.first, date="2026-04-03"),))],
    ):
        assert not discourse.unpack(sentence, candidates, dialogue.grounded)[0]
    for bad in [sentence.replace("mild", "severe"), sentence.replace("[2]", "[9]")]:
        assert not discourse.unpack(bad, [a, b], dialogue.grounded)[0]


def test_discussion_switch_still_checks_separate_action():
    from backend.answers import requires_decision
    from backend.sufficiency import interpret

    assert not requires_decision(
        interpret("Can I switch to discussing the earlier reports?")
    )
    assert requires_decision(interpret("Can I switch to a different tablet?"))
    assert requires_decision(
        interpret("Can I switch to reviewing reports and stop the tablets?")
    )


def test_no_editor_when_composition_fails(monkeypatch):
    q = Ask(question="Please summarize the appointment.")
    items = [event(f"Mild irritation for {n} days.") for n in range(2, 8)]
    calls = []

    def generate(data, selector, group, retry=False):
        calls.append((len(group), retry))
        return ""

    monkeypatch.setattr(dialogue, "write", generate)
    result = dialogue.compose_answer(q, None, items, assistant.reply)
    assert calls == [(6, False)]
    assert len(result["sources"]) == 6
    assert result["mode"] == "verified"


def test_editor_cannot_assign_completion_or_change_units():
    fact = event("Has gained 4 kg.")
    assert dialogue.grounded("You gained 4 kilograms.", fact)
    assert not dialogue.grounded("You gained 4 milligrams.", fact)
    assert not dialogue.grounded("You gained 4 kg.", event("Plans to gain 4 kg."))
    assert not dialogue.grounded("You gained 4 kg.", event("Has gained about 4 kg."))


def test_changed_facts_are_not_copied_between_visits():
    earlier = event("Mild soreness.")
    later = event("Frequent soreness.", date="2026-03-01")
    assert not dialogue.grounded(
        "You noted mild soreness at your March appointment.", earlier
    )
    assert not dialogue.grounded(
        "You noted mild soreness at your March appointment.", later
    )
    assert dialogue.grounded(
        "You noted frequent soreness at your March appointment.", later
    )


def test_numerical_noun_is_not_a_treatment_action():
    from backend.answers import requires_decision
    from backend.sufficiency import interpret

    for q in [
        "Can you show this increase as a percentage?",
        "Could you express the relative change in points?",
    ]:
        assert not requires_decision(interpret(q))
    for q in [
        "Can I change my tablets by ten percent?",
        "Can I make that change in my insulin dose by five percent?",
        "Should I increase it by 10 percent?",
    ]:
        assert requires_decision(interpret(q))


def test_comparison_language_cannot_narrow_prior_topics():
    from types import SimpleNamespace

    from backend.episodes import pack

    a = event("Stamina improved but still variable.")
    b = event("Less fatigue.")
    selector = SimpleNamespace(
        vectors=SimpleNamespace(search=lambda q, p: [(a, 0.55), (b, 0.51)])
    )
    q = Ask(question="Which of these seem improved but remain uncertain?")
    assert set(pack(q, selector, [a, b], [[a, b]])) == {a, b}


def test_cross_document_composition(monkeypatch):
    a = event("Occasional buzzing.")
    b = Event((replace(event("No buzzing.", date="2026-05-12").first, doc="other"),))
    text = "In January 2026, you had occasional buzzing, while in May 2026, you had no buzzing."
    q = Ask(question="How did this change?", history=["What happened in January?"])
    prompts = []

    def generate(selector, messages, deadline, grammar, complete):
        prompts.append(messages[-1]["content"])
        return "1,2" if len(prompts) == 1 else "[1,2] " + text

    monkeypatch.setattr(discourse, "draft", generate)
    result = dialogue.compose_answer(q, None, [a, b], assistant.reply)
    assert all(
        q.question in v and q.history[0] in v and a.text in v and b.text in v
        for v in prompts
    )
    assert result["lead"] == text and result["mode"] == "composed"
    assert result["parts"][0]["links"] == [a.first.id, b.first.id]
    for invalid in [
        text.replace("no ", ""),
        text.replace("January", "February"),
        text.replace("occasional", "constant"),
        text.replace("while", "because"),
    ]:
        assert not discourse.across(invalid, a, b, dialogue.grounded)
    assert not discourse.across(
        text,
        a,
        Event((replace(b.first, excerpt="Frequent buzzing."),)),
        dialogue.grounded,
    )


def test_time_scoped_subject_not_crowded_out_by_more_similar_note():
    from types import SimpleNamespace

    from backend.episodes import pack

    early = event("Mild soreness after exercise.")
    late = Event((replace(event("No soreness.", date="2026-04-01").first, doc="b"),))
    unrelated = event("Mild itching after exercise.")
    selector = SimpleNamespace(
        vectors=SimpleNamespace(
            search=lambda q, p: [(early, 0.86), (unrelated, 0.79), (late, 0.24)]
        )
    )
    a = Ask(question="Compare soreness between January and April.")
    assert pack(a, selector, [early, unrelated, late], []) == [early, late]


def test_later_measurement_keeps_reference_with_own_row(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from test_relations import lab, run

    from backend import relations

    path = tmp_path / "range.db"
    lab(path, 20, 51)
    monkeypatch.setattr(relations, "choose", lambda *args: (None, False))
    a, b = run(
        path,
        [
            "Was Zeta higher in January or June?",
            "Was the second reading within its range?",
        ],
        SimpleNamespace(completion=True),
    )
    assert "higher" in a.lead
    assert "second Zeta result was above" in b.lead
    assert "20 - 45" in b.lead


def test_reported_changes_preserve_treatment_boundary():
    from backend.answers import requires_decision
    from backend.sufficiency import interpret

    assert not requires_decision(
        interpret("Can you describe the change in my cycling from March to June?")
    )
    assert requires_decision(
        interpret("Should I change my dose from one to two tablets?")
    )


def test_coordinated_history_keeps_frequency_and_timing():
    source = event("Runs twice weekly and now swims daily.")
    source = Event((replace(source.first, section="History"),))
    assert dialogue.grounded("You ran twice weekly and then swam daily.", source)
    assert not dialogue.grounded("You ran daily and then swam twice weekly.", source)


def test_relative_measurement_is_not_kinship(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from test_relations import lab, run

    from backend import relations

    path = tmp_path / "ratio.db"
    lab(path, 40, 30)
    monkeypatch.setattr(relations, "choose", lambda *args: (args[-1], False))
    _, answer = run(
        path,
        ["Was Zeta higher in January or June?", "What was the relative decline?"],
        SimpleNamespace(completion=True),
    )
    assert "25.00%" in answer.lead


def test_endpoint_comparison_keeps_both_visits_without_intermediate():
    from types import SimpleNamespace

    from backend.episodes import pack

    early = event("Frequent headaches.")
    middle = Event((replace(event("Mild ringing.", date="2026-04-01").first, doc="b"),))
    late = Event((replace(event("Feeling better.", date="2026-07-04").first, doc="c"),))
    selector = SimpleNamespace(
        vectors=SimpleNamespace(
            search=lambda q, p: [(middle, 0.86), (early, 0.79), (late, 0.45)]
        )
    )
    a = Ask(
        question="Compare the main symptoms at my earliest visit and my latest appointment."
    )
    assert pack(a, selector, [early, middle, late], []) == [early, late]


def test_scoped_pair_reconsiders_live_counterpart(monkeypatch):
    from types import SimpleNamespace

    from backend.episodes import pack

    early = event("Cycles weekly and swims every Sunday.")
    late = Event(
        (replace(event("Cycles and swims daily.", date="2026-05-01").first, doc="b"),)
    )
    distractor = event("Occasional shoulder pain after exercise.")
    selector = SimpleNamespace(
        completion=True,
        vectors=SimpleNamespace(
            search=lambda q, p: [(early, 0.21), (distractor, 0.53), (late, 0.49)]
        ),
    )

    def choose(data, selector, options):
        assert distractor in options
        return options.index(early) + 1, options.index(late) + 1

    monkeypatch.setattr(discourse, "select_pair", choose)
    a = Ask(question="What about exercise in those same visits?")
    assert pack(a, selector, [early, late, distractor], [[early, late]]) == [
        early,
        late,
    ]
