"""Explicit, stationery-only demonstration database."""

from io import BytesIO

from .db import connection
from .ingest import sha
from .schema import Note
from .store import note


def seed(path):
    from pypdf import PdfReader
    from reportlab.pdfgen.canvas import Canvas

    with connection(path, True) as db:
        if db.execute("select 1 from documents").fetchone():
            return
        for i, (day, s) in enumerate(
            [
                ("2026-03-04", "The paper colour was ivory."),
                ("2026-06-18", "The paper colour changed to green."),
            ],
            1,
        ):
            data = BytesIO()
            c = Canvas(data)
            lines = ["Stationery order", s, "Store flat on the shelf."]
            for j, line in enumerate(lines):
                c.drawString(50, 750 - 25 * j, line)
            c.save()
            raw = PdfReader(data).pages[0].extract_text()
            text = " ".join(raw.split())
            uid = f"F{i}"
            a = text.index(s)
            db.execute(
                "insert into documents values(?,?,?,?,?,?)",
                (
                    uid,
                    "Stationery order",
                    day,
                    "document",
                    sha(data.getvalue()),
                    data.getvalue(),
                ),
            )
            db.execute(
                "insert into pages values(?,?,?,?,?)",
                (uid, 1, raw, text, sha(text.encode())),
            )
            db.execute(
                "insert into passages values(?,?,?,?,?,?)",
                (uid + "-1", uid, 1, a, a + len(s), 1),
            )
        note(db, Note(category="Other", text="I put the paper samples in my drawer."))
