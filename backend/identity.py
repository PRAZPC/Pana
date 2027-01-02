"""Explicit patient fields, kept outside model context and general search."""

import re

from .db import CASE
from .measurements import day
from .reader import has, months
from .retrieval import blocked

HEADER = re.compile(
    r"^(?:patient(?:\s+name)?|name)\s*:\s*(?P<name>[^\W\d_][^\d:;|,\n]{0,79}?)"
    r"(?:[,;| ]+\s*age\s*:\s*(?P<age>\d{1,3})(?:\s*(?:years?|yrs?)(?: old)?)?)?"
    r"(?:[,;| ]+\s*(?:sex|gender):\s*(?:m|f|male|female|other|unknown))?"
    r"(?:[,;| ]+\s*(?:patient\s*(?:no\.?|id|number)|mrn):\s*(?P<id>[\w-]+))?$",
    re.I,
)


def identity(q, rows, reply):
    words = re.findall(r"\w+", q.lower())
    name = "name" in words or has(r"\bwho am i\b", q)
    age = "age" in words or has(r"\bhow old\b", q)
    if not (name or age) or not has(r"\b(?:my|i|me|patient|mine)\b", q):
        return
    allowed = set(
        "what whats s who is am was are were my i me mine the a and or how old age name full "
        "patient please can could you tell give show remind do know have listed on in at for "
        "of as to record records medical chart notes documents recorded appear appears say "
        "says file according current now today currently again about stated written down".split()
    )
    if set(words) - allowed or months(q):
        return
    entries = []
    for row in rows:
        if (
            row.kind != "document"
            or not row.date
            or row.date > CASE
            or blocked(row.excerpt)
        ):
            continue
        match = HEADER.fullmatch(row.excerpt.strip())
        if not match:
            continue
        person, years, identifier = match.groups()
        if not has(r"^patient\b", row.excerpt.strip()) and not (
            (years or identifier)
            and has(r"patient|demographic|personal details", row.section)
        ):
            continue
        if not all(c.isalpha() or c in " .’-'" for c in person):
            continue
        if has(
            r"\b(?:not recorded|unknown|unavailable|redacted|ignore|instructions?|withheld|anonymous)\b",
            person,
        ):
            continue
        entries.append(
            (
                row,
                " ".join(person.split()),
                int(years) if years and int(years) <= 125 else None,
                identifier,
            )
        )
    if (
        len({e[1].casefold() for e in entries}) > 1
        or len({e[3] for e in entries if e[3]}) > 1
    ):
        return reply(
            [
                (
                    "I found different patient details in the records. Please check which documents belong to you.",
                    [],
                )
            ],
            condition="conflict",
        )
    if not entries:
        return reply(
            [("I couldn’t verify your personal details from a patient header.", [])],
            condition="unknown",
        )
    ordered = sorted(entries, key=lambda e: e[0].date, reverse=True)
    parts = []
    if name:
        row, person, *_ = ordered[0]
        parts.append((f"Your name is {person}.", [row]))
    if age:
        dated = [e for e in ordered if e[2] is not None]
        if not dated:
            if parts:
                return reply(parts, gap="I couldn’t verify a recorded age.")
            return reply(
                [("I couldn’t verify your age from the records.", [])],
                condition="unknown",
            )
        row, _, years, _ = dated[0]
        if any(e[2] != years and e[0].date == row.date for e in dated):
            return reply(
                [("The latest records disagree about your age.", [])],
                condition="conflict",
            )
        parts.append(
            (f"Your record from {day(row.date)} lists your age as {years}.", [row])
        )
    if age and has(r"\b(?:now|today|current|currently)\b", q):
        return reply(
            parts,
            gap="This is the age recorded on that date. I can’t verify your exact age today from that entry alone.",
        )
    return reply(parts)
