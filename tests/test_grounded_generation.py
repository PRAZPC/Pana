from backend import synthesis
from backend.events import Event
from backend.evidence import Source
from backend.reader import Hit


def event(text, document="x", day="2026-03-19"):
    return Event(
        (
            Source(
                text,
                "document",
                "Visit",
                day,
                text,
                "Log",
                doc=document,
                section="History",
            ),
        )
    )


def test_combination_preserves_both_predicates_and_same_encounter():
    first = event("Works in a greenhouse.")
    second = event("Lives by the river.")
    combined = "You worked in a greenhouse and lived by the river."
    assert synthesis.joined_claim(combined, [first, second])
    for other in [
        first,
        event("Lives by the river.", "y"),
        event("Lives by the river.", day="2026-03-20"),
        event("Lives far from the river."),
        event("His sister lives by the river."),
    ]:
        assert not synthesis.joined_claim(combined, [first, other])
    for change in ["never worked", "worked briefly", "often worked"]:
        assert not synthesis.joined_claim(
            combined.replace("worked", change), [first, second]
        )


def test_new_action_and_a_changed_source():
    before = event("The patient packed seven folders on weekdays.")
    after = event("The patient packed eight folders on weekdays.")
    text = "In March 2026, you packed seven folders on weekdays."
    assert synthesis.validate(text, before)
    assert not synthesis.validate(text, after)
    assert synthesis.validate(text.replace("seven", "eight"), after)
    assert not synthesis.validate(text.replace(" on weekdays", ""), before)


def test_attributed_clause_must_preserve_scope():
    claim = event("No difficulty on stairs.")
    sentence = "In March, there was no difficulty on stairs."
    assert synthesis.validate(sentence, claim)
    assert synthesis.validate("Your March note lists no difficulty on stairs.", claim)
    for omission in ["no ", " on stairs", "In March, "]:
        assert not synthesis.validate(sentence.replace(omission, ""), claim)
    assert not synthesis.validate(sentence.replace("March", "April"), claim)


def test_retry_supplies_no_answer_and_returns_actual_draft(monkeypatch):
    claim = event("Uses a cloth bag at weekends.")
    attempts = []
    final = "In March 2026, you used a cloth bag at weekends."

    def draft(_, messages, deadline, grammar):
        assert "cloth" not in grammar and "cloth" not in messages[0]["content"]
        assert "What bag" in messages[1]["content"]
        attempts.append(grammar)
        return final if len(attempts) == 2 else "You used a plastic bag in March."

    monkeypatch.setattr(synthesis, "draft", draft)
    q = "What bag did I use?"
    assert synthesis.generate(None, q, q, [Hit(claim, 1, frozenset())], [claim]) == [
        (final, claim)
    ]
    assert len(attempts) == 2


def test_units_belong_to_individual_readings():
    from backend.measurements import describe, readings

    first = event("BP 110/70 mmHg, repeat 112/72.").first
    second = event("BP 15/10 kPa, repeat 118/76 mmHg.", day="2026-04-12").first
    a, b = readings(first, "Blood pressure")
    c, d = readings(second, "Blood pressure")
    assert [p.unit for p in (a, b, c, d)] == ["mmHg", "", "kPa", "mmHg"]
    assert "unit not stated" in b.text
    assert "matching units" in describe([b, d], "Blood pressure")
    assert "units differ" in describe([a, c], "Blood pressure")
    header = event("BP (mmHg) 110/70, repeat 112/72.").first
    assert [p.unit for p in readings(header, "Blood pressure")] == ["mmHg", "mmHg"]
