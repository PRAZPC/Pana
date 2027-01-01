"""Resolve explicitly labelled dimensions before general text ranking."""

import re

from .events import header_spans
from .measurements import day
from .reader import has, month, months, safe
from .table_answers import amount, difference, field_value


def display(value):
    return re.sub(r"(?<=\d) ([CF])$", r" °\1", value)


def labelled(q, rows, reply):
    if has(
        r"\b(?:why|if|should|safe|dose|recommend\w*|could|cause\w*|risk|normal|target|range|limit|reference|percent\w*|today|now|family|mother|father|next|previous|before|after)\b|%|\d{4}",
        q,
    ):
        return
    calendar = months(q)
    if len(calendar) > 1:
        return
    compare = has(
        r"\b(?:compar\w*|difference|higher|lower|more|less|chang\w*|decreas\w*|increas\w*)\b",
        q,
    )
    records = {}
    for s in rows:
        if (
            s.kind != "document"
            or not s.date
            or s.is_heading
            or not s.columns
            or not s.cells
            or not safe(s)
            or calendar
            and month(s) not in calendar
        ):
            continue
        label = s.cells[0].strip()
        if len(label) < 2 or not has(r"\b" + re.escape(label) + r"\b", q):
            continue
        key = (s.doc, s.page, s.end, label)
        if key not in records or s.start > records[key].start:
            records[key] = s

    def refs(s):
        return [s] + [h for h in header_spans(s, rows) if h.is_heading and safe(h)]

    if len(records) == 2 and compare and has(r"\bdifference\b", q):
        a, b = records.values()
        x, y = map(field_value, (a, b))
        if (
            a.doc == b.doc
            and a.columns == b.columns
            and a.cells[0] != b.cells[0]
            and amount(x)
            and amount(y)
            and amount(x)[1] == amount(y)[1]
        ):
            unit = amount(x)[1]
            delta = abs(amount(x)[0] - amount(y)[0])
            return reply(
                [
                    (
                        f"On {day(a.date)}, your {a.cells[0][0].lower() + a.cells[0][1:] if a.cells[0][1:2].islower() else a.cells[0]} was {x} and your {b.cells[0]} was {y}. The difference was {delta} {'percentage points' if unit == '%' else unit}.",
                        refs(a) + refs(b),
                    )
                ],
                condition="comparison",
            )
    if len(records) != 1:
        return
    s = next(iter(records.values()))
    # Scope synonyms to the actual column names. A location verb alone
    # must never bind the side of a paired measurement.
    fields = []
    for heading, value in zip(s.columns[1:], s.cells[1:]):
        if not amount(value):
            continue
        key = heading.lower()
        selected = has(r"\b" + re.escape(key) + r"\b", q)
        if has(r"\badmission\b", key):
            selected = has(r"\b(?:admitted|admission|arrival|arrived)\b", q)
        elif has(r"\bdischarge\b", key):
            selected = has(
                r"\b(?:discharg\w*|went home|left (?:the )?(?:hospital|ward|clinic))\b",
                q,
            )
        fields.append((key, value, selected))
    if len(fields) != 2:
        return
    a, b = fields
    if compare and (
        (a[2] and b[2])
        or (
            has("admission", a[0])
            and has("discharge", b[0])
            and has(r"\b(?:hospital|stay|admission|discharge)\b", q)
        )
    ):
        if amount(a[1])[1] != amount(b[1])[1]:
            return
        text = f"Your {s.cells[0].lower() if s.cells[0][1:].islower() else s.cells[0]} was {display(a[1])} ({a[0]}) and {display(b[1])} ({b[0]})."
        return reply(
            [
                (
                    text
                    + " "
                    + display(difference(a[1], b[1]))
                    .replace(" C ", " °C ")
                    .replace(" F ", " °F "),
                    refs(s),
                )
            ],
            condition="comparison",
        )
    if not compare and a[2] != b[2]:
        key, value, _ = a if a[2] else b
        return reply(
            [
                (
                    f"Your {s.cells[0].lower() if s.cells[0][1:].islower() else s.cells[0]} was {display(value)} {key if key.startswith(('on ', 'at ')) else 'in the ' + key} on {day(s.date)}.",
                    refs(s),
                )
            ]
        )


