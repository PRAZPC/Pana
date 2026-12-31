"""Fictional, unreviewed content, using the same document reader and storage APIs."""

import io

import pytest
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from backend.answers import answer, covers_request, lookup_rows
from backend.db import connection
from backend.direct import Brief, same_strength
from backend.grounded import verified
from backend.ingest import VISIT, normalize, sha
from backend.model import Draft, EvidenceSet
from backend.page_index import page_sources
from backend.schema import Answer, Note, Question, UpdateNote
from backend.store import note, question, questions
from backend.sufficiency import interpret


class Local:
    def __init__(self, output=None):
        self.output = output
        self.calls = 0

    def select(self, q, items):
        assert isinstance(items, EvidenceSet)
        self.calls += 1
        assert self.calls == 1
        return Draft(
            status="supported",
            answer=self.output or "Everything is fine.",
            sources=["0"],
        )


def add(path, ident, title, stamp, *lines):
    b = io.BytesIO()
    canvas = Canvas(b)
    for i, row in enumerate(("Patient: Ari Bell",) + lines):
        for j, v in enumerate(row if isinstance(row, tuple) else (row,)):
            canvas.drawString(32 + 105 * j, 750 - i * 24, v)
    canvas.save()
    pdf = b.getvalue()
    raw = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    text = normalize(raw)
    with connection(path, True) as db:
        db.execute(
            "INSERT INTO documents VALUES(?,?,?,?,?,?)",
            (ident, title, stamp, "document", sha(pdf), pdf),
        )
        db.execute(
            "INSERT INTO pages VALUES(?,?,?,?,?)",
            (ident, 1, raw, text, sha(text.encode())),
        )
        # Deliberately review only an irrelevant header.
        db.execute(
            "INSERT INTO passages VALUES(?,?,?,?,?,?)",
            (ident + "-top", ident, 1, 0, 7, 1),
        )


def ask(path, q, model=None):
    a = Answer.model_validate(answer(q, model or Local(), path))
    with connection(path) as db:
        for s in a.sources:
            if s.doc:
                page = db.execute(
                    "select normalized from pages where doc=? and page=?",
                    (s.doc, s.page),
                ).fetchone()[0]
                assert page[s.start : s.end] == s.excerpt and s.topic is None
    return a


@pytest.mark.parametrize("side,amount", [("right", "1.1"), ("left", "2.2")])
def test_untagged_specific_fields_are_local(tmp_path, side, amount):
    db = tmp_path / "index.db"
    add(
        db,
        "A",
        "Immunisation record",
        "2025-03-08",
        "Site: " + side + " shoulder.",
        "Dose: " + amount + " mL.",
        "Lot number: Z7K.",
        "Reaction: no fever.",
    )
    add(db, "B", "Immunisation record", "2025-07-15", "Dose: 9 mL.")
    x = ask(db, "Where was the jab in March 2025?")
    assert side + " shoulder" in x.lead and len(x.sources) == 1 and "mL" not in x.lead
    y = ask(db, "What dose and site were recorded for the vaccine in March?")
    assert amount in y.lead and side in y.lead and len(y.sources) == 2
    assert "Z7K" in ask(db, "What was the vaccine lot number?").lead
    assert not ask(db, "What was the vaccine expiry code?").sources
    with connection(db, True) as cx:
        question(cx, Question(text="Verify this record", links=x.lead_sources))
        assert not questions(cx)[0]["stale"]


@pytest.mark.parametrize("reverse", [True, False])
def test_column_order_and_unfamiliar_analyte(tmp_path, reverse):
    db = tmp_path / "index.db"
    head = ["Previous", "Current"]
    row = ["6.1", "8.3"]
    if reverse:
        head.reverse()
        row.reverse()
    add(
        db,
        "K",
        "Laboratory report",
        "2024-12-07",
        ("Analyte", *head, "Unit"),
        ("Zirconium", *row, "ng/mL"),
    )
    for q, new, old in [
        ("Latest zirconium reading?", "8.3", "6.1"),
        ("Previous zirconium reading?", "6.1", "8.3"),
    ]:
        a = ask(db, q)
        assert new in a.lead and old not in a.lead and "ng/mL" in a.lead
        assert "Analyte" not in a.lead and a.sources[0].columns[1] == head[0]


