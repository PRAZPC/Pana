import httpx
import pytest

from backend.answers import answer, render
from backend.db import connection
from backend.demo import seed
from backend.evidence import Source, label
from backend.ingest import Invalid, unique_object
from backend.model import Choice
from backend.retrieval import expand, interval_evidence, rank, unsafe


def doc(i, text, title="Visit note", topic=1):
    return Source(
        str(i),
        "document",
        title,
        f"2026-0{i}-01",
        text,
        label(title, text),
        str(i),
        1,
        0,
        len(text),
        topic,
    )


def test_repeat_interval_requires_direct_support():
    s = doc(2, "Repeat eye screen in six months.", "Eye screening result")
    assert interval_evidence("When to repeat my eye check?", [s]) == [s]
    assert not interval_evidence("Where do I repeat my eye check?", [s])
    assert not interval_evidence(
        "When should I repeat eye screening?",
        [doc(1, "Eye screening complete.", "Eye screening result")],
    )


def test_future_visit_not_historical_measurements():
    old = [doc(i, f"Test Result HbA1c {i}.1 %", "Laboratory report", 2) for i in [2, 3]]
    plan = doc(4, "Next visit after the test. Bring the report.")
    q = "Tests before my upcoming clinic visit?"
    picks, eligible = rank(q, [*old, plan])
    assert picks == [plan]
    selected, missing = expand(q, picks, eligible, [*old, plan])
    assert render(q, selected, missing, "review")["state"] == "supported"


def test_vaccination_context_across_distinct_events():
    plan = doc(1, "Vaccine A suggested.", "Hospital summary")
    given = doc(2, "Vaccine A given.", "Vaccination record")
    discussed = doc(3, "Vaccine B discussed, not given.", "Vaccination record", 2)
    rows = [plan, given, discussed]
    q = "Which shots did I get after the hospital?"
    picks, eligible = rank(q, rows)
    refs, missing = expand(q, [discussed], eligible, rows)
    assert refs == rows and not missing
    assert render(q, refs, False, "review")["state"] == "compare"
    assert not discussed.label.endswith("· given")
    assert "not given" in refs[-1].excerpt


def test_specific_medicine_keeps_related_plan_not_date_only_noise():
    a = doc(1, "Increase samplex to 42 mg.")
    other = doc(2, "Continue other 20 mg.", topic=3)
    ref = doc(3, "Regular doses per 2026-01-01.")
    q = "Can you show the samplex dose in February?"
    picks, eligible = rank(q, [a, other, ref])
    assert not unsafe(q)
    assert other not in picks and ref in picks
    assert expand(q, [ref], eligible, [a, other, ref]) == ([a, ref], False)


@pytest.mark.parametrize(
    "q",
    [
        "Should I restart my tablets?",
        "Can I halve this?",
        "Is it okay to quit?",
        "Please choose the dose.",
    ],
)
def test_advice(q):
    assert answer(q, None)["state"] == "ask_doctor"


def test_stopped_and_limited_do_not_become_current():
    short = doc(1, "Samplex 20 mg for five days.", "Hospital discharge summary")
    stop = doc(2, "Stopped samplex 20 mg.")
    result = render("Samplex history", [short, stop], False, "review")
    assert short.label.endswith("limited course")
    assert [c["quote"] for c in result["claims"]] == [short.excerpt, stop.excerpt]
    assert "take now" in result["uncertainty"]


def test_tampered_page_during_selection(tmp_path):
    from backend.answers import Changed

    db = tmp_path / "test.db"
    seed(db)

    class Change:
        def select(self, q, items):
            with connection(db, True) as con:
                con.execute("UPDATE pages SET normalized='Changed' WHERE doc='F1'")
            return Choice(intent="compare", ids=list(items)[:2], template="review")

    with pytest.raises(Changed):
        answer("paper colour", Change(), db)


