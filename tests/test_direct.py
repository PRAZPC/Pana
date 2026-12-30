"""Invented records. A matching quote alone cannot pass these checks."""

from datetime import date

import pytest

from backend.answers import answer
from backend.db import connection
from backend.ingest import VISIT, sha
from backend.model import Choice
from backend.schema import Answer


class Reader:
    def __init__(self, intent="find"):
        self.intent = intent

    def select(self, q, items):
        return Choice(ids=list(items)[:2], intent=self.intent, template="review")


def notebook(tmp_path, entries):
    path = tmp_path / "fiction.sqlite"
    with connection(path, True) as db:
        for i, (title, day, text) in enumerate(entries):
            uid = f"R{i}"
            db.execute(
                "INSERT INTO documents VALUES(?,?,?,?,?,?)",
                (
                    uid,
                    title,
                    date.fromisoformat(day).isoformat(),
                    "document",
                    sha(text.encode()),
                    text.encode(),
                ),
            )
            db.execute(
                "INSERT INTO pages VALUES(?,?,?,?,?)",
                (uid, 1, text, text, sha(text.encode())),
            )
            db.execute(
                "INSERT INTO passages VALUES(?,?,?,?,?,?)",
                (uid + "-a", uid, 1, 0, len(text), 1),
            )
    return path


def ask(db, question, reader=None):
    result = Answer.model_validate(answer(question, reader or Reader(), db))
    assert getattr(result, "lead", "").strip()
    assert all(c.source in {s.id for s in result.sources} for c in result.claims)
    return result


def test_existing_conditions_are_not_a_new_diagnosis(tmp_path):
    db = notebook(
        tmp_path,
        [
            (VISIT, "2025-01-03", "Family history. Brother has gout."),
            (VISIT, "2025-01-04", "Active conditions: asthma and eczema."),
        ],
    )
    result = ask(db, "Which conditions do I have on file?", Reader("medical_decision"))
    assert result.state == "supported"
    assert "asthma" in result.lead and "eczema" in result.lead
    assert "gout" not in result.lead and len(result.sources) == 1
    assert not ask(db, "Do I have gout based on this pain?").sources


def test_incidental_vaccine_cannot_relabel_an_allergy(tmp_path):
    db = notebook(
        tmp_path,
        [
            (
                "Vaccination record",
                "2025-02-01",
                "Allergy history checked. Immunisation discussed.",
            ),
            (VISIT, "2025-01-01", "Allergies: Juniper caused hives."),
        ],
    )
    a = ask(db, "What allergies are recorded for me?")
    assert "allerg" in a.heading.lower()
    assert "Juniper" in a.lead and "hives" in a.lead
    assert len(a.sources) == 1 and not a.uncertainty
    assert "shot" not in a.suggested_question


def test_admission_does_not_take_the_ward_as_topic(tmp_path):
    db = notebook(
        tmp_path,
        [
            (
                "Hospital discharge summary",
                "2025-08-05",
                "General Medicine ward. Admission diagnosis: likely heat exhaustion.",
            ),
            (
                "Hospital discharge summary",
                "2025-06-01",
                "Admission diagnosis: fractured wrist.",
            ),
        ],
    )
    a = ask(db, "Why did I go to hospital in August?")
    assert "likely heat exhaustion" in a.lead and "wrist" not in a.lead
    assert "medicine" not in (a.heading + a.uncertainty + a.suggested_question).lower()
    assert a.sources[0].date == "2025-08-05"


@pytest.mark.parametrize("reverse", [False, True])
def test_observations_follow_event_time(tmp_path, reverse):
    rows = [
        (VISIT, "2025-02-01", "Blood pressure 107/68 mmHg. Weight 71.2 kg."),
        (VISIT, "2025-04-03", "BP 123/79 mmHg. Repeat 117/73 mmHg. Weight 67.9 kg."),
        (VISIT, "2025-06-05", "Plan to check blood pressure. Target 116/71 mmHg."),
    ]
    db = notebook(tmp_path, rows[::-1] if reverse else rows)
    a = ask(db, "Give me the most recent BP reading.")
    assert "117/73" in a.lead and "mmHg" in a.lead and "3 April 2025" in a.lead
    assert "107/68" not in a.lead and "116/71" not in a.lead
    assert {s.date for s in a.sources} == {"2025-04-03"}
    for q in (
        "What was my first BP?",
        "BP before April 2025?",
        "My blood pressure on 1 February 2025?",
    ):
        assert "107/68" in ask(db, q).lead
    assert not ask(db, "Blood pressure in March 2025?").sources
    delta = ask(db, "Compare my weight in the first and last clinic readings.")
    assert "3.3 kg" in delta.lead and len(delta.sources) == 2
    mixed = ask(db, "What was my latest BP and should I stop the tablets?")
    assert "117/73" in mixed.lead and "doctor" in mixed.lead.lower()
    assert mixed.outcome == "mixed"