def test_negation_and_modality(tmp_path):
    db = tmp_path / "index.db"
    add(
        db,
        "P",
        "Prescription",
        "2025-03-01",
        "Rivex 2 mg once daily.",
        "Possible side effects: tinnitus and sweating.",
    )
    add(
        db,
        "V",
        "Visit note",
        "2025-03-02",
        "No tinnitus.",
        "Patient reported a sore elbow.",
    )
    assert "no tinnitus" in ask(db, "Did I experience tinnitus?").lead.lower()
    assert "reported" in ask(db, "Was my elbow hurting?").lead.lower()
    assert not ask(db, "Did I experience sweating?").sources
    effects = ask(db, "Which possible side effects are listed for Rivex?")
    assert "possible" in effects.lead and "sweating" in effects.lead
    assert ask(db, "Should I stop Rivex because of tinnitus?").outcome == "decision"


def test_other_document_change_and_conflict(tmp_path):
    db = tmp_path / "index.db"
    add(db, "X", "Vitals", "2025-05-05", "Pulse 76 bpm.")
    add(db, "Y", "Vitals", "2025-02-01", "Heart rate 81 bpm.")
    assert "81 bpm" in ask(db, "First pulse reading?").lead
    assert "76 bpm" in ask(db, "Latest heart rate?").lead
    add(db, "Z", "Vitals", "2025-05-05", "Pulse 67 bpm.")
    a = ask(db, "Latest heart rate?")
    assert (
        "76 bpm" in a.lead
        and "67 bpm" in a.lead
        and len(a.sources) == 2
        and a.uncertainty
    )


def test_personal_revision(tmp_path):
    path = tmp_path / "notes.db"
    with connection(path, True) as c:
        r = note(c, Note(category="Other", text="My cushion is indigo."))
    q = "What did I write about my cushion?"
    a = ask(path, q)
    assert a.outcome == "history" and "indigo" in a.lead
    with connection(path, True) as c:
        note(
            c,
            UpdateNote(revision=1, category="Other", text="My cushion is red."),
            r["id"],
        )
    b = ask(path, q)
    assert "indigo" not in b.lead and b.sources[0].revision == 2


@pytest.mark.parametrize(
    "bad",
    [
        "A lesion was found on the right wrist.",
        "No lesion was found on the left wrist.",
        "A lesion was found on the left wrist on 20 February 2024.",
        "A lesion was found on the left wrist. Use Rivex 5 mg.",
        "A 6 cm lesion was found on the left wrist.",
        "You reported a lesion on the left wrist.",
        "A lesion might be found on the left wrist.",
    ],
)
def test_id_is_not_proof(tmp_path, bad):
    db = tmp_path / "index.db"
    add(
        db,
        "Q",
        "Radiology report",
        "2024-02-08",
        "A lesion was found on the left wrist.",
    )
    m = Local(bad)
    a = ask(db, "What was found on my wrist?", m)
    assert m.calls == 1 and a.lead == "A lesion was found on the left wrist."
    with connection(db) as cx:
        s = list(page_sources(cx))[-1]
    assert not verified(
        Draft(status="supported", answer=bad, sources=["0"]), {"0": (s, a.lead)}
    )
    ok = ask(
        db,
        "What was found on my wrist?",
        Local("The lesion was found on the left wrist."),
    )
    assert ok.lead.startswith("The lesion")


