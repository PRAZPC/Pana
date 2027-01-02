"""Public-safe regressions for evidence grouping and bounded rewrites."""

import io

import pytest
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas
from test_grounded import add

from backend.answers import answer
from backend.db import connection
from backend.geometry import Line, blank_corner
from backend.ingest import normalize, sha
from backend.model import ModelError
from backend.page_index import InvalidPage, page_sources
from backend.wording import checked


def table(path, shift=0):
    stream = io.BytesIO()
    canvas = Canvas(stream)
    for i, row in enumerate(
        [
            ("", "Upper", "Lower"),
            ("Width", "9", "8"),
            ("Finish", "clear", "rough"),
            ("Mass", "4", "5"),
        ]
    ):
        for col, text in enumerate(row):
            if text:
                canvas.drawString(
                    35 + 115 * col + (shift if i == 1 else 0), 720 - i * 24, text
                )
    canvas.save()
    pdf = stream.getvalue()
    raw = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    text = normalize(raw)
    with connection(path, True) as c:
        c.execute(
            "insert into documents values(?,?,?,?,?,?)",
            ("X", "Assembly", "2026-03-05", "document", sha(pdf), pdf),
        )
        c.execute(
            "insert into pages values(?,?,?,?,?)",
            ("X", 1, raw, text, sha(text.encode())),
        )
    return text


def test_table_with_empty_corner(tmp_path):
    db = tmp_path / "sample.db"
    text = table(db)
    result = answer("What were the width and finish of each shelf?", None, db)
    assert "upper 9, lower 8" in result["lead"]
    assert "upper clear, lower rough" in result["lead"]
    assert "mass" not in result["lead"].lower()
    assert len(result["sources"]) == 3 and result["sources"][0]["is_heading"]
    for src in result["sources"]:
        assert src["excerpt"] == text[src["start"] : src["end"]]
    with connection(db, True) as c:
        c.execute("update documents set digest='wrong'")
        with pytest.raises(InvalidPage):
            list(page_sources(c))


def test_shift_rejected(tmp_path):
    db = tmp_path / "grid.db"
    table(db, 8)
    with connection(db) as c:
        assert not any(s.columns for s in page_sources(c))


def test_position_checks():
    h = Line(("A", "B"), (100, 200), 500)
    r = Line(("Width", "1", "2"), (10, 100, 200), 480)
    s = Line(("Length", "3", "4"), (10, 100, 200), 460)
    assert blank_corner(h, [r, s])[1][1][0] == ("A", "3")
    for header, body in [
        (h, [s]),
        (h, [s, r]),
        (Line(("A", "a"), h.x, h.y), [r, s]),
        (Line(h.words, (104, 200), h.y), [r, s]),
        (h, [r, Line(("Length", "4"), (10, 200), 460)]),
        (h, [r, Line(s.words, (10, 100, float("nan")), 460)]),
    ]:
        assert not blank_corner(header, body)


@pytest.mark.parametrize(
    "draft",
    [
        "The arm was red.",
        "The right arm was not red.",
        "The left arm was not red yesterday.",
        "The left arm was red.",
        "The left arm was not red because of cold.",
    ],
)
def test_rewrite_guard(draft):
    assert not checked(draft, "The left arm was not red.")
    assert not checked("12 kg", "12 mg")
    assert not checked("Resume at noon.", "Resume at noon only if dry.")


def test_wording_failure_keeps_support(monkeypatch, tmp_path):
    db = tmp_path / "bundle.db"
    source = "When the clock sounded, the staff counted pins and clips."
    add(db, "C", "Counter", "2025-09-08", source)
    question = "Which supplies did the staff count when the clock sounded?"
    monkeypatch.setenv("PANA_EVIDENCE_WORDING", "1")

    class Timeout:
        def select(self, q, items):
            assert q == question and items == {"excerpt": source}
            self.called = True
            raise ModelError("timeout")

    model = Timeout()
    result = answer(question, model, db)
    assert model.called and source in result["lead"]
    assert result["sources"][0]["excerpt"] == source


def test_plan_and_missing_observation(tmp_path):
    db = tmp_path / "sample.db"
    add(
        db, "A", "Orders", "2025-04-01", "The inspector requested zinc and lead checks."
    )
    add(
        db,
        "B",
        "Results",
        "2025-04-11",
        ("Assay", "Result", "Unit"),
        ("Lead", "12", "mg"),
        ("Salt", "77", "mg"),
    )
    r = answer("Which checks were ordered and what were both results?", None, db)
    assert r["partial"] and "zinc" in r["lead"].split("verify")[-1]
    assert "12 mg" in r["lead"] and "77" not in r["lead"]
    assert {s["doc"] for s in r["sources"]} == {"A", "B"}


def test_no_precision_from_an_approximation(tmp_path):
    db = tmp_path / "approx.db"
    add(db, "C", "Workshop", "2025-07-11", "Restart the kiln after a few minutes.")
    r = answer(
        "What were the instructions to restart the kiln? Is there an exact number of minutes?",
        None,
        db,
    )
    assert r["partial"] and "exact duration" in r["lead"]
    assert "a few minutes" in r["lead"]


def test_timing_clause_does_not_override_subject(tmp_path):
    db = tmp_path / "race.db"
    add(db, "A", "Schedule", "2025-07-11", "Resume jogging once the park opens.")
    assert not answer("When was I due to resume skating?", None, db)["sources"]
