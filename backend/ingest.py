"""Read a known synthetic pack into immutable pages. No executable PDF viewer."""

import hashlib
import io
import json
import logging
import re
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

import pypdf

from .db import connection

VISIT = "Visit note"
LAB = "Laboratory report"
SLOTS = {
    f"D{i:02}": ("2026-" + day, title)
    for i, (day, title) in enumerate(
        [
            ("02-10", VISIT),
            ("02-10", LAB),
            ("02-24", "Prescription"),
            ("04-07", "General leaflet"),
            ("05-12", VISIT),
            ("05-12", LAB),
            ("07-19", "Hospital discharge summary"),
            ("08-02", "Eye screening result"),
            ("09-15", "Vaccination record"),
            ("11-10", VISIT),
        ],
        1,
    )
}
MB = 1024**2
BUNDLED_INDEX = "5a35660784b37de642cac8c12904b391806febb412d6f32ff67fcd67f8c177e2"


def unique_object(pairs):
    check(len(dict(pairs)) == len(pairs), "duplicate_mapping_key")
    return dict(pairs)


logging.getLogger("pypdf").disabled = True


def normalize(raw):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", raw)).strip()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def display(s):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "•", s)


class Invalid(ValueError):
    pass


def check(ok, code):
    if not ok:
        raise Invalid(code)


def read_zip(path):
    check(path.stat().st_size <= 64 * MB, "archive_size")
    out = {}
    with zipfile.ZipFile(path) as z:
        files = z.infolist()
        check(
            len(files) <= 64 and sum(x.file_size for x in files) <= 64 * MB,
            "archive_limit",
        )
        names = set()
        for f in files:
            name = PurePosixPath(f.filename.replace("\\", "/"))
            check(
                not name.is_absolute()
                and ".." not in name.parts
                and ":" not in str(name),
                "unsafe_member",
            )
            if (
                f.is_dir()
                or "__MACOSX" in name.parts
                or name.name.startswith("._")
                or name.name == ".DS_Store"
            ):
                continue
            check(
                name.suffix.lower() == ".pdf"
                and f.file_size <= 12 * MB
                and not f.flag_bits & 1,
                "invalid_member",
            )
            b = z.read(f)
            check(b.startswith(b"%PDF-"), "pdf_header")
            digest = sha(b)
            check(digest not in out and str(name).casefold() not in names, "duplicate")
            names.add(str(name).casefold())
            out[digest] = b
    check(len(out) == len(SLOTS), "document_count")
    return out


def ranges(text):
    # Contiguous word windows keep unmarked regions searchable.
    start = 0
    while start < len(text):
        end = min(len(text), start + 260)
        if end < len(text):
            end = max(
                text.rfind(". ", start + 115, end) + 1,
                text.rfind(" ", start + 215, end),
                start + 180,
            )
        yield start, end
        start = end + int(text[end : end + 1] == " ")


def import_pack(path, anchors=None, database=None):
    check(Path(path).is_file(), "missing_zip")
    pdfs = read_zip(Path(path))
    default = Path(__file__).parents[1] / "config/anchors.json"
    path_index = Path(anchors or default)
    check(
        path_index.is_file() and path_index.stat().st_size <= MB,
        "missing_or_oversize_index",
    )
    index = json.loads(
        path_index.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object
    )
    # A bounds check alone cannot detect a shifted qualification.
    if path_index.resolve() == default.resolve() or (
        len(index.get("documents", [])) == len(SLOTS)
        and set(pdfs)
        == {
            d["sha256"]
            for d in json.loads(default.read_text(encoding="utf-8-sig"))["documents"]
        }
    ):
        check(
            sha(json.dumps(index, sort_keys=True).encode()) == BUNDLED_INDEX,
            "changed_bundled_index",
        )
    check(
        index["format"] == "pana-anchors-v1"
        and index["complete"] is True
        and index["pypdf"] == pypdf.__version__ == "6.21.4",
        "mapping_version",
    )
    docs = index["documents"]
    check(
        len(docs) == len(SLOTS) and {d["slot"] for d in docs} == SLOTS.keys(),
        "mapping_slots",
    )
    check({d["sha256"] for d in docs} == pdfs.keys(), "mapping_hash")
    groups = {}
    count = pages = 0
    token = sha(json.dumps(docs, sort_keys=True).encode() + str(bool(anchors)).encode())
    with connection(database, True) as db:
        old = db.execute("SELECT id FROM imports").fetchone()
        check(not old or old[0] == token, "different_import_use_fresh_database")
        for d in docs:
            slot = d["slot"]
            check(d["reviewed"] is True, "mapping_draft")
            date, title = SLOTS[slot]
            kind = "leaflet" if title == "General leaflet" else "document"
            b = pdfs[d["sha256"]]
            pdf = pypdf.PdfReader(io.BytesIO(b))
            check(not pdf.is_encrypted and 1 <= len(pdf.pages) <= 30, "pdf_pages")
            if not old:
                db.execute(
                    "INSERT INTO documents VALUES(?,?,?,?,?,?)",
                    (slot, title, date, kind, sha(b), b),
                )
            seen = set()
            for n, page in enumerate(pdf.pages, 1):
                raw = page.extract_text() or ""
                t = normalize(raw)
                check(0 < len(t) <= 100000, "extraction")
                digest = sha(t.encode())
                pages += 1
                if not old:
                    db.execute(
                        "INSERT INTO pages VALUES(?,?,?,?,?)", (slot, n, raw, t, digest)
                    )
                positions = []
                if anchors:
                    for s in d["spans"]:
                        check(
                            all(
                                type(s[k]) is int
                                for k in ("page", "start", "end", "group")
                            )
                            and 1 <= s["page"] <= len(pdf.pages),
                            "mapping_page",
                        )
                        if s["page"] != n:
                            continue
                        a, e, g = s["start"], s["end"], s["group"]
                        check(s["page_sha256"] == digest, "mapping_page_hash")
                        check(
                            0 <= a < e <= len(t) and t[a:e].strip() and 1 <= g <= 999,
                            "mapping_span",
                        )
                        check(
                            groups.setdefault(g, kind) == kind
                            and (n, a, e, g) not in seen,
                            "mapping_group",
                        )
                        seen.add((n, a, e, g))
                        count += 1
                        positions.append((a, e, g))
                positions.extend((a, e, None) for a, e in ranges(t))
                if not old:
                    db.executemany(
                        "INSERT INTO passages VALUES(?,?,?,?,?,?)",
                        [
                            (f"{slot}-{n}-{i}", slot, n, a, e, g)
                            for i, (a, e, g) in enumerate(positions)
                        ],
                    )
        if not old:
            db.execute(
                "INSERT INTO imports(id,parser) VALUES(?,?)", (token, pypdf.__version__)
            )
    return dict(
        documents=len(pdfs),
        pages=pages,
        verified=count,
        extraction_failures=0,
        invalid_mappings=0,
        duplicates=0,
        repeated=bool(old),
    )
