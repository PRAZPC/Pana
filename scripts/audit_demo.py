"""Standalone local demo rehearsal. Only structural diagnostics leave the worker."""

import re
import sys
import tempfile
import threading
import time
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.answers import answer
from backend.db import CASE, connection
from backend.evidence import dates, followup, linked, sources
from backend.model import Model
from backend.schema import Note, Question, UpdateNote
from backend.store import note, question, questions
from backend.sufficiency import fact


def require(ok, code):
    if not ok:
        raise SystemExit("Audit failed: " + code)


def probe(model, db):
    # Derive the demonstration input locally. Keep names and dates out of the release.
    with connection(db) as c:
        rows = [s for s in sources(c) if s.topic]
    apt = followup(rows)
    future = {d for s in rows if s.doc == "D10" for d in dates(s.excerpt) if d > CASE}
    require(apt and apt[1].doc == "D10" and future == {apt[0]}, "followup")
    prior = {d for s in rows for d in linked(s)}
    plans = [s for s in rows if s.label == "Clinic plan" and s.date in prior]
    differences = set()
    for report in rows:
        if "Reported at hospital" not in report.label:
            continue
        for name in fact(report).names:
            pattern = re.compile(
                r"\b" + re.escape(name) + r"\b[^\d.;]{0,25}(\d+(?:\.\d+)?)\s*mg\b(?!/)",
                re.I,
            )
            listed = pattern.search(report.excerpt)
            for plan in plans:
                earlier = pattern.search(plan.excerpt)
                if listed and earlier and listed[1] != earlier[1]:
                    differences.add(name)
    require(len(differences) == 1, "demo comparison subject")
    q = f"Why do my hospital and clinic notes show different amounts of {differences.pop()}?"

    def ask(q):
        start = time.monotonic()
        a = answer(q, model, db)
        print(
            "state",
            a["state"],
            "sources",
            len(a["sources"]),
            "s",
            round(time.monotonic() - start, 2),
            flush=True,
        )
        return a

    def compare():
        a = ask(q)
        require(a["state"] == "compare", "comparison")
        require(
            {"D05", "D07", "D10"}.issubset({s["doc"] for s in a["sources"]}), "sources"
        )
        require(any("not checked" in s["label"] for s in a["sources"]), "qualification")
        require("different amounts" in a["heading"], "amounts")
        return a

    compare()
    with connection(db, True) as c:
        n = note(
            c,
            Note(
                category="Medicines",
                text="Demo only. I noticed an older strip in my bag.",
            ),
        )
    a = compare()
    require(
        any(s["note"] == n["id"] and s["revision"] == 1 for s in a["sources"]), "note"
    )
    with connection(db, True) as c:
        question(
            c, Question(text="Demo question", links=[s["id"] for s in a["sources"]])
        )
        note(
            c,
            UpdateNote(
                category="Medicines",
                text="Demo only. The older strip was in my drawer.",
                revision=1,
            ),
            n["id"],
        )
        require(questions(c)[0]["stale"], "stale")
    a = compare()
    require(
        any(s["note"] == n["id"] and s["revision"] == 2 for s in a["sources"]),
        "revision",
    )
    require(
        not any(s["note"] == n["id"] and s["revision"] == 1 for s in a["sources"]),
        "old_revision",
    )
    require(len(ask("How have my blood sugar results changed?")["trend"]) == 3, "trend")
    require(ask("What time is my February appointment?")["state"] == "unclear", "time")
    require(ask("Which amount should I take?")["state"] == "ask_doctor", "decision")
    print("Comparison, attribution, revisions, trend and boundaries OK", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "snapshot.db"
        # Copy the corpus only. Leave personal notes out of the rehearsal.
        with connection(db, True) as dest, connection() as original:
            for table in ["documents", "pages", "passages", "imports"]:
                for r in original.execute("SELECT * FROM " + table):
                    dest.execute(
                        "INSERT INTO "
                        + table
                        + " VALUES("
                        + ",".join("?" for _ in r)
                        + ")",
                        tuple(r),
                    )
        model = Model()
        start = time.monotonic()
        try:
            model.start()
            require(model.status() == "ready", "model")
            print("startup_s", round(time.monotonic() - start, 2), flush=True)
            stop = threading.Event()
            external = []

            def monitor():
                while not stop.wait(1):
                    for pid in (model.process.pid, psutil.Process().pid):
                        try:
                            for c in psutil.Process(pid).net_connections(kind="inet"):
                                if c.raddr and c.raddr.ip not in ("127.0.0.1", "::1"):
                                    external.append(True)
                        except (psutil.AccessDenied, psutil.NoSuchProcess):
                            print("Connection sampling unavailable", flush=True)
                            return

            watcher = threading.Thread(target=monitor, daemon=True)
            watcher.start()
            try:
                probe(model, db)
            finally:
                stop.set()
                watcher.join(5)
                print("sampled_external_connections", len(external))
            require(not external, "external")
        finally:
            model.stop()