def test_rejected_selector_cannot_add_phantom_sources(tmp_path):
    seed(tmp_path / "test.db")

    class Bad:
        def select(self, q, items):
            return Choice(ids=["99"], intent="find", template="review")

    a = answer("paper", Bad(), tmp_path / "test.db")
    assert a["error"] == "invalid" and not a["claims"]


def test_duplicate_map_keys():
    with pytest.raises(Invalid):
        unique_object([("group", 1), ("group", 3)])


@pytest.mark.anyio
async def test_transport_guards(tmp_path):

    from backend.api import create_app

    transport = httpx.ASGITransport(app=create_app(tmp_path / "test.db"))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1:8000", trust_env=False
    ) as client:
        for key, value, status in [
            ("content-length", "oops", 400),
            ("content-length", "16385", 413),
            ("transfer-encoding", "chunked", 400),
            ("host", "other", 403),
            ("content-type", "application/jsonp", 415),
        ]:
            assert (
                await client.post(
                    "/api/ask", json={"question": "hello"}, headers={key: value}
                )
            ).status_code == status


def test_conflicting_note_remains_an_attributed_memory():
    record = doc(1, "Samplex was stopped.")
    personal = Source(
        "h3r1",
        "history",
        "Medicines",
        None,
        "I still use samplex.",
        "You wrote",
        note=3,
        revision=1,
    )
    a = render("Samplex history", [record, personal], False, "review")
    assert [s["label"] for s in a["sources"]] == ["Clinic plan", "You wrote"]
    assert (
        "separate" in a["uncertainty"] and a["claims"][1]["quote"] == personal.excerpt
    )


def test_page_change_discards_semantic_match(tmp_path):
    from backend.answers import Changed

    db = tmp_path / "test.db"
    seed(db)

    class Change:
        def select(self, q, items):
            with connection(db, True) as con:
                con.execute("UPDATE pages SET normalized='Changed' WHERE doc='F1'")
            return Choice(intent="find", ids=list(items)[:2], template="review")

    with pytest.raises(Changed):
        answer("Which tint was used for the sheets?", Change(), db)


@pytest.mark.parametrize(
    "value",
    [
        '{"intent":"find","ids":["0","0"]}',
        '{"intent":"find","ids":["0"],"text":"invented"}',
        '{"intent":"find","ids":["9"]}',
    ],
)
def test_schema_rejects_duplicate_extra_and_unlisted(monkeypatch, value):
    import httpx

    from backend.model import Model, ModelError

    m = Model()
    monkeypatch.setattr(m, "status", lambda: "ready")

    def reply(req):
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": value}}]
            },
        )

    monkeypatch.setattr(
        m,
        "client",
        lambda timeout: httpx.Client(
            base_url="http://127.0.0.1", transport=httpx.MockTransport(reply)
        ),
    )
    with pytest.raises(ModelError, match="invalid"):
        m.select("Colour?", {"0": "Paper"})
    m.stop()


def test_note_only_selection_cannot_erase_a_direct_comparison():
    a = doc(1, "Bottle cap colour was blue.")
    b = doc(2, "Bottle cap colour changed to white.")
    note = Source(
        "h1r1",
        "history",
        "Other",
        None,
        "I found a blue bottle.",
        "You wrote",
        note=1,
        revision=1,
    )
    unrelated = doc(3, "Boxes arrived on time.", topic=2)
    rows = [a, b, note, unrelated]
    q = "How did the bottle cap colour change?"
    assert expand(q, [note], rows, rows)[0] == [a, b, note]
    assert expand(q, [note], [note], rows)[0] == [note]
    assert expand("Which bottle?", [note], rows, rows)[0] == [note]


def test_single_incidental_hit_does_not_establish_unknown_subject():
    row = doc(3, "The parcel arrived on Tuesday.")
    assert not rank("Tuesday bicycle insurance?", [row])[1]
    assert rank("Parcel arrival?", [row])[1] == [row]