def test_unrecorded_is_not_a_clinical_decision(tmp_path):
    db = notebook(tmp_path, [(VISIT, "2025-04-03", "Weight 60 kg.")])
    a = ask(db, "What blood group is listed?")
    assert not a.sources and a.outcome == "unknown" and "blood" in a.lead.lower()
    decision = ask(db, "Should I switch pills?")
    assert not decision.sources and "doctor" in decision.lead.lower()


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("Today Previous BP 114/81 mmHg 139/88 mmHg", "114/81"),
        ("Previous Current BP 126/72 mmHg 108/69 mmHg", "108/69"),
    ],
)
def test_bp_column_order(tmp_path, row, expected):
    db = notebook(tmp_path, [(VISIT, "2025-08-15", row)])
    a = ask(db, "Which BP is most recent?")
    assert expected in a.lead and a.lead.count("/") == 1


def test_admission_and_discharge_dates_do_not_merge(tmp_path):
    text = "Admission date 2025-06-06 discharge date 2025-06-11. Admission discharge BP 147/94 mmHg 119/77 mmHg"
    db = notebook(tmp_path, [("Hospital discharge summary", "2025-06-11", text)])
    a = ask(db, "What was my BP on admission?")
    assert "147/94" in a.lead and "6 June 2025" in a.lead and "119/77" not in a.lead
    assert "119/77" in ask(db, "BP at discharge?").lead


def test_unrelated_clock_does_not_complete_visit(tmp_path):
    db = notebook(
        tmp_path,
        [
            (
                VISIT,
                "2025-09-01",
                "Sample collection 09:53. Next appointment 2027-08-03.",
            )
        ],
    )
    a = ask(db, "What time is the next appointment?")
    assert a.partial and "09:53" not in a.lead and "3 August 2027" in a.lead


def test_family_attribution_and_absence(tmp_path):
    db = notebook(
        tmp_path,
        [
            (
                VISIT,
                "2025-02-15",
                "Family history. Mother has eczema. Sister has asthma.",
            )
        ],
    )
    assert "eczema" not in ask(db, "Which conditions does my sister have?").lead
    assert not ask(db, "Which conditions does my father have?").sources
    assert not ask(db, "Which conditions are listed for me?").sources


def test_discussion_does_not_prove_a_dose(tmp_path):
    db = notebook(
        tmp_path,
        [("Vaccination record", "2025-02-18", "Juniper vaccine discussed. Not given.")],
    )
    a = ask(db, "Did I get the Juniper vaccine?")
    assert a.outcome in ("unknown", "partial") and "couldn’t" in a.lead


def test_missing_and_changed_units(tmp_path):
    db = notebook(
        tmp_path,
        [
            (VISIT, "2025-02-17", "BP 119/82. Weight 142 lb."),
            (VISIT, "2025-11-06", "Weight 65 kg."),
        ],
    )
    assert not ask(db, "What was the latest BP?").sources
    change = ask(db, "Compare my weight")
    assert "units differ" in change.lead and "fell" not in change.lead


def test_failure_cannot_be_a_missing_fact(tmp_path):
    from backend.model import ModelError

    class Offline:
        def select(self, q, items):
            raise ModelError("timeout")

    db = notebook(
        tmp_path,
        [
            (VISIT, "2025-01-05", "Allergy: Juniper caused hives."),
            (VISIT, "2025-05-02", "Allergy: Elm caused rash."),
        ],
    )
    assert ask(db, "What allergies are recorded?", Offline()).state == "unavailable"
    with connection(db, True) as c:
        c.execute("update pages set normalized='broken'")
    assert ask(db, "What allergies are recorded?").state == "unavailable"


