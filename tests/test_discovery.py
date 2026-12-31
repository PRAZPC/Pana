"""Public-safe, uncurated PDFs. The subject, event and values vary independently."""

from decimal import Decimal

import pytest
from test_grounded import add, ask

from backend.answers import answer
from backend.model import Choice
from backend.schema import Answer


class Ranker:
    def __init__(self):
        self.calls = 0

    def select(self, question, items):
        self.calls += 1
        assert self.calls == 1
        assert len(items) <= 6
        return Choice(intent="find", ids=list(items)[:2], template="review")


def narrative(path, question):
    ranker = Ranker()
    result = Answer.model_validate(answer(question, ranker, path))
    assert ranker.calls == 1
    assert result.lead_sources and {s.id for s in result.sources} == set(
        result.lead_sources
    )
    return result


@pytest.mark.parametrize("before,after", [("3.6", "3.6"), ("4.9", "6.1"), ("19", "12")])
def test_unfamiliar_assay_same_month(tmp_path, before, after):
    path = tmp_path / "assay.db"
    add(
        path,
        "a",
        "Panel",
        "2025-06-03",
        ("Analyte", "Result", "Unit", "Reference"),
        ("Amber", before, "U/L", "0–25"),
    )
    add(
        path,
        "b",
        "Panel",
        "2025-06-20",
        ("Analyte", "Previous", "Current", "Unit"),
        ("Amber", before, after, "U/L"),
    )
    result = ask(path, "How did my Amber readings change between the June checks?")
    assert result.outcome == "comparison" and len(result.sources) == 2
    assert (
        before + " U/L on 3 June" in result.lead
        and after + " U/L on 20 June" in result.lead
    )
    delta = Decimal(after) - Decimal(before)
    assert f"{abs(delta)} U/L" in result.lead if delta else "same" in result.lead
    assert ("higher" if delta > 0 else "lower" if delta < 0 else "same") in result.lead
    assert not ask(path, "Compare my Quartz readings in June.").sources


@pytest.mark.parametrize("a,b", [("9.1", "8.2"), ("5.7", "7.1")])
def test_event_order_is_not_column_order(tmp_path, a, b):
    path = tmp_path / "event.db"
    add(
        path,
        "e",
        "Hospital visit",
        "2025-05-11",
        "Admission reason: observation.",
        ("Test", "Discharge", "Admission"),
        ("Cedar", b + " mg/L", a + " mg/L"),
    )
    result = ask(path, "How did Cedar change between admission and discharge?")
    assert result.lead.index(a + " mg/L") < result.lead.index(b + " mg/L")
    assert "admission" in result.lead and "discharge" in result.lead
    assert "Discharge" in result.sources[0].excerpt
    assert "observation" not in result.lead


@pytest.mark.parametrize("side,material", [("left", "cork"), ("right", "linen")])
def test_past_method_is_not_a_booking(tmp_path, side, material):
    path = tmp_path / "exam.db"
    add(
        path,
        "e",
        "Hearing assessment",
        "2025-04-19",
        "PROCEDURE",
        f"A {material} pad was placed over the {side} ear.",
        "PLAN",
        "Next visit scheduled for May.",
    )
    result = narrative(path, "What method did they use at my hearing appointment?")
    assert (
        side + " ear" in result.lead
        and material in result.lead
        and "May" not in result.lead
    )
    assert not ask(path, "What was the serial number of the hearing pad?").sources


@pytest.mark.parametrize(
    "term,length", [("aching", "three days"), ("pain", "six weeks")]
)
def test_synonym_duration_and_missing_field(tmp_path, term, length):
    path = tmp_path / "duration.db"
    add(
        path,
        "v",
        "Visit",
        "2025-04-19",
        "HISTORY",
        f"The wrist {term} lasted {length}.",
        "No dizziness was reported.",
    )
    result = ask(path, "How long had my wrist been hurting before the visit?")
    assert length in result.lead and "wrist" in result.lead
    absent = tmp_path / "no-duration.db"
    add(
        absent,
        "v",
        "Visit",
        "2025-04-19",
        "HISTORY",
        f"The wrist {term} was intermittent.",
    )
    partial = narrative(absent, "How long had my wrist been hurting before the visit?")
    assert (
        partial.outcome == "partial"
        and "how long" in partial.uncertainty
        and length not in partial.lead
    )


def test_multiple_clauses_preserve_negation(tmp_path):
    path = tmp_path / "clauses.db"
    add(
        path,
        "v",
        "Hospital discharge",
        "2025-01-04",
        "HOSPITAL COURSE",
        "A fabric cuff was fitted.",
        "No redness developed after fitting.",
        "PLAN",
        "Repeat assessment planned.",
    )
    result = narrative(
        path,
        "During my hospital stay what happened with the fabric cuff and was there redness after fitting?",
    )
    assert "fabric cuff" in result.lead and "No redness" in result.lead
    assert len(result.sources) == 2 and "planned" not in result.lead
    assert (
        ask(path, "Should I start taking medicine for redness?").outcome == "decision"
    )


def test_incompatible_units_and_changed_finding(tmp_path):
    path = tmp_path / "unit.db"
    for i, (month, value, unit, side) in enumerate(
        [("03", "4", "mg/L", "left"), ("08", "3", "ng/L", "right")]
    ):
        add(
            path,
            str(i),
            "Lab visit",
            "2025-" + month + "-04",
            ("Test", "Value", "Unit"),
            ("Tundra", value, unit),
            "FINDINGS",
            ("Wrist", f"No tenderness on the {side}"),
        )
    a = ask(path, "Compare Tundra between March and August.")
    assert "units differ" in a.lead and "lower" not in a.lead
    b = ask(path, "What was reported about my wrist in March and August?")
    assert (
        len(b.sources) == 2
        and "left" in b.lead
        and "right" in b.lead
        and b.lead.count("No tenderness") == 2
    )


def test_duration_is_not_transferable_between_subjects(tmp_path):
    path = tmp_path / "sites.db"
    add(
        path,
        "a",
        "Consultation",
        "2025-05-12",
        "HISTORY",
        "Shoulder pain lasted nine weeks.",
    )
    add(
        path,
        "b",
        "Consultation",
        "2025-06-15",
        "HISTORY",
        "Knee pain was intermittent.",
    )
    result = narrative(path, "How long had my knee been aching before the visit?")
    assert result.outcome == "partial" and "how long" in result.uncertainty
    assert "Knee pain" in result.lead and "nine" not in result.lead
    assert [s.doc for s in result.sources] == ["b"]


def test_hospital_as_date_boundary(tmp_path):
    path = tmp_path / "boundary.db"
    add(
        path,
        "a",
        "Clinic",
        "2025-05-02",
        "HISTORY",
        "A splint was fitted on the left hand.",
    )
    add(
        path,
        "b",
        "Hospital",
        "2025-06-01",
        "HOSPITAL COURSE",
        "A splint was fitted on the right hand.",
    )
    add(
        path,
        "c",
        "Therapy",
        "2025-07-02",
        "HISTORY",
        "A splint was fitted on both hands.",
    )
    result = ask(path, "Which side was the splint on before I went to the hospital?")
    assert "left hand" in result.lead and [s.doc for s in result.sources] == ["a"]