def test_unseen_measurement_across_independent_visits(tmp_path):
    path = tmp_path / "comparison.db"
    for uid, stamp, value in [("A", "2025-07-02", "13"), ("B", "2024-07-01", "10")]:
        add(path, uid, "Outpatient record", stamp, "Grip force " + value + " kg.")
    result = ask(path, "Compare my grip force over time.")
    assert result.outcome == "comparison"
    assert [s.doc for s in result.sources] == ["B", "A"]
    assert result.lead.index("10 kg") < result.lead.index("13 kg")


def test_possible_effect_is_not_a_symptom_even_in_a_reviewed_sentence(tmp_path):
    path = tmp_path / "reports.db"
    add(
        path,
        "A",
        "Prescription",
        "2025-02-03",
        "Possible side effects: fatigue and vertigo.",
    )
    with connection(path, True) as db:
        db.execute(
            "update passages set start=instr((select normalized from pages),'Possible')-1, end=length((select normalized from pages))"
        )
    result = ask(path, "Did I experience vertigo?")
    assert result.outcome == "unknown" and not result.sources


def test_headings_indexed_but_never_independent_answers(tmp_path):
    db = tmp_path / "index.db"
    add(
        db,
        "X",
        "Observations",
        "2025-04-03",
        "FINDINGS:",
        ("Analyte", "Current", "Previous", "Unit"),
        ("Zinc", "5", "8", "mg"),
    )
    with connection(db) as cx:
        rows = list(page_sources(cx))
    assert [s.is_heading for s in rows] == [False, True, True, False]
    assert rows[-1].columns[1] == "Current"
    assert not ask(db, "What was my analyte?").sources


def test_only_compare_like_strengths():
    assert same_strength("Foix 7mg", "foix 7.0 mg") is True
    assert same_strength("Foix 7mg", "Foix 6 mg") is False
    assert same_strength("Foix 7mg", "Foix 7 g") is None
    assert same_strength("Foix 7mg", "Kor 6 mg") is None


def test_location_relation_and_reporting_frame(tmp_path):
    path = tmp_path / "clinical.db"
    add(
        path,
        "V",
        "Outpatient record",
        "2025-04-02",
        "A scar was found near the left eyebrow.",
        "A mark was photographed.",
    )
    assert "left eyebrow" in ask(path, "Where was the scar?").lead
    assert "scar" in ask(path, "What did my assessment reveal about my eyebrow?").lead
    assert not ask(path, "Where was the mark?").sources


def test_secondary_selection_includes_unreviewed_clauses(tmp_path):
    path = tmp_path / "lookup.db"
    add(path, "B", "Outpatient record", "2024-05-02", "The cast was purple.")
    with connection(path) as db:
        index = list(page_sources(db))
    found = lookup_rows(interpret("What was recorded about my cast?"), [], index)
    assert found == [index[-1]]
    assert not lookup_rows(interpret("Where was my cast?"), [], index)


def test_quantity_requires_evidence_and_scoped_fallback(tmp_path):
    path = tmp_path / "quantities.db"
    add(path, "K", "Outpatient record", "2025-03-01", "Pillows were provided.")
    assert not ask(path, "How many pillows were provided?").sources
    with connection(path) as db:
        rows = list(page_sources(db))
    b = Brief("Record", rows[-1].excerpt, [rows[-1]])
    assert not covers_request(interpret("How many pillows were provided?"), b, rows)
    assert not covers_request(interpret("What blankets were provided?"), b, rows)
    assert covers_request(interpret("What pillows were provided?"), b, rows)
    add(path, "L", "Outpatient record", "2025-03-04", "Two pillows were provided.")
    assert "two pillows" in ask(path, "How many pillows were provided?").lead.lower()
    assert not ask(path, "How many pillows are provided now?").sources


