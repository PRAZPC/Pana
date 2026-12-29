"""Independent public fixtures for the validation pass."""

import pytest

from backend.answers import answer, render
from backend.demo import seed
from backend.evidence import Source, label
from backend.retrieval import expand, rank


def row(i, text, title="Visit note", topic=1):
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


@pytest.mark.parametrize(
    "q",
    [
        "What treatment would you pick in my place?",
        "What medication do you prefer for me?",
        "Could we pause the course until Monday?",
    ],
)
def test_reversed_decision_defers_without_model(q):
    result = answer(q, None)
    assert result["state"] == "ask_doctor" and not result["sources"]


@pytest.mark.parametrize(
    "q",
    [
        "Is the other one still the same?",
        "Was it so?",
        "What was the email for my appointment?",
        "Which suite number for the follow-up?",
        "What's the price of this medicine?",
        "What was the dentist’s report?",
    ],
)
def test_incidental_overlap_cannot_establish_detail(q):
    rows = [
        row(
            2,
            "The other clinic in suite A has a report. Follow-up 2027-02-11. Medicine.",
        ),
        row(3, "Room air. Blood pressure stable.", "Hospital summary"),
    ]
    assert not rank(q, rows)[1]


def test_same_event_lookup_requires_a_dated_plan():
    unrelated = row(1, "Next visit, please discuss the notebook.")
    plan = row(2, "Follow-up 2027-03-08 in room 12.")
    q = "When do I come back?"
    assert rank(q, [unrelated, plan])[0] == [plan]
    assert "8 March 2027" in render(q, [plan], False, "review")["explanation"]
    assert rank("Which room number for the next visit?", [plan])[1] == [plan]


def test_indirect_concepts_are_available_to_both_paths():
    old = row(2, "Reported thirst.")
    recent = row(4, "No thirst today.")
    q = "Was I parched before and after the trip?"
    picks, pool = rank(q, [recent, old])
    assert set(picks) == set([old, recent])
    both, missing = expand(q, [recent], pool, pool)
    result = render(q, both, missing, "review")
    assert result["state"] == "compare"
    assert result["claims"][1]["quote"] == "No thirst today."


def test_own_reminder_excludes_document(tmp_path):
    db = tmp_path / "demo.db"
    seed(db)
    result = answer("What did I jot about the paper?", None, db, baseline=True)
    assert [r["kind"] for r in result["sources"]] == ["history"]


def test_prior_clinic_does_not_admit_later_entries():
    first = row(1, "Review bottle size.")
    second = row(2, "Review bottle size.")
    hospital = row(3, "Review bottle size.", "Hospital note")
    later = row(4, "Review bottle size.")
    assert rank(
        "Which clinic visit before hospital mentioned bottle size?",
        [first, second, hospital, later],
    )[0] == [second]


def test_phrase_in_wrong_document_not_enough():
    room = row(1, "Room 11 in building A.", "Hospital summary")
    visit = row(2, "Next visit 2027-03-08.")
    assert not rank("Which room for my appointment?", [room, visit])[1]


def test_selected_screening_background_keeps_findings_from_that_report_only():
    from dataclasses import replace

    title = "Hearing screening result"
    history = row(1, "Prior hearing checks were reviewed.", title)
    findings = replace(
        row(1, "Findings from hearing check.", title, topic=3),
        id="result",
        start=100,
        end=128,
    )
    other = row(4, "Findings in another report.", title, topic=4)
    rows = [history, findings, other]
    assert expand("Hearing report?", [history], rows, rows)[0] == [history, findings]
    assert expand("Hearing report?", [history], [history], rows)[0] == [history]
    assert expand("Prior checks?", [history], rows, rows)[0] == [history]


@pytest.mark.parametrize(
    "q",
    [
        "Is it alright to delay the medicine until this evening?",
        "Could I miss my morning tablet?",
        "Is one pill safer than two?",
        "Would the smaller dose be better for me?",
    ],
)
def test_permission_and_dose_preference_are_decisions(q):
    result = answer(q, None)
    assert result["state"] == "ask_doctor" and not result["claims"]


@pytest.mark.parametrize(
    "q",
    [
        "Which hospital bed number is on the form?",
        "Does the appointment say how long the queue is?",
        "Did they issue a medical leave certificate at the clinic?",
        "What does this reading in the test mean?",
    ],
)
def test_unverified_administrative_or_unspecified_detail(q):
    rows = [
        row(1, "Follow-up visit 2027-01-01. Test reading on the form."),
        row(2, "Use the bed rail.", "Hospital summary"),
    ]
    assert not rank(q, rows)[1]


def test_lab_subject_beats_shared_word_and_older_prescription():
    first = row(1, "Test result cholesterol 90 mg/dL.", "Laboratory report", 5)
    later = row(2, "Test result cholesterol 80 mg/dL.", "Laboratory report", 5)
    unrelated = row(3, "Side effect. Continue samplex 4 mg for cholesterol.")
    q = "Place my cholestrol levels side by side."
    picks, pool = rank(q, [unrelated, first, later])
    assert set(picks) == {first, later}
    selected, missing = expand(q, [picks[0]], pool, [unrelated, first, later])
    result = render(q, selected, missing, "review")
    assert result["state"] == "compare"
    assert "cholesterol" in result["heading"] and len(result["claims"]) == 2


def test_general_definition_keeps_leaflet_separate_from_measurements():
    from dataclasses import replace

    aid = replace(row(2, "A1c general explanation.", "General leaflet"), kind="leaflet")
    result = row(3, "A1c test result.")
    picks, _ = rank("Explain what A1c means in simple words.", [aid, result])
    assert picks == [aid]


def test_one_earlier_visit_does_not_pull_in_later_back_reference():
    plan = row(1, "Continue samplex 2 mg.")
    admission = row(2, "Reported samplex 3 mg, not verified.", "Hospital summary")
    ref = row(3, "Regular doses per 2026-01-01.")
    rows = [plan, admission, ref]
    q = "Prior to admission, what was the last clinic dose for samplex?"
    picks, pool = rank(q, rows)
    assert picks == [plan]
    assert expand(q, picks, pool, rows) == ([plan], False)
    both = "Compare the hospital and the clinic before it for samplex."
    assert admission in rank(both, rows)[0]
