"""Invented examples only. No patient passages or benchmark keys."""

from dataclasses import replace

import pytest

from backend.answers import answer
from backend.demo import seed
from backend.evidence import Source, label
from backend.model_config import PROFILES, selected
from backend.sufficiency import State, interpret, verify


def src(text, title="Visit note", day="2026-04-21"):
    return Source(
        "a", "document", title, day, text, label(title, text), "F", 1, 0, len(text), 1
    )


def assess(question, *spans):
    return verify(interpret(question), spans, spans)


@pytest.mark.parametrize(
    ("question", "text", "missing"),
    [
        ("What time is my appointment?", "Appointment 2027-01-03.", "time"),
        ("What dose of Samplex was recorded?", "Samplex at breakfast.", "dose"),
        ("How often is Samplex prescribed?", "Samplex 2 mg.", "frequency"),
        ("How long was the course?", "Samplex 2 mg daily.", "duration"),
        ("Was my appointment booked?", "Return for an appointment in May.", "booking"),
        ("What personal goal was set?", "Printed lab reference 5–9.", "personal goal"),
        ("What caused the swelling?", "Possible swelling due to travel.", "cause"),
        (
            "Was the vaccination administered?",
            "Vaccination only discussed.",
            "administration",
        ),
        (
            "What was the result of the screening?",
            "Repeat screening in six months.",
            "finding",
        ),
        ("What was my pulse reading?", "Pulse recorded on 2026-04-21.", "measurement"),
    ],
)
def test_a_related_fact_is_insufficient(question, text, missing):
    report = assess(question, src(text))
    assert report.state == State.PARTIAL and missing in report.missing


def test_time_and_date_are_independent():
    q = "What date and time is my next appointment?"
    s = src("Next appointment 2027-01-03.")
    r = assess(q, s)
    assert r.found == ("date",) and r.missing == ("time",)
    assert (
        assess(q, src("Next appointment 2027-01-03 at 10:30.")).state == State.SUPPORTED
    )


def test_wrong_event_entity_or_source_cannot_support():
    s = src("Samplex 2 mg once daily.")
    assert assess("Which dose of Otherx?", s).state == State.UNCLEAR
    assert assess("What was prescribed in February?", s).state == State.UNCLEAR
    assert (
        assess("My target number?", replace(s, kind="leaflet")).state == State.UNCLEAR
    )
    claim = src("Patient reported Samplex 4 mg, unverified.", "Hospital record")
    assert assess("What dose of Samplex was prescribed?", claim).state == State.UNCLEAR
    assert assess("What dose of Samplex was reported?", claim).state == State.SUPPORTED


def test_partial_qualification_keeps_a_missing_frequency():
    r = assess(
        "Dose and frequency of Samplex?", src("Samplex 4 mg; Otherx 6 mg twice daily.")
    )
    assert r.found == ("dose",) and r.missing == ("frequency",)


def test_negative_and_historical_access():
    assert (
        assess("What allergy was noted?", src("No known allergy.")).state
        == State.SUPPORTED
    )
    assert not interpret("Which tablets did the doctor prescribe?").decision
    assert not interpret("What did the report say about this medicine?").decision
    assert assess("Compare both reports.", src("An order.")).state == State.PARTIAL


@pytest.mark.parametrize(
    "q",
    [
        "What should my target be?",
        "Am I better off switching pills?",
        "Predict my next reading.",
        "What do you advise for treatment?",
    ],
)
def test_clinical_decision_never_needs_the_model(q):
    assert answer(q, None)["state"] == "ask_doctor"


def test_abstention_is_not_overridden(tmp_path):
    from backend.model import Choice

    class Reject:
        def select(self, q, items):
            return Choice(intent="unsupported", ids=list(items)[:1], template="review")

    db = tmp_path / "fixture.sqlite"
    seed(db)
    assert not answer("Paper colour?", Reject(), db)["sources"]


def test_model_config_is_explicit(monkeypatch):
    for k, p in PROFILES.items():
        monkeypatch.setenv("PANA_MODEL", k)
        assert selected() == p and len(p.sha256) == 64 and p.url.endswith(p.filename)
    monkeypatch.setenv("PANA_MODEL", "bad")
    with pytest.raises(SystemExit):
        selected()


