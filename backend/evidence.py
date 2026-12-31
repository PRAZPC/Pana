"""Only literal page slices and active revisions may become patient evidence."""

import re
from dataclasses import dataclass
from datetime import date

from .db import CASE
from .ingest import LAB, VISIT, display, sha

ISO = r"\b\d{4}-\d{2}-\d{2}\b"


def has(pattern, text):
    return bool(re.search(pattern, text, re.I))


def dates(text):
    for match in re.findall(ISO, text):
        try:
            yield date.fromisoformat(match).isoformat()
        except ValueError:
            continue


@dataclass(frozen=True)
class Source:
    id: str
    kind: str
    title: str
    date: str | None
    excerpt: str
    label: str
    doc: str | None = None
    page: int | None = None
    start: int = 0
    end: int = 0
    topic: int | None = None
    revision: int | None = None
    note: int | None = None
    context: str = ""
    section: str = ""
    columns: tuple[str, ...] = ()
    cells: tuple[str, ...] = ()
    is_heading: bool = False


def label(title, s):
    if title == "General leaflet":
        return title
    if "Hospital" in title:
        if has("patient|reported|told", s) and has(
            r"not.{0,30}(check|verif)|unverified|unchecked", s
        ):
            return "Reported at hospital · not checked against records"
        if has(r"\b(days|course)\b", s) and has(r"\bmg\b", s):
            return "Hospital · limited course"
        return "Hospital record"
    if title == VISIT:
        if has("dose|medicine", s) and list(dates(s)):
            return "Clinic note · refers to another date"
        if has(r"start|increas|stopp|continue", s):
            return "Clinic plan"
        return "Clinic note"
    if "Vaccination" in title and has(
        r"discuss|\b(?:not|never|no)\b|declined|deferred", s
    ):
        return "Vaccination discussion"
    if (
        "Vaccination" in title
        and has("administered|given|received", s)
        and not has("not (given|administered|received)", s)
    ):
        return "Vaccination record · given"
    return title


def sources(db):
    rows = db.execute("""SELECT p.*,d.kind,d.title,d.date,t.normalized,t.digest FROM passages p
    JOIN documents d ON d.id=p.doc JOIN pages t USING(doc,page) ORDER BY d.date,p.start""")
    verified = {}
    for r in rows:
        t = r["normalized"]
        a, b = r["start"], r["end"]
        key = (r["doc"], r["page"])
        if key not in verified:
            verified[key] = sha(t.encode()) == r["digest"]
        if not verified[key] or not 0 <= a < b <= len(t):
            continue
        s = display(t[a:b])
        if not s.strip():
            continue
        context = ""
        if r["topic"] and has(r"hba1c|mg/dl|mmol/l|µmol/l", s) and r["title"] == VISIT:
            header = list(
                re.finditer(
                    r"\b(?:test|measure|measurement|result|today)\b.{0,45}(?:previous|prior|earlier|last|may|february|january|march|april|june|july|august|september|october|november|december|\d{4}-\d\d-\d\d)",
                    t[max(0, a - 220) : a],
                    re.I,
                )
            )
            if header:
                context = display(header[-1].group())
        if "Hospital" in r["title"] and has(r"admission|discharge", s):
            # A discharge summary can contain readings from two distinct days.
            header = re.search(
                r"(?:admission|admitted)(?: date| on)?\s*[:·-]?\s*"
                + ISO
                + r".{0,90}?discharge(?: date| on)?\s*[:·-]?\s*"
                + ISO,
                t,
                re.I,
            )
            if header:
                context = display(header[0])
        yield Source(
            r["id"],
            r["kind"],
            r["title"],
            r["date"],
            s,
            label(r["title"], s),
            r["doc"],
            r["page"],
            a,
            b,
            r["topic"],
            context=context,
        )
    for r in db.execute("SELECT * FROM history WHERE deleted=0 ORDER BY id DESC"):
        yield Source(
            f"h{r['id']}r{r['revision']}",
            "history",
            r["category"],
            r["date"],
            r["text"],
            "You wrote",
            revision=r["revision"],
            note=r["id"],
        )


def followup(rows):
    for s in sorted(
        (s for s in rows if s.title == VISIT and s.doc),
        key=lambda s: (s.date, bool(s.topic), len(s.excerpt)),
        reverse=True,
    ):
        m = re.search(
            r"\b(?:follow[- ]?up|next (?:visit|appointment)|return (?:to|on))\b.{0,55}?("
            + ISO
            + ")",
            s.excerpt,
            re.I,
        )
        if m and m[1] in dates(s.excerpt) and m[1] > CASE:
            return (m[1], s)
    return None


def linked(s):
    if s.title == VISIT and has("regular|dose|medicine|plan", s.excerpt):
        return [d for d in dates(s.excerpt) if d < s.date]
    return []


def trend(rows):
    # Read a single named row. A previous column corroborates, never creates, a measurement.
    points = {}
    for s in rows:
        if not s.topic or s.title not in (LAB, VISIT):
            continue
        m = re.search(r"\bHbA1c\s+(\d{1,2}(?:\.\d+)?)\b([^%]{0,18})%", s.excerpt, re.I)
        if not m:
            continue
        if s.title == LAB and (
            not has("result", s.excerpt[: m.start()])
            or has(r"previous.*result", s.excerpt[: m.start()])
        ):
            continue
        if s.title == VISIT and has(r"(previous|prior).*(today|current)", s.context):
            continue
        if s.title == VISIT and not has("today|current", s.context):
            continue
        points[s.date] = dict(
            date=s.date, value=m[1], unit="%", test="HbA1c", source=s.id
        )
    return [points[d] for d in sorted(points)] if len(points) > 1 else []
