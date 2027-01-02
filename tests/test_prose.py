from backend.events import Event
from backend.evidence import Source
from backend.synthesis import split_observation, validate


def observation(text, section="History"):
    return Event(
        (
            Source(
                "item",
                "document",
                "Workshop",
                "2026-04-08",
                text,
                "Log",
                section=section,
            ),
        )
    )


def test_second_sentence_cannot_change_the_fact():
    g = observation("The patient folded three napkins at the counter.")
    answer = "In April 2026, you folded three napkins. This was at the counter."
    assert split_observation(answer, g)
    for old, new in [
        ("three", "two"),
        ("April", "May"),
        ("counter", "table"),
        ("at", "near"),
    ]:
        assert not split_observation(answer.replace(old, new), g)
    assert not split_observation(answer + " You enjoyed it.", g)
    restricted = observation("Uses a notebook only at the counter.")
    assert not split_observation(
        "In April, you used a notebook. This was at the counter.", restricted
    )


def test_report_and_activity_are_bound_together():
    g = observation("Reports a sore wrist after painting.")
    assert validate("In April, you reported a sore wrist after painting.", g)
    for verb in ["had", "developed", "denied"]:
        assert not validate(f"In April, you {verb} a sore wrist after painting.", g)
    assert not validate("In April, you reported a sore wrist because of painting.", g)
    assert not validate("In April, you reported a sore wrist.", g)


def test_negation_and_side_are_required():
    g = observation("No swelling in the right ankle.", "Symptoms")
    assert validate("In April, you did not experience swelling in your right ankle.", g)
    assert not validate("In April, you had swelling in the right ankle.", g)
    assert not validate("In April, you had no swelling in your left ankle.", g)
    assert not validate("In April, you reported no swelling in the right ankle.", g)


def test_duration_keeps_frequency():
    g = observation("Runs for 13 minutes weekly.")
    assert validate("You were running for 13 minutes weekly in April.", g)
    assert not validate("You were running for 13 minutes daily in April.", g)
    assert not validate("You were running for 13 minutes in April.", g)


def test_recovery_cannot_borrow_the_suggested_fact(monkeypatch):
    from backend import synthesis
    from backend.reader import Hit

    event = observation("Works beside a mill.")
    responses = iter(
        ["In April, you worked beside a school."] * 2
        + ["In April, you worked beside a mill."]
    )
    calls = []

    def fake(_, messages, deadline, grammar):
        calls.append(messages[-1]["content"])
        return next(responses)

    monkeypatch.setattr(synthesis, "draft", fake)
    q = "Did I work beside a school?"
    result = synthesis.generate(None, q, q, [Hit(event, 1, frozenset())], [event])
    assert result == [("In April, you worked beside a mill.", event)]
    assert "school" in calls[0] and "school" not in calls[-1]


def test_overview_never_accepts_a_reassigned_value(monkeypatch):
    from backend import assistant, synthesis
    from backend.reader import rank

    first = observation("The patient inspected five doors.")
    second = Event(
        (
            Source(
                "second",
                "document",
                "Workshop",
                "2026-05-10",
                "The patient inspected eight doors.",
                "Log",
                section="History",
            ),
        )
    )
    pool = [first, second]
    q = "Give me an overview of the doors."
    monkeypatch.setattr(
        synthesis,
        "draft",
        lambda *_: (
            "In April, you inspected eight doors.\nIn May, you inspected five doors."
        ),
    )
    result = assistant.overview(q, q, rank(q, pool), None, pool)
    assert result["mode"] == "fallback"
    assert "five" in result["parts"][0]["text"]
    assert "eight" in result["parts"][1]["text"]


def test_passage_context_keeps_the_condition_and_omits_identifiers():
    from dataclasses import asdict, replace

    from backend.assistant import passage_context

    source = replace(
        observation("Return the key only when the gate is closed.").first,
        topic=1,
        page=2,
    )
    result = {"lead": "Return the key."}
    passage_context(result, "What about the key?", asdict(source))
    assert source.excerpt in result["details"][0]["text"]
    assert result["details"][0]["source"] == source.id
    for text in ["Name: Example. Return the key.", "Take a walk.", "Return the key."]:
        result = {"lead": "Return the key."}
        passage_context(
            result, "What about the key?", asdict(replace(source, excerpt=text))
        )
        assert not result.get("details")