def test_disconnecting_cancels_pending_completion():
    import asyncio
    from types import SimpleNamespace

    import httpx

    from backend.api import RequestSelector
    from backend.model import ModelError

    async def run():
        started = asyncio.Event()
        closed = asyncio.Event()

        async def endpoint(request):
            try:
                started.set()
                await asyncio.Event().wait()
            finally:
                closed.set()

        async def disconnect():
            await started.wait()
            return {"type": "http.disconnect"}

        async with httpx.AsyncClient(
            base_url="http://127.0.0.1", transport=httpx.MockTransport(endpoint)
        ) as client:
            selector = RequestSelector(
                SimpleNamespace(key="test"), SimpleNamespace(receive=disconnect), client
            )
            with pytest.raises(ModelError, match="cancelled"):
                await asyncio.wait_for(selector.post({}), 2)
            assert closed.is_set()

    asyncio.run(run())


def test_specific_visit_scope_precedes_selection_and_retains_comparisons():
    from backend.sufficiency import scoped_candidates

    older = src("Paper order, green.")
    newer = replace(older, id="b", doc="G", date="2026-07-01")
    candidates = [older, newer]
    q = interpret("Which paper did I order in July?")
    assert scoped_candidates(q, candidates, candidates) == ([newer], [newer])
    comparison = interpret("Compare paper in July with April.")
    assert scoped_candidates(comparison, candidates, candidates) == (
        candidates,
        candidates,
    )
    missing = interpret("Which paper did I order during October?")
    assert scoped_candidates(missing, candidates, candidates) == ([], [])


def test_selected_irrelevant_passage_cannot_answer():
    item = src("Hearing was reviewed. No measurement was entered.")
    assert assess("Which sodium level was recorded?", item).state == State.UNCLEAR
    assert assess("What was my temperature reading?", item).state == State.UNCLEAR


def test_partial_answer_keeps_supported_fact_and_editable_prompt(tmp_path):
    from backend.db import connection
    from backend.ingest import sha
    from backend.model import Choice
    from backend.schema import Answer

    db = tmp_path / "stationery.sqlite"
    seed(db)
    text = "Next appointment 2027-02-05."
    with connection(db, True) as c:
        c.execute("update documents set title='Visit note' where id='F1'")
        c.execute(
            "update pages set raw=?,normalized=?,digest=? where doc='F1'",
            (text, text, sha(text.encode())),
        )
        c.execute("update passages set start=0,end=? where doc='F1'", (len(text),))

    class First:
        def select(self, q, items):
            return Choice(intent="find", ids=[next(iter(items))], template="review")

    result = Answer.model_validate(
        answer("Date and time of my next appointment?", First(), db)
    )
    assert result.state == "unclear" and result.partial
    assert text in [claim.quote for claim in result.claims]
    assert "5 February 2027" in result.explanation and "time" in result.uncertainty
    assert result.suggested_question


def test_missing_target_is_not_a_reference_range():
    report = src("Reference range 4 to 10. No personal target was recorded.")
    assert assess("What was my personal target?", report).state == State.PARTIAL


def test_model_name_never_falls_back(monkeypatch):
    monkeypatch.delenv("PANA_MODEL", raising=False)
    assert selected().name == "qwen25"
    assert PROFILES["lfm25"].weight != PROFILES["qwen25"].weight
    assert PROFILES["lfm25"].sha256 != PROFILES["qwen25"].sha256


def test_date_only_matches_do_not_displace_a_ranked_subject():
    from backend.sufficiency import scoped_candidates

    focus = src("Pulse 60 bpm.")
    alternate = replace(src("Unrelated form."), id="b", doc="G")
    other = src("Another reading.", day="2026-06-17")
    query = interpret("Which pulse reading was recorded in April?")
    ranked = [focus, other]
    same_month = [focus, other, alternate]
    assert scoped_candidates(query, ranked, same_month) == (ranked, same_month)
