"""Changed facts and unrelated records. No patient-specific fixtures."""

from dataclasses import replace

import pytest

from backend import dialogue
from backend.assistant import reply
from backend.events import Event
from backend.evidence import Source
from backend.panels import panel_answer
from backend.schema import Ask


def event(text, section="Symptoms", date="2026-01-01"):
    s = Source(
        text, "document", "Visit note", date, text, "chart", doc="a", section=section
    )
    return Event((s,))


@pytest.mark.parametrize(
    "bad",
    [
        "You experienced occasional ringing because of an infection.",
        "You experienced frequent ringing.",
        "You never experienced occasional ringing.",
        "You experienced occasional ringing in March 2026.",
        "Your sister experienced occasional ringing.",
        "You experienced occasional ringing for 4 days.",
    ],
)
def test_reject_additions(bad):
    assert not dialogue.grounded(bad, event("Occasional ringing."))


def test_origin_tracks_actual_displayed_text(monkeypatch):
    a = event("Occasional ringing.")
    b = event("Mild discomfort.", date="2026-03-01")
    responses = iter(
        [
            "[1] You experienced occasional ringing.",
            "[1] You experienced severe discomfort.",
        ]
    )
    monkeypatch.setattr(dialogue, "write", lambda *args, **kwargs: next(responses, ""))
    r = dialogue.compose_answer(Ask(question="How did I feel?"), None, [a, b], reply)
    assert r["mode"] == "blended"
    assert [p["origin"] for p in r["parts"]] == ["qwen", "verified"]
    assert "severe" not in r["lead"]
    assert "mild discomfort" in r["lead"]
    assert "1 January" in r["lead"] and "1 March" in r["lead"]
    assert r["parts"][1]["links"] == [b.first.id]


@pytest.mark.parametrize("status", ["resolved", "improved", "unchanged"])
def test_temporal_scope(status):
    g = event(f"Mild irritation during the second week, now {status}.")
    a, b = dialogue.decompose(g)
    assert a.first == b.first == g.first
    assert "second week" in a.text
    assert status in dialogue.supported_text(b)
    assert not dialogue.grounded("At this visit, it had disappeared.", b)
    assert len(dialogue.decompose(event("Possible irritation, now resolved."))) == 1


def test_instruction_preserves_condition(monkeypatch):
    g = event("Do not swim until the dressing is removed.", "Instructions")
    monkeypatch.setattr(
        dialogue, "write", lambda *args: pytest.fail("do not invent advice")
    )
    r = dialogue.compose_answer(Ask(question="Could I swim?"), None, [g], reply)
    assert "not to swim until the dressing is removed" in r["lead"]
    assert r["mode"] == "verified"


def reading(name, value, date, unit="g"):
    return replace(
        event(name, "Mineral screen", date).first,
        id=name + date,
        cells=(name, str(value), unit, "0 - 200"),
        columns=("Test", "Result", "Unit", "Range"),
    )


@pytest.mark.parametrize("end,winner", [(30, "Alpha"), (59, "Beta")])
def test_rank_changed_facts_and_units(end, winner):
    rows = [
        reading(n, v, d, u)
        for n, x, y, u2 in [
            ("Alpha", 60, end, "g"),
            ("Beta", 100, 75, "g"),
            ("Other", 90, 1, "ml"),
        ]
        for v, d, u in [(x, "2026-01-01", "g"), (y, "2026-02-02", u2)]
    ]
    turns = [[Event((s,)) for s in rows]]
    result = panel_answer(
        "Which had the largest percentage change?", turns, rows, reply
    )
    assert f"in {winner}." in result["lead"]
    assert "Other" not in result["lead"]
    assert len(result["sources"]) == 4


def test_change_measure_keeping_dates():
    from backend.relations import series

    dates = ["2026-01-01", "2026-02-02", "2026-03-03"]
    rows = [reading(n, 1, d) for n in ["Zeta", "Gamma"] for d in dates]
    active = {s.id for s in rows[:2]}
    q = "What about Gamma for those months?"
    assert series(rows, active, q) == rows[3:5]
    assert not series(rows[:4], active, q)
    assert not series(rows, active, "Compare Gamma")
    assert not series(rows, active, q + " in 2025")


def test_modal_observation_not_next_appointment():
    from types import SimpleNamespace

    from backend.episodes import pack

    effect = event("Your skin might feel warm for several minutes.", "After care")
    condition = event("Do not rub until this clears.", "After care")
    plan = event("Repeat in six weeks.", "Next visit")
    selector = SimpleNamespace(
        vectors=SimpleNamespace(
            search=lambda q, p: [(plan, 0.87), (effect, 0.62), (condition, 0.43)]
        )
    )
    items = pack(
        Ask(question="How long was I expected to experience effects?"),
        selector,
        [effect, condition, plan],
        [[effect, condition]],
    )
    assert set(items) == {effect, condition}


def test_stale_unbound_percentage_needs_clarification():
    from backend.relations import relate

    data = Ask(
        question="What was the percentage change for those?",
        history=["How did these values compare?"],
    )
    result = relate(data, None, [[]], [], [], reply)
    assert result["condition"] == "clarify" and not result["sources"]


def test_transport_of_paperwork_preserves_other_decision_checks():
    from backend.answers import requires_decision
    from backend.sufficiency import interpret

    q = "Could you suggest questions to take to our visit"
    assert not requires_decision(interpret(q + "?"))
    assert requires_decision(interpret(q + " and can I stop treatment?"))
    assert requires_decision(interpret("Could I take an extra dose?"))


def test_visit_context_excludes_report_metadata():
    from types import SimpleNamespace

    from backend.episodes import pack

    prior = event("Intermittent nausea.")
    header = event("Requested by Dr.", "Request", "2026-03-03")
    change = event("Less nausea after lunch.", "History", "2026-03-03")
    selector = SimpleNamespace(
        vectors=SimpleNamespace(search=lambda q, p: [(header, 0.92), (change, 0.36)])
    )
    assert pack(
        Ask(question="How was I feeling in March?"),
        selector,
        [prior, header, change],
        [[prior]],
    ) == [change]
