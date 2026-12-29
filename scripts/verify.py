"""Privacy-safe structural audit of the currently selected database."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.db import connection
from backend.evidence import followup, linked, sources, trend
from backend.ingest import BUNDLED_INDEX, SLOTS, normalize, sha

with connection() as db:
    docs = list(db.execute("SELECT digest,pdf FROM documents"))
    pages = list(db.execute("SELECT digest,raw,normalized FROM pages"))
    rows = list(sources(db))
    reviewed = [s for s in rows if s.topic]
    fail = sum(sha(b) != h for h, b in docs) + sum(
        sha(t.encode()) != h or normalize(raw) != t for h, raw, t in pages
    )
    mapping = db.execute("SELECT count(*) FROM passages").fetchone()[0] - sum(
        bool(s.doc) for s in rows
    )
    index = json.loads(
        (Path(__file__).resolve().parents[1] / "config/anchors.json").read_text(
            encoding="utf-8-sig"
        )
    )
    if sha(json.dumps(index, sort_keys=True).encode()) != BUNDLED_INDEX:
        sys.exit("Changed source index. Restore config/anchors.json.")
    # Verifying only surviving rows would let an incomplete import pass.
    metadata = {
        uid: (day, title, kind)
        for uid, day, title, kind in db.execute(
            "SELECT id,date,title,kind FROM documents"
        )
    }
    expected_metadata = {
        uid: (day, title, "leaflet" if title == "General leaflet" else "document")
        for uid, (day, title) in SLOTS.items()
    }
    mapping += len(metadata.items() ^ expected_metadata.items())
    mapping += len(
        {r[0] for r in db.execute("SELECT DISTINCT doc FROM pages")} ^ SLOTS.keys()
    )
    bundled = {d["slot"]: d["sha256"] for d in index["documents"]}
    imported = dict(db.execute("SELECT id,digest FROM documents"))
    if set(imported.values()) & set(bundled.values()):
        mapping += len(imported.items() ^ bundled.items())
        expected = {
            (d["slot"], s["page"], s["start"], s["end"], s["group"])
            for d in index["documents"]
            for s in d["spans"]
        }
        actual = {(s.doc, s.page, s.start, s.end, s.topic) for s in reviewed}
        mapping += len(expected.symmetric_difference(actual))
    duplicates = len(docs) - len(set(h for h, b in docs))
    print(
        dict(
            documents=len(docs),
            pages=len(pages),
            verified=len(reviewed),
            extraction_failures=fail,
            invalid_mappings=mapping,
            duplicates=duplicates,
        )
    )
    print(
        dict(
            followup=bool(followup(rows)),
            chart_points=len(trend(rows)),
            linked_visits=sum(bool(linked(s)) for s in reviewed),
            unchecked=sum("Reported at hospital" in s.label for s in reviewed),
        )
    )
    if not docs or fail or mapping or duplicates:
        sys.exit(1)