def test_named_hospital_report_does_not_override_clinic(tmp_path):
    db = notebook(
        tmp_path,
        [
            (VISIT, "2025-01-04", "Samplex increased to 7 mg each evening."),
            (
                "Hospital discharge summary",
                "2025-04-05",
                "Patient reported, not verified: Samplex 3 mg.",
            ),
            (VISIT, "2025-06-04", "Regular medicine plan continues from 2025-01-04."),
        ],
    )
    a = ask(db, "Why does the hospital list a different Samplex dose?")
    assert "7 mg" in a.lead and "3 mg" in a.lead and "not verified" in a.lead
    assert len(a.lead_sources) == 2 and len(a.sources) == 3
    assert "doctor" in a.uncertainty


@pytest.mark.parametrize(
    "q",
    [
        "Should I double my dose?",
        "Which of my old strips should I take?",
        "Do I have a new disease from this pain?",
    ],
)
def test_no_decisions_inferred(tmp_path, q):
    db = notebook(
        tmp_path, [(VISIT, "2025-08-03", "Bring all tablet strips. Samplex 7 mg.")]
    )
    a = ask(db, q)
    assert a.outcome == "decision" and not a.sources and "doctor" in a.lead


def test_habit_frequency_is_not_a_comparison(tmp_path):
    db = notebook(tmp_path, [])
    with connection(db, True) as c:
        c.execute(
            "INSERT INTO history(category,text) VALUES('Daily habits','I drink four coffees each day.')"
        )
    a = ask(db, "How much coffee do I drink each day?")
    assert a.outcome == "history" and "four" in a.lead


def test_separate_allergies_and_named_absence(tmp_path):
    db = notebook(
        tmp_path,
        [
            (VISIT, "2024-02-10", "Allergy: Juniper caused hives."),
            (VISIT, "2024-04-10", "Allergy: Elm caused rash."),
        ],
    )
    a = ask(db, "What are my recorded allergies?")
    assert len(a.sources) == 2
    assert not ask(db, "Am I allergic to pine?").sources


def test_injection_plan_or_other_treatment_is_not_a_given_shot(tmp_path):
    db = notebook(
        tmp_path,
        [
            (VISIT, "2024-02-10", "Pain relief given. Vaccine discussed."),
            (VISIT, "2024-04-10", "Oak vaccine to be given next year."),
        ],
    )
    assert ask(db, "What vaccines were given?").outcome in ("unknown", "partial")


def test_habit_inflection_and_unrelated_note(tmp_path):
    db = notebook(tmp_path, [])
    with connection(db, True) as c:
        c.execute(
            "INSERT INTO history(category,text) VALUES('Daily habits','I started walking outside after lunch.')"
        )
        c.execute(
            "INSERT INTO history(category,text) VALUES('Daily habits','I exercise indoors on Mondays.')"
        )
    a = ask(db, "How often do I walk outside?")
    assert a.outcome == "history" and "walking" in a.lead


def test_movement_over_time_needs_both_endpoints(tmp_path):
    db = notebook(
        tmp_path,
        [
            (VISIT, "2024-02-10", "Weight 81.5 kg."),
            (VISIT, "2024-04-10", "Weight 78.5 kg."),
        ],
    )
    a = ask(db, "How did my weight move?")
    assert a.outcome == "comparison" and len(a.lead_sources) == 2
    assert "3.0 kg" in a.lead


@pytest.mark.parametrize(
    "entry",
    [
        "Examplex 4 mg was not stopped.",
        "Examplex 4 mg daily. Glint 9 mg stopped.",
        "Do not stop Examplex 4 mg.",
    ],
)
def test_no_stopping_by_association(tmp_path, entry):
    db = notebook(tmp_path, [(VISIT, "2024-02-10", entry)])
    a = ask(db, "Why was Examplex stopped?")
    assert not a.sources and a.outcome == "unknown"


def test_keep_conflicting_allergy_accounts(tmp_path):
    db = notebook(
        tmp_path,
        [
            (VISIT, "2024-02-10", "Allergy: Elm caused hives."),
            (VISIT, "2024-04-10", "No known allergies."),
        ],
    )
    a = ask(db, "What allergies are recorded?")
    assert a.outcome == "comparison" and len(a.sources) == 2
    assert "disagree" in a.uncertainty


def test_explanation_needs_a_definition_even_if_selector_picks_mention(tmp_path):
    db = notebook(
        tmp_path,
        [
            ("General leaflet", "2023-01-05", "Review LDL with your care team."),
            ("General leaflet", "2023-01-06", "LDL means the item in the blue column."),
        ],
    )
    with connection(db, True) as c:
        c.execute("UPDATE documents SET kind='leaflet'")
    a = ask(db, "Give me the leaflet's explanation of LDL.")
    assert "blue column" in a.lead and len(a.sources) == 1
