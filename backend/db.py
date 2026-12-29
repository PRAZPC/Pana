import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

CASE = "2026-12-28"


def location():
    return Path(os.environ.get("PANA_HOME", Path.home() / ".pana")) / "records.sqlite3"


@contextmanager
def connection(path=None, write=False):
    path = Path(path or location())
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            db.executescript(Path(__file__).with_name("001.sql").read_text())
        elif version != 1:
            raise RuntimeError("Unknown database version")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    finally:
        db.close()


def epoch(db):
    return (
        db.execute("SELECT count(*) FROM revisions").fetchone()[0],
        db.execute("SELECT count(*) FROM imports").fetchone()[0],
    )
