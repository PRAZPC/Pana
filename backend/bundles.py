"""Group explicitly requested rows before a broad topic can supply a summary."""

import re
from collections import defaultdict

from .db import CASE
from .direct import Brief
from .measurements import day, period
from .passages import FAMILY, POSSIBLE, REPORTED, has, tokenize
from .retrieval import blocked

ATTRIBUTE = r"test|item|measure(?:ment)?|parameter|name|analyte|gauge|assay|marker|investigation|attribute|property"
RESULT = r"result|reading|value|current|today"
GENERIC = {
    "result",
    "reading",
    "value",
    "test",
    "check",
    "date",
    "time",
    "level",
    "report",
    "status",
    "finding",
}


def col(s, pattern):
    return next(
        (
            v
            for k, v in zip(s.columns, s.cells)
            if re.fullmatch(pattern, k.strip(), re.I)
        ),
        "",
    )


def label(s):
    return col(s, ATTRIBUTE) or s.cells[0]


def header_for(s, rows):
    matches = [
        h
        for h in rows
        if h.is_heading
        and (h.doc, h.page, h.section) == (s.doc, s.page, s.section)
        and h.end < s.start
    ]
    if not matches:
        return None
    h = matches[-1]
    if " ".join(s.columns).strip() == h.excerpt:
        return h
    return None


def render_row(s):
    name = label(s)
    if not s.columns[0]:
        return (
            name
            + " — "
            + ", ".join(f"{h.lower()} {v}" for h, v in zip(s.columns[1:], s.cells[1:]))
            + "."
        )
    result = col(s, RESULT)
    if not result:
        return ""
    unit = col(s, "units?")
    flag = col(s, "flag|status")
    if unit and unit not in result:
        number, sep, tail = result.partition(" (")
        result = number + ("" if unit == "%" else " ") + unit + sep + tail
    if flag:
        result += f" ({flag})"
    result = re.sub(
        r"\(([HL])\)",
        lambda m: "(flagged " + ("high" if m[1] == "H" else "low") + ")",
        result,
    )
    return f"{name} was {result}."


def grouped(req, rows):
    q = req.question
    if (
        req.general
        or req.decision
        or len(req.months) > 1
        or has(
            r"\b(?:change\w*|trend|previous|between|difference|increase\w*|drop\w*|history|family|plan|ordered|recommended)\b",
            q,
        )
    ):
        return None
    inside = period(req, rows)
    terms = tokenize(q) - GENERIC
    groups = defaultdict(list)
    for s in rows:
        if (
            not s.cells
            or s.kind != "document"
            or not s.date
            or s.date > CASE
            or not inside(s.date)
        ):
            continue
        if blocked(s.excerpt) or has(
            FAMILY + "|" + POSSIBLE + "|" + REPORTED, s.section
        ):
            continue
        name = label(s)
        named = bool((terms & tokenize(name)) - tokenize(" ".join(s.columns)))
        if not s.columns:
            continue
        corner = not s.columns[0]
        value = corner and any(
            re.search(r"\d", x) and has(r"(?<![\w./])" + re.escape(x) + r"(?![\w/])", q)
            for x in s.cells[1:]
        )
        if not (value or named):
            continue
        if not corner and not tokenize(name) <= tokenize(q):
            continue
        head = header_for(s, rows)
        if not head or blocked(head.excerpt) or not render_row(s):
            continue
        groups[s.doc, s.page, s.date].append((s, head))
    winners = [group for group in groups.values() if len(group) >= 2]
    if len(winners) != 1:
        return None
    group = winners[0]
    if len(group) > 5 or len({label(s) for s, h in group}) != len(group):
        return None
    refs = list(dict.fromkeys(x for s, h in group for x in (h, s)))
    # Describe only markings on the row. An unmarked value is not a
    # determination that a result is normal.
    inline = any(re.search(r"\([HL]\)", col(row, RESULT)) for row, _ in group)
    sentences = []
    for row, _ in group:
        sentence = render_row(row)
        if (
            inline
            and not col(row, "flag|status")
            and re.fullmatch(r"[0-9]+(?:\.\d+)?", col(row, RESULT))
        ):
            sentence = sentence.rstrip(".") + " (no flag shown on this row)."
        sentences.append(sentence)
    text = " ".join(sentences)
    return Brief(
        "Recorded results", text + " Recorded on " + day(group[0][0].date) + ".", refs
    )