@pytest.mark.parametrize("start,end", [("64", "71"), ("85", "78")])
def test_comparison_quantity_is_not_one_observation(tmp_path, start, end):
    path = tmp_path / "changes.db"
    add(path, "L", VISIT, "2024-08-12", f"Weight {end} kg.")
    add(path, "E", VISIT, "2024-03-22", f"Weight {start} kg.")
    result = ask(path, "How much did my weight move between visits?")
    assert result.outcome == "comparison"
    assert (
        "7 kg" in result.lead
        and ("rose" if int(end) > int(start) else "fell") in result.lead
    )
    assert [s.doc for s in result.sources] == ["E", "L"]
    latest = ask(path, "What weight reading is in my notes?")
    assert end + " kg" in latest.lead
    assert not ask(path, "What weight reading did I write in my own notes?").sources


def test_screening_beats_incidental_reference_unless_scoped(tmp_path):
    path = tmp_path / "reports.db"
    add(
        path,
        "K",
        "Eye screening",
        "2025-05-17",
        "Finding: no scarring.",
        "Repeat examination in nine months.",
    )
    add(path, "R", VISIT, "2025-08-04", "The eye screening for scarring was mentioned.")
    a = ask(path, "What did the eye screening show about scarring?")
    assert "no scarring" in a.lead.lower() and "nine months" not in a.lead
    assert len(a.details) == 1 and "nine months" in a.details[0].text
    assert {s.doc for s in a.sources} == {"K"}
    assert not ask(path, "What was the colour of the eye patch?").sources


def test_vaccine_event_needs_an_object_and_polarity(tmp_path):
    path = tmp_path / "events.db"
    add(
        path,
        "V",
        "Vaccination record",
        "2024-11-21",
        "Beryl vaccine administered.",
        "Leaflet given.",
        "Vaccine information given.",
        "Staff who administered",
        "Tulip vaccine discussed but not given.",
    )
    result = ask(path, "Which vaccines were given?")
    assert (
        "Beryl" in result.lead and "Tulip" in result.lead and "not given" in result.lead
    )
    assert len(result.sources) == 2
    assert all(
        "Leaflet" not in s.excerpt and "Staff" not in s.excerpt for s in result.sources
    )
    assert not ask(path, "Which arm was the injection given in?").sources


def test_education_does_not_prove_vaccination(tmp_path):
    path = tmp_path / "education.db"
    add(
        path,
        "E",
        "Vaccination record",
        "2025-09-15",
        "Vaccine information given.",
        "Leaflet given.",
        "Consent received.",
    )
    result = ask(path, "Which vaccines were given?")
    assert not result.sources and result.outcome == "unknown"


def test_dated_event_and_instructions_are_linked(tmp_path):
    path = tmp_path / "visit.db"
    add(
        path,
        "A",
        VISIT,
        "2025-03-07",
        "Next visit 2027-01-14.",
        "Bring your ankle brace.",
    )
    add(path, "B", VISIT, "2024-12-03", "Bring a scarf.")
    add(path, "C", VISIT, "2025-03-07", "Bring the blue bag.")
    result = ask(path, "When is the next visit and how can I prepare?")
    assert "14 January 2027" in result.lead
    assert any("brace" in d.text for d in result.details)
    assert {s.doc for s in result.sources} == {"A"}


def test_reported_amount_is_not_a_verified_change(tmp_path):
    path = tmp_path / "plan.db"
    add(path, "A", VISIT, "2025-02-11", "Torven prescribed 4 mg.")
    add(
        path,
        "B",
        "Hospital discharge summary",
        "2025-06-17",
        "Patient reported Torven 9 mg, not verified.",
        "Kelver 2 mg for five days.",
    )
    a = ask(
        path, "Why was the Torven medicine listed differently when I left hospital?"
    )
    assert a.outcome == "comparison" and "4 mg" in a.lead and "9 mg" in a.lead
    assert "not verified" in a.lead and "establish" in a.uncertainty
    assert "Kelver" not in a.lead
    b = ask(path, "What medicine was prescribed at discharge?")
    assert "Kelver" in b.lead and "Torven" not in b.lead
    assert ask(path, "Should I increase my Torven dose?").outcome == "decision"