def allergies(q, rows, reply):
    if not re.fullmatch(
        r"(?i)(?:please )?(?:what (?:am i allergic to|allergies do i have|are my (?:recorded |known )?allergies)|(?:show|list|tell me) (?:me )?my allergies|my allergies)[?.! ]*",
        q,
    ):
        return
    found = [
        s
        for s in rows
        if s.kind == "document"
        and s.date
        and not s.is_heading
        and safe(s)
        and has(r"^allerg(?:y|ies)$", s.section)
    ]
    if not found:
        return
    facts = {}
    for s in sorted(found, key=lambda x: x.date, reverse=True):
        facts.setdefault(s.excerpt.strip().rstrip("."), s)
    if len(facts) > 5:
        return
    return reply(
        [
            (f"Your allergy record from {day(s.date)} lists “{t}”.", [s])
            for t, s in facts.items()
        ]
    )


def encounters(q, rows, reply):
    """Compare distinct encounters, never repeated readings within one visit."""
    from datetime import date

    from .measurements import readings

    calendar = months(q)
    if (
        len(calendar) != 1
        or not has(r"\b(?:appointments?|visits?|consultations?)\b", q)
        or not has(r"\bfirst\b", q)
        or not has(r"\b(?:first two|second)\b", q)
        or has(
            r"\b(?:if|should|could|family|parent|future|next|scheduled|why|last|third|range|target|dose|percent\w*)\b|\d",
            q,
        )
    ):
        return
    dates = {}
    for s in rows:
        if (
            s.kind != "document"
            or not s.date
            or month(s) != calendar[0]
            or not safe(s)
            or s.is_heading
            or s.cells
        ):
            continue
        if has(r"\b(?:visit|consultation|outpatient)\b", s.title) or (
            has(r"^reason", s.section)
            and has(r"\b(?:review|follow[- ]up|visit)\b", s.excerpt)
        ):
            dates.setdefault(s.date, set()).add(s.doc)
    if len(dates) < 2 or len({d[:4] for d in dates}) != 1:
        return
    a, b = sorted(dates)[:2]
    if len(dates[a]) != 1 or len(dates[b]) != 1:
        return
    documents = [next(iter(dates[d])) for d in (a, b)]
    if (
        has(r"\bdays\b", q)
        and not has(
            r"\b(?:medic\w*|treatment|symptom\w*|took|taking|duration|during|walk\w*)\b",
            q,
        )
        and has(r"\b(?:apart|between|elapsed|passed)\b", q)
    ):
        refs = [
            s
            for s in rows
            if s.doc in documents
            and safe(s)
            and has(r"^date\s*:", s.excerpt)
            and s.date in s.excerpt
        ]
        if len(refs) == 2 and {s.date for s in refs} == {a, b}:
            gap = (date.fromisoformat(b) - date.fromisoformat(a)).days
            return reply(
                [
                    (
                        f"The first two visits were {gap} days apart, on {day(a)} and {day(b)}.",
                        refs,
                    )
                ],
                condition="comparison",
            )
    if not has(r"\b(?:blood pressure|bp)\b", q) or not has(
        r"\b(?:difference|compar\w*|change|decreas\w*|increas\w*)\b", q
    ):
        return
    top = bool(has(r"\b(?:upper|top|systolic)\b", q))
    bottom = bool(has(r"\b(?:lower|bottom|diastolic)\b", q))
    if top == bottom:
        return
    pair = []
    for doc in documents:
        results = [
            v
            for s in rows
            if s.doc == doc and safe(s) and len(s.cells) <= 2
            for v in readings(s, "Blood pressure")
            if not v.qualifier and v.unit
        ]
        if len(results) != 1:
            return
        pair.append(results[0])
    x, y = pair
    if x.unit != y.unit:
        return
    first, second = [int(v.value.split("/")[int(bottom)]) for v in pair]
    label = "systolic" if top else "diastolic"
    return reply(
        [
            (
                f"Your {label} blood pressure was {first} {x.unit} on {day(a)} and {second} {x.unit} on {day(b)}. "
                + difference(f"{first} {x.unit}", f"{second} {x.unit}"),
                [x.source, y.source],
            )
        ],
        condition="comparison",
    )
